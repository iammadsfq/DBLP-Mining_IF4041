"""Track C — RIKUB Cross-Tier Consortium Matchmaker & Bilateral Mobility ROI Map.

Directly serves two concrete Kemendikbudristek / Kemdiktisaintek programs using existing local data:
1. RIKUB Consortium Matchmaker: Identifies unconnected cross-tier / Java-NonJava Indonesian
   university pairs with high thematic TF-IDF cosine similarity (0 existing co-authored papers),
   helping form 2-5 university consortia required by RIKUB.
2. Global Bilateral Partner ROI Map: Ranks foreign partner countries by paper volume and
   Top-Quartile citation hit rate (2018-2023, T=2025) to guide WCP & bilateral mobility grants.
"""

import argparse
import json
import os
from collections import Counter, defaultdict

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from src.kemdiktisaintek import cite_pct
from src.plotting import PALETTE, apply_publication_style, clean_axes, save_figure

COUNTRY_NAMES = {
    "JP": "Japan", "MY": "Malaysia", "AU": "Australia", "GB": "UK", "US": "USA",
    "CN": "China", "SG": "Singapore", "TW": "Taiwan", "KR": "South Korea",
    "NL": "Netherlands", "DE": "Germany", "FR": "France", "IN": "India",
    "SA": "Saudi Arabia", "TH": "Thailand", "CA": "Canada", "IT": "Italy",
    "ES": "Spain", "PK": "Pakistan", "VN": "Vietnam", "PH": "Philippines",
    "HK": "Hong Kong", "CH": "Switzerland", "SE": "Sweden", "BR": "Brazil", "AT": "Austria",
}


def run_rikub_matchmaker(papers: pd.DataFrame, campus: pd.DataFrame, min_papers: int = 20) -> pd.DataFrame:
    """Find top unconnected cross-tier / Java-NonJava campus pairs with high thematic overlap."""
    # Build per-campus thematic bag of tokens (method + applied sectors + venue_key)
    campus_tokens: dict[str, list[str]] = defaultdict(list)
    campus_paper_counts: Counter = Counter()
    campus_methods: dict[str, Counter] = defaultdict(Counter)
    existing_edges: set[tuple[str, str]] = set()

    for _, row in papers.iterrows():
        edus = list(row["edu"])
        method = str(row["method"]).replace(" ", "_")
        secs = [f"SEC_{s}" for s in list(row["sectors"])]
        vkey = f"V_{row['venue_key']}"
        toks = [f"M_{method}", vkey] + secs

        for e in edus:
            campus_paper_counts[e] += 1
            campus_tokens[e].extend(toks)
            if method != "Non_CS_primary":
                campus_methods[e][str(row["method"])] += 1

        if len(edus) >= 2:
            for i in range(len(edus)):
                for j in range(i + 1, len(edus)):
                    a, b = sorted((edus[i], edus[j]))
                    existing_edges.add((a, b))

    # Filter to campuses with >= min_papers and known tier
    known_ids = [
        iid for iid, cnt in campus_paper_counts.items()
        if cnt >= min_papers and iid in campus.index and campus.loc[iid, "tier"] in ("PTN-BH", "PTN-nonBH", "PTS")
    ]
    corpus = [" ".join(campus_tokens[iid]) for iid in known_ids]
    vec = TfidfVectorizer(lowercase=False, min_df=2)
    X = vec.fit_transform(corpus)
    sim_mat = cosine_similarity(X)

    rows = []
    for i in range(len(known_ids)):
        id_a = known_ids[i]
        tier_a = campus.loc[id_a, "tier"]
        isl_a = campus.loc[id_a, "island_group"]
        if tier_a != "PTN-BH":
            continue
        for j in range(len(known_ids)):
            if i == j:
                continue
            id_b = known_ids[j]
            tier_b = campus.loc[id_b, "tier"]
            isl_b = campus.loc[id_b, "island_group"]
            # Target cross-tier partnerships: PTN-BH anchor paired with PTN-nonBH or PTS (preferring NonJava equity)
            if tier_b == "PTN-BH":
                continue
            pair_key = tuple(sorted((id_a, id_b)))
            if pair_key in existing_edges:
                continue
            sim = float(sim_mat[i, j])
            if sim < 0.35:
                continue

            # Identify top shared CS subfield
            shared_m = set(campus_methods[id_a].keys()) & set(campus_methods[id_b].keys())
            top_shared = max(
                shared_m,
                key=lambda m: min(campus_methods[id_a][m], campus_methods[id_b][m]),
                default="General CS",
            )
            cross_island = (isl_a != isl_b)
            # Composite score: cosine similarity * log10(min_volume) * small bonus for Java-NonJava bridge
            vol_score = np.log10(min(campus_paper_counts[id_a], campus_paper_counts[id_b]) + 1)
            bridge_bonus = 1.15 if cross_island else 1.0
            match_score = sim * vol_score * bridge_bonus

            rows.append({
                "anchor_ptnbh": campus.loc[id_a, "name"],
                "anchor_papers": int(campus_paper_counts[id_a]),
                "partner_campus": campus.loc[id_b, "name"],
                "partner_tier": tier_b,
                "partner_island": isl_b,
                "partner_papers": int(campus_paper_counts[id_b]),
                "cross_island_bridge": cross_island,
                "thematic_cosine": round(sim, 3),
                "shared_focal_area": top_shared,
                "match_score": round(match_score, 3),
            })

    match_df = pd.DataFrame(rows).sort_values("match_score", ascending=False).reset_index(drop=True)
    # Deduplicate so no single partner or anchor floods the Top-25 (at most 2 appearances per campus)
    kept = []
    used_a: Counter = Counter()
    used_b: Counter = Counter()
    for _, r in match_df.iterrows():
        if used_a[r["anchor_ptnbh"]] < 3 and used_b[r["partner_campus"]] < 1:
            kept.append(r)
            used_a[r["anchor_ptnbh"]] += 1
            used_b[r["partner_campus"]] += 1
        if len(kept) == 25:
            break
    return pd.DataFrame(kept).reset_index(drop=True)


