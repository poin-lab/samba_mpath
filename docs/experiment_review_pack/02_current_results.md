# 02. 현재 결과 정리

## 실제 Fabric/RSU 실험 상태

원본 위치:

```text
../results_budget_grid/
```

상태:

```text
query_summary.csv = 72 rows
18 scenarios x 4 methods
errors = 0
```

완료된 K/L:

```text
K = 20, 100, 200
L = K, 2K, 3K
profile = high(alpha=1.5), low(alpha=0.5)
```

## High skew 대표 결과

| K | L | served hit | avg e2e | storage vs Full | Light 대비 개선 |
|---:|---:|---:|---:|---:|---:|
| 20 | 40 | 64.70% | 2.228 ms | 14.61% | 46.26% |
| 100 | 200 | 77.52% | 1.785 ms | 18.08% | 56.13% |
| 200 | 600 | 80.46% | 1.628 ms | 22.40% | 61.01% |

해석:

```text
high skew에서는 작은 K/L만으로도 peer hit가 크게 발생한다.
MPath가 external fetch를 peer fetch로 바꾸면서 latency가 크게 줄어든다.
```

## Low skew 대표 결과

| K | L | served hit | avg e2e | storage vs Full | Light 대비 개선 |
|---:|---:|---:|---:|---:|---:|
| 20 | 40 | 6.35% | 3.677 ms | 14.62% | 4.40% |
| 100 | 200 | 21.57% | 3.287 ms | 18.10% | 11.38% |
| 200 | 400 | 33.40% | 2.947 ms | 22.43% | 20.60% |

해석:

```text
low skew에서는 요청이 넓게 퍼져 작은 K/L로는 holder와 path가 부족하다.
K/L을 키울수록 served hit가 올라가고 latency도 줄지만, high skew보다 수확이 느리다.
```

## 경로별 latency

보완 집계 파일:

```text
path_latency_summary.csv
```

현재 전체 평균:

| Profile | Method | Path | Avg e2e | P95 e2e |
|---|---|---|---:|---:|
| high | Full | P_local | 0.586 ms | 0.764 ms |
| high | Light | P_external | 4.087 ms | 5.360 ms |
| high | SAMBA-MPath | P_local | 0.627 ms | 0.824 ms |
| high | SAMBA-MPath | P_peer | 1.198 ms | 1.479 ms |
| high | SAMBA-MPath | P_external | 4.667 ms | 6.725 ms |
| low | Full | P_local | 0.586 ms | 0.764 ms |
| low | Light | P_external | 3.843 ms | 4.801 ms |
| low | SAMBA-MPath | P_local | 0.659 ms | 0.834 ms |
| low | SAMBA-MPath | P_peer | 1.259 ms | 1.508 ms |
| low | SAMBA-MPath | P_external | 3.926 ms | 4.838 ms |

논문 연결:

```text
P_local < P_peer < P_external 순서가 명확하다.
SAMBA-MPath의 latency 개선은 P_external을 P_peer로 대체하는 데서 나온다.
```

## Fabric control-plane overhead

보완 집계 파일:

```text
fabric_overhead_summary.csv
```

| Operation | Count | Avg | Median | P95 |
|---|---:|---:|---:|---:|
| SubmitAccessSummaryTx | 5400 | 63.73 ms | 61.89 ms | 89.05 ms |
| FinalizeShardEpoch | 1800 | 216.45 ms | 187.25 ms | 289.00 ms |
| GetMPathSnapshot | 1800 | 46.24 ms | 45.76 ms | 52.93 ms |

주의:

```text
이 CSV는 기존 per-RSU SubmitAccessSummaryTx 결과다.
현재 chaincode에는 BatchSubmitAccessSummaryTx가 추가되어 있으므로 새 run에서는 submit invoke 수가 줄어들 수 있다.
```

논문에서는 control-plane overhead가 real-time query path 밖에 있다는 점을 강조하면 된다.

## 보조 시뮬레이션 핵심

보완 집계 파일:

```text
aux_k100_lratio_summary.csv
```

조건:

```text
K = 100
lambda = 0.8
L/K = 1, 1.5, 2, 2.5, 3
RSU = 3, 5, 10
```

### alpha=1.5 peer hit

| RSU | L/K=1 | L/K=2 | L/K=3 |
|---:|---:|---:|---:|
| 3 | 55.11% | 55.91% | 55.92% |
| 5 | 65.49% | 66.16% | 66.17% |
| 10 | 73.77% | 74.56% | 74.57% |

해석:

```text
집중 분포에서는 L/K=1부터 대부분 포화된다.
```

### alpha=0.5 peer hit

| RSU | L/K=1 | L/K=2 | L/K=3 |
|---:|---:|---:|---:|
| 3 | 21.82% | 34.06% | 44.48% |
| 5 | 25.85% | 40.19% | 50.84% |
| 10 | 29.37% | 45.47% | 57.55% |

해석:

```text
분산 분포에서는 L/K 증가가 peer hit를 크게 올린다.
RSU 수가 늘수록 peer sharing 후보가 많아져 L 효과가 더 뚜렷해진다.
```
