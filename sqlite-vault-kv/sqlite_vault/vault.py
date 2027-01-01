import hashlib
import hmac
import os
import sqlite3
import time
from contextlib import contextmanager
from typing import Iterator, List, Optional, Tuple

class VaultError(ValueError):
    """Wrong passphrase, changed data, or a file that is not a vault."""

class HKDF:
    """
    RFC 5869 HMAC-based Extract-and-Expand Key Derivation Function.
    Derives cryptographically strong pseudorandom keys from master key material.
    """
    @staticmethod
    def extract(salt: bytes, ikm: bytes) -> bytes:
        if not salt:
            salt = bytes(32)
        return hmac.new(salt, ikm, hashlib.sha256).digest()

    @staticmethod
    def expand(prk: bytes, info: bytes, length: int) -> bytes:
        n = (length + 31) // 32
        if n > 255:
            raise ValueError("HKDF expand output length exceeds limit")
        okm = b""
        t = b""
        for i in range(1, n + 1):
            t = hmac.new(prk, t + info + bytes([i]), hashlib.sha256).digest()
            okm += t
        return okm[:length]

    @classmethod
    def derive(cls, ikm: bytes, salt: bytes, info: bytes, length: int) -> bytes:
        prk = cls.extract(salt, ikm)
        return cls.expand(prk, info, length)

