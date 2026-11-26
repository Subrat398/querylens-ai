"""Read-only SQL guardrails to prevent destructive queries or SQL injection."""

from __future__ import annotations

import re
from typing import Tuple

FORBIDDEN_KEYWORDS = (
    "DROP",
    "DELETE",
    "UPDATE",
    "INSERT",
    "ALTER",
    "CREATE",
    "REPLACE",
    "TRUNCATE",
    "ATTACH",
    "DETACH",
    "PRAGMA",
    "VACUUM",
    "REINDEX",
    "GRANT",
    "REVOKE",
)

_FORBIDDEN_PATTERN = re.compile(
    r"\b(" + "|".join(FORBIDDEN_KEYWORDS) + r")\b",
    flags=re.IGNORECASE,
)


def _strip_comments_and_strings(sql: str) -> str:
    """Remove SQL comments and string literals before keyword scanning."""
    # Remove /* ... */ block comments
    cleaned = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    # Remove -- ... line comments
    cleaned = re.sub(r"--[^\n]*", " ", cleaned)
    # Replace single-quoted and double-quoted literals with empty quotes
    cleaned = re.sub(r"'(?:''|[^'])*'", "''", cleaned)
    return cleaned


def validate_read_only_sql(sql: str) -> Tuple[bool, str]:
    """Validate that a SQL string is a single, read-only SELECT or CTE query.

    Returns:
        (is_safe, reason)
    """
    if not sql or not sql.strip():
        return False, "Blocked: Empty SQL query."

    stripped = sql.strip()
    # Strip leading/trailing comments first to check actual statement start
    no_comments = re.sub(r"/\*.*?\*/", " ", stripped, flags=re.DOTALL)
    no_comments = re.sub(r"--[^\n]*", " ", no_comments).strip()

    if not no_comments:
        return False, "Blocked: SQL contains only comments."

    # Allow a single trailing semicolon, then check for stacked statements
    body = no_comments[:-1].strip() if no_comments.endswith(";") else no_comments
    scan_text = _strip_comments_and_strings(body)

    if ";" in scan_text:
        return False, "Blocked: Multiple SQL statements (stacked queries) are not allowed."

    # Must begin with SELECT or WITH (CTE)
    first_token_match = re.match(r"^\s*([A-Za-z_]+)", scan_text)
    if not first_token_match:
        return False, "Blocked: Query must start with SELECT or WITH."

    first_token = first_token_match.group(1).upper()
    if first_token not in {"SELECT", "WITH"}:
        return False, f"Blocked: Only read-only SELECT/WITH queries are allowed (got {first_token})."

    forbidden_match = _FORBIDDEN_PATTERN.search(scan_text)
    if forbidden_match:
        keyword = forbidden_match.group(1).upper()
        return False, f"Blocked: Forbidden SQL keyword '{keyword}' detected."

    return True, "PASS: Verified single read-only SELECT query."
