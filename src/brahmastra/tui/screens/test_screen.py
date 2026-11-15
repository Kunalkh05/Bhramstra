"""
Controlled test execution and verification screen for BRAHMASTRA TUI.
"""

from rich.box import ROUNDED
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from brahmastra.application.use_cases.execution_use_cases import run_project_tests
from brahmastra.tui.prompts import (
    prompt_confirm,
    prompt_text,
    UserCancelledOperation,
)

console = Console()


def render_test_screen() -> None:
    """Prompt user for target and execute tests in an isolated, sandboxed subprocess."""
    console.print(Panel("[bold cyan]Sandboxed Test Runner[/bold cyan]", expand=False))

    try:
        target = prompt_text("Optional test path or file (leave empty for all tests)", default="")
        timeout_str = prompt_text("Execution timeout in seconds", default="30.0")
        try:
            timeout = float(timeout_str)
        except ValueError:
            timeout = 30.0

        strip_env = prompt_confirm("Strip sensitive environment variables for isolation?", default=True)

    except UserCancelledOperation:
        console.print("[dim]Test run cancelled.[/dim]")
        return

    console.print(f"\n[bold cyan]Executing test suite...[/bold cyan] [dim](Timeout: {timeout}s)[/dim]")
    try:
        result = run_project_tests(
            target=target or None,
            timeout_seconds=timeout,
            strip_sensitive_env=strip_env,
        )

        if result.timed_out:
            console.print(
                Panel(
                    f"[bold red]EXECUTION TIMEOUT:[/bold red] Test process exceeded {timeout}s limit and was terminated.",
                    title="[bold red]Sandbox Violation[/bold red]",
                    box=ROUNDED,
                    border_style="red",
                )
            )
        elif result.passed:
            console.print(
                f"[bold green]✓ All tests passed successfully[/bold green] [dim]({result.duration_seconds}s)[/dim]"
            )
        else:
            fail_table = Table(box=ROUNDED, show_header=True, header_style="bold red")
            fail_table.add_column("Failed Test Target", style="bold white", width=55)
            fail_table.add_column("Status", style="bold red", width=12)

            if result.failed_tests:
                for ft in result.failed_tests:
                    fail_table.add_row(ft, "FAILED")
                console.print(fail_table)

            if result.error_summary:
                console.print(
                    Panel(
                        result.error_summary,
                        title="[bold red]Test Failure Diagnosis[/bold red]",
                        box=ROUNDED,
                        border_style="red",
                    )
                )

            console.print(
                f"[bold red]✗ Test suite failed with exit code {result.exit_code}[/bold red] [dim]({result.duration_seconds}s)[/dim]"
            )

    except Exception as exc:
        console.print(f"[bold red]Error executing test suite:[/bold red] {exc}")

    try:
        prompt_text("\nPress Enter to return to main menu")
    except UserCancelledOperation:
        pass
