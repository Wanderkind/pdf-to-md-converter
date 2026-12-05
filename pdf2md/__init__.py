# SPDX-License-Identifier: AGPL-3.0-or-later
"""pdf2md: layout-preserving PDF to Markdown conversion."""
from .converter import Options, Result, convert, convert_file, verify

__all__ = ["Options", "Result", "convert", "convert_file", "verify"]
__version__ = "0.1.0"
