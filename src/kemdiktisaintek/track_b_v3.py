"""Track B v3 — Hidden Champions Breakthrough ML (Internationalization & Top-Quartile Impact).

Pivots from 1-positive domestic company co-affiliation to two rich, core Kemendikbudristek KPIs:
- Model B1: Predicting FIRST International Co-Authorship (2023-2025) among non-PTN-BH researchers
  with 0 prior international papers in 2018-2022 (n=176, 49 positives = 27.8%).
- Model B2: Predicting FIRST Top-Quartile Citation Impact (2023-2025) among non-PTN-BH researchers
  with 0 prior Top-Quartile papers in 2018-2022 (n=155, 46 positives = 29.7%).

Strict methodological safeguards:
- Features computed strictly on 2018-2022 (citation cutoff T = 2022); zero leakage.
- 5-fold GroupKFold grouped by home_inst (no university appears in both train and test).
- LightGBM benchmarked against 2-feature LogisticRegression baseline (pubs, journal_ratio).
- Global SHAP + fresh 2021-2025 (T = 2025) Top-50 Hidden Champions watchlists.
"""

import argparse
import os

import lightgbm as lgb
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import shap
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.model_selection import GroupKFold

from src.kemdiktisaintek import cite_pct
from src.plotting import PALETTE, apply_publication_style, clean_axes, save_figure

TIERS = ["PTN-BH", "PTN-nonBH", "PTS"]
FEATURES_V3 = [
    "home_tier", "is_java", "pubs", "pub_slope", "journal_ratio", "venue_diversity",
    "cross_campus_ratio", "intl_ratio", "applied_share", "mean_cite_pct",
    "max_cite_pct", "coauthor_degree",
]
BASELINE_V3 = ["pubs", "journal_ratio"]


def _slope(years: pd.Series, start: int, end: int) -> float:
    yrs = np.arange(start, end + 1)
    counts = np.array([(years == y).sum() for y in yrs], dtype=float)
    return float(np.polyfit(yrs, counts, 1)[0])


def author_features_v3(
    pa: pd.DataFrame,
    papers: pd.DataFrame,
    campus: pd.DataFrame,
    start: int,
    end: int,
    min_pubs: int = 2,
) -> pd.DataFrame:
    """Strictly leakage-free author features on [start, end] with citation cutoff T = end."""
    p = papers[papers["year"].between(start, end)].copy().reset_index(drop=True)
    p["cite_pct"] = cite_pct(p, T=end)
    p["applied"] = p["sectors"].map(lambda s: len(list(s)) > 0)
    p["is_journal"] = p["venue_type"] == "article"

    rows = pa.merge(
        p[["paper_id", "year", "venue_key", "is_journal", "n_edu", "has_intl", "applied", "cite_pct"]],
        on="paper_id",
        how="inner",
    )
    home = (
        rows.dropna(subset=["inst_id"])
        .groupby("author_id")["inst_id"]
        .agg(lambda s: s.mode().iat[0])
        .rename("home_inst")
    )
    author_names = rows.groupby("author_id")["author_name"].agg(lambda s: s.mode().iat[0] if len(s.mode()) else "")

    g = rows.groupby("author_id")
    feat = pd.DataFrame({
        "author_name": author_names,
        "pubs": g.size(),
        "pub_slope": g["year"].apply(lambda y: _slope(y, start, end)),
        "journal_ratio": g["is_journal"].mean(),
        "venue_diversity": g["venue_key"].nunique().astype(float),
        "cross_campus_ratio": g["n_edu"].apply(lambda s: (s >= 2).mean()),
        "intl_ratio": g["has_intl"].mean(),
        "applied_share": g["applied"].mean(),
        "mean_cite_pct": g["cite_pct"].mean(),
        "max_cite_pct": g["cite_pct"].max(),
    })

    pairs = rows[["paper_id", "author_id"]].drop_duplicates()
    pairs = pairs.merge(pairs, on="paper_id", suffixes=("", "_co"))
    pairs = pairs[pairs["author_id"] != pairs["author_id_co"]]
    feat["coauthor_degree"] = pairs.groupby("author_id")["author_id_co"].nunique().fillna(0).astype(float)
    feat["coauthor_degree"] = feat["coauthor_degree"].fillna(0.0)

    feat = feat.join(home, how="inner")
    feat = feat.join(campus[["name", "tier", "island_group"]].rename(columns={"name": "home_inst_name"}), on="home_inst")
    feat = feat[feat["tier"].isin(TIERS) & (feat["pubs"] >= min_pubs)].copy()
    feat["home_tier"] = pd.Categorical(feat["tier"], categories=TIERS)
    feat["is_java"] = (feat["island_group"] == "Java").astype(int)
    return feat.drop(columns=["tier", "island_group"])


