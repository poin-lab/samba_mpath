# 04. 구현 및 실험 환경 총정리

이 문서는 SAMBA-MPath 논문 실험 파트의 `Implementation` 및 `Experimental Setup`에 넣을 수 있도록, 현재 workspace 기준 시스템 환경, Fabric 네트워크, 체인코드, Python 실험 코드 구성을 정리한 것이다.

생성 시점:

```text
2026-05-14 11:48:52 KST
```

## 1. Host / OS 환경

실험은 WSL2 기반 Linux 환경에서 수행되었다.

```text
OS / kernel:
Linux DESKTOP-18DODJJ 6.6.87.2-microsoft-standard-WSL2

Architecture:
x86_64

Hypervisor:
Microsoft WSL2
```

CPU:

```text
Model: Intel(R) Core(TM) Ultra 9 285K
CPU cores visible to WSL2: 24
Threads per core: 1
Socket: 1
```

Memory:

```text
RAM: 31 GiB
Swap: 8 GiB
```

논문용 표현:

```text
All experiments were conducted on a WSL2 Linux environment with an Intel Core Ultra 9 285K CPU and 31 GiB RAM.
```

## 2. Language / Runtime 버전

Python:

```text
Python 3.10.19
Environment: green_hy
pip 25.3
```

주의:

```text
Codex 도구 shell에서 확인한 base python은 Python 3.13.11이었다.
하지만 실제 실험 실행 프롬프트가 (green_hy)였으므로 논문에는 실험 환경 기준인 Python 3.10.19를 기록한다.
```

Go:

```text
go version go1.25.5 linux/amd64
Path: /usr/local/go/bin/go
```

Docker:

```text
Docker version 28.5.2, build ecc6942
Docker Compose version v5.0.2
```

IPFS:

```text
ipfs version 0.26.0
```

주의:

```text
host shell에서는 peer CLI가 PATH에 없었다.
Fabric CLI는 docker-compose의 hyperledger/fabric-tools:2.5 기반 cli container에서 사용하는 구조다.
```

## 3. Hyperledger Fabric 환경

Fabric Docker image:

```text
hyperledger/fabric-orderer:2.5
hyperledger/fabric-peer:2.5
hyperledger/fabric-tools:2.5
```

Fabric CLI / binary version:

실험 실행 shell `(green_hy)`에서 확인한 host `peer` CLI:

```text
peer:
Version: v2.5.14
Commit SHA: 24767ba
Go version: go1.25.2
OS/Arch: linux/amd64
Chaincode:
  Base Docker Label: org.hyperledger.fabric
  Docker Namespace: hyperledger
```

Docker 컨테이너 내부 Fabric binary version:

```text
peer:
Version: v2.5.15
Commit SHA: 83c7930
Go version: go1.26.0
OS/Arch: linux/amd64

orderer:
Version: v2.5.15
Commit SHA: 83c7930
Go version: go1.26.0
OS/Arch: linux/amd64
```

확인 명령:

```bash
cd ~/workspace/samba/fabric_exp
peer version
docker compose exec cli peer version
docker compose exec peer0.shard1.samba.com peer version
docker compose exec orderer.samba.com orderer version
```

주의:

```text
host shell의 peer CLI는 v2.5.14이고, Docker image tag 2.5 내부 peer/orderer binary는 v2.5.15로 확인되었다.
실험 명령은 (green_hy) shell에서 peer CLI로 수행했으므로, 논문에는 Fabric CLI v2.5.14 / Fabric Docker images 2.5 계열로 기록하는 것이 가장 안전하다.
```

Fabric network:

```text
network name = samba_net
orderer = orderer.samba.com:7050
peer0 = peer0.shard1.samba.com:7051
peer1 = peer1.shard1.samba.com:8051
peer2 = peer2.shard1.samba.com:9051
state database = goleveldb
TLS = enabled
```

구성 파일:

```text
docker-compose.yaml
configtx.yaml
crypto-config.yaml
core.yaml
```

논문용 표현:

```text
The blockchain control plane was implemented on Hyperledger Fabric v2.5 using one ordering service and three peer containers. Each peer represents an RSU in the shard. Fabric world state used GoLevelDB, and TLS was enabled for peer/orderer communication.
```

## 4. Chaincode 구현

위치:

```text
samba/fabric_exp/chaincode/samba_cc/
```

Go module:

```text
module samba_cc
go 1.20
github.com/hyperledger/fabric-contract-api-go v1.2.2
github.com/hyperledger/fabric-chaincode-go v0.0.0-20230731094759-d626e9ab09b9
github.com/hyperledger/fabric-protos-go v0.3.0
```

현재 Go compiler는 `go1.25.5`이고, module target은 `go 1.20`이다.

