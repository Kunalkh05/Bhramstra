"""
Menu definition and renderer for BRAHMASTRA TUI.
"""

from dataclasses import dataclass
from typing import Callable, List, Optional
from rich.console import Console
from rich.table import Table
from rich.panel import Panel

from brahmastra.tui.search import filter_menu_items
from brahmastra.tui.prompts import prompt_text, UserCancelledOperation

console = Console()


@dataclass
class MenuItem:
    """Represents an actionable menu item."""
    id: str
    label: str
    description: str
    handler: Optional[Callable[[], None]] = None
    is_exit: bool = False

    @property
    def key(self) -> str:
        return self.id

    @property
    def title(self) -> str:
        return self.label


class Menu:
    """Renders and operates an interactive menu with search capability."""

    def __init__(self, title: str, items: List[MenuItem], description: str = ""):
        self.title = title
        self.items = items
        self.description = description

    def render(self, query: str = "") -> None:
        """Render menu items in a formatted Rich table."""
        table = Table(show_header=True, header_style="bold cyan", border_style="dim", expand=True)
        table.add_column("#", style="bold yellow", width=4, justify="right")
        table.add_column("Command / Action", style="bold white", width=30)
        table.add_column("Description", style="dim")

        indices = filter_menu_items(self.items, query)

        if not indices:
            console.print(Panel(f"[yellow]No actions found matching '{query}'. Press Esc or enter a new query.[/yellow]", title="Search Filter"))
            return

        for display_num, orig_idx in enumerate(indices, start=1):
            item = self.items[orig_idx]
            table.add_row(str(display_num), item.label, item.description)

        header = f"[bold green]{self.title}[/bold green]"
        if query:
            header += f" [dim](Filter: '{query}')[/dim]"
        console.print(Panel(table, title=header, subtitle="[dim]Select number, [/] to filter, Esc to go back, Ctrl+C to exit[/dim]"))

    def interact(self) -> Optional[MenuItem]:
        """
        Prompt the user to select an item or trigger search.
        Returns the chosen MenuItem or None if cancelled/Esc.
        """
        query = ""
        while True:
            self.render(query=query)
            indices = filter_menu_items(self.items, query)

            try:
                raw_input = prompt_text("Select action (number or '/' to search, Esc to exit/back)")
            except UserCancelledOperation:
                return None

            if not raw_input:
                continue

            if raw_input.startswith("/"):
                query = raw_input[1:].strip()
                continue

            if raw_input == "clear":
                query = ""
                continue

            try:
                num = int(raw_input)
                if 1 <= num <= len(indices):
                    selected_idx = indices[num - 1]
                    return self.items[selected_idx]
                console.print(f"[red]Please select a number between 1 and {len(indices)}[/red]")
            except ValueError:
                # Treat non-numeric as search query for maximum convenience
                query = raw_input
