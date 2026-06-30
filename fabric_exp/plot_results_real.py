#!/usr/bin/env python3
"""
Plot SAMBA-MPath real/smoke experiment CSVs without external Python packages.

Inputs expected in --input-dir:
  - query_summary.csv
  - query_log.csv
  - fabric_overhead.csv

Outputs SVG figures into --output-dir:
  - fig1_method_latency.svg
  - fig2_fabric_overhead.svg
  - fig3_peer_external_effect.svg
  - fig4_latency_storage_tradeoff.svg
  - fig5_k_sweep_latency_storage.svg
  - fig6_k_sweep_path_breakdown.svg
  - fig7_l_sweep_mpath.svg
  - fig8_budget_k_hit_lines.svg
  - fig9_budget_l_hit_lines.svg
  - fig10_budget_low_served_storage.svg
  - fig11_budget_high_served_storage.svg
  - fig12_budget_l2_three_panel.svg
  - paper_plot_summary.csv

The script intentionally avoids pandas/matplotlib so it can run in the Fabric
experiment environment with only the Python standard library.
"""

from __future__ import annotations

import argparse
import csv
import html
import math
from collections import defaultdict
from pathlib import Path
from statistics import mean
from typing import Any


METHOD_ORDER = ["full", "light", "samba-local", "samba-mpath"]
METHOD_LABEL = {
    "full": "Full",
    "light": "Light",
    "samba-local": "SAMBA-Local",
    "samba-mpath": "SAMBA-MPath",
}
COLORS = {
    "full": "#4C78A8",
    "light": "#F58518",
    "samba-local": "#54A24B",
    "samba-mpath": "#E45756",
    "local": "#4C78A8",
    "peer": "#54A24B",
    "external": "#E45756",
    "served": "#111827",
    "fabric": "#7B61FF",
    "grid": "#D8DEE9",
    "text": "#1F2937",
}


def fnum(v: Any, default: float = 0.0) -> float:
    try:
        if v is None or v == "":
            return default
        return float(v)
    except Exception:
        return default


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as fp:
        return list(csv.DictReader(fp))


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def esc(s: Any) -> str:
    return html.escape(str(s), quote=True)


def fmt_ms(v: float) -> str:
    if v >= 1000:
        return f"{v/1000:.2f}s"
    return f"{v:.2f}ms"


def nice_max(v: float) -> float:
    if v <= 0:
        return 1.0
    exp = math.floor(math.log10(v))
    base = 10 ** exp
    for m in [1, 2, 5, 10]:
        if v <= m * base:
            return m * base
    return 10 * base


def svg_header(w: int, h: int) -> list[str]:
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        "<style>",
        "text{font-family:Arial,Helvetica,sans-serif;fill:#1F2937}",
        ".title{font-size:22px;font-weight:700}",
        ".subtitle{font-size:13px;fill:#4B5563}",
        ".axis{font-size:12px;fill:#374151}",
        ".tick{font-size:11px;fill:#6B7280}",
        ".legend{font-size:12px;fill:#374151}",
        ".label{font-size:12px;font-weight:700}",
        "</style>",
    ]


def svg_footer() -> str:
    return "</svg>\n"


def draw_axes(parts: list[str], x0: int, y0: int, w: int, h: int, ymax: float, ylabel: str) -> None:
    parts.append(f'<line x1="{x0}" y1="{y0+h}" x2="{x0+w}" y2="{y0+h}" stroke="#111827" stroke-width="1"/>')
    parts.append(f'<line x1="{x0}" y1="{y0}" x2="{x0}" y2="{y0+h}" stroke="#111827" stroke-width="1"/>')
    for i in range(6):
        val = ymax * i / 5
        y = y0 + h - (h * i / 5)
        parts.append(f'<line x1="{x0}" y1="{y:.1f}" x2="{x0+w}" y2="{y:.1f}" stroke="{COLORS["grid"]}" stroke-width="1"/>')
        parts.append(f'<text class="tick" x="{x0-8}" y="{y+4:.1f}" text-anchor="end">{fmt_ms(val)}</text>')
    parts.append(f'<text class="axis" x="{x0-55}" y="{y0+h/2}" transform="rotate(-90 {x0-55},{y0+h/2})" text-anchor="middle">{esc(ylabel)}</text>')


def draw_ratio_axes(parts: list[str], x0: int, y0: int, w: int, h: int, ylabel: str) -> None:
    parts.append(f'<line x1="{x0}" y1="{y0+h}" x2="{x0+w}" y2="{y0+h}" stroke="#111827" stroke-width="1"/>')
    parts.append(f'<line x1="{x0}" y1="{y0}" x2="{x0}" y2="{y0+h}" stroke="#111827" stroke-width="1"/>')
    for i in range(6):
        val = i * 20
        y = y0 + h - h * i / 5
        parts.append(f'<line x1="{x0}" y1="{y:.1f}" x2="{x0+w}" y2="{y:.1f}" stroke="{COLORS["grid"]}" stroke-width="1"/>')
        parts.append(f'<text class="tick" x="{x0-8}" y="{y+4:.1f}" text-anchor="end">{val}%</text>')
    parts.append(f'<text class="axis" x="{x0-55}" y="{y0+h/2}" transform="rotate(-90 {x0-55},{y0+h/2})" text-anchor="middle">{esc(ylabel)}</text>')


def plot_method_latency(summary: list[dict[str, str]], out: Path) -> None:
    rows = [r for r in summary if r.get("method") in METHOD_ORDER]
    if not rows:
        return
    by_method: dict[str, dict[str, float]] = {}
    for m in METHOD_ORDER:
        rs = [r for r in rows if r.get("method") == m]
        if not rs:
            continue
        by_method[m] = {
            "avg": mean(fnum(r.get("avg_e2e_ms")) for r in rs),
            "p95": mean(fnum(r.get("p95_e2e_ms")) for r in rs),
        }

    w, h = 980, 560
    x0, y0, pw, ph = 90, 105, 820, 340
    ymax = nice_max(max(v["p95"] for v in by_method.values()) * 1.15)
    parts = svg_header(w, h)
    parts.append('<text class="title" x="40" y="42">Method Latency Comparison</text>')
    parts.append('<text class="subtitle" x="40" y="66">Average and p95 end-to-end latency across Full, Light, SAMBA-Local, and SAMBA-MPath.</text>')
    draw_axes(parts, x0, y0, pw, ph, ymax, "End-to-end latency")

    group_w = pw / max(1, len(by_method))
    bar_w = 52
    for i, m in enumerate([m for m in METHOD_ORDER if m in by_method]):
        cx = x0 + group_w * i + group_w / 2
        vals = [("avg", by_method[m]["avg"], COLORS[m]), ("p95", by_method[m]["p95"], "#9CA3AF")]
        for j, (name, val, color) in enumerate(vals):
            bh = ph * val / ymax
            x = cx - bar_w - 5 + j * (bar_w + 10)
            y = y0 + ph - bh
            parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w}" height="{bh:.1f}" fill="{color}" rx="4"/>')
            parts.append(f'<text class="tick" x="{x+bar_w/2:.1f}" y="{y-6:.1f}" text-anchor="middle">{fmt_ms(val)}</text>')
            parts.append(f'<text class="tick" x="{x+bar_w/2:.1f}" y="{y0+ph+42}" text-anchor="middle">{name}</text>')
        parts.append(f'<text class="label" x="{cx:.1f}" y="{y0+ph+22}" text-anchor="middle">{METHOD_LABEL[m]}</text>')

    parts.append(f'<rect x="{x0+pw-160}" y="82" width="12" height="12" fill="#4C78A8"/>')
    parts.append(f'<text class="legend" x="{x0+pw-142}" y="93">avg</text>')
    parts.append(f'<rect x="{x0+pw-100}" y="82" width="12" height="12" fill="#9CA3AF"/>')
    parts.append(f'<text class="legend" x="{x0+pw-82}" y="93">p95</text>')
    parts.append(svg_footer())
    write_text(out, "\n".join(parts))


