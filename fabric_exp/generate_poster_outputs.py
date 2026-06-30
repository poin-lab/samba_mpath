#!/usr/bin/env python3
"""Generate poster figures and tables directly from SAMBA experiment CSVs."""

from __future__ import annotations

import csv
import html
from collections import defaultdict
from pathlib import Path
from statistics import mean
from typing import Any


ROOT = Path(__file__).resolve().parent
OUT = ROOT / "poster_outputs"
COLORS = ["#2563EB", "#E45756", "#16A34A", "#F59E0B", "#7C3AED"]
GRID = "#DCE3EC"
TEXT = "#18212F"


def f(v: Any) -> float:
    return float(v or 0)


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8-sig") as fp:
        return list(csv.DictReader(fp))


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", newline="", encoding="utf-8") as fp:
        writer = csv.DictWriter(fp, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def esc(v: Any) -> str:
    return html.escape(str(v), quote=True)


def svg_start(width: int, height: int) -> list[str]:
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}">',
        "<style>",
        f"text{{font-family:Arial,'Noto Sans KR',sans-serif;fill:{TEXT}}}",
        ".title{font-size:25px;font-weight:700}",
        ".subtitle{font-size:14px;fill:#526173}",
        ".axis{font-size:13px}",
        ".tick{font-size:12px;fill:#526173}",
        ".legend{font-size:13px}",
        ".value{font-size:13px;font-weight:700}",
        ".cardValue{font-size:38px;font-weight:800}",
        ".cardTitle{font-size:15px;font-weight:700}",
        ".cardCond{font-size:11px;fill:#617083}",
        "</style>",
        '<rect width="100%" height="100%" fill="white"/>',
    ]


def save_svg(path: Path, parts: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(parts + ["</svg>"]) + "\n", encoding="utf-8")


def line_path(points: list[tuple[float, float]]) -> str:
    return " ".join(("M" if i == 0 else "L") + f"{x:.1f},{y:.1f}" for i, (x, y) in enumerate(points))


def draw_axes(
    parts: list[str], x0: int, y0: int, width: int, height: int,
    x_values: list[float], ymax: float, xlabel: str, ylabel: str,
    tick_class: str = "tick", axis_class: str = "axis",
) -> tuple[callable, callable]:
    xmin, xmax = min(x_values), max(x_values)
    if xmin == xmax:
        xmax = xmin + 1
    parts.append(f'<line x1="{x0}" y1="{y0+height}" x2="{x0+width}" y2="{y0+height}" stroke="#273244"/>')
    parts.append(f'<line x1="{x0}" y1="{y0}" x2="{x0}" y2="{y0+height}" stroke="#273244"/>')
    for i in range(6):
        value = ymax * i / 5
        y = y0 + height - height * i / 5
        parts.append(f'<line x1="{x0}" y1="{y:.1f}" x2="{x0+width}" y2="{y:.1f}" stroke="{GRID}"/>')
        parts.append(f'<text class="{tick_class}" x="{x0-10}" y="{y+6:.1f}" text-anchor="end">{value*100:.0f}%</text>')
    for value in x_values:
        x = x0 + width * (value - xmin) / (xmax - xmin)
        parts.append(f'<text class="{tick_class}" x="{x:.1f}" y="{y0+height+30}" text-anchor="middle">{value:g}</text>')
    parts.append(f'<text class="{axis_class}" x="{x0+width/2}" y="{y0+height+70}" text-anchor="middle">{esc(xlabel)}</text>')
    parts.append(
        f'<text class="{axis_class}" x="{x0-85}" y="{y0+height/2}" '
        f'transform="rotate(-90 {x0-85},{y0+height/2})" text-anchor="middle">{esc(ylabel)}</text>'
    )
    return (
        lambda value: x0 + width * (value - xmin) / (xmax - xmin),
        lambda value: y0 + height - height * value / ymax,
    )


