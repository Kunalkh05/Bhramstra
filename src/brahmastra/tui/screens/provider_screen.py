"""
Provider account management screen for BRAHMASTRA TUI.
"""

from rich.console import Console
from rich.table import Table
from rich.panel import Panel

from brahmastra.domain.credentials.models import ProviderAccountCreate
from brahmastra.application.use_cases.credential_use_cases import (
    register_provider_account,
    list_provider_accounts,
    list_credentials,
)
from brahmastra.infrastructure.config import get_active_org_name
from brahmastra.infrastructure.providers.factory import get_provider_adapter
from brahmastra.infrastructure.vault.factory import get_vault
from brahmastra.tui.prompts import prompt_choice, prompt_text, UserCancelledOperation

console = Console()


def render_provider_screen() -> None:
    """Submenu for inspecting, registering, and testing provider accounts."""
    while True:
        active_org = get_active_org_name() or "None"
        console.print(Panel(f"[bold cyan]Provider & Account Management[/bold cyan] (Active Org: [bold green]{active_org}[/bold green])", expand=False))

        try:
            choice = prompt_choice(
                "Provider Actions",
                [
                    ("list", "List registered provider accounts", "list"),
                    ("add", "Register a new provider account", "add"),
                    ("test", "Test provider account connectivity & health", "test"),
                    ("back", "Return to main menu", "back"),
                ],
            )
        except UserCancelledOperation:
            break

        if choice == "back":
            break
        elif choice == "list":
            _list_providers()
        elif choice == "add":
            _add_provider()
        elif choice == "test":
            _test_provider()


def _list_providers() -> None:
    accounts = list_provider_accounts()
    if not accounts:
        console.print("[yellow]No provider accounts registered yet.[/yellow]")
    else:
        table = Table(title="Registered Provider Accounts", show_lines=True)
        table.add_column("Account Name", style="bold cyan")
        table.add_column("Provider Type", style="bold")
        table.add_column("Endpoint", style="dim")
        table.add_column("Assigned Organizations", style="green")
        table.add_column("Description", style="dim")

        for acc in accounts:
            orgs_str = ", ".join(acc.assigned_org_names) if acc.assigned_org_names else "[red]Unassigned[/red]"
            table.add_row(
                acc.name,
                acc.provider_type,
                acc.endpoint or "Default",
                orgs_str,
                acc.description or "—",
            )
        console.print(table)

    try:
        prompt_text("\nPress Enter to continue")
    except UserCancelledOperation:
        pass


def _add_provider() -> None:
    try:
        provider_type = prompt_choice(
            "Select Provider Type",
            [
                ("openrouter", "OpenRouter (Unified multi-model API)", "openrouter"),
                ("ollama", "Ollama (Local private models)", "ollama"),
                ("custom", "Custom / Other provider type", "custom"),
            ],
        )
        if provider_type == "custom":
            provider_type = prompt_text("Enter provider type name")
            if not provider_type:
                return

        account_name = prompt_text("Unique Account Identifier (e.g. 'openrouter-prod', 'ollama-local')")
        if not account_name:
            console.print("[yellow]Account name cannot be empty.[/yellow]")
            return

        endpoint = prompt_text("Custom endpoint URL (leave empty for default)", default="")
        desc = prompt_text("Optional account description", default="")
        active_org = get_active_org_name()
        assign_org = prompt_text("Assign to organization", default=active_org or "default")

        req = ProviderAccountCreate(
            name=account_name,
            provider_type=provider_type,
            endpoint=endpoint or None,
            description=desc or None,
        )
        account = register_provider_account(req, assign_to_org_name=assign_org)
        console.print(f"[bold green]✓ Registered provider account '{account.name}' ({account.provider_type})[/bold green]")
        if account.assigned_org_names:
            console.print(f"[dim]Assigned to organization(s): {', '.join(account.assigned_org_names)}[/dim]")
    except UserCancelledOperation:
        console.print("[dim]Operation cancelled.[/dim]")
    except Exception as exc:
        console.print(f"[bold red]Error registering provider account:[/bold red] {exc}")

    try:
        prompt_text("\nPress Enter to continue")
    except UserCancelledOperation:
        pass


def _test_provider() -> None:
    try:
        accounts = list_provider_accounts()
        if not accounts:
            console.print("[yellow]No provider accounts registered to test.[/yellow]")
            prompt_text("\nPress Enter to continue")
            return

        acc_choices = [(a.name, f"{a.name} ({a.provider_type})", a.name) for a in accounts]
        target_name = prompt_choice("Select Provider Account to Test", acc_choices)

        acc = next((a for a in accounts if a.name == target_name), None)
        if not acc:
            console.print(f"[bold red]Account '{target_name}' not found.[/bold red]")
            return

        creds = list_credentials(account_name=target_name)
        active_creds = [c for c in creds if c.status.value == "ACTIVE"]

        console.print(f"\n[bold cyan]Diagnostic Check for Account '{acc.name}'[/bold cyan] ({acc.provider_type})")
        console.print(f"Endpoint: {acc.endpoint or 'Default'}")
        console.print(f"Credentials registered: {len(creds)} ({len(active_creds)} active)\n")

        secret = None
        if active_creds:
            vault = get_vault()
            first_cred = active_creds[0]
            service_name = f"brahmastra:{acc.provider_type}"
            account_slot = f"{acc.name}:{first_cred.label}"
            secret = vault.get_secret(service_name, account_slot)

        adapter = get_provider_adapter(acc.provider_type, endpoint=acc.endpoint)
        health = adapter.health_check(secret=secret)

        health_color = "green" if health.status == "HEALTHY" else "red"
        console.print(f"Status:  [{health_color}]{health.status}[/{health_color}]")
        if health.latency_ms is not None:
            console.print(f"Latency: [bold]{health.latency_ms} ms[/bold]")
        if health.details:
            console.print(f"Details: [dim]{health.details}[/dim]\n")

    except UserCancelledOperation:
        console.print("[dim]Operation cancelled.[/dim]")
    except Exception as exc:
        console.print(f"[bold red]Error running diagnostic check:[/bold red] {exc}")

    try:
        prompt_text("\nPress Enter to continue")
    except UserCancelledOperation:
        pass
