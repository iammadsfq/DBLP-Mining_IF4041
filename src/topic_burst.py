"""Topic Burst & Paradigm Shift Analysis on DBLP 2015-2025 Paper Titles.

Performs three complementary analyses on data/processed/dblp_2015_2025_clean.parquet:
1. Unsupervised Data-Driven Burst Discovery (unigrams & bigrams across 2M titles).
2. Curated CS Paradigm Waves (2015-2025 prevalence & peak-year tracking).
3. Cross-Venue GenAI/LLM Spillover across CS subfields.

Generates CSV tables in tables/ and publication-ready figures in outputs/figures/.
"""

import argparse
import os
import re
from collections import Counter, defaultdict

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from src.plotting import PALETTE, apply_publication_style, clean_axes, save_figure

# Function words & generic academic filler excluded from unsupervised n-gram discovery
STOPWORDS = {
    "a", "an", "the", "of", "in", "for", "to", "and", "on", "with", "by", "from",
    "at", "as", "is", "are", "be", "or", "into", "over", "under", "between", "through",
    "using", "based", "via", "towards", "toward", "without", "within", "about", "across",
    "its", "their", "our", "your", "this", "that", "these", "those", "it", "we", "they",
    "can", "how", "what", "when", "where", "why", "which", "who", "do", "does", "not",
    "no", "non", "new", "novel", "study", "analysis", "approach", "method", "methods",
    "system", "systems", "framework", "algorithm", "algorithms", "model", "models",
    "modeling", "modelling", "efficient", "effective", "improved", "fast", "robust",
    "optimal", "adaptive", "automatic", "automated", "dynamic", "hybrid", "enhanced",
    "performance", "evaluation", "application", "applications", "design", "implementation",
    "case", "review", "survey", "comparative", "empirical", "experimental", "preliminary",
    "investigation", "exploration", "understanding", "exploring", "improving", "enhancing",
    "leveraging", "towards", "rethinking", "beyond", "high", "low", "multi", "real",
    "time", "two", "three", "one", "first", "part", "ii", "iii", "iv", "de", "la", "en",
    "der", "die", "und", "des", "les", "et", "du", "para", "por", "con", "el", "los",
    "las", "del", "una", "un", "da", "em", "na", "no", "os", "as", "zur", "mit", "von",
    "fuer", "fur", "im", "auf", "bei", "aus", "ein", "eine", "einer", "eines", "als",
    "problem", "problems", "task", "tasks", "data", "driven", "aware", "guided", "free",
    "end", "based", "level", "scale", "order", "type", "rate", "based", "oriented",
    "assisted", "enabled", "inspired", "constrained", "specific", "general", "unified",
    "scalable", "flexible", "interactive", "distributed", "parallel", "online", "offline",
    "local", "global", "joint", "sparse", "dense", "single", "multiple", "cross", "inter",
    "intra", "self", "semi", "weakly", "fully", "sub", "pre", "post", "re", "co",
    "paper", "work", "research", "results", "effect", "effects", "impact", "role",
    "use", "used", "making", "support", "supporting", "development", "management",
    "process", "processing", "control", "detection", "classification", "prediction",
    "recognition", "estimation", "optimization", "optimisation", "generation", "extraction",
    "segmentation", "tracking", "learning", "network", "networks", "neural", "image",
    "images", "video", "speech", "text", "graph", "graphs", "information", "knowledge",
    "human", "user", "users", "social", "web", "mobile", "wireless", "smart", "digital",
    "virtual", "open", "public", "private", "secure", "safe", "power", "energy", "cost",
    "quality", "service", "services", "resource", "resources", "communication", "computing",
    "architecture", "platform", "environment", "tool", "tools", "software", "hardware",
    "device", "devices", "sensor", "sensors", "signal", "signals", "feature", "features",
    "representation", "representations", "structure", "structures", "space", "domain",
    "context", "state", "field", "fields", "point", "points", "set", "sets", "map",
    "maps", "path", "flow", "line", "grid", "tree", "matrix", "function", "functions",
    "value", "values", "error", "noise", "loss", "bound", "bounds", "limit", "limits",
    "test", "testing", "check", "checking", "search", "query", "matching", "mapping",
    "planning", "scheduling", "routing", "allocation", "selection", "ranking", "clustering",
    "fusion", "integration", "transfer", "adaptation", "alignment", "calibration",
    "synthesis", "reconstruction", "compression", "coding", "decoding", "encoding",
    "simulation", "verification", "validation", "monitoring", "diagnosis", "assessment",
    "measurement", "profiling", "benchmark", "benchmarking", "dataset", "datasets",
    "challenge", "challenges", "opportunities", "perspectives", "lessons", "experience",
    "experiences", "practice", "practices", "future", "current", "recent", "advances",
    "trends", "issues", "directions", "solution", "solutions", "strategy", "strategies",
    "technique", "techniques", "mechanism", "mechanisms", "policy", "policies",
    "protocol", "protocols", "standard", "standards", "metric", "metrics", "measure",
    "measures", "score", "index", "factor", "factors", "pattern", "patterns", "behavior",
    "behaviour", "dynamics", "interaction", "interactions", "activity", "activities",
    "event", "events", "change", "changes", "growth", "evolution", "shift", "bias",
    "risk", "trust", "safety", "privacy", "security", "attack", "attacks", "defense",
    "world", "life", "health", "medical", "clinical", "patient", "patients", "care",
    "education", "student", "students", "game", "games", "robot", "robots", "robotic",
    "autonomous", "vehicle", "vehicles", "traffic", "urban", "city", "building",
    "industrial", "manufacturing", "business", "market", "financial", "economic",
    "large", "small", "short", "long", "deep", "wide", "full", "partial", "mixed",
    "complex", "simple", "direct", "indirect", "active", "passive", "static", "linear",
    "nonlinear", "convex", "stochastic", "random", "bayesian", "fuzzy", "hybrid",
    "hierarchical", "incremental", "iterative", "recursive", "parallel", "concurrent",
    "continuous", "discrete", "temporal", "spatial", "spatio", "spectral", "visual",
    "audio", "acoustic", "semantic", "syntactic", "structural", "functional", "physical",
    "logical", "statistical", "probabilistic", "deterministic", "computational",
    "theoretical", "practical", "experimental", "numerical", "analytical", "graphical",
    "contextual", "personalized", "collaborative", "cooperative", "collective",
    "adversarial", "generative", "discriminative", "supervised", "unsupervised",
    "predictive", "descriptive", "diagnostic", "prescriptive", "cognitive", "intelligent",
    "artificial", "machine", "computer", "science", "engineering", "technology",
    "language", "natural", "processing", "vision", "speech", "audio", "signal",
}

