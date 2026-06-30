# SAMBA-MPath 보조 시뮬레이션 데이터 정리

이 문서는 실제 Fabric/RSU 실험과 분리해서, K/L 구조가 어떻게 동작하는지 확인하기 위한 lightweight simulation 결과만 정리한 것이다.

## 1. 보조 시뮬레이션 목적

실제 Fabric 실험은 RSU 3대에서 수행했기 때문에 L을 키워도 peer hit가 빠르게 포화되는 경향이 있었다.

보조 시뮬레이션의 목적은 다음이다.

```text
Fabric/IPFS/HTTP latency를 제거하고,
RSU 수, K, L, Zipf 분포, 시간 감쇠(lambda)가
local hit / peer hit / external fetch에 주는 영향을 구조적으로 확인한다.
```

즉, 이 결과는 실제 성능 측정값이 아니라 K/L mechanism을 설명하는 보조 지표다.

## 2. 데이터 파일

위치:

```text
results_l_sim/
```

주요 CSV:

```text
kl_ratio_rsu_scaling.csv
l_budget_lambda_summary.csv
l_budget_sim_summary.csv
regional_vs_global_summary.csv
```

생성된 그래프:

```text
results_l_sim/figures_aux/
fig_aux1_l_ratio_peer_by_rsu.svg
fig_aux2_k_lratio_served.svg
aux_plot_summary.csv
```

## 3. 기본 설정

공통 설정:

```text
blocks = 2,000
queries = 10,000
epoch size = 100 queries
hotspot size = 400 blocks
hotspot shift = 1,000 queries
seed fixed
```

핵심 변수:

```text
RSU 수 = 3, 5, 10
alpha = 1.5, 0.5
K = 10, 20, 100, 160, 200, 300
L/K = 1, 1.5, 2, 2.5, 3
lambda = 0.8
```

의미:

- `alpha=1.5`: 요청이 소수 block에 집중되는 high skew
- `alpha=0.5`: 요청이 넓게 퍼지는 low skew
- `K`: RSU별 payload cache budget
- `L`: MPath path exposure budget
- `lambda`: epoch 간 G/F score 감쇠 계수

## 4. 핵심 결과 1: 집중 분포에서는 L 효과가 빨리 포화됨

조건:

```text
alpha = 1.5
K = 100
lambda = 0.8
```

Peer hit ratio:

| RSU 수 | L/K=1 | L/K=1.5 | L/K=2 | L/K=2.5 | L/K=3 |
|---:|---:|---:|---:|---:|---:|
| 3  | 55.11% | 55.77% | 55.91% | 55.92% | 55.92% |
| 5  | 65.49% | 65.96% | 66.16% | 66.17% | 66.17% |
| 10 | 73.77% | 74.34% | 74.56% | 74.57% | 74.57% |

Served hit ratio:

| RSU 수 | L/K=1 | L/K=1.5 | L/K=2 | L/K=2.5 | L/K=3 |
|---:|---:|---:|---:|---:|---:|
| 3  | 82.91% | 83.57% | 83.71% | 83.72% | 83.72% |
| 5  | 83.07% | 83.54% | 83.74% | 83.75% | 83.75% |
| 10 | 82.89% | 83.46% | 83.68% | 83.69% | 83.69% |

해석:

- 집중 분포에서는 hot block이 적다.
- `L=K` 정도만 되어도 useful path가 대부분 MPath에 들어간다.
- L을 더 키워도 peer hit 증가가 작다.
- 따라서 high skew에서는 작은 K/L로 충분하다는 주장을 뒷받침한다.

## 5. 핵심 결과 2: 분산 분포에서는 L/K 효과가 크게 나타남

조건:

```text
alpha = 0.5
K = 100
lambda = 0.8
```

Peer hit ratio:

| RSU 수 | L/K=1 | L/K=1.5 | L/K=2 | L/K=2.5 | L/K=3 |
|---:|---:|---:|---:|---:|---:|
| 3  | 21.82% | 28.17% | 34.06% | 39.89% | 44.48% |
| 5  | 25.85% | 33.57% | 40.19% | 45.92% | 50.84% |
| 10 | 29.37% | 38.05% | 45.47% | 52.02% | 57.55% |

Served hit ratio:

| RSU 수 | L/K=1 | L/K=1.5 | L/K=2 | L/K=2.5 | L/K=3 |
|---:|---:|---:|---:|---:|---:|
| 3  | 44.23% | 50.58% | 56.47% | 62.30% | 66.89% |
| 5  | 42.37% | 50.09% | 56.71% | 62.44% | 67.36% |
| 10 | 38.21% | 46.89% | 54.31% | 60.86% | 66.39% |

해석:

- 분산 분포에서는 요청 대상이 넓게 퍼진다.
- 한 RSU의 K만으로는 local hit를 충분히 만들기 어렵다.
- L을 키우면 다른 RSU의 holder를 더 많이 노출할 수 있어서 peer hit가 증가한다.
- 특히 RSU 수가 많을수록 peer 후보가 늘어나므로 L/K 증가 효과가 더 명확하다.

## 6. 핵심 결과 3: K와 L의 역할은 다름

조건:

```text
L/K = 2
lambda = 0.8
```

### alpha=1.5

