"""Venue/source query helpers for rice systems and agriculture sources."""

VENUE_ALIASES = {
    "agriculture_ecosystems_environment": ["Agriculture Ecosystems & Environment", "Agriculture, Ecosystems & Environment"],
    "field_crops_research": ["Field Crops Research"],
    "agricultural_water_management": ["Agricultural Water Management"],
    "paddy_water_environment": ["Paddy and Water Environment"],
    "mitigation_adaptation": ["Mitigation and Adaptation Strategies for Global Change"],
    "climatic_change": ["Climatic Change"],
    "science_total_environment": ["Science of The Total Environment"],
}


def build_venue_queries(base_terms: list[str]) -> list[str]:
    queries: list[str] = []
    for aliases in VENUE_ALIASES.values():
        for alias in aliases:
            for term in base_terms[:4]:
                queries.append(f'{term} source:"{alias}"')
    return queries
