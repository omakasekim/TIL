"""Unit tests for GlusterFS in the Kernel (glfs.ko) PoC."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location("r03_poc", Path(__file__).parent / "poc.py")
assert _SPEC and _SPEC.loader
poc = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = poc
_SPEC.loader.exec_module(poc)


class TestGlusterKernelPoC(unittest.TestCase):
    def test_dht_hash_deterministic_and_linkto_preserves_route(self) -> None:
        self.assertEqual(poc.gf_dm_hashfn("model.bin"), poc.gf_dm_hashfn("model.bin"))
        router = poc.DhtRouter(["brick-0", "brick-1", "brick-2"])
        files = {f"f_{i}.dat": router.route(f"f_{i}.dat") for i in range(40)}
        router.add_subvolume_with_linkto("brick-3", files)
        for fname, orig in files.items():
            self.assertEqual(router.route(fname), orig)

    def test_ec_4plus2_recovers_any_2_missing_bricks_and_rejects_version_mismatch(self) -> None:
        ec = poc.Ec4Plus2()
        msg = b"GlusterFS in-kernel EC 4+2 erasure coding verification payload!"
        frags = ec.encode(msg, version=7)
        # Drop 2 data bricks (0 and 2), recover using remaining 2 data + 2 parity
        recovered = ec.decode([frags[1], frags[3], frags[4], frags[5]], len(msg))
        self.assertEqual(recovered, msg)
        # Corrupt version on one of 4 fragments -> must reject
        bad = [frags[1], frags[3], frags[4], poc.EcFragment(5, version=6, data=frags[5].data)]
        with self.assertRaises(ValueError):
            ec.decode(bad, len(msg))

    def test_onc_rpc_and_gfx_open_rsp_wire_order(self) -> None:
        rsp = poc.encode_gfx_open_rsp(0, 0, {"gfid": "1234", "fops-version": "400"}, fd=42)
        frame = poc.encode_rpc_record(rsp, last_fragment=True)
        last, payload = poc.decode_rpc_record(frame)
        self.assertTrue(last)
        op_ret, op_errno, xdata, fd = poc.decode_gfx_open_rsp(payload)
        self.assertEqual((op_ret, op_errno, fd), (0, 0, 42))
        self.assertEqual(xdata["fops-version"], "400")

    def test_afr_finodelk_has_zero_divergence(self) -> None:
        self.assertEqual(poc.run_afr_concurrency_experiment(use_finodelk=True, rounds=40), 0)

    def test_second_rebalance_drops_stale_linkto_stubs(self) -> None:
        names = [f"file_{i}" for i in range(300)]
        router = poc.DhtRouter(["brick-0", "brick-1"])
        placed = {n: router.route(n) for n in names}
        router.add_subvolume_with_linkto("brick-2", placed)
        # Rebalance moves every file to its hashed brick, then a fourth brick joins
        placed = {n: poc.DhtRouter(["brick-0", "brick-1", "brick-2"]).route(n) for n in names}
        router.add_subvolume_with_linkto("brick-3", placed)
        self.assertEqual({n: router.route(n) for n in names}, placed)


if __name__ == "__main__":
    unittest.main()
