import hashlib
import json
import os
import time
from collections import Counter
from typing import Any, Dict, List, Set, Tuple

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from tqdm import tqdm

from fabric_client import FabricClient
from rsu_gateway import RSUGateway
from vehicle_sim import summarize_results


# ============================================================
# Global config
# ============================================================

SHARD_ID = "shard1"

RESULT_DIR = "results"
PLOT_DIR = "plots"

RUN_ID = int(time.time())

# 핵심 통제 변수
REUSE_PROBS = [0.2, 0.5, 0.8]
MATERIALIZED_RATIOS = [0.05, 0.10, 0.20]
BLOCK_COUNTS = [40, 80, 160]

# 기본값
DEFAULT_NUM_BLOCKS = 80
DEFAULT_REUSE_PROB = 0.8
DEFAULT_MATERIALIZED_RATIO = 0.10

# 빠르게 먼저 돌리고 싶으면 아래처럼 바꿔도 됨
# BLOCK_COUNTS = [40, 80]
# DEFAULT_NUM_BLOCKS = 40

WARMUP_QUERIES = 30
MEASURED_QUERIES = 80
SEARCH_QUERY_COUNT = 25
NUM_VEHICLES = 20

CONTENT_SIZE = 4096
METADATA_SIZE = 576
PAYLOAD_SIZE = 4096

EXTERNAL_FETCH_DELAY_MS = 50.0
LOCAL_RSU_DELAY_MS = 1.0

SEED = 42


# ============================================================
# Utility
# ============================================================

def ensure_dirs() -> None:
    os.makedirs(RESULT_DIR, exist_ok=True)
    os.makedirs(PLOT_DIR, exist_ok=True)


def sha256_text(x: str) -> str:
    return hashlib.sha256(x.encode("utf-8")).hexdigest()


def make_block_ids(prefix: str, num_blocks: int) -> List[str]:
    return [f"{prefix}_{RUN_ID}_{i:06d}" for i in range(num_blocks)]


def make_content(block_id: str, shard_id: str, idx: int) -> Dict[str, Any]:
    payload = "x" * max(128, PAYLOAD_SIZE - 256)

    return {
        "block_id": block_id,
        "shard_id": shard_id,
        "timestamp": 1710000000 + idx,
        "location": f"road_{idx % 64}",
        "event_type": ["accident", "congestion", "debris", "hazard"][idx % 4],
        "speed": float(10 + (idx % 70)),
        "density": float((idx % 100) / 100.0),
        "risk_level": int(idx % 5),
        "payload": payload,
    }


def logical_storage_mb(policy: str, num_blocks: int, materialized_count: int) -> float:
    if policy == "Full":
        total_bytes = num_blocks * (METADATA_SIZE + CONTENT_SIZE)
    elif policy == "Lightweight":
        total_bytes = num_blocks * METADATA_SIZE
    else:
        total_bytes = num_blocks * METADATA_SIZE + materialized_count * CONTENT_SIZE

    return total_bytes / (1024 * 1024)


# ============================================================
# Scheduler / workload
# ============================================================

def get_materialized_capacity(num_blocks: int, materialized_ratio: float) -> int:
    return max(2, int(num_blocks * materialized_ratio))


def generate_warmup_queries(
    block_ids: List[str],
    materialized_ratio: float,
    query_count: int,
    seed: int,
) -> List[str]:
    """
    warmup 구간 query 생성.

    목적:
      - 처음에는 모든 block이 lightweight
      - warmup query에서 여러 block이 반복 요청됨
      - scheduler는 이 query count를 보고 top-K를 materialized path에 올림

    방식:
      - 전체 block 중 K개를 latent hot pool로 랜덤 선택
      - warmup query는 이 hot pool에서 Zipf-like로 주로 발생
      - 일부 query는 다른 block에서도 발생
    """
    rng = np.random.default_rng(seed)

    n = len(block_ids)
    k = get_materialized_capacity(n, materialized_ratio)

    shuffled = block_ids.copy()
    rng.shuffle(shuffled)

    latent_hot_pool = shuffled[:k]
    cold_pool = shuffled[k:]
    if not cold_pool:
        cold_pool = shuffled

    ranks = np.arange(1, len(latent_hot_pool) + 1)
    probs = 1.0 / ranks
    probs = probs / probs.sum()

    warmup = []
    for _ in range(query_count):
        # warmup 자체에서는 hot query가 대체로 많이 나온다고 가정
        if rng.random() < 0.8:
            idx = rng.choice(len(latent_hot_pool), p=probs)
            warmup.append(latent_hot_pool[int(idx)])
        else:
            warmup.append(str(rng.choice(cold_pool)))

    return warmup