def outcomes_v3(pa: pd.DataFrame, papers: pd.DataFrame, start: int = 2023, end: int = 2025) -> pd.DataFrame:
    p = papers[papers["year"].between(start, end)].copy().reset_index(drop=True)
    p["cite_pct"] = cite_pct(p, T=end)
    p["is_topq"] = p["cite_pct"] >= 0.75
    rows = pa.merge(p[["paper_id", "has_intl", "is_topq"]], on="paper_id", how="inner")
    g = rows.groupby("author_id")
    return pd.DataFrame({
        "n_out": g.size(),
        "y_intl": g["has_intl"].max().astype(int),
        "y_topq": g["is_topq"].max().astype(int),
    })


def lgb_model() -> lgb.LGBMClassifier:
    return lgb.LGBMClassifier(
        n_estimators=150,
        learning_rate=0.04,
        num_leaves=8,
        max_depth=3,
        min_child_samples=20,
        subsample=0.8,
        subsample_freq=1,
        colsample_bytree=0.8,
        random_state=42,
        verbose=-1,
    )


def lift_at_top(y: pd.Series, score: np.ndarray, frac: float = 0.20) -> float:
    if len(y) == 0 or y.mean() == 0:
        return 0.0
    k = max(int(len(y) * frac), 1)
    top = np.argsort(-score)[:k]
    return float(y.iloc[top].mean() / y.mean())


def evaluate_target(
    df: pd.DataFrame,
    target_col: str,
    subgroup_mask: pd.Series,
    feature_cols: list[str],
    baseline_cols: list[str],
) -> tuple[dict, pd.Series, lgb.LGBMClassifier, LogisticRegression]:
    X = df[feature_cols]
    y = df[target_col]
    groups = df["home_inst"]

    oof_lgb = np.zeros(len(df))
    oof_lr = np.zeros(len(df))
    for tr, te in GroupKFold(n_splits=5).split(X, y, groups):
        m = lgb_model().fit(X.iloc[tr], y.iloc[tr])
        oof_lgb[te] = m.predict_proba(X.iloc[te])[:, 1]
        lr = LogisticRegression(max_iter=1000).fit(df[baseline_cols].iloc[tr], y.iloc[tr])
        oof_lr[te] = lr.predict_proba(df[baseline_cols].iloc[te])[:, 1]

    y_sub = y.loc[subgroup_mask]
    lgb_sub = oof_lgb[subgroup_mask.to_numpy()]
    lr_sub = oof_lr[subgroup_mask.to_numpy()]

    metrics = {
        "target": target_col,
        "n_all": int(len(df)),
        "pos_all": int(y.sum()),
        "lgb_roc_all": round(float(roc_auc_score(y, oof_lgb)), 4),
        "lgb_pr_all": round(float(average_precision_score(y, oof_lgb)), 4),
        "lr_roc_all": round(float(roc_auc_score(y, oof_lr)), 4),
        "lr_pr_all": round(float(average_precision_score(y, oof_lr)), 4),
        "n_sub": int(subgroup_mask.sum()),
        "pos_sub": int(y_sub.sum()),
        "sub_base_rate_pct": round(float(y_sub.mean() * 100.0), 2),
        "sub_lgb_roc": round(float(roc_auc_score(y_sub, lgb_sub)), 4),
        "sub_lgb_lift10": round(lift_at_top(y_sub, lgb_sub, 0.10), 3),
        "sub_lgb_lift20": round(lift_at_top(y_sub, lgb_sub, 0.20), 3),
        "sub_lr_roc": round(float(roc_auc_score(y_sub, lr_sub)), 4),
        "sub_lr_lift10": round(lift_at_top(y_sub, lr_sub, 0.10), 3),
        "sub_lr_lift20": round(lift_at_top(y_sub, lr_sub, 0.20), 3),
    }

    full_lgb = lgb_model().fit(X, y)
    full_lr = LogisticRegression(max_iter=1000).fit(df[baseline_cols], y)
    sv = shap.TreeExplainer(full_lgb).shap_values(X)
    if isinstance(sv, list):
        sv = sv[1]
    elif sv.ndim == 3:
        sv = sv[:, :, 1]
    shap_s = pd.Series(np.abs(sv).mean(axis=0), index=X.columns).sort_values(ascending=False)
    return metrics, shap_s, full_lgb, full_lr


