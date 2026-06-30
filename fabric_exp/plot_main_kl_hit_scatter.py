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

ALPHA_SHAPES = {
    "1.5": "circle",
    "1.0": "triangle",
    "0.5": "square",
}

ALPHA_DASH = {
    "1.5": "",
    "1.0": "6 4",
    "0.5": "2 3",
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


def ratio_lk(row: dict[str, str]) -> float:
    k = fnum(row.get("k_cache"))
    return fnum(row.get("l_path")) / k if k else 0.0


def marker(parts: list[str], shape: str, x: float, y: float, size: float, color: str, opacity: float, stroke: str = "white", sw: float = 0.5) -> None:
    if shape == "circle":
        parts.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{size:.2f}" fill="{color}" fill-opacity="{opacity}" stroke="{stroke}" stroke-width="{sw}"/>')
    elif shape == "square":
        s = size * 1.7
        parts.append(f'<rect x="{x-s/2:.2f}" y="{y-s/2:.2f}" width="{s:.2f}" height="{s:.2f}" fill="{color}" fill-opacity="{opacity}" stroke="{stroke}" stroke-width="{sw}"/>')
    else:
        h = size * 1.9
        w = size * 2.1
        pts = [
            (x, y - h / 2),
            (x - w / 2, y + h / 2),
            (x + w / 2, y + h / 2),
        ]
        pstr = " ".join(f"{px:.2f},{py:.2f}" for px, py in pts)
        parts.append(f'<polygon points="{pstr}" fill="{color}" fill-opacity="{opacity}" stroke="{stroke}" stroke-width="{sw}"/>')


def line_path(points: list[tuple[float, float]]) -> str:
    return " ".join(("M" if i == 0 else "L") + f"{x:.2f},{y:.2f}" for i, (x, y) in enumerate(points))


def main() -> None:
    parser = argparse.ArgumentParser(description="Draw paper-ready K/L hit-ratio scatter plot")
    parser.add_argument("--input", default="./results_l_sim/kl_ratio_alpha3_rsu_scaling.csv")
    parser.add_argument("--output", default="./results_l_sim/figures_alpha3/fig_main_kl_hit_scatter.svg")
    parser.add_argument("--lambda-focus", type=float, default=0.8)
    parser.add_argument("--line-l-ratio", type=float, default=2.0)
    args = parser.parse_args()

    rows = [
        r for r in read_csv(Path(args.input))
        if r.get("demand_model", "global") == "global"
        and abs(fnum(r.get("lambda_decay")) - args.lambda_focus) < 1e-9
        and r.get("alpha") in ALPHA_SHAPES
        and r.get("n_rsus") in RSU_COLORS
    ]

    k_values = sorted({int(fnum(r.get("k_cache"))) for r in rows})
    x_min, x_max = min(k_values), max(k_values)
    y_min, y_max = 0.0, 0.9

    width, height = 360, 255
    left, right, top, bottom = 43, 10, 19, 55
    plot_w, plot_h = width - left - right, height - top - bottom

    def xmap(k: float) -> float:
        return left + plot_w * (k - x_min) / (x_max - x_min)

    def ymap(v: float) -> float:
        return top + plot_h - plot_h * (v - y_min) / (y_max - y_min)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="3.5in" height="2.48in" viewBox="0 0 {width} {height}">',
        "<style>",
        "text{font-family:Times New Roman,Times,serif;fill:#111827;font-size:10px}",
        ".title{font-size:11px;font-weight:bold}",
        ".axis{font-size:10px}",
        ".tick{font-size:8.5px;fill:#4b5563}",
        ".legend{font-size:8.5px}",
        "</style>",
        f'<text class="title" x="{left}" y="11">K/L Budget vs. Served Hit Ratio</text>',
    ]

    # Axes and grid.
    parts.append(f'<rect x="{left}" y="{top}" width="{plot_w}" height="{plot_h}" fill="white" stroke="#111827" stroke-width="0.8"/>')
    for yv in [0.0, 0.2, 0.4, 0.6, 0.8]:
        y = ymap(yv)
        parts.append(f'<line x1="{left}" y1="{y:.2f}" x2="{left+plot_w}" y2="{y:.2f}" stroke="#e5e7eb" stroke-width="0.7"/>')
        parts.append(f'<text class="tick" x="{left-5}" y="{y+3:.2f}" text-anchor="end">{int(yv*100)}%</text>')
    for k in k_values:
        x = xmap(k)
        parts.append(f'<line x1="{x:.2f}" y1="{top}" x2="{x:.2f}" y2="{top+plot_h}" stroke="#eef2f7" stroke-width="0.6"/>')
        parts.append(f'<text class="tick" x="{x:.2f}" y="{top+plot_h+12}" text-anchor="middle">{k}</text>')

    parts.append(f'<text class="axis" x="{left+plot_w/2}" y="{height-25}" text-anchor="middle">K cache entries per RSU</text>')
    parts.append(f'<text class="axis" x="10" y="{top+plot_h/2}" transform="rotate(-90 10,{top+plot_h/2})" text-anchor="middle">Served hit ratio</text>')

    # Faint all L/K points, with tiny x jitter by L/K so vertical spread is visible.
    for r in rows:
        k = fnum(r.get("k_cache"))
        lk = ratio_lk(r)
        served = fnum(r.get("served_hit_ratio"))
        alpha = r.get("alpha", "")
        rsu = r.get("n_rsus", "")
        jitter = (lk - args.line_l_ratio) * 2.6
        marker(
            parts,
            ALPHA_SHAPES[alpha],
            xmap(k) + jitter,
            ymap(served),
            2.7,
            RSU_COLORS[rsu],
            0.24 if abs(lk - args.line_l_ratio) > 1e-9 else 0.42,
            stroke="none",
            sw=0,
        )

    # Connect L/K=2 points by K for each (RSU, alpha).
    for rsu in ["3", "5", "10"]:
        for alpha in ["1.5", "1.0", "0.5"]:
            series = sorted(
                [
                    (fnum(r.get("k_cache")), fnum(r.get("served_hit_ratio")))
                    for r in rows
                    if r.get("n_rsus") == rsu
                    and r.get("alpha") == alpha
                    and abs(ratio_lk(r) - args.line_l_ratio) < 1e-9
                ],
                key=lambda item: item[0],
            )
            pts = [(xmap(k), ymap(v)) for k, v in series]
            if len(pts) >= 2:
                dash = ALPHA_DASH[alpha]
                dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
                parts.append(f'<path d="{line_path(pts)}" fill="none" stroke="{RSU_COLORS[rsu]}" stroke-width="1.35"{dash_attr} stroke-opacity="0.85"/>')
            for x, y in pts:
                marker(parts, ALPHA_SHAPES[alpha], x, y, 3.5, RSU_COLORS[rsu], 0.95, stroke="white", sw=0.55)

    # Legends.
    legend_y = height - 16
    lx = left
    for i, rsu in enumerate(["3", "5", "10"]):
        x = lx + i * 50
        parts.append(f'<line x1="{x}" y1="{legend_y}" x2="{x+12}" y2="{legend_y}" stroke="{RSU_COLORS[rsu]}" stroke-width="1.8"/>')
        parts.append(f'<text class="legend" x="{x+15}" y="{legend_y+3}">RSU {rsu}</text>')

    ax = left + 165
    for i, alpha in enumerate(["1.5", "1.0", "0.5"]):
        x = ax + i * 48
        dash = ALPHA_DASH[alpha]
        dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
        parts.append(f'<line x1="{x}" y1="{legend_y}" x2="{x+13}" y2="{legend_y}" stroke="#111827" stroke-width="1.2"{dash_attr}/>')
        marker(parts, ALPHA_SHAPES[alpha], x + 6.5, legend_y, 2.7, "#111827", 0.9, stroke="white", sw=0.4)
        parts.append(f'<text class="legend" x="{x+16}" y="{legend_y+3}">α={alpha}</text>')

    parts.append(f'<text class="tick" x="{left+plot_w}" y="{top+plot_h+31}" text-anchor="end">faint points: all L/K; lines: L/K={args.line_l_ratio:g}</text>')
    parts.append("</svg>\n")
    write_text(Path(args.output), "\n".join(parts))
    print(f"[OK] wrote {args.output}")


if __name__ == "__main__":
    main()