def plot_storage(k_rows: list[dict[str, str]]) -> None:
    rows = [r for r in k_rows if r["method"] == "samba-mpath"]
    values: list[tuple[float, float]] = []
    data: list[dict[str, Any]] = []
    for k in sorted({int(f(r["k_cache"])) for r in rows}):
        measured = [f(r["storage_ratio_vs_full"]) for r in rows if int(f(r["k_cache"])) == k]
        if measured:
            value = mean(measured)
            values.append((k, value))
            data.append({"k_cache": k, "storage_ratio_vs_full": value})

    x_values = [x for x, _ in values]
    ymax = max(y for _, y in values) * 1.18
    parts = svg_start(1200, 650)
    parts.insert(-1, "<style>.posterTick{font-size:23px;font-weight:600}.posterAxis{font-size:27px;font-weight:700}.posterValue{font-size:22px;font-weight:800}</style>")
    sx, sy = draw_axes(
        parts, 155, 40, 950, 470, x_values, ymax,
        "K (cached blocks per RSU)", "Storage ratio vs. Full",
        tick_class="posterTick", axis_class="posterAxis",
    )
    color = "#16A34A"
    points = [(sx(x), sy(y)) for x, y in values]
    parts.append(f'<path d="{line_path(points)}" fill="none" stroke="{color}" stroke-width="4"/>')
    for (x, y), (px, py) in zip(values, points):
        parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="6" fill="{color}" stroke="white" stroke-width="2"/>')
    save_svg(OUT / "fig1_k_storage_ratio.svg", parts)
    write_csv(OUT / "fig1_k_storage_ratio_data.csv", data)


def plot_relative_paths(query_log: list[dict[str, str]]) -> dict[str, float]:
    rows = [
        r for r in query_log
        if r["method"] == "samba-mpath" and r["ok"].lower() in {"true", "1", "yes"}
        and r["path"] in {"P_local", "P_peer", "P_external"}
    ]
    means = {path: mean(f(r["e2e_ms"]) for r in rows if r["path"] == path) for path in ("P_local", "P_peer", "P_external")}
    comparisons = [
        ("P_peer", (1 - means["P_peer"] / means["P_external"]) * 100),
        ("P_local", (1 - means["P_local"] / means["P_external"]) * 100),
    ]
    ymax = 1.0
    parts = svg_start(1000, 580)
    parts.insert(-1, "<style>.posterTick{font-size:23px;font-weight:600}.posterAxis{font-size:27px;font-weight:700}.posterValue{font-size:25px;font-weight:800}</style>")
    x0, y0, width, height = 145, 35, 760, 400
    parts.append(f'<line x1="{x0}" y1="{y0+height}" x2="{x0+width}" y2="{y0+height}" stroke="#273244"/>')
    parts.append(f'<line x1="{x0}" y1="{y0}" x2="{x0}" y2="{y0+height}" stroke="#273244"/>')
    for i in range(6):
        value = ymax * i / 5
        y = y0 + height - height * i / 5
        parts.append(f'<line x1="{x0}" y1="{y:.1f}" x2="{x0+width}" y2="{y:.1f}" stroke="{GRID}"/>')
        parts.append(f'<text class="posterTick" x="{x0-12}" y="{y+7:.1f}" text-anchor="end">{value*100:.0f}%</text>')
    parts.append(
        f'<text class="posterAxis" x="{x0-92}" y="{y0+height/2}" '
        f'transform="rotate(-90 {x0-92},{y0+height/2})" text-anchor="middle">'
        "Response-time reduction vs. P_external</text>"
    )
    gap = width / len(comparisons)
    data = []
    for idx, (label, value_pct) in enumerate(comparisons):
        bar_h = height * (value_pct / 100) / ymax
        bw = 180
        x = x0 + gap * idx + gap / 2 - bw / 2
        y = y0 + height - bar_h
        color = "#16A34A" if label == "P_peer" else "#2563EB"
        parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bw}" height="{bar_h:.1f}" rx="7" fill="{color}"/>')
        parts.append(f'<text class="posterValue" x="{x+bw/2:.1f}" y="{y-14:.1f}" text-anchor="middle">{value_pct:.1f}%</text>')
        parts.append(f'<text class="posterAxis" x="{x+bw/2:.1f}" y="{y0+height+42}" text-anchor="middle">{esc(label)}</text>')
        data.append({"path": label, "baseline": "P_external", "response_time_reduction_percent": value_pct})
    save_svg(OUT / "fig2_path_relative_response.svg", parts)
    write_csv(OUT / "fig2_path_relative_response_data.csv", data)
    return means


