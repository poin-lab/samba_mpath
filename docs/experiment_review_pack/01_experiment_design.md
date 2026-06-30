# 01. 실험 설계 정리

## 환경

```text
blocks = 2,000
payload = IPFS pin + local payload file
RSU = 3
ledger = 모든 RSU가 metadata/header 2,000개 보유
initial state = no cache, Light 구조
IPFS gateway = localhost:8080
artificial delay = 없음
```

Fabric chaincode는 실시간 query를 처리하지 않는다.

역할은 다음과 같다.

```text
DataAnchorTx 저장
AccessSummaryTx 기록
G score 갱신
MPath snapshot 생성
```

실제 payload 조회는 Python RSU data-plane이 수행한다.

## 워크로드

```text
query count = 10,000
worker = 1
RSU assignment = query마다 random
distribution = global Zipf
seed = fixed
overlap = 0
alpha = 1.5, 0.5
```

분포 의미:

```text
alpha=1.5 = high skew, 요청이 소수 block에 집중
alpha=0.5 = low skew, 요청이 넓게 분산
```

## 에폭 구조

```text
epoch size = 100 queries
hotspot shift = 1,000 queries
total epochs = 100
hotspot windows = 10
```

동작 흐름:

```text
100 query replay
  -> AccessSummaryTx 제출
  -> G score 갱신
  -> MPath 갱신
  -> 다음 100 query는 갱신된 context로 replay
```

핫스팟은 1,000 query마다 이동한다.

## 비교 방법

| Method | 경로 | 설명 |
|---|---|---|
| Light | `P_external` | 캐시 없음, 항상 IPFS/external |
| Full | `P_local` | 모든 payload local 보유 |
| SAMBA-Local | `P_local + P_external` | K cache만 사용, miss 시 external |
| SAMBA-MPath | `P_local + P_peer + P_external` | K cache + MPath peer, 최종 miss 시 external |

## K/L 조합

논문 설계상 전체 격자는 다음과 같다.

| K 비율 | K | L=K | L=2K | L=3K |
|---:|---:|---:|---:|---:|
| 1% | 20 | 20 | 40 | 60 |
| 5% | 100 | 100 | 200 | 300 |
| 8% | 160 | 160 | 320 | 480 |
| 10% | 200 | 200 | 400 | 600 |
| 15% | 300 | 300 | 600 | 900 |
| 20% | 400 | 400 | 800 | 1200 |

현재 실제 Fabric 실험 완료 범위:

```text
K = 20, 100, 200
L = K, 2K, 3K
profile = high, low
36 method scenarios = 18 K/L/profile scenarios x 4 methods
```

미실행 선택 항목:

```text
K = 160, 300, 400
```

## 지표

메인 지표:

```text
local_hit_ratio
peer_hit_ratio
served_hit_ratio = local_hit_ratio + peer_hit_ratio
external_fetch_ratio
avg_e2e_ms
p95_e2e_ms
storage_ratio_vs_full
```

보조 지표:

```text
path별 latency
epoch별 served_hit
hotspot window별 served_hit
Fabric control-plane overhead
```
