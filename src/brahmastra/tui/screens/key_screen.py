"""
Credential management screen for BRAHMASTRA TUI (OS Vault COM).
"""

from rich.console import Console
from rich.table import Table
from rich.panel import Panel

from brahmastra.domain.credentials.models import CredentialCreate
from brahmastra.application.use_cases.credential_use_cases import (
    add_credential,
    list_credentials,
    verify_credential,
    rotate_credential,
    revoke_credential,
    remove_credential,
    list_provider_accounts,
)
from brahmastra.infrastructure.config import get_active_org_name
from brahmastra.tui.prompts import (
    prompt_choice,
    prompt_text,
    prompt_secret,
    UserCancelledOperation,
)

console = Console()


def render_key_screen() -> None:
    """Submenu for viewing and securely modifying credentials in the OS Vault."""
    while True:
        active_org = get_active_org_name() or "None"
        console.print(Panel(f"[bold cyan]Credential Management (COM Vault)[/bold cyan] (Active Org: [bold green]{active_org}[/bold green])", expand=False))

        try:
            choice = prompt_choice(
                "Credential Actions",
                [
                    ("list", "List credentials with masked previews and health", "list"),
                    ("add", "Add a new credential to OS Vault (hidden input)", "add"),
                    ("rotate", "Rotate an existing credential secret", "rotate"),
                    ("test", "Test OS Vault accessibility for a credential", "test"),
                    ("revoke", "Revoke a credential (marks inactive)", "revoke"),
                    ("remove", "Permanently remove a credential from vault", "remove"),
                    ("back", "Return to main menu", "back"),
                ],
            )
        except UserCancelledOperation:
            break

        if choice == "back":
            break
        elif choice == "list":
            _list_keys()
        elif choice == "add":
            _add_key()
        elif choice == "rotate":
            _rotate_key()
        elif choice == "test":
            _test_key()
        elif choice == "revoke":
            _revoke_key()
        elif choice == "remove":
            _remove_key()


def _list_keys() -> None:
    target_org = get_active_org_name()
    try:
        creds = list_credentials(org_name=target_org)
        if not creds:
            console.print("[yellow]No credentials registered for active organization.[/yellow]")
        else:
            table = Table(title="OS Vault Credentials", show_lines=True)
            table.add_column("Account", style="bold cyan")
            table.add_column("Label", style="bold")
            table.add_column("Masked Preview", style="dim")
            table.add_column("Vault Reference", style="dim")
            table.add_column("Status", justify="center")
            table.add_column("Health", justify="center")
            table.add_column("Last Validated", style="dim")

            for c in creds:
                status_style = "green" if c.status.value == "ACTIVE" else "red"
                health_style = "green" if c.health_status.value == "HEALTHY" else "yellow"
                table.add_row(
                    c.account_name,
                    c.label,
                    c.masked_preview,
                    c.vault_ref,
                    f"[{status_style}]{c.status.value}[/{status_style}]",
                    f"[{health_style}]{c.health_status.value}[/{health_style}]",
                    c.last_validated_at.strftime("%Y-%m-%d %H:%M") if c.last_validated_at else "Never",
                )
            console.print(table)
    except Exception as exc:
        console.print(f"[bold red]Error listing credentials:[/bold red] {exc}")

    try:
        prompt_text("\nPress Enter to continue")
    except UserCancelledOperation:
        pass


def _select_account() -> str | None:
    accounts = list_provider_accounts()
    if not accounts:
        console.print("[yellow]No provider accounts exist. Create one first via Provider menu.[/yellow]")
        return None
    choices = [(a.name, f"{a.name} ({a.provider_type})", a.name) for a in accounts]
    return prompt_choice("Select Provider Account", choices)


def _add_key() -> None:
    try:
        account_name = _select_account()
        if not account_name:
            return

        label = prompt_text("Credential Label (e.g. 'primary', 'staging')", default="primary")
        if not label:
            return

        secret = prompt_secret("Enter API Key / Token (input hidden)")
        if not secret:
            console.print("[yellow]Secret cannot be empty.[/yellow]")
            return

        active_org = get_active_org_name()
        req = CredentialCreate(
            account_name=account_name,
            label=label,
            secret=secret,
        )
        cred = add_credential(req, org_name=active_org)
        console.print(f"[bold green]✓ Credential '{cred.label}' saved securely in OS Vault[/bold green]")
        console.print(f"[dim]Vault Reference: {cred.vault_ref}[/dim]")
        console.print(f"[dim]Masked Preview:  {cred.masked_preview}[/dim]")
    except UserCancelledOperation:
        console.print("[dim]Operation cancelled.[/dim]")
    except Exception as exc:
        console.print(f"[bold red]Error storing credential:[/bold red] {exc}")

    try:
        prompt_text("\nPress Enter to continue")
    except UserCancelledOperation:
        pass


