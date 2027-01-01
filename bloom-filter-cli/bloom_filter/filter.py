import hashlib
import math
import os
import secrets
import shutil
import struct
import zlib
from typing import Dict, List, Union

Item = Union[str, bytes]

# Binary file layout (all integers big-endian):
#   magic "CBF1" | version u8 | k u8 | reserved u16 | m u64 | capacity u64 |
#   fp_rate f64 | count u64 | counters ((m + 1) // 2 bytes) | crc32 u32
MAGIC = b"CBF1"
FORMAT_VERSION = 1
_HEADER = struct.Struct(">4sBBHQQdQ")
_CRC = struct.Struct(">I")
MAX_COUNTERS = 1 << 31  # 1 GiB of nibble counters
MAX_HASHES = 255
MAX_U64 = (1 << 64) - 1  # largest capacity and count that the header can hold
COUNTER_MAX = 15


# Per-byte lookup tables: how many of the two nibbles are non-zero / saturated.
_NONZERO_TABLE = bytes(((b & 0x0F) != 0) + ((b >> 4) != 0) for b in range(256))
_SATURATED_TABLE = bytes(((b & 0x0F) == COUNTER_MAX) + ((b >> 4) == COUNTER_MAX) for b in range(256))


class BloomFormatError(ValueError):
    """Raised when serialized filter data is malformed or corrupt."""


