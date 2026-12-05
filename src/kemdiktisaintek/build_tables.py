"""Stage 3 — Join OpenAlex & DBLP DOIs, build papers & paper_authors tables, and assign campus tiers.

Implements DM.md Section 6:
- Exact DOI join between openalex_raw.jsonl and dblp_dois.parquet.
- Official Kemdiktisaintek applied sector tagging (Kesehatan, Pangan, Energi, Maritim, Material_Manufaktur)
  with MIN_SECONDARY_SCORE = 0.2.
- Deterministic, transparent campus tier (as of Oct 2022: PTN-BH, PTN-nonBH, PTS) & island_group (Java, NonJava)
  auto-seeder that exports an editable data/kemdiktisaintek/campus_lookup.csv.
"""

import argparse
import json
import os
import re

import pandas as pd

from src.kemdiktisaintek import norm_doi

CS_FIELD = 17
SECTOR_BY_FIELD = {
    27: "Kesehatan",
    29: "Kesehatan",
    35: "Kesehatan",
    36: "Kesehatan",
    30: "Kesehatan",
    11: "Pangan",
    34: "Pangan",
    21: "Energi",
    25: "Material_Manufaktur",
}
SECTOR_BY_SUBFIELD = {
    "Oceanography": "Maritim",
    "Aquatic Science": "Maritim",
    "Industrial and Manufacturing Engineering": "Material_Manufaktur",
}
MIN_SECONDARY_SCORE = 0.2

# Official 21 PTN-BH as of October 2022 (name patterns, lowercase)
PTN_BH_2022 = [
    ("university of indonesia", "Java"),
    ("universitas indonesia", "Java"),
    ("bandung institute of technology", "Java"),
    ("institut teknologi bandung", "Java"),
    ("gadjah mada", "Java"),
    ("ipb university", "Java"),
    ("bogor agricultural", "Java"),
    ("institut pertanian bogor", "Java"),
    ("indonesia university of education", "Java"),
    ("universitas pendidikan indonesia", "Java"),
    ("universitas sumatera utara", "NonJava"),
    ("university of north sumatra", "NonJava"),
    ("airlangga", "Java"),
    ("padjadjaran", "Java"),
    ("diponegoro", "Java"),
    ("hasanuddin", "NonJava"),
    ("sepuluh nopember", "Java"),
    ("sebelas maret", "Java"),
    ("universitas negeri malang", "Java"),
    ("state university of malang", "Java"),
    ("andalas", "NonJava"),
    ("universitas negeri padang", "NonJava"),
    ("padang state university", "NonJava"),
    ("brawijaya", "Java"),
    ("universitas negeri surabaya", "Java"),
    ("state university of surabaya", "Java"),
    ("surabaya state university", "Java"),
    ("yogyakarta state university", "Java"),
    ("universitas negeri yogyakarta", "Java"),
    ("state university of yogyakarta", "Java"),
    ("universitas negeri semarang", "Java"),
    ("semarang state university", "Java"),
    ("state university of semarang", "Java"),
    ("syiah kuala", "NonJava"),
    ("universitas terbuka", "Java"),
]

