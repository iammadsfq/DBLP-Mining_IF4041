"""Co-Authorship Dynamics, First/Last Author Roles & Scientometrics (2015-2025).

Analyzes data/processed/dblp_2015_2025_clean.parquet:
1. Team Size Evolution (Hyper-Authorship) overall & across CS subfields.
2. First-Author (Student/Lead) vs Last-Author (Supervisor/PI) venue diversity & career transition.
3. Lotka's Law power-law fit on global author productivity.
4. Gini coefficient & multi-year Author Retention rate across top CS conferences.
"""

import argparse
import os

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src.plotting import PALETTE, apply_publication_style, clean_axes, save_figure

SUBFIELD_VENUES = {
    "ML/AI (NeurIPS, ICLR, ICML)": {"NeurIPS", "ICLR", "ICML"},
    "Vision (CVPR, ICCV)": {"CVPR", "ICCV"},
    "Robotics (ICRA, IROS)": {"ICRA", "IROS"},
    "Networking (ICC, GLOBECOM)": {"ICC", "GLOBECOM"},
    "Theory (STOC, FOCS, SODA)": {"STOC", "FOCS", "SODA"},
}

TOP15_CONFS = [
    "NeurIPS", "ICASSP", "IGARSS", "AAAI", "CVPR",
    "EMBC", "ICML", "IROS", "ICRA", "CDC",
    "IJCNN", "ICC", "IECON", "GLOBECOM", "ICLR",
]


def _gini(values: np.ndarray) -> float:
    """Compute exact Gini coefficient for a non-negative 1D array."""
    x = np.sort(np.asarray(values, dtype=np.float64))
    n = len(x)
    if n == 0 or x.sum() == 0:
        return 0.0
    index = np.arange(1, n + 1, dtype=np.float64)
    return float((2.0 * np.sum(index * x) / (n * np.sum(x))) - (n + 1.0) / n)


def run_team_size_evolution(df: pd.DataFrame) -> pd.DataFrame:
    """Compute yearly team size statistics overall and per subfield."""
    team_len = df["authors"].map(len).to_numpy()
    tmp = pd.DataFrame({"year": df["year"].to_numpy(), "venue": df["venue"].to_numpy(), "team_size": team_len})

    rows = []
    # Overall
    for yr, grp in tmp.groupby("year"):
        ts = grp["team_size"].to_numpy()
        rows.append({
            "group": "All DBLP Conferences",
            "year": int(yr),
            "papers": int(len(ts)),
            "mean_authors": round(float(np.mean(ts)), 3),
            "median_authors": float(np.median(ts)),
            "p95_authors": float(np.percentile(ts, 95)),
            "pct_hyper_10plus": round(float(np.mean(ts >= 10) * 100.0), 3),
        })

    # Per subfield
    for label, vset in SUBFIELD_VENUES.items():
        sub = tmp[tmp["venue"].isin(vset)]
        for yr, grp in sub.groupby("year"):
            ts = grp["team_size"].to_numpy()
            rows.append({
                "group": label,
                "year": int(yr),
                "papers": int(len(ts)),
                "mean_authors": round(float(np.mean(ts)), 3),
                "median_authors": float(np.median(ts)),
                "p95_authors": float(np.percentile(ts, 95)),
                "pct_hyper_10plus": round(float(np.mean(ts >= 10) * 100.0), 3),
            })

    return pd.DataFrame(rows)


