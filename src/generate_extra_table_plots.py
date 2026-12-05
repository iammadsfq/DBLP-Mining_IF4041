"""Generate publication-ready plots for all previously unplotted tables in tables/."""

import os
import sys
sys.path.insert(0, ".")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src.plotting import PALETTE, apply_publication_style, clean_axes, save_figure

OUT_DIR = "outputs/figures"


def plot_01b_preprocessing_summary() -> None:
    """Plot preprocessing_summary.csv: dropped records by step & overall retention."""
    df = pd.read_csv("tables/preprocessing_summary.csv")
    raw_val = int(df.loc[df["Tahap"] == "Raw records (inproceedings 2015-2025)", "Jumlah"].iloc[0])
    clean_val = int(df.loc[df["Tahap"] == "Cleaned records", "Jumlah"].iloc[0])
    dropped = df[df["Tahap"].str.startswith("Dropped:")].copy()
    dropped["stage"] = (
        dropped["Tahap"]
        .str.replace("Dropped: ", "", regex=False)
        .replace({
            "duplicate (title_norm, year, venue)": "Duplicate (title, year, venue)",
            "empty authors": "Empty authors",
            "missing/empty venue": "Missing/empty venue",
            "duplicate key": "Duplicate key",
            "missing key/title": "Missing key/title",
            "invalid year": "Invalid year",
        })
    )
    dropped["count"] = dropped["Jumlah"].abs()
    dropped = dropped.sort_values("count", ascending=True)

    fig, axes = plt.subplots(1, 2, figsize=(14.5, 4.8), gridspec_kw={"width_ratios": [1.35, 1.0]})

    # Left: Dropped counts by step
    colors_l = [PALETTE["red_strong"] if c > 0 else PALETTE["neutral"] for c in dropped["count"]]
    bars = axes[0].barh(dropped["stage"], dropped["count"], color=colors_l, edgecolor="black", linewidth=1.5)
    for bar, c in zip(bars, dropped["count"]):
        axes[0].text(
            c + 55,
            bar.get_y() + bar.get_height() / 2,
            f"{c:,}",
            va="center",
            fontsize=11,
            fontweight="bold",
        )
    axes[0].set_title("Record Dihapus per Tahap Preprocessing")
    axes[0].set_xlabel("Jumlah Record Dihapus")
    axes[0].set_xlim(0, dropped["count"].max() * 1.2)
    clean_axes(axes[0], grid_axis="x")

    # Right: Dynamic y-axis comparison of Raw vs Cleaned records
    cats = ["Raw\n(2015–2025)", "Cleaned\n(Final)"]
    vals = [raw_val, clean_val]
    bars2 = axes[1].bar(
        cats,
        vals,
        width=0.52,
        color=[PALETTE["neutral"], PALETTE["blue_main"]],
        edgecolor="black",
        linewidth=1.6,
    )
    axes[1].set_ylim(1_990_000, 2_007_500)
    for bar, v in zip(bars2, vals):
        pct = v / raw_val * 100
        axes[1].text(
            bar.get_x() + bar.get_width() / 2,
            v + 450,
            f"{v:,}\n({pct:.2f}%)",
            ha="center",
            va="bottom",
            fontsize=11,
            fontweight="bold",
        )
    axes[1].annotate(
        f"-{raw_val - clean_val:,} (-{(raw_val - clean_val) / raw_val * 100:.2f}%)",
        xy=(1, clean_val),
        xytext=(0.55, 1_995_000),
        ha="center",
        fontsize=11,
        fontweight="bold",
        color=PALETTE["red_strong"],
        arrowprops=dict(arrowstyle="->", color=PALETTE["red_strong"], lw=1.8),
    )
    axes[1].set_title("Retensi Data Setelah Preprocessing (Zoomed Y-Axis)")
    axes[1].set_ylabel("Jumlah Record")
    axes[1].yaxis.set_major_formatter(lambda x, _: f"{int(x):,}")
    clean_axes(axes[1], grid_axis="y")

    save_figure(fig, os.path.join(OUT_DIR, "01b_preprocessing_summary"))
    plt.close(fig)


