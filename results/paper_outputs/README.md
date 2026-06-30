# SAMBA 포스터용 결과 산출물

모든 수치는 실험 CSV에서 읽어 계산했으며 그래프 코드에 실험값을 고정 입력하지 않았다.

## 산출물

- `fig1_k_storage_ratio.svg`: K 변화에 따른 Full 대비 저장률
- `fig2_path_relative_response.svg`: local testbed 기준 조회 경로 상대 응답시간
- `table3_samba_local_vs_mpath.svg`: 동일 K의 SAMBA-Local/SAMBA-MPath 비교 표
- `fig4_peer_hit_scaling.svg`: K, L/K, RSU 수에 따른 peer hit ratio
- `fig5_key_metric_cards.svg`: 포스터 핵심 수치 카드
- 각 SVG와 같은 이름의 `*_data.csv`: 그림에 실제 사용된 계산값

## 자동 선택 규칙

비교 표와 수치 카드는 `results_budget_grid/query_summary.csv`에서 Light 대비
SAMBA-MPath 평균 응답시간 개선율이 가장 큰 동일 시나리오를 선택한다.

선택 결과: `profile=high,K=200,L=600`

Peer scaling 그림은 global workload 중 peer hit ratio 측정 범위가 가장 큰 workload를
선택했다.

선택 결과: `alpha=0.5`, 왼쪽 패널 `RSU=10`,
오른쪽 패널 `K=160`

## 캡션

1. **K와 저장률**: K가 증가할수록 Materialized 보유 블록 수가 증가하여 저장률이 상승한다.

2. **경로 상대 지연**: 로컬 실험 환경 기준의 상대 비교이며, 외부 저장소 접근 경로가
   가장 큰 지연을 발생시킨다. 실제 분산 네트워크 환경의 절대 지연시간으로 해석하지 않는다.

3. **SAMBA-Local vs. SAMBA-MPath**: 동일한 K에서 local hit는 유사하지만, MPath 적용 시
   local miss가 peer 조회로 전환되어 external 조회가 감소한다.

4. **Peer hit scaling**: L과 RSU 수가 증가할수록 MPath를 통해 peer 조회로 전환될
   가능성이 증가한다.

## 원본 데이터

- `results_k_tradeoff/query_summary.csv`
- `results_budget_grid/query_summary.csv`
- `results_budget_grid/query_log.csv`
- `results_l_sim/kl_ratio_alpha3_rsu_scaling.csv`

## 재생성

```bash
cd /home/inseok/workspace/samba/fabric_exp
python3 generate_poster_outputs.py
```
