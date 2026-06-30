#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import html
from collections import defaultdict
from pathlib import Path
from statistics import mean
from typing import Any


COLORS = {
    3: "#4C78A8",
    5: "#54A24B",
    10: "#E45756",
    "1.0": "#4C78A8",
    "1.5": "#72B7B2",
    "2.0": "#54A24B",
    "2.5": "#F58518",
    "3.0": "#E45756",
    "0.5": "#4C78A8",
    "0.6": "#54A24B",
    "0.8": "#E45756",
    "grid": "#D8DEE9",
}


def fnum(v: Any, default: float = 0.0) -> float:
    try:
        if v is None or v == "":
            return default
        return float(v)
    except Exception:
        return default


def esc(v: Any) -> str:
    return html.escape(str(v), quote=True)


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as fp:
        return list(csv.DictReader(fp))


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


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


def line_path(points: list[tuple[float, float]]) -> str:
    return " ".join(("M" if i == 0 else "L") + f"{x:.1f},{y:.1f}" for i, (x, y) in enumerate(points))


def draw_ratio_panel(
    parts: list[str],
    x0: int,
    y0: int,
    w: int,
    h: int,
    title: str,
    x_values: list[float],
    series: dict[str, list[tuple[float, float]]],
    color_of,
    ylabel: str,
    xlabel: str,
    ymax: float = 1.0,
) -> None:
    xmin, xmax = min(x_values), max(x_values)
    if xmin == xmax:
        xmax = xmin + 1.0
    parts.append(f'<text class="label" x="{x0}" y="{y0-18}">{esc(title)}</text>')
    parts.append(f'<line x1="{x0}" y1="{y0+h}" x2="{x0+w}" y2="{y0+h}" stroke="#111827"/>')
    parts.append(f'<line x1="{x0}" y1="{y0}" x2="{x0}" y2="{y0+h}" stroke="#111827"/>')
    for i in range(6):
        yv = ymax * i / 5
        y = y0 + h - h * i / 5
        parts.append(f'<line x1="{x0}" y1="{y:.1f}" x2="{x0+w}" y2="{y:.1f}" stroke="{COLORS["grid"]}"/>')
        parts.append(f'<text class="tick" x="{x0-8}" y="{y+4:.1f}" text-anchor="end">{int(round(yv*100))}%</text>')
    for xv in x_values:
        x = x0 + w * (xv - xmin) / (xmax - xmin)
        parts.append(f'<line x1="{x:.1f}" y1="{y0}" x2="{x:.1f}" y2="{y0+h}" stroke="{COLORS["grid"]}" stroke-opacity="0.65"/>')
        label = f"{xv:g}"
        parts.append(f'<text class="tick" x="{x:.1f}" y="{y0+h+22}" text-anchor="middle">{label}</text>')
    parts.append(f'<text class="axis" x="{x0-56}" y="{y0+h/2}" transform="rotate(-90 {x0-56},{y0+h/2})" text-anchor="middle">{esc(ylabel)}</text>')
    parts.append(f'<text class="axis" x="{x0+w/2}" y="{y0+h+54}" text-anchor="middle">{esc(xlabel)}</text>')

    for name, vals in series.items():
        pts = []
        for xv, yv in vals:
            x = x0 + w * (xv - xmin) / (xmax - xmin)
            y = y0 + h - h * min(max(yv, 0.0), ymax) / ymax
            pts.append((x, y))
        if len(pts) < 2:
            continue
        color = color_of(name)
        parts.append(f'<path d="{line_path(pts)}" fill="none" stroke="{color}" stroke-width="3"/>')
        for x, y in pts:
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="{color}" stroke="#111827" stroke-width="0.5"/>')


def l_ratio(row: dict[str, str]) -> float:
    k = fnum(row.get("k_cache"))
    return fnum(row.get("l_path")) / k if k else 0.0


def key_ratio(v: float) -> str:
    return f"{v:.1f}"


