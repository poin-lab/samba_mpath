# SAMBA Fabric + IPFS 실험 구성 가이드

이 문서는 SAMBA 최종 실험을 빠르게 구성하기 위한 전체 설정 정리이다. 목표는 **Hyperledger Fabric 기반 RSU shard**, **Docker IPFS 기반 외부 저장 계층**, **Python 차량 lightweight client / RSU gateway**, **Full / Lightweight / SAMBA 비교 실험**을 한 번에 정리하는 것이다.

---

## 0. 전체 실험 구조

```text
Vehicle Simulator / Lightweight Client
        ↓ query
RSU Gateway App (Python)
        ↓ metadata/state query
Hyperledger Fabric Channel = RSU Shard
        ↓ chaincode
SAMBA Chaincode
        ↕
Docker IPFS Archive = External Storage Layer
```

### 역할 매핑

| 구성 요소 | 구현 방식 | 역할 |
|---|---|---|
| Vehicle | Python vehicle workload client | traffic-state query 생성, 응답 검증, latency 기록 |
| RSU Gateway | Python app | 차량 요청 수신, Fabric metadata 조회, IPFS fetch, 응답 생성 |
| RSU Shard | Fabric channel | shard-local ledger 역할 |
| SAMBA Chaincode | Go chaincode | block metadata, score, state 관리 |
| External Storage | Docker IPFS/Kubo | lightweight state block content 저장 |
| Full baseline | RSU local content store | 모든 block content local 저장 |
| Lightweight baseline | Fabric metadata + IPFS content | 모든 content를 IPFS에서 fetch |
| SAMBA | metadata + hot local content + cold IPFS | 조회 빈도 기반 materialization |

---

## 1. Conda 환경 구성

```bash
conda create -n samba python=3.10 -y
conda activate samba

conda install -y numpy pandas matplotlib tqdm scipy scikit-learn flask requests
```

---

## 2. 프로젝트 폴더 구조

```bash
mkdir -p samba_fabric_exp/chaincode/samba_cc
mkdir -p samba_fabric_exp/app
mkdir -p samba_fabric_exp/ipfs/export
mkdir -p samba_fabric_exp/ipfs/data
mkdir -p samba_fabric_exp/results
mkdir -p samba_fabric_exp/plots
mkdir -p samba_fabric_exp/channel-artifacts
```

```bash
touch samba_fabric_exp/app/ipfs_archive.py
touch samba_fabric_exp/app/fabric_client.py
touch samba_fabric_exp/app/rsu_gateway.py
touch samba_fabric_exp/app/vehicle_sim.py
touch samba_fabric_exp/app/workload.py
touch samba_fabric_exp/app/policies.py
touch samba_fabric_exp/app/run_experiment.py
touch samba_fabric_exp/chaincode/samba_cc/samba.go
```

최종 구조:

```text
samba_fabric_exp/
 ├── chaincode/
 │   └── samba_cc/
 │       └── samba.go
 ├── app/
 │   ├── ipfs_archive.py
 │   ├── fabric_client.py
 │   ├── rsu_gateway.py
 │   ├── vehicle_sim.py
 │   ├── workload.py
 │   ├── policies.py
 │   └── run_experiment.py
 ├── ipfs/
 │   ├── export/
 │   └── data/
 ├── channel-artifacts/
 ├── crypto-config/
 ├── results/
 └── plots/
```

---

## 3. IPFS 외부 저장 계층 구성

### 3.1 Docker IPFS 실행

```bash
cd samba_fabric_exp

docker run -d \
  --name samba-ipfs \
  -v "$(pwd)/ipfs/export:/export" \
  -v "$(pwd)/ipfs/data:/data/ipfs" \
  -p 4001:4001 \
  -p 4001:4001/udp \
  -p 127.0.0.1:5001:5001 \
  -p 127.0.0.1:8080:8080 \
  ipfs/kubo:latest
```

### 3.2 IPFS 동작 확인

```bash
docker ps | grep samba-ipfs
curl -X POST http://127.0.0.1:5001/api/v0/id
```