def plot_fabric_overhead(overhead: list[dict[str, str]], out: Path) -> None:
    ok = [r for r in overhead if str(r.get("ok", "")).lower() in ("true", "1", "yes")]
    if not ok:
        return
    by_op: dict[str, list[float]] = defaultdict(list)
    for r in ok:
        by_op[r.get("operation", "")].append(fnum(r.get("latency_ms")))
    ops = [op for op in ["SubmitAccessSummaryTx", "FinalizeShardEpoch", "GetMPathSnapshot"] if op in by_op]

    w, h = 940, 520
    x0, y0, pw, ph = 90, 100, 780, 310
    vals = {op: mean(by_op[op]) for op in ops}
    ymax = nice_max(max(vals.values()) * 1.2)
    parts = svg_header(w, h)
    parts.append('<text class="title" x="40" y="42">Fabric Control-Plane Overhead</text>')
    parts.append('<text class="subtitle" x="40" y="66">Fabric is invoked once per RSU/epoch for summaries and once for epoch finalization, not per query.</text>')
    draw_axes(parts, x0, y0, pw, ph, ymax, "Fabric latency")

    gap = pw / max(1, len(ops))
    bar_w = min(120, gap * 0.55)
    for i, op in enumerate(ops):
        val = vals[op]
        bh = ph * val / ymax
        x = x0 + gap * i + gap / 2 - bar_w / 2
        y = y0 + ph - bh
        parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{bh:.1f}" fill="{COLORS["fabric"]}" rx="5"/>')
        parts.append(f'<text class="tick" x="{x+bar_w/2:.1f}" y="{y-7:.1f}" text-anchor="middle">{fmt_ms(val)}</text>')
        label = op.replace("Submit", "Submit\\n").replace("Finalize", "Finalize\\n").replace("GetMPath", "GetMPath\\n")
        for k, line in enumerate(label.split("\\n")):
            parts.append(f'<text class="axis" x="{x+bar_w/2:.1f}" y="{y0+ph+24+k*15}" text-anchor="middle">{esc(line)}</text>')
    parts.append(svg_footer())
    write_text(out, "\n".join(parts))


def plot_peer_external_effect(summary: list[dict[str, str]], out: Path) -> None:
    rows = [r for r in summary if r.get("method") in ("samba-local", "samba-mpath")]
    if not rows:
        return
    # If multiple hit ratios exist, show one grouped section per hit ratio.
    hit_values = sorted({fnum(r.get("hit_ratio")) for r in rows})
    w = max(980, 250 + 210 * len(hit_values))
    h = 590
    x0, y0, pw, ph = 85, 105, w - 150, 300
    parts = svg_header(w, h)
    parts.append('<text class="title" x="40" y="42">Peer Retrieval Replaces External Fetches</text>')
    parts.append('<text class="subtitle" x="40" y="66">SAMBA-MPath keeps local hits and converts part of the remaining IPFS/external misses into peer hits.</text>')

    # Path ratio stacked bars.
    parts.append(f'<line x1="{x0}" y1="{y0+ph}" x2="{x0+pw}" y2="{y0+ph}" stroke="#111827"/>')
    parts.append(f'<line x1="{x0}" y1="{y0}" x2="{x0}" y2="{y0+ph}" stroke="#111827"/>')
    for i in range(6):
        val = i * 20
        y = y0 + ph - ph * i / 5
        parts.append(f'<line x1="{x0}" y1="{y:.1f}" x2="{x0+pw}" y2="{y:.1f}" stroke="{COLORS["grid"]}"/>')
        parts.append(f'<text class="tick" x="{x0-8}" y="{y+4:.1f}" text-anchor="end">{val}%</text>')
    parts.append(f'<text class="axis" x="{x0-55}" y="{y0+ph/2}" transform="rotate(-90 {x0-55},{y0+ph/2})" text-anchor="middle">Path ratio</text>')

    group_w = pw / max(1, len(hit_values))
    bar_w = min(64, group_w / 4)
    latency_notes = []
    for i, H in enumerate(hit_values):
        rs = {r.get("method"): r for r in rows if abs(fnum(r.get("hit_ratio")) - H) < 1e-9}
        for j, m in enumerate(["samba-local", "samba-mpath"]):
            if m not in rs:
                continue
            r = rs[m]
            x = x0 + group_w * i + group_w / 2 + (j - 0.5) * (bar_w + 12) - bar_w / 2
            y_base = y0 + ph
            chunks = [
                ("local", fnum(r.get("local_hit_ratio")) * 100, COLORS["local"]),
                ("peer", fnum(r.get("peer_hit_ratio")) * 100, COLORS["peer"]),
                ("external", fnum(r.get("external_fetch_ratio")) * 100, COLORS["external"]),
            ]
            for _, val, color in chunks:
                bh = ph * val / 100
                y_base -= bh
                parts.append(f'<rect x="{x:.1f}" y="{y_base:.1f}" width="{bar_w:.1f}" height="{bh:.1f}" fill="{color}" rx="2"/>')
            parts.append(f'<text class="tick" x="{x+bar_w/2:.1f}" y="{y0+ph+22}" text-anchor="middle">{METHOD_LABEL[m].replace("SAMBA-", "")}</text>')
            latency_notes.append((METHOD_LABEL[m], H, fnum(r.get("avg_e2e_ms")), fnum(r.get("external_fetch_ratio")), fnum(r.get("peer_hit_ratio"))))
        parts.append(f'<text class="label" x="{x0+group_w*i+group_w/2:.1f}" y="{y0+ph+45}" text-anchor="middle">H={H:g}</text>')

    lx, ly = x0 + pw - 220, 90
    for k, (name, color) in enumerate([("Local", COLORS["local"]), ("Peer", COLORS["peer"]), ("External/IPFS", COLORS["external"])]):
        parts.append(f'<rect x="{lx}" y="{ly+k*22}" width="13" height="13" fill="{color}"/>')
        parts.append(f'<text class="legend" x="{lx+20}" y="{ly+11+k*22}">{name}</text>')

    # Bottom caption with latency delta for SAMBA-Local vs SAMBA-MPath.
    by_h = defaultdict(dict)
    for label, H, avg_ms, ext, peer in latency_notes:
        by_h[H][label] = (avg_ms, ext, peer)
    ytxt = y0 + ph + 88
    parts.append(f'<text class="subtitle" x="{x0}" y="{ytxt}">Latency effect:</text>')
    for idx, H in enumerate(hit_values[:4]):
        loc = by_h[H].get("SAMBA-Local")
        mp = by_h[H].get("SAMBA-MPath")
        if loc and mp:
            speedup = loc[0] / mp[0] if mp[0] > 0 else 0
            msg = f"H={H:g}: external {loc[1]*100:.0f}% -> {mp[1]*100:.0f}%, peer {mp[2]*100:.0f}%, avg {fmt_ms(loc[0])} -> {fmt_ms(mp[0])} ({speedup:.2f}x)"
            parts.append(f'<text class="axis" x="{x0}" y="{ytxt+22+idx*19}">{esc(msg)}</text>')

    parts.append(svg_footer())
    write_text(out, "\n".join(parts))