### Chaincode file layout

```text
main.go       Fabric chaincode entry point, SmartContract 정의
chaincode.go  Fabric callable API
models.go     DataAnchorTx, AccessSummaryTx, GScore, MPathSnapshot 등 모델
mpath.go      G score decay/update 및 MPath 계산 로직
keys.go       Fabric world-state key prefix helper
state.go      JSON/state scan/delete/hash utility
samba.go      패키지 orientation comment
```

라인 수:

```text
chaincode.go = 330 lines
models.go    = 104 lines
mpath.go     = 139 lines
state.go     = 96 lines
keys.go      = 38 lines
main.go      = 22 lines
samba.go     = 13 lines
```

### Public chaincode API

현재 Fabric에서 호출하는 public API는 다음 9개다.

```text
InitExperiment
BatchRegisterDataAnchors
SubmitAccessSummaryTx
BatchSubmitAccessSummaryTx
FinalizeShardEpoch
GetMPathSnapshot
GetGTopK
GetExperimentCounters
ResetExperiment
```

역할:

| Function | Role |
|---|---|
| `InitExperiment` | 실험 설정 저장 |
| `BatchRegisterDataAnchors` | payload anchor를 batch로 ledger에 등록 |
| `SubmitAccessSummaryTx` | RSU 1대의 epoch access summary 제출 |
| `BatchSubmitAccessSummaryTx` | 여러 RSU summary를 한 번에 제출 |
| `FinalizeShardEpoch` | AccessSummaryTx 기반 G score 갱신 |
| `GetMPathSnapshot` | holder-backed Materialized PATH view 반환 |
| `GetGTopK` | G score 상위 block 조회 |
| `GetExperimentCounters` | anchor/summary/holder/G/epoch state 개수 조회 |
| `ResetExperiment` | 실험 state 삭제 |

### On-chain / off-chain 분리

체인코드는 다음을 담당한다.

```text
DataAnchorTx 저장
AccessSummaryTx 저장
G_i(t) = lambda * G_i(t-1) + sum_r q_{r,i}(t) 갱신
holder-backed MPath snapshot 생성
```

체인코드는 다음을 담당하지 않는다.

```text
vehicle query 처리
payload 저장
local cache admission/eviction
peer HTTP fetch
IPFS fetch
per-query latency measurement
```

논문용 표현:

```text
The chaincode implements only the ledger-confirmed control plane. Real-time payload retrieval is executed off-chain by RSU processes, while Fabric records anchors, access summaries, shard-level hotness scores, and materialized path snapshots.
```

## 5. Python 실험 코드 구현

위치:

```text
samba/fabric_exp/
```

주요 파일:

```text
test.py
register_block.py
plot_results_real.py
sim_l_budget.py
plot_aux_alpha3.py
plot_aux_sim.py
```

라인 수:

```text
test.py             = 1733 lines
register_block.py   = 167 lines
plot_results_real.py = 926 lines
sim_l_budget.py     = 347 lines
plot_aux_alpha3.py  = 265 lines
```

### `register_block.py`

역할:

```text
payload file 생성/읽기
IPFS add/pin
content hash / accumulator-style metadata 생성
DataAnchorTx manifest 생성
BatchRegisterDataAnchors 호출 준비
```

주요 산출물:

```text
data/samba_exp_1/blocks_manifest.json
data/samba_exp_1/blocks_manifest_*.csv
```

### `test.py`

실제 Fabric/RSU prototype 실험의 핵심 드라이버다.

역할:

```text
manifest 로드
Python RSU HTTP server 3개 실행
local / peer / IPFS fetch 수행
payload hash 검증
Fabric AccessSummaryTx 제출
FinalizeShardEpoch 호출
GetMPathSnapshot 조회
Light / Full / SAMBA-Local / SAMBA-MPath replay
latency / hit ratio / storage ratio CSV 기록
```

실험 경로:

```text
P_local    = local payload file read
P_peer     = peer RSU HTTP fetch
P_external = IPFS gateway GET
```

출력:

```text
query_summary.csv
query_log.csv
peer_breakdown.csv
fabric_overhead.csv
```

### `plot_results_real.py`

실제 Fabric 실험 결과를 논문용 SVG/CSV로 변환한다.

역할:

```text
method별 latency plot
Fabric overhead plot
peer/external effect plot
latency-storage tradeoff plot
budget grid plot
paper_plot_summary.csv 생성
```

### `sim_l_budget.py`

Fabric/IPFS/HTTP를 제거한 lightweight K/L 보조 시뮬레이션이다.

역할:

```text
RSU 수 변화
alpha 변화
K 변화
L/K 변화
lambda 변화
moving hotspot workload
local / peer / external logical hit ratio 계산
```