def plot_02c_ranking_comparison_shift() -> None:
    """Plot ranking_comparison_pub_vs_authors.csv: rank_diff & unique_authors_per_paper."""
    df = pd.read_csv("tables/ranking_comparison_pub_vs_authors.csv").iloc[::-1].reset_index(drop=True)

    fig, axes = plt.subplots(1, 2, figsize=(15.5, 6.4))

    # Left: Rank shift (rank_pub - rank_auth)
    shifts = df["rank_diff"]
    colors_s = [
        PALETTE["green_3"] if d > 0 else (PALETTE["red_strong"] if d < 0 else PALETTE["neutral"])
        for d in shifts
    ]
    bars1 = axes[0].barh(df["venue"], shifts, color=colors_s, edgecolor="black", linewidth=1.4)
    axes[0].axvline(0, color="black", linewidth=1.4)
    for bar, row in zip(bars1, df.itertuples(index=False)):
        d = row.rank_diff
        label = f"+{d} (#{row.rank_pub}→#{row.rank_auth})" if d > 0 else (
            f"{d} (#{row.rank_pub}→#{row.rank_auth})" if d < 0 else f"0 (#{row.rank_pub})"
        )
        if d >= 0:
            axes[0].text(d + 0.5, bar.get_y() + bar.get_height() / 2, label, va="center", ha="left", fontsize=9.5, fontweight="bold")
        else:
            axes[0].text(d - 0.5, bar.get_y() + bar.get_height() / 2, label, va="center", ha="right", fontsize=9.5, fontweight="bold")
    axes[0].set_title("Pergeseran Peringkat: Publikasi vs Author Unik (Top 15)")
    axes[0].set_xlabel("Selisih Peringkat (rank_pub − rank_auth)")
    axes[0].set_xlim(-35, 11.5)
    clean_axes(axes[0], grid_axis="x")

    # Right: Unique authors per paper
    ratio = df["unique_authors_per_paper"]
    mean_ratio = float(ratio.mean())
    colors_r = [PALETTE["blue_main"] if r >= mean_ratio else PALETTE["red_2"] for r in ratio]
    bars2 = axes[1].barh(df["venue"], ratio, color=colors_r, edgecolor="black", linewidth=1.4)
    axes[1].axvline(mean_ratio, color="black", linestyle="--", linewidth=1.6, zorder=3, label=f"Rata-rata Top 15 ({mean_ratio:.2f})")
    for bar, r in zip(bars2, ratio):
        axes[1].text(
            r + 0.04,
            bar.get_y() + bar.get_height() / 2,
            f"{r:.2f}",
            va="center",
            fontsize=10,
            fontweight="bold",
            zorder=4,
            bbox=dict(facecolor="white", alpha=0.88, edgecolor="none", pad=0.8),
        )
    axes[1].set_title("Rasio Author Unik per Paper (Top 15 Konferensi)")
    axes[1].set_xlabel("Unique Authors per Paper")
    axes[1].set_xlim(0, ratio.max() * 1.18)
    axes[1].legend(loc="lower right")
    clean_axes(axes[1], grid_axis="x")

    save_figure(fig, os.path.join(OUT_DIR, "02c_ranking_comparison_shift"))
    plt.close(fig)


