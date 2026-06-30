# SAMBA-MPath 실험 데이터 정리

이 문서는 현재 workspace에 있는 실험 CSV와 보조 시뮬레이션 결과를 논문 작성용으로 요약한 것이다.

## 1. 데이터 파일

### 실제 Fabric/RSU 실험

위치:

```text
results_budget_grid/
```

주요 파일:

```text
query_summary.csv
query_log.csv
peer_breakdown.csv
fabric_overhead.csv
```

특징:

- RSU 3대
- Fabric chaincode control-plane 사용
- Python RSU HTTP data-plane 사용
- local file read / peer RSU HTTP fetch / IPFS gateway fetch 측정
- 10,000 query
- epoch size = 100 queries
- hotspot shift = 1,000 queries
- hotspot size = 400 blocks
- workload profile = high(alpha=1.5), low(alpha=0.5)
- K = 20, 100, 200
- L = K, 2K, 3K

CSV 상태:

```text
query_summary.csv rows = 72
18 scenarios x 4 methods = 72 rows
methods = full, light, samba-local, samba-mpath
errors = 0
```

### 보조 K/L 시뮬레이션

위치:

```text
results_l_sim/
```

주요 파일:

```text
kl_ratio_rsu_scaling.csv
```

특징:

- Fabric/IPFS/HTTP 제거
- K/L mechanism만 확인하는 lightweight simulation
- global moving hotspot workload
- RSU = 3, 5, 10
- alpha = 1.5, 0.5
- lambda = 0.8
- K = 10, 20, 100, 160, 200, 300
- L/K = 1, 1.5, 2, 2.5, 3

CSV 상태:

```text
kl_ratio_rsu_scaling.csv rows = 180
```

## 2. 실제 Fabric 실험 핵심 결과

### 대표 결과: high skew, K=20, L=40

```text
Light avg latency        = 4.146 ms
Full avg latency         = 0.579 ms
SAMBA-Local avg latency  = 3.377 ms
SAMBA-MPath avg latency  = 2.228 ms

SAMBA-MPath local hit    = 21.63%
SAMBA-MPath peer hit     = 43.07%
SAMBA-MPath served hit   = 64.70%
SAMBA-MPath external     = 35.30%

Storage vs Full          = 14.61%
Latency reduction vs Light       = 46.26%
Latency reduction vs SAMBA-Local = 34.03%
```

해석:

- 작은 K/L만으로도 peer hit가 크게 발생했다.
- Full 대비 약 14.6% 저장공간으로 Light 대비 약 46% 빠른 응답을 얻었다.
- high skew에서는 MPath가 IPFS/external fetch를 크게 줄인다.

### 대표 결과: high skew, K=100, L=200

```text
Light avg latency        = 4.070 ms
Full avg latency         = 0.586 ms
SAMBA-Local avg latency  = 3.206 ms
SAMBA-MPath avg latency  = 1.785 ms

SAMBA-MPath local hit    = 26.46%
SAMBA-MPath peer hit     = 51.06%
SAMBA-MPath served hit   = 77.52%
SAMBA-MPath external     = 22.48%

Storage vs Full          = 18.08%
Latency reduction vs Light       = 56.13%
Latency reduction vs SAMBA-Local = 44.32%
```

### 대표 결과: high skew, K=200, L=600

```text
Light avg latency        = 4.174 ms
Full avg latency         = 0.595 ms
SAMBA-Local avg latency  = 3.145 ms
SAMBA-MPath avg latency  = 1.628 ms

SAMBA-MPath local hit    = 28.20%
SAMBA-MPath peer hit     = 52.26%
SAMBA-MPath served hit   = 80.46%
SAMBA-MPath external     = 19.54%

Storage vs Full          = 22.40%
Latency reduction vs Light       = 61.01%
Latency reduction vs SAMBA-Local = 48.24%
```

### 대표 결과: low skew, K=20, L=40