def plot_latency_storage_tradeoff(summary: list[dict[str, str]], out: Path) -> None:
    rows = [r for r in summary if r.get("method") in METHOD_ORDER]
    if not rows:
        return
    # Average across hit ratios if multiple runs exist.
    points = []
    for m in METHOD_ORDER:
        rs = [r for r in rows if r.get("method") == m]
        if rs:
            points.append((m, mean(fnum(r.get("storage_ratio_vs_full")) for r in rs), mean(fnum(r.get("avg_e2e_ms")) for r in rs)))
    w, h = 900, 540
    x0, y0, pw, ph = 95, 90, 720, 340
    xmax = min(1.05, max(1.0, max(p[1] for p in points) * 1.12))
    ymax = nice_max(max(p[2] for p in points) * 1.2)
    parts = svg_header(w, h)
    parts.append('<text class="title" x="40" y="42">Latency-Storage Tradeoff</text>')
    parts.append('<text class="subtitle" x="40" y="66">SAMBA-MPath targets low latency with storage close to lightweight metadata plus selected payloads and path pointers.</text>')
    draw_axes(parts, x0, y0, pw, ph, ymax, "Average latency")
    parts.append(f'<text class="axis" x="{x0+pw/2}" y="{y0+ph+58}" text-anchor="middle">Storage ratio vs Full</text>')
    for i in range(6):
        val = xmax * i / 5
        x = x0 + pw * i / 5
        parts.append(f'<line x1="{x:.1f}" y1="{y0}" x2="{x:.1f}" y2="{y0+ph}" stroke="{COLORS["grid"]}"/>')
        parts.append(f'<text class="tick" x="{x:.1f}" y="{y0+ph+22}" text-anchor="middle">{val:.2f}</text>')
    for m, sx, ly in points:
        x = x0 + pw * sx / xmax
        y = y0 + ph - ph * ly / ymax
        parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="8" fill="{COLORS[m]}"/>')
        parts.append(f'<text class="label" x="{x+12:.1f}" y="{y-10:.1f}">{METHOD_LABEL[m]}</text>')
        parts.append(f'<text class="tick" x="{x+12:.1f}" y="{y+6:.1f}">{fmt_ms(ly)}, {sx:.3f}x</text>')
    parts.append(svg_footer())
    write_text(out, "\n".join(parts))


def plot_k_sweep_latency_storage(summary: list[dict[str, str]], out: Path) -> None:
    rows = [r for r in summary if r.get("method") in METHOD_ORDER and r.get("k_cache") not in ("", None)]
    if not rows:
        return
    k_values = sorted({int(fnum(r.get("k_cache"))) for r in rows})
    if len(k_values) < 2:
        return

    by: dict[str, dict[int, list[dict[str, str]]]] = defaultdict(lambda: defaultdict(list))
    for r in rows:
        by[r.get("method", "")][int(fnum(r.get("k_cache")))].append(r)

    w, h = 1040, 620
    x0, y0, pw, ph = 80, 105, 840, 320
    all_lat = [fnum(r.get("avg_e2e_ms")) for r in rows]
    ymax = nice_max(max(all_lat) * 1.2)
    xmin, xmax = min(k_values), max(k_values)
    if xmin == xmax:
        xmax = xmin + 1

    parts = svg_header(w, h)
    parts.append('<text class="title" x="40" y="42">Cache Size Tradeoff</text>')
    parts.append('<text class="subtitle" x="40" y="66">As RSU cache K grows, local/peer serving should reduce latency while storage ratio rises.</text>')
    draw_axes(parts, x0, y0, pw, ph, ymax, "Average latency")
    parts.append(f'<text class="axis" x="{x0+pw/2}" y="{y0+ph+58}" text-anchor="middle">Cache size K per RSU</text>')

    for k in k_values:
        x = x0 + pw * (k - xmin) / (xmax - xmin)
        parts.append(f'<line x1="{x:.1f}" y1="{y0}" x2="{x:.1f}" y2="{y0+ph}" stroke="{COLORS["grid"]}"/>')
        parts.append(f'<text class="tick" x="{x:.1f}" y="{y0+ph+24}" text-anchor="middle">{k}</text>')

    for m in METHOD_ORDER:
        pts = []
        for k in k_values:
            rs = by[m].get(k, [])
            if not rs:
                continue
            avg_lat = mean(fnum(r.get("avg_e2e_ms")) for r in rs)
            avg_store = mean(fnum(r.get("storage_ratio_vs_full")) for r in rs)
            x = x0 + pw * (k - xmin) / (xmax - xmin)
            y = y0 + ph - ph * avg_lat / ymax
            pts.append((x, y, avg_lat, avg_store, k))
        if not pts:
            continue
        color = COLORS[m]
        d = " ".join(("M" if i == 0 else "L") + f"{x:.1f},{y:.1f}" for i, (x, y, *_rest) in enumerate(pts))
        parts.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="3"/>')
        for x, y, avg_lat, avg_store, k in pts:
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" fill="{color}"/>')
            if m in ("samba-local", "samba-mpath"):
                parts.append(f'<text class="tick" x="{x+7:.1f}" y="{y-7:.1f}">{avg_store:.3f}x</text>')

    lx, ly = x0 + pw + 25, y0 + 20
    for i, m in enumerate([m for m in METHOD_ORDER if m in by]):
        parts.append(f'<line x1="{lx}" y1="{ly+i*25}" x2="{lx+24}" y2="{ly+i*25}" stroke="{COLORS[m]}" stroke-width="3"/>')
        parts.append(f'<text class="legend" x="{lx+32}" y="{ly+4+i*25}">{METHOD_LABEL[m]}</text>')
    parts.append(svg_footer())
    write_text(out, "\n".join(parts))


