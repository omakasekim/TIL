"""Pure standard-library signature verification for X.509 chain checks.

Supports RSASSA-PKCS1-v1_5 (SHA-1/224/256/384/512) and ECDSA over the
NIST P-256 and P-384 curves. Verification only: no private key operations.
"""
import hashlib
from typing import Optional, Tuple

from .asn1 import ASN1Parser, ASN1Tag, SIGNATURE_ALGORITHMS, ParsedCertificate

_DIGEST_INFO = {
    "sha1": bytes.fromhex("3021300906052b0e03021a05000414"),
    "sha224": bytes.fromhex("302d300d06096086480165030402040500041c"),
    "sha256": bytes.fromhex("3031300d060960864801650304020105000420"),
    "sha384": bytes.fromhex("3041300d060960864801650304020205000430"),
    "sha512": bytes.fromhex("3051300d060960864801650304020305000440"),
}


class Curve:
    def __init__(self, name, p, a, b, gx, gy, n):
        self.name, self.p, self.a, self.b, self.n = name, p, a, b, n
        self.g = (gx, gy)
        self.size = (p.bit_length() + 7) // 8

    def on_curve(self, pt) -> bool:
        x, y = pt
        return (y * y - (x * x * x + self.a * x + self.b)) % self.p == 0

    # Jacobian coordinates (X, Y, Z) with x = X/Z^2, y = Y/Z^3; Z == 0 is infinity.
    def _double(self, P):
        X1, Y1, Z1 = P
        if Z1 == 0 or Y1 == 0:
            return (1, 1, 0)
        p = self.p
        S = 4 * X1 * Y1 * Y1 % p
        M = (3 * X1 * X1 + self.a * pow(Z1, 4, p)) % p
        X3 = (M * M - 2 * S) % p
        Y3 = (M * (S - X3) - 8 * pow(Y1, 4, p)) % p
        Z3 = 2 * Y1 * Z1 % p
        return (X3, Y3, Z3)

    def _add(self, P, Q):
        if P[2] == 0:
            return Q
        if Q[2] == 0:
            return P
        p = self.p
        X1, Y1, Z1 = P
        X2, Y2, Z2 = Q
        Z1Z1 = Z1 * Z1 % p
        Z2Z2 = Z2 * Z2 % p
        U1 = X1 * Z2Z2 % p
        U2 = X2 * Z1Z1 % p
        S1 = Y1 * Z2 * Z2Z2 % p
        S2 = Y2 * Z1 * Z1Z1 % p
        if U1 == U2:
            return self._double(P) if S1 == S2 else (1, 1, 0)
        H = (U2 - U1) % p
        R = (S2 - S1) % p
        H2 = H * H % p
        H3 = H * H2 % p
        X3 = (R * R - H3 - 2 * U1 * H2) % p
        Y3 = (R * (U1 * H2 - X3) - S1 * H3) % p
        Z3 = H * Z1 * Z2 % p
        return (X3, Y3, Z3)

    def _to_affine(self, P) -> Optional[Tuple[int, int]]:
        X, Y, Z = P
        if Z == 0:
            return None
        zinv = pow(Z, -1, self.p)
        z2 = zinv * zinv % self.p
        return (X * z2 % self.p, Y * z2 * zinv % self.p)

    def double_mul(self, u1: int, u2: int, Q) -> Optional[Tuple[int, int]]:
        """Computes u1*G + u2*Q (Shamir's trick); returns None for infinity."""
        G = (self.g[0], self.g[1], 1)
        Qj = (Q[0], Q[1], 1)
        GQ = self._add(G, Qj)
        R = (1, 1, 0)
        for i in range(max(u1.bit_length(), u2.bit_length()) - 1, -1, -1):
            R = self._double(R)
            b1, b2 = (u1 >> i) & 1, (u2 >> i) & 1
            if b1 and b2:
                R = self._add(R, GQ)
            elif b1:
                R = self._add(R, G)
            elif b2:
                R = self._add(R, Qj)
        return self._to_affine(R)

    def decode_point(self, data: bytes) -> Tuple[int, int]:
        if len(data) == 1 + self.size and data[0] in (0x02, 0x03):
            x = int.from_bytes(data[1:], "big")
            # p % 4 == 3 for both curves, so this power is a square root if there is one.
            y = pow(x * x * x + self.a * x + self.b, (self.p + 1) // 4, self.p)
            if y % 2 != data[0] % 2:
                y = self.p - y
            if x >= self.p or not self.on_curve((x, y)):
                raise ValueError("EC public key is not on the curve")
            return (x, y)
        if len(data) != 1 + 2 * self.size or data[0] != 0x04:
            raise ValueError("unknown EC point encoding")
        x = int.from_bytes(data[1:1 + self.size], "big")
        y = int.from_bytes(data[1 + self.size:], "big")
        if not (0 <= x < self.p and 0 <= y < self.p) or not self.on_curve((x, y)):
            raise ValueError("EC public key is not on the curve")
        return (x, y)


_P256_P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
_P384_P = (1 << 384) - (1 << 128) - (1 << 96) + (1 << 32) - 1

CURVES = {
    "P-256": Curve(
        "P-256", _P256_P, _P256_P - 3,
        0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B,
        0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296,
        0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5,
        0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551),
    "P-384": Curve(
        "P-384", _P384_P, _P384_P - 3,
        0xB3312FA7E23EE7E4988E056BE3F82D19181D9C6EFE8141120314088F5013875AC656398D8A2ED19D2A85C8EDD3EC2AEF,
        0xAA87CA22BE8B05378EB1C71EF320AD746E1D3B628BA79B9859F741E082542A385502F25DBF55296C3A545E3872760AB7,
        0x3617DE4A96262C6F5D9E98BF9292DC29F8F41DBD289A147CE9DA3113B5F0B8C00A60B1CE1D7E819D7A431D7C90EA0E5F,
        0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFC7634D81F4372DDF581A0DB248B0A77AECEC196ACCC52973),
}


def verify_rsa_pkcs1v15(n: int, e: int, hash_name: str, message: bytes, signature: bytes) -> bool:
    k = (n.bit_length() + 7) // 8
    if len(signature) != k or hash_name not in _DIGEST_INFO:
        return False
    s = int.from_bytes(signature, "big")
    if s >= n:
        return False
    em = pow(s, e, n).to_bytes(k, "big")
    t = _DIGEST_INFO[hash_name] + hashlib.new(hash_name, message).digest()
    if k < len(t) + 11:
        return False
    # Compare against the full expected encoding instead of parsing the
    # padding, which rules out the classic loose-parsing forgeries.
    expected = b"\x00\x01" + b"\xff" * (k - len(t) - 3) + b"\x00" + t
    return em == expected


def _ecdsa_signature(sig: bytes) -> Tuple[int, int]:
    body, end, _ = ASN1Parser.expect(sig, 0, ASN1Tag.SEQUENCE)
    if end != len(sig):
        raise ValueError("trailing bytes after ECDSA signature")
    r_raw, off, _ = ASN1Parser.expect(body, 0, ASN1Tag.INTEGER)
    s_raw, off, _ = ASN1Parser.expect(body, off, ASN1Tag.INTEGER)
    if off != len(body):
        raise ValueError("unexpected data in ECDSA signature")
    return ASN1Parser.decode_integer(r_raw), ASN1Parser.decode_integer(s_raw)


def verify_ecdsa(curve: Curve, point: bytes, hash_name: str, message: bytes, signature: bytes) -> bool:
    try:
        Q = curve.decode_point(point)
        r, s = _ecdsa_signature(signature)
    except ValueError:
        return False
    n = curve.n
    if not (1 <= r < n and 1 <= s < n):
        return False
    digest = hashlib.new(hash_name, message).digest()
    z = int.from_bytes(digest, "big")
    excess = len(digest) * 8 - n.bit_length()
    if excess > 0:
        z >>= excess
    w = pow(s, -1, n)
    R = curve.double_mul(z * w % n, r * w % n, Q)
    return R is not None and R[0] % n == r


def verify_signature(cert: ParsedCertificate, issuer: ParsedCertificate) -> Optional[bool]:
    """Checks cert's signature with issuer's public key.

    Returns True or False, or None when the algorithm or key type is not
    supported (RSA-PSS, Ed25519, curves other than P-256/P-384).
    """
    family, hash_name = SIGNATURE_ALGORITHMS.get(cert.signature_algorithm, (None, None))
    if family == "rsa" and issuer.public_key_algorithm == "rsa":
        key = issuer.public_key
        return verify_rsa_pkcs1v15(key["n"], key["e"], hash_name, cert.tbs_raw, cert.signature)
    if family == "ecdsa" and issuer.public_key_algorithm == "ec":
        curve = CURVES.get(issuer.public_key.get("curve"))
        if curve is None:
            return None
        return verify_ecdsa(curve, issuer.public_key["point"], hash_name, cert.tbs_raw, cert.signature)
    if family in ("rsa", "ecdsa"):
        return False  # algorithm does not match the issuer's key type
    return None