def scheduler_select_topk(
    block_ids: List[str],
    warmup_queries: List[str],
    materialized_ratio: float,
) -> List[str]:
    """
    Python experiment driver가 epoch scheduler 역할 수행.

    warmup query count 기준으로 top-K block 선택.
    이 top-K가 materialized access path가 됨.
    """
    k = get_materialized_capacity(len(block_ids), materialized_ratio)

    counts = Counter(warmup_queries)
    ranked = [bid for bid, _ in counts.most_common(k)]

    if len(ranked) < k:
        for bid in block_ids:
            if bid not in ranked:
                ranked.append(bid)
            if len(ranked) >= k:
                break

    return ranked[:k]


def generate_measured_queries(
    block_ids: List[str],
    materialized_path: List[str],
    reuse_prob: float,
    query_count: int,
    seed: int,
) -> List[str]:
    """
    measured query 생성.

    REUSE_PROB 의미:
      measured query가 warmup에서 hot으로 판단되어
      materialized path에 올라간 block 집합에서 다시 나올 확률.

    즉 단일 query 하나가 반복되는 게 아니라,
    materialized path에 있는 여러 hot block 중 하나가 다시 요청됨.
    """
    rng = np.random.default_rng(seed)

    materialized_path = list(materialized_path)
    non_mat_pool = [bid for bid in block_ids if bid not in set(materialized_path)]
    if not non_mat_pool:
        non_mat_pool = block_ids

    ranks = np.arange(1, len(materialized_path) + 1)
    probs = 1.0 / ranks
    probs = probs / probs.sum()

    measured = []
    for _ in range(query_count):
        if rng.random() < reuse_prob:
            idx = rng.choice(len(materialized_path), p=probs)
            measured.append(materialized_path[int(idx)])
        else:
            measured.append(str(rng.choice(non_mat_pool)))

    return measured


def compute_reuse_metrics(
    materialized_set: Set[str],
    measured_queries: List[str],
) -> Dict[str, float]:
    total = len(measured_queries)
    used_materialized = {q for q in measured_queries if q in materialized_set}

    actual_reuse_ratio = (
        sum(1 for q in measured_queries if q in materialized_set) / total
        if total else 0.0
    )

    wasted_materialization_ratio = (
        (len(materialized_set) - len(used_materialized)) / len(materialized_set)
        if materialized_set else 0.0
    )

    return {
        "actual_reuse_ratio": actual_reuse_ratio,
        "wasted_materialization_ratio": wasted_materialization_ratio,
    }


def is_materialized_record(r: Dict[str, Any]) -> bool:
    state = str(r.get("state", "")).lower()
    path = str(r.get("path", "")).lower()
    return (
        state == "materialized"
        or "materialized" in path
        or "local" in path
        or "hot" in path
        or "pmat" in path
    )


def is_ipfs_record(r: Dict[str, Any]) -> bool:
    state = str(r.get("state", "")).lower()
    path = str(r.get("path", "")).lower()
    return (
        state == "lightweight"
        or "ipfs" in path
        or "external" in path
        or "cold" in path
        or "light" in path
        or "plight" in path
    )


def add_retrieval_ratios(summary: Dict[str, Any], records: List[Dict[str, Any]]) -> Dict[str, Any]:
    total = len(records)
    if total == 0:
        summary["materialized_hit_ratio"] = 0.0
        summary["ipfs_fetch_ratio"] = 0.0
        summary["pmat_ratio"] = 0.0
        summary["plight_ratio"] = 0.0
        return summary

    mat_hits = sum(1 for r in records if is_materialized_record(r))
    ipfs_hits = sum(1 for r in records if is_ipfs_record(r))

    summary["materialized_hit_ratio"] = mat_hits / total
    summary["ipfs_fetch_ratio"] = ipfs_hits / total
    summary["pmat_ratio"] = mat_hits / total
    summary["plight_ratio"] = ipfs_hits / total

    return summary


