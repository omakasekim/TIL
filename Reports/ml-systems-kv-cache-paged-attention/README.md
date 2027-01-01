# ML Systems: KV-Cache PagedAttention & Copy-on-Write Prefix Sharing

> **Level:** Master's Year 2

## 1. Technical Overview

Autoregressive LLM serving is bottlenecked by **KV-cache memory capacity** rather than GPU compute. Traditional inference engines pre-allocate a contiguous tensor of size `max_seq_len` (e.g., 2,048 tokens) for each incoming request because output length is unknown ahead of time. When actual responses average a few hundred tokens, **60%–88% of GPU HBM is wasted** on reserved and internal fragmentation slots, capping concurrent batch size.

**PagedAttention** (introduced by vLLM) applies OS virtual memory paging to the LLM KV-cache:
1. **Non-Contiguous Physical KV Blocks:** Physical GPU HBM is divided into fixed-size blocks (e.g., `B = 16` tokens). Each sequence maintains a lightweight **Block Table** mapping logical token blocks to arbitrary physical frames, bounding internal waste to strictly `< B` tokens per sequence with zero external fragmentation.
2. **Copy-on-Write (CoW) Prefix Sharing:** Parallel completions (beam search, `best-of-n` sampling, or shared system prompts) point their Block Tables to the same reference-counted physical prompt blocks and copy only the partially filled tail block on first write.

```mermaid
flowchart LR
    SeqA["Sequence A Logical Blocks (0,1,2)"] --> BT["Per-Sequence Block Table"]
    SeqB["Sequence B Logical Blocks (0,1,2)"] --> BT
    BT -->|"RefCount=2 (Shared Prompt)"| Shared["Physical HBM Blocks P0, P1"]
    BT -->|"Private CoW Tail"| Priv["Physical HBM Blocks P7, P12"]
```

---

## 2. Proof-of-Concept Implementation

- [`poc.py`](poc.py): Implements a `PagedKVManager` with block allocation (`block_size = 16`), reference-counted Copy-on-Write prefix forking (`fork_sequence_cow`), writes that copy a shared tail block (`append_tokens`), release of finished sequences (`free_sequence`), and a benchmark comparing contiguous pre-allocation against PagedAttention under a 32,768-token HBM budget (`max_seq_len = 2,048`) plus parallel-sampling CoW sharing across $n \in \{1, 2, 4, 8\}$.
- [`test_poc.py`](test_poc.py): Verifies that PagedAttention reduces HBM waste from `> 70%` to `< 5%`, expands concurrent batch size by `> 4×`, and shares physical prompt blocks via CoW without duplication.

```bash
uv run --python 3.12 python -W error Reports/ml-systems-kv-cache-paged-attention/poc.py
uv run --python 3.12 python -W error -m unittest discover -s Reports/ml-systems-kv-cache-paged-attention -v
```

---

## 3. Benchmark Results & Visual Analysis

### Fragmentation & Batch Capacity (32,768-Token HBM Budget, `max_seq_len = 2,048`)

| Allocator | Max Concurrent Batch Size | Internal / Reserved HBM Waste | Batch Capacity Speedup |
| :--- | ---: | ---: | ---: |
| Contiguous Pre-Allocation | 16 sequences | 88.25% | 1.00× |
| **PagedAttention (`B = 16`)** | **103 sequences** | **2.05%** | **6.44×** |

### Copy-on-Write Prefix Sharing (512-Token Prompt + 128-Token Generation)

| Parallel Samples ($n$) | No Sharing (KV Slots) | PagedAttention CoW (KV Slots) | HBM Savings |
| :--- | ---: | ---: | ---: |
| `n=1` | 640 | 640 | 0.00% |
| `n=2` | 1,280 | **768** | **40.00%** |
| `n=4` | 2,560 | **1,024** | **60.00%** |
| `n=8` | 5,120 | **1,536** | **70.00%** |

![PagedAttention Memory Waste and Batch Capacity](charts/paged_attention_waste.svg)

![Copy-on-Write Prefix Sharing](charts/paged_attention_batch_capacity.svg)
