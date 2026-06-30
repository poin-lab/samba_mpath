# 03. 논문 출력물 및 보완 작업

## 논문 그림 제안

### Figure 1. 실제 Fabric 실험: served hit vs latency

목적:

```text
SAMBA-MPath가 Light보다 빠르고 Full보다 가볍다는 점을 보여준다.
```

데이터:

```text
../results_budget_grid/query_summary.csv
selected_method_summary.csv
```

축:

```text
x = served_hit_ratio
y = avg_e2e_ms
marker/color = method
panel 또는 color = alpha profile
```

포함 method:

```text
Light
Full
SAMBA-Local
SAMBA-MPath
```

### Figure 2. 보조 시뮬레이션: L/K vs peer hit

목적:

```text
3-RSU에서는 L이 빠르게 포화되지만,
RSU 수가 늘고 low skew일 때 L/K 증가가 peer hit를 크게 올린다는 점을 보여준다.
```

데이터:

```text
alpha3_k100_lratio_summary.csv
../results_l_sim/figures_alpha3/fig_alpha3_lratio_peer.svg
```

구성:

```text
left panel = alpha=1.5
middle panel = alpha=1.0
right panel = alpha=0.5
x = L/K
y = peer_hit_ratio
line = RSU count 3, 5, 10
```

예상 메시지:

```text
alpha=1.5: 거의 수평, L/K=1에서 포화
alpha=1.0: 중간 형태
alpha=0.5: 우상향, RSU 수가 많을수록 peer hit 증가
```

### Figure 3. K/L budget tradeoff

목적:

```text
K와 L이 storage/served hit tradeoff를 만든다는 점을 보여준다.
```

데이터:

```text
../results_l_sim/kl_ratio_alpha3_rsu_scaling.csv
../results_l_sim/figures_alpha3/fig_main_kl_hit_scatter.svg
../results_l_sim/figures_alpha3/fig_alpha3_k_l_scatter.svg
../results_l_sim/figures_alpha3/fig_alpha3_kl_operating_scatter.svg
../results_l_sim/figures_alpha3/fig_alpha_panel_k_hit.svg
```

축:

```text
x = K (% of 2,000 blocks)
y = served_hit_ratio
color = alpha
marker size = L/K
panel = RSU count
```

논문 컬럼용 단일 그림:

```text
fig_main_kl_hit_scatter.svg
```

이 그림은 다음 인코딩을 사용한다.

```text
x = K
y = served hit ratio
color = RSU count
shape = alpha
line = L/K=2
faint points = all L/K values
```

요청한 3패널 버전:

```text
fig_alpha_panel_k_hit.svg
```

이 그림은 다음 인코딩을 사용한다.

```text
panel = alpha=1.5 / 1.0 / 0.5
x = K
y = served hit ratio
color = RSU count
line = L/K=2
faint vertical spread = all L/K values at same K
```

분포별 local/peer 분리 그림:

```text
../results_l_sim/figures_alpha3/split_metrics/fig_alpha1p5_local_hit.svg
../results_l_sim/figures_alpha3/split_metrics/fig_alpha1p5_peer_hit.svg
../results_l_sim/figures_alpha3/split_metrics/fig_alpha1p0_local_hit.svg
../results_l_sim/figures_alpha3/split_metrics/fig_alpha1p0_peer_hit.svg
../results_l_sim/figures_alpha3/split_metrics/fig_alpha0p5_local_hit.svg
../results_l_sim/figures_alpha3/split_metrics/fig_alpha0p5_peer_hit.svg
```

이 6개 그림은 다음 인코딩을 사용한다.

```text
one figure per alpha and metric
x = K
y = local_hit_ratio or peer_hit_ratio
color = RSU count
line/marker = L/K=2, L/K=3
```

대비를 더 크게 보기 위한 L/K=1 vs L/K=3 버전:

```text
../results_l_sim/figures_alpha3/split_metrics_l1_l3/fig_alpha1p5_local_hit.svg
../results_l_sim/figures_alpha3/split_metrics_l1_l3/fig_alpha1p5_peer_hit.svg
../results_l_sim/figures_alpha3/split_metrics_l1_l3/fig_alpha1p0_local_hit.svg
../results_l_sim/figures_alpha3/split_metrics_l1_l3/fig_alpha1p0_peer_hit.svg
../results_l_sim/figures_alpha3/split_metrics_l1_l3/fig_alpha0p5_local_hit.svg
../results_l_sim/figures_alpha3/split_metrics_l1_l3/fig_alpha0p5_peer_hit.svg
```

local + peer를 합친 served hit 버전:

```text
../results_l_sim/figures_alpha3/served_l1_l3/fig_alpha1p5_served_hit.svg
../results_l_sim/figures_alpha3/served_l1_l3/fig_alpha1p0_served_hit.svg
../results_l_sim/figures_alpha3/served_l1_l3/fig_alpha0p5_served_hit.svg
```

주의:

```text
alpha=1.0 포함 보조 시뮬레이션 실행 완료.
```

## 논문 표 제안

