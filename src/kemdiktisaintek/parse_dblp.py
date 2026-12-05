"""Stage 2 — Parse DBLP XML (2018-2026, non-informal, with DOI) directly from dblp.xml.gz.

Streams data/raw/dblp.xml.gz without gunzipping to disk, keeping only published
<article> and <inproceedings> records (publtype != 'informal') with a valid normalized DOI.
"""

import argparse
import gzip
import os

import pandas as pd
from lxml import etree

from src.kemdiktisaintek import norm_doi


def parse_dblp(
    xml_gz_path: str = "data/raw/dblp.xml.gz",
    out_path: str = "data/kemdiktisaintek/dblp_dois.parquet",
    year_min: int = 2018,
    year_max: int = 2026,
) -> pd.DataFrame:
    xml_dir = os.path.dirname(os.path.abspath(xml_gz_path))
    dtd_path = os.path.join(xml_dir, "dblp.dtd")
    if not os.path.exists(dtd_path):
        raise FileNotFoundError(f"dblp.dtd not found in {xml_dir}")

    rows = []
    scanned = 0
    orig_cwd = os.getcwd()
    os.chdir(xml_dir)
    try:
        with gzip.open(os.path.basename(xml_gz_path), "rb") as f:
            ctx = etree.iterparse(
                f,
                events=("end",),
                tag=("article", "inproceedings"),
                load_dtd=True,
                resolve_entities=True,
                huge_tree=True,
            )
            for _, el in ctx:
                scanned += 1
                yr_txt = el.findtext("year")
                if yr_txt and yr_txt.isdigit():
                    year = int(yr_txt)
                    if year_min <= year <= year_max:
                        publtype = (el.get("publtype") or "").split()
                        if "informal" not in publtype:
                            doi = next(
                                (d for d in (norm_doi(e.text) for e in el.findall("ee")) if d),
                                None,
                            )
                            if doi:
                                key = el.get("key") or ""
                                parts = key.split("/")
                                venue_key = parts[1] if len(parts) > 1 else ""
                                rows.append((key, el.tag, venue_key, year, doi))
                el.clear()
                parent = el.getparent()
                if parent is not None:
                    while el.getprevious() is not None:
                        del parent[0]
                if scanned % 2_000_000 == 0:
                    print(f"  ... scanned {scanned:,} records, kept {len(rows):,} DOIs")
    finally:
        os.chdir(orig_cwd)

    df = (
        pd.DataFrame(rows, columns=["dblp_key", "venue_type", "venue_key", "year", "doi"])
        .drop_duplicates("doi")
        .reset_index(drop=True)
    )
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    df.to_parquet(out_path, index=False)
    print(f"Finished DBLP parse: scanned {scanned:,}, saved {len(df):,} unique DOIs to {out_path}")
    return df


def main():
    parser = argparse.ArgumentParser(description="Parse DBLP XML DOIs (2018-2026, non-informal).")
    parser.add_argument("--input", default="data/raw/dblp.xml.gz")
    parser.add_argument("--out", default="data/kemdiktisaintek/dblp_dois.parquet")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    if os.path.exists(args.out) and not args.force:
        print(f"File already exists: {args.out} (use --force to re-parse)")
        return
    parse_dblp(xml_gz_path=args.input, out_path=args.out)


if __name__ == "__main__":
    main()
