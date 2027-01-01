import base64
import binascii
import datetime
import ipaddress
import re
import socket
import ssl
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

from .asn1 import ASN1Parser, ParsedCertificate, format_name, parse_certificate
from .crypto import verify_signature

_EPOCH_MIN = datetime.datetime.min.replace(tzinfo=datetime.timezone.utc)
_PEM_RE = re.compile(
    rb"-----BEGIN (X509 |TRUSTED )?CERTIFICATE-----(.*?)-----END (?:X509 |TRUSTED )?CERTIFICATE-----",
    re.S)
MAX_CHAIN_LENGTH = 16
MAX_FILE_SIZE = 4 << 20


@dataclass
class ChainLink:
    subject: str
    issuer: str
    not_after: datetime.datetime
    days_remaining: int
    is_ca: bool
    signature_algorithm: str
    signature_valid: Optional[bool]  # None: not checked (unsupported or no issuer)


@dataclass
class CertInfo:
    hostname: str
    port: int
    common_name: str
    organization: str
    san_list: List[str]
    not_before: datetime.datetime
    not_after: datetime.datetime
    days_remaining: int
    is_expired: bool
    clock_skew_warning: bool = False
    error: Optional[str] = None
    issuer: str = ""
    serial_number: str = ""
    signature_algorithm: str = ""
    hostname_match: Optional[bool] = None
    chain: List[ChainLink] = field(default_factory=list)
    chain_issues: List[str] = field(default_factory=list)
    chain_not_after: Optional[datetime.datetime] = None
    chain_days_remaining: Optional[int] = None
    verify_error: Optional[str] = None

    def status(self, warn_days: int = 30) -> str:
        """ERROR, EXPIRED, INVALID (trust, hostname or chain problem), WARN or OK."""
        if self.error:
            return "ERROR"
        if self.is_expired:
            return "EXPIRED"
        if self.verify_error or self.hostname_match is False or self.chain_issues:
            return "INVALID"
        days = self.days_remaining
        if self.chain_days_remaining is not None:
            days = min(days, self.chain_days_remaining)
        return "WARN" if days <= warn_days else "OK"

    def to_dict(self, warn_days: int = 30) -> dict:
        def ts(value):
            return value.isoformat() if value and value != _EPOCH_MIN else None
        return {
            "host": self.hostname,
            "port": self.port,
            "status": self.status(warn_days),
            "error": self.error,
            "common_name": self.common_name,
            "organization": self.organization,
            "issuer": self.issuer,
            "serial_number": self.serial_number,
            "signature_algorithm": self.signature_algorithm,
            "san": list(self.san_list),
            "not_before": ts(self.not_before),
            "not_after": ts(self.not_after),
            "days_remaining": None if self.error else self.days_remaining,
            "is_expired": None if self.error else self.is_expired,
            "clock_skew_warning": self.clock_skew_warning,
            "hostname_match": self.hostname_match,
            "verify_error": self.verify_error,
            "chain_not_after": ts(self.chain_not_after),
            "chain_days_remaining": self.chain_days_remaining,
            "chain": [
                {"subject": c.subject, "issuer": c.issuer, "not_after": c.not_after.isoformat(),
                 "days_remaining": c.days_remaining, "is_ca": c.is_ca,
                 "signature_algorithm": c.signature_algorithm,
                 "signature_valid": c.signature_valid}
                for c in self.chain
            ],
            "chain_issues": list(self.chain_issues),
        }


def load_certificates(data: bytes) -> List[bytes]:
    """Returns the DER certificates in a PEM bundle, or the single DER blob."""
    if len(data) > MAX_FILE_SIZE:
        raise ValueError("certificate file is larger than 4 MiB")
    blocks = _PEM_RE.findall(data)
    if blocks:
        ders = []
        for kind, block in blocks[:MAX_CHAIN_LENGTH + 1]:
            try:
                der = base64.b64decode(b"".join(block.split()), validate=True)
            except binascii.Error as exc:
                raise ValueError(f"invalid base64 in PEM block: {exc}") from exc
            if kind == b"TRUSTED " and der:
                # OpenSSL puts its own trust settings after the certificate.
                der = ASN1Parser.read_element(der, 0)[3]
            ders.append(der)
        if len(ders) > MAX_CHAIN_LENGTH:
            raise ValueError(f"more than {MAX_CHAIN_LENGTH} certificates in bundle")
        return ders
    if b"-----BEGIN" in data:
        raise ValueError("no CERTIFICATE PEM block found")
    if not data:
        raise ValueError("empty certificate file")
    return [data]