# Major PTN-nonBH (BLU / Satker / Politeknik Negeri / UIN / IAIN / UPN / ITERA / ITK)
PTN_NONBH_PATTERNS = [
    ("sriwijaya", "NonJava"),
    ("lampung", "NonJava"),
    ("udayana", "NonJava"),
    ("mataram", "NonJava"),
    ("jenderal soedirman", "Java"),
    ("jember", "Java"),
    ("universitas negeri makassar", "NonJava"),
    ("makassar state university", "NonJava"),
    ("sam ratulangi", "NonJava"),
    ("tanjungpura", "NonJava"),
    ("mulawarman", "NonJava"),
    ("universitas riau", "NonJava"),
    ("university of riau", "NonJava"),
    ("jambi", "NonJava"),
    ("bengkulu", "NonJava"),
    ("malikussaleh", "NonJava"),
    ("universitas negeri medan", "NonJava"),
    ("medan state university", "NonJava"),
    ("state university of medan", "NonJava"),
    ("universitas negeri jakarta", "Java"),
    ("jakarta state university", "Java"),
    ("state university of jakarta", "Java"),
    ("state university of makassar", "NonJava"),
    ("sultan ageng tirtayasa", "Java"),
    ("trunojoyo", "Java"),
    ("singaperbangsa", "Java"),
    ("siliwangi", "Java"),
    ("tidar", "Java"),
    ("pattimura", "NonJava"),
    ("cenderawasih", "NonJava"),
    ("nusa cendana", "NonJava"),
    ("tadulako", "NonJava"),
    ("halu oleo", "NonJava"),
    ("gorontalo", "NonJava"),
    ("lambung mangkurat", "NonJava"),
    ("palangka raya", "NonJava"),
    ("papua", "NonJava"),
    ("pendidikan ganesha", "NonJava"),
    ("bangka belitung", "NonJava"),
    ("borneo tarakan", "NonJava"),
    ("khairun", "NonJava"),
    ("maritim raja ali haji", "NonJava"),
    ("sulawesi barat", "NonJava"),
    ("sembilanbelas november", "NonJava"),
    ("musamus", "NonJava"),
    ("samudra", "NonJava"),
    ("teuku umar", "NonJava"),
    ("timor", "NonJava"),
    ("institut teknologi sumatera", "NonJava"),
    ("sumatera institute of technology", "NonJava"),
    ("institut teknologi kalimantan", "NonJava"),
    ("kalimantan institute of technology", "NonJava"),
    ("upn veteran", "Java"),
    ("pembangunan nasional veteran", "Java"),
    ("politeknik elektronika negeri surabaya", "Java"),
    ("electronic engineering polytechnic institute of surabaya", "Java"),
    ("politeknik negeri", "Java"),  # refined below for NonJava cities
    ("state polytechnic", "Java"),
    ("universitas islam negeri", "Java"),
    ("state islamic university", "Java"),
    ("syarif hidayatullah", "Java"),
    ("sunan kalijaga", "Java"),
    ("sunan gunung djati", "Java"),
    ("sunan ampel", "Java"),
    ("maulana malik ibrahim", "Java"),
    ("walisongo", "Java"),
    ("raden intan", "NonJava"),
    ("raden fatah", "NonJava"),
    ("alauddin", "NonJava"),
    ("ar-raniry", "NonJava"),
    ("imam bonjol", "NonJava"),
    ("sultan syarif kasim", "NonJava"),
    ("sumatera utara", "NonJava"),
    ("institut agama islam negeri", "Java"),
    ("institut seni indonesia", "Java"),
    ("pertahanan", "Java"),
    ("defense university", "Java"),
]

NONJAVA_CITIES = [
    "medan", "padang", "pekanbaru", "riau", "batam", "jambi", "palembang", "sriwijaya",
    "bengkulu", "lampung", "aceh", "lhokseumawe", "banda aceh", "sumatra", "sumatera",
    "bali", "denpasar", "singaraja", "udayana", "lombok", "mataram", "kupang", "ntt", "ntb",
    "makassar", "hasanuddin", "manado", "palu", "kendari", "gorontalo", "sulawesi",
    "pontianak", "banjarmasin", "samarinda", "balikpapan", "palangka", "kalimantan", "borneo",
    "ambon", "maluku", "ternate", "jayapura", "papua", "merauke", "sorong", "manokwari",
    "bangka", "belitung", "ujung pandang", "kupang", "sumbawa", "del ", "mikroskil",
    "caltex", "bumigora", "warmadewa", "primakara", "darmajaya", "teknokrat",
]

