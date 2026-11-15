"""
Model benchmark evaluation and scorecard screen for BRAHMASTRA TUI.
"""

from rich.box import ROUNDED
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from brahmastra.application.use_cases.evaluation_use_cases import (
    evaluate_model_on_suite,
    list_benchmark_suites,
)
from brahmastra.infrastructure.config import get_active_org_name
from brahmastra.tui.prompts import (
    prompt_choice,
    prompt_text,
    UserCancelledOperation,
)

console = Console()


def render_eval_screen() -> None:
    """Submenu for listing benchmark suites and running model evaluations."""
    while True:
        console.print(Panel("[bold cyan]Model Benchmark Evaluation & Scorecards[/bold cyan]", expand=False))

        try:
            choice = prompt_choice(
                "Evaluation Actions",
                [
                    ("list", "List available benchmark suites", "list"),
                    ("run", "Run benchmark evaluation against a model", "run"),
                    ("back", "Return to main menu", "back"),
                ],
            )
        except UserCancelledOperation:
            break

        if choice == "back":
            break
        elif choice == "list":
            _list_suites()
        elif choice == "run":
            _run_benchmark()


def _list_suites() -> None:
    try:
        suites = list_benchmark_suites()
        table = Table(box=ROUNDED, show_header=True, header_style="bold cyan", title="Available Benchmark Suites")
        table.add_column("Suite ID", style="bold white", width=16)
        table.add_column("Name", style="bold cyan", width=28)
        table.add_column("Tasks", justify="right", width=8)
        table.add_column("Description", style="dim", width=40)

        for s in suites:
            table.add_row(s.suite_id, s.name, str(len(s.tasks)), s.description)

        console.print(table)
    except Exception as exc:
        console.print(f"[bold red]Error listing benchmark suites:[/bold red] {exc}")

    try:
        prompt_text("\nPress Enter to continue")
    except UserCancelledOperation:
        pass


def _run_benchmark() -> None:
    try:
        suites = list_benchmark_suites()
        if not suites:
            console.print("[yellow]No benchmark suites available.[/yellow]")
            prompt_text("\nPress Enter to continue")
            return

        suite_choices = [(s.suite_id, f"{s.name} ({len(s.tasks)} tasks)", s.suite_id) for s in suites]
        suite_id = prompt_choice("Select Benchmark Suite", suite_choices)

        model_id = prompt_text("Target Model ID", default="qwen2.5-coder:latest")
        if not model_id:
            return

        provider_name = prompt_choice(
            "Select Provider Adapter",
            [
                ("ollama", "Ollama (local)", "ollama"),
                ("openrouter", "OpenRouter (cloud)", "openrouter"),
            ],
            default_idx=0,
        )

        org_name = get_active_org_name()
    except UserCancelledOperation:
        console.print("[dim]Benchmark cancelled.[/dim]")
        return

    console.print(f"\n[bold cyan]Running benchmark suite '{suite_id}' against model '{model_id}'...[/bold cyan]")
    try:
        report = evaluate_model_on_suite(
            suite_id=suite_id,
            model_id=model_id,
            provider_name=provider_name,
            org_name=org_name,
        )

        # Task Results Table
        results_table = Table(box=ROUNDED, show_header=True, header_style="bold cyan", title="Task Execution Matrix")
        results_table.add_column("Task ID", style="bold white", width=26)
        results_table.add_column("Status", width=12)
        results_table.add_column("Latency", justify="right", width=14)
        results_table.add_column("Tokens", justify="right", width=12)
        results_table.add_column("Cost (µ$)", justify="right", width=12)

        for r in report.task_results:
            status_badge = "[bold green]PASS[/bold green]" if r.passed else "[bold red]FAIL[/bold red]"
            results_table.add_row(
                r.task_id,
                status_badge,
                f"{r.latency_ms:.1f} ms",
                str(r.prompt_tokens + r.completion_tokens),
                f"{r.cost_micro_usd:,}",
            )
        console.print(results_table)

        # Scorecard Panel
        rate_color = "green" if report.pass_rate >= 80.0 else ("yellow" if report.pass_rate >= 50.0 else "red")
        scorecard_text = (
            f"[bold]Target Model:[/bold] [bold cyan]{report.model_id}[/bold cyan] ({provider_name})\n"
            f"[bold]Pass Rate:[/bold] [{rate_color}]{report.passed_tasks}/{report.total_tasks} ({report.pass_rate}%)[/{rate_color}]\n"
            f"[bold]Average Latency:[/bold] {report.avg_latency_ms:.1f} ms\n"
            f"[bold]Total Tokens:[/bold] {report.total_tokens:,}\n"
            f"[bold]Total Cost:[/bold] {report.total_cost_micro_usd:,} micro-USD (${report.total_cost_micro_usd / 1_000_000:.6f})"
        )

        console.print(
            Panel(
                scorecard_text,
                title="[bold cyan]Model Evaluation Scorecard[/bold cyan]",
                box=ROUNDED,
                border_style=rate_color,
            )
        )
    except Exception as exc:
        console.print(f"[bold red]Evaluation failed:[/bold red] {exc}")

    try:
        prompt_text("\nPress Enter to continue")
    except UserCancelledOperation:
        pass
