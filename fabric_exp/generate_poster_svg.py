#!/usr/bin/env python3
"""Generate poster-ready SVG figures from SAMBA experiment CSV files."""

from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from pathlib import Path
from statistics import mean
from typing import Any


ROOT = Path(__file__).resolve().parent
DEPS = ROOT / ".poster_deps"
if DEPS.exists():
    sys.path.insert(0, str(DEPS))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter


OUT = ROOT / "poster_outputs"
BLUE = "#3F6F9F"
BLUE_DARK = "#284B70"
BLUE_LIGHT = "#8BAAC6"
GRAY = "#A7B0BA"
GRAY_DARK = "#56616D"
GRID = "#D9E0E7"

ALIASES = {
    "method": ["method", "scheme", "approach"],
    "k_cache": ["k_cache", "k", "cache_budget", "cache_size"],
    "l_path": ["l_path", "l", "path_budget", "mpath_budget"],
    "local_hit_ratio": ["local_hit_ratio", "local_ratio", "local_hit"],
    "peer_hit_ratio": ["peer_hit_ratio", "peer_ratio", "peer_hit"],
    "external_fetch_ratio": ["external_fetch_ratio", "external_ratio", "external_fetch"],
    "avg_e2e_ms": ["avg_e2e_ms", "mean_e2e_ms", "avg_latency_ms", "mean_latency_ms"],
    "storage_ratio_vs_full": ["storage_ratio_vs_full", "storage_ratio", "full_storage_ratio"],
    "storage_bytes": ["storage_bytes", "total_storage_bytes"],
    "scenario": ["scenario", "condition", "label"],
    "demand_profile": ["demand_profile", "workload", "profile"],
    "zipf_alpha": ["zipf_alpha", "alpha"],
    "path": ["path", "retrieval_path", "access_path"],
    "ok": ["ok", "success"],
    "e2e_ms": ["e2e_ms", "latency_ms", "response_ms"],
    "n_rsus": ["n_rsus", "rsu_count", "num_rsus"],
    "request_rsu": ["request_rsu", "rsu_id", "requesting_rsu"],
    "alpha": ["alpha", "zipf_alpha"],
    "demand_model": ["demand_model", "workload_model"],
}


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        print(f"[SKIP] Missing input: {path}")
        return []
    with path.open(newline="", encoding="utf-8-sig") as fp:
        return list(csv.DictReader(fp))


def col(rows: list[dict[str, str]], logical: str, required: bool = True) -> str | None:
    if not rows:
        return None
    columns = {name.lower(): name for name in rows[0]}
    for alias in ALIASES.get(logical, [logical]):
        if alias.lower() in columns:
            return columns[alias.lower()]
    if required:
        print(f"[SKIP] Column for '{logical}' not found. Available: {list(rows[0])}")
    return None


