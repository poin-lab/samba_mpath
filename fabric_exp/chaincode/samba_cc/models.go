package main

type ExperimentConfig struct {
	ExpID       string   `json:"exp_id"`
	ShardID     string   `json:"shard_id"`
	Lambda      float64  `json:"lambda"`
	ThetaPath   float64  `json:"theta_path"`
	RSUIDs      []string `json:"rsu_ids"`
	CacheBudget int64    `json:"cache_budget"`
	PathBudget  int64    `json:"path_budget"`
}

type DataAnchorTx struct {
	ExpID            string `json:"exp_id"`
	ShardID          string `json:"shard_id"`
	Seq              int64  `json:"seq"`
	BlockID          string `json:"block_id"`
	QueryHash        string `json:"query_hash"`
	ContentHash      string `json:"content_hash"`
	AccumulatorRoot  string `json:"accumulator_root"`
	AccumulatorProof string `json:"accumulator_proof"`
	HeaderHash       string `json:"header_hash"`
	ShardSignature   string `json:"shard_signature"`
	ContentPointer   string `json:"content_pointer"`
	Timestamp        int64  `json:"timestamp"`
	ContentSize      int64  `json:"content_size"`
	MetadataSize     int64  `json:"metadata_size"`
}

type QueryIndexEntry struct {
	BlockID string `json:"block_id"`
}

type AccessCount struct {
	QueryHash string `json:"query_hash"`
	Count     int64  `json:"count"`
}

type HolderAdvert struct {
	QueryHash string `json:"query_hash"`
	BlockID   string `json:"block_id"`
	Position  int64  `json:"position"`
}

type AccessSummaryTx struct {
	ExpID        string         `json:"exp_id"`
	ShardID      string         `json:"shard_id"`
	Epoch        int64          `json:"epoch"`
	RSUID        string         `json:"rsu_id"`
	Counts       []AccessCount  `json:"counts"`
	Holders      []HolderAdvert `json:"holders"`
	HolderDigest string         `json:"holder_digest"`
	Signature    string         `json:"signature"`
}

type GScore struct {
	ExpID     string  `json:"exp_id"`
	ShardID   string  `json:"shard_id"`
	QueryHash string  `json:"query_hash"`
	BlockID   string  `json:"block_id"`
	G         float64 `json:"g"`
	Epoch     int64   `json:"epoch"`
}

type HolderRecord struct {
	RSUID     string `json:"rsu_id"`
	QueryHash string `json:"query_hash"`
	BlockID   string `json:"block_id"`
	Position  int64  `json:"position"`
}

type EpochState struct {
	ExpID        string `json:"exp_id"`
	ShardID      string `json:"shard_id"`
	Epoch        int64  `json:"epoch"`
	SummaryRoot  string `json:"summary_root"`
	SummaryCount int64  `json:"summary_count"`
	Finalized    bool   `json:"finalized"`
}

type MPathViewEntry struct {
	QueryHash string         `json:"query_hash"`
	BlockID   string         `json:"block_id"`
	G         float64        `json:"g"`
	Holders   []HolderRecord `json:"holders"`
}

type MPathSnapshot struct {
	ExpID      string           `json:"exp_id"`
	ShardID    string           `json:"shard_id"`
	Epoch      int64            `json:"epoch"`
	ThetaPath  float64          `json:"theta_path"`
	PathBudget int64            `json:"path_budget"`
	EntryCount int64            `json:"entry_count"`
	HolderRefs int64            `json:"holder_refs"`
	MPathRoot  string           `json:"mpath_root"`
	Entries    []MPathViewEntry `json:"entries"`
}

type HotnessTopK struct {
	ExpID   string   `json:"exp_id"`
	Limit   int64    `json:"limit"`
	Entries []GScore `json:"entries"`
}
