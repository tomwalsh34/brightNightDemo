"""Deterministic entity resolution: map project aliases (official names, applicant subsidiaries,
local place names) to a single project_id. Claude only looks at the `ambiguous` bucket.

  "Deschutes Solar", "DECH bn", "Juniper Flat(s)" + context  -> DSB
  "BrightNight" alone                                        -> ambiguous (DSB? Biglow?)

Rules per project:
  * any `project` alias                    -> match
  * a `place` alias + a `company` alias    -> match
  * a `place` alias + >=2 context terms    -> match
  * `company` aliases alone                -> ambiguous (developer has several projects)
"""
from __future__ import annotations

import re
from collections import Counter

from core import config

TIERS = ("project", "place", "company")


def _rx(alias: str) -> re.Pattern:
    return re.compile(r"(?<![A-Za-z0-9])" + re.escape(alias).replace(r"\ ", r"\s+") + r"(?![A-Za-z0-9])", re.I)


def resolve(text: str) -> dict:
    """Return {'projects': [...], 'ambiguous': [...]} with per-alias hit counts and the rule that fired."""
    projects, ambiguous = [], []
    for pid, p in config.projects().items():
        hits: Counter = Counter()
        tier_of = {}
        for tier in TIERS:
            for alias in p["aliases"].get(tier, []) or []:
                n = len(_rx(alias).findall(text))
                if n:
                    hits[alias] = n
                    tier_of[alias] = tier
        if not hits:
            continue
        tiers = set(tier_of.values())
        context = sum(1 for t in p.get("context_terms", []) if _rx(t).search(text))
        if "project" in tiers:
            rule = "project_alias"
        elif "place" in tiers and "company" in tiers:
            rule = "place_alias+company"
        elif "place" in tiers and context >= 2:
            rule = "place_alias+context"
        else:
            rule = None
        entry = {"project_id": pid, "aliases": dict(hits), "tiers": sorted(tiers),
                 "context_terms_found": context, "rule": rule or "insufficient"}
        (projects if rule else ambiguous).append(entry)
    # a company-only signal for a project is moot if another project matched on its own name
    matched = {e["project_id"] for e in projects}
    ambiguous = [a for a in ambiguous if not matched or a["tiers"] != ["company"]]
    return {"projects": projects, "ambiguous": ambiguous}


def all_aliases(project: dict) -> list[str]:
    return [a for t in TIERS for a in (project["aliases"].get(t) or [])]


def alias_rows() -> list[dict]:
    return [{"project_id": pid, "alias": a, "strength": t}
            for pid, p in config.projects().items() for t in TIERS for a in (p["aliases"].get(t) or [])]
