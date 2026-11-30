"""
Unit tests for the Conversation-first Workspace in BRAHMASTRA TUI.
Verifies layout rendering, session-local state management, multiline input,
editor integration, slash command dispatching, and truthful usage reporting.
"""

from unittest import mock
from rich.console import Console

from brahmastra.application.use_cases.agent_use_cases import AgentRunResult
from brahmastra.domain.routing.models import RouteDecision
from brahmastra.domain.providers.models import GenerationResponse, GenerationUsage, ChatMessage, ModelCapability, ModelInfo
from brahmastra.tui.workspace import (
    Workspace,
    ConversationTurn,
    truncate_path_left,
)


def _local_route_fakes():
    decision = RouteDecision(
        selected_model_id="qwen2.5-coder:latest",
        selected_provider="ollama",
        selected_account_name="ollama-local",
        explanation="Local preference met",
        candidates_evaluated=[],
    )
    model = ModelInfo(
        id=decision.selected_model_id,
        name="Qwen Coder",
        provider="ollama",
        context_window=32_000,
        capabilities=[ModelCapability.CHAT, ModelCapability.FUNCTION_CALLING],
        is_local=True,
    )
    return decision, model


def _remote_route_fakes():
    decision = RouteDecision(
        selected_model_id="openai/gpt-4.1-mini",
        selected_provider="openrouter",
        selected_account_name="openrouter-personal",
        explanation="Remote route selected",
        candidates_evaluated=[],
    )
    model = ModelInfo(
        id=decision.selected_model_id,
        name="GPT mini",
        provider="openrouter",
        capabilities=[ModelCapability.CHAT, ModelCapability.FUNCTION_CALLING],
        is_local=False,
    )
    return decision, model


def test_truncate_path_left():
    """Path truncation preserves rightmost components with leading ellipsis."""
    short_p = "~/work"
    assert truncate_path_left(short_p, max_len=10) == "~/work"

    long_p = "/Users/developer/very/deeply/nested/project/dir"
    truncated = truncate_path_left(long_p, max_len=20)
    assert len(truncated) <= 20
    assert truncated.startswith("…/")
    assert truncated.endswith("dir")


def test_workspace_initial_state():
    """Initial workspace state initializes with ready state and session-local memory."""
    with mock.patch("brahmastra.tui.workspace.get_active_org_name", return_value="research"):
        ws = Workspace()
        assert ws.state.active_org == "research"
        assert ws.state.route_mode == "auto"
        assert ws.state.execution_state == "READY"
        assert len(ws.state.in_memory_messages) == 0
        assert len(ws.state.rendered_turns) == 0


def test_workspace_header_rendering_standard_width():
    """Header renders full panel at 80+ width with org, workspace, route, and state."""
    test_console = Console(record=True, width=100)
    with mock.patch("brahmastra.tui.workspace.get_active_org_name", return_value="research"):
        ws = Workspace(console_instance=test_console)
        ws.render_header(width=100)
        output = test_console.export_text()

        assert "BRAHMASTRA" in output
        assert "org: research" in output
        assert "route: auto" in output
        assert "READY" in output


def test_workspace_header_rendering_narrow_width():
    """Header gracefully reflows for narrow (<80) and compact (<60) terminals."""
    # Narrow width (70 cols)
    test_console_narrow = Console(record=True, width=70)
    with mock.patch("brahmastra.tui.workspace.get_active_org_name", return_value="research"):
        ws = Workspace(console_instance=test_console_narrow)
        ws.render_header(width=70)
        out_narrow = test_console_narrow.export_text()
        assert "BRAHMASTRA" in out_narrow
        assert "research" in out_narrow

    # Compact width (50 cols)
    test_console_compact = Console(record=True, width=50)
    with mock.patch("brahmastra.tui.workspace.get_active_org_name", return_value="research"):
        ws_compact = Workspace(console_instance=test_console_compact)
        ws_compact.render_header(width=50)
        out_compact = test_console_compact.export_text()
        assert "BRAHMASTRA" in out_compact
        assert "[research]" in out_compact


