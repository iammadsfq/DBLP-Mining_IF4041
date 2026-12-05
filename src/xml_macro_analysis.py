"""Single-Pass Raw XML Macro Analysis on data/raw/dblp.xml.gz.

Extracts four macro-level insights in ONE streaming pass without modifying any existing parquet:
1. 55-Year Historical Evolution (1970-2025): Conference (<inproceedings>) vs Peer-Reviewed Journal (<article>) vs arXiv/CoRR preprints.
2. Preprint-to-Conference Overlap (2015-2025): Share of flagship conference papers whose normalized title also appears in CoRR/arXiv.
3. Paper Length Distribution (<pages>) for 2015-2025 conferences (Short vs Full vs Extended).
4. Publisher Concentration (<ee> DOI prefix) for 2015-2025 conferences (IEEE, ACM, Springer, ACL, AAAI, etc.).
"""

import argparse
import gzip
import os
import re
from collections import Counter

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from lxml import etree

from src.plotting import PALETTE, apply_publication_style, clean_axes, save_figure

DOI_PREFIX_RE = re.compile(r"(10\.\d{4,6})/")
PAGE_RANGE_RE = re.compile(r"^(\d+)\s*-\s*(\d+)$")
NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")

PUBLISHER_MAP = {
    "10.1109": "IEEE",
    "10.1145": "ACM",
    "10.1007": "Springer (LNCS/CCIS)",
    "10.18653": "ACL Anthology",
    "10.5220": "SCITEPRESS",
    "10.1609": "AAAI Press",
    "10.1109": "IEEE",
    "10.24963": "IJCAI",
    "10.1016": "Elsevier (Procedia)",
    "10.21437": "ISCA (INTERSPEECH)",
    "10.4230": "Schloss Dagstuhl (LIPIcs)",
    "10.23919": "EURASIP / IEEE Xplore",
    "10.3233": "IOS Press",
    "10.1142": "World Scientific",
    "10.1117": "SPIE",
    "10.1088": "IOP Publishing",
}

TARGET_ARXIV_VENUES = {
    "NeurIPS", "NIPS", "ICLR", "ICML", "CVPR", "ICCV", "AAAI",
    "ACL (1)", "ACL", "EMNLP", "ICRA", "IROS", "ICASSP", "CHI", "SIGIR", "ICSE", "ICC",
}
VENUE_NORM_MAP = {"NIPS": "NeurIPS", "ACL (1)": "ACL"}


def _norm_title(t: str) -> str:
    return NON_ALNUM_RE.sub("", t.lower())


def _parse_page_count(pages_text: str | None) -> int | None:
    if not pages_text:
        return None
    m = PAGE_RANGE_RE.match(pages_text.strip())
    if not m:
        return None
    s, e = int(m.group(1)), int(m.group(2))
    if e >= s and (e - s + 1) <= 100:
        return e - s + 1
    return None