# Minimal function-only stopwords for BIGRAM construction so phrases like
# "deep learning", "large language", "federated learning", "graph neural", "diffusion models" stay intact!
BIGRAM_STOPWORDS = {
    "a", "an", "the", "of", "in", "for", "to", "and", "on", "with", "by", "from",
    "at", "as", "is", "are", "be", "or", "into", "over", "under", "between", "through",
    "using", "via", "towards", "toward", "without", "within", "about", "across",
    "its", "their", "our", "your", "this", "that", "these", "those", "it", "we", "they",
    "can", "how", "what", "when", "where", "why", "which", "who", "do", "does", "not",
    "no", "de", "la", "en", "der", "die", "und", "des", "les", "et", "du", "para",
    "por", "con", "el", "los", "las", "del", "una", "un", "da", "em", "na", "zur",
    "mit", "von", "fur", "im", "auf", "bei", "aus", "ein", "eine", "einer", "eines",
    "als", "based", "new", "novel", "study", "approach", "method", "case", "part",
}

# Generic non-topical bigrams to exclude from unsupervised ranking
GENERIC_BIGRAMS = {
    "real time", "case study", "state art", "end end", "large scale", "high resolution",
    "high dimensional", "low power", "low cost", "high speed", "high performance",
    "high accuracy", "short term", "long term", "multi objective", "multi modal",
    "multi agent", "multi task", "multi view", "multi scale", "multi hop", "multi class",
    "multi channel", "multi label", "cross domain", "cross modal", "cross lingual",
    "non linear", "two stage", "three dimensional", "fine grained", "open source",
    "data driven", "model based", "feature extraction", "feature selection",
    "performance evaluation", "comparative study", "empirical study", "preliminary study",
    "systematic review", "literature review", "experimental study", "simulation study",
    "time series", "control system", "control systems", "decision making", "problem solving",
    "optimization problem", "scheduling problem", "routing problem", "classification problem",
    "machine learning", "artificial intelligence", "computer vision", "natural language",
    "language processing", "neural network", "neural networks", "deep neural",
    "deep learning", "convolutional neural", "recurrent neural", "reinforcement learning",
    "transfer learning", "federated learning", "representation learning", "contrastive learning",
    "self supervised", "semi supervised", "few shot", "zero shot", "active learning",
    "meta learning", "continual learning", "lifelong learning", "online learning",
    "graph neural", "large language", "language model", "language models",
    "diffusion model", "diffusion models", "foundation model", "foundation models",
    "vision language", "generative adversarial", "adversarial networks", "adversarial network",
    "attention mechanism", "vision transformer", "vision transformers", "prompt tuning",
    "retrieval augmented", "augmented generation", "in context", "chain thought",
    "point cloud", "point clouds", "object detection", "semantic segmentation",
    "image classification", "image segmentation", "image generation", "image restoration",
    "super resolution", "pose estimation", "action recognition", "face recognition",
    "speech recognition", "emotion recognition", "activity recognition", "anomaly detection",
    "intrusion detection", "fault diagnosis", "sentiment analysis", "question answering",
    "machine translation", "text classification", "named entity", "knowledge graph",
    "knowledge graphs", "recommender systems", "recommendation system", "social media",
    "social network", "social networks", "big data", "cloud computing", "edge computing",
    "fog computing", "mobile edge", "internet things", "smart grid", "smart home",
    "smart city", "smart cities", "wireless sensor", "sensor networks", "sensor network",
    "ad hoc", "vehicular ad", "software defined", "defined networking", "network function",
    "fifth generation", "quantum computing", "quantum key", "post quantum",
    "blockchain based", "smart contracts", "smart contract", "digital twin", "digital twins",
    "augmented reality", "virtual reality", "mixed reality", "extended reality",
    "autonomous driving", "autonomous vehicles", "unmanned aerial", "aerial vehicles",
    "brain computer", "computer interface", "medical image", "medical imaging",
    "covid 19", "sars cov", "fake news", "hate speech", "explainable ai",
    "differential privacy", "homomorphic encryption", "zero knowledge",
    "software engineering", "code generation", "vulnerability detection",
    "supply chain", "power grid", "electric vehicle", "electric vehicles",
    "renewable energy", "energy efficiency", "energy consumption", "resource allocation",
    "channel estimation", "beamforming", "massive mimo", "reconfigurable intelligent",
    "intelligent reflecting", "reflecting surface", "non orthogonal", "multiple access",
}
# Wait: we actually WANT topical bigrams like "large language", "diffusion models", "federated learning",
# "graph neural", "covid 19", "big data", "wireless sensor" to be DISCOVERED!
# So ONLY exclude purely structural/boilerplate bigrams:
BOILERPLATE_BIGRAMS = {
    "real time", "case study", "state art", "end end", "large scale", "high resolution",
    "high dimensional", "low power", "low cost", "high speed", "high performance",
    "high accuracy", "short term", "long term", "two stage", "three dimensional",
    "fine grained", "open source", "data driven", "model based", "performance evaluation",
    "comparative study", "empirical study", "preliminary study", "systematic review",
    "literature review", "experimental study", "simulation study", "decision making",
    "problem solving", "optimization problem", "scheduling problem", "routing problem",
    "classification problem", "multi objective", "multi task", "multi view",
    "multi scale", "multi class", "multi channel", "multi label", "non linear",
    "cross domain", "performance analysis", "system design", "design implementation",
    "control system", "control systems", "information system", "information systems",
    "proposed method", "experimental results", "simulation results", "high order",
    "low complexity", "low latency", "high efficiency", "small scale", "full text",
    "next generation", "first order", "second order", "mixed integer", "upper bound",
    "lower bound", "worst case", "best practice", "user experience", "user interface",
    "quality service", "life cycle", "human centered", "work progress", "short paper",
    "poster session", "special session", "invited paper", "keynote speech",
}

