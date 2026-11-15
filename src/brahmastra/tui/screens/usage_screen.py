"""
Token accounting, latency, and financial metrics screen for BRAHMASTRA TUI.
"""

from rich.console import Console
from rich.table import Table
from rich.panel import Panel

from brahmastra.application.use_cases.usage_use_cases import (
    get_usage_summary,
    list_usage_records,
)
from brahmastra.infrastructure.config import get_active_org_name
from brahmastra.tui.prompts import prompt_choice, prompt_text, UserCancelledOperation

console = Console()


def render_usage_screen() -> None:
    """Submenu for inspecting token usage, model costs, and request logs."""
    while True:
        active_org = get_active_org_name() or "None"
        console.print(Panel(f"[bold cyan]Token Usage & Cost Accounting[/bold cyan] (Active Org: [bold green]{active_org}[/bold green])", expand=False))

        try:
            choice = prompt_choice(
                "Usage Actions",
                [
                    ("summary", "View aggregate metrics & model breakdown", "summary"),
                    ("logs", "View recent request log entries (last 20)", "logs"),
                    ("back", "Return to main menu", "back"),
                ],
            )
        except UserCancelledOperation:
            break

        if choice == "back":
            break
        elif choice == "summary":
            _show_summary()
        elif choice == "logs":
            _show_logs()


def _show_summary() -> None:
    target_org = get_active_org_name()
    try:
        summary = get_usage_summary(org_name=target_org)
        if summary.total_requests == 0:
            console.print("[yellow]No usage recorded yet for this organization.[/yellow]")
            console.print("[dim]Token usage will be recorded automatically when generating requests.[/dim]")
        else:
            # Aggregate metrics table
            metrics_table = Table(title="Aggregate Metrics", show_header=False)
            metrics_table.add_column("Metric", style="bold cyan")
            metrics_table.add_column("Value")

            metrics_table.add_row("Total Requests", f"{summary.total_requests:,}")
            metrics_table.add_row("Prompt Tokens", f"{summary.total_prompt_tokens:,}")
            metrics_table.add_row("Completion Tokens", f"{summary.total_completion_tokens:,}")
            metrics_table.add_row("Total Tokens", f"[bold green]{summary.total_tokens:,}[/bold green]")
            metrics_table.add_row("Tracked Cost (USD)", f"${summary.total_cost_usd:.6f}")
            console.print(metrics_table)

            # Model Breakdown
            if summary.models:
                console.print()
                model_table = Table(title="Usage Breakdown by Model", show_lines=True)
                model_table.add_column("Model ID", style="bold cyan")
                model_table.add_column("Requests", justify="right")
                model_table.add_column("Prompt Tokens", justify="right")
                model_table.add_column("Completion Tokens", justify="right")
                model_table.add_column("Total Tokens", justify="right", style="green")
                model_table.add_column("Cost (USD)", justify="right")

                for m in summary.models:
                    model_table.add_row(
                        m.model_id,
                        f"{m.requests:,}",
                        f"{m.prompt_tokens:,}",
                        f"{m.completion_tokens:,}",
                        f"{m.total_tokens:,}",
                        f"${m.cost_usd:.6f}",
                    )
                console.print(model_table)
            console.print("\n[dim]* Note: Local models (Ollama) and unbilled requests have $0.00 cost.[/dim]")
    except Exception as exc:
        console.print(f"[bold red]Error querying usage:[/bold red] {exc}")

    try:
        prompt_text("\nPress Enter to continue")
    except UserCancelledOperation:
        pass


def _show_logs() -> None:
    target_org = get_active_org_name()
    try:
        records = list_usage_records(org_name=target_org, limit=20)
        if not records:
            console.print("[yellow]No recent request logs found.[/yellow]")
        else:
            detail_table = Table(title="Recent Request Logs (Last 20)", show_lines=True)
            detail_table.add_column("Timestamp", style="dim")
            detail_table.add_column("Account", style="bold")
            detail_table.add_column("Model", style="bold cyan")
            detail_table.add_column("Tokens", justify="right")
            detail_table.add_column("Latency", justify="right")
            detail_table.add_column("Cost", justify="right")

            for r in records:
                lat_str = f"{r.latency_ms:.1f} ms" if r.latency_ms is not None else "—"
                detail_table.add_row(
                    r.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
                    r.account_name,
                    r.model_id,
                    f"{r.total_tokens:,}",
                    lat_str,
                    f"${r.cost_usd:.6f}",
                )
            console.print(detail_table)
    except Exception as exc:
        console.print(f"[bold red]Error retrieving request logs:[/bold red] {exc}")

    try:
        prompt_text("\nPress Enter to continue")
    except UserCancelledOperation:
        pass
