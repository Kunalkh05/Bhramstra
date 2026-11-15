"""
Navigation stack and state manager for BRAHMASTRA TUI.
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class NavigationFrame:
    """Represents a single level in the TUI navigation stack."""
    name: str
    context: Dict[str, Any] = field(default_factory=dict)

    @property
    def screen_id(self) -> str:
        """Alias for name for convenience."""
        return self.name

    @property
    def state(self) -> Dict[str, Any]:
        """Alias for context for convenience."""
        return self.context


class NavigationStack:
    """
    Manages push/pop transitions between menus and screens.
    Enables Esc/Back functionality to return to previous menus reliably.
    """

    def __init__(self, root_name: Optional[str] = None):
        self._stack: List[NavigationFrame] = [NavigationFrame(name=root_name)] if root_name else []

    def push(self, name: str, context: Optional[Dict[str, Any]] = None) -> None:
        """Push a new screen onto the navigation stack."""
        self._stack.append(NavigationFrame(name=name, context=context or {}))

    def pop(self) -> Optional[NavigationFrame]:
        """
        Pop the current screen and return to the parent.
        """
        if self._stack:
            return self._stack.pop()
        return None

    def peek(self) -> Optional[NavigationFrame]:
        """Return the current top frame without removing it."""
        if self._stack:
            return self._stack[-1]
        return None

    @property
    def current(self) -> Optional[NavigationFrame]:
        """Return the current top frame."""
        return self.peek()

    def is_empty(self) -> bool:
        """Check if navigation stack is empty."""
        return len(self._stack) == 0

    @property
    def depth(self) -> int:
        """Return the depth of the navigation stack."""
        return len(self._stack)

    @property
    def is_root(self) -> bool:
        """Check if currently at the root menu."""
        return len(self._stack) <= 1

    @property
    def breadcrumbs(self) -> str:
        """Return string of breadcrumbs e.g. 'Main Menu > Credentials'."""
        return " > ".join(f.name for f in self._stack)

    def clear_to_root(self) -> None:
        """Pop all screens back to the root menu."""
        if self._stack:
            self._stack = self._stack[:1]
