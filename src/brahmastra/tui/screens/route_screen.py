"""
Route simulation screen for BRAHMASTRA TUI.
"""

from typing import Optional
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from brahmastra.domain.routing.models import RoutingConstraints, RoutingPreference
from brahmastra.application.use_cases.routing_use_cases import resolve_route
from brahmastra.infrastructure.config import get_active_org_name
from brahmastra.tui.prompts import prompt_text, prompt_confirm, prompt_choice, UserCancelledOperation

console = Console()


def render_route_screen(
    constraints: Optional[RoutingConstraints] = None,
    preference: RoutingPreference = RoutingPreference.LOCAL_FIRST,
) -> None:
    """Prompt user for task and simulate routing without execution."""
    console.print(Panel("[bold cyan]Explainable Model Routing Simulation[/bold cyan]", expand=False))
    base_constraints = constraints or RoutingConstraints()

    org = get_active_org_name()
    if not org:
        console.print("[bold red]No active organization profile selected.[/bold red] Please select or create an organization first.")
        try:
            prompt_text("Press Enter to return")
        except UserCancelledOperation:
            pass
        return

    try:
        task = prompt_text("Enter prompt / task to simulate routing for")
        if not task:
            console.print("[yellow]No task provided. Returning to menu.[/yellow]")
            return

        pref_choice = prompt_choice(
            "Select Routing Preference",
            [
                ("local", "Local First (prefer Ollama models on local hardware)", RoutingPreference.LOCAL_FIRST),
                ("cloud", "Cloud First (prefer high-capacity remote providers)", RoutingPreference.CLOUD_FIRST),
                ("balanced", "Balanced (neutral preference between local and cloud)", RoutingPreference.BALANCED),
            ],
            default_idx={
                RoutingPreference.LOCAL_FIRST: 0,
                RoutingPreference.CLOUD_FIRST: 1,
                RoutingPreference.BALANCED: 2,
            }.get(preference, 0),
        )

        if base_constraints.require_local:
            console.print("[dim]Local-only routing is active for this workspace session.[/dim]")
            local_only = True
        else:
            local_only = prompt_confirm(
                "Strict local execution only (zero network transmission)?",
                default=False,
            )
        min_context_str = prompt_text(
            "Minimum required context window in tokens",
            default=str(base_constraints.min_context_window),
        )
        try:
            min_context = max(base_constraints.min_context_window, int(min_context_str))
        except ValueError:
            min_context = base_constraints.min_context_window

    except UserCancelledOperation:
        console.print("[dim]Simulation cancelled.[/dim]")
        return

    constraints = RoutingConstraints(
        require_local=base_constraints.require_local or local_only,
        require_capabilities=base_constraints.require_capabilities,
        min_context_window=min_context,
        allowed_providers=base_constraints.allowed_providers,
        blocked_models=base_constraints.blocked_models,
        required_model_id=base_constraints.required_model_id,
        required_provider=base_constraints.required_provider,
    )

    console.print(f"\n[dim]Evaluating candidates for organization '{org}'...[/dim]")
    try:
        decision = resolve_route(org, constraints, pref_choice)

        if decision.selected_model_id:
            console.print(Panel(
                f"[bold green]Selected Model:[/bold green] {decision.selected_model_id}\n"
                f"[bold cyan]Provider Account:[/bold cyan] {decision.selected_account_name} ({decision.selected_provider})\n\n"
                f"[dim]{decision.explanation}[/dim]",
                title="Optimal Route Decision",
                border_style="green",
            ))
        else:
            console.print(Panel(
                f"[bold red]No Eligible Route Found[/bold red]\n\n"
                f"[yellow]{decision.explanation}[/yellow]",
                title="Routing Failure",
                border_style="red",
            ))

        if decision.candidates_evaluated:
            table = Table(title="Candidate Evaluation Matrix", show_lines=True)
            table.add_column("Candidate Model", style="bold cyan")
            table.add_column("Provider", style="dim")
            table.add_column("Account", style="dim")
            table.add_column("Eligible", justify="center")
            table.add_column("Score", justify="right")
            table.add_column("Evaluation Notes", style="dim")

            for c in decision.candidates_evaluated:
                elig_mark = "[green]YES[/green]" if c.is_eligible else "[red]NO[/red]"
                table.add_row(
                    c.model_id,
                    c.provider,
                    c.account_name,
                    elig_mark,
                    f"{c.score:.1f}",
                    c.disqualification_reason or "[green]Met all constraints[/green]",
                )
            console.print(table)

    except Exception as exc:
        console.print(f"[bold red]Routing Error:[/bold red] {exc}")

    try:
        prompt_text("\nPress Enter to return to menu")
    except UserCancelledOperation:
        pass
