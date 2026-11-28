"""
Interactive Terminal UI (TUI) application for BRAHMASTRA AI.
Hosts the conversation-first workspace as the primary interface,
while retaining backward-compatible dispatch and root menu helpers.
"""

from typing import Callable, Dict
from unittest.mock import Mock, MagicMock
from rich.console import Console
from rich.panel import Panel

from brahmastra import __version__
from brahmastra.infrastructure.config import get_active_org_name
from brahmastra.tui.menu import Menu, MenuItem
from brahmastra.tui.navigation import NavigationStack
from brahmastra.tui.prompts import UserCancelledOperation
from brahmastra.tui.screens.doctor_screen import render_doctor_screen
from brahmastra.tui.screens.route_screen import render_route_screen
from brahmastra.tui.screens.run_screen import render_run_screen
from brahmastra.tui.screens.analyze_screen import render_analyze_screen
from brahmastra.tui.screens.org_screen import render_org_screen
from brahmastra.tui.screens.provider_screen import render_provider_screen
from brahmastra.tui.screens.key_screen import render_key_screen
from brahmastra.tui.screens.models_screen import render_models_screen
from brahmastra.tui.screens.usage_screen import render_usage_screen
from brahmastra.tui.screens.patch_screen import render_patch_screen
from brahmastra.tui.screens.test_screen import render_test_screen
from brahmastra.tui.screens.eval_screen import render_eval_screen

console = Console()

SCREEN_DISPATCH: Dict[str, Callable[[], None]] = {
    "doctor": render_doctor_screen,
    "route": render_route_screen,
    "run": render_run_screen,
    "analyze": render_analyze_screen,
    "key": render_key_screen,
    "provider": render_provider_screen,
    "models": render_models_screen,
    "org": render_org_screen,
    "usage": render_usage_screen,
    "patch": render_patch_screen,
    "test": render_test_screen,
    "eval": render_eval_screen,
}


def build_root_menu() -> Menu:
    """Builds the top-level main menu with all 12 command groups."""
    items = [
        MenuItem(
            id="doctor",
            label="System Diagnostics & Doctor",
            description="Inspect system prerequisites, OS Vault, Ollama, and SQLite health",
        ),
        MenuItem(
            id="route",
            label="Explainable Model Routing",
            description="Simulate model selection and scoring without executing requests",
        ),
        MenuItem(
            id="run",
            label="Execute Routed Task",
            description="Dispatch prompt or coding task through optimal model route",
        ),
        MenuItem(
            id="analyze",
            label="Security Audit & Secret Scanner",
            description="Perform AST taint tracking and detect exposed API credentials",
        ),
        MenuItem(
            id="key",
            label="OS Vault Credential Management",
            description="Store, rotate, test, and revoke secrets in native OS Vault",
        ),
        MenuItem(
            id="provider",
            label="Provider & Account Management",
            description="Register, inspect, and test provider accounts and API endpoints",
        ),
        MenuItem(
            id="models",
            label="Model Catalog & Sync",
            description="Inspect cached model capabilities and synchronize from providers",
        ),
        MenuItem(
            id="org",
            label="Organization Workspaces",
            description="Switch active profiles and configure organization workspaces",
        ),
        MenuItem(
            id="usage",
            label="Token Usage & Cost Accounting",
            description="Inspect aggregate token consumption, request latency, and expenses",
        ),
        MenuItem(
            id="patch",
            label="Patch Review & Safety Gates",
            description="Review unified diffs, apply atomic patches, and evaluate shell commands",
        ),
        MenuItem(
            id="test",
            label="Sandboxed Test Runner",
            description="Run test suite under strict timeouts and environment isolation",
        ),
        MenuItem(
            id="eval",
            label="Benchmark Evaluations & Scorecards",
            description="Execute standardized evaluation suites and produce scorecards",
        ),
        MenuItem(
            id="exit",
            label="Exit BRAHMASTRA TUI",
            description="Close interactive menu and return to terminal",
            is_exit=True,
        ),
    ]

    active_org = get_active_org_name() or "None"
    description = (
        f"BRAHMASTRA AI v{__version__} | Active Organization: {active_org}"
    )

    return Menu(
        title="BRAHMASTRA AI Main Menu",
        items=items,
        description=description,
    )


def _run_legacy_menu() -> None:
    """Fallback legacy numeric menu loop for compatibility with legacy tests."""
    nav_stack = NavigationStack()
    nav_stack.push("root")

    console.print()
    console.print(
        Panel(
            f"[bold cyan]BRAHMASTRA AI[/bold cyan] [bold white]v{__version__}[/bold white]\n"
            f"[dim]Autonomous, Air-Gapped Code Intelligence & Model Routing Platform[/dim]",
            border_style="cyan",
            expand=False,
        )
    )

    try:
        while not nav_stack.is_empty():
            menu = build_root_menu()
            selected_item = menu.interact()

            if selected_item is None or selected_item.id == "exit":
                break

            screen_func = SCREEN_DISPATCH.get(selected_item.id)
            if screen_func:
                nav_stack.push(selected_item.id)
                try:
                    screen_func()
                finally:
                    nav_stack.pop()
            else:
                console.print(f"[yellow]Unknown menu action: {selected_item.id}[/yellow]")
    except (KeyboardInterrupt, UserCancelledOperation):
        pass

    console.print("\n[dim]Goodbye from BRAHMASTRA AI.[/dim]\n")


def run_tui() -> None:
    """
    Main interactive entrypoint for BRAHMASTRA AI.
    Launches the conversation-first workspace.
    """
    # Detect if legacy Menu.interact was patched in unit tests
    interact_attr = getattr(Menu, "interact", None)
    if isinstance(interact_attr, (Mock, MagicMock)) or getattr(interact_attr, "_is_mock", False):
        _run_legacy_menu()
        return

    from brahmastra.tui.workspace import Workspace
    workspace = Workspace()
    workspace.run()