def plot_03a_transaction_summary_comparison() -> None:
    """Plot task3_transaction_summary.csv: scale, single vs multi-item, length percentiles."""
    df = pd.read_csv("tables/task3_transaction_summary.csv").set_index("representation")
    ab = df.loc["Author-Based"]
    ay = df.loc["Author-Year-Based"]

    fig, axes = plt.subplots(1, 3, figsize=(16.5, 4.9))

    # Panel A: Scale (Millions)
    metrics_a = ["Jumlah\nTransaksi", "Total Kemunculan\nItem"]
    ab_a = [ab["num_transactions"] / 1e6, ab["total_item_occurrences"] / 1e6]
    ay_a = [ay["num_transactions"] / 1e6, ay["total_item_occurrences"] / 1e6]
    x = np.arange(len(metrics_a))
    w = 0.34
    b1 = axes[0].bar(x - w / 2, ab_a, w, label="Author-Based", color=PALETTE["blue_main"], edgecolor="black", linewidth=1.5)
    b2 = axes[0].bar(x + w / 2, ay_a, w, label="Author-Year-Based", color=PALETTE["red_2"], edgecolor="black", linewidth=1.5, hatch="//")
    for bar in list(b1) + list(b2):
        h = bar.get_height()
        axes[0].text(bar.get_x() + bar.get_width() / 2, h + 0.14, f"{h:.2f}M", ha="center", va="bottom", fontsize=10, fontweight="bold")
    axes[0].set_title("Skala Transaksi & Kemunculan Item")
    axes[0].set_ylabel("Jumlah (Juta)")
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(metrics_a)
    axes[0].set_ylim(0, max(ay_a) * 1.22)
    axes[0].legend(loc="upper left")
    clean_axes(axes[0], grid_axis="y")

    # Panel B: 100% Stacked Single vs Multi-Item
    reps = ["Author-Based", "Author-Year-\nBased"]
    single_pcts = [ab["single_item_pct"], ay["single_item_pct"]]
    multi_pcts = [ab["multi_item_pct"], ay["multi_item_pct"]]
    xb = np.arange(len(reps))
    axes[1].bar(xb, single_pcts, width=0.5, label="Single-Item (n = 1)", color=PALETTE["neutral"], edgecolor="black", linewidth=1.5)
    axes[1].bar(xb, multi_pcts, width=0.5, bottom=single_pcts, label="Multi-Item (n ≥ 2)", color=PALETTE["green_3"], edgecolor="black", linewidth=1.5, hatch="..")
    for i, (s, m) in enumerate(zip(single_pcts, multi_pcts)):
        axes[1].text(i, s / 2, f"{s:.2f}%", ha="center", va="center", fontsize=11, fontweight="bold")
        axes[1].text(
            i,
            s + m / 2,
            f"{m:.2f}%",
            ha="center",
            va="center",
            fontsize=11,
            fontweight="bold",
            bbox=dict(facecolor=PALETTE["green_1"], alpha=0.92, edgecolor="none", pad=2.0),
        )
    axes[1].set_title("Komposisi Single-Item vs Multi-Item")
    axes[1].set_ylabel("Persentase Transaksi (%)")
    axes[1].set_xticks(xb)
    axes[1].set_xticklabels(reps)
    axes[1].set_ylim(0, 118)
    axes[1].legend(loc="upper center", ncol=2)
    clean_axes(axes[1], grid_axis="y")

    # Panel C: Length Percentiles (Mean, P90, P95, P99) + Max callout
    metrics_c = ["Mean", "P90", "P95", "P99"]
    ab_c = [ab["mean_items_per_tx"], ab["p90_items"], ab["p95_items"], ab["p99_items"]]
    ay_c = [ay["mean_items_per_tx"], ay["p90_items"], ay["p95_items"], ay["p99_items"]]
    xc = np.arange(len(metrics_c))
    b3 = axes[2].bar(xc - w / 2, ab_c, w, label="Author-Based", color=PALETTE["blue_main"], edgecolor="black", linewidth=1.5)
    b4 = axes[2].bar(xc + w / 2, ay_c, w, label="Author-Year-Based", color=PALETTE["red_2"], edgecolor="black", linewidth=1.5, hatch="//")
    for bar, val in zip(list(b3) + list(b4), ab_c + ay_c):
        txt = f"{val:.2f}" if val < 3 and val != int(val) else f"{val:.0f}"
        axes[2].text(bar.get_x() + bar.get_width() / 2, val + 0.5, txt, ha="center", va="bottom", fontsize=10, fontweight="bold")
    axes[2].text(
        0.04,
        0.88,
        f"Max items: {int(ab['max_items'])} (Author) vs {int(ay['max_items'])} (Author-Year)",
        transform=axes[2].transAxes,
        fontsize=9.8,
        fontweight="bold",
        bbox=dict(boxstyle="round,pad=0.35", facecolor="#F4F8FC", edgecolor=PALETTE["blue_main"], lw=1.2),
    )
    axes[2].set_title("Statistik Panjang Transaksi (Mean & Persentil)")
    axes[2].set_ylabel("Jumlah Venue Unik / Transaksi")
    axes[2].set_xticks(xc)
    axes[2].set_xticklabels(metrics_c)
    axes[2].set_ylim(0, max(ab_c) * 1.24)
    clean_axes(axes[2], grid_axis="y")

    save_figure(fig, os.path.join(OUT_DIR, "03a_transaction_summary_comparison"))
    plt.close(fig)


