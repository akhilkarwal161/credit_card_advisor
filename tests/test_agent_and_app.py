import json
from typing import Any

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

import agent
import app as app_module
import database


class FakeToolChatModel(GenericFakeChatModel):
    """Fake chat model supporting bind_tools for LangChain 1.x create_agent tests."""

    def bind_tools(self, tools: Any, **kwargs: Any) -> "FakeToolChatModel":
        return self


@pytest.fixture()
def temp_db(tmp_path, monkeypatch):
    db_file = tmp_path / "test_credit_cards.db"
    monkeypatch.setattr(database, "DATABASE_NAME", str(db_file))
    database.init_db()
    database.populate_initial_data()
    return db_file


def test_create_advisor_agent_requires_google_api_key(monkeypatch):
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    with pytest.raises(ValueError, match="GOOGLE_API_KEY"):
        agent.create_advisor_agent()


def test_advisor_agent_executes_tools_and_extracts_block_text(temp_db):
    session_data = agent.create_empty_user_data()
    fake_model = FakeToolChatModel(
        messages=iter(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "update_user_data_tool",
                            "args": {
                                "__arg1": json.dumps(
                                    {
                                        "monthly_income": 60000.0,
                                        "spending_habits": {
                                            "groceries": 8000,
                                            "dining": 4000,
                                            "bad_value": "not-a-number",
                                        },
                                        "preferred_benefits": ["cashback"],
                                    }
                                )
                            },
                            "id": "call_update",
                        }
                    ],
                ),
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "get_credit_cards_tool",
                            "args": {
                                "__arg1": json.dumps(
                                    {
                                        "user_income": 60000.0,
                                        "user_credit_score": "unknown",
                                        "preferred_benefits": "cashback",
                                    }
                                )
                            },
                            "id": "call_cards",
                        }
                    ],
                ),
                AIMessage(
                    content=[
                        {"type": "text", "text": "Recommendations ready: "},
                        {"type": "text", "text": '[{"card_name": "Sample Card"}]'},
                    ]
                ),
            ]
        )
    )

    advisor = agent.create_advisor_agent(model=fake_model)
    token = agent.set_session_user_data(session_data)
    try:
        result = advisor.invoke(
            {
                "input": "My income is 60000 and I want cashback cards.",
                "chat_history": [],
                "current_user_data": json.dumps(session_data),
            }
        )
    finally:
        agent.reset_session_user_data(token)

    assert session_data["monthly_income"] == 60000.0
    assert session_data["spending_habits"] == {"groceries": 8000.0, "dining": 4000.0}
    assert session_data["preferred_benefits"] == ["cashback"]
    assert "Sample Card" in result["output"]


def test_get_credit_cards_tool_supports_null_and_unknown_credit_score(temp_db):
    session_data = agent.create_empty_user_data()
    session_data["spending_habits"] = {"groceries": 5000.0, "dining": 3000.0}
    session_data["preferred_benefits"] = ["cashback"]

    token = agent.set_session_user_data(session_data)
    try:
        raw_null = agent.get_credit_cards_tool(
            json.dumps(
                {
                    "user_income": 50000.0,
                    "user_credit_score": None,
                    "preferred_benefits": "cashback",
                }
            )
        )
        raw_unknown = agent.get_credit_cards_tool(
            json.dumps(
                {
                    "user_income": 50000.0,
                    "user_credit_score": "unknown",
                    "preferred_benefits": "cashback",
                }
            )
        )
    finally:
        agent.reset_session_user_data(token)

    cards_null = json.loads(raw_null)
    cards_unknown = json.loads(raw_unknown)
    assert isinstance(cards_null, list) and len(cards_null) > 0
    assert cards_null == cards_unknown


def test_flask_chat_endpoint_with_mocked_agent(temp_db, monkeypatch):
    sample_cards = [
        {
            "card_name": "SBI Cashback Card",
            "image_url": "/static/images/sbi_cashback.png",
            "key_reasons": "Strong online cashback.",
            "reward_simulation": "You could potentially save/earn up to Rs. 5,000.00 per year!",
            "net_benefit": 5000.0,
            "affiliate_link": "https://example.com/sbi-cashback",
        }
    ]
    fake_model = FakeToolChatModel(
        messages=iter(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "update_user_data_tool",
                            "args": {"__arg1": '{"monthly_income": 75000.0}'},
                            "id": "call_1",
                        }
                    ],
                ),
                AIMessage(content=f"Here you go: {json.dumps(sample_cards)}"),
                AIMessage(content="What is your monthly income?"),
            ]
        )
    )

    monkeypatch.setattr(app_module, "agent_executor", agent.create_advisor_agent(model=fake_model))
    monkeypatch.setattr(app_module, "user_sessions", {})

    client = app_module.app.test_client()

    index_resp = client.get("/")
    assert index_resp.status_code == 200

    bad_resp = client.post("/chat", data="not json", content_type="text/plain")
    assert bad_resp.status_code == 400

    chat_resp = client.post(
        "/chat",
        json={"message": "Income is 75000", "session_id": "sess-1"},
    )
    assert chat_resp.status_code == 200
    payload = chat_resp.get_json()
    assert payload["recommendations"] == sample_cards
    assert "recommendations" in payload["response"].lower()
    assert app_module.user_sessions["sess-1"]["user_data"]["monthly_income"] == 75000.0

    other_resp = client.post(
        "/chat",
        json={"message": "Hi", "session_id": "sess-2"},
    )
    assert other_resp.status_code == 200
    assert other_resp.get_json()["recommendations"] == []
    assert app_module.user_sessions["sess-2"]["user_data"]["monthly_income"] is None
