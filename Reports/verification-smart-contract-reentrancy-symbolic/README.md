# Smart Contract Verification: Symbolic Execution for Reentrancy Detection

> **Level:** PhD Year 5

## 1. Technical Overview

**Reentrancy** occurs when a smart contract performs an external `CALL` to an untrusted callee before committing its own state updates (`SSTORE`), allowing the callee's fallback handler to re-enter the vulnerable function with stale storage balances. Static pattern matchers produce high false-positive rates; **symbolic execution** forks over the behaviour of the untrusted callee to synthesize counterexample traces. This model forks only the callee's choice (return or re-enter); balances and amounts are concrete integers, so a verdict covers the given deposit, vault and depth bound:

- **EVM-Like State Machine:** Tracks persistent storage (`balances`, `mutex`), contract ETH balance, extracted ETH, call-stack depth, and the execution trace across balance checks, storage writes, external calls, and lock operations. A debit below zero empties the balance, as in unchecked pre-0.8 Solidity code; with checked subtraction the nested drain would revert.
- **Adversarial Fallback Forking:** At every external `CALL` up to a bounded reentrancy depth $d$, the engine forks execution into (1) normal return and (2) recursive re-entry into `withdraw()`, checking the conservation invariant $\text{attacker\_eth} \le \text{initial\_deposit}$.
- **Defense Verification:** Distinguishes vulnerable withdraw-before-debit contracts (`DAO-Vulnerable`) from **Checks-Effects-Interactions (CEI)** (`CEI-Protected`) and **Reentrancy Guard** (`Mutex-Guard`) implementations, proving zero excess ETH extraction across all explored paths.

```mermaid
flowchart LR
    INIT["Initial State (Deposit = 20 ETH, Vault = 100 ETH)"] --> EXEC["Execute Bytecode (SLOAD / CALL / SSTORE)"]
    EXEC --> CALL{"External CALL Reached?"}
    CALL -->|Branch 1| RET["Return & Commit SSTORE"]
    CALL -->|Branch 2: depth < d| REENT["Fork: Re-enter withdraw()"]
    REENT --> EXEC
    RET --> INV{"Invariant: stolen <= 20 ETH?"}
    INV -->|Violated| EXPLOIT["Emit Counterexample Exploit Trace"]
    INV -->|Satisfied| SAFE["Path Verified Safe"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/verification-smart-contract-reentrancy-symbolic/poc.py
python3 -W error -m unittest discover -s Reports/verification-smart-contract-reentrancy-symbolic -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Contract Security Verification Summary (Max Reentrancy Depth $d = 4$)

| Contract Variant | Vulnerable | Paths Explored | Max Extracted ETH | Exploit Trace Steps | Analysis Time (ms) |
| :--- | :--- | ---: | ---: | ---: | ---: |
| `DAO-Vulnerable` | `True` | 5 | `100` | 16 | `0.031` |
| `CEI-Protected` | `False` | 2 | `20` | 0 | `0.004` |
| `Mutex-Guard` | `False` | 2 | `20` | 0 | `0.004` |

### 3.2 Reentrancy Depth Scaling on `DAO-Vulnerable`

| Max Re-entry Depth ($d$) | Max Extracted ETH | Paths Explored | Analysis Time (ms) |
| ---: | ---: | ---: | ---: |
| `1` | `40` | 2 | `0.005` |
| `2` | `60` | 3 | `0.008` |
| `3` | `80` | 4 | `0.012` |
| `4` | `100` | 5 | `0.017` |

- **Exploit Synthesis:** On `DAO-Vulnerable`, each additional re-entry depth drains an extra `20 ETH` until the entire `100 ETH` vault is depleted at depth `4` (16-step trace), whereas both `CEI-Protected` and `Mutex-Guard` cap extraction strictly at the legitimate `20 ETH` deposit.

![Reentrancy Extraction Comparison](charts/reentrancy_extraction.svg)

![Reentrancy Depth vs Vault Drain](charts/reentry_depth_drain.svg)
