# sqlite-vault-kv

Lightweight encrypted key-value store backed by SQLite, PBKDF2, and HMAC authentication.

## Overview

`sqlite-vault-kv` provides a secure, single-file embedded key-value vault. Every value stored in the database is protected with an independent random 16-byte cryptographic salt, 100,000 iterations of PBKDF2 key derivation, stream encryption, and constant-time HMAC-SHA256 authentication.

It avoids third-party C dependencies by using Python's standard `sqlite3`, `hashlib`, and `hmac` libraries.

## Security Architecture

1. Key Derivation: Master passphrase + unique 16-byte random salt -> PBKDF2-HMAC-SHA256 (100,000 rounds) -> 32 bytes -> HKDF-SHA256 (RFC 5869), with the name of the entry in the `info` field, so that values cannot be swapped between names:
   - `name:enc`: Encryption key.
   - `name:mac`: HMAC integrity key.
2. Stream Keystream: Counter-mode SHA-256 stream cipher, `SHA-256(key + nonce + counter)` with a random 16-byte nonce for every write, XORed with plaintext bytes.
3. Authenticated Integrity: HMAC-SHA256 computed over `salt + nonce + ciphertext`. A modified value or an incorrect passphrase triggers an integrity failure, and an incorrect passphrase cannot write to a vault either.

What it does not hide or detect: the names of the entries, the lengths of the values and the times of change are stored in the clear; deleting an entry or putting back an older copy of it is not noticed. The cipher is built from SHA-256 because the standard library has no AES; for high-value secrets prefer a reviewed encryption library.

## Features

- Single-File Persistence: Uses one local SQLite database file, making backups and synchronization trivial. Replaced values are overwritten in the file.
- Per-Key Salt Isolation: Each record possesses a unique cryptographic salt, preventing rainbow table attacks.
- Constant-Time Verification: Compares authentication tags using `hmac.compare_digest` to mitigate timing attacks.
- Zero Dependencies: Pure Python standard library implementation.

## Installation

```bash
git clone https://gitlab.com/jk9576/sqlite-vault-kv.git
cd sqlite-vault-kv
pip install -e .
```

## CLI Usage

### Store Secret

```bash
vault-kv --db secrets.vault --passphrase "master-key" set GITHUB_TOKEN "ghp_1234567890abcdef"
```

### Retrieve Secret

```bash
vault-kv --db secrets.vault --passphrase "master-key" get GITHUB_TOKEN
```

### List Keys

```bash
vault-kv --db secrets.vault --passphrase "master-key" list
```

Exit status: 0, 1 when `get` does not find the key, 2 for a wrong passphrase, changed data or a file that is missing or not a vault. Other users of the computer can see the passphrase in the process list while the command runs, and the shell may keep it in its history; use the Python API where that matters.

## Python API Usage

```python
from sqlite_vault.vault import EncryptedVault

vault = EncryptedVault("app_secrets.db", "user-master-passphrase")
vault.set("database_url", "postgres://user:pass@localhost:5432/prod")

val = vault.get("database_url")
print(f"Retrieved: {val}")

vault.rekey("new-passphrase")  # all entries or none
```

## Running Tests

```bash
python3 -W error -m unittest discover tests
```

## License

MIT License. See LICENSE for details.
