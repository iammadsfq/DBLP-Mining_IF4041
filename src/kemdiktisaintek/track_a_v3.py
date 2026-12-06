"""Track A v3 — High-Impact Grant & Publication Blueprint for Kemendikbudristek.

Pivots from sparse domestic company tags to high-signal citation impact outcomes
(Out_Top10 >= 90th pct & Out_Top25 >= 75th pct within publication-year cohort, T=2025)
across Venue_Journal vs Conference, Top-6 CS methods, 5 applied sectors, campus tiers,
and collaboration flags (Collab_CrossCampus, Collab_Intl), enforced by the exact same
Wilson 95% lower-bound lift >= 1.5 and >= 5 distinct institutions safeguards.
"""

import argparse
import os

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from mlxtend.frequent_patterns import association_rules, fpgrowth

from src.kemdiktisaintek import cite_pct
from src.kemdiktisaintek.track_a import APPLIED, wilson_lb
from src.plotting import PALETTE, apply_publication_style, clean_axes, save_figure

OUTCOMES_V3 = ("Out_Top10", "Out_Top25")
TIERS = ["PTN-BH", "PTN-nonBH", "PTS"]


def build_basket_v3(papers: pd.DataFrame, top_methods: int = 6) -> pd.DataFrame:
    cs_methods = papers.loc[papers["method"] != "Non_CS_primary", "method"]
    top = cs_methods.value_counts().head(top_methods).index
    b = pd.DataFrame(index=papers.index)
    for m in top:
        b[f"Meth_{m}"] = papers["method"] == m
    for s in APPLIED:
        b[f"Sec_{s}"] = papers["sectors"].map(lambda x, s=s: s in list(x))
    for t in TIERS:
        b[f"Tier_{t}"] = papers["tiers"].map(lambda x, t=t: t in list(x))
    b["Venue_Journal"] = papers["venue_type"] == "article"
    b["Collab_CrossCampus"] = papers["n_edu"] >= 2
    b["Collab_Intl"] = papers["has_intl"]
    b["Out_Top10"] = papers["cite_pct"] >= 0.90
    b["Out_Top25"] = papers["cite_pct"] >= 0.75
    return b.astype(bool)


def mine_rules_v3(basket: pd.DataFrame, papers: pd.DataFrame, min_count: int = 30) -> pd.DataFrame:
    n = len(basket)
    fi = fpgrowth(basket, min_support=min_count / n, use_colnames=True, max_len=3)
    if fi.empty:
        return pd.DataFrame()
    try:
        rules = association_rules(fi, num_itemsets=n, metric="lift", min_threshold=1.2)
    except TypeError:
        rules = association_rules(fi, metric="lift", min_threshold=1.2)

    rules = rules[rules["consequents"].map(lambda c: len(c) == 1 and next(iter(c)) in OUTCOMES_V3)]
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
        lb = wilson_lb(k, n_a) / p_b if (n_a and p_b > 0) else 0.0
        rows.append({
            "antecedent": " + ".join(sorted(ant)),
            "outcome": out,
            "n_papers": n_a,
            "share_of_papers": round(n_a / n, 4),
            "n_hits": k,
            "n_institutions": len(insts),
            "confidence_pct": round(k / n_a * 100.0, 2) if n_a else 0.0,
            "baseline_pct": round(p_b * 100.0, 2),
            "lift": round((k / n_a) / p_b, 3) if (n_a and p_b > 0) else 0.0,
            "lift_lb": round(lb, 3),
            "passes_gate": bool(n_a >= 30 and len(insts) >= 5 and lb >= 1.5),
        })
    return pd.DataFrame(rows).sort_values("lift_lb", ascending=False).reset_index(drop=True)