def plot_track_b_v3(
    metrics_df: pd.DataFrame,
    shap_intl: pd.Series,
    shap_topq: pd.Series,
    out_dir: str,
) -> tuple[str, str]:
    """2-panel publication figure: GroupKFold OOF ROC-AUC & Top-Decile Lift + Global SHAP Comparison."""
    apply_publication_style(base_font_size=11, axes_linewidth=2.0)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15.5, 5.6), gridspec_kw={"width_ratios": [1.05, 1.15]})

    # Panel A: Grouped bar of OOF ROC-AUC (All) & Subgroup Lift@Top-20% (non-PTN-BH zero-prior)
    labels = [
        "B1: First Intl Collab\n(All ROC-AUC)",
        "B2: First Top-Quartile\n(All ROC-AUC)",
        "B1: Non-BH Zero-Prior\n(Lift@Top-20%)",
        "B2: Non-BH Zero-Prior\n(Lift@Top-20%)",
    ]
    m1 = metrics_df[metrics_df["target"] == "y_intl"].iloc[0]
    m2 = metrics_df[metrics_df["target"] == "y_topq"].iloc[0]

    lgb_vals = [m1["lgb_roc_all"], m2["lgb_roc_all"], m1["sub_lgb_lift20"], m2["sub_lgb_lift20"]]
    lr_vals = [m1["lr_roc_all"], m2["lr_roc_all"], m1["sub_lr_lift20"], m2["sub_lr_lift20"]]

    x = np.arange(len(labels))
    w = 0.34
    b1 = ax1.bar(x - w / 2, lgb_vals, width=w, color=PALETTE["blue_main"], edgecolor="black", linewidth=1.3, label="LightGBM (12 features)")
    b2 = ax1.bar(x + w / 2, lr_vals, width=w, color=PALETTE["red_2"], edgecolor="black", linewidth=1.3, hatch="//", label="Logistic Baseline (2 features)")

    for bar, v, is_lift in zip(b1, lgb_vals, [False, False, True, True]):
        lbl = f"{v:.2f}×" if is_lift else f"{v:.3f}"
        ax1.text(bar.get_x() + bar.get_width() / 2, v + 0.04, lbl, ha="center", va="bottom", fontsize=8.5, fontweight="bold")
    for bar, v, is_lift in zip(b2, lr_vals, [False, False, True, True]):
        lbl = f"{v:.2f}×" if is_lift else f"{v:.3f}"
        ax1.text(bar.get_x() + bar.get_width() / 2, v + 0.04, lbl, ha="center", va="bottom", fontsize=8.5, fontweight="bold")

    ax1.axhline(1.0, color="#666666", linestyle=":", linewidth=1.2)
    ax1.set_xticks(x)
    ax1.set_xticklabels(labels, fontsize=8.6)
    ax1.set_ylabel("Score (ROC-AUC or Lift Multiplier)")
    ax1.set_ylim(0, max(max(lgb_vals), max(lr_vals)) * 1.28)
    ax1.set_title("(a) GroupKFold(5) OOF Performance: LightGBM vs. Baseline", pad=10)
    ax1.legend(loc="upper left", frameon=False, fontsize=8.8)
    clean_axes(ax1, grid_axis="y")

    # Panel B: Global SHAP Feature Importance (Top 8 features averaged across B1 & B2)
    comb = pd.DataFrame({"B1_Intl": shap_intl, "B2_TopQ": shap_topq}).fillna(0.0)
    comb["avg"] = (comb["B1_Intl"] + comb["B2_TopQ"]) / 2.0
    comb = comb.sort_values("avg", ascending=True).tail(8)

    y2 = np.arange(len(comb))
    h = 0.36
    ax2.barh(y2 + h / 2, comb["B1_Intl"], height=h, color=PALETTE["blue_main"], edgecolor="black", linewidth=1.2, label="B1: First Intl Collab")
    ax2.barh(y2 - h / 2, comb["B2_TopQ"], height=h, color=PALETTE["teal"], edgecolor="black", linewidth=1.2, hatch="//", label="B2: First Top-Quartile")

    for i, (_, row) in enumerate(comb.iterrows()):
        mx = max(row["B1_Intl"], row["B2_TopQ"])
        ax2.text(mx + 0.015, i, f"{row['B1_Intl']:.2f} / {row['B2_TopQ']:.2f}", va="center", ha="left", fontsize=8.2, fontweight="bold")

    ax2.set_yticks(y2)
    ax2.set_yticklabels(comb.index, fontsize=9.0)
    ax2.set_xlabel("Mean |SHAP Value| (Log-Odds Contribution)")
    ax2.set_xlim(0, float(comb[["B1_Intl", "B2_TopQ"]].max().max()) * 1.35)
    ax2.set_title("(b) Global SHAP Drivers Across Both Breakthrough Models", pad=10)
    ax2.legend(loc="lower right", frameon=False, fontsize=8.8)
    clean_axes(ax2, grid_axis="x")

    fig.suptitle(
        "Kemendikbudristek v3 — Track B: Hidden Champions Breakthrough ML (N = 789 Active Researchers)",
        fontsize=13.6, fontweight="bold", y=1.02
    )
    out_base = os.path.join(out_dir, "15b_kemdikti_v3_hidden_champions")
    paths = save_figure(fig, out_base, dpi=300, pad=1.2)
    plt.close(fig)
    return paths


