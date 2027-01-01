import datetime
import ipaddress
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


class ASN1Tag:
    BOOLEAN = 0x01
    INTEGER = 0x02
    BIT_STRING = 0x03
    OCTET_STRING = 0x04
    NULL = 0x05
    OBJECT_IDENTIFIER = 0x06
    UTF8_STRING = 0x0C
    PRINTABLE_STRING = 0x13
    TELETEX_STRING = 0x14
    IA5_STRING = 0x16
    UTC_TIME = 0x17
    GENERALIZED_TIME = 0x18
    UNIVERSAL_STRING = 0x1C
    BMP_STRING = 0x1E
    SEQUENCE = 0x30
    SET = 0x31
    CONTEXT_0 = 0xA0
    CONTEXT_3 = 0xA3


KNOWN_OIDS = {
    "2.5.4.3": "commonName",
    "2.5.4.6": "countryName",
    "2.5.4.7": "localityName",
    "2.5.4.8": "stateOrProvinceName",
    "2.5.4.10": "organizationName",
    "2.5.4.11": "organizationalUnitName",
    "2.5.29.17": "subjectAltName",
    "2.5.29.19": "basicConstraints",
    "2.5.29.15": "keyUsage",
    "1.2.840.113549.1.1.1": "rsaEncryption",
    "1.2.840.10045.2.1": "ecPublicKey",
}

_NAME_SHORT = {
    "2.5.4.3": "CN", "2.5.4.6": "C", "2.5.4.7": "L", "2.5.4.8": "ST",
    "2.5.4.10": "O", "2.5.4.11": "OU", "2.5.4.5": "serialNumber",
    "0.9.2342.19200300.100.1.25": "DC", "1.2.840.113549.1.9.1": "emailAddress",
}

SIGNATURE_ALGORITHMS = {
    "1.2.840.113549.1.1.5": ("rsa", "sha1"),
    "1.2.840.113549.1.1.14": ("rsa", "sha224"),
    "1.2.840.113549.1.1.11": ("rsa", "sha256"),
    "1.2.840.113549.1.1.12": ("rsa", "sha384"),
    "1.2.840.113549.1.1.13": ("rsa", "sha512"),
    "1.2.840.113549.1.1.10": ("rsa-pss", None),
    "1.2.840.10045.4.1": ("ecdsa", "sha1"),
    "1.2.840.10045.4.3.1": ("ecdsa", "sha224"),
    "1.2.840.10045.4.3.2": ("ecdsa", "sha256"),
    "1.2.840.10045.4.3.3": ("ecdsa", "sha384"),
    "1.2.840.10045.4.3.4": ("ecdsa", "sha512"),
    "1.3.101.112": ("ed25519", None),
}

SIGNATURE_NAMES = {
    "1.2.840.113549.1.1.5": "sha1WithRSAEncryption",
    "1.2.840.113549.1.1.14": "sha224WithRSAEncryption",
    "1.2.840.113549.1.1.11": "sha256WithRSAEncryption",
    "1.2.840.113549.1.1.12": "sha384WithRSAEncryption",
    "1.2.840.113549.1.1.13": "sha512WithRSAEncryption",
    "1.2.840.113549.1.1.10": "rsassaPss",
    "1.2.840.10045.4.1": "ecdsa-with-SHA1",
    "1.2.840.10045.4.3.1": "ecdsa-with-SHA224",
    "1.2.840.10045.4.3.2": "ecdsa-with-SHA256",
    "1.2.840.10045.4.3.3": "ecdsa-with-SHA384",
    "1.2.840.10045.4.3.4": "ecdsa-with-SHA512",
    "1.3.101.112": "Ed25519",
}

EC_CURVES = {"1.2.840.10045.3.1.7": "P-256", "1.3.132.0.34": "P-384"}

MAX_DER_SIZE = 1 << 20  # certificates larger than 1 MiB are rejected outright

_UTC_RE = re.compile(r"(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})?Z?\Z")
_GEN_RE = re.compile(r"(\d{4})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})?(?:\.\d{1,9})?Z?\Z")