def plot_l_ratio_peer(rows: list[dict[str, str]], out: Path, k_focus: int, lambda_focus: float) -> None:
    filtered = [
        r for r in rows
        if r.get("demand_model", "global") == "global"
        and int(fnum(r.get("k_cache"))) == k_focus
        and abs(fnum(r.get("lambda_decay")) - lambda_focus) < 1e-9
    ]
    if not filtered:
        return
    w, h = 1240, 560
    parts = svg_header(w, h)
    parts.append('<text class="title" x="40" y="42">L/K Path Budget Sensitivity by RSU Count</text>')
    parts.append(f'<text class="subtitle" x="40" y="66">Global moving hotspot workload, K={k_focus}, lambda={lambda_focus}. Y shows peer-hit ratio only.</text>')
    panels = [(70, 115, 500, 300, 1.5), (680, 115, 500, 300, 0.5)]
    for x0, y0, pw, ph, alpha in panels:
        sub = [r for r in filtered if abs(fnum(r.get("alpha")) - alpha) < 1e-9]
        ratios = sorted({round(l_ratio(r), 3) for r in sub})
        series: dict[str, list[tuple[float, float]]] = defaultdict(list)
        for rsu in sorted({int(fnum(r.get("n_rsus"))) for r in sub}):
            vals = sorted(
                [(l_ratio(r), fnum(r.get("peer_hit_ratio"))) for r in sub if int(fnum(r.get("n_rsus"))) == rsu],
                key=lambda x: x[0],
            )
            series[f"RSU={rsu}"] = vals
        draw_ratio_panel(
            parts, x0, y0, pw, ph,
            f"alpha={alpha}",
            ratios,
            series,
            lambda name: COLORS.get(int(name.split("=")[1]), "#111827"),
            "Peer hit ratio",
            "L / K",
            ymax=1.0,
        )
    lx, ly = 70, 500
    for i, rsu in enumerate(sorted({int(fnum(r.get("n_rsus"))) for r in filtered})):
        x = lx + i * 105
        parts.append(f'<line x1="{x}" y1="{ly}" x2="{x+28}" y2="{ly}" stroke="{COLORS.get(rsu)}" stroke-width="3"/>')
        parts.append(f'<text class="legend" x="{x+36}" y="{ly+4}">RSU={rsu}</text>')
    parts.append(svg_footer())
    write_text(out, "\n".join(parts))


def plot_k_ratio_served(rows: list[dict[str, str]], out: Path, rsu_focus: int, alpha_focus: float, lambda_focus: float) -> None:
    filtered = [
        r for r in rows
        if r.get("demand_model", "global") == "global"
        and int(fnum(r.get("n_rsus"))) == rsu_focus
        and abs(fnum(r.get("alpha")) - alpha_focus) < 1e-9
        and abs(fnum(r.get("lambda_decay")) - lambda_focus) < 1e-9
    ]
    if not filtered:
        return
    k_values = sorted({int(fnum(r.get("k_cache"))) for r in filtered})
    ratios = sorted({round(l_ratio(r), 3) for r in filtered})
    w, h = 960, 610
    x0, y0, pw, ph = 90, 110, 720, 330
    parts = svg_header(w, h)
    parts.append('<text class="title" x="40" y="42">K and L/K Joint Effect</text>')
    parts.append(f'<text class="subtitle" x="40" y="66">Global workload, RSU={rsu_focus}, alpha={alpha_focus}, lambda={lambda_focus}. X is per-RSU cache budget K.</text>')
    series: dict[str, list[tuple[float, float]]] = {}
    for ratio in ratios:
        vals = []
        for k in k_values:
            matches = [r for r in filtered if int(fnum(r.get("k_cache"))) == k and abs(l_ratio(r) - ratio) < 1e-9]
            if matches:
                vals.append((float(k), mean(fnum(r.get("served_hit_ratio")) for r in matches)))
        series[key_ratio(ratio)] = vals
    draw_ratio_panel(
        parts, x0, y0, pw, ph,
        "served hit by K and L/K",
        [float(k) for k in k_values],
        series,
        lambda name: COLORS.get(name, "#111827"),
        "Served hit ratio",
        "K cache entries per RSU",
        ymax=1.0,
    )
    lx, ly = x0 + pw + 28, y0 + 10
    parts.append(f'<text class="label" x="{lx}" y="{ly}">L/K</text>')
    for i, ratio in enumerate(ratios):
        name = key_ratio(ratio)
        yy = ly + 28 + i * 23
        parts.append(f'<line x1="{lx}" y1="{yy}" x2="{lx+28}" y2="{yy}" stroke="{COLORS.get(name, "#111827")}" stroke-width="3"/>')
        parts.append(f'<text class="legend" x="{lx+36}" y="{yy+4}">{name}</text>')
    parts.append(svg_footer())
    write_text(out, "\n".join(parts))


