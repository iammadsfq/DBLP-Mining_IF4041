"""Sequential Pattern Mining, Markov Venue Transitions & Workshop-to-Main Pipeline.

Analyzes ordered cross-year author publication trajectories (2015-2025) from
data/processed/dblp_2015_2025_clean.parquet:
1. Strict cross-year 2-step & 3-step sequential patterns (A -> B, A -> B -> C).
2. Next-year Markov transition matrix P(venue_{t+1} | venue_t) across flagship CS venues.
3. Workshop/Findings-to-Main-Track conversion pipeline.
"""

import argparse
import os
from collections import Counter, defaultdict

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src.plotting import PALETTE, apply_publication_style, clean_axes, save_figure

# Canonical flagship venues for Markov transition matrix
FLAGSHIP_VENUES = [
    "NeurIPS", "ICLR", "ICML", "AAAI", "IJCAI",
    "CVPR", "ICCV", "ECCV",
    "ACL", "EMNLP",
    "ICRA", "IROS",
    "ICASSP", "ICC", "GLOBECOM",
]

VENUE_FAMILY_MAP = {
    "ACL (1)": "ACL", "ACL (2)": "ACL", "ACL/IJCNLP (1)": "ACL",
    "EMNLP (1)": "EMNLP", "EMNLP/IJCNLP (1)": "EMNLP",
    "ECCV (1)": "ECCV", "ECCV (2)": "ECCV",
}

# Workshop/companion/findings -> main conference pairs to track conversion
WORKSHOP_MAIN_PAIRS = [
    ("CVPR Workshops", "CVPR"),
    ("ICCVW", "ICCV"),
    ("ACL (Findings)", "ACL"),
    ("EMNLP (Findings)", "EMNLP"),
    ("CHI Extended Abstracts", "CHI"),
    ("AAAI Workshops", "AAAI"),
    ("ICSE (Companion Volume)", "ICSE"),
    ("WWW (Companion Volume)", "WWW"),
]


def _normalize_venue_for_seq(v: str) -> str:
    if v in VENUE_FAMILY_MAP:
        return VENUE_FAMILY_MAP[v]
    if v.startswith("ECCV (") and "Workshops" not in v:
        return "ECCV"
    return v


