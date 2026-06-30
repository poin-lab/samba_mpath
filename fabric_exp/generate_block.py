#!/usr/bin/env python
"""
Generate SAMBA-MPath block payloads and Fabric chaincode-ready manifests.

No origin_rsu field is generated in this version.

Default model:
  - 2000 blocks
  - 10 traffic-state records per block
  - 1 block-level query_hash per block
  - payloads are stored as local JSON files and optionally added to IPFS

Outputs under --out-dir:
  - payloads/b000001.json ...
  - blocks_manifest.json
  - blocks_manifest.csv
  - blocks_manifest_chaincode.json
  - blocks_manifest_chaincode.csv
  - records_manifest.json
  - records_manifest.csv
  - ipfs_cid_map.csv

If --run2-alias is set:
  - blocks_manifest_chaincode_exp_fabric_run2.json
  - blocks_manifest_chaincode_exp_fabric_run2.csv
are also generated for the existing SAMBA/Fabric experiment runner path.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import string
import subprocess
import sys
from pathlib import Path
from typing import Any


TRAFFIC_TYPES = ["accident", "congestion", "obstacle", "roadwork", "hazard", "weather"]
SEVERITY_BY_TYPE = {
    "accident": (3, 5),
    "congestion": (2, 5),
    "obstacle": (2, 4),
    "roadwork": (1, 3),
    "hazard": (3, 5),
    "weather": (1, 4),
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def run_cmd(cmd: list[str], timeout: int = 120) -> str:
    result = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=timeout,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"Command failed: {' '.join(cmd)}\nSTDOUT={result.stdout}\nSTDERR={result.stderr}"
        )
    return result.stdout.strip()


def check_ipfs_daemon() -> None:
    try:
        print("[CHECK] ipfs version:", run_cmd(["ipfs", "version"], timeout=10))
        run_cmd(["ipfs", "id"], timeout=10)
        print("[OK] IPFS daemon is running")
    except Exception as e:
        print("[ERROR] IPFS daemon is not running.")
        print("Run this in another terminal: ipfs daemon")
        print(e)
        sys.exit(1)


def write_csv(rows: list[dict[str, Any]], out_path: Path) -> None:
    if not rows:
        return
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fields = list(rows[0].keys())
    with out_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def parse_rsus(raw: str) -> list[str]:
    rsus = [x.strip() for x in raw.split(",") if x.strip()]
    if not rsus:
        raise ValueError("--rsus must contain at least one RSU id")
    return rsus


def make_record(
    block_id: str,
    query_hash: str,
    seq: int,
    tx_idx: int,
    rng: random.Random,
    rsus: list[str],
) -> dict[str, Any]:
    tx_id = f"tx_{block_id}_{tx_idx:02d}"
    event_type = rng.choice(TRAFFIC_TYPES)
    sev_lo, sev_hi = SEVERITY_BY_TYPE[event_type]
    road_id = f"R{rng.randint(1, 120):03d}"

    return {
        "tx_id": tx_id,
        "tx_hash": sha256_text(f"{block_id}|{tx_id}|{query_hash}"),
        "block_id": block_id,
        "query_hash": query_hash,
        "record_index": tx_idx,
        "event_type": event_type,
        "road_id": road_id,
        "lane": rng.randint(1, 4),
        "latitude": round(35.0 + rng.random(), 6),
        "longitude": round(128.0 + rng.random(), 6),
        "speed_kmh": round(rng.uniform(5, 100), 2),
        "severity": rng.randint(sev_lo, sev_hi),
        "confidence": round(rng.uniform(0.65, 0.99), 4),
        "vehicle_count": rng.randint(1, 35),
        # This is only synthetic payload content. It is NOT used for cache/path logic.
        # No block-level origin_rsu is generated in this version.
        "producer_rsu": rng.choice(rsus),
        "timestamp": 1_700_000_000 + seq * 10 + tx_idx,
    }


def make_payload(
    exp_id: str,
    shard_id: str,
    block_id: str,
    query_hash: str,
    seq: int,
    records_per_block: int,
    target_payload_size: int,
    seed: int,
    rsus: list[str],
) -> tuple[bytes, list[dict[str, Any]]]:
    rng = random.Random(seed + seq)
    records = [
        make_record(block_id, query_hash, seq, i, rng, rsus)
        for i in range(1, records_per_block + 1)
    ]
    tx_hashes = [r["tx_hash"] for r in records]

    payload: dict[str, Any] = {
        "exp_id": exp_id,
        "shard_id": shard_id,
        "block_id": block_id,
        "query_hash": query_hash,
        "seq": seq,
        "record_count": records_per_block,
        "records": records,
        "tx_hash_root": sha256_text("|".join(tx_hashes)),
        "created_at": 1_700_000_000 + seq * 10,
    }

    body = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    current_size = len(body.encode("utf-8"))
    pad_len = max(0, target_payload_size - current_size - 20)
    if pad_len > 0:
        payload["padding"] = "".join(
            rng.choice(string.ascii_letters + string.digits) for _ in range(pad_len)
        )

    payload_bytes = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return payload_bytes, records


def metadata_size(row: dict[str, Any]) -> int:
    meta = {
        "exp_id": row["exp_id"],
        "shard_id": row["shard_id"],
        "seq": row["seq"],
        "block_id": row["block_id"],
        "query_hash": row["query_hash"],
        "record_count": row["record_count"],
        "content_hash": row["content_hash"],
        "accumulator_root": row["accumulator_root"],
        "accumulator_proof": row["accumulator_proof"],
        "header_hash": row["header_hash"],
        "shard_signature": row["shard_signature"],
        "content_pointer": row["content_pointer"],
        "content_size": row["content_size"],
        "timestamp": row["timestamp"],
    }
    return len(
        json.dumps(meta, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    )


def chaincode_row(row: dict[str, Any]) -> dict[str, Any]:
    """Return the fields expected by the slim Fabric control-plane chaincode.

    Extra analysis-only fields are intentionally excluded.
    """
    return {
        "exp_id": row["exp_id"],
        "shard_id": row["shard_id"],
        "seq": row["seq"],
        "block_id": row["block_id"],
        "query_hash": row["query_hash"],
        "content_hash": row["content_hash"],
        "accumulator_root": row["accumulator_root"],
        "accumulator_proof": row["accumulator_proof"],
        "header_hash": row["header_hash"],
        "shard_signature": row["shard_signature"],
        "content_pointer": row["content_pointer"],
        "timestamp": row["timestamp"],
        "content_size": row["content_size"],
        "metadata_size": row["metadata_size"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate SAMBA-MPath block payloads and manifests")
    parser.add_argument("--out-dir", default="./data/samba_exp_data2")
    parser.add_argument("--exp-id", default="exp_fabric_run2")
    parser.add_argument("--shard-id", default="shard1")
    parser.add_argument("--rsus", default="RSU1,RSU2,RSU3")
    parser.add_argument("--blocks", type=int, default=2000)
    parser.add_argument("--records-per-block", type=int, default=10)
    parser.add_argument("--payload-size", type=int, default=4096, help="target bytes per block payload")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--ipfs-add", action="store_true", help="add block payloads to IPFS and use ipfs://CID pointers")
    parser.add_argument("--skip-existing", action="store_true", help="reuse existing ipfs:// pointers from blocks_manifest.json when hash matches")
    parser.add_argument("--run2-alias", action="store_true", help="also write blocks_manifest_chaincode_exp_fabric_run2.* aliases")
    args = parser.parse_args()

    if args.blocks <= 0:
        raise ValueError("--blocks must be positive")
    if args.records_per_block <= 0:
        raise ValueError("--records-per-block must be positive")
    if args.payload_size <= 0:
        raise ValueError("--payload-size must be positive")

    rsus = parse_rsus(args.rsus)

    out_dir = Path(args.out_dir)
    payload_dir = out_dir / "payloads"
    payload_dir.mkdir(parents=True, exist_ok=True)

    if args.ipfs_add:
        check_ipfs_daemon()

    old_by_block: dict[str, dict[str, Any]] = {}
    old_manifest = out_dir / "blocks_manifest.json"
    if args.skip_existing and old_manifest.exists():
        try:
            old_rows = json.loads(old_manifest.read_text(encoding="utf-8"))
            old_by_block = {str(r.get("block_id")): r for r in old_rows if r.get("block_id")}
        except Exception:
            old_by_block = {}

    rows: list[dict[str, Any]] = []
    cc_rows: list[dict[str, Any]] = []
    record_rows: list[dict[str, Any]] = []
    cid_map: list[dict[str, Any]] = []

    for seq in range(1, args.blocks + 1):
        block_id = f"b{seq:06d}"
        query_hash = f"qh_{block_id}"
        payload_file = payload_dir / f"{block_id}.json"

        payload_bytes, records = make_payload(
            exp_id=args.exp_id,
            shard_id=args.shard_id,
            block_id=block_id,
            query_hash=query_hash,
            seq=seq,
            records_per_block=args.records_per_block,
            target_payload_size=args.payload_size,
            seed=args.seed,
            rsus=rsus,
        )
        payload_file.write_bytes(payload_bytes)
        content_hash = sha256_bytes(payload_bytes)
        content_size = len(payload_bytes)

        old = old_by_block.get(block_id, {})
        if args.ipfs_add:
            old_pointer = str(old.get("content_pointer", ""))
            old_hash = str(old.get("content_hash", ""))
            if args.skip_existing and old_pointer.startswith("ipfs://") and old_hash == content_hash:
                cid = old_pointer.replace("ipfs://", "", 1)
                content_pointer = old_pointer
                ipfs_status = "skipped"
            else:
                cid = run_cmd(["ipfs", "add", "-Q", str(payload_file)], timeout=120)
                content_pointer = f"ipfs://{cid}"
                ipfs_status = "added"
        else:
            cid = ""
            content_pointer = f"mock://payloads/{block_id}.json"
            ipfs_status = "mock"

        tx_hash_root = sha256_text("|".join(r["tx_hash"] for r in records))
        accumulator_root = sha256_text(
            f"acc-root|{args.exp_id}|{args.shard_id}|{block_id}|{tx_hash_root}|{content_hash}"
        )
        accumulator_proof = sha256_text(
            f"acc-proof|{args.exp_id}|{args.shard_id}|{block_id}|{tx_hash_root}|{content_hash}"
        )
        header_hash = sha256_text(
            f"header|{args.exp_id}|{args.shard_id}|{seq}|{block_id}|{accumulator_root}|{content_hash}"
        )
        shard_signature = sha256_text(f"sig|{args.shard_id}|{header_hash}")

        row: dict[str, Any] = {
            "exp_id": args.exp_id,
            "shard_id": args.shard_id,
            "seq": seq,
            "position": seq,
            "block_id": block_id,
            "query_hash": query_hash,
            "state": "lightweight",
            "record_count": args.records_per_block,
            "tx_hash_root": tx_hash_root,
            "header_hash": header_hash,
            "shard_signature": shard_signature,
            "accumulator_root": accumulator_root,
            "accumulator_proof": accumulator_proof,
            "content_hash": content_hash,
            "content_pointer": content_pointer,
            "content_size": content_size,
            "metadata_size": 0,
            "timestamp": 1_700_000_000 + seq * 10,
            "payload_file": str(payload_file),
        }
        row["metadata_size"] = metadata_size(row)

        rows.append(row)
        cc_rows.append(chaincode_row(row))

        for rec in records:
            record_rows.append(
                {
                    "exp_id": args.exp_id,
                    "shard_id": args.shard_id,
                    "block_id": block_id,
                    "query_hash": query_hash,
                    "tx_id": rec["tx_id"],
                    "tx_hash": rec["tx_hash"],
                    "record_index": rec["record_index"],
                    "event_type": rec["event_type"],
                    "road_id": rec["road_id"],
                    "producer_rsu": rec["producer_rsu"],
                    "timestamp": rec["timestamp"],
                }
            )

        cid_map.append(
            {
                "block_id": block_id,
                "query_hash": query_hash,
                "payload_file": str(payload_file),
                "cid": cid,
                "content_pointer": content_pointer,
                "content_hash": content_hash,
                "content_size": content_size,
                "record_count": args.records_per_block,
                "status": ipfs_status,
            }
        )

        if seq % 100 == 0 or seq == args.blocks:
            print(f"[OK] generated {seq}/{args.blocks} blocks | records={seq * args.records_per_block}")

    # Main outputs
    (out_dir / "blocks_manifest.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (out_dir / "blocks_manifest_chaincode.json").write_text(
        json.dumps(cc_rows, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (out_dir / "records_manifest.json").write_text(
        json.dumps(record_rows, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    write_csv(rows, out_dir / "blocks_manifest.csv")
    write_csv(cc_rows, out_dir / "blocks_manifest_chaincode.csv")
    write_csv(record_rows, out_dir / "records_manifest.csv")
    write_csv(cid_map, out_dir / "ipfs_cid_map.csv")

    # Existing runner aliases
    if args.run2_alias:
        (out_dir / "blocks_manifest_chaincode_exp_fabric_run2.json").write_text(
            json.dumps(cc_rows, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        write_csv(cc_rows, out_dir / "blocks_manifest_chaincode_exp_fabric_run2.csv")

    print("\n[DONE]")
    print(f"blocks               : {args.blocks}")
    print(f"records per block    : {args.records_per_block}")
    print(f"total records        : {args.blocks * args.records_per_block}")
    print(f"RSUs                 : {','.join(rsus)}")
    print(f"block manifest       : {out_dir / 'blocks_manifest.json'}")
    print(f"chaincode manifest   : {out_dir / 'blocks_manifest_chaincode.json'}")
    if args.run2_alias:
        print(f"run2 alias           : {out_dir / 'blocks_manifest_chaincode_exp_fabric_run2.json'}")
    print(f"records manifest     : {out_dir / 'records_manifest.json'}")
    print(f"payload dir          : {payload_dir}")


if __name__ == "__main__":
    main()
