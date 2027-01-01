import ipaddress
import socket
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

@dataclass
class PatriciaNode:
    bit_prefix: str  # Compressed binary bitstring (e.g. "1100000010101000")
    value: Optional[Any] = None
    is_terminal: bool = False
    children: Dict[str, "PatriciaNode"] = None

    def __post_init__(self):
        if self.children is None:
            self.children = {}

class PatriciaTrie:
    """
    Practical Algorithm to Retrieve Information Coded in Alphanumeric (Patricia Trie).
    Implements radix path compression for high-throughput longest prefix matching (LPM)
    across both IPv4 (32-bit) and IPv6 (128-bit) routing tables,
    plus route aggregation (CIDR supernetting). Each address family has a tree
    of its own, so an IPv4 rule never matches an IPv6 address.
    """
    def __init__(self):
        self.root = PatriciaNode(bit_prefix="")  # IPv4
        self.root_v6 = PatriciaNode(bit_prefix="")

    def _root(self, max_bits: int) -> PatriciaNode:
        return self.root if max_bits == 32 else self.root_v6

    @staticmethod
    def ip_to_bitstring(ip_str: str) -> Tuple[str, int]:
        """Converts an IPv4 or IPv6 address to its full bit representation.
        Raises ValueError if it is neither."""
        family = socket.AF_INET6 if ":" in ip_str else socket.AF_INET
        try:
            raw = socket.inet_pton(family, ip_str)
        except OSError as exc:
            raise ValueError(f"invalid IP address {ip_str!r}") from exc
        return "".join(f"{b:08b}" for b in raw), len(raw) * 8

    def insert(self, cidr: str, value: Any = True):
        """Adds a rule, or replaces the value of an equal one. Address bits after
        the prefix length are ignored. Raises ValueError for an invalid CIDR."""
        ip_str, slash, p_len_str = cidr.partition("/")
        full_bits, max_bits = self.ip_to_bitstring(ip_str)
        p_len = max_bits
        if slash:
            if not (p_len_str.isascii() and p_len_str.isdigit()) or int(p_len_str) > max_bits:
                raise ValueError(f"invalid prefix length in {cidr!r} (0 to {max_bits})")
            p_len = int(p_len_str)
        self._insert_bits(self._root(max_bits), full_bits[:p_len], value)

    def _insert_bits(self, node: PatriciaNode, bits: str, value: Any):
        if not bits:
            node.value = value
            node.is_terminal = True
            return

        first_bit = bits[0]
        if first_bit not in node.children:
            node.children[first_bit] = PatriciaNode(bit_prefix=bits, value=value, is_terminal=True)
            return

        child = node.children[first_bit]
        # Calculate common prefix length between child.bit_prefix and bits
        common_len = 0
        min_len = min(len(child.bit_prefix), len(bits))
        while common_len < min_len and child.bit_prefix[common_len] == bits[common_len]:
            common_len += 1

        if common_len == len(child.bit_prefix):
            # Recurse into child
            self._insert_bits(child, bits[common_len:], value)
        else:
            # Split child node
            split_prefix = child.bit_prefix[:common_len]
            child_remaining_prefix = child.bit_prefix[common_len:]
            new_remaining_bits = bits[common_len:]

            split_node = PatriciaNode(bit_prefix=split_prefix)
            node.children[first_bit] = split_node

            # Re-attach child under split_node
            child.bit_prefix = child_remaining_prefix
            split_node.children[child_remaining_prefix[0]] = child

            if new_remaining_bits:
                split_node.children[new_remaining_bits[0]] = PatriciaNode(
                    bit_prefix=new_remaining_bits, value=value, is_terminal=True
                )
            else:
                split_node.value = value
                split_node.is_terminal = True

    def find_longest_prefix(self, ip_str: str) -> Optional[Any]:
        full_bits, max_bits = self.ip_to_bitstring(ip_str)
        curr = self._root(max_bits)
        last_match = curr.value if curr.is_terminal else None
        offset = 0

        while offset < len(full_bits):
            bit = full_bits[offset]
            if bit not in curr.children:
                break
            child = curr.children[bit]
            edge_len = len(child.bit_prefix)
            if full_bits[offset:offset + edge_len] != child.bit_prefix:
                break
            offset += edge_len
            curr = child
            if curr.is_terminal:
                last_match = curr.value

        return last_match

    @classmethod
    def aggregate_routes(cls, cidrs: List[str]) -> List[str]:
        """Performs route summarization / supernetting across adjacent subnets.
        Returns the IPv4 networks first, then the IPv6 ones."""
        nets = [ipaddress.ip_network(c, strict=False) for c in cidrs]
        return [str(net) for version in (4, 6)
                for net in ipaddress.collapse_addresses(n for n in nets if n.version == version)]

RadixTrie = PatriciaTrie
