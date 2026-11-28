"""
Menu definition and renderer for BRAHMASTRA TUI.
"""

from dataclasses import dataclass
from typing import Callable, List, Optional
from prompt_toolkit.key_binding import KeyBindings
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.text import Text
from rich.style import Style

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


def _format_cell(text: Optional[str]) -> Text:
    """
    Format cell content safely.
    Renders valid Rich markup if present; falls back cleanly to plain Text
    if markup parsing fails or if dynamic text contains unmatched tags or invalid styles.
    """
    if text is None:
        return Text("")
    if not isinstance(text, str):
        text = str(text)
    try:
        t = Text.from_markup(text)
        for span in t.spans:
            if isinstance(span.style, str):
                Style.parse(span.style)
        return t
    except Exception:
        return Text(text)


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

        query = query or ""
        indices = filter_menu_items(self.items, query)

        if not indices:
            msg = Text()
            msg.append("No actions found matching '", style="yellow")
            msg.append(query, style="yellow bold")
            msg.append("'. Press Esc or enter a new query.", style="yellow")
            console.print(Panel(msg, title="Search Filter"))
            return

        for display_num, orig_idx in enumerate(indices, start=1):
            item = self.items[orig_idx]
            table.add_row(str(display_num), _format_cell(item.label), _format_cell(item.description))

        header = Text()
        try:
            parsed_title = Text.from_markup(self.title or "")
            if not parsed_title.spans:
                parsed_title.stylize("bold green")
            header.append_text(parsed_title)
        except Exception:
            header.append(str(self.title or ""), style="bold green")

        if query:
            header.append(" ")
            header.append(f"(Filter: '{query}')", style="dim")

        subtitle = Text.from_markup(r"[dim]Select number, \[/] to filter, Esc to go back, Ctrl+C to exit[/dim]")
        console.print(Panel(table, title=header, subtitle=subtitle))

    def interact(self) -> Optional[MenuItem]:
        """
        Prompt the user to select an item or trigger search.
        Returns the chosen MenuItem or None if cancelled/Esc.
        """
        query = ""
        while True:
            self.render(query=query)
            indices = filter_menu_items(self.items, query)

            kb = KeyBindings()
            if indices:
                total_indices = len(indices)

                @kb.add("up")
                def _(event):
                    buf_text = event.app.current_buffer.text.strip()
                    if buf_text.isdigit():
                        cur_num = int(buf_text)
                        cur_idx = cur_num - 1 if 1 <= cur_num <= total_indices else -1
                    else:
                        cur_idx = -1

                    if cur_idx == -1:
                        next_idx = total_indices - 1
                    else:
                        next_idx = (cur_idx - 1) % total_indices

                    event.app.current_buffer.text = str(next_idx + 1)
                    event.app.current_buffer.cursor_position = len(event.app.current_buffer.text)

                @kb.add("down")
                def _(event):
                    buf_text = event.app.current_buffer.text.strip()
                    if buf_text.isdigit():
                        cur_num = int(buf_text)
                        cur_idx = cur_num - 1 if 1 <= cur_num <= total_indices else -1
                    else:
                        cur_idx = -1

                    if cur_idx == -1:
                        next_idx = 0
                    else:
                        next_idx = (cur_idx + 1) % total_indices

                    event.app.current_buffer.text = str(next_idx + 1)
                    event.app.current_buffer.cursor_position = len(event.app.current_buffer.text)

            try:
                raw_input = prompt_text(
                    "Select action (number or '/' to search, Esc to exit/back)",
                    key_bindings=kb,
                )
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

            if not indices:
                query = raw_input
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
