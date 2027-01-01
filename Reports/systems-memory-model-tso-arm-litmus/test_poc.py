"""Unit tests for PhD-Y2: Weak Memory Models (SC vs x86-TSO vs ARMv8)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("sys_memmodel_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestWeakMemoryModels(unittest.TestCase):
    def test_store_buffering_allowed_on_tso_forbidden_on_sc_and_fenced_tso(self) -> None:
        sb = poc.litmus_sb(fenced=False)
        sb_f = poc.litmus_sb(fenced=True)
        target = {"r0": 0, "r1": 0}

        sc_out, _ = poc.explore_sc(sb)
        tso_out, _ = poc.explore_tso(sb)
        tso_f_out, _ = poc.explore_tso(sb_f)

        self.assertFalse(poc.has_outcome(sc_out, target))
        self.assertTrue(poc.has_outcome(tso_out, target))
        self.assertFalse(poc.has_outcome(tso_f_out, target))

    def test_message_passing_and_load_buffering_distinguish_tso_from_arm(self) -> None:
        mp = poc.litmus_mp(fenced=False)
        mp_f = poc.litmus_mp(fenced=True)
        mp_weak = {"r0": 1, "r1": 0}

        tso_mp, _ = poc.explore_tso(mp)
        arm_mp, _ = poc.explore_arm_relaxed(mp)
        arm_mp_f, _ = poc.explore_arm_relaxed(mp_f)

        self.assertFalse(poc.has_outcome(tso_mp, mp_weak))
        self.assertTrue(poc.has_outcome(arm_mp, mp_weak))
        self.assertFalse(poc.has_outcome(arm_mp_f, mp_weak))

        lb = poc.litmus_lb(fenced=False)
        lb_weak = {"r0": 1, "r1": 1}
        tso_lb, _ = poc.explore_tso(lb)
        arm_lb, _ = poc.explore_arm_relaxed(lb)
        self.assertFalse(poc.has_outcome(tso_lb, lb_weak))
        self.assertTrue(poc.has_outcome(arm_lb, lb_weak))

    def test_iriw_non_mca_observable_on_arm_forbidden_on_tso(self) -> None:
        iriw = poc.litmus_iriw(fenced=False)
        weak = {"r0": 1, "r1": 0, "r2": 1, "r3": 0}
        tso_out, _ = poc.explore_tso(iriw)
        arm_out, _ = poc.explore_arm_relaxed(iriw)
        self.assertFalse(poc.has_outcome(tso_out, weak))
        self.assertTrue(poc.has_outcome(arm_out, weak))

    def test_same_address_stores_are_never_seen_in_reverse(self) -> None:
        # CoRR: once a thread reads the newer store, it cannot read the older one again.
        prog = (
            (poc.Inst("ST", "x", 1), poc.Inst("ST", "x", 2)),
            (poc.Inst("LD", "x", reg="r0"), poc.Inst("LD", "x", reg="r1")),
        )
        for explore in (poc.explore_sc, poc.explore_tso, poc.explore_arm_relaxed):
            outcomes, _ = explore(prog)
            self.assertFalse(poc.has_outcome(outcomes, {"r0": 2, "r1": 1}), explore.__name__)
            self.assertEqual(len(outcomes), 6, explore.__name__)

    def test_two_readers_agree_on_the_order_of_two_writers(self) -> None:
        prog = (
            (poc.Inst("ST", "x", 1),),
            (poc.Inst("ST", "x", 2),),
            (poc.Inst("LD", "x", reg="r0"), poc.Inst("LD", "x", reg="r1")),
            (poc.Inst("LD", "x", reg="r2"), poc.Inst("LD", "x", reg="r3")),
        )
        for explore in (poc.explore_sc, poc.explore_tso, poc.explore_arm_relaxed):
            outcomes, _ = explore(prog)
            weak = {"r0": 1, "r1": 2, "r2": 2, "r3": 1}
            self.assertFalse(poc.has_outcome(outcomes, weak), explore.__name__)


if __name__ == "__main__":
    unittest.main()
