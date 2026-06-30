#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import subprocess
import time
from pathlib import Path
from typing import Any


def run_cmd(cmd: list[str], timeout: int = 300) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=timeout,
    )


def peer_invoke(fn: str, fn_args: list[Any], args: argparse.Namespace, timeout: int = 300) -> str:
    payload = json.dumps({"Args": [fn] + [str(a) for a in fn_args]}, separators=(",", ":"), ensure_ascii=False)
    cmd = [
        "peer", "chaincode", "invoke",
        "-o", args.orderer,
        "--ordererTLSHostnameOverride", args.orderer_hostname,
        "-C", args.channel,
        "-n", args.chaincode,
        "-c", payload,
        "--tls",
        "--cafile", args.orderer_ca,
    ]
    if args.wait_for_event:
        cmd += ["--waitForEvent", "--waitForEventTimeout", args.wait_for_event_timeout]
    r = run_cmd(cmd, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(
            f"invoke {fn} failed\nCMD={' '.join(cmd)}\nSTDOUT={r.stdout}\nSTDERR={r.stderr}"
        )
    return r.stdout.strip()


def peer_query(fn: str, fn_args: list[Any], args: argparse.Namespace, timeout: int = 120) -> Any:
    payload = json.dumps({"Args": [fn] + [str(a) for a in fn_args]}, separators=(",", ":"), ensure_ascii=False)
    cmd = ["peer", "chaincode", "query", "-C", args.channel, "-n", args.chaincode, "-c", payload]
    r = run_cmd(cmd, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(
            f"query {fn} failed\nCMD={' '.join(cmd)}\nSTDOUT={r.stdout}\nSTDERR={r.stderr}"
        )
    out = r.stdout.strip()
    try:
        return json.loads(out)
    except Exception:
        return out


def chunks(xs: list[dict[str, Any]], n: int):
    for i in range(0, len(xs), n):
        yield i, xs[i:i+n]


def normalize_anchor(row: dict[str, Any]) -> dict[str, Any]:
    # Keep only fields the SAMBA-MPath control-plane chaincode needs.
    # Extra fields are ignored by Go json.Unmarshal, but trimming avoids oversized CLI args.
    keys = [
        "exp_id", "shard_id", "seq", "block_id", "query_hash",
        "content_hash", "accumulator_root", "accumulator_proof",
        "header_hash", "shard_signature", "content_pointer", "timestamp",
        "content_size", "metadata_size",
    ]
    return {k: row[k] for k in keys if k in row}


def main() -> None:
    p = argparse.ArgumentParser(description="Register SAMBA-MPath DataAnchorTx rows into Fabric chaincode")
    p.add_argument("--manifest", default="./data/samba_exp_data2/blocks_manifest_chaincode_exp_fabric_run2.json")
    p.add_argument("--exp-id", default="exp_fabric_run2")
    p.add_argument("--shard-id", default="shard1")
    p.add_argument("--rsus", default="RSU1,RSU2,RSU3")
    p.add_argument("--lambda-g", type=float, default=0.8)
    p.add_argument("--theta-path", type=float, default=1.0)
    p.add_argument("--cache-budget", type=int, default=50)
    p.add_argument("--path-budget", type=int, default=200)
    p.add_argument("--batch-size", type=int, default=50)
    p.add_argument("--sleep", type=float, default=0.2)
    p.add_argument("--timeout", type=int, default=300)

    p.add_argument("--reset", action="store_true")
    p.add_argument("--init", action="store_true")
    p.add_argument("--register", action="store_true")
    p.add_argument("--check", action="store_true")
    p.add_argument("--all", action="store_true", help="run reset + init + register + check")

    p.add_argument("--channel", default="shard1channel")
    p.add_argument("--chaincode", default="samba")
    p.add_argument("--orderer", default="localhost:7050")
    p.add_argument("--orderer-hostname", default="orderer.samba.com")
    p.add_argument("--orderer-ca", default="./crypto-config/ordererOrganizations/samba.com/orderers/orderer.samba.com/tls/ca.crt")
    p.add_argument("--wait-for-event", action="store_true")
    p.add_argument("--wait-for-event-timeout", default="120s")
    args = p.parse_args()

    if args.all:
        args.reset = args.init = args.register = args.check = True

    manifest_path = Path(args.manifest)
    rows = json.loads(manifest_path.read_text(encoding="utf-8"))
    anchors = [normalize_anchor(r) for r in rows]
    rsus = [r.strip() for r in args.rsus.split(",") if r.strip()]

    print(f"[INFO] manifest={manifest_path}")
    print(f"[INFO] anchors={len(anchors)} exp_id={args.exp_id} shard_id={args.shard_id}")
    print(f"[INFO] channel={args.channel} chaincode={args.chaincode}")

    if args.reset:
        print("[FABRIC] ResetExperiment")
        try:
            print(peer_invoke("ResetExperiment", [args.exp_id], args, timeout=args.timeout))
        except Exception as e:
            print(f"[WARN] ResetExperiment failed/ignored: {e}")
        time.sleep(args.sleep)

    if args.init:
        cfg = {
            "exp_id": args.exp_id,
            "shard_id": args.shard_id,
            "lambda": args.lambda_g,
            "theta_path": args.theta_path,
            "rsu_ids": rsus,
            "cache_budget": args.cache_budget,
            "path_budget": args.path_budget,
        }
        print("[FABRIC] InitExperiment")
        print(peer_invoke("InitExperiment", [json.dumps(cfg, separators=(",", ":"))], args, timeout=args.timeout))
        time.sleep(args.sleep)

    if args.register:
        total = len(anchors)
        for start, batch in chunks(anchors, args.batch_size):
            end = start + len(batch)
            batch_json = json.dumps(batch, separators=(",", ":"), ensure_ascii=False)
            print(f"[FABRIC] BatchRegisterDataAnchors {start+1}~{end}/{total}")
            peer_invoke("BatchRegisterDataAnchors", [batch_json], args, timeout=args.timeout)
            if args.sleep > 0:
                time.sleep(args.sleep)

    if args.check:
        print("[FABRIC] GetExperimentCounters")
        counters = peer_query("GetExperimentCounters", [args.exp_id], args)
        print(json.dumps(counters, indent=2, ensure_ascii=False))

        # Optional small query to ensure qidx/anchor states are usable.
        first = anchors[0]
        print("[FABRIC] GetGTopK before summaries")
        try:
            topk = peer_query("GetGTopK", [args.exp_id, "5"], args)
            print(json.dumps(topk, indent=2, ensure_ascii=False))
        except Exception as e:
            print(f"[WARN] GetGTopK check failed: {e}")

        print(f"[DONE] registered target anchors={len(anchors)} first={first.get('block_id')} {first.get('query_hash')}")


if __name__ == "__main__":
    main()