def plot_k_sweep_path_breakdown(summary: list[dict[str, str]], out: Path) -> None:
    rows = [r for r in summary if r.get("method") == "samba-mpath" and r.get("k_cache") not in ("", None)]
    if not rows:
        return
    k_values = sorted({int(fnum(r.get("k_cache"))) for r in rows})
    if len(k_values) < 2:
        return

    by_k: dict[int, list[dict[str, str]]] = defaultdict(list)
    for r in rows:
        by_k[int(fnum(r.get("k_cache")))].append(r)

    w, h = 980, 560
    x0, y0, pw, ph = 80, 100, 790, 310
    parts = svg_header(w, h)
    parts.append('<text class="title" x="40" y="42">MPath Hit Shift by Cache Size</text>')
    parts.append('<text class="subtitle" x="40" y="66">Larger K should move requests from External/IPFS into Local and Peer paths.</text>')
    parts.append(f'<line x1="{x0}" y1="{y0+ph}" x2="{x0+pw}" y2="{y0+ph}" stroke="#111827"/>')
    parts.append(f'<line x1="{x0}" y1="{y0}" x2="{x0}" y2="{y0+ph}" stroke="#111827"/>')
    for i in range(6):
        val = i * 20
        y = y0 + ph - ph * i / 5
        parts.append(f'<line x1="{x0}" y1="{y:.1f}" x2="{x0+pw}" y2="{y:.1f}" stroke="{COLORS["grid"]}"/>')
        parts.append(f'<text class="tick" x="{x0-8}" y="{y+4:.1f}" text-anchor="end">{val}%</text>')
    parts.append(f'<text class="axis" x="{x0-55}" y="{y0+ph/2}" transform="rotate(-90 {x0-55},{y0+ph/2})" text-anchor="middle">Query path ratio</text>')

    gap = pw / len(k_values)
    bar_w = min(70, gap * 0.5)
    for i, k in enumerate(k_values):
        rs = by_k[k]
        local = mean(fnum(r.get("local_hit_ratio")) for r in rs) * 100
        peer = mean(fnum(r.get("peer_hit_ratio")) for r in rs) * 100
        ext = mean(fnum(r.get("external_fetch_ratio")) for r in rs) * 100
        avg_lat = mean(fnum(r.get("avg_e2e_ms")) for r in rs)
        x = x0 + gap * i + gap / 2 - bar_w / 2
        y_base = y0 + ph
        for name, val, color in [("local", local, COLORS["local"]), ("peer", peer, COLORS["peer"]), ("external", ext, COLORS["external"])]:
            bh = ph * val / 100
            y_base -= bh
            parts.append(f'<rect x="{x:.1f}" y="{y_base:.1f}" width="{bar_w:.1f}" height="{bh:.1f}" fill="{color}" rx="2"/>')
        parts.append(f'<text class="label" x="{x+bar_w/2:.1f}" y="{y0+ph+24}" text-anchor="middle">K={k}</text>')
        parts.append(f'<text class="tick" x="{x+bar_w/2:.1f}" y="{y0+ph+43}" text-anchor="middle">{fmt_ms(avg_lat)}</text>')

    lx, ly = x0 + pw - 205, 87
    for j, (name, color) in enumerate([("Local", COLORS["local"]), ("Peer", COLORS["peer"]), ("External/IPFS", COLORS["external"])]):
        parts.append(f'<rect x="{lx}" y="{ly+j*22}" width="13" height="13" fill="{color}"/>')
        parts.append(f'<text class="legend" x="{lx+20}" y="{ly+11+j*22}">{name}</text>')
    parts.append(svg_footer())
    write_text(out, "\n".join(parts))


def plot_l_sweep_mpath(summary: list[dict[str, str]], out: Path) -> None:
    rows = [
        r for r in summary
        if r.get("method") == "samba-mpath" and r.get("mode") == "l_sweep" and r.get("l_path") not in ("", None)
    ]
    if not rows:
        return
    l_values = sorted({int(fnum(r.get("l_path"))) for r in rows})
    if len(l_values) < 2:
        return

    by_l: dict[int, list[dict[str, str]]] = defaultdict(list)
    for r in rows:
        by_l[int(fnum(r.get("l_path")))].append(r)

    w, h = 1040, 620
    x0, y0, pw, ph = 85, 105, 790, 310
    all_lat = [fnum(r.get("avg_e2e_ms")) for r in rows]
    ymax = nice_max(max(all_lat) * 1.2)
    xmin, xmax = min(l_values), max(l_values)
    if xmin == xmax:
        xmax = xmin + 1

    parts = svg_header(w, h)
    parts.append('<text class="title" x="40" y="42">MPath Budget L Sweep</text>')
    parts.append('<text class="subtitle" x="40" y="66">K is fixed; increasing L opens more materialized peer paths, reducing External/IPFS misses at the cost of path metadata.</text>')
    draw_axes(parts, x0, y0, pw, ph, ymax, "Average latency")
    parts.append(f'<text class="axis" x="{x0+pw/2}" y="{y0+ph+58}" text-anchor="middle">MPath budget L</text>')

    for L in l_values:
        x = x0 + pw * (L - xmin) / (xmax - xmin)
        parts.append(f'<line x1="{x:.1f}" y1="{y0}" x2="{x:.1f}" y2="{y0+ph}" stroke="{COLORS["grid"]}"/>')
        parts.append(f'<text class="tick" x="{x:.1f}" y="{y0+ph+24}" text-anchor="middle">{L}</text>')

    pts = []
    for L in l_values:
        rs = by_l[L]
        avg_lat = mean(fnum(r.get("avg_e2e_ms")) for r in rs)
        peer = mean(fnum(r.get("peer_hit_ratio")) for r in rs)
        ext = mean(fnum(r.get("external_fetch_ratio")) for r in rs)
        store = mean(fnum(r.get("storage_ratio_vs_full")) for r in rs)
        x = x0 + pw * (L - xmin) / (xmax - xmin)
        y = y0 + ph - ph * avg_lat / ymax
        pts.append((x, y, L, avg_lat, peer, ext, store))

    d = " ".join(("M" if i == 0 else "L") + f"{x:.1f},{y:.1f}" for i, (x, y, *_rest) in enumerate(pts))
    parts.append(f'<path d="{d}" fill="none" stroke="{COLORS["samba-mpath"]}" stroke-width="3"/>')
    for x, y, L, avg_lat, peer, ext, store in pts:
        parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="6" fill="{COLORS["samba-mpath"]}"/>')
        parts.append(f'<text class="tick" x="{x+8:.1f}" y="{y-8:.1f}">peer {peer*100:.0f}%</text>')
        parts.append(f'<text class="tick" x="{x+8:.1f}" y="{y+8:.1f}">ext {ext*100:.0f}%</text>')

    ytxt = y0 + ph + 88
    parts.append(f'<text class="subtitle" x="{x0}" y="{ytxt}">Storage note: MPath storage is included as pointer metadata; payload cache K is fixed.</text>')
    for idx, (_x, _y, L, avg_lat, peer, ext, store) in enumerate(pts[:5]):
        msg = f"L={L}: avg {fmt_ms(avg_lat)}, peer {peer*100:.1f}%, external {ext*100:.1f}%, storage {store:.3f}x"
        parts.append(f'<text class="axis" x="{x0}" y="{ytxt+22+idx*19}">{esc(msg)}</text>')

    parts.append(svg_footer())
    write_text(out, "\n".join(parts))