def test_workspace_header_no_color():
    """Header in NO_COLOR environment renders plain text labels."""
    test_console = Console(record=True, width=100, no_color=True)
    with mock.patch("brahmastra.tui.workspace.get_active_org_name", return_value="research"):
        ws = Workspace(console_instance=test_console)
        ws.render_header(width=100)
        output = test_console.export_text()
        assert "[READY]" in output


def test_workspace_welcome_banner_truthful_notice():
    """Welcome banner must explicitly state that context is held in memory and lost on exit."""
    test_console = Console(record=True, width=100)
    ws = Workspace(console_instance=test_console)
    ws.render_welcome_banner()
    output = test_console.export_text()

    assert "session-local conversation" in output
    assert "Conversation context is held in process memory and lost on exit" in output


def test_workspace_prompt_turn_successful_execution():
    """Prompt turn sends in-memory context, updates state, and renders honest metadata."""
    test_console = Console(record=True, width=140)
    with mock.patch("brahmastra.tui.workspace.get_active_org_name", return_value="research"):
        ws = Workspace(console_instance=test_console)

        mock_resp = GenerationResponse(
            content="The model was chosen based on local priority.",
            model="qwen2.5-coder:latest",
            usage=GenerationUsage(
                prompt_tokens=100,
                completion_tokens=50,
                total_tokens=150,
                cost_micro_usd=1234,
            ),
        )
        mock_dec, model = _local_route_fakes()
        agent_result = AgentRunResult(
            response=mock_resp,
            decision=mock_dec,
            conversation_messages=[ChatMessage(role="user", content="Why was local model chosen?")],
        )

        with mock.patch("brahmastra.tui.workspace.resolve_route", return_value=mock_dec), \
             mock.patch("brahmastra.tui.workspace.get_cached_models", return_value=[model]), \
             mock.patch("brahmastra.tui.workspace.run_project_agent", return_value=agent_result) as mock_agent:
            ws.handle_prompt_turn("Why was local model chosen?")

            mock_agent.assert_called_once()
            # Verify in-memory messages accumulated
            assert len(ws.state.in_memory_messages) == 2
            assert ws.state.in_memory_messages[0].role == "user"
            assert ws.state.in_memory_messages[0].content == "Why was local model chosen?"
            assert ws.state.in_memory_messages[1].role == "assistant"
            assert ws.state.in_memory_messages[1].content == "The model was chosen based on local priority."

            # Verify truthful cost reporting
            output = test_console.export_text()
            assert "YOU" in output
            assert "Why was local model chosen?" in output
            assert "BRAHMASTRA" in output
            assert "150 tokens" in output
            assert "cost: $0.001234" in output


def test_workspace_prompt_turn_no_active_org():
    """When no organization is active, prompt turn aborts with guidance to /org switch."""
    test_console = Console(record=True, width=100)
    with mock.patch("brahmastra.tui.workspace.get_active_org_name", return_value="none"):
        ws = Workspace(console_instance=test_console)

        with mock.patch("brahmastra.tui.workspace.run_project_agent") as mock_agent:
            ws.handle_prompt_turn("Test prompt without org")
            mock_agent.assert_not_called()

            output = test_console.export_text()
            assert "No active organization profile selected" in output
            assert "/org switch" in output


def test_missing_model_catalog_offers_sync_and_preserves_prompt():
    """First use offers catalog sync in place without silently sending the draft."""
    test_console = Console(record=True, width=120)
    decision = RouteDecision(
        explanation="No models are cached in SQLite for organization 'research'.",
    )
    accounts = [mock.Mock(name="openrouter-personal")]
    accounts[0].name = "openrouter-personal"
    synced_models = [mock.sentinel.model]

    with mock.patch("brahmastra.tui.workspace.get_active_org_name", return_value="research"):
        ws = Workspace(console_instance=test_console)
        with mock.patch("brahmastra.tui.workspace.resolve_route", return_value=decision), \
             mock.patch("brahmastra.tui.workspace.list_provider_accounts", return_value=accounts), \
             mock.patch("brahmastra.tui.workspace.prompt_confirm", return_value=True) as confirm, \
             mock.patch("brahmastra.tui.workspace.sync_models_for_account", return_value=synced_models) as sync, \
             mock.patch("brahmastra.tui.workspace.run_project_agent") as agent:
            ws.handle_prompt_turn("hello")

    sync.assert_called_once_with("openrouter-personal")
    confirm.assert_called_once_with(
        "No model catalog is loaded yet. Sync models from your configured provider now?",
        default=True,
    )
    agent.assert_not_called()
    assert ws.state.draft == "hello"
    output = test_console.export_text()
    assert "press Enter to send it" in output


