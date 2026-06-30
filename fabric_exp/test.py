#!/usr/bin/env python3
"""
Run the SAMBA-MPath real data-plane experiment.

Pipeline:
  - Load chaincode-ready manifest with IPFS CIDs and payload_file paths.
  - Start 3 local RSU HTTP servers.
  - For each desired local hit ratio H:
      * Build disjoint RSU local caches.
      * Build a query plan with exact local/peer/external targets.
      * Submit AccessSummaryTx to Fabric and obtain MPathSnapshot.
      * Replay Full / Light / SAMBA-Local / SAMBA-MPath queries.
      * Measure client-observed e2e latency using real local file read,
        real RSU peer HTTP fetch, and real IPFS gateway GET.
      * Write query_summary.csv, query_log.csv, peer_breakdown.csv,
        fabric_overhead.csv.

Important:
  - Fabric chaincode is used only as the control-plane for SAMBA-MPath.
  - Full / Light / SAMBA-Local are Python data-plane baselines.
  - No artificial peer/external delay is used.
"""

from __future__ import annotations

import argparse
import base64
import csv
import hashlib
import json
import math
import os
import random
import shutil
import statistics
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any


# -----------------------------
# Utilities
# -----------------------------


def now_ms() -> float:
    return time.perf_counter() * 1000.0


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    xs = sorted(values)
    k = (len(xs) - 1) * (p / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return xs[int(k)]
    return xs[f] * (c - k) + xs[c] * (k - f)


def parse_csv_list(raw: str, cast=str) -> list[Any]:
    return [cast(x.strip()) for x in raw.split(",") if x.strip()]


def safe_float_label(x: float) -> str:
    return str(x).replace(".", "p")


def write_csv(rows: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    fields: list[str] = []
    for r in rows:
        for k in r.keys():
            if k not in fields:
                fields.append(k)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def read_json_body(handler: BaseHTTPRequestHandler) -> dict[str, Any]:
    n = int(handler.headers.get("Content-Length", "0"))
    body = handler.rfile.read(n) if n else b"{}"
    return json.loads(body.decode("utf-8"))


def send_json(handler: BaseHTTPRequestHandler, status: int, obj: dict[str, Any]) -> None:
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(raw)))
    handler.end_headers()
    handler.wfile.write(raw)


def http_post_json(url: str, payload: dict[str, Any], timeout: float = 30.0) -> dict[str, Any]:
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=raw, method="POST")
    req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
    return json.loads(data.decode("utf-8"))


def http_get_bytes(url: str, timeout: float = 30.0) -> bytes:
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return resp.read()


# -----------------------------
# Data structures
# -----------------------------


@dataclass(frozen=True)
class BlockRow:
    exp_id: str
    shard_id: str
    seq: int
    block_id: str
    query_hash: str
    content_hash: str
    accumulator_root: str
    accumulator_proof: str
    header_hash: str
    shard_signature: str
    content_pointer: str
    timestamp: int
    content_size: int
    metadata_size: int
    payload_file: str | None = None


@dataclass(frozen=True)
class QueryItem:
    query_id: int
    target_type: str  # local_target | peer_target | external_target
    request_rsu: str
    provider_hint: str
    query_hash: str
    block_id: str


@dataclass(frozen=True)
class RuntimeContext:
    epoch: int
    local_cache: dict[str, set[str]]
    mpath: dict[str, list[str]]
    holder_refs: int


class ExperimentState:
    def __init__(self) -> None:
        self.rows_by_qh: dict[str, BlockRow] = {}
        self.rows_by_block: dict[str, BlockRow] = {}
        self.local_cache: dict[str, set[str]] = {}
        self.mpath: dict[str, list[str]] = {}
        self.rsu_urls: dict[str, str] = {}
        self.ipfs_gateway: str = "http://127.0.0.1:8080/ipfs"
        self.timeout: float = 30.0
        self.lock = threading.Lock()

    def set_context(self, local_cache: dict[str, set[str]], mpath: dict[str, list[str]]) -> None:
        with self.lock:
            self.local_cache = {k: set(v) for k, v in local_cache.items()}
            self.mpath = {k: list(v) for k, v in mpath.items()}

    def snapshot(self) -> tuple[dict[str, set[str]], dict[str, list[str]]]:
        with self.lock:
            return ({k: set(v) for k, v in self.local_cache.items()}, {k: list(v) for k, v in self.mpath.items()})


STATE = ExperimentState()


# -----------------------------
# Payload fetch/verify
# -----------------------------


def strip_ipfs(pointer: str) -> str:
    if pointer.startswith("ipfs://"):
        return pointer.replace("ipfs://", "", 1)
    return pointer.strip("/")


def read_local_payload(row: BlockRow) -> tuple[bytes, float]:
    if not row.payload_file:
        raise FileNotFoundError(f"payload_file missing for {row.block_id}")
    t0 = now_ms()
    data = Path(row.payload_file).read_bytes()
    return data, now_ms() - t0


def fetch_ipfs_payload(row: BlockRow, gateway: str, timeout: float) -> tuple[bytes, float]:
    cid = strip_ipfs(row.content_pointer)
    url = gateway.rstrip("/") + "/" + cid
    t0 = now_ms()
    data = http_get_bytes(url, timeout=timeout)
    return data, now_ms() - t0


def verify_payload(data: bytes, expected_hash: str) -> tuple[bool, float, str]:
    t0 = now_ms()
    actual = sha256_bytes(data)
    return actual == expected_hash, now_ms() - t0, actual


# -----------------------------
# RSU HTTP servers
# -----------------------------


