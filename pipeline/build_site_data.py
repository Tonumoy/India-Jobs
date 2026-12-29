"""
Merge occupations master + LLM scores into a compact `data.json` at the
repo root that the frontend treemap consumes.

Schema (kept minimal — keys are short for smaller JSON over the wire):
{
  "meta": {...},
  "sectors": [
    {
      "n": "Sector name",
      "ch": [
        { "n": "Occupation", "s": "slug", "v": value,
          "ai": ai_score, "h": hire, "p": pay, "e": edu,
          "src": "source citation", "r": "LLM rationale" },
        ...
      ]
    },
    ...
  ]
}

Usage:
  uv run python pipeline/build_site_data.py
"""

from __future__ import annotations
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).parent.parent
DATA_DIR = ROOT / "data"


def _summarise_models(scores: dict) -> str:
    """Return a human-readable summary of which models produced the scores.

    Skips the `_meta` row (seed/calibration metadata) so the summary reflects
    real LLM output, not the stale seed label. Example outputs:
      "openai/gpt-oss-120b:free (244/244)"
      "openai/gpt-oss-120b:free (213) + nvidia/nemotron-3-super-120b-a12b:free (30) + 1 other"
    """
    models = Counter(
        v.get("model", "unknown")
        for k, v in scores.items()
        if not k.startswith("_") and isinstance(v, dict)
    )
    if not models:
        return "n/a"
    top = models.most_common(3)
    total = sum(models.values())
    if len(models) == 1:
        m, c = top[0]
        return f"{m} ({c}/{total})"
    parts = [f"{m} ({c})" for m, c in top]
    extra = len(models) - len(top)
    if extra > 0:
        parts.append(f"{extra} other")
    return " + ".join(parts)


def _last_updated(scores: dict, out: Path, fallback: str) -> str:
    """Date of the newest score. Rebuilding the site must not make it look fresh."""
    dates = [v["scored_at"][:10] for k, v in scores.items()
             if not k.startswith("_") and isinstance(v, dict) and v.get("scored_at")]
    if dates:
        return max(dates)
    # Older scores carry no date: keep whatever the site already shows.
    try:
        return json.loads(out.read_text(encoding="utf-8"))["meta"]["last_updated"]
    except (OSError, ValueError, KeyError):
        return fallback


def main():
    out = ROOT / "data.json"
    with open(DATA_DIR / "occupations.json") as f:
        bundle = json.load(f)

    scores_path = DATA_DIR / "scores.json"
    if scores_path.exists():
        scores = json.loads(scores_path.read_text(encoding="utf-8"))
    else:
        scores = {}
        print("[warn] data/scores.json not found — AI exposure layer will be missing.")
        print("       Run `uv run python pipeline/score.py` first.")

    # Group occupations by sector, preserving insertion order from occupations.json
    by_sector: dict[str, list] = defaultdict(list)
    for occ in bundle["occupations"]:
        sc = scores.get(occ["slug"], {})
        by_sector[occ["sector"]].append({
            "n": occ["name"],
            "s": occ["slug"],
            "v": occ["value"],
            "ai": sc.get("score"),
            "h": occ["hire"],
            "p": occ["pay"],
            "e": occ["edu"],
            "src": occ["source"],
            "u": occ.get("source_url", ""),
            "r": sc.get("rationale", ""),
        })

    site_data = {
        "meta": {
            "total_occupations": len(bundle["occupations"]),
            "total_sectors": len(by_sector),
            "total_workforce_covered": sum(o["value"] for o in bundle["occupations"]),
            # Date of the newest LLM score, not the date of this build.
            "last_updated": _last_updated(scores, out, bundle["meta"]["last_updated"]),
            "dataset_curated": bundle["meta"]["last_updated"],
            "scoring_models": _summarise_models(scores),
            "edu_codes": bundle["meta"]["edu_codes"],
            "hire_codes": bundle["meta"]["hire_codes"],
        },
        "sectors": [
            {"n": name, "ch": occs}
            for name, occs in by_sector.items()
        ],
    }

    out.write_text(json.dumps(site_data, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {out} ({out.stat().st_size:,} bytes, {len(bundle['occupations'])} occupations).")


if __name__ == "__main__":
    main()
