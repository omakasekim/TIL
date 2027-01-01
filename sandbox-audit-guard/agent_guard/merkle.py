import hashlib
import re
from typing import List, Tuple


class MerkleTree:
    """
    Cryptographic Merkle Tree for verifiable, tamper-evident audit logs.
    Enables logarithmic O(log N) inclusion proofs for tool-call records.

    Hashing follows RFC 6962: leaves and inner nodes get different prefixes, so
    an inner node cannot be passed off as a record, and a node without a
    neighbour moves up as it is, so that repeating the last record changes the
    root. A leaf given as 64 hexadecimal digits stands for those 32 bytes, any
    other text for its SHA-256 digest.
    """

    def __init__(self, leaf_hashes: List[str]):
        if not leaf_hashes:
            raise ValueError("Cannot construct Merkle tree with empty leaves.")
        self.leaves = [self._hash_leaf(self._leaf_data(h)) for h in leaf_hashes]
        self.levels = self._build_levels(self.leaves)

    @staticmethod
    def _leaf_data(leaf: str) -> bytes:
        if re.fullmatch(r"[0-9a-fA-F]{64}", leaf):
            return bytes.fromhex(leaf)
        return hashlib.sha256(leaf.encode("utf-8")).digest()

    @staticmethod
    def _hash_leaf(data: bytes) -> bytes:
        return hashlib.sha256(b"\x00" + data).digest()

    @staticmethod
    def _hash_pair(left: bytes, right: bytes) -> bytes:
        return hashlib.sha256(b"\x01" + left + right).digest()

    @classmethod
    def _build_levels(cls, leaves: List[bytes]) -> List[List[bytes]]:
        levels = [leaves]
        while len(levels[-1]) > 1:
            current = levels[-1]
            next_level = [cls._hash_pair(current[i], current[i + 1]) for i in range(0, len(current) - 1, 2)]
            if len(current) % 2 == 1:
                next_level.append(current[-1])
            levels.append(next_level)
        return levels

    @property
    def root(self) -> str:
        return self.levels[-1][0].hex()

    def generate_proof(self, leaf_index: int) -> List[Tuple[str, str]]:
        """Generates audit path for leaf at leaf_index. Returns list of (direction, hash_hex)."""
        if leaf_index < 0 or leaf_index >= len(self.leaves):
            raise IndexError("Leaf index out of bounds.")
        proof = []
        idx = leaf_index
        for level in self.levels[:-1]:
            is_right = (idx % 2 == 1)
            sibling_idx = idx - 1 if is_right else idx + 1
            if sibling_idx < len(level):
                proof.append(("left" if is_right else "right", level[sibling_idx].hex()))
            idx //= 2
        return proof

    @classmethod
    def verify_proof(cls, leaf_hash_hex: str, proof: List[Tuple[str, str]], expected_root_hex: str) -> bool:
        """Checks an audit path for a leaf given as in the constructor. Malformed proofs are not valid."""
        curr = cls._hash_leaf(cls._leaf_data(leaf_hash_hex))
        for direction, sibling_hex in proof:
            if direction not in ("left", "right") or not re.fullmatch(r"[0-9a-fA-F]{64}", sibling_hex):
                return False
            sibling = bytes.fromhex(sibling_hex)
            if direction == "left":
                curr = cls._hash_pair(sibling, curr)
            else:
                curr = cls._hash_pair(curr, sibling)
        return curr.hex() == expected_root_hex.lower()
