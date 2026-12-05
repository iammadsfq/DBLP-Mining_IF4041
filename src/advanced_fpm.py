"""Advanced Pattern Mining & 2D CS Venue Landscape Map.

Builds directly on data/processed/tx_author_based.parquet (1.82M transactions) and
tables/task5_association_rules_01pct.csv (730 rules):
1. Null-Invariant Interestingness Measures: Kulczynski, Imbalance Ratio (IR), All-Confidence, Conviction.
2. Closed & Maximal Frequent Itemsets (FPMax) compression analysis at min_support=0.1%.
3. Negative Association Rules (Mutually Exclusive Subfield Silos) on Top 50 conferences.
4. Venue Embeddings (PPMI + TruncatedSVD + t-SNE) 2D CS Landscape Map + Next-Venue Recommender.
"""

import argparse
import os
from collections import Counter

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from mlxtend.frequent_patterns import fpmax
from scipy.sparse import csr_matrix
from sklearn.cluster import KMeans
from sklearn.decomposition import TruncatedSVD
from sklearn.manifold import TSNE
from sklearn.metrics.pairwise import cosine_similarity

from src.plotting import PALETTE, apply_publication_style, clean_axes, save_figure


def _build_sparse_matrix(tx_df: pd.DataFrame, min_count: int) -> tuple[csr_matrix, list[str], int]:
    """Build exact lossless sparse binary matrix for items with count >= min_count."""
    items_col = tx_df["venues"].tolist()
    n_tx = len(items_col)
    counts = Counter()
    for basket in items_col:
        counts.update(basket)

    kept_items = sorted([it for it, c in counts.items() if c >= min_count], key=lambda x: -counts[x])
    item_to_col = {it: idx for idx, it in enumerate(kept_items)}

    rows = []
    cols = []
    for r_idx, basket in enumerate(items_col):
        for it in basket:
            c_idx = item_to_col.get(it)
            if c_idx is not None:
                rows.append(r_idx)
                cols.append(c_idx)

    data = np.ones(len(rows), dtype=np.int8)
    mat = csr_matrix((data, (rows, cols)), shape=(n_tx, len(kept_items)), dtype=bool)
    return mat, kept_items, n_tx


def run_null_invariant_metrics(rules_path: str) -> pd.DataFrame:
    """Enrich Task 5 rules (min_sup=0.1%) with Kulczynski, Imbalance Ratio, All-Conf, Conviction."""
    rules = pd.read_csv(rules_path)
    sup_a = rules["antecedent_support"].to_numpy()
    sup_b = rules["consequent_support"].to_numpy()
    sup_ab = rules["support"].to_numpy()

    conf_a_to_b = sup_ab / sup_a
    conf_b_to_a = sup_ab / sup_b

    kulc = 0.5 * (conf_a_to_b + conf_b_to_a)
    denom_ir = sup_a + sup_b - sup_ab
    ir = np.abs(sup_a - sup_b) / np.where(denom_ir > 0, denom_ir, 1e-12)
    all_conf = sup_ab / np.maximum(sup_a, sup_b)
    conviction = (1.0 - sup_b) / np.where(1.0 - conf_a_to_b > 1e-12, 1.0 - conf_a_to_b, 1e-12)

    rules["conf_reverse"] = np.round(conf_b_to_a, 4)
    rules["kulczynski"] = np.round(kulc, 4)
    rules["imbalance_ratio"] = np.round(ir, 4)
    rules["all_confidence"] = np.round(all_conf, 4)
    rules["conviction"] = np.round(conviction, 3)

    return rules.sort_values("kulczynski", ascending=False).reset_index(drop=True)


