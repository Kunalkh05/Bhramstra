"""
Organization profile management screen for BRAHMASTRA TUI.
"""

from rich.console import Console
from rich.table import Table
from rich.panel import Panel

from brahmastra.domain.organizations.models import OrganizationCreate
from brahmastra.application.use_cases.org_use_cases import (
    list_organizations,
    create_organization,
    switch_active_organization,
    get_active_organization,
)
from brahmastra.tui.prompts import prompt_choice, prompt_text, UserCancelledOperation

console = Console()


def render_org_screen() -> None:
    """Submenu for managing organization workspaces and tenant switching."""
    while True:
        active_org = get_active_organization()
        active_name = active_org.name if active_org else "None"

        console.print(Panel(f"[bold cyan]Organization Profile Management[/bold cyan] (Active: [bold green]{active_name}[/bold green])", expand=False))

        try:
            choice = prompt_choice(
                "Organization Actions",
                [
                    ("list", "List all organization profiles", "list"),
                    ("switch", "Switch active organization", "switch"),
                    ("create", "Create new organization profile", "create"),
                    ("back", "Return to main menu", "back"),
                ],
            )
        except UserCancelledOperation:
            break

        if choice == "back":
            break
        elif choice == "list":
            orgs = list_organizations()
            if not orgs:
                console.print("[yellow]No organizations configured yet.[/yellow]")
            else:
                table = Table(title="Configured Organizations", show_lines=True)
                table.add_column("Active", justify="center", style="bold green", width=8)
                table.add_column("Name", style="bold cyan")
                table.add_column("Description", style="dim")
                for o in orgs:
                    table.add_row("✓ *" if o.is_active else "", o.name, o.description or "")
                console.print(table)
            try:
                prompt_text("\nPress Enter to continue")
            except UserCancelledOperation:
                pass

        elif choice == "switch":
            orgs = list_organizations()
            if not orgs:
                console.print("[yellow]No organizations found to switch to.[/yellow]")
            else:
                org_choices = [(o.name, f"{o.name} {'(Active)' if o.is_active else ''}", o.name) for o in orgs]
                try:
                    target_name = prompt_choice("Select Organization to Activate", org_choices)
                    switch_active_organization(target_name)
                    console.print(f"[bold green]✓ Switched active profile to organization '{target_name}'[/bold green]")
                except (UserCancelledOperation, ValueError) as e:
                    console.print(f"[dim]{e}[/dim]")
            try:
                prompt_text("\nPress Enter to continue")
            except UserCancelledOperation:
                pass

        elif choice == "create":
            try:
                name = prompt_text("New organization identifier (e.g. 'work', 'personal')")
                if not name:
                    console.print("[yellow]Name cannot be empty.[/yellow]")
                    continue
                desc = prompt_text("Optional description", default="")
                req = OrganizationCreate(name=name, description=desc or None)
                org = create_organization(req)
                console.print(f"[bold green]✓ Created organization '{org.name}'[/bold green]")
            except UserCancelledOperation:
                pass
            except Exception as e:
                console.print(f"[bold red]Error creating organization:[/bold red] {e}")
            try:
                prompt_text("\nPress Enter to continue")
            except UserCancelledOperation:
                pass
