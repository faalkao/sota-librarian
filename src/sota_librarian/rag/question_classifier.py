"""Deterministic question classification for local evidence retrieval.

Stage 5 intentionally avoids LLM-only behaviour. The classifier is lightweight
and rule-based so retrieval decisions remain auditable.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class QuestionClassification:
    question_type: str
    section_preferences: list[str]
    intent_terms: list[str]
    explanation: str


def classify_question(question: str) -> QuestionClassification:
    text = question.lower()
    section_preferences: list[str] = []
    intent_terms: list[str] = []

    if any(term in text for term in ["method", "approach", "architecture", "model", "pipeline"]):
        question_type = "method_comparison"
        section_preferences = ["methods", "method", "body"]
        intent_terms = ["method", "approach", "architecture", "model"]
    elif any(term in text for term in ["dataset", "benchmark", "data", "corpus"]):
        question_type = "dataset_benchmark"
        section_preferences = ["methods", "results", "body"]
        intent_terms = ["dataset", "benchmark", "data"]
    elif any(term in text for term in ["limitation", "gap", "challenge", "future work", "weakness"]):
        question_type = "limitations_gaps"
        section_preferences = ["discussion", "conclusion", "body"]
        intent_terms = ["limitation", "gap", "challenge", "future"]
    elif any(term in text for term in ["sota", "state of the art", "important", "main paper", "key paper"]):
        question_type = "sota_overview"
        section_preferences = ["abstract", "introduction", "body"]
        intent_terms = ["foundation", "sota", "benchmark", "model"]
    elif any(term in text for term in ["result", "performance", "accuracy", "metric", "improve"]):
        question_type = "results"
        section_preferences = ["results", "discussion", "body"]
        intent_terms = ["results", "performance", "metric", "improve"]
    else:
        question_type = "general"
        section_preferences = ["abstract", "body", "introduction"]
        intent_terms = []

    return QuestionClassification(
        question_type=question_type,
        section_preferences=section_preferences,
        intent_terms=intent_terms,
        explanation=f"Rule-based classification as {question_type}.",
    )