# Curated CS Paradigm Waves (regex patterns, case-insensitive, word boundaries)
PARADIGM_PATTERNS = {
    "Deep Learning": r"\b(?:deep learning|deep neural|dnn|cnn|convolutional neural)\b",
    "Reinforcement Learning": r"\b(?:reinforcement learning|q-learning|policy gradient|actor-critic|marl)\b",
    "GAN & Adversarial": r"\b(?:generative adversarial|gans?|adversarial attack|adversarial example|adversarial training)\b",
    "Graph Neural Networks": r"\b(?:graph neural|gnns?|graph convolutional|gcn|graph attention)\b",
    "Transformer & Attention": r"\b(?:transformers?|vision transformer|vit|self-attention|bert|roberta)\b",
    "Federated Learning": r"\b(?:federated learning|federated optimization|fedavg)\b",
    "Diffusion Models": r"\b(?:diffusion model|diffusion models|latent diffusion|stable diffusion|denoising diffusion|score-based generative)\b",
    "LLM & Foundation Models": r"\b(?:large language model|large language models|llms?|chatgpt|gpt-3|gpt-4|foundation model|foundation models|in-context learning|chain-of-thought|retrieval-augmented|rag)\b",
    "AI Agents & Agentic": r"\b(?:llm agent|llm-based agent|ai agent|agentic|multi-agent llm|autonomous agent)\b",
    "Blockchain & Web3": r"\b(?:blockchain|smart contract|smart contracts|cryptocurrency|bitcoin|ethereum|web3|nft)\b",
    "IoT & Edge Computing": r"\b(?:internet of things|iot|edge computing|fog computing|mobile edge)\b",
    "Big Data & Cloud": r"\b(?:big data|cloud computing|mapreduce|hadoop|spark)\b",
    "Quantum Computing": r"\b(?:quantum computing|quantum algorithm|quantum circuit|quantum machine learning|post-quantum|qubit)\b",
}

# GenAI / LLM umbrella pattern for cross-venue spillover analysis
LLM_GENAI_PATTERN = re.compile(
    r"\b(?:large language model|large language models|llms?|chatgpt|gpt-3|gpt-4|"
    r"foundation model|foundation models|diffusion model|diffusion models|"
    r"generative ai|vision-language|multimodal large|retrieval-augmented|"
    r"prompt engineering|prompt tuning|in-context learning|chain-of-thought)\b",
    re.IGNORECASE,
)

# Representative venues across CS subfields for spillover analysis
SPILLOVER_VENUES = [
    ("ACL", "NLP"),
    ("EMNLP", "NLP"),
    ("ICLR", "ML/AI"),
    ("NeurIPS", "ML/AI"),
    ("ICML", "ML/AI"),
    ("AAAI", "ML/AI"),
    ("CVPR", "Vision"),
    ("SIGIR", "IR/Web"),
    ("WWW", "IR/Web"),
    ("CHI", "HCI"),
    ("ICSE", "SE"),
    ("ICASSP", "Speech/Signal"),
    ("INTERSPEECH", "Speech/Signal"),
    ("ICRA", "Robotics"),
    ("IROS", "Robotics"),
    ("ICC", "Networking"),
    ("IGARSS", "Remote Sensing"),
    ("EMBC", "Biomedical"),
]