def budget_rows(summary: list[dict[str, str]]) -> list[dict[str, str]]:
    return [
        r for r in summary
        if r.get("mode") == "budget_grid" and r.get("method") == "samba-mpath"
        and r.get("demand_profile") not in ("", None)
    ]


def budget_all_rows(summary: list[dict[str, str]]) -> list[dict[str, str]]:
    return [
        r for r in summary
        if r.get("mode") == "budget_grid"
        and r.get("demand_profile") not in ("", None)
        and r.get("method") in METHOD_ORDER
    ]


def served_hit(r: dict[str, str]) -> float:
    raw = r.get("served_hit_ratio")
    if raw not in ("", None):
        return fnum(raw)
    return fnum(r.get("local_hit_ratio")) + fnum(r.get("peer_hit_ratio"))


def plot_budget_served_storage(summary: list[dict[str, str]], profile: str, out: Path) -> None:
    rows = [r for r in budget_rows(summary) if r.get("demand_profile") == profile]
    if not rows:
        return
    title_profile = "Dispersed workload (alpha=0.5)" if profile == "low" else "Concentrated workload (alpha=1.5)"
    subtitle = (
        "Each point is one K/L budget. X is storage vs Full; Y is served hit = local + peer."
    )
    w, h = 1040, 650
    x0, y0, pw, ph = 90, 105, 800, 360
    xmax = max(0.05, max(fnum(r.get("storage_ratio_vs_full")) for r in rows) * 1.15)
    xmax = min(1.05, max(xmax, 0.10))
    parts = svg_header(w, h)
    parts.append(f'<text class="title" x="40" y="42">{title_profile}: Served Hit vs Storage</text>')
    parts.append(f'<text class="subtitle" x="40" y="66">{subtitle}</text>')

    parts.append(f'<line x1="{x0}" y1="{y0+ph}" x2="{x0+pw}" y2="{y0+ph}" stroke="#111827" stroke-width="1"/>')
    parts.append(f'<line x1="{x0}" y1="{y0}" x2="{x0}" y2="{y0+ph}" stroke="#111827" stroke-width="1"/>')
    for i in range(6):
        yv = i * 20
        y = y0 + ph - ph * i / 5
        parts.append(f'<line x1="{x0}" y1="{y:.1f}" x2="{x0+pw}" y2="{y:.1f}" stroke="{COLORS["grid"]}" stroke-width="1"/>')
        parts.append(f'<text class="tick" x="{x0-8}" y="{y+4:.1f}" text-anchor="end">{yv}%</text>')
        xv = xmax * i / 5
        x = x0 + pw * i / 5
        parts.append(f'<line x1="{x:.1f}" y1="{y0}" x2="{x:.1f}" y2="{y0+ph}" stroke="{COLORS["grid"]}" stroke-width="1"/>')
        parts.append(f'<text class="tick" x="{x:.1f}" y="{y0+ph+24}" text-anchor="middle">{xv:.2f}</text>')
    parts.append(f'<text class="axis" x="{x0-58}" y="{y0+ph/2}" transform="rotate(-90 {x0-58},{y0+ph/2})" text-anchor="middle">Served hit ratio</text>')
    parts.append(f'<text class="axis" x="{x0+pw/2}" y="{y0+ph+58}" text-anchor="middle">Storage ratio vs Full</text>')

    # Baselines.
    parts.append(f'<line x1="{x0}" y1="{y0+ph}" x2="{x0+pw}" y2="{y0+ph}" stroke="#6B7280" stroke-width="2" stroke-dasharray="6 5"/>')
    parts.append(f'<text class="legend" x="{x0+8}" y="{y0+ph-8}">Light: served hit 0%</text>')
    if xmax >= 1.0:
        fx = x0 + pw * 1.0 / xmax
        parts.append(f'<circle cx="{fx:.1f}" cy="{y0:.1f}" r="7" fill="#F58518"/>')
        parts.append(f'<text class="legend" x="{fx-5:.1f}" y="{y0-12:.1f}" text-anchor="end">Full</text>')
    else:
        parts.append(f'<text class="legend" x="{x0+pw-8}" y="{y0+18}" text-anchor="end">Full = (1.0, 100%) outside this x-range</text>')

    k_values = sorted({int(fnum(r.get("k_cache"))) for r in rows})
    k_min, k_max = min(k_values), max(k_values)
    palette = ["#4C78A8", "#72B7B2", "#54A24B", "#EECA3B", "#F58518", "#E45756"]

    def color_for_k(k: int) -> str:
        if k_max == k_min:
            return palette[-1]
        idx = round((len(palette) - 1) * (k - k_min) / (k_max - k_min))
        return palette[max(0, min(len(palette) - 1, idx))]

    for r in rows:
        sx = fnum(r.get("storage_ratio_vs_full"))
        sy = served_hit(r)
        k = int(fnum(r.get("k_cache")))
        L = int(fnum(r.get("l_path")))
        x = x0 + pw * min(sx, xmax) / xmax
        y = y0 + ph - ph * min(1.0, sy)
        radius = 4 + min(9, max(0, L / max(1, k)) * 0.8)
        color = color_for_k(k)
        parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{radius:.1f}" fill="{color}" fill-opacity="0.78" stroke="#111827" stroke-width="0.7"/>')
        parts.append(f'<text class="tick" x="{x+7:.1f}" y="{y-7:.1f}">K{k}/L{L}</text>')

    lx, ly = x0 + pw + 26, y0 + 25
    parts.append(f'<text class="label" x="{lx}" y="{ly}">K color</text>')
    for i, k in enumerate(k_values):
        if i >= 8:
            break
        cy = ly + 24 + i * 21
        parts.append(f'<circle cx="{lx+8}" cy="{cy}" r="6" fill="{color_for_k(k)}"/>')
        parts.append(f'<text class="legend" x="{lx+24}" y="{cy+4}">K={k}</text>')
    parts.append(f'<text class="legend" x="{lx}" y="{ly+215}">point size ~ L/K</text>')
    parts.append(svg_footer())
    write_text(out, "\n".join(parts))