class RSUHandler(BaseHTTPRequestHandler):
    server_version = "SAMBA-RSU/0.1"

    def log_message(self, fmt: str, *args: Any) -> None:
        # Silence default access logs. Experiment logs are written to CSV.
        return

    @property
    def rsu_id(self) -> str:
        return getattr(self.server, "rsu_id")  # type: ignore[attr-defined]

    def do_POST(self) -> None:
        try:
            if self.path == "/query":
                req = read_json_body(self)
                resp = self.handle_query(req)
                send_json(self, 200 if resp.get("ok") else 500, resp)
            elif self.path == "/peer_fetch":
                req = read_json_body(self)
                resp = self.handle_peer_fetch(req)
                send_json(self, 200 if resp.get("ok") else 404, resp)
            else:
                send_json(self, 404, {"ok": False, "error": f"unknown endpoint {self.path}"})
        except Exception as e:
            send_json(self, 500, {"ok": False, "error": repr(e), "rsu_id": self.rsu_id})

    def handle_peer_fetch(self, req: dict[str, Any]) -> dict[str, Any]:
        qh = str(req["query_hash"])
        row = STATE.rows_by_qh[qh]
        local_cache, _ = STATE.snapshot()
        if qh not in local_cache.get(self.rsu_id, set()):
            return {
                "ok": False,
                "path": "P_peer",
                "provider_rsu": self.rsu_id,
                "query_hash": qh,
                "error": "provider does not hold payload in local cache",
            }

        server_t0 = now_ms()
        data, read_ms = read_local_payload(row)
        ok, verify_ms, actual_hash = verify_payload(data, row.content_hash)
        if not ok:
            return {
                "ok": False,
                "path": "P_peer",
                "provider_rsu": self.rsu_id,
                "query_hash": qh,
                "read_ms": read_ms,
                "verify_ms": verify_ms,
                "actual_hash": actual_hash,
                "error": "content hash mismatch at peer",
            }
        return {
            "ok": True,
            "path": "P_peer",
            "provider_rsu": self.rsu_id,
            "query_hash": qh,
            "block_id": row.block_id,
            "payload_b64": base64.b64encode(data).decode("ascii"),
            "read_ms": read_ms,
            "verify_ms": verify_ms,
            "server_ms": now_ms() - server_t0,
        }

    def handle_query(self, req: dict[str, Any]) -> dict[str, Any]:
        method = str(req["method"])
        qh = str(req["query_hash"])
        row = STATE.rows_by_qh[qh]
        request_rsu = self.rsu_id
        local_cache, mpath = STATE.snapshot()

        server_t0 = now_ms()
        path = ""
        provider_rsu = ""
        peer_fetch_ms = 0.0
        ipfs_fetch_ms = 0.0
        local_read_ms = 0.0
        verify_ms = 0.0
        error = ""

        try:
            if method == "full":
                path = "P_local"
                provider_rsu = request_rsu
                data, local_read_ms = read_local_payload(row)

            elif method == "light":
                path = "P_external"
                provider_rsu = ""
                data, ipfs_fetch_ms = fetch_ipfs_payload(row, STATE.ipfs_gateway, STATE.timeout)

            elif method == "samba-local":
                if qh in local_cache.get(request_rsu, set()):
                    path = "P_local"
                    provider_rsu = request_rsu
                    data, local_read_ms = read_local_payload(row)
                else:
                    path = "P_external"
                    provider_rsu = ""
                    data, ipfs_fetch_ms = fetch_ipfs_payload(row, STATE.ipfs_gateway, STATE.timeout)

            elif method == "samba-mpath":
                if qh in local_cache.get(request_rsu, set()):
                    path = "P_local"
                    provider_rsu = request_rsu
                    data, local_read_ms = read_local_payload(row)
                else:
                    holders = [h for h in mpath.get(qh, []) if h != request_rsu]
                    if holders:
                        provider_rsu = holders[0]
                        path = "P_peer"
                        peer_url = STATE.rsu_urls[provider_rsu].rstrip("/") + "/peer_fetch"
                        t_peer = now_ms()
                        peer_resp = http_post_json(peer_url, {"query_hash": qh}, timeout=STATE.timeout)
                        peer_fetch_ms = now_ms() - t_peer
                        if not peer_resp.get("ok"):
                            raise RuntimeError(f"peer fetch failed: {peer_resp}")
                        data = base64.b64decode(peer_resp["payload_b64"])
                    else:
                        path = "P_external"
                        provider_rsu = ""
                        data, ipfs_fetch_ms = fetch_ipfs_payload(row, STATE.ipfs_gateway, STATE.timeout)
            else:
                raise ValueError(f"unknown method {method}")

            ok, verify_ms, actual_hash = verify_payload(data, row.content_hash)
            if not ok:
                raise RuntimeError(f"content hash mismatch expected={row.content_hash} actual={actual_hash}")

            return {
                "ok": True,
                "method": method,
                "request_rsu": request_rsu,
                "query_hash": qh,
                "block_id": row.block_id,
                "path": path,
                "provider_rsu": provider_rsu,
                "content_pointer": row.content_pointer,
                "local_hit": path == "P_local",
                "peer_hit": path == "P_peer",
                "external_fetch": path == "P_external",
                "server_ms": now_ms() - server_t0,
                "local_read_ms": local_read_ms,
                "peer_fetch_ms": peer_fetch_ms,
                "ipfs_fetch_ms": ipfs_fetch_ms,
                "verify_ms": verify_ms,
                "error": "",
            }
        except Exception as e:
            error = repr(e)
            return {
                "ok": False,
                "method": method,
                "request_rsu": request_rsu,
                "query_hash": qh,
                "block_id": row.block_id,
                "path": path or "ERROR",
                "provider_rsu": provider_rsu,
                "content_pointer": row.content_pointer,
                "local_hit": False,
                "peer_hit": False,
                "external_fetch": False,
                "server_ms": now_ms() - server_t0,
                "local_read_ms": local_read_ms,
                "peer_fetch_ms": peer_fetch_ms,
                "ipfs_fetch_ms": ipfs_fetch_ms,
                "verify_ms": verify_ms,
                "error": error,
            }


class RSUServer:
    def __init__(self, rsu_id: str, host: str, port: int) -> None:
        self.rsu_id = rsu_id
        self.host = host
        self.port = port
        self.httpd = ThreadingHTTPServer((host, port), RSUHandler)
        setattr(self.httpd, "rsu_id", rsu_id)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)


# -----------------------------
# Fabric CLI wrapper
# -----------------------------


class FabricCLI:
    def __init__(self, args: argparse.Namespace) -> None:
        self.channel = args.channel
        self.chaincode = args.chaincode
        self.orderer = args.orderer
        self.orderer_hostname = args.orderer_hostname
        self.orderer_ca = args.orderer_ca
        self.sleep = args.fabric_sleep
        self.timeout = args.fabric_timeout
        self.wait_event = (not args.no_fabric_wait_event) and (not getattr(args, "budget_grid", False))
        self.wait_event_timeout = args.fabric_wait_event_timeout

    def _run(self, cmd: list[str], timeout: int | None = None) -> tuple[str, float]:
        t0 = now_ms()
        result = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout or self.timeout,
        )
        elapsed = now_ms() - t0
        if result.returncode != 0:
            raise RuntimeError(
                f"Command failed ({elapsed:.2f} ms): {' '.join(cmd)}\n"
                f"STDOUT={result.stdout}\nSTDERR={result.stderr}"
            )
        return result.stdout.strip(), elapsed

    def invoke(self, fn: str, args: list[str]) -> float:
        spec = json.dumps({"Args": [fn] + args}, ensure_ascii=False)
        cmd = [
            "peer", "chaincode", "invoke",
            "-o", self.orderer,
            "--ordererTLSHostnameOverride", self.orderer_hostname,
            "-C", self.channel,
            "-n", self.chaincode,
            "-c", spec,
            "--tls",
            "--cafile", self.orderer_ca,
        ]
        if self.wait_event:
            cmd += ["--waitForEvent", "--waitForEventTimeout", f"{self.wait_event_timeout}s"]
        _, ms = self._run(cmd)
        if self.sleep > 0:
            time.sleep(self.sleep)
        return ms

    def query(self, fn: str, args: list[str]) -> tuple[Any, float]:
        spec = json.dumps({"Args": [fn] + args}, ensure_ascii=False)
        cmd = [
            "peer", "chaincode", "query",
            "-C", self.channel,
            "-n", self.chaincode,
            "-c", spec,
        ]
        out, ms = self._run(cmd)
        try:
            return json.loads(out), ms
        except Exception:
            return out, ms


# -----------------------------
# Experiment planning
# -----------------------------


def load_manifest(path: Path, exp_id: str | None = None) -> list[BlockRow]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    out: list[BlockRow] = []
    for r in raw:
        if exp_id and r.get("exp_id") != exp_id:
            # The manifest and registered experiment should match. Keep strict by default.
            raise ValueError(f"manifest exp_id {r.get('exp_id')} != --exp-id {exp_id}")
        out.append(
            BlockRow(
                exp_id=str(r["exp_id"]),
                shard_id=str(r["shard_id"]),
                seq=int(r["seq"]),
                block_id=str(r["block_id"]),
                query_hash=str(r["query_hash"]),
                content_hash=str(r["content_hash"]),
                accumulator_root=str(r["accumulator_root"]),
                accumulator_proof=str(r["accumulator_proof"]),
                header_hash=str(r["header_hash"]),
                shard_signature=str(r.get("shard_signature", "")),
                content_pointer=str(r["content_pointer"]),
                timestamp=int(r["timestamp"]),
                content_size=int(r["content_size"]),
                metadata_size=int(r["metadata_size"]),
                payload_file=str(r.get("payload_file", "")) or None,
            )
        )
    return out


def sanity_check_manifest(rows: list[BlockRow], sample: int = 3) -> None:
    if not rows:
        raise ValueError("manifest is empty")
    for r in rows[:sample]:
        if not r.content_pointer.startswith("ipfs://"):
            raise ValueError(f"content_pointer is not ipfs:// for {r.block_id}: {r.content_pointer}")
        if not r.payload_file or not Path(r.payload_file).exists():
            raise FileNotFoundError(f"payload_file missing for {r.block_id}: {r.payload_file}")