class ASN1Parser:
    """
    Zero-dependency pure Python ASN.1 DER parser.
    Decodes X.509 TLV (Type-Length-Value) hierarchical structures,
    OIDs, GeneralizedTime/UTCTime, and Subject Alternative Names (SANs).
    Every malformed input raises ValueError (IndexError for an offset that
    starts past the end of the buffer).
    """

    @staticmethod
    def parse_length(data: bytes, offset: int) -> Tuple[int, int]:
        if offset >= len(data):
            raise ValueError("Truncated ASN.1 length")
        initial = data[offset]
        if initial < 0x80:
            return initial, offset + 1
        num_octets = initial & 0x7F
        if num_octets == 0 or offset + 1 + num_octets > len(data):
            raise ValueError("Corrupt or unsupported indefinite ASN.1 length")
        if num_octets > 4:
            raise ValueError(f"ASN.1 length uses {num_octets} octets; at most 4 are supported")
        length = int.from_bytes(data[offset + 1:offset + 1 + num_octets], "big")
        return length, offset + 1 + num_octets

    @classmethod
    def parse_tlv(cls, data: bytes, offset: int = 0) -> Tuple[int, bytes, int]:
        tag, value, end, _ = cls.read_element(data, offset)
        return tag, value, end

    @classmethod
    def read_element(cls, data: bytes, offset: int = 0) -> Tuple[int, bytes, int, bytes]:
        """Like parse_tlv but also returns the complete encoding (header included)."""
        if offset >= len(data):
            raise IndexError("Offset out of bounds in ASN.1 DER stream")
        tag = data[offset]
        if tag & 0x1F == 0x1F:
            raise ValueError("High-tag-number ASN.1 form is not supported")
        length, val_start = cls.parse_length(data, offset + 1)
        val_end = val_start + length
        if val_end > len(data):
            raise ValueError(f"TLV payload overflow: length {length} exceeds buffer size {len(data) - val_start}")
        return tag, data[val_start:val_end], val_end, data[offset:val_end]

    @classmethod
    def expect(cls, data: bytes, offset: int, tag: int) -> Tuple[bytes, int, bytes]:
        got, value, end, raw = cls.read_element(data, offset)
        if got != tag:
            raise ValueError(f"Expected ASN.1 tag 0x{tag:02x}, found 0x{got:02x}")
        return value, end, raw

    @classmethod
    def children(cls, data: bytes) -> List[Tuple[int, bytes, bytes]]:
        """Splits constructed content into (tag, value, raw) elements."""
        out = []
        offset = 0
        while offset < len(data):
            tag, value, offset, raw = cls.read_element(data, offset)
            out.append((tag, value, raw))
        return out

    @staticmethod
    def decode_oid(raw: bytes) -> str:
        """Decodes raw DER bytes of an Object Identifier into dotted notation."""
        if not raw:
            return ""
        if raw[-1] & 0x80:
            raise ValueError("Truncated OID subidentifier")
        arcs: List[int] = []
        val = 0
        fresh = True
        for b in raw:
            if fresh and b == 0x80:
                raise ValueError("Non-minimal OID subidentifier encoding")
            val = (val << 7) | (b & 0x7F)
            fresh = not (b & 0x80)
            if fresh:
                arcs.append(val)
                val = 0
        first = arcs[0]
        if first < 80:
            head = [first // 40, first % 40]
        else:
            head = [2, first - 80]
        return ".".join(str(a) for a in head + arcs[1:])

    @staticmethod
    def decode_integer(raw: bytes) -> int:
        if not raw:
            raise ValueError("Empty ASN.1 INTEGER")
        return int.from_bytes(raw, "big", signed=True)

    @staticmethod
    def decode_time(raw: bytes, tag: int) -> datetime.datetime:
        """Decodes UTCTime (0x17) or GeneralizedTime (0x18) into datetime object."""
        try:
            s = raw.decode("ascii")
        except UnicodeDecodeError:
            raise ValueError("Non-ASCII bytes in ASN.1 time")
        if tag == ASN1Tag.UTC_TIME:
            m = _UTC_RE.match(s)
            if not m:
                raise ValueError(f"Malformed UTCTime {s!r}")
            year = int(m.group(1))
            year += 2000 if year < 50 else 1900
            rest = m.groups()[1:]
        elif tag == ASN1Tag.GENERALIZED_TIME:
            m = _GEN_RE.match(s)
            if not m:
                raise ValueError(f"Malformed GeneralizedTime {s!r}")
            year = int(m.group(1))
            rest = m.groups()[1:]
        else:
            raise ValueError(f"Unsupported ASN.1 time tag: {tag}")
        month, day, hour, minute = (int(x) for x in rest[:4])
        second = int(rest[4]) if rest[4] else 0
        if second == 60:  # leap second; clamp rather than reject
            second = 59
        return datetime.datetime(year, month, day, hour, minute, second, tzinfo=datetime.timezone.utc)

    @staticmethod
    def decode_string(tag: int, raw: bytes) -> str:
        if tag == ASN1Tag.BMP_STRING:
            return raw.decode("utf-16-be", errors="replace")
        if tag == ASN1Tag.UNIVERSAL_STRING:
            return raw.decode("utf-32-be", errors="replace")
        if tag == ASN1Tag.TELETEX_STRING:
            return raw.decode("latin-1")
        return raw.decode("utf-8", errors="replace")

    @classmethod
    def general_names(cls, raw: bytes) -> List[str]:
        """DNS names and IP addresses of a SAN extension value. Raises ValueError when malformed."""
        names: List[str] = []
        seq, end, _ = cls.expect(raw, 0, ASN1Tag.SEQUENCE)
        if end != len(raw):
            raise ValueError("Trailing data after subjectAltName")
        for tag, val, _ in cls.children(seq):
            if tag == 0x82:  # dNSName
                if not val.isascii():
                    raise ValueError("Non-ASCII bytes in a dNSName")
                names.append(val.decode("ascii"))
            elif tag == 0x87:  # iPAddress
                if len(val) not in (4, 16):
                    raise ValueError(f"iPAddress entry of {len(val)} bytes")
                names.append(str(ipaddress.ip_address(val)))
        return names

    @classmethod
    def parse_san_extension(cls, raw: bytes) -> List[str]:
        """Parses raw GeneralNames sequence inside Subject Alternative Name (SAN) extension."""
        names: List[str] = []
        try:
            cur = raw
            # If wrapped in OCTET STRING or SEQUENCE, unwrap
            depth = 0
            while cur and (cur[0] == ASN1Tag.OCTET_STRING or cur[0] == ASN1Tag.SEQUENCE):
                depth += 1
                if depth > 4:
                    raise ValueError("SAN nesting too deep")
                _, cur, _ = cls.parse_tlv(cur, 0)
            offset = 0
            while offset < len(cur):
                tag, val, offset = cls.parse_tlv(cur, offset)
                tag_no = tag & 0x1F
                if tag_no == 2:  # dNSName
                    names.append(val.decode("ascii", errors="ignore"))
                elif tag_no == 7:  # iPAddress
                    if len(val) == 4:
                        names.append(".".join(str(b) for b in val))
                    elif len(val) == 16:
                        names.append(str(ipaddress.IPv6Address(val)))
        except Exception:
            pass
        return names


@dataclass
class ParsedCertificate:
    """Structured view of one X.509 certificate."""
    der: bytes
    tbs_raw: bytes
    version: int
    serial_number: int
    issuer_raw: bytes
    subject_raw: bytes
    issuer: Dict[str, str]
    subject: Dict[str, str]
    not_before: datetime.datetime
    not_after: datetime.datetime
    public_key_algorithm: str
    public_key: Dict[str, object]
    signature_algorithm: str
    signature: bytes
    san_list: List[str] = field(default_factory=list)
    is_ca: bool = False
    path_length: Optional[int] = None
    extensions: Dict[str, bool] = field(default_factory=dict)

    @property
    def common_name(self) -> str:
        return self.subject.get("CN", "")

    @property
    def self_issued(self) -> bool:
        return self.issuer_raw == self.subject_raw

    @property
    def signature_algorithm_name(self) -> str:
        return SIGNATURE_NAMES.get(self.signature_algorithm, self.signature_algorithm)


def _parse_name(raw_value: bytes) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for tag, rdn, _ in ASN1Parser.children(raw_value):
        if tag != ASN1Tag.SET:
            raise ValueError("Name element is not a SET")
        for atag, atv, _ in ASN1Parser.children(rdn):
            if atag != ASN1Tag.SEQUENCE:
                raise ValueError("AttributeTypeAndValue is not a SEQUENCE")
            oid_raw, off, _ = ASN1Parser.expect(atv, 0, ASN1Tag.OBJECT_IDENTIFIER)
            vtag, vraw, _ = ASN1Parser.parse_tlv(atv, off)
            oid = ASN1Parser.decode_oid(oid_raw)
            out[_NAME_SHORT.get(oid, oid)] = ASN1Parser.decode_string(vtag, vraw)
    return out


def format_name(name: Dict[str, str]) -> str:
    return ", ".join(f"{k}={v}" for k, v in name.items())


def _parse_bit_string(raw: bytes) -> bytes:
    if not raw or raw[0] != 0:
        raise ValueError("BIT STRING with unused bits is not supported here")
    return raw[1:]


def _parse_algorithm(raw_value: bytes) -> Tuple[str, Optional[bytes]]:
    oid_raw, off, _ = ASN1Parser.expect(raw_value, 0, ASN1Tag.OBJECT_IDENTIFIER)
    params = None
    if off < len(raw_value):
        _, _, _, params = ASN1Parser.read_element(raw_value, off)
    return ASN1Parser.decode_oid(oid_raw), params


def _parse_spki(raw_value: bytes) -> Tuple[str, Dict[str, object]]:
    alg_raw, off, _ = ASN1Parser.expect(raw_value, 0, ASN1Tag.SEQUENCE)
    alg_oid, params = _parse_algorithm(alg_raw)
    bits_raw, _, _ = ASN1Parser.expect(raw_value, off, ASN1Tag.BIT_STRING)
    key_bytes = _parse_bit_string(bits_raw)
    if alg_oid == "1.2.840.113549.1.1.1":
        seq, _, _ = ASN1Parser.expect(key_bytes, 0, ASN1Tag.SEQUENCE)
        n_raw, off2, _ = ASN1Parser.expect(seq, 0, ASN1Tag.INTEGER)
        e_raw, _, _ = ASN1Parser.expect(seq, off2, ASN1Tag.INTEGER)
        n = ASN1Parser.decode_integer(n_raw)
        e = ASN1Parser.decode_integer(e_raw)
        if n <= 0 or e <= 0:
            raise ValueError("RSA key has a non-positive modulus or exponent")
        return "rsa", {"n": n, "e": e, "bits": n.bit_length()}
    if alg_oid == "1.2.840.10045.2.1":
        curve = None
        if params and params[0] == ASN1Tag.OBJECT_IDENTIFIER:
            curve_oid = ASN1Parser.decode_oid(ASN1Parser.parse_tlv(params, 0)[1])
            curve = EC_CURVES.get(curve_oid, curve_oid)
        return "ec", {"curve": curve, "point": key_bytes}
    return KNOWN_OIDS.get(alg_oid, alg_oid), {}


def _parse_extensions(raw_value: bytes, cert_fields: dict) -> None:
    seq, _, _ = ASN1Parser.expect(raw_value, 0, ASN1Tag.SEQUENCE)
    for tag, ext, _ in ASN1Parser.children(seq):
        if tag != ASN1Tag.SEQUENCE:
            raise ValueError("Extension is not a SEQUENCE")
        oid_raw, off, _ = ASN1Parser.expect(ext, 0, ASN1Tag.OBJECT_IDENTIFIER)
        oid = ASN1Parser.decode_oid(oid_raw)
        critical = False
        ntag, nval, noff = ASN1Parser.parse_tlv(ext, off)
        if ntag == ASN1Tag.BOOLEAN:
            critical = nval != b"\x00"
            ntag, nval, noff = ASN1Parser.parse_tlv(ext, noff)
        if ntag != ASN1Tag.OCTET_STRING:
            raise ValueError("Extension value is not an OCTET STRING")
        if oid in cert_fields["extensions"]:
            raise ValueError(f"Duplicate extension {oid}")
        cert_fields["extensions"][oid] = critical
        if oid == "2.5.29.17":
            cert_fields["san_list"] = ASN1Parser.general_names(nval)
        elif oid == "2.5.29.19":
            bc, _, _ = ASN1Parser.expect(nval, 0, ASN1Tag.SEQUENCE)
            for btag, bval, _ in ASN1Parser.children(bc):
                if btag == ASN1Tag.BOOLEAN:
                    cert_fields["is_ca"] = bval != b"\x00"
                elif btag == ASN1Tag.INTEGER:
                    path_len = ASN1Parser.decode_integer(bval)
                    if path_len < 0:
                        raise ValueError("Negative pathLenConstraint")
                    cert_fields["path_length"] = path_len


def parse_certificate(der: bytes) -> ParsedCertificate:
    """Parses a DER-encoded X.509 certificate. Raises ValueError when malformed."""
    der = bytes(der)
    if len(der) > MAX_DER_SIZE:
        raise ValueError("Certificate is larger than 1 MiB")
    try:
        cert_body, end, _ = ASN1Parser.expect(der, 0, ASN1Tag.SEQUENCE)
        if end != len(der):
            raise ValueError("Trailing data after certificate")
        tbs_body, off, tbs_raw = ASN1Parser.expect(cert_body, 0, ASN1Tag.SEQUENCE)
        sig_alg_body, off, _ = ASN1Parser.expect(cert_body, off, ASN1Tag.SEQUENCE)
        sig_bits, off, _ = ASN1Parser.expect(cert_body, off, ASN1Tag.BIT_STRING)
        sig_alg, _ = _parse_algorithm(sig_alg_body)

        t = 0
        version = 1
        tag = tbs_body[0] if tbs_body else None
        if tag == ASN1Tag.CONTEXT_0:
            ver_body, t, _ = ASN1Parser.expect(tbs_body, 0, ASN1Tag.CONTEXT_0)
            ver_raw, _, _ = ASN1Parser.expect(ver_body, 0, ASN1Tag.INTEGER)
            version = ASN1Parser.decode_integer(ver_raw) + 1
        serial_raw, t, _ = ASN1Parser.expect(tbs_body, t, ASN1Tag.INTEGER)
        inner_alg, t, _ = ASN1Parser.expect(tbs_body, t, ASN1Tag.SEQUENCE)
        if _parse_algorithm(inner_alg)[0] != sig_alg:
            raise ValueError("Signature algorithm mismatch between TBS and certificate")
        issuer_body, t, issuer_raw = ASN1Parser.expect(tbs_body, t, ASN1Tag.SEQUENCE)
        validity, t, _ = ASN1Parser.expect(tbs_body, t, ASN1Tag.SEQUENCE)
        tag_nb, val_nb, v_off = ASN1Parser.parse_tlv(validity, 0)
        tag_na, val_na, _ = ASN1Parser.parse_tlv(validity, v_off)
        not_before = ASN1Parser.decode_time(val_nb, tag_nb)
        not_after = ASN1Parser.decode_time(val_na, tag_na)
        subject_body, t, subject_raw = ASN1Parser.expect(tbs_body, t, ASN1Tag.SEQUENCE)
        spki_body, t, _ = ASN1Parser.expect(tbs_body, t, ASN1Tag.SEQUENCE)
        key_alg, key = _parse_spki(spki_body)

        fields = {"extensions": {}, "san_list": [], "is_ca": False, "path_length": None}
        while t < len(tbs_body):
            etag, evalue, t = ASN1Parser.parse_tlv(tbs_body, t)
            if etag == ASN1Tag.CONTEXT_3:
                _parse_extensions(evalue, fields)

        return ParsedCertificate(
            der=der,
            tbs_raw=tbs_raw,
            version=version,
            serial_number=ASN1Parser.decode_integer(serial_raw),
            issuer_raw=issuer_raw,
            subject_raw=subject_raw,
            issuer=_parse_name(issuer_body),
            subject=_parse_name(subject_body),
            not_before=not_before,
            not_after=not_after,
            public_key_algorithm=key_alg,
            public_key=key,
            signature_algorithm=sig_alg,
            signature=_parse_bit_string(sig_bits),
            **fields,
        )
    except (IndexError, OverflowError) as exc:
        raise ValueError(f"Malformed certificate: {exc}") from exc