class EncryptedVault:
    """
    Zero-dependency transactional SQLite key-value vault.
    Implements RFC 5869 HKDF key derivation, CTR-SHA256 encryption with an
    HMAC-SHA256 tag (encrypt-then-MAC), and atomic passphrase rotation.
    Key names are stored in the clear.
    """
    CURRENT_VERSION = 1
    BAD_ENTRY = "Cryptographic verification failed: invalid passphrase or tampered ciphertext"

    def __init__(self, db_path: str, passphrase: str):
        self.db_path = db_path
        self.passphrase = passphrase.encode("utf-8")
        self._passphrase_checked = False
        self._init_db()

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        """Connection that is always closed; database errors become a VaultError."""
        try:
            conn = sqlite3.connect(self.db_path, isolation_level=None)
            try:
                # Overwrite replaced data, so that old ciphertexts do not stay in the file.
                conn.execute("PRAGMA secure_delete=ON")
                yield conn
            finally:
                conn.close()
        except sqlite3.Error as exc:
            raise VaultError(f"Cannot use vault file {self.db_path}: {exc}") from exc

    @contextmanager
    def _write_transaction(self) -> Iterator[sqlite3.Connection]:
        """Keeps other writers out from the start, and is undone on any error."""
        with self._connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
            except BaseException:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
            conn.execute("COMMIT")

    def _derive_keys(self, salt: bytes, key_name: str) -> Tuple[bytes, bytes]:
        # PBKDF2 stretching to prevent brute force
        stretched = hashlib.pbkdf2_hmac("sha256", self.passphrase, salt, iterations=100_000, dklen=32)
        # HKDF domain separation for encryption key and integrity MAC key
        enc_key = HKDF.derive(stretched, salt, key_name.encode("utf-8") + b":enc", 32)
        mac_key = HKDF.derive(stretched, salt, key_name.encode("utf-8") + b":mac", 32)
        return enc_key, mac_key

    def _init_db(self):
        with self._connection() as conn:
            if conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal":
                # Vaults of version 0.1.0 kept recent changes in a second file.
                conn.execute("PRAGMA journal_mode=DELETE").fetchone()
            if conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'vault'").fetchone():
                return
            conn.execute("""
                CREATE TABLE IF NOT EXISTS vault (
                    key TEXT PRIMARY KEY,
                    salt BLOB NOT NULL,
                    ciphertext BLOB NOT NULL,
                    tag BLOB NOT NULL,
                    version INT NOT NULL,
                    updated_at REAL NOT NULL
                )
            """)

    @staticmethod
    def _keystream_xor(data: bytes, key: bytes, nonce: bytes) -> bytes:
        prefix = hashlib.sha256(key + nonce)
        blocks = []
        for counter in range((len(data) + 31) // 32):
            block = prefix.copy()
            block.update(counter.to_bytes(4, "big"))
            blocks.append(block.digest())
        keystream = b"".join(blocks)[:len(data)]
        return (int.from_bytes(data, "big") ^ int.from_bytes(keystream, "big")).to_bytes(len(data), "big")

    def _seal(self, key: str, value: str) -> Tuple[bytes, bytes, bytes]:
        """Returns (salt, nonce + ciphertext, tag), with a fresh salt and nonce on every call."""
        salt = os.urandom(16)
        nonce = os.urandom(16)
        enc_key, mac_key = self._derive_keys(salt, key)
        payload = nonce + self._keystream_xor(value.encode("utf-8"), enc_key, nonce)
        return salt, payload, hmac.new(mac_key, salt + payload, hashlib.sha256).digest()

    def _open(self, key: str, salt: bytes, payload: bytes, tag: bytes, version: int) -> str:
        if version != self.CURRENT_VERSION:
            raise VaultError(f"Entry has unsupported format version {version}")
        if not all(isinstance(part, bytes) for part in (salt, payload, tag)) or len(payload) < 16:
            raise VaultError("Corrupt vault entry")
        enc_key, mac_key = self._derive_keys(salt, key)
        computed_tag = hmac.new(mac_key, salt + payload, hashlib.sha256).digest()
        if not hmac.compare_digest(tag, computed_tag):
            raise VaultError(self.BAD_ENTRY)
        return self._keystream_xor(payload[16:], enc_key, payload[:16]).decode("utf-8")

    def _check_passphrase(self, conn: sqlite3.Connection) -> None:
        """
        Refuses a passphrase that opens none of the oldest entries: a mistyped
        one would otherwise write entries that the right one cannot read.
        """
        if self._passphrase_checked:
            return
        rows = conn.execute(
            "SELECT key, salt, ciphertext, tag, version FROM vault ORDER BY updated_at, key LIMIT 3").fetchall()
        for row in rows:
            try:
                self._open(*row)
                break
            except VaultError:
                continue
        else:
            if rows:
                raise VaultError(self.BAD_ENTRY)
        self._passphrase_checked = bool(rows)

    def set(self, key: str, value: str):
        sealed = self._seal(key, value)
        with self._write_transaction() as conn:
            self._check_passphrase(conn)
            conn.execute(
                """
                INSERT OR REPLACE INTO vault (key, salt, ciphertext, tag, version, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (key, *sealed, self.CURRENT_VERSION, time.time()),
            )

    def get(self, key: str) -> Optional[str]:
        with self._connection() as conn:
            row = conn.execute(
                "SELECT key, salt, ciphertext, tag, version FROM vault WHERE key = ?", (key,)).fetchone()
        return None if row is None else self._open(*row)

    def rekey(self, new_passphrase: str):
        """
        Atomically re-encrypts all vault entries under a new master passphrase.
        When an entry cannot be read, nothing changes. The old passphrase still
        opens copies of the file that were made before.
        """
        new_vault = EncryptedVault.__new__(EncryptedVault)
        new_vault.passphrase = new_passphrase.encode("utf-8")
        with self._write_transaction() as conn:
            rows = conn.execute("SELECT key, salt, ciphertext, tag, version FROM vault").fetchall()
            for row in rows:
                sealed = new_vault._seal(row[0], self._open(*row))
                conn.execute(
                    "UPDATE vault SET salt = ?, ciphertext = ?, tag = ?, updated_at = ? WHERE key = ?",
                    (*sealed, time.time(), row[0]),
                )
        self.passphrase = new_vault.passphrase
        self._passphrase_checked = bool(rows)
        with self._connection() as conn:
            # Drops free pages, where version 0.1.0 left old ciphertexts.
            conn.execute("VACUUM")

    def list_keys(self) -> List[str]:
        with self._connection() as conn:
            self._check_passphrase(conn)
            return [r[0] for r in conn.execute("SELECT key FROM vault ORDER BY key ASC")]
