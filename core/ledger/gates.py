"""Deterministic validation gates (no LLM). Every candidate record passes through all of them.

The evidence gate is the important one: the quote must be found VERBATIM in the stored document
text. Offsets are computed by code, never trusted from the model. The only tolerance is
typographic: whitespace runs, curly vs straight quotes, dash variants and soft hyphens.
The stored quote is always the exact slice doc_text[char_start:char_end].
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import date

from core import config

_TYPO = str.maketrans({
    "‘": "'", "’": "'", "‚": "'", "‛": "'", "′": "'",
    "“": '"', "”": '"', "„": '"', "″": '"',
    "–": "-", "—": "-", "‒": "-", "−": "-",
    " ": " ",
})


def _norm_with_map(s: str) -> tuple[str, list[int]]:
    """Normalise typography + collapse whitespace, keeping a map back to original offsets."""
    out, idx = [], []
    prev_space = False
    for i, ch in enumerate(s):
        if ch == "­":  # soft hyphen
            continue
        ch = ch.translate(_TYPO)
        if ch.isspace():
            if prev_space:
                continue
            ch, prev_space = " ", True
        else:
            prev_space = False
        out.append(ch)
        idx.append(i)
    return "".join(out), idx


def norm(s: str) -> str:
    return _norm_with_map(s)[0].strip()


def quote_hash(project_id: str, record_type: str, quote: str) -> str:
    return hashlib.sha256(f"{project_id}|{record_type}|{norm(quote).lower()}".encode()).hexdigest()[:32]


def anchor(doc_text: str, quote: str, hint: int | None = None) -> tuple[int, int, str] | None:
    """Locate `quote` in `doc_text`. Returns (start, end, method) or None."""
    q = quote.strip()
    if not q:
        return None
    # 1. exact; prefer the occurrence nearest the hint
    hits = [m.start() for m in re.finditer(re.escape(q), doc_text)]
    if hits:
        s = min(hits, key=lambda h: abs(h - hint)) if hint is not None else hits[0]
        return s, s + len(q), "exact" if len(hits) == 1 or hint is None else "exact_nearest_hint"
    # 2. typography/whitespace-normalised, mapped back to original offsets
    nd, idx = _norm_with_map(doc_text)
    nq = norm(q)
    hits = [m.start() for m in re.finditer(re.escape(nq), nd)]
    if not hits:
        return None
    if hint is not None:
        s_n = min(hits, key=lambda h: abs(idx[h] - hint))
    else:
        s_n = hits[0]
    start = idx[s_n]
    end = idx[s_n + len(nq) - 1] + 1
    return start, end, "normalized_typography"


@dataclass
class GateResult:
    gate: str
    passed: bool
    detail: str = ""


# Title-case phrases ending in these are documents, plans, zones or bodies, not people.
_INSTITUTIONAL = {"Plan", "Plans", "Amendment", "Mitigation", "District", "Group", "Zone", "Zones", "Residential",
                  "Management", "Response", "Rights", "Analysis", "Order", "Council", "Department", "Office",
                  "Commission", "Committee", "Board", "Agreement", "Program", "Assessment", "Report", "Study",
                  "Fund", "Road", "Highway", "Creek", "River", "Valley", "Reservation", "Exhibit", "Center",
                  "Coordination", "Protection", "Services", "Use", "Farm", "Land", "Energy", "Storage", "Facility"}
_NAME_RX = re.compile(r"\b([A-Z][a-z]+(?:\s+[A-Z]\.)?\s+[A-Z][a-z]{2,})\b")


def _private_name_suspects(text: str, project: dict, attributed_to: str | None) -> list[str]:
    allowed = {a.lower() for a in project.get("allowed_proper_nouns", [])}
    from core.tools.entities import all_aliases

    allowed |= {a.lower() for a in all_aliases(project)}
    for k in ("name", "developer", "applicant"):
        if project.get(k):
            allowed.add(str(project[k]).lower())
    if attributed_to:
        allowed.add(attributed_to.lower())
    out = []
    for m in _NAME_RX.finditer(text):
        cand = m.group(1)
        low = cand.lower()
        if any(low in a or a in low for a in allowed):
            continue
        # common sentence-initial capitalised pairs that are not names
        if cand.split()[0] in {"The", "This", "That", "Some", "Many", "Several", "Local", "County", "State",
                               "Residents", "Resident", "Commenter", "Landowner", "Applicant", "Developer"}:
            continue
        if cand.split()[-1] in _INSTITUTIONAL or cand.split()[0] in _INSTITUTIONAL:
            continue
        out.append(cand)
    return out


def run_gates(rec: dict, doc: dict, existing_hashes: set[str],
              pipeline: str = "objection_ledger") -> tuple[list[GateResult], dict]:
    """Apply every gate. Returns (results, computed_fields) where computed_fields holds the
    code-computed char_start/char_end/quote/anchor_method/quote_hash."""
    tax = config.taxonomy(pipeline)
    projects = config.projects()
    out: list[GateResult] = []
    computed: dict = {"quote_hash": quote_hash(rec["project_id"], rec["record_type"], rec["quote"])}

    # 1. evidence: verbatim quote located in stored document text
    a = anchor(doc["text"] or "", rec["quote"], rec.get("char_start"))
    if a:
        s, e, method = a
        computed.update(char_start=s, char_end=e, quote=doc["text"][s:e], anchor_method=method)
        out.append(GateResult("evidence_verbatim", True, f"{method} @ {s}-{e}"))
    else:
        computed.update(char_start=None, char_end=None, quote=rec["quote"], anchor_method="not_found")
        out.append(GateResult("evidence_verbatim", False, "quote not found verbatim in document text"))

    # 2. quote carries meaning
    words = len(rec["quote"].split())
    out.append(GateResult("quote_substantive", len(rec["quote"]) >= 25 and words >= 5,
                          f"{len(rec['quote'])} chars / {words} words"))

    # 3. project resolved and present in this document
    pid = rec["project_id"]
    doc_projects = [p for p in (doc.get("project_ids") or "").split(",") if p]
    ok = pid in projects and pid in doc_projects
    out.append(GateResult("project_resolved", ok, f"doc projects={doc_projects or 'none'}"))

    # 4. controlled vocabularies
    themes = tax["themes"]
    bad = [t for t in [rec["theme"], *rec.get("secondary_themes", [])] if t not in themes]
    st_ok = rec.get("stakeholder_type") in tax["stakeholder_types"]
    out.append(GateResult("taxonomy", not bad and st_ok,
                          ("unknown themes: " + ", ".join(bad) if bad else "")
                          + ("" if st_ok else f" unknown stakeholder_type {rec.get('stakeholder_type')}")))

    # 5. type-specific fields
    rt = rec["record_type"]
    if rt == "objection":
        ok, why = rec.get("stance") in tax["stances"], f"stance={rec.get('stance')}"
    elif rt == "commitment":
        ok = rec.get("commitment_kind") in tax["commitment_kinds"] and rec.get("stakeholder_type") == "developer"
        why = f"kind={rec.get('commitment_kind')} stakeholder={rec.get('stakeholder_type')} (must be developer)"
    elif rt == "permit_outcome":
        ok = rec.get("outcome_kind") in tax["outcome_kinds"]
        why = f"outcome_kind={rec.get('outcome_kind')}"
    elif rt == "deadline":
        ok, why = bool(rec.get("event_date")), f"event_date={rec.get('event_date')} (required)"
    else:
        ok, why = True, "n/a"
    out.append(GateResult("type_fields", ok, why))

    # 6. dates sane
    def _valid(d: str | None) -> bool:
        if not d:
            return True
        try:
            v = date.fromisoformat(str(d)[:10])
            return date(2000, 1, 1) <= v <= date(2040, 12, 31)
        except ValueError:
            return False

    pub_ok = not doc.get("published_at") or str(doc["published_at"])[:10] <= date.today().isoformat()
    out.append(GateResult("dates_valid", _valid(rec.get("event_date")) and pub_ok,
                          f"event_date={rec.get('event_date')} published_at={doc.get('published_at')}"))

    # 7. attribution policy: no named private individuals
    st_public = tax["stakeholder_types"].get(rec.get("stakeholder_type"), {}).get("public", False)
    problems = []
    if rec.get("attributed_to") and not st_public:
        problems.append(f"attributed_to set for non-public stakeholder_type {rec.get('stakeholder_type')}")
    if pid in projects and not st_public:  # names are only a risk on private-stakeholder records
        sus = _private_name_suspects(rec["claim"], projects[pid], rec.get("attributed_to"))
        if sus:
            problems.append("possible private names in claim: " + ", ".join(sus))
    out.append(GateResult("attribution_policy", not problems, "; ".join(problems)))

    # 8. not a duplicate of an existing record
    dup = computed["quote_hash"] in existing_hashes
    out.append(GateResult("not_duplicate", not dup, "duplicate quote for this project/type" if dup else ""))

    return out, computed
