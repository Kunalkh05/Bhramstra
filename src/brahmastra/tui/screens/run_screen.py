"""
Prompt execution screen for BRAHMASTRA TUI.
"""

from rich.console import Console
from rich.panel import Panel

from brahmastra.domain.routing.models import RoutingConstraints
from brahmastra.domain.providers.models import GenerationRequest, ChatMessage
from brahmastra.application.use_cases.routing_use_cases import execute_routed_request
from brahmastra.infrastructure.config import get_active_org_name
from brahmastra.tui.prompts import prompt_text, prompt_confirm, UserCancelledOperation

console = Console()


def render_run_screen() -> None:
    """Guided workflow to collect prompt, preview, and execute model generation."""
    console.print(Panel("[bold cyan]Execute AI Prompt[/bold cyan]", expand=False))

    org = get_active_org_name()
    if not org:
        console.print("[bold red]No active organization profile selected.[/bold red] Please select or create an organization first.")
        try:
            prompt_text("Press Enter to return")
        except UserCancelledOperation:
            pass
        return

    try:
        task = prompt_text("Enter prompt / instructions")
        if not task:
            console.print("[yellow]Empty prompt. Returning to menu.[/yellow]")
            return

        local_only = prompt_confirm("Enforce local execution only (zero network transmission)?", default=False)
        proceed = prompt_confirm(f"Execute task under organization '{org}'?", default=True)
        if not proceed:
            console.print("[dim]Execution cancelled.[/dim]")
            return

    except UserCancelledOperation:
        console.print("[dim]Cancelled.[/dim]")
        return

    constraints = RoutingConstraints(require_local=local_only)
    req = GenerationRequest(
        model="",
        messages=[ChatMessage(role="user", content=task)],
    )

    console.print(f"\n[dim]Routing and executing task under '{org}'...[/dim]")
    try:
        response, decision = execute_routed_request(org, req, constraints)
        console.print(f"\n[bold green]Model:[/bold green] {decision.selected_model_id} via {decision.selected_account_name}\n")
        console.print(Panel(response.content, title="Model Output", border_style="cyan"))
        console.print(f"\n[dim]Tokens: {response.usage.total_tokens} ({response.usage.prompt_tokens} prompt, {response.usage.completion_tokens} completion)[/dim]\n")
    except Exception as exc:
        console.print(f"[bold red]Execution Error:[/bold red] {exc}")

    try:
        prompt_text("\nPress Enter to return to menu")
    except UserCancelledOperation:
        pass
