package main

import (
	"encoding/json"
	"fmt"
	"sort"
	"strconv"
	"strings"

	"github.com/hyperledger/fabric-contract-api-go/contractapi"
)

func (s *SmartContract) InitExperiment(ctx contractapi.TransactionContextInterface, configJSON string) error {
	var cfg ExperimentConfig
	if err := json.Unmarshal([]byte(configJSON), &cfg); err != nil {
		return fmt.Errorf("bad configJSON: %v", err)
	}
	if cfg.ExpID == "" || cfg.ShardID == "" {
		return fmt.Errorf("exp_id and shard_id are required")
	}
	if cfg.Lambda <= 0 || cfg.Lambda >= 1 {
		return fmt.Errorf("lambda must be in (0,1)")
	}
	if cfg.ThetaPath < 0 || cfg.CacheBudget < 0 || cfg.PathBudget < 0 {
		return fmt.Errorf("theta_path and budgets must be non-negative")
	}
	return putJSON(ctx, configKey(cfg.ExpID), &cfg)
}

func getConfig(ctx contractapi.TransactionContextInterface, expID string) (*ExperimentConfig, error) {
	var cfg ExperimentConfig
	found, err := getJSON(ctx, configKey(expID), &cfg)
	if err != nil {
		return nil, err
	}
	if !found {
		return nil, fmt.Errorf("experiment config not found: %s", expID)
	}
	return &cfg, nil
}

func (s *SmartContract) BatchRegisterDataAnchors(ctx contractapi.TransactionContextInterface, anchorsJSON string) error {
	var anchors []DataAnchorTx
	if err := json.Unmarshal([]byte(anchorsJSON), &anchors); err != nil {
		return fmt.Errorf("bad anchorsJSON: %v", err)
	}
	for i, a := range anchors {
		cfg, err := getConfig(ctx, a.ExpID)
		if err != nil {
			return fmt.Errorf("anchor[%d]: %v", i, err)
		}
		if a.ShardID == "" {
			a.ShardID = cfg.ShardID
		}
		if a.ShardID != cfg.ShardID || a.BlockID == "" || a.QueryHash == "" ||
			a.ContentHash == "" || a.AccumulatorRoot == "" || a.HeaderHash == "" || a.Seq <= 0 {
			return fmt.Errorf("anchor[%d]: invalid DataAnchorTx", i)
		}
		if err := putJSON(ctx, anchorKey(a.ExpID, a.BlockID), &a); err != nil {
			return err
		}
		if err := putJSON(ctx, queryKey(a.ExpID, a.QueryHash), &QueryIndexEntry{BlockID: a.BlockID}); err != nil {
			return err
		}
	}
	return nil
}

func (s *SmartContract) SubmitAccessSummaryTx(ctx contractapi.TransactionContextInterface, summaryJSON string) error {
	var tx AccessSummaryTx
	if err := json.Unmarshal([]byte(summaryJSON), &tx); err != nil {
		return fmt.Errorf("bad summaryJSON: %v", err)
	}
	return submitAccessSummary(ctx, &tx)
}

func (s *SmartContract) BatchSubmitAccessSummaryTx(ctx contractapi.TransactionContextInterface, summariesJSON string) error {
	var txs []AccessSummaryTx
	if err := json.Unmarshal([]byte(summariesJSON), &txs); err != nil {
		return fmt.Errorf("bad summariesJSON: %v", err)
	}
	if len(txs) == 0 {
		return fmt.Errorf("empty summaries")
	}
	for i := range txs {
		if err := submitAccessSummary(ctx, &txs[i]); err != nil {
			return fmt.Errorf("summary[%d]: %v", i, err)
		}
	}
	return nil
}