논문에서의 위치:

```text
prototype 결과를 일반화하기 위한 auxiliary sensitivity analysis
```

### `plot_aux_alpha3.py`

`alpha=1.5, 1.0, 0.5`를 함께 보여주는 보조 그래프 생성기다.

출력:

```text
results_l_sim/figures_alpha3/fig_alpha3_lratio_peer.svg
results_l_sim/figures_alpha3/fig_alpha3_k_l_scatter.svg
results_l_sim/figures_alpha3/alpha3_k100_lratio_summary.csv
```

## 6. 실제 Fabric 실험 설정

원본 결과 위치:

```text
results_budget_grid/
```

환경:

```text
blocks = 2,000
RSU = 3
queries = 10,000
worker = 1
IPFS gateway = localhost:8080
artificial delay = none
epoch size = 100 queries
hotspot shift = 1,000 queries
hotspot size = 400 blocks
```

분포:

```text
alpha=1.5 = high skew
alpha=0.5 = low skew
```

비교 method:

```text
Light
Full
SAMBA-Local
SAMBA-MPath
```

현재 완료된 K/L:

```text
K = 20, 100, 200
L = K, 2K, 3K
```

완료 결과:

```text
query_summary.csv = 72 rows
18 scenarios x 4 methods
errors = 0
```

## 7. 보조 시뮬레이션 설정

원본 결과 위치:

```text
results_l_sim/
```

기본 보조 시뮬:

```text
blocks = 2,000
queries = 10,000
RSU = 3, 5, 10
alpha = 1.5, 0.5
lambda = 0.8
K = 10, 20, 100, 160, 200, 300
L/K = 1, 1.5, 2, 2.5, 3
```

추가 alpha=1.0 포함 보조 시뮬:

```text
results_l_sim/kl_ratio_alpha3_rsu_scaling.csv
alpha = 1.5, 1.0, 0.5
RSU = 3, 5, 10
K = 10, 20, 100, 160, 200, 300
L/K = 1, 1.5, 2, 2.5, 3
lambda = 0.8
```

생성 그래프:

```text
results_l_sim/figures_alpha3/fig_alpha3_lratio_peer.svg
results_l_sim/figures_alpha3/fig_alpha3_k_l_scatter.svg
```

lambda 시간 감쇠 sensitivity:

```text
results_l_sim/lambda_alpha3_sensitivity.csv
lambda = 0.3, 0.5, 0.8
alpha = 1.5, 1.0, 0.5
RSU = 3, 10
K = 100
L/K = 1, 1.5, 2, 2.5, 3
```

생성 그래프:

```text
results_l_sim/figures_lambda/fig_lambda_sensitivity.svg
```

## 8. Experiment review pack

논문용 정리 폴더:

```text
experiment_review_pack/
```

문서:

```text
README.md
01_experiment_design.md
02_current_results.md
03_paper_outputs_and_todo.md
04_implementation_environment.md
```

보완 CSV:

```text
path_latency_summary.csv
epoch_served_hit_summary.csv
hotspot_window_summary.csv
fabric_overhead_summary.csv
selected_method_summary.csv
aux_k100_lratio_summary.csv
alpha3_k100_lratio_summary.csv
```

## 9. 논문에 넣을 implementation paragraph 초안

영문 초안:

```text
We implemented SAMBA-MPath on Hyperledger Fabric v2.5 as a lightweight shard-level control plane. The Fabric network consists of one ordering service and three peer containers, each representing an RSU in the shard. The chaincode is written in Go using the Fabric Contract API and stores only payload anchors, epoch-level access summaries, shard-level hotness scores, and materialized path snapshots. Real-time payload retrieval is executed off-chain by Python RSU processes. Each RSU serves local payloads from the filesystem, fetches peer payloads through HTTP, and falls back to a local IPFS gateway for external retrieval. All returned payloads are verified by comparing their SHA-256 content hash with the ledger-anchored metadata.

The experiments were conducted on a WSL2 Linux environment with an Intel Core Ultra 9 285K CPU and 31 GiB RAM. The implementation used Python 3.10.19 for the data-plane experiment driver and Go 1.25.5 for compiling the chaincode module. The Fabric command-line client used in the experiment shell reported Hyperledger Fabric v2.5.14, while the Docker containers used hyperledger/fabric-orderer:2.5, hyperledger/fabric-peer:2.5, and hyperledger/fabric-tools:2.5 images. IPFS version 0.26.0 was used as the external payload store.
```

국문 요약:

```text
SAMBA-MPath는 Fabric chaincode에 실시간 query를 넣지 않고, anchor와 epoch 단위 접근 요약만 기록하는 control-plane 구조로 구현했다. 실제 query는 Python RSU process가 local cache, peer HTTP, IPFS gateway 순서로 처리하며, 응답 payload는 ledger anchor의 content hash로 검증한다.
```

