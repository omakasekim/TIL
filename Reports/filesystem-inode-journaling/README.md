# Filesystem Internals: POSIX Inodes & Write-Ahead Journaling (WAL)

> **Level:** Undergraduate Year 3 (Computer Science)

## Overview

Crash consistency is one of the hardest guarantees in persistent storage systems. This module implements a block-level POSIX Inode Filesystem (4 direct block pointers + 1 single-indirect block holding 16 more, so files reach 20 blocks or 1,280 bytes; free-block bitmap; directory table) and compares unjournaled writes against full-data Write-Ahead Journaling (WAL) under deterministic mid-write power-loss injection.

## Architecture

```mermaid
flowchart LR
    Write["write_file(name, payload)"] --> WAL["1. Stage Data + Inode in WAL"]
    WAL --> Commit["2. Write Commit Record"]
    Commit -->|"Power Loss Here"| Replay["WAL Recovery Replay"]
    Commit --> Checkpoint["3. Checkpoint Bitmap, Blocks, Inode & Dir"]
    Replay --> Checkpoint
```

## Measured Benchmarks

Run `python3 poc.py` to reproduce the exact metrics and regenerate the charts.

### Crash Consistency Audit (40 File Writes with 10 Mid-Write Power Losses)

| Filesystem Mode | Leaked Blocks | Orphan Inodes |
|---|---:|---:|
| Unjournaled FS | 36 | 5 |
| WAL Journaled FS (after replay) | 0 | 0 |

### Write Amplification (30 Clean 320-Byte Files Exercising Indirect Blocks)

| Filesystem Mode | Total Disk Writes | Write Amplification |
|---|---:|---:|
| Unjournaled FS | 240 | 1.00x |
| WAL Journaled FS | 480 | 2.00x |

## Visualizations

![Crash Consistency Audit](charts/fs_crash_consistency.svg)

![Disk Write Operations: Unjournaled vs. Full-Data WAL](charts/fs_write_amplification.svg)

## Key Takeaways

- **Unjournaled writes** leave `36` leaked bitmap blocks and `5` orphan inodes when crashes interrupt multi-step metadata updates.
- **WAL Journaling** guarantees zero leaked blocks and zero orphan inodes by replaying committed transactions and discarding uncommitted ones on recovery. Replacing an existing file is covered too: after a crash the file holds either the old or the new content in full, and the replaced blocks are freed.
- **Full-data journaling** incurs an exact `2.0x` write amplification (`480` vs. `240` disk writes), motivating metadata-only (`ordered`) journaling in production filesystems.

## Verification

```bash
python3 Reports/filesystem-inode-journaling/poc.py
python3 -m unittest discover -s Reports/filesystem-inode-journaling -p "test_*.py"
```