func submitAccessSummary(ctx contractapi.TransactionContextInterface, tx *AccessSummaryTx) error {
	cfg, err := getConfig(ctx, tx.ExpID)
	if err != nil {
		return err
	}
	if tx.ShardID == "" {
		tx.ShardID = cfg.ShardID
	}
	if tx.ShardID != cfg.ShardID || tx.Epoch <= 0 || tx.RSUID == "" || !configuredRSU(cfg, tx.RSUID) {
		return fmt.Errorf("invalid AccessSummaryTx header")
	}
	var est EpochState
	if found, err := getJSON(ctx, epochKey(tx.ExpID, tx.Epoch), &est); err != nil {
		return err
	} else if found && est.Finalized {
		return fmt.Errorf("epoch already finalized")
	}
	if cfg.CacheBudget > 0 && int64(len(tx.Holders)) > cfg.CacheBudget {
		return fmt.Errorf("holders exceed cache_budget")
	}
	if err := validateCountsAndHolders(ctx, tx); err != nil {
		return err
	}
	digest := holderDigest(tx.Holders)
	if tx.HolderDigest == "" {
		tx.HolderDigest = digest
	} else if tx.HolderDigest != digest {
		return fmt.Errorf("holder_digest mismatch")
	}
	if err := putJSON(ctx, summaryKey(tx.ExpID, tx.Epoch, tx.RSUID), tx); err != nil {
		return err
	}
	if err := deletePrefix(ctx, holderRSUPrefix(tx.ExpID, tx.Epoch, tx.RSUID)); err != nil {
		return err
	}
	for _, h := range tx.Holders {
		rec := HolderRecord{RSUID: tx.RSUID, QueryHash: h.QueryHash, BlockID: h.BlockID, Position: h.Position}
		if err := putJSON(ctx, holderKey(tx.ExpID, tx.Epoch, tx.RSUID, h.QueryHash), &rec); err != nil {
			return err
		}
	}
	return nil
}

func validateCountsAndHolders(ctx contractapi.TransactionContextInterface, tx *AccessSummaryTx) error {
	seen := map[string]bool{}
	for _, c := range tx.Counts {
		if c.QueryHash == "" || c.Count <= 0 || seen[c.QueryHash] {
			return fmt.Errorf("invalid counts")
		}
		seen[c.QueryHash] = true
		if _, err := blockIDForQuery(ctx, tx.ExpID, c.QueryHash); err != nil {
			return err
		}
	}
	seen = map[string]bool{}
	for _, h := range tx.Holders {
		bid, err := blockIDForQuery(ctx, tx.ExpID, h.QueryHash)
		if h.QueryHash == "" || h.BlockID == "" || seen[h.QueryHash] || err != nil || bid != h.BlockID {
			return fmt.Errorf("invalid holders")
		}
		seen[h.QueryHash] = true
	}
	return nil
}

func (s *SmartContract) FinalizeShardEpoch(ctx contractapi.TransactionContextInterface, expID, epochRaw, pathBudgetRaw string) error {
	epoch, err := parseI64("epoch", epochRaw)
	if err != nil {
		return err
	}
	cfg, err := getConfig(ctx, expID)
	if err != nil {
		return err
	}
	pathBudget, err := parseI64Default("pathBudget", pathBudgetRaw, cfg.PathBudget)
	if err != nil || pathBudget < 0 {
		return fmt.Errorf("invalid pathBudget")
	}
	var est EpochState
	if found, err := getJSON(ctx, epochKey(expID, epoch), &est); err != nil {
		return err
	} else if found && est.Finalized {
		return nil
	}
	summaries, err := loadSummaries(ctx, expID, epoch)
	if err != nil {
		return err
	}
	if len(summaries) == 0 {
		return fmt.Errorf("no access summaries")
	}
	sort.Slice(summaries, func(i, j int) bool { return summaries[i].RSUID < summaries[j].RSUID })
	if err := decayG(ctx, expID, cfg.Lambda, epoch); err != nil {
		return err
	}
	agg := map[string]float64{}
	blockByQ := map[string]string{}
	for _, sum := range summaries {
		for _, c := range sum.Counts {
			bid, err := blockIDForQuery(ctx, expID, c.QueryHash)
			if err != nil {
				return err
			}
			agg[c.QueryHash] += float64(c.Count)
			blockByQ[c.QueryHash] = bid
		}
	}
	for qh, inc := range agg {
		if err := addG(ctx, expID, cfg.ShardID, qh, blockByQ[qh], inc, epoch); err != nil {
			return err
		}
	}
	root := summaryRoot(summaries)
	est = EpochState{ExpID: expID, ShardID: cfg.ShardID, Epoch: epoch, SummaryRoot: root, SummaryCount: int64(len(summaries)), Finalized: true}
	return putJSON(ctx, epochKey(expID, epoch), &est)
}