def plot_04d_top10_itemsets_thresholds() -> None:
    """Plot task4_top10_itemsets_per_minsup.csv + top multi-itemset benchmarks against cutoffs."""
    top10 = pd.read_csv("tables/task4_top10_itemsets_per_minsup.csv")
    t10_01 = top10[top10["min_support"] == 0.001].copy()
    is01 = pd.read_csv("tables/task4_frequent_itemsets_01pct.csv")
    top_2is = is01[is01["length"] == 2].head(1)
    top_3is = is01[is01["length"] == 3].head(1)

    combined = pd.concat([t10_01, top_2is, top_3is], ignore_index=True)
    combined = combined.sort_values("support_pct", ascending=True).reset_index(drop=True)

    fig, ax = plt.subplots(figsize=(10.5, 5.8))
    color_map = {1: PALETTE["blue_main"], 2: PALETTE["teal"], 3: PALETTE["green_3"]}
    hatch_map = {1: "", 2: "//", 3: ".."}
    bars = []
    for idx, row in combined.iterrows():
        b = ax.barh(
            idx,
            row["support_pct"],
            color=color_map[row["length"]],
            edgecolor="black",
            linewidth=1.4,
            hatch=hatch_map[row["length"]],
        )
        bars.append((b[0], row))

    ax.set_yticks(range(len(combined)))
    ax.set_yticklabels([f"{r['itemset']} ({r['length']}-IS)" for _, r in combined.iterrows()])

    for bar, row in bars:
        ax.text(
            row["support_pct"] + 0.04,
            bar.get_y() + bar.get_height() / 2,
            f"{row['support_pct']:.2f}% ({int(row['tx_count']):,})",
            va="center",
            fontsize=9.8,
            fontweight="bold",
        )

    for thr, lbl, col in [
        (0.5, "0.5%\n(75 itemsets)", PALETTE["teal"]),
        (1.0, "1.0%\n(25 itemsets)", PALETTE["violet"]),
        (2.0, "2.0%\n(4 itemsets)", PALETTE["red_strong"]),
    ]:
        ax.axvline(thr, color=col, linestyle="--", linewidth=2.0, zorder=2)
        ax.text(
            thr + 0.03,
            len(combined) - 0.1,
            lbl,
            color=col,
            fontsize=9.5,
            fontweight="bold",
            va="bottom",
            bbox=dict(facecolor="white", alpha=0.9, edgecolor="none", pad=1.0),
        )

    from matplotlib.patches import Patch
    legend_handles = [
        Patch(facecolor=PALETTE["blue_main"], edgecolor="black", label="Top 10 1-Itemsets"),
        Patch(facecolor=PALETTE["teal"], edgecolor="black", hatch="//", label="Top 2-Itemset"),
        Patch(facecolor=PALETTE["green_3"], edgecolor="black", hatch="..", label="Top 3-Itemset"),
    ]
    ax.legend(handles=legend_handles, loc="lower right")
    ax.set_title("Top 10 Frequent Itemsets (+ Top 2/3-Itemset) vs Ambang Batas min_support", pad=12)
    ax.set_xlabel("Support (% dari 1,822,489 Author)")
    ax.set_xlim(0, combined["support_pct"].max() * 1.24)
    ax.set_ylim(-0.7, len(combined) + 0.95)
    clean_axes(ax, grid_axis="x")

    save_figure(fig, os.path.join(OUT_DIR, "04d_top10_itemsets_thresholds"))
    plt.close(fig)


def plot_04e_top_4_and_5_itemsets() -> None:
    """Plot Top 10 4-itemsets and all 8 5-itemsets from task4_frequent_itemsets_01pct.csv."""
    is01 = pd.read_csv("tables/task4_frequent_itemsets_01pct.csv")
    is4 = is01[is01["length"] == 4].head(10).iloc[::-1].reset_index(drop=True)
    is5 = is01[is01["length"] == 5].iloc[::-1].reset_index(drop=True)

    fig, axes = plt.subplots(1, 2, figsize=(15.5, 5.2))

    bars4 = axes[0].barh(is4["itemset"], is4["support_pct"], color=PALETTE["blue_secondary"], edgecolor="black", linewidth=1.4)
    for bar, row in zip(bars4, is4.itertuples(index=False)):
        axes[0].text(row.support_pct + 0.004, bar.get_y() + bar.get_height() / 2, f"{row.support_pct:.3f}% ({row.tx_count:,})", va="center", fontsize=9, fontweight="bold")
    axes[0].set_title("Top 10 Frequent 4-Itemsets (dari 85 di min_sup = 0.1%)")
    axes[0].set_xlabel("Support (%)")
    axes[0].set_xlim(0, is4["support_pct"].max() * 1.33)
    clean_axes(axes[0], grid_axis="x")

    bars5 = axes[1].barh(is5["itemset"], is5["support_pct"], color=PALETTE["violet"], edgecolor="black", linewidth=1.4, hatch="//")
    for bar, row in zip(bars5, is5.itertuples(index=False)):
        axes[1].text(row.support_pct + 0.002, bar.get_y() + bar.get_height() / 2, f"{row.support_pct:.3f}% ({row.tx_count:,})", va="center", fontsize=9, fontweight="bold")
    axes[1].set_title("Seluruh 8 Frequent 5-Itemsets (min_sup = 0.1%)")
    axes[1].set_xlabel("Support (%)")
    axes[1].set_xlim(0, is5["support_pct"].max() * 1.35)
    clean_axes(axes[1], grid_axis="x")

    save_figure(fig, os.path.join(OUT_DIR, "04e_top_4_and_5_itemsets"))
    plt.close(fig)


