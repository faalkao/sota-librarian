"""Domain facets for high-recall topic workspaces.

Stage 8 starts with a deterministic low-emission rice profile. The data shape is
kept generic so later stages can add additional domain profiles without changing
workspace or ranking storage.
"""

from __future__ import annotations

LOW_EMISSION_RICE_TOPIC = "Effectively Scale Sustainable Low-Emission Rice Systems"

CORE_FACETS = [
    "low-emission rice",
    "sustainable rice systems",
    "climate-smart rice",
    "rice methane mitigation",
    "paddy methane mitigation",
    "greenhouse gas emissions rice",
    "low-carbon rice",
    "net-zero rice",
]

INTERVENTION_FACETS = [
    "alternate wetting and drying",
    "AWD",
    "mid-season drainage",
    "water-saving irrigation",
    "direct seeded rice",
    "mechanized direct seeded rice",
    "site-specific nutrient management",
    "nitrogen-use efficiency",
    "fertilizer deep placement",
    "rice straw management",
    "residue management",
]

MRV_GHG_FACETS = [
    "MRV rice methane",
    "IPCC Tier 2 rice methane",
    "IPCC Tier 3 rice cultivation",
    "DNDC rice methane",
    "LandscapeDNDC rice",
    "CH4MOD rice methane",
    "emission factors rice methane",
    "national GHG inventory rice",
    "carbon credit rice AWD",
    "rice methane carbon market",
]

SCALING_FACETS = [
    "scaling AWD rice",
    "adoption alternate wetting drying rice",
    "farmer adoption low emission rice",
    "extension low emission rice",
    "cooperatives low emission rice",
    "rice value chain low emission",
    "cost benefit AWD rice",
    "marginal abatement cost rice methane",
    "policy low emission rice",
]

GEOGRAPHY_FACETS = [
    "Vietnam low emission rice",
    "Mekong Delta methane rice",
    "Southeast Asia low emission rice",
    "South Asia AWD rice methane",
    "Bangladesh AWD rice",
    "India rice methane mitigation",
    "China rice methane mitigation",
    "Philippines low emission rice",
]

PROGRAMME_FACETS = [
    "Vietnam one million hectare low emission rice",
    "Mekong Delta low emission rice",
    "Sustainable Rice Platform",
    "SRP rice",
]

EXCLUSION_TERMS = [
    "non-rice",
    "wheat",
    "maize",
    "medical",
    "non-agricultural",
    "upland forest carbon",
    "livestock methane",
    "generic carbon market",
    "remote sensing only",
]

ACRONYMS = {
    "AWD": "alternate wetting and drying",
    "DSR": "direct seeded rice",
    "mDSR": "mechanized direct seeded rice",
    "MRV": "measurement reporting verification",
    "GHG": "greenhouse gas",
    "NUE": "nitrogen-use efficiency",
    "SRP": "Sustainable Rice Platform",
}

SYNONYMS = {
    "low-emission rice": ["low emission rice", "low-carbon rice", "climate-smart rice", "sustainable rice"],
    "rice methane": ["paddy methane", "methane emissions from rice", "CH4 rice"],
    "AWD": ["alternate wetting and drying", "alternate wetting drying", "controlled irrigation"],
    "MRV": ["measurement reporting verification", "carbon accounting", "GHG accounting"],
}


def default_inclusion_criteria() -> str:
    return """Include evidence about rice or paddy systems that addresses at least one of: low-emission practices, methane/GHG mitigation, MRV/GHG accounting, scaling/adoption, economics, policy/programme design, or implementation pathways."""


def default_exclusion_criteria() -> str:
    return """Exclude generic rice yield papers without low-emission relevance; non-rice methane papers; generic climate-smart agriculture without rice-specific evidence; irrigation papers with no emissions/sustainability/scaling link; remote-sensing-only papers without rice/GHG/MRV/scaling relevance; and general carbon-market papers unrelated to agriculture/rice/MRV."""
