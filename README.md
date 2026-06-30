# SAMBA-MPath

SAMBA-MPath는 Blockchain-enabled Internet of Vehicles, BIoV 환경에서 차량의
교통 상태 데이터 조회를 빠르게 처리하기 위한 Hyperledger Fabric + IPFS 기반
프로토타입입니다.

차량은 주변 도로 상황, 사고, 정체, 속도 등 교통 상태 데이터를 반복적으로 조회합니다.
모든 payload를 모든 RSU에 복제하면 응답은 빠르지만 저장 비용이 커지고, 반대로 metadata만
블록체인에 두고 모든 payload를 IPFS에서 가져오면 저장 비용은 줄지만 latency가 커집니다.

SAMBA-MPath는 이 둘 사이의 절충 구조를 제안합니다. 자주 조회되는 payload는 RSU local
cache에 materialize하고, 현재 RSU에 없는 payload는 MPath를 통해 다른 RSU cache에서
찾으며, 어느 RSU에도 없는 cold payload만 IPFS에서 가져옵니다.

## 핵심 아이디어

```text
Vehicle query
    |
    v
Request RSU
    |
    +-- P_local    -> 현재 RSU local cache에서 payload 조회
    +-- P_peer     -> MPath가 가리키는 다른 RSU cache에서 payload 조회
    +-- P_external -> IPFS에서 payload 조회

Epoch end
    |
    v
AccessSummaryTx -> Fabric -> G-score update -> MPath snapshot update
```

Hyperledger Fabric은 차량 query payload를 직접 처리하는 data-plane이 아니라,
data anchor, epoch별 access summary, shard popularity score, MPath snapshot을 관리하는
control-plane으로 사용됩니다. 실제 payload 조회와 latency 측정은 Python RSU 서버가
담당합니다.

## 연구 배경

BIoV 환경에서는 교통 데이터의 검증 가능성과 빠른 접근성이 동시에 필요합니다. RSU가
모든 traffic-state payload를 보유하면 local query는 빠르지만 저장 공간이 크게 증가합니다.
반대로 lightweight 방식처럼 payload를 IPFS에만 두면 RSU 저장 비용은 줄어들지만, 차량이
조회할 때마다 외부 저장소 접근 latency가 발생합니다.

본 연구는 교통 데이터의 검증 가능성은 Fabric anchor로 유지하면서, query path는 local,
peer, external 단계로 분리해 latency와 storage overhead를 함께 줄이는 구조를 실험합니다.

## 주요 개념

| 개념 | 설명 |
|---|---|
| `P_local` | 요청을 받은 RSU가 payload를 local cache에 보유한 경우 |
| `P_peer` | 다른 RSU가 payload를 보유하고 MPath를 통해 조회하는 경우 |
| `P_external` | RSU cache miss 이후 IPFS에서 payload를 가져오는 경우 |
| `K` | RSU 하나가 local cache에 보관하는 payload 수 |
| `L` | Fabric MPath에 노출하는 최대 query/block 수 |
| `F score` | RSU local cache 구성을 위한 지역 인기도 점수 |
| `G score` | 여러 RSU의 access summary를 합산해 계산하는 shard-level 인기도 점수 |

G score는 epoch 단위 access summary를 바탕으로 갱신됩니다.

```text
G_i(t) = lambda * G_i(t-1) + sum_r q_(r,i)(t)
```

## 비교 방법

| Method | 동작 |
|---|---|
| Full | 모든 RSU가 모든 payload를 local로 보유 |
| Light | RSU는 metadata만 보유하고 payload는 항상 IPFS에서 조회 |
| SAMBA-Local | hot payload를 local cache에 보관하고 miss는 IPFS로 fallback |
| SAMBA-MPath | local cache, peer RSU cache, IPFS 순서로 조회 |

## 주요 실험 결과

대표 path latency는 다음과 같습니다.

| Path | 평균 응답 시간 |
|---|---:|
| `P_local` | 약 0.63 ms |
| `P_peer` | 약 1.21 ms |
| `P_external` | 약 4.11 ms |

대표 high-skew scenario, `K=200`, `L=600` 조건에서는 SAMBA-MPath가 SAMBA-Local과
거의 같은 저장 비율을 유지하면서 external IPFS fetch를 크게 줄였습니다.

| Method | Local hit | Peer hit | External fetch | Storage ratio |
|---|---:|---:|---:|---:|
| SAMBA-Local | 28.20% | 0.00% | 71.80% | 22.37% |
| SAMBA-MPath | 28.20% | 52.26% | 19.54% | 22.40% |

이 결과는 MPath 기반 peer retrieval이 Full 방식의 높은 저장 비용과 Light 방식의 높은
external fetch latency 사이에서 유효한 중간 경로가 될 수 있음을 보여줍니다.

## 프로젝트 구조

```text
.
├── fabric_exp/
│   ├── chaincode/samba_cc/       # Hyperledger Fabric Go chaincode
│   ├── config/                   # Fabric/IPFS 실행 설정 템플릿
│   ├── generate_block.py         # synthetic traffic payload 생성
│   ├── register_block.py         # DataAnchorTx 등록
│   ├── test.py                   # RSU/Fabric/IPFS 통합 실험 드라이버
│   ├── sim_l_budget.py           # K/L/RSU 수 보조 시뮬레이션
│   └── plot_*.py                 # 실험 결과 plot 생성
├── simulation/
│   └── basic_vehicle.py          # 독립 차량/도로/query 시뮬레이터
├── legacy_app/                   # 초기 Fabric/IPFS gateway 실험 코드
├── results/                      # 요약 CSV/JSON 및 논문용 figure data
├── docs/                         # 실험 설계, 결과, 환경 문서
├── requirements.txt
└── README.md
```

## 실행 개요

Python 의존성 설치:

```bash
pip install -r requirements.txt
```

Fabric/IPFS 환경 구성은 [docs/SAMBA_Fabric_IPFS_Experiment_Setup.md](docs/SAMBA_Fabric_IPFS_Experiment_Setup.md)를
참고합니다.

핵심 실험 흐름:

```bash
cd fabric_exp
python generate_block.py
python register_block.py
python test.py
```

보조 K/L 시뮬레이션:

```bash
cd fabric_exp
python sim_l_budget.py
```

## 기술 스택

- Python
- Go chaincode
- Hyperledger Fabric
- IPFS / Kubo
- Docker Compose
- pandas, NumPy
- Flask, Requests
- Matplotlib

## 참고 문서

- [docs/experiment_review_pack/01_experiment_design.md](docs/experiment_review_pack/01_experiment_design.md)
- [docs/experiment_review_pack/02_current_results.md](docs/experiment_review_pack/02_current_results.md)
- [docs/experiment_review_pack/04_implementation_environment.md](docs/experiment_review_pack/04_implementation_environment.md)
- [docs/EXPERIMENT_DATA_SUMMARY.md](docs/EXPERIMENT_DATA_SUMMARY.md)
- [docs/AUX_SIMULATION_SUMMARY.md](docs/AUX_SIMULATION_SUMMARY.md)