def test_workspace_prompt_turn_error_preserves_draft():
    """When execution fails, draft is preserved and status is set to FAILED."""
    test_console = Console(record=True, width=100)
    with mock.patch("brahmastra.tui.workspace.get_active_org_name", return_value="research"):
        ws = Workspace(console_instance=test_console)

        decision, model = _local_route_fakes()
        with mock.patch("brahmastra.tui.workspace.resolve_route", return_value=decision), \
             mock.patch("brahmastra.tui.workspace.get_cached_models", return_value=[model]), \
             mock.patch("brahmastra.tui.workspace.run_project_agent", side_effect=RuntimeError("Provider unreachable")):
            ws.handle_prompt_turn("Failing prompt instructions")
            assert ws.state.execution_state == "FAILED"
            assert ws.state.draft == "Failing prompt instructions"
            assert len(ws.state.in_memory_messages) == 2
            assert ws.state.in_memory_messages[0].role == "user"
            assert ws.state.in_memory_messages[0].content == "Failing prompt instructions"
            assert ws.state.in_memory_messages[1].role == "assistant"
            assert "Provider unreachable" in ws.state.in_memory_messages[1].content

            output = test_console.export_text()
            assert "Execution Error" in output
            assert "Provider unreachable" in output
            assert "Your input remains draft-recoverable" in output


def test_workspace_reset_conversation_flow():
    """'/new' command confirms and clears process-local conversation memory."""
    test_console = Console(record=True, width=100)
    ws = Workspace(console_instance=test_console)
    ws.state.in_memory_messages.append(ChatMessage(role="user", content="Turn 1"))
    ws.state.rendered_turns.append(ConversationTurn(role="YOU", content="Turn 1"))

    # Confirmed reset
    with mock.patch("brahmastra.tui.workspace.prompt_confirm", return_value=True):
        ws.reset_conversation()
        assert len(ws.state.in_memory_messages) == 0
        assert len(ws.state.rendered_turns) == 0
        output = test_console.export_text()
        assert "In-memory conversation context cleared" in output

    # When already empty
    test_console.clear()
    ws.reset_conversation()
    output_empty = test_console.export_text()
    assert "Conversation is already empty" in output_empty


def test_workspace_reset_conversation_cancelled():
    """'/new' cancelled preserves conversation context."""
    test_console = Console(record=True, width=100)
    ws = Workspace(console_instance=test_console)
    ws.state.in_memory_messages.append(ChatMessage(role="user", content="Turn 1"))

    with mock.patch("brahmastra.tui.workspace.prompt_confirm", return_value=False):
        ws.reset_conversation()
        assert len(ws.state.in_memory_messages) == 1
        output = test_console.export_text()
        assert "Conversation context preserved" in output


def test_workspace_slash_command_dispatch():
    """Slash command dispatches to existing screen function."""
    ws = Workspace()

    with mock.patch("brahmastra.tui.workspace.render_doctor_screen") as mock_doctor:
        ws.handle_slash_command("/doctor")
        mock_doctor.assert_called_once()

    with mock.patch("brahmastra.tui.workspace.render_usage_screen") as mock_usage:
        ws.handle_slash_command("/usage")
        mock_usage.assert_called_once()


def test_workspace_unknown_slash_command_suggests_typo():
    """Typo in slash command suggests closest match and does NOT call model provider."""
    test_console = Console(record=True, width=100)
    ws = Workspace(console_instance=test_console)

    with mock.patch("brahmastra.tui.workspace.run_project_agent") as mock_agent:
        ws.handle_slash_command("/doctro")
        mock_agent.assert_not_called()

        output = test_console.export_text()
        assert "Unknown command: '/doctro'" in output
        assert "Did you mean /doctor?" in output


