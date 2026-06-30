package main

import "fmt"

func configKey(expID string) string { return "cfg:" + expID }
func anchorKey(expID, blockID string) string {
	return fmt.Sprintf("anchor:%s:%s", expID, blockID)
}
func queryKey(expID, queryHash string) string {
	return fmt.Sprintf("qidx:%s:%s", expID, queryHash)
}
func summaryKey(expID string, epoch int64, rsuID string) string {
	return fmt.Sprintf("summary:%s:%012d:%s", expID, epoch, rsuID)
}
func gKey(expID, queryHash string) string { return fmt.Sprintf("g:%s:%s", expID, queryHash) }
func holderKey(expID string, epoch int64, rsuID, queryHash string) string {
	return fmt.Sprintf("holder:%s:%012d:%s:%s", expID, epoch, rsuID, queryHash)
}
func epochKey(expID string, epoch int64) string {
	return fmt.Sprintf("epoch:%s:%012d", expID, epoch)
}
func prefixEnd(prefix string) string { return prefix + "\uffff" }

func anchorPrefix(expID string) string { return fmt.Sprintf("anchor:%s:", expID) }
func queryPrefix(expID string) string  { return fmt.Sprintf("qidx:%s:", expID) }
func summaryPrefix(expID string, epoch int64) string {
	return fmt.Sprintf("summary:%s:%012d:", expID, epoch)
}
func summaryAllPrefix(expID string) string { return fmt.Sprintf("summary:%s:", expID) }
func holderEpochPrefix(expID string, epoch int64) string {
	return fmt.Sprintf("holder:%s:%012d:", expID, epoch)
}
func holderAllPrefix(expID string) string { return fmt.Sprintf("holder:%s:", expID) }
func holderRSUPrefix(expID string, epoch int64, rsuID string) string {
	return fmt.Sprintf("holder:%s:%012d:%s:", expID, epoch, rsuID)
}
func gPrefix(expID string) string     { return fmt.Sprintf("g:%s:", expID) }
func epochPrefix(expID string) string { return fmt.Sprintf("epoch:%s:", expID) }
