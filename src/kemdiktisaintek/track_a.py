"""Track A — Association Rule Mining with Wilson Lower-Bound Lift -> Decision A.

Implements DM.md Section 7:
- Scope: Joined Indonesian DBLP-matched papers from 2018-2023 only (citation cutoff T = 2025).
- Basket: Top 6 primary CS methods, 5 official applied sectors, 3 campus tiers, collaboration flags,
  and outcomes (Out_Industry, Out_TopQuartile).
- Safeguards: >= 30 papers, >= 5 distinct institutions, Wilson 95% lower-bound lift >= 1.5, share <= 10%.
"""

import argparse
import os

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from mlxtend.frequent_patterns import association_rules, fpgrowth

from src.kemdiktisaintek import cite_pct
from src.plotting import PALETTE, apply_publication_style, clean_axes, save_figure

APPLIED = ["Kesehatan", "Pangan", "Energi", "Maritim", "Material_Manufaktur"]
OUTCOMES = ("Out_Industry", "Out_TopQuartile")


def build_basket(papers: pd.DataFrame, top_methods: int = 6) -> pd.DataFrame:
    # Exclude Non_CS_primary when picking top CS methods so Meth_* are genuine CS methods
    cs_methods = papers.loc[papers["method"] != "Non_CS_primary", "method"]
    top = cs_methods.value_counts().head(top_methods).index
    b = pd.DataFrame(index=papers.index)
    for m in top:
        b[f"Meth_{m}"] = papers["method"] == m
    for s in APPLIED:
        b[f"Sec_{s}"] = papers["sectors"].map(lambda x, s=s: s in list(x))
    for t in ["PTN-BH", "PTN-nonBH", "PTS"]:
        b[f"Tier_{t}"] = papers["tiers"].map(lambda x, t=t: t in list(x))
    b["Collab_CrossCampus"] = papers["n_edu"] >= 2
    b["Collab_Intl"] = papers["has_intl"]
    b["Out_Industry"] = papers["has_company"]
    b["Out_TopQuartile"] = papers["cite_pct"] >= 0.75
    return b.astype(bool)


def wilson_lb(k: int, n: int, z: float = 1.96) -> float:
    if n == 0:
        return 0.0
    p = k / n
    centre = p + z**2 / (2 * n)
    margin = z * np.sqrt(p * (1 - p) / n + z**2 / (4 * n**2))
    return float((centre - margin) / (1 + z**2 / n))


def mine_rules(basket: pd.DataFrame, papers: pd.DataFrame, min_count: int = 30) -> pd.DataFrame:
    n = len(basket)
    fi = fpgrowth(basket, min_support=min_count / n, use_colnames=True, max_len=3)
    if fi.empty:
        return pd.DataFrame()
    try:
        rules = association_rules(fi, num_itemsets=n, metric="lift", min_threshold=1.0)
    except TypeError:
        rules = association_rules(fi, metric="lift", min_threshold=1.0)

    rules = rules[rules["consequents"].map(lambda c: len(c) == 1 and next(iter(c)) in OUTCOMES)]
    rules = rules[rules["antecedents"].map(lambda a: not any(x.startswith("Out_") for x in a))]

    rows = []
    for _, r in rules.iterrows():
        ant = list(r["antecedents"])
        out = next(iter(r["consequents"]))
        mask = basket[ant].all(axis=1)
        n_a = int(mask.sum())
        k = int((mask & basket[out]).sum())
        p_b = float(basket[out].mean())
        insts = {i for ids in papers.loc[mask & basket[out], "edu"] for i in list(ids)}
        rows.append({
            "antecedent": " + ".join(sorted(ant)),
            "outcome": out,
            "n_papers": n_a,
            "share_of_papers": round(n_a / n, 4),
            "n_hits": k,
            "n_institutions": len(insts),
            "confidence": round(k / n_a, 4) if n_a else 0.0,
            "baseline_p_out": round(p_b, 4),
            "lift": round((k / n_a) / p_b, 3) if (n_a and p_b > 0) else 0.0,
            "lift_lb": round(wilson_lb(k, n_a) / p_b, 3) if (n_a and p_b > 0) else 0.0,
        })
    return pd.DataFrame(rows).sort_values("lift_lb", ascending=False).reset_index(drop=True)


