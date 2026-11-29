import json
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.services import client_agent_service as agent
from app.services.llm_provider import LLMTimeoutError
from app.services.requirement_extraction_service import (
    _RawExtraction,
    _assemble_output,
    _source_catalog,
)


ACTOR_ID = str(uuid4())
CONVERSATION_ID = uuid4()
SUBMISSION_ID = uuid4()
VERSION_ID = uuid4()
CLIENT_MESSAGE_ID = uuid4()
QUESTION_ID = uuid4()
ANALYSIS_ID = uuid4()
EXTRACTION_ID = uuid4()
CHAT_SOURCE_REFERENCE = f"client_chat_message:{CLIENT_MESSAGE_ID}"


class FakeProvider:
    def __init__(self, content=None, error=None):
        self.content = content
        self.error = error
        self.prompt = None

    def generate(self, prompt, **_kwargs):
        self.prompt = prompt
        if self.error:
            raise self.error
        content = self.content if isinstance(self.content, str) else json.dumps(self.content)
        return SimpleNamespace(content=content)


class FakeQuestionQuery:
    def select(self, *_args):
        return self

    def eq(self, *_args):
        return self

    def maybe_single(self):
        return self

    def execute(self):
        return SimpleNamespace(data={"id": str(QUESTION_ID), "status": "awaiting_answer"})


class FakeUserClient:
    def table(self, _table_name):
        return FakeQuestionQuery()


