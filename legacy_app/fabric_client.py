import json
import subprocess
import time
from typing import Any, Dict, List, Tuple


ORDERER_CA = (
    "/opt/gopath/src/github.com/hyperledger/fabric/peer/"
    "crypto-config/ordererOrganizations/samba.com/orderers/"
    "orderer.samba.com/tls/ca.crt"
)

BASE_PATH = "/opt/gopath/src/github.com/hyperledger/fabric/peer"


SHARD_CONFIG = {
    "shard1": {
        "channel": "shard1channel",
        "mspid": "Shard1MSP",
        "peer": "peer0.shard1.samba.com:7051",
        "msp": f"{BASE_PATH}/crypto-config/peerOrganizations/shard1.samba.com/users/Admin@shard1.samba.com/msp",
        "tls": f"{BASE_PATH}/crypto-config/peerOrganizations/shard1.samba.com/peers/peer0.shard1.samba.com/tls/ca.crt",
    },
    # shard2는 현재 실험에서 쓰지 않아도 됨. 나중에 확장용으로만 유지.
    "shard2": {
        "channel": "shard2channel",
        "mspid": "Shard2MSP",
        "peer": "peer0.shard2.samba.com:9051",
        "msp": f"{BASE_PATH}/crypto-config/peerOrganizations/shard2.samba.com/users/Admin@shard2.samba.com/msp",
        "tls": f"{BASE_PATH}/crypto-config/peerOrganizations/shard2.samba.com/peers/peer0.shard2.samba.com/tls/ca.crt",
    },
}


