"""
Compatibility shims for different Python versions.

This module provides compatibility utilities for features that vary across
Python versions.
"""

import sys


if sys.version_info >= (3, 11):
    from enum import StrEnum
else:
    from enum import Enum

    class StrEnum(str, Enum):
        """Minimal backport of StrEnum for Python < 3.11."""

        pass


__all__ = ["StrEnum"]