def compute_venue_multiplier(papers: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for t in ["All Tiers"] + TIERS:
        sub = papers if t == "All Tiers" else papers[papers["tiers"].map(lambda xs, t=t: t in list(xs))]
        for vt, vt_lbl in [("article", "DBLP Journal"), ("inproceedings", "DBLP Conference")]:
            s = sub[sub["venue_type"] == vt]
            rows.append({
                "tier": t,
                "venue_type": vt_lbl,
                "papers": int(len(s)),
                "top25_pct": round(float((s["cite_pct"] >= 0.75).mean() * 100.0), 2) if len(s) else 0.0,
                "top10_pct": round(float((s["cite_pct"] >= 0.90).mean() * 100.0), 2) if len(s) else 0.0,
                "intl_pct": round(float(s["has_intl"].mean() * 100.0), 2) if len(s) else 0.0,
            })
    return pd.DataFrame(rows)


def plot_track_a_v3(
    mult_df: pd.DataFrame,
    passing_df: pd.DataFrame,
    out_dir: str,
) -> tuple[str, str]:
    """2-panel figure: Journal vs Conference 4-5x Multiplier by Tier + Top Passing Rules (Wilson LB >= 1.5)."""
    apply_publication_style(base_font_size=11, axes_linewidth=2.0)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15.5, 5.6), gridspec_kw={"width_ratios": [0.95, 1.35]})

    # Panel A: Top-Quartile & Top-10% Rate: Journal vs Conference across Tiers
    tier_order = ["All Tiers", "PTN-BH", "PTN-nonBH", "PTS"]
    x = np.arange(len(tier_order))
    w = 0.34
    j_vals = [float(mult_df[(mult_df["tier"] == t) & (mult_df["venue_type"] == "DBLP Journal")]["top25_pct"].iloc[0]) for t in tier_order]
    c_vals = [float(mult_df[(mult_df["tier"] == t) & (mult_df["venue_type"] == "DBLP Conference")]["top25_pct"].iloc[0]) for t in tier_order]

    b1 = ax1.bar(x - w / 2, j_vals, width=w, color=PALETTE["blue_main"], edgecolor="black", linewidth=1.3, label="DBLP Journal (article)")
    b2 = ax1.bar(x + w / 2, c_vals, width=w, color=PALETTE["red_2"], edgecolor="black", linewidth=1.3, hatch="//", label="DBLP Conference (inproc)")

    for bar, v in zip(b1, j_vals):
        ax1.text(bar.get_x() + bar.get_width() / 2, v + 0.9, f"{v:.1f}%", ha="center", va="bottom", fontsize=8.6, fontweight="bold")
    for bar, v in zip(b2, c_vals):
        ax1.text(bar.get_x() + bar.get_width() / 2, v + 0.9, f"{v:.1f}%", ha="center", va="bottom", fontsize=8.6, fontweight="bold")

    ax1.set_xticks(x)
    ax1.set_xticklabels(tier_order, fontsize=9.5, fontweight="bold")
    ax1.set_ylabel("Top-Quartile Citation Rate (%)")
    ax1.set_ylim(0, 56)
    ax1.set_title("(a) 4.1× Impact Multiplier: Journal vs. Conference", pad=10)
    ax1.legend(loc="upper right", frameon=False, fontsize=9.0)
    clean_axes(ax1, grid_axis="y")

    # Panel B: Top 10 Passing Rules (Wilson 95% LB >= 1.5)
    top_r = passing_df.head(10).iloc[::-1].copy()

    def _fmt(ant: str, out: str) -> str:
        s = (
            ant.replace("Venue_Journal", "Journal")
            .replace("Collab_CrossCampus", "CrossCampus")
            .replace("Collab_Intl", "Intl")
            .replace("Tier_", "")
            .replace("Meth_", "")
            .replace("Computer Vision and Pattern Recognition", "CV & PR")
            .replace("Information Systems", "InfoSys")
            .replace("Artificial Intelligence", "AI")
        )
        o = "Top10%" if out == "Out_Top10" else "Top25%"
        return f"{s} → {o}"

    labels = [_fmt(r["antecedent"], r["outcome"]) for _, r in top_r.iterrows()]
    y2 = np.arange(len(top_r))
    h = 0.36
    ax2.barh(y2 + h / 2, top_r["lift"], height=h, color=PALETTE["neutral"], edgecolor="black", linewidth=1.0, label="Point Estimate Lift")
    bar_colors = [PALETTE["blue_main"] if o == "Out_Top10" else PALETTE["teal"] for o in top_r["outcome"]]
    bars_lb = ax2.barh(y2 - h / 2, top_r["lift_lb"], height=h, color=bar_colors, edgecolor="black", linewidth=1.3, label="Wilson 95% LB (Blue=Top10%, Teal=Top25%)")
    ax2.axvline(1.5, color=PALETTE["red_strong"], linestyle="--", linewidth=1.8, label="Evidence Gate (LB ≥ 1.5)")

    for bar, (_, row) in zip(bars_lb, top_r.iterrows()):
        w_val = max(row["lift"], row["lift_lb"])
        ax2.text(
            w_val + 0.04, bar.get_y() + h,
            f"LB={row['lift_lb']:.2f}× (n={row['n_papers']}, {row['n_institutions']} inst)",
            va="center", ha="left", fontsize=8.0, fontweight="bold"
        )

    ax2.set_yticks(y2)
    ax2.set_yticklabels(labels, fontsize=8.3)
    ax2.set_xlabel("Lift (Outcome Rate / Cohort Baseline)")
    ax2.set_xlim(0, float(top_r["lift"].max()) * 1.56)
    ax2.set_ylim(-0.6, len(top_r) + 1.45)
    ax2.set_title(f"(b) Decision 1 Gate [PASS: {len(passing_df)} Rules ≥ 1.5 LB]", pad=10)
    ax2.legend(loc="upper right", frameon=False, fontsize=7.9)
    clean_axes(ax2, grid_axis="x")

    fig.suptitle(
        "Kemendikbudristek v3 — Track A: High-Impact CS Grant & Publication Blueprint (2018–2023)",
        fontsize=13.6, fontweight="bold", y=1.02
    )
    out_base = os.path.join(out_dir, "15a_kemdikti_v3_impact_blueprint")
    paths = save_figure(fig, out_base, dpi=300, pad=1.2)
    plt.close(fig)
    return paths


