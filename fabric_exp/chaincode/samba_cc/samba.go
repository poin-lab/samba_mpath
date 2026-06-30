package main

// SAMBA-MPath is organized as a ledger control plane, not as an on-chain query
// processor. See the neighboring files for the concrete roles:
//
//   - anchors.go   : DataAnchorTx integrity anchors
//   - summaries.go : epoch AccessSummaryTx evidence from RSUs
//   - epoch.go     : shard-level G score updates
//   - mpath.go     : theta_path + L_path Materialized PATH commitments
//   - stats.go     : storage accounting for baselines
//
// The RSU-local F score, payload cache, peer fetch, external fetch, and response
// verification path live in the Python RSU experiment driver.
