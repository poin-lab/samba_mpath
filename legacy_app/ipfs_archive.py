import hashlib
import json
import time
from typing import Any, Dict, Tuple

import requests


class IPFSArchive:
    def __init__(self, api_url: str = "http://127.0.0.1:5001"):
        self.api_url = api_url.rstrip("/")

    @staticmethod
    def canonical_json_bytes(obj: Dict[str, Any]) -> bytes:
        return json.dumps(
            obj,
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")

    @staticmethod
    def sha256_bytes(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()

    def add_json(
        self,
        obj: Dict[str, Any],
        name: str = "content.json",
    ) -> Tuple[str, str, int, float]:
        """
        IPFS에 JSON content를 저장한다.

        Returns:
            cid: IPFS CID
            content_hash: SHA-256 hash
            size_bytes: content 크기
            add_ms: IPFS add 소요 시간(ms)
        """
        data = self.canonical_json_bytes(obj)
        content_hash = self.sha256_bytes(data)

        start = time.perf_counter()
        res = requests.post(
            f"{self.api_url}/api/v0/add",
            params={"pin": "true"},
            files={"file": (name, data, "application/json")},
            timeout=30,
        )
        add_ms = (time.perf_counter() - start) * 1000.0

        res.raise_for_status()
        out = res.json()
        cid = out["Hash"]

        return cid, content_hash, len(data), add_ms

    def cat_json(self, cid: str) -> Tuple[Dict[str, Any], str, int, float]:
        """
        CID를 이용해 IPFS에서 JSON content를 가져온다.

        Returns:
            obj: JSON object
            content_hash: SHA-256 hash
            size_bytes: content 크기
            fetch_ms: IPFS fetch 소요 시간(ms)
        """
        start = time.perf_counter()
        res = requests.post(
            f"{self.api_url}/api/v0/cat",
            params={"arg": cid},
            timeout=30,
        )
        fetch_ms = (time.perf_counter() - start) * 1000.0

        res.raise_for_status()

        data = res.content
        content_hash = self.sha256_bytes(data)
        obj = json.loads(data.decode("utf-8"))

        return obj, content_hash, len(data), fetch_ms


if __name__ == "__main__":
    ipfs = IPFSArchive()

    sample = {
        "block_id": "b000001",
        "shard_id": "shard1",
        "event_type": "congestion",
        "payload": "test",
    }

    cid, content_hash, size_bytes, add_ms = ipfs.add_json(
        sample,
        name="b000001.json",
    )

    print("[ADD]")
    print("cid:", cid)
    print("content_hash:", content_hash)
    print("size_bytes:", size_bytes)
    print("add_ms:", add_ms)

    obj, fetched_hash, fetched_size, fetch_ms = ipfs.cat_json(cid)

    print("[CAT]")
    print("obj:", obj)
    print("fetched_hash:", fetched_hash)
    print("fetched_size:", fetched_size)
    print("fetch_ms:", fetch_ms)

    assert content_hash == fetched_hash
    print("[OK] IPFS add/cat + SHA-256 verification passed")