"""
Unit tests for all TUI screen workflows, dispatching, and mocked use case execution.
"""

from unittest import mock

from brahmastra.tui.app import run_tui, build_root_menu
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
from brahmastra.domain.routing.models import RouteDecision, RoutingPreference
from brahmastra.domain.execution.models import TestResult


def test_root_menu_structure():
    menu = build_root_menu()
    assert menu.title == "BRAHMASTRA AI Main Menu"
    ids = [item.id for item in menu.items]
    expected_ids = [
        "doctor", "route", "run", "analyze", "key", "provider",
        "models", "org", "usage", "patch", "test", "eval", "exit",
    ]
    assert ids == expected_ids


def test_doctor_screen_workflow():
    with mock.patch("brahmastra.tui.screens.doctor_screen.run_doctor", return_value=True) as mock_doc, \
         mock.patch("brahmastra.tui.screens.doctor_screen.prompt_text", return_value=""):
        render_doctor_screen()
        mock_doc.assert_called_once()


def test_route_screen_workflow():
    mock_decision = RouteDecision(
        selected_model_id="qwen2.5-coder:latest",
        selected_provider="ollama",
        selected_account_name="ollama-local",
        explanation="Optimal local route selected",
        candidates_evaluated=[],
    )
    with mock.patch("brahmastra.tui.screens.route_screen.get_active_org_name", return_value="default"), \
         mock.patch("brahmastra.tui.screens.route_screen.prompt_text", side_effect=["Refactor auth handler", "0", ""]), \
         mock.patch("brahmastra.tui.screens.route_screen.prompt_choice", return_value=RoutingPreference.LOCAL_FIRST), \
         mock.patch("brahmastra.tui.screens.route_screen.prompt_confirm", return_value=False), \
         mock.patch("brahmastra.tui.screens.route_screen.resolve_route", return_value=mock_decision) as mock_resolve:
        render_route_screen()
        mock_resolve.assert_called_once()


def test_run_screen_workflow():
    with mock.patch("brahmastra.tui.screens.run_screen.get_active_org_name", return_value="default"), \
         mock.patch("brahmastra.tui.screens.run_screen.prompt_text", side_effect=["Generate test file", ""]), \
         mock.patch("brahmastra.tui.screens.run_screen.prompt_confirm", side_effect=[False, True]), \
         mock.patch("brahmastra.tui.screens.run_screen.execute_routed_request", return_value=("Generated test output", "qwen2.5-coder:latest", "ollama-local")) as mock_exec:
        render_run_screen()
        mock_exec.assert_called_once()


def test_analyze_screen_workflow(tmp_path):
    mock_report = mock.MagicMock()
    mock_report.total_files = 10
    mock_report.total_lines = 100
    mock_report.estimated_tokens = 500
    mock_report.languages = []
    mock_report.security_findings = []

    with mock.patch("brahmastra.tui.screens.analyze_screen.prompt_text", side_effect=[str(tmp_path), "5", ""]), \
         mock.patch("brahmastra.tui.screens.analyze_screen.prompt_confirm", return_value=False), \
         mock.patch("brahmastra.tui.screens.analyze_screen.analyze_repository", return_value=mock_report) as mock_ana:
        render_analyze_screen()
        mock_ana.assert_called_once()


def test_org_screen_workflow():
    with mock.patch("brahmastra.tui.screens.org_screen.get_active_organization", return_value=None), \
         mock.patch("brahmastra.tui.screens.org_screen.prompt_choice", return_value="back"):
        render_org_screen()


def test_provider_screen_workflow():
    with mock.patch("brahmastra.tui.screens.provider_screen.get_active_org_name", return_value="default"), \
         mock.patch("brahmastra.tui.screens.provider_screen.prompt_choice", return_value="back"):
        render_provider_screen()


def test_key_screen_workflow():
    with mock.patch("brahmastra.tui.screens.key_screen.get_active_org_name", return_value="default"), \
         mock.patch("brahmastra.tui.screens.key_screen.prompt_choice", return_value="back"):
        render_key_screen()


def test_models_screen_workflow():
    with mock.patch("brahmastra.tui.screens.models_screen.get_active_org_name", return_value="default"), \
         mock.patch("brahmastra.tui.screens.models_screen.prompt_choice", return_value="back"):
        render_models_screen()


def test_usage_screen_workflow():
    with mock.patch("brahmastra.tui.screens.usage_screen.get_active_org_name", return_value="default"), \
         mock.patch("brahmastra.tui.screens.usage_screen.prompt_choice", return_value="back"):
        render_usage_screen()


def test_patch_screen_workflow():
    with mock.patch("brahmastra.tui.screens.patch_screen.prompt_choice", return_value="back"):
        render_patch_screen()


def test_test_screen_workflow():
    mock_res = TestResult(
        passed=True,
        exit_code=0,
        stdout="All tests passed",
        stderr="",
        duration_seconds=1.23,
        failed_tests=[],
        error_summary="",
        timed_out=False,
    )
    with mock.patch("brahmastra.tui.screens.test_screen.prompt_text", side_effect=["tests/unit/test_cli.py", "30.0", ""]), \
         mock.patch("brahmastra.tui.screens.test_screen.prompt_confirm", return_value=True), \
         mock.patch("brahmastra.tui.screens.test_screen.run_project_tests", return_value=mock_res) as mock_test_run:
        render_test_screen()
        mock_test_run.assert_called_once()


def test_eval_screen_workflow():
    with mock.patch("brahmastra.tui.screens.eval_screen.prompt_choice", return_value="back"):
        render_eval_screen()


def test_run_tui_main_loop():
    mock_item_doc = mock.MagicMock()
    mock_item_doc.id = "doctor"

    mock_item_exit = mock.MagicMock()
    mock_item_exit.id = "exit"

    with mock.patch("brahmastra.tui.app.Menu.interact", side_effect=[mock_item_doc, mock_item_exit]), \
         mock.patch("brahmastra.tui.app.SCREEN_DISPATCH", {"doctor": mock.MagicMock()}) as mock_dispatch:
        run_tui()
        mock_dispatch["doctor"].assert_called_once()
