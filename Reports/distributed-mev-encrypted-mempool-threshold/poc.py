#!/usr/bin/env python3
"""MEV-Resistant Threshold-Encrypted Mempool (Shamir Sharing + Blind Ordering).

Implements:
1. Finite-field Shamir (t, n) threshold secret sharing over prime P = 2^61 - 1
   with exact Lagrange interpolation at x = 0 and hash-based share commitment
   verification to detect Byzantine decryption shares. A trusted dealer makes the
   epoch key; no distributed key generation is run.
2. Epoch threshold encryption of user swap transactions (XOR keystream derived
   via SHA-256(epoch_key || tx_nonce)) so block proposers order ciphertexts
   blindly without seeing trade direction or slippage limits.
3. Constant-Product AMM (x * y = k) simulator comparing:
   - Plaintext Mempool: adversarial builder inserts front-run + back-run sandwich
     around every victim swap, extracting Maximal Extractable Value (MEV).
   - Threshold-Encrypted Mempool: the same builder gets only ciphertexts and must
     fix the order before the committee releases t shares, so it has no trade to
     size a sandwich against.
4. Benchmarks MEV extracted vs. slippage tolerance and threshold decryption
   latency across committee sizes (t, n).
"""

from __future__ import annotations

import hashlib
import json
import random
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart

PRIME = (1 << 61) - 1  # Mersenne prime 2^61 - 1


def eval_poly(coeffs: List[int], x: int) -> int:
    acc = 0
    for c in reversed(coeffs):
        acc = (acc * x + c) % PRIME
    return acc


def lagrange_reconstruct_zero(shares: List[Tuple[int, int]]) -> int:
    """Reconstruct f(0) mod PRIME from t distinct (x_i, y_i) points."""
    secret = 0
    for i, (xi, yi) in enumerate(shares):
        num = 1
        den = 1
        for j, (xj, _) in enumerate(shares):
            if i == j:
                continue
            num = (num * (-xj % PRIME)) % PRIME
            den = (den * ((xi - xj) % PRIME)) % PRIME
        lam = (num * pow(den, PRIME - 2, PRIME)) % PRIME
        secret = (secret + yi * lam) % PRIME
    return secret


@dataclass
class ThresholdCommittee:
    t: int
    n: int
    epoch_secret: int
    shares: List[Tuple[int, int]]
    commitments: Dict[int, str]

    @classmethod
    def setup(cls, t: int, n: int, seed: int = 101) -> "ThresholdCommittee":
        rng = random.Random(seed)
        secret = rng.randrange(1, PRIME)
        coeffs = [secret] + [rng.randrange(1, PRIME) for _ in range(t - 1)]
        shares = [(x, eval_poly(coeffs, x)) for x in range(1, n + 1)]
        commitments = {
            x: hashlib.sha256(f"share:{x}:{y}".encode()).hexdigest()[:16]
            for x, y in shares
        }
        return cls(t=t, n=n, epoch_secret=secret, shares=shares, commitments=commitments)

    def verify_share(self, x: int, y: int) -> bool:
        expected = self.commitments.get(x)
        if expected is None:
            return False
        actual = hashlib.sha256(f"share:{x}:{y}".encode()).hexdigest()[:16]
        return actual == expected

    def reconstruct_epoch_key(self, submitted_shares: List[Tuple[int, int]]) -> int:
        # Keyed by x: a validator that sends its share twice counts once towards t
        valid = list({x: (x, y) for (x, y) in submitted_shares if self.verify_share(x, y)}.values())
        if len(valid) < self.t:
            raise ValueError(f"Insufficient valid shares: {len(valid)} < {self.t}")
        return lagrange_reconstruct_zero(valid[: self.t])


def _keystream(epoch_key: int, nonce: int, length: int) -> bytes:
    out = bytearray()
    ctr = 0
    while len(out) < length:
        block = hashlib.sha256(f"{epoch_key}:{nonce}:{ctr}".encode()).digest()
        out.extend(block)
        ctr += 1
    return bytes(out[:length])


def encrypt_tx(payload: bytes, epoch_key: int, nonce: int) -> bytes:
    ks = _keystream(epoch_key, nonce, len(payload))
    return bytes(a ^ b for a, b in zip(payload, ks))


def decrypt_tx(ciphertext: bytes, epoch_key: int, nonce: int) -> bytes:
    return encrypt_tx(ciphertext, epoch_key, nonce)


@dataclass
class ConstantProductAMM:
    reserve_x: float  # e.g., ETH
    reserve_y: float  # e.g., USDC

    def swap_y_for_x(self, dy: float) -> float:
        k = self.reserve_x * self.reserve_y
        new_y = self.reserve_y + dy
        new_x = k / new_y
        dx_out = self.reserve_x - new_x
        self.reserve_x = new_x
        self.reserve_y = new_y
        return dx_out

    def swap_x_for_y(self, dx: float) -> float:
        k = self.reserve_x * self.reserve_y
        new_x = self.reserve_x + dx
        new_y = k / new_x
        dy_out = self.reserve_y - new_y
        self.reserve_x = new_x
        self.reserve_y = new_y
        return dy_out


def read_pending_swap(pending: bytes) -> Optional[Dict[str, float]]:
    """Return the swap a block builder can read in the mempool, or None if it is opaque."""
    try:
        tx = json.loads(pending.decode())
    except ValueError:
        return None
    return tx if isinstance(tx, dict) and "dy" in tx else None


