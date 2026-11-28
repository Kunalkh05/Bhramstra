"""
Unit and regression tests for TUI Menu rendering, safe markup handling,
search filtering, and keyboard navigation.
"""

from unittest import mock
from rich.console import Console

from brahmastra.tui.app import build_root_menu
from brahmastra.tui.menu import Menu, MenuItem, _format_cell
from brahmastra.tui.prompts import UserCancelledOperation


def test_format_cell_valid_markup():
    """Valid Rich markup should be parsed and retain styles."""
    t = _format_cell("[bold red]Critical Error[/bold red]")
    assert t.plain == "Critical Error"
    assert len(t.spans) > 0


def test_format_cell_invalid_markup_fallback():
    """Unmatched, malformed markup, None, or non-string should cleanly fall back to plain Text without crashing."""
    t = _format_cell("Closing tag [/] without opening")
    assert t.plain == "Closing tag [/] without opening"

    t2 = _format_cell("Unclosed tag [bold without close")
    assert t2.plain == "Unclosed tag [bold without close"

    t3 = _format_cell("Mismatched tags [dim]text[/bold]")
    assert t3.plain == "Mismatched tags [dim]text[/bold]"

    t_none = _format_cell(None)
    assert t_none.plain == ""

    t_num = _format_cell(123)
    assert t_num.plain == "123"


def test_main_menu_rendering_without_exceptions():
    """1. Main menu rendering without exceptions."""
    menu = build_root_menu()
    test_console = Console(record=True, width=100)
    with mock.patch("brahmastra.tui.menu.console", test_console):
        menu.render()
        output = test_console.export_text()
        assert "BRAHMASTRA AI Main Menu" in output
        assert "System Diagnostics & Doctor" in output
        assert "Select number, [/] to filter, Esc to go back, Ctrl+C to exit" in output


def test_menu_rendering_empty_query():
    """2. Menu rendering with an empty search query."""
    menu = build_root_menu()
    test_console = Console(record=True, width=100)
    with mock.patch("brahmastra.tui.menu.console", test_console):
        menu.render(query="")
        output = test_console.export_text()
        assert "System Diagnostics & Doctor" in output

        menu.render(query="   ")
        output_spaced = test_console.export_text()
        assert "System Diagnostics & Doctor" in output_spaced


def test_menu_rendering_non_empty_query():
    """3. Menu rendering with a non-empty search query."""
    menu = build_root_menu()
    test_console = Console(record=True, width=100)
    with mock.patch("brahmastra.tui.menu.console", test_console):
        menu.render(query="doctor")
        output = test_console.export_text()
        assert "System Diagnostics & Doctor" in output
        assert "(Filter: 'doctor')" in output
        # Non-matching item should not be present
        assert "OS Vault Credential Management" not in output


def test_menu_rendering_special_characters():
    """4. Menu rendering with special characters."""
    menu = build_root_menu()
    test_console = Console(record=True, width=100)
    with mock.patch("brahmastra.tui.menu.console", test_console):
        # Query with brackets, slashes, quotes, regex chars
        menu.render(query=r"!@#$%^&*()_+-=[]{}|;':,.<>?/`~")
        output = test_console.export_text()
        assert "Search Filter" in output
        assert "No actions found matching" in output


def test_menu_rendering_rich_formatting():
    """5. Menu rendering with Rich formatting in items and title."""
    custom_items = [
        MenuItem(id="item1", label="[bold green]Active Target[/bold green]", description="[dim]Status: OK[/dim]"),
        MenuItem(id="item2", label="[cyan]Secondary Action[/cyan]", description="[yellow]Warning Notice[/yellow]"),
    ]
    menu = Menu(title="[bold blue]Formatted Menu[/bold blue]", items=custom_items)
    test_console = Console(record=True, width=100)
    with mock.patch("brahmastra.tui.menu.console", test_console):
        menu.render()
        output = test_console.export_text()
        assert "Active Target" in output
        assert "Status: OK" in output
        assert "Secondary Action" in output


def test_menu_rendering_dynamic_markup_like_strings():
    """6. Dynamic text containing markup-like strings should not crash Rich parser."""
    malformed_items = [
        MenuItem(id="m1", label="Option with [/] stray closing tag", description="Description with [unclosed tag"),
        MenuItem(id="m2", label="Option with [/dim] tag", description="Regex [a-z0-9_]+ match"),
        MenuItem(id="m3", label="Nested style reset [dim][/][/dim]", description="Trailing closing [/]"),
    ]
    menu = Menu(title="Raw [Unclosed Title", items=malformed_items)
    test_console = Console(record=True, width=100)
    with mock.patch("brahmastra.tui.menu.console", test_console):
        menu.render()
        output = test_console.export_text()
        assert "Option with [/] stray closing tag" in output
        assert "Regex [a-z0-9_]+ match" in output


