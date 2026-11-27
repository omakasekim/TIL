# Changelog

All notable changes to the tool projects in this repository are recorded here.
Versions follow `0.MINOR.PATCH`: minor releases add features, patch releases fix bugs.

## [0.4.0] - 2026-11-28

### Comprehensive Flat Technical Reports Archive (`Reports/` — 185 Modules, 371 SVG Charts)
- Unified all technical reports directly under `Reports/<topic-slug>/` with explicit academic level metadata (`> **Level:** ...`) inside each report's `README.md`.
- Added **180 new technical modules (20 per level across 9 levels)** spanning Undergraduate Year 3, Undergraduate Year 4, Master's Year 1, Master's Year 2, and PhD Years 1–5 (covering OS/Kernel, Computer Architecture, Networking, Theory, Compilers, Databases, Distributed Systems, Security, Applied Cryptography, Zero-Knowledge Proofs, Post-Quantum Lattice/FHE Cryptography, Formal Verification, ML Systems/Theory, and Quantum Computing/QEC), alongside the 5 core Linux kernel research reports (`185` modules total).
- Every module contains a zero-dependency Python 3 stdlib `poc.py`, Python 3.12-verified `test_poc.py`, generated SVG benchmark charts (`371` total via `scripts/svg_charts.py`), Mermaid architecture diagrams, and verified benchmark tables.
- Upgraded `scripts/verify_all.py` to parallel `ThreadPoolExecutor` execution verifying all 185 Reports and all 20 stdlib CLI tools (`205` targets) under `python3 -W error`, plus `math-video-engine` (`83` pytest cases) in GitHub Actions CI.
- Fixed `cert-expiry-sentinel` certificate chain reconstruction on Python `< 3.13` (where `SSLSocket.get_unverified_chain()` is unavailable) via `cafile` issuer-matching fallback.
- Rebuilt root `README.md` with categorized collapsible indexes for all 185 reports, added `README.ko.md`, and updated CI workflow.

## [0.3.0] - 2026-11-27

### Technical Research Reports (`Reports/`)
- Added `Reports/01-kernel-mitigations-proxy-exec`: Linux `v6.17–v7.2` attack-vector `mitigations` policy resolver and Proxy Execution vs. Priority Inheritance vs. Standard scheduler simulator with SVG charts and tests.
- Added `Reports/02-luf-lazy-unmap-flush`: 16-CPU tiered DRAM+CXL LUF (Lazy Unmap Flush) simulator comparing Vanilla eager shootdown, Approach 1, and Approach 2 (`pcp`/`buddy` tracking, `VM_WRITE` fault guard, `kmap`/`mkwrite` sanity verifier) with SVG charts and tests.
- Added `Reports/03-glusterfs-kernel-glfs`: In-kernel GlusterFS client core PoC (`gf_dm_hashfn` TEA DHT + `linkto`, AFR `FINODELK` serialization, EC 4+2 GF(256) with fragment version verification, ONC-RPC/XDR wire codec, and FUSE-IPC vs. direct call benchmark).
- Added `Reports/04-ebpf-2026-runtime-verifier-netkit`: eBPF static Verifier with structured causal diagnostics, live-patching vs. Killswitch availability model, `netkit` vs. `veth` datapath benchmark, `BPF Token` scoping, and `bpf_arena` zero-copy benchmark.
- Added `Reports/05-syzkaller-coverage-guided-fuzzing`: `KCOV` edge-guided kernel syscall fuzzer + `KASAN` detector modeling `ext4_xattr_set_entry` `-16` integer underflow with `syz-prog2c` C reproducer synthesis.