def run_xml_macro_pass(xml_gz_path: str):
    """Single streaming pass over dblp.xml.gz."""
    xml_dir = os.path.dirname(os.path.abspath(xml_gz_path))
    dtd_path = os.path.join(xml_dir, "dblp.dtd")
    if not os.path.exists(dtd_path):
        raise FileNotFoundError(f"dblp.dtd not found in {xml_dir}")

    hist_inproc = Counter()
    hist_journal = Counter()
    hist_corr = Counter()

    corr_titles_2014_2025: set[str] = set()
    conf_titles_by_venue: dict[str, list[str]] = {v: [] for v in set(VENUE_NORM_MAP.get(x, x) for x in TARGET_ARXIV_VENUES)}

    page_buckets = Counter()
    page_counts_sample = Counter()
    doi_prefix_counts = Counter()
    no_doi_count = 0
    total_2015_2025_inproc = 0

    orig_cwd = os.getcwd()
    os.chdir(xml_dir)
    try:
        with gzip.open(os.path.basename(xml_gz_path), "rb") as f:
            context = etree.iterparse(
                f,
                events=("end",),
                tag=("article", "inproceedings"),
                load_dtd=True,
                resolve_entities=True,
                huge_tree=True,
            )
            scanned = 0
            for _, elem in context:
                scanned += 1
                tag = elem.tag
                yr_text = elem.findtext("year")
                if yr_text and yr_text.isdigit():
                    yr = int(yr_text)
                    if tag == "article":
                        journal = elem.findtext("journal")
                        is_corr = (journal == "CoRR")
                        if 1970 <= yr <= 2025:
                            if is_corr:
                                hist_corr[yr] += 1
                            else:
                                hist_journal[yr] += 1
                        if is_corr and 2014 <= yr <= 2025:
                            title_el = elem.find("title")
                            if title_el is not None:
                                nt = _norm_title("".join(title_el.itertext()))
                                if len(nt) >= 15:
                                    corr_titles_2014_2025.add(nt)
                    else:  # inproceedings
                        if 1970 <= yr <= 2025:
                            hist_inproc[yr] += 1
                        if 2015 <= yr <= 2025:
                            total_2015_2025_inproc += 1
                            venue = elem.findtext("booktitle")
                            if venue:
                                venue = venue.strip()
                                if venue in TARGET_ARXIV_VENUES:
                                    v_norm = VENUE_NORM_MAP.get(venue, venue)
                                    title_el = elem.find("title")
                                    if title_el is not None:
                                        nt = _norm_title("".join(title_el.itertext()))
                                        if len(nt) >= 15:
                                            conf_titles_by_venue[v_norm].append(nt)

                            # Pages
                            pc = _parse_page_count(elem.findtext("pages"))
                            if pc is not None:
                                page_counts_sample[pc] += 1
                                if pc <= 4:
                                    page_buckets["Short (1-4 pp)"] += 1
                                elif pc <= 8:
                                    page_buckets["Medium (5-8 pp)"] += 1
                                elif pc <= 12:
                                    page_buckets["Full (9-12 pp)"] += 1
                                elif pc <= 20:
                                    page_buckets["Extended (13-20 pp)"] += 1
                                else:
                                    page_buckets["Long (>20 pp)"] += 1

                            # DOI / Publisher from <ee>
                            found_doi = False
                            for ee in elem.findall("ee"):
                                if ee.text:
                                    m = DOI_PREFIX_RE.search(ee.text)
                                    if m:
                                        doi_prefix_counts[m.group(1)] += 1
                                        found_doi = True
                                        break
                                    elif "openreview.net" in ee.text:
                                        doi_prefix_counts["openreview.net"] += 1
                                        found_doi = True
                                        break
                                    elif "proceedings.mlr.press" in ee.text:
                                        doi_prefix_counts["PMLR"] += 1
                                        found_doi = True
                                        break
                                    elif "papers.nips.cc" in ee.text or "proceedings.neurips.cc" in ee.text:
                                        doi_prefix_counts["NeurIPS Proc."] += 1
                                        found_doi = True
                                        break
                                    elif "openaccess.thecvf.com" in ee.text:
                                        doi_prefix_counts["CVF OpenAccess"] += 1
                                        found_doi = True
                                        break
                            if not found_doi:
                                no_doi_count += 1

                elem.clear()
                parent = elem.getparent()
                if parent is not None:
                    while elem.getprevious() is not None:
                        del parent[0]

                if scanned % 2_000_000 == 0:
                    print(f"  ... scanned {scanned:,} article/inproceedings records")
    finally:
        os.chdir(orig_cwd)

    print(f"Finished XML pass: scanned {scanned:,} records; 2015-2025 inproceedings={total_2015_2025_inproc:,}; CoRR titles={len(corr_titles_2014_2025):,}")

    # 1) Historical DataFrame
    years = list(range(1970, 2026))
    hist_df = pd.DataFrame({
        "year": years,
        "inproceedings": [hist_inproc[y] for y in years],
        "peer_reviewed_journal": [hist_journal[y] for y in years],
        "corr_arxiv": [hist_corr[y] for y in years],
    })

    # 2) arXiv overlap by venue
    arxiv_rows = []
    for v, tlist in conf_titles_by_venue.items():
        if not tlist:
            continue
        matched = sum(1 for t in tlist if t in corr_titles_2014_2025)
        arxiv_rows.append({
            "venue": v,
            "total_papers_15_25": len(tlist),
            "matched_on_arxiv_corr": matched,
            "arxiv_preprint_rate_pct": round(matched / len(tlist) * 100.0, 2),
        })
    arxiv_df = pd.DataFrame(arxiv_rows).sort_values("arxiv_preprint_rate_pct", ascending=False).reset_index(drop=True)

    # 3) Page length distribution
    bucket_order = ["Short (1-4 pp)", "Medium (5-8 pp)", "Full (9-12 pp)", "Extended (13-20 pp)", "Long (>20 pp)"]
    tot_parsed_pages = sum(page_buckets.values())
    pages_df = pd.DataFrame([
        {
            "length_bucket": b,
            "papers": int(page_buckets[b]),
            "share_pct": round(page_buckets[b] / tot_parsed_pages * 100.0, 2) if tot_parsed_pages else 0.0,
        }
        for b in bucket_order
    ])

    # 4) Publisher share
    pub_agg = Counter()
    for prefix, cnt in doi_prefix_counts.items():
        label = PUBLISHER_MAP.get(prefix, prefix if not prefix.startswith("10.") else "Other DOI Publishers")
        pub_agg[label] += cnt
    pub_agg["No DOI / Non-Standard EE"] = no_doi_count

    pub_rows = []
    for pub, cnt in pub_agg.most_common(12):
        pub_rows.append({
            "publisher": pub,
            "papers": int(cnt),
            "share_pct": round(cnt / total_2015_2025_inproc * 100.0, 2),
        })
    pub_df = pd.DataFrame(pub_rows)

    return hist_df, arxiv_df, pages_df, pub_df


