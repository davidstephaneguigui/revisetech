"""Regulator review views, re-exported for the URL configuration."""

from .dashboard import regulator_chapter_detail, regulator_dashboard
from .examination import compare_sequences, regulator_sequence_exam
from .validation import (
    invalidate_sequence,
    reject_sequence,
    submit_content,
    validate_content,
    validate_sequence,
)

__all__ = [
    "compare_sequences",
    "invalidate_sequence",
    "regulator_chapter_detail",
    "regulator_dashboard",
    "regulator_sequence_exam",
    "reject_sequence",
    "submit_content",
    "validate_content",
    "validate_sequence",
]
