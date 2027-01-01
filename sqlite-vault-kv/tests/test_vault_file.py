import contextlib
import hashlib
import hmac
import io
import os
import sqlite3
import tempfile
import time
import unittest

from sqlite_vault.cli import main as cli_main
from sqlite_vault.vault import HKDF, EncryptedVault


class FileTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = tmp.name
        self.path = os.path.join(tmp.name, "a.vault")

    def sql(self, statement, args=()):
        conn = sqlite3.connect(self.path)
        try:
            rows = conn.execute(statement, args).fetchall()
            conn.commit()
            return rows
        finally:
            conn.close()

    def raw(self):
        with open(self.path, "rb") as fh:
            return fh.read()

    def run_cli(self, *argv, passphrase="pw"):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli_main(["--db", self.path, "--passphrase", passphrase, *argv])
        return code, out.getvalue(), err.getvalue()


class TestCipher(FileTest):
    def test_hkdf_rfc5869_case_2_and_3(self):
        long = HKDF.derive(bytes(range(0x50)), bytes(range(0x60, 0xB0)), bytes(range(0xB0, 0x100)), 82)
        self.assertEqual(long.hex(), (
            "b11e398dc80327a1c8e7f78c596a49344f012eda2d4efad8a050cc4c19afa97c"
            "59045a99cac7827271cb41c65e590e09da3275600c2f09b8367793a9aca3db71"
            "cc30c58179ec3e87c14c01d5c1f3434f1d87"))
        bare = HKDF.derive(b"\x0b" * 22, b"", b"", 42)
        self.assertEqual(bare.hex(), (
            "8da4e775a563c18f715f802a063c5a31b8a11f5c5ee1879ec3454e5f3c738d2d9d201395faa4b61a96c8"))

    def test_entry_written_by_version_0_1_0(self):
        EncryptedVault(self.path, "old")
        row = [bytes.fromhex(h) for h in (
            "28275325285f2647154b253683b8f6e4",
            "9536c9d3bec7785205b743faf3da66f0d55a63d8a0c057a0b50823a7",
            "f19a8c69a0aeb9650bc9e2dd149db0623c148d219aee1da99878db9de9f51e6f")]
        self.sql("INSERT INTO vault VALUES ('k', ?, ?, ?, 1, 0.0)", row)
        self.assertEqual(EncryptedVault(self.path, "old").get("k"), "secret value")

    def test_entry_matches_the_documented_format(self):
        value = "0123456789" * 10
        EncryptedVault(self.path, "pw").set("name", value)
        salt, payload, tag = self.sql("SELECT salt, ciphertext, tag FROM vault")[0]
        stretched = hashlib.pbkdf2_hmac("sha256", b"pw", salt, 100_000)
        prk = hmac.new(salt, stretched, hashlib.sha256).digest()
        enc = hmac.new(prk, b"name:enc\x01", hashlib.sha256).digest()
        mac = hmac.new(prk, b"name:mac\x01", hashlib.sha256).digest()
        self.assertEqual(tag, hmac.new(mac, salt + payload, hashlib.sha256).digest())
        stream = b"".join(hashlib.sha256(enc + payload[:16] + bytes([0, 0, 0, i])).digest() for i in range(4))
        self.assertEqual(bytes(a ^ b for a, b in zip(payload[16:], stream)).decode(), value)

    def test_salt_and_nonce_are_never_reused(self):
        v = EncryptedVault(self.path, "pw")
        seen = set()
        for _ in range(4):
            v.set("k", "same value")
            salt, payload = self.sql("SELECT salt, ciphertext FROM vault")[0]
            seen.update((salt, payload[:16], payload[16:]))
        self.assertEqual(len(seen), 12)

    def test_large_value(self):
        v = EncryptedVault(self.path, "pw")
        start = time.perf_counter()
        v.set("big", "x" * 3_000_000)
        self.assertEqual(v.get("big"), "x" * 3_000_000)
        self.assertLess(time.perf_counter() - start, 5)

    def test_values_of_every_length_and_script(self):
        v = EncryptedVault(self.path, "pw")
        for value in ("", "\x00", "\x00\x00a", "비밀 번호", "a" * 31, "a" * 32, "a" * 33):
            v.set("k", value)
            self.assertEqual(v.get("k"), value)