JAVA_CITIES = [
    "jakarta", "bandung", "bogor", "depok", "bekasi", "tangerang", "banten", "serang",
    "karawang", "cirebon", "tasikmalaya", "garut", "sukabumi", "purwokerto", "semarang",
    "solo", "surakarta", "salatiga", "kudus", "magelang", "tegal", "pekalongan",
    "yogyakarta", "jogja", "sleman", "bantul", "surabaya", "malang", "jember", "kediri",
    "madiun", "madura", "sidoarjo", "gresik", "mojokerto", "jawa", "java",
    "binus", "bina nusantara", "telkom", "gunadarma", "amikom", "dinus", "dian nuswantoro",
    "petra", "ciputra", "trisakti", "tarumanagara", "mercu buana", "esa unggul",
    "multimedia nusantara", "pelita harapan", "atma jaya", "parahyangan", "maranatha",
    "pasundan", "widyatama", "unikom", "komputer indonesia", "ahmad dahlan", "islam indonesia",
    "sanata dharma", "satya wacana", "kristen maranatha", "budi luhur", "pamulang",
    "pancasila", "yarsi", "prasetiya mulya", "president university", "swiss german",
    "sampoerna", "bunda mulia", "kalbis", "perbanas", "nusa mandiri", "bina sarana",
    "indraprasta", "bakrie", "paramadina", "al azhar", "muhammadiyah", "sultan agung",
    "wahid hasyim", "muria", "stikubank", "narotama", "dr. soetomo", "wijaya kusuma",
    "hang tuah", "ma chung", "kanjuruhan", "dinamika", "stts", "istts", "surakarta",
]


def _guess_island(name_low: str, default_island: str = "Java") -> str:
    for kw in NONJAVA_CITIES:
        if kw in name_low:
            return "NonJava"
    for kw in JAVA_CITIES:
        if kw in name_low:
            return "Java"
    return default_island


def classify_campus(name: str) -> tuple[str, str]:
    """Deterministic tier (as of Oct 2022) & island_group classifier for Indonesian universities."""
    low = (name or "").lower()

    # 1) Official 21 PTN-BH as of Oct 2022
    # Guard: "Universitas Islam Negeri Sumatera Utara" is UIN (PTN-nonBH), not USU!
    if "islam negeri" not in low and "state islamic" not in low and "muhammadiyah" not in low:
        for pat, isl in PTN_BH_2022:
            if pat in low:
                return "PTN-BH", isl

    # 2) PTN-nonBH (BLU / Satker / Politeknik Negeri / UIN / IAIN / UPN / ITERA / ITK)
    for pat, isl in PTN_NONBH_PATTERNS:
        if pat in low:
            # Refine island for generic patterns like "politeknik negeri" or "universitas islam negeri"
            refined_isl = _guess_island(low, default_island=isl)
            return "PTN-nonBH", refined_isl

    # 3) Private universities (PTS): explicit Indonesian university/institute/STMIK/STIKOM/Politeknik keywords
    pts_markers = [
        "universitas", "university", "institut", "institute", "politeknik", "polytechnic",
        "sekolah tinggi", "stmik", "stikom", "stiki", "amik", "akademi", "binus", "telkom",
        "gunadarma", "amikom", "petra", "ciputra", "trisakti", "tarumanagara", "mercu buana",
        "multimedia nusantara", "pelita harapan", "atma jaya", "parahyangan", "maranatha",
        "muhammadiyah", "ahmad dahlan", "dian nuswantoro", "satya wacana", "budi luhur",
        "pamulang", "nusa mandiri", "bina sarana", "president", "sampoerna", "prasetiya",
    ]
    if any(m in low for m in pts_markers):
        return "PTS", _guess_island(low, default_island="Java")

    return "Unknown", ""


def tail_id(url: str) -> int:
    return int(str(url).rsplit("/", 1)[-1])


def sectors_of(topics: list[dict] | None) -> list[str]:
    out = set()
    for i, t in enumerate(topics or []):
        if i > 0 and float(t.get("score", 0) or 0) < MIN_SECONDARY_SCORE:
            continue
        sub_name = (t.get("subfield") or {}).get("display_name")
        field_id_url = (t.get("field") or {}).get("id")
        s = SECTOR_BY_SUBFIELD.get(sub_name)
        if not s and field_id_url:
            try:
                s = SECTOR_BY_FIELD.get(tail_id(field_id_url))
            except ValueError:
                s = None
        if s:
            out.add(s)
    return sorted(out)