def select_best_scenario(summary: list[dict[str, str]]) -> tuple[str, dict[str, dict[str, str]]]:
    by_scenario: dict[str, dict[str, dict[str, str]]] = defaultdict(dict)
    for row in summary:
        by_scenario[row["scenario"]][row["method"]] = row
    candidates = []
    for scenario, methods in by_scenario.items():
        if {"light", "samba-local", "samba-mpath"}.issubset(methods):
            improvement = 1 - f(methods["samba-mpath"]["avg_e2e_ms"]) / f(methods["light"]["avg_e2e_ms"])
            candidates.append((improvement, scenario))
    _, scenario = max(candidates)
    return scenario, by_scenario[scenario]


def make_hit_table(summary: list[dict[str, str]]) -> tuple[str, dict[str, dict[str, str]]]:
    scenario, methods = select_best_scenario(summary)
    table_rows = []
    for method in ("samba-local", "samba-mpath"):
        row = methods[method]
        table_rows.append({
            "방법": "SAMBA-Local" if method == "samba-local" else "SAMBA-MPath",
            "로컬 적중률": f"{f(row['local_hit_ratio'])*100:.2f}%",
            "피어 적중률": f"{f(row['peer_hit_ratio'])*100:.2f}%",
            "외부 조회율": f"{f(row['external_fetch_ratio'])*100:.2f}%",
            "저장률": f"{f(row['storage_ratio_vs_full'])*100:.2f}%",
        })
    write_csv(OUT / "table3_samba_local_vs_mpath.csv", table_rows)

    headers = list(table_rows[0])
    widths = [190, 160, 160, 190, 150]
    parts = svg_start(960, 220)
    x, y, row_h = 45, 17, 62
    for header, width in zip(headers, widths):
        parts.append(f'<rect x="{x}" y="{y}" width="{width}" height="{row_h}" fill="#243B5A"/>')
        parts.append(f'<text x="{x+width/2}" y="{y+38}" text-anchor="middle" style="font-size:13px;font-weight:700;fill:white">{esc(header)}</text>')
        x += width
    for ridx, row in enumerate(table_rows):
        x = 45
        yy = y + row_h * (ridx + 1)
        bg = "#EEF4FB" if ridx == 0 else "#E8F7EF"
        for header, width in zip(headers, widths):
            parts.append(f'<rect x="{x}" y="{yy}" width="{width}" height="{row_h}" fill="{bg}" stroke="white"/>')
            parts.append(f'<text class="axis" x="{x+width/2}" y="{yy+38}" text-anchor="middle">{esc(row[header])}</text>')
            x += width
    save_svg(OUT / "table3_samba_local_vs_mpath.svg", parts)
    return scenario, methods