# ============================================================
# EXP1: Lookup efficiency by block count N
# ============================================================

def make_search_blocks(num_blocks: int, seed: int) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    rng = np.random.default_rng(seed)

    blocks = []
    for i in range(num_blocks):
        block_id = f"b{i:08d}"
        query_hash = sha256_text(f"traffic-state-{i}")

        blocks.append({
            "block_id": block_id,
            "query_hash": query_hash,
            "score": 0,
        })

    ledger_order = blocks.copy()
    rng.shuffle(ledger_order)

    return blocks, ledger_order


def register_search_dataset(
    fc: FabricClient,
    exp_id: str,
    ledger_order: List[Dict[str, Any]],
    materialized_path: List[Dict[str, Any]],
) -> None:
    mat_hashes = {b["query_hash"] for b in materialized_path}

    for seq, b in enumerate(tqdm(ledger_order, desc=f"PutSearchBlock {exp_id}", leave=False), start=1):
        state = "materialized" if b["query_hash"] in mat_hashes else "lightweight"

        fc.put_search_block(
            shard_id=SHARD_ID,
            exp_id=exp_id,
            seq=seq,
            block_id=b["block_id"],
            query_hash=b["query_hash"],
            score=b["score"],
            state=state,
            wait_for_event=True,
        )

    for pos, b in enumerate(tqdm(materialized_path, desc=f"PutMaterializedPath {exp_id}", leave=False), start=1):
        fc.put_materialized_path(
            shard_id=SHARD_ID,
            exp_id=exp_id,
            position=pos,
            block_id=b["block_id"],
            query_hash=b["query_hash"],
            score=b["score"],
            wait_for_event=True,
        )


def run_lookup_queries(
    fc: FabricClient,
    exp_id: str,
    queries: List[Dict[str, Any]],
    num_blocks: int,
    materialized_count: int,
) -> List[Dict[str, Any]]:
    records = []

    for qid, q in enumerate(tqdm(queries, desc=f"Lookup {exp_id}", leave=False), start=1):
        query_hash = q["query_hash"]

        seq_res, seq_ms = fc.search_sequential(SHARD_ID, exp_id, query_hash)
        path_res, path_ms = fc.search_materialized_path(SHARD_ID, exp_id, query_hash)
        idx_res, idx_ms = fc.search_materialized_index(SHARD_ID, exp_id, query_hash)

        records.append({
            "experiment": "lookup_efficiency",
            "exp_id": exp_id,
            "query_id": qid,
            "num_blocks": num_blocks,
            "materialized_blocks": materialized_count,
            "materialized_ratio": materialized_count / num_blocks,

            "sequential_ms": seq_ms,
            "sequential_comparisons": seq_res["comparisons"],
            "sequential_position": seq_res["position"],

            "path_ms": path_ms,
            "path_comparisons": path_res["comparisons"],
            "path_position": path_res["position"],
            "path_found": path_res["found"],

            "index_ms": idx_ms,
            "index_comparisons": idx_res["comparisons"],
            "index_position": idx_res["position"],
            "index_found": idx_res["found"],
        })

    return records


def summarize_lookup(df: pd.DataFrame) -> pd.DataFrame:
    rows = []

    for n, g in df.groupby("num_blocks"):
        row = {
            "num_blocks": int(n),
            "materialized_blocks": int(g["materialized_blocks"].iloc[0]),
            "materialized_ratio": float(g["materialized_ratio"].iloc[0]),
            "queries": int(len(g)),

            "sequential_avg_ms": float(g["sequential_ms"].mean()),
            "sequential_p95_ms": float(g["sequential_ms"].quantile(0.95)),
            "sequential_avg_comparisons": float(g["sequential_comparisons"].mean()),

            "path_avg_ms": float(g["path_ms"].mean()),
            "path_p95_ms": float(g["path_ms"].quantile(0.95)),
            "path_avg_comparisons": float(g["path_comparisons"].mean()),

            "index_avg_ms": float(g["index_ms"].mean()),
            "index_p95_ms": float(g["index_ms"].quantile(0.95)),
            "index_avg_comparisons": float(g["index_comparisons"].mean()),
        }

        row["path_comparison_reduction"] = (
            1.0 - row["path_avg_comparisons"] / row["sequential_avg_comparisons"]
        )

        row["index_comparison_reduction"] = (
            1.0 - row["index_avg_comparisons"] / row["sequential_avg_comparisons"]
        )

        rows.append(row)

    return pd.DataFrame(rows)