def build_local_cache(rows: list[BlockRow], rsus: list[str], k_cache: int, seed: int) -> dict[str, set[str]]:
    rng = random.Random(seed)
    qhs = [r.query_hash for r in rows]
    rng.shuffle(qhs)
    need = k_cache * len(rsus)
    if need > len(qhs):
        raise ValueError(f"not enough blocks for disjoint caches: need={need} have={len(qhs)}")
    cache: dict[str, set[str]] = {}
    offset = 0
    for rsu in rsus:
        cache[rsu] = set(qhs[offset: offset + k_cache])
        offset += k_cache
    return cache


def zipf_pick(ranking: list[str], alpha: float, rng: random.Random) -> str:
    """Pick one query_hash from a ranked list using a Zipf-like distribution."""
    if not ranking:
        raise ValueError("empty ranking")
    if alpha <= 0:
        return rng.choice(ranking)
    weights = [1.0 / ((i + 1) ** alpha) for i in range(len(ranking))]
    total = sum(weights)
    x = rng.random() * total
    acc = 0.0
    for qh, w in zip(ranking, weights):
        acc += w
        if acc >= x:
            return qh
    return ranking[-1]


def build_rankings(rows: list[BlockRow], rsus: list[str], seed: int) -> tuple[list[str], dict[str, list[str]]]:
    """Build deterministic global and RSU-regional popularity rankings.

    The manifest order is treated as global popularity. Each RSU gets a stable
    regional permutation so larger K creates more local/peer opportunities without
    manually forcing hit ratios.
    """
    global_rank = [r.query_hash for r in sorted(rows, key=lambda x: x.seq)]
    regional: dict[str, list[str]] = {}
    for idx, rsu in enumerate(rsus):
        rng = random.Random(seed + 1009 * (idx + 1))
        front = global_rank[: max(1, len(global_rank) // 3)]
        tail = global_rank[max(1, len(global_rank) // 3):]
        rng.shuffle(front)
        rng.shuffle(tail)
        regional[rsu] = front + tail
    return global_rank, regional


def build_tradeoff_cache(
    rows: list[BlockRow],
    rsus: list[str],
    k_cache: int,
    overlap_ratio: float,
    seed: int,
) -> dict[str, set[str]]:
    """Build RSU caches for K/overlap tradeoff experiments.

    overlap_ratio=0 means mostly disjoint regional payload materialization.
    overlap_ratio=1 means every RSU stores the same top global payloads.
    """
    if k_cache < 0:
        raise ValueError("k_cache must be non-negative")
    if not 0 <= overlap_ratio <= 1:
        raise ValueError("overlap_ratio must be in [0,1]")
    if k_cache == 0:
        return {r: set() for r in rsus}

    global_rank, regional = build_rankings(rows, rsus, seed)
    shared_n = min(k_cache, int(round(k_cache * overlap_ratio)))
    shared = set(global_rank[:shared_n])

    cache: dict[str, set[str]] = {}
    used_unique: set[str] = set()
    for rsu in rsus:
        items = set(shared)
        for qh in regional[rsu]:
            if len(items) >= k_cache:
                break
            if qh in shared or qh in used_unique:
                continue
            items.add(qh)
            used_unique.add(qh)
        if len(items) < k_cache:
            for qh in global_rank:
                if len(items) >= k_cache:
                    break
                if qh not in items:
                    items.add(qh)
        cache[rsu] = items
    return cache


def make_zipf_workload_plan(
    rows: list[BlockRow],
    rsus: list[str],
    n_queries: int,
    alpha: float,
    regional_prob: float,
    seed: int,
) -> list[QueryItem]:
    """Generate a natural workload; hit/peer/external outcomes are decided later by cache/MPath."""
    if not 0 <= regional_prob <= 1:
        raise ValueError("regional_prob must be in [0,1]")
    rng = random.Random(seed)
    row_by_qh = {r.query_hash: r for r in rows}
    global_rank, regional = build_rankings(rows, rsus, seed)
    out: list[QueryItem] = []
    for qid in range(1, n_queries + 1):
        request = rng.choice(rsus)
        if rng.random() < regional_prob:
            qh = zipf_pick(regional[request], alpha, rng)
            target_type = "regional_zipf"
        else:
            qh = zipf_pick(global_rank, alpha, rng)
            target_type = "global_zipf"
        row = row_by_qh[qh]
        out.append(QueryItem(qid, target_type, request, "", qh, row.block_id))
    return out


def correlated_profile(name: str) -> dict[str, float]:
    if name == "low":
        return {"alpha": 0.5, "local": 0.0, "neighbor": 0.0, "random": 1.0}
    if name == "high":
        return {"alpha": 1.5, "local": 0.0, "neighbor": 0.0, "random": 1.0}
    raise ValueError(f"unknown demand profile {name}; use low or high")


def partition_home_regions(rows: list[BlockRow], rsus: list[str]) -> dict[str, list[str]]:
    qhs = [r.query_hash for r in sorted(rows, key=lambda x: x.seq)]
    homes: dict[str, list[str]] = {r: [] for r in rsus}
    if len(rsus) == 3:
        # Overlapping road-side jurisdictions for the 2,000-block experiment:
        # RSU1: block 1~800, RSU2: block 601~1400, RSU3: block 1201~2000.
        # The overlap bands create natural peer-retrieval opportunities without
        # manually forcing local/peer/external hit ratios.
        spans = [(0, 800), (600, 1400), (1200, 2000)]
        n = len(qhs)
        for rsu, (start, end) in zip(rsus, spans):
            homes[rsu] = qhs[min(start, n): min(end, n)]
        return homes

    # Fallback for non-paper smoke tests with a different RSU count.
    for idx, qh in enumerate(qhs):
        homes[rsus[idx % len(rsus)]].append(qh)
    return homes


def neighbor_rsus(rsu: str, rsus: list[str]) -> list[str]:
    if rsu not in rsus:
        return [r for r in rsus if r != rsu]
    idx = rsus.index(rsu)
    out = []
    if idx > 0:
        out.append(rsus[idx - 1])
    if idx + 1 < len(rsus):
        out.append(rsus[idx + 1])
    return out or [r for r in rsus if r != rsu]


def build_correlated_cache(
    rows: list[BlockRow],
    rsus: list[str],
    k_cache: int,
    profile_name: str,
) -> dict[str, set[str]]:
    homes = partition_home_regions(rows, rsus)
    cache: dict[str, set[str]] = {}
    for rsu in rsus:
        cache[rsu] = set(homes[rsu][:k_cache])
    return cache


def make_correlated_workload_plan(
    rows: list[BlockRow],
    rsus: list[str],
    n_queries: int,
    profile_name: str,
    seed: int,
) -> list[QueryItem]:
    homes = partition_home_regions(rows, rsus)
    prof = correlated_profile(profile_name)
    rng = random.Random(seed)
    row_by_qh = {r.query_hash: r for r in rows}
    all_qhs = [r.query_hash for r in sorted(rows, key=lambda x: x.seq)]
    out: list[QueryItem] = []
    for qid in range(1, n_queries + 1):
        request = rng.choice(rsus)
        x = rng.random()
        if x < prof["local"]:
            pool = homes[request]
            target_type = f"{profile_name}_local_region"
        elif x < prof["local"] + prof["neighbor"]:
            owner = rng.choice(neighbor_rsus(request, rsus))
            pool = homes[owner]
            target_type = f"{profile_name}_neighbor_region"
        else:
            pool = all_qhs
            target_type = f"{profile_name}_random_region"
        qh = zipf_pick(pool, prof["alpha"], rng)
        row = row_by_qh[qh]
        out.append(QueryItem(qid, target_type, request, "", qh, row.block_id))
    return out


def make_moving_hotspot_workload_plan(
    rows: list[BlockRow],
    rsus: list[str],
    n_queries: int,
    alpha: float,
    seed: int,
    shift_every: int = 1000,
    hotspot_size: int = 400,
) -> list[QueryItem]:
    """Generate global Zipf queries while the hot block range moves over time."""
    if shift_every <= 0:
        raise ValueError("shift_every must be positive")
    rng = random.Random(seed)
    ordered = sorted(rows, key=lambda x: x.seq)
    qhs = [r.query_hash for r in ordered]
    row_by_qh = {r.query_hash: r for r in rows}
    n = len(qhs)
    if n == 0:
        raise ValueError("empty manifest")
    hotspot_size = max(1, min(hotspot_size, n))
    step = max(1, n // max(1, math.ceil(n_queries / shift_every)))

    out: list[QueryItem] = []
    for qid in range(1, n_queries + 1):
        segment = (qid - 1) // shift_every
        start = (segment * step) % n
        if start + hotspot_size <= n:
            pool = qhs[start: start + hotspot_size]
        else:
            pool = qhs[start:] + qhs[: (start + hotspot_size) % n]
        qh = zipf_pick(pool, alpha, rng)
        row = row_by_qh[qh]
        request = rng.choice(rsus)
        out.append(QueryItem(qid, f"moving_hotspot_alpha_{alpha:g}", request, "", qh, row.block_id))
    return out


def build_f_cache_from_plan(
    rows: list[BlockRow],
    rsus: list[str],
    k_cache: int,
    plan: list[QueryItem],
) -> dict[str, set[str]]:
    """Materialize top-K payloads per RSU from observed F counts with overlap=0."""
    if k_cache < 0:
        raise ValueError("k_cache must be non-negative")
    counts_by_rsu: dict[str, Counter[str]] = {r: Counter() for r in rsus}
    for it in plan:
        counts_by_rsu[it.request_rsu][it.query_hash] += 1

    seq_by_qh = {r.query_hash: r.seq for r in rows}
    rankings: dict[str, list[str]] = {}
    for rsu in rsus:
        rankings[rsu] = [
            qh for qh, _count in sorted(
                counts_by_rsu[rsu].items(),
                key=lambda kv: (-kv[1], seq_by_qh.get(kv[0], 0)),
            )
        ]

    cache: dict[str, set[str]] = {r: set() for r in rsus}
    used: set[str] = set()
    cursors = {r: 0 for r in rsus}
    while any(len(cache[r]) < k_cache for r in rsus):
        progressed = False
        for rsu in rsus:
            if len(cache[rsu]) >= k_cache:
                continue
            ranking = rankings[rsu]
            while cursors[rsu] < len(ranking) and ranking[cursors[rsu]] in used:
                cursors[rsu] += 1
            if cursors[rsu] < len(ranking):
                qh = ranking[cursors[rsu]]
                cache[rsu].add(qh)
                used.add(qh)
                cursors[rsu] += 1
                progressed = True
        if not progressed:
            break

    # Fill rare empty slots deterministically so every RSU gets exactly K when possible.
    all_qhs = [r.query_hash for r in sorted(rows, key=lambda x: x.seq)]
    fill_cursor = 0
    for rsu in rsus:
        while len(cache[rsu]) < k_cache and fill_cursor < len(all_qhs):
            qh = all_qhs[fill_cursor]
            fill_cursor += 1
            if qh in used:
                continue
            cache[rsu].add(qh)
            used.add(qh)
    return cache


def make_query_plan(
    rows: list[BlockRow],
    rsus: list[str],
    local_cache: dict[str, set[str]],
    hit_ratio: float,
    peer_conversion: float,
    n_queries: int,
    seed: int,
) -> list[QueryItem]:
    rng = random.Random(seed)
    row_by_qh = {r.query_hash: r for r in rows}
    all_cached = set().union(*local_cache.values()) if local_cache else set()
    cold = [r.query_hash for r in rows if r.query_hash not in all_cached]
    if not cold:
        raise ValueError("cold pool is empty; reduce k-cache")

    local_n = int(round(n_queries * hit_ratio))
    miss_n = n_queries - local_n
    peer_n = int(round(miss_n * peer_conversion))
    external_n = n_queries - local_n - peer_n

    items: list[QueryItem] = []
    qid = 1

    # local targets: request RSU holds the qh.
    for _ in range(local_n):
        request = rng.choice(rsus)
        qh = rng.choice(tuple(local_cache[request]))
        row = row_by_qh[qh]
        items.append(QueryItem(qid, "local_target", request, request, qh, row.block_id))
        qid += 1

    # peer targets: request RSU does not hold qh, another same-shard RSU holds it.
    for _ in range(peer_n):
        request = rng.choice(rsus)
        providers = [r for r in rsus if r != request]
        provider = rng.choice(providers)
        qh = rng.choice(tuple(local_cache[provider]))
        # Caches are disjoint, but keep a guard in case future changes allow overlap.
        guard = 0
        while qh in local_cache[request] and guard < 10:
            provider = rng.choice(providers)
            qh = rng.choice(tuple(local_cache[provider]))
            guard += 1
        row = row_by_qh[qh]
        items.append(QueryItem(qid, "peer_target", request, provider, qh, row.block_id))
        qid += 1

    # external targets: no RSU cache holder.
    for _ in range(external_n):
        request = rng.choice(rsus)
        qh = rng.choice(cold)
        row = row_by_qh[qh]
        items.append(QueryItem(qid, "external_target", request, "", qh, row.block_id))
        qid += 1

    rng.shuffle(items)
    # Reassign query_id after shuffle for cleaner logs.
    return [QueryItem(i + 1, it.target_type, it.request_rsu, it.provider_hint, it.query_hash, it.block_id) for i, it in enumerate(items)]


def build_access_summaries(
    exp_id: str,
    shard_id: str,
    epoch: int,
    rsus: list[str],
    plan: list[QueryItem],
    local_cache: dict[str, set[str]],
    rows_by_qh: dict[str, BlockRow],
) -> dict[str, dict[str, Any]]:
    counts_by_rsu: dict[str, Counter[str]] = {r: Counter() for r in rsus}
    for it in plan:
        counts_by_rsu[it.request_rsu][it.query_hash] += 1

    summaries: dict[str, dict[str, Any]] = {}
    for rsu in rsus:
        counts = [
            {"query_hash": qh, "count": int(c)}
            for qh, c in counts_by_rsu[rsu].items()
            if c > 0
        ]
        counts.sort(key=lambda x: x["query_hash"])
        holders = []
        for pos, qh in enumerate(sorted(local_cache[rsu]), start=1):
            row = rows_by_qh[qh]
            holders.append({"query_hash": qh, "block_id": row.block_id, "position": pos})
        summaries[rsu] = {
            "exp_id": exp_id,
            "shard_id": shard_id,
            "epoch": epoch,
            "rsu_id": rsu,
            "counts": counts,
            "holders": holders,
            "signature": f"sig_{rsu}_e{epoch}",
        }
    return summaries


def parse_mpath_snapshot(snapshot: dict[str, Any]) -> tuple[dict[str, list[str]], int, int]:
    mpath: dict[str, list[str]] = {}
    holder_refs = 0
    for e in snapshot.get("entries", []):
        qh = e.get("query_hash")
        holders = []
        for h in e.get("holders", []):
            rsu = h.get("rsu_id") or h.get("RSUID") or h.get("rsuID")
            if rsu:
                holders.append(str(rsu))
        if qh:
            mpath[str(qh)] = holders
            holder_refs += len(holders)
    return mpath, int(snapshot.get("entry_count", len(mpath))), holder_refs


# -----------------------------
# Replay and aggregation
# -----------------------------


def run_one_query(method: str, item: QueryItem, rsu_urls: dict[str, str], timeout: float) -> dict[str, Any]:
    url = rsu_urls[item.request_rsu].rstrip("/") + "/query"
    t0 = now_ms()
    try:
        resp = http_post_json(url, {"method": method, "query_hash": item.query_hash}, timeout=timeout)
        e2e = now_ms() - t0
        resp.update({
            "query_id": item.query_id,
            "target_type": item.target_type,
            "provider_hint": item.provider_hint,
            "e2e_ms": e2e,
        })
        return resp
    except Exception as e:
        return {
            "ok": False,
            "method": method,
            "request_rsu": item.request_rsu,
            "query_hash": item.query_hash,
            "block_id": item.block_id,
            "path": "ERROR",
            "provider_rsu": "",
            "content_pointer": "",
            "local_hit": False,
            "peer_hit": False,
            "external_fetch": False,
            "server_ms": 0.0,
            "local_read_ms": 0.0,
            "peer_fetch_ms": 0.0,
            "ipfs_fetch_ms": 0.0,
            "verify_ms": 0.0,
            "query_id": item.query_id,
            "target_type": item.target_type,
            "provider_hint": item.provider_hint,
            "e2e_ms": now_ms() - t0,
            "error": repr(e),
        }


def replay_method(
    hit_ratio: float,
    epoch: int,
    method: str,
    plan: list[QueryItem],
    rsu_urls: dict[str, str],
    workers: int,
    timeout: float,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(run_one_query, method, item, rsu_urls, timeout) for item in plan]
        done = 0
        for fut in as_completed(futs):
            r = fut.result()
            r["hit_ratio"] = hit_ratio
            r["epoch"] = epoch
            rows.append(r)
            done += 1
            if done % 1000 == 0:
                print(f"  [{method}] {done}/{len(plan)}")
    rows.sort(key=lambda x: int(x.get("query_id", 0)))
    return rows


def plan_chunks(plan: list[QueryItem], size: int) -> list[list[QueryItem]]:
    if size <= 0:
        raise ValueError("chunk size must be positive")
    return [plan[i: i + size] for i in range(0, len(plan), size)]


def replay_method_with_contexts(
    hit_ratio: float,
    method: str,
    plan: list[QueryItem],
    contexts: list[RuntimeContext],
    rsu_urls: dict[str, str],
    workers: int,
    timeout: float,
    epoch_size: int,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    chunks = plan_chunks(plan, epoch_size)
    if len(contexts) != len(chunks):
        raise ValueError(f"context count {len(contexts)} != plan chunks {len(chunks)}")
    for idx, chunk in enumerate(chunks):
        ctx = contexts[idx]
        STATE.set_context(ctx.local_cache, ctx.mpath)
        rows.extend(replay_method(hit_ratio, ctx.epoch, method, chunk, rsu_urls, workers, timeout))
    rows.sort(key=lambda x: int(x.get("query_id", 0)))
    return rows


def storage_stats(
    method: str,
    rsus: list[str],
    rows: list[BlockRow],
    local_cache: dict[str, set[str]],
    mpath_holder_refs: int,
    pointer_size: int,
) -> dict[str, int | float]:
    row_by_qh = {r.query_hash: r for r in rows}
    rsu_count = len(rsus)
    metadata_total = sum(r.metadata_size for r in rows)
    payload_total = sum(r.content_size for r in rows)
    storage_full = rsu_count * (metadata_total + payload_total)
    cached_payload = 0
    for rsu in rsus:
        for qh in local_cache.get(rsu, set()):
            cached_payload += row_by_qh[qh].content_size

    if method == "full":
        metadata_bytes = rsu_count * metadata_total
        cached_payload_bytes = rsu_count * payload_total
        mpath_router_bytes = 0
    elif method == "light":
        metadata_bytes = rsu_count * metadata_total
        cached_payload_bytes = 0
        mpath_router_bytes = 0
    elif method == "samba-local":
        metadata_bytes = rsu_count * metadata_total
        cached_payload_bytes = cached_payload
        mpath_router_bytes = 0
    elif method == "samba-mpath":
        metadata_bytes = rsu_count * metadata_total
        cached_payload_bytes = cached_payload
        # MPath is an off-chain router view synchronized to RSUs. Count one
        # pointer-sized holder reference per RSU to reflect control-plane storage.
        mpath_router_bytes = mpath_holder_refs * pointer_size * rsu_count
    else:
        raise ValueError(method)

    total = metadata_bytes + cached_payload_bytes + mpath_router_bytes
    return {
        "metadata_bytes": metadata_bytes,
        "cached_payload_bytes": cached_payload_bytes,
        "mpath_router_bytes": mpath_router_bytes,
        "storage_bytes": total,
        "storage_ratio_vs_full": total / storage_full if storage_full else 0.0,
    }


def summarize_query_rows(
    hit_ratio: float,
    method: str,
    qrows: list[dict[str, Any]],
    storage: dict[str, Any],
    k_cache: int,
    l_path: int,
) -> dict[str, Any]:
    n = len(qrows)
    ok_rows = [r for r in qrows if r.get("ok")]
    e2e = [float(r.get("e2e_ms", 0.0)) for r in ok_rows]
    server = [float(r.get("server_ms", 0.0)) for r in ok_rows]
    peer = [float(r.get("peer_fetch_ms", 0.0)) for r in ok_rows]
    ipfs = [float(r.get("ipfs_fetch_ms", 0.0)) for r in ok_rows]
    verify = [float(r.get("verify_ms", 0.0)) for r in ok_rows]
    local_hits = sum(1 for r in ok_rows if r.get("local_hit"))
    peer_hits = sum(1 for r in ok_rows if r.get("peer_hit"))
    external = sum(1 for r in ok_rows if r.get("external_fetch"))
    errors = n - len(ok_rows)

    def avg(xs: list[float]) -> float:
        return statistics.mean(xs) if xs else 0.0

    return {
        "hit_ratio": hit_ratio,
        "method": method,
        "k_cache": k_cache,
        "l_path": l_path,
        "logical_queries": n,
        "ok_queries": len(ok_rows),
        "local_hits": local_hits,
        "peer_hits": peer_hits,
        "external_fetches": external,
        "local_hit_ratio": local_hits / len(ok_rows) if ok_rows else 0.0,
        "peer_hit_ratio": peer_hits / len(ok_rows) if ok_rows else 0.0,
        "served_hit_ratio": (local_hits + peer_hits) / len(ok_rows) if ok_rows else 0.0,
        "external_fetch_ratio": external / len(ok_rows) if ok_rows else 0.0,
        "avg_e2e_ms": avg(e2e),
        "p50_e2e_ms": percentile(e2e, 50),
        "p95_e2e_ms": percentile(e2e, 95),
        "p99_e2e_ms": percentile(e2e, 99),
        "avg_server_ms": avg(server),
        "avg_peer_fetch_ms": avg(peer),
        "avg_ipfs_fetch_ms": avg(ipfs),
        "avg_verify_ms": avg(verify),
        **storage,
        "errors": errors,
    }


def peer_breakdown(hit_ratio: float, method: str, qrows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[str, list[float]] = defaultdict(list)
    for r in qrows:
        if r.get("ok") and r.get("peer_hit"):
            pair = f"{r.get('request_rsu')}->{r.get('provider_rsu')}"
            groups[pair].append(float(r.get("e2e_ms", 0.0)))
    out = []
    for pair, vals in sorted(groups.items()):
        out.append({
            "hit_ratio": hit_ratio,
            "method": method,
            "peer_pair": pair,
            "count": len(vals),
            "avg_peer_e2e_ms": statistics.mean(vals) if vals else 0.0,
            "p95_peer_e2e_ms": percentile(vals, 95),
        })
    return out


# -----------------------------
# Fabric control-plane per H
# -----------------------------


def prepare_mpath_via_fabric(
    fabric: FabricCLI,
    exp_id: str,
    shard_id: str,
    epoch: int,
    l_path: int,
    rsus: list[str],
    plan: list[QueryItem],
    local_cache: dict[str, set[str]],
    rows_by_qh: dict[str, BlockRow],
    hit_ratio: float,
) -> tuple[dict[str, list[str]], int, list[dict[str, Any]]]:
    overhead: list[dict[str, Any]] = []
    summaries = build_access_summaries(exp_id, shard_id, epoch, rsus, plan, local_cache, rows_by_qh)

    try:
        batch = [summaries[rsu] for rsu in rsus]
        ms = fabric.invoke("BatchSubmitAccessSummaryTx", [json.dumps(batch, ensure_ascii=False, separators=(",", ":"))])
        overhead.append({"hit_ratio": hit_ratio, "epoch": epoch, "operation": "BatchSubmitAccessSummaryTx", "rsu_id": ",".join(rsus), "latency_ms": ms, "ok": True, "error": ""})
    except Exception as e:
        overhead.append({"hit_ratio": hit_ratio, "epoch": epoch, "operation": "BatchSubmitAccessSummaryTx", "rsu_id": ",".join(rsus), "latency_ms": 0.0, "ok": False, "error": repr(e)})
        raise

    last_error: Exception | None = None
    for attempt in range(1, 31):
        try:
            ms = fabric.invoke("FinalizeShardEpoch", [exp_id, str(epoch), str(l_path)])
            overhead.append({"hit_ratio": hit_ratio, "epoch": epoch, "operation": "FinalizeShardEpoch", "rsu_id": "", "latency_ms": ms, "ok": True, "error": ""})
            break
        except Exception as e:
            last_error = e
            msg = repr(e)
            if "no access summaries" not in msg and "not found" not in msg:
                overhead.append({"hit_ratio": hit_ratio, "epoch": epoch, "operation": "FinalizeShardEpoch", "rsu_id": "", "latency_ms": 0.0, "ok": False, "error": msg})
                raise
            if attempt == 30:
                overhead.append({"hit_ratio": hit_ratio, "epoch": epoch, "operation": "FinalizeShardEpoch", "rsu_id": "", "latency_ms": 0.0, "ok": False, "error": msg})
                raise
            time.sleep(max(0.2, fabric.sleep))
    if last_error is not None:
        last_error = None

    for attempt in range(1, 31):
        try:
            snap, ms = fabric.query("GetMPathSnapshot", [exp_id, str(epoch), str(l_path)])
            overhead.append({"hit_ratio": hit_ratio, "epoch": epoch, "operation": "GetMPathSnapshot", "rsu_id": "", "latency_ms": ms, "ok": True, "error": ""})
            if not isinstance(snap, dict):
                raise RuntimeError(f"unexpected snapshot response: {snap}")
            mpath, _, holder_refs = parse_mpath_snapshot(snap)
            return mpath, holder_refs, overhead
        except Exception as e:
            last_error = e
            if attempt == 30:
                overhead.append({"hit_ratio": hit_ratio, "epoch": epoch, "operation": "GetMPathSnapshot", "rsu_id": "", "latency_ms": 0.0, "ok": False, "error": repr(e)})
                raise
            time.sleep(max(0.2, fabric.sleep))

    raise RuntimeError(f"unreachable MPath preparation failure: {last_error!r}")


def prepare_dynamic_contexts(
    fabric: FabricCLI | None,
    exp_id: str,
    shard_id: str,
    scenario_id: int,
    epoch_base: int,
    l_path: int,
    k_cache: int,
    rsus: list[str],
    plan: list[QueryItem],
    rows: list[BlockRow],
    rows_by_qh: dict[str, BlockRow],
    hit_ratio: float,
    epoch_size: int,
) -> tuple[list[RuntimeContext], dict[str, set[str]], dict[str, list[str]], int, list[dict[str, Any]]]:
    contexts: list[RuntimeContext] = []
    overhead: list[dict[str, Any]] = []
    local_cache: dict[str, set[str]] = {r: set() for r in rsus}
    mpath: dict[str, list[str]] = {}
    holder_refs = 0
    observed: list[QueryItem] = []

    chunks = plan_chunks(plan, epoch_size)
    for idx, chunk in enumerate(chunks):
        if idx == 0 or (idx + 1) % 10 == 0 or idx + 1 == len(chunks):
            print(f"  [control-plane] epoch {idx + 1}/{len(chunks)} update")
        serve_epoch = epoch_base + scenario_id * 1000 + idx
        contexts.append(RuntimeContext(
            epoch=serve_epoch,
            local_cache={r: set(v) for r, v in local_cache.items()},
            mpath={qh: list(v) for qh, v in mpath.items()},
            holder_refs=holder_refs,
        ))

        observed.extend(chunk)
        next_cache = build_f_cache_from_plan(rows, rsus, k_cache, observed)
        update_epoch = epoch_base + scenario_id * 1000 + idx + 1
        if fabric is None:
            next_mpath: dict[str, list[str]] = defaultdict(list)
            for rsu in rsus:
                for qh in next_cache[rsu]:
                    next_mpath[qh].append(rsu)
            mpath = dict(next_mpath)
            holder_refs = sum(len(v) for v in mpath.values())
        else:
            mpath, holder_refs, epoch_overhead = prepare_mpath_via_fabric(
                fabric=fabric,
                exp_id=exp_id,
                shard_id=shard_id,
                epoch=update_epoch,
                l_path=l_path,
                rsus=rsus,
                plan=chunk,
                local_cache=next_cache,
                rows_by_qh=rows_by_qh,
                hit_ratio=hit_ratio,
            )
            overhead.extend(epoch_overhead)
        local_cache = next_cache

    return contexts, local_cache, mpath, holder_refs, overhead


# -----------------------------
# Main
# -----------------------------


def main() -> None:
    ap = argparse.ArgumentParser(description="Run SAMBA-MPath real IPFS/peer HTTP experiment")
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--exp-id", required=True)
    ap.add_argument("--shard-id", default="shard1")
    ap.add_argument("--rsus", default="RSU1,RSU2,RSU3")
    ap.add_argument("--ports", default="9101,9102,9103")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--output-dir", default="./results_real_exp")
    ap.add_argument("--overwrite", action="store_true")

    ap.add_argument("--hit-ratios", default="0.1,0.2,0.4,0.6,0.8")
    ap.add_argument("--peer-conversion", type=float, default=0.6)
    ap.add_argument("--queries-per-hit", type=int, default=10000)
    ap.add_argument("--k-cache", type=int, default=50)
    ap.add_argument("--sweep-k", action="store_true",
                    help="Run cache-size/storage-latency tradeoff sweep instead of fixed hit-ratio replay")
    ap.add_argument("--sweep-l", action="store_true",
                    help="Run MPath path-budget sweep with fixed K; this is the SAMBA-internal L experiment")
    ap.add_argument("--budget-grid", action="store_true",
                    help="Run correlated RSU demand experiment over low/high skew and K,L budget pairs")
    ap.add_argument("--k-caches", default="10,25,50,100,200",
                    help="Comma-separated K values used when --sweep-k is enabled")
    ap.add_argument("--overlap-ratios", default="0.0",
                    help="Comma-separated RSU cache overlap ratios for --sweep-k; 0=mostly disjoint, 1=identical")
    ap.add_argument("--zipf-alpha", type=float, default=1.1,
                    help="Zipf skew for --sweep-k workload generation")
    ap.add_argument("--regional-prob", type=float, default=0.7,
                    help="Probability that a --sweep-k query follows the request RSU's regional popularity")
    ap.add_argument("--l-path", type=int, default=200)
    ap.add_argument("--l-paths", default="0,10,25,50,100,200",
                    help="Comma-separated L path-budget values used when --sweep-l is enabled")
    ap.add_argument("--budget-k-caches", default="20,100,160,200,300,400",
                    help="Comma-separated K values used when --budget-grid is enabled")
    ap.add_argument("--budget-l-multipliers", default="1,2,3",
                    help="Comma-separated L/K multipliers used when --budget-grid is enabled; generated L satisfies L>=K")
    ap.add_argument("--budget-l-max", type=int, default=1200,
                    help="Maximum L used when --budget-grid is enabled")
    ap.add_argument("--demand-profiles", default="low,high",
                    help="Comma-separated correlated demand profiles for --budget-grid")
    ap.add_argument("--budget-epoch-size", type=int, default=100,
                    help="Number of queries per AccessSummaryTx/G/MPath update in --budget-grid")
    ap.add_argument("--hotspot-shift-every", type=int, default=1000,
                    help="Number of queries before the moving-hotspot workload shifts range in --budget-grid")
    ap.add_argument("--hotspot-size", type=int, default=400,
                    help="Number of blocks in each moving-hotspot Zipf window for --budget-grid")
    ap.add_argument("--epoch-base", type=int, default=0, help="0 means use current unix time as base")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--workers", type=int, default=32)
    ap.add_argument("--client-timeout", type=float, default=30.0)
    ap.add_argument("--pointer-size", type=int, default=64)
    ap.add_argument("--methods", default="full,light,samba-local,samba-mpath")

    ap.add_argument("--ipfs-gateway", default="http://127.0.0.1:8080/ipfs")

    ap.add_argument("--no-fabric", action="store_true", help="Use planned local_cache as MPath without Fabric; smoke only")
    ap.add_argument("--channel", default=os.environ.get("CHANNEL_ID", "shard1channel"))
    ap.add_argument("--chaincode", default=os.environ.get("CC_NAME", "samba"))
    ap.add_argument("--orderer", default=os.environ.get("ORDERER_ADDRESS", "localhost:7050"))
    ap.add_argument("--orderer-hostname", default=os.environ.get("ORDERER_HOSTNAME", "orderer.samba.com"))
    ap.add_argument("--orderer-ca", default=os.environ.get("ORDERER_CA", ""))
    ap.add_argument("--fabric-sleep", type=float, default=0.4)
    ap.add_argument("--fabric-timeout", type=int, default=180)
    ap.add_argument("--no-fabric-wait-event", action="store_true", help="Do not wait for Fabric commit events after invoke")
    ap.add_argument("--fabric-wait-event-timeout", type=int, default=120)

    args = ap.parse_args()

    if not 0 <= args.peer_conversion <= 1:
        raise ValueError("--peer-conversion must be in [0,1]")

    rsus = parse_csv_list(args.rsus)
    ports = parse_csv_list(args.ports, int)
    if len(rsus) != len(ports):
        raise ValueError("--rsus and --ports must have same length")

    methods = parse_csv_list(args.methods)
    valid_methods = {"full", "light", "samba-local", "samba-mpath"}
    for m in methods:
        if m not in valid_methods:
            raise ValueError(f"invalid method {m}")

    out_dir = Path(args.output_dir)
    if out_dir.exists() and args.overwrite:
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    rows = load_manifest(Path(args.manifest), exp_id=args.exp_id)
    sanity_check_manifest(rows)
    STATE.rows_by_qh = {r.query_hash: r for r in rows}
    STATE.rows_by_block = {r.block_id: r for r in rows}
    STATE.ipfs_gateway = args.ipfs_gateway
    STATE.timeout = args.client_timeout

    # Start RSU servers.
    servers: list[RSUServer] = []
    for rsu, port in zip(rsus, ports):
        srv = RSUServer(rsu, args.host, port)
        servers.append(srv)
        STATE.rsu_urls[rsu] = srv.url
    print("[SERVER] starting RSU servers:", STATE.rsu_urls)
    for srv in servers:
        srv.start()
    time.sleep(0.5)

    fabric = None if args.no_fabric else FabricCLI(args)
    if not args.no_fabric and not args.orderer_ca:
        raise ValueError("--orderer-ca is required unless --no-fabric")

    epoch_base = args.epoch_base if args.epoch_base > 0 else int(time.time())
    if sum(bool(x) for x in (args.sweep_k, args.sweep_l, args.budget_grid)) > 1:
        raise ValueError("use only one of --sweep-k, --sweep-l, or --budget-grid")

    if args.sweep_k:
        if not 0 <= args.regional_prob <= 1:
            raise ValueError("--regional-prob must be in [0,1]")
        scenarios = []
        sid = 1
        for overlap in parse_csv_list(args.overlap_ratios, float):
            if not 0 <= overlap <= 1:
                raise ValueError("--overlap-ratios values must be in [0,1]")
            for k in parse_csv_list(args.k_caches, int):
                scenarios.append({
                    "id": sid,
                    "mode": "k_sweep",
                    "label": f"K={k},overlap={overlap:g}",
                    "hit_ratio": overlap,
                    "k_cache": k,
                    "l_path": args.l_path,
                    "overlap_ratio": overlap,
                })
                sid += 1
    elif args.budget_grid:
        scenarios = []
        sid = 1
        for profile in parse_csv_list(args.demand_profiles):
            correlated_profile(profile)
            for k in parse_csv_list(args.budget_k_caches, int):
                seen_l: set[int] = set()
                for mult in parse_csv_list(args.budget_l_multipliers, int):
                    if k <= 0 or mult < 1:
                        raise ValueError("--budget-k-caches must be positive and --budget-l-multipliers must be >= 1")
                    L = min(k * mult, args.budget_l_max)
                    if L < k or L in seen_l:
                        continue
                    seen_l.add(L)
                    scenarios.append({
                        "id": sid,
                        "mode": "budget_grid",
                        "label": f"profile={profile},K={k},L={L}",
                        "hit_ratio": 0.0,
                        "k_cache": k,
                        "l_path": L,
                        "overlap_ratio": "",
                        "demand_profile": profile,
                    })
                    sid += 1
    elif args.sweep_l:
        scenarios = []
        sid = 1
        for H in parse_csv_list(args.hit_ratios, float):
            if not 0 <= H <= 1:
                raise ValueError("--hit-ratios values must be in [0,1]")
            for L in parse_csv_list(args.l_paths, int):
                if L < 0:
                    raise ValueError("--l-paths values must be non-negative")
                scenarios.append({
                    "id": sid,
                    "mode": "l_sweep",
                    "label": f"K={args.k_cache},L={L},H={H:g}",
                    "hit_ratio": H,
                    "k_cache": args.k_cache,
                    "l_path": L,
                    "overlap_ratio": "",
                })
                sid += 1
    else:
        scenarios = []
        for sid, H in enumerate(parse_csv_list(args.hit_ratios, float), start=1):
            scenarios.append({
                "id": sid,
                "mode": "fixed_hit",
                "label": f"H={H:g}",
                "hit_ratio": H,
                "k_cache": args.k_cache,
                "l_path": args.l_path,
                "overlap_ratio": "",
            })

    all_query_logs: list[dict[str, Any]] = []
    all_summaries: list[dict[str, Any]] = []
    all_peer_breakdown: list[dict[str, Any]] = []
    all_fabric_overhead: list[dict[str, Any]] = []

    try:
        for sc in scenarios:
            H = float(sc["hit_ratio"])
            k_cache = int(sc["k_cache"])
            l_path = int(sc["l_path"])
            overlap_ratio = sc["overlap_ratio"]
            demand_profile = str(sc.get("demand_profile", ""))
            epoch = epoch_base + int(sc["id"])
            label = str(sc["label"])
            print(f"\n[{label}] epoch={epoch} building cache/query plan")
            if sc["mode"] == "k_sweep":
                local_cache = build_tradeoff_cache(
                    rows=rows,
                    rsus=rsus,
                    k_cache=k_cache,
                    overlap_ratio=float(overlap_ratio),
                    seed=args.seed + int(sc["id"]) * 1000,
                )
                plan = make_zipf_workload_plan(
                    rows=rows,
                    rsus=rsus,
                    n_queries=args.queries_per_hit,
                    alpha=args.zipf_alpha,
                    regional_prob=args.regional_prob,
                    seed=args.seed + 777 + int(sc["id"]) * 1000,
                )
            elif sc["mode"] == "budget_grid":
                prof = correlated_profile(demand_profile)
                plan = make_moving_hotspot_workload_plan(
                    rows=rows,
                    rsus=rsus,
                    n_queries=args.queries_per_hit,
                    alpha=prof["alpha"],
                    seed=args.seed + 777,
                    shift_every=args.hotspot_shift_every,
                    hotspot_size=args.hotspot_size,
                )
                local_cache = {r: set() for r in rsus}
            else:
                local_cache = build_local_cache(rows, rsus, k_cache, seed=args.seed + int(H * 1000))
                plan = make_query_plan(
                    rows=rows,
                    rsus=rsus,
                    local_cache=local_cache,
                    hit_ratio=H,
                    peer_conversion=args.peer_conversion,
                    n_queries=args.queries_per_hit,
                    seed=args.seed + 777 + int(H * 1000),
                )
            print(f"[{label}] plan size={len(plan)}")

            # Prepare MPath.
            runtime_contexts: list[RuntimeContext] | None = None
            final_local_cache = local_cache
            final_mpath: dict[str, list[str]] = {}
            final_holder_refs = 0
            if sc["mode"] == "budget_grid":
                if args.budget_epoch_size <= 0:
                    raise ValueError("--budget-epoch-size must be positive")
                print(
                    f"[{label}] dynamic control-plane: "
                    f"epoch_size={args.budget_epoch_size} hotspot_shift={args.hotspot_shift_every}"
                )
                runtime_contexts, final_local_cache, final_mpath, final_holder_refs, overhead = prepare_dynamic_contexts(
                    fabric=fabric,
                    exp_id=args.exp_id,
                    shard_id=args.shard_id,
                    scenario_id=int(sc["id"]),
                    epoch_base=epoch_base,
                    l_path=l_path,
                    k_cache=k_cache,
                    rsus=rsus,
                    plan=plan,
                    rows=rows,
                    rows_by_qh=STATE.rows_by_qh,
                    hit_ratio=H,
                    epoch_size=args.budget_epoch_size,
                )
                for row in overhead:
                    row["scenario"] = label
                    row["k_cache"] = k_cache
                    row["l_path"] = l_path
                    row["overlap_ratio"] = overlap_ratio
                    row["demand_profile"] = demand_profile
                all_fabric_overhead.extend(overhead)
                print(
                    f"[{label}] dynamic contexts={len(runtime_contexts)} "
                    f"final_mpath_entries={len(final_mpath)} holder_refs={final_holder_refs}"
                )
            elif args.no_fabric:
                # Smoke-only fallback: expose all local cache holders as MPath.
                mpath = defaultdict(list)
                for rsu in rsus:
                    for qh in local_cache[rsu]:
                        mpath[qh].append(rsu)
                mpath = dict(mpath)
                holder_refs = sum(len(v) for v in mpath.values())
                overhead = []
                final_mpath = mpath
                final_holder_refs = holder_refs
            else:
                print(f"[{label}] submitting Fabric control-plane summaries")
                assert fabric is not None
                mpath, holder_refs, overhead = prepare_mpath_via_fabric(
                    fabric=fabric,
                    exp_id=args.exp_id,
                    shard_id=args.shard_id,
                    epoch=epoch,
                    l_path=l_path,
                    rsus=rsus,
                    plan=plan,
                    local_cache=local_cache,
                    rows_by_qh=STATE.rows_by_qh,
                    hit_ratio=H,
                )
                for row in overhead:
                    row["scenario"] = label
                    row["k_cache"] = k_cache
                    row["l_path"] = l_path
                    row["overlap_ratio"] = overlap_ratio
                    row["demand_profile"] = demand_profile
                all_fabric_overhead.extend(overhead)
                print(f"[{label}] MPath entries={len(mpath)} holder_refs={holder_refs}")
                final_mpath = mpath
                final_holder_refs = holder_refs

            if runtime_contexts is None:
                STATE.set_context(final_local_cache, final_mpath)

            for method in methods:
                print(f"[{label}] replay {method}")
                if runtime_contexts is not None and method in ("samba-local", "samba-mpath"):
                    qrows = replay_method_with_contexts(
                        hit_ratio=H,
                        method=method,
                        plan=plan,
                        contexts=runtime_contexts,
                        rsu_urls=STATE.rsu_urls,
                        workers=args.workers,
                        timeout=args.client_timeout,
                        epoch_size=args.budget_epoch_size,
                    )
                else:
                    if runtime_contexts is not None:
                        STATE.set_context({r: set() for r in rsus}, {})
                    qrows = replay_method(
                        hit_ratio=H,
                        epoch=epoch,
                        method=method,
                        plan=plan,
                        rsu_urls=STATE.rsu_urls,
                        workers=args.workers,
                        timeout=args.client_timeout,
                    )

                # Convert query rows to final log schema.
                final_logs = []
                for r in qrows:
                    final_logs.append({
                        "scenario": label,
                        "k_cache": k_cache,
                        "l_path": l_path,
                        "overlap_ratio": overlap_ratio,
                        "demand_profile": demand_profile,
                        "hit_ratio": H,
                        "epoch": epoch,
                        "query_id": r.get("query_id"),
                        "target_type": r.get("target_type"),
                        "method": method,
                        "request_rsu": r.get("request_rsu"),
                        "query_hash": r.get("query_hash"),
                        "block_id": r.get("block_id"),
                        "path": r.get("path"),
                        "provider_rsu": r.get("provider_rsu"),
                        "provider_hint": r.get("provider_hint"),
                        "content_pointer": r.get("content_pointer"),
                        "local_hit": bool(r.get("local_hit")),
                        "peer_hit": bool(r.get("peer_hit")),
                        "external_fetch": bool(r.get("external_fetch")),
                        "e2e_ms": r.get("e2e_ms", 0.0),
                        "server_ms": r.get("server_ms", 0.0),
                        "peer_fetch_ms": r.get("peer_fetch_ms", 0.0),
                        "ipfs_fetch_ms": r.get("ipfs_fetch_ms", 0.0),
                        "verify_ms": r.get("verify_ms", 0.0),
                        "ok": bool(r.get("ok")),
                        "error": r.get("error", ""),
                    })
                all_query_logs.extend(final_logs)

                st = storage_stats(method, rsus, rows, final_local_cache, final_holder_refs, args.pointer_size)
                summ = summarize_query_rows(H, method, qrows, st, k_cache, l_path)
                summ["scenario"] = label
                summ["mode"] = sc["mode"]
                summ["overlap_ratio"] = overlap_ratio
                summ["demand_profile"] = demand_profile
                if sc["mode"] == "k_sweep":
                    summ["zipf_alpha"] = args.zipf_alpha
                elif sc["mode"] == "budget_grid":
                    summ["zipf_alpha"] = correlated_profile(demand_profile)["alpha"]
                else:
                    summ["zipf_alpha"] = ""
                summ["regional_prob"] = args.regional_prob if sc["mode"] == "k_sweep" else ""
                all_summaries.append(summ)
                pbreak = peer_breakdown(H, method, qrows)
                for row in pbreak:
                    row["scenario"] = label
                    row["k_cache"] = k_cache
                    row["l_path"] = l_path
                    row["overlap_ratio"] = overlap_ratio
                    row["demand_profile"] = demand_profile
                all_peer_breakdown.extend(pbreak)
                print(
                    f"[SUMMARY] {label} {method}: "
                    f"avg={summ['avg_e2e_ms']:.3f}ms p95={summ['p95_e2e_ms']:.3f}ms "
                    f"local={summ['local_hit_ratio']:.3f} peer={summ['peer_hit_ratio']:.3f} "
                    f"external={summ['external_fetch_ratio']:.3f} errors={summ['errors']}"
                )

            # Flush after each H so partial results survive long runs.
            write_csv(all_summaries, out_dir / "query_summary.csv")
            write_csv(all_query_logs, out_dir / "query_log.csv")
            write_csv(all_peer_breakdown, out_dir / "peer_breakdown.csv")
            write_csv(all_fabric_overhead, out_dir / "fabric_overhead.csv")

    finally:
        print("[SERVER] stopping RSU servers")
        for srv in servers:
            srv.stop()

    print("\n[DONE]")
    print("summary        :", out_dir / "query_summary.csv")
    print("query log      :", out_dir / "query_log.csv")
    print("peer breakdown :", out_dir / "peer_breakdown.csv")
    print("fabric overhead:", out_dir / "fabric_overhead.csv")


if __name__ == "__main__":
    main()