def plot_05c_top10_rules_by_support_conf() -> None:
    """Plot Top 10 Rules by Support & Top 10 Rules by Confidence from task5_association_rules_01pct.csv."""
    r01 = pd.read_csv("tables/task5_association_rules_01pct.csv")
    top_sup = r01.sort_values(["support", "confidence"], ascending=False).head(10).iloc[::-1].reset_index(drop=True)
    top_conf = r01.sort_values(["confidence", "lift"], ascending=False).head(10).iloc[::-1].reset_index(drop=True)

    fig, axes = plt.subplots(1, 2, figsize=(16.0, 5.4))

    bars1 = axes[0].barh(top_sup["rule"], top_sup["support_pct"], color=PALETTE["blue_main"], edgecolor="black", linewidth=1.4)
    for bar, row in zip(bars1, top_sup.itertuples(index=False)):
        axes[0].text(row.support_pct + 0.015, bar.get_y() + bar.get_height() / 2, f"{row.support_pct:.2f}% (L:{row.lift:.1f}x)", va="center", fontsize=9.2, fontweight="bold")
    axes[0].axvline(0.5, color=PALETTE["teal"], linestyle="--", linewidth=1.8, label="min_sup = 0.5% (6 rules)")
    axes[0].axvline(1.0, color=PALETTE["red_strong"], linestyle=":", linewidth=2.0, label="min_sup = 1.0% (1 rule)")
    axes[0].set_title("Top 10 Association Rules Berdasarkan Support")
    axes[0].set_xlabel("Support (%)")
    axes[0].set_xlim(0, top_sup["support_pct"].max() * 1.32)
    axes[0].legend(loc="lower right")
    clean_axes(axes[0], grid_axis="x")

    bars2 = axes[1].barh(top_conf["rule"], top_conf["confidence_pct"], color=PALETTE["green_3"], edgecolor="black", linewidth=1.4, hatch="//")
    axes[1].set_xlim(85, 96.5)
    for bar, row in zip(bars2, top_conf.itertuples(index=False)):
        axes[1].text(row.confidence_pct + 0.15, bar.get_y() + bar.get_height() / 2, f"{row.confidence_pct:.2f}% (L:{row.lift:.1f}x)", va="center", fontsize=9.2, fontweight="bold")
    axes[1].set_title("Top 10 Association Rules Berdasarkan Confidence (Zoomed)")
    axes[1].set_xlabel("Confidence (%)")
    clean_axes(axes[1], grid_axis="x")

    save_figure(fig, os.path.join(OUT_DIR, "05c_top10_rules_by_support_conf"))
    plt.close(fig)


def plot_05d_rules_structure_and_consequents() -> None:
    """Plot rule cardinality structure & top 10 consequents across all 730 rules."""
    r01 = pd.read_csv("tables/task5_association_rules_01pct.csv")
    r01["pattern_shape"] = r01["antecedent_len"].astype(str) + " → " + r01["consequent_len"].astype(str) + " item"
    shape_counts = r01["pattern_shape"].value_counts().sort_values(ascending=True)
    cons_counts = r01["consequents"].value_counts().head(10).iloc[::-1]

    fig, axes = plt.subplots(1, 2, figsize=(14.5, 5.0))

    bars1 = axes[0].barh(shape_counts.index, shape_counts.values, color=PALETTE["teal"], edgecolor="black", linewidth=1.4)
    for bar, val in zip(bars1, shape_counts.values):
        axes[0].text(val + 6, bar.get_y() + bar.get_height() / 2, f"{val} ({val / len(r01) * 100:.1f}%)", va="center", fontsize=10, fontweight="bold")
    axes[0].set_title("Distribusi Struktur Kardinalitas Rules (Total 730 Rules)")
    axes[0].set_xlabel("Jumlah Association Rules")
    axes[0].set_xlim(0, shape_counts.max() * 1.28)
    clean_axes(axes[0], grid_axis="x")

    bars2 = axes[1].barh(cons_counts.index, cons_counts.values, color=PALETTE["blue_secondary"], edgecolor="black", linewidth=1.4, hatch="..")
    for bar, val in zip(bars2, cons_counts.values):
        axes[1].text(val + 3, bar.get_y() + bar.get_height() / 2, f"{val} ({val / len(r01) * 100:.1f}%)", va="center", fontsize=10, fontweight="bold")
    axes[1].set_title("Top 10 Consequent Paling Sering Muncul di Rules")
    axes[1].set_xlabel("Jumlah Rules dengan Consequent Tersebut")
    axes[1].set_xlim(0, cons_counts.max() * 1.28)
    clean_axes(axes[1], grid_axis="x")

    save_figure(fig, os.path.join(OUT_DIR, "05d_rules_structure_and_consequents"))
    plt.close(fig)