### 3.3 Add / Cat 테스트

```bash
echo '{"block_id":"b000001","payload":"test"}' > /tmp/b000001.json

curl -X POST -F file=@/tmp/b000001.json \
  "http://127.0.0.1:5001/api/v0/add?pin=true"
```

예시 출력:

```json
{"Name":"b000001.json","Hash":"QmetmQVkxWdkRXBFRxCYUYd6jktBkMVkpmMMCcZtgpo9QE","Size":"48"}
```

조회:

```bash
CID="QmetmQVkxWdkRXBFRxCYUYd6jktBkMVkpmMMCcZtgpo9QE"
curl -X POST "http://127.0.0.1:5001/api/v0/cat?arg=$CID"
```

정상 출력:

```json
{"block_id":"b000001","payload":"test"}
```

---

## 4. crypto-config.yaml

목표 조직 구조:

```text
OrdererOrg
  └── orderer.samba.com

Shard1Org
  ├── peer0.shard1.samba.com
  └── peer1.shard1.samba.com

Shard2Org
  ├── peer0.shard2.samba.com
  └── peer1.shard2.samba.com
```

`crypto-config.yaml`:

```yaml
OrdererOrgs:
  - Name: Orderer
    Domain: samba.com
    EnableNodeOUs: true
    Specs:
      - Hostname: orderer
        SANS:
          - localhost
          - 127.0.0.1
          - orderer.samba.com

PeerOrgs:
  - Name: Shard1
    Domain: shard1.samba.com
    EnableNodeOUs: true
    Template:
      Count: 2
      SANS:
        - localhost
        - 127.0.0.1
    Users:
      Count: 1

  - Name: Shard2
    Domain: shard2.samba.com
    EnableNodeOUs: true
    Template:
      Count: 2
      SANS:
        - localhost
        - 127.0.0.1
    Users:
      Count: 1
```

### 인증서 생성

```bash
cryptogen generate \
  --config=./crypto-config.yaml \
  --output=./crypto-config
```

확인:

```bash
find crypto-config -maxdepth 4 -type d
```

생성되어야 하는 주요 경로:

```text
crypto-config/
├── ordererOrganizations/
│   └── samba.com/
│       ├── orderers/orderer.samba.com/
│       └── users/Admin@samba.com/
└── peerOrganizations/
    ├── shard1.samba.com/
    │   ├── peers/peer0.shard1.samba.com/
    │   ├── peers/peer1.shard1.samba.com/
    │   └── users/User1@shard1.samba.com/
    └── shard2.samba.com/
        ├── peers/peer0.shard2.samba.com/
        ├── peers/peer1.shard2.samba.com/
        └── users/User1@shard2.samba.com/
```

---

## 5. configtx.yaml

`configtx.yaml`은 channel artifact 생성용 설정이다. 여기서는 다음 profile을 만든다.

| Profile | 용도 |
|---|---|
| `SambaOrdererGenesis` | orderer genesis block 생성 |
| `Shard1Channel` | shard1channel 생성 tx |
| `Shard2Channel` | shard2channel 생성 tx |

`configtx.yaml`:

