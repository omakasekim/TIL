"""Unit tests for Masters-Y1 Module 13: SDN OpenFlow & P4 Match-Action."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("m13_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestSDNMatchAction(unittest.TestCase):
    def test_tss_matches_linear_priority_semantics_exactly(self) -> None:
        rules, _ = poc.generate_ruleset(200, seed=11)
        lin = poc.LinearFlowTable(rules)
        tss = poc.TupleSpaceTable(rules)
        for r in rules[:40]:
            pkt = poc.Packet(r.src_ip, r.dst_ip, r.proto, 80)
            a1, _ = lin.lookup(pkt)
            a2, _ = tss.lookup(pkt)
            self.assertEqual(a1, a2)

    def test_lpm_trie_selects_most_specific_prefix(self) -> None:
        trie = poc.LPMTrie()
        ip_10 = 0x0A000000        # 10.0.0.0/8
        ip_10_1 = 0x0A010000      # 10.1.0.0/16
        ip_10_1_2 = 0x0A010205    # 10.1.2.5/32
        trie.insert(ip_10, 8, "PORT_1")
        trie.insert(ip_10_1, 16, "PORT_2")
        trie.insert(ip_10_1_2, 32, "PORT_3")

        self.assertEqual(trie.lookup(0x0A010205)[0], "PORT_3")
        self.assertEqual(trie.lookup(0x0A010999)[0], "PORT_2")
        self.assertEqual(trie.lookup(0x0A090999)[0], "PORT_1")
        self.assertEqual(trie.lookup(0x0B000001)[0], "DROP")

    def test_tss_lookup_is_independent_of_table_size(self) -> None:
        r64, _ = poc.generate_ruleset(64, seed=5)
        r2048, _ = poc.generate_ruleset(2048, seed=5)
        pkt = poc.Packet(0xC0A80101, 0x08080808, 6, 443)
        _, ops64 = poc.TupleSpaceTable(r64).lookup(pkt)
        _, ops2048 = poc.TupleSpaceTable(r2048).lookup(pkt)
        self.assertEqual(ops64, ops2048)


if __name__ == "__main__":
    unittest.main()