func (s *SmartContract) GetMPathSnapshot(ctx contractapi.TransactionContextInterface, expID, epochRaw, pathBudgetRaw string) (*MPathSnapshot, error) {
	epoch, err := parseI64("epoch", epochRaw)
	if err != nil {
		return nil, err
	}
	cfg, err := getConfig(ctx, expID)
	if err != nil {
		return nil, err
	}
	pathBudget, err := parseI64Default("pathBudget", pathBudgetRaw, cfg.PathBudget)
	if err != nil || pathBudget < 0 {
		return nil, fmt.Errorf("invalid pathBudget")
	}
	var est EpochState
	if found, err := getJSON(ctx, epochKey(expID, epoch), &est); err != nil {
		return nil, err
	} else if !found || !est.Finalized {
		return nil, fmt.Errorf("epoch is not finalized")
	}
	return computeMPath(ctx, expID, cfg.ShardID, epoch, cfg.ThetaPath, pathBudget)
}

func (s *SmartContract) GetGTopK(ctx contractapi.TransactionContextInterface, expID, limitRaw string) (*HotnessTopK, error) {
	limit, err := parseI64Default("limit", limitRaw, 20)
	if err != nil {
		return nil, err
	}
	all, err := loadG(ctx, expID)
	if err != nil {
		return nil, err
	}
	if limit >= 0 && int64(len(all)) > limit {
		all = all[:limit]
	}
	return &HotnessTopK{ExpID: expID, Limit: limit, Entries: all}, nil
}

func (s *SmartContract) GetExperimentCounters(ctx contractapi.TransactionContextInterface, expID string) (map[string]int64, error) {
	anchors, _ := countPrefix(ctx, anchorPrefix(expID))
	summaries, _ := countPrefix(ctx, summaryAllPrefix(expID))
	holders, _ := countPrefix(ctx, holderAllPrefix(expID))
	g, _ := countPrefix(ctx, gPrefix(expID))
	epochs, _ := countPrefix(ctx, epochPrefix(expID))
	return map[string]int64{
		"anchors":   anchors,
		"summaries": summaries,
		"holders":   holders,
		"g_scores":  g,
		"epochs":    epochs,
	}, nil
}

func (s *SmartContract) ResetExperiment(ctx contractapi.TransactionContextInterface, expID string) error {
	for _, p := range []string{anchorPrefix(expID), queryPrefix(expID), summaryAllPrefix(expID), holderAllPrefix(expID), gPrefix(expID), epochPrefix(expID)} {
		if err := deletePrefix(ctx, p); err != nil {
			return err
		}
	}
	_ = ctx.GetStub().DelState(configKey(expID))
	return nil
}

func blockIDForQuery(ctx contractapi.TransactionContextInterface, expID, queryHash string) (string, error) {
	var q QueryIndexEntry
	found, err := getJSON(ctx, queryKey(expID, queryHash), &q)
	if err != nil {
		return "", err
	}
	if !found || q.BlockID == "" {
		return "", fmt.Errorf("query not anchored: %s", queryHash)
	}
	return q.BlockID, nil
}

func holderDigest(holders []HolderAdvert) string {
	cp := append([]HolderAdvert(nil), holders...)
	sort.Slice(cp, func(i, j int) bool {
		if cp[i].QueryHash == cp[j].QueryHash {
			return cp[i].BlockID < cp[j].BlockID
		}
		return cp[i].QueryHash < cp[j].QueryHash
	})
	var sb strings.Builder
	for _, h := range cp {
		sb.WriteString(h.QueryHash + "|" + h.BlockID + "|" + strconv.FormatInt(h.Position, 10) + "\n")
	}
	return sha256Hex(sb.String())
}

func summaryRoot(summaries []AccessSummaryTx) string {
	var sb strings.Builder
	for _, s := range summaries {
		b, _ := json.Marshal(s)
		sb.Write(b)
		sb.WriteString("\n")
	}
	return sha256Hex(sb.String())
}

func loadSummaries(ctx contractapi.TransactionContextInterface, expID string, epoch int64) ([]AccessSummaryTx, error) {
	out := []AccessSummaryTx{}
	err := scanValues(ctx, summaryPrefix(expID, epoch), func(raw []byte) error {
		var tx AccessSummaryTx
		if err := json.Unmarshal(raw, &tx); err != nil {
			return err
		}
		out = append(out, tx)
		return nil
	})
	return out, err
}

func countPrefix(ctx contractapi.TransactionContextInterface, prefix string) (int64, error) {
	var n int64
	err := scanValues(ctx, prefix, func(raw []byte) error {
		n++
		return nil
	})
	return n, err
}
