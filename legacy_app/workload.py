import numpy as np
from typing import List


def generate_uniform_workload(
    block_ids: List[str],
    query_count: int,
    seed: int = 42,
) -> List[str]:
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(block_ids), size=query_count)
    return [block_ids[i] for i in idx]


def generate_zipf_workload(
    block_ids: List[str],
    query_count: int,
    alpha: float = 1.0,
    seed: int = 42,
) -> List[str]:
    """
    block_ids 앞쪽일수록 hot block이 되도록 Zipf query 생성.
    alpha가 클수록 hot block 집중도가 커짐.
    """
    rng = np.random.default_rng(seed)

    n = len(block_ids)
    ranks = np.arange(1, n + 1)
    probs = 1.0 / np.power(ranks, alpha)
    probs = probs / probs.sum()

    idx = rng.choice(n, size=query_count, replace=True, p=probs)
    return [block_ids[i] for i in idx]


def generate_recent_hot_workload(
    block_ids: List[str],
    query_count: int,
    hot_ratio: float = 0.1,
    hot_prob: float = 0.8,
    seed: int = 42,
) -> List[str]:
    """
    최신 block이 hot한 workload.
    Recency baseline 비교용.
    """
    rng = np.random.default_rng(seed)

    n = len(block_ids)
    hot_n = max(1, int(n * hot_ratio))
    recent_blocks = block_ids[-hot_n:]
    cold_blocks = block_ids[:-hot_n] if n > hot_n else block_ids

    queries = []
    for _ in range(query_count):
        if rng.random() < hot_prob:
            queries.append(rng.choice(recent_blocks).item())
        else:
            queries.append(rng.choice(cold_blocks).item())
    return queries


def generate_old_hot_workload(
    block_ids: List[str],
    query_count: int,
    hot_ratio: float = 0.1,
    hot_prob: float = 0.8,
    seed: int = 42,
) -> List[str]:
    """
    과거 block이 hot한 workload.
    SAMBA가 Recency보다 유리한 상황.
    """
    rng = np.random.default_rng(seed)

    n = len(block_ids)
    hot_n = max(1, int(n * hot_ratio))
    old_hot_blocks = block_ids[:hot_n]
    other_blocks = block_ids[hot_n:] if n > hot_n else block_ids

    queries = []
    for _ in range(query_count):
        if rng.random() < hot_prob:
            queries.append(rng.choice(old_hot_blocks).item())
        else:
            queries.append(rng.choice(other_blocks).item())
    return queries