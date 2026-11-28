"""
Search and filtering engine for BRAHMASTRA TUI menus.
"""

from typing import Any, List, Sequence
from dataclasses import dataclass


@dataclass
class SearchResult:
    """Represents a matched menu item with relevance scoring."""
    index: int
    score: int


def filter_menu_items(
    items: Sequence[Any],
    query: str,
) -> List[int]:
    """
    Filter menu items by title, description, or keyword matches.
    Returns list of matching indices in original item sequence.
    """
    if not query or not query.strip():
        return list(range(len(items)))

    tokens = query.lower().strip().split()
    matched_indices: List[int] = []

    for idx, item in enumerate(items):
        label = getattr(item, "label", str(item)).lower()
        desc = getattr(item, "description", "").lower()
        item_id = getattr(item, "id", "").lower()
        combined = f"{label} {desc} {item_id}"

        if all(token in combined for token in tokens):
            matched_indices.append(idx)

    return matched_indices