TOKEN_RE = re.compile(r"[a-z][a-z0-9]+")


def run_unsupervised_burst_discovery(
    df: pd.DataFrame,
    min_total_df: int = 1500,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Discover bursting & declining bigrams across 2015-2025 paper titles."""
    years = sorted(df["year"].unique())
    total_per_year = df.groupby("year").size().to_dict()

    # Document frequency of bigrams per year
    bigram_year_df: dict[str, Counter] = defaultdict(Counter)

    titles = df["title"].astype(str).tolist()
    yrs = df["year"].tolist()

    for title, yr in zip(titles, yrs):
        tokens = TOKEN_RE.findall(title.lower())
        if len(tokens) < 2:
            continue
        seen_bigrams = set()
        for i in range(len(tokens) - 1):
            t1, t2 = tokens[i], tokens[i + 1]
            if t1 in BIGRAM_STOPWORDS or t2 in BIGRAM_STOPWORDS:
                continue
            if len(t1) < 2 or len(t2) < 2:
                continue
            bg = f"{t1} {t2}"
            if bg in BOILERPLATE_BIGRAMS:
                continue
            seen_bigrams.add(bg)
        for bg in seen_bigrams:
            bigram_year_df[bg][yr] += 1

    rows = []
    for term, yr_counts in bigram_year_df.items():
        total_cnt = sum(yr_counts.values())
        if total_cnt < min_total_df:
            continue
        shares = {y: (yr_counts.get(y, 0) / total_per_year[y]) * 100.0 for y in years}
        vals = np.array([shares[y] for y in years])
        early_share = float(np.mean([shares[y] for y in (2015, 2016, 2017)]))
        late_share = float(np.mean([shares[y] for y in (2023, 2024, 2025)]))
        peak_idx = int(np.argmax(vals))
        peak_year = int(years[peak_idx])
        peak_share = float(vals[peak_idx])
        mean_share = float(np.mean(vals))
        std_share = float(np.std(vals)) if np.std(vals) > 1e-9 else 1e-9
        peak_z = (peak_share - mean_share) / std_share

        # Smoothed fold-change & burst score
        eps = 0.002  # 0.002% (~3-4 papers/year smoothing)
        fold_change = (late_share + eps) / (early_share + eps)
        abs_change = late_share - early_share
        # Composite burst score rewards both strong relative surge and real volume
        burst_score = abs_change * np.log2(fold_change) if abs_change > 0 else abs_change * np.log2(1.0 / fold_change)

        row = {
            "term": term,
            "total_papers": int(total_cnt),
            "early_share_pct_15_17": round(early_share, 4),
            "late_share_pct_23_25": round(late_share, 4),
            "abs_change_pp": round(abs_change, 4),
            "fold_change": round(fold_change, 2),
            "peak_year": peak_year,
            "peak_share_pct": round(peak_share, 4),
            "peak_z_score": round(peak_z, 3),
            "burst_score": round(burst_score, 4),
        }
        for y in years:
            row[f"share_{y}"] = round(shares[y], 4)
        rows.append(row)

    all_df = pd.DataFrame(rows)

    # Top rising (sorted by burst_score descending, positive abs_change)
    rising_df = (
        all_df[all_df["abs_change_pp"] > 0]
        .sort_values("burst_score", ascending=False)
        .head(30)
        .reset_index(drop=True)
    )

    # Top declining (sorted by abs_change_pp ascending, fold_change < 0.75)
    declining_df = (
        all_df[(all_df["abs_change_pp"] < 0) & (all_df["fold_change"] < 0.75)]
        .sort_values("abs_change_pp", ascending=True)
        .head(25)
        .reset_index(drop=True)
    )

    # Zeitgeist timeline: top 3 most-peaked terms for each year 2015-2025
    zeitgeist_rows = []
    for y in years:
        sub = all_df[all_df["peak_year"] == y].copy()
        # Rank by peak_z_score * log10(total_papers) to surface iconic, non-tiny peaks
        sub["zeitgeist_score"] = sub["peak_z_score"] * np.log10(sub["total_papers"])
        top_y = sub.sort_values("zeitgeist_score", ascending=False).head(5)
        for rank, (_, r) in enumerate(top_y.iterrows(), 1):
            zeitgeist_rows.append({
                "peak_year": y,
                "rank": rank,
                "term": r["term"],
                "total_papers": int(r["total_papers"]),
                "peak_share_pct": r["peak_share_pct"],
                "peak_z_score": r["peak_z_score"],
            })
    zeitgeist_df = pd.DataFrame(zeitgeist_rows)

    return rising_df, declining_df, zeitgeist_df


def run_paradigm_waves(df: pd.DataFrame) -> pd.DataFrame:
    """Track curated CS research paradigm waves across 2015-2025."""
    years = sorted(df["year"].unique())
    total_per_year = df.groupby("year").size()
    titles_series = df["title"].astype(str)

    records = []
    for name, pattern in PARADIGM_PATTERNS.items():
        mask = titles_series.str.contains(pattern, case=False, regex=True, na=False)
        counts = df.loc[mask].groupby("year").size().reindex(years, fill_value=0)
        shares = (counts / total_per_year) * 100.0
        for y in years:
            records.append({
                "paradigm": name,
                "year": int(y),
                "papers": int(counts.loc[y]),
                "total_year_papers": int(total_per_year.loc[y]),
                "share_pct": round(float(shares.loc[y]), 4),
            })

    waves_df = pd.DataFrame(records)
    return waves_df


# Venue family mapping for conferences split across tracks/volumes in DBLP
VENUE_FAMILY_MAP = {
    "ACL": "ACL",
    "ACL (1)": "ACL",
    "ACL (2)": "ACL",
    "ACL (Findings)": "ACL",
    "ACL/IJCNLP (1)": "ACL",
    "ACL/IJCNLP (2)": "ACL",
    "ACL/IJCNLP (Findings)": "ACL",
    "EMNLP": "EMNLP",
    "EMNLP (1)": "EMNLP",
    "EMNLP (2)": "EMNLP",
    "EMNLP (Findings)": "EMNLP",
    "EMNLP/IJCNLP (1)": "EMNLP",
    "EMNLP/IJCNLP (2)": "EMNLP",
    "EMNLP/IJCNLP (Findings)": "EMNLP",
}


def run_venue_spillover(df: pd.DataFrame) -> pd.DataFrame:
    """Measure yearly LLM/GenAI share (%) across representative CS conferences."""
    venue_names = [v for v, _ in SPILLOVER_VENUES]
    subfield_map = dict(SPILLOVER_VENUES)
    mapped_venue = df["venue"].map(lambda v: VENUE_FAMILY_MAP.get(v, v))
    mask = mapped_venue.isin(venue_names)
    sub = df.loc[mask, ["title", "year"]].copy()
    sub["venue"] = mapped_venue.loc[mask].values
    sub["is_genai"] = sub["title"].astype(str).str.contains(LLM_GENAI_PATTERN, na=False)

    grouped = (
        sub.groupby(["venue", "year"])
        .agg(total_papers=("is_genai", "size"), genai_papers=("is_genai", "sum"))
        .reset_index()
    )
    grouped["genai_share_pct"] = (grouped["genai_papers"] / grouped["total_papers"] * 100.0).round(3)
    grouped["subfield"] = grouped["venue"].map(subfield_map)
    return grouped


def plot_paradigm_waves(waves_df: pd.DataFrame, out_dir: str) -> tuple[str, str]:
    """Two-panel wide figure showing CS Paradigm Waves (2015-2025)."""
    apply_publication_style(base_font_size=12, axes_linewidth=2.0)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15, 5.6))

    # Panel A: Core AI/DL & GenAI Waves (higher share scale)
    panel_a = [
        ("Deep Learning", PALETTE["neutral"], "--", "o", 0),
        ("LLM & Foundation Models", PALETTE["blue_main"], "-", "s", 0),
        ("Transformer & Attention", PALETTE["blue_secondary"], "-", "^", 7),
        ("Reinforcement Learning", PALETTE["teal"], "-", "D", -7),
        ("Graph Neural Networks", PALETTE["violet"], "-", "v", 0),
    ]
    for name, color, ls, marker, y_off in panel_a:
        sub = waves_df[waves_df["paradigm"] == name].sort_values("year")
        lw = 3.0 if name == "LLM & Foundation Models" else 2.2
        ax1.plot(
            sub["year"], sub["share_pct"], label=name, color=color,
            linestyle=ls, marker=marker, markersize=5.5, linewidth=lw
        )
        # Annotate 2025 endpoint with clean vertical separation
        last_x = sub["year"].iloc[-1]
        last_y = sub["share_pct"].iloc[-1]
        ax1.annotate(
            f"{last_y:.2f}%",
            xy=(last_x, last_y),
            xytext=(6, y_off),
            textcoords="offset points",
            va="center",
            fontsize=9.5,
            fontweight="bold" if name == "LLM & Foundation Models" else "normal",
            color=color if color != PALETTE["neutral"] else "#555555",
        )

    ax1.set_title("(a) Core AI & Generative AI Paradigm Waves", pad=10)
    ax1.set_xlabel("Publication Year")
    ax1.set_ylabel("Share of All DBLP Conference Papers (%)")
    ax1.set_xticks(range(2015, 2026))
    ax1.set_xlim(2014.8, 2026.4)
    ax1.legend(loc="upper left", frameon=False, fontsize=10)
    clean_axes(ax1, grid_axis="y")

    # Panel B: Specialized / Boom-Bust / Emerging Waves (finer scale)
    panel_b = [
        ("Diffusion Models", PALETTE["blue_main"], "-", "s"),
        ("Federated Learning", PALETTE["teal"], "-", "^"),
        ("GAN & Adversarial", PALETTE["red_strong"], "-", "o"),
        ("IoT & Edge Computing", PALETTE["green_3"], "-", "D"),
        ("Blockchain & Web3", PALETTE["violet"], "--", "v"),
        ("Big Data & Cloud", PALETTE["red_2"], "--", "x"),
        ("Quantum Computing", "#444444", ":", "P"),
    ]
    for name, color, ls, marker in panel_b:
        sub = waves_df[waves_df["paradigm"] == name].sort_values("year")
        lw = 2.8 if name in ("Diffusion Models", "GAN & Adversarial") else 2.0
        ax2.plot(
            sub["year"], sub["share_pct"], label=name, color=color,
            linestyle=ls, marker=marker, markersize=5.0, linewidth=lw
        )

    ax2.set_title("(b) Boom-Bust & Specialized CS Waves", pad=10)
    ax2.set_xlabel("Publication Year")
    ax2.set_ylabel("Share of All DBLP Conference Papers (%)")
    ax2.set_xticks(range(2015, 2026))
    ax2.set_xlim(2014.8, 2025.4)
    ax2.set_ylim(-0.08, 2.85)
    ax2.legend(loc="upper left", ncol=2, frameon=False, fontsize=9.5)
    clean_axes(ax2, grid_axis="y")

    fig.suptitle(
        "CS Research Paradigm Waves in DBLP Conference Titles (2015–2025, N = 2,000,757 Papers)",
        fontsize=14, fontweight="bold", y=1.02
    )
    out_base = os.path.join(out_dir, "09a_topic_burst_paradigm_waves")
    paths = save_figure(fig, out_base, dpi=300, pad=1.2)
    plt.close(fig)
    return paths


def plot_rising_vs_declining(
    rising_df: pd.DataFrame,
    declining_df: pd.DataFrame,
    out_dir: str,
    top_n: int = 12,
) -> tuple[str, str]:
    """Paired horizontal bar chart of unsupervised Top Rising vs Top Declining bigrams."""
    apply_publication_style(base_font_size=11, axes_linewidth=2.0)

    r_top = rising_df.head(top_n).iloc[::-1]
    d_top = declining_df.head(top_n).iloc[::-1]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15, 5.8))

    # Left: Top Rising
    bars1 = ax1.barh(
        r_top["term"],
        r_top["abs_change_pp"],
        color=PALETTE["blue_main"],
        edgecolor="black",
        linewidth=1.4,
        height=0.72,
    )
    for bar, (_, row) in zip(bars1, r_top.iterrows()):
        w = bar.get_width()
        ax1.text(
            w + 0.03,
            bar.get_y() + bar.get_height() / 2,
            f"+{w:.2f} pp ({row['fold_change']:.0f}x)",
            va="center", ha="left", fontsize=9.5, fontweight="bold", color="#111111"
        )
    ax1.set_title("(a) Top 12 Fastest-Rising Bigrams (2015–17 → 2023–25)", pad=10)
    ax1.set_xlabel("Absolute Share Gain (percentage points)")
    ax1.set_xlim(0, r_top["abs_change_pp"].max() * 1.38)
    clean_axes(ax1, grid_axis="x")

    # Right: Top Declining
    bars2 = ax2.barh(
        d_top["term"],
        d_top["abs_change_pp"].abs(),
        color=PALETTE["red_strong"],
        edgecolor="black",
        linewidth=1.4,
        height=0.72,
        hatch="//",
    )
    for bar, (_, row) in zip(bars2, d_top.iterrows()):
        w = bar.get_width()
        ax2.text(
            w + 0.01,
            bar.get_y() + bar.get_height() / 2,
            f"-{w:.2f} pp ({row['early_share_pct_15_17']:.2f}% → {row['late_share_pct_23_25']:.2f}%)",
            va="center", ha="left", fontsize=9.0, fontweight="bold", color="#111111"
        )
    ax2.set_title("(b) Top 12 Fastest-Declining Bigrams (2015–17 → 2023–25)", pad=10)
    ax2.set_xlabel("Absolute Share Drop (percentage points)")
    ax2.set_xlim(0, d_top["abs_change_pp"].abs().max() * 1.48)
    clean_axes(ax2, grid_axis="x")

    fig.suptitle(
        "Unsupervised Topic Burst Discovery: Biggest Risers vs. Biggest Decliners in DBLP Titles",
        fontsize=14, fontweight="bold", y=1.02
    )
    out_base = os.path.join(out_dir, "09b_topic_burst_rising_vs_declining")
    paths = save_figure(fig, out_base, dpi=300, pad=1.2)
    plt.close(fig)
    return paths


def plot_venue_spillover(spillover_df: pd.DataFrame, out_dir: str) -> tuple[str, str]:
    """Heatmap of LLM/GenAI share (%) across CS subfields (2019-2025)."""
    apply_publication_style(base_font_size=11, axes_linewidth=2.0)

    sub = spillover_df[spillover_df["year"] >= 2019].copy()
    pivot = sub.pivot(index="venue", columns="year", values="genai_share_pct")

    # Sort venues by 2025 share (fallback to 2024 if 2025 not yet indexed)
    sort_key = pivot[2025].fillna(pivot[2024]) if (2025 in pivot.columns and 2024 in pivot.columns) else pivot.iloc[:, -1]
    pivot = pivot.loc[sort_key.sort_values(ascending=False).index]

    subfield_map = dict(SPILLOVER_VENUES)
    ylabels = [f"{v}  ({subfield_map.get(v, '')})" for v in pivot.index]

    fig, ax = plt.subplots(figsize=(11.5, 7.2))
    cmap = plt.cm.YlGnBu.copy()
    cmap.set_bad(color="#EEEEEE")
    masked_vals = np.ma.masked_invalid(pivot.values)
    vmax = max(40.0, float(np.nanmax(pivot.values)))
    im = ax.imshow(masked_vals, aspect="auto", cmap=cmap, vmin=0, vmax=vmax)

    ax.set_xticks(range(len(pivot.columns)))
    ax.set_xticklabels(pivot.columns, fontweight="bold")
    ax.set_yticks(range(len(pivot.index)))
    ax.set_yticklabels(ylabels, fontsize=10.5)
    ax.set_xlabel("Publication Year")
    ax.set_title(
        "Cross-Subfield GenAI / LLM Spillover: % of Conference Papers Mentioning LLM/GenAI (2019–2025)",
        pad=12, fontsize=13, fontweight="bold"
    )

    # Annotate cells
    for i in range(pivot.shape[0]):
        for j in range(pivot.shape[1]):
            val = pivot.values[i, j]
            if np.isnan(val):
                ax.text(j, i, "—", ha="center", va="center", color="#777777", fontsize=9.5)
            else:
                txt_color = "white" if val > vmax * 0.52 else "#111111"
                ax.text(
                    j, i, f"{val:.1f}%",
                    ha="center", va="center",
                    color=txt_color, fontsize=9.0,
                    fontweight="bold" if val >= 10.0 else "normal"
                )

    cbar = fig.colorbar(im, ax=ax, fraction=0.03, pad=0.02)
    cbar.set_label("Share of Papers Mentioning LLM / GenAI (%)", fontweight="bold")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    out_base = os.path.join(out_dir, "09c_topic_burst_venue_llm_spillover")
    paths = save_figure(fig, out_base, dpi=300, pad=1.2)
    plt.close(fig)
    return paths


def run_semantic_drift_and_keyword_rules(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Compute TF-IDF cosine semantic drift (2015-17 vs 2023-25) per venue and hybrid keyword->venue rules."""
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity

    venue_names = [v for v, _ in SPILLOVER_VENUES]
    subfield_map = dict(SPILLOVER_VENUES)
    mapped_venue = df["venue"].map(lambda v: VENUE_FAMILY_MAP.get(v, v))
    mask = mapped_venue.isin(venue_names)
    sub = df.loc[mask, ["title", "year"]].copy()
    sub["venue"] = mapped_venue.loc[mask].values

    early_docs = {}
    late_docs = {}
    for v in venue_names:
        v_sub = sub[sub["venue"] == v]
        e_titles = v_sub[v_sub["year"] <= 2017]["title"].astype(str)
        l_titles = v_sub[v_sub["year"] >= 2023]["title"].astype(str)
        if len(e_titles) >= 100 and len(l_titles) >= 100:
            early_docs[v] = " ".join(e_titles)
            late_docs[v] = " ".join(l_titles)

    valid_venues = list(early_docs.keys())
    corpus = [early_docs[v] for v in valid_venues] + [late_docs[v] for v in valid_venues]
    vec = TfidfVectorizer(stop_words="english", max_features=15000, ngram_range=(1, 2), min_df=2)
    X = vec.fit_transform(corpus)
    n_v = len(valid_venues)

    drift_rows = []
    for i, v in enumerate(valid_venues):
        sim = float(cosine_similarity(X[i], X[n_v + i])[0, 0])
        drift_rows.append({
            "venue": v,
            "subfield": subfield_map.get(v, ""),
            "cosine_sim_early_vs_late": round(sim, 4),
            "semantic_drift": round(1.0 - sim, 4),
        })
    drift_df = pd.DataFrame(drift_rows).sort_values("semantic_drift", ascending=False).reset_index(drop=True)

    # Hybrid Keyword -> Venue Association Rules (across all 2M papers)
    keywords = [
        ("large language model", r"\b(?:large language model|llm|llms)\b"),
        ("diffusion model", r"\b(?:diffusion model|diffusion models|stable diffusion)\b"),
        ("federated learning", r"\bfederated learning\b"),
        ("graph neural network", r"\b(?:graph neural|gnns?|graph convolutional)\b"),
        ("reinforcement learning", r"\breinforcement learning\b"),
        ("autonomous driving", r"\bautonomous driving\b"),
        ("speech recognition", r"\bspeech recognition\b"),
        ("object detection", r"\bobject detection\b"),
        ("remote sensing", r"\bremote sensing\b"),
        ("smart contract", r"\bsmart contracts?\b"),
    ]
    n_total = len(df)
    venue_counts = mapped_venue.value_counts()
    titles_s = df["title"].astype(str)

    kw_rows = []
    for kw_label, pat in keywords:
        kw_mask = titles_s.str.contains(pat, case=False, regex=True, na=False)
        kw_cnt = int(kw_mask.sum())
        if kw_cnt < 500:
            continue
        top_vs = mapped_venue[kw_mask].value_counts().head(3)
        for v, both_cnt in top_vs.items():
            v_cnt = int(venue_counts.get(v, 1))
            conf = both_cnt / kw_cnt
            lift = conf / (v_cnt / n_total)
            kw_rows.append({
                "keyword": kw_label,
                "venue": v,
                "papers_both": int(both_cnt),
                "keyword_papers": kw_cnt,
                "confidence_pct": round(conf * 100.0, 2),
                "lift": round(lift, 2),
            })
    kw_df = pd.DataFrame(kw_rows).sort_values("lift", ascending=False).reset_index(drop=True)
    return drift_df, kw_df


def main():
    parser = argparse.ArgumentParser(description="Topic Burst Analysis on DBLP 2015-2025 titles.")
    parser.add_argument("--input", default="data/processed/dblp_2015_2025_clean.parquet")
    parser.add_argument("--tables-dir", default="tables")
    parser.add_argument("--figures-dir", default="outputs/figures")
    parser.add_argument("--min-df", type=int, default=1500)
    parser.add_argument("--refresh-spillover-and-plots", action="store_true")
    parser.add_argument("--drift-only", action="store_true")
    args = parser.parse_args()

    os.makedirs(args.tables_dir, exist_ok=True)
    os.makedirs(args.figures_dir, exist_ok=True)

    print(f"Loading {args.input} ...")
    df = pd.read_parquet(args.input, columns=["title", "year", "venue"])
    print(f"Loaded {len(df):,} papers across years {df['year'].min()}-{df['year'].max()}.")

    if args.drift_only:
        print("\n[Extra] Computing venue semantic drift & hybrid keyword->venue rules ...")
        drift_df, kw_df = run_semantic_drift_and_keyword_rules(df)
        drift_df.to_csv(os.path.join(args.tables_dir, "topic_burst_venue_semantic_drift.csv"), index=False)
        kw_df.to_csv(os.path.join(args.tables_dir, "topic_burst_keyword_venue_rules.csv"), index=False)
        print("\nVenue Semantic Drift (2015-17 vs 2023-25):")
        print(drift_df.to_string(index=False))
        print("\nTop 15 Hybrid Keyword -> Venue Rules (by Lift):")
        print(kw_df.head(15).to_string(index=False))
        return

    if args.refresh_spillover_and_plots:
        rising_df = pd.read_csv(os.path.join(args.tables_dir, "topic_burst_top_rising.csv"))
        declining_df = pd.read_csv(os.path.join(args.tables_dir, "topic_burst_top_declining.csv"))
        waves_df = pd.read_csv(os.path.join(args.tables_dir, "topic_burst_paradigm_waves.csv"))
    else:
        print("\n[1/3] Running unsupervised bigram burst discovery ...")
        rising_df, declining_df, zeitgeist_df = run_unsupervised_burst_discovery(df, min_total_df=args.min_df)
        rising_df.to_csv(os.path.join(args.tables_dir, "topic_burst_top_rising.csv"), index=False)
        declining_df.to_csv(os.path.join(args.tables_dir, "topic_burst_top_declining.csv"), index=False)
        zeitgeist_df.to_csv(os.path.join(args.tables_dir, "topic_burst_zeitgeist_by_year.csv"), index=False)

        print("\nTop 15 Fastest-Rising Bigrams:")
        print(rising_df[["term", "total_papers", "early_share_pct_15_17", "late_share_pct_23_25", "abs_change_pp", "fold_change", "peak_year"]].head(15).to_string(index=False))

        print("\nTop 12 Fastest-Declining Bigrams:")
        print(declining_df[["term", "total_papers", "early_share_pct_15_17", "late_share_pct_23_25", "abs_change_pp", "fold_change", "peak_year"]].head(12).to_string(index=False))

        print("\n[2/3] Tracking curated CS paradigm waves ...")
        waves_df = run_paradigm_waves(df)
        waves_df.to_csv(os.path.join(args.tables_dir, "topic_burst_paradigm_waves.csv"), index=False)

        wave_summary = []
        for name, grp in waves_df.groupby("paradigm"):
            grp = grp.sort_values("year")
            peak_row = grp.loc[grp["share_pct"].idxmax()]
            wave_summary.append({
                "paradigm": name,
                "total_papers": int(grp["papers"].sum()),
                "share_2015_pct": grp.loc[grp["year"] == 2015, "share_pct"].iloc[0],
                "share_2025_pct": grp.loc[grp["year"] == 2025, "share_pct"].iloc[0],
                "peak_year": int(peak_row["year"]),
                "peak_share_pct": peak_row["share_pct"],
            })
        wave_summary_df = pd.DataFrame(wave_summary).sort_values("share_2025_pct", ascending=False)
        wave_summary_df.to_csv(os.path.join(args.tables_dir, "topic_burst_paradigm_summary.csv"), index=False)
        print("\nParadigm Waves Summary:")
        print(wave_summary_df.to_string(index=False))

    print("\n[3/3] Computing cross-venue GenAI/LLM spillover ...")
    spillover_df = run_venue_spillover(df)
    spillover_df.to_csv(os.path.join(args.tables_dir, "topic_burst_venue_spillover.csv"), index=False)
    piv_25 = spillover_df[spillover_df["year"].isin([2021, 2023, 2024, 2025])].pivot(
        index=["venue", "subfield"], columns="year", values="genai_share_pct"
    ).sort_values(2025, ascending=False)
    print("\nCross-Venue GenAI/LLM Share (%) 2021 vs 2023-2025:")
    print(piv_25.to_string())

    print("\nGenerating publication-ready figures ...")
    p1 = plot_paradigm_waves(waves_df, args.figures_dir)
    p2 = plot_rising_vs_declining(rising_df, declining_df, args.figures_dir)
    p3 = plot_venue_spillover(spillover_df, args.figures_dir)
    print("Saved figures:", p1, p2, p3)


if __name__ == "__main__":
    main()