### Master's-Level Curriculum (`Graduate/`) & Infrastructure
- Added 5 graduate CS/systems modules (`Graduate/01` through `05`): Virtual Memory (THP/MGLRU), Distributed Systems (Raft/Vector Clocks/Consistent Hashing), Compilers (SSA/Interval Abstract Interpretation/DCE), Systems Security (Welch's t-test side-channels/Merkle/Shamir), and Database Internals (LSM-Tree/Bloom/MVCC SSI).
- Added zero-dependency SVG chart library (`scripts/svg_charts.py`) and unified `-W error` verification harness (`scripts/verify_all.py`) wired into GitHub Actions CI.
- Reorganized root `README.md` into a structured Undergrad -> Graduate -> Kernel Research index.

## [0.2.0] - 2026-11-21

### cron-syntax-explainer 0.2.0

- Fixed: the `cron-explain` command failed at import time, and `explain_cron` returned a placeholder string. It now produces the English description documented in the README.
- Added: special strings `@yearly`, `@annually`, `@monthly`, `@weekly`, `@daily`, `@midnight`, `@hourly` and `@reboot`.
- Added: `--next N`, `--from ISO` and `--json` options; invalid expressions exit with status 2.
- Fixed: `7` as Sunday now also works in ranges (`5-7`, `7-7`); `N/step` is supported; names are only accepted as whole tokens.
- Hardened: strict validation of every field (bounds on values, ranges and steps, empty list elements, non-ASCII digits, a 1024 character limit) through `CronSyntaxError`, a `ValueError` subclass.
- Fixed: `next_occurrences` no longer loops forever on schedules that can never fire (for example `0 0 30 2 *`); it raises `CronSyntaxError`. Days are now skipped a whole day at a time instead of minute by minute.
- Tests: 20 new tests, including a differential test against a brute-force minute-by-minute reference over 60 random expressions.

### bloom-filter-cli 0.2.0

- Fixed: the `bloom-filter` command failed at import time (`BloomFilter` was missing from `bloom_filter.filter`).
- Added: checksummed binary persistence (`to_bytes`, `from_bytes`, atomic `save`, `load`) that rejects bad magic, unknown versions, out-of-range fields, wrong lengths, non-zero padding and checksum mismatches with `BloomFormatError`.
- Added: `merge` for compatible filters, `estimated_cardinality` (Swamidass-Baldi), `stats`, `len()` and `in` support, and `bytes` items.
- Added: CLI subcommands `create`, `add`, `check`, `remove`, `stats` and `merge`, with `--stdin`, `--json` and meaningful exit codes; `demo` is unchanged.
- Fixed: the hash count is rounded instead of truncated (7 instead of 6 hashes for a 1% target), and the second hash is mapped into `[1, m-1]` so the probe sequence cannot collapse. Invalid capacities and rates raise `ValueError`.
- Tests: 21 new tests, including every single-byte corruption of a saved filter, forged headers with valid checksums, random garbage, and an empirical false positive rate check.

### cert-expiry-sentinel 0.2.0

- Added: chain validation for live hosts and PEM bundles: issuer/subject linkage, validity of every certificate, CA basic constraints, path length limits, and signature verification for RSA PKCS#1 v1.5 (SHA-1/224/256/384/512) and ECDSA P-256/P-384 using only the standard library.
- Added: RFC 6125 style hostname coverage checks, `--file` for PEM or DER files, `--hostname`, `--cafile` and `--json`.
- Added: certificates that fail verification (for example expired ones) are fetched again without verification so their expiry and chain are still reported, with the verification error.
- Added: `WARN` also triggers when any certificate in the chain expires within `--warn-days`; new `INVALID` status for verification, hostname or chain problems.
- Fixed: `host:port` with an invalid port and IPv6 targets (`[::1]:8443`) no longer crash the CLI; they produce an error row or are parsed correctly.
- Hardened: the DER parser rejects lengths over 4 octets, high tag numbers, truncated and non-minimal OIDs, malformed times and trailing data; OIDs with a large first arc (`2.999`) and IPv6 SAN entries are decoded.
- Tests: 28 new tests, including fuzzed certificates, tampered signatures, a differential check against `openssl verify`, and handshakes with a local TLS server.

## [0.1.0]

- Initial state of the repository: study notes and the small tool projects listed in the README.