def exp1_lookup_efficiency() -> pd.DataFrame:
    print("\n[EXP1] Lookup efficiency by shard ledger size N")

    fc = FabricClient()
    all_records = []

    for n in BLOCK_COUNTS:
        exp_id = f"lookup_{RUN_ID}_{n}"

        print(f"\n--- EXP1 N={n}, exp_id={exp_id} ---")

        blocks, ledger_order = make_search_blocks(n, seed=SEED + n)

        block_ids = [b["block_id"] for b in blocks]
        warmup = generate_warmup_queries(
            block_ids=block_ids,
            materialized_ratio=DEFAULT_MATERIALIZED_RATIO,
            query_count=WARMUP_QUERIES,
            seed=SEED + n,
        )
        mat_ids = scheduler_select_topk(
            block_ids=block_ids,
            warmup_queries=warmup,
            materialized_ratio=DEFAULT_MATERIALIZED_RATIO,
        )

        count_map = Counter(warmup)

        block_map = {b["block_id"]: b for b in blocks}
        materialized_path = []
        for rank, bid in enumerate(mat_ids):
            b = dict(block_map[bid])
            b["score"] = int(count_map.get(bid, 0) * 10000 + (len(mat_ids) - rank))
            materialized_path.append(b)

        # lookup 실험은 Pmat hit 상황만 보기 위해 materialized path 안에서만 query 발생
        measured_ids = generate_measured_queries(
            block_ids=block_ids,
            materialized_path=mat_ids,
            reuse_prob=1.0,
            query_count=SEARCH_QUERY_COUNT,
            seed=SEED + n + 100,
        )

        queries = [block_map[bid] for bid in measured_ids]

        register_search_dataset(
            fc=fc,
            exp_id=exp_id,
            ledger_order=ledger_order,
            materialized_path=materialized_path,
        )

        records = run_lookup_queries(
            fc=fc,
            exp_id=exp_id,
            queries=queries,
            num_blocks=n,
            materialized_count=len(materialized_path),
        )

        all_records.extend(records)

    df_records = pd.DataFrame(all_records)
    df_summary = summarize_lookup(df_records)

    df_records.to_csv(f"{RESULT_DIR}/exp1_lookup_efficiency_records.csv", index=False)
    df_summary.to_csv(f"{RESULT_DIR}/exp1_lookup_efficiency_summary.csv", index=False)

    plot_lookup_comparisons(df_summary)
    plot_lookup_elapsed_time(df_summary)
    plot_lookup_reduction(df_summary)

    print(df_summary)
    return df_summary


# ============================================================
# Retrieval latency experiments
# ============================================================

def register_blocks_for_policy(
    gateway: RSUGateway,
    policy: str,
    block_ids: List[str],
    materialized_set: Set[str],
) -> None:
    """
    논리:
      초기 block은 lightweight.
      warmup 이후 scheduler가 top-K를 materialized로 승격.
      실험에서는 warmup 이후 epoch snapshot 상태로 등록하여 invoke 수를 줄임.
    """
    for idx, block_id in enumerate(tqdm(block_ids, desc=f"register {policy}", leave=False)):
        content = make_content(block_id, SHARD_ID, idx)

        if policy == "Full":
            state = "materialized"
        elif policy == "Lightweight":
            state = "lightweight"
        elif policy == "SAMBA":
            state = "materialized" if block_id in materialized_set else "lightweight"
        else:
            raise ValueError(policy)

        gateway.register_block(
            shard_id=SHARD_ID,
            block_id=block_id,
            content=content,
            state=state,
            timestamp=1710000000 + idx,
            content_size=CONTENT_SIZE,
            metadata_size=METADATA_SIZE,
        )


def run_retrieval_queries(
    gateway: RSUGateway,
    workload: List[str],
) -> List[Dict[str, Any]]:
    records = []

    for i, block_id in enumerate(tqdm(workload, desc="retrieval query", leave=False)):
        vehicle_id = f"veh_{i % NUM_VEHICLES:04d}"
        res = gateway.query_block(SHARD_ID, block_id)

        records.append({
            "vehicle_id": vehicle_id,
            "shard_id": SHARD_ID,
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
        })

    return records