def plot_06a_algo_itemsets_rules_comparison() -> None:
    """Plot task6_algorithm_comparison.csv primary metrics: frequent itemsets & rules count."""
    comp = pd.read_csv("tables/task6_algorithm_comparison.csv")
    labels = comp["min_support_pct"].tolist()
    x = np.arange(len(labels))
    w = 0.35

    fig, axes = plt.subplots(1, 2, figsize=(14.0, 4.9))

    b1 = axes[0].bar(x - w / 2, comp["apriori_itemsets"], w, label="Apriori", color=PALETTE["red_strong"], edgecolor="black", linewidth=1.4, hatch="//")
    b2 = axes[0].bar(x + w / 2, comp["fpgrowth_itemsets"], w, label="FP-Growth", color=PALETTE["blue_main"], edgecolor="black", linewidth=1.4)
    for bar in list(b1) + list(b2):
        h = int(bar.get_height())
        axes[0].text(bar.get_x() + bar.get_width() / 2, h + 18, f"{h:,}", ha="center", va="bottom", fontsize=10, fontweight="bold")
    axes[0].set_title("Jumlah Frequent Itemsets: Apriori vs FP-Growth (100% Identik)")
    axes[0].set_xlabel("Minimum Support")
    axes[0].set_ylabel("Number of Frequent Itemsets")
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(labels)
    axes[0].set_ylim(0, comp["apriori_itemsets"].max() * 1.15)
    axes[0].legend(loc="upper right")
    clean_axes(axes[0], grid_axis="y")

    b3 = axes[1].bar(x - w / 2, comp["apriori_rules"], w, label="Apriori", color=PALETTE["red_strong"], edgecolor="black", linewidth=1.4, hatch="//")
    b4 = axes[1].bar(x + w / 2, comp["fpgrowth_rules"], w, label="FP-Growth", color=PALETTE["blue_main"], edgecolor="black", linewidth=1.4)
    for bar in list(b3) + list(b4):
        h = int(bar.get_height())
        axes[1].text(bar.get_x() + bar.get_width() / 2, h + 12, f"{h:,}", ha="center", va="bottom", fontsize=10, fontweight="bold")
    axes[1].set_title("Jumlah Association Rules (conf ≥ 50%): Apriori vs FP-Growth")
    axes[1].set_xlabel("Minimum Support")
    axes[1].set_ylabel("Number of Association Rules")
    axes[1].set_xticks(x)
    axes[1].set_xticklabels(labels)
    axes[1].set_ylim(0, comp["apriori_rules"].max() * 1.15)
    axes[1].legend(loc="upper right")
    clean_axes(axes[1], grid_axis="y")

    save_figure(fig, os.path.join(OUT_DIR, "06a_algo_itemsets_rules_comparison"))
    plt.close(fig)


def plot_07a_temporal_tx_and_itemset_sizes() -> None:
    """Plot temporal_period_summary.csv: transaction count, multi-item %, & itemset sizes."""
    df = pd.read_csv("tables/temporal_period_summary.csv")
    d01 = df[df["min_support"] == 0.001].reset_index(drop=True)
    periods = d01["period"].tolist()
    x = np.arange(len(periods))

    fig, axes = plt.subplots(1, 2, figsize=(14.5, 5.0))

    # Left: Num transactions (K) + multi_item_tx_pct on twin axis
    tx_k = d01["num_transactions"] / 1000.0
    bars = axes[0].bar(x, tx_k, width=0.52, color=PALETTE["blue_secondary"], edgecolor="black", linewidth=1.4, label="Jumlah Transaksi (Ribu)")
    for bar, k in zip(bars, tx_k):
        axes[0].text(bar.get_x() + bar.get_width() / 2, 120, f"{k:,.0f}K", ha="center", va="bottom", color="white", fontsize=10.5, fontweight="bold")
    axes[0].set_title("Jumlah Transaksi & Proporsi Multi-Item per Periode")
    axes[0].set_xlabel("Periode")
    axes[0].set_ylabel("Jumlah Transaksi Author-Year (Ribu)")
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(periods)
    axes[0].set_ylim(0, tx_k.max() * 1.48)
    clean_axes(axes[0], grid_axis="y")

    ax2 = axes[0].twinx()
    ax2.spines["top"].set_visible(False)
    ax2.plot(x, d01["multi_item_tx_pct"], color=PALETTE["red_strong"], marker="o", markersize=8, linewidth=2.6, label="Multi-Item Tx (%)")
    for xi, pct in zip(x, d01["multi_item_tx_pct"]):
        ax2.text(
            xi,
            pct + 0.35,
            f"{pct:.2f}%",
            ha="center",
            va="bottom",
            color=PALETTE["red_strong"],
            fontsize=9.8,
            fontweight="bold",
            bbox=dict(facecolor="white", alpha=0.92, edgecolor=PALETTE["red_strong"], boxstyle="round,pad=0.18", lw=0.8),
        )
    ax2.set_ylabel("Proporsi Multi-Item (%)", color=PALETTE["red_strong"])
    ax2.set_ylim(24.0, 33.8)

    # Combined frameless legend
    h1, l1 = axes[0].get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    axes[0].legend(h1 + h2, l1 + l2, loc="upper left", ncol=2)

    # Right: Itemset sizes (1-IS, 2-IS, 3+-IS) at 0.10%
    w = 0.25
    axes[1].bar(x - w, d01["n_1_itemsets"], w, label="1-itemsets", color=PALETTE["blue_main"], edgecolor="black", linewidth=1.3)
    axes[1].bar(x, d01["n_2_itemsets"], w, label="2-itemsets", color=PALETTE["teal"], edgecolor="black", linewidth=1.3, hatch="//")
    axes[1].bar(x + w, d01["n_3plus_itemsets"], w, label="3+-itemsets", color=PALETTE["green_3"], edgecolor="black", linewidth=1.3, hatch="..")
    for i, row in d01.iterrows():
        axes[1].text(i - w, row["n_1_itemsets"] + 5, str(int(row["n_1_itemsets"])), ha="center", va="bottom", fontsize=9.5, fontweight="bold")
        axes[1].text(i, row["n_2_itemsets"] + 5, str(int(row["n_2_itemsets"])), ha="center", va="bottom", fontsize=9.5, fontweight="bold")
        axes[1].text(i + w, row["n_3plus_itemsets"] + 5, str(int(row["n_3plus_itemsets"])), ha="center", va="bottom", fontsize=9.5, fontweight="bold")
    axes[1].set_title("Komposisi Ukuran Frequent Itemsets per Periode (0.10%)")
    axes[1].set_xlabel("Periode")
    axes[1].set_ylabel("Jumlah Frequent Itemsets")
    axes[1].set_xticks(x)
    axes[1].set_xticklabels(periods)
    axes[1].set_ylim(0, d01["n_1_itemsets"].max() * 1.16)
    axes[1].legend(loc="upper right")
    clean_axes(axes[1], grid_axis="y")

    save_figure(fig, os.path.join(OUT_DIR, "07a_temporal_tx_and_itemset_sizes"))
    plt.close(fig)