def run_first_vs_last_author(df: pd.DataFrame) -> pd.DataFrame:
    """Compare first-author vs last-author venue diversity and track career progression."""
    # Only multi-author papers (>= 2 authors) so first != last
    multi_mask = df["authors"].map(len) >= 2
    sub = df.loc[multi_mask, ["authors", "year", "venue"]].copy()
    sub["first_author"] = sub["authors"].map(lambda a: a[0])
    sub["last_author"] = sub["authors"].map(lambda a: a[-1])

    first_stats = sub.groupby("first_author").agg(
        papers=("year", "size"),
        unique_venues=("venue", "nunique"),
        first_yr=("year", "min"),
        last_yr=("year", "max"),
    )
    last_stats = sub.groupby("last_author").agg(
        papers=("year", "size"),
        unique_venues=("venue", "nunique"),
        first_yr=("year", "min"),
        last_yr=("year", "max"),
    )

    # Career progression: authors who were ONLY first author (never last) in 2015-2017
    early_first = set(sub.loc[sub["year"] <= 2017, "first_author"].unique())
    early_last = set(sub.loc[sub["year"] <= 2017, "last_author"].unique())
    early_first_only = early_first - early_last

    late_any_first = set(sub.loc[sub["year"] >= 2022, "first_author"].unique())
    late_any_last = set(sub.loc[sub["year"] >= 2022, "last_author"].unique())

    still_active_late = early_first_only & (late_any_first | late_any_last)
    became_last_late = early_first_only & late_any_last

    rows = [
        {
            "role": "First Author (Lead / Student)",
            "unique_authors": int(len(first_stats)),
            "mean_papers": round(float(first_stats["papers"].mean()), 3),
            "mean_unique_venues": round(float(first_stats["unique_venues"].mean()), 3),
            "p95_unique_venues": float(np.percentile(first_stats["unique_venues"], 95)),
            "pct_multi_venue": round(float((first_stats["unique_venues"] >= 2).mean() * 100.0), 2),
        },
        {
            "role": "Last Author (Senior / PI)",
            "unique_authors": int(len(last_stats)),
            "mean_papers": round(float(last_stats["papers"].mean()), 3),
            "mean_unique_venues": round(float(last_stats["unique_venues"].mean()), 3),
            "p95_unique_venues": float(np.percentile(last_stats["unique_venues"], 95)),
            "pct_multi_venue": round(float((last_stats["unique_venues"] >= 2).mean() * 100.0), 2),
        },
        {
            "role": "Cohort 2015-17 First-Only -> Active 2022-25",
            "unique_authors": int(len(still_active_late)),
            "mean_papers": round(len(still_active_late) / len(early_first_only) * 100.0, 2),  # % retained
            "mean_unique_venues": round(len(became_last_late) / len(early_first_only) * 100.0, 2),  # % became PI of all
            "p95_unique_venues": round(len(became_last_late) / len(still_active_late) * 100.0, 2) if still_active_late else 0.0,  # % became PI among active
            "pct_multi_venue": float(len(early_first_only)),  # baseline cohort size
        },
    ]
    return pd.DataFrame(rows)


def run_lotka_and_venue_scientometrics(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, float]:
    """Compute Lotka's Law distribution and per-venue Gini + Retention metrics."""
    exploded = df[["authors", "year", "venue"]].explode("authors").rename(columns={"authors": "author"})

    # 1) Global Lotka's Law: distribution of papers per author
    papers_per_author = exploded.groupby("author").size()
    freq = papers_per_author.value_counts().sort_index()
    lotka_df = pd.DataFrame({
        "papers_k": freq.index.astype(int),
        "num_authors": freq.values.astype(int),
        "share_pct": (freq.values / len(papers_per_author) * 100.0).round(4),
    })

    # Fit power-law slope on k in [1, 50]
    fit_sub = lotka_df[(lotka_df["papers_k"] >= 1) & (lotka_df["papers_k"] <= 50)]
    slope, intercept = np.polyfit(np.log10(fit_sub["papers_k"]), np.log10(fit_sub["num_authors"]), 1)
    alpha = float(-slope)

    # 2) Per-venue Gini & Retention on top-15 conferences
    sub_top = exploded[exploded["venue"].isin(TOP15_CONFS)]
    venue_rows = []
    for v in TOP15_CONFS:
        v_df = sub_top[sub_top["venue"] == v]
        author_pub_counts = v_df.groupby("author").size()
        author_active_yrs = v_df.groupby("author")["year"].nunique()

        n_auth = len(author_pub_counts)
        gini_val = _gini(author_pub_counts.to_numpy())
        one_hit_pct = float((author_active_yrs == 1).mean() * 100.0)
        retention_pct = 100.0 - one_hit_pct  # returned in >= 2 distinct years
        core_3plus_pct = float((author_active_yrs >= 3).mean() * 100.0)
        top1_pct_share = float(
            author_pub_counts.nlargest(max(1, int(0.01 * n_auth))).sum() / author_pub_counts.sum() * 100.0
        )

        venue_rows.append({
            "venue": v,
            "unique_authors": int(n_auth),
            "mean_papers_per_author": round(float(author_pub_counts.mean()), 3),
            "gini_coefficient": round(gini_val, 4),
            "one_hit_wonder_pct": round(one_hit_pct, 2),
            "retention_2plus_yrs_pct": round(retention_pct, 2),
            "core_3plus_yrs_pct": round(core_3plus_pct, 2),
            "top1pct_author_share_pct": round(top1_pct_share, 2),
        })

    venue_sci_df = pd.DataFrame(venue_rows).sort_values("retention_2plus_yrs_pct", ascending=False).reset_index(drop=True)
    return lotka_df, venue_sci_df, alpha