def plot_budget_k_hit_lines(summary: list[dict[str, str]], out: Path) -> None:
    rows = budget_rows(summary)
    if not rows:
        return
    profiles = sorted({r.get("demand_profile", "") for r in rows})
    k_values = sorted({int(fnum(r.get("k_cache"))) for r in rows})
    if len(k_values) < 2:
        return

    selected: dict[tuple[str, int], dict[str, str]] = {}
    for prof in profiles:
        for k in k_values:
            rs = [r for r in rows if r.get("demand_profile") == prof and int(fnum(r.get("k_cache"))) == k]
            if not rs:
                continue
            # Use L closest to 4K to show K effect while keeping L>K.
            selected[(prof, k)] = min(rs, key=lambda r: abs((fnum(r.get("l_path")) / max(1, k)) - 4.0))

    w, h = 1040, 610
    x0, y0, pw, ph = 85, 105, 790, 320
    xmin, xmax = min(k_values), max(k_values)
    if xmin == xmax:
        xmax = xmin + 1
    parts = svg_header(w, h)
    parts.append('<text class="title" x="40" y="42">K Budget Effect Under Two Demand Skews</text>')
    parts.append('<text class="subtitle" x="40" y="66">L is chosen near 4K. High-skew workloads should gain local hits with smaller K; low-skew workloads rely more on peer paths.</text>')
    draw_ratio_axes(parts, x0, y0, pw, ph, "Serving path ratio")
    parts.append(f'<text class="axis" x="{x0+pw/2}" y="{y0+ph+58}" text-anchor="middle">Per-RSU payload cache K</text>')

    for k in k_values:
        x = x0 + pw * (k - xmin) / (xmax - xmin)
        parts.append(f'<line x1="{x:.1f}" y1="{y0}" x2="{x:.1f}" y2="{y0+ph}" stroke="{COLORS["grid"]}"/>')
        parts.append(f'<text class="tick" x="{x:.1f}" y="{y0+ph+24}" text-anchor="middle">{k}</text>')

    metrics = [
        ("local_hit_ratio", "Local", COLORS["local"]),
        ("peer_hit_ratio", "Peer", COLORS["peer"]),
        ("external_fetch_ratio", "External", COLORS["external"]),
    ]
    for prof in profiles:
        dash = "" if prof == "high" else ' stroke-dasharray="7 5"'
        for key, _label, color in metrics:
            pts = []
            for k in k_values:
                r = selected.get((prof, k))
                if not r:
                    continue
                x = x0 + pw * (k - xmin) / (xmax - xmin)
                y = y0 + ph - ph * fnum(r.get(key)) 
                pts.append((x, y))
            if len(pts) >= 2:
                d = " ".join(("M" if i == 0 else "L") + f"{x:.1f},{y:.1f}" for i, (x, y) in enumerate(pts))
                parts.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="3"{dash}/>')
                for x, y in pts:
                    parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="{color}"/>')

    lx, ly = x0 + pw + 22, y0 + 20
    for i, (_key, label, color) in enumerate(metrics):
        parts.append(f'<line x1="{lx}" y1="{ly+i*24}" x2="{lx+24}" y2="{ly+i*24}" stroke="{color}" stroke-width="3"/>')
        parts.append(f'<text class="legend" x="{lx+32}" y="{ly+4+i*24}">{label}</text>')
    ly2 = ly + 95
    parts.append(f'<line x1="{lx}" y1="{ly2}" x2="{lx+28}" y2="{ly2}" stroke="#374151" stroke-width="3"/>')
    parts.append(f'<text class="legend" x="{lx+36}" y="{ly2+4}">high skew</text>')
    parts.append(f'<line x1="{lx}" y1="{ly2+24}" x2="{lx+28}" y2="{ly2+24}" stroke="#374151" stroke-width="3" stroke-dasharray="7 5"/>')
    parts.append(f'<text class="legend" x="{lx+36}" y="{ly2+28}">low skew</text>')
    parts.append(svg_footer())
    write_text(out, "\n".join(parts))


