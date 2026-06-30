import json
import time
from typing import Any, Dict, Tuple

from fabric_client import FabricClient
from ipfs_archive import IPFSArchive


class RSUGateway:
    def __init__(
        self,
        fabric: FabricClient | None = None,
        ipfs: IPFSArchive | None = None,
        external_fetch_delay_ms: float = 50.0,
        local_rsu_delay_ms: float = 1.0,
    ):
        self.fabric = fabric or FabricClient()
        self.ipfs = ipfs or IPFSArchive()
        self.external_fetch_delay_ms = external_fetch_delay_ms
        self.local_rsu_delay_ms = local_rsu_delay_ms

        # 실험용 local materialized content store
        # key = block_id, value = content object
        self.local_store: Dict[str, Dict[str, Any]] = {}

    @staticmethod
    def canonical_json_bytes(obj: Dict[str, Any]) -> bytes:
        return json.dumps(
            obj,
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")

    @staticmethod
    def make_header_hash(block_id: str, shard_id: str, timestamp: int, content_hash: str) -> str:
        import hashlib

        header_obj = {
            "block_id": block_id,
            "shard_id": shard_id,
            "timestamp": timestamp,
            "content_hash": content_hash,
        }
        data = json.dumps(header_obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
        return hashlib.sha256(data).hexdigest()

    def register_block(
        self,
        shard_id: str,
        block_id: str,
        content: Dict[str, Any],
        state: str,
        timestamp: int,
        content_size: int = 4096,
        metadata_size: int = 576,
    ) -> Dict[str, Any]:
        """
        traffic-state block을 IPFS에 저장하고,
        Fabric chaincode에 block metadata를 등록한다.

        state:
          - materialized: RSU local store에도 content 저장
          - lightweight: IPFS에만 content 저장
        """
        if state not in {"materialized", "lightweight"}:
            raise ValueError("state must be materialized or lightweight")

        cid, content_hash, actual_size, ipfs_add_ms = self.ipfs.add_json(
            content,
            name=f"{block_id}.json",
        )

        header_hash = self.make_header_hash(
            block_id=block_id,
            shard_id=shard_id,
            timestamp=timestamp,
            content_hash=content_hash,
        )

        if state == "materialized":
            self.local_store[block_id] = content

        out, fabric_put_ms = self.fabric.put_block_meta(
            shard_id=shard_id,
            block_id=block_id,
            timestamp=timestamp,
            state=state,
            content_hash=content_hash,
            header_hash=header_hash,
            accumulator_root=f"root_{block_id}",
            accumulator_proof=f"proof_{block_id}",
            ipfs_cid=cid,
            content_size=content_size,
            metadata_size=metadata_size,
            wait_for_event=True,
        )

        return {
            "block_id": block_id,
            "shard_id": shard_id,
            "state": state,
            "ipfs_cid": cid,
            "content_hash": content_hash,
            "header_hash": header_hash,
            "actual_size": actual_size,
            "ipfs_add_ms": ipfs_add_ms,
            "fabric_put_ms": fabric_put_ms,
            "fabric_output": out,
        }

    def query_block(
        self,
        shard_id: str,
        block_id: str,
    ) -> Dict[str, Any]:
        """
        차량 query 처리.
        이 함수의 latency_ms가 실험에서 차량 조회 지연으로 사용됨.

        포함되는 것:
          - Fabric GetBlockMeta query time
          - local lookup or IPFS fetch time
          - content hash verification time
          - lightweight일 경우 external_fetch_delay_ms

        포함하지 않는 것:
          - PutBlockMeta
          - UpdateScore
          - SetBlockState
        """
        total_start = time.perf_counter()

        meta, fabric_query_ms = self.fabric.get_block_meta(shard_id, block_id)

        state = meta["state"]
        expected_hash = meta["content_hash"]

        fetch_ms = 0.0
        modeled_external_delay_ms = 0.0

        if state == "materialized":
            path = "Pmat"

            local_start = time.perf_counter()
            if block_id not in self.local_store:
                # 실험 중 프로세스 재시작 등으로 local store가 비어 있으면 fallback
                # 논문 결과에서는 이런 fallback이 발생하지 않도록 초기화 단계에서 local_store를 유지해야 함.
                content, fetched_hash, _, ipfs_fetch_ms = self.ipfs.cat_json(meta["ipfs_cid"])
                fetch_ms = ipfs_fetch_ms
            else:
                content = self.local_store[block_id]
                fetch_ms = (time.perf_counter() - local_start) * 1000.0

        elif state == "lightweight":
            path = "Plight"

            content, fetched_hash, _, ipfs_fetch_ms = self.ipfs.cat_json(meta["ipfs_cid"])
            fetch_ms = ipfs_fetch_ms
            modeled_external_delay_ms = self.external_fetch_delay_ms

        else:
            raise RuntimeError(f"unknown block state: {state}")

        verify_start = time.perf_counter()
        actual_hash = self.ipfs.sha256_bytes(self.canonical_json_bytes(content))
        verified = actual_hash == expected_hash
        verify_ms = (time.perf_counter() - verify_start) * 1000.0

        total_ms = (
            fabric_query_ms
            + self.local_rsu_delay_ms
            + fetch_ms
            + verify_ms
            + modeled_external_delay_ms
        )

        wall_ms = (time.perf_counter() - total_start) * 1000.0

        response = {
            "block_id": block_id,
            "shard_id": shard_id,
            "path": path,
            "state": state,
            "verified": verified,
            "latency_ms": total_ms,
            "wall_ms": wall_ms,
            "fabric_query_ms": fabric_query_ms,
            "fetch_ms": fetch_ms,
            "verify_ms": verify_ms,
            "local_rsu_delay_ms": self.local_rsu_delay_ms,
            "external_fetch_delay_ms": modeled_external_delay_ms,
            "content": content,
            "verification_info": {
                "block_header": meta["header_hash"],
                "accumulator_root": meta["accumulator_root"],
                "accumulator_proof": meta["accumulator_proof"],
                "content_hash": meta["content_hash"],
                "ipfs_cid": meta["ipfs_cid"],
            },
        }

        return response

    def update_score_async_style(
        self,
        shard_id: str,
        block_id: str,
        decay_bps: int = 9500,
        query_count: int = 1,
    ) -> float:
        """
        SAMBA score 갱신.
        조회 latency에는 포함하지 않는다.
        """
        _, ms = self.fabric.update_score(
            shard_id=shard_id,
            block_id=block_id,
            decay_bps=decay_bps,
            query_count=query_count,
            wait_for_event=True,
        )
        return ms

    def set_state(
        self,
        shard_id: str,
        block_id: str,
        state: str,
        content: Dict[str, Any] | None = None,
    ) -> float:
        """
        block state 변경.
        materialized로 바꿀 때는 local_store에도 content를 넣어야 함.
        """
        if state == "materialized" and content is not None:
            self.local_store[block_id] = content

        if state == "lightweight" and block_id in self.local_store:
            del self.local_store[block_id]

        _, ms = self.fabric.set_block_state(
            shard_id=shard_id,
            block_id=block_id,
            state=state,
            wait_for_event=True,
        )
        return ms


if __name__ == "__main__":
    gateway = RSUGateway(external_fetch_delay_ms=50.0)

    now = int(time.time())

    mat_id = f"b_mat_{now}"
    light_id = f"b_light_{now}"

    mat_content = {
        "block_id": mat_id,
        "shard_id": "shard1",
        "timestamp": now,
        "location": "road_1",
        "event_type": "accident",
        "speed": 12.5,
        "risk_level": 4,
        "payload": "materialized test payload",
    }

    light_content = {
        "block_id": light_id,
        "shard_id": "shard1",
        "timestamp": now,
        "location": "road_2",
        "event_type": "congestion",
        "speed": 18.2,
        "risk_level": 3,
        "payload": "lightweight test payload",
    }

    print("[REGISTER MATERIALIZED]")
    print(gateway.register_block(
        shard_id="shard1",
        block_id=mat_id,
        content=mat_content,
        state="materialized",
        timestamp=now,
    ))

    print("[REGISTER LIGHTWEIGHT]")
    print(gateway.register_block(
        shard_id="shard1",
        block_id=light_id,
        content=light_content,
        state="lightweight",
        timestamp=now,
    ))

    print("[QUERY MATERIALIZED]")
    res1 = gateway.query_block("shard1", mat_id)
    print(json.dumps({
        k: v for k, v in res1.items()
        if k not in {"content"}
    }, indent=2, ensure_ascii=False))

    print("[QUERY LIGHTWEIGHT]")
    res2 = gateway.query_block("shard1", light_id)
    print(json.dumps({
        k: v for k, v in res2.items()
        if k not in {"content"}
    }, indent=2, ensure_ascii=False))