def plot_historical_and_arxiv(hist_df: pd.DataFrame, arxiv_df: pd.DataFrame, out_dir: str) -> tuple[str, str]:
    """2-panel figure: 1970-2025 Historical Evolution + Flagship arXiv Preprint Rate."""
    apply_publication_style(base_font_size=11.5, axes_linewidth=2.0)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15.5, 5.6), gridspec_kw={"width_ratios": [1.2, 1.0]})

    # Panel A: 1970-2025 publication volume (in thousands)
    ax1.plot(hist_df["year"], hist_df["inproceedings"] / 1000.0, color=PALETTE["blue_main"], linewidth=2.8, label="Conferences (<inproceedings>)")
    ax1.plot(hist_df["year"], hist_df["peer_reviewed_journal"] / 1000.0, color=PALETTE["teal"], linewidth=2.4, linestyle="--", label="Peer-Reviewed Journals")
    ax1.plot(hist_df["year"], hist_df["corr_arxiv"] / 1000.0, color=PALETTE["red_strong"], linewidth=2.6, label="arXiv / CoRR Preprints")

    ax1.axvline(2015, color="#888888", linestyle=":", linewidth=1.3)
    ax1.text(2015.4, ax1.get_ylim()[1] * 0.88 if ax1.get_ylim()[1] > 1 else 210, "Project Window\n(2015–2025)", fontsize=8.8, color="#444444")

    ax1.set_title("(a) 55-Year CS Publishing Evolution in DBLP (1970–2025)", pad=10)
    ax1.set_xlabel("Publication Year")
    ax1.set_ylabel("Annual Publications (Thousands)")
    ax1.set_xlim(1970, 2026)
    ax1.legend(loc="upper left", frameon=False, fontsize=9.5)
    clean_axes(ax1, grid_axis="y")

    # Panel B: arXiv / CoRR preprint overlap rate across flagship conferences
    sub = arxiv_df.iloc[::-1]
    colors = [PALETTE["blue_main"] if v >= 50 else (PALETTE["blue_secondary"] if v >= 20 else PALETTE["neutral"]) for v in sub["arxiv_preprint_rate_pct"]]
    bars = ax2.barh(sub["venue"], sub["arxiv_preprint_rate_pct"], color=colors, edgecolor="black", linewidth=1.3, height=0.72)
    for bar, (_, row) in zip(bars, sub.iterrows()):
        w = bar.get_width()
        ax2.text(w + 1.0, bar.get_y() + bar.get_height() / 2, f"{w:.1f}%", va="center", ha="left", fontsize=9.0, fontweight="bold")

    ax2.set_xlabel("Share of Conference Papers Also on arXiv / CoRR (%)")
    ax2.set_xlim(0, min(105, sub["arxiv_preprint_rate_pct"].max() * 1.18))
    ax2.set_title("(b) Preprint Culture: Conference-to-arXiv Title Match (2015–25)", pad=10)
    clean_axes(ax2, grid_axis="x")

    fig.suptitle(
        "Macro View of DBLP XML (13.1M Records): 55-Year History & The arXiv Preprint Revolution",
        fontsize=14, fontweight="bold", y=1.02
    )
    out_base = os.path.join(out_dir, "13a_historical_and_arxiv_overlap")
    paths = save_figure(fig, out_base, dpi=300, pad=1.2)
    plt.close(fig)
    return paths