```yaml
Organizations:
  - &OrdererOrg
    Name: OrdererOrg
    ID: OrdererMSP
    MSPDir: crypto-config/ordererOrganizations/samba.com/msp
    Policies:
      Readers:
        Type: Signature
        Rule: "OR('OrdererMSP.member')"
      Writers:
        Type: Signature
        Rule: "OR('OrdererMSP.member')"
      Admins:
        Type: Signature
        Rule: "OR('OrdererMSP.admin')"
    OrdererEndpoints:
      - orderer.samba.com:7050

  - &Shard1Org
    Name: Shard1Org
    ID: Shard1MSP
    MSPDir: crypto-config/peerOrganizations/shard1.samba.com/msp
    Policies:
      Readers:
        Type: Signature
        Rule: "OR('Shard1MSP.admin', 'Shard1MSP.peer', 'Shard1MSP.client')"
      Writers:
        Type: Signature
        Rule: "OR('Shard1MSP.admin', 'Shard1MSP.client')"
      Admins:
        Type: Signature
        Rule: "OR('Shard1MSP.admin')"
      Endorsement:
        Type: Signature
        Rule: "OR('Shard1MSP.peer')"
    AnchorPeers:
      - Host: peer0.shard1.samba.com
        Port: 7051

  - &Shard2Org
    Name: Shard2Org
    ID: Shard2MSP
    MSPDir: crypto-config/peerOrganizations/shard2.samba.com/msp
    Policies:
      Readers:
        Type: Signature
        Rule: "OR('Shard2MSP.admin', 'Shard2MSP.peer', 'Shard2MSP.client')"
      Writers:
        Type: Signature
        Rule: "OR('Shard2MSP.admin', 'Shard2MSP.client')"
      Admins:
        Type: Signature
        Rule: "OR('Shard2MSP.admin')"
      Endorsement:
        Type: Signature
        Rule: "OR('Shard2MSP.peer')"
    AnchorPeers:
      - Host: peer0.shard2.samba.com
        Port: 9051

Capabilities:
  Channel: &ChannelCapabilities
    V2_0: true
  Orderer: &OrdererCapabilities
    V2_0: true
  Application: &ApplicationCapabilities
    V2_0: true

Application: &ApplicationDefaults
  Organizations:
  Policies:
    Readers:
      Type: ImplicitMeta
      Rule: "ANY Readers"
    Writers:
      Type: ImplicitMeta
      Rule: "ANY Writers"
    Admins:
      Type: ImplicitMeta
      Rule: "MAJORITY Admins"
    LifecycleEndorsement:
      Type: ImplicitMeta
      Rule: "MAJORITY Endorsement"
    Endorsement:
      Type: ImplicitMeta
      Rule: "MAJORITY Endorsement"
  Capabilities:
    <<: *ApplicationCapabilities

Orderer: &OrdererDefaults
  OrdererType: etcdraft
  Addresses:
    - orderer.samba.com:7050
  EtcdRaft:
    Consenters:
      - Host: orderer.samba.com
        Port: 7050
        ClientTLSCert: crypto-config/ordererOrganizations/samba.com/orderers/orderer.samba.com/tls/server.crt
        ServerTLSCert: crypto-config/ordererOrganizations/samba.com/orderers/orderer.samba.com/tls/server.crt
  BatchTimeout: 2s
  BatchSize:
    MaxMessageCount: 10
    AbsoluteMaxBytes: 99 MB
    PreferredMaxBytes: 512 KB
  Organizations:
    - *OrdererOrg
  Policies:
    Readers:
      Type: ImplicitMeta
      Rule: "ANY Readers"
    Writers:
      Type: ImplicitMeta
      Rule: "ANY Writers"
    Admins:
      Type: ImplicitMeta
      Rule: "MAJORITY Admins"
    BlockValidation:
      Type: ImplicitMeta
      Rule: "ANY Writers"
  Capabilities:
    <<: *OrdererCapabilities

Channel: &ChannelDefaults
  Policies:
    Readers:
      Type: ImplicitMeta
      Rule: "ANY Readers"
    Writers:
      Type: ImplicitMeta
      Rule: "ANY Writers"
    Admins:
      Type: ImplicitMeta
      Rule: "MAJORITY Admins"
  Capabilities:
    <<: *ChannelCapabilities

Profiles:
  SambaOrdererGenesis:
    <<: *ChannelDefaults
    Orderer:
      <<: *OrdererDefaults
      Organizations:
        - *OrdererOrg
    Consortiums:
      SambaConsortium:
        Organizations:
          - *Shard1Org
          - *Shard2Org

  Shard1Channel:
    Consortium: SambaConsortium
    <<: *ChannelDefaults
    Application:
      <<: *ApplicationDefaults
      Organizations:
        - *Shard1Org
      Capabilities:
        <<: *ApplicationCapabilities

  Shard2Channel:
    Consortium: SambaConsortium
    <<: *ChannelDefaults
    Application:
      <<: *ApplicationDefaults
      Organizations:
        - *Shard2Org
      Capabilities:
        <<: *ApplicationCapabilities
```