## 10. 주의사항

```text
현재 workspace는 git repository로 확인되지 않았다.
따라서 commit hash 기반 버전 고정은 기록하지 못했다.
```

```text
host shell에서 peer command는 PATH에 없었다.
실제 Fabric CLI는 docker-compose의 cli container 또는 별도 환경 변수 설정된 shell에서 실행하는 구조로 보인다.
```

```text
Python plotting dependencies는 현재 host python3 기준 matplotlib/pandas/numpy가 감지되지 않았다.
현재 추가한 보조 plotter는 표준 라이브러리만으로 SVG를 직접 생성한다.
```

## 11. 버전 확인 명령 및 환경변수

이 섹션은 논문에 적은 버전 정보를 다시 확인할 때 사용한다.

### Host shell에서 확인

```bash
uname -a
lscpu
free -h

python3 --version
python3 -m pip --version
which python3

go version
which go

docker --version
docker compose version

ipfs --version
```

현재 host shell에서는 다음 명령이 실패했다.

```bash
peer version
```

이유:

```text
peer CLI가 host PATH에 없음.
Fabric peer CLI는 docker-compose의 cli container 안에서 사용하는 구조.
```

### Fabric CLI container에서 peer 버전 확인

`fabric_exp` 디렉터리에서 실행한다.

```bash
cd ~/workspace/samba/fabric_exp
docker compose exec cli peer version
```

또는 CLI container shell에 들어간 뒤 실행한다.

```bash
cd ~/workspace/samba/fabric_exp
docker compose exec cli bash
peer version
```

### Fabric CLI 기본 환경변수

`docker-compose.yaml`의 `cli` container에는 다음 환경변수가 들어 있다.

```bash
GOPATH=/opt/gopath
FABRIC_LOGGING_SPEC=INFO
CORE_PEER_TLS_ENABLED=true
ORDERER_CA=/opt/gopath/src/github.com/hyperledger/fabric/peer/crypto-config/ordererOrganizations/samba.com/orderers/orderer.samba.com/tls/ca.crt
```

실제 peer invoke/query를 host shell에서 직접 수행하려면 보통 아래 환경변수가 필요하다.

```bash
export CHANNEL_ID=shard1channel
export CC_NAME=samba
export ORDERER_ADDRESS=localhost:7050
export ORDERER_HOSTNAME=orderer.samba.com
export ORDERER_CA=$PWD/crypto-config/ordererOrganizations/samba.com/orderers/orderer.samba.com/tls/ca.crt
```

peer0 기준 예시:

```bash
export CORE_PEER_LOCALMSPID=Shard1MSP
export CORE_PEER_ADDRESS=localhost:7051
export CORE_PEER_TLS_ROOTCERT_FILE=$PWD/crypto-config/peerOrganizations/shard1.samba.com/peers/peer0.shard1.samba.com/tls/ca.crt
export CORE_PEER_MSPCONFIGPATH=$PWD/crypto-config/peerOrganizations/shard1.samba.com/users/Admin@shard1.samba.com/msp
```

peer1 기준:

```bash
export CORE_PEER_LOCALMSPID=Shard1MSP
export CORE_PEER_ADDRESS=localhost:8051
export CORE_PEER_TLS_ROOTCERT_FILE=$PWD/crypto-config/peerOrganizations/shard1.samba.com/peers/peer1.shard1.samba.com/tls/ca.crt
export CORE_PEER_MSPCONFIGPATH=$PWD/crypto-config/peerOrganizations/shard1.samba.com/users/Admin@shard1.samba.com/msp
```

peer2 기준:

```bash
export CORE_PEER_LOCALMSPID=Shard1MSP
export CORE_PEER_ADDRESS=localhost:9051
export CORE_PEER_TLS_ROOTCERT_FILE=$PWD/crypto-config/peerOrganizations/shard1.samba.com/peers/peer2.shard1.samba.com/tls/ca.crt
export CORE_PEER_MSPCONFIGPATH=$PWD/crypto-config/peerOrganizations/shard1.samba.com/users/Admin@shard1.samba.com/msp
```

### 체인코드 Go dependency 확인

```bash
cd ~/workspace/samba/fabric_exp/chaincode/samba_cc
go list -m all
go test ./...
```

주요 dependency만 확인하려면:

```bash
cd ~/workspace/samba/fabric_exp/chaincode/samba_cc
go list -m github.com/hyperledger/fabric-contract-api-go
go list -m github.com/hyperledger/fabric-chaincode-go
go list -m github.com/hyperledger/fabric-protos-go
```