def test_menu_rendering_empty_and_filtered_no_match():
    """7. Empty menu or filtered results with no match."""
    empty_menu = Menu(title="Empty Menu", items=[])
    test_console = Console(record=True, width=100)
    with mock.patch("brahmastra.tui.menu.console", test_console):
        empty_menu.render()
        output = test_console.export_text()
        assert "No actions found matching ''. Press Esc or enter a new query." in output

        # Search query that returns no items and contains closing tags
        menu = build_root_menu()
        menu.render(query="[/yellow] [/dim] non-existent-token")
        output_filter = test_console.export_text()
        assert "No actions found matching '[/yellow] [/dim] non-existent-token'" in output_filter

        # Edge cases: None query and None title
        empty_menu.render(query=None)
        none_title_menu = Menu(title=None, items=[])
        none_title_menu.render(query=None)


def test_menu_arrow_key_navigation_bindings():
    """8. Arrow-key navigation bindings in Menu.interact."""
    items = [
        MenuItem(id="first", label="First Option", description="First desc"),
        MenuItem(id="second", label="Second Option", description="Second desc"),
        MenuItem(id="third", label="Third Option", description="Third desc"),
    ]
    menu = Menu(title="Nav Menu", items=items)

    captured_kb = {}

    def mock_prompt_text(message, default="", validator=None, key_bindings=None):
        captured_kb["kb"] = key_bindings
        return "1"

    with mock.patch("brahmastra.tui.menu.prompt_text", side_effect=mock_prompt_text):
        selected = menu.interact()
        assert selected is not None
        assert selected.id == "first"

    # Verify arrow keybindings were attached
    kb = captured_kb["kb"]
    assert kb is not None

    # Test buffer cycling logic for up and down handlers
    mock_event = mock.MagicMock()
    mock_event.app.current_buffer.text = ""

    # Find the 'down' handler
    down_bindings = [b for b in kb.bindings if any(k.value == "down" for k in b.keys)]
    assert len(down_bindings) >= 1
    down_handler = down_bindings[0].handler

    # Calling down on empty buffer selects first option ("1")
    down_handler(mock_event)
    assert mock_event.app.current_buffer.text == "1"

    # Calling down again should set buffer to "2"
    down_handler(mock_event)
    assert mock_event.app.current_buffer.text == "2"

    # Calling down again should set buffer to "3"
    down_handler(mock_event)
    assert mock_event.app.current_buffer.text == "3"

    # Calling down again wraps around to "1"
    down_handler(mock_event)
    assert mock_event.app.current_buffer.text == "1"

    # Find the 'up' handler
    up_bindings = [b for b in kb.bindings if any(k.value == "up" for k in b.keys)]
    assert len(up_bindings) >= 1
    up_handler = up_bindings[0].handler

    # Calling up from "1" should wrap around to "3"
    up_handler(mock_event)
    assert mock_event.app.current_buffer.text == "3"

    # Calling up from "3" should go to "2"
    up_handler(mock_event)
    assert mock_event.app.current_buffer.text == "2"

    # When user manually inputs "2", down should advance to "3"
    mock_event.app.current_buffer.text = "2"
    down_handler(mock_event)
    assert mock_event.app.current_buffer.text == "3"


def test_menu_search_filtering_interact():
    """9. Search filtering inside Menu.interact."""
    menu = build_root_menu()

    # Step 1: User types "/doctor" to filter
    # Step 2: User selects "1" (the only matching item)
    with mock.patch("brahmastra.tui.menu.prompt_text", side_effect=["/doctor", "1"]):
        selected = menu.interact()
        assert selected is not None
        assert selected.id == "doctor"

    # Step 1: User types "doctor" directly without slash (convenience fallback)
    # Step 2: User clears filter with "clear"
    # Step 3: User selects item 13 ("exit")
    with mock.patch("brahmastra.tui.menu.prompt_text", side_effect=["doctor", "clear", "13"]):
        selected = menu.interact()
        assert selected is not None
        assert selected.id == "exit"


def test_menu_escape_and_ctrl_c_handling():
    """10. Escape and Ctrl+C handling in Menu.interact."""
    menu = build_root_menu()

    # Esc pressed -> UserCancelledOperation
    with mock.patch("brahmastra.tui.menu.prompt_text", side_effect=UserCancelledOperation("Esc pressed")):
        assert menu.interact() is None

    # Ctrl+C pressed -> UserCancelledOperation
    with mock.patch("brahmastra.tui.menu.prompt_text", side_effect=UserCancelledOperation("Ctrl+C pressed")):
        assert menu.interact() is None