### Artifact 생성

```bash
mkdir -p channel-artifacts
export FABRIC_CFG_PATH=$PWD
```

Genesis block:

```bash
configtxgen \
  -profile SambaOrdererGenesis \
  -channelID system-channel \
  -outputBlock ./channel-artifacts/genesis.block
```

Shard channel tx:

```bash
configtxgen \
  -profile Shard1Channel \
  -outputCreateChannelTx ./channel-artifacts/shard1channel.tx \
  -channelID shard1channel
```

```bash
configtxgen \
  -profile Shard2Channel \
  -outputCreateChannelTx ./channel-artifacts/shard2channel.tx \
  -channelID shard2channel
```

Anchor peer tx:

```bash
configtxgen \
  -profile Shard1Channel \
  -outputAnchorPeersUpdate ./channel-artifacts/Shard1MSPanchors.tx \
  -channelID shard1channel \
  -asOrg Shard1Org
```

```bash
configtxgen \
  -profile Shard2Channel \
  -outputAnchorPeersUpdate ./channel-artifacts/Shard2MSPanchors.tx \
  -channelID shard2channel \
  -asOrg Shard2Org
```

확인:

```bash
ls -lh channel-artifacts
```

---

## 6. Docker Compose 구성요소

실험용 compose에는 최소 다음 컨테이너가 필요하다.

| 컨테이너 | 역할 | 예시 포트 |
|---|---|---|
| `orderer.samba.com` | ordering service | 7050 |
| `peer0.shard1.samba.com` | shard1 peer0 | 7051 |
| `peer1.shard1.samba.com` | shard1 peer1 | 8051 |
| `peer0.shard2.samba.com` | shard2 peer0 | 9051 |
| `peer1.shard2.samba.com` | shard2 peer1 | 10051 |
| `cli` | peer CLI 실행용 | - |
| `samba-ipfs` | 외부 저장 계층 | 5001, 8080 |

주의: IPFS는 이미 별도 `docker run`으로 띄웠다면 compose에 꼭 넣지 않아도 된다.

---

## 7. Chaincode 설계

### 7.1 Chaincode 함수

```text
PutBlockMeta(block_id, shard_id, timestamp, content_hash, header_hash, state, score, ipfs_cid, content_size, metadata_size)
GetBlockMeta(block_id)
UpdateScore(block_id, query_count)
SetBlockState(block_id, state)
GetBlockState(block_id)
GetStorageStats()
```

### 7.2 World State JSON

```json
{
  "block_id": "b000001",
  "shard_id": "shard1",
  "timestamp": 1710000000,
  "state": "lightweight",
  "score": 0.0,
  "content_hash": "sha256...",
  "header_hash": "sha256...",
  "accumulator_root": "mock_root",
  "accumulator_proof": "mock_proof",
  "ipfs_cid": "Qm...",
  "content_size": 4096,
  "metadata_size": 576
}
```

### 7.3 Chaincode 주의점

```text
Chaincode 안에서 IPFS HTTP fetch를 하지 않는다.
Fabric chaincode는 deterministic해야 하므로 외부 저장소 접근은 RSU gateway에서 수행한다.
Chaincode는 metadata, state, score만 관리한다.
```

---

## 8. RSU Gateway 설계

### 8.1 Query flow

```text
Vehicle query(block_id)
  ↓
RSU Gateway
  ↓
Fabric GetBlockMeta(block_id)
  ↓
if state == materialized:
    local_materialized_store에서 content 반환
    path = Pmat
else:
    IPFS cat(ipfs_cid)
    external_fetch_delay 추가
    path = Plight
  ↓
content_hash 검증
  ↓
Vehicle에 content + verification_info + latency 반환
```

### 8.2 Response format

```json
{
  "block_id": "b000001",
  "path": "Pmat",
  "content": {},
  "verification_info": {
    "block_header": "header_hash...",
    "accumulator_root": "mock_root",
    "accumulator_proof": "mock_proof",
    "content_hash": "sha256..."
  },
  "verified": true,
  "latency_ms": 4.31
}
```

