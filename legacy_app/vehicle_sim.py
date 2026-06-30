import json
import time
from typing import Dict, List, Any

import numpy as np

from rsu_gateway import RSUGateway
from workload import generate_uniform_workload, generate_zipf_workload


class VehicleClient:
    def __init__(self, vehicle_id: str, gateway: RSUGateway):
        self.vehicle_id = vehicle_id
        self.gateway = gateway

    def query(self, shard_id: str, block_id: str) -> Dict[str, Any]:
        res = self.gateway.query_block(shard_id, block_id)

        return {
            "vehicle_id": self.vehicle_id,
            "shard_id": shard_id,
            "block_id": block_id,
            "path": res["path"],
            "state": res["state"],
            "verified": res["verified"],
            "latency_ms": res["latency_ms"],
            "wall_ms": res["wall_ms"],
            "fabric_query_ms": res["fabric_query_ms"],
            "fetch_ms": res["fetch_ms"],
            "verify_ms": res["verify_ms"],
            "external_fetch_delay_ms": res["external_fetch_delay_ms"],
        }


def summarize_results(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    latencies = np.array([r["latency_ms"] for r in records], dtype=float)

    total = len(records)
    materialized_hits = sum(1 for r in records if r["path"] == "Pmat")
    ipfs_fetches = sum(1 for r in records if r["path"] == "Plight")
    verified = sum(1 for r in records if r["verified"])

    return {
        "queries": total,
        "avg_latency_ms": float(np.mean(latencies)) if total else 0.0,
        "p50_latency_ms": float(np.percentile(latencies, 50)) if total else 0.0,
        "p95_latency_ms": float(np.percentile(latencies, 95)) if total else 0.0,
        "p99_latency_ms": float(np.percentile(latencies, 99)) if total else 0.0,
        "materialized_hit_ratio": materialized_hits / total if total else 0.0,
        "ipfs_fetch_ratio": ipfs_fetches / total if total else 0.0,
        "verified_ratio": verified / total if total else 0.0,
    }


def run_vehicle_queries(
    gateway: RSUGateway,
    shard_id: str,
    workload: List[str],
    num_vehicles: int = 10,
) -> List[Dict[str, Any]]:
    vehicles = [
        VehicleClient(vehicle_id=f"veh_{i:04d}", gateway=gateway)
        for i in range(num_vehicles)
    ]

    records = []

    for i, block_id in enumerate(workload):
        vehicle = vehicles[i % num_vehicles]
        rec = vehicle.query(shard_id, block_id)
        records.append(rec)

    return records


if __name__ == "__main__":
    gateway = RSUGateway(external_fetch_delay_ms=50.0)

    shard_id = "shard1"
    now = int(time.time())

    # 테스트용 block 6개 등록
    block_ids = []
    for i in range(6):
        block_id = f"b_vehicle_test_{now}_{i}"
        state = "materialized" if i < 2 else "lightweight"

        content = {
            "block_id": block_id,
            "shard_id": shard_id,
            "timestamp": now + i,
            "location": f"road_{i}",
            "event_type": "congestion" if i % 2 == 0 else "accident",
            "speed": 20.0 + i,
            "risk_level": i % 5,
            "payload": "x" * 256,
        }

        gateway.register_block(
            shard_id=shard_id,
            block_id=block_id,
            content=content,
            state=state,
            timestamp=now + i,
        )

        block_ids.append(block_id)

    workload = generate_zipf_workload(
        block_ids=block_ids,
        query_count=20,
        alpha=1.0,
        seed=42,
    )

    records = run_vehicle_queries(
        gateway=gateway,
        shard_id=shard_id,
        workload=workload,
        num_vehicles=5,
    )

    print("[RECORD SAMPLE]")
    print(json.dumps(records[:3], indent=2, ensure_ascii=False))

    summary = summarize_results(records)

    print("[SUMMARY]")
    print(json.dumps(summary, indent=2, ensure_ascii=False))