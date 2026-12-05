"""Stage 1 — Fetch Indonesian CS-topic works from OpenAlex API (parallel by publication year).

Follows DM.md v2 specification:
- Filter: authorships.institutions.country_code:ID,publication_year:2018-2026,has_doi:true,topics.field.id:17
- Uses OPENALEX_API_KEY (loaded from environment or .env), per_page=100, cursor pagination.
- Parallelizes across publication years (2018..2026) with requests.Session() keep-alive and automatic 429 retry.
- Prints cost estimate first and obeys the $0.90 stop rule unless --force is passed.
"""

import argparse
import json
import math
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

from src.kemdiktisaintek import load_dotenv

BASE = "https://api.openalex.org/works"
BASE_FILTER = "authorships.institutions.country_code:ID,has_doi:true,topics.field.id:17"
FULL_FILTER = f"{BASE_FILTER},publication_year:2018-2026"
SELECT = "id,doi,publication_year,type,authorships,topics,primary_topic,counts_by_year"


def api_get(session: requests.Session, params: dict) -> dict:
    api_key = os.environ.get("OPENALEX_API_KEY")
    if not api_key:
        raise RuntimeError("OPENALEX_API_KEY is not set in environment or .env")
    req_params = {**params, "api_key": api_key}
    for attempt in range(8):
        try:
            r = session.get(BASE, params=req_params, timeout=60)
        except requests.RequestException:
            time.sleep(1.5 * (attempt + 1))
            continue
        if r.status_code == 429:
            wait_s = float(r.headers.get("Retry-After", 1.5 * (attempt + 1)))
            time.sleep(wait_s)
            continue
        if r.status_code >= 500:
            time.sleep(2.0 * (attempt + 1))
            continue
        r.raise_for_status()
        return r.json()
    raise RuntimeError("OpenAlex API rate-limited or failed after 8 retries")


def estimate_cost(filter_str: str = FULL_FILTER) -> tuple[int, int, float]:
    with requests.Session() as sess:
        count = int(api_get(sess, {"filter": filter_str, "per_page": 1})["meta"]["count"])
    calls = math.ceil(count / 100)
    cost = calls * 0.0001
    print(f"OpenAlex estimate: {count:,} works, ~{calls:,} calls, ~${cost:.4f} (free key = $1/day)")
    return count, calls, cost


def _fetch_year(year: int, part_dir: str) -> tuple[int, int, str]:
    part_path = os.path.join(part_dir, f"openalex_{year}.jsonl")
    yr_filter = f"{BASE_FILTER},publication_year:{year}"
    cursor = "*"
    written = 0
    pages = 0
    with requests.Session() as sess, open(part_path, "w", encoding="utf-8") as f:
        while cursor:
            data = api_get(sess, {
                "filter": yr_filter,
                "select": SELECT,
                "per_page": 100,
                "cursor": cursor,
            })
            results = data.get("results", [])
            if not results:
                break
            for work in results:
                f.write(json.dumps(work, ensure_ascii=False) + "\n")
                written += 1
            pages += 1
            if pages % 100 == 0:
                print(f"  [year {year}] fetched {written:,} works ({pages} pages)", flush=True)
            cursor = data.get("meta", {}).get("next_cursor")
    print(f"  [year {year}] DONE: {written:,} works ({pages} pages)", flush=True)
    return year, written, part_path


def fetch_all(
    out_path: str = "data/kemdiktisaintek/openalex_raw.jsonl",
    year_min: int = 2018,
    year_max: int = 2026,
    max_workers: int = 6,
) -> int:
    out_dir = os.path.dirname(os.path.abspath(out_path))
    part_dir = os.path.join(out_dir, "_parts")
    os.makedirs(part_dir, exist_ok=True)

    years = list(range(year_min, year_max + 1))
    part_paths = {}
    total_written = 0

    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        futs = {ex.submit(_fetch_year, y, part_dir): y for y in years}
        for fut in as_completed(futs):
            y, cnt, ppath = fut.result()
            part_paths[y] = ppath
            total_written += cnt

    # Merge year shards deterministically into out_path
    with open(out_path, "w", encoding="utf-8") as out_f:
        for y in sorted(part_paths.keys()):
            with open(part_paths[y], "r", encoding="utf-8") as in_f:
                for line in in_f:
                    out_f.write(line)
            os.remove(part_paths[y])
    try:
        os.rmdir(part_dir)
    except OSError:
        pass

    print(f"Merged {total_written:,} works into {out_path}")
    return total_written


def main():
    load_dotenv()
    parser = argparse.ArgumentParser(description="Fetch Indonesian CS-topic works from OpenAlex.")
    parser.add_argument("--out", default="data/kemdiktisaintek/openalex_raw.jsonl")
    parser.add_argument("--max-cost", type=float, default=0.90)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--estimate-only", action="store_true")
    args = parser.parse_args()

    if os.path.exists(args.out) and not args.force and not args.estimate_only:
        print(f"File already exists: {args.out} (use --force to re-fetch)")
        return

    count, calls, cost = estimate_cost()
    if args.estimate_only:
        return
    if cost > args.max_cost and not args.force:
        raise RuntimeError(
            f"Estimated cost ${cost:.4f} exceeds stop-rule ${args.max_cost:.2f}. "
            "Split by publication_year or pass --force."
        )
    fetch_all(out_path=args.out, max_workers=args.workers)


if __name__ == "__main__":
    main()