---

## 9. SAMBA 상태 전환 정책

원고 수식:

```text
F_i(t) = λF_i(t-1) + q_i(t)
```

```text
state(b_i) = materialized, if F_i(t) >= θ
state(b_i) = lightweight,   if F_i(t) <  θ
```

실험 구현에서는 threshold tuning을 피하기 위해 top-K 방식으로 구체화한다.

```text
각 epoch마다 score 상위 K% block → materialized
나머지 block → lightweight
```

기본값:

```text
decay_factor λ = 0.95
epoch_size = 1000 queries
materialized_ratio = 10%
```

---

## 10. Baseline 정책

### 10.1 Full-Sharded

```text
모든 block content를 RSU local store에 저장
모든 query는 local hit
IPFS fetch 없음
저장량 최대, 조회 지연 최소
```

저장량:

```text
S_full = N * (S_meta + S_content)
```

### 10.2 Lightweight / SLIM-like

```text
RSU는 metadata, hash, proof, IPFS CID만 저장
모든 content는 IPFS archive에 저장
모든 query는 IPFS fetch 발생
저장량 최소, 조회 지연 최대
```

저장량:

```text
S_light = N * S_meta
```

### 10.3 SAMBA

```text
RSU는 모든 metadata 저장
조회 빈도 score 상위 K% block content만 materialized local store에 유지
나머지는 IPFS archive에 저장
```

저장량:

```text
S_samba = N * S_meta + N_materialized * S_content
```

---

## 11. 실험 파라미터

기본 설정:

```text
num_blocks = 50,000
num_shards = 2 또는 4
num_vehicles = 500
query_count = 50,000
warmup_queries = 10,000
payload_size = 4 KB
metadata_size = 576 B
materialized_ratio = 10%
decay_factor = 0.95
epoch_size = 1000
external_fetch_delay = 50 ms
```

Metadata 구성:

```text
block header = 256 B
content hash = 32 B
accumulator root = 32 B
accumulator proof = 256 B
metadata total = 576 B
```

---

## 12. Latency 모델

```text
L_q = T_fabric_query + T_lookup + T_verify + T_local + I_cold * (T_ipfs_fetch + T_external_delay)
```

| 항목 | 의미 |
|---|---|
| `T_fabric_query` | Fabric metadata query 시간 |
| `T_lookup` | local store 또는 metadata lookup 시간 |
| `T_verify` | content hash/header hash 검증 시간 |
| `T_local` | RSU local response delay |
| `T_ipfs_fetch` | Docker IPFS cat 실제 측정 시간 |
| `T_external_delay` | 외부 저장 계층 접근 지연 모델링 값 |
| `I_cold` | lightweight/cold fetch이면 1, materialized hit이면 0 |

실제 `sleep()`은 사용하지 않고 latency 값에 더한다.

```python
latency_ms = fabric_query_ms + local_delay_ms + verify_ms
if path == "Plight":
    latency_ms += ipfs_fetch_ms + external_fetch_delay_ms
```

---

## 13. 필수 실험

### Exp 1. Query distribution별 조회 지연

설정:

```text
num_blocks = 50,000
query_count = 50,000
warmup = 10,000
materialized_ratio = 10%
external_fetch_delay = 50 ms
```

Workload:

```text
Uniform
Zipf α = 0.6
Zipf α = 1.0
Zipf α = 1.2
```

비교군:

```text
Full-Sharded
Lightweight
SAMBA
```

측정:

```text
Average latency
P95 latency
P99 latency
Materialized hit ratio
IPFS fetch count
```

출력:

```text
plots/fig1_latency_distribution.png
plots/fig2_hit_ratio.png
results/exp1_latency_distribution.csv
```

---

### Exp 2. External fetch delay sensitivity

설정:

```text
workload = Zipf α=1.0
materialized_ratio = 10%
external_fetch_delay = 20, 50, 100 ms
```

