"""Regulator review views, re-exported for the URL configuration."""

from .dashboard import (
    regulator_chapter_detail,
    regulator_results,
    regulator_to_validate,
    regulator_validated,
)
from .examination import compare_sequences
from .validation import (
    invalidate_sequence,
    reject_sequence,
    submit_content,
    validate_content,
)

__all__ = [
    "compare_sequences",
    "invalidate_sequence",
    "regulator_chapter_detail",
    "regulator_results",
    "regulator_to_validate",
    "regulator_validated",
    "reject_sequence",
    "submit_content",
    "validate_content",
]
