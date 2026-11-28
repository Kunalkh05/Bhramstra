"""
Modal review cards and safety gates for BRAHMASTRA TUI.
Provides truthful, scrollable review cards with default-deny semantics
for patches, shell command evaluation, and credential operations.
"""

from pathlib import Path
from typing import Optional, Union
from rich.box import ROUNDED
from rich.console import Console, Group
from rich.panel import Panel
from rich.syntax import Syntax
from rich.text import Text

from brahmastra.application.use_cases.office_file_use_cases import (
    WorkbookProposal,
)
from brahmastra.application.use_cases.document_file_use_cases import DocxProposal
from brahmastra.domain.patch.models import CommandRiskLevel, CommandStatus, FilePatch, PatchStatus, ShellCommandAction
from brahmastra.tui.prompts import prompt_text, prompt_choice, UserCancelledOperation

console = Console()


def render_patch_review_card(
    target_path: Path,
    lines_added: int,
    lines_removed: int,
    unified_diff: str,
    risk_description: str = "modifies a workspace file",
    console_instance: Optional[Console] = None,
) -> None:
    """
    Renders the modal review card for patch inspection.
    Follows the UX wireframe with exact target, diff stats, and risk notice.
    """
    c = console_instance or console
    header = Text()
    header.append("Target: ", style="bold")
    header.append(f"{target_path}\n", style="bold cyan")
    header.append("Change: ", style="bold")
    header.append(f"+{lines_added}", style="bold green")
    header.append(" / ")
    header.append(f"-{lines_removed} lines\n", style="bold red")
    header.append("Risk: ", style="bold")
    header.append(f"{risk_description}\n\n", style="yellow")

    syntax_renderable: Union[Syntax, Text]
    if unified_diff.strip():
        syntax_renderable = Syntax(unified_diff, "diff", theme="monokai", line_numbers=True)
    else:
        syntax_renderable = Text("No changes detected in diff.", style="dim")

    # For syntax object, render inside panel with header details
    panel_title = "APPLY PATCH · REVIEW REQUIRED"
    c.print(
        Panel(
            Group(header, syntax_renderable),
            title=panel_title,
            subtitle=f"Target: {target_path} (+{lines_added}/-{lines_removed})",
            box=ROUNDED,
            border_style="cyan",
        )
    )


def prompt_patch_approval(
    target_path: Path,
    lines_added: int,
    lines_removed: int,
    unified_diff: str,
    risk_description: str = "modifies a workspace file",
    console_instance: Optional[Console] = None,
) -> bool:
    """
    Presents the full patch review card and requires explicit confirmation.
    Defaults strictly to Deny/Cancel.
    """
    c = console_instance or console
    render_patch_review_card(
        target_path=target_path,
        lines_added=lines_added,
        lines_removed=lines_removed,
        unified_diff=unified_diff,
        risk_description=risk_description,
        console_instance=c,
    )

    try:
        response = prompt_text(
            "Choose whether to apply this patch",
            choices=[
                ("deny", "Deny · leave the file unchanged (default)", "d"),
                ("apply", "Apply this patch", "a"),
            ],
        )
        if response.lower() in ("a", "apply"):
            return True
        return False
    except UserCancelledOperation:
        return False


def review_change_set(
    patches: list[FilePatch],
    console_instance: Optional[Console] = None,
) -> list[FilePatch]:
    """Review a proposed multi-file edit one diff at a time; default is reject."""
    approved = []
    for index, patch in enumerate(patches, start=1):
        c = console_instance or console
        c.print(f"\n[bold cyan]File {index} of {len(patches)}[/bold cyan]")
        accepted = prompt_patch_approval(
            target_path=patch.target_path,
            lines_added=patch.lines_added,
            lines_removed=patch.lines_removed,
            unified_diff=patch.unified_diff,
            console_instance=c,
        )
        patch.status = PatchStatus.APPROVED if accepted else PatchStatus.REJECTED
        if accepted:
            approved.append(patch)
    return approved


def prompt_workbook_approval(
    proposal: WorkbookProposal,
    console_instance: Optional[Console] = None,
) -> bool:
    """Show cell-level workbook changes and require an explicit apply choice."""
    c = console_instance or console
    content = Text()
    content.append("Target: ", style="bold")
    content.append(f"{proposal.target_path}\n", style="bold cyan")
    content.append("Operation: ", style="bold")
    content.append("create workbook\n" if proposal.created else "update workbook\n", style="yellow")
    content.append("\nCell changes\n", style="bold")
    for change in proposal.changes[:100]:
        content.append(f"  {change}\n", style="white")
    if len(proposal.changes) > 100:
        content.append(f"  … and {len(proposal.changes) - 100} more cell edit(s)\n", style="dim")
    if proposal.warnings:
        content.append("\nImportant notes\n", style="bold yellow")
        for warning in proposal.warnings:
            content.append(f"  • {warning}\n", style="yellow")
    c.print(
        Panel(
            content,
            title="WORKBOOK CHANGE · REVIEW REQUIRED",
            subtitle=f"{len(proposal.changes)} cell edit(s) · no file has been written",
            box=ROUNDED,
            border_style="cyan",
        )
    )
    try:
        result = prompt_choice(
            "Choose whether to apply this workbook change",
            [
                ("deny", "Deny · leave the workbook unchanged (default)", "d"),
                ("apply", "Apply this workbook change", "a"),
            ],
            default_idx=0,
        )
        return result == "a"
    except UserCancelledOperation:
        return False