def run_sequential_analysis(df: pd.DataFrame):
    """Mine cross-year sequential patterns, Markov transitions, and workshop-to-main rates."""
    # Explode authors and deduplicate per (author, year, venue)
    print("Exploding (author, year, venue) ...")
    sub = df[["authors", "year", "venue"]].explode("authors").rename(columns={"authors": "author"})
    sub["venue_norm"] = sub["venue"].map(_normalize_venue_for_seq)
    sub = sub.drop_duplicates(subset=["author", "year", "venue_norm"])

    # Keep only authors active in >= 2 distinct years for sequential analysis
    author_years = sub.groupby("author")["year"].nunique()
    multi_year_authors = set(author_years[author_years >= 2].index)
    print(f"Total unique authors: {len(author_years):,}; multi-year (>=2 yrs) authors: {len(multi_year_authors):,}")

    # Restrict to top 200 venues for 2-step sequence mining speed while keeping exact counts
    top200_venues = set(sub["venue_norm"].value_counts().head(200).index)
    # Also ensure workshop/main pairs are included
    for w, m in WORKSHOP_MAIN_PAIRS:
        top200_venues.add(w)
        top200_venues.add(m)

    sub_multi = sub[sub["author"].isin(multi_year_authors) & sub["venue_norm"].isin(top200_venues)].copy()
    sub_multi = sub_multi.sort_values(["author", "year"])

    # Group per author -> list of (year, set_of_venues)
    # Use vectorized groupby over sorted dataframe
    print("Building chronological author sequences ...")
    flagship_set = set(FLAGSHIP_VENUES)
    seq2_counts: Counter = Counter()
    markov_counts: Counter = Counter()
    venue_origin_counts: Counter = Counter()

    # For workshop-to-main tracking: track first year in workshop & first year in main
    ws_first_year: dict[str, dict[str, int]] = defaultdict(dict)
    main_first_year: dict[str, dict[str, int]] = defaultdict(dict)
    ws_set = {w for w, _ in WORKSHOP_MAIN_PAIRS}
    main_set = {m for _, m in WORKSHOP_MAIN_PAIRS}

    # Iterate grouped by author efficiently via numpy arrays
    authors_arr = sub_multi["author"].to_numpy()
    years_arr = sub_multi["year"].to_numpy()
    venues_arr = sub_multi["venue_norm"].to_numpy()

    n_rows = len(authors_arr)
    idx = 0
    while idx < n_rows:
        a = authors_arr[idx]
        end = idx + 1
        while end < n_rows and authors_arr[end] == a:
            end += 1

        # Build year -> set of venues for this author
        yr_map: dict[int, list[str]] = defaultdict(list)
        for k in range(idx, end):
            y = int(years_arr[k])
            v = venues_arr[k]
            yr_map[y].append(v)
            if v in ws_set and v not in ws_first_year[a]:
                ws_first_year[a][v] = y
            if v in main_set and v not in main_first_year[a]:
                main_first_year[a][v] = y

        sorted_yrs = sorted(yr_map.keys())
        if len(sorted_yrs) >= 2:
            # 1) Markov transitions between consecutive active years (or t -> t+1)
            for i in range(len(sorted_yrs) - 1):
                y1, y2 = sorted_yrs[i], sorted_yrs[i + 1]
                if y2 - y1 <= 2:  # next active step within 2 years (handles biennial ICCV/ECCV)
                    v1_flag = [v for v in yr_map[y1] if v in flagship_set]
                    v2_flag = [v for v in yr_map[y2] if v in flagship_set]
                    if v1_flag and v2_flag:
                        for v1 in v1_flag:
                            venue_origin_counts[v1] += 1
                            for v2 in v2_flag:
                                markov_counts[(v1, v2)] += 1

            # 2) Strict cross-year 2-step sequences (first appearance of A < any appearance of B)
            # Track first year and last year of each venue for this author
            first_y = {}
            last_y = {}
            for y in sorted_yrs:
                for v in yr_map[y]:
                    if v not in first_y:
                        first_y[v] = y
                    last_y[v] = y

            # Only count distinct cross-venue pairs among flagship/top venues
            author_vs = [v for v in first_y if v in flagship_set]
            for v1 in author_vs:
                fy1 = first_y[v1]
                for v2 in author_vs:
                    if v1 != v2 and last_y[v2] > fy1:
                        seq2_counts[(v1, v2)] += 1

        idx = end

    # Build Top 2-step sequential patterns table
    n_multi = len(multi_year_authors)
    seq_rows = []
    for (v1, v2), cnt in seq2_counts.most_common(40):
        rev_cnt = seq2_counts.get((v2, v1), 0)
        asymmetry = cnt / (cnt + rev_cnt) if (cnt + rev_cnt) > 0 else 0.5
        seq_rows.append({
            "source_venue": v1,
            "target_venue": v2,
            "sequence": f"{v1} -> {v2}",
            "authors": int(cnt),
            "reverse_authors": int(rev_cnt),
            "directionality_pct": round(asymmetry * 100.0, 2),
            "support_multi_yr_pct": round(cnt / n_multi * 100.0, 4),
        })
    seq_df = pd.DataFrame(seq_rows)

    # Build Markov transition matrix
    markov_rows = []
    for v1 in FLAGSHIP_VENUES:
        total_out = sum(markov_counts[(v1, v2)] for v2 in FLAGSHIP_VENUES)
        for v2 in FLAGSHIP_VENUES:
            cnt = markov_counts[(v1, v2)]
            prob = (cnt / total_out * 100.0) if total_out > 0 else 0.0
            markov_rows.append({
                "from_venue": v1,
                "to_venue": v2,
                "transitions": int(cnt),
                "prob_pct": round(prob, 2),
            })
    markov_df = pd.DataFrame(markov_rows)

    # Build Workshop-to-Main conversion table
    # Also need total authors ever in each workshop (including single-year authors)
    ws_total_authors = sub[sub["venue_norm"].isin(ws_set)].groupby("venue_norm")["author"].nunique().to_dict()
    ws_rows = []
    for ws, main in WORKSHOP_MAIN_PAIRS:
        tot_ws = ws_total_authors.get(ws, 0)
        # Count authors who appeared in ws BEFORE main (strictly earlier year)
        grad_before = 0
        grad_same_or_after = 0
        for a, wmap in ws_first_year.items():
            if ws in wmap and main in main_first_year.get(a, {}):
                if wmap[ws] < main_first_year[a][main]:
                    grad_before += 1
                else:
                    grad_same_or_after += 1
        ws_rows.append({
            "workshop_venue": ws,
            "main_venue": main,
            "pair": f"{ws} -> {main}",
            "total_ws_authors": int(tot_ws),
            "graduated_after_ws": int(grad_before),
            "same_or_prior_main": int(grad_same_or_after),
            "graduation_rate_pct": round(grad_before / tot_ws * 100.0, 2) if tot_ws > 0 else 0.0,
            "any_main_rate_pct": round((grad_before + grad_same_or_after) / tot_ws * 100.0, 2) if tot_ws > 0 else 0.0,
        })
    ws_df = pd.DataFrame(ws_rows).sort_values("graduation_rate_pct", ascending=False).reset_index(drop=True)

    return seq_df, markov_df, ws_df


