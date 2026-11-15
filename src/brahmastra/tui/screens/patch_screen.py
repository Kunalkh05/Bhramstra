"""
Patch review, atomic apply, and command safety gate screen for BRAHMASTRA TUI.
"""

from pathlib import Path
from rich.box import ROUNDED
from rich.console import Console
from rich.panel import Panel
from rich.syntax import Syntax

from brahmastra.application.use_cases.patch_use_cases import (
    apply_approved_patch,
    evaluate_command_for_approval,
    propose_patch,
)
from brahmastra.domain.patch.models import CommandRiskLevel
from brahmastra.tui.prompts import (
    prompt_choice,
    prompt_confirm,
    prompt_text,
    UserCancelledOperation,
)

console = Console()


def render_patch_screen() -> None:
    """Submenu for previewing diffs, applying patches safely, and evaluating shell commands."""
    while True:
        console.print(Panel("[bold cyan]Patch Review & Command Safety Gates[/bold cyan]", expand=False))

        try:
            choice = prompt_choice(
                "Patch & Safety Actions",
                [
                    ("preview", "Preview unified diff (read-only)", "preview"),
                    ("apply", "Review diff and apply patch atomically", "apply"),
                    ("cmd_eval", "Evaluate shell command risk & safety gate", "cmd_eval"),
                    ("back", "Return to main menu", "back"),
                ],
            )
        except UserCancelledOperation:
            break

        if choice == "back":
            break
        elif choice == "preview":
            _preview_diff()
        elif choice == "apply":
            _apply_patch()
        elif choice == "cmd_eval":
            _eval_command()


def _render_syntax_diff(diff_text: str, filename: str = "") -> None:
    if not diff_text.strip():
        console.print("[dim]No changes detected (diff is empty).[/dim]")
        return
    syntax = Syntax(diff_text, "diff", theme="monokai", line_numbers=True)
    header = f"Unified Diff: [bold cyan]{filename}[/bold cyan]" if filename else "Unified Diff"
    console.print(Panel(syntax, title=header, box=ROUNDED, border_style="cyan"))


def _preview_diff() -> None:
    try:
        target_path_str = prompt_text("Target file path to modify")
        if not target_path_str:
            return
        target_p = Path(target_path_str)

        replacement_path_str = prompt_text("Replacement file containing new content")
        if not replacement_path_str:
            return
        repl_p = Path(replacement_path_str)

        if not repl_p.exists():
            console.print(f"[bold red]Replacement file not found:[/bold red] {repl_p}")
            prompt_text("\nPress Enter to continue")
            return

        with open(repl_p, "r", encoding="utf-8") as f:
            new_content = f.read()

        patch = propose_patch(target_path=target_p, new_content=new_content)
        console.print(
            f"\n[bold cyan]File:[/bold cyan] {patch.target_path} | "
            f"[bold green]+{patch.lines_added}[/bold green] / "
            f"[bold red]-{patch.lines_removed}[/bold red] lines"
        )
        _render_syntax_diff(patch.unified_diff, str(patch.target_path))
    except UserCancelledOperation:
        console.print("[dim]Preview cancelled.[/dim]")
    except Exception as exc:
        console.print(f"[bold red]Error previewing patch:[/bold red] {exc}")

    try:
        prompt_text("\nPress Enter to continue")
    except UserCancelledOperation:
        pass


def _apply_patch() -> None:
    try:
        target_path_str = prompt_text("Target file path to modify")
        if not target_path_str:
            return
        target_p = Path(target_path_str)

        replacement_path_str = prompt_text("Replacement file containing new content")
        if not replacement_path_str:
            return
        repl_p = Path(replacement_path_str)

        if not repl_p.exists():
            console.print(f"[bold red]Replacement file not found:[/bold red] {repl_p}")
            prompt_text("\nPress Enter to continue")
            return

        with open(repl_p, "r", encoding="utf-8") as f:
            new_content = f.read()

        patch = propose_patch(target_path=target_p, new_content=new_content)
        console.print(
            f"\n[bold cyan]File:[/bold cyan] {patch.target_path} | "
            f"[bold green]+{patch.lines_added}[/bold green] / "
            f"[bold red]-{patch.lines_removed}[/bold red] lines"
        )
        _render_syntax_diff(patch.unified_diff, str(patch.target_path))

        approved = prompt_confirm(f"Apply this patch to '{patch.target_path}'?", default=False)
        if not approved:
            console.print("[yellow]Patch rejected. No changes were applied.[/yellow]")
        else:
            try:
                applied_path = apply_approved_patch(patch)
                console.print(f"[bold green]✓ Patch applied successfully to '{applied_path}'.[/bold green]")
                if patch.backup_path:
                    console.print(f"[dim]Backup snapshot created: {patch.backup_path}[/dim]")
            except Exception as e:
                console.print(f"[bold red]✗ Patch application failed:[/bold red] {e}")
    except UserCancelledOperation:
        console.print("[dim]Operation cancelled.[/dim]")
    except Exception as exc:
        console.print(f"[bold red]Error applying patch:[/bold red] {exc}")

    try:
        prompt_text("\nPress Enter to continue")
    except UserCancelledOperation:
        pass


def _eval_command() -> None:
    try:
        command_str = prompt_text("Enter shell command to evaluate")
        if not command_str:
            return

        explanation = prompt_text("Optional explanation or context", default="")
        action = evaluate_command_for_approval(command_str, explanation=explanation)

        risk_color = (
            "green" if action.risk_level == CommandRiskLevel.SAFE_READ
            else ("yellow" if action.risk_level == CommandRiskLevel.MODERATE else "red")
        )

        panel_content = (
            f"[bold]Command:[/bold] [bold white]{action.command}[/bold white]\n"
            f"[bold]Risk Level:[/bold] [{risk_color}]{action.risk_level.value}[/{risk_color}]\n"
            f"[bold]Requires Explicit Override:[/bold] {action.requires_explicit_override}\n"
            f"[bold]Explanation:[/bold] {action.explanation}"
        )
        console.print(
            Panel(
                panel_content,
                title="Command Safety Evaluation",
                box=ROUNDED,
                border_style=risk_color,
            )
        )
    except UserCancelledOperation:
        console.print("[dim]Evaluation cancelled.[/dim]")
    except Exception as exc:
        console.print(f"[bold red]Error evaluating command:[/bold red] {exc}")

    try:
        prompt_text("\nPress Enter to continue")
    except UserCancelledOperation:
        pass