def run_bilateral_partner_roi(papers: pd.DataFrame, oa_path: str) -> pd.DataFrame:
    """Extract foreign partner country codes from openalex_raw.jsonl for joined 2018-2023 papers."""
    p18_23 = papers[papers["year"].between(2018, 2023)].copy().reset_index(drop=True)
    p18_23["cite_pct"] = cite_pct(p18_23, T=2025)
    pid_info = p18_23.set_index("paper_id")[["cite_pct"]].to_dict("index")

    country_papers: dict[str, list[float]] = defaultdict(list)
    with open(oa_path, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            w = json.loads(line)
            pid = w.get("id")
            if pid not in pid_info:
                continue
            cpct = pid_info[pid]["cite_pct"]
            foreign_ccs = set()
            for a in w.get("authorships") or []:
                for inst in a.get("institutions") or []:
                    cc = inst.get("country_code")
                    if cc and cc != "ID":
                        foreign_ccs.add(cc)
            for cc in foreign_ccs:
                country_papers[cc].append(cpct)

    rows = []
    for cc, pcts in country_papers.items():
        n = len(pcts)
        if n < 30:
            continue
        arr = np.array(pcts)
        rows.append({
            "country_code": cc,
            "country": COUNTRY_NAMES.get(cc, cc),
            "coauthored_papers_18_23": n,
            "top25_rate_pct": round(float((arr >= 0.75).mean() * 100.0), 2),
            "top10_rate_pct": round(float((arr >= 0.90).mean() * 100.0), 2),
            "mean_cite_pct": round(float(arr.mean() * 100.0), 2),
        })
    return pd.DataFrame(rows).sort_values("coauthored_papers_18_23", ascending=False).reset_index(drop=True)


def plot_track_c(
    bilat_df: pd.DataFrame,
    rikub_df: pd.DataFrame,
    out_dir: str,
) -> tuple[str, str]:
    """2-panel figure: Bilateral Partner Volume vs Top-Quartile ROI + Top RIKUB Unconnected Matches."""
    apply_publication_style(base_font_size=11, axes_linewidth=2.0)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15.8, 5.6), gridspec_kw={"width_ratios": [1.05, 1.25]})

    # Panel A: Bilateral Partner Country ROI (Volume vs Top-Quartile Rate)
    top_c = bilat_df.head(15).copy()
    sizes = (top_c["top10_rate_pct"] / top_c["top10_rate_pct"].max()) * 320 + 60
    sc = ax1.scatter(
        top_c["coauthored_papers_18_23"], top_c["top25_rate_pct"],
        s=sizes, c=top_c["top10_rate_pct"], cmap="YlGnBu",
        edgecolors="black", linewidth=1.2, alpha=0.9
    )
    ax1.axhline(25.2, color=PALETTE["red_strong"], linestyle="--", linewidth=1.5, label="ID DBLP Baseline (25.2%)")

    offsets = {
        "Malaysia": (-48, 8), "Japan": (-16, 10), "Australia": (8, 4),
        "UK": (7, -3), "USA": (8, 3), "China": (-36, -13), "Singapore": (6, 4),
        "Taiwan": (7, -10), "South Korea": (-68, 4), "India": (-30, 8),
        "Saudi Arabia": (8, 3), "Germany": (7, -4), "Netherlands": (7, 4),
        "Austria": (7, -4), "France": (7, 4), "Thailand": (7, 4),
    }
    for _, r in top_c.iterrows():
        dx, dy = offsets.get(r["country"], (6, 4))
        ax1.annotate(
            r["country"],
            xy=(r["coauthored_papers_18_23"], r["top25_rate_pct"]),
            xytext=(dx, dy), textcoords="offset points",
            fontsize=8.3, fontweight="bold" if r["top25_rate_pct"] >= 38 else "normal"
        )

    cbar = fig.colorbar(sc, ax=ax1, fraction=0.04, pad=0.02)
    cbar.set_label("Top-10% Citation Rate (%)", fontsize=8.8, fontweight="bold")
    ax1.set_xlabel("Co-Authored Indonesian DBLP Papers (2018–2023)")
    ax1.set_ylabel("Top-Quartile Citation Rate (%)")
    ax1.set_xlim(0, float(top_c["coauthored_papers_18_23"].max()) * 1.15)
    ax1.set_ylim(17, float(top_c["top25_rate_pct"].max()) * 1.14)
    ax1.set_title("(a) Bilateral Research Partner ROI (Volume vs. Top-Q)", pad=10)
    ax1.legend(loc="upper right", frameon=False, fontsize=8.4)
    clean_axes(ax1, grid_axis="both")

    # Panel B: Top 8 Unconnected RIKUB Cross-Tier Consortium Recommendations
    sub_r = rikub_df.head(8).iloc[::-1].copy()

    def _abbr(name: str) -> str:
        rep = {
            "Bandung Institute of Technology": "ITB",
            "University of Indonesia": "UI",
            "Institut Teknologi Sepuluh Nopember": "ITS",
            "Universitas Gadjah Mada": "UGM",
            "University of Brawijaya": "UB",
            "State University of Malang": "UM",
            "Universitas Negeri Padang": "UNP",
            "Universitas Syiah Kuala": "USK",
            "Hasanuddin University": "UNHAS",
            "Sriwijaya University": "UNSRI",
            "Binus University": "Binus",
            "Telkom University": "Telkom U",
            "Universitas Dian Nuswantoro": "UDINUS",
            "Satya Wacana Christian University": "UKSW",
            "Muhammadiyah University of Yogyakarta": "UMY",
            "Universitas Islam Indonesia": "UII",
            "Politeknik Elektronika Negeri Surabaya": "PENS",
            "State University of Jakarta": "UNJ",
            "University of Lampung": "UNILA",
            "Udayana University": "UNUD",
            "Universitas Sumatera Utara": "USU",
            "Universitas Sebelas Maret": "UNS",
            "Universitas Airlangga": "UNAIR",
            "Diponegoro University": "UNDIP",
            "Yogyakarta State University": "UNY",
            "Padjadjaran University": "UNPAD",
            "Indonesia University of Education": "UPI",
            "University of Mataram": "UNRAM",
            "University of Jember": "UNEJ",
            "Gunadarma University": "Gunadarma",
            "Universitas Ahmad Dahlan": "UAD",
            "Universitas Komputer Indonesia": "UNIKOM",
            "Universitas Multimedia Nusantara": "UMN",
            "Mercu Buana University": "Mercu Buana",
            "Universitas Atma Jaya Yogyakarta": "UAJY",
            "Petra Christian University": "UK Petra",
            "Institut Teknologi Del": "IT Del",
            "Universitas Muhammadiyah Tasikmalaya": "UM Tasikmalaya",
            "Universitas Pendidikan Ganesha": "UNDIKSHA",
        }
        return rep.get(name, name[:22])

    pair_labels = [
        f"{_abbr(r['anchor_ptnbh'])} × {_abbr(r['partner_campus'])} ({r['partner_tier']}, {r['partner_island']})"
        for _, r in sub_r.iterrows()
    ]
    y2 = np.arange(len(sub_r))
    colors = [PALETTE["blue_main"] if b else PALETTE["teal"] for b in sub_r["cross_island_bridge"]]
    bars2 = ax2.barh(y2, sub_r["thematic_cosine"], color=colors, edgecolor="black", linewidth=1.3, height=0.66)

    for bar, (_, r) in zip(bars2, sub_r.iterrows()):
        w_val = bar.get_width()
        area = str(r["shared_focal_area"]).replace("Computer Vision and Pattern Recognition", "CV & PR").replace("Artificial Intelligence", "AI").replace("Information Systems", "InfoSys").replace("Computer Networks and Communications", "Networks")
        ax2.text(w_val + 0.015, bar.get_y() + bar.get_height() / 2, f"cos={w_val:.2f} | {area}", va="center", ha="left", fontsize=8.0, fontweight="bold")

    ax2.set_yticks(y2)
    ax2.set_yticklabels(pair_labels, fontsize=8.2)
    ax2.set_xlabel("Thematic TF-IDF Cosine Similarity (0 Existing Co-Papers)")
    ax2.set_xlim(0, 1.32)
    ax2.set_title("(b) RIKUB Matchmaker: Top Unconnected Cross-Tier Pairs (Blue=Cross-Island)", pad=10)
    clean_axes(ax2, grid_axis="x")

    fig.suptitle(
        "Kemendikbudristek v3 — Track C: Global Bilateral Partner ROI & RIKUB Consortium Matchmaker",
        fontsize=13.6, fontweight="bold", y=1.02
    )
    out_base = os.path.join(out_dir, "15c_kemdikti_v3_rikub_and_bilateral")
    paths = save_figure(fig, out_base, dpi=300, pad=1.2)
    plt.close(fig)
    return paths


