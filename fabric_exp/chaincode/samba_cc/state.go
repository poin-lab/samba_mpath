package main

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"strconv"
	"strings"

	"github.com/hyperledger/fabric-contract-api-go/contractapi"
)

func parseI64(name, raw string) (int64, error) {
	v, err := strconv.ParseInt(strings.TrimSpace(raw), 10, 64)
	if err != nil {
		return 0, fmt.Errorf("invalid %s %q: %v", name, raw, err)
	}
	return v, nil
}

func parseI64Default(name, raw string, def int64) (int64, error) {
	if strings.TrimSpace(raw) == "" {
		return def, nil
	}
	return parseI64(name, raw)
}

func putJSON(ctx contractapi.TransactionContextInterface, key string, value interface{}) error {
	b, err := json.Marshal(value)
	if err != nil {
		return err
	}
	return ctx.GetStub().PutState(key, b)
}

func getJSON(ctx contractapi.TransactionContextInterface, key string, out interface{}) (bool, error) {
	b, err := ctx.GetStub().GetState(key)
	if err != nil || b == nil {
		return b != nil, err
	}
	return true, json.Unmarshal(b, out)
}

func scanValues(ctx contractapi.TransactionContextInterface, prefix string, decode func([]byte) error) error {
	iter, err := ctx.GetStub().GetStateByRange(prefix, prefixEnd(prefix))
	if err != nil {
		return err
	}
	defer iter.Close()
	for iter.HasNext() {
		kv, err := iter.Next()
		if err != nil {
			return err
		}
		if err := decode(kv.Value); err != nil {
			return err
		}
	}
	return nil
}

func deletePrefix(ctx contractapi.TransactionContextInterface, prefix string) error {
	iter, err := ctx.GetStub().GetStateByRange(prefix, prefixEnd(prefix))
	if err != nil {
		return err
	}
	defer iter.Close()
	for iter.HasNext() {
		kv, err := iter.Next()
		if err != nil {
			return err
		}
		if err := ctx.GetStub().DelState(kv.Key); err != nil {
			return err
		}
	}
	return nil
}

func sha256Hex(raw string) string {
	d := sha256.Sum256([]byte(raw))
	return hex.EncodeToString(d[:])
}

func configuredRSU(cfg *ExperimentConfig, rsuID string) bool {
	if len(cfg.RSUIDs) == 0 {
		return true
	}
	for _, id := range cfg.RSUIDs {
		if id == rsuID {
			return true
		}
	}
	return false
}