def hostname_matches(hostname: str, san_list: Sequence[str], common_name: str = "") -> bool:
    """RFC 6125 style matching: SAN entries first, CN only when there are no
    DNS SANs; a wildcard may only be the whole left-most label and matches
    exactly one label; IP addresses never match wildcards."""
    host = hostname.strip().rstrip(".").lower()
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    if not host.isascii():
        try:
            # Certificates hold the "xn--" form, which is also what is sent to the server.
            host = host.encode("idna").decode("ascii")
        except UnicodeError:
            return False
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None:
        for entry in san_list:
            try:
                if ipaddress.ip_address(entry) == ip:
                    return True
            except ValueError:
                continue
        return False

    dns_names = [n for n in san_list if not _is_ip(n)]
    candidates = dns_names if dns_names else ([common_name] if common_name else [])
    host_labels = host.split(".")
    for pattern in candidates:
        pat = pattern.strip().rstrip(".").lower()
        if not pat:
            continue
        labels = pat.split(".")
        if labels[0] == "*":
            if len(labels) < 3 or "*" in "".join(labels[1:]):
                continue  # reject "*.com" style and multiple wildcards
            if len(host_labels) == len(labels) and host_labels[0] and host_labels[1:] == labels[1:]:
                return True
        elif "*" not in pat and pat == host:
            return True
    return False


def _is_ip(text: str) -> bool:
    try:
        ipaddress.ip_address(text)
        return True
    except ValueError:
        return False