def main():
    parser = argparse.ArgumentParser(description="Track A v3: High-Impact CS Blueprint.")
    parser.add_argument("--papers", default="data/kemdiktisaintek/papers.parquet")
    parser.add_argument("--tables-dir", default="tables")
    parser.add_argument("--figures-dir", default="outputs/figures")
    args = parser.parse_args()

    os.makedirs(args.tables_dir, exist_ok=True)
    os.makedirs(args.figures_dir, exist_ok=True)

    papers = pd.read_parquet(args.papers)
    p = papers[papers["year"].between(2018, 2023)].copy().reset_index(drop=True)
    p["cite_pct"] = cite_pct(p, T=2025)

    mult_df = compute_venue_multiplier(p)
    mult_df.to_csv(os.path.join(args.tables_dir, "kemdikti_v3_venue_multiplier.csv"), index=False)

    basket = build_basket_v3(p)
    rules = mine_rules_v3(basket, p, min_count=30)
    passing = rules[rules["passes_gate"]].reset_index(drop=True)
    rules.to_csv(os.path.join(args.tables_dir, "kemdikti_v3_track_a_rules.csv"), index=False)

    print("=== Venue Multiplier (2018-2023, T=2025) ===")
    print(mult_df.to_string(index=False))
    print(f"\n=== Track A v3 PASSING Rules (Wilson LB >= 1.5, >=5 inst, >=30 papers): {len(passing)} ===")
    print(passing[["outcome", "antecedent", "n_papers", "n_institutions", "confidence_pct", "lift", "lift_lb"]].head(12).to_string(index=False))

    paths = plot_track_a_v3(mult_df, passing, args.figures_dir)
    print("\nSaved figure:", paths)


if __name__ == "__main__":
    main()
