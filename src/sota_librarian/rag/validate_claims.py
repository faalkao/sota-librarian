"""Citation and claim validation for Stage 5."""

from __future__ import annotations

from dataclasses import dataclass

from sota_librarian.rag.evidence_pack import EvidencePack


@dataclass(slots=True)
class ValidationResult:
    supported_claims: int
    unsupported_claims: int
    citation_support_rate: float
    details: list[dict]

    def to_dict(self) -> dict:
        return {
            "supported_claims": self.supported_claims,
            "unsupported_claims": self.unsupported_claims,
            "citation_support_rate": self.citation_support_rate,
            "details": self.details,
        }


def validate_claims(claims: list[dict], pack: EvidencePack) -> ValidationResult:
    evidence_by_key = {item.citation_key: item for item in pack.items}
    details = []
    supported = 0
    unsupported = 0
    for claim in claims:
        key = claim.get("citation_key")
        evidence = evidence_by_key.get(key)
        if evidence and claim.get("evidence_id") == evidence.evidence_id:
            supported += 1
            details.append({"claim": claim.get("claim"), "supported": True, "citation_key": key, "evidence_id": evidence.evidence_id})
        else:
            unsupported += 1
            details.append({"claim": claim.get("claim"), "supported": False, "citation_key": key, "problem": "missing_or_mismatched_evidence"})
    total = supported + unsupported
    rate = supported / total if total else 1.0
    return ValidationResult(
        supported_claims=supported,
        unsupported_claims=unsupported,
        citation_support_rate=round(rate, 4),
        details=details,
    )
