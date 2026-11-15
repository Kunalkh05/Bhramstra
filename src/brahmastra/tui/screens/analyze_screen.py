"""
Repository analysis screen for BRAHMASTRA TUI.
"""

from pathlib import Path
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from brahmastra.application.use_cases.analysis_use_cases import analyze_repository
from brahmastra.tui.prompts import prompt_text, prompt_confirm, UserCancelledOperation

console = Console()


def render_analyze_screen() -> None:
    """Prompt user for target path and execute read-only codebase analysis."""
    console.print(Panel("[bold cyan]Read-Only Repository Analysis & Security Inspection[/bold cyan]", expand=False))

    try:
        path_str = prompt_text("Target directory to inspect", default=".")
        target = Path(path_str).resolve()
        if not target.exists():
            console.print(f"[bold red]Target path does not exist:[/bold red] {target}")
            prompt_text("Press Enter to return")
            return

        depth_str = prompt_text("Maximum directory traversal depth", default="5")
        try:
            depth = int(depth_str)
        except ValueError:
            depth = 5

        scan_secrets = prompt_confirm("Scan for credential and secret leaks?", default=True)

    except UserCancelledOperation:
        console.print("[dim]Analysis cancelled.[/dim]")
        return

    console.print(f"\n[dim]Scanning repository at {target} (depth={depth})...[/dim]")
    try:
        report = analyze_repository(target_path=target, max_depth=depth, scan_secrets=scan_secrets)

        console.print(Panel(
            f"[bold white]Files Scanned:[/bold white] {report.total_files} files\n"
            f"[bold white]Total Lines of Code:[/bold white] {report.total_lines:,} LOC\n"
            f"[bold white]Estimated Tokens:[/bold white] {report.estimated_tokens:,} tokens",
            title="Repository Metrics",
            border_style="green",
        ))

        # Language breakdown
        if report.languages:
            table = Table(title="Languages Detected", show_lines=False)
            table.add_column("Language", style="bold cyan")
            table.add_column("Files", justify="right")
            table.add_column("Lines", justify="right")
            table.add_column("Share", justify="right")

            for lang in report.languages:
                table.add_row(lang.language, str(lang.file_count), f"{lang.lines_of_code:,}", f"{lang.percentage:.1f}%")
            console.print(table)

        # Security findings
        if report.security_findings:
            console.print(f"\n[bold red]⚠️  Security Findings Detected ({len(report.security_findings)}):[/bold red]")
            for f in report.security_findings:
                console.print(f"  [red]• {f.file_path}:{f.line_number}[/red] - {f.rule_name} (Severity: {f.severity})")
        else:
            console.print("\n[bold green]✓ Zero leaked credentials or secrets detected.[/bold green]")

    except Exception as exc:
        console.print(f"[bold red]Analysis Error:[/bold red] {exc}")

    try:
        prompt_text("\nPress Enter to return to menu")
    except UserCancelledOperation:
        pass
