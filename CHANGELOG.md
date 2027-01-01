# Changelog

All notable changes to the tool projects in this repository are recorded here.
Versions follow `0.MINOR.PATCH`: minor releases add features, patch releases fix bugs.

## [0.4.1] - 2027-01-02

Every CLI tool and every report was checked against independent calculations. All 20 standard library tools and 164 of the 185 reports needed a correction; the other 21 reports are unchanged. New tests cover each corrected program.

### Tools that did not do what they said
- **api-mock-server 0.1.1**: the command printed "Serving" and ended without serving. Route headers were ignored, and only GET and POST worked.
- **dns-propagation-tracker 0.1.1**, **ip-cidr-trie 0.1.1**, **git-squash-helper 0.1.1**, **markdown-link-auditor 0.1.1**, **log-anomaly-detector 0.1.1**, **regex-bench-fuzzer 0.1.1**: the command shown in the README crashed.
- **entropy-leak-detector 0.1.1**: it crashed on the first finding and missed 94% of random 32-digit hexadecimal keys.
- **sqlite-vault-kv 0.1.1**: a mistyped passphrase could overwrite entries, and values encrypted with an old passphrase stayed in the file after a change. Vaults of 0.1.0 still open. The main README called the cipher AES-GCM; it is SHA-256 in counter mode with HMAC-SHA256.
- **sandbox-audit-guard 0.1.1**: the checks for obfuscated commands never ran, and a log with its last record repeated had the same Merkle root. Hashing now follows RFC 6962, so roots differ from those of 0.1.0.
- **csv-sql-query 0.1.1**: ZIP code 01234 became 1234, empty cells counted as 0 in averages, and `.tsv` files were not split.
- **env-drift-checker 0.1.1**: a missing template counted as "in sync".
- **jwt-audit-toolkit 0.1.1**: tokens with a missing signature or a guessable secret gave no finding.
- **json-schema-infer 0.1.1**: arrays of objects lost all their properties.
- **pcap-flow-summarizer 0.1.1**: nanosecond captures, VLAN tags, IPv6 and IP options were misread or dropped without a word.
- **pra-containment 0.1.1**: the program did not start on Python 3.11. A "common-cause" failure was drawn separately for each control, and the copula was never used by the model.
- **sys-metric-daemon 0.1.1**: the README says that Prometheus can read it, but it printed one sample and ended. `--port` now serves `/metrics` on this computer.
- **bloom-filter-cli 0.2.1**: saving changed file permissions and replaced links; the reported error rate was wrong for repeated items.
- **cert-expiry-sentinel 0.2.1**: on Python 3.10 to 3.12 the chain sent by a server was not read.
- **cron-syntax-explainer 0.2.1**: wrong run times for a step in one day field with a limit in the other, such as `0 0 */2 * MON`.
- **math-video-engine 0.1.1**: objects were drawn from the first frame on and never changed shape, GIF files ran at the wrong speed, and several scenes showed wrong mathematics. These are the corrections of MATH 0.2.1.

### Reports: programs that accepted something false
- Verifiers that could be deceived, now rejected by test: MPC-in-the-head, WHIR, FRI, Groth16, KZG, Sumcheck, HyperNova, Lasso, zkVM memory checking, the FHE/ZK bridge, FROST, XMSS, SGX attestation, and the dependent type, proof-carrying code, Lean kernel and separation logic checkers.
- The garbled circuit revealed its global secret, OAEP gave away which check failed, the TFHE "bootstrap" used the secret key, and the "safe prime" of the TLS handshake was not one.
- The SSRF check let `127.1`, octal addresses and `localhost.` through. The eBPF verifier and the `tnum` domain accepted unsafe programs. The simplex and linear arithmetic solvers reported an unfinished run as a result.
- ARIES recovery rolled back a committed transaction. Journaling reused blocks and ignored committed replacements. SFENCE persisted stores made after the flush.

### Reports: published results that change
- Garbage collection: with the same heap for both collectors the generational one does 3.8x less work, not 233x, and at 50% survival it does more.
- Mamba against attention: 186x, not 671x, once the whole forward pass is timed.
- Hamiltonian Monte Carlo: 30.8x the samples per draw, not 18x. Learned index: 3.25x smaller than a B+Tree, not 6.4x. BBR: 15x less queueing than Reno, not 27x.
- LUF: 77.0% fewer interrupts for approach 2, not 86.3%. WHIR: proofs 1.5x to 2.05x smaller than FRI, and not "2x fewer queries".
- Decision trees, EDF and RMS scheduling, saga anomalies, HoneyBadger, Calvin, MoE load and several others have corrected tables. Each README holds the new numbers.
- Numbers that come from a model or from fixed example values now say so.

### Notes in C and C++
- Counting: a range of a single key counted 0. Rod cutting and matrix chain wrote past their arrays. Huffman failed for one symbol and took one bit too many when the number of symbols is a power of two. Dijkstra took vertices by number and not by distance. Assembly line, matrix chain, range minimum, `virtual.cpp` and `node.cpp` did not build, or not run cleanly, with a current compiler.
- `AlgAndDS/test_notes.py` compares thirteen solutions with brute force, also in CI.
- `mkscope.sh` could not run: its commands had lost their line breaks.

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