### Table 1. Method별 성능 비교

데이터:

```text
selected_method_summary.csv
```

컬럼:

```text
profile
method
K
L
avg_e2e_ms
p95_e2e_ms
local_hit_ratio
peer_hit_ratio
served_hit_ratio
external_fetch_ratio
storage_ratio_vs_full
```

### Table 2. Path별 latency

데이터:

```text
path_latency_summary.csv
```

컬럼:

```text
profile
method
path
count
avg_e2e_ms
p95_e2e_ms
```

논문 식과 직접 연결:

```text
P_local
P_peer
P_external
```

### Table 3. Fabric control-plane overhead

데이터:

```text
fabric_overhead_summary.csv
```

컬럼:

```text
operation
count
avg_ms
median_ms
p95_ms
```

본문 메시지:

```text
Fabric control-plane은 query fast path 밖에서 epoch 단위로 수행된다.
```

## 보완할 것

### 1. 경로별 latency는 이미 집계 완료

완료 파일:

```text
path_latency_summary.csv
```

논문에 바로 넣을 수 있다.

### 2. epoch별 MPath 적응성은 집계 완료

완료 파일:

```text
epoch_served_hit_summary.csv
```

다만 논문 그림으로 쓸지는 선택이다.

권장 사용:

```text
본문에서 "epoch 단위로 MPath가 갱신된다"는 설명을 보강하는 보조 그림 또는 appendix.
```

### 3. hotspot window별 적응성은 집계 완료

완료 파일:

```text
hotspot_window_summary.csv
```

권장 사용:

```text
핫스팟 이동 직후 served hit가 흔들리고, 이후 다시 안정화되는지 확인하는 용도.
```

### 4. alpha=1.0 보조 시뮬레이션

상태:

```text
완료
```

산출물:

```text
../results_l_sim/kl_ratio_alpha3_rsu_scaling.csv
../results_l_sim/figures_alpha3/fig_alpha3_lratio_peer.svg
../results_l_sim/figures_alpha3/fig_alpha3_k_l_scatter.svg
../results_l_sim/figures_alpha3/fig_alpha3_kl_operating_scatter.svg
../results_l_sim/figures_alpha3/fig_main_kl_hit_scatter.svg
../results_l_sim/figures_alpha3/fig_alpha_panel_k_hit.svg
alpha3_k100_lratio_summary.csv
```

### 5. K=160, 300, 400 실제 Fabric 추가 실험

상태:

```text
미실행
```

꼭 필요한가:

```text
필수는 아님.
실제 Fabric 실험은 이미 K=20,100,200에서 trend와 latency/storage tradeoff가 보인다.
추가 실행은 그림을 더 촘촘하게 만들기 위한 선택 사항이다.
```

### 6. BatchSubmitAccessSummaryTx 기반 재실험

상태:

```text
chaincode에는 추가됨.
현재 CSV는 이전 per-RSU SubmitAccessSummaryTx 결과.
```

필요한 경우:

```text
control-plane overhead를 더 좋게 보여주고 싶을 때.
```

주의:

```text
논문 핵심은 query fast path latency이므로, 재실험이 필수는 아니다.
```

### 7. lambda 시간 감쇠 sensitivity

상태:

```text
완료
```

산출물:

```text
../results_l_sim/lambda_alpha3_sensitivity.csv
../results_l_sim/figures_lambda/fig_lambda_sensitivity.svg
lambda_sensitivity_summary.csv
```

설정:

```text
lambda = 0.3, 0.5, 0.8
alpha = 1.5, 1.0, 0.5
RSU = 3, 10
K = 100
L/K = 1, 1.5, 2, 2.5, 3
```

해석:

```text
lambda는 K/L이나 alpha만큼 큰 주효과는 아니지만,
low/mid skew에서 낮은 lambda가 hotspot 이동에 더 빠르게 적응해 served hit가 약간 높게 나타났다.
따라서 lambda는 메인 기여가 아니라 epoch-level adaptation sensitivity로 간단히 제시하는 것이 적절하다.
```

## 최종 논문 메시지

### Main prototype result

```text
실제 Fabric/RSU prototype에서 SAMBA-MPath는 Full보다 훨씬 적은 저장공간으로
Light 대비 latency를 줄인다.
```

### Path result

```text
P_local < P_peer < P_external latency 순서가 실험적으로 확인된다.
SAMBA-MPath의 이득은 P_external을 P_peer로 대체하는 데서 나온다.
```

### Auxiliary result

```text
K는 holder를 만들고 L은 holder-backed path를 노출한다.
L/K 효과는 low skew와 더 큰 RSU 수에서 명확하며,
3-RSU prototype에서 L 효과가 작게 보인 것은 빠른 포화 때문이다.
```

### Final claim

```text
K/L은 고정 파라미터가 아니라 workload skew와 RSU 규모에 따라 달라진다.
따라서 SAMBA-MPath는 epoch별 AccessSummaryTx 기반으로 G를 갱신하고 MPath를 재구성하는 구조가 필요하다.
```