def test_workspace_open_editor_draft():
    """$EDITOR integration safely writes and reloads draft."""
    ws = Workspace()
    ws.state.draft = "Draft line 1"

    def mock_subprocess_call(cmd):
        file_path = cmd[1]
        with open(file_path, "a", encoding="utf-8") as f:
            f.write("\nAppended line from editor")
        return 0

    with mock.patch.dict("os.environ", {"EDITOR": "dummy_editor"}), \
         mock.patch("subprocess.call", side_effect=mock_subprocess_call):
        new_draft = ws.open_editor_for_draft()
        assert "Appended line from editor" in new_draft


def test_workspace_run_loop_exit_command():
    """Workspace run loop exits cleanly when user submits '/exit'."""
    test_console = Console(record=True, width=100)
    ws = Workspace(console_instance=test_console)

    with mock.patch("brahmastra.tui.workspace.prompt", side_effect=["/exit"]):
        ws.run()
        output = test_console.export_text()
        assert "Goodbye from BRAHMASTRA AI" in output


def test_workspace_route_mode_toggle():
    """Toggling /route local and /route auto updates route_mode, require_local, and header."""
    ws = Workspace()
    assert ws.state.route_mode == "auto"
    assert ws.state.require_local is False

    ws.handle_slash_command("/route local")
    assert ws.state.route_mode == "local only"
    assert ws.state.require_local is True

    ws.handle_slash_command("/route auto")
    assert ws.state.route_mode == "auto"
    assert ws.state.require_local is False


def test_workspace_prompt_turn_sends_local_route_without_confirmation():
    """Enter sends local requests directly; confirmation is reserved for remote data transfer."""
    test_console = Console(record=True, width=100)
    with mock.patch("brahmastra.tui.workspace.get_active_org_name", return_value="research"):
        ws = Workspace(console_instance=test_console)

        decision, model = _local_route_fakes()
        with mock.patch("brahmastra.tui.workspace.resolve_route", return_value=decision), \
             mock.patch("brahmastra.tui.workspace.get_cached_models", return_value=[model]), \
             mock.patch("brahmastra.tui.workspace.prompt_confirm", side_effect=AssertionError("unexpected prompt")) as confirm, \
             mock.patch("brahmastra.tui.workspace.run_project_agent", side_effect=RuntimeError("test provider response")) as mock_agent:
            ws.handle_prompt_turn("Cancelled prompt text")
            mock_agent.assert_called_once()
            confirm.assert_not_called()


def test_remote_route_consent_is_remembered_for_later_prompts():
    """The first remote turn asks once, then Enter dispatches directly on that route."""
    test_console = Console(record=True, width=120)
    with mock.patch("brahmastra.tui.workspace.get_active_org_name", return_value="research"):
        ws = Workspace(console_instance=test_console)
        decision, model = _remote_route_fakes()
        with mock.patch("brahmastra.tui.workspace.resolve_route", return_value=decision), \
             mock.patch("brahmastra.tui.workspace.get_cached_models", return_value=[model]), \
             mock.patch("brahmastra.tui.workspace.has_remote_route_approval", side_effect=[False, True]), \
             mock.patch("brahmastra.tui.workspace.approve_remote_route") as remember, \
             mock.patch("brahmastra.tui.workspace.prompt_confirm", return_value=True) as confirm, \
             mock.patch("brahmastra.tui.workspace.run_project_agent", side_effect=RuntimeError("test provider response")) as agent:
            ws.handle_prompt_turn("first prompt")
            ws.handle_prompt_turn("second prompt")

    confirm.assert_called_once()
    assert "remembered for future prompts" in confirm.call_args.args[0]
    remember.assert_called_once()
    assert agent.call_count == 2


def test_workspace_prompt_turn_error_removes_ghost_turn():
    """Execution error removes failed user turn from rendered_turns and gives recovery guidance."""
    test_console = Console(record=True, width=100)
    with mock.patch("brahmastra.tui.workspace.get_active_org_name", return_value="research"):
        ws = Workspace(console_instance=test_console)

        decision, model = _local_route_fakes()
        with mock.patch("brahmastra.tui.workspace.resolve_route", return_value=decision), \
             mock.patch("brahmastra.tui.workspace.get_cached_models", return_value=[model]), \
             mock.patch("brahmastra.tui.workspace.run_project_agent", side_effect=RuntimeError("No eligible route found")):
            ws.handle_prompt_turn("Prompt that encounters routing error")
            assert len(ws.state.rendered_turns) == 0
            assert ws.state.draft == "Prompt that encounters routing error"
            output = test_console.export_text()
            assert "/models sync" in output


