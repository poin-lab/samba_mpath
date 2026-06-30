#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import html
from pathlib import Path
from typing import Any


COLORS = {
    "0.3": "#4C78A8",
    "0.5": "#54A24B",
    "0.8": "#E45756",
}
GRID = "#D8DEE9"
TEXT = "#1F2937"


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


def write_csv(rows: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    fields: list[str] = []
    for row in rows:
        for key in row:
            if key not in fields:
                fields.append(key)
    with path.open("w", newline="", encoding="utf-8") as fp:
        writer = csv.DictWriter(fp, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def ratio_lk(row: dict[str, str]) -> float:
    k = fnum(row.get("k_cache"))
    return fnum(row.get("l_path")) / k if k else 0.0


def svg_start(w: int, h: int) -> list[str]:
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        "<style>",
        "text{font-family:Arial,Helvetica,sans-serif;fill:#1F2937}",
        ".title{font-size:22px;font-weight:700}",
        ".subtitle{font-size:13px;fill:#4B5563}",
        ".label{font-size:12px;font-weight:700}",
        ".axis{font-size:12px;fill:#374151}",
        ".tick{font-size:11px;fill:#6B7280}",
        ".legend{font-size:12px;fill:#374151}",
        "</style>",
    ]


def line_path(points: list[tuple[float, float]]) -> str:
    return " ".join(("M" if i == 0 else "L") + f"{x:.1f},{y:.1f}" for i, (x, y) in enumerate(points))


def draw_panel(
    parts: list[str],
    x0: int,
    y0: int,
    w: int,
    h: int,
    title: str,
    rows: list[dict[str, str]],
    metric: str,
) -> None:
    ratios = sorted({round(ratio_lk(r), 3) for r in rows})
    lambdas = sorted({r["lambda_decay"] for r in rows}, key=float)
    parts.append(f'<text class="label" x="{x0}" y="{y0-18}">{esc(title)}</text>')
    parts.append(f'<line x1="{x0}" y1="{y0+h}" x2="{x0+w}" y2="{y0+h}" stroke="{TEXT}"/>')
    parts.append(f'<line x1="{x0}" y1="{y0}" x2="{x0}" y2="{y0+h}" stroke="{TEXT}"/>')
    for i in range(6):
        yv = i / 5
        y = y0 + h - h * yv
        parts.append(f'<line x1="{x0}" y1="{y:.1f}" x2="{x0+w}" y2="{y:.1f}" stroke="{GRID}"/>')
        parts.append(f'<text class="tick" x="{x0-8}" y="{y+4:.1f}" text-anchor="end">{int(yv*100)}%</text>')
    for xv in ratios:
        x = x0 + w * (xv - min(ratios)) / (max(ratios) - min(ratios))
        parts.append(f'<line x1="{x:.1f}" y1="{y0}" x2="{x:.1f}" y2="{y0+h}" stroke="{GRID}" stroke-opacity="0.7"/>')
        parts.append(f'<text class="tick" x="{x:.1f}" y="{y0+h+20}" text-anchor="middle">{xv:g}</text>')
    parts.append(f'<text class="axis" x="{x0+w/2}" y="{y0+h+48}" text-anchor="middle">L / K</text>')
    parts.append(f'<text class="axis" x="{x0-55}" y="{y0+h/2}" transform="rotate(-90 {x0-55},{y0+h/2})" text-anchor="middle">{esc(metric)}</text>')

    for lam in lambdas:
        series = sorted(
            [(ratio_lk(r), fnum(r.get(metric))) for r in rows if r["lambda_decay"] == lam],
            key=lambda x: x[0],
        )
        pts = []
        for xv, yv in series:
            x = x0 + w * (xv - min(ratios)) / (max(ratios) - min(ratios))
            y = y0 + h - h * yv
            pts.append((x, y))
        color = COLORS.get(lam, "#111827")
        parts.append(f'<path d="{line_path(pts)}" fill="none" stroke="{color}" stroke-width="3"/>')
        for x, y in pts:
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="{color}" stroke="#111827" stroke-width="0.5"/>')


def plot(rows: list[dict[str, str]], out: Path) -> None:
    width, height = 1320, 620
    parts = svg_start(width, height)
    parts.append('<text class="title" x="40" y="42">Lambda Sensitivity of Time-Decayed Hotness</text>')
    parts.append('<text class="subtitle" x="40" y="66">K=100, global moving hotspot. Lines compare lambda values in G/F decay.</text>')

    panel_w, panel_h = 340, 300
    panels = [("1.5", "3"), ("1.0", "3"), ("0.5", "3")]
    for idx, (alpha, rsu) in enumerate(panels):
        sub = [
            r for r in rows
            if r["alpha"] == alpha and r["n_rsus"] == rsu and int(fnum(r["k_cache"])) == 100
        ]
        draw_panel(parts, 80 + idx * 410, 120, panel_w, panel_h, f"alpha={alpha}, RSU={rsu}", sub, "served_hit_ratio")

    lx, ly = 80, 520
    parts.append(f'<text class="label" x="{lx}" y="{ly-18}">lambda</text>')
    for i, lam in enumerate(["0.3", "0.5", "0.8"]):
        x = lx + i * 105
        parts.append(f'<line x1="{x}" y1="{ly}" x2="{x+30}" y2="{ly}" stroke="{COLORS[lam]}" stroke-width="3"/>')
        parts.append(f'<text class="legend" x="{x+38}" y="{ly+4}">{lam}</text>')
    parts.append("</svg>\n")
    write_text(out, "\n".join(parts))


def make_summary(rows: list[dict[str, str]], out: Path) -> None:
    selected = []
    for r in rows:
        if int(fnum(r["k_cache"])) != 100:
            continue
        selected.append({
            "n_rsus": r["n_rsus"],
            "alpha": r["alpha"],
            "lambda_decay": r["lambda_decay"],
            "l_over_k": round(ratio_lk(r), 3),
            "local_hit_ratio": r["local_hit_ratio"],
            "peer_hit_ratio": r["peer_hit_ratio"],
            "served_hit_ratio": r["served_hit_ratio"],
            "external_fetch_ratio": r["external_fetch_ratio"],
        })
    write_csv(selected, out)


def main() -> None:
    parser = argparse.ArgumentParser(description="Plot lambda sensitivity for SAMBA-MPath auxiliary simulation")
    parser.add_argument("--input", default="./results_l_sim/lambda_alpha3_sensitivity.csv")
    parser.add_argument("--output-dir", default="./results_l_sim/figures_lambda")
    args = parser.parse_args()
    rows = read_csv(Path(args.input))
    out = Path(args.output_dir)
    out.mkdir(parents=True, exist_ok=True)
    plot(rows, out / "fig_lambda_sensitivity.svg")
    make_summary(rows, out / "lambda_sensitivity_summary.csv")
    print("[OK] wrote")
    print(out / "fig_lambda_sensitivity.svg")
    print(out / "lambda_sensitivity_summary.csv")


if __name__ == "__main__":
    main()
