"""Track B — Predictive ML (LightGBM vs Logistic Baseline, GroupKFold, SHAP) -> Decision B.

Implements DM.md Section 8:
- Training features: 2018-2022 only (citation cutoff T = 2022), >= 3 papers, known home_tier.
- Outcome: Indonesian company co-affiliation in 2023-2025 (active researchers only).
- Cross-validation: 5-fold GroupKFold grouped by home_inst (prevents campus/co-author leakage).
- Evidence gate: non-PTN-BH researchers with industry_ratio == 0 -> lift@top-decile >= 2.0 & positives >= 30.
- Fresh watchlist: frozen model scoring 2021-2025 features (T = 2025) for non-PTN-BH zero-prior-industry authors.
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
FEATURES = [
    "home_tier", "is_java", "pubs", "pub_slope", "cross_campus_ratio",
    "intl_ratio", "industry_ratio", "applied_share", "mean_cite_pct",
    "max_cite_pct", "coauthor_degree",
]
BASELINE = ["pubs", "industry_ratio"]


def _slope(years: pd.Series, start: int, end: int) -> float:
    yrs = np.arange(start, end + 1)
    counts = np.array([(years == y).sum() for y in yrs], dtype=float)
    return float(np.polyfit(yrs, counts, 1)[0])


def author_features(
    pa: pd.DataFrame,
    papers: pd.DataFrame,
    campus: pd.DataFrame,
    start: int,
    end: int,
) -> pd.DataFrame:
    """One row per author using ONLY papers with start <= year <= end (cite cutoff = end)."""
    p = papers[papers["year"].between(start, end)].copy().reset_index(drop=True)
    p["cite_pct"] = cite_pct(p, T=end)
    p["applied"] = p["sectors"].map(lambda s: len(list(s)) > 0)

    rows = pa.merge(
        p[["paper_id", "year", "n_edu", "has_intl", "has_company", "applied", "cite_pct"]],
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
        "cross_campus_ratio": g["n_edu"].apply(lambda s: (s >= 2).mean()),
        "intl_ratio": g["has_intl"].mean(),
        "industry_ratio": g["has_company"].mean(),
        "applied_share": g["applied"].mean(),
        "mean_cite_pct": g["cite_pct"].mean(),
        "max_cite_pct": g["cite_pct"].max(),
    })

    # Coauthor degree within the window
    pairs = rows[["paper_id", "author_id"]].drop_duplicates()
    pairs = pairs.merge(pairs, on="paper_id", suffixes=("", "_co"))
    pairs = pairs[pairs["author_id"] != pairs["author_id_co"]]
    feat["coauthor_degree"] = pairs.groupby("author_id")["author_id_co"].nunique()
    feat["coauthor_degree"] = feat["coauthor_degree"].fillna(0).astype(float)

    feat = feat.join(home, how="inner")
    feat = feat.join(campus[["name", "tier", "island_group"]].rename(columns={"name": "home_inst_name"}), on="home_inst")
    feat = feat[feat["tier"].isin(TIERS) & (feat["pubs"] >= 3)].copy()
    feat["home_tier"] = pd.Categorical(feat["tier"], categories=TIERS)
    feat["is_java"] = (feat["island_group"] == "Java").astype(int)
    return feat.drop(columns=["tier", "island_group"])


def industry_outcome(pa: pd.DataFrame, papers: pd.DataFrame, start: int, end: int) -> pd.DataFrame:
    p = papers[papers["year"].between(start, end)]
    rows = pa.merge(p[["paper_id", "has_company"]], on="paper_id", how="inner")
    g = rows.groupby("author_id")["has_company"]
    return pd.DataFrame({"n_out": g.size(), "y": g.max().astype(int)})


def build_training_set(pa: pd.DataFrame, papers: pd.DataFrame, campus: pd.DataFrame) -> pd.DataFrame:
    X = author_features(pa, papers, campus, 2018, 2022)
    out = industry_outcome(pa, papers, 2023, 2025)
    return X.join(out, how="inner")


def lgb_model() -> lgb.LGBMClassifier:
    return lgb.LGBMClassifier(
        n_estimators=200,
        learning_rate=0.05,
        num_leaves=8,
        max_depth=3,
        min_child_samples=20,
        subsample=0.8,
        subsample_freq=1,
        colsample_bytree=0.8,
        random_state=42,
        verbose=-1,
    )


def cross_val_oof(df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    X, y, groups = df[FEATURES], df["y"], df["home_inst"]
    oof_lgb = np.zeros(len(df))
    oof_lr = np.zeros(len(df))
    n_splits = min(5, int(groups.nunique()))
    for tr, te in GroupKFold(n_splits=n_splits).split(X, y, groups):
        m = lgb_model().fit(X.iloc[tr], y.iloc[tr])
        oof_lgb[te] = m.predict_proba(X.iloc[te])[:, 1]
        lr = LogisticRegression(max_iter=1000).fit(df[BASELINE].iloc[tr], y.iloc[tr])
        oof_lr[te] = lr.predict_proba(df[BASELINE].iloc[te])[:, 1]
    return oof_lgb, oof_lr


def lift_at_top(y: pd.Series, score: np.ndarray, frac: float = 0.10) -> float:
    if len(y) == 0 or y.mean() == 0:
        return 0.0
    k = max(int(len(y) * frac), 1)
    top = np.argsort(-score)[:k]
    return float(y.iloc[top].mean() / y.mean())


def decision_b_gate(df: pd.DataFrame, oof: np.ndarray) -> dict:
    sub = df["home_tier"].ne("PTN-BH") & df["industry_ratio"].eq(0)
    y = df.loc[sub, "y"]
    s = oof[sub.to_numpy()]
    lift = lift_at_top(y, s, frac=0.10)
    return {
        "n_subgroup": int(sub.sum()),
        "positives": int(y.sum()),
        "pos_rate_pct": round(float(y.mean() * 100.0), 2) if len(y) else 0.0,
        "lift_top_decile": round(lift, 3),
        "pass": bool(lift >= 2.0 and int(y.sum()) >= 30),
    }


def global_shap(model: lgb.LGBMClassifier, X: pd.DataFrame) -> pd.Series:
    sv = shap.TreeExplainer(model).shap_values(X)
    if isinstance(sv, list):
        sv = sv[1]
    elif sv.ndim == 3:
        sv = sv[:, :, 1]
    return pd.Series(np.abs(sv).mean(axis=0), index=X.columns).sort_values(ascending=False)


def build_watchlist(
    model: lgb.LGBMClassifier,
    pa: pd.DataFrame,
    papers: pd.DataFrame,
    campus: pd.DataFrame,
    top_n: int = 100,
) -> pd.DataFrame:
    cur = author_features(pa, papers, campus, 2021, 2025)
    cur = cur[cur["home_tier"].ne("PTN-BH") & cur["industry_ratio"].eq(0)].copy()
    cur["p_first_industry_link"] = model.predict_proba(cur[FEATURES])[:, 1]
    return cur.sort_values("p_first_industry_link", ascending=False).head(top_n)


def tier_gap(df: pd.DataFrame) -> pd.DataFrame:
    d = df.copy()
    d["pubs_band"] = pd.qcut(d["pubs"], 3, duplicates="drop")
    out = d.groupby(["home_tier", "pubs_band"], observed=True)["y"].agg(["mean", "size"]).reset_index()
    out["industry_rate_pct"] = (out["mean"] * 100.0).round(2)
    return out


def plot_track_b(
    shap_s: pd.Series,
    tg_df: pd.DataFrame,
    cv_summary: dict,
    gate: dict,
    out_dir: str,
) -> tuple[str, str]:
    """2-panel publication figure: Global SHAP Feature Importance + Tier Gap by Publication Band."""
    apply_publication_style(base_font_size=11, axes_linewidth=2.0)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15.5, 5.6), gridspec_kw={"width_ratios": [1.15, 1.0]})

    # Panel A: Global SHAP mean |value|
    top_sh = shap_s.iloc[::-1]
    colors = [PALETTE["blue_main"] if i >= len(top_sh) - 3 else PALETTE["blue_secondary"] for i in range(len(top_sh))]
    bars1 = ax1.barh(top_sh.index, top_sh.values, color=colors, edgecolor="black", linewidth=1.3, height=0.68)
    for bar, val in zip(bars1, top_sh.values):
        ax1.text(val + top_sh.max() * 0.02, bar.get_y() + bar.get_height() / 2, f"{val:.3f}", va="center", ha="left", fontsize=8.8, fontweight="bold")

    ax1.set_xlabel("Mean |SHAP Value| (Log-Odds Contribution)")
    ax1.set_xlim(0, top_sh.max() * 1.24)
    ax1.set_title("(a) LightGBM Global SHAP Feature Importance", pad=10)

    # Metric callout box in lower-right
    gate_lbl = "PASS" if gate["pass"] else "FAIL"
    ax1.text(
        0.98, 0.05,
        f"GroupKFold(5) OOF Metrics:\n"
        f"• LightGBM: PR-AUC={cv_summary['lgb_pr_auc']:.3f}, ROC={cv_summary['lgb_roc_auc']:.3f}\n"
        f"• Logistic (2-feat): PR-AUC={cv_summary['lr_pr_auc']:.3f}, ROC={cv_summary['lr_roc_auc']:.3f}\n"
        f"• Decision B Gate [{gate_lbl}]: Lift@10%={gate['lift_top_decile']:.2f}× (pos={gate['positives']})",
        transform=ax1.transAxes, ha="right", va="bottom", fontsize=8.3,
        bbox=dict(boxstyle="round,pad=0.35", facecolor="#F4F6F9", edgecolor="#888888", linewidth=1.0)
    )
    clean_axes(ax1, grid_axis="x")

    # Panel B: Tier Gap across Publication Volume Bands
    bands = list(tg_df["pubs_band"].astype(str).unique())
    x = np.arange(len(bands))
    w = 0.25
    tier_colors = {"PTN-BH": PALETTE["blue_main"], "PTN-nonBH": PALETTE["teal"], "PTS": PALETTE["red_2"]}
    tier_hatches = {"PTN-BH": "", "PTN-nonBH": "//", "PTS": ".."}

    for idx, t in enumerate(TIERS):
        sub = tg_df[tg_df["home_tier"] == t]
        vals = [
            float(sub.loc[sub["pubs_band"].astype(str) == b, "industry_rate_pct"].iloc[0])
            if (sub["pubs_band"].astype(str) == b).any() else 0.0
            for b in bands
        ]
        bars = ax2.bar(
            x + (idx - 1) * w, vals, width=w,
            color=tier_colors[t], edgecolor="black", linewidth=1.3,
            hatch=tier_hatches[t], label=t
        )
        for bar, v in zip(bars, vals):
            ax2.text(bar.get_x() + bar.get_width() / 2, v + 0.3, f"{v:.1f}%", ha="center", va="bottom", fontsize=8.2, fontweight="bold")

    ax2.set_xticks(x)
    ax2.set_xticklabels([f"Band {i+1}\n{b}" for i, b in enumerate(bands)], fontsize=9.0)
    ax2.set_ylabel("2023–2025 Industry Co-Affiliation Rate (%)")
    ax2.set_ylim(0, max(12.0, float(tg_df["industry_rate_pct"].max()) * 1.28))
    ax2.set_title("(b) Tier Gap Within Equal Publication-Volume Bands", pad=10)
    ax2.legend(loc="upper left", frameon=False, fontsize=9.2)
    clean_axes(ax2, grid_axis="y")

    fig.suptitle(
        "Kemdiktisaintek × DBLP/OpenAlex — Track B: Predicting First Industry Link (2018–22 → 2023–25)",
        fontsize=13.8, fontweight="bold", y=1.02
    )
    out_base = os.path.join(out_dir, "14b_kemdikti_track_b_ml_shap")
    paths = save_figure(fig, out_base, dpi=300, pad=1.2)
    plt.close(fig)
    return paths


def plot_track_b_stop_rule_diagnostic(
    papers: pd.DataFrame,
    n_authors: int,
    n_pos: int,
    out_dir: str,
) -> tuple[str, str]:
    """2-panel figure when Track B Stop Rule triggers: Data Funnel + Descriptive Tier Comparison."""
    apply_publication_style(base_font_size=11, axes_linewidth=2.0)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15.5, 5.5), gridspec_kw={"width_ratios": [1.0, 1.2]})

    # Panel A: Open Bibliometrics Funnel (Log Scale) showing why Stop Rule triggered
    stages = [
        "OpenAlex ID CS\nWorks (2018–26)",
        "Matched in DBLP\n(Non-Informal)",
        "Track B Active\nAuthors (≥3 pub)",
        "Stop Rule Floor\n(Min Positives)",
        "Observed ID Ind.\nPositives (23–25)",
    ]
    vals = [360138, len(papers), n_authors, 60, max(n_pos, 1)]
    colors = [PALETTE["neutral"], PALETTE["blue_secondary"], PALETTE["teal"], "#D97706", PALETTE["red_strong"]]
    y_pos = np.arange(len(stages))[::-1]
    bars1 = ax1.barh(y_pos, vals, color=colors, edgecolor="black", linewidth=1.3, height=0.65)
    ax1.set_xscale("log")
    for bar, v, lbl_extra in zip(bars1, vals, ["100%", "2.00%", "cohort", "required", f"0.19% (STOP)"]):
        ax1.text(v * 1.25, bar.get_y() + bar.get_height() / 2, f"{v:,} ({lbl_extra})", va="center", ha="left", fontsize=8.6, fontweight="bold")

    ax1.set_yticks(y_pos)
    ax1.set_yticklabels(stages, fontsize=9.0)
    ax1.set_xlabel("Count (Log Scale)")
    ax1.set_xlim(0.7, 3_500_000)
    ax1.set_title("(a) Track B Stop-Rule Diagnostic (Why SINTA/BIMA Is Needed)", pad=10)
    clean_axes(ax1, grid_axis="x")

    # Panel B: Descriptive Tier Comparison (2018-2023 papers) on observable collaboration & impact
    p18_23 = papers[papers["year"].between(2018, 2023)].copy().reset_index(drop=True)
    p18_23["cite_pct"] = cite_pct(p18_23, T=2025)
    p18_23["is_tq"] = p18_23["cite_pct"] >= 0.75

    metrics = ["Top-Quartile\nCitation Rate", "International\nCo-Authorship", "Cross-Campus\n(≥2 ID Edu)"]
    x = np.arange(len(metrics))
    w = 0.25
    tier_colors = {"PTN-BH": PALETTE["blue_main"], "PTN-nonBH": PALETTE["teal"], "PTS": PALETTE["red_2"]}
    tier_hatches = {"PTN-BH": "", "PTN-nonBH": "//", "PTS": ".."}

    for idx, t in enumerate(TIERS):
        m = p18_23["tiers"].map(lambda xs, t=t: t in list(xs))
        sub = p18_23.loc[m]
        rates = [
            float(sub["is_tq"].mean() * 100.0),
            float(sub["has_intl"].mean() * 100.0),
            float((sub["n_edu"] >= 2).mean() * 100.0),
        ]
        bars = ax2.bar(
            x + (idx - 1) * w, rates, width=w,
            color=tier_colors[t], edgecolor="black", linewidth=1.3,
            hatch=tier_hatches[t], label=f"{t} (n={len(sub):,})"
        )
        for bar, r in zip(bars, rates):
            ax2.text(bar.get_x() + bar.get_width() / 2, r + 0.9, f"{r:.1f}%", ha="center", va="bottom", fontsize=8.4, fontweight="bold")

    ax2.set_xticks(x)
    ax2.set_xticklabels(metrics, fontsize=9.5)
    ax2.set_ylabel("Share of Indonesian DBLP Papers (%)")
    ax2.set_ylim(0, 62)
    ax2.set_title("(b) Descriptive Tier Gaps: Impact & Collaboration (2018–2023)", pad=10)
    ax2.legend(loc="upper left", frameon=False, fontsize=9.0)
    clean_axes(ax2, grid_axis="y")

    fig.suptitle(
        "Kemdiktisaintek × DBLP/OpenAlex — Track B: Stop-Rule Triggered & Descriptive Tier Gaps",
        fontsize=13.6, fontweight="bold", y=1.02
    )
    out_base = os.path.join(out_dir, "14b_kemdikti_track_b_ml_shap")
    paths = save_figure(fig, out_base, dpi=300, pad=1.2)
    plt.close(fig)
    return paths


def main():
    parser = argparse.ArgumentParser(description="Track B: Predictive ML for Decision B.")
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

    df = build_training_set(pa, papers, campus)
    n_authors = len(df)
    n_pos = int(df["y"].sum())
    print(f"Track B training cohort (2018-22 active in 2023-25): {n_authors:,} authors, {n_pos:,} positives ({df['y'].mean()*100:.2f}%)")

    # Stop rule check (DM.md Section 2)
    if n_authors < 400 or n_pos < 60:
        print(f"STOP RULE TRIGGERED (n={n_authors} < 400 or pos={n_pos} < 60). Skipping ML; exporting tier_gap + diagnostic figure.")
        tg = tier_gap(df)
        tg.to_csv(os.path.join(args.tables_dir, "kemdikti_track_b_tier_gap.csv"), index=False)
        pd.DataFrame([{
            "n_authors": n_authors,
            "n_positives": n_pos,
            "pos_rate_pct": round(float(df["y"].mean() * 100.0), 3) if n_authors else 0.0,
            "stop_rule_triggered": True,
            "gate_pass": False,
            "reason": "positives < 60 (Indonesian company co-affiliation too sparse in OpenAlex DBLP)",
        }]).to_csv(os.path.join(args.tables_dir, "kemdikti_track_b_cv_metrics.csv"), index=False)
        print(tg.to_string(index=False))
        paths = plot_track_b_stop_rule_diagnostic(papers, n_authors, n_pos, args.figures_dir)
        print("Saved diagnostic figure:", paths)
        return

    oof_lgb, oof_lr = cross_val_oof(df)
    cv_summary = {
        "n_authors": n_authors,
        "n_positives": n_pos,
        "pos_rate_pct": round(float(df["y"].mean() * 100.0), 2),
        "lgb_pr_auc": round(float(average_precision_score(df["y"], oof_lgb)), 4),
        "lgb_roc_auc": round(float(roc_auc_score(df["y"], oof_lgb)), 4),
        "lgb_lift_10pct": round(lift_at_top(df["y"], oof_lgb, 0.10), 3),
        "lr_pr_auc": round(float(average_precision_score(df["y"], oof_lr)), 4),
        "lr_roc_auc": round(float(roc_auc_score(df["y"], oof_lr)), 4),
        "lr_lift_10pct": round(lift_at_top(df["y"], oof_lr, 0.10), 3),
    }

    gate_lgb = decision_b_gate(df, oof_lgb)
    gate_lr = decision_b_gate(df, oof_lr)
    print("\nGroupKFold(5) OOF Performance:")
    for k, v in cv_summary.items():
        print(f"  {k:18s}: {v}")
    print("\nDecision B Gate (LightGBM):", gate_lgb)
    print("Decision B Gate (Logistic):", gate_lr)

    # Fit full LightGBM for SHAP and fresh 2021-2025 scoring
    model = lgb_model().fit(df[FEATURES], df["y"])
    shap_s = global_shap(model, df[FEATURES])
    tg_df = tier_gap(df)

    # Save tables
    pd.DataFrame([{**cv_summary, **{f"gate_{k}": v for k, v in gate_lgb.items()}}]).to_csv(
        os.path.join(args.tables_dir, "kemdikti_track_b_cv_metrics.csv"), index=False
    )
    shap_s.rename("mean_abs_shap").reset_index().rename(columns={"index": "feature"}).to_csv(
        os.path.join(args.tables_dir, "kemdikti_track_b_shap.csv"), index=False
    )
    tg_df.to_csv(os.path.join(args.tables_dir, "kemdikti_track_b_tier_gap.csv"), index=False)

    print("\nGlobal SHAP Feature Importance:")
    print(shap_s.to_string())
    print("\nTier Gap Table:")
    print(tg_df.to_string(index=False))

    # Build fresh 2021-2025 watchlist (exported regardless, flagged by gate status)
    wl = build_watchlist(model, pa, papers, campus, top_n=100)
    wl["gate_passed"] = gate_lgb["pass"]
    wl_cols = [
        "author_name", "home_inst_name", "home_tier", "is_java", "pubs",
        "pub_slope", "cross_campus_ratio", "intl_ratio", "applied_share",
        "mean_cite_pct", "coauthor_degree", "p_first_industry_link", "gate_passed",
    ]
    wl[wl_cols].to_csv(os.path.join(args.tables_dir, "kemdikti_track_b_watchlist_top100.csv"))
    print(f"\nSaved Top-100 fresh 2021-2025 watchlist (gate_passed={gate_lgb['pass']}):")
    print(wl[["author_name", "home_inst_name", "home_tier", "pubs", "intl_ratio", "p_first_industry_link"]].head(10).to_string())

    paths = plot_track_b(shap_s, tg_df, cv_summary, gate_lgb, args.figures_dir)
    print("\nSaved figure:", paths)


if __name__ == "__main__":
    main()
