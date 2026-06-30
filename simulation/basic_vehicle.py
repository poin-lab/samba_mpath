#!/usr/bin/env python3
"""
SAMBA Event-Driven Traffic-State Simulation (v3 — query-key aligned)
====================================================================
Main changes from v2:
  1) Vehicle request model is location/time/scope based, not block_id based.
     Req_v = <location, time_interval, scope>
     RSU canonicalizes it to r_i = <shard_id, segment_id, Δt, scope>, q_i = H(r_i).

  2) Event records are append-only ledger records.
     Event end does NOT remove the block/transaction record.
     A query means: "Was there an event record for this location/time/scope?"
     Response is found / not_found.

  3) Trigger type is metadata only.
     local_symptom, v2v_alert, route_horizon all resolve to the same canonical queryHash
     if they refer to the same segment/time/scope event record.

  4) F_i(t) updates only for found event records and controls materialized/lightweight state.
     It does not control record existence.

  5) Outputs blocks.csv with query_hash for Fabric access-path experiments.

Usage:
  python basic_vehicle_exp_querykey.py --out-dir ./results_event_samba_v3
  python basic_vehicle_exp_querykey.py --materialized-slots 12 --out-dir ./results_k12
  python basic_vehicle_exp_querykey.py --route-query-mode all --out-dir ./results_with_notfound
"""

import argparse, csv, hashlib, json, math, os, random, time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple

# ── Canonical query helpers ────────────────────────────────────────────────

DEFAULT_SCOPE = "traffic_state"


