"""
Model registry and catalog screen for BRAHMASTRA TUI.
"""

from rich.console import Console
from rich.table import Table
from rich.panel import Panel

from brahmastra.application.use_cases.credential_use_cases import list_provider_accounts
from brahmastra.application.use_cases.model_registry_use_cases import (
    sync_models_for_account,
    get_cached_models,
)
from brahmastra.infrastructure.config import get_active_org_name
from brahmastra.tui.prompts import prompt_choice, prompt_text, prompt_confirm, UserCancelledOperation

console = Console()


def render_models_screen() -> None:
    """Submenu for viewing and synchronizing model catalogs across providers."""
    while True:
        active_org = get_active_org_name() or "None"
        console.print(Panel(f"[bold cyan]Model Catalog & Registry[/bold cyan] (Active Org: [bold green]{active_org}[/bold green])", expand=False))

        try:
            choice = prompt_choice(
                "Model Registry Actions",
                [
                    ("list", "List available models (cached)", "list"),
                    ("sync", "Synchronize model catalogs from providers", "sync"),
                    ("back", "Return to main menu", "back"),
                ],
            )
        except UserCancelledOperation:
            break

        if choice == "back":
            break
        elif choice == "list":
            _list_models()
        elif choice == "sync":
            _sync_models()


def _list_models() -> None:
    target_org = get_active_org_name()
    try:
        cached_models = get_cached_models(org_name=target_org)
        if not cached_models:
            console.print("[yellow]No cached models found for this organization.[/yellow]")
            console.print("Select 'Synchronize model catalogs from providers' to refresh from live endpoints.")
        else:
            table = Table(title="Available Models (SQLite Cache)", show_lines=True)
            table.add_column("Model ID", style="bold cyan")
            table.add_column("Provider", style="bold")
            table.add_column("Context Window", justify="right")
            table.add_column("Capabilities", style="green")
            table.add_column("Location", justify="center")

            for m in cached_models:
                caps = ", ".join([c.value for c in m.capabilities])
                loc = "[bold green]Local[/bold green]" if m.is_local else "[dim]Cloud[/dim]"
                table.add_row(
                    m.id,
                    m.provider,
                    f"{m.context_window:,} tokens",
                    caps,
                    loc,
                )
            console.print(table)
            console.print(f"\n[dim]Total: {len(cached_models)} model(s) available.[/dim]")
    except Exception as exc:
        console.print(f"[bold red]Error querying models:[/bold red] {exc}")

    try:
        prompt_text("\nPress Enter to continue")
    except UserCancelledOperation:
        pass


def _sync_models() -> None:
    target_org = get_active_org_name()
    try:
        accounts = list_provider_accounts(org_name=target_org)
        if not accounts:
            console.print("[yellow]No provider accounts registered for active organization.[/yellow]")
            prompt_text("\nPress Enter to continue")
            return

        sync_all = prompt_confirm("Sync models from all registered accounts?", default=True)
        if sync_all:
            target_accounts = accounts
        else:
            acc_choices = [(a.name, f"{a.name} ({a.provider_type})", a) for a in accounts]
            target_acc = prompt_choice("Select Account to Sync", acc_choices)
            target_accounts = [target_acc]

        console.print("[dim]Fetching live catalogs from providers...[/dim]")
        total_synced = 0
        for acc in target_accounts:
            try:
                models = sync_models_for_account(acc.name)
                console.print(f"[bold green]✓ Synced {len(models)} models for '{acc.name}'[/bold green]")
                total_synced += len(models)
            except Exception as exc:
                console.print(f"[bold red]✗ Failed to sync '{acc.name}':[/bold red] {exc}")

        console.print(f"\n[bold]Catalog sync complete. {total_synced} models cached in SQLite.[/bold]")
    except UserCancelledOperation:
        console.print("[dim]Sync cancelled.[/dim]")
    except Exception as exc:
        console.print(f"[bold red]Error during model sync:[/bold red] {exc}")

    try:
        prompt_text("\nPress Enter to continue")
    except UserCancelledOperation:
        pass