def plot_team_and_roles(team_df: pd.DataFrame, roles_df: pd.DataFrame, out_dir: str) -> tuple[str, str]:
    """2-panel figure: Hyper-authorship by subfield + First-vs-Last author dynamics."""
    apply_publication_style(base_font_size=11.5, axes_linewidth=2.0)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15, 5.5), gridspec_kw={"width_ratios": [1.3, 1.0]})

    # Panel A: Mean team size 2015-2025 by subfield
    styles = [
        ("ML/AI (NeurIPS, ICLR, ICML)", PALETTE["blue_main"], "-", "s", 2.8, 0),
        ("Vision (CVPR, ICCV)", PALETTE["blue_secondary"], "-", "^", 2.4, 0),
        ("Robotics (ICRA, IROS)", PALETTE["teal"], "-", "D", 2.2, 0),
        ("Networking (ICC, GLOBECOM)", PALETTE["violet"], "--", "v", 2.0, -6),
        ("All DBLP Conferences", "#555555", ":", "o", 2.2, 5),
        ("Theory (STOC, FOCS, SODA)", PALETTE["red_strong"], "-", "x", 2.2, 0),
    ]
    for grp_name, color, ls, marker, lw, y_off in styles:
        sub = team_df[team_df["group"] == grp_name].sort_values("year")
        ax1.plot(sub["year"], sub["mean_authors"], label=grp_name, color=color, linestyle=ls, marker=marker, markersize=5, linewidth=lw)
        last_y = sub["mean_authors"].iloc[-1]
        ax1.annotate(
            f"{last_y:.2f}",
            xy=(sub["year"].iloc[-1], last_y),
            xytext=(5, y_off), textcoords="offset points",
            va="center", fontsize=9.0, fontweight="bold" if "ML/AI" in grp_name else "normal",
            color=color,
        )

    ax1.set_title("(a) Team Size Evolution (Hyper-Authorship, 2015–2025)", pad=10)
    ax1.set_xlabel("Publication Year")
    ax1.set_ylabel("Mean Authors per Paper")
    ax1.set_xticks(range(2015, 2026))
    ax1.set_xlim(2014.8, 2026.2)
    ax1.set_ylim(2.2, 6.8)
    ax1.legend(loc="upper left", frameon=False, fontsize=9.0)
    clean_axes(ax1, grid_axis="y")

    # Panel B: First-Author vs Last-Author comparison
    first_row = roles_df.iloc[0]
    last_row = roles_df.iloc[1]
    cohort_row = roles_df.iloc[2]

    metrics = ["Mean Papers\nper Author", "Mean Unique\nVenues", "Multi-Venue\nAuthors (÷10%)"]
    first_vals = [first_row["mean_papers"], first_row["mean_unique_venues"], first_row["pct_multi_venue"] / 10.0]
    last_vals = [last_row["mean_papers"], last_row["mean_unique_venues"], last_row["pct_multi_venue"] / 10.0]

    x = np.arange(len(metrics))
    w = 0.34
    b1 = ax2.bar(x - w / 2, first_vals, width=w, color=PALETTE["red_2"], edgecolor="black", linewidth=1.4, hatch="//", label="First Author (Lead / Student)")
    b2 = ax2.bar(x + w / 2, last_vals, width=w, color=PALETTE["blue_main"], edgecolor="black", linewidth=1.4, label="Last Author (Senior / PI)")

    for bar, val, is_pct in zip(b1, first_vals, [False, False, True]):
        lbl = f"{val * 10:.1f}%" if is_pct else f"{val:.2f}"
        ax2.text(bar.get_x() + bar.get_width() / 2, val + 0.09, lbl, ha="center", va="bottom", fontsize=9.2, fontweight="bold")
    for bar, val, is_pct in zip(b2, last_vals, [False, False, True]):
        lbl = f"{val * 10:.1f}%" if is_pct else f"{val:.2f}"
        ax2.text(bar.get_x() + bar.get_width() / 2, val + 0.09, lbl, ha="center", va="bottom", fontsize=9.2, fontweight="bold")

    ax2.set_xticks(x)
    ax2.set_xticklabels(metrics, fontsize=9.8)
    ax2.set_ylabel("Metric Value")
    ax2.set_ylim(0, 5.75)
    ax2.set_title("(b) First-Author vs. Last-Author (PI) Dynamics", pad=10)
    ax2.legend(loc="upper left", frameon=False, fontsize=9.2)

    # Clean callout box above bars in upper-right headroom
    ax2.text(
        0.98, 0.97,
        f"2015–17 First-Only (N={int(cohort_row['pct_multi_venue']):,}):\n"
        f"• {cohort_row['mean_papers']:.1f}% active in 2022–25\n"
        f"• {cohort_row['p95_unique_venues']:.1f}% of active → Last-Author (PI)",
        transform=ax2.transAxes, ha="right", va="top", fontsize=8.3,
        bbox=dict(boxstyle="round,pad=0.32", facecolor="#F4F6F9", edgecolor="#CCCCCC", linewidth=1.0)
    )
    clean_axes(ax2, grid_axis="y")

    fig.suptitle(
        "Co-Authorship Team Scaling & Academic Role Dynamics in DBLP (2015–2025)",
        fontsize=14, fontweight="bold", y=1.02
    )
    out_base = os.path.join(out_dir, "11a_team_size_and_author_roles")
    paths = save_figure(fig, out_base, dpi=300, pad=1.2)
    plt.close(fig)
    return paths