def run_closed_maximal_compression(
    mat: csr_matrix,
    kept_items: list[str],
    freq_itemsets_path: str,
    min_support: float = 0.001,
) -> pd.DataFrame:
    """Compute Frequent -> Closed -> Maximal itemset compression at min_support=0.1%."""
    freq_df = pd.read_csv(freq_itemsets_path)
    # Parse itemsets stored as comma-separated strings
    itemset_list = []
    for _, row in freq_df.iterrows():
        its = frozenset(s.strip() for s in str(row["itemset"]).split(","))
        itemset_list.append((its, float(row["support"])))

    # Exact closed itemsets: no strict superset has the exact same support
    by_len = {}
    for its, sup in itemset_list:
        by_len.setdefault(len(its), []).append((its, sup))

    max_len = max(by_len.keys())
    closed_count = 0
    for k in range(1, max_len + 1):
        supersets_k = by_len.get(k + 1, [])
        for its, sup in by_len.get(k, []):
            is_closed = True
            for sup_its, sup_val in supersets_k:
                if its.issubset(sup_its) and abs(sup_val - sup) < 1e-12:
                    is_closed = False
                    break
            if is_closed:
                closed_count += 1

    # Maximal itemsets via mlxtend.fpmax
    sparse_df = pd.DataFrame.sparse.from_spmatrix(mat, columns=kept_items)
    max_df = fpmax(sparse_df, min_support=min_support, use_colnames=True)
    maximal_count = int(len(max_df))
    total_freq = int(len(freq_df))

    summary = pd.DataFrame([
        {
            "representation": "All Frequent Itemsets",
            "count": total_freq,
            "retention_pct": 100.0,
            "reduction_pct": 0.0,
        },
        {
            "representation": "Closed Frequent Itemsets",
            "count": closed_count,
            "retention_pct": round(closed_count / total_freq * 100.0, 2),
            "reduction_pct": round((1.0 - closed_count / total_freq) * 100.0, 2),
        },
        {
            "representation": "Maximal Frequent Itemsets (FPMax)",
            "count": maximal_count,
            "retention_pct": round(maximal_count / total_freq * 100.0, 2),
            "reduction_pct": round((1.0 - maximal_count / total_freq) * 100.0, 2),
        },
    ])
    return summary