| RSU 수 | K | local hit | peer hit | served hit |
|---:|---:|---:|---:|---:|
| 3 | 10  | 24.76% | 48.75% | 73.51% |
| 3 | 100 | 27.80% | 55.91% | 83.71% |
| 3 | 300 | 29.47% | 55.92% | 85.39% |
| 10 | 10  | 8.39% | 64.48% | 72.87% |
| 10 | 100 | 9.12% | 74.56% | 83.68% |
| 10 | 300 | 9.98% | 74.57% | 84.55% |

### alpha=0.5

| RSU 수 | K | local hit | peer hit | served hit |
|---:|---:|---:|---:|---:|
| 3 | 10  | 5.12% | 8.36% | 13.48% |
| 3 | 100 | 22.41% | 34.06% | 56.47% |
| 3 | 300 | 27.85% | 51.42% | 79.27% |
| 10 | 10  | 3.42% | 11.20% | 14.62% |
| 10 | 100 | 8.84% | 45.47% | 54.31% |
| 10 | 300 | 10.05% | 68.75% | 78.80% |

해석:

- K는 payload holder availability를 만든다.
- L은 그 holder-backed block 중 MPath에 노출되는 범위를 정한다.
- K가 너무 작으면 L을 키워도 peer 후보 자체가 부족하다.
- 반대로 K가 어느 정도 있으면 L 증가가 peer hit를 크게 끌어올릴 수 있다.

## 7. lambda 감쇠 효과

조건:

```text
alpha = 0.5
K = 100
L = 600
```

| RSU 수 | lambda | peer hit | served hit | final MPath entries |
|---:|---:|---:|---:|---:|
| 3  | 0.3 | 45.73% | 68.83% | 300 |
| 3  | 0.5 | 45.46% | 68.72% | 300 |
| 3  | 0.8 | 44.48% | 66.89% | 300 |
| 10 | 0.3 | 68.59% | 77.69% | 525 |
| 10 | 0.5 | 68.62% | 77.79% | 600 |
| 10 | 0.8 | 68.75% | 77.59% | 600 |

해석:

- 현재 moving hotspot 조건에서는 lambda 변화보다 K/L과 RSU 수의 영향이 더 크다.
- lambda는 path 갱신 민감도를 조절하는 보조 변수로 해석하는 것이 적절하다.
- 논문 메인 결과로 크게 밀기보다는, “time-decayed G score를 사용해 epoch별 변화에 대응 가능하다” 정도로 두는 편이 안전하다.

## 8. global vs regional workload 비교

조건:

```text
alpha = 0.5
lambda = 0.8
K = 100
L = 600
regional_prob = 0.8
```

| RSU 수 | workload | local hit | peer hit | served hit | external |
|---:|---|---:|---:|---:|---:|
| 3  | global   | 22.41% | 44.48% | 66.89% | 33.11% |
| 3  | regional | 24.63% | 7.15%  | 31.78% | 68.22% |
| 10 | global   | 8.84%  | 68.75% | 77.59% | 22.41% |
| 10 | regional | 18.22% | 27.57% | 45.79% | 54.21% |

해석:

- global workload는 여러 RSU가 같은 hot block을 요청하므로 peer sharing 효과가 크게 나온다.
- regional workload는 각 RSU 요청이 자기 지역에 묶이기 때문에 local hit는 늘 수 있지만 peer hit는 줄어든다.
- SAMBA-MPath의 peer path 효과는 shard 내부에서 관심 block이 겹칠수록 커진다.

## 9. Best point

### alpha=1.5

| RSU 수 | K | L | local hit | peer hit | served hit |
|---:|---:|---:|---:|---:|---:|
| 3  | 300 | 900 | 29.47% | 56.00% | 85.47% |
| 5  | 300 | 900 | 19.23% | 66.22% | 85.45% |
| 10 | 300 | 900 | 9.98%  | 74.64% | 84.62% |

### alpha=0.5

| RSU 수 | K | L | local hit | peer hit | served hit |
|---:|---:|---:|---:|---:|---:|
| 3  | 300 | 750 | 27.85% | 51.46% | 79.31% |
| 5  | 300 | 750 | 18.45% | 60.94% | 79.39% |
| 10 | 300 | 750 | 10.05% | 68.81% | 78.86% |

주의:

- 이 best point는 순수 hit ratio 기준이다.
- 저장공간까지 고려하면 더 작은 K/L 조합이 효율적인 operating point가 될 수 있다.

## 10. 논문에 넣을 메시지

보조 시뮬레이션의 역할:

```text
실제 Fabric prototype은 3 RSU에서 latency/storage 이득을 검증한다.
보조 시뮬레이션은 RSU 규모와 workload 분포가 바뀔 때 K/L의 구조적 역할이 어떻게 달라지는지 설명한다.
```

핵심 주장:

```text
K는 RSU-local payload materialization의 강도이고,
L은 ledger-driven MPath materialization의 범위다.

집중 분포에서는 작은 K/L로도 높은 served hit를 얻는다.
분산 분포에서는 L/K를 키울수록 peer hit가 증가하며,
RSU 수가 많을수록 MPath의 peer sharing 효과가 커진다.

따라서 K와 L은 고정 상수가 아니라,
epoch별 AccessSummaryTx로 관찰되는 F/G 분포에 따라 조절되어야 한다.
```

한 줄 요약:

```text
보조 시뮬레이션은 SAMBA-MPath에서 K는 payload holder를 만들고 L은 peer path exposure를 넓히며, 이 둘의 적절한 비율이 workload skew와 RSU 규모에 따라 달라진다는 점을 보여준다.
```
