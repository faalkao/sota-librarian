"""Rule lists for deterministic role classification.

The lists are intentionally visible and editable. Future stages may make these
configurable or augment them with LLM-assisted JSON classification, but the
rules remain the auditable default.
"""

from sota_librarian.roles.classifier import classify_role, RoleResult

__all__ = ["classify_role", "RoleResult"]