class CountingBloomFilter:
    """
    Counting Bloom Filter with 4-bit nibble counters supporting deletion,
    Kirsch-Mitzenmacher double-hashing, and saturation protection at 15.
    """
    def __init__(self, capacity: int = 10_000, false_positive_rate: float = 0.01):
        if isinstance(capacity, bool) or not isinstance(capacity, int) or capacity < 1:
            raise ValueError("capacity must be a positive integer")
        if capacity > MAX_U64:
            raise ValueError(f"capacity must not exceed {MAX_U64}")
        if not isinstance(false_positive_rate, (int, float)) or isinstance(false_positive_rate, bool):
            raise ValueError("false_positive_rate must be a number")
        if not (0.0 < false_positive_rate < 1.0) or not math.isfinite(false_positive_rate):
            raise ValueError("false_positive_rate must be strictly between 0 and 1")
        self.capacity = capacity
        self.fp_rate = float(false_positive_rate)
        # Optimal counter count m = -(n * ln(p)) / (ln(2)^2)
        m = math.ceil(-1.0 * (capacity * math.log(self.fp_rate)) / (math.log(2) ** 2))
        self.m = max(64, m)
        if self.m > MAX_COUNTERS:
            raise ValueError(f"filter would need {self.m} counters; the limit is {MAX_COUNTERS}")
        # Optimal hash count k = (m/n) * ln(2), rounded to the nearest integer
        self.k = min(MAX_HASHES, max(1, round((self.m / capacity) * math.log(2))))
        # 4-bit counters: 2 counters per byte
        self.byte_count = (self.m + 1) // 2
        self.storage = bytearray(self.byte_count)
        self.count = 0

    # ----------------------------------------------------------- counters

    def _get_counter(self, idx: int) -> int:
        byte_idx = idx // 2
        is_high = (idx % 2 == 1)
        b = self.storage[byte_idx]
        return (b >> 4) & 0x0F if is_high else (b & 0x0F)

    def _set_counter(self, idx: int, val: int):
        byte_idx = idx // 2
        is_high = (idx % 2 == 1)
        val = min(COUNTER_MAX, max(0, val))
        b = self.storage[byte_idx]
        if is_high:
            self.storage[byte_idx] = (b & 0x0F) | (val << 4)
        else:
            self.storage[byte_idx] = (b & 0xF0) | val

    @staticmethod
    def _encode(item: Item) -> bytes:
        if isinstance(item, str):
            return item.encode("utf-8", errors="surrogatepass")
        if isinstance(item, (bytes, bytearray, memoryview)):
            return bytes(item)
        raise TypeError(f"items must be str or bytes, not {type(item).__name__}")

    def _hash_indices(self, item: Item) -> List[int]:
        # Kirsch-Mitzenmacher optimization: g_i(x) = h1(x) + i * h2(x) mod m
        h = hashlib.sha256(self._encode(item)).digest()
        h1 = int.from_bytes(h[:8], "big")
        # Map h2 into [1, m - 1] so the probe sequence never degenerates
        # into k copies of the same counter.
        h2 = 1 + int.from_bytes(h[8:16], "big") % (self.m - 1)
        return [(h1 + i * h2) % self.m for i in range(self.k)]

    # ------------------------------------------------------------ set ops

    def add(self, item: Item):
        indices = self._hash_indices(item)
        for idx in indices:
            c = self._get_counter(idx)
            if c < COUNTER_MAX:  # Saturate at 15
                self._set_counter(idx, c + 1)
        self.count += 1

    def contains(self, item: Item) -> bool:
        indices = self._hash_indices(item)
        for idx in indices:
            if self._get_counter(idx) == 0:
                return False
        return True

    __contains__ = contains

    def __len__(self) -> int:
        return self.count

    def remove(self, item: Item) -> bool:
        """Removes an item by decrementing its counters."""
        if not self.contains(item):
            return False
        indices = self._hash_indices(item)
        for idx in indices:
            c = self._get_counter(idx)
            if 0 < c < COUNTER_MAX:  # Do not decrement saturated counters
                self._set_counter(idx, c - 1)
        self.count = max(0, self.count - 1)
        return True

    def merge(self, other: "CountingBloomFilter") -> "CountingBloomFilter":
        """Returns a new filter holding the union of both filters.

        Counters are added and saturate at 15. Both filters must share the
        same counter count and hash count.
        """
        if not isinstance(other, CountingBloomFilter):
            raise TypeError("can only merge with another CountingBloomFilter")
        if (self.m, self.k) != (other.m, other.k):
            raise ValueError(
                f"incompatible filters: m={self.m}, k={self.k} vs m={other.m}, k={other.k}")
        merged = self._blank_copy()
        merged.count = self.count + other.count
        a, b, out = self.storage, other.storage, merged.storage
        for i in range(self.byte_count):
            lo = min(COUNTER_MAX, (a[i] & 0x0F) + (b[i] & 0x0F))
            hi = min(COUNTER_MAX, (a[i] >> 4) + (b[i] >> 4))
            out[i] = (hi << 4) | lo
        return merged

    def _blank_copy(self) -> "CountingBloomFilter":
        new = CountingBloomFilter.__new__(CountingBloomFilter)
        new.capacity = self.capacity
        new.fp_rate = self.fp_rate
        new.m = self.m
        new.k = self.k
        new.byte_count = self.byte_count
        new.storage = bytearray(self.byte_count)
        new.count = 0
        return new

    # --------------------------------------------------------- statistics

    def theoretical_fp_rate(self) -> float:
        """Computes instantaneous false positive probability based on current occupancy:
        the chance that k random counters are all non-zero. Adding an item again
        does not change it."""
        return (self.nonzero_counters() / self.m) ** self.k

    def nonzero_counters(self) -> int:
        return sum(bytes(self.storage).translate(_NONZERO_TABLE))

    def saturated_counters(self) -> int:
        return sum(bytes(self.storage).translate(_SATURATED_TABLE))

    def estimated_cardinality(self) -> float:
        """Swamidass-Baldi estimate of distinct items: -(m/k) * ln(1 - X/m),
        where X is the number of non-zero counters. Returns inf when every
        counter is non-zero."""
        x = self.nonzero_counters()
        if x >= self.m:
            return math.inf
        return -(self.m / self.k) * math.log(1.0 - x / self.m)

    def stats(self) -> Dict[str, object]:
        nonzero = self.nonzero_counters()
        estimate = self.estimated_cardinality()
        return {
            "capacity": self.capacity,
            "target_fp_rate": self.fp_rate,
            "counters": self.m,
            "hash_functions": self.k,
            "memory_bytes": self.byte_count,
            "items_added": self.count,
            "fill_ratio": nonzero / self.m,
            "saturated_counters": self.saturated_counters(),
            "estimated_cardinality": None if math.isinf(estimate) else round(estimate, 2),
            "theoretical_fp_rate": self.theoretical_fp_rate(),
        }

    # ------------------------------------------------------ serialization

    def to_bytes(self) -> bytes:
        header = _HEADER.pack(MAGIC, FORMAT_VERSION, self.k, 0, self.m,
                              self.capacity, self.fp_rate, min(self.count, MAX_U64))
        body = header + bytes(self.storage)
        return body + _CRC.pack(zlib.crc32(body) & 0xFFFFFFFF)

    @classmethod
    def from_bytes(cls, data: bytes) -> "CountingBloomFilter":
        data = bytes(data)
        if len(data) < _HEADER.size + _CRC.size:
            raise BloomFormatError("data too short for a filter header")
        magic, version, k, reserved, m, capacity, fp_rate, count = _HEADER.unpack_from(data, 0)
        if magic != MAGIC:
            raise BloomFormatError("not a counting Bloom filter file (bad magic)")
        if version != FORMAT_VERSION:
            raise BloomFormatError(f"unsupported format version {version}")
        if reserved != 0:
            raise BloomFormatError("reserved header field is not zero")
        if not 2 <= m <= MAX_COUNTERS:
            raise BloomFormatError(f"counter count {m} out of range")
        if k < 1:
            raise BloomFormatError("hash count must be at least 1")
        if capacity < 1:
            raise BloomFormatError("capacity must be at least 1")
        if not (math.isfinite(fp_rate) and 0.0 < fp_rate < 1.0):
            raise BloomFormatError("stored false positive rate is out of range")
        byte_count = (m + 1) // 2
        expected = _HEADER.size + byte_count + _CRC.size
        if len(data) != expected:
            raise BloomFormatError(f"expected {expected} bytes, got {len(data)}")
        body = data[:-_CRC.size]
        (crc,) = _CRC.unpack_from(data, len(body))
        if zlib.crc32(body) & 0xFFFFFFFF != crc:
            raise BloomFormatError("checksum mismatch (file is corrupt)")
        storage = bytearray(body[_HEADER.size:])
        if m % 2 == 1 and storage[-1] >> 4:
            raise BloomFormatError("padding counter is not zero")

        bf = cls.__new__(cls)
        bf.capacity = capacity
        bf.fp_rate = fp_rate
        bf.m = m
        bf.k = k
        bf.byte_count = byte_count
        bf.storage = storage
        bf.count = count
        return bf

    def save(self, path: str) -> None:
        """Atomically writes the filter to path. A symbolic link is followed, and
        a file that exists keeps its permissions."""
        target = os.path.realpath(path)
        tmp = os.path.join(os.path.dirname(target), f".bloom-{secrets.token_hex(8)}")
        try:
            with open(tmp, "xb") as fh:
                fh.write(self.to_bytes())
            if os.path.exists(target):
                shutil.copymode(target, tmp)
            os.replace(tmp, target)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise

    @classmethod
    def load(cls, path: str) -> "CountingBloomFilter":
        limit = _HEADER.size + (MAX_COUNTERS + 1) // 2 + _CRC.size
        with open(path, "rb") as fh:
            data = fh.read(limit + 1)
        if len(data) > limit:
            raise BloomFormatError("file is larger than any valid filter")
        return cls.from_bytes(data)


BloomFilter = CountingBloomFilter