def plot_lotka_gini_retention(
    lotka_df: pd.DataFrame,
    venue_sci_df: pd.DataFrame,
    alpha: float,
    out_dir: str,
) -> tuple[str, str]:
    """2-panel figure: Lotka's Law log-log plot + Venue Gini vs Retention scatter."""
    apply_publication_style(base_font_size=11.5, axes_linewidth=2.0)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15, 5.5))

    # Panel A: Lotka's Law log-log
    sub = lotka_df[lotka_df["papers_k"] <= 200]
    ax1.scatter(sub["papers_k"], sub["num_authors"], color=PALETTE["blue_main"], alpha=0.75, s=28, label="Observed DBLP Authors")

    # Fitted power-law line on k=1..50
    k_line = np.logspace(0, np.log10(150), 100)
    c0 = lotka_df.loc[lotka_df["papers_k"] == 1, "num_authors"].iloc[0]
    ax1.plot(k_line, c0 * (k_line ** (-alpha)), color=PALETTE["red_strong"], linestyle="--", linewidth=2.2,
             label=f"Power-Law Fit ($\\alpha = {alpha:.2f}$)")
    ax1.plot(k_line, c0 * (k_line ** (-2.0)), color=PALETTE["neutral"], linestyle=":", linewidth=2.0,
             label="Classic Lotka ($\\alpha = 2.00$)")

    ax1.set_xscale("log")
    ax1.set_yscale("log")
    ax1.set_xlabel("Number of Papers Published per Author ($k$)")
    ax1.set_ylabel("Number of Authors (Log Scale)")
    ax1.set_title("(a) Lotka's Law of Author Productivity (N = 1.82M Authors)", pad=10)
    ax1.legend(loc="upper right", frameon=False, fontsize=9.5)
    clean_axes(ax1, grid_axis="both")

    # Panel B: Gini vs Retention Rate across Top 15 Conferences
    x = venue_sci_df["retention_2plus_yrs_pct"]
    y = venue_sci_df["gini_coefficient"]
    sizes = (venue_sci_df["unique_authors"] / venue_sci_df["unique_authors"].max()) * 320 + 60

    sc = ax2.scatter(
        x, y, s=sizes, c=venue_sci_df["top1pct_author_share_pct"],
        cmap="YlGnBu", edgecolors="black", linewidth=1.2, alpha=0.9
    )
    offsets = {
        "CVPR": (6, 4),
        "CDC": (6, -11),
        "IGARSS": (6, 4),
        "NeurIPS": (7, 4),
        "GLOBECOM": (6, 4),
        "ICASSP": (6, -11),
        "ICC": (-24, 5),
        "ICRA": (6, 4),
        "ICML": (6, -10),
        "AAAI": (6, 6),
        "IROS": (-30, 3),
        "ICLR": (6, -12),
        "EMBC": (7, -3),
        "IECON": (6, 5),
        "IJCNN": (6, 4),
    }
    for _, row in venue_sci_df.iterrows():
        dx, dy = offsets.get(row["venue"], (5, 4))
        ax2.annotate(
            row["venue"],
            xy=(row["retention_2plus_yrs_pct"], row["gini_coefficient"]),
            xytext=(dx, dy), textcoords="offset points",
            fontsize=8.8, fontweight="bold" if row["venue"] in ("NeurIPS", "CDC", "CVPR", "EMBC") else "normal"
        )

    cbar = fig.colorbar(sc, ax=ax2, fraction=0.04, pad=0.02)
    cbar.set_label("Top 1% Authors' Share of Papers (%)", fontsize=9.2, fontweight="bold")
    ax2.set_xlim(16.8, 39.2)
    ax2.set_ylim(0.285, 0.525)
    ax2.set_xlabel("Multi-Year Author Retention Rate (% Returning $\\geq 2$ Years)")
    ax2.set_ylabel("Publication Inequality (Gini Coefficient)")
    ax2.set_title("(b) Community Retention vs. Inequality Across Top 15 Venues", pad=10)
    clean_axes(ax2, grid_axis="both")

    fig.suptitle(
        "Scientometrics of DBLP: Productivity Power Law, Inequality & Community Retention",
        fontsize=14, fontweight="bold", y=1.02
    )
    out_base = os.path.join(out_dir, "11b_lotka_gini_retention")
    paths = save_figure(fig, out_base, dpi=300, pad=1.2)
    plt.close(fig)
    return paths


