"""Deterministic lexical profile for low-emission rice systems."""

from __future__ import annotations

RICE_TERMS = ["rice", "paddy", "oryza", "lowland rice", "irrigated rice", "rice cultivation"]
LOW_EMISSION_TERMS = [
    "methane", "ch4", "greenhouse gas", "ghg", "emission", "low-emission", "low emission",
    "low-carbon", "carbon", "mitigation", "nitrous oxide", "n2o",
]
INTERVENTION_TERMS = [
    "alternate wetting", "awd", "mid-season drainage", "water-saving", "irrigation",
    "direct seeded", "dsr", "nutrient", "nitrogen", "fertilizer", "straw", "residue",
]
MRV_TERMS = ["mrv", "measurement reporting", "ipcc", "tier 1", "tier 2", "tier 3", "dndc", "landscapedndc", "ch4mod", "emission factor", "inventory", "carbon accounting", "verification"]
SCALING_TERMS = ["scaling", "scale", "adoption", "farmer", "extension", "cooperative", "service provider", "programme", "program", "policy", "implementation", "value chain"]
ECONOMICS_TERMS = ["cost", "benefit", "profit", "income", "economic", "abatement", "transaction cost", "carbon finance", "credit"]
GEOGRAPHY_TERMS = ["vietnam", "mekong", "southeast asia", "south asia", "bangladesh", "india", "china", "philippines", "thailand", "cambodia"]
NEGATIVE_TERMS = ["wheat", "maize", "livestock", "forest", "medical", "upland forest", "cattle", "enteric", "non-rice", "urban"]
POLICY_REPORT_TERMS = ["programme", "program", "policy", "guideline", "report", "strategy", "roadmap"]

HIGH_QUALITY_SOURCE_HINTS = [
    "nature", "science", "pnas", "global change biology", "agriculture ecosystems", "field crops",
    "agricultural water management", "climatic change", "ipcc", "irri", "cgiar", "fao", "world bank",
]