class TestTampering(FileTest):
    def test_any_changed_part_is_refused(self):
        EncryptedVault(self.path, "pw").set("k", "value")
        good = self.sql("SELECT salt, ciphertext, tag, version FROM vault")[0]
        for i in range(3):
            for position in (0, -1):
                part = bytearray(good[i])
                part[position] ^= 1
                row = list(good)
                row[i] = bytes(part)
                self.check_refused(row)
        self.check_refused([good[0], good[1][:15], good[2], 1])
        self.check_refused([good[0], good[1], good[2].hex(), 1])
        self.check_refused([good[0], good[1], good[2], 2])

    def check_refused(self, row):
        self.sql("UPDATE vault SET salt = ?, ciphertext = ?, tag = ?, version = ?", row)
        with self.assertRaises(ValueError):
            EncryptedVault(self.path, "pw").get("k")

    def test_entries_cannot_be_swapped(self):
        v = EncryptedVault(self.path, "pw")
        v.set("a", "1")
        v.set("b", "2")
        self.sql("UPDATE vault SET key = CASE key WHEN 'a' THEN 'b ' ELSE 'a' END")
        with self.assertRaises(ValueError):
            v.get("a")


class TestPassphrase(FileTest):
    def test_wrong_passphrase_cannot_write_or_list(self):
        EncryptedVault(self.path, "right").set("k", "value")
        typo = EncryptedVault(self.path, "rihgt")
        with self.assertRaises(ValueError):
            typo.set("k", "other")
        with self.assertRaises(ValueError):
            typo.set("new", "other")
        with self.assertRaises(ValueError):
            typo.list_keys()
        self.assertEqual(EncryptedVault(self.path, "right").get("k"), "value")

    def test_rekey_that_fails_changes_nothing(self):
        v = EncryptedVault(self.path, "old")
        v.set("a", "1")
        v.set("b", "2")
        row = self.sql("SELECT tag FROM vault WHERE key = 'b'")[0]
        self.sql("UPDATE vault SET tag = ? WHERE key = 'b'", (bytes(32),))
        before = self.sql("SELECT * FROM vault")
        with self.assertRaises(ValueError):
            v.rekey("new")
        self.assertEqual(self.sql("SELECT * FROM vault"), before)
        self.sql("UPDATE vault SET tag = ? WHERE key = 'b'", row)
        # A failure while writing must leave the object on the old passphrase too.
        self.sql("CREATE TRIGGER stop BEFORE UPDATE ON vault WHEN OLD.key = 'b' BEGIN SELECT RAISE(ABORT, 'x'); END")
        with self.assertRaises(Exception):
            v.rekey("new")
        self.assertEqual((v.get("a"), v.get("b")), ("1", "2"))

    def test_old_ciphertexts_are_gone_from_the_file(self):
        v = EncryptedVault(self.path, "old")
        stale = []
        for text in ("x" * 9000, "short"):
            v.set("k", text)
            stale.append(self.sql("SELECT ciphertext FROM vault")[0][0])
        v.rekey("new")
        for payload in stale:
            # Short pieces, as the file splits long values over several pages.
            pieces = [payload[i:i + 16] for i in range(0, len(payload) - 15, 400)]
            self.assertEqual([p for p in pieces if p in self.raw()], [])
        self.assertEqual(EncryptedVault(self.path, "new").get("k"), "short")


class TestFile(FileTest):
    def test_vault_is_one_file(self):
        v = EncryptedVault(self.path, "pw")
        reader = sqlite3.connect(self.path)
        try:
            reader.execute("SELECT * FROM vault").fetchall()
            v.set("k", "value")
            self.assertEqual(os.listdir(self.folder), ["a.vault"])
        finally:
            reader.close()

    def test_wal_vault_is_converted(self):
        EncryptedVault(self.path, "pw").set("k", "value")
        self.assertEqual(self.sql("PRAGMA journal_mode=WAL"), [("wal",)])
        self.assertEqual(EncryptedVault(self.path, "pw").get("k"), "value")
        self.assertEqual(self.sql("PRAGMA journal_mode"), [("delete",)])

    def test_cli(self):
        code, out, err = self.run_cli("get", "K")
        self.assertEqual((code, out), (2, ""))
        self.assertFalse(os.path.exists(self.path))
        self.assertEqual(self.run_cli("set", "K", "v 1")[:2], (0, "Stored key 'K'.\n"))
        self.assertEqual(self.run_cli("get", "K")[:2], (0, "v 1\n"))
        self.assertEqual(self.run_cli("list")[:2], (0, "K\n"))
        self.assertEqual(self.run_cli("get", "missing")[0], 1)
        for argv in (("get", "K"), ("set", "K", "x"), ("list",)):
            code, out, err = self.run_cli(*argv, passphrase="wrong")
            self.assertEqual((code, out), (2, ""))
            self.assertIn("invalid passphrase", err)
        with open(self.path, "wb") as fh:
            fh.write(b"not a database" * 100)
        code, _, err = self.run_cli("list")
        self.assertEqual(code, 2)
        self.assertTrue(err.startswith("error: Cannot use vault file"))


if __name__ == "__main__":
    unittest.main()