def main():
    parser = argparse.ArgumentParser(description="Track B v3: Hidden Champions Breakthrough ML.")
    parser.add_argument("--papers", default="data/kemdiktisaintek/papers.parquet")
    parser.add_argument("--pa", default="data/kemdiktisaintek/paper_authors.parquet")
    parser.add_argument("--campus", default="data/kemdiktisaintek/campus_lookup.csv")
    parser.add_argument("--tables-dir", default="tables")
    parser.add_argument("--figures-dir", default="outputs/figures")
    args = parser.parse_args()

    os.makedirs(args.tables_dir, exist_ok=True)
    os.makedirs(args.figures_dir, exist_ok=True)

    papers = pd.read_parquet(args.papers)
    pa = pd.read_parquet(args.pa)
    campus = pd.read_csv(args.campus).set_index("inst_id")

    X_tr = author_features_v3(pa, papers, campus, 2018, 2022, min_pubs=2)
    y_out = outcomes_v3(pa, papers, 2023, 2025)
    df = X_tr.join(y_out, how="inner")

    sub_intl = df["home_tier"].ne("PTN-BH") & df["intl_ratio"].eq(0)
    sub_topq = df["home_tier"].ne("PTN-BH") & (df["max_cite_pct"] < 0.75)

    m_intl, shap_intl, lgb_intl, lr_intl = evaluate_target(df, "y_intl", sub_intl, FEATURES_V3, BASELINE_V3)
    m_topq, shap_topq, lgb_topq, lr_topq = evaluate_target(df, "y_topq", sub_topq, FEATURES_V3, BASELINE_V3)

    metrics_df = pd.DataFrame([m_intl, m_topq])
    metrics_df.to_csv(os.path.join(args.tables_dir, "kemdikti_v3_track_b_metrics.csv"), index=False)

    shap_df = pd.DataFrame({"feature": FEATURES_V3})
    shap_df["shap_intl"] = shap_df["feature"].map(shap_intl)
    shap_df["shap_topq"] = shap_df["feature"].map(shap_topq)
    shap_df.sort_values("shap_intl", ascending=False).to_csv(
        os.path.join(args.tables_dir, "kemdikti_v3_track_b_shap.csv"), index=False
    )

    print("=== Track B v3 GroupKFold(5) OOF Metrics ===")
    print(metrics_df.to_string(index=False))

    # Score FRESH 2021-2025 (T = 2025) non-PTN-BH zero-prior researchers for actionable outreach watchlists
    cur = author_features_v3(pa, papers, campus, 2021, 2025, min_pubs=2)
    wl_cols = [
        "author_name", "home_inst_name", "home_tier", "is_java", "pubs",
        "journal_ratio", "venue_diversity", "cross_campus_ratio", "mean_cite_pct", "coauthor_degree",
    ]

    cur_intl = cur[cur["home_tier"].ne("PTN-BH") & cur["intl_ratio"].eq(0)].copy()
    cur_intl["p_first_intl"] = np.round(lgb_intl.predict_proba(cur_intl[FEATURES_V3])[:, 1], 4)
    wl_intl = cur_intl.sort_values("p_first_intl", ascending=False).head(50)
    wl_intl[wl_cols + ["p_first_intl"]].to_csv(os.path.join(args.tables_dir, "kemdikti_v3_watchlist_intl_top50.csv"))

    cur_topq = cur[cur["home_tier"].ne("PTN-BH") & (cur["max_cite_pct"] < 0.75)].copy()
    cur_topq["p_first_topq"] = np.round(lgb_topq.predict_proba(cur_topq[FEATURES_V3])[:, 1], 4)
    wl_topq = cur_topq.sort_values("p_first_topq", ascending=False).head(50)
    wl_topq[wl_cols + ["p_first_topq"]].to_csv(os.path.join(args.tables_dir, "kemdikti_v3_watchlist_topq_top50.csv"))

    print(f"\nFresh 2021-2025 Watchlist B1 (First Intl, eligible={len(cur_intl):,}) — Top 8:")
    print(wl_intl[["author_name", "home_inst_name", "home_tier", "pubs", "journal_ratio", "p_first_intl"]].head(8).to_string())
    print(f"\nFresh 2021-2025 Watchlist B2 (First TopQ, eligible={len(cur_topq):,}) — Top 8:")
    print(wl_topq[["author_name", "home_inst_name", "home_tier", "pubs", "journal_ratio", "p_first_topq"]].head(8).to_string())

    paths = plot_track_b_v3(metrics_df, shap_intl, shap_topq, args.figures_dir)
    print("\nSaved figure:", paths)


if __name__ == "__main__":
    main()