def prompt_docx_approval(
    proposal: DocxProposal,
    console_instance: Optional[Console] = None,
) -> bool:
    """Show the structured contents of a new DOCX before create-only apply."""
    c = console_instance or console
    content = Text()
    content.append("Target: ", style="bold")
    content.append(f"{proposal.target_path}\n", style="bold cyan")
    content.append("Operation: ", style="bold")
    content.append("create new Word document\n", style="yellow")
    if proposal.title:
        content.append("Title: ", style="bold")
        content.append(f"{proposal.title}\n", style="white")
    content.append("Structured content\n", style="bold")
    for change in proposal.changes:
        content.append(f"  {change}\n", style="white")
    c.print(Panel(
        content,
        title="WORD DOCUMENT · REVIEW REQUIRED",
        subtitle="Create-only · no file has been written",
        box=ROUNDED,
        border_style="cyan",
    ))
    try:
        selected = prompt_choice(
            "Choose whether to create this Word document",
            [
                ("deny", "Deny · keep the project unchanged (default)", "d"),
                ("create", "Create this .docx file", "c"),
            ],
            default_idx=0,
        )
        return selected == "c"
    except UserCancelledOperation:
        return False


def render_cmd_eval_card(
    command_str: str,
    risk_level: CommandRiskLevel,
    requires_explicit_override: bool,
    explanation: str,
    console_instance: Optional[Console] = None,
) -> None:
    """
    Renders command safety evaluation results in an honest review card.
    """
    c = console_instance or console
    risk_color = (
        "green" if risk_level == CommandRiskLevel.SAFE_READ
        else ("yellow" if risk_level == CommandRiskLevel.MODERATE else "red")
    )
    content = Text()
    content.append("Command: ", style="bold")
    content.append(f"{command_str}\n", style="bold white")
    content.append("Risk Level: ", style="bold")
    content.append(f"{risk_level.value}\n", style=f"bold {risk_color}")
    content.append("Requires Explicit Override: ", style="bold")
    content.append(f"{requires_explicit_override}\n", style="bold red" if requires_explicit_override else "green")
    content.append("Explanation: ", style="bold")
    content.append(explanation, style="dim")

    c.print(
        Panel(
            content,
            title="Command Safety Evaluation",
            box=ROUNDED,
            border_style=risk_color,
        )
    )


def prompt_project_command_approval(
    action: ShellCommandAction,
    console_instance: Optional[Console] = None,
) -> bool:
    """Show the exact command and require explicit approval before execution."""
    c = console_instance or console
    risk_color = (
        "green" if action.risk_level == CommandRiskLevel.SAFE_READ
        else ("yellow" if action.risk_level == CommandRiskLevel.MODERATE else "red")
    )
    content = Text()
    content.append("Command: ", style="bold")
    content.append(f"{action.command}\n", style="bold white")
    content.append("Working directory: ", style="bold")
    content.append(f"{action.working_dir}\n", style="cyan")
    content.append("Risk: ", style="bold")
    content.append(f"{action.risk_level.value}\n", style=f"bold {risk_color}")
    content.append("Why: ", style="bold")
    content.append(f"{action.explanation}\n\n", style="dim")
    content.append(
        "The command runs as your user and may access files or network resources allowed to your account. "
        "It is not sandboxed to the project directory.",
        style="yellow",
    )
    c.print(Panel(
        content,
        title="PROJECT COMMAND · REVIEW REQUIRED",
        subtitle="No command has run",
        box=ROUNDED,
        border_style=risk_color,
    ))
    options = [
        ("deny", "Deny · do not run this command (default)", "d"),
        (
            "approve",
            "Run this high-risk command" if action.requires_explicit_override else "Run this command",
            "x" if action.requires_explicit_override else "r",
        ),
    ]
    try:
        selected = prompt_choice("Choose whether to execute this project command", options, default_idx=0)
    except UserCancelledOperation:
        selected = "deny"
    approved = selected == "x" if action.requires_explicit_override else selected in {"r", "x"}
    action.status = CommandStatus.APPROVED if approved else CommandStatus.REJECTED
    return approved


def prompt_destructive_confirmation(
    action_label: str,
    target_identifier: str,
    risk_notice: str,
    console_instance: Optional[Console] = None,
) -> bool:
    """
    Modal card for sensitive/destructive operations (e.g. credential revoke/remove).
    Strict default deny.
    """
    c = console_instance or console
    content = Text()
    content.append("Action: ", style="bold")
    content.append(f"{action_label}\n", style="bold cyan")
    content.append("Target: ", style="bold")
    content.append(f"{target_identifier}\n", style="bold white")
    content.append("Risk: ", style="bold")
    content.append(risk_notice, style="bold red")

    c.print(
        Panel(
            content,
            title="REVIEW REQUIRED · SENSITIVE OPERATION",
            box=ROUNDED,
            border_style="yellow",
        )
    )
    try:
        res = prompt_text(
            f"Choose whether to confirm {action_label}",
            choices=[
                ("deny", "Deny · keep the current credential unchanged (default)", "d"),
                ("confirm", f"Confirm · {action_label}", "c"),
            ],
        )
        return res.lower() in ("c", "confirm", "y", "yes")
    except UserCancelledOperation:
        return False
