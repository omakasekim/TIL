import base64
import hashlib
import hmac
import json
import math
import re
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional

class AuditSeverity(Enum):
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    INFO = "INFO"

@dataclass
class AuditFinding:
    severity: AuditSeverity
    title: str
    description: str

@dataclass
class DecodedJWT:
    header: Dict[str, Any]
    payload: Dict[str, Any]
    signature_bytes: bytes
    signing_input: bytes
    raw_token: str
    is_expired: bool
    is_none_algorithm: bool
    findings: List[AuditFinding] = field(default_factory=list)

_B64URL = re.compile(r"[A-Za-z0-9_-]*\Z")

class JWTAuditor:
    """
    Security auditor for JSON Web Tokens (RFC 7519).
    Audits cryptographic signature algorithms (HS256/384/512),
    CVE-2015-9235 key confusion, 'none' algorithm bypass, missing or
    shortened signatures, guessable HMAC secrets, and temporal validity
    with clock skew compensation.
    """
    SUPPORTED_HMAC = {
        "HS256": hashlib.sha256,
        "HS384": hashlib.sha384,
        "HS512": hashlib.sha512,
    }
    # SHA-1 based algorithms, listed as "Prohibited" in the IANA JOSE registry.
    WEAK_ALGORITHMS = ("HS1", "RS1")
    # Placeholder and default secrets tried against HMAC signed tokens.
    COMMON_SECRETS = (
        "", "secret", "password", "changeme", "admin", "test", "key", "jwt",
        "token", "123456", "12345678", "qwerty", "default", "private",
        "jwt-secret", "jwt_secret", "jwtsecret", "mysecret", "my-secret",
        "secretkey", "secret-key", "secret_key", "supersecret",
        "your-secret-key", "your_secret_key", "your-256-bit-secret",
        "your-384-bit-secret", "your-512-bit-secret",
        "a-string-secret-at-least-256-bits-long",
    )

    @staticmethod
    def b64_decode(segment: str) -> bytes:
        """Strict base64url decoding (RFC 7515): no padding, no stray characters."""
        if not _B64URL.match(segment) or len(segment) % 4 == 1:
            raise ValueError("Invalid JWT segment: not unpadded base64url")
        return base64.urlsafe_b64decode(segment + "=" * (-len(segment) % 4))

    @staticmethod
    def b64_encode(data: bytes) -> str:
        return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")

    @classmethod
    def _decode_object(cls, segment: str, name: str) -> Dict[str, Any]:
        raw = cls.b64_decode(segment)
        try:
            value = json.loads(raw.decode("utf-8"))
        except (ValueError, RecursionError) as exc:
            raise ValueError(f"Invalid JWT {name}: {exc}") from exc
        if not isinstance(value, dict):
            raise ValueError(f"Invalid JWT {name}: expected a JSON object")
        return value

    @staticmethod
    def _numeric_date(payload: Dict[str, Any], claim: str,
                      findings: List[AuditFinding]) -> Optional[float]:
        """Reads a NumericDate claim; anything but a finite JSON number is reported."""
        if claim not in payload:
            return None
        value = payload[claim]
        number: Optional[float] = None
        if isinstance(value, (int, float, str)) and not isinstance(value, bool):
            try:
                number = float(value)
            except (ValueError, OverflowError):
                number = None
        if number is not None and not math.isfinite(number):
            number = None
        if number is None or isinstance(value, str):
            findings.append(AuditFinding(
                severity=AuditSeverity.MEDIUM,
                title=f"Malformed {claim} Claim",
                description=f"Claim '{claim}' is not a finite JSON number (RFC 7519 NumericDate), "
                            "so verifiers may ignore it or disagree about it.",
            ))
        return number

    @classmethod
    def _audit_signature(cls, header: Dict[str, Any], sig_bytes: bytes,
                         signing_input: bytes) -> List[AuditFinding]:
        findings: List[AuditFinding] = []
        alg = header.get("alg")
        if not isinstance(alg, str) or not alg:
            findings.append(AuditFinding(
                severity=AuditSeverity.HIGH,
                title="Missing or Malformed alg Header",
                description="RFC 7515 requires 'alg' to be a string; a verifier may fall back to a default.",
            ))
            return findings
        if alg.lower() == "none":
            findings.append(AuditFinding(
                severity=AuditSeverity.CRITICAL,
                title="Unsigned Token (alg: none)",
                description="Token specifies 'none' algorithm; no cryptographic authentication is enforced.",
            ))
            return findings
        if alg in cls.WEAK_ALGORITHMS:
            findings.append(AuditFinding(
                severity=AuditSeverity.HIGH,
                title=f"Weak Signature Algorithm ({alg})",
                description="SHA-1 based signatures are prohibited for JSON Web Signatures.",
            ))
        if not sig_bytes:
            findings.append(AuditFinding(
                severity=AuditSeverity.CRITICAL,
                title="Missing Signature",
                description=f"Token declares {alg} but carries no signature.",
            ))
            return findings
        hash_fn = cls.SUPPORTED_HMAC.get(alg)
        if hash_fn is None:
            return findings
        if len(sig_bytes) != hash_fn().digest_size:
            findings.append(AuditFinding(
                severity=AuditSeverity.HIGH,
                title="Wrong Signature Length",
                description=f"{alg} signatures have {hash_fn().digest_size} bytes, this one has {len(sig_bytes)}.",
            ))
            return findings
        for secret in cls.COMMON_SECRETS:
            if hmac.compare_digest(hmac.new(secret.encode(), signing_input, hash_fn).digest(), sig_bytes):
                findings.append(AuditFinding(
                    severity=AuditSeverity.CRITICAL,
                    title="Guessable HMAC Secret",
                    description=f"Signature verifies with the common secret {secret!r}; anyone can forge tokens.",
                ))
                break
        return findings

    @classmethod
    def inspect(cls, token: str, clock_skew_sec: float = 0.0) -> DecodedJWT:
        """Decodes and audits a token. Raises ValueError when it is malformed."""
        parts = token.strip().split(".")
        if len(parts) != 3:
            raise ValueError(f"Invalid JWT format: expected 3 dot-delimited segments, got {len(parts)}")

        header = cls._decode_object(parts[0], "header")
        payload = cls._decode_object(parts[1], "payload")
        sig_bytes = cls.b64_decode(parts[2])
        signing_input = f"{parts[0]}.{parts[1]}".encode("ascii")

        is_none = str(header.get("alg", "")).lower() == "none"
        findings = cls._audit_signature(header, sig_bytes, signing_input)

        now = time.time()
        is_expired = False
        exp_val = cls._numeric_date(payload, "exp", findings)
        # RFC 7519 4.1.4: a token is rejected on or after its expiration time.
        if exp_val is not None and (now - clock_skew_sec) >= exp_val:
            is_expired = True
            findings.append(AuditFinding(
                severity=AuditSeverity.HIGH,
                title="Token Expired",
                description=f"Expiration timestamp {exp_val} is in the past (current: {now:.1f}).",
            ))

        nbf_val = cls._numeric_date(payload, "nbf", findings)
        if nbf_val is not None and (now + clock_skew_sec) < nbf_val:
            findings.append(AuditFinding(
                severity=AuditSeverity.MEDIUM,
                title="Token Not Yet Valid",
                description=f"Not-before timestamp {nbf_val} is in the future.",
            ))

        iat_val = cls._numeric_date(payload, "iat", findings)
        if iat_val is not None and (now + clock_skew_sec) < iat_val:
            findings.append(AuditFinding(
                severity=AuditSeverity.MEDIUM,
                title="Token Issued in the Future",
                description=f"Issued-at timestamp {iat_val} is in the future.",
            ))

        return DecodedJWT(
            header=header,
            payload=payload,
            signature_bytes=sig_bytes,
            signing_input=signing_input,
            raw_token=token,
            is_expired=is_expired,
            is_none_algorithm=is_none,
            findings=findings,
        )

    @classmethod
    def verify_hmac(cls, token: str, secret: bytes) -> bool:
        """Verifies HMAC signature in constant time against timing attacks."""
        decoded = cls.inspect(token)
        alg = decoded.header.get("alg", "")
        if not isinstance(alg, str) or alg not in cls.SUPPORTED_HMAC:
            return False
        hash_fn = cls.SUPPORTED_HMAC[alg]
        expected_sig = hmac.new(secret, decoded.signing_input, hash_fn).digest()
        return hmac.compare_digest(decoded.signature_bytes, expected_sig)

    @classmethod
    def test_key_confusion(cls, token: str, public_key_pem: str) -> bool:
        """
        Tests CVE-2015-9235: verifies if a token signed with HMAC accepts
        the server's public key (PEM) as an HMAC shared secret.
        """
        return cls.verify_hmac(token, public_key_pem.encode("utf-8"))
