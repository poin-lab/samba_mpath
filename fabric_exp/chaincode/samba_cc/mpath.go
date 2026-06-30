package main

import (
	"encoding/json"
	"sort"
	"strconv"
	"strings"

	"github.com/hyperledger/fabric-contract-api-go/contractapi"
)

func decayG(ctx contractapi.TransactionContextInterface, expID string, lambda float64, epoch int64) error {
	all, err := loadG(ctx, expID)
	if err != nil {
		return err
	}
	for _, g := range all {
		g.G *= lambda
		g.Epoch = epoch
		if err := putJSON(ctx, gKey(expID, g.QueryHash), &g); err != nil {
			return err
		}
	}
	return nil
}

func addG(ctx contractapi.TransactionContextInterface, expID, shardID, queryHash, blockID string, inc float64, epoch int64) error {
	var g GScore
	found, err := getJSON(ctx, gKey(expID, queryHash), &g)
	if err != nil {
		return err
	}
	if !found {
		g = GScore{ExpID: expID, ShardID: shardID, QueryHash: queryHash, BlockID: blockID}
	}
	g.G += inc
	g.Epoch = epoch
	return putJSON(ctx, gKey(expID, queryHash), &g)
}

func computeMPath(ctx contractapi.TransactionContextInterface, expID, shardID string, epoch int64, thetaPath float64, pathBudget int64) (*MPathSnapshot, error) {
	holders, err := holdersByQuery(ctx, expID, epoch)
	if err != nil {
		return nil, err
	}
	gList, err := loadG(ctx, expID)
	if err != nil {
		return nil, err
	}
	entries := []MPathViewEntry{}
	for _, g := range gList {
		hs := holders[g.QueryHash]
		if len(hs) == 0 || g.G < thetaPath {
			continue
		}
		entries = append(entries, MPathViewEntry{QueryHash: g.QueryHash, BlockID: g.BlockID, G: g.G, Holders: hs})
	}
	sortEntries(entries)
	if int64(len(entries)) > pathBudget {
		entries = entries[:pathBudget]
	}
	var refs int64
	for _, e := range entries {
		refs += int64(len(e.Holders))
	}
	return &MPathSnapshot{
		ExpID: expID, ShardID: shardID, Epoch: epoch, ThetaPath: thetaPath, PathBudget: pathBudget,
		EntryCount: int64(len(entries)), HolderRefs: refs, MPathRoot: mpathRoot(entries), Entries: entries,
	}, nil
}

func loadG(ctx contractapi.TransactionContextInterface, expID string) ([]GScore, error) {
	out := []GScore{}
	err := scanValues(ctx, gPrefix(expID), func(raw []byte) error {
		var g GScore
		if err := json.Unmarshal(raw, &g); err != nil {
			return err
		}
		out = append(out, g)
		return nil
	})
	sort.Slice(out, func(i, j int) bool {
		if out[i].G == out[j].G {
			return out[i].QueryHash < out[j].QueryHash
		}
		return out[i].G > out[j].G
	})
	return out, err
}

func holdersByQuery(ctx contractapi.TransactionContextInterface, expID string, epoch int64) (map[string][]HolderRecord, error) {
	out := map[string][]HolderRecord{}
	err := scanValues(ctx, holderEpochPrefix(expID, epoch), func(raw []byte) error {
		var h HolderRecord
		if err := json.Unmarshal(raw, &h); err != nil {
			return err
		}
		out[h.QueryHash] = append(out[h.QueryHash], h)
		return nil
	})
	if err != nil {
		return nil, err
	}
	for qh := range out {
		sort.Slice(out[qh], func(i, j int) bool {
			if out[qh][i].RSUID == out[qh][j].RSUID {
				return out[qh][i].Position < out[qh][j].Position
			}
			return out[qh][i].RSUID < out[qh][j].RSUID
		})
	}
	return out, nil
}

func sortEntries(entries []MPathViewEntry) {
	sort.Slice(entries, func(i, j int) bool {
		if entries[i].G == entries[j].G {
			return entries[i].QueryHash < entries[j].QueryHash
		}
		return entries[i].G > entries[j].G
	})
}

func mpathRoot(entries []MPathViewEntry) string {
	cp := append([]MPathViewEntry(nil), entries...)
	sortEntries(cp)
	var sb strings.Builder
	for _, e := range cp {
		sb.WriteString(e.QueryHash + "|" + e.BlockID + "|" + strconv.FormatFloat(e.G, 'f', 6, 64) + "|")
		holders := append([]HolderRecord(nil), e.Holders...)
		sort.Slice(holders, func(i, j int) bool { return holders[i].RSUID < holders[j].RSUID })
		for _, h := range holders {
			b, _ := json.Marshal(h)
			sb.Write(b)
		}
		sb.WriteString("\n")
	}
	return sha256Hex(sb.String())
}
