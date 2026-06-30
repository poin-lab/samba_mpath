import hashlib
import json
import os
import time
from typing import Any, Dict, List, Tuple

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from tqdm import tqdm

from fabric_client import FabricClient


# ============================================================
# Config
# ============================================================

SHARD_ID = "shard1"

RESULT_DIR = "results"
PLOT_DIR = "plots"

# 처음에는 작게. 결과 나오면 [100, 300, 500] 정도로 키워도 됨.
BLOCK_COUNTS = [30, 60, 100]
QUERY_COUNT = 30

MATERIALIZED_RATIO = 0.20
ZIPF_ALPHA = 1.0
SEED = 42


# ============================================================
# Utility
# ============================================================

def ensure_dirs() -> None:
    os.makedirs(RESULT_DIR, exist_ok=True)
    os.makedirs(PLOT_DIR, exist_ok=True)


def sha256_text(x: str) -> str:
    return hashlib.sha256(x.encode("utf-8")).hexdigest()


def make_blocks(num_blocks: int, seed: int) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    blocks:
      score 내림차순 기준 hotness를 가진 logical block list

    ledger_order:
      실제 shard ledger에 저장된 순서를 모사하기 위해 shuffle된 block list
    """
    rng = np.random.default_rng(seed)

    blocks = []
    for i in range(num_blocks):
        block_id = f"b{i:08d}"
        query_hash = sha256_text(f"traffic-state-{i}")

        # 높은 score일수록 hot block.
        # Fi(t)를 정수 fixed-point 값처럼 사용.
        score = int((num_blocks - i) * 100)

        blocks.append({
            "block_id": block_id,
            "query_hash": query_hash,
            "score": score,
        })

    ledger_order = blocks.copy()
    rng.shuffle(ledger_order)

    return blocks, ledger_order


def select_materialized_blocks(
    blocks: List[Dict[str, Any]],
    ratio: float,
) -> List[Dict[str, Any]]:
    """
    Fi(t) 내림차순 상위 ratio만 materialized state로 선택.
    이 순서 자체가 materialized access path임.
    """
    k = max(1, int(len(blocks) * ratio))

    sorted_blocks = sorted(
        blocks,
        key=lambda x: x["score"],
        reverse=True,
    )

    return sorted_blocks[:k]


def make_zipf_queries(
    materialized_blocks: List[Dict[str, Any]],
    query_count: int,
    alpha: float,
    seed: int,
) -> List[Dict[str, Any]]:
    """
    materialized path 앞쪽 block일수록 더 자주 요청되도록 Zipf workload 생성.
    """
    rng = np.random.default_rng(seed)

    n = len(materialized_blocks)
    ranks = np.arange(1, n + 1)
    probs = 1.0 / np.power(ranks, alpha)
    probs = probs / probs.sum()

    idx = rng.choice(n, size=query_count, replace=True, p=probs)
    return [materialized_blocks[i] for i in idx]


# ============================================================
# Fabric registration
# ============================================================

def register_dataset(
    fc: FabricClient,
    exp_id: str,
    ledger_order: List[Dict[str, Any]],
    materialized_path: List[Dict[str, Any]],
) -> None:
    """
    Fabric chaincode에 logical shard ledger와 materialized access path 등록.

    PutSearchBlock:
      전체 shard ledger 순차 검색 대상

    PutMaterializedPath:
      Fi(t) 내림차순 hot block path
    """
    materialized_hashes = {b["query_hash"] for b in materialized_path}

    print(f"[REGISTER] exp_id = {exp_id}")
    print(f"[REGISTER] ledger blocks = {len(ledger_order)}")

    for seq, b in enumerate(tqdm(ledger_order, desc="PutSearchBlock"), start=1):
        state = "materialized" if b["query_hash"] in materialized_hashes else "lightweight"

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

    print(f"[REGISTER] materialized path blocks = {len(materialized_path)}")

    for pos, b in enumerate(tqdm(materialized_path, desc="PutMaterializedPath"), start=1):
        fc.put_materialized_path(
            shard_id=SHARD_ID,
            exp_id=exp_id,
            position=pos,
            block_id=b["block_id"],
            query_hash=b["query_hash"],
            score=b["score"],
            wait_for_event=True,
        )


# ============================================================
# Query execution
# ============================================================

def run_queries(
    fc: FabricClient,
    exp_id: str,
    queries: List[Dict[str, Any]],
    num_blocks: int,
    materialized_count: int,
) -> List[Dict[str, Any]]:
    records = []

    for qid, q in enumerate(tqdm(queries, desc="Search queries"), start=1):
        query_hash = q["query_hash"]

        seq_res, seq_ms = fc.search_sequential(
            shard_id=SHARD_ID,
            exp_id=exp_id,
            query_hash=query_hash,
        )

        path_res, path_ms = fc.search_materialized_path(
            shard_id=SHARD_ID,
            exp_id=exp_id,
            query_hash=query_hash,
        )

        idx_res, idx_ms = fc.search_materialized_index(
            shard_id=SHARD_ID,
            exp_id=exp_id,
            query_hash=query_hash,
        )

        records.append({
            "exp_id": exp_id,
            "query_id": qid,
            "num_blocks": num_blocks,
            "materialized_blocks": materialized_count,
            "materialized_ratio": MATERIALIZED_RATIO,
            "query_hash": query_hash,
            "target_block_id": q["block_id"],
            "target_score": q["score"],

            "sequential_found": seq_res["found"],
            "sequential_ms": seq_ms,
            "sequential_comparisons": seq_res["comparisons"],
            "sequential_position": seq_res["position"],

            "path_found": path_res["found"],
            "path_ms": path_ms,
            "path_comparisons": path_res["comparisons"],
            "path_position": path_res["position"],

            "index_found": idx_res["found"],
            "index_ms": idx_ms,
            "index_comparisons": idx_res["comparisons"],
            "index_position": idx_res["position"],
        })

    return records


# ============================================================
# Summary
# ============================================================

def summarize(df: pd.DataFrame) -> pd.DataFrame:
    rows = []

    for n, g in df.groupby("num_blocks"):
        row = {
            "num_blocks": int(n),
            "materialized_blocks": int(g["materialized_blocks"].iloc[0]),
            "materialized_ratio": float(g["materialized_ratio"].iloc[0]),
            "queries": int(len(g)),

            "sequential_avg_ms": float(g["sequential_ms"].mean()),
            "sequential_p50_ms": float(g["sequential_ms"].quantile(0.50)),
            "sequential_p95_ms": float(g["sequential_ms"].quantile(0.95)),
            "sequential_avg_comparisons": float(g["sequential_comparisons"].mean()),

            "path_avg_ms": float(g["path_ms"].mean()),
            "path_p50_ms": float(g["path_ms"].quantile(0.50)),
            "path_p95_ms": float(g["path_ms"].quantile(0.95)),
            "path_avg_comparisons": float(g["path_comparisons"].mean()),

            "index_avg_ms": float(g["index_ms"].mean()),
            "index_p50_ms": float(g["index_ms"].quantile(0.50)),
            "index_p95_ms": float(g["index_ms"].quantile(0.95)),
            "index_avg_comparisons": float(g["index_comparisons"].mean()),
        }

        row["path_comparison_reduction"] = (
            1.0 - row["path_avg_comparisons"] / row["sequential_avg_comparisons"]
        )

        row["index_comparison_reduction"] = (
            1.0 - row["index_avg_comparisons"] / row["sequential_avg_comparisons"]
        )

        row["path_latency_reduction"] = (
            1.0 - row["path_avg_ms"] / row["sequential_avg_ms"]
        )

        row["index_latency_reduction"] = (
            1.0 - row["index_avg_ms"] / row["sequential_avg_ms"]
        )

        rows.append(row)

    return pd.DataFrame(rows)


# ============================================================
# Plots
# ============================================================

def plot_elapsed_time(summary_df: pd.DataFrame) -> None:
    plot_df = pd.DataFrame({
        "Number of blocks": summary_df["num_blocks"],
        "Basic sequential search": summary_df["sequential_avg_ms"],
        "SAMBA materialized path": summary_df["path_avg_ms"],
        "SAMBA materialized index": summary_df["index_avg_ms"],
    })

    ax = plot_df.plot(
        x="Number of blocks",
        y=[
            "Basic sequential search",
            "SAMBA materialized path",
            "SAMBA materialized index",
        ],
        kind="line",
        marker="o",
        figsize=(8, 5),
    )

    ax.set_xlabel("Number of blocks in shard ledger")
    ax.set_ylabel("Average search elapsed time (ms)")
    ax.set_title("Search efficiency of SAMBA materialized access path")
    plt.tight_layout()
    plt.savefig(f"{PLOT_DIR}/fig_search_elapsed_time.png", dpi=300)
    plt.close()


def plot_comparisons(summary_df: pd.DataFrame) -> None:
    plot_df = pd.DataFrame({
        "Number of blocks": summary_df["num_blocks"],
        "Basic sequential search": summary_df["sequential_avg_comparisons"],
        "SAMBA materialized path": summary_df["path_avg_comparisons"],
        "SAMBA materialized index": summary_df["index_avg_comparisons"],
    })

    ax = plot_df.plot(
        x="Number of blocks",
        y=[
            "Basic sequential search",
            "SAMBA materialized path",
            "SAMBA materialized index",
        ],
        kind="line",
        marker="o",
        figsize=(8, 5),
    )

    ax.set_xlabel("Number of blocks in shard ledger")
    ax.set_ylabel("Average number of compared blocks")
    ax.set_title("Comparison overhead of SAMBA materialized access path")
    plt.tight_layout()
    plt.savefig(f"{PLOT_DIR}/fig_search_comparisons.png", dpi=300)
    plt.close()


def plot_reduction(summary_df: pd.DataFrame) -> None:
    plot_df = pd.DataFrame({
        "Number of blocks": summary_df["num_blocks"],
        "Materialized path": summary_df["path_comparison_reduction"] * 100.0,
        "Materialized index": summary_df["index_comparison_reduction"] * 100.0,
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
    ax.set_title("Search comparison reduction of SAMBA")
    plt.tight_layout()
    plt.savefig(f"{PLOT_DIR}/fig_search_reduction.png", dpi=300)
    plt.close()


# ============================================================
# Main
# ============================================================

def main() -> None:
    ensure_dirs()

    fc = FabricClient()
    run_id = int(time.time())

    all_records = []

    print("===================================")
    print("[SAMBA Search Efficiency Experiment]")
    print("SHARD_ID:", SHARD_ID)
    print("BLOCK_COUNTS:", BLOCK_COUNTS)
    print("QUERY_COUNT:", QUERY_COUNT)
    print("MATERIALIZED_RATIO:", MATERIALIZED_RATIO)
    print("ZIPF_ALPHA:", ZIPF_ALPHA)
    print("RUN_ID:", run_id)
    print("===================================")

    for num_blocks in BLOCK_COUNTS:
        exp_id = f"search_eff_{run_id}_{num_blocks}"

        print("\n===================================")
        print(f"[EXPERIMENT] exp_id={exp_id}")
        print(f"num_blocks={num_blocks}")
        print("===================================")

        blocks, ledger_order = make_blocks(
            num_blocks=num_blocks,
            seed=SEED + num_blocks,
        )

        materialized_path = select_materialized_blocks(
            blocks=blocks,
            ratio=MATERIALIZED_RATIO,
        )

        queries = make_zipf_queries(
            materialized_blocks=materialized_path,
            query_count=QUERY_COUNT,
            alpha=ZIPF_ALPHA,
            seed=SEED,
        )

        register_dataset(
            fc=fc,
            exp_id=exp_id,
            ledger_order=ledger_order,
            materialized_path=materialized_path,
        )

        stats, stats_ms = fc.get_search_stats(SHARD_ID, exp_id)
        print("[SEARCH STATS]")
        print(json.dumps(stats, indent=2, ensure_ascii=False))
        print("stats_query_ms:", stats_ms)

        records = run_queries(
            fc=fc,
            exp_id=exp_id,
            queries=queries,
            num_blocks=num_blocks,
            materialized_count=len(materialized_path),
        )

        all_records.extend(records)

    df = pd.DataFrame(all_records)
    summary_df = summarize(df)

    records_path = f"{RESULT_DIR}/search_efficiency_records.csv"
    summary_path = f"{RESULT_DIR}/search_efficiency_summary.csv"

    df.to_csv(records_path, index=False)
    summary_df.to_csv(summary_path, index=False)

    plot_elapsed_time(summary_df)
    plot_comparisons(summary_df)
    plot_reduction(summary_df)

    summary_json = {
        "run_id": run_id,
        "shard_id": SHARD_ID,
        "block_counts": BLOCK_COUNTS,
        "query_count": QUERY_COUNT,
        "materialized_ratio": MATERIALIZED_RATIO,
        "zipf_alpha": ZIPF_ALPHA,
        "result_files": [
            records_path,
            summary_path,
        ],
        "plot_files": [
            f"{PLOT_DIR}/fig_search_elapsed_time.png",
            f"{PLOT_DIR}/fig_search_comparisons.png",
            f"{PLOT_DIR}/fig_search_reduction.png",
        ],
    }

    with open(f"{RESULT_DIR}/search_efficiency_config.json", "w", encoding="utf-8") as f:
        json.dump(summary_json, f, indent=2, ensure_ascii=False)

    print("\n[DONE]")
    print(summary_df)
    print(json.dumps(summary_json, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()