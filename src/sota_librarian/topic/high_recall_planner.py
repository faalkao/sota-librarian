"""High-recall query planning for Stage 8 topic workspaces."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from sota_librarian.topic import facets


@dataclass(frozen=True)
class QueryFamily:
    family: str
    queries: list[str]
    source_hints: list[str] = field(default_factory=list)
    description: str | None = None


@dataclass(frozen=True)
class HighRecallQueryPlan:
    topic: str
    profile: str
    core_facets: list[str]
    intervention_facets: list[str]
    mrv_ghg_facets: list[str]
    scaling_facets: list[str]
    geography_facets: list[str]
    programme_facets: list[str]
    synonyms: dict[str, list[str]]
    acronyms: dict[str, str]
    exclusion_terms: list[str]
    query_families: list[QueryFamily]
    source_specific_queries: dict[str, list[str]]

    def to_dict(self) -> dict:
        d = asdict(self)
        d["query_families"] = [asdict(q) for q in self.query_families]
        return d

    def write(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")


def build_low_emission_rice_query_plan(topic: str) -> HighRecallQueryPlan:
    core_queries = [
        "low-emission rice",
        "low emission rice",
        "sustainable rice systems",
        "climate-smart rice",
        "rice methane mitigation",
        "paddy methane mitigation",
        "greenhouse gas emissions rice",
        "low-carbon rice",
        "net-zero rice",
        "decarbonising rice systems",
    ]
    awd_queries = [
        "alternate wetting and drying",
        "AWD rice methane",
        "mid-season drainage rice methane",
        "water-saving irrigation rice methane",
        "irrigation management paddy methane",
        "controlled irrigation rice emissions",
    ]
    nutrient_residue = [
        "nitrogen-use efficiency rice greenhouse gas",
        "site-specific nutrient management rice emissions",
        "fertilizer deep placement rice methane nitrous oxide",
        "rice straw management methane",
        "residue management paddy greenhouse gas",
    ]
    direct_seeded = [
        "direct seeded rice greenhouse gas",
        "mechanized direct seeded rice emissions",
        "mDSR low emission rice",
        "rice establishment method methane",
    ]
    mrv = [
        "MRV rice methane",
        "IPCC Tier 2 rice methane",
        "IPCC Tier 3 rice cultivation",
        "DNDC rice methane Vietnam",
        "LandscapeDNDC rice",
        "CH4MOD rice methane",
        "emission factors rice methane",
        "national GHG inventory rice Vietnam",
        "carbon credit rice AWD",
        "rice methane carbon market",
    ]
    scaling = [
        "scaling AWD rice",
        "adoption alternate wetting drying rice",
        "farmer adoption low emission rice",
        "extension low emission rice",
        "cooperatives low emission rice",
        "rice value chain low emission",
        "cost benefit AWD rice",
        "marginal abatement cost rice methane",
        "policy low emission rice",
        "Vietnam one million hectare low emission rice",
        "Mekong Delta low emission rice",
    ]
    geography = list(facets.GEOGRAPHY_FACETS)
    families = [
        QueryFamily("core_low_emission_rice", core_queries, ["openalex", "semantic_scholar", "crossref"]),
        QueryFamily("awd_water_management", awd_queries, ["openalex", "semantic_scholar", "crossref", "core"]),
        QueryFamily("nutrient_residue_management", nutrient_residue, ["openalex", "crossref", "semantic_scholar"]),
        QueryFamily("direct_seeding_mechanisation", direct_seeded, ["openalex", "crossref"]),
        QueryFamily("mrv_ghg_accounting", mrv, ["openalex", "semantic_scholar", "crossref", "datacite"]),
        QueryFamily("scaling_adoption_economics_policy", scaling, ["openalex", "semantic_scholar", "crossref"]),
        QueryFamily("geography_specific", geography, ["openalex", "crossref", "manual_curated"]),
    ]
    source_specific = {
        "openalex": core_queries[:4] + mrv[:3] + scaling[:3] + geography[:2],
        "semantic_scholar": core_queries[:3] + awd_queries[:3] + mrv[:4],
        "crossref": core_queries[:3] + awd_queries[:2] + scaling[:4],
        "pubmed": ["rice methane", "paddy methane", "rice greenhouse gas"],
        "europe_pmc": ["rice methane", "paddy greenhouse gas"],
        "datacite": ["rice methane dataset", "AWD rice dataset", "GHG rice dataset"],
        "core": core_queries[:3] + awd_queries[:3],
        "manual_curated": ["IRRI low emission rice", "CGIAR low emission rice", "Vietnam low emission rice programme"],
        "google_scholar_manual": core_queries[:5] + scaling[:5],
    }
    return HighRecallQueryPlan(
        topic=topic,
        profile="low_emission_rice",
        core_facets=list(facets.CORE_FACETS),
        intervention_facets=list(facets.INTERVENTION_FACETS),
        mrv_ghg_facets=list(facets.MRV_GHG_FACETS),
        scaling_facets=list(facets.SCALING_FACETS),
        geography_facets=list(facets.GEOGRAPHY_FACETS),
        programme_facets=list(facets.PROGRAMME_FACETS),
        synonyms=facets.SYNONYMS,
        acronyms=facets.ACRONYMS,
        exclusion_terms=list(facets.EXCLUSION_TERMS),
        query_families=families,
        source_specific_queries=source_specific,
    )


def load_plan(path: Path) -> HighRecallQueryPlan:
    data = json.loads(path.read_text(encoding="utf-8"))
    families = [QueryFamily(**q) for q in data.get("query_families", [])]
    return HighRecallQueryPlan(
        topic=data["topic"],
        profile=data.get("profile", "low_emission_rice"),
        core_facets=data.get("core_facets", []),
        intervention_facets=data.get("intervention_facets", []),
        mrv_ghg_facets=data.get("mrv_ghg_facets", []),
        scaling_facets=data.get("scaling_facets", []),
        geography_facets=data.get("geography_facets", []),
        programme_facets=data.get("programme_facets", []),
        synonyms=data.get("synonyms", {}),
        acronyms=data.get("acronyms", {}),
        exclusion_terms=data.get("exclusion_terms", []),
        query_families=families,
        source_specific_queries=data.get("source_specific_queries", {}),
    )
