"""Display formatting helpers shared by services and UI."""

from __future__ import annotations


def format_size(size: int) -> str:
    """Format a byte count as B / KB / MB."""
    if size >= 1024 * 1024:
        return f"{size / (1024 * 1024):.1f} MB"
    if size >= 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size} B"