def test_workspace_openrouter_inflight_limit_keeps_error_in_context():
    """A failed turn can be discussed later and explains how to recover from 402."""
    test_console = Console(record=True, width=120)
    error = RuntimeError(
        "OpenRouter error (HTTP 402): Retry after in-flight requests settle."
    )
    with mock.patch("brahmastra.tui.workspace.get_active_org_name", return_value="research"):
        ws = Workspace(console_instance=test_console)
        decision, model = _local_route_fakes()
        with mock.patch("brahmastra.tui.workspace.resolve_route", return_value=decision), \
             mock.patch("brahmastra.tui.workspace.get_cached_models", return_value=[model]), \
             mock.patch("brahmastra.tui.workspace.prompt_confirm", return_value=True), \
             mock.patch("brahmastra.tui.workspace.run_project_agent", side_effect=error):
            ws.handle_prompt_turn("analyze this project")

    assert len(ws.state.in_memory_messages) == 2
    assert ws.state.in_memory_messages[0].content == "analyze this project"
    assert "HTTP 402" in ws.state.in_memory_messages[1].content
    assert "Wait briefly" in test_console.export_text()


def test_followup_request_receives_previous_failed_turn_context():
    """The next model call can refer to a failed turn from the same session."""
    test_console = Console(record=True, width=120)
    with mock.patch("brahmastra.tui.workspace.get_active_org_name", return_value="research"):
        ws = Workspace(console_instance=test_console)
        decision, model = _local_route_fakes()
        success = AgentRunResult(
            response=GenerationResponse(content="Yes, the previous turn hit a limit.", model=model.id),
            decision=decision,
            conversation_messages=[ChatMessage(role="user", content="Did that hit a limit?")],
        )
        with mock.patch("brahmastra.tui.workspace.resolve_route", return_value=decision), \
             mock.patch("brahmastra.tui.workspace.get_cached_models", return_value=[model]), \
             mock.patch(
                 "brahmastra.tui.workspace.run_project_agent",
                 side_effect=[RuntimeError("OpenRouter error (HTTP 402): in-flight requests."), success],
             ) as run_agent:
            ws.handle_prompt_turn("analyze this project")
            ws.handle_prompt_turn("Did that hit a limit?")

    followup_messages = run_agent.call_args_list[1].args[1]
    assert [message.role for message in followup_messages] == ["user", "assistant", "user"]
    assert followup_messages[0].content == "analyze this project"
    assert "HTTP 402" in followup_messages[1].content
    assert followup_messages[2].content == "Did that hit a limit?"


def test_workspace_direct_subcommand_dispatch():
    """Direct subcommands like /org list, /key list, /models sync dispatch directly to action functions."""
    ws = Workspace()

    with mock.patch("brahmastra.tui.screens.org_screen._list_orgs") as mock_list_orgs:
        ws.handle_slash_command("/org list")
        mock_list_orgs.assert_called_once()

    with mock.patch("brahmastra.tui.screens.key_screen._list_keys") as mock_list_keys:
        ws.handle_slash_command("/key list")
        mock_list_keys.assert_called_once()

    with mock.patch("brahmastra.tui.screens.models_screen._sync_models") as mock_sync_models:
        ws.handle_slash_command("/models sync")
        mock_sync_models.assert_called_once()


def test_workspace_run_loop_palette_trigger():
    """Workspace run loop handles __OPEN_PALETTE__: trigger from / or Tab key."""
    test_console = Console(record=True, width=100)
    ws = Workspace(console_instance=test_console)

    with mock.patch("brahmastra.tui.workspace.prompt", side_effect=["__OPEN_PALETTE__:/doc", "/exit"]), \
         mock.patch("brahmastra.tui.workspace.show_palette_interactive", return_value="/doctor") as mock_show:
        ws.run()
        mock_show.assert_called_once_with(initial_query="/doc", console_instance=ws.console)
        assert ws.state.draft == "/doctor"