def run_negative_rules_and_venue_embeddings(
    mat_top: csr_matrix,
    top_items: list[str],
    n_tx: int,
    n_neg_venues: int = 50,
    n_emb_venues: int = 80,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Find strongest mutually exclusive conference silos and build 2D PPMI-SVD venue map + recommender."""
    # Restrict to top 80 venues (mat_top is already sorted descending by author count)
    n_use = min(n_emb_venues, len(top_items))
    M = mat_top[:, :n_use].astype(np.float64)
    venues = top_items[:n_use]

    # Exact co-occurrence matrix C = M^T @ M (n_use x n_use)
    C = (M.T @ M).toarray()
    diag = np.diag(C)  # individual author counts per venue

    # 1) Negative Association Rules (Subfield Silos) among top 50 venues
    n_silo = min(n_neg_venues, n_use)
    neg_rows = []
    for i in range(n_silo):
        for j in range(i + 1, n_silo):
            c_i = diag[i]
            c_j = diag[j]
            c_ij = C[i, j]
            expected = (c_i * c_j) / n_tx
            if expected < 150:  # ensure statistically meaningful baseline
                continue
            lift = c_ij / expected if expected > 0 else 0.0
            if lift < 0.25:  # strong mutual exclusion (less than 1/4 of random chance)
                # Phi correlation coefficient
                p_i = c_i / n_tx
                p_j = c_j / n_tx
                p_ij = c_ij / n_tx
                phi = (p_ij - p_i * p_j) / np.sqrt(p_i * (1 - p_i) * p_j * (1 - p_j))
                neg_rows.append({
                    "venue_a": venues[i],
                    "venue_b": venues[j],
                    "pair": f"{venues[i]} vs {venues[j]}",
                    "authors_a": int(c_i),
                    "authors_b": int(c_j),
                    "observed_both": int(c_ij),
                    "expected_both": round(expected, 1),
                    "lift": round(lift, 4),
                    "phi": round(phi, 5),
                })
    neg_df = pd.DataFrame(neg_rows).sort_values(["lift", "expected_both"], ascending=[True, False]).reset_index(drop=True)

    # 2) PPMI + TruncatedSVD (Item2Vec matrix factorization) + Clustering + t-SNE 2D Map
    # PPMI(i, j) = max(0, log2((C_ij * N) / (C_i * C_j)))
    expected_mat = np.outer(diag, diag) / n_tx
    with np.errstate(divide="ignore", invalid="ignore"):
        pmi = np.log2(np.where(C > 0, C / np.maximum(expected_mat, 1e-9), 1e-12))
    ppmi = np.maximum(0.0, pmi)
    np.fill_diagonal(ppmi, 0.0)

    svd = TruncatedSVD(n_components=16, random_state=42)
    emb_16d = svd.fit_transform(ppmi)
    # L2 normalize for cosine similarity
    norms = np.linalg.norm(emb_16d, axis=1, keepdims=True)
    emb_norm = emb_16d / np.maximum(norms, 1e-9)

    # Cluster into 6 balanced CS subfield communities
    clustering = KMeans(n_clusters=6, random_state=42, n_init=20)
    cluster_ids = clustering.fit_predict(emb_norm)

    # 2D projection via t-SNE
    tsne = TSNE(n_components=2, perplexity=12, random_state=42, init="pca", learning_rate="auto")
    coords_2d = tsne.fit_transform(emb_norm)

    emb_df = pd.DataFrame({
        "venue": venues,
        "unique_authors": diag.astype(int),
        "cluster_id": cluster_ids.astype(int),
        "x": np.round(coords_2d[:, 0], 4),
        "y": np.round(coords_2d[:, 1], 4),
    })

    # Auto-label clusters by their top 2 venues
    cluster_labels = {}
    for cid, grp in emb_df.groupby("cluster_id"):
        top_names = grp.sort_values("unique_authors", ascending=False)["venue"].head(3).tolist()
        cluster_labels[cid] = " / ".join(top_names[:2])
    emb_df["cluster_label"] = emb_df["cluster_id"].map(cluster_labels)

    # 3) Next-Venue Recommender examples (cosine similarity of query centroid in 16D embedding space)
    venue_to_idx = {v: i for i, v in enumerate(venues)}
    profiles = [
        ("ML + Vision Researcher", ["NeurIPS", "CVPR"]),
        ("NLP + ML Researcher", ["ACL (1)", "EMNLP"]),
        ("Robotics Engineer", ["ICRA", "IROS"]),
        ("Telecom / Networking", ["ICC", "GLOBECOM"]),
        ("HCI & Web Researcher", ["CHI", "WWW"]),
        ("Control & Power Systems", ["CDC", "ACC"]),
    ]
    rec_rows = []
    for prof_name, seed_vs in profiles:
        valid_seeds = [v for v in seed_vs if v in venue_to_idx]
        if not valid_seeds:
            continue
        centroid = np.mean([emb_norm[venue_to_idx[v]] for v in valid_seeds], axis=0, keepdims=True)
        sims = cosine_similarity(centroid, emb_norm)[0]
        ranked = np.argsort(-sims)
        recs = []
        for r_i in ranked:
            v_cand = venues[r_i]
            if v_cand not in valid_seeds:
                recs.append((v_cand, float(sims[r_i])))
            if len(recs) == 3:
                break
        rec_rows.append({
            "profile": prof_name,
            "seed_venues": ", ".join(valid_seeds),
            "rec_1": f"{recs[0][0]} ({recs[0][1]:.2f})",
            "rec_2": f"{recs[1][0]} ({recs[1][1]:.2f})",
            "rec_3": f"{recs[2][0]} ({recs[2][1]:.2f})",
        })
    rec_df = pd.DataFrame(rec_rows)

    return neg_df, emb_df, rec_df


def plot_null_invariant_and_compression(
    rules_df: pd.DataFrame,
    comp_df: pd.DataFrame,
    neg_df: pd.DataFrame,
    out_dir: str,
) -> tuple[str, str]:
    """2-panel figure: Lift vs Kulczynski/IR scatter + FPMax Compression & Negative Silos."""
    apply_publication_style(base_font_size=11.5, axes_linewidth=2.0)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15.5, 5.6), gridspec_kw={"width_ratios": [1.15, 1.0]})

    # Panel A: Lift vs Kulczynski colored by Imbalance Ratio (IR)
    sc = ax1.scatter(
        rules_df["kulczynski"], rules_df["lift"],
        c=rules_df["imbalance_ratio"], cmap="RdYlBu_r",
        s=34, alpha=0.82, edgecolors="black", linewidth=0.5, vmin=0, vmax=1
    )
    cbar = fig.colorbar(sc, ax=ax1, fraction=0.04, pad=0.02)
    cbar.set_label("Imbalance Ratio (IR: 0 = Symmetric, 1 = Skewed)", fontsize=9.2, fontweight="bold")

    # Annotate top Kulczynski symmetric rule & top Lift rule
    top_kulc = rules_df.iloc[0]
    top_lift = rules_df.sort_values("lift", ascending=False).iloc[0]
    ax1.annotate(
        f"Highest Kulc ({top_kulc['kulczynski']:.2f}, IR={top_kulc['imbalance_ratio']:.2f}):\n{top_kulc['antecedents']} → {top_kulc['consequents']}",
        xy=(top_kulc["kulczynski"], top_kulc["lift"]),
        xytext=(0.30, 0.72), textcoords="axes fraction",
        fontsize=8.3, fontweight="bold",
        arrowprops=dict(arrowstyle="->", color="#222222", lw=1.2),
        bbox=dict(boxstyle="round,pad=0.3", facecolor="#EEF4FB", edgecolor=PALETTE["blue_main"])
    )
    ax1.annotate(
        f"Highest Lift ({top_lift['lift']:.1f}×, IR={top_lift['imbalance_ratio']:.2f}):\n{top_lift['antecedents']} → {top_lift['consequents']}",
        xy=(top_lift["kulczynski"], top_lift["lift"]),
        xytext=(0.04, 0.90), textcoords="axes fraction",
        fontsize=8.1, fontweight="bold",
        arrowprops=dict(arrowstyle="->", color=PALETTE["red_strong"], lw=1.2),
        bbox=dict(boxstyle="round,pad=0.3", facecolor="#FDF2F2", edgecolor=PALETTE["red_strong"])
    )

    ax1.set_xlabel("Kulczynski Measure (Null-Invariant Symmetry)")
    ax1.set_ylabel("Lift")
    ax1.set_title("(a) Critical Evaluation: Lift vs. Kulczynski & IR (730 Rules)", pad=10)
    clean_axes(ax1, grid_axis="both")

    # Panel B: Top 8 Mutually Exclusive Subfield Silos (Negative Association Rules)
    # Deduplicate similar venue families for visual variety
    top_neg = neg_df.head(8).iloc[::-1]
    y_pos = np.arange(len(top_neg))
    bars = ax2.barh(
        y_pos, top_neg["lift"],
        color=PALETTE["red_strong"], edgecolor="black", linewidth=1.4, hatch="//", height=0.68
    )
    for bar, (_, row) in zip(bars, top_neg.iterrows()):
        w = bar.get_width()
        ax2.text(
            w + 0.002, bar.get_y() + bar.get_height() / 2,
            f"Lift={row['lift']:.3f} ({row['observed_both']} obs vs {row['expected_both']:.0f} exp)",
            va="center", ha="left", fontsize=8.5, fontweight="bold", color="#111111"
        )
    ax2.set_yticks(y_pos)
    ax2.set_yticklabels(top_neg["pair"], fontsize=9.2)
    ax2.set_xlabel("Lift (<< 1.0 = Strong Mutual Exclusion / Silo)")
    ax2.set_xlim(0, max(0.54, top_neg["lift"].max() * 3.0))
    ax2.set_title("(b) Negative Association Rules: Strongest CS Subfield Silos", pad=10)

    # Compact compression callout box inside upper-right (shortest bars)
    c_freq = int(comp_df.loc[0, "count"])
    c_closed = int(comp_df.loc[1, "count"])
    c_max = int(comp_df.loc[2, "count"])
    ax2.text(
        0.97, 0.96,
        f"Itemset Compression (0.1%):\nAll Frequent: {c_freq:,} (100%)\nClosed: {c_closed:,} ({comp_df.loc[1, 'retention_pct']:.1f}%)\nMaximal (FPMax): {c_max:,} ({comp_df.loc[2, 'retention_pct']:.1f}%)",
        transform=ax2.transAxes, ha="right", va="top", fontsize=8.4,
        bbox=dict(boxstyle="round,pad=0.35", facecolor="#F4F6F9", edgecolor="#888888", linewidth=1.0)
    )
    clean_axes(ax2, grid_axis="x")

    fig.suptitle(
        "Advanced Pattern Mining: Null-Invariant Metrics, FPMax Compression & Negative Silos",
        fontsize=14, fontweight="bold", y=1.02
    )
    out_base = os.path.join(out_dir, "12a_null_invariant_and_compression")
    paths = save_figure(fig, out_base, dpi=300, pad=1.2)
    plt.close(fig)
    return paths


def plot_venue_landscape_2d(emb_df: pd.DataFrame, out_dir: str) -> tuple[str, str]:
    """Full-width 2D CS Venue Landscape Map (PPMI + TruncatedSVD + t-SNE)."""
    apply_publication_style(base_font_size=11.5, axes_linewidth=2.0)

    cluster_colors = [
        PALETTE["blue_main"],
        PALETTE["red_strong"],
        PALETTE["teal"],
        PALETTE["violet"],
        PALETTE["green_3"],
        "#D97706",
        "#4B5563",
    ]

    fig, ax = plt.subplots(figsize=(14.5, 7.5))

    for idx, (cid, grp) in enumerate(emb_df.groupby("cluster_id")):
        color = cluster_colors[idx % len(cluster_colors)]
        lbl = grp["cluster_label"].iloc[0]
        sizes = (grp["unique_authors"] / emb_df["unique_authors"].max()) * 420 + 55
        ax.scatter(
            grp["x"], grp["y"], s=sizes, c=color, alpha=0.85,
            edgecolors="black", linewidth=1.0, label=f"Cluster {cid + 1}: {lbl}"
        )

    # Label top 45 venues by author count so map is dense yet readable
    top_label = emb_df.sort_values("unique_authors", ascending=False).head(48)
    for _, row in top_label.iterrows():
        is_major = row["unique_authors"] >= 18000
        ax.annotate(
            row["venue"],
            xy=(row["x"], row["y"]),
            xytext=(4, 3), textcoords="offset points",
            fontsize=8.6 if is_major else 7.6,
            fontweight="bold" if is_major else "normal",
            color="#111111",
        )

    ax.set_xlabel("t-SNE Dimension 1 (from 16D PPMI–SVD Venue Embeddings)")
    ax.set_ylabel("t-SNE Dimension 2")
    ax.set_title(
        "2D Computer Science Conference Landscape (Top 80 DBLP Venues, Size by Unique Authors)",
        pad=12, fontsize=13.5, fontweight="bold"
    )
    ax.legend(loc="upper left", bbox_to_anchor=(1.01, 1.0), frameon=False, fontsize=9.2, title="Discovered Subfield Clusters", title_fontsize=9.8)
    clean_axes(ax, grid_axis="both")

    out_base = os.path.join(out_dir, "12b_venue_landscape_2d_map")
    paths = save_figure(fig, out_base, dpi=300, pad=1.2)
    plt.close(fig)
    return paths


def main():
    parser = argparse.ArgumentParser(description="Advanced FPM & 2D CS Venue Landscape Map.")
    parser.add_argument("--tx", default="data/processed/tx_author_based.parquet")
    parser.add_argument("--rules", default="tables/task5_association_rules_01pct.csv")
    parser.add_argument("--itemsets", default="tables/task4_frequent_itemsets_01pct.csv")
    parser.add_argument("--tables-dir", default="tables")
    parser.add_argument("--figures-dir", default="outputs/figures")
    args = parser.parse_args()

    os.makedirs(args.tables_dir, exist_ok=True)
    os.makedirs(args.figures_dir, exist_ok=True)

    print("[1/4] Computing Null-Invariant metrics (Kulczynski, IR, All-Conf, Conviction) ...")
    ni_rules = run_null_invariant_metrics(args.rules)
    ni_rules.to_csv(os.path.join(args.tables_dir, "adv_null_invariant_rules.csv"), index=False)
    print("Top 10 Rules by Kulczynski:")
    print(ni_rules[["antecedents", "consequents", "support", "confidence", "lift", "kulczynski", "imbalance_ratio"]].head(10).to_string(index=False))

    print("\n[2/4] Loading Author-Based transactions & building sparse matrix ...")
    tx_df = pd.read_parquet(args.tx)
    n_tx = len(tx_df)
    min_count_01 = int(np.ceil(0.001 * n_tx))
    mat, kept_items, _ = _build_sparse_matrix(tx_df, min_count=min_count_01)
    print(f"Sparse matrix shape: {mat.shape} (min_count={min_count_01:,})")

    print("\n[3/4] Computing Closed & Maximal (FPMax) compression ...")
    comp_df = run_closed_maximal_compression(mat, kept_items, args.itemsets, min_support=0.001)
    comp_df.to_csv(os.path.join(args.tables_dir, "adv_closed_maximal_summary.csv"), index=False)
    print(comp_df.to_string(index=False))

    print("\n[4/4] Computing Negative Association Rules & 2D PPMI-SVD Venue Map ...")
    neg_df, emb_df, rec_df = run_negative_rules_and_venue_embeddings(mat, kept_items, n_tx)
    neg_df.to_csv(os.path.join(args.tables_dir, "adv_negative_rules.csv"), index=False)
    emb_df.to_csv(os.path.join(args.tables_dir, "adv_venue_embeddings_2d.csv"), index=False)
    rec_df.to_csv(os.path.join(args.tables_dir, "adv_venue_recommendations.csv"), index=False)

    print("\nTop 10 Strongest Negative Association Rules (Subfield Silos):")
    print(neg_df[["pair", "observed_both", "expected_both", "lift", "phi"]].head(10).to_string(index=False))
    print("\nSample Next-Venue Recommendations (16D PPMI-SVD Cosine):")
    print(rec_df.to_string(index=False))

    p1 = plot_null_invariant_and_compression(ni_rules, comp_df, neg_df, args.figures_dir)
    p2 = plot_venue_landscape_2d(emb_df, args.figures_dir)
    print("\nSaved figures:", p1, p2)


if __name__ == "__main__":
    main()
