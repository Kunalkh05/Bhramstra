"""
Safe keyboard interaction primitives for BRAHMASTRA TUI.
Builds on prompt_toolkit and Rich with strict secret-masking and cancellation handling.
"""

from typing import Any, List, Optional, Tuple
from prompt_toolkit.shortcuts import prompt
from prompt_toolkit.validation import Validator
from prompt_toolkit.key_binding import KeyBindings
from rich.console import Console

console = Console()


class UserCancelledOperation(Exception):
    """Raised when the user cancels a prompt via Esc or Ctrl+C."""
    pass


def prompt_text(
    message: str,
    default: str = "",
    validator: Optional[Validator] = None,
) -> str:
    """
    Prompt the user for standard text input.
    Returns stripped string or raises UserCancelledOperation.
    """
    kb = KeyBindings()

    @kb.add("escape")
    def _(event):
        event.app.exit(result=None)

    try:
        prefix = f"{message} [{default}]: " if default else f"{message}: "
        res = prompt(
            prefix,
            default=default,
            validator=validator,
            key_bindings=kb,
        )
        if res is None:
            raise UserCancelledOperation("User pressed Esc")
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
    """
    Explicit confirmation prompt with default safe fallback.
    e.g. 'Revoke credential? [y/N]: '
    """
    options = "[Y/n]" if default else "[y/N]"
    full_prompt = f"{message} {options}: "
    kb = KeyBindings()

    @kb.add("escape")
    def _(event):
        event.app.exit(result=None)

    try:
        res = prompt(full_prompt, key_bindings=kb)
        if res is None:
            return False
        cleaned = res.strip().lower()
        if not cleaned:
            return default
        return cleaned in ("y", "yes")
    except (KeyboardInterrupt, EOFError):
        return False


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

    @kb.add("escape")
    def _(event):
        event.app.exit(result=None)

    while True:
        try:
            choice_str = prompt(
                f"Enter selection (1-{len(options)}, Esc to return): ",
                key_bindings=kb,
            )
            if choice_str is None:
                raise UserCancelledOperation("Selection cancelled")
            choice_str = choice_str.strip()
            if not choice_str:
                return options[default_idx][2]
            idx = int(choice_str) - 1
            if 0 <= idx < len(options):
                return options[idx][2]
            console.print(f"[red]Please enter a valid number between 1 and {len(options)}[/red]")
        except ValueError:
            console.print("[red]Invalid input. Enter a numeric choice.[/red]")
        except (KeyboardInterrupt, EOFError):
            raise UserCancelledOperation("Selection cancelled")