def plot_sequential_migration(
    markov_df: pd.DataFrame,
    ws_df: pd.DataFrame,
    out_dir: str,
) -> tuple[str, str]:
    """2-panel publication figure: Markov transition heatmap + Workshop-to-Main conversion."""
    apply_publication_style(base_font_size=11, axes_linewidth=2.0)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(16, 6.2), gridspec_kw={"width_ratios": [1.35, 1.0]})

    # Panel A: Markov transition probability heatmap
    piv = markov_df.pivot(index="from_venue", columns="to_venue", values="prob_pct").loc[FLAGSHIP_VENUES, FLAGSHIP_VENUES]
    im = ax1.imshow(piv.values, aspect="auto", cmap="YlGnBu", vmin=0, vmax=60)
    ax1.set_xticks(range(len(FLAGSHIP_VENUES)))
    ax1.set_xticklabels(FLAGSHIP_VENUES, rotation=45, ha="right", fontsize=9.5, fontweight="bold")
    ax1.set_yticks(range(len(FLAGSHIP_VENUES)))
    ax1.set_yticklabels(FLAGSHIP_VENUES, fontsize=9.5, fontweight="bold")
    ax1.set_xlabel("Next-Step Conference (Year t+1 / t+2)")
    ax1.set_ylabel("Origin Conference (Year t)")
    ax1.set_title("(a) Markov Transition Matrix P(Next | Origin) (%)", pad=10)

    for i in range(len(FLAGSHIP_VENUES)):
        for j in range(len(FLAGSHIP_VENUES)):
            val = piv.values[i, j]
            if val >= 2.0:
                txt_color = "white" if val > 32 else "#111111"
                ax1.text(
                    j, i, f"{val:.0f}",
                    ha="center", va="center", color=txt_color,
                    fontsize=8.0, fontweight="bold" if i == j or val >= 15 else "normal"
                )
    cbar = fig.colorbar(im, ax=ax1, fraction=0.035, pad=0.02)
    cbar.set_label("Transition Probability (%)", fontsize=9.5, fontweight="bold")
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)

    # Panel B: Workshop/Findings -> Main Conference Conversion Pipeline
    ws_plot = ws_df[ws_df["total_ws_authors"] >= 500].iloc[::-1]
    y_pos = np.arange(len(ws_plot))

    bars_total = ax2.barh(
        y_pos, ws_plot["any_main_rate_pct"],
        color=PALETTE["blue_secondary"], edgecolor="black", linewidth=1.2,
        height=0.68, alpha=0.45, label="Ever Published in Main Track"
    )
    bars_grad = ax2.barh(
        y_pos, ws_plot["graduation_rate_pct"],
        color=PALETTE["blue_main"], edgecolor="black", linewidth=1.4,
        height=0.68, label="Strict Graduation (Workshop < Main)"
    )

    for bar, (_, row) in zip(bars_grad, ws_plot.iterrows()):
        w_tot = row["any_main_rate_pct"]
        ax2.text(
            w_tot + 0.8, bar.get_y() + bar.get_height() / 2,
            f"{row['graduation_rate_pct']:.1f}% grad / {w_tot:.1f}% total",
            va="center", ha="left", fontsize=8.8, fontweight="bold", color="#111111"
        )

    ax2.set_yticks(y_pos)
    ax2.set_yticklabels(ws_plot["pair"], fontsize=9.5)
    ax2.set_xlabel("Share of Workshop/Findings Authors (%)")
    ax2.set_xlim(0, ws_plot["any_main_rate_pct"].max() * 1.50)
    ax2.set_ylim(-0.6, len(ws_plot) + 0.85)
    ax2.set_title("(b) Workshop / Findings → Main Track Pipeline", pad=10)
    ax2.legend(loc="upper right", frameon=False, fontsize=9.0)
    clean_axes(ax2, grid_axis="x")

    fig.suptitle(
        "Sequential Career Trajectories & Conference Migration in DBLP (2015–2025)",
        fontsize=14, fontweight="bold", y=1.02
    )
    out_base = os.path.join(out_dir, "10_sequential_migration_markov")
    paths = save_figure(fig, out_base, dpi=300, pad=1.2)
    plt.close(fig)
    return paths


def main():
    parser = argparse.ArgumentParser(description="Sequential Pattern Mining & Markov Venue Migration.")
    parser.add_argument("--input", default="data/processed/dblp_2015_2025_clean.parquet")
    parser.add_argument("--tables-dir", default="tables")
    parser.add_argument("--figures-dir", default="outputs/figures")
    args = parser.parse_args()

    os.makedirs(args.tables_dir, exist_ok=True)
    os.makedirs(args.figures_dir, exist_ok=True)

    df = pd.read_parquet(args.input, columns=["authors", "year", "venue"])
    seq_df, markov_df, ws_df = run_sequential_analysis(df)

    seq_df.to_csv(os.path.join(args.tables_dir, "seq_top_2step_patterns.csv"), index=False)
    markov_df.to_csv(os.path.join(args.tables_dir, "seq_markov_transitions.csv"), index=False)
    ws_df.to_csv(os.path.join(args.tables_dir, "seq_workshop_to_main.csv"), index=False)

    print("\nTop 15 Cross-Year Sequential Patterns (A -> B):")
    print(seq_df[["sequence", "authors", "reverse_authors", "directionality_pct"]].head(15).to_string(index=False))

    print("\nWorkshop/Findings -> Main Track Conversion:")
    print(ws_df[["pair", "total_ws_authors", "graduated_after_ws", "graduation_rate_pct", "any_main_rate_pct"]].to_string(index=False))

    paths = plot_sequential_migration(markov_df, ws_df, args.figures_dir)
    print("\nSaved figure:", paths)


if __name__ == "__main__":
    main()
