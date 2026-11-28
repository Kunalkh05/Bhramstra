"""
Safe keyboard interaction primitives for BRAHMASTRA TUI.
Builds on prompt_toolkit and Rich with strict secret-masking and cancellation handling.
"""

from typing import Any, List, Optional, Tuple
import shutil
from prompt_toolkit.shortcuts import prompt
from prompt_toolkit.validation import Validator
from prompt_toolkit.key_binding import KeyBindings, merge_key_bindings
from prompt_toolkit.formatted_text import to_formatted_text, ANSI
from rich.console import Console
from rich.panel import Panel
from rich.text import Text
from rich.box import ASCII, ROUNDED

console = Console()


def _render_choice_panel(
    title: str,
    options: List[Tuple[str, str, Any]],
    selected_idx: Optional[int],
    width: int = 80,
    max_visible: int = 7,
) -> Panel:
    """Render an option list with a visible cursor and keyboard hint row."""
    content = Text()
    current_idx = selected_idx if selected_idx is not None and 0 <= selected_idx < len(options) else None
    if not options:
        content.append("No choices available.\n", style="yellow")
    else:
        if current_idx is None:
            start = 0
        else:
            start = max(0, min(current_idx - max_visible // 2, len(options) - max_visible))
        end = min(len(options), start + max_visible)
        for idx in range(start, end):
            selected = idx == current_idx
            content.append("❯ " if selected else "  ", style="bold cyan" if selected else "dim")
            content.append(f"{idx + 1:>2}. ", style="bold yellow" if selected else "dim")
            # Treat labels as plain text so provider/model values cannot inject Rich markup.
            content.append(str(options[idx][1]), style="bold white" if selected else "white")
            content.append("\n")
        if len(options) > max_visible:
            content.append(f"  Showing {start + 1}–{end} of {len(options)} choices\n", style="dim")
    content.append("↑/↓ move · Enter select · type a number or first letter · Esc cancel", style="dim")
    return Panel(
        content,
        title=title,
        border_style="cyan",
        box=ASCII if width < 60 else ROUNDED,
        width=min(max(width, 40), 100),
        expand=False,
    )


def _render_search_picker_panel(
    title: str,
    options: List[Tuple[str, str, Any]],
    query: str,
    selected_idx: int,
    width: int = 80,
    max_visible: int = 7,
) -> Tuple[Panel, List[int]]:
    """Render a searchable, arrow-key selectable option picker."""
    cleaned = (query or "").strip().lower().lstrip("/")
    tokens = cleaned.split()
    prefix_matches: List[int] = []
    matches: List[int] = []
    for idx, (option_id, label, _value) in enumerate(options):
        searchable = f"{option_id} {label}".lower()
        if not tokens or all(token in searchable for token in tokens):
            if cleaned and (option_id.lower().startswith(cleaned) or str(label).lower().startswith(cleaned)):
                prefix_matches.append(idx)
            else:
                matches.append(idx)
    indices = prefix_matches + matches
    content = Text()
    content.append("Filter: ", style="bold")
    content.append(query or "(all choices)", style="bold cyan")
    content.append("\n\n")
    if not indices:
        content.append("No choices match. Change the filter or press Esc.\n", style="yellow")
    else:
        selected_idx = max(0, min(selected_idx, len(indices) - 1))
        start = max(0, min(selected_idx - max_visible // 2, len(indices) - max_visible))
        end = min(len(indices), start + max_visible)
        for display_idx in range(start, end):
            option_idx = indices[display_idx]
            selected = display_idx == selected_idx
            content.append("❯ " if selected else "  ", style="bold cyan" if selected else "dim")
            content.append(str(options[option_idx][1]), style="bold white" if selected else "white")
            content.append("\n")
        if len(indices) > max_visible:
            content.append(f"  Showing {start + 1}–{end} of {len(indices)} matches\n", style="dim")
    content.append("↑/↓ move · Enter select · type to filter · Esc cancel", style="dim")
    return (
        Panel(
            content,
            title=title,
            border_style="cyan",
            box=ASCII if width < 60 else ROUNDED,
            width=min(max(width, 40), 100),
            expand=False,
        ),
        indices,
    )


class UserCancelledOperation(Exception):
    """Raised when the user cancels a prompt via Esc or Ctrl+C."""
    pass


def prompt_text(
    message: str,
    default: str = "",
    validator: Optional[Validator] = None,
    key_bindings: Optional[KeyBindings] = None,
    choices: Optional[List[Tuple[str, str, Any]]] = None,
) -> str:
    """
    Prompt the user for standard text input.
    Returns stripped string or raises UserCancelledOperation.
    """
    if choices is not None:
        # Shared path for approval cards: show a highlighted choice list, while
        # keeping the familiar prompt_text contract for callers.
        selected = prompt_choice(message, choices, default_idx=0)
        return str(selected)

    kb = KeyBindings()

    @kb.add("escape")
    def _(event):
        event.app.exit(result=None)

    all_kb = merge_key_bindings([kb, key_bindings]) if key_bindings is not None else kb

    try:
        prefix = f"{message} [{default}]: " if default else f"{message}: "
        res = prompt(
            prefix,
            default=default,
            validator=validator,
            key_bindings=all_kb,
        )
        if res is None:
            raise UserCancelledOperation("Input cancelled")
        return res.strip()
    except (KeyboardInterrupt, EOFError):
        raise UserCancelledOperation("Operation cancelled by user")


def prompt_secret(message: str) -> str:
    """
    Prompt for sensitive credential input with masking (is_password=True).
    Guarantees secrets are never displayed or stored in history.
    """
    kb = KeyBindings()

    @kb.add("escape")
    def _(event):
        event.app.exit(result=None)

    try:
        res = prompt(
            f"{message}: ",
            is_password=True,
            key_bindings=kb,
        )
        if res is None:
            raise UserCancelledOperation("User pressed Esc")
        trimmed = res.strip()
        if not trimmed:
            raise ValueError("Secret cannot be empty.")
        return trimmed
    except (KeyboardInterrupt, EOFError):
        raise UserCancelledOperation("Secret input cancelled")


def prompt_confirm(message: str, default: bool = False) -> bool:
    """Show Yes/No as keyboard-selectable choices with a safe default."""
    choices = [("yes", "Yes", True), ("no", "No", False)]
    try:
        return prompt_choice(message, choices, default_idx=0 if default else 1)
    except (KeyboardInterrupt, EOFError, UserCancelledOperation):
        return False


def prompt_picker(
    title: str,
    options: List[Tuple[str, str, Any]],
    current_value: Any = None,
    initial_query: str = "",
    max_visible: int = 7,
) -> Any:
    """Open a searchable picker with a visible cursor and arrow-key selection."""
    if not options:
        raise ValueError("No options available for selection.")

    selected_idx = next(
        (idx for idx, (_key, _label, value) in enumerate(options) if value == current_value),
        0,
    )
    previous_query = initial_query
    kb = KeyBindings()

    def filtered_indices(query: str) -> List[int]:
        nonlocal selected_idx, previous_query
        if query != previous_query:
            previous_query = query
            selected_idx = 0
        _panel, indices = _render_search_picker_panel(
            title,
            options,
            query,
            selected_idx,
            width=shutil.get_terminal_size((80, 24)).columns,
            max_visible=max_visible,
        )
        if indices:
            selected_idx = max(0, min(selected_idx, len(indices) - 1))
        return indices

    @kb.add("escape")
    def _cancel(event):
        event.app.exit(result=None)

    @kb.add("up")
    def _up(event):
        nonlocal selected_idx
        indices = filtered_indices(event.app.current_buffer.text)
        if indices:
            selected_idx = (selected_idx - 1) % len(indices)

    @kb.add("down")
    def _down(event):
        nonlocal selected_idx
        indices = filtered_indices(event.app.current_buffer.text)
        if indices:
            selected_idx = (selected_idx + 1) % len(indices)

    @kb.add("enter")
    def _select(event):
        indices = filtered_indices(event.app.current_buffer.text)
        if indices:
            original_idx = indices[selected_idx]
            event.app.exit(result=f"__BRAHMASTRA_PICK__:{original_idx}")

    def get_toolbar():
        from prompt_toolkit.application.current import get_app
        try:
            query = get_app().current_buffer.text
        except Exception:
            query = initial_query
        filtered_indices(query)
        panel, _indices = _render_search_picker_panel(
            title,
            options,
            query,
            selected_idx,
            width=shutil.get_terminal_size((80, 24)).columns,
            max_visible=max_visible,
        )
        with console.capture() as capture:
            console.print(panel)
        return to_formatted_text(ANSI(capture.get()))

    message = "Filter choices (↑/↓ move · Enter select · Esc cancel): "
    try:
        try:
            result = prompt(
                message,
                default=initial_query,
                key_bindings=kb,
                bottom_toolbar=get_toolbar,
            )
        except TypeError as exc:
            # Keep simple prompt mocks and alternate prompt wrappers usable.
            if "bottom_toolbar" not in str(exc):
                raise
            result = prompt(message, default=initial_query, key_bindings=kb)
    except (KeyboardInterrupt, EOFError):
        raise UserCancelledOperation("Selection cancelled by user")

    if result is None:
        raise UserCancelledOperation("Selection cancelled")
    if isinstance(result, str) and result.startswith("__BRAHMASTRA_PICK__:"):
        selected = result.partition(":")[2]
        if selected.isdigit() and 0 <= int(selected) < len(options):
            return options[int(selected)][2]
        return None

    # Supports tests, prompt wrappers, and a directly typed exact model ID.
    cleaned = str(result).strip()
    if cleaned.isdigit() and 1 <= int(cleaned) <= len(options):
        return options[int(cleaned) - 1][2]
    matches = _render_search_picker_panel(title, options, cleaned, 0, max_visible=max_visible)[1]
    return options[matches[0]][2] if matches else None


def prompt_choice(
    title: str,
    options: List[Tuple[str, str, Any]],
    default_idx: int = 0,
) -> Any:
    """
    Display a keyboard-navigable list of options with arrow keys and numeric selection.
    options: List of tuples (identifier, label, return_value)
    Returns selected return_value or raises UserCancelledOperation.
    """
    if not options:
        raise ValueError("No options available for selection.")

    console.print(f"\n[bold cyan]{title}[/bold cyan]")
    for idx, (_opt_id, label, _opt_val) in enumerate(options, start=1):
        console.print(f"  [bold yellow]{idx}[/bold yellow]) {label}")

    kb = KeyBindings()
    total_options = len(options)

    @kb.add("escape")
    def _(event):
        event.app.exit(result=None)

    @kb.add("up")
    def _(event):
        buf_text = event.app.current_buffer.text.strip()
        if buf_text.isdigit():
            cur_num = int(buf_text)
            cur_idx = cur_num - 1 if 1 <= cur_num <= total_options else -1
        else:
            cur_idx = -1

        if cur_idx == -1:
            next_idx = total_options - 1
        else:
            next_idx = (cur_idx - 1) % total_options

        event.app.current_buffer.text = str(next_idx + 1)
        event.app.current_buffer.cursor_position = len(event.app.current_buffer.text)

    @kb.add("down")
    def _(event):
        buf_text = event.app.current_buffer.text.strip()
        if buf_text.isdigit():
            cur_num = int(buf_text)
            cur_idx = cur_num - 1 if 1 <= cur_num <= total_options else -1
        else:
            cur_idx = -1

        if cur_idx == -1:
            next_idx = 0
        else:
            next_idx = (cur_idx + 1) % total_options

        event.app.current_buffer.text = str(next_idx + 1)
        event.app.current_buffer.cursor_position = len(event.app.current_buffer.text)

    def get_toolbar():
        from prompt_toolkit.application.current import get_app
        try:
            raw = get_app().current_buffer.text.strip()
        except Exception:
            raw = ""
        selected = default_idx
        if raw.isdigit() and 1 <= int(raw) <= total_options:
            selected = int(raw) - 1
        elif raw:
            normalized = raw.lower()
            exact = [
                idx
                for idx, option in enumerate(options)
                if normalized in (option[0].lower(), option[1].lower(), str(option[2]).lower())
            ]
            initials = [
                idx
                for idx, option in enumerate(options)
                if normalized in (option[0][:1].lower(), option[1][:1].lower(), str(option[2])[:1].lower())
            ]
            if exact:
                selected = exact[0]
            elif len(initials) == 1:
                selected = initials[0]
        panel = _render_choice_panel(
            title,
            options,
            selected,
            width=shutil.get_terminal_size((80, 24)).columns,
        )
        with console.capture() as capture:
            console.print(panel)
        return to_formatted_text(ANSI(capture.get()))

    while True:
        try:
            prompt_message = f"Enter selection (1-{len(options)}, Esc to return): "
            try:
                choice_str = prompt(
                    prompt_message,
                    key_bindings=kb,
                    bottom_toolbar=get_toolbar,
                )
            except TypeError as exc:
                if "bottom_toolbar" not in str(exc):
                    raise
                choice_str = prompt(prompt_message, key_bindings=kb)
            if choice_str is None:
                raise UserCancelledOperation("Selection cancelled")
            choice_str = choice_str.strip()
            if not choice_str:
                return options[default_idx][2]
            if choice_str.isdigit():
                idx = int(choice_str) - 1
                if 0 <= idx < len(options):
                    return options[idx][2]
                console.print(f"[red]Please enter a valid number between 1 and {len(options)}[/red]")
                continue

            normalized = choice_str.lower()
            exact = [
                option[2]
                for option in options
                if normalized in (option[0].lower(), option[1].lower(), str(option[2]).lower())
            ]
            if exact:
                return exact[0]
            initials = [
                option[2]
                for option in options
                if normalized == option[0][:1].lower()
                or normalized == option[1][:1].lower()
                or normalized == str(option[2])[:1].lower()
            ]
            if len(initials) == 1:
                return initials[0]
            console.print("[red]Choose a listed option, enter its number, or use its first letter.[/red]")
        except ValueError:
            console.print("[red]Invalid selection.[/red]")
        except (KeyboardInterrupt, EOFError):
            raise UserCancelledOperation("Selection cancelled")