def plot_budget_l_hit_lines(summary: list[dict[str, str]], out: Path) -> None:
    rows = budget_rows(summary)
    if not rows:
        return
    profiles = sorted({r.get("demand_profile", "") for r in rows})
    k_values = sorted({int(fnum(r.get("k_cache"))) for r in rows})
    if not k_values:
        return
    k_focus = 50 if 50 in k_values else k_values[len(k_values) // 2]
    l_values = sorted({int(fnum(r.get("l_path"))) for r in rows if int(fnum(r.get("k_cache"))) == k_focus})
    if len(l_values) < 2:
        return

    by: dict[tuple[str, int], dict[str, str]] = {}
    for prof in profiles:
        for L in l_values:
            rs = [
                r for r in rows
                if r.get("demand_profile") == prof
                and int(fnum(r.get("k_cache"))) == k_focus
                and int(fnum(r.get("l_path"))) == L
            ]
            if rs:
                by[(prof, L)] = rs[0]

    w, h = 1040, 610
    x0, y0, pw, ph = 85, 105, 790, 320
    xmin, xmax = min(l_values), max(l_values)
    if xmin == xmax:
        xmax = xmin + 1
    parts = svg_header(w, h)
    parts.append('<text class="title" x="40" y="42">L Budget Effect Under Two Demand Skews</text>')
    parts.append(f'<text class="subtitle" x="40" y="66">K is fixed at {k_focus}. Increasing L expands the warm peer-path set without turning RSUs into full nodes.</text>')
    draw_ratio_axes(parts, x0, y0, pw, ph, "Serving path ratio")
    parts.append(f'<text class="axis" x="{x0+pw/2}" y="{y0+ph+58}" text-anchor="middle">Shard-level MPath budget L</text>')

    for L in l_values:
        x = x0 + pw * (L - xmin) / (xmax - xmin)
        parts.append(f'<line x1="{x:.1f}" y1="{y0}" x2="{x:.1f}" y2="{y0+ph}" stroke="{COLORS["grid"]}"/>')
        parts.append(f'<text class="tick" x="{x:.1f}" y="{y0+ph+24}" text-anchor="middle">{L}</text>')

    metrics = [
        ("local_hit_ratio", "Local", COLORS["local"]),
        ("peer_hit_ratio", "Peer", COLORS["peer"]),
        ("external_fetch_ratio", "External", COLORS["external"]),
    ]
    for prof in profiles:
        dash = "" if prof == "high" else ' stroke-dasharray="7 5"'
        for key, _label, color in metrics:
            pts = []
            for L in l_values:
                r = by.get((prof, L))
                if not r:
                    continue
                x = x0 + pw * (L - xmin) / (xmax - xmin)
                y = y0 + ph - ph * fnum(r.get(key))
                pts.append((x, y))
            if len(pts) >= 2:
                d = " ".join(("M" if i == 0 else "L") + f"{x:.1f},{y:.1f}" for i, (x, y) in enumerate(pts))
                parts.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="3"{dash}/>')
                for x, y in pts:
                    parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="{color}"/>')

    lx, ly = x0 + pw + 22, y0 + 20
    for i, (_key, label, color) in enumerate(metrics):
        parts.append(f'<line x1="{lx}" y1="{ly+i*24}" x2="{lx+24}" y2="{ly+i*24}" stroke="{color}" stroke-width="3"/>')
        parts.append(f'<text class="legend" x="{lx+32}" y="{ly+4+i*24}">{label}</text>')
    ly2 = ly + 95
    parts.append(f'<line x1="{lx}" y1="{ly2}" x2="{lx+28}" y2="{ly2}" stroke="#374151" stroke-width="3"/>')
    parts.append(f'<text class="legend" x="{lx+36}" y="{ly2+4}">high skew</text>')
    parts.append(f'<line x1="{lx}" y1="{ly2+24}" x2="{lx+28}" y2="{ly2+24}" stroke="#374151" stroke-width="3" stroke-dasharray="7 5"/>')
    parts.append(f'<text class="legend" x="{lx+36}" y="{ly2+28}">low skew</text>')
    parts.append(svg_footer())
    write_text(out, "\n".join(parts))


def plot_budget_l2_three_panel(summary: list[dict[str, str]], out: Path) -> None:
    rows = [
        r for r in budget_all_rows(summary)
        if int(fnum(r.get("l_path"))) == int(fnum(r.get("k_cache"))) * 2
    ]
    if not rows:
        return

    profiles = [p for p in ["high", "low"] if any(r.get("demand_profile") == p for r in rows)]
    k_values = sorted({int(fnum(r.get("k_cache"))) for r in rows})
    if len(k_values) < 2:
        return
    xmin, xmax = min(k_values), max(k_values)
    if xmin == xmax:
        xmax = xmin + 1

    by: dict[tuple[str, int, str], dict[str, str]] = {}
    for r in rows:
        by[(r.get("demand_profile", ""), int(fnum(r.get("k_cache"))), r.get("method", ""))] = r

    w, h = 1240, 980
    x0, pw = 92, 890
    panel_h = 205
    y_panels = [110, 405, 700]
    parts = svg_header(w, h)
    parts.append('<text class="title" x="40" y="42">Budget Grid at L = 2K</text>')
    parts.append('<text class="subtitle" x="40" y="66">Same query workload inside each skew profile; K changes payload materialization and L changes the MPath budget proportionally.</text>')

    def draw_panel_axes(y0: int, ymax: float, ylabel: str, percent: bool = False) -> None:
        parts.append(f'<line x1="{x0}" y1="{y0+panel_h}" x2="{x0+pw}" y2="{y0+panel_h}" stroke="#111827"/>')
        parts.append(f'<line x1="{x0}" y1="{y0}" x2="{x0}" y2="{y0+panel_h}" stroke="#111827"/>')
        for i in range(6):
            val = ymax * i / 5
            y = y0 + panel_h - panel_h * i / 5
            label = f"{int(round(val * 100))}%" if percent else fmt_ms(val)
            parts.append(f'<line x1="{x0}" y1="{y:.1f}" x2="{x0+pw}" y2="{y:.1f}" stroke="{COLORS["grid"]}"/>')
            parts.append(f'<text class="tick" x="{x0-8}" y="{y+4:.1f}" text-anchor="end">{label}</text>')
        for k in k_values:
            x = x0 + pw * (k - xmin) / (xmax - xmin)
            parts.append(f'<line x1="{x:.1f}" y1="{y0}" x2="{x:.1f}" y2="{y0+panel_h}" stroke="{COLORS["grid"]}" stroke-opacity="0.65"/>')
            parts.append(f'<text class="tick" x="{x:.1f}" y="{y0+panel_h+22}" text-anchor="middle">{k}</text>')
        parts.append(f'<text class="axis" x="{x0-60}" y="{y0+panel_h/2}" transform="rotate(-90 {x0-60},{y0+panel_h/2})" text-anchor="middle">{esc(ylabel)}</text>')

    def plot_line(y0: int, values: list[tuple[int, float]], ymax: float, color: str, dash: bool = False, width: int = 3) -> None:
        pts = []
        for k, val in values:
            x = x0 + pw * (k - xmin) / (xmax - xmin)
            y = y0 + panel_h - panel_h * min(max(val, 0.0), ymax) / ymax
            pts.append((x, y))
        if len(pts) < 2:
            return
        d = " ".join(("M" if i == 0 else "L") + f"{x:.1f},{y:.1f}" for i, (x, y) in enumerate(pts))
        dash_attr = ' stroke-dasharray="7 5"' if dash else ""
        parts.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{width}"{dash_attr}/>')
        for x, y in pts:
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="{color}" stroke="#111827" stroke-width="0.5"/>')

    # 3a: local/peer hit split for SAMBA-MPath.
    y0 = y_panels[0]
    draw_panel_axes(y0, 1.0, "Hit ratio", percent=True)
    parts.append(f'<text class="label" x="{x0}" y="{y0-18}">3a. Local and peer hit ratio</text>')
    for profile in profiles:
        dash = profile == "low"
        vals_local = []
        vals_peer = []
        for k in k_values:
            r = by.get((profile, k, "samba-mpath"))
            if not r:
                continue
            vals_local.append((k, fnum(r.get("local_hit_ratio"))))
            vals_peer.append((k, fnum(r.get("peer_hit_ratio"))))
        plot_line(y0, vals_local, 1.0, COLORS["local"], dash=dash)
        plot_line(y0, vals_peer, 1.0, COLORS["peer"], dash=dash)

    # 3b: latency for all methods.
    y0 = y_panels[1]
    lat_vals = [fnum(r.get("avg_e2e_ms")) for r in rows]
    ymax = nice_max(max(lat_vals) * 1.15 if lat_vals else 1.0)
    draw_panel_axes(y0, ymax, "Average latency")
    parts.append(f'<text class="label" x="{x0}" y="{y0-18}">3b. End-to-end latency</text>')
    for profile in profiles:
        dash = profile == "low"
        for method in METHOD_ORDER:
            vals = []
            for k in k_values:
                r = by.get((profile, k, method))
                if r:
                    vals.append((k, fnum(r.get("avg_e2e_ms"))))
            plot_line(y0, vals, ymax, COLORS[method], dash=dash, width=2)

    # 3c: storage ratio by method. Average both skews when duplicated.
    y0 = y_panels[2]
    storage_by_method_k: dict[tuple[str, int], list[float]] = defaultdict(list)
    for r in rows:
        storage_by_method_k[(r.get("method", ""), int(fnum(r.get("k_cache"))))].append(fnum(r.get("storage_ratio_vs_full")))
    storage_max = max([max(vs) for vs in storage_by_method_k.values()] + [1.0])
    ymax = max(1.0, min(1.05, storage_max * 1.12))
    draw_panel_axes(y0, ymax, "Storage vs Full", percent=True)
    parts.append(f'<text class="label" x="{x0}" y="{y0-18}">3c. Storage footprint</text>')
    for method in METHOD_ORDER:
        vals = []
        for k in k_values:
            vs = storage_by_method_k.get((method, k), [])
            if vs:
                vals.append((k, mean(vs)))
        plot_line(y0, vals, ymax, COLORS[method], dash=False, width=3)
    parts.append(f'<text class="axis" x="{x0+pw/2}" y="{y_panels[-1]+panel_h+58}" text-anchor="middle">Per-RSU payload cache budget K, with MPath budget L=2K</text>')

    lx, ly = x0 + pw + 28, y_panels[0] + 5
    parts.append(f'<text class="label" x="{lx}" y="{ly}">Hit panel</text>')
    parts.append(f'<line x1="{lx}" y1="{ly+24}" x2="{lx+28}" y2="{ly+24}" stroke="{COLORS["local"]}" stroke-width="3"/>')
    parts.append(f'<text class="legend" x="{lx+36}" y="{ly+28}">local</text>')
    parts.append(f'<line x1="{lx}" y1="{ly+48}" x2="{lx+28}" y2="{ly+48}" stroke="{COLORS["peer"]}" stroke-width="3"/>')
    parts.append(f'<text class="legend" x="{lx+36}" y="{ly+52}">peer</text>')
    parts.append(f'<line x1="{lx}" y1="{ly+82}" x2="{lx+28}" y2="{ly+82}" stroke="#374151" stroke-width="3"/>')
    parts.append(f'<text class="legend" x="{lx+36}" y="{ly+86}">alpha=1.5</text>')
    parts.append(f'<line x1="{lx}" y1="{ly+106}" x2="{lx+28}" y2="{ly+106}" stroke="#374151" stroke-width="3" stroke-dasharray="7 5"/>')
    parts.append(f'<text class="legend" x="{lx+36}" y="{ly+110}">alpha=0.5</text>')

    ly2 = y_panels[1] + 5
    parts.append(f'<text class="label" x="{lx}" y="{ly2}">Latency/storage</text>')
    for i, method in enumerate(METHOD_ORDER):
        yy = ly2 + 24 + i * 22
        parts.append(f'<line x1="{lx}" y1="{yy}" x2="{lx+28}" y2="{yy}" stroke="{COLORS[method]}" stroke-width="3"/>')
        parts.append(f'<text class="legend" x="{lx+36}" y="{yy+4}">{METHOD_LABEL[method]}</text>')

    parts.append(svg_footer())
    write_text(out, "\n".join(parts))


def write_plot_summary(summary: list[dict[str, str]], out: Path) -> None:
    fields = [
        "scenario", "mode", "demand_profile", "method", "hit_ratio", "k_cache", "l_path", "overlap_ratio",
        "zipf_alpha",
        "avg_e2e_ms", "p95_e2e_ms",
        "local_hit_ratio", "peer_hit_ratio", "served_hit_ratio", "external_fetch_ratio",
        "metadata_bytes", "cached_payload_bytes", "mpath_router_bytes",
        "storage_ratio_vs_full", "storage_bytes",
    ]
    with out.open("w", newline="", encoding="utf-8") as fp:
        w = csv.DictWriter(fp, fieldnames=fields)
        w.writeheader()
        for r in summary:
            w.writerow({k: r.get(k, "") for k in fields})


def main() -> None:
    ap = argparse.ArgumentParser(description="Generate paper-style SVG plots from SAMBA-MPath result CSVs")
    ap.add_argument("--input-dir", default="./results_real_smoke_w1")
    ap.add_argument("--output-dir", default="")
    args = ap.parse_args()

    in_dir = Path(args.input_dir)
    out_dir = Path(args.output_dir) if args.output_dir else in_dir / "figures_paper"
    out_dir.mkdir(parents=True, exist_ok=True)

    summary = read_csv(in_dir / "query_summary.csv")
    overhead = read_csv(in_dir / "fabric_overhead.csv")
    if not summary:
        raise SystemExit(f"missing or empty query_summary.csv in {in_dir}")

    plot_method_latency(summary, out_dir / "fig1_method_latency.svg")
    plot_fabric_overhead(overhead, out_dir / "fig2_fabric_overhead.svg")
    plot_peer_external_effect(summary, out_dir / "fig3_peer_external_effect.svg")
    plot_latency_storage_tradeoff(summary, out_dir / "fig4_latency_storage_tradeoff.svg")
    plot_k_sweep_latency_storage(summary, out_dir / "fig5_k_sweep_latency_storage.svg")
    plot_k_sweep_path_breakdown(summary, out_dir / "fig6_k_sweep_path_breakdown.svg")
    plot_l_sweep_mpath(summary, out_dir / "fig7_l_sweep_mpath.svg")
    plot_budget_k_hit_lines(summary, out_dir / "fig8_budget_k_hit_lines.svg")
    plot_budget_l_hit_lines(summary, out_dir / "fig9_budget_l_hit_lines.svg")
    plot_budget_served_storage(summary, "low", out_dir / "fig10_budget_low_served_storage.svg")
    plot_budget_served_storage(summary, "high", out_dir / "fig11_budget_high_served_storage.svg")
    plot_budget_l2_three_panel(summary, out_dir / "fig12_budget_l2_three_panel.svg")
    write_plot_summary(summary, out_dir / "paper_plot_summary.csv")

    print(f"[OK] wrote figures to {out_dir}")
    for p in sorted(out_dir.glob("*")):
        print(" ", p)


if __name__ == "__main__":
    main()