def decision_a_table(rules: pd.DataFrame) -> pd.DataFrame:
    """Evidence gate for Decision A."""
    if rules.empty:
        return rules
    keep = (
        rules["antecedent"].str.contains("Sec_")
        & (rules["n_papers"] >= 30)
        & (rules["n_institutions"] >= 5)
        & (rules["lift_lb"] >= 1.5)
        & (rules["share_of_papers"] <= 0.10)
    )
    return rules[keep].sort_values("lift_lb", ascending=False).head(15).reset_index(drop=True)


def plot_track_a(
    rules_df: pd.DataFrame,
    niches_df: pd.DataFrame,
    basket: pd.DataFrame,
    out_dir: str,
) -> tuple[str, str]:
    """2-panel publication figure: Applied Sector Overview + Top Niche Rules (Lift vs Wilson LB)."""
    apply_publication_style(base_font_size=11, axes_linewidth=2.0)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15.5, 5.6), gridspec_kw={"width_ratios": [0.95, 1.35]})

    # Panel A: Applied sectors volume & Top-Quartile / Industry rates
    sec_rows = []
    p_tq = basket["Out_TopQuartile"].mean() * 100.0
    p_ind = basket["Out_Industry"].mean() * 100.0
    for s in APPLIED:
        col = f"Sec_{s}"
        m = basket[col]
        cnt = int(m.sum())
        sec_rows.append({
            "sector": s.replace("_", "\n"),
            "papers": cnt,
            "tq_pct": float(basket.loc[m, "Out_TopQuartile"].mean() * 100.0) if cnt else 0.0,
            "ind_pct": float(basket.loc[m, "Out_Industry"].mean() * 100.0) if cnt else 0.0,
        })
    sec_df = pd.DataFrame(sec_rows).sort_values("papers", ascending=True)
    y_pos = np.arange(len(sec_df))
    bars = ax1.barh(
        y_pos, sec_df["papers"],
        color=PALETTE["blue_secondary"], edgecolor="black", linewidth=1.3, height=0.65
    )
    for bar, (_, row) in zip(bars, sec_df.iterrows()):
        w = bar.get_width()
        ax1.text(
            w + max(15, sec_df["papers"].max() * 0.02),
            bar.get_y() + bar.get_height() / 2,
            f"{row['papers']:,} (TQ {row['tq_pct']:.1f}% | Ind {row['ind_pct']:.1f}%)",
            va="center", ha="left", fontsize=8.5, fontweight="bold"
        )
    ax1.set_yticks(y_pos)
    ax1.set_yticklabels(sec_df["sector"], fontsize=9.5, fontweight="bold")
    ax1.set_xlabel("Indonesian DBLP Papers (2018–2023)")
    ax1.set_xlim(0, sec_df["papers"].max() * 1.72)
    ax1.set_title(f"(a) Applied Priority Sectors (Base: TQ={p_tq:.1f}%, Ind={p_ind:.1f}%)", pad=10)
    clean_axes(ax1, grid_axis="x")

    # Panel B: Top 8 Outcome Rules — Point Lift vs Wilson 95% Lower-Bound Lift (highlighting applied sectors)
    plot_df = niches_df.head(8) if len(niches_df) > 0 else rules_df.head(8)
    plot_df = plot_df.iloc[::-1].copy()

    def _short_label(ant: str, out: str) -> str:
        s = (
            ant.replace("Sec_", "[Sec] ")
            .replace("Meth_", "")
            .replace("Tier_", "")
            .replace("Collab_", "")
            .replace("Computer Vision and Pattern Recognition", "CV & PR")
            .replace("Artificial Intelligence", "AI")
            .replace("Computer Networks and Communications", "Networks")
            .replace("Information Systems", "InfoSys")
            .replace("Material_Manufaktur", "Mat/Mfg")
        )
        o = "TopQ" if out == "Out_TopQuartile" else "Ind"
        return f"{s} → {o}"

    labels = [_short_label(r["antecedent"], r["outcome"]) for _, r in plot_df.iterrows()]
    y2 = np.arange(len(plot_df))
    h = 0.36
    ax2.barh(y2 + h / 2, plot_df["lift"], height=h, color=PALETTE["neutral"], edgecolor="black", linewidth=1.1, label="Point Estimate Lift")
    bar_colors = [
        PALETTE["blue_main"] if "Sec_" in str(r["antecedent"]) else PALETTE["teal"]
        for _, r in plot_df.iterrows()
    ]
    bars_lb = ax2.barh(
        y2 - h / 2, plot_df["lift_lb"], height=h,
        color=bar_colors, edgecolor="black", linewidth=1.3,
        label="Wilson 95% LB (Blue = Applied Sector)"
    )
    ax2.axvline(1.5, color=PALETTE["red_strong"], linestyle="--", linewidth=1.8, label="Decision A Gate (LB ≥ 1.5)")

    for bar, (_, row) in zip(bars_lb, plot_df.iterrows()):
        w = max(row["lift"], row["lift_lb"])
        ax2.text(
            w + 0.04, bar.get_y() + h,
            f"LB={row['lift_lb']:.2f}× (n={row['n_papers']}, {row['n_institutions']} inst)",
            va="center", ha="left", fontsize=8.1, fontweight="bold"
        )

    ax2.set_yticks(y2)
    ax2.set_yticklabels(labels, fontsize=8.4)
    ax2.set_xlabel("Lift (Outcome Rate / Baseline Rate)")
    xmax = max(2.45, float(plot_df["lift"].max()) * 1.56) if len(plot_df) else 2.5
    ax2.set_xlim(0, xmax)
    ax2.set_ylim(-0.6, len(plot_df) + 1.15)
    gate_status = f"PASS ({len(niches_df)} niches)" if len(niches_df) > 0 else "FAIL (0 applied niches ≥ 1.5 LB)"
    ax2.set_title(f"(b) Track A Gate [{gate_status}]: Top 8 Outcome Rules", pad=10)
    ax2.legend(loc="upper right", frameon=False, fontsize=8.0, ncol=1)
    clean_axes(ax2, grid_axis="x")

    fig.suptitle(
        "Kemdiktisaintek × DBLP/OpenAlex — Track A: Applied CS Niche Discovery (2018–2023)",
        fontsize=13.8, fontweight="bold", y=1.02
    )
    out_base = os.path.join(out_dir, "14a_kemdikti_track_a_niches")
    paths = save_figure(fig, out_base, dpi=300, pad=1.2)
    plt.close(fig)
    return paths


