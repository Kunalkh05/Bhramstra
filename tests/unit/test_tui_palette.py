"""
Unit tests for the Searchable Slash-Command Palette in BRAHMASTRA TUI.
Verifies command coverage, category grouping, deterministic filtering,
and typo suggestion.
"""

from unittest import mock
from rich.console import Console

from brahmastra.tui.palette import (
    COMMAND_REGISTRY,
    filter_palette,
    render_palette_panel,
    suggest_closest_command,
    show_palette_interactive,
)


def test_palette_registry_complete_coverage():
    """All direct CLI commands and subcommands must be present in the palette registry."""
    names = [item.name for item in COMMAND_REGISTRY]

    required_commands = [
        "/doctor",
        "/route",
        "/run",
        "/analyze",
        "/test",
        "/org",
        "/org add",
        "/org list",
        "/org current",
        "/org switch",
        "/org show",
        "/provider",
        "/provider add",
        "/provider list",
        "/provider test",
        "/key",
        "/key add",
        "/key list",
        "/key test",
        "/key rotate",
        "/key revoke",
        "/key remove",
        "/models",
        "/models list",
        "/models sync",
        "/usage",
        "/patch",
        "/patch preview",
        "/patch apply",
        "/patch eval-cmd",
        "/eval",
        "/eval list",
        "/eval run",
        "/help",
        "/new",
        "/exit",
    ]

    for req in required_commands:
        assert req in names, f"Required command {req} missing from palette registry"


def test_palette_excludes_unimplemented_mock_features():
    """Do not advertise absent /agents, /tasks, /resume, or /context in the palette."""
    names = [item.name for item in COMMAND_REGISTRY]
    prohibited = ["/agents", "/tasks", "/resume", "/context", "/fork", "/permissions"]
    for p in prohibited:
        assert p not in names, f"Prohibited unbacked feature {p} found in palette!"


def test_palette_filtering_prefix():
    """Query '/key revo' should narrow down to '/key revoke'."""
    results = filter_palette(COMMAND_REGISTRY, "/key revo")
    assert len(results) >= 1
    assert results[0].name == "/key revoke"


def test_palette_filtering_keyword_in_description():
    """Query 'audit' should find '/analyze'."""
    results = filter_palette(COMMAND_REGISTRY, "audit")
    names = [r.name for r in results]
    assert "/analyze" in names


def test_palette_filtering_category():
    """Query 'inspect' should match inspect commands."""
    results = filter_palette(COMMAND_REGISTRY, "inspect")
    names = [r.name for r in results]
    assert "/doctor" in names
    assert "/analyze" in names
    assert "/test" in names


def test_palette_filtering_empty_query():
    """Empty query returns all registry items."""
    results = filter_palette(COMMAND_REGISTRY, "")
    assert len(results) == len(COMMAND_REGISTRY)

    results_whitespace = filter_palette(COMMAND_REGISTRY, "   ")
    assert len(results_whitespace) == len(COMMAND_REGISTRY)


def test_palette_filtering_no_matches():
    """Query with nonsense returns empty list."""
    results = filter_palette(COMMAND_REGISTRY, "xyz123_nonexistent_token")
    assert len(results) == 0


def test_palette_suggest_closest_command():
    """Typo in command name suggests the closest canonical command."""
    suggestion = suggest_closest_command("/doctro")
    assert suggestion == "/doctor"

    suggestion_patch = suggest_closest_command("/pacth")
    assert suggestion_patch == "/patch"


def test_palette_render_panel():
    """Palette panel renders correctly formatted Rich Panel with ❯ marker and categories."""
    filtered = filter_palette(COMMAND_REGISTRY, "/key")
    test_console = Console(record=True, width=100)

    panel = render_palette_panel(filtered, selected_index=0, query="/key", width=100)
    test_console.print(panel)
    output = test_console.export_text()

    assert "COMMANDS" in output
    assert "Filter: /key" in output
    assert "❯" in output
    assert "SECURITY / DATA" in output
    assert "/key" in output
    assert "CONFIRM" in output or "READ-ONLY" in output
    assert "↑/↓ move · Tab insert · Enter choose · Esc close" in output


def test_palette_render_panel_no_matches():
    """Palette panel with empty results displays guidance."""
    test_console = Console(record=True, width=100)
    panel = render_palette_panel([], selected_index=0, query="/invalid", width=100)
    test_console.print(panel)
    output = test_console.export_text()

    assert "No commands matching '/invalid'" in output
    assert "Type /help for command list" in output


def test_palette_interactive_selection():
    """Interactive palette selection chooses command via prompt."""
    with mock.patch("brahmastra.tui.palette.prompt", return_value="/doctor"):
        chosen = show_palette_interactive(initial_query="/doc")
        assert chosen == "/doctor"

    # Cancellation via Esc
    with mock.patch("brahmastra.tui.palette.prompt", return_value=None):
        chosen_esc = show_palette_interactive()
        assert chosen_esc is None


def test_palette_render_panel_windowing_edge_cases():
    """Verify windowing handles <= 7 items and scrolling > 7 items without slicing errors."""
    filtered_small = filter_palette(COMMAND_REGISTRY, "/patch eval-cmd")
    panel_small = render_palette_panel(filtered_small, selected_index=0, query="eval-cmd", width=80)
    assert panel_small is not None

    filtered_large = COMMAND_REGISTRY  # 36 items
    panel_scrolled = render_palette_panel(filtered_large, selected_index=20, query="", width=80)
    assert panel_scrolled is not None