```text
Light avg latency        = 3.846 ms
Full avg latency         = 0.565 ms
SAMBA-Local avg latency  = 3.753 ms
SAMBA-MPath avg latency  = 3.677 ms

SAMBA-MPath local hit    = 2.32%
SAMBA-MPath peer hit     = 4.03%
SAMBA-MPath served hit   = 6.35%
SAMBA-MPath external     = 93.65%

Storage vs Full          = 14.62%
Latency reduction vs Light       = 4.40%
Latency reduction vs SAMBA-Local = 2.03%
```

해석:

- low skew에서는 요청이 넓게 퍼져 작은 K/L로는 충분한 holder/path를 만들기 어렵다.
- peer hit가 존재하지만 high skew 대비 작다.

### 대표 결과: low skew, K=200, L=400

```text
Light avg latency        = 3.712 ms
Full avg latency         = 0.587 ms
SAMBA-Local avg latency  = 3.325 ms
SAMBA-MPath avg latency  = 2.947 ms

SAMBA-MPath local hit    = 14.35%
SAMBA-MPath peer hit     = 19.05%
SAMBA-MPath served hit   = 33.40%
SAMBA-MPath external     = 66.60%

Storage vs Full          = 22.43%
Latency reduction vs Light       = 20.60%
Latency reduction vs SAMBA-Local = 11.37%
```

해석:

- low skew에서는 K/L을 키워야 served hit가 의미 있게 증가한다.
- 그래도 Full 대비 22.4% 저장공간으로 Light 대비 약 20.6% latency 감소를 얻었다.

## 3. 실제 실험의 best point

### High skew

최저 latency:

```text
scenario = profile=high,K=200,L=600
avg latency = 1.628 ms
served hit = 80.46%
storage vs Full = 22.40%
```

최고 served hit:

```text
scenario = profile=high,K=200,L=200
served hit = 80.46%
avg latency = 1.700 ms
storage vs Full = 22.40%
```

### Low skew

최저 latency 및 최고 served hit:

```text
scenario = profile=low,K=200,L=400
avg latency = 2.947 ms
served hit = 33.40%
storage vs Full = 22.43%
```

## 4. L 증가 효과 해석

실제 3-RSU Fabric 실험에서 L 증가 효과는 제한적이었다.

예시:

```text
High, K=100:
L=100 peer hit = 51.06%
L=200 peer hit = 51.06%
L=300 peer hit = 51.06%

Low, K=100:
L=100 peer hit = 11.65%
L=200 peer hit = 13.22%
L=300 peer hit = 13.22%
```

해석:

- L은 path exposure budget이다.
- K가 payload holder 후보를 만든다.
- L은 그 holder-backed 후보 중 몇 개를 MPath에 노출할지 결정한다.
- 현재 3-RSU 실험에서는 `L=K`부터 유효한 holder-backed path 대부분이 잡혀서 L 증가가 빠르게 포화된다.
- 따라서 실제 Fabric 실험의 핵심은 L 증가 자체보다 `MPath 유무`가 IPFS fetch를 peer fetch로 대체했다는 점이다.

## 5. 보조 시뮬레이션: RSU 수와 L/K 효과

보조 시뮬레이션 목적:

```text
3-RSU 실제 Fabric 실험에서 L 효과가 약하게 보인 이유를 설명한다.
Fabric/IPFS latency를 제거하고, K/L mechanism만 관찰한다.
```

### K=100, lambda=0.8, alpha=1.5

Peer hit ratio:

| RSU 수 | L/K=1 | L/K=1.5 | L/K=2 | L/K=2.5 | L/K=3 |
|---:|---:|---:|---:|---:|---:|
| 3  | 55.11% | 55.77% | 55.91% | 55.92% | 55.92% |
| 5  | 65.49% | 65.96% | 66.16% | 66.17% | 66.17% |
| 10 | 73.77% | 74.34% | 74.56% | 74.57% | 74.57% |

해석:

- 집중 분포에서는 L/K=1부터 대부분의 useful path가 잡힌다.
- L/K를 더 키워도 수확 체감이 빠르다.
- RSU 수가 많을수록 peer hit baseline 자체는 증가한다.

### K=100, lambda=0.8, alpha=0.5

Peer hit ratio:

| RSU 수 | L/K=1 | L/K=1.5 | L/K=2 | L/K=2.5 | L/K=3 |
|---:|---:|---:|---:|---:|---:|
| 3  | 21.82% | 28.17% | 34.06% | 39.89% | 44.48% |
| 5  | 25.85% | 33.57% | 40.19% | 45.92% | 50.84% |
| 10 | 29.37% | 38.05% | 45.47% | 52.02% | 57.55% |

해석:

- 분산 분포에서는 L/K 증가 효과가 명확하다.
- RSU 수가 많을수록 holder 후보가 많아져 L/K 증가가 더 큰 peer hit 증가로 이어진다.
- 이 결과는 3-RSU 실제 실험에서 L 효과가 작게 나온 것이 구조상 포화 때문임을 보조적으로 설명한다.

## 6. Fabric control-plane overhead

`fabric_overhead.csv` 기준 평균 latency:

```text
SubmitAccessSummaryTx  count = 5400, avg = 63.73 ms
FinalizeShardEpoch     count = 1800, avg = 216.45 ms
GetMPathSnapshot       count = 1800, avg = 46.24 ms
```

주의:

- 현재 CSV는 이전 per-RSU `SubmitAccessSummaryTx` 구조 결과다.
- 이후 체인코드에 `BatchSubmitAccessSummaryTx`를 추가했으므로, 새로 돌리면 epoch당 submit invoke 수는 줄어든다.
- 논문에서는 control-plane이 real-time query path 밖에 있다는 점을 강조하면 된다.

## 7. 생성된 그래프 파일

### 실제 Fabric 실험 그래프

위치:

```text
results_budget_grid/figures_paper/
```

주요 파일:

```text
fig10_budget_low_served_storage.svg
fig11_budget_high_served_storage.svg
fig12_budget_l2_three_panel.svg
fig1_method_latency.svg
fig2_fabric_overhead.svg
fig3_peer_external_effect.svg
fig4_latency_storage_tradeoff.svg
paper_plot_summary.csv
```

### 보조 시뮬레이션 그래프

위치:

```text
results_l_sim/figures_aux/
```

주요 파일:

```text
fig_aux1_l_ratio_peer_by_rsu.svg
fig_aux2_k_lratio_served.svg
aux_plot_summary.csv
```

## 8. 논문용 메시지 정리

### 실제 Fabric/RSU 실험에서 주장할 것

```text
SAMBA-MPath는 Light보다 낮은 latency를 보이며, Full보다 훨씬 낮은 저장공간만 사용한다.
MPath는 local miss 중 상당수를 peer fetch로 전환하여 IPFS/external fetch를 줄인다.
high skew에서는 작은 K/L로도 높은 served hit를 달성한다.
low skew에서는 요청이 넓게 퍼져 K/L을 키워야 하지만, 여전히 Full 대비 작은 저장공간으로 latency 개선을 얻는다.
```

### 보조 시뮬레이션에서 주장할 것

```text
K는 payload holder availability를 만든다.
L은 holder-backed path exposure를 조절한다.
L/K 증가 효과는 분산 분포(alpha=0.5)와 더 큰 RSU 수에서 뚜렷해진다.
3-RSU 실제 prototype에서 L 효과가 약한 것은 L이 의미 없어서가 아니라, 작은 shard에서 useful holder-backed path가 빠르게 포화되기 때문이다.
```

### 한 줄 요약

```text
실제 Fabric prototype은 SAMBA-MPath의 latency/storage 이득을 보여주고,
보조 시뮬레이션은 K와 L의 구조적 역할 및 RSU 규모에 따른 L sensitivity를 설명한다.
```
