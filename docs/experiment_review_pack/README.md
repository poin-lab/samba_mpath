# SAMBA-MPath 실험 정리 및 보완 패키지

이 폴더는 현재까지 뽑은 실제 Fabric 실험 결과와 보조 시뮬레이션 결과를 논문 실험 섹션에 바로 쓰기 좋게 다시 정리한 패키지다.

## 포함 파일

```text
README.md
01_experiment_design.md
02_current_results.md
03_paper_outputs_and_todo.md
04_implementation_environment.md
path_latency_summary.csv
epoch_served_hit_summary.csv
hotspot_window_summary.csv
fabric_overhead_summary.csv
selected_method_summary.csv
aux_k100_lratio_summary.csv
alpha3_k100_lratio_summary.csv
lambda_sensitivity_summary.csv
```

## 원본 데이터

실제 Fabric/RSU 실험:

```text
../results_budget_grid/query_summary.csv
../results_budget_grid/query_log.csv
../results_budget_grid/peer_breakdown.csv
../results_budget_grid/fabric_overhead.csv
```

보조 K/L 시뮬레이션:

```text
../results_l_sim/kl_ratio_rsu_scaling.csv
../results_l_sim/l_budget_lambda_summary.csv
../results_l_sim/l_budget_sim_summary.csv
../results_l_sim/regional_vs_global_summary.csv
```

## 새로 뽑은 보완 CSV

### `path_latency_summary.csv`

`query_log.csv`를 path별로 다시 집계한 파일이다.

논문에서 `P_local`, `P_peer`, `P_external` 경로별 latency를 보여줄 때 사용한다.

현재 대표값:

```text
P_local    ~= 0.59-0.66 ms
P_peer     ~= 1.20-1.26 ms
P_external ~= 3.84-4.67 ms
```

### `epoch_served_hit_summary.csv`

`samba-mpath`의 epoch별 local/peer/served/external 비율이다.

논문에서 AccessSummaryTx 이후 MPath가 epoch 단위로 갱신된다는 점을 설명할 때 사용한다.

### `hotspot_window_summary.csv`

1,000 query 단위 hotspot window별 served hit 변화다.

핫스팟 이동 후 MPath 적응성을 보여주는 보조 지표로 쓸 수 있다.

### `fabric_overhead_summary.csv`

Fabric control-plane operation별 평균/중앙/p95 latency다.

현재 CSV는 기존 per-RSU `SubmitAccessSummaryTx` 기반 결과다.

### `selected_method_summary.csv`

논문 표에 바로 넣을 대표 K/L 조합만 추린 파일이다.

포함 조합:

```text
K=20,L=40
K=100,L=200
K=200,L=400
K=200,L=600
```

### `aux_k100_lratio_summary.csv`

보조 시뮬레이션에서 `K=100`, `lambda=0.8`만 추린 파일이다.

RSU 수와 L/K 증가가 peer hit에 주는 영향을 보여주는 핵심 보조 표다.

### `alpha3_k100_lratio_summary.csv`

`alpha=1.5, 1.0, 0.5`를 모두 포함한 K=100 보조 요약 파일이다.

세 분포를 한 그림에서 연결해서 보여줄 때 사용한다.

생성된 그림:

```text
../results_l_sim/figures_alpha3/fig_alpha3_lratio_peer.svg
../results_l_sim/figures_alpha3/fig_alpha3_k_l_scatter.svg
../results_l_sim/figures_alpha3/fig_alpha3_kl_operating_scatter.svg
../results_l_sim/figures_alpha3/fig_main_kl_hit_scatter.svg
../results_l_sim/figures_alpha3/fig_alpha_panel_k_hit.svg
../results_l_sim/figures_alpha3/split_metrics/fig_alpha1p5_local_hit.svg
../results_l_sim/figures_alpha3/split_metrics/fig_alpha1p5_peer_hit.svg
../results_l_sim/figures_alpha3/split_metrics/fig_alpha1p0_local_hit.svg
../results_l_sim/figures_alpha3/split_metrics/fig_alpha1p0_peer_hit.svg
../results_l_sim/figures_alpha3/split_metrics/fig_alpha0p5_local_hit.svg
../results_l_sim/figures_alpha3/split_metrics/fig_alpha0p5_peer_hit.svg
../results_l_sim/figures_alpha3/split_metrics_l1_l3/fig_alpha1p5_local_hit.svg
../results_l_sim/figures_alpha3/split_metrics_l1_l3/fig_alpha1p5_peer_hit.svg
../results_l_sim/figures_alpha3/split_metrics_l1_l3/fig_alpha1p0_local_hit.svg
../results_l_sim/figures_alpha3/split_metrics_l1_l3/fig_alpha1p0_peer_hit.svg
../results_l_sim/figures_alpha3/split_metrics_l1_l3/fig_alpha0p5_local_hit.svg
../results_l_sim/figures_alpha3/split_metrics_l1_l3/fig_alpha0p5_peer_hit.svg
../results_l_sim/figures_alpha3/served_l1_l3/fig_alpha1p5_served_hit.svg
../results_l_sim/figures_alpha3/served_l1_l3/fig_alpha1p0_served_hit.svg
../results_l_sim/figures_alpha3/served_l1_l3/fig_alpha0p5_served_hit.svg
```

### `lambda_sensitivity_summary.csv`

`lambda=0.3, 0.5, 0.8` 시간 감쇠 계수를 비교한 보조 요약 파일이다.

생성된 그림:

```text
../results_l_sim/figures_lambda/fig_lambda_sensitivity.svg
```

## 논문에서 쓰는 방식

실험 환경 및 구현 설명:

```text
04_implementation_environment.md
```

여기에 OS, CPU/RAM, Python/Go/Docker/IPFS/Fabric 버전, chaincode 구조, Python 실험 코드 구조를 정리했다.

메인 실험:

```text
실제 Fabric/RSU prototype에서 SAMBA-MPath가 Light보다 빠르고,
Full보다 적은 저장공간을 사용한다는 점을 보여준다.
```

보조 실험:

```text
3-RSU prototype에서는 L 효과가 빠르게 포화되지만,
RSU 수가 늘고 workload가 분산될수록 L/K 증가가 peer hit를 크게 올린다는 점을 보여준다.
```

실험 결론:

```text
K는 payload holder를 만들고,
L은 holder-backed path를 노출한다.
따라서 K/L은 고정값이 아니라 workload skew와 RSU 규모에 따라 epoch 단위로 조절되어야 한다.
```
