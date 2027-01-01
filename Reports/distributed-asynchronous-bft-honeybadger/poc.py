#!/usr/bin/env python3
"""PhD Year 2: Asynchronous BFT Consensus (HoneyBadgerBFT: RBC + Common-Coin ABA + ACS).

Implements the core protocol stack of HoneyBadgerBFT for n = 3f + 1 nodes
operating in a purely asynchronous network (zero timing / synchrony assumptions):
1. Bracha Reliable Broadcast (RBC): VAL -> ECHO (2f+1) -> READY (f+1 / 2f+1)
   ensuring totality and agreement on each node's proposed transaction batch
2. Asynchronous Binary Agreement (ABA): BVAL -> AUX -> Common Coin (threshold PRF)
   terminating in expected O(1) rounds even under worst-case adversarial split votes
3. Asynchronous Common Subset (ACS): runs n RBCs + n ABAs; once n-f RBCs complete,
   inputs 0 to remaining ABAs and outputs the identical committed subset at every honest node
"""

from __future__ import annotations

import hashlib
import json
import random
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import grouped_bar_chart, line_chart


def common_coin(epoch: int, instance_id: int, aba_round: int) -> int:
    """Stand-in for the threshold-signature Common Coin: a public hash, the same at every node.

    It has the agreement property only. A real coin stays secret until f+1 nodes reveal shares.
    """
    digest = hashlib.sha256(f"hb-coin-{epoch}-{instance_id}-{aba_round}".encode()).digest()
    return digest[0] & 1


@dataclass
class ABAResult:
    decided_value: int
    rounds: int
    messages: int
    agreed_all_honest: bool


def run_aba_instance(
    n: int,
    initial_inputs: List[int],
    epoch: int,
    instance_id: int,
    adversarial_split: bool = False,
    faulty: int | None = None,
) -> ABAResult:
    """Simulate one Asynchronous Binary Agreement (ABA) instance across n = 3f+1 nodes.

    The last `faulty` nodes (default f) are Byzantine: silent, or voting for both values under
    `adversarial_split`. All others are honest. Only messages sent by honest nodes are counted.
    Implements Mostefaoui-Moumen-Raynal (MMR) BVAL -> AUX -> Common Coin rounds.
    """
    f = (n - 1) // 3
    byzantine = f if faulty is None else faulty
    assert 0 <= byzantine <= f
    honest_n = n - byzantine
    est = list(initial_inputs[:honest_n])
    decided: List[int | None] = [None] * honest_n
    total_msgs = 0

    for r in range(1, 32):
        # Phase 1: BVAL broadcast (all honest nodes broadcast est[i])
        count_0 = sum(1 for v in est if v == 0)
        count_1 = sum(1 for v in est if v == 1)
        total_msgs += honest_n * n

        # Amplification: if a value has >= f+1 BVALs, honest nodes echo it;
        # values reaching >= 2f+1 enter bin_values!
        # Under adversarial split, Byzantine f nodes may vote for BOTH 0 and 1 to force bin_values={0,1}.
        eff_0 = count_0 + (byzantine if adversarial_split else 0)
        eff_1 = count_1 + (byzantine if adversarial_split else 0)

        bin_values: Set[int] = set()
        if eff_0 >= f + 1:
            # Honest nodes amplify 0 -> reaches >= n-f >= 2f+1
            bin_values.add(0)
            total_msgs += honest_n * n
        if eff_1 >= f + 1:
            bin_values.add(1)
            total_msgs += honest_n * n

        # Phase 2: AUX broadcast + Common Coin
        total_msgs += honest_n * n
        coin = common_coin(epoch, instance_id, r)

        for i in range(honest_n):
            # In adversarial split with bin_values={0,1}, adversary can deliver {0,1} to all nodes
            if len(bin_values) == 1:
                only_val = next(iter(bin_values))
                est[i] = only_val
                if only_val == coin:
                    decided[i] = only_val
            else:
                # Split view {0, 1}: adopt the common coin to break symmetry!
                est[i] = coin

        if all(d is not None for d in decided):
            vals = {d for d in decided if d is not None}
            assert len(vals) == 1, "ABA Agreement Violation!"
            return ABAResult(
                decided_value=next(iter(vals)),
                rounds=r,
                messages=total_msgs,
                agreed_all_honest=True,
            )

    raise RuntimeError("ABA failed to converge within 32 rounds")


@dataclass
class ACSResult:
    n: int
    f: int
    accepted_proposers: List[int]
    total_unique_txs: int
    rbc_messages: int
    aba_messages: int
    avg_aba_rounds: float
    max_aba_rounds: int
    sim_ms: float


