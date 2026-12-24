"""Regulator review views, re-exported for the URL configuration."""

from .dashboard import regulator_chapter_detail, regulator_dashboard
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
    "regulator_dashboard",
    "reject_sequence",
    "submit_content",
    "validate_content",
]
