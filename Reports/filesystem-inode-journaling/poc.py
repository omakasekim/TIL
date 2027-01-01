#!/usr/bin/env python3
"""Filesystem Internals: POSIX Inode Storage & Write-Ahead Journaling (WAL) Crash Recovery.

Implements:
1. Block-level POSIX Inode Filesystem with 4 direct pointers + 1 single-indirect block that
   holds 16 more 4-byte pointers, bitmap free-block allocator, and directory entries.
2. Unjournaled vs. Write-Ahead Journaled (WAL) transaction engine with deterministic mid-write
   power-loss injection, verifying zero orphan/corrupt blocks after WAL replay vs. corruption
   without journaling, plus write-amplification measurement.
"""

from __future__ import annotations

import copy
import json
import random
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.svg_charts import bar_chart, grouped_bar_chart


@dataclass
class Inode:
    ino: int
    size: int = 0
    direct: List[int] = field(default_factory=list)
    indirect_block: Optional[int] = None
    indirect_ptrs: List[int] = field(default_factory=list)


@dataclass
class JournalEntry:
    tx_id: int
    op: str  # "CREATE_WRITE"
    filename: str
    inode_snapshot: Inode
    blocks: Dict[int, bytes]
    committed: bool = False


class InodeFS:
    """Block-based filesystem supporting direct + single-indirect inode addressing and WAL."""

    DIRECT_LIMIT = 4
    BLOCK_SIZE = 64
    PTR_SIZE = 4
    INDIRECT_LIMIT = BLOCK_SIZE // PTR_SIZE

    def __init__(self, num_blocks: int = 256, journaling: bool = True) -> None:
        self.num_blocks = num_blocks
        self.journaling = journaling
        self.bitmap: List[bool] = [False] * num_blocks
        self.blocks: Dict[int, bytes] = {}
        self.inodes: Dict[int, Inode] = {}
        self.directory: Dict[str, int] = {}
        self.journal: List[JournalEntry] = []
        self.next_ino = 1
        self.next_tx = 1
        self.disk_writes = 0

    def _alloc_block(self) -> int:
        for i, used in enumerate(self.bitmap):
            if not used:
                self.bitmap[i] = True
                return i
        raise RuntimeError("No free disk blocks")

    def _pack_pointers(self, ptrs: List[int]) -> bytes:
        return b"".join(p.to_bytes(self.PTR_SIZE, "little") for p in ptrs)

    def _data_blocks(self, inode: Inode) -> List[int]:
        """Data block numbers in file order, with the indirect ones read from the block on disk."""
        ptrs = list(inode.direct)
        if inode.indirect_block is not None:
            raw = self.blocks[inode.indirect_block]
            count = max(1, -(-inode.size // self.BLOCK_SIZE)) - len(inode.direct)
            ptrs += [int.from_bytes(raw[i * self.PTR_SIZE : (i + 1) * self.PTR_SIZE], "little") for i in range(count)]
        return ptrs

    def _reserved_blocks(self) -> Set[int]:
        """Blocks that a committed journal entry will fill once it is replayed."""
        return {blk for entry in self.journal if entry.committed for blk in entry.blocks}

    def _link(self, name: str, ino: int) -> None:
        """Point `name` at `ino`, then free the inode and blocks of the file it replaces."""
        old = self.directory.get(name)
        self.directory[name] = ino
        if old is not None and old != ino:
            inode = self.inodes.pop(old)
            for blk in self._data_blocks(inode):
                self.bitmap[blk] = False
            if inode.indirect_block is not None:
                self.bitmap[inode.indirect_block] = False

    def _write_block(self, blk: int, data: bytes) -> None:
        self.blocks[blk] = data[: self.BLOCK_SIZE].ljust(self.BLOCK_SIZE, b"\x00")
        self.disk_writes += 1

    def write_file(self, name: str, payload: bytes, crash_step: Optional[int] = None) -> bool:
        """Write a file; optional `crash_step` simulates power loss mid-operation."""
        n_data = max(1, (len(payload) + self.BLOCK_SIZE - 1) // self.BLOCK_SIZE)
        if n_data > self.DIRECT_LIMIT + self.INDIRECT_LIMIT:
            raise ValueError("File too large for 4 direct + 16 single-indirect blocks")
        chunks = [payload[i * self.BLOCK_SIZE : (i + 1) * self.BLOCK_SIZE] for i in range(n_data)]
        needed = n_data + (1 if n_data > self.DIRECT_LIMIT else 0)
        reserved = self._reserved_blocks()
        free_candidates = [i for i, used in enumerate(self.bitmap) if not used and i not in reserved]
        if len(free_candidates) < needed:
            raise RuntimeError("Insufficient space")

        if not self.journaling:
            # Non-atomic sequence: 1) allocate bitmap & data blocks, 2) write inode, 3) link directory
            ino = self.next_ino
            self.next_ino += 1
            inode = Inode(ino=ino, size=len(payload))
            for idx, chunk in enumerate(chunks):
                blk = self._alloc_block()
                self._write_block(blk, chunk)
                if idx < self.DIRECT_LIMIT:
                    inode.direct.append(blk)
                else:
                    if inode.indirect_block is None:
                        inode.indirect_block = self._alloc_block()
                    inode.indirect_ptrs.append(blk)
            if inode.indirect_block is not None:
                self._write_block(inode.indirect_block, self._pack_pointers(inode.indirect_ptrs))
            if crash_step == 1:
                # Crash after bitmap & data blocks written, before inode & directory update -> leaked blocks
                return False
            self.inodes[ino] = inode
            self.disk_writes += 1
            if crash_step == 2:
                # Crash after inode written, before directory entry -> orphan inode
                return False
            self._link(name, ino)
            self.disk_writes += 1
            return True

        # WAL journaling path: stage entire transaction in journal before checkpointing
        tx_id = self.next_tx
        self.next_tx += 1
        chosen = free_candidates[:needed]
        ino = self.next_ino
        self.next_ino += 1
        inode = Inode(ino=ino, size=len(payload))
        staged_blocks: Dict[int, bytes] = {}
        ptr = 0
        for idx, chunk in enumerate(chunks):
            blk = chosen[ptr]
            ptr += 1
            staged_blocks[blk] = chunk.ljust(self.BLOCK_SIZE, b"\x00")
            if idx < self.DIRECT_LIMIT:
                inode.direct.append(blk)
            else:
                if inode.indirect_block is None:
                    inode.indirect_block = chosen[ptr]
                    ptr += 1
                inode.indirect_ptrs.append(blk)
        if inode.indirect_block is not None:
            staged_blocks[inode.indirect_block] = self._pack_pointers(inode.indirect_ptrs).ljust(self.BLOCK_SIZE, b"\x00")

        entry = JournalEntry(tx_id=tx_id, op="CREATE_WRITE", filename=name, inode_snapshot=copy.deepcopy(inode), blocks=staged_blocks, committed=False)
        self.journal.append(entry)
        self.disk_writes += len(staged_blocks) + 1  # WAL log write

        if crash_step == 1:
            # Crash before commit record -> WAL replay cleanly ignores uncommitted tx
            return False

        entry.committed = True
        self.disk_writes += 1  # WAL commit record

        if crash_step == 2:
            # Crash after WAL commit, before checkpoint -> WAL replay restores complete file
            return False

        self._checkpoint_entry(entry)
        self.journal.remove(entry)  # checkpointed: its journal space can be reused
        return True

    def _checkpoint_entry(self, entry: JournalEntry) -> None:
        for blk, data in entry.blocks.items():
            self.bitmap[blk] = True
            self._write_block(blk, data)
        self.inodes[entry.inode_snapshot.ino] = copy.deepcopy(entry.inode_snapshot)
        self._link(entry.filename, entry.inode_snapshot.ino)
        self.disk_writes += 2  # inode + dir checkpoint

    def recover_wal(self) -> Tuple[int, int]:
        """Replay committed journal entries in order and discard uncommitted ones."""
        replayed = 0
        discarded = 0
        for entry in self.journal:
            if entry.committed:
                self._checkpoint_entry(entry)
                replayed += 1
            else:
                discarded += 1
        self.journal.clear()
        return replayed, discarded

    def read_file(self, name: str) -> bytes:
        ino = self.directory[name]
        inode = self.inodes[ino]
        raw = bytearray()
        for blk in self._data_blocks(inode):
            raw.extend(self.blocks[blk])
        return bytes(raw[: inode.size])

    def fsck(self) -> Dict[str, int]:
        """Audit filesystem consistency: leaked blocks and orphan inodes."""
        referenced_inodes = set(self.directory.values())
        orphan_inodes = len(set(self.inodes.keys()) - referenced_inodes)
        referenced_blocks = set()
        for ino in referenced_inodes:
            inode = self.inodes[ino]
            referenced_blocks.update(inode.direct)
            referenced_blocks.update(inode.indirect_ptrs)
            if inode.indirect_block is not None:
                referenced_blocks.add(inode.indirect_block)
        allocated_blocks = {i for i, used in enumerate(self.bitmap) if used}
        leaked_blocks = len(allocated_blocks - referenced_blocks)
        return {"orphan_inodes": orphan_inodes, "leaked_blocks": leaked_blocks}


def run_benchmark_and_charts() -> Dict[str, object]:
    out_dir = Path(__file__).resolve().parent / "charts"
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(42)

    # Compare crash consistency across 40 file writes with 10 injected mid-write crashes
    fs_noj = InodeFS(num_blocks=512, journaling=False)
    fs_wal = InodeFS(num_blocks=512, journaling=True)
    crash_indices = {3: 1, 7: 2, 11: 1, 15: 2, 19: 1, 23: 2, 27: 1, 31: 2, 35: 1, 38: 2}

    for i in range(40):
        payload = bytes(rng.getrandbits(8) for _ in range(rng.choice([120, 260, 400])))
        step = crash_indices.get(i)
        fs_noj.write_file(f"f{i}.bin", payload, crash_step=step)
        fs_wal.write_file(f"f{i}.bin", payload, crash_step=step)
        if step is not None:
            fs_wal.recover_wal()

    audit_noj = fs_noj.fsck()
    audit_wal = fs_wal.fsck()

    # Write amplification on clean workload (no crashes)
    clean_noj = InodeFS(num_blocks=512, journaling=False)
    clean_wal = InodeFS(num_blocks=512, journaling=True)
    for i in range(30):
        data = b"x" * 320  # 5 blocks -> exercises single-indirect pointer
        clean_noj.write_file(f"clean_{i}", data)
        clean_wal.write_file(f"clean_{i}", data)
    write_amp = round(clean_wal.disk_writes / max(clean_noj.disk_writes, 1), 2)

    grouped_bar_chart(
        title="Crash Consistency Audit (40 Writes with 10 Mid-Write Power Losses)",
        subtitle="WAL journaling eliminates leaked blocks and orphan inodes via atomic commit replay",
        categories=["No Journal", "WAL Journaled"],
        series=[
            ("Leaked Blocks", [float(audit_noj["leaked_blocks"]), float(audit_wal["leaked_blocks"])]),
            ("Orphan Inodes", [float(audit_noj["orphan_inodes"]), float(audit_wal["orphan_inodes"])]),
        ],
        y_label="Inconsistency Count (lower is better)",
        out_path=out_dir / "fs_crash_consistency.svg",
    )

    bar_chart(
        title="Disk Write Operations: Unjournaled vs. Full-Data WAL (30 Files, 320B Each)",
        subtitle=f"Full-data journaling incurs {write_amp}x write amplification in exchange for crash atomicity",
        labels=["Unjournaled FS", "WAL Journaled FS"],
        values=[float(clean_noj.disk_writes), float(clean_wal.disk_writes)],
        y_label="Total Block/Metadata Disk Writes",
        out_path=out_dir / "fs_write_amplification.svg",
        colors=["#38bdf8", "#f59e0b"],
    )

    return {
        "crash_audit": {"no_journal": audit_noj, "wal_journal": audit_wal},
        "clean_disk_writes": {"no_journal": clean_noj.disk_writes, "wal_journal": clean_wal.disk_writes, "write_amplification": write_amp},
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark_and_charts(), indent=2))