def plot_08a_temporal_top_2itemsets_evolution() -> None:
    """Plot evolution of key 2-itemset supports (%) across the 4 temporal periods (0.05%)."""
    ti005 = pd.read_csv("tables/temporal_itemsets_005pct.csv")
    periods = ["2015-2017", "2018-2020", "2021-2023", "2024-2025"]
    tracked = [
        ("ICLR, NeurIPS", PALETTE["blue_main"], "o", "-"),
        ("ICML, NeurIPS", PALETTE["blue_secondary"], "s", "-"),
        ("CVPR, NeurIPS", PALETTE["teal"], "^", "-"),
        ("AAAI, NeurIPS", PALETTE["violet"], "D", "-"),
        ("CVPR, ICCV", PALETTE["green_3"], "v", "-"),
        ("ICRA, IROS", PALETTE["highlight"], "P", "--"),
        ("GLOBECOM, ICC", PALETTE["red_2"], "X", "--"),
        ("ACC, CDC", PALETTE["red_strong"], "d", ":"),
        ("ECOC, OFC", "#555555", "*", ":"),
    ]
    piv = ti005[ti005["itemset"].isin([p[0] for p in tracked])].pivot(index="itemset", columns="period", values="support_pct").reindex(columns=periods)

    fig, (ax, ax_leg) = plt.subplots(1, 2, figsize=(13.5, 5.4), gridspec_kw={"width_ratios": [3.2, 1.1]})
    x = np.arange(len(periods))
    for item, col, mk, ls in tracked:
        vals = piv.loc[item].values.astype(float)
        mask = ~np.isnan(vals)
        ax.plot(x[mask], vals[mask], color=col, marker=mk, linestyle=ls, linewidth=2.5, markersize=8, label=item)

    ax.set_title("Evolusi Support Kombinasi 2-Konferensi Lintas Periode (min_sup = 0.05%)")
    ax.set_xlabel("Periode")
    ax.set_ylabel("Support (% dari Author-Year Tx)")
    ax.set_xticks(x)
    ax.set_xticklabels(periods)
    ax.set_ylim(0, piv.max().max() * 1.12)
    clean_axes(ax, grid_axis="y")

    # Dedicated clean legend subplot
    ax_leg.set_axis_off()
    handles, labels = ax.get_legend_handles_labels()
    ax_leg.legend(handles, labels, loc="center left", title="Pasangan Konferensi", title_fontsize=11.5, frameon=False)

    save_figure(fig, os.path.join(OUT_DIR, "08a_temporal_top_2itemsets_evolution"))
    plt.close(fig)