def run_policy_under_reuse_workload(
    policy: str,
    num_blocks: int,
    materialized_ratio: float,
    reuse_prob: float,
    prefix: str,
    seed: int,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    block_ids = make_block_ids(prefix=f"{prefix}_{policy}", num_blocks=num_blocks)

    warmup_queries = generate_warmup_queries(
        block_ids=block_ids,
        materialized_ratio=materialized_ratio,
        query_count=WARMUP_QUERIES,
        seed=seed,
    )

    scheduled_path = scheduler_select_topk(
        block_ids=block_ids,
        warmup_queries=warmup_queries,
        materialized_ratio=materialized_ratio,
    )

    scheduler_set = set(scheduled_path)

    measured_queries = generate_measured_queries(
        block_ids=block_ids,
        materialized_path=scheduled_path,
        reuse_prob=reuse_prob,
        query_count=MEASURED_QUERIES,
        seed=seed + 1000,
    )

    if policy == "Full":
        materialized_set = set(block_ids)
    elif policy == "Lightweight":
        materialized_set = set()
    elif policy == "SAMBA":
        materialized_set = scheduler_set
    else:
        raise ValueError(policy)

    gateway = RSUGateway(
        external_fetch_delay_ms=EXTERNAL_FETCH_DELAY_MS,
        local_rsu_delay_ms=LOCAL_RSU_DELAY_MS,
    )

    register_blocks_for_policy(
        gateway=gateway,
        policy=policy,
        block_ids=block_ids,
        materialized_set=materialized_set,
    )

    records = run_retrieval_queries(
        gateway=gateway,
        workload=measured_queries,
    )

    summary = summarize_results(records)
    summary = add_retrieval_ratios(summary, records)

    reuse_metrics = compute_reuse_metrics(
        materialized_set=scheduler_set,
        measured_queries=measured_queries,
    )

    materialized_count = len(materialized_set)
    storage_mb = logical_storage_mb(policy, num_blocks, materialized_count)

    row = {
        "policy": policy,
        "num_blocks": num_blocks,
        "reuse_prob": reuse_prob,
        "actual_reuse_ratio": reuse_metrics["actual_reuse_ratio"],
        "materialized_ratio": materialized_ratio if policy == "SAMBA" else (1.0 if policy == "Full" else 0.0),
        "scheduler_capacity_k": len(scheduled_path),
        "warmup_queries": WARMUP_QUERIES,
        "measured_queries": MEASURED_QUERIES,
        "storage_mb": storage_mb,
        "wasted_materialization_ratio": (
            reuse_metrics["wasted_materialization_ratio"] if policy == "SAMBA" else 0.0
        ),
        **summary,
    }

    for r in records:
        r.update({
            "policy": policy,
            "num_blocks": num_blocks,
            "reuse_prob": reuse_prob,
            "materialized_ratio": row["materialized_ratio"],
            "scheduler_capacity_k": len(scheduled_path),
        })

    return row, records


def exp2_reuse_sensitivity() -> pd.DataFrame:
    print("\n[EXP2] Query reuse probability sensitivity")

    rows = []
    all_records = []

    for reuse_prob in REUSE_PROBS:
        for policy in ["Full", "Lightweight", "SAMBA"]:
            print(f"\n--- EXP2 reuse_prob={reuse_prob}, policy={policy} ---")

            row, records = run_policy_under_reuse_workload(
                policy=policy,
                num_blocks=DEFAULT_NUM_BLOCKS,
                materialized_ratio=DEFAULT_MATERIALIZED_RATIO,
                reuse_prob=reuse_prob,
                prefix=f"reuse_r{int(reuse_prob * 100)}",
                seed=1000 + int(reuse_prob * 100),
            )

            row["experiment"] = "reuse_sensitivity"
            rows.append(row)

            for r in records:
                r["experiment"] = "reuse_sensitivity"
            all_records.extend(records)

            print(json.dumps(row, indent=2, ensure_ascii=False))

    df_summary = pd.DataFrame(rows)
    df_records = pd.DataFrame(all_records)

    df_summary.to_csv(f"{RESULT_DIR}/exp2_reuse_sensitivity_summary.csv", index=False)
    df_records.to_csv(f"{RESULT_DIR}/exp2_reuse_sensitivity_records.csv", index=False)

    plot_reuse_latency(df_summary)
    plot_reuse_hit_ratio(df_summary)
    plot_reuse_wasted(df_summary)

    return df_summary


def exp3_materialized_capacity() -> pd.DataFrame:
    print("\n[EXP3] Materialized capacity ratio sensitivity")

    rows = []
    all_records = []

    for materialized_ratio in MATERIALIZED_RATIOS:
        print(f"\n--- EXP3 materialized_ratio={materialized_ratio} ---")

        row, records = run_policy_under_reuse_workload(
            policy="SAMBA",
            num_blocks=DEFAULT_NUM_BLOCKS,
            materialized_ratio=materialized_ratio,
            reuse_prob=DEFAULT_REUSE_PROB,
            prefix=f"capacity_m{int(materialized_ratio * 100)}",
            seed=2000 + int(materialized_ratio * 100),
        )

        row["experiment"] = "materialized_capacity"
        rows.append(row)

        for r in records:
            r["experiment"] = "materialized_capacity"
        all_records.extend(records)

        print(json.dumps(row, indent=2, ensure_ascii=False))

    df_summary = pd.DataFrame(rows)
    df_records = pd.DataFrame(all_records)

    df_summary.to_csv(f"{RESULT_DIR}/exp3_materialized_capacity_summary.csv", index=False)
    df_records.to_csv(f"{RESULT_DIR}/exp3_materialized_capacity_records.csv", index=False)

    plot_capacity_tradeoff(df_summary)
    plot_capacity_hit_ratio(df_summary)

    return df_summary


def exp4_storage_overhead() -> pd.DataFrame:
    print("\n[EXP4] Logical storage overhead")

    block_counts = [10_000, 50_000, 100_000, 200_000]
    policies = ["Full", "Lightweight", "SAMBA"]

    rows = []

    for n in block_counts:
        for policy in policies:
            if policy == "Full":
                mat_count = n
            elif policy == "Lightweight":
                mat_count = 0
            else:
                mat_count = int(n * DEFAULT_MATERIALIZED_RATIO)

            storage_mb = logical_storage_mb(policy, n, mat_count)
            full_mb = logical_storage_mb("Full", n, n)

            rows.append({
                "experiment": "storage_overhead",
                "policy": policy,
                "num_blocks": n,
                "materialized_blocks": mat_count,
                "materialized_ratio": mat_count / n,
                "storage_mb": storage_mb,
                "storage_reduction_vs_full": 1.0 - storage_mb / full_mb,
            })

    df = pd.DataFrame(rows)
    df.to_csv(f"{RESULT_DIR}/exp4_storage_overhead.csv", index=False)

    plot_storage_overhead(df)
    print(df)

    return df


# ============================================================
# Plots
# ============================================================

def plot_lookup_comparisons(df: pd.DataFrame) -> None:
    plot_df = pd.DataFrame({
        "Number of blocks": df["num_blocks"],
        "Basic sequential search": df["sequential_avg_comparisons"],
        "SAMBA materialized path": df["path_avg_comparisons"],
        "SAMBA materialized index": df["index_avg_comparisons"],
    })

    ax = plot_df.plot(
        x="Number of blocks",
        y=["Basic sequential search", "SAMBA materialized path", "SAMBA materialized index"],
        kind="line",
        marker="o",
        figsize=(8, 5),
    )
    ax.set_xlabel("Number of blocks in shard ledger")
    ax.set_ylabel("Average compared blocks")
    ax.set_title("Lookup comparison overhead")
    plt.tight_layout()
    plt.savefig(f"{PLOT_DIR}/fig1_lookup_comparisons.png", dpi=300)
    plt.close()


def plot_lookup_elapsed_time(df: pd.DataFrame) -> None:
    plot_df = pd.DataFrame({
        "Number of blocks": df["num_blocks"],
        "Basic sequential search": df["sequential_avg_ms"],
        "SAMBA materialized path": df["path_avg_ms"],
        "SAMBA materialized index": df["index_avg_ms"],
    })

    ax = plot_df.plot(
        x="Number of blocks",
        y=["Basic sequential search", "SAMBA materialized path", "SAMBA materialized index"],
        kind="line",
        marker="o",
        figsize=(8, 5),
    )
    ax.set_xlabel("Number of blocks in shard ledger")
    ax.set_ylabel("Average lookup elapsed time (ms)")
    ax.set_title("Lookup elapsed time")
    plt.tight_layout()
    plt.savefig(f"{PLOT_DIR}/fig1_lookup_elapsed_time.png", dpi=300)
    plt.close()


def plot_lookup_reduction(df: pd.DataFrame) -> None:
    plot_df = pd.DataFrame({
        "Number of blocks": df["num_blocks"],
        "Materialized path": df["path_comparison_reduction"] * 100.0,
        "Materialized index": df["index_comparison_reduction"] * 100.0,
    })

    ax = plot_df.plot(
        x="Number of blocks",
        y=["Materialized path", "Materialized index"],
        kind="line",
        marker="o",
        figsize=(8, 5),
    )
    ax.set_xlabel("Number of blocks in shard ledger")
    ax.set_ylabel("Comparison reduction vs sequential search (%)")
    ax.set_title("Lookup comparison reduction")
    plt.tight_layout()
    plt.savefig(f"{PLOT_DIR}/fig1_lookup_reduction.png", dpi=300)
    plt.close()


def plot_reuse_latency(df: pd.DataFrame) -> None:
    pivot = df.pivot(index="reuse_prob", columns="policy", values="avg_latency_ms")
    ax = pivot.plot(kind="bar", figsize=(8, 5))
    ax.set_xlabel("Query reuse probability")
    ax.set_ylabel("Average query latency (ms)")
    ax.set_title("Query latency under different reuse probabilities")
    plt.xticks(rotation=0)
    plt.tight_layout()
    plt.savefig(f"{PLOT_DIR}/fig2_reuse_latency.png", dpi=300)
    plt.close()


def plot_reuse_hit_ratio(df: pd.DataFrame) -> None:
    samba_df = df[df["policy"] == "SAMBA"].copy()
    ax = samba_df.plot(
        x="reuse_prob",
        y=["actual_reuse_ratio", "materialized_hit_ratio", "ipfs_fetch_ratio"],
        kind="bar",
        figsize=(8, 5),
    )
    ax.set_xlabel("Query reuse probability")
    ax.set_ylabel("Ratio")
    ax.set_title("SAMBA hit and IPFS fetch ratios")
    plt.xticks(rotation=0)
    plt.tight_layout()
    plt.savefig(f"{PLOT_DIR}/fig2_reuse_hit_ratio.png", dpi=300)
    plt.close()


def plot_reuse_wasted(df: pd.DataFrame) -> None:
    samba_df = df[df["policy"] == "SAMBA"].copy()
    ax = samba_df.plot(
        x="reuse_prob",
        y="wasted_materialization_ratio",
        kind="bar",
        legend=False,
        figsize=(7, 4),
    )
    ax.set_xlabel("Query reuse probability")
    ax.set_ylabel("Wasted materialization ratio")
    ax.set_title("Wasted materialization under low query reuse")
    plt.xticks(rotation=0)
    plt.tight_layout()
    plt.savefig(f"{PLOT_DIR}/fig2_reuse_wasted.png", dpi=300)
    plt.close()


def plot_capacity_tradeoff(df: pd.DataFrame) -> None:
    ax = df.plot(
        x="storage_mb",
        y="avg_latency_ms",
        kind="line",
        marker="o",
        figsize=(7, 5),
        legend=False,
    )
    ax.set_xlabel("Logical storage overhead (MB)")
    ax.set_ylabel("Average query latency (ms)")
    ax.set_title("Storage-latency trade-off by materialized capacity")
    plt.tight_layout()
    plt.savefig(f"{PLOT_DIR}/fig3_capacity_tradeoff.png", dpi=300)
    plt.close()


def plot_capacity_hit_ratio(df: pd.DataFrame) -> None:
    ax = df.plot(
        x="materialized_ratio",
        y=["materialized_hit_ratio", "ipfs_fetch_ratio", "wasted_materialization_ratio"],
        kind="bar",
        figsize=(8, 5),
    )
    ax.set_xlabel("Materialized capacity ratio")
    ax.set_ylabel("Ratio")
    ax.set_title("Effect of materialized capacity")
    plt.xticks(rotation=0)
    plt.tight_layout()
    plt.savefig(f"{PLOT_DIR}/fig3_capacity_hit_ratio.png", dpi=300)
    plt.close()


def plot_storage_overhead(df: pd.DataFrame) -> None:
    pivot = df.pivot(index="num_blocks", columns="policy", values="storage_mb")
    ax = pivot.plot(kind="line", marker="o", figsize=(8, 5))
    ax.set_xlabel("Number of blocks")
    ax.set_ylabel("Logical storage overhead (MB)")
    ax.set_title("Storage overhead with increasing number of blocks")
    plt.tight_layout()
    plt.savefig(f"{PLOT_DIR}/fig4_storage_overhead.png", dpi=300)
    plt.close()


# ============================================================
# Main
# ============================================================

def main() -> None:
    ensure_dirs()

    print("===================================")
    print("[SAMBA Controlled Experiment]")
    print("RUN_ID:", RUN_ID)
    print("SHARD_ID:", SHARD_ID)
    print("REUSE_PROBS:", REUSE_PROBS)
    print("MATERIALIZED_RATIOS:", MATERIALIZED_RATIOS)
    print("BLOCK_COUNTS:", BLOCK_COUNTS)
    print("DEFAULT_NUM_BLOCKS:", DEFAULT_NUM_BLOCKS)
    print("DEFAULT_REUSE_PROB:", DEFAULT_REUSE_PROB)
    print("DEFAULT_MATERIALIZED_RATIO:", DEFAULT_MATERIALIZED_RATIO)
    print("===================================")

    df1 = exp1_lookup_efficiency()
    df2 = exp2_reuse_sensitivity()
    df3 = exp3_materialized_capacity()
    df4 = exp4_storage_overhead()

    manifest = {
        "run_id": RUN_ID,
        "shard_id": SHARD_ID,
        "description": "SAMBA experiments using query reuse probability, materialized capacity ratio, and shard ledger size.",
        "config": {
            "reuse_probs": REUSE_PROBS,
            "materialized_ratios": MATERIALIZED_RATIOS,
            "block_counts": BLOCK_COUNTS,
            "default_num_blocks": DEFAULT_NUM_BLOCKS,
            "default_reuse_prob": DEFAULT_REUSE_PROB,
            "default_materialized_ratio": DEFAULT_MATERIALIZED_RATIO,
            "warmup_queries": WARMUP_QUERIES,
            "measured_queries": MEASURED_QUERIES,
            "search_query_count": SEARCH_QUERY_COUNT,
            "external_fetch_delay_ms": EXTERNAL_FETCH_DELAY_MS,
            "local_rsu_delay_ms": LOCAL_RSU_DELAY_MS,
            "content_size": CONTENT_SIZE,
            "metadata_size": METADATA_SIZE,
        },
        "outputs": {
            "exp1_lookup_efficiency": [
                "results/exp1_lookup_efficiency_records.csv",
                "results/exp1_lookup_efficiency_summary.csv",
                "plots/fig1_lookup_comparisons.png",
                "plots/fig1_lookup_elapsed_time.png",
                "plots/fig1_lookup_reduction.png",
            ],
            "exp2_reuse_sensitivity": [
                "results/exp2_reuse_sensitivity_records.csv",
                "results/exp2_reuse_sensitivity_summary.csv",
                "plots/fig2_reuse_latency.png",
                "plots/fig2_reuse_hit_ratio.png",
                "plots/fig2_reuse_wasted.png",
            ],
            "exp3_materialized_capacity": [
                "results/exp3_materialized_capacity_records.csv",
                "results/exp3_materialized_capacity_summary.csv",
                "plots/fig3_capacity_tradeoff.png",
                "plots/fig3_capacity_hit_ratio.png",
            ],
            "exp4_storage_overhead": [
                "results/exp4_storage_overhead.csv",
                "plots/fig4_storage_overhead.png",
            ],
        },
    }

    with open(f"{RESULT_DIR}/final_experiment_manifest.json", "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, ensure_ascii=False)

    print("\n[DONE] SAMBA experiments completed")
    print(json.dumps(manifest, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()