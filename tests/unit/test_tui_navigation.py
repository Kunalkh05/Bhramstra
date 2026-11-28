"""
Unit tests for TUI navigation stack, search filtering, and menu components.
"""

from unittest import mock
import pytest

from brahmastra.tui.navigation import NavigationStack
from brahmastra.tui.search import filter_menu_items
from brahmastra.tui.menu import MenuItem
from brahmastra.tui.prompts import (
    prompt_text,
    prompt_secret,
    prompt_confirm,
    prompt_choice,
    UserCancelledOperation,
)


def test_navigation_stack_lifecycle():
    stack = NavigationStack()
    assert stack.is_empty()
    assert stack.depth == 0
    assert stack.peek() is None
    assert stack.breadcrumbs == ""

    # Push root
    stack.push("Main Menu")
    assert not stack.is_empty()
    assert stack.depth == 1
    assert stack.peek().screen_id == "Main Menu"
    assert stack.breadcrumbs == "Main Menu"

    # Push screen
    stack.push("Credentials", {"filter": "active"})
    assert stack.depth == 2
    assert stack.peek().screen_id == "Credentials"
    assert stack.breadcrumbs == "Main Menu > Credentials"

    # Pop screen
    popped = stack.pop()
    assert popped is not None
    assert popped.screen_id == "Credentials"
    assert popped.state == {"filter": "active"}
    assert stack.depth == 1
    assert stack.peek().screen_id == "Main Menu"

    # Pop root
    root_popped = stack.pop()
    assert root_popped.screen_id == "Main Menu"
    assert stack.is_empty()
    assert stack.pop() is None


def test_search_filtering():
    items = [
        MenuItem(id="doctor", label="System Diagnostics & Doctor", description="Inspect system prerequisites"),
        MenuItem(id="route", label="Explainable Model Routing", description="Simulate model selection"),
        MenuItem(id="run", label="Execute Routed Task", description="Dispatch prompt through optimal model"),
        MenuItem(id="key", label="OS Vault Credential Management", description="Store and rotate secrets"),
    ]

    # Empty query returns all indices
    assert filter_menu_items(items, "") == [0, 1, 2, 3]
    assert filter_menu_items(items, "   ") == [0, 1, 2, 3]

    # Matching label
    doc_matches = filter_menu_items(items, "doctor")
    assert doc_matches == [0]

    # Matching description
    secret_matches = filter_menu_items(items, "secrets")
    assert secret_matches == [3]

    # Multi-token matching
    model_matches = filter_menu_items(items, "model routing")
    assert model_matches == [1]

    # No match
    nomatch = filter_menu_items(items, "xyznonexistent")
    assert nomatch == []


def test_prompts_cancellation():
    with mock.patch("brahmastra.tui.prompts.prompt", side_effect=KeyboardInterrupt):
        with pytest.raises(UserCancelledOperation):
            prompt_text("Test question")

    with mock.patch("brahmastra.tui.prompts.prompt", side_effect=EOFError):
        with pytest.raises(UserCancelledOperation):
            prompt_secret("Enter secret")

    # prompt_confirm defaults to False on cancellation
    with mock.patch("brahmastra.tui.prompts.prompt", side_effect=KeyboardInterrupt):
        assert prompt_confirm("Confirm?") is False


def test_prompt_choice_selection():
    choices = [("a", "Option A", "VAL_A"), ("b", "Option B", "VAL_B")]

    # Simulate selecting option 1 (Option A)
    with mock.patch("brahmastra.tui.prompts.prompt", return_value="1"):
        res = prompt_choice("Pick one", choices)
        assert res == "VAL_A"

    # Simulate selecting option 2 (Option B)
    with mock.patch("brahmastra.tui.prompts.prompt", return_value="2"):
        res = prompt_choice("Pick one", choices)
        assert res == "VAL_B"

    # Simulate cancellation
    with mock.patch("brahmastra.tui.prompts.prompt", side_effect=KeyboardInterrupt):
        with pytest.raises(UserCancelledOperation):
            prompt_choice("Pick one", choices)


def test_prompt_choice_arrow_key_bindings():
    choices = [("a", "Option A", "VAL_A"), ("b", "Option B", "VAL_B"), ("c", "Option C", "VAL_C")]
    captured_kb = {}

    def mock_prompt(message, key_bindings=None):
        captured_kb["kb"] = key_bindings
        return "1"

    with mock.patch("brahmastra.tui.prompts.prompt", side_effect=mock_prompt):
        res = prompt_choice("Pick one", choices)
        assert res == "VAL_A"

    kb = captured_kb["kb"]
    assert kb is not None

    mock_event = mock.MagicMock()
    mock_event.app.current_buffer.text = ""

    down_bindings = [b for b in kb.bindings if any(k.value == "down" for k in b.keys)]
    assert len(down_bindings) >= 1
    down_bindings[0].handler(mock_event)
    assert mock_event.app.current_buffer.text == "1"

    down_bindings[0].handler(mock_event)
    assert mock_event.app.current_buffer.text == "2"

    up_bindings = [b for b in kb.bindings if any(k.value == "up" for k in b.keys)]
    assert len(up_bindings) >= 1
    up_bindings[0].handler(mock_event)
    assert mock_event.app.current_buffer.text == "1"

    # Up wraps to last option
    up_bindings[0].handler(mock_event)
    assert mock_event.app.current_buffer.text == "3"