def plot_08b_temporal_rules_01pct_and_lifecycle() -> None:
    """Plot rule lifecycle breakdown (0.05%) & baseline rules at 0.10% across periods."""
    evo005 = pd.read_csv("tables/temporal_rule_evolution_005pct.csv")
    lifecycle_map = {
        "2015-2017": "2015–2017\n(Declining)",
        "2021-2023": "2021–2023\n(Transisi)",
        "2021-2023, 2024-2025": "2021–2025\n(Stabil)",
        "2024-2025": "2024–2025\n(Emerging)",
    }
    lc_counts = evo005["periods_list"].map(lifecycle_map).value_counts()
    order = [
        "2015–2017\n(Declining)",
        "2021–2023\n(Transisi)",
        "2021–2025\n(Stabil)",
        "2024–2025\n(Emerging)",
    ]
    lc_vals = [int(lc_counts.get(k, 0)) for k in order]

    r01 = pd.read_csv("tables/temporal_rules_01pct.csv")
    # Pick all rules from 2015-2017 (1) and 2021-2023 (2) plus top 9 from 2024-2025
    r_early = r01[r01["period"].isin(["2015-2017", "2021-2023"])].copy()
    r_late = r01[r01["period"] == "2024-2025"].head(9).copy()
    r_show = pd.concat([r_early, r_late], ignore_index=True).sort_values("lift", ascending=True).reset_index(drop=True)

    fig, axes = plt.subplots(1, 2, figsize=(15.8, 5.6), gridspec_kw={"width_ratios": [1.0, 1.45]})

    colors_lc = [PALETTE["red_strong"], PALETTE["neutral"], PALETTE["teal"], PALETTE["blue_main"]]
    bars_lc = axes[0].bar(range(len(order)), lc_vals, width=0.58, color=colors_lc, edgecolor="black", linewidth=1.4)
    for bar, v in zip(bars_lc, lc_vals):
        axes[0].text(bar.get_x() + bar.get_width() / 2, v + 3, f"{v} ({v / len(evo005) * 100:.1f}%)", ha="center", va="bottom", fontsize=10, fontweight="bold")
    axes[0].set_title("Siklus Hidup 216 Rules Unik (min_sup = 0.05%)")
    axes[0].set_ylabel("Jumlah Association Rules")
    axes[0].set_xticks(range(len(order)))
    axes[0].set_xticklabels(order, fontsize=9.5)
    axes[0].set_ylim(0, max(lc_vals) * 1.18)
    clean_axes(axes[0], grid_axis="y")

    period_col = {
        "2015-2017": PALETTE["red_strong"],
        "2021-2023": PALETTE["teal"],
        "2024-2025": PALETTE["blue_main"],
    }
    bars_r = axes[1].barh(
        [f"{row.rule}  [{row.period}]" for row in r_show.itertuples(index=False)],
        r_show["lift"],
        color=[period_col[p] for p in r_show["period"]],
        edgecolor="black",
        linewidth=1.3,
    )
    for bar, row in zip(bars_r, r_show.itertuples(index=False)):
        axes[1].text(row.lift + 0.8, bar.get_y() + bar.get_height() / 2, f"{row.lift:.1f}x ({row.confidence_pct:.0f}%)", va="center", fontsize=9.2, fontweight="bold")
    from matplotlib.patches import Patch
    axes[1].legend(
        handles=[
            Patch(facecolor=PALETTE["red_strong"], edgecolor="black", label="2015–2017"),
            Patch(facecolor=PALETTE["teal"], edgecolor="black", label="2021–2023"),
            Patch(facecolor=PALETTE["blue_main"], edgecolor="black", label="2024–2025 (Top 9)"),
        ],
        loc="lower right",
    )
    axes[1].set_title("Association Rules Baseline (min_sup = 0.10%) per Periode")
    axes[1].set_xlabel("Lift")
    axes[1].set_xlim(0, r_show["lift"].max() * 1.24)
    clean_axes(axes[1], grid_axis="x")

    save_figure(fig, os.path.join(OUT_DIR, "08b_temporal_rules_01pct_and_lifecycle"))
    plt.close(fig)


def main() -> None:
    apply_publication_style(base_font_size=11.5, axes_linewidth=2.2)
    os.makedirs(OUT_DIR, exist_ok=True)
    plot_01b_preprocessing_summary()
    plot_02c_ranking_comparison_shift()
    plot_03a_transaction_summary_comparison()
    plot_04d_top10_itemsets_thresholds()
    plot_04e_top_4_and_5_itemsets()
    plot_05c_top10_rules_by_support_conf()
    plot_05d_rules_structure_and_consequents()
    plot_06a_algo_itemsets_rules_comparison()
    plot_07a_temporal_tx_and_itemset_sizes()
    plot_08a_temporal_top_2itemsets_evolution()
    plot_08b_temporal_rules_01pct_and_lifecycle()
    print("Generated all 11 supplementary table figures cleanly!")


if __name__ == "__main__":
    main()