def validate_chain(certs: Sequence[ParsedCertificate],
                   now: Optional[datetime.datetime] = None) -> Tuple[List[ChainLink], List[str]]:
    """Checks a leaf-first chain: validity windows, issuer/subject linkage,
    CA basic constraints, path length limits, and signatures (RSA PKCS#1 v1.5
    and ECDSA P-256/P-384). The trust anchor itself is not required."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    links: List[ChainLink] = []
    issues: List[str] = []
    for i, cert in enumerate(certs):
        label = f"cert {i} ({cert.common_name or format_name(cert.subject) or 'no subject'})"
        if now > cert.not_after:
            issues.append(f"{label} expired on {cert.not_after:%Y-%m-%d}")
        elif now < cert.not_before:
            issues.append(f"{label} is not valid until {cert.not_before:%Y-%m-%d}")

        issuer_cert = None
        if i + 1 < len(certs):
            issuer_cert = certs[i + 1]
            if cert.issuer_raw != issuer_cert.subject_raw:
                issues.append(f"{label} was not issued by the next certificate in the chain")
                issuer_cert = None
            else:
                if not issuer_cert.is_ca:
                    issues.append(f"{label} is signed by a certificate that is not a CA")
                # pathLen counts the intermediate CAs below the issuer (RFC 5280 4.2.1.9)
                below = sum(1 for c in certs[1:i + 1] if not c.self_issued)
                if issuer_cert.path_length is not None and below > issuer_cert.path_length:
                    issues.append(f"{label} exceeds the issuer's path length limit "
                                  f"of {issuer_cert.path_length}")
        elif cert.self_issued:
            issuer_cert = cert  # self-signed: check its own signature

        signature_valid = verify_signature(cert, issuer_cert) if issuer_cert else None
        if signature_valid is False:
            issues.append(f"{label} has an invalid signature")
        links.append(ChainLink(
            subject=format_name(cert.subject),
            issuer=format_name(cert.issuer),
            not_after=cert.not_after,
            days_remaining=(cert.not_after - now).days,
            is_ca=cert.is_ca,
            signature_algorithm=cert.signature_algorithm_name,
            signature_valid=signature_valid,
        ))
    return links, issues


def _error_info(hostname: str, port: int, message: str) -> CertInfo:
    return CertInfo(
        hostname=hostname,
        port=port,
        common_name="",
        organization="",
        san_list=[],
        not_before=_EPOCH_MIN,
        not_after=_EPOCH_MIN,
        days_remaining=-9999,
        is_expired=True,
        error=message,
    )


class CertificateChecker:
    """
    Audits X.509 TLS/SSL certificates with ASN.1 DER stream inspection,
    validating temporal windows, SAN coverage, chain linkage and signatures,
    and expiration thresholds.
    """
    def __init__(self, timeout: float = 5.0, skew_tolerance_hours: float = 24.0,
                 cafile: Optional[str] = None, inspect_unverified: bool = True):
        self.timeout = timeout
        self.skew_tolerance_hours = skew_tolerance_hours
        self.cafile = cafile
        self.context = ssl.create_default_context(cafile=cafile)
        self.inspect_unverified = inspect_unverified

    def parse_der_cert(self, der_bytes: bytes, hostname: str = "local", port: int = 0,
                       chain: Optional[Sequence[bytes]] = None,
                       now: Optional[datetime.datetime] = None) -> CertInfo:
        """Parses a leaf certificate. When chain (leaf first, leaf optional)
        is given, the chain is validated too."""
        try:
            leaf = parse_certificate(der_bytes)
            parsed_chain = [leaf]
            if chain:
                extra = list(chain)
                if extra and bytes(extra[0]) == bytes(der_bytes):
                    extra = extra[1:]
                parsed_chain += [parse_certificate(d) for d in extra[:MAX_CHAIN_LENGTH]]
        except Exception as e:
            return _error_info(hostname, port, f"ASN.1 parse error: {str(e)}")

        now = now or datetime.datetime.now(datetime.timezone.utc)
        info = CertInfo(
            hostname=hostname,
            port=port,
            common_name=leaf.common_name,
            organization=leaf.subject.get("O", ""),
            san_list=leaf.san_list,
            not_before=leaf.not_before,
            not_after=leaf.not_after,
            days_remaining=(leaf.not_after - now).days,
            is_expired=now > leaf.not_after,
            clock_skew_warning=now < (leaf.not_before - datetime.timedelta(hours=self.skew_tolerance_hours)),
            issuer=format_name(leaf.issuer),
            serial_number=format(leaf.serial_number, "x"),
            signature_algorithm=leaf.signature_algorithm_name,
        )
        if chain is not None:
            info.chain, info.chain_issues = validate_chain(parsed_chain, now)
            info.chain_not_after = min(c.not_after for c in parsed_chain)
            info.chain_days_remaining = (info.chain_not_after - now).days
        return info

    def check_file(self, path: str, hostname: Optional[str] = None) -> CertInfo:
        """Inspects a PEM bundle (leaf first) or a single DER certificate file."""
        try:
            with open(path, "rb") as fh:
                data = fh.read(MAX_FILE_SIZE + 1)
            ders = load_certificates(data)
        except (OSError, ValueError) as e:
            return _error_info(path, 0, str(e))
        info = self.parse_der_cert(ders[0], hostname=path, port=0, chain=ders)
        if hostname and not info.error:
            info.hostname_match = hostname_matches(hostname, info.san_list, info.common_name)
        return info

    def _chain_from_cafile(self, leaf_der: bytes) -> List[bytes]:
        chain = [leaf_der]
        if not self.cafile:
            return chain
        try:
            with open(self.cafile, "rb") as fh:
                ca_ders = load_certificates(fh.read(MAX_FILE_SIZE + 1))
            parsed_cas = [(d, parse_certificate(d)) for d in ca_ders]
            cur = parse_certificate(leaf_der)
        except (OSError, ValueError):
            return chain
        seen = {leaf_der}
        for _ in range(16):
            if cur.self_issued:
                break
            nxt = next(
                ((d, c) for d, c in parsed_cas if c.subject_raw == cur.issuer_raw and d not in seen),
                None,
            )
            if nxt is None:
                break
            chain.append(nxt[0])
            seen.add(nxt[0])
            cur = nxt[1]
        return chain

    @staticmethod
    def _presented_chain(ssock: ssl.SSLSocket) -> List[bytes]:
        """Certificates sent by the server, or nothing when this Python cannot tell."""
        getter = getattr(ssock, "get_unverified_chain", None)  # Python 3.13 and later
        if getter:
            return [bytes(c) for c in getter()]
        # Python 3.10 to 3.12 have the same call one level down.
        getter = getattr(getattr(ssock, "_sslobj", None), "get_unverified_chain", None)
        if getter is None:
            return []
        return [ssl.PEM_cert_to_DER_cert(c.public_bytes()) for c in getter() or []]

    def _handshake(self, context: ssl.SSLContext, hostname: str, port: int) -> Tuple[bytes, List[bytes]]:
        # Never negotiate below TLS 1.2, also for the unverified second fetch.
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        with socket.create_connection((hostname, port), timeout=self.timeout) as sock:
            with context.wrap_socket(sock, server_hostname=hostname) as ssock:
                der_cert = ssock.getpeercert(binary_form=True)
                if not der_cert:
                    raise ValueError("Peer did not provide a binary DER certificate")
                chain = self._presented_chain(ssock) or self._chain_from_cafile(der_cert)
                return der_cert, chain

    def check_host(self, hostname: str, port: int = 443) -> CertInfo:
        verify_error = None
        try:
            try:
                der_cert, chain = self._handshake(self.context, hostname, port)
            except ssl.SSLCertVerificationError as exc:
                if not self.inspect_unverified:
                    raise
                # Fetch the certificate anyway so expired or untrusted
                # certificates still get a full report.
                verify_error = exc.verify_message or str(exc)
                insecure = ssl.create_default_context()
                insecure.check_hostname = False
                insecure.verify_mode = ssl.CERT_NONE
                der_cert, chain = self._handshake(insecure, hostname, port)
        except Exception as e:
            return _error_info(hostname, port, str(e))
        info = self.parse_der_cert(der_cert, hostname=hostname, port=port, chain=chain)
        if not info.error:
            info.verify_error = verify_error
            info.hostname_match = hostname_matches(hostname, info.san_list, info.common_name)
        return info