class FabricClient:
    def __init__(self, chaincode_name: str = "samba_cc"):
        self.chaincode_name = chaincode_name

    def _run_peer_cmd(
        self,
        shard_id: str,
        cmd: List[str],
        timeout: int = 60,
    ) -> Tuple[str, float]:
        if shard_id not in SHARD_CONFIG:
            raise ValueError(f"unknown shard_id: {shard_id}")

        cfg = SHARD_CONFIG[shard_id]

        docker_cmd = [
            "docker",
            "exec",
            "-e", f"CORE_PEER_LOCALMSPID={cfg['mspid']}",
            "-e", f"CORE_PEER_MSPCONFIGPATH={cfg['msp']}",
            "-e", f"CORE_PEER_ADDRESS={cfg['peer']}",
            "-e", f"CORE_PEER_TLS_ROOTCERT_FILE={cfg['tls']}",
            "cli",
        ] + cmd

        start = time.perf_counter()
        result = subprocess.run(
            docker_cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        elapsed_ms = (time.perf_counter() - start) * 1000.0

        if result.returncode != 0:
            raise RuntimeError(
                f"Fabric command failed\n"
                f"CMD: {' '.join(docker_cmd)}\n"
                f"STDOUT:\n{result.stdout}\n"
                f"STDERR:\n{result.stderr}"
            )

        output = result.stdout.strip()
        if not output:
            output = result.stderr.strip()

        return output, elapsed_ms

    @staticmethod
    def _parse_json_output(out: str) -> Dict[str, Any]:
        """
        peer chaincode query 출력에서 JSON 부분만 안전하게 파싱.
        로그가 섞여도 첫 { ~ 마지막 } 사이를 JSON으로 사용.
        """
        out = out.strip()
        if not out:
            raise ValueError("empty Fabric query output")

        start = out.find("{")
        end = out.rfind("}")

        if start == -1 or end == -1 or end <= start:
            raise ValueError(f"JSON object not found in output:\n{out}")

        return json.loads(out[start:end + 1])

    def invoke(
        self,
        shard_id: str,
        args: List[str],
        timeout: int = 60,
        wait_for_event: bool = True,
    ) -> Tuple[str, float]:
        cfg = SHARD_CONFIG[shard_id]
        payload = json.dumps({"Args": args}, separators=(",", ":"))

        cmd = [
            "peer", "chaincode", "invoke",
            "-o", "orderer.samba.com:7050",
            "--tls",
            "--cafile", ORDERER_CA,
            "-C", cfg["channel"],
            "-n", self.chaincode_name,
            "--peerAddresses", cfg["peer"],
            "--tlsRootCertFiles", cfg["tls"],
            "-c", payload,
        ]

        if wait_for_event:
            cmd.extend(["--waitForEvent", "--waitForEventTimeout", "30s"])

        return self._run_peer_cmd(shard_id, cmd, timeout=timeout)

    def query(
        self,
        shard_id: str,
        args: List[str],
        timeout: int = 30,
    ) -> Tuple[str, float]:
        cfg = SHARD_CONFIG[shard_id]
        payload = json.dumps({"Args": args}, separators=(",", ":"))

        cmd = [
            "peer", "chaincode", "query",
            "-C", cfg["channel"],
            "-n", self.chaincode_name,
            "-c", payload,
        ]

        return self._run_peer_cmd(shard_id, cmd, timeout=timeout)

    # ============================================================
    # Basic SAMBA metadata functions
    # Chaincode PutBlockMeta signature:
    #   PutBlockMeta(blockID, queryHash, state, score,
    #                headerHash, accumulatorRoot, accumulatorProof,
    #                contentHash, contentPointer, contentSize, metadataSize)
    # ============================================================

    def put_block_meta(
        self,
        shard_id: str,
        block_id: str,
        query_hash: str,
        state: str,
        score: int,
        header_hash: str,
        accumulator_root: str,
        accumulator_proof: str,
        content_hash: str,
        content_pointer: str,
        content_size: int,
        metadata_size: int,
        wait_for_event: bool = True,
    ) -> Tuple[str, float]:
        return self.invoke(
            shard_id,
            [
                "PutBlockMeta",
                block_id,
                query_hash,
                state,
                str(score),
                header_hash,
                accumulator_root,
                accumulator_proof,
                content_hash,
                content_pointer,
                str(content_size),
                str(metadata_size),
            ],
            wait_for_event=wait_for_event,
        )

    def get_block_meta(
        self,
        shard_id: str,
        block_id: str,
    ) -> Tuple[Dict[str, Any], float]:
        out, ms = self.query(shard_id, ["GetBlockMeta", block_id])
        return self._parse_json_output(out), ms

    def update_score(
        self,
        shard_id: str,
        block_id: str,
        score: int,
        wait_for_event: bool = True,
    ) -> Tuple[str, float]:
        return self.invoke(
            shard_id,
            [
                "UpdateScore",
                block_id,
                str(score),
            ],
            wait_for_event=wait_for_event,
        )

    def set_block_state(
        self,
        shard_id: str,
        block_id: str,
        state: str,
        wait_for_event: bool = True,
    ) -> Tuple[str, float]:
        # 현재 체인코드의 정식 함수명은 UpdateBlockState.
        # SetBlockState alias가 있어도 이쪽으로 맞추는 게 안전함.
        return self.invoke(
            shard_id,
            ["UpdateBlockState", block_id, state],
            wait_for_event=wait_for_event,
        )

    def get_storage_stats(
        self,
        shard_id: str,
    ) -> Tuple[Dict[str, Any], float]:
        out, ms = self.query(shard_id, ["GetStorageStats"])
        return self._parse_json_output(out), ms

    # ============================================================
    # Search efficiency experiment functions
    # ============================================================

    def put_search_block(
        self,
        shard_id: str,
        exp_id: str,
        seq: int,
        block_id: str,
        query_hash: str,
        score: int,
        state: str,
        wait_for_event: bool = True,
    ) -> Tuple[str, float]:
        """
        전체 shard ledger 순차 검색용 logical block 등록.

        Chaincode:
          PutSearchBlock(expID, seq, blockID, queryHash, score, state)
        """
        return self.invoke(
            shard_id,
            [
                "PutSearchBlock",
                exp_id,
                str(seq),
                block_id,
                query_hash,
                str(score),
                state,
            ],
            wait_for_event=wait_for_event,
        )

    def put_materialized_path(
        self,
        shard_id: str,
        exp_id: str,
        position: int,
        block_id: str,
        query_hash: str,
        score: int,
        wait_for_event: bool = True,
    ) -> Tuple[str, float]:
        """
        Fi(t) 내림차순 materialized access path 등록.

        Chaincode:
          PutMaterializedPath(expID, position, blockID, queryHash, score)
        """
        return self.invoke(
            shard_id,
            [
                "PutMaterializedPath",
                exp_id,
                str(position),
                block_id,
                query_hash,
                str(score),
            ],
            wait_for_event=wait_for_event,
        )

    def search_sequential(
        self,
        shard_id: str,
        exp_id: str,
        query_hash: str,
    ) -> Tuple[Dict[str, Any], float]:
        """
        Basic sequential blockchain search.
        전체 logical shard ledger를 순차 탐색.
        """
        out, ms = self.query(
            shard_id,
            ["SearchSequential", exp_id, query_hash],
        )
        return self._parse_json_output(out), ms

    def search_materialized_path(
        self,
        shard_id: str,
        exp_id: str,
        query_hash: str,
    ) -> Tuple[Dict[str, Any], float]:
        """
        SAMBA materialized access path search.
        materialized block subset만 Fi(t) 내림차순으로 탐색.
        """
        out, ms = self.query(
            shard_id,
            ["SearchMaterializedPath", exp_id, query_hash],
        )
        return self._parse_json_output(out), ms

    def search_materialized_index(
        self,
        shard_id: str,
        exp_id: str,
        query_hash: str,
    ) -> Tuple[Dict[str, Any], float]:
        """
        SAMBA materialized index direct lookup.
        Direct lookup upper-bound baseline.
        """
        out, ms = self.query(
            shard_id,
            ["SearchMaterializedIndex", exp_id, query_hash],
        )
        return self._parse_json_output(out), ms

    def resolve_traffic_state(
        self,
        shard_id: str,
        exp_id: str,
        query_hash: str,
    ) -> Tuple[Dict[str, Any], float]:
        """
        Vehicle-facing query function.
        Chaincode logic:
          1) materialized index hit이면 Pmat
          2) 아니면 full logical ledger sequential search
          3) 찾은 block의 current metadata state 기준으로 Pmat/Plight 분기
        """
        out, ms = self.query(
            shard_id,
            ["ResolveTrafficState", exp_id, query_hash],
        )
        return self._parse_json_output(out), ms

    def get_search_stats(
        self,
        shard_id: str,
        exp_id: str,
    ) -> Tuple[Dict[str, Any], float]:
        out, ms = self.query(
            shard_id,
            ["GetSearchStats", exp_id],
        )
        return self._parse_json_output(out), ms

    # ============================================================
    # Experiment reset helpers
    # ============================================================

    def clear_materialized_path(
        self,
        shard_id: str,
        exp_id: str,
        wait_for_event: bool = True,
    ) -> Tuple[str, float]:
        return self.invoke(
            shard_id,
            ["ClearMaterializedPath", exp_id],
            wait_for_event=wait_for_event,
        )

    def clear_search_ledger(
        self,
        shard_id: str,
        exp_id: str,
        wait_for_event: bool = True,
    ) -> Tuple[str, float]:
        return self.invoke(
            shard_id,
            ["ClearSearchLedger", exp_id],
            wait_for_event=wait_for_event,
        )

    def reset_experiment(
        self,
        shard_id: str,
        exp_id: str,
        wait_for_event: bool = True,
    ) -> Tuple[str, float]:
        return self.invoke(
            shard_id,
            ["ResetExperiment", exp_id],
            wait_for_event=wait_for_event,
        )


if __name__ == "__main__":
    fc = FabricClient()

    exp_id = f"exp_py_test_{int(time.time())}"
    print("[TEST] exp_id:", exp_id)

    # 혹시 같은 exp_id가 있으면 초기화. 새 time 기반 exp_id라 보통 없어야 함.
    print("[TEST] GetSearchStats before")
    stats, ms = fc.get_search_stats("shard1", exp_id)
    print("ms:", ms)
    print(json.dumps(stats, indent=2, ensure_ascii=False))

    print("[TEST] PutSearchBlock")
    fc.put_search_block("shard1", exp_id, 1, "b001", "h001", 9000, "materialized")
    fc.put_search_block("shard1", exp_id, 2, "b002", "h002", 8000, "materialized")
    fc.put_search_block("shard1", exp_id, 3, "b003", "h003", 1000, "lightweight")
    fc.put_search_block("shard1", exp_id, 4, "b004", "h004", 7000, "materialized")
    fc.put_search_block("shard1", exp_id, 5, "b005", "h005", 3000, "lightweight")

    print("[TEST] PutBlockMeta")
    # 메타는 block_id 기준 global state임. SearchSequential이 찾은 뒤 이 state를 확인함.
    for block_id, query_hash, score, state in [
        ("b001", "h001", 9000, "materialized"),
        ("b002", "h002", 8000, "materialized"),
        ("b003", "h003", 1000, "lightweight"),
        ("b004", "h004", 7000, "materialized"),
        ("b005", "h005", 3000, "lightweight"),
    ]:
        out, put_ms = fc.put_block_meta(
            shard_id="shard1",
            block_id=block_id,
            query_hash=query_hash,
            state=state,
            score=score,
            header_hash=f"header_{block_id}",
            accumulator_root=f"root_{block_id}",
            accumulator_proof=f"proof_{block_id}",
            content_hash=f"content_hash_{block_id}",
            content_pointer=f"ledger_payload_{block_id}",
            content_size=4096,
            metadata_size=576,
            wait_for_event=True,
        )
        print(block_id, "put_meta_ms:", put_ms)

    print("[TEST] PutMaterializedPath")
    fc.put_materialized_path("shard1", exp_id, 1, "b001", "h001", 9000)
    fc.put_materialized_path("shard1", exp_id, 2, "b002", "h002", 8000)
    fc.put_materialized_path("shard1", exp_id, 3, "b004", "h004", 7000)

    print("[TEST] SearchSequential h004")
    res, ms = fc.search_sequential("shard1", exp_id, "h004")
    print("ms:", ms)
    print(json.dumps(res, indent=2, ensure_ascii=False))

    print("[TEST] SearchMaterializedPath h004")
    res, ms = fc.search_materialized_path("shard1", exp_id, "h004")
    print("ms:", ms)
    print(json.dumps(res, indent=2, ensure_ascii=False))

    print("[TEST] SearchMaterializedIndex h004")
    res, ms = fc.search_materialized_index("shard1", exp_id, "h004")
    print("ms:", ms)
    print(json.dumps(res, indent=2, ensure_ascii=False))

    print("[TEST] ResolveTrafficState h004")
    res, ms = fc.resolve_traffic_state("shard1", exp_id, "h004")
    print("ms:", ms)
    print(json.dumps(res, indent=2, ensure_ascii=False))

    print("[TEST] ResolveTrafficState h003 lightweight")
    res, ms = fc.resolve_traffic_state("shard1", exp_id, "h003")
    print("ms:", ms)
    print(json.dumps(res, indent=2, ensure_ascii=False))

    print("[TEST] GetSearchStats")
    stats, ms = fc.get_search_stats("shard1", exp_id)
    print("ms:", ms)
    print(json.dumps(stats, indent=2, ensure_ascii=False))

    print("[TEST] GetStorageStats")
    stats, ms = fc.get_storage_stats("shard1")
    print("ms:", ms)
    print(json.dumps(stats, indent=2, ensure_ascii=False))