def main():
    parser = argparse.ArgumentParser(description="Track A: Association Rules for Decision A.")
    parser.add_argument("--papers", default="data/kemdiktisaintek/papers.parquet")
    parser.add_argument("--tables-dir", default="tables")
    parser.add_argument("--figures-dir", default="outputs/figures")
    parser.add_argument("--min-count", type=int, default=30)
    args = parser.parse_args()

    os.makedirs(args.tables_dir, exist_ok=True)
    os.makedirs(args.figures_dir, exist_ok=True)

    papers = pd.read_parquet(args.papers)
    papers_arm = papers[papers["year"].between(2018, 2023)].copy().reset_index(drop=True)
    papers_arm["cite_pct"] = cite_pct(papers_arm, T=2025)

    print(f"Track A cohort (2018-2023): {len(papers_arm):,} papers")
    print(f"  Out_Industry    : {int(papers_arm['has_company'].sum()):,} ({papers_arm['has_company'].mean()*100:.2f}%)")
    print(f"  Out_TopQuartile : {int((papers_arm['cite_pct'] >= 0.75).sum()):,} ({(papers_arm['cite_pct'] >= 0.75).mean()*100:.2f}%)")

    basket = build_basket(papers_arm, top_methods=6)
    rules = mine_rules(basket, papers_arm, min_count=args.min_count)
    niches = decision_a_table(rules)

    rules.to_csv(os.path.join(args.tables_dir, "kemdikti_track_a_all_rules.csv"), index=False)
    niches.to_csv(os.path.join(args.tables_dir, "kemdikti_track_a_niches.csv"), index=False)

    print(f"\nTotal mined outcome rules (lift >= 1.0): {len(rules):,}")
    print(f"Decision A Evidence Gate PASS rules    : {len(niches):,}")
    if len(niches) > 0:
        print("\nTop Passing Applied Niches (Decision A):")
        print(niches[["antecedent", "outcome", "n_papers", "n_institutions", "confidence", "lift", "lift_lb"]].head(10).to_string(index=False))
    else:
        print("GATE FAILED: No applied niche passes >=30 papers, >=5 inst, <=10% share, Wilson LB lift >= 1.5.")
        print("Closest applied-sector rules:")
        sec_rules = rules[rules["antecedent"].str.contains("Sec_")].head(10)
        if not sec_rules.empty:
            print(sec_rules[["antecedent", "outcome", "n_papers", "n_institutions", "confidence", "lift", "lift_lb"]].to_string(index=False))

    paths = plot_track_a(rules, niches, basket, args.figures_dir)
    print("\nSaved figure:", paths)


if __name__ == "__main__":
    main()
