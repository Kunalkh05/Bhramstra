"""Credential resolution at the routed provider boundary."""

from types import SimpleNamespace
from unittest import mock

import pytest

from brahmastra.application.use_cases import routing_use_cases
from brahmastra.domain.providers.models import (
    ChatMessage,
    GenerationRequest,
    GenerationResponse,
    GenerationUsage,
)
from brahmastra.domain.routing.models import RouteDecision


def test_routed_openrouter_request_resolves_credentials_in_explicit_org_scope():
    decision = RouteDecision(
        selected_model_id="openai/gpt-4o-mini",
        selected_account_name="openrouter-personal",
        selected_provider="openrouter",
        explanation="selected",
    )
    account = SimpleNamespace(
        name="openrouter-personal", provider_type="openrouter", endpoint=None
    )
    credential = SimpleNamespace(label="primary", status=SimpleNamespace(value="ACTIVE"))
    request = GenerationRequest(
        model="",
        messages=[ChatMessage(role="user", content="hello")],
    )

    with mock.patch.object(routing_use_cases, "resolve_route", return_value=decision), \
         mock.patch.object(routing_use_cases, "list_provider_accounts", return_value=[account]), \
         mock.patch.object(routing_use_cases, "list_credentials", return_value=[credential]) as list_creds, \
         mock.patch.object(routing_use_cases, "get_vault") as get_vault, \
         mock.patch.object(routing_use_cases, "get_provider_adapter") as get_adapter:
        get_vault.return_value.get_secret.return_value = None

        with pytest.raises(ValueError, match="No readable API key.*openrouter-personal"):
            routing_use_cases.execute_routed_request("personal", request)

    list_creds.assert_called_once_with(
        account_name="openrouter-personal",
        org_name="personal",
        engine=None,
    )
    get_vault.return_value.get_secret.assert_called_once_with(
        "brahmastra:openrouter", "openrouter-personal:primary"
    )
    get_adapter.assert_not_called()


def test_routed_request_records_provider_reported_cost():
    decision = RouteDecision(
        selected_model_id="openai/gpt-4o-mini",
        selected_account_name="openrouter-personal",
        selected_provider="openrouter",
        explanation="selected",
    )
    account = SimpleNamespace(
        name="openrouter-personal", provider_type="openrouter", endpoint=None
    )
    credential = SimpleNamespace(label="primary", status=SimpleNamespace(value="ACTIVE"))
    request = GenerationRequest(
        model="",
        messages=[ChatMessage(role="user", content="hello")],
    )
    response = GenerationResponse(
        content="Hello!",
        model=decision.selected_model_id,
        usage=GenerationUsage(
            prompt_tokens=2,
            completion_tokens=3,
            total_tokens=5,
            cost_micro_usd=1234,
        ),
    )

    with mock.patch.object(routing_use_cases, "resolve_route", return_value=decision), \
         mock.patch.object(routing_use_cases, "list_provider_accounts", return_value=[account]), \
         mock.patch.object(routing_use_cases, "list_credentials", return_value=[credential]), \
         mock.patch.object(routing_use_cases, "get_vault") as get_vault, \
         mock.patch.object(routing_use_cases, "get_provider_adapter") as get_adapter, \
         mock.patch.object(routing_use_cases, "record_usage") as record_usage:
        get_vault.return_value.get_secret.return_value = "sk-or-v1-test"
        get_adapter.return_value.generate.return_value = response
        result, _ = routing_use_cases.execute_routed_request("personal", request)

    assert result.usage.cost_micro_usd == 1234
    recorded_usage = record_usage.call_args.args[0]
    assert recorded_usage.cost_micro_usd == 1234
