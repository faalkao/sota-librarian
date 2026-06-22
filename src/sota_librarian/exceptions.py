"""Project-specific exceptions."""


class SOTALibrarianError(Exception):
    """Base exception for SOTA Librarian."""


class ConfigError(SOTALibrarianError):
    """Raised when configuration cannot be loaded or validated."""


class DatabaseError(SOTALibrarianError):
    """Raised for database initialisation or access problems."""


class NotImplementedStageError(SOTALibrarianError):
    """Raised when a later-stage capability is called in Stage 0."""
