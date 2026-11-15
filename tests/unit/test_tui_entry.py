"""
Unit tests for TUI entry detection and CLI compatibility.
"""

from unittest import mock
from typer.testing import CliRunner

from brahmastra.cli.app import app

runner = CliRunner()


def test_bare_command_launches_tui_when_interactive():
    """When both stdin and stdout are interactive TTYs and no subcommand is passed, run_tui() must be called."""
    with mock.patch("brahmastra.cli.app.is_interactive_terminal", return_value=True), \
         mock.patch("brahmastra.tui.run_tui") as mock_run_tui:
        result = runner.invoke(app, [])
        assert result.exit_code == 0
        mock_run_tui.assert_called_once()


def test_bare_command_prints_help_when_non_interactive():
    """When non-interactive (piped/scripted), bare command prints help without launching TUI."""
    with mock.patch("brahmastra.cli.app.is_interactive_terminal", return_value=False), \
         mock.patch("brahmastra.tui.run_tui") as mock_run_tui:
        result = runner.invoke(app, [])
        assert result.exit_code == 0
        mock_run_tui.assert_not_called()
        assert "Usage:" in result.output
        assert "BRAHMASTRA" in result.output


def test_subcommand_never_launches_tui_even_if_interactive():
    """Direct subcommands like 'doctor' must execute directly without launching TUI."""
    with mock.patch("brahmastra.cli.app.is_interactive_terminal", return_value=True), \
         mock.patch("brahmastra.tui.run_tui") as mock_run_tui, \
         mock.patch("brahmastra.cli.app.run_doctor", return_value=True) as mock_doctor:
        result = runner.invoke(app, ["doctor"])
        assert result.exit_code == 0
        mock_run_tui.assert_not_called()
        mock_doctor.assert_called_once()


def test_flags_bypass_tui():
    """Flags like --help and --version must execute directly without launching TUI."""
    with mock.patch("brahmastra.cli.app.is_interactive_terminal", return_value=True), \
         mock.patch("brahmastra.tui.run_tui") as mock_run_tui:
        result_help = runner.invoke(app, ["--help"])
        assert result_help.exit_code == 0
        mock_run_tui.assert_not_called()

        result_ver = runner.invoke(app, ["--version"])
        assert result_ver.exit_code == 0
        mock_run_tui.assert_not_called()