def main():
    parser = argparse.ArgumentParser(description="Track C: RIKUB Matchmaker & Bilateral Mobility ROI.")
    parser.add_argument("--papers", default="data/kemdiktisaintek/papers.parquet")
    parser.add_argument("--campus", default="data/kemdiktisaintek/campus_lookup.csv")
    parser.add_argument("--oa", default="data/kemdiktisaintek/openalex_raw.jsonl")
    parser.add_argument("--tables-dir", default="tables")
    parser.add_argument("--figures-dir", default="outputs/figures")
    args = parser.parse_args()

    os.makedirs(args.tables_dir, exist_ok=True)
    os.makedirs(args.figures_dir, exist_ok=True)

    papers = pd.read_parquet(args.papers)
    campus = pd.read_csv(args.campus).set_index("inst_id")

    print("[1/2] Running RIKUB Cross-Tier Consortium Matchmaker ...")
    rikub_df = run_rikub_matchmaker(papers, campus, min_papers=20)
    rikub_df.to_csv(os.path.join(args.tables_dir, "kemdikti_v3_rikub_matchmaker_top25.csv"), index=False)
    print(rikub_df[["anchor_ptnbh", "partner_campus", "partner_tier", "partner_island", "thematic_cosine", "shared_focal_area"]].head(12).to_string(index=False))

    print("\n[2/2] Computing Global Bilateral Partner ROI (2018-2023, T=2025) ...")
    bilat_df = run_bilateral_partner_roi(papers, args.oa)
    bilat_df.to_csv(os.path.join(args.tables_dir, "kemdikti_v3_bilateral_partner_roi.csv"), index=False)
    print(bilat_df.head(15).to_string(index=False))

    paths = plot_track_c(bilat_df, rikub_df, args.figures_dir)
    print("\nSaved figure:", paths)


if __name__ == "__main__":
    main()
