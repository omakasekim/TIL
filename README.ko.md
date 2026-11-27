# TIL — 컴퓨터공학 · 시스템 엔지니어링 리서치 아카이브

[English README](README.md)

**학부 3학년부터 박사 5년차 수준까지** 전 영역의 컴퓨터공학·시스템 연구 주제를 **185개의 실행 가능한 PoC 기술 리포트**([`Reports/`](Reports/))로 정리하고, **21개의 CLI 엔지니어링 도구** 및 학부 기초 아카이브를 통합한 레포지토리입니다.

---

## 핵심 구성

| 구분 | 수량 | 설명 |
| :--- | ---: | :--- |
| **`Reports/` 기술 리포트** | **185개** | 커널 리서치 5개 + 연차별(학부 3–4학년, 석사 1–2년차, 박사 1–5년차) 각 20개씩 평면 배치 (`Reports/<topic-slug>/`) |
| **자동 생성 SVG 차트** | **371개** | 외부 패키지 없이 `scripts/svg_charts.py`로 벤치마크 실측치를 렌더링 |
| **CLI 엔지니어링 도구** | **21개** | `bloom-filter-cli`, `cert-expiry-sentinel`, `cron-syntax-explainer`, `math-video-engine` 등 독립 실행 도구 |
| **학부 1–2학년 아카이브** | **11개 폴더** | `AlgAndDS/`, `Web/`, `Java/`, `KopringBootAws/`, `DeepLearning/`, `rustStudy/`, `goStudy/` 등 보존 |

## 다루는 기술 영역 (`Reports/` 185개)
- **운영체제 · 리눅스 커널:** `v6.17–v7.2` mitigations/Proxy Execution, LUF(Lazy Unmap Flush), `glfs.ko`, eBPF/`netkit`/`bpf_arena`, `syzkaller`, RCU, `io_uring`, `sched_ext`, EPT/IVC, CXL 메모리 풀링, seL4 Capability
- **분산 시스템 · 스토리지:** Raft, Paxos/Multi-Paxos, EPaxos, CRDT, Spanner TrueTime, PBFT/HotStuff, Narwhal/Bullshark, HoneyBadgerBFT, LSM-Tree, MVCC SSI, ARIES, Calvin, ZNS NVMe
- **컴파일러 · 정형 검증:** SSA, Abstract Interpretation (Interval/Octagon/`tnum`), CDCL SAT + RUP 증명, SMT(EUF/Simplex), IC3/PDR, E-Graphs, Separation Logic, Dependent Types, MBA 역난독화, CROWN/IBP 신경망 검증
- **암호학 · 영지식 · 양자컴퓨팅:** R1CS/Groth16/PLONK/FRI/Circle-STARK/WHIR/Nova/HyperNova/Binius/LatticeFold, Ring-LWE/NTT, LLL/BKZ, BFV/CKKS/TFHE, FROST/VSS/Shamir, Grover/QFT/Surface Code/qLDPC
- **ML 시스템 · 이론:** Autograd, FlashAttention, PagedAttention, Speculative Decoding, LoRA, Ring-AllReduce, Megatron TP, ZeRO, MoE, Mamba Parallel Scan, Ring Attention, MXFP4, Chinchilla Scaling Laws

## 전체 검증 실행

```bash
# 185개 Reports PoC·SVG 차트 생성·단위 테스트 + 20개 표준라이브러리 CLI 도구 통합 검증 (-W error)
python3 scripts/verify_all.py

# math-video-engine 테스트 (pytest)
cd math-video-engine && pytest -q
```

전체 185개 리포트의 연차별 목차 및 링크는 [README.md](README.md)를 참고하세요.
