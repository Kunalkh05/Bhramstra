"""
Unit tests for Modal Review Cards and Safety Gates in BRAHMASTRA TUI.
Verifies truthful display of patch diffs, command risk levels, and default-deny approvals.
"""

from pathlib import Path
from unittest import mock
from rich.console import Console

from brahmastra.domain.patch.models import CommandRiskLevel
from brahmastra.tui.cards import (
    render_patch_review_card,
    prompt_patch_approval,
    render_cmd_eval_card,
    prompt_destructive_confirmation,
)
from brahmastra.tui.prompts import UserCancelledOperation


def test_render_patch_review_card():
    """Patch review card displays file target, added/removed counts, and diff."""
    test_console = Console(record=True, width=100)
    diff_text = "--- a/src/auth.py\n+++ b/src/auth.py\n@@ -1,3 +1,4 @@\n def login():\n+    audit_log()\n     return True\n"

    render_patch_review_card(
        target_path=Path("src/auth.py"),
        lines_added=1,
        lines_removed=0,
        unified_diff=diff_text,
        risk_description="modifies a workspace file",
        console_instance=test_console,
    )
    output = test_console.export_text()

    assert "APPLY PATCH · REVIEW REQUIRED" in output
    assert "src/auth.py" in output
    assert "+1" in output
    assert "-0 lines" in output
    assert "modifies a workspace file" in output
    assert "audit_log()" in output


def test_prompt_patch_approval_default_deny():
    """Default Enter or 'd' denies patch application."""
    test_console = Console(record=True, width=100)

    # User presses Enter (accepting default 'd')
    with mock.patch("brahmastra.tui.cards.prompt_text", return_value="d"):
        approved = prompt_patch_approval(
            target_path=Path("src/auth.py"),
            lines_added=5,
            lines_removed=2,
            unified_diff="+ new_code()",
            console_instance=test_console,
        )
        assert approved is False

    # User cancels with Esc
    with mock.patch("brahmastra.tui.cards.prompt_text", side_effect=UserCancelledOperation("Esc")):
        approved_esc = prompt_patch_approval(
            target_path=Path("src/auth.py"),
            lines_added=5,
            lines_removed=2,
            unified_diff="+ new_code()",
            console_instance=test_console,
        )
        assert approved_esc is False


def test_prompt_patch_approval_explicit_allow():
    """Explicitly typing 'a' or 'apply' approves patch."""
    test_console = Console(record=True, width=100)

    with mock.patch("brahmastra.tui.cards.prompt_text", return_value="a"):
        approved_a = prompt_patch_approval(
            target_path=Path("src/auth.py"),
            lines_added=5,
            lines_removed=2,
            unified_diff="+ new_code()",
            console_instance=test_console,
        )
        assert approved_a is True

    with mock.patch("brahmastra.tui.cards.prompt_text", return_value="apply"):
        approved_apply = prompt_patch_approval(
            target_path=Path("src/auth.py"),
            lines_added=5,
            lines_removed=2,
            unified_diff="+ new_code()",
            console_instance=test_console,
        )
        assert approved_apply is True


def test_render_cmd_eval_card_safe_read():
    """Command safety card renders safe read commands in green."""
    test_console = Console(record=True, width=100)

    render_cmd_eval_card(
        command_str="git status",
        risk_level=CommandRiskLevel.SAFE_READ,
        requires_explicit_override=False,
        explanation="Read-only git status inspection",
        console_instance=test_console,
    )
    output = test_console.export_text()

    assert "Command Safety Evaluation" in output
    assert "git status" in output
    assert "SAFE_READ" in output
    assert "False" in output
    assert "Read-only git status inspection" in output


def test_render_cmd_eval_card_dangerous():
    """Command safety card renders dangerous commands with required override."""
    test_console = Console(record=True, width=100)

    render_cmd_eval_card(
        command_str="rm -rf /",
        risk_level=CommandRiskLevel.DANGEROUS,
        requires_explicit_override=True,
        explanation="Destructive recursive deletion",
        console_instance=test_console,
    )
    output = test_console.export_text()

    assert "Command Safety Evaluation" in output
    assert "rm -rf /" in output
    assert "DANGEROUS" in output
    assert "True" in output
    assert "Destructive recursive deletion" in output


def test_prompt_destructive_confirmation_default_deny():
    """Destructive operation confirmation defaults to deny unless explicitly confirmed."""
    test_console = Console(record=True, width=100)

    # Default deny
    with mock.patch("brahmastra.tui.cards.prompt_text", return_value="d"):
        confirmed = prompt_destructive_confirmation(
            action_label="Revoke Credential",
            target_identifier="account 'ollama', credential 'primary'",
            risk_notice="Disables credential for routing",
            console_instance=test_console,
        )
        assert confirmed is False

    # Explicit confirm
    with mock.patch("brahmastra.tui.cards.prompt_text", return_value="c"):
        confirmed_c = prompt_destructive_confirmation(
            action_label="Revoke Credential",
            target_identifier="account 'ollama', credential 'primary'",
            risk_notice="Disables credential for routing",
            console_instance=test_console,
        )
        assert confirmed_c is True


def test_key_screen_destructive_confirmation_integration():
    """Verify key_screen revoke and remove use modal destructive confirmation."""
    from brahmastra.tui.screens.key_screen import _revoke_key, _remove_key

    with mock.patch("brahmastra.tui.screens.key_screen._select_account", return_value="test-acc"), \
         mock.patch("brahmastra.tui.screens.key_screen.prompt_text", return_value="primary"), \
         mock.patch("brahmastra.tui.cards.prompt_destructive_confirmation", return_value=False) as mock_card:
        _revoke_key()
        mock_card.assert_called_once()
        assert "Revoke Credential" in mock_card.call_args[1]["action_label"]

    with mock.patch("brahmastra.tui.screens.key_screen._select_account", return_value="test-acc"), \
         mock.patch("brahmastra.tui.screens.key_screen.prompt_text", return_value="primary"), \
         mock.patch("brahmastra.tui.cards.prompt_destructive_confirmation", return_value=False) as mock_card_remove:
        _remove_key()
        mock_card_remove.assert_called_once()
        assert "Delete Credential" in mock_card_remove.call_args[1]["action_label"]
