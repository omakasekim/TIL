# Database Recovery: ARIES Write-Ahead Logging (WAL) & 3-Phase Crash Recovery

> **Level:** Undergraduate Year 4 (Computer Science)

## 1. Technical Overview

Production relational databases (PostgreSQL, InnoDB, DB2) use **STEAL / NO-FORCE** buffer management for high throughput: dirty pages of uncommitted transactions may be flushed to disk (`STEAL`), and committed pages need not be flushed before commit returns (`NO-FORCE`). **ARIES** guarantees ACID atomicity and durability via three principles:

1. **Write-Ahead Logging:** Every page modification appends a sequential `LogRecord` with a monotonically increasing `LSN` and updates `page.page_lsn` before the page can reach disk.
2. **Repeating History During Redo:** After a crash, **Analysis** reconstructs the Active Transaction Table (ATT) and Dirty Page Table (DPT) from the last fuzzy checkpoint; **Redo** replays all updates forward from $\min(\text{rec\_lsn} \in \text{DPT})$, skipping pages whose `page_lsn >= rec.lsn`.
3. **Logging Changes During Undo:** **Undo** rolls back loser transactions in reverse LSN order and writes **Compensation Log Records (CLRs)** with `undo_next_lsn` pointers so repeated crashes during recovery are strictly idempotent.

```mermaid
flowchart LR
    Crash["Power Loss (Buffer Pool Wiped)"] --> P1["Phase 1: Analysis\n(Rebuild ATT & DPT from Checkpoint)"]
    P1 --> P2["Phase 2: Redo\n(Repeat History from min rec_lsn)"]
    P2 --> P3["Phase 3: Undo\n(Rollback Losers + Write CLRs)"]
    P3 --> ACID["Consistent Disk State (ACID Verified)"]
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Implements `AriesStorageEngine` with `UPDATE`, `COMMIT`, `END`, `CHECKPOINT` (fuzzy), and `CLR` records, `STEAL` page flushing, crash injection, and full 3-phase recovery. Benchmarks 120 transactions (5 uncommitted losers at crash time) across four checkpoint policies.
- [`test_poc.py`](test_poc.py): Verifies STEAL/NO-FORCE ACID recovery, idempotence under repeated crashes during recovery, and bounded log scans with frequent checkpoints.

```bash
uv run --python 3.12 python -W error Reports/database-recovery-aries-wal/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/database-recovery-aries-wal -v
```

---

## 3. Benchmark Results & Visual Analysis

| Checkpoint Policy | WAL Records | Analysis Scanned | Redo Scanned | Redo Applied | Undo Ops | Total Recovery Work |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| No Checkpoint | 360 | 350 | 350 | 114 | 5 | 705 |
| Every 60 Txns | 362 | 0 | 168 | 27 | 5 | 173 |
| Every 30 Txns | 364 | 0 | 48 | 9 | 5 | 53 |
| **Every 15 Txns** | 368 | **0** | **33** | **4** | 5 | **38** |

In this table the crash comes right after the last checkpoint (120 is a multiple of every interval), which is the best case: nothing is left for Analysis, and total recovery work falls by **18.5×** (705 → 38 operations) with a 2.2% larger WAL.

With 119 transactions the crash comes just before the next checkpoint, which is the worst case:

| Checkpoint Policy | Analysis Scanned | Redo Scanned | Undo Ops | Total Recovery Work |
| :--- | ---: | ---: | ---: | ---: |
| No Checkpoint | 347 | 347 | 5 | 699 |
| Every 60 Txns | 167 | 318 | 5 | 490 |
| Every 30 Txns | 77 | 138 | 5 | 220 |
| **Every 15 Txns** | 32 | 78 | 5 | **115** |

There the saving at 15 transactions is **6.1×**, and at 60 transactions only 1.4×.

![ARIES Checkpoint Recovery Breakdown](charts/aries_checkpoint_recovery.svg)

![Total Recovery Work by Checkpoint Policy](charts/aries_total_recovery_work.svg)