def plot_length_and_publishers(pages_df: pd.DataFrame, pub_df: pd.DataFrame, out_dir: str) -> tuple[str, str]:
    """2-panel figure: Paper Length distribution + Top CS Conference Publishers."""
    apply_publication_style(base_font_size=11.5, axes_linewidth=2.0)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15.5, 5.5), gridspec_kw={"width_ratios": [1.0, 1.25]})

    # Panel A: Paper length buckets
    colors_p = [PALETTE["red_2"], PALETTE["blue_secondary"], PALETTE["blue_main"], PALETTE["teal"], PALETTE["neutral"]]
    bars1 = ax1.bar(
        range(len(pages_df)), pages_df["share_pct"],
        color=colors_p, edgecolor="black", linewidth=1.4, width=0.65
    )
    for bar, (_, row) in zip(bars1, pages_df.iterrows()):
        h = bar.get_height()
        ax1.text(bar.get_x() + bar.get_width() / 2, h + 0.8, f"{h:.1f}%", ha="center", va="bottom", fontsize=9.5, fontweight="bold")

    ax1.set_xticks(range(len(pages_df)))
    ax1.set_xticklabels(pages_df["length_bucket"], rotation=18, ha="right", fontsize=9.5)
    ax1.set_ylabel("Share of Parsed Conference Papers (%)")
    ax1.set_ylim(0, pages_df["share_pct"].max() * 1.18)
    ax1.set_title("(a) Conference Paper Length Distribution (<pages>)", pad=10)
    clean_axes(ax1, grid_axis="y")

    # Panel B: Publisher concentration (Top 10)
    top_pub = pub_df.head(10).iloc[::-1]
    pub_colors = [
        PALETTE["blue_main"] if p == "IEEE" else (
            PALETTE["blue_secondary"] if p in ("ACM", "Springer (LNCS/CCIS)") else (
                PALETTE["neutral"] if "No DOI" in p or "Other" in p else PALETTE["teal"]
            )
        )
        for p in top_pub["publisher"]
    ]
    bars2 = ax2.barh(top_pub["publisher"], top_pub["share_pct"], color=pub_colors, edgecolor="black", linewidth=1.3, height=0.72)
    for bar, (_, row) in zip(bars2, top_pub.iterrows()):
        w = bar.get_width()
        ax2.text(w + 0.6, bar.get_y() + bar.get_height() / 2, f"{w:.1f}% ({row['papers']:,})", va="center", ha="left", fontsize=8.8, fontweight="bold")

    ax2.set_xlabel("Share of All 2015–2025 Conference Papers (%)")
    ax2.set_xlim(0, top_pub["share_pct"].max() * 1.38)
    ax2.set_title("(b) Publisher Concentration via DOI Prefixes (<ee>)", pad=10)
    clean_axes(ax2, grid_axis="x")

    fig.suptitle(
        "Structural Metadata of DBLP Conferences (2015–2025): Paper Lengths & Publisher Dominance",
        fontsize=14, fontweight="bold", y=1.02
    )
    out_base = os.path.join(out_dir, "13b_paper_length_and_publishers")
    paths = save_figure(fig, out_base, dpi=300, pad=1.2)
    plt.close(fig)
    return paths


def main():
    parser = argparse.ArgumentParser(description="Single-pass macro analysis on dblp.xml.gz.")
    parser.add_argument("--input", default="data/raw/dblp.xml.gz")
    parser.add_argument("--tables-dir", default="tables")
    parser.add_argument("--figures-dir", default="outputs/figures")
    args = parser.parse_args()

    os.makedirs(args.tables_dir, exist_ok=True)
    os.makedirs(args.figures_dir, exist_ok=True)

    hist_df, arxiv_df, pages_df, pub_df = run_xml_macro_pass(args.input)

    hist_df.to_csv(os.path.join(args.tables_dir, "xml_historical_1970_2025.csv"), index=False)
    arxiv_df.to_csv(os.path.join(args.tables_dir, "xml_arxiv_overlap_by_venue.csv"), index=False)
    pages_df.to_csv(os.path.join(args.tables_dir, "xml_page_length_dist.csv"), index=False)
    pub_df.to_csv(os.path.join(args.tables_dir, "xml_publisher_doi_share.csv"), index=False)

    print("\nHistorical Snapshots:")
    print(hist_df[hist_df["year"].isin([1980, 1990, 2000, 2010, 2015, 2020, 2024, 2025])].to_string(index=False))
    print("\narXiv / CoRR Preprint Rate by Conference (2015-2025):")
    print(arxiv_df.to_string(index=False))
    print("\nPaper Length Distribution:")
    print(pages_df.to_string(index=False))
    print("\nTop Publishers (DOI / EE):")
    print(pub_df.to_string(index=False))

    p1 = plot_historical_and_arxiv(hist_df, arxiv_df, args.figures_dir)
    p2 = plot_length_and_publishers(pages_df, pub_df, args.figures_dir)
    print("\nSaved figures:", p1, p2)


if __name__ == "__main__":
    main()