def plot_lambda_sensitivity(rows: list[dict[str, str]], out: Path, rsu_focus: int, k_focus: int, alpha_focus: float) -> None:
    lambdas = sorted({fnum(r.get("lambda_decay")) for r in rows})
    if len(lambdas) < 2:
        return
    filtered = [
        r for r in rows
        if r.get("demand_model", "global") == "global"
        and int(fnum(r.get("n_rsus"))) == rsu_focus
        and int(fnum(r.get("k_cache"))) == k_focus
        and abs(fnum(r.get("alpha")) - alpha_focus) < 1e-9
    ]
    if not filtered:
        return
    ratios = sorted({round(l_ratio(r), 3) for r in filtered})
    series: dict[str, list[tuple[float, float]]] = {}
    for lam in lambdas:
        vals = sorted(
            [(l_ratio(r), fnum(r.get("peer_hit_ratio"))) for r in filtered if abs(fnum(r.get("lambda_decay")) - lam) < 1e-9],
            key=lambda x: x[0],
        )
        if vals:
            series[key_ratio(lam)] = vals
    w, h = 900, 560
    parts = svg_header(w, h)
    parts.append('<text class="title" x="40" y="42">Lambda Sensitivity</text>')
    parts.append(f'<text class="subtitle" x="40" y="66">RSU={rsu_focus}, K={k_focus}, alpha={alpha_focus}. Lines compare G/F decay lambda.</text>')
    draw_ratio_panel(
        parts, 90, 115, 640, 300,
        "peer hit by lambda",
        ratios,
        series,
        lambda name: COLORS.get(name, "#111827"),
        "Peer hit ratio",
        "L / K",
        ymax=1.0,
    )
    lx, ly = 760, 135
    parts.append(f'<text class="label" x="{lx}" y="{ly}">lambda</text>')
    for i, name in enumerate(series):
        yy = ly + 28 + i * 24
        parts.append(f'<line x1="{lx}" y1="{yy}" x2="{lx+28}" y2="{yy}" stroke="{COLORS.get(name, "#111827")}" stroke-width="3"/>')
        parts.append(f'<text class="legend" x="{lx+36}" y="{yy+4}">{name}</text>')
    parts.append(svg_footer())
    write_text(out, "\n".join(parts))


def write_summary(rows: list[dict[str, str]], out: Path) -> None:
    fields = [
        "n_rsus", "demand_model", "alpha", "lambda_decay", "k_cache", "l_path",
        "l_over_k", "local_hit_ratio", "peer_hit_ratio", "served_hit_ratio",
        "external_fetch_ratio", "mpath_entries_final", "holder_refs_final",
    ]
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as fp:
        w = csv.DictWriter(fp, fieldnames=fields)
        w.writeheader()
        for r in rows:
            rr = dict(r)
            rr["l_over_k"] = f"{l_ratio(r):.3f}"
            w.writerow({k: rr.get(k, "") for k in fields})


def main() -> None:
    ap = argparse.ArgumentParser(description="Plot auxiliary K/L simulation CSVs")
    ap.add_argument("--input", default="./results_l_sim/kl_ratio_rsu_scaling.csv")
    ap.add_argument("--output-dir", default="")
    ap.add_argument("--k-focus", type=int, default=100)
    ap.add_argument("--rsu-focus", type=int, default=10)
    ap.add_argument("--alpha-focus", type=float, default=0.5)
    ap.add_argument("--lambda-focus", type=float, default=0.8)
    args = ap.parse_args()

    inp = Path(args.input)
    out_dir = Path(args.output_dir) if args.output_dir else inp.parent / "figures_aux"
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = read_csv(inp)
    if not rows:
        raise SystemExit(f"empty input: {inp}")

    plot_l_ratio_peer(rows, out_dir / "fig_aux1_l_ratio_peer_by_rsu.svg", args.k_focus, args.lambda_focus)
    plot_k_ratio_served(rows, out_dir / "fig_aux2_k_lratio_served.svg", args.rsu_focus, args.alpha_focus, args.lambda_focus)
    plot_lambda_sensitivity(rows, out_dir / "fig_aux3_lambda_peer.svg", args.rsu_focus, args.k_focus, args.alpha_focus)
    write_summary(rows, out_dir / "aux_plot_summary.csv")

    print(f"[OK] wrote auxiliary figures to {out_dir}")
    for p in sorted(out_dir.glob("*")):
        print(" ", p)


if __name__ == "__main__":
    main()
