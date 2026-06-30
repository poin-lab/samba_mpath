#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import math
import random
from collections import Counter, defaultdict
from pathlib import Path


def parse_csv(raw: str, cast):
    return [cast(x.strip()) for x in raw.split(",") if x.strip()]


def zipf_pick(items: list[str], alpha: float, rng: random.Random) -> str:
    if alpha <= 0:
        return rng.choice(items)
    weights = [1.0 / ((i + 1) ** alpha) for i in range(len(items))]
    total = sum(weights)
    x = rng.random() * total
    acc = 0.0
    for item, w in zip(items, weights):
        acc += w
        if acc >= x:
            return item
    return items[-1]


def make_workload(
    n_blocks: int,
    n_queries: int,
    n_rsus: int,
    alpha: float,
    seed: int,
    hotspot_size: int,
    hotspot_shift_every: int,
) -> list[tuple[str, str]]:
    rng = random.Random(seed)
    blocks = [f"b{i:06d}" for i in range(1, n_blocks + 1)]
    rsus = [f"RSU{i}" for i in range(1, n_rsus + 1)]
    n_segments = max(1, math.ceil(n_queries / hotspot_shift_every))
    step = max(1, n_blocks // n_segments)
    out = []
    for qid in range(n_queries):
        seg = qid // hotspot_shift_every
        start = (seg * step) % n_blocks
        end = start + hotspot_size
        if end <= n_blocks:
            pool = blocks[start:end]
        else:
            pool = blocks[start:] + blocks[: end % n_blocks]
        out.append((rng.choice(rsus), zipf_pick(pool, alpha, rng)))
    return out


def regional_ranges(n_blocks: int, n_rsus: int, region_size: int) -> dict[str, list[str]]:
    blocks = [f"b{i:06d}" for i in range(1, n_blocks + 1)]
    region_size = max(1, min(region_size, n_blocks))
    if n_rsus <= 1:
        return {"RSU1": blocks}
    step = max(1, (n_blocks - region_size) // max(1, n_rsus - 1))
    out: dict[str, list[str]] = {}
    for i in range(n_rsus):
        start = min(i * step, n_blocks - region_size)
        out[f"RSU{i+1}"] = blocks[start:start + region_size]
    return out


def shifted_pool(pool: list[str], segment: int, hotspot_size: int) -> list[str]:
    if not pool:
        return []
    hotspot_size = max(1, min(hotspot_size, len(pool)))
    step = max(1, len(pool) // 10)
    start = (segment * step) % len(pool)
    end = start + hotspot_size
    if end <= len(pool):
        return pool[start:end]
    return pool[start:] + pool[: end % len(pool)]


def make_regional_workload(
    n_blocks: int,
    n_queries: int,
    n_rsus: int,
    alpha: float,
    seed: int,
    hotspot_size: int,
    hotspot_shift_every: int,
    regional_prob: float,
    region_size: int,
) -> list[tuple[str, str]]:
    """Generate RSU-specific demand where each RSU mostly requests its own region."""
    if not 0 <= regional_prob <= 1:
        raise ValueError("regional_prob must be in [0,1]")
    rng = random.Random(seed)
    blocks = [f"b{i:06d}" for i in range(1, n_blocks + 1)]
    rsus = [f"RSU{i}" for i in range(1, n_rsus + 1)]
    regions = regional_ranges(n_blocks, n_rsus, region_size)
    n_segments = max(1, math.ceil(n_queries / hotspot_shift_every))
    global_step = max(1, n_blocks // n_segments)
    out = []
    for qid in range(n_queries):
        seg = qid // hotspot_shift_every
        rsu = rng.choice(rsus)
        if rng.random() < regional_prob:
            pool = shifted_pool(regions[rsu], seg, hotspot_size)
        else:
            start = (seg * global_step) % n_blocks
            end = start + hotspot_size
            if end <= n_blocks:
                pool = blocks[start:end]
            else:
                pool = blocks[start:] + blocks[: end % n_blocks]
        out.append((rsu, zipf_pick(pool, alpha, rng)))
    return out


def build_cache_from_f(
    rsus: list[str],
    blocks: list[str],
    f_counts: dict[str, Counter[str]],
    k_cache: int,
) -> dict[str, set[str]]:
    cache = {r: set() for r in rsus}
    used: set[str] = set()
    ranks = {
        r: [b for b, _ in sorted(f_counts[r].items(), key=lambda kv: (-kv[1], kv[0]))]
        for r in rsus
    }
    pos = {r: 0 for r in rsus}
    while any(len(cache[r]) < k_cache for r in rsus):
        progressed = False
        for r in rsus:
            if len(cache[r]) >= k_cache:
                continue
            while pos[r] < len(ranks[r]) and ranks[r][pos[r]] in used:
                pos[r] += 1
            if pos[r] < len(ranks[r]):
                b = ranks[r][pos[r]]
                cache[r].add(b)
                used.add(b)
                pos[r] += 1
                progressed = True
        if not progressed:
            break
    fill = 0
    for r in rsus:
        while len(cache[r]) < k_cache and fill < len(blocks):
            b = blocks[fill]
            fill += 1
            if b in used:
                continue
            cache[r].add(b)
            used.add(b)
    return cache


def build_mpath(
    rsus: list[str],
    cache: dict[str, set[str]],
    g_counts: Counter[str],
    l_path: int,
) -> dict[str, list[str]]:
    holders: dict[str, list[str]] = defaultdict(list)
    for r in rsus:
        for b in cache[r]:
            holders[b].append(r)
    candidates = [b for b in holders if g_counts[b] > 0]
    candidates.sort(key=lambda b: (-g_counts[b], b))
    return {b: holders[b] for b in candidates[:l_path]}


def decay_counter(c: Counter[str], lam: float) -> None:
    if lam < 0 or lam > 1:
        raise ValueError("lambda must be in [0,1]")
    if lam == 1:
        return
    for k in list(c.keys()):
        c[k] *= lam
        if c[k] <= 1e-9:
            del c[k]


def simulate_one(
    n_blocks: int,
    n_queries: int,
    n_rsus: int,
    alpha: float,
    k_cache: int,
    l_path: int,
    epoch_size: int,
    hotspot_size: int,
    hotspot_shift_every: int,
    lambda_decay: float,
    demand_model: str,
    regional_prob: float,
    region_size: int,
    seed: int,
) -> dict[str, float | int | str]:
    rsus = [f"RSU{i}" for i in range(1, n_rsus + 1)]
    blocks = [f"b{i:06d}" for i in range(1, n_blocks + 1)]
    if demand_model == "global":
        workload = make_workload(n_blocks, n_queries, n_rsus, alpha, seed, hotspot_size, hotspot_shift_every)
    elif demand_model == "regional":
        workload = make_regional_workload(
            n_blocks=n_blocks,
            n_queries=n_queries,
            n_rsus=n_rsus,
            alpha=alpha,
            seed=seed,
            hotspot_size=hotspot_size,
            hotspot_shift_every=hotspot_shift_every,
            regional_prob=regional_prob,
            region_size=region_size,
        )
    else:
        raise ValueError("demand_model must be global or regional")
    f_counts = {r: Counter() for r in rsus}
    g_counts: Counter[str] = Counter()
    cache = {r: set() for r in rsus}
    mpath: dict[str, list[str]] = {}
    local = peer = external = 0

    for start in range(0, n_queries, epoch_size):
        chunk = workload[start:start + epoch_size]
        for r, b in chunk:
            if b in cache[r]:
                local += 1
            elif any(h != r for h in mpath.get(b, [])):
                peer += 1
            else:
                external += 1
        for r in rsus:
            decay_counter(f_counts[r], lambda_decay)
        decay_counter(g_counts, lambda_decay)
        for r, b in chunk:
            f_counts[r][b] += 1
            g_counts[b] += 1
        cache = build_cache_from_f(rsus, blocks, f_counts, k_cache)
        mpath = build_mpath(rsus, cache, g_counts, l_path)

    served = local + peer
    return {
        "n_rsus": n_rsus,
        "demand_model": demand_model,
        "regional_prob": regional_prob if demand_model == "regional" else "",
        "region_size": region_size if demand_model == "regional" else "",
        "alpha": alpha,
        "lambda_decay": lambda_decay,
        "k_cache": k_cache,
        "l_path": l_path,
        "queries": n_queries,
        "local_hit_ratio": local / n_queries,
        "peer_hit_ratio": peer / n_queries,
        "served_hit_ratio": served / n_queries,
        "external_fetch_ratio": external / n_queries,
        "mpath_entries_final": len(mpath),
        "holder_refs_final": sum(len(v) for v in mpath.values()),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Pure simulation for RSU count and L-budget sensitivity")
    ap.add_argument("--output", default="./results_l_sim/l_budget_sim_summary.csv")
    ap.add_argument("--n-blocks", type=int, default=2000)
    ap.add_argument("--n-queries", type=int, default=10000)
    ap.add_argument("--rsus", default="3,5,10")
    ap.add_argument("--demand-models", default="global,regional")
    ap.add_argument("--regional-prob", type=float, default=0.8)
    ap.add_argument("--region-size", type=int, default=800)
    ap.add_argument("--alphas", default="1.5,0.5")
    ap.add_argument("--lambdas", default="0.8,0.5")
    ap.add_argument("--k-caches", default="10,20,100,160,200,300")
    ap.add_argument("--l-paths", default="5,10,20,50,100,200,400,600")
    ap.add_argument("--l-ratios", default="",
                    help="Optional comma-separated L/K ratios. If set, L values are generated per K.")
    ap.add_argument("--epoch-size", type=int, default=100)
    ap.add_argument("--hotspot-size", type=int, default=400)
    ap.add_argument("--hotspot-shift-every", type=int, default=1000)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--progress-every", type=int, default=20)
    args = ap.parse_args()

    l_paths_static = parse_csv(args.l_paths, int)
    l_ratios = parse_csv(args.l_ratios, float) if args.l_ratios else []
    scenarios = []
    for n_rsus in parse_csv(args.rsus, int):
        for demand_model in parse_csv(args.demand_models, str):
            for alpha in parse_csv(args.alphas, float):
                for lam in parse_csv(args.lambdas, float):
                    for k in parse_csv(args.k_caches, int):
                        if l_ratios:
                            l_values = sorted({max(1, int(round(k * ratio))) for ratio in l_ratios})
                        else:
                            l_values = l_paths_static
                        for l_path in l_values:
                            scenarios.append((n_rsus, demand_model, alpha, lam, k, l_path))

    rows = []
    total = len(scenarios)
    for idx, (n_rsus, demand_model, alpha, lam, k, l_path) in enumerate(scenarios, start=1):
        if idx == 1 or idx == total or (args.progress_every > 0 and idx % args.progress_every == 0):
            print(
                f"[SIM] {idx}/{total} "
                f"RSU={n_rsus} model={demand_model} alpha={alpha} lambda={lam} K={k} L={l_path}",
                flush=True,
            )
        rows.append(simulate_one(
            n_blocks=args.n_blocks,
            n_queries=args.n_queries,
            n_rsus=n_rsus,
            alpha=alpha,
            k_cache=k,
            l_path=l_path,
            epoch_size=args.epoch_size,
            hotspot_size=args.hotspot_size,
            hotspot_shift_every=args.hotspot_shift_every,
            lambda_decay=lam,
            demand_model=demand_model,
            regional_prob=args.regional_prob,
            region_size=args.region_size,
            seed=args.seed,
        ))

    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as fp:
        fields = list(rows[0].keys())
        w = csv.DictWriter(fp, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    print(f"[OK] wrote {out}")
    for r in rows:
        if int(r["l_path"]) in (20, 100, 600):
            print(
                f"RSU={r['n_rsus']} alpha={r['alpha']} lambda={r['lambda_decay']} "
                f"model={r['demand_model']} "
                f"K={r['k_cache']} L={r['l_path']} "
                f"local={r['local_hit_ratio']:.3f} peer={r['peer_hit_ratio']:.3f} "
                f"served={r['served_hit_ratio']:.3f} external={r['external_fetch_ratio']:.3f}"
            )


if __name__ == "__main__":
    main()
