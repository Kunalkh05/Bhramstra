"""
Organization profile management screen for BRAHMASTRA TUI.
"""

from typing import Optional
from rich.console import Console
from rich.table import Table
from rich.panel import Panel

from brahmastra.domain.organizations.models import OrganizationCreate
from brahmastra.application.use_cases.org_use_cases import (
    list_organizations,
    create_organization,
    switch_active_organization,
    get_active_organization,
    get_organization,
)
from brahmastra.tui.prompts import prompt_choice, prompt_text, UserCancelledOperation

console = Console()


def _list_orgs() -> None:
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


def _switch_org(target_name: Optional[str] = None) -> None:
    orgs = list_organizations()
    if not orgs:
        console.print("[yellow]No organizations found to switch to.[/yellow]")
        return
    try:
        if not target_name:
            org_choices = [(o.name, f"{o.name} {'(Active)' if o.is_active else ''}", o.name) for o in orgs]
            target_name = prompt_choice("Select Organization to Activate", org_choices)
        switch_active_organization(target_name)
        console.print(f"[bold green]✓ Switched active profile to organization '{target_name}'[/bold green]")
    except (UserCancelledOperation, ValueError) as e:
        console.print(f"[dim]{e}[/dim]")
    try:
        prompt_text("\nPress Enter to continue")
    except UserCancelledOperation:
        pass


def _create_org(name: Optional[str] = None, desc: Optional[str] = None) -> None:
    try:
        if not name:
            name = prompt_text("New organization identifier (e.g. 'work', 'personal')")
        if not name:
            console.print("[yellow]Name cannot be empty.[/yellow]")
            return
        if desc is None:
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


def _current_org() -> None:
    active = get_active_organization()
    if not active:
        console.print("[yellow]No active organization currently set.[/yellow]")
    else:
        console.print(f"Active Organization: [bold green]{active.name}[/bold green]")
        if active.description:
            console.print(f"[dim]{active.description}[/dim]")
    try:
        prompt_text("\nPress Enter to continue")
    except UserCancelledOperation:
        pass


def _show_org(name: Optional[str] = None) -> None:
    try:
        if not name:
            active = get_active_organization()
            name = active.name if active else None
        if not name:
            console.print("[yellow]No organization specified and no active organization set.[/yellow]")
            return
        org = get_organization(name)
        table = Table(title=f"Organization: {org.name}", show_header=False)
        table.add_column("Key", style="bold cyan")
        table.add_column("Value")
        table.add_row("ID", str(org.id))
        table.add_row("Name", org.name)
        table.add_row("Description", org.description or "—")
        table.add_row("Is Active", "[green]Yes[/green]" if org.is_active else "No")
        table.add_row("Created At", org.created_at.strftime("%Y-%m-%d %H:%M:%S UTC") if org.created_at else "—")
        table.add_row("Updated At", org.updated_at.strftime("%Y-%m-%d %H:%M:%S UTC") if org.updated_at else "—")
        console.print(table)
    except Exception as exc:
        console.print(f"[bold red]Error showing organization:[/bold red] {exc}")
    try:
        prompt_text("\nPress Enter to continue")
    except UserCancelledOperation:
        pass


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
            _list_orgs()
        elif choice == "switch":
            _switch_org()
        elif choice == "create":
            _create_org()
