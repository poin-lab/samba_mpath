# SAMBA-MPath 체인코드 구조

이 디렉터리는 SAMBA-MPath 실험을 위한 **슬림 Fabric control-plane 체인코드**를 담고 있다.

이 체인코드는 차량 query를 직접 처리하지 않는다. 실시간 query 처리, RSU-local F 점수,
local cache 판단, peer fetch, external fetch, latency 측정, payload 검증은 Python RSU
실험 드라이버가 담당한다.

체인코드는 ledger-confirmed anchor와 epoch 단위 access evidence만 기록하고, 이를 기반으로
shard-level G 점수와 Materialized PATH view를 계산한다.

## 핵심 구조

SAMBA-MPath는 두 경로를 분리한다.

```text
Off-chain RSU fast path:
  vehicle query
    -> local cache
    -> peer RSU via MPath
    -> external/IPFS/cloud
    -> payload hash / accumulator-anchor verification

On-chain control path:
  DataAnchorTx
    -> AccessSummaryTx
    -> shard-level G update
    -> Materialized PATH snapshot
```

핵심 구분은 다음과 같다.

```text
F score = RSU-local cache 판단용 점수, off-chain 유지
G score = shard-level 반복 수요 점수, on-chain 유지
```

즉, SAMBA-MPath는 query마다 블록체인을 호출하는 구조가 아니다. 차량 query는 RSU가 빠르게
처리하고, 블록체인은 anchor와 epoch 단위 접근 근거를 확정하는 역할만 한다.

## 남아 있는 Go 파일

### `main.go`

Fabric chaincode entry point다.

여기에 `SmartContract` 타입이 정의되어 있다.

```go
type SmartContract struct {
    contractapi.Contract
}
```

그리고 아래 코드로 체인코드를 시작한다.

```go
contractapi.NewChaincode(new(SmartContract))
```

이전의 `contract.go`는 제거했고, `SmartContract` 정의는 `main.go`로 합쳤다. IDE에
`contract.go` 탭이 아직 보이면 stale open tab이다.

### `chaincode.go`

Fabric에서 직접 호출하는 public API가 모여 있는 핵심 파일이다.

현재 callable chaincode function은 다음 8개다.

```text
InitExperiment
BatchRegisterDataAnchors
SubmitAccessSummaryTx
FinalizeShardEpoch
GetMPathSnapshot
GetGTopK
GetExperimentCounters
ResetExperiment
```

전체 흐름은 다음과 같다.

```text
InitExperiment
  -> BatchRegisterDataAnchors
  -> SubmitAccessSummaryTx per RSU per epoch
  -> FinalizeShardEpoch
  -> GetMPathSnapshot / GetGTopK
```

각 함수의 역할은 다음과 같다.

- `InitExperiment`: 실험 설정 저장. `lambda`, `theta_path`, RSU 목록, cache budget, path budget을 저장한다.
- `BatchRegisterDataAnchors`: payload 전체가 아니라 검증용 anchor만 ledger에 저장한다.
- `SubmitAccessSummaryTx`: 각 RSU가 epoch 동안 모은 access count와 holder 광고를 제출한다.
- `FinalizeShardEpoch`: epoch summary를 기반으로 shard-level G 점수를 한 번 갱신한다.
- `GetMPathSnapshot`: finalize된 epoch에 대해 holder-backed warm-path view를 반환한다.
- `GetGTopK`: 현재 G 점수 상위 query/block을 반환한다.
- `GetExperimentCounters`: anchor, summary, holder, G, epoch state 개수를 확인한다.
- `ResetExperiment`: 해당 experiment state를 삭제한다.

### `models.go`

논문 모델에 대응되는 data structure를 모은 파일이다.

주요 타입은 다음과 같다.

```text
ExperimentConfig
DataAnchorTx
AccessSummaryTx
AccessCount
HolderAdvert
GScore
HolderRecord
EpochState
MPathViewEntry
MPathSnapshot
HotnessTopK
```

논문 요소와 코드의 대응은 다음과 같다.