def method_of(primary: dict | None) -> str:
    if not primary:
        return "Non_CS_primary"
    field_url = (primary.get("field") or {}).get("id")
    if not field_url:
        return "Non_CS_primary"
    try:
        if tail_id(field_url) != CS_FIELD:
            return "Non_CS_primary"
    except ValueError:
        return "Non_CS_primary"
    return (primary.get("subfield") or {}).get("display_name") or "Non_CS_primary"


def build_tables(oa_path: str, dblp_path: str):
    dblp_df = pd.read_parquet(dblp_path)
    n_dblp = len(dblp_df)
    dblp = dblp_df.set_index("doi").to_dict("index")

    papers = []
    pa = []
    names: dict[str, str] = {}
    n_openalex = 0

    with open(oa_path, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            n_openalex += 1
            w = json.loads(line)
            doi = norm_doi(w.get("doi"))
            if not doi or doi not in dblp:
                continue

            pid = w["id"]
            edu = set()
            has_company = False
            has_intl = False

            for a in w.get("authorships") or []:
                first_edu = None
                for inst in a.get("institutions") or []:
                    iid = inst.get("ror") or inst.get("id")
                    if not iid:
                        continue
                    names[iid] = inst.get("display_name") or iid
                    cc = inst.get("country_code")
                    if cc == "ID":
                        itype = inst.get("type")
                        if itype == "education":
                            edu.add(iid)
                            first_edu = first_edu or iid
                        elif itype == "company":
                            has_company = True
                    elif cc:
                        has_intl = True
                auth = a.get("author") or {}
                aid = auth.get("id")
                aname = auth.get("display_name") or ""
                if aid:
                    pa.append((pid, aid, aname, first_edu))

            d = dblp[doi]
            papers.append({
                "paper_id": pid,
                "doi": doi,
                "year": int(w["publication_year"]),
                "dblp_key": d["dblp_key"],
                "venue_type": d["venue_type"],
                "venue_key": d["venue_key"],
                "edu": sorted(edu),
                "n_edu": len(edu),
                "has_company": has_company,
                "has_intl": has_intl,
                "sectors": sectors_of(w.get("topics")),
                "method": method_of(w.get("primary_topic")),
                "counts_by_year": w.get("counts_by_year") or [],
            })

    papers_df = pd.DataFrame(papers).drop_duplicates("paper_id").drop_duplicates("doi").reset_index(drop=True)
    pa_df = pd.DataFrame(pa, columns=["paper_id", "author_id", "author_name", "inst_id"])
    # Keep only paper_authors belonging to deduplicated papers
    valid_pids = set(papers_df["paper_id"])
    pa_df = pa_df[pa_df["paper_id"].isin(valid_pids)].reset_index(drop=True)

    return papers_df, pa_df, names, n_openalex, n_dblp


def build_or_load_campus_lookup(
    pa_df: pd.DataFrame,
    names: dict[str, str],
    out_csv: str = "data/kemdiktisaintek/campus_lookup.csv",
    overwrite: bool = False,
) -> pd.DataFrame:
    if os.path.exists(out_csv) and not overwrite:
        print(f"Using existing campus lookup: {out_csv}")
        return pd.read_csv(out_csv)

    cnt = pa_df.dropna(subset=["inst_id"]).groupby("inst_id").size().sort_values(ascending=False)
    rows = []
    for iid, n_auth in cnt.items():
        nm = names.get(iid, iid)
        tier, island = classify_campus(nm)
        rows.append({
            "inst_id": iid,
            "name": nm,
            "n_authorships": int(n_auth),
            "tier": tier,
            "island_group": island,
        })
    campus_df = pd.DataFrame(rows)
    os.makedirs(os.path.dirname(os.path.abspath(out_csv)), exist_ok=True)
    campus_df.to_csv(out_csv, index=False)
    print(f"Exported auto-classified campus lookup ({len(campus_df):,} institutions) to {out_csv}")
    return campus_df


def add_tiers(papers_df: pd.DataFrame, campus_df: pd.DataFrame) -> pd.DataFrame:
    tier_map = campus_df.set_index("inst_id")["tier"].to_dict()
    papers_df = papers_df.copy()
    papers_df["tiers"] = papers_df["edu"].map(lambda ids: sorted({tier_map.get(i, "Unknown") for i in ids}))
    return papers_df


def main():
    parser = argparse.ArgumentParser(description="Stage 3: Join OpenAlex & DBLP and build tables.")
    parser.add_argument("--oa", default="data/kemdiktisaintek/openalex_raw.jsonl")
    parser.add_argument("--dblp", default="data/kemdiktisaintek/dblp_dois.parquet")
    parser.add_argument("--out-dir", default="data/kemdiktisaintek")
    parser.add_argument("--tables-dir", default="tables")
    parser.add_argument("--overwrite-campus", action="store_true")
    args = parser.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    os.makedirs(args.tables_dir, exist_ok=True)

    papers_df, pa_df, names, n_openalex, n_dblp = build_tables(args.oa, args.dblp)
    campus_csv = os.path.join(args.out_dir, "campus_lookup.csv")
    campus_df = build_or_load_campus_lookup(pa_df, names, out_csv=campus_csv, overwrite=args.overwrite_campus)
    papers_df = add_tiers(papers_df, campus_df)

    # Save parquet tables
    papers_df.to_parquet(os.path.join(args.out_dir, "papers.parquet"), index=False)
    pa_df.to_parquet(os.path.join(args.out_dir, "paper_authors.parquet"), index=False)

    # Sanity checks (DM.md Section 11)
    assert papers_df["doi"].is_unique, "Duplicate DOI detected in papers!"
    assert papers_df["paper_id"].is_unique, "Duplicate paper_id detected in papers!"

    # Coverage report
    tier_counts = campus_df.groupby("tier")["n_authorships"].sum()
    total_auth = int(campus_df["n_authorships"].sum())
    unknown_share = tier_counts.get("Unknown", 0) / total_auth * 100.0 if total_auth else 0.0

    print("\n=== COVERAGE REPORT ===")
    print(f"OpenAlex CS-topic Indonesian works with DOI : {n_openalex:,}")
    print(f"DBLP non-informal 2018-2026 records w/ DOI  : {n_dblp:,}")
    print(f"Joined papers                               : {len(papers_df):,} (match rate vs OA: {len(papers_df)/n_openalex:.2%})")
    print(f"Unique Indonesian education institutions    : {len(campus_df):,}")
    print(f"Authorship share by tier (2022 status):")
    for t in ["PTN-BH", "PTN-nonBH", "PTS", "Unknown"]:
        c = int(tier_counts.get(t, 0))
        print(f"  {t:10s}: {c:7,} ({c/total_auth*100:5.2f}%)")
    print("\nJoined papers by year:")
    print(papers_df.groupby("year").size().to_string())
    print("\nTop 25 Institutions in campus_lookup.csv:")
    print(campus_df.head(25).to_string(index=False))

    # Save coverage summary CSV
    cov_rows = [
        {"metric": "openalex_id_cs_works", "value": str(n_openalex)},
        {"metric": "dblp_2018_2026_dois", "value": str(n_dblp)},
        {"metric": "joined_papers", "value": str(len(papers_df))},
        {"metric": "match_rate_vs_openalex_pct", "value": f"{len(papers_df)/n_openalex*100:.2f}"},
        {"metric": "unique_id_edu_institutions", "value": str(len(campus_df))},
        {"metric": "ptn_bh_authorship_pct", "value": f"{tier_counts.get('PTN-BH', 0)/total_auth*100:.2f}"},
        {"metric": "ptn_nonbh_authorship_pct", "value": f"{tier_counts.get('PTN-nonBH', 0)/total_auth*100:.2f}"},
        {"metric": "pts_authorship_pct", "value": f"{tier_counts.get('PTS', 0)/total_auth*100:.2f}"},
        {"metric": "unknown_authorship_pct", "value": f"{unknown_share:.2f}"},
        {"metric": "papers_with_industry_coaffil", "value": str(int(papers_df['has_company'].sum()))},
        {"metric": "papers_with_intl_coauthor", "value": str(int(papers_df['has_intl'].sum()))},
    ]
    pd.DataFrame(cov_rows).to_csv(os.path.join(args.tables_dir, "kemdikti_coverage_report.csv"), index=False)


if __name__ == "__main__":
    main()