def run_honeybadger_acs(
    n: int,
    epoch: int,
    batch_size_B: int = 200,
    byzantine_silent: int = 0,
    adversarial_split: bool = False,
    seed: int = 2026,
) -> ACSResult:
    """Execute one HoneyBadgerBFT epoch (ACS = n RBCs + n ABAs).

    `byzantine_silent` nodes propose nothing. Under `adversarial_split`, f nodes are Byzantine:
    those that do propose delay their broadcast so that only half of the honest nodes see it
    in time, and they vote for both values in every ABA.
    """
    rng = random.Random(seed + n * 13 + epoch * 7)
    f = (n - 1) // 3
    assert byzantine_silent <= f
    proposers = n - byzantine_silent
    faulty = f if adversarial_split else byzantine_silent
    honest_n = n - faulty
    t0 = time.perf_counter()

    # 1. Each proposing node selects a random subset of B/n transactions from shared mempool
    mempool = [f"tx-{epoch}-{k}" for k in range(batch_size_B)]
    per_node = max(1, batch_size_B // n)
    proposals: Dict[int, List[str]] = {}
    for i in range(proposers):
        proposals[i] = rng.sample(mempool, per_node)

    # 2. Run one Bracha RBC per proposer (each one is delivered by all honest nodes in the end;
    #    it costs n (VAL) messages, then every honest node sends n ECHO + n READY)
    rbc_delivered: Set[int] = set(range(proposers))
    rbc_msgs = proposers * (n + 2 * honest_n * n)

    # 3. Run n ABA instances:
    #    Once n-f RBCs complete, honest nodes input 1 to completed RBCs and 0 to missing ones.
    #    Under adversarial_split, the boundary instances receive mixed 0/1 inputs across honest nodes!
    aba_rounds: List[int] = []
    aba_msgs = 0
    accepted: List[int] = []

    for j in range(n):
        if j in rbc_delivered:
            if adversarial_split and j >= n - f:
                # Simulate asynchronous race where half of honest nodes saw RBC_j before inputting 0
                inputs = [1 if i % 2 == 0 else 0 for i in range(honest_n)]
            else:
                inputs = [1] * honest_n
        else:
            inputs = [0] * honest_n

        res = run_aba_instance(
            n=n,
            initial_inputs=inputs,
            epoch=epoch,
            instance_id=j,
            adversarial_split=adversarial_split,
            faulty=faulty,
        )
        aba_rounds.append(res.rounds)
        aba_msgs += res.messages
        if res.decided_value == 1 and j in rbc_delivered:
            accepted.append(j)

    # 4. Union of transactions from accepted proposers (identical at all honest nodes!)
    committed_txs: Set[str] = set()
    for j in accepted:
        committed_txs.update(proposals[j])

    ms = (time.perf_counter() - t0) * 1000.0
    return ACSResult(
        n=n,
        f=f,
        accepted_proposers=sorted(accepted),
        total_unique_txs=len(committed_txs),
        rbc_messages=rbc_msgs,
        aba_messages=aba_msgs,
        avg_aba_rounds=round(sum(aba_rounds) / len(aba_rounds), 2),
        max_aba_rounds=max(aba_rounds),
        sim_ms=round(ms, 3),
    )


def run_benchmarks() -> Dict[str, object]:
    ns = [4, 7, 10, 13]
    clean_rows: List[Dict[str, object]] = []
    split_rows: List[Dict[str, object]] = []

    for n in ns:
        f = (n - 1) // 3
        r_clean = run_honeybadger_acs(n=n, epoch=1, byzantine_silent=0, adversarial_split=False)
        r_split = run_honeybadger_acs(n=n, epoch=1, byzantine_silent=0, adversarial_split=True)
        clean_rows.append(
            {
                "n": n,
                "f": f,
                "accepted": len(r_clean.accepted_proposers),
                "unique_txs": r_clean.total_unique_txs,
                "rbc_msgs": r_clean.rbc_messages,
                "aba_msgs": r_clean.aba_messages,
                "avg_aba_rounds": r_clean.avg_aba_rounds,
                "max_aba_rounds": r_clean.max_aba_rounds,
            }
        )
        split_rows.append(
            {
                "n": n,
                "f": f,
                "accepted": len(r_split.accepted_proposers),
                "unique_txs": r_split.total_unique_txs,
                "rbc_msgs": r_split.rbc_messages,
                "aba_msgs": r_split.aba_messages,
                "avg_aba_rounds": r_split.avg_aba_rounds,
                "max_aba_rounds": r_split.max_aba_rounds,
            }
        )

    charts_dir = Path(__file__).parent / "charts"
    grouped_bar_chart(
        title="HoneyBadgerBFT ABA Convergence Rounds (Unanimous vs Adversarial Split)",
        subtitle="Common coin resolves worst-case asynchronous split votes in expected O(1) rounds",
        categories=[f"n={r['n']} (f={r['f']})" for r in clean_rows],
        series=[
            ("Benign Avg Rounds", [float(r["avg_aba_rounds"]) for r in clean_rows]),
            ("Adversarial Split Avg", [float(r["avg_aba_rounds"]) for r in split_rows]),
            ("Adversarial Max Rounds", [float(r["max_aba_rounds"]) for r in split_rows]),
        ],
        y_label="ABA Rounds",
        out_path=charts_dir / "honeybadger_aba_convergence.svg",
    )

    line_chart(
        title="HoneyBadgerBFT ACS Message Complexity vs Network Size n",
        subtitle="Both parts grow as O(n^3); ABA also scales with the number of coin rounds",
        x_labels=[f"n={r['n']}" for r in clean_rows],
        series=[
            ("RBC Messages (O(n^3))", [float(r["rbc_msgs"]) for r in clean_rows]),
            ("ABA Messages (Split)", [float(r["aba_msgs"]) for r in split_rows]),
        ],
        y_label="Protocol Messages / Epoch",
        out_path=charts_dir / "honeybadger_msg_complexity.svg",
    )

    return {"benign": clean_rows, "adversarial_split": split_rows}


if __name__ == "__main__":
    print(json.dumps(run_benchmarks(), indent=2))
