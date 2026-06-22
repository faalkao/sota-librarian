"""Prompt templates for future LLM-backed Stage 5+ synthesis.

The Stage 5 MVP uses deterministic extractive synthesis. These templates define
how a later local/cloud LLM layer must behave without changing the EvidencePack
contract.
"""

ANSWER_SYNTHESIS_PROMPT = """\
You are an evidence-grounded scientific synthesis assistant.
Use only the evidence pack. Do not invent papers, authors, datasets, metrics, or results.
Every major claim must cite evidence IDs from the pack.
If evidence is weak or absent, say so.

Question:\n{question}\n\nEvidence pack:\n{evidence_pack}\n"""

CLAIM_VALIDATION_PROMPT = """\
Check whether each claim is supported by the cited evidence.
Return JSON with supported=true/false/partial, evidence_ids, problem, and suggested_revision.
"""