측정:

```text
Average latency
P95 latency
P99 latency
IPFS fetch count
```

출력:

```text
plots/fig3_p95_fetch_delay.png
results/exp2_fetch_delay.csv
```

---

### Exp 3. Storage overhead

설정:

```text
num_blocks = 10k, 50k, 100k
payload_size = 4 KB
metadata_size = 576 B
materialized_ratio = 10%
```

측정:

```text
Per-shard logical storage
Storage reduction vs Full
```

출력:

```text
plots/fig4_storage_overhead.png
results/exp3_storage.csv
```

---

### Exp 4. Storage-latency trade-off

설정:

```text
materialized_ratio = 1%, 5%, 10%, 20%, 50%
workload = Zipf α=1.0
external_fetch_delay = 50 ms
```

측정:

```text
x-axis: storage overhead
y-axis: average latency or P95 latency
```

출력:

```text
plots/fig5_tradeoff.png
results/exp4_tradeoff.csv
```

---

## 14. 결과 해석 방향

### 기대 결과 패턴

```text
Full-Sharded:
  latency 가장 낮음
  storage 가장 큼

Lightweight:
  storage 가장 낮음
  latency 가장 큼

SAMBA:
  storage는 Lightweight보다 크지만 Full보다 훨씬 작음
  latency는 Lightweight보다 낮고 Full에 가까움
  Zipf skew가 커질수록 hit ratio 증가
```

### 논문 핵심 문장

```text
SAMBA는 모든 블록을 RSU shard 내부에 저장하는 Full-Sharded 구조보다 저장량을 줄이면서, 모든 원문 content를 외부 저장 계층에서 가져오는 Lightweight 구조보다 검증 가능한 traffic-state 조회 지연을 줄인다. 이는 조회 빈도 기반 materialization이 반복적인 외부 저장 계층 접근을 감소시키기 때문이다.
```

---

## 15. Section IV 작성 틀

```text
IV. 구현 및 실험

4.1 구현 환경 및 데이터셋
- Hyperledger Fabric 기반 prototype
- Fabric channel을 RSU shard로 구성
- Docker IPFS를 외부 저장 계층으로 구성
- 차량은 lightweight client로 구현
- synthetic traffic-state block 생성

4.2 비교 기법
- Full-Sharded
- Lightweight
- SAMBA

4.3 성능 지표
- Average query latency
- P95 query latency
- Storage overhead
- Materialized hit ratio
- IPFS fetch count

4.4 조회 지연 분석
- query distribution별 latency
- external fetch delay별 P95 latency

4.5 저장량 분석
- block 수 증가에 따른 logical storage overhead

4.6 Storage-latency trade-off
- materialized ratio 변화에 따른 저장량/지연 변화
```

---

## 16. 실패 시 우회 플랜

### IPFS 실패

```text
IPFS CID 대신 local file URI 사용
External archive storage로 표현
```

### Fabric 실패

```text
Python mock ledger로 metadata/state 관리
논문 표현을 prototype-based simulation으로 낮춤
```

### 시간 부족

필수 결과만 확보:

```text
1. Exp 1 latency distribution
2. Exp 3 storage overhead
3. Exp 4 trade-off
```

---

## 17. 체크리스트

```text
[ ] conda env 생성
[ ] IPFS docker 실행
[ ] IPFS add/cat 성공
[ ] crypto-config.yaml 작성
[ ] cryptogen generate 성공
[ ] configtx.yaml 작성
[ ] genesis/channel artifacts 생성
[ ] Fabric orderer/peer 실행
[ ] shard1channel 생성
[ ] shard2channel 생성
[ ] samba_cc 배포
[ ] Python IPFS archive 모듈 작성
[ ] RSU gateway 작성
[ ] Vehicle workload 작성
[ ] Full/Lightweight/SAMBA policy 작성
[ ] Exp1 실행
[ ] Exp2 실행
[ ] Exp3 실행
[ ] Exp4 실행
[ ] CSV 저장
[ ] PNG 저장
[ ] Section IV 작성
```