def sha256_hex(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def time_bucket(slot: int, bucket_size: int) -> int:
    return (int(slot) // int(bucket_size)) * int(bucket_size)


def make_query_key(shard_id: str, segment_id: str, bucket: int, scope: str = DEFAULT_SCOPE) -> str:
    return f"{shard_id}:{segment_id}:bucket{bucket}:{scope}"


def make_query_hash(shard_id: str, segment_id: str, bucket: int, scope: str = DEFAULT_SCOPE) -> str:
    return sha256_hex(make_query_key(shard_id, segment_id, bucket, scope))


# ── Data classes ───────────────────────────────────────────────────────────

@dataclass
class RoadSegment:
    segment_id: str; from_node: Tuple[int,int]; to_node: Tuple[int,int]
    length_m: float; base_speed_mps: float; current_speed_mps: float = 0.0
    active_event: Optional['TrafficEvent'] = None  # simulation physics / trigger only
    def __post_init__(self):
        if self.current_speed_mps == 0.0: self.current_speed_mps = self.base_speed_mps
    @property
    def base_travel_time(self): return self.length_m / self.base_speed_mps
    @property
    def current_travel_time(self): return self.length_m / max(self.current_speed_mps, 0.1)

@dataclass
class TrafficEvent:
    event_id: str; segment_id: str; event_class: str
    start_slot: int; end_slot: int; delay_impact: float
    active_block_id: str = ""
    scope: str = DEFAULT_SCOPE
    @property
    def duration(self): return self.end_slot - self.start_slot

@dataclass
class V2VAlert:
    segment_id: str; delay_score: float; timestamp: int; ttl: int = 10

@dataclass
class BlockMeta:
    # Ledger / block identity
    block_id: str; segment_id: str; shard_id: str; timestamp: int
    # Canonical search identity
    query_hash: str; query_key: str; time_bucket: int; scope: str
    # Storage/materialization state
    state: str; score: float
    # Verification metadata
    content_hash: str; header_hash: str; accumulator_root: str; accumulator_proof: str
    content_size: int = 4096; metadata_size: int = 576
    # Event record fields
    event_id: str = ""; event_type: str = ""; delay_impact: float = 0.0
    event_start_slot: int = 0; event_end_slot: int = 0
    event_status: str = "recorded"  # recorded/resolved; existence stays in ledger

@dataclass
class Vehicle:
    vehicle_id: str; current_node: Tuple[int,int]; destination: Tuple[int,int]
    route: List[str] = field(default_factory=list); route_idx: int = 0
    travel_progress: float = 0.0; arrived: bool = False; rerouted: int = 0
    query_cooldown: Dict[str,int] = field(default_factory=dict)
    suspect_scores: Dict[str,float] = field(default_factory=dict)
    alerts_sent: Set[str] = field(default_factory=set)

@dataclass
class QueryRecord:
    time_slot: int; vehicle_id: str; segment_id: str
    query_hash: str; query_key: str; scope: str; time_bucket: int
    found: bool; block_id: str; event_id: str
    trigger_type: str; path_full: str; path_light: str; path_samba: str
    latency_full: float; latency_light: float; latency_samba: float
    verified: bool = True

# ── Road Network ───────────────────────────────────────────────────────────

class GridRoadNetwork:
    def __init__(self, grid_nodes=4, seed=42):
        self.grid_nodes = grid_nodes; self.rng = random.Random(seed)
        self.segments: Dict[str, RoadSegment] = {}
        self.node_neighbors: Dict[Tuple[int,int], List[Tuple[int,int]]] = {}
        self.segment_lookup: Dict[Tuple, str] = {}
        self._build()

    def _build(self):
        n = self.grid_nodes; idx = 0
        for r in range(n):
            for c in range(n):
                self.node_neighbors[(r,c)] = []
        for r in range(n):
            for c in range(n-1):
                a,b = (r,c),(r,c+1); sid = f"S{idx:02d}"
                seg = RoadSegment(sid, a, b, self.rng.uniform(200,500), self.rng.uniform(10,25))
                self.segments[sid] = seg
                self.node_neighbors[a].append(b); self.node_neighbors[b].append(a)
                self.segment_lookup[(a,b)] = sid; self.segment_lookup[(b,a)] = sid; idx += 1
        for r in range(n-1):
            for c in range(n):
                a,b = (r,c),(r+1,c); sid = f"S{idx:02d}"
                seg = RoadSegment(sid, a, b, self.rng.uniform(200,500), self.rng.uniform(10,25))
                self.segments[sid] = seg
                self.node_neighbors[a].append(b); self.node_neighbors[b].append(a)
                self.segment_lookup[(a,b)] = sid; self.segment_lookup[(b,a)] = sid; idx += 1
        print(f"[Network] {n}x{n} grid: {len(self.segments)} segments")

    def seg_between(self, a, b): return self.segment_lookup.get((a,b))

    def adjacent_segs(self, sid):
        seg = self.segments[sid]; adj = set()
        for nd in [seg.from_node, seg.to_node]:
            for nb in self.node_neighbors[nd]:
                s = self.seg_between(nd, nb)
                if s and s != sid: adj.add(s)
        return list(adj)

    def greedy_route(self, start, end):
        route = []; cur = start; visited = {cur}
        for _ in range(self.grid_nodes**2 * 2):
            if cur == end: break
            cands = [(abs(nb[0]-end[0])+abs(nb[1]-end[1]), self.seg_between(cur,nb), nb)
                     for nb in self.node_neighbors[cur] if nb not in visited]
            if not cands:
                cands = [(abs(nb[0]-end[0])+abs(nb[1]-end[1]), self.seg_between(cur,nb), nb)
                         for nb in self.node_neighbors[cur]]
            if not cands: break
            cands.sort(); _, sid, nxt = cands[0]; route.append(sid); visited.add(nxt); cur = nxt
        return route

# ── Event Generator ────────────────────────────────────────────────────────

class EventGenerator:
    PARAMS = {
        "LH": {"dur":(12,24),"dly":(0.60,0.95)}, "SH": {"dur":(2,6),"dly":(0.55,0.90)},
        "LL": {"dur":(12,24),"dly":(0.03,0.12)}, "SL": {"dur":(2,5),"dly":(0.03,0.12)},
    }
    def __init__(self, net, cfg, seed=42):
        self.net = net; self.rng = random.Random(seed); self.cfg = cfg
        self.cnt = 0; self.active: Dict[str,TrafficEvent] = {}
        self.all: List[TrafficEvent] = []; self.cool: Dict[str,int] = {}
        self.ended_last_tick: List[TrafficEvent] = []
        self.rates = sorted([(int(s),float(r)) for s,r in (p.split(":") for p in cfg["event_rate_profile"].split(","))])
        self.cprobs = [(c,float(p)) for c,p in (x.split(":") for x in cfg["class_probs"].split(","))]

    def _rate(self, slot):
        r = self.rates[0][1]
        for s, v in self.rates:
            if slot >= s: r = v
        return r

    def _cls(self):
        r = self.rng.random(); cum = 0
        for c, p in self.cprobs:
            cum += p
            if r <= cum: return c
        return self.cprobs[-1][0]

    def tick(self, slot):
        news = []; self.ended_last_tick = []
        intv = self.cfg.get("event_interval",5)
        # End events first. The event record stays in the blockchain; only physical effect ends.
        exp = [sid for sid,ev in self.active.items() if slot >= ev.end_slot]
        for sid in exp:
            ev = self.active[sid]
            s = self.net.segments[sid]; s.current_speed_mps = s.base_speed_mps; s.active_event = None
            self.cool[sid] = slot + self.cfg.get("segment_cooldown",5)
            self.ended_last_tick.append(ev)
            del self.active[sid]
        if slot % intv != 0: return news
        rate = self._rate(slot); overlap = self.cfg.get("overlap","same")
        avail = [sid for sid in self.net.segments if sid not in self.active
                 and not (sid in self.cool and slot < self.cool[sid])]
        if overlap == "adjacent":
            avail = [sid for sid in avail if not any(a in self.active for a in self.net.adjacent_segs(sid))]
        for _ in range(self.cfg.get("max_new_events",1)):
            if not avail or self.rng.random() > rate: continue
            sid = self.rng.choice(avail); avail.remove(sid); cls = self._cls()
            p = self.PARAMS[cls]; dur = self.rng.randint(*p["dur"]); dly = self.rng.uniform(*p["dly"])
            self.cnt += 1; eid = f"E{self.cnt:05d}"; bid = f"b{self.cnt:06d}"
            ev = TrafficEvent(eid, sid, cls, slot, slot+dur, dly, bid, DEFAULT_SCOPE)
            self.active[sid] = ev; self.all.append(ev); news.append(ev)
            seg = self.net.segments[sid]; seg.current_speed_mps = seg.base_speed_mps*(1-dly); seg.active_event = ev
        return news

# ── SAMBA Scheduler / record index ─────────────────────────────────────────

class SAMBAScheduler:
    def __init__(self, lam=0.9, mat_slots=24, interval=5, bucket_size=5, shard_id="shard1"):
        self.lam = lam; self.mat_slots = mat_slots; self.interval = interval
        self.bucket_size = bucket_size; self.shard_id = shard_id
        self.scores: Dict[str,float] = {}; self.meta: Dict[str,BlockMeta] = {}
        self.mat_set: Set[str] = set()
        # simulation helper: most recent event per segment; not the semantic source of truth
        self.latest_seg_record: Dict[str,str] = {}
        self.qbuf: Dict[str,int] = {}; self.history: List[dict] = []

    def register(self, bid, sid, ev: TrafficEvent):
        bkt = time_bucket(ev.start_slot, self.bucket_size)
        qkey = make_query_key(self.shard_id, sid, bkt, ev.scope)
        qhash = sha256_hex(qkey)
        ch = hashlib.sha256(f"content:{bid}:{sid}:{ev.event_id}".encode()).hexdigest()[:32]
        hh = hashlib.sha256(f"hdr:{bid}".encode()).hexdigest()[:32]
        self.meta[bid] = BlockMeta(
            block_id=bid, segment_id=sid, shard_id=self.shard_id, timestamp=ev.start_slot,
            query_hash=qhash, query_key=qkey, time_bucket=bkt, scope=ev.scope,
            state="lightweight", score=0.0, content_hash=ch, header_hash=hh,
            accumulator_root=hashlib.sha256(f"rt:{bid}".encode()).hexdigest()[:32],
            accumulator_proof=hashlib.sha256(f"pf:{bid}".encode()).hexdigest()[:32],
            event_id=ev.event_id, event_type=ev.event_class, delay_impact=ev.delay_impact,
            event_start_slot=ev.start_slot, event_end_slot=ev.end_slot,
            event_status="recorded"
        )
        self.scores[bid] = 0.0; self.latest_seg_record[sid] = bid
        return self.meta[bid]

    def mark_resolved(self, bid: str):
        if bid in self.meta:
            self.meta[bid].event_status = "resolved"

    def query(self, bid): self.qbuf[bid] = self.qbuf.get(bid,0) + 1
    def state(self, bid): return "materialized" if bid in self.mat_set else "lightweight"

    def find_record_for_request(self, sid: str, slot: int, scope: str = DEFAULT_SCOPE, window: int = 5) -> Tuple[bool, Optional[BlockMeta], str, str, int]:
        """
        Resolve a location/time/scope request to an event record if one exists.
        Semantics: Was there a traffic-state event record for segment sid whose event interval
        overlaps [slot-window+1, slot]? If found, return the event's canonical query_hash.
        If not found, return a request-bucket query_hash for an empty-result lookup.
        """
        start = max(0, slot - window + 1); end = slot
        candidates: List[BlockMeta] = []
        for m in self.meta.values():
            if m.segment_id != sid or m.scope != scope:
                continue
            if m.event_start_slot <= end and m.event_end_slot >= start:
                candidates.append(m)
        if candidates:
            # Prefer the newest overlapping record for this segment/time query.
            candidates.sort(key=lambda m: (m.event_start_slot, m.block_id), reverse=True)
            m = candidates[0]
            return True, m, m.query_hash, m.query_key, m.time_bucket
        bkt = time_bucket(slot, self.bucket_size)
        qkey = make_query_key(self.shard_id, sid, bkt, scope)
        return False, None, sha256_hex(qkey), qkey, bkt

    def tick(self, slot):
        if slot % self.interval != 0: return
        for bid in self.scores:
            self.scores[bid] = self.lam * self.scores[bid] + self.qbuf.get(bid, 0)
        self.qbuf.clear()
        top = sorted(self.scores.items(), key=lambda x: -x[1])
        self.mat_set = {bid for bid, sc in top[:self.mat_slots] if sc > 0}
        for bid, m in self.meta.items():
            m.state = "materialized" if bid in self.mat_set else "lightweight"
            m.score = self.scores.get(bid, 0)
        snap = {bid: round(sc,2) for bid, sc in top[:10] if sc > 0}
        self.history.append({"slot": slot, "scores": snap, "materialized": list(self.mat_set)})

# ── Latency Model ──────────────────────────────────────────────────────────

class LatencyModel:
    def __init__(self, seed=42):
        self.rng = random.Random(seed)
    def _s(self, lo, hi): return self.rng.uniform(lo, hi)
    def _base(self):
        return self._s(2,5) + self._s(0.5,1.5) + self._s(0.3,1.0) + self._s(0.2,0.8)
    def full(self): return round(self._base(), 2)
    def light(self): return round(self._base() + self._s(15,50) + self._s(5,20), 2)
    def empty_lookup(self): return round(self._base(), 2)
    def samba(self, st): return self.full() if st == "materialized" else self.light()

# ── Vehicle Manager ────────────────────────────────────────────────────────

QCOOL = 5  # query cooldown slots per segment

class VehicleManager:
    def __init__(self, net, n_veh, seed=42, route_query_mode="active-only", query_window=5):
        self.net = net; self.rng = random.Random(seed)
        self.vehs: Dict[str,Vehicle] = {}; self.alerts: List[V2VAlert] = []
        self.horizon = 2; self.th_alert = 0.3; self.th_query = 0.2; self.tau = 8.0
        self.route_query_mode = route_query_mode
        self.query_window = query_window
        nodes = list(net.node_neighbors.keys())
        for i in range(n_veh):
            s = self.rng.choice(nodes); e = self.rng.choice(nodes)
            while e == s: e = self.rng.choice(nodes)
            self.vehs[f"V{i:04d}"] = Vehicle(f"V{i:04d}", s, e, route=net.greedy_route(s,e))

    def _respawn(self, v):
        nodes = list(self.net.node_neighbors.keys())
        s = self.rng.choice(nodes); e = self.rng.choice(nodes)
        while e == s: e = self.rng.choice(nodes)
        v.current_node=s; v.destination=e; v.route=self.net.greedy_route(s,e)
        v.route_idx=0; v.travel_progress=0; v.arrived=False
        v.query_cooldown.clear(); v.suspect_scores.clear(); v.alerts_sent.clear()

    def _can_q(self, v, sid, slot): return sid not in v.query_cooldown or slot >= v.query_cooldown[sid]
    def _did_q(self, v, sid, slot): v.query_cooldown[sid] = slot + QCOOL
    def _cur_seg(self, v): return v.route[v.route_idx] if not v.arrived and v.route_idx < len(v.route) else None
    def _horiz(self, v):
        if v.arrived: return []
        s = v.route_idx+1; return v.route[s:min(s+self.horizon, len(v.route))]

    def _near(self, v, tsid):
        cs = self._cur_seg(v)
        if not cs: return False
        return cs == tsid or cs in self.net.adjacent_segs(tsid)

    def tick(self, slot, sched: SAMBAScheduler, lat: LatencyModel):
        qs = []; self.alerts = [a for a in self.alerts if slot - a.timestamp < a.ttl]
        for vid, v in self.vehs.items():
            if v.arrived: self._respawn(v); continue
            if v.route_idx >= len(v.route): v.arrived = True; continue
            csid = v.route[v.route_idx]; seg = self.net.segments[csid]
            sp = seg.current_speed_mps / seg.base_speed_mps
            v.travel_progress += sp * 0.15; entered = False
            if v.travel_progress >= 1.0:
                v.travel_progress = 0; v.route_idx += 1; entered = True
                if v.route_idx >= len(v.route): v.arrived = True; continue
                ps = self.net.segments[csid]; ns = self.net.segments[v.route[v.route_idx]]
                v.current_node = ps.to_node if ps.to_node in (ns.from_node, ns.to_node) else ps.from_node
                csid = v.route[v.route_idx]; seg = self.net.segments[csid]

            # T1: Local symptom → location/time/scope query.
            if seg.active_event:
                ds = max(0, seg.current_travel_time / seg.base_travel_time - 1)
                if ds >= self.th_alert and self._can_q(v, csid, slot):
                    qs.append(self._mkq(slot, v, csid, "local_symptom", sched, lat))
                    self._did_q(v, csid, slot)
                # Alert generation is metadata/trigger only; not part of query key.
                ak = f"{vid}:{csid}:{seg.active_event.event_id}"
                if ds >= self.th_alert and ak not in v.alerts_sent:
                    v.alerts_sent.add(ak)
                    self.alerts.append(V2VAlert(csid, ds, slot))

            # Update suspect scores (nearby only)
            for al in self.alerts:
                if not self._near(v, al.segment_id): continue
                dc = math.exp(-(slot - al.timestamp) / self.tau)
                v.suspect_scores[al.segment_id] = v.suspect_scores.get(al.segment_id, 0) + al.delay_score * dc

            # T2: V2V alert → location/time/scope validation query.
            for hsid in self._horiz(v):
                ss = v.suspect_scores.get(hsid, 0)
                if ss >= self.th_query and self._can_q(v, hsid, slot):
                    qs.append(self._mkq(slot, v, hsid, "v2v_alert", sched, lat))
                    self._did_q(v, hsid, slot)
                    v.suspect_scores[hsid] = 0

            # T3: Route-ahead query. In active-only mode, query only if a record likely exists.
            # In all mode, query horizon segments even without an event, producing not_found records.
            if entered:
                for hsid in self._horiz(v):
                    hs = self.net.segments[hsid]
                    should_query = hs.active_event is not None or self.route_query_mode == "all"
                    if should_query and self._can_q(v, hsid, slot):
                        qs.append(self._mkq(slot, v, hsid, "route_horizon", sched, lat))
                        self._did_q(v, hsid, slot)
        return qs

    def _mkq(self, slot, v, sid, trig, sched: SAMBAScheduler, lat: LatencyModel):
        found, meta, qhash, qkey, bkt = sched.find_record_for_request(
            sid, slot, DEFAULT_SCOPE, self.query_window
        )
        if found and meta is not None:
            bid = meta.block_id
            st = sched.state(bid)
            sched.query(bid)  # F_i(t) increases only for event records that exist.
            ps = "Pmat" if st == "materialized" else "Plight"
            return QueryRecord(slot, v.vehicle_id, sid, qhash, qkey, DEFAULT_SCOPE, bkt,
                               True, bid, meta.event_id, trig, "Pmat", "Plight", ps,
                               lat.full(), lat.light(), lat.samba(st))
        else:
            # Empty-result lookup. This is a valid query outcome but does not update block hotness.
            lf = lat.empty_lookup(); ll = lat.empty_lookup(); ls = lat.empty_lookup()
            return QueryRecord(slot, v.vehicle_id, sid, qhash, qkey, DEFAULT_SCOPE, bkt,
                               False, "", "", trig, "Pmat", "NoRecord", "NoRecord",
                               lf, ll, ls)

# ── Simulation ─────────────────────────────────────────────────────────────

class Simulation:
    def __init__(self, args):
        self.args = args
        self.net = GridRoadNetwork(args.grid_nodes, args.seed)
        self.evg = EventGenerator(self.net, {
            "event_rate_profile": args.event_rate_profile, "class_probs": args.class_probs,
            "event_interval": args.event_interval, "max_new_events": args.max_new_events,
            "segment_cooldown": args.segment_cooldown, "overlap": args.overlap,
        }, args.seed)
        self.sch = SAMBAScheduler(args.decay_lambda, args.materialized_slots, args.scheduler_interval,
                                  args.time_bucket_size, args.shard_id)
        self.lat = LatencyModel(args.seed)
        self.vm = VehicleManager(self.net, args.num_vehicles, args.seed,
                                 args.route_query_mode, args.query_window)
        self.qs: List[QueryRecord] = []; self.ts: List[dict] = []

    def run(self):
        print(f"[Sim] {self.args.slots} slots, {self.args.num_vehicles} vehicles")
        t0 = time.time()
        for slot in range(self.args.slots):
            news = self.evg.tick(slot)
            # Mark ended events as resolved in ledger metadata. Records remain searchable.
            for ev in self.evg.ended_last_tick:
                self.sch.mark_resolved(ev.active_block_id)
            # New event record = append-only traffic-state record/block.
            for ev in news:
                self.sch.register(ev.active_block_id, ev.segment_id, ev)

            sq = self.vm.tick(slot, self.sch, self.lat); self.qs.extend(sq)
            self.sch.tick(slot)
            nq = len(sq); found_q = sum(1 for q in sq if q.found)
            pm = sum(1 for q in sq if q.path_samba == "Pmat")
            sl = [q.latency_samba for q in sq]; ll = [q.latency_light for q in sq]; fl = [q.latency_full for q in sq]
            self.ts.append({"slot":slot, "active_events":len(self.evg.active),
                "queries":nq, "found_queries":found_q, "not_found_queries":nq-found_q,
                "pmat_queries":pm,
                "pmat_ratio": round(pm/found_q,4) if found_q else 0,
                "materialized_blocks": len(self.sch.mat_set),
                "samba_avg_ms": round(sum(sl)/len(sl),2) if sl else 0,
                "light_avg_ms": round(sum(ll)/len(ll),2) if ll else 0,
                "full_avg_ms": round(sum(fl)/len(fl),2) if fl else 0})
            if slot % 100 == 0:
                print(f"  [Slot {slot}] ev={len(self.evg.active)} q={nq} found={found_q} Pmat={pm} mat={len(self.sch.mat_set)}")
        print(f"[Sim] Done {time.time()-t0:.1f}s | events={len(self.evg.all)} queries={len(self.qs)}")

    def save(self, d):
        os.makedirs(d, exist_ok=True)
        # events
        with open(f"{d}/events.csv","w",newline="") as f:
            w=csv.writer(f); w.writerow(["event_id","segment_id","class","start_slot","end_slot","duration","delay_impact","active_block_id","scope"])
            for e in self.evg.all: w.writerow([e.event_id,e.segment_id,e.event_class,e.start_slot,e.end_slot,e.duration,round(e.delay_impact,4),e.active_block_id,e.scope])
        # blocks: needed by Fabric access-path experiment
        with open(f"{d}/blocks.csv","w",newline="") as f:
            flds=["block_id","shard_id","segment_id","event_id","event_type","event_start_slot","event_end_slot","event_status",
                  "time_bucket","scope","query_key","query_hash","state","score","content_hash","header_hash",
                  "accumulator_root","accumulator_proof","content_size","metadata_size","delay_impact"]
            w=csv.DictWriter(f,fieldnames=flds); w.writeheader()
            for bid,m in sorted(self.sch.meta.items(), key=lambda x: x[1].timestamp):
                w.writerow({
                    "block_id":m.block_id,"shard_id":m.shard_id,"segment_id":m.segment_id,"event_id":m.event_id,
                    "event_type":m.event_type,"event_start_slot":m.event_start_slot,"event_end_slot":m.event_end_slot,
                    "event_status":m.event_status,"time_bucket":m.time_bucket,"scope":m.scope,"query_key":m.query_key,
                    "query_hash":m.query_hash,"state":m.state,"score":round(m.score,6),"content_hash":m.content_hash,
                    "header_hash":m.header_hash,"accumulator_root":m.accumulator_root,"accumulator_proof":m.accumulator_proof,
                    "content_size":m.content_size,"metadata_size":m.metadata_size,"delay_impact":round(m.delay_impact,4)
                })
        # materialized path snapshot at final state
        with open(f"{d}/materialized_path_final.csv","w",newline="") as f:
            w=csv.writer(f); w.writerow(["rank","block_id","query_hash","query_key","score","segment_id","event_id"])
            hot = sorted([(bid,self.sch.scores.get(bid,0)) for bid in self.sch.mat_set], key=lambda x:-x[1])
            for rank,(bid,sc) in enumerate(hot,1):
                m=self.sch.meta[bid]
                w.writerow([rank,bid,m.query_hash,m.query_key,round(sc,6),m.segment_id,m.event_id])
        # queries
        with open(f"{d}/queries.csv","w",newline="") as f:
            w=csv.writer(f); w.writerow(["time","vehicle_id","segment_id","query_hash","query_key","time_bucket","scope","found","block_id","event_id","trigger_type","path","latency_full","latency_light","latency_samba","verified"])
            for q in self.qs: w.writerow([q.time_slot,q.vehicle_id,q.segment_id,q.query_hash,q.query_key,q.time_bucket,q.scope,q.found,q.block_id,q.event_id,q.trigger_type,q.path_samba,q.latency_full,q.latency_light,q.latency_samba,q.verified])
        # time_series
        with open(f"{d}/time_series.csv","w",newline="") as f:
            flds=["slot","active_events","queries","found_queries","not_found_queries","pmat_queries","pmat_ratio","materialized_blocks","samba_avg_ms","light_avg_ms","full_avg_ms"]
            w=csv.DictWriter(f,fieldnames=flds); w.writeheader()
            for r in self.ts: w.writerow(r)
        # summary
        N = len(self.sch.meta); Nm = len(self.sch.mat_set); tq = len(self.qs)
        found_qs=[q for q in self.qs if q.found]
        fl=[q.latency_full for q in self.qs]; ll=[q.latency_light for q in self.qs]; sl=[q.latency_samba for q in self.qs]
        ffl=[q.latency_full for q in found_qs]; fll=[q.latency_light for q in found_qs]; fsl=[q.latency_samba for q in found_qs]
        def pct(data,p):
            if not data: return 0
            s=sorted(data); return s[min(int(len(s)*p/100),len(s)-1)]
        pmc=sum(1 for q in found_qs if q.path_samba=="Pmat"); pr=pmc/len(found_qs) if found_qs else 0
        Sc,Sm=4096,576; fs=N*(Sm+Sc); ls=N*Sm; ss=N*Sm+Nm*Sc
        qbt=defaultdict(int); qbc=defaultdict(int); qbf=defaultdict(int)
        for q in self.qs:
            qbt[q.trigger_type]+=1; qbf[str(q.found)]+=1
            if q.found and q.block_id in self.sch.meta:
                qbc[self.sch.meta[q.block_id].event_type]+=1
        summary={"event_count":len(self.evg.all),"block_count":N,"query_count":tq,
            "found_query_count":len(found_qs),"not_found_query_count":tq-len(found_qs),
            "full_avg_ms":round(sum(fl)/len(fl),2) if fl else 0,"full_p95_ms":round(pct(fl,95),2),"full_p99_ms":round(pct(fl,99),2),
            "light_avg_ms":round(sum(ll)/len(ll),2) if ll else 0,"light_p95_ms":round(pct(ll,95),2),"light_p99_ms":round(pct(ll,99),2),
            "samba_avg_ms":round(sum(sl)/len(sl),2) if sl else 0,"samba_p95_ms":round(pct(sl,95),2),"samba_p99_ms":round(pct(sl,99),2),
            "found_full_avg_ms":round(sum(ffl)/len(ffl),2) if ffl else 0,
            "found_light_avg_ms":round(sum(fll)/len(fll),2) if fll else 0,
            "found_samba_avg_ms":round(sum(fsl)/len(fsl),2) if fsl else 0,
            "pmat_ratio_found_only":round(pr,4),"pmat_count":pmc,"plight_count":len(found_qs)-pmc,
            "full_storage_bytes":fs,"light_storage_bytes":ls,"samba_storage_bytes":ss,
            "samba_reduction_vs_full":round(1-ss/fs,4) if fs else 0,"materialized_blocks_final":Nm,
            "time_bucket_size":self.args.time_bucket_size,"query_window":self.args.query_window}
        with open(f"{d}/summary.csv","w",newline="") as f:
            w=csv.writer(f); w.writerow(["metric","value"])
            for k,v in summary.items(): w.writerow([k,v])
        # viz_data.json
        viz={"config":vars(self.args),"summary":summary,"queries_by_trigger":dict(qbt),
             "queries_by_class":dict(qbc),"queries_by_found":dict(qbf),"score_history":self.sch.history,
             "block_scores":{bid:round(sc,4) for bid,sc in sorted(self.sch.scores.items(),key=lambda x:-x[1])[:50]}}
        with open(f"{d}/viz_data.json","w") as f: json.dump(viz,f,indent=2)
        print(f"\n{'='*62}")
        print(f"  Events:  {summary['event_count']}  |  Blocks: {N}")
        print(f"  Queries: {tq}  |  Found: {summary['found_query_count']}  |  Not-found: {summary['not_found_query_count']}")
        print(f"  Triggers: {dict(qbt)}")
        print(f"  Classes(found): {dict(qbc)}")
        print(f"  Full   avg={summary['full_avg_ms']}  p95={summary['full_p95_ms']}  p99={summary['full_p99_ms']} ms")
        print(f"  Light  avg={summary['light_avg_ms']}  p95={summary['light_p95_ms']}  p99={summary['light_p99_ms']} ms")
        print(f"  SAMBA  avg={summary['samba_avg_ms']}  p95={summary['samba_p95_ms']}  p99={summary['samba_p99_ms']} ms")
        print(f"  Pmat(found only): {pr:.1%} ({pmc}/{len(found_qs)})")
        print(f"  Storage: Full={fs:,}B  Light={ls:,}B  SAMBA={ss:,}B  (↓{summary['samba_reduction_vs_full']:.1%})")
        print(f"{'='*62}")
        return summary

# ── Plots ──────────────────────────────────────────────────────────────────

def plots(d):
    try:
        import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    except ImportError: print("[WARN] matplotlib missing"); return
    pd = f"{d}/plots"; os.makedirs(pd, exist_ok=True)
    ts=[]
    with open(f"{d}/time_series.csv") as f:
        for r in csv.DictReader(f): ts.append({k:float(v) for k,v in r.items()})
    evs=[]
    with open(f"{d}/events.csv") as f:
        for r in csv.DictReader(f): evs.append(r)
    sm={}
    with open(f"{d}/summary.csv") as f:
        for r in csv.reader(f):
            if r and r[0]!="metric":
                try: sm[r[0]]=float(r[1])
                except: sm[r[0]]=r[1]
    with open(f"{d}/viz_data.json") as f: viz=json.load(f)
    slots=[r["slot"] for r in ts]
    plt.rcParams.update({"figure.facecolor":"white","axes.facecolor":"#fafafa","axes.grid":True,"grid.alpha":0.3,"font.size":10})

    # Fig1: Events + Queries timeline
    fig,ax1=plt.subplots(figsize=(10,4)); w=10
    as_,ae_,aq_=[],[],[]
    for i in range(0,len(ts),w):
        ch=ts[i:i+w]; as_.append(ch[0]["slot"])
        ae_.append(max(r["active_events"] for r in ch)); aq_.append(sum(r["queries"] for r in ch))
    ax1.fill_between(as_,ae_,alpha=0.3); ax1.plot(as_,ae_,lw=1.5,label="Events")
    ax1.set_xlabel("Slot"); ax1.set_ylabel("Active events")
    ax2=ax1.twinx(); ax2.bar(as_,aq_,width=w*0.8,alpha=0.5); ax2.set_ylabel("Queries/10slots")
    fig.suptitle("Event → Query Generation",fontweight="bold"); fig.tight_layout()
    fig.savefig(f"{pd}/fig1_events_queries.png",dpi=200); plt.close()

    # Fig2: Queries by class
    qbc=viz.get("queries_by_class",{}); cls=["LH","SH","LL","SL"]; cc=[qbc.get(c,0) for c in cls]
    fig,ax=plt.subplots(figsize=(6,4)); bars=ax.bar(cls,cc)
    for b,c in zip(bars,cc): ax.text(b.get_x()+b.get_width()/2,b.get_height()+max(cc+[1])*0.02,str(c),ha='center',fontweight='bold')
    ax.set_ylabel("Found queries"); ax.set_title("Found Queries by Event Class",fontweight="bold"); fig.tight_layout()
    fig.savefig(f"{pd}/fig2_class.png",dpi=200); plt.close()

    # Fig3: Trigger distribution
    qbt=viz.get("queries_by_trigger",{}); trigs=["local_symptom","v2v_alert","route_horizon"]
    tl=["Local Symptom","V2V Alert","Route Horizon"]; tc=[qbt.get(t,0) for t in trigs]
    fig,(a1,a2)=plt.subplots(1,2,figsize=(10,4))
    a1.barh(tl,tc)
    for b,c in zip(a1.patches,tc): a1.text(b.get_width()+max(tc+[1])*0.02,b.get_y()+b.get_height()/2,str(c),va='center')
    a1.set_xlabel("Count")
    if sum(tc)>0: a2.pie(tc,labels=tl,autopct='%1.1f%%',startangle=90)
    fig.suptitle("Query Trigger Distribution",fontweight="bold"); fig.tight_layout()
    fig.savefig(f"{pd}/fig3_triggers.png",dpi=200); plt.close()

    # Fig4: Found/not-found split
    qbf=viz.get("queries_by_found",{})
    fig,ax=plt.subplots(figsize=(5,4)); vals=[qbf.get("True",0), qbf.get("False",0)]
    ax.bar(["found","not_found"], vals)
    for b,v in zip(ax.patches,vals): ax.text(b.get_x()+b.get_width()/2,b.get_height()+max(vals+[1])*0.02,str(v),ha='center',fontweight='bold')
    ax.set_title("Query Result Split",fontweight="bold"); fig.tight_layout()
    fig.savefig(f"{pd}/fig4_found_split.png",dpi=200); plt.close()

    # Fig5: Latency comparison
    meths=["Full","Lightweight","SAMBA"]
    avgs=[sm.get("full_avg_ms",0),sm.get("light_avg_ms",0),sm.get("samba_avg_ms",0)]
    p95s=[sm.get("full_p95_ms",0),sm.get("light_p95_ms",0),sm.get("samba_p95_ms",0)]
    p99s=[sm.get("full_p99_ms",0),sm.get("light_p99_ms",0),sm.get("samba_p99_ms",0)]
    fig,axes=plt.subplots(1,3,figsize=(12,4),sharey=True)
    for ax,data,tit in zip(axes,[avgs,p95s,p99s],["Average","P95","P99"]):
        bars=ax.bar(meths,data)
        for b,v in zip(bars,data): ax.text(b.get_x()+b.get_width()/2,b.get_height()+1,f"{v:.1f}",ha='center',fontsize=9)
        ax.set_title(tit); ax.set_ylabel("ms" if ax==axes[0] else "")
    fig.suptitle("Query Latency Comparison",fontweight="bold"); fig.tight_layout()
    fig.savefig(f"{pd}/fig5_latency.png",dpi=200); plt.close()

    # Fig6: Pmat ratio over time (found-only denominator)
    fig,ax=plt.subplots(figsize=(10,4)); pv=[r["pmat_ratio"] for r in ts]; wn=20
    rl=[sum(v for v in pv[max(0,i-wn):i+1] if v>0)/(len([v for v in pv[max(0,i-wn):i+1] if v>0]) or 1) for i in range(len(pv))]
    ax.plot(slots,rl,lw=1.5); ax.fill_between(slots,rl,alpha=0.2)
    ax.axhline(sm.get("pmat_ratio_found_only",0),ls="--",alpha=0.7,label=f"Overall: {sm.get('pmat_ratio_found_only',0):.1%}")
    ax.set_xlabel("Slot"); ax.set_ylabel("Pmat ratio"); ax.set_ylim(-0.05,1.05); ax.legend()
    ax.set_title("Materialized Hit Ratio over Time",fontweight="bold"); fig.tight_layout()
    fig.savefig(f"{pd}/fig6_pmat.png",dpi=200); plt.close()

    # Fig7: Storage
    fig,ax=plt.subplots(figsize=(6,4))
    st=[sm.get("full_storage_bytes",0)/1024,sm.get("light_storage_bytes",0)/1024,sm.get("samba_storage_bytes",0)/1024]
    bars=ax.bar(meths,st)
    for b,v in zip(bars,st): ax.text(b.get_x()+b.get_width()/2,b.get_height()+max(st+[1])*0.02,f"{v:.1f}KB",ha='center',fontweight='bold')
    ax.set_ylabel("KB"); ax.set_title("Logical Storage Comparison",fontweight="bold"); fig.tight_layout()
    fig.savefig(f"{pd}/fig7_storage.png",dpi=200); plt.close()

    # Fig8: Event timeline gantt
    fig,ax=plt.subplots(figsize=(12,5)); cy={"LH":0,"SH":1,"LL":2,"SL":3}
    for e in evs:
        y=cy[e["class"]]; s=int(e["start_slot"]); du=int(e["duration"]); imp=float(e["delay_impact"])
        ax.barh(y,du,left=s,height=0.6,alpha=0.3+0.7*imp,edgecolor="white",lw=0.3)
    ax.set_yticks([0,1,2,3]); ax.set_yticklabels(["LH","SH","LL","SL"]); ax.set_xlabel("Slot")
    ax.set_title("Event Timeline (opacity=delay)",fontweight="bold"); ax.invert_yaxis(); fig.tight_layout()
    fig.savefig(f"{pd}/fig8_events.png",dpi=200); plt.close()

    # Fig9: Scheduler scores
    sh=viz.get("score_history",[])
    if sh:
        abids=set()
        for s in sh: abids.update(s.get("scores",{}).keys())
        mx={b:max(s.get("scores",{}).get(b,0) for s in sh) for b in abids}
        t5=sorted(mx,key=lambda x:-mx[x])[:5]
        fig,ax=plt.subplots(figsize=(10,4))
        for b in t5:
            x=[s["slot"] for s in sh]; y=[s.get("scores",{}).get(b,0) for s in sh]
            ax.plot(x,y,label=b,lw=1.5)
        ax.set_xlabel("Slot"); ax.set_ylabel("Fi(t)"); ax.legend(fontsize=8)
        ax.set_title("SAMBA Scheduler: Top-5 Block Scores",fontweight="bold"); fig.tight_layout()
        fig.savefig(f"{pd}/fig9_scores.png",dpi=200); plt.close()
    print(f"[Plots] figures → {pd}/")

# ── Main ───────────────────────────────────────────────────────────────────

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--grid-nodes",type=int,default=4)
    p.add_argument("--num-vehicles",type=int,default=300)
    p.add_argument("--slots",type=int,default=600)
    p.add_argument("--seed",type=int,default=42)
    p.add_argument("--event-interval",type=int,default=5)
    p.add_argument("--event-rate-profile",type=str,default="0:0.05,120:0.45,300:0.15,480:0.05")
    p.add_argument("--overlap",type=str,default="same",choices=["same","adjacent","global"])
    p.add_argument("--max-new-events",type=int,default=1)
    p.add_argument("--segment-cooldown",type=int,default=5)
    p.add_argument("--class-probs",type=str,default="LH:0.35,SH:0.30,LL:0.20,SL:0.15")
    p.add_argument("--materialized-slots",type=int,default=24)
    p.add_argument("--scheduler-interval",type=int,default=5)
    p.add_argument("--decay-lambda",type=float,default=0.9)
    p.add_argument("--time-bucket-size",type=int,default=5)
    p.add_argument("--query-window",type=int,default=5)
    p.add_argument("--shard-id",type=str,default="shard1")
    p.add_argument("--route-query-mode",type=str,default="active-only",choices=["active-only","all"],
                   help="active-only: route horizon queries only when an event record is likely; all: also generate not_found route queries")
    p.add_argument("--out-dir",type=str,default="./results_event_samba_v3")
    p.add_argument("--no-plot",action="store_true")
    a=p.parse_args(); sim=Simulation(a); sim.run(); sim.save(a.out_dir)
    if not a.no_plot: plots(a.out_dir)

if __name__=="__main__": main()