```text
DataAnchorTx      = accumulator/header/content hash 기반 payload anchor
AccessSummaryTx  = RSU가 epoch마다 올리는 접근 근거
GScore           = shard-level hotness score
HolderRecord     = 특정 RSU가 payload를 보유한다는 근거
MPathSnapshot    = Materialized PATH peer-retrieval view
```

### `mpath.go`

G 점수와 MPath 계산 로직을 담은 파일이다.

주요 내부 함수는 다음과 같다.

```text
decayG
addG
computeMPath
loadG
holdersByQuery
mpathRoot
```

G 점수 갱신 모델은 다음과 같다.

```text
G_t = lambda * G_{t-1} + sum_r q_{r,i}(t)
```

MPath 후보 조건은 다음과 같다.

```text
candidate if G >= theta_path and at least one holder RSU exists
then keep top L_path candidates by G
```

따라서 MPath는 모든 cache entry를 담는 테이블이 아니다. 요청 RSU local cache에 없지만 shard 내부
다른 RSU가 들고 있는 warm block을 찾기 위한 peer retrieval view다.

### `keys.go`

Ledger state key와 prefix helper를 모은 파일이다.

현재 state prefix는 다음과 같다.

```text
cfg:        experiment config
anchor:     DataAnchorTx
qidx:       query_hash -> block_id index
summary:    AccessSummaryTx
holder:     HolderRecord
g:          GScore
epoch:      EpochState
```

Fabric world state는 key-value store이므로, range query를 쉽게 하기 위해 prefix를 분리해 둔다.

### `state.go`

공통 utility 함수들을 모은 파일이다.

주요 함수는 다음과 같다.

```text
parseI64 / parseI64Default
putJSON / getJSON
scanValues
deletePrefix
sha256Hex
configuredRSU
```

`scanValues`는 generic을 쓰지 않는 형태로 작성했다. 일부 IDE/gopls 환경에서 generic helper를
잘못 해석해 빨간줄이 뜨는 것을 피하기 위한 선택이다.

### `samba.go`

패키지 전체의 방향을 설명하는 짧은 orientation comment 파일이다.

여기에는 이 체인코드가 ledger control plane이고, RSU fast path는 Python 실험 드라이버에 있다는
설명이 들어 있다.

## 체인코드에 일부러 넣지 않은 것

다음 요소들은 의도적으로 off-chain에 둔다.

```text
Vehicle query handling
RSU-local F score
Payload cache admission/eviction
Peer RSU fetch
External/IPFS/cloud fetch
Actual payload storage
Per-query logging
Latency measurement
Storage-ratio experiment accounting
Accumulator witness verification execution
```

체인코드는 payload 검증에 필요한 anchor를 저장하지만, 실제 response verification은 RSU data plane에서
수행한다.

## 실험 API 호출 순서

1. 실험 설정 초기화

```text
InitExperiment(configJSON)
```

2. payload anchor 등록

```text
BatchRegisterDataAnchors(anchorsJSON)
```

3. 각 epoch마다 각 RSU가 access summary 제출

```text
SubmitAccessSummaryTx(summaryJSON)
```

4. epoch finalize

```text
FinalizeShardEpoch(expID, epoch, pathBudget)
```

5. control-plane state 조회

```text
GetGTopK(expID, limit)
GetMPathSnapshot(expID, epoch, pathBudget)
GetExperimentCounters(expID)
```

## State 전이 요약

```text
DataAnchorTx
  stores: query_hash -> block_id and verification anchor

AccessSummaryTx
  stores: RSU epoch counts and holder advertisements

FinalizeShardEpoch
  computes: G_t = lambda * G_{t-1} + sum_r q_{r,i}(t)
  stores: EpochState

GetMPathSnapshot
  computes: top holder-backed entries where G >= theta_path
```

## 현재 컴파일 체크

현재 슬림 체인코드는 아래 명령을 통과한다.

```text
go test ./...
go vet ./...
```

명령은 다음 디렉터리에서 실행한다.

```text
samba/fabric_exp/chaincode/samba_cc
```
