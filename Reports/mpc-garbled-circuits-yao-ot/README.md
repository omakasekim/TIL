# Secure Multi-Party Computation: Yao's Garbled Circuits (Free-XOR) & 1-out-of-2 OT

> **Level:** PhD Year 1

## 1. Technical Overview

Yao's Garbled Circuits protocol enables two mutually distrusting parties (Alice and Bob) to evaluate an arbitrary Boolean circuit $C(A, B)$ without revealing their private inputs:

- **1-out-of-2 Diffie-Hellman Oblivious Transfer:** Over a prime-order subgroup ($q = 10^9 + 7, p = 44q + 1$; a toy size that gives no real security), Bob retrieves the exact 128-bit wire label $W_i^{b_i}$ for each of his input bits without Alice learning $b_i$ and without Bob learning $W_i^{1-b_i}$.
- **Point-and-Permute + Free-XOR:** Alice selects a global secret offset $\Delta$ with $\text{LSB}(\Delta) = 1$ so every wire pair $(W^0, W^1 = W^0 \oplus \Delta)$ carries opposite permute bits. Every **XOR gate** is evaluated locally as $W_{\text{out}} = W_a \oplus W_b$ with **0 ciphertexts**, while only **AND gates** transmit a 4-row SHA-256 garbled table.
- **Output Decoding:** Alice sends one bit, the permute bit of the output wire's 0-label. Sending both output labels would reveal $\Delta$, and Bob could then evaluate the circuit on inputs of his choice and search for Alice's value.
- **Yao's Millionaires' Problem (`A > B`):** Compiled into an exact $W$-bit comparator using 1 AND gate + 4 XOR gates per bit, reducing garbled table ciphertexts by nearly **80%**.

```mermaid
flowchart LR
    Alice["Alice (Garbler): Input A + Global Delta"] --> GC["Garble Circuit (Free-XOR + 4-Row AND)"]
    Alice --> OT["1-out-of-2 DH Oblivious Transfer"]
    Bob["Bob (Evaluator): Input B"] --> OT
    GC --> Eval["Bob Evaluates Garbled Circuit"]
    OT -->|"Bob's Wire Labels"| Eval
    Eval --> Out["Decoded Output Bit: 1 if A > B else 0"]
```

---

## 2. Proof-of-Concept & Verification

```bash
python3 Reports/mpc-garbled-circuits-yao-ot/poc.py
python3 -W error -m unittest discover -s Reports/mpc-garbled-circuits-yao-ot -v
```

---

## 3. Benchmark Results & Visual Analysis

### 3.1 Classic 4-Row Garbling vs. Free-XOR on $W$-Bit Millionaires' Comparator

| Bit-Width | Total Gates | AND Gates | XOR Gates | Classic Ciphertexts | Free-XOR Ciphertexts | Reduction | Total 2PC Bytes (Free-XOR + OT) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `4-bit` | 17 | 4 | 13 | 68 | **16** | **76.5%** | 505 B |
| `8-bit` | 37 | 8 | 29 | 148 | **32** | **78.4%** | 993 B |
| `16-bit` | 77 | 16 | 61 | 308 | **64** | **79.2%** | 1,969 B |
| `32-bit` | 157 | 32 | 125 | 628 | **128** | **79.6%** | 3,921 B |

The byte count covers Alice's input labels, the constant-one label, the garbled tables, the decode byte, and two 5-byte group elements plus two ciphertexts for each of Bob's bits.

![Garbled Circuit Ciphertexts](charts/garbled_circuit_ciphertexts.svg)

![Yao + OT Protocol Communication Cost](charts/yao_ot_protocol_cost.svg)