def _rotate_key() -> None:
    try:
        account_name = _select_account()
        if not account_name:
            return

        label = prompt_text("Credential Label to Rotate", default="primary")
        if not label:
            return

        new_secret = prompt_secret("Enter NEW API Key / Token (input hidden)")
        if not new_secret:
            console.print("[yellow]New secret cannot be empty.[/yellow]")
            return

        active_org = get_active_org_name()
        cred = rotate_credential(label=label, account_name=account_name, new_secret=new_secret, org_name=active_org)
        console.print(f"[bold green]✓ Credential '{cred.label}' rotated successfully in OS Vault.[/bold green]")
        console.print(f"[dim]New Preview: {cred.masked_preview}[/dim]")
    except UserCancelledOperation:
        console.print("[dim]Operation cancelled.[/dim]")
    except Exception as exc:
        console.print(f"[bold red]Error rotating credential:[/bold red] {exc}")

    try:
        prompt_text("\nPress Enter to continue")
    except UserCancelledOperation:
        pass


def _test_key() -> None:
    try:
        account_name = _select_account()
        if not account_name:
            return

        label = prompt_text("Credential Label to Test", default="primary")
        if not label:
            return

        active_org = get_active_org_name()
        valid = verify_credential(label=label, account_name=account_name, org_name=active_org)
        if valid:
            console.print(f"[bold green]✓ Credential '{label}' on account '{account_name}' is accessible in OS Vault.[/bold green]")
        else:
            console.print(f"[bold red]✗ Credential '{label}' on account '{account_name}' not found in OS Vault.[/bold red]")
    except UserCancelledOperation:
        console.print("[dim]Operation cancelled.[/dim]")
    except Exception as exc:
        console.print(f"[bold red]Error testing credential:[/bold red] {exc}")

    try:
        prompt_text("\nPress Enter to continue")
    except UserCancelledOperation:
        pass


def _revoke_key() -> None:
    try:
        account_name = _select_account()
        if not account_name:
            return

        label = prompt_text("Credential Label to Revoke", default="primary")
        if not label:
            return

        from brahmastra.tui.cards import prompt_destructive_confirmation
        confirm = prompt_destructive_confirmation(
            action_label="Revoke Credential",
            target_identifier=f"account '{account_name}', credential '{label}'",
            risk_notice="Disables credential for routing and marks status as REVOKED",
            console_instance=console,
        )
        if not confirm:
            console.print("[yellow]Aborted.[/yellow]")
            return

        active_org = get_active_org_name()
        cred = revoke_credential(label=label, account_name=account_name, org_name=active_org)
        console.print(f"[bold yellow]✓ Credential '{cred.label}' marked as REVOKED.[/bold yellow]")
    except UserCancelledOperation:
        console.print("[dim]Operation cancelled.[/dim]")
    except Exception as exc:
        console.print(f"[bold red]Error revoking credential:[/bold red] {exc}")

    try:
        prompt_text("\nPress Enter to continue")
    except UserCancelledOperation:
        pass


def _remove_key() -> None:
    try:
        account_name = _select_account()
        if not account_name:
            return

        label = prompt_text("Credential Label to Permanently Delete", default="primary")
        if not label:
            return

        from brahmastra.tui.cards import prompt_destructive_confirmation
        confirm = prompt_destructive_confirmation(
            action_label="Permanently Delete Credential",
            target_identifier=f"account '{account_name}', credential '{label}'",
            risk_notice="Permanently removes secret from native OS Vault and database",
            console_instance=console,
        )
        if not confirm:
            console.print("[yellow]Aborted.[/yellow]")
            return

        active_org = get_active_org_name()
        remove_credential(label=label, account_name=account_name, org_name=active_org)
        console.print(f"[bold green]✓ Credential '{label}' permanently removed from OS Vault and database.[/bold green]")
    except UserCancelledOperation:
        console.print("[dim]Operation cancelled.[/dim]")
    except Exception as exc:
        console.print(f"[bold red]Error removing credential:[/bold red] {exc}")

    try:
        prompt_text("\nPress Enter to continue")
    except UserCancelledOperation:
        pass
