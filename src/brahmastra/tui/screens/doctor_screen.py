"""
Doctor diagnostic health check screen for BRAHMASTRA TUI.
"""

from rich.console import Console
from rich.panel import Panel
from brahmastra.cli.commands.doctor import run_doctor
from brahmastra.tui.prompts import prompt_text, UserCancelledOperation

console = Console()


def render_doctor_screen() -> None:
    """Run system diagnostics and display the results."""
    console.print(Panel("[bold cyan]System Diagnostics & Capabilities Check[/bold cyan]", expand=False))
    run_doctor()
    try:
        prompt_text("\nPress Enter to return to menu")
    except UserCancelledOperation:
        pass