def _client_message(content="Orders need tracking by email"):
    return {
        "id": str(CLIENT_MESSAGE_ID),
        "conversation_id": str(CONVERSATION_ID),
        "sender_id": ACTOR_ID,
        "sender_role": "client",
        "content": content,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


def _question():
    return {
        "id": str(QUESTION_ID),
        "question": "How many orders do you process each day?",
        "status": "awaiting_answer",
    }


def _completed_analysis(question=None):
    findings = []
    if question:
        findings.append({
            "category": "missing_information",
            "description": "Order volume is unknown.",
            "severity": "medium",
            "question": question,
        })
    return {
        "id": str(ANALYSIS_ID),
        "analysis_status": "completed",
        "findings": findings,
    }


def _patch_orchestration(monkeypatch, provider, *, analysis=None, history=None):
    client_message = _client_message()
    assistant_messages = history or []
    messages = [*assistant_messages, client_message]
    saved_assistant = []
    extraction_calls = []
    clarification_calls = []
    monkeypatch.setattr(agent, "send_message", lambda *_args, **_kwargs: client_message)
    monkeypatch.setattr(
        agent,
        "get_conversation",
        lambda *_args, **_kwargs: {
            "conversation": {
                "id": str(CONVERSATION_ID),
                "submission_id": str(SUBMISSION_ID),
                "project_id": str(uuid4()),
            },
            "messages": messages,
        },
    )
    monkeypatch.setattr(
        agent,
        "_latest_submission_version",
        lambda *_args, **_kwargs: {"id": str(VERSION_ID), "version": 1},
    )

    def start_extraction(*_args, **kwargs):
        extraction_calls.append(kwargs)
        return {
            "id": str(EXTRACTION_ID),
            "extraction_status": "completed",
            "output": {"business_problem": {"main_problem": None}},
        }

    monkeypatch.setattr(agent, "start_extraction", start_extraction)
    monkeypatch.setattr(
        agent,
        "start_requirement_analysis",
        lambda *_args, **_kwargs: analysis or _completed_analysis(),
    )
    monkeypatch.setattr(agent, "get_llm_provider", lambda: provider)
    monkeypatch.setattr(
        agent,
        "save_assistant_message",
        lambda *_args, **kwargs: saved_assistant.append(kwargs) or {
            "id": str(uuid4()),
            "conversation_id": str(CONVERSATION_ID),
            "sender_id": ACTOR_ID,
            "sender_role": "assistant",
            "content": kwargs["content"],
            "agent_metadata": kwargs["agent_metadata"],
            "created_at": datetime.now(timezone.utc).isoformat(),
        },
    )
    monkeypatch.setattr(
        agent,
        "submit_clarification_response",
        lambda *_args, **kwargs: clarification_calls.append(kwargs),
    )
    return client_message, saved_assistant, extraction_calls, clarification_calls, messages


def test_agent_uses_chat_sources_and_keeps_confirmed_information_separate(monkeypatch):
    provider = FakeProvider({
        "reply": "I understand the tracking need.",
        "confirmed_information": [{
            "message_id": str(CLIENT_MESSAGE_ID),
            "statement": "Orders need tracking by email.",
            "evidence_quote": "Orders need tracking by email",
        }],
        "ai_suggestions": ["An order status dashboard may also help."],
        "assumptions": ["Email notifications may be sent when status changes."],
        "answered_clarification_question_id": None,
        "answer_evidence": None,
        "clarification_question_id": str(QUESTION_ID),
    })
    question = _question()
    _, saved, extraction_calls, _, _ = _patch_orchestration(
        monkeypatch,
        provider,
        analysis=_completed_analysis(question),
    )

    response = agent.respond_to_client_message(
        FakeUserClient(),
        object(),
        actor_id=ACTOR_ID,
        conversation_id=CONVERSATION_ID,
        content="Orders need tracking by email",
    )

    assert extraction_calls[0]["force_new"] is True
    assert extraction_calls[0]["additional_sources"][0]["source_reference"] == (
        f"client_chat_message:{CLIENT_MESSAGE_ID}"
    )
    assert "conversation_history" in provider.prompt
    assert question["question"] in response["content"]
    metadata = saved[0]["agent_metadata"]
    assert metadata["confirmed_information"][0]["provenance"] == "client_stated"
    assert metadata["confirmed_information"][0]["evidence_text"] == (
        "Orders need tracking by email"
    )
    assert metadata["ai_suggestions"][0]["provenance"] == "ai_inferred"
    assert metadata["assumptions"][0]["provenance"] == "ai_inferred"


def test_agent_records_client_answer_through_existing_clarification_engine(monkeypatch):
    provider = FakeProvider({
        "reply": "Thanks, that answers the order-volume question.",
        "confirmed_information": [],
        "ai_suggestions": [],
        "assumptions": [],
        "answered_clarification_question_id": str(QUESTION_ID),
        "answer_evidence": "Orders need tracking by email",
        "clarification_question_id": None,
    })
    previous_assistant = {
        "id": str(uuid4()),
        "sender_role": "assistant",
        "content": _question()["question"],
        "agent_metadata": {
            "clarification_question_id": str(QUESTION_ID),
            "clarification_question": _question()["question"],
        },
    }
    _, _, _, clarification_calls, _ = _patch_orchestration(
        monkeypatch,
        provider,
        history=[previous_assistant],
    )

    agent.respond_to_client_message(
        FakeUserClient(),
        object(),
        actor_id=ACTOR_ID,
        conversation_id=CONVERSATION_ID,
        content="Orders need tracking by email",
    )

    assert len(clarification_calls) == 1
    assert clarification_calls[0]["question_id"] == QUESTION_ID
    assert clarification_calls[0]["payload"].response_text == (
        "Orders need tracking by email"
    )


def test_chat_sources_remain_client_stated_and_traceable_through_extraction():
    source_text = "We process about 40 orders a day."
    sources, warnings = _source_catalog(
        {
            "raw_submission": "We sell handmade candles online.",
            "structured_payload": {},
        },
        object(),
        additional_sources=[{
            "source_type": "field",
            "source_reference": CHAT_SOURCE_REFERENCE,
            "text": source_text,
        }],
    )
    extracted = _assemble_output(
        _RawExtraction.model_validate({
            "business_problem": {
                "main_problem": {
                    "description": "The business processes about 40 orders a day.",
                    "source_type": "field",
                    "source_reference": CHAT_SOURCE_REFERENCE,
                    "evidence_text": source_text,
                },
            },
            "business_objectives": {},
        }),
        version_id=VERSION_ID,
        sources=sources,
        warnings=warnings,
    )

    fact = extracted.business_problem.main_problem
    assert fact is not None
    assert fact.source_reference == CHAT_SOURCE_REFERENCE
    assert fact.evidence_text == source_text
    assert fact.provenance == "client_stated"


@pytest.mark.parametrize(
    "provider",
    [
        FakeProvider(error=LLMTimeoutError("The AI provider request timed out")),
        FakeProvider(content="{malformed JSON"),
        FakeProvider(content={"reply": "missing required fields"}),
        FakeProvider(content={
            "reply": "Orders need tracking by email.",
            "confirmed_information": [{
                "message_id": str(CLIENT_MESSAGE_ID),
                "statement": "The client requests invoice exports.",
                "evidence_quote": "we need invoice exports",
            }],
            "ai_suggestions": [],
            "assumptions": [],
            "answered_clarification_question_id": None,
            "answer_evidence": None,
            "clarification_question_id": None,
        }),
    ],
)
def test_agent_surfaces_provider_or_evidence_failures_without_saving_a_fake_reply(
    monkeypatch,
    provider,
):
    _, saved, _, _, _ = _patch_orchestration(monkeypatch, provider)

    with pytest.raises(HTTPException) as error:
        agent.respond_to_client_message(
            FakeUserClient(),
            object(),
            actor_id=ACTOR_ID,
            conversation_id=CONVERSATION_ID,
            content="Orders need tracking by email",
        )

    assert error.value.status_code == 503
    assert saved == []


def test_agent_runs_existing_plan_and_blueprint_services_when_requirements_are_complete(monkeypatch):
    provider = FakeProvider({
        "reply": "The requirements are complete. I generated the project blueprint.",
        "confirmed_information": [],
        "ai_suggestions": [],
        "assumptions": [],
        "answered_clarification_question_id": None,
        "answer_evidence": None,
        "clarification_question_id": None,
        "workflow_action": "continue",
        "revision_sections": [],
        "revision_details": None,
    })
    _, saved, _, _, _ = _patch_orchestration(
        monkeypatch,
        provider,
        analysis=_completed_analysis(),
    )
    plan_id = uuid4()
    blueprint_id = uuid4()
    plan_calls = []
    blueprint_calls = []

    def generate_plan(*_args, **kwargs):
        plan_calls.append(kwargs)
        return {
            "id": str(plan_id),
            "lifecycle_status": "validated",
            "findings": [],
        }

    def generate_blueprint(*_args, **kwargs):
        blueprint_calls.append(kwargs)
        return {
            "id": str(blueprint_id),
            "blueprint_version": 1,
            "content_hash": "a" * 64,
            "validation_status": "valid",
        }

    monkeypatch.setattr(agent, "generate_project_plan", generate_plan)
    monkeypatch.setattr(agent, "generate_project_blueprint", generate_blueprint)

    response = agent.respond_to_client_message(
        FakeUserClient(),
        object(),
        actor_id=ACTOR_ID,
        conversation_id=CONVERSATION_ID,
        content="We need an order tracking system for 40 orders per day.",
    )

    assert len(plan_calls) == 1
    assert len(blueprint_calls) == 1
    workflow = saved[0]["agent_metadata"]["workflow"]
    assert workflow["status"] == "blueprint_ready_for_review"
    assert workflow["plan_id"] == str(plan_id)
    assert workflow["blueprint_id"] == str(blueprint_id)
    assert workflow["content_hash"] == "a" * 64
    assert workflow["traceability"]["analysis_run_id"] == str(ANALYSIS_ID)
    assert response["sender_role"] == "assistant"