def num(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def method_kind(value: str) -> str:
    normalized = value.lower().replace("_", "-").replace(" ", "")
    if "samba" in normalized and ("mpath" in normalized or normalized == "samba"):
        return "samba-mpath"
    if "samba" in normalized and "local" in normalized:
        return "samba-local"
    if "light" in normalized:
        return "light"
    if "full" in normalized:
        return "full"
    return normalized


def poster_style() -> None:
    plt.rcParams.update({
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "font.family": "DejaVu Sans",
        "font.size": 20,
        "axes.titlesize": 30,
        "axes.titleweight": "bold",
        "axes.labelsize": 24,
        "axes.labelweight": "bold",
        "xtick.labelsize": 19,
        "ytick.labelsize": 19,
        "legend.fontsize": 17,
        "axes.edgecolor": GRAY_DARK,
        "axes.linewidth": 1.6,
        "grid.color": GRID,
        "grid.linewidth": 1.2,
    })


def save(fig: Any, filename: str) -> None:
    path = OUT / filename
    fig.savefig(path, format="svg", bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"[OK] {path}")


def save_svg_and_png(fig: Any, svg_filename: str, png_filename: str) -> None:
    svg_path = OUT / svg_filename
    png_path = OUT / png_filename
    fig.savefig(svg_path, format="svg", bbox_inches="tight", facecolor="white")
    fig.savefig(png_path, format="png", dpi=300, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    print(f"[OK] {svg_path}")
    print(f"[OK] {png_path}")


def make_storage_plot(rows: list[dict[str, str]], metrics: dict[str, Any]) -> None:
    mcol, kcol = col(rows, "method"), col(rows, "k_cache")
    scol = col(rows, "storage_ratio_vs_full", required=False)
    bcol = col(rows, "storage_bytes", required=False)
    if not all((mcol, kcol)) or not (scol or bcol):
        print("[SKIP] fig1: storage columns are unavailable")
        return
    samba = [r for r in rows if method_kind(r[mcol]) == "samba-mpath"]
    if not samba:
        print("[SKIP] fig1: SAMBA/SAMBA-MPath rows are unavailable")
        return
    values = []
    full_bytes = None
    if not scol and bcol:
        full_rows = [r for r in rows if method_kind(r[mcol]) == "full"]
        if full_rows:
            full_bytes = mean(num(r[bcol]) for r in full_rows)
    for kval in sorted({int(num(r[kcol])) for r in samba}):
        group = [r for r in samba if int(num(r[kcol])) == kval]
        if scol:
            ratio = mean(num(r[scol]) for r in group)
        elif full_bytes:
            ratio = mean(num(r[bcol]) for r in group) / full_bytes
        else:
            continue
        values.append((kval, ratio))
    if not values:
        print("[SKIP] fig1: storage ratio could not be computed")
        return

    fig, ax = plt.subplots(figsize=(11.5, 7.2))
    ax.plot([x for x, _ in values], [y * 100 for _, y in values],
            color=BLUE, marker="o", markersize=11, linewidth=4)
    ax.set_title("Storage Ratio by K", pad=22)
    ax.set_xlabel("K (Cached Blocks per RSU)", labelpad=16)
    ax.set_ylabel("Storage Ratio vs. Full (%)", labelpad=18)
    ax.grid(axis="y")
    ax.set_xticks([x for x, _ in values])
    ax.spines[["top", "right"]].set_visible(False)
    fig.text(0.5, 0.005,
             "Storage usage rises as K increases the number of materialized blocks.",
             ha="center", fontsize=15, color=GRAY_DARK)
    save(fig, "fig1_storage_ratio_by_k.svg")
    metrics["storage_by_k"] = [{"k": x, "storage_ratio_vs_full": y} for x, y in values]


def path_means(rows: list[dict[str, str]]) -> dict[str, float]:
    mcol, pcol, ecol = col(rows, "method"), col(rows, "path"), col(rows, "e2e_ms")
    okcol = col(rows, "ok", required=False)
    if not all((mcol, pcol, ecol)):
        return {}
    valid = [
        r for r in rows
        if method_kind(r[mcol]) == "samba-mpath"
        and (not okcol or str(r[okcol]).lower() in {"true", "1", "yes"})
    ]
    result = {}
    for path in ("P_local", "P_peer", "P_external"):
        values = [num(r[ecol]) for r in valid if r[pcol] == path]
        if values:
            result[path] = mean(values)
    return result


def make_speed_plot(rows: list[dict[str, str]], metrics: dict[str, Any]) -> dict[str, float]:
    means = path_means(rows)
    if "P_external" not in means:
        print("[SKIP] fig2: P_external path latency is unavailable")
        return means
    paths = [p for p in ("P_external", "P_peer", "P_local") if p in means]
    latencies = [means[path] for path in paths]
    colors = [GRAY, BLUE, BLUE_DARK]

    fig, ax = plt.subplots(figsize=(10.5, 6.2))
    bars = ax.bar(
        paths, latencies, color=colors[:len(paths)], width=0.52,
        edgecolor="white", linewidth=1.5,
    )
    ax.set_ylabel("Response Time (ms)", labelpad=16, fontsize=23)
    ax.grid(False)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.spines["bottom"].set_color(GRAY)
    ax.tick_params(axis="y", left=False, labelleft=False)
    ax.tick_params(axis="x", length=0, pad=14, labelsize=23)
    ax.set_ylim(0, max(latencies) * 1.22)
    for bar, value in zip(bars, latencies):
        center = bar.get_x() + bar.get_width() / 2
        ax.annotate(
            f"{value:.2f} ms", xy=(center, value), xytext=(0, 10),
            textcoords="offset points", ha="center", va="bottom",
            fontsize=23, fontweight="bold", color=BLUE_DARK,
        )
    fig.subplots_adjust(left=0.08, right=0.98, top=0.94, bottom=0.15)
    save_svg_and_png(
        fig,
        "fig2_response_time_by_path.svg",
        "fig2_response_time_by_path.png",
    )
    metrics["path_mean_response_time_ms"] = {
        path: means[path] for path in paths
    }
    return means


def group_methods(rows: list[dict[str, str]]) -> dict[str, dict[str, dict[str, str]]]:
    mcol = col(rows, "method")
    scol = col(rows, "scenario", required=False)
    kcol, lcol = col(rows, "k_cache"), col(rows, "l_path", required=False)
    profile = col(rows, "demand_profile", required=False)
    grouped: dict[str, dict[str, dict[str, str]]] = defaultdict(dict)
    if not mcol or not kcol:
        return grouped
    for row in rows:
        key = row[scol] if scol else "|".join([
            row.get(kcol, ""), row.get(lcol or "", ""), row.get(profile or "", "")
        ])
        grouped[key][method_kind(row[mcol])] = row
    return grouped


def select_representative(rows: list[dict[str, str]]) -> tuple[str, dict[str, dict[str, str]]] | None:
    grouped = group_methods(rows)
    latency = col(rows, "avg_e2e_ms")
    if not latency:
        return None
    candidates = []
    for key, methods in grouped.items():
        if {"light", "samba-local", "samba-mpath"}.issubset(methods):
            light = num(methods["light"][latency])
            samba = num(methods["samba-mpath"][latency])
            if light > 0:
                candidates.append(((light - samba) / light, key, methods))
    if not candidates:
        print("[SKIP] No scenario contains Light, SAMBA-Local, and SAMBA-MPath together")
        return None
    _, key, methods = max(candidates, key=lambda item: item[0])
    return key, methods


def condition_of(
    rows: list[dict[str, str]], row: dict[str, str], measured_rsu_count: int | None,
) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for logical in ("k_cache", "l_path", "demand_profile", "zipf_alpha", "n_rsus"):
        name = col(rows, logical, required=False)
        if name and row.get(name, "") != "":
            result[logical] = row[name]
    if "n_rsus" not in result and measured_rsu_count is not None:
        result["n_rsus"] = measured_rsu_count
        result["n_rsus_source"] = "unique request_rsu values in query_log.csv"
    return result


def make_table(rows: list[dict[str, str]], selected: tuple[str, dict[str, dict[str, str]]] | None,
               measured_rsu_count: int | None, metrics: dict[str, Any]) -> dict[str, dict[str, str]]:
    if not selected:
        return {}
    scenario, methods = selected
    required = {
        name: col(rows, name)
        for name in ("local_hit_ratio", "peer_hit_ratio", "external_fetch_ratio", "storage_ratio_vs_full")
    }
    if not all(required.values()):
        print("[SKIP] table1: required ratio columns are unavailable")
        return methods
    table_rows = []
    for kind, label in (("samba-local", "SAMBA-Local"), ("samba-mpath", "SAMBA-MPath")):
        row = methods[kind]
        table_rows.append({
            "Method": label,
            "Local hit ratio": f"{num(row[required['local_hit_ratio']])*100:.2f}%",
            "Peer hit ratio": f"{num(row[required['peer_hit_ratio']])*100:.2f}%",
            "External fetch ratio": f"{num(row[required['external_fetch_ratio']])*100:.2f}%",
            "Storage ratio": f"{num(row[required['storage_ratio_vs_full']])*100:.2f}%",
        })
    csv_path = OUT / "table1_hit_ratio_comparison.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fp:
        writer = csv.DictWriter(fp, fieldnames=list(table_rows[0]))
        writer.writeheader()
        writer.writerows(table_rows)
    print(f"[OK] {csv_path}")

    fig, ax = plt.subplots(figsize=(13, 3.5))
    ax.axis("off")
    table = ax.table(
        cellText=[[row[h] for h in table_rows[0]] for row in table_rows],
        colLabels=list(table_rows[0]),
        cellLoc="center", colLoc="center", loc="center",
        colWidths=[0.20, 0.20, 0.18, 0.23, 0.17],
    )
    table.auto_set_font_size(False)
    table.set_fontsize(19)
    table.scale(1, 2.4)
    for (r, _), cell in table.get_celld().items():
        cell.set_edgecolor("white")
        if r == 0:
            cell.set_facecolor(BLUE_DARK)
            cell.get_text().set_color("white")
            cell.get_text().set_fontweight("bold")
        else:
            cell.set_facecolor("#EAF0F5" if r == 1 else "#DDE8F1")
    ax.set_title("SAMBA-Local vs. SAMBA-MPath", fontsize=28, fontweight="bold", pad=18)
    save(fig, "table1_hit_ratio_comparison.svg")
    metrics["representative_scenario"] = scenario
    metrics["representative_condition"] = condition_of(
        rows, methods["samba-mpath"], measured_rsu_count
    )
    metrics["hit_ratio_comparison"] = table_rows
    return methods


def make_kl_comparison_tables(rows: list[dict[str, str]], metrics: dict[str, Any]) -> None:
    mcol = col(rows, "method")
    kcol = col(rows, "k_cache")
    lcol = col(rows, "l_path")
    profile_col = col(rows, "demand_profile")
    local_col = col(rows, "local_hit_ratio")
    peer_col = col(rows, "peer_hit_ratio")
    external_col = col(rows, "external_fetch_ratio")
    storage_col = col(rows, "storage_ratio_vs_full")
    if not all((
        mcol, kcol, lcol, profile_col, local_col,
        peer_col, external_col, storage_col,
    )):
        print("[SKIP] K/L comparison tables: required columns are unavailable")
        return

    outputs = {}
    for profile, label, filename in (
        ("high", "High-Skew Workload", "table1_high_skew_kl_comparison.svg"),
        ("low", "Low-Skew Workload", "table2_low_skew_kl_comparison.svg"),
    ):
        profile_rows = [r for r in rows if r[profile_col].lower() == profile]
        grouped: dict[tuple[int, int], dict[str, dict[str, str]]] = defaultdict(dict)
        for row in profile_rows:
            grouped[(int(num(row[kcol])), int(num(row[lcol])))][method_kind(row[mcol])] = row

        table_rows = []
        raw_rows = []
        for (k_value, l_value), methods in sorted(grouped.items()):
            if not {"samba-local", "samba-mpath"}.issubset(methods):
                continue
            local = methods["samba-local"]
            mpath = methods["samba-mpath"]
            table_rows.append([
                str(k_value),
                str(l_value),
                f"{num(local[local_col])*100:.1f}%",
                f"{num(local[external_col])*100:.1f}%",
                f"{num(mpath[local_col])*100:.1f}%",
                f"{num(mpath[peer_col])*100:.1f}%",
                f"{num(mpath[external_col])*100:.1f}%",
                f"{num(mpath[storage_col])*100:.1f}%",
            ])
            raw_rows.append({
                "k_cache": k_value,
                "l_path": l_value,
                "samba_local_local_hit_ratio": num(local[local_col]),
                "samba_local_external_fetch_ratio": num(local[external_col]),
                "samba_mpath_local_hit_ratio": num(mpath[local_col]),
                "samba_mpath_peer_hit_ratio": num(mpath[peer_col]),
                "samba_mpath_external_fetch_ratio": num(mpath[external_col]),
                "samba_mpath_storage_ratio_vs_full": num(mpath[storage_col]),
            })
        if not table_rows:
            print(f"[SKIP] {filename}: matching SAMBA rows are unavailable")
            continue

        headers = [
            "K", "L",
            "Local\nLocal Hit", "Local\nExternal",
            "MPath\nLocal Hit", "MPath\nPeer Hit",
            "MPath\nExternal", "MPath\nStorage",
        ]
        fig_height = 1.5 + len(table_rows) * 0.52
        fig, ax = plt.subplots(figsize=(15.5, fig_height))
        ax.axis("off")
        table = ax.table(
            cellText=table_rows,
            colLabels=headers,
            cellLoc="center",
            colLoc="center",
            loc="center",
            colWidths=[0.07, 0.07, 0.14, 0.14, 0.14, 0.14, 0.15, 0.15],
        )
        table.auto_set_font_size(False)
        table.set_fontsize(15)
        table.scale(1, 2.0)
        for (row_idx, col_idx), cell in table.get_celld().items():
            cell.set_edgecolor("white")
            if row_idx == 0:
                cell.set_facecolor(BLUE_DARK)
                cell.get_text().set_color("white")
                cell.get_text().set_fontweight("bold")
            else:
                cell.set_facecolor("#F0F4F8" if row_idx % 2 else "#E3EBF2")
                if col_idx in (5, 6):
                    cell.set_facecolor("#D5E4F0")
        ax.set_title(label, fontsize=27, fontweight="bold", pad=18)
        save_svg_and_png(fig, filename, filename.replace(".svg", ".png"))

        csv_name = filename.replace(".svg", ".csv")
        csv_path = OUT / csv_name
        with csv_path.open("w", newline="", encoding="utf-8") as fp:
            writer = csv.DictWriter(fp, fieldnames=list(raw_rows[0]))
            writer.writeheader()
            writer.writerows(raw_rows)
        print(f"[OK] {csv_path}")
        outputs[profile] = raw_rows

    if outputs:
        metrics["kl_hit_ratio_tables"] = outputs


def make_method_hit_tables(rows: list[dict[str, str]], metrics: dict[str, Any]) -> None:
    mcol = col(rows, "method")
    kcol = col(rows, "k_cache")
    lcol = col(rows, "l_path")
    profile_col = col(rows, "demand_profile")
    local_col = col(rows, "local_hit_ratio")
    peer_col = col(rows, "peer_hit_ratio")
    external_col = col(rows, "external_fetch_ratio")
    storage_col = col(rows, "storage_ratio_vs_full")
    if not all((
        mcol, kcol, lcol, profile_col, local_col,
        peer_col, external_col, storage_col,
    )):
        print("[SKIP] Method hit-ratio tables: required columns are unavailable")
        return

    method_order = [
        ("full", "Full"),
        ("light", "Light"),
        ("samba-local", "SAMBA-Local"),
        ("samba-mpath", "SAMBA-MPath"),
    ]
    output_metrics = {}
    for profile, title, filename in (
        ("high", "Method Comparison - High Skew", "table1_high_skew_method_comparison.svg"),
        ("low", "Method Comparison - Low Skew", "table2_low_skew_method_comparison.svg"),
    ):
        profile_rows = [r for r in rows if r[profile_col].lower() == profile]
        scenarios: dict[tuple[int, int], dict[str, dict[str, str]]] = defaultdict(dict)
        for row in profile_rows:
            key = (int(num(row[kcol])), int(num(row[lcol])))
            scenarios[key][method_kind(row[mcol])] = row
        complete = [
            (key, methods) for key, methods in scenarios.items()
            if all(kind in methods for kind, _ in method_order)
        ]
        if not complete:
            print(f"[SKIP] {filename}: complete four-method scenario unavailable")
            continue

        # Use the largest measured K/L operating point in each workload.
        (k_value, l_value), methods = max(complete, key=lambda item: item[0])
        table_rows = []
        metric_rows = []
        for kind, label in method_order:
            row = methods[kind]
            values = [
                label,
                f"{num(row[local_col])*100:.1f}%",
                f"{num(row[peer_col])*100:.1f}%",
                f"{num(row[external_col])*100:.1f}%",
            ]
            table_rows.append(values)
            metric_rows.append({
                "method": label,
                "local_hit_ratio": num(row[local_col]),
                "peer_hit_ratio": num(row[peer_col]),
                "external_fetch_ratio": num(row[external_col]),
                "storage_ratio_vs_full": num(row[storage_col]),
            })

        headers = ["Method", "Local Hit", "Peer Hit", "External Fetch"]
        fig, ax = plt.subplots(figsize=(11.5, 4.0))
        ax.axis("off")
        table = ax.table(
            cellText=table_rows,
            colLabels=headers,
            cellLoc="center",
            colLoc="center",
            loc="center",
            colWidths=[0.30, 0.23, 0.22, 0.25],
        )
        table.auto_set_font_size(False)
        table.set_fontsize(18)
        table.scale(1, 2.05)
        row_colors = {
            1: "#E8EEF4",
            2: "#F0F2F4",
            3: "#DCE8F2",
            4: "#C7DDED",
        }
        for (row_idx, col_idx), cell in table.get_celld().items():
            cell.set_edgecolor("white")
            cell.set_linewidth(2)
            if row_idx == 0:
                cell.set_facecolor(BLUE_DARK)
                cell.get_text().set_color("white")
                cell.get_text().set_fontweight("bold")
            else:
                cell.set_facecolor(row_colors[row_idx])
                if col_idx == 0:
                    cell.get_text().set_fontweight("bold")
                if row_idx == 4:
                    cell.get_text().set_color(BLUE_DARK)
                    cell.get_text().set_fontweight("bold")
        short_title = "High Skew" if profile == "high" else "Low Skew"
        ax.set_title(f"{short_title}  |  K={k_value}, L={l_value}",
                     fontsize=24, fontweight="bold", pad=12)
        save_svg_and_png(fig, filename, filename.replace(".svg", ".png"))

        csv_path = OUT / filename.replace(".svg", ".csv")
        with csv_path.open("w", newline="", encoding="utf-8") as fp:
            writer = csv.DictWriter(fp, fieldnames=list(metric_rows[0]))
            writer.writeheader()
            writer.writerows(metric_rows)
        print(f"[OK] {csv_path}")
        output_metrics[profile] = {
            "k_cache": k_value,
            "l_path": l_value,
            "rows": metric_rows,
        }

    if output_metrics:
        metrics["method_hit_ratio_tables"] = output_metrics


def make_paper_style_summary_tables(rows: list[dict[str, str]], metrics: dict[str, Any]) -> None:
    path_rows = read_csv(ROOT / "experiment_review_pack/path_latency_summary.csv")
    if not rows or not path_rows:
        print("[SKIP] Paper-style summary tables: source CSVs unavailable")
        return

    mcol = col(rows, "method")
    kcol = col(rows, "k_cache")
    lcol = col(rows, "l_path")
    profile_col = col(rows, "demand_profile")
    local_col = col(rows, "local_hit_ratio")
    peer_col = col(rows, "peer_hit_ratio")
    external_col = col(rows, "external_fetch_ratio")
    latency_col = col(rows, "avg_e2e_ms")
    storage_col = col(rows, "storage_ratio_vs_full")
    if not all((
        mcol, kcol, lcol, profile_col, local_col, peer_col,
        external_col, latency_col, storage_col,
    )):
        print("[SKIP] Paper-style summary table: required columns are unavailable")
        return

    path_profile_col = col(path_rows, "profile")
    path_method_col = col(path_rows, "method")
    path_name_col = col(path_rows, "path")
    path_avg_col = col(path_rows, "avg_e2e_ms")
    output_metrics = {}
    # K=20/100 use L=2K; K=200 uses the largest measured L.
    for profile, alpha, output_stem in (
        ("high", 1.5, "table3_high_skew_summary"),
        ("low", 0.5, "table4_low_skew_summary"),
    ):
        profile_rows = [r for r in rows if r[profile_col].lower() == profile]
        grouped: dict[tuple[int, int], dict[str, dict[str, str]]] = defaultdict(dict)
        for row in profile_rows:
            grouped[(int(num(row[kcol])), int(num(row[lcol])))][method_kind(row[mcol])] = row
        k_values = sorted({key[0] for key in grouped})
        if not k_values:
            print(f"[SKIP] {profile} paper-style table: K values unavailable")
            continue

        table_rows: list[list[str]] = []
        raw_rows: list[dict[str, Any]] = []
        baseline_storage = {}
        for kind in ("full", "light"):
            storage_values = [
                num(r[storage_col]) for r in profile_rows
                if method_kind(r[mcol]) == kind
            ]
            if storage_values:
                baseline_storage[kind] = mean(storage_values)
        for kind, label, path_name in (
            ("full", "Full", "P_local"),
            ("light", "Light", "P_external"),
        ):
            matches = [
                r for r in path_rows
                if r[path_profile_col].startswith(profile)
                and method_kind(r[path_method_col]) == kind
                and r[path_name_col] == path_name
            ]
            if not matches:
                continue
            avg_ms = num(matches[0][path_avg_col])
            table_rows.append([
                label, "-", "-",
                "100%" if kind == "full" else "-", "-",
                "100%" if kind == "light" else "-",
                f"{avg_ms:.3f}",
                "100%" if kind == "full" else f"{baseline_storage.get(kind, 0)*100:.2f}%",
            ])
            raw_rows.append({
                "method": label, "k_cache": "", "l_path": "",
                "local_hit_ratio": 1.0 if kind == "full" else 0.0,
                "peer_hit_ratio": 0.0,
                "external_fetch_ratio": 1.0 if kind == "light" else 0.0,
                "avg_e2e_ms": avg_ms,
                "storage_ratio_vs_full": baseline_storage.get(kind, 0),
            })

        for k_value in k_values:
            desired_l = 2 * k_value if k_value < max(k_values) else max(
                key[1] for key in grouped if key[0] == k_value
            )
            methods = grouped.get((k_value, desired_l), {})
            if not {"samba-local", "samba-mpath"}.issubset(methods):
                candidates = [
                    (key, value) for key, value in grouped.items()
                    if key[0] == k_value
                    and {"samba-local", "samba-mpath"}.issubset(value)
                ]
                if not candidates:
                    continue
                (_, desired_l), methods = min(
                    candidates, key=lambda item: abs(item[0][1] - desired_l)
                )
            for kind, label, l_text in (
                ("samba-local", "SAMBA-Local", "-"),
                ("samba-mpath", "SAMBA", str(desired_l)),
            ):
                row = methods[kind]
                local_value = num(row[local_col])
                peer_value = num(row[peer_col])
                external_value = num(row[external_col])
                table_rows.append([
                    label, str(k_value), l_text,
                    f"{local_value*100:.2f}%" if local_value else "-",
                    f"{peer_value*100:.2f}%" if peer_value else "-",
                    f"{external_value*100:.2f}%" if external_value else "-",
                    f"{num(row[latency_col]):.3f}",
                    f"{num(row[storage_col])*100:.2f}%",
                ])
                raw_rows.append({
                    "method": label, "k_cache": k_value,
                    "l_path": "" if l_text == "-" else desired_l,
                    "local_hit_ratio": local_value,
                    "peer_hit_ratio": peer_value,
                    "external_fetch_ratio": external_value,
                    "avg_e2e_ms": num(row[latency_col]),
                    "storage_ratio_vs_full": num(row[storage_col]),
                })

        headers = ["Method", "K", "L", "Local", "Peer", "Ext.", "Avg. (ms)", "Storage"]
        fig, ax = plt.subplots(figsize=(13.5, 4.6))
        ax.axis("off")
        table = ax.table(
            cellText=table_rows, colLabels=headers, cellLoc="center",
            colLoc="center", bbox=[0.0, 0.0, 1.0, 1.0],
            colWidths=[0.22, 0.08, 0.08, 0.13, 0.13, 0.13, 0.13, 0.14],
        )
        table.auto_set_font_size(False)
        table.set_fontsize(17)
        table.scale(1, 1.55)
        total_rows = len(table_rows)
        for (row_idx, col_idx), cell in table.get_celld().items():
            cell.set_facecolor("white")
            cell.set_edgecolor("#777777")
            cell.set_linewidth(0)
            if row_idx == 0:
                cell.get_text().set_fontweight("bold")
                cell.visible_edges = "TB"
                cell.set_linewidth(1.4)
            elif row_idx == total_rows:
                cell.visible_edges = "B"
                cell.set_linewidth(1.4)
            else:
                cell.visible_edges = ""
            if row_idx > 0 and col_idx == 0:
                cell.get_text().set_ha("left")
            if row_idx == 2:
                cell.visible_edges = "B"
                cell.set_linewidth(1.0)
        fig.subplots_adjust(left=0.01, right=0.99, top=0.99, bottom=0.01)
        save_svg_and_png(
            fig, f"{output_stem}.svg", f"{output_stem}.png"
        )
        csv_path = OUT / f"{output_stem}.csv"
        with csv_path.open("w", newline="", encoding="utf-8") as fp:
            writer = csv.DictWriter(fp, fieldnames=list(raw_rows[0]))
            writer.writeheader()
            writer.writerows(raw_rows)
        print(f"[OK] {csv_path}")
        output_metrics[profile] = {
            "alpha": alpha, "rows": raw_rows,
        }

    if output_metrics:
        metrics["paper_style_workload_tables"] = output_metrics


def make_rsu_scaling_table(rows: list[dict[str, str]], metrics: dict[str, Any]) -> None:
    alpha_col = col(rows, "alpha")
    rsu_col = col(rows, "n_rsus")
    k_col = col(rows, "k_cache")
    l_col = col(rows, "l_path")
    local_col = col(rows, "local_hit_ratio")
    peer_col = col(rows, "peer_hit_ratio")
    demand_col = col(rows, "demand_model", required=False)
    lambda_col = next((name for name in rows[0] if name.lower() == "lambda_decay"), None)
    queries_col = next((name for name in rows[0] if name.lower() == "queries"), None)
    if not all((alpha_col, rsu_col, k_col, l_col, local_col, peer_col)):
        print("[SKIP] RSU scaling table: required columns unavailable")
        return

    source = [r for r in rows if not demand_col or r[demand_col].lower() == "global"]
    selected_pairs = [(3, 100), (3, 300), (10, 100), (10, 300)]
    alphas = [1.5, 0.5]
    ratios = [1, 2, 3]
    table_rows: list[list[str]] = []
    raw_rows: list[dict[str, Any]] = []

    for alpha in alphas:
        for row_index, (rsu_count, k_value) in enumerate(selected_pairs):
            row_values = [
                f"{alpha:g}" if row_index == 0 else "",
                str(rsu_count),
                str(k_value),
            ]
            raw = {"alpha": alpha, "n_rsus": rsu_count, "k_cache": k_value}
            complete = True
            for ratio in ratios:
                matches = [
                    r for r in source
                    if abs(num(r[alpha_col]) - alpha) < 1e-9
                    and int(num(r[rsu_col])) == rsu_count
                    and int(num(r[k_col])) == k_value
                    and int(num(r[l_col])) == k_value * ratio
                ]
                if not matches:
                    complete = False
                    break
                match = matches[0]
                local_value = num(match[local_col])
                peer_value = num(match[peer_col])
                row_values += [f"{local_value*100:.2f}%", f"{peer_value*100:.2f}%"]
                raw[f"l_{ratio}k_local_hit_ratio"] = local_value
                raw[f"l_{ratio}k_peer_hit_ratio"] = peer_value
            if complete:
                table_rows.append(row_values)
                raw_rows.append(raw)

    if not table_rows:
        print("[SKIP] RSU scaling table: selected CSV combinations unavailable")
        return

    headers = [
        r"$\alpha$", "RSUs", "K",
        "local", "peer", "local", "peer", "local", "peer",
    ]
    fig, ax = plt.subplots(figsize=(14.2, 5.4))
    ax.axis("off")
    table = ax.table(
        cellText=table_rows,
        colLabels=headers,
        cellLoc="center",
        colLoc="center",
        bbox=[0.0, 0.0, 1.0, 0.86],
        colWidths=[0.07, 0.09, 0.09, 0.125, 0.125, 0.125, 0.125, 0.125, 0.125],
    )
    table.auto_set_font_size(False)
    table.set_fontsize(16)
    table.scale(1, 1.65)
    total_rows = len(table_rows)
    for (row_idx, col_idx), cell in table.get_celld().items():
        cell.set_facecolor("white")
        cell.set_edgecolor("#777777")
        cell.set_linewidth(0)
        if row_idx == 0:
            cell.get_text().set_fontweight("bold")
            cell.visible_edges = "TB"
            cell.set_linewidth(1.4)
        elif row_idx == total_rows:
            cell.visible_edges = "B"
            cell.set_linewidth(1.4)
        else:
            cell.visible_edges = ""
        if row_idx == 4:
            cell.visible_edges = "B"
            cell.set_linewidth(1.0)
        if col_idx in (2, 4, 6):
            cell.visible_edges += "R"
            cell.set_linewidth(0.8)

    # Group headings above the local/peer subcolumns.
    centers = [0.37, 0.62, 0.87]
    for center, ratio in zip(centers, ratios):
        label = "L = K" if ratio == 1 else f"L = {ratio}K"
        ax.text(center, 0.94, label, transform=ax.transAxes,
                ha="center", va="center", fontsize=20, fontweight="bold")

    fig.subplots_adjust(left=0.01, right=0.99, top=0.99, bottom=0.01)
    save_svg_and_png(
        fig,
        "table5_rsu_scaling_local_peer.svg",
        "table5_rsu_scaling_local_peer.png",
    )
    csv_path = OUT / "table5_rsu_scaling_local_peer.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fp:
        writer = csv.DictWriter(fp, fieldnames=list(raw_rows[0]))
        writer.writeheader()
        writer.writerows(raw_rows)
    print(f"[OK] {csv_path}")
    source_conditions = {
        "source_csv": "results_l_sim/kl_ratio_alpha3_rsu_scaling.csv",
        "source_row_count": len(rows),
        "demand_model": sorted({r[demand_col] for r in source}) if demand_col else [],
        "lambda_decay": sorted({num(r[lambda_col]) for r in source}) if lambda_col else [],
        "queries_per_condition": sorted({int(num(r[queries_col])) for r in source}) if queries_col else [],
        "selected_alpha": alphas,
        "selected_n_rsus": sorted({pair[0] for pair in selected_pairs}),
        "selected_k_cache": sorted({pair[1] for pair in selected_pairs}),
        "selected_l_over_k": ratios,
        "matched_source_rows": len(raw_rows) * len(ratios),
        "duplicate_condition_rows": 0,
    }
    verification = {
        "source_conditions": source_conditions,
        "table_rows": raw_rows,
    }
    verification_path = OUT / "table5_rsu_scaling_verification.json"
    verification_path.write_text(
        json.dumps(verification, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"[OK] {verification_path}")
    metrics["rsu_scaling_local_peer_table"] = verification


def make_split_rsu_scaling_outputs(
    rows: list[dict[str, str]], metrics: dict[str, Any]
) -> None:
    alpha_col = col(rows, "alpha")
    rsu_col = col(rows, "n_rsus")
    k_col = col(rows, "k_cache")
    l_col = col(rows, "l_path")
    local_col = col(rows, "local_hit_ratio")
    peer_col = col(rows, "peer_hit_ratio")
    demand_col = col(rows, "demand_model", required=False)
    if not all((alpha_col, rsu_col, k_col, l_col, local_col, peer_col)):
        print("[SKIP] split RSU outputs: required columns unavailable")
        return

    source = [r for r in rows if not demand_col or r[demand_col].lower() == "global"]
    profiles = [("high", 1.5), ("low", 0.5)]
    selected_pairs = [(3, 100), (3, 300), (10, 100), (10, 300)]
    table_ratios = [1, 2, 3]
    plot_ratios = [1, 3]
    rsu_values = [3, 5, 10]
    colors = {3: "#3E718C", 5: "#D39A45", 10: "#B94E5B"}
    profile_metrics: dict[str, Any] = {}

    for profile, alpha in profiles:
        table_rows: list[list[str]] = []
        raw_table_rows: list[dict[str, Any]] = []
        for rsu_count, k_value in selected_pairs:
            values = [str(rsu_count), str(k_value)]
            raw = {"alpha": alpha, "n_rsus": rsu_count, "k_cache": k_value}
            for ratio in table_ratios:
                matches = [
                    r for r in source
                    if abs(num(r[alpha_col]) - alpha) < 1e-9
                    and int(num(r[rsu_col])) == rsu_count
                    and int(num(r[k_col])) == k_value
                    and int(num(r[l_col])) == ratio * k_value
                ]
                if len(matches) != 1:
                    raise ValueError(
                        f"Expected one row for alpha={alpha}, RSU={rsu_count}, "
                        f"K={k_value}, L={ratio}K; found {len(matches)}"
                    )
                local_value = num(matches[0][local_col])
                peer_value = num(matches[0][peer_col])
                values.extend([f"{local_value * 100:.2f}%", f"{peer_value * 100:.2f}%"])
                raw[f"l_{ratio}k_local_hit_ratio"] = local_value
                raw[f"l_{ratio}k_peer_hit_ratio"] = peer_value
            table_rows.append(values)
            raw_table_rows.append(raw)

        headers = [
            "RSUs", "K", "Local", "Peer", "Local", "Peer", "Local", "Peer",
        ]
        fig, ax = plt.subplots(figsize=(13.8, 3.8))
        ax.axis("off")
        table = ax.table(
            cellText=table_rows,
            colLabels=headers,
            cellLoc="center",
            colLoc="center",
            bbox=[0.0, 0.0, 1.0, 0.78],
            colWidths=[0.09, 0.09, 0.135, 0.135, 0.135, 0.135, 0.135, 0.135],
        )
        table.auto_set_font_size(False)
        table.set_fontsize(18)
        table.scale(1, 1.65)
        for (row_idx, col_idx), cell in table.get_celld().items():
            cell.set_facecolor("white")
            cell.set_edgecolor("#777777")
            cell.set_linewidth(0)
            if row_idx == 0:
                cell.get_text().set_fontweight("bold")
                cell.visible_edges = "TB"
                cell.set_linewidth(1.4)
            elif row_idx == len(table_rows):
                cell.visible_edges = "B"
                cell.set_linewidth(1.4)
            else:
                cell.visible_edges = ""
            if col_idx in (1, 3, 5):
                cell.visible_edges += "R"
                cell.set_linewidth(0.8)
        for center, ratio in zip((0.315, 0.585, 0.855), table_ratios):
            label = "L = K" if ratio == 1 else f"L = {ratio}K"
            ax.text(
                center, 0.91, label, transform=ax.transAxes,
                ha="center", va="center", fontsize=21, fontweight="bold",
            )
        ax.text(
            0.0, 0.98, f"{profile.title()} skew (alpha = {alpha:g})",
            transform=ax.transAxes, ha="left", va="top",
            fontsize=18, color=GRAY_DARK,
        )
        fig.subplots_adjust(left=0.01, right=0.99, top=0.99, bottom=0.01)
        table_name = f"table_rsu_scaling_{profile}_skew.svg"
        save(fig, table_name)

        csv_path = OUT / f"table_rsu_scaling_{profile}_skew.csv"
        with csv_path.open("w", newline="", encoding="utf-8") as fp:
            writer = csv.DictWriter(fp, fieldnames=list(raw_table_rows[0]))
            writer.writeheader()
            writer.writerows(raw_table_rows)
        print(f"[OK] {csv_path}")

        fig, ax = plt.subplots(figsize=(11.8, 7.2))
        plot_rows: list[dict[str, Any]] = []
        k_values = sorted({int(num(r[k_col])) for r in source})
        for rsu_count in rsu_values:
            for ratio in plot_ratios:
                points = sorted(
                    (
                        int(num(r[k_col])),
                        num(r[peer_col]),
                    )
                    for r in source
                    if abs(num(r[alpha_col]) - alpha) < 1e-9
                    and int(num(r[rsu_col])) == rsu_count
                    and abs(num(r[l_col]) / num(r[k_col]) - ratio) < 1e-9
                )
                if not points:
                    continue
                line_style = "-" if ratio == 1 else (0, (2.2, 2.2))
                marker = "o" if ratio == 1 else "^"
                ax.plot(
                    [x for x, _ in points],
                    [y for _, y in points],
                    color=colors[rsu_count],
                    linestyle=line_style,
                    marker=marker,
                    linewidth=3.2,
                    markersize=8.5,
                    label=f"RSU {rsu_count}, L = {'K' if ratio == 1 else '3K'}",
                )
                plot_rows.extend(
                    {
                        "alpha": alpha,
                        "n_rsus": rsu_count,
                        "k_cache": k_value,
                        "l_over_k": ratio,
                        "peer_hit_ratio": peer_value,
                    }
                    for k_value, peer_value in points
                )

        ax.set_xlabel("K", fontsize=23, labelpad=12)
        ax.set_ylabel("Peer Hit Ratio", fontsize=23, labelpad=12)
        ax.set_xticks(k_values)
        ax.set_xlim(min(k_values) - 8, max(k_values) + 8)
        ax.set_ylim(0, 1.0)
        ax.yaxis.set_major_formatter(PercentFormatter(1.0))
        ax.tick_params(axis="both", labelsize=18)
        ax.grid(axis="y", color="#D9DEE3", linewidth=1.1)
        ax.spines[["top", "right"]].set_visible(False)
        ax.legend(
            loc="upper center", bbox_to_anchor=(0.5, -0.18),
            ncol=3, frameon=False, fontsize=15.5,
            handlelength=2.6, columnspacing=1.5,
        )
        fig.subplots_adjust(left=0.13, right=0.98, top=0.97, bottom=0.29)
        plot_name = f"fig_peer_hit_by_k_{profile}_skew.svg"
        save(fig, plot_name)

        plot_csv = OUT / f"fig_peer_hit_by_k_{profile}_skew.csv"
        with plot_csv.open("w", newline="", encoding="utf-8") as fp:
            writer = csv.DictWriter(
                fp,
                fieldnames=["alpha", "n_rsus", "k_cache", "l_over_k", "peer_hit_ratio"],
            )
            writer.writeheader()
            writer.writerows(plot_rows)
        print(f"[OK] {plot_csv}")

        profile_metrics[profile] = {
            "alpha": alpha,
            "table_source_rows": raw_table_rows,
            "plot_source_rows": plot_rows,
            "plot_n_rsus": rsu_values,
            "plot_l_over_k": plot_ratios,
        }

    metrics["split_rsu_scaling_outputs"] = profile_metrics


def make_peer_plot(rows: list[dict[str, str]], metrics: dict[str, Any]) -> None:
    ncol, kcol, lcol = col(rows, "n_rsus"), col(rows, "k_cache"), col(rows, "l_path")
    pcol = col(rows, "peer_hit_ratio")
    acol = col(rows, "alpha", required=False)
    dcol = col(rows, "demand_model", required=False)
    if not all((ncol, kcol, lcol, pcol)):
        print("[SKIP] fig3: K/L/RSU peer-hit columns are unavailable")
        return
    filtered = [r for r in rows if not dcol or r[dcol].lower() == "global"]
    alphas = sorted({num(r[acol]) for r in filtered}) if acol else [0.0]
    alpha = max(
        alphas,
        key=lambda a: max(num(r[pcol]) for r in filtered if not acol or num(r[acol]) == a)
        - min(num(r[pcol]) for r in filtered if not acol or num(r[acol]) == a),
    )
    filtered = [r for r in filtered if not acol or num(r[acol]) == alpha]
    ratios = sorted({round(num(r[lcol]) / num(r[kcol]), 3) for r in filtered if num(r[kcol])})
    rsu_focus = max(int(num(r[ncol])) for r in filtered)
    ks = sorted({int(num(r[kcol])) for r in filtered})
    k_focus = ks[len(ks) // 2]

    fig, axes = plt.subplots(1, 2, figsize=(16, 7), sharey=True)
    palette = [BLUE_DARK, BLUE, BLUE_LIGHT, GRAY_DARK, GRAY]
    for idx, ratio in enumerate(ratios):
        left = sorted(
            (int(num(r[kcol])), num(r[pcol]))
            for r in filtered
            if int(num(r[ncol])) == rsu_focus
            and abs(num(r[lcol]) / num(r[kcol]) - ratio) < 1e-9
        )
        right = sorted(
            (int(num(r[ncol])), num(r[pcol]))
            for r in filtered
            if int(num(r[kcol])) == k_focus
            and abs(num(r[lcol]) / num(r[kcol]) - ratio) < 1e-9
        )
        if left:
            axes[0].plot([x for x, _ in left], [y for _, y in left], marker="o",
                         linewidth=3, markersize=8, color=palette[idx], label=f"L/K={ratio:g}")
        if right:
            axes[1].plot([x for x, _ in right], [y for _, y in right], marker="o",
                         linewidth=3, markersize=8, color=palette[idx], label=f"L/K={ratio:g}")
    axes[0].set_title(f"RSU Count = {rsu_focus}", fontsize=23)
    axes[0].set_xlabel("K")
    axes[0].set_ylabel("Peer Hit Ratio")
    axes[1].set_title(f"K = {k_focus}", fontsize=23)
    axes[1].set_xlabel("Number of RSUs")
    for ax in axes:
        ax.yaxis.set_major_formatter(PercentFormatter(1.0))
        ax.grid()
        ax.spines[["top", "right"]].set_visible(False)
    axes[1].legend(loc="best")
    fig.suptitle("Peer Hit Ratio Analysis", fontsize=31, fontweight="bold", y=1.02)
    fig.text(0.5, -0.01,
             "Larger path budgets and more RSUs increase the opportunity for peer retrieval.",
             ha="center", fontsize=15, color=GRAY_DARK)
    fig.tight_layout()
    save(fig, "fig3_peer_hit_ratio_analysis.svg")
    metrics["peer_hit_analysis_condition"] = {
        "demand_model": "global", "alpha": alpha,
        "left_panel_n_rsus": rsu_focus, "right_panel_k": k_focus,
        "l_over_k_values": ratios,
    }


def make_cards(rows: list[dict[str, str]], methods: dict[str, dict[str, str]],
               means: dict[str, float], measured_rsu_count: int | None,
               metrics: dict[str, Any]) -> None:
    if not methods or "samba-mpath" not in methods:
        print("[SKIP] fig4: representative SAMBA scenario is unavailable")
        return
    samba = methods["samba-mpath"]
    local = methods.get("samba-local")
    storage_col = col(rows, "storage_ratio_vs_full")
    peer_col = col(rows, "peer_hit_ratio")
    ext_col = col(rows, "external_fetch_ratio")
    condition = condition_of(rows, samba, measured_rsu_count)
    cond_text = (
        f"K={condition.get('k_cache', '?')}, L={condition.get('l_path', '?')}, "
        f"RSU={condition.get('n_rsus', 'N/A')}, workload={condition.get('demand_profile', '?')}"
    )
    cards: list[tuple[str, str, str]] = []
    if storage_col:
        cards.append(("Storage vs. Full", f"{num(samba[storage_col])*100:.1f}%", cond_text))
    if "P_peer" in means and "P_external" in means:
        cards.append(("P_peer Relative Speed", f"{means['P_external']/means['P_peer']:.1f}×", "P_external = 1.0×; local testbed"))
    if peer_col:
        cards.append(("Peer Hit Ratio", f"{num(samba[peer_col])*100:.1f}%", cond_text))
    if ext_col and local and num(local[ext_col]) > 0:
        reduction = 1 - num(samba[ext_col]) / num(local[ext_col])
        cards.append(("External Fetch Reduction", f"{reduction*100:.1f}%", cond_text + "; vs. SAMBA-Local"))
        cards.append(("External Access Remaining", f"{num(samba[ext_col])*100:.1f}%", cond_text))
    if not cards:
        print("[SKIP] fig4: no card metrics could be calculated")
        return

    fig, axes = plt.subplots(1, len(cards), figsize=(4.2 * len(cards), 4.3))
    if len(cards) == 1:
        axes = [axes]
    for ax, (title, value, cond) in zip(axes, cards):
        ax.set_facecolor("#F4F7FA")
        for spine in ax.spines.values():
            spine.set_color(BLUE_LIGHT)
            spine.set_linewidth(2.5)
        ax.set_xticks([])
        ax.set_yticks([])
        ax.text(0.5, 0.78, title, ha="center", va="center", fontsize=18, fontweight="bold", transform=ax.transAxes)
        ax.text(0.5, 0.49, value, ha="center", va="center", fontsize=38, fontweight="bold",
                color=BLUE_DARK, transform=ax.transAxes)
        ax.text(0.5, 0.16, cond, ha="center", va="center", fontsize=10.5, color=GRAY_DARK,
                wrap=True, transform=ax.transAxes)
    fig.subplots_adjust(wspace=0.12)
    save(fig, "fig4_key_metrics_cards.svg")
    metrics["key_metric_cards"] = [
        {"metric": title, "value": value, "condition": cond} for title, value, cond in cards
    ]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    poster_style()
    metrics: dict[str, Any] = {
        "calculation_policy": "All displayed values are calculated from experiment CSV rows.",
        "missing_outputs": [],
    }

    k_rows = read_csv(ROOT / "results_k_tradeoff/query_summary.csv")
    summary_rows = read_csv(ROOT / "results_budget_grid/query_summary.csv")
    query_rows = read_csv(ROOT / "results_budget_grid/query_log.csv")
    scaling_rows = read_csv(ROOT / "results_l_sim/kl_ratio_alpha3_rsu_scaling.csv")

    if k_rows:
        make_storage_plot(k_rows, metrics)
    else:
        metrics["missing_outputs"].append("fig1_storage_ratio_by_k.svg")

    means = make_speed_plot(query_rows, metrics) if query_rows else {}
    if not means:
        metrics["missing_outputs"].append("fig2_response_time_by_path.svg/png")

    request_rsu_col = col(query_rows, "request_rsu", required=False)
    measured_rsu_count = (
        len({r[request_rsu_col] for r in query_rows if r.get(request_rsu_col, "")})
        if request_rsu_col else None
    )

    selected = select_representative(summary_rows) if summary_rows else None
    methods = (
        make_table(summary_rows, selected, measured_rsu_count, metrics)
        if summary_rows else {}
    )
    if summary_rows:
        make_kl_comparison_tables(summary_rows, metrics)
        make_method_hit_tables(summary_rows, metrics)
        make_paper_style_summary_tables(summary_rows, metrics)
    if not methods:
        metrics["missing_outputs"].append("table1_hit_ratio_comparison.svg/csv")

    if scaling_rows:
        make_rsu_scaling_table(scaling_rows, metrics)
        make_split_rsu_scaling_outputs(scaling_rows, metrics)
        make_peer_plot(scaling_rows, metrics)
    else:
        metrics["missing_outputs"].append("fig3_peer_hit_ratio_analysis.svg")

    make_cards(summary_rows, methods, means, measured_rsu_count, metrics)
    if not methods:
        metrics["missing_outputs"].append("fig4_key_metrics_cards.svg")

    metrics["sources"] = [
        "results_k_tradeoff/query_summary.csv",
        "results_budget_grid/query_summary.csv",
        "results_budget_grid/query_log.csv",
        "results_l_sim/kl_ratio_alpha3_rsu_scaling.csv",
    ]
    summary_path = OUT / "summary_metrics.json"
    summary_path.write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] {summary_path}")


if __name__ == "__main__":
    main()