def main():
    parser = argparse.ArgumentParser(description="Co-authorship & Scientometrics Analysis on DBLP 2015-2025.")
    parser.add_argument("--input", default="data/processed/dblp_2015_2025_clean.parquet")
    parser.add_argument("--tables-dir", default="tables")
    parser.add_argument("--figures-dir", default="outputs/figures")
    args = parser.parse_args()

    os.makedirs(args.tables_dir, exist_ok=True)
    os.makedirs(args.figures_dir, exist_ok=True)

    df = pd.read_parquet(args.input, columns=["authors", "year", "venue"])

    print("[1/3] Computing team size evolution ...")
    team_df = run_team_size_evolution(df)
    team_df.to_csv(os.path.join(args.tables_dir, "sci_team_size_evolution.csv"), index=False)
    print(team_df[team_df["year"].isin([2015, 2020, 2025])].pivot(index="group", columns="year", values="mean_authors").to_string())

    print("\n[2/3] Computing first-author vs last-author dynamics ...")
    roles_df = run_first_vs_last_author(df)
    roles_df.to_csv(os.path.join(args.tables_dir, "sci_first_vs_last_author.csv"), index=False)
    print(roles_df.to_string(index=False))

    print("\n[3/3] Computing Lotka's Law & per-venue Gini/Retention ...")
    lotka_df, venue_sci_df, alpha = run_lotka_and_venue_scientometrics(df)
    lotka_df.to_csv(os.path.join(args.tables_dir, "sci_lotka_distribution.csv"), index=False)
    venue_sci_df.to_csv(os.path.join(args.tables_dir, "sci_venue_gini_retention.csv"), index=False)
    print(f"Lotka's Law fitted exponent alpha = {alpha:.3f} (1-paper authors: {lotka_df.loc[0, 'share_pct']:.2f}%)")
    print(venue_sci_df.to_string(index=False))

    p1 = plot_team_and_roles(team_df, roles_df, args.figures_dir)
    p2 = plot_lotka_gini_retention(lotka_df, venue_sci_df, alpha, args.figures_dir)
    print("\nSaved figures:", p1, p2)


if __name__ == "__main__":
    main()