def simulate_block_mev(slippage_bps: int, encrypted: bool, num_swaps: int = 20) -> Dict[str, float]:
    """Simulate a block of victim swaps under plaintext vs. threshold-encrypted mempool."""
    rng = random.Random(42)
    committee = ThresholdCommittee.setup(t=5, n=8, seed=42)
    amm = ConstantProductAMM(reserve_x=1000.0, reserve_y=2_000_000.0)

    victim_orders = [round(rng.uniform(15_000.0, 45_000.0), 2) for _ in range(num_swaps)]
    total_mev_usdc = 0.0
    total_victim_loss_usdc = 0.0

    mempool = [json.dumps({"dy": dy, "slip_bps": slippage_bps}).encode() for dy in victim_orders]
    if encrypted:
        mempool = [encrypt_tx(tx, committee.epoch_secret, i) for i, tx in enumerate(mempool)]

    # The builder fixes the block here, from what it can read. It is the same builder in both modes.
    visible = [read_pending_swap(pending) for pending in mempool]

    # Only after the order is final do t validators release their shares
    if encrypted:
        key = committee.reconstruct_epoch_key(committee.shares[: committee.t])
        mempool = [decrypt_tx(ct, key, i) for i, ct in enumerate(mempool)]

    for seen, pending in zip(visible, mempool):
        dy_victim = json.loads(pending.decode())["dy"]
        if seen is None:
            # Nothing to size a sandwich against: the victim swap runs alone
            amm.swap_y_for_x(dy_victim)
            continue
        # Front-run sized to cost the victim about 90% of their slippage tolerance
        slip_frac = seen["slip_bps"] / 10_000.0
        front_dy = min(amm.reserve_y * slip_frac * 0.45, seen["dy"] * 1.5)
        baseline_amm = ConstantProductAMM(amm.reserve_x, amm.reserve_y)
        fair_dx = baseline_amm.swap_y_for_x(dy_victim)
        spot_price = amm.reserve_y / amm.reserve_x

        # 1. Attacker front-run
        atk_dx = amm.swap_y_for_x(front_dy)
        # 2. Victim swap executes at worse price
        victim_dx = amm.swap_y_for_x(dy_victim)
        # 3. Attacker back-run sells exact atk_dx back for profit
        back_dy = amm.swap_x_for_y(atk_dx)

        total_mev_usdc += max(0.0, back_dy - front_dy)
        total_victim_loss_usdc += max(0.0, (fair_dx - victim_dx) * spot_price)
    return {
        "mev_extracted_usdc": round(total_mev_usdc, 2),
        "victim_loss_usdc": round(total_victim_loss_usdc, 2),
    }


def benchmark_committee_scaling() -> List[Dict[str, object]]:
    configs = [(3, 5), (5, 8), (7, 11), (11, 16), (15, 22)]
    rows: List[Dict[str, object]] = []
    batch_size = 50
    for t, n in configs:
        committee = ThresholdCommittee.setup(t=t, n=n, seed=t * 17 + n)
        cts = [encrypt_tx(f"swap:{i}:25000".encode(), committee.epoch_secret, i) for i in range(batch_size)]

        t0 = time.perf_counter()
        key = committee.reconstruct_epoch_key(committee.shares[:t])
        t_recon = (time.perf_counter() - t0) * 1000.0

        t1 = time.perf_counter()
        for i, ct in enumerate(cts):
            _ = decrypt_tx(ct, key, i)
        t_dec = (time.perf_counter() - t1) * 1000.0

        rows.append(
            {
                "config": f"({t},{n})",
                "t": t,
                "n": n,
                "reconstruct_ms": round(t_recon, 3),
                "batch_decrypt_ms": round(t_dec, 3),
                "total_ms": round(t_recon + t_dec, 3),
            }
        )
    return rows


def run_benchmark() -> Dict[str, object]:
    slippage_levels = [50, 100, 200, 300]
    mev_rows: List[Dict[str, object]] = []
    for bps in slippage_levels:
        plain = simulate_block_mev(bps, encrypted=False)
        enc = simulate_block_mev(bps, encrypted=True)
        mev_rows.append(
            {
                "slippage_bps": bps,
                "plaintext_mev_usdc": plain["mev_extracted_usdc"],
                "encrypted_mev_usdc": enc["mev_extracted_usdc"],
                "victim_loss_usdc": plain["victim_loss_usdc"],
            }
        )

    committee_rows = benchmark_committee_scaling()

    charts_dir = Path(__file__).parent / "charts"
    grouped_bar_chart(
        title="Sandwich MEV Extracted: Plaintext vs. Threshold-Encrypted Mempool",
        subtitle="20 victim AMM swaps per block across slippage tolerance (bps)",
        categories=[f"{r['slippage_bps']} bps" for r in mev_rows],
        series=[
            ("Plaintext Mempool MEV ($)", [float(r["plaintext_mev_usdc"]) for r in mev_rows]),
            ("Threshold Encrypted MEV ($)", [float(r["encrypted_mev_usdc"]) for r in mev_rows]),
        ],
        y_label="Extracted MEV (USDC)",
        out_path=charts_dir / "mev_extraction_comparison.svg",
    )

    line_chart(
        title="Threshold Key Reconstruction & 50-Tx Batch Decryption Latency",
        subtitle="Lagrange interpolation over GF(2^61 - 1) + SHA-256 stream decryption",
        x_labels=[str(r["config"]) for r in committee_rows],
        series=[
            ("Total Overhead (ms)", [float(r["total_ms"]) for r in committee_rows]),
            ("Lagrange Reconstruct (ms)", [float(r["reconstruct_ms"]) for r in committee_rows]),
            ("Batch Decrypt 50 Tx (ms)", [float(r["batch_decrypt_ms"]) for r in committee_rows]),
        ],
        y_label="Latency (ms)",
        out_path=charts_dir / "threshold_decryption_latency.svg",
    )

    return {
        "mev_rows": mev_rows,
        "committee_rows": committee_rows,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark(), indent=2))
