#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import html
from pathlib import Path
from typing import Any


RSU_COLORS = {
    "3": "#1f77b4",
    "5": "#ff7f0e",
    "10": "#d62728",
}


def esc(v: Any) -> str:
    return html.escape(str(v), quote=True)


def fnum(v: Any, default: float = 0.0) -> float:
    try:
        if v is None or v == "":
            return default
        return float(v)
    except Exception:
        return default


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as fp:
        return list(csv.DictReader(fp))


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def l_over_k(row: dict[str, str]) -> float:
    k = fnum(row.get("k_cache"))
    return fnum(row.get("l_path")) / k if k else 0.0


def line_path(points: list[tuple[float, float]]) -> str:
    return " ".join(("M" if i == 0 else "L") + f"{x:.2f},{y:.2f}" for i, (x, y) in enumerate(points))


def main() -> None:
    parser = argparse.ArgumentParser(description="Draw alpha-panel K vs hit ratio plot")
    parser.add_argument("--input", default="./results_l_sim/kl_ratio_alpha3_rsu_scaling.csv")
    parser.add_argument("--output", default="./results_l_sim/figures_alpha3/fig_alpha_panel_k_hit.svg")
    parser.add_argument("--lambda-focus", type=float, default=0.8)
    parser.add_argument("--line-l-ratio", type=float, default=2.0)
    args = parser.parse_args()

    rows = [
        r for r in read_csv(Path(args.input))
        if r.get("demand_model", "global") == "global"
        and abs(fnum(r.get("lambda_decay")) - args.lambda_focus) < 1e-9
        and r.get("alpha") in {"1.5", "1.0", "0.5"}
        and r.get("n_rsus") in RSU_COLORS
    ]

    alphas = ["1.5", "1.0", "0.5"]
    rsus = ["3", "5", "10"]
    k_values = sorted({int(fnum(r.get("k_cache"))) for r in rows})
    x_min, x_max = min(k_values), max(k_values)
    y_min, y_max = 0.0, 0.9

    width, height = 690, 250
    left, right, top, bottom = 42, 12, 25, 50
    gap = 24
    panel_w = (width - left - right - 2 * gap) / 3
    panel_h = height - top - bottom

    def xmap(k: float, x0: float) -> float:
        return x0 + panel_w * (k - x_min) / (x_max - x_min)

    def ymap(v: float) -> float:
        return top + panel_h - panel_h * (v - y_min) / (y_max - y_min)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="7.1in" height="2.58in" viewBox="0 0 {width} {height}">',
        "<style>",
        "text{font-family:Times New Roman,Times,serif;fill:#111827;font-size:10px}",
        ".title{font-size:12px;font-weight:bold}",
        ".panel{font-size:11px;font-weight:bold}",
        ".axis{font-size:10px}",
        ".tick{font-size:8.5px;fill:#4b5563}",
        ".legend{font-size:9px}",
        "</style>",
        f'<text class="title" x="{left}" y="13">K/L Budget Sensitivity under Different Zipf Skews</text>',
    ]

    for idx, alpha in enumerate(alphas):
        x0 = left + idx * (panel_w + gap)
        parts.append(f'<text class="panel" x="{x0}" y="{top-6}">α={alpha}</text>')
        parts.append(f'<rect x="{x0:.2f}" y="{top}" width="{panel_w:.2f}" height="{panel_h}" fill="white" stroke="#111827" stroke-width="0.75"/>')

        for yv in [0.0, 0.2, 0.4, 0.6, 0.8]:
            y = ymap(yv)
            parts.append(f'<line x1="{x0:.2f}" y1="{y:.2f}" x2="{x0+panel_w:.2f}" y2="{y:.2f}" stroke="#e5e7eb" stroke-width="0.65"/>')
            if idx == 0:
                parts.append(f'<text class="tick" x="{x0-5:.2f}" y="{y+3:.2f}" text-anchor="end">{int(yv*100)}%</text>')

        for k in k_values:
            x = xmap(k, x0)
            parts.append(f'<line x1="{x:.2f}" y1="{top}" x2="{x:.2f}" y2="{top+panel_h}" stroke="#f1f5f9" stroke-width="0.55"/>')
            # Avoid unreadable labels on all panels; each panel gets compact K labels.
            label = str(k) if k in {10, 100, 200, 300} else ""
            if label:
                parts.append(f'<text class="tick" x="{x:.2f}" y="{top+panel_h+12}" text-anchor="middle">{label}</text>')

        # All L/K values: faint vertical spread at each K.
        for r in rows:
            if r.get("alpha") != alpha:
                continue
            k = fnum(r.get("k_cache"))
            lk = l_over_k(r)
            served = fnum(r.get("served_hit_ratio"))
            rsu = r.get("n_rsus", "")
            # Tiny jitter by L/K, keeping the visual idea of same-K vertical spread.
            x = xmap(k, x0) + (lk - args.line_l_ratio) * 1.4
            y = ymap(served)
            parts.append(
                f'<circle cx="{x:.2f}" cy="{y:.2f}" r="2.2" '
                f'fill="{RSU_COLORS[rsu]}" fill-opacity="0.20" stroke="none"/>'
            )

        # L/K=2 line only, one line per RSU.
        for rsu in rsus:
            series = sorted(
                [
                    (fnum(r.get("k_cache")), fnum(r.get("served_hit_ratio")))
                    for r in rows
                    if r.get("alpha") == alpha
                    and r.get("n_rsus") == rsu
                    and abs(l_over_k(r) - args.line_l_ratio) < 1e-9
                ],
                key=lambda item: item[0],
            )
            pts = [(xmap(k, x0), ymap(v)) for k, v in series]
            parts.append(f'<path d="{line_path(pts)}" fill="none" stroke="{RSU_COLORS[rsu]}" stroke-width="1.55"/>')
            for x, y in pts:
                parts.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="3.0" fill="{RSU_COLORS[rsu]}" stroke="white" stroke-width="0.55"/>')

    parts.append(f'<text class="axis" x="{width/2}" y="{height-19}" text-anchor="middle">K cache entries per RSU</text>')
    parts.append(f'<text class="axis" x="10" y="{top+panel_h/2}" transform="rotate(-90 10,{top+panel_h/2})" text-anchor="middle">Served hit ratio</text>')

    # Legend.
    ly = height - 8
    lx = left
    for i, rsu in enumerate(rsus):
        x = lx + i * 58
        parts.append(f'<line x1="{x}" y1="{ly}" x2="{x+15}" y2="{ly}" stroke="{RSU_COLORS[rsu]}" stroke-width="1.8"/>')
        parts.append(f'<circle cx="{x+7.5}" cy="{ly}" r="3.0" fill="{RSU_COLORS[rsu]}" stroke="white" stroke-width="0.5"/>')
        parts.append(f'<text class="legend" x="{x+19}" y="{ly+3}">RSU {rsu}</text>')
    parts.append(f'<text class="tick" x="{width-right}" y="{ly+3}" text-anchor="end">lines: L/K={args.line_l_ratio:g}; faint points: all L/K</text>')

    parts.append("</svg>\n")
    write_text(Path(args.output), "\n".join(parts))
    print(f"[OK] wrote {args.output}")


if __name__ == "__main__":
    main()
