"""Record envelope shared by every ledger-style agent.

record_type is the only thing that changes between agents:
  objection | commitment | permit_outcome   (community objection ledger, built now)
  deadline | completeness_finding           (future agents, same envelope + gates)
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

RecordType = Literal["objection", "commitment", "permit_outcome", "deadline", "completeness_finding"]


class CandidateRecord(BaseModel):
    record_type: RecordType
    project_id: str
    quote: str = Field(..., description="VERBATIM text copied from the document. No paraphrase.")
    char_start: Optional[int] = Field(None, description="Optional hint: offset where the quote starts")
    theme: str
    secondary_themes: list[str] = Field(default_factory=list)
    claim: str = Field(..., description="One-sentence neutral summary of what the quote asserts")
    stance: Optional[str] = None
    sentiment: Optional[float] = Field(None, ge=-1, le=1)
    stakeholder_type: str = "unknown"
    attributed_to: Optional[str] = Field(None, description="Only for public bodies/officials/orgs")
    commitment_kind: Optional[str] = None
    outcome_kind: Optional[str] = None
    event_date: Optional[str] = None
    milestone_id: Optional[str] = None

    @field_validator("quote", "claim")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()


class Judgment(BaseModel):
    record_id: str
    supports_claim: bool
    theme_ok: bool
    type_ok: bool = Field(..., description="Right record_type/stance (e.g. really an objection)")
    score: float = Field(..., ge=0, le=1)
    verdict: Literal["accept", "revise", "reject"]
    rationale: str


class Link(BaseModel):
    from_record_id: str
    to_record_id: str
    link_type: Literal["ADDRESSED_BY", "RESULTED_IN", "RELATES_TO"]
    rationale: str
