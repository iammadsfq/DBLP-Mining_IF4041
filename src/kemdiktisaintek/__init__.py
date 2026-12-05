"""Kemdiktisaintek x DBLP/OpenAlex Analytics Blueprint (v2).

Shared helpers for DOI normalization, .env loading, and cohort citation ranking.
"""

import os
import re
import pandas as pd

DOI_RE = re.compile(r"(10\.\d{4,9}/[^\s]+)", re.I)


def load_dotenv(path: str = ".env") -> None:
    """Load simple KEY=VALUE lines from .env into os.environ without overwriting existing keys."""
    if not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k and k not in os.environ:
                os.environ[k] = v


def norm_doi(text: str | None) -> str | None:
    """Lowercase DOI from any URL form (doi.org, doi.acm.org, doi.ieeecomputersociety.org)."""
    m = DOI_RE.search(text or "")
    return m.group(1).lower().rstrip(".,;)") if m else None


def cites_through(counts_by_year: list | None, T: int) -> int:
    """Sum citations accumulated up to and including cutoff year T."""
    if counts_by_year is None:
        return 0
    return int(sum(int(c.get("cited_by_count", 0)) for c in counts_by_year if int(c.get("year", 9999)) <= T))


def cite_pct(df: pd.DataFrame, T: int) -> pd.Series:
    """Percentile of cumulative citations through year T, within publication-year cohort.

    Pass only papers with year <= T so there is zero future citation leakage.
    """
    cites = df["counts_by_year"].map(lambda c: cites_through(c, T))
    return cites.groupby(df["year"]).rank(pct=True)