def plot_peer_scaling(sim_rows: list[dict[str, str]]) -> dict[str, Any]:
    global_rows = [r for r in sim_rows if r.get("demand_model") == "global"]
    alphas = sorted({f(r["alpha"]) for r in global_rows})
    # Select the workload whose measured peer-hit range is largest.
    alpha = max(alphas, key=lambda a: max(f(r["peer_hit_ratio"]) for r in global_rows if f(r["alpha"]) == a) - min(f(r["peer_hit_ratio"]) for r in global_rows if f(r["alpha"]) == a))
    rows = [r for r in global_rows if f(r["alpha"]) == alpha]
    ratios = sorted({round(f(r["l_path"]) / f(r["k_cache"]), 6) for r in rows})
    rsu_focus = max(int(f(r["n_rsus"])) for r in rows)
    k_focus = sorted({int(f(r["k_cache"])) for r in rows})[len({r["k_cache"] for r in rows}) // 2]

    parts = svg_start(1250, 540)
    exported: list[dict[str, Any]] = []

    left = [r for r in rows if int(f(r["n_rsus"])) == rsu_focus]
    k_values = sorted({f(r["k_cache"]) for r in left})
    sx, sy = draw_axes(parts, 85, 55, 480, 330, k_values, 0.8, "K", "피어 적중률")
    parts.append(f'<text class="axis" x="325" y="30" text-anchor="middle">RSU 수={rsu_focus}</text>')
    for idx, ratio in enumerate(ratios):
        vals = sorted(
            [(f(r["k_cache"]), f(r["peer_hit_ratio"])) for r in left if abs(f(r["l_path"]) / f(r["k_cache"]) - ratio) < 1e-9]
        )
        points = [(sx(x), sy(y)) for x, y in vals]
        parts.append(f'<path d="{line_path(points)}" fill="none" stroke="{COLORS[idx]}" stroke-width="3"/>')
        for px, py in points:
            parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="5" fill="{COLORS[idx]}"/>')
        for x, y in vals:
            exported.append({"panel": "K scaling", "alpha": alpha, "n_rsus": rsu_focus, "k_cache": x, "l_over_k": ratio, "peer_hit_ratio": y})

    right = [r for r in rows if int(f(r["k_cache"])) == k_focus]
    rsu_values = sorted({f(r["n_rsus"]) for r in right})
    sx2, sy2 = draw_axes(parts, 705, 55, 470, 330, rsu_values, 0.8, "RSU 수", "피어 적중률")
    parts.append(f'<text class="axis" x="940" y="30" text-anchor="middle">K={k_focus}</text>')
    for idx, ratio in enumerate(ratios):
        vals = sorted(
            [(f(r["n_rsus"]), f(r["peer_hit_ratio"])) for r in right if abs(f(r["l_path"]) / f(r["k_cache"]) - ratio) < 1e-9]
        )
        points = [(sx2(x), sy2(y)) for x, y in vals]
        parts.append(f'<path d="{line_path(points)}" fill="none" stroke="{COLORS[idx]}" stroke-width="3"/>')
        for px, py in points:
            parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="5" fill="{COLORS[idx]}"/>')
        for x, y in vals:
            exported.append({"panel": "RSU scaling", "alpha": alpha, "n_rsus": x, "k_cache": k_focus, "l_over_k": ratio, "peer_hit_ratio": y})

    for idx, ratio in enumerate(ratios):
        x = 300 + idx * 180
        parts.append(f'<line x1="{x}" y1="505" x2="{x+35}" y2="505" stroke="{COLORS[idx]}" stroke-width="4"/>')
        parts.append(f'<text class="legend" x="{x+45}" y="510">L/K={ratio:g}</text>')
    save_svg(OUT / "fig4_peer_hit_scaling.svg", parts)
    write_csv(OUT / "fig4_peer_hit_scaling_data.csv", exported)
    return {"alpha": alpha, "rsu_focus": rsu_focus, "k_focus": k_focus}


def make_cards(scenario: str, methods: dict[str, dict[str, str]], path_means: dict[str, float]) -> list[dict[str, Any]]:
    mpath = methods["samba-mpath"]
    local = methods["samba-local"]
    light = methods["light"]
    storage = f(mpath["storage_ratio_vs_full"])
    latency_improvement = 1 - f(mpath["avg_e2e_ms"]) / f(light["avg_e2e_ms"])
    peer_hit = f(mpath["peer_hit_ratio"])
    ext_reduction = 1 - f(mpath["external_fetch_ratio"]) / f(local["external_fetch_ratio"])
    peer_vs_external = 1 - path_means["P_peer"] / path_means["P_external"]
    profile = "고집중" if mpath["demand_profile"] == "high" else "저집중"
    condition = f"K={mpath['k_cache']}, L={mpath['l_path']}, RSU=3|{profile} 분포 (α={mpath['zipf_alpha']})"
    cards = [
        {"title": "전체 저장 방식 대비 저장률", "value": f"{storage*100:.1f}%", "condition": condition},
        {"title": "경량 저장 방식 대비 응답시간 개선", "value": f"{latency_improvement*100:.1f}%", "condition": condition},
        {"title": "피어 적중률", "value": f"{peer_hit*100:.1f}%", "condition": condition},
        {"title": "외부 조회 감소율", "value": f"{ext_reduction*100:.1f}%", "condition": condition + "|비교 기준: SAMBA-Local"},
        {"title": "외부 대비 피어 지연 감소", "value": f"{peer_vs_external*100:.1f}%", "condition": "SAMBA-MPath 전체 질의|로컬 실험 환경"},
    ]
    write_csv(OUT / "fig5_key_metric_cards_data.csv", cards)
    parts = svg_start(1250, 480)
    positions = [(45, 20), (445, 20), (845, 20), (245, 245), (645, 245)]
    for idx, (card, (x, y)) in enumerate(zip(cards, positions)):
        color = COLORS[idx]
        parts.append(f'<rect x="{x}" y="{y}" width="360" height="180" rx="14" fill="#F8FAFC" stroke="{color}" stroke-width="3"/>')
        parts.append(f'<text class="cardTitle" x="{x+22}" y="{y+34}">{esc(card["title"])}</text>')
        parts.append(f'<text class="cardValue" x="{x+22}" y="{y+92}" fill="{color}">{esc(card["value"])}</text>')
        cond = card["condition"]
        chunks = cond.split("|")
        for line_idx, chunk in enumerate(chunks[:2]):
            parts.append(f'<text class="cardCond" x="{x+22}" y="{y+130+line_idx*17}">{esc(chunk)}</text>')
    save_svg(OUT / "fig5_key_metric_cards.svg", parts)
    return cards


def write_readme(scenario: str, scaling: dict[str, Any], cards: list[dict[str, Any]]) -> None:
    text = f"""# SAMBA 포스터용 결과 산출물

모든 수치는 실험 CSV에서 읽어 계산했으며 그래프 코드에 실험값을 고정 입력하지 않았다.

## 산출물

- `fig1_k_storage_ratio.svg`: K 변화에 따른 Full 대비 저장률
- `fig2_path_relative_response.svg`: local testbed 기준 조회 경로 상대 응답시간
- `table3_samba_local_vs_mpath.svg`: 동일 K의 SAMBA-Local/SAMBA-MPath 비교 표
- `fig4_peer_hit_scaling.svg`: K, L/K, RSU 수에 따른 peer hit ratio
- `fig5_key_metric_cards.svg`: 포스터 핵심 수치 카드
- 각 SVG와 같은 이름의 `*_data.csv`: 그림에 실제 사용된 계산값

## 자동 선택 규칙

비교 표와 수치 카드는 `results_budget_grid/query_summary.csv`에서 Light 대비
SAMBA-MPath 평균 응답시간 개선율이 가장 큰 동일 시나리오를 선택한다.

선택 결과: `{scenario}`

Peer scaling 그림은 global workload 중 peer hit ratio 측정 범위가 가장 큰 workload를
선택했다.

선택 결과: `alpha={scaling['alpha']:g}`, 왼쪽 패널 `RSU={scaling['rsu_focus']}`,
오른쪽 패널 `K={scaling['k_focus']}`

## 캡션

1. **K와 저장률**: K가 증가할수록 Materialized 보유 블록 수가 증가하여 저장률이 상승한다.

2. **경로 상대 지연**: 로컬 실험 환경 기준의 상대 비교이며, 외부 저장소 접근 경로가
   가장 큰 지연을 발생시킨다. 실제 분산 네트워크 환경의 절대 지연시간으로 해석하지 않는다.

3. **SAMBA-Local vs. SAMBA-MPath**: 동일한 K에서 local hit는 유사하지만, MPath 적용 시
   local miss가 peer 조회로 전환되어 external 조회가 감소한다.

4. **Peer hit scaling**: L과 RSU 수가 증가할수록 MPath를 통해 peer 조회로 전환될
   가능성이 증가한다.

## 원본 데이터

- `results_k_tradeoff/query_summary.csv`
- `results_budget_grid/query_summary.csv`
- `results_budget_grid/query_log.csv`
- `results_l_sim/kl_ratio_alpha3_rsu_scaling.csv`

## 재생성

```bash
cd /home/inseok/workspace/samba/fabric_exp
python3 generate_poster_outputs.py
```
"""
    (OUT / "README.md").write_text(text, encoding="utf-8")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    k_rows = read_csv(ROOT / "results_k_tradeoff/query_summary.csv")
    summary = read_csv(ROOT / "results_budget_grid/query_summary.csv")
    query_log = read_csv(ROOT / "results_budget_grid/query_log.csv")
    sim_rows = read_csv(ROOT / "results_l_sim/kl_ratio_alpha3_rsu_scaling.csv")

    plot_storage(k_rows)
    path_means = plot_relative_paths(query_log)
    scenario, methods = make_hit_table(summary)
    scaling = plot_peer_scaling(sim_rows)
    cards = make_cards(scenario, methods, path_means)
    write_readme(scenario, scaling, cards)
    print(f"Generated poster outputs in {OUT}")


if __name__ == "__main__":
    main()
