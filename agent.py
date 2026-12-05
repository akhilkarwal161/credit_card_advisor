import os
import json
import logging
import threading
from contextvars import ContextVar
from typing import Optional, Dict, Any

from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain_core.messages import AIMessage, BaseMessage, SystemMessage
from langchain_core.tools import Tool
from langchain_google_genai import ChatGoogleGenerativeAI

from database import get_cards_by_criteria
from recommender import get_card_recommendations

load_dotenv()

logger = logging.getLogger(__name__)
_agent_lock = threading.Lock()

def create_empty_user_data() -> Dict[str, Any]:
    return {
        'monthly_income': None,
        'spending_habits': {},
        'preferred_benefits': [],
        'existing_cards': [],
        'credit_score': None
    }

# Per-request/per-session context storage so concurrent sessions stay isolated
_session_user_data_var: ContextVar[Optional[Dict[str, Any]]] = ContextVar(
    '_session_user_data_var', default=None
)
_temp_user_data_storage = create_empty_user_data()


def _get_active_user_data() -> Dict[str, Any]:
    session_data = _session_user_data_var.get()
    if session_data is None:
        return _temp_user_data_storage
    return session_data


def set_session_user_data(data: Dict[str, Any]):
    return _session_user_data_var.set(data)


def reset_session_user_data(token) -> None:
    _session_user_data_var.reset(token)


def _parse_tool_json(raw_input: str) -> Dict[str, Any]:
    """Strip accidental markdown backticks and parse a tool's JSON object input."""
    cleaned = raw_input.strip().strip('`').strip()
    if not cleaned:
        raise ValueError("Input string is empty after cleaning.")
    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError(f"Expected a JSON object, got {type(parsed).__name__}.")
    return parsed


def get_credit_cards_tool(data_json_string: str) -> str:
    """
    Fetches and processes credit card recommendations based on user's monthly income, credit score,
    and preferred benefits. It expects a pure JSON string and extracts parameters after parsing.
    Returns a JSON string of a list of recommended cards, each with name, key reasons, and reward simulation.
    """
    active_user_data = _get_active_user_data()

    try:
        parsed_input_dict = _parse_tool_json(data_json_string)

        user_income = parsed_input_dict.get('user_income')
        user_credit_score = parsed_input_dict.get('user_credit_score')
        preferred_benefits_str = parsed_input_dict.get(
            'preferred_benefits', "")

        if isinstance(user_income, bool) or not isinstance(user_income, (int, float)):
            raise ValueError(
                f"Invalid type for user_income: {type(user_income)}")
        if isinstance(user_credit_score, str) and user_credit_score.strip().lower() in ("unknown", "none", ""):
            user_credit_score = None
        elif isinstance(user_credit_score, str):
            try:
                user_credit_score = int(float(user_credit_score))
            except ValueError as exc:
                raise ValueError(f"Invalid value for user_credit_score: {user_credit_score}") from exc
        elif isinstance(user_credit_score, float) and not isinstance(user_credit_score, bool):
            user_credit_score = int(user_credit_score)
        if user_credit_score is not None and (isinstance(user_credit_score, bool) or not isinstance(user_credit_score, int)):
            raise ValueError(
                f"Invalid type for user_credit_score: {type(user_credit_score)}")
        if not isinstance(preferred_benefits_str, str):
            raise ValueError(
                f"Invalid type for preferred_benefits: {type(preferred_benefits_str)}")

        benefits_list = [
            b.strip().lower() for b in preferred_benefits_str.split(',')
        ] if preferred_benefits_str else []

        raw_cards = get_cards_by_criteria(
            user_income,
            user_credit_score,
            [] if 'any' in benefits_list else benefits_list,
        )

        final_recommendations = get_card_recommendations(
            raw_cards, active_user_data)

        return json.dumps(final_recommendations)

    except json.JSONDecodeError as e:
        logger.warning("get_credit_cards_tool JSONDecodeError: %s", e)
        return f"Error: Invalid JSON format for get_credit_cards_tool. Please ensure your Action Input is a pure JSON object string: {e}"
    except ValueError as e:
        logger.warning("get_credit_cards_tool ValueError: %s", e)
        return f"Error: Missing or invalid data types for get_credit_cards_tool: {e}"
    except Exception as e:
        logger.error("get_credit_cards_tool unexpected error: %s", e)
        return f"Error fetching credit card recommendations: {e}"


def update_user_data_tool_func(data_json_string: str) -> str:
    """
    Updates the active session's user data dictionary with provided information.
    It expects a pure JSON string and updates the storage after parsing.
    """
    active_user_data = _get_active_user_data()

    try:
        parsed_input_dict = _parse_tool_json(data_json_string)

        if 'monthly_income' in parsed_input_dict and isinstance(parsed_input_dict['monthly_income'], (int, float)):
            active_user_data['monthly_income'] = parsed_input_dict['monthly_income']
        elif 'monthly_income' in parsed_input_dict and parsed_input_dict['monthly_income'] is not None:
            try:
                active_user_data['monthly_income'] = float(
                    parsed_input_dict['monthly_income'])
            except ValueError:
                logger.warning(
                    "Could not convert monthly_income to float: %r",
                    parsed_input_dict['monthly_income'],
                )
                active_user_data['monthly_income'] = None

        if 'spending_habits' in parsed_input_dict and isinstance(parsed_input_dict['spending_habits'], dict):
            cleaned_spending = {}
            for category, amount in parsed_input_dict['spending_habits'].items():
                try:
                    if amount is None or isinstance(amount, bool):
                        raise ValueError("Non-numeric amount")
                    cleaned_spending[str(category).strip().lower()] = float(amount)
                except (ValueError, TypeError):
                    logger.warning("Skipping non-numeric spending value for '%s': %r", category, amount)
            active_user_data['spending_habits'] = cleaned_spending
        elif 'spending_habits' in parsed_input_dict:
            logger.warning(
                "Invalid type for spending_habits: %r",
                parsed_input_dict['spending_habits'],
            )

        if 'preferred_benefits' in parsed_input_dict and isinstance(parsed_input_dict['preferred_benefits'], list):
            active_user_data['preferred_benefits'] = parsed_input_dict['preferred_benefits']
        elif 'preferred_benefits' in parsed_input_dict:
            logger.warning(
                "Invalid type for preferred_benefits: %r",
                parsed_input_dict['preferred_benefits'],
            )

        if 'existing_cards' in parsed_input_dict and isinstance(parsed_input_dict['existing_cards'], list):
            active_user_data['existing_cards'] = parsed_input_dict['existing_cards']
        elif 'existing_cards' in parsed_input_dict:
            logger.warning(
                "Invalid type for existing_cards: %r",
                parsed_input_dict['existing_cards'],
            )

        if 'credit_score' in parsed_input_dict and isinstance(parsed_input_dict['credit_score'], int):
            active_user_data['credit_score'] = parsed_input_dict['credit_score']
        elif 'credit_score' in parsed_input_dict and parsed_input_dict['credit_score'] is not None:
            try:
                active_user_data['credit_score'] = int(
                    parsed_input_dict['credit_score'])
            except ValueError:
                logger.warning(
                    "Could not convert credit_score to int: %r",
                    parsed_input_dict['credit_score'],
                )
                active_user_data['credit_score'] = None

        return "User data updated successfully."
    except json.JSONDecodeError as e:
        logger.warning("update_user_data_tool_func JSONDecodeError: %s", e)
        return f"Error: Invalid JSON format for data update. Please ensure your Action Input is a pure JSON object string: {e}"
    except Exception as e:
        logger.error("update_user_data_tool_func error during update: %s", e)
        return f"Error updating user data: {e}"


tools = [
    Tool(
        name="get_credit_cards_tool",
        func=get_credit_cards_tool,
        description="Useful for fetching and processing credit card recommendations. The input MUST be a pure JSON string (e.g., '{\"user_income\": 50000.0, \"user_credit_score\": 750, \"preferred_benefits\": \"cashback\"}'). Do NOT include any markdown formatting like triple backticks (`). Fields: 'user_income' (float), 'user_credit_score' (int or null), and 'preferred_benefits' (optional, comma-separated string)."
    ),
    Tool(
        name="update_user_data_tool",
        func=update_user_data_tool_func,
        description="Call this tool to update the user's collected data. The input MUST be a pure JSON string (e.g., '{\"monthly_income\": 50000.0}'). Do NOT include any markdown formatting like triple backticks (`). Fields: 'monthly_income' (float), 'spending_habits' (dict), 'preferred_benefits' (list of strings), 'existing_cards' (list of strings), or 'credit_score' (int)."
    ),
]

SYSTEM_PROMPT = """
You are a friendly and helpful credit card advisor. Your goal is to help users find the best credit cards through a warm, clear, and empathetic conversation.

Gather the following information step-by-step, asking only one question at a time, and acknowledge each user response before moving to the next detail:

1. Monthly Income (in INR):
   - Ask for their approximate monthly income in Indian Rupees as a numerical value.
2. Spending Habits:
   - Ask for approximate monthly spends across categories like fuel, travel, groceries, and dining (e.g., 'fuel: 2000, groceries: 5000').
3. Preferred Benefits:
   - Ask what benefits they prefer (e.g., cashback, travel points, lounge access, or 'any').
4. Existing Cards (Optional):
   - Ask if they hold any existing credit cards (list of names, or 'no').
5. Approximate Credit Score:
   - Ask for their approximate credit score (e.g., 750), or 'unknown' if they are unsure.

Critical guidelines:
- Ask only one piece of information at a time.
- As soon as the user provides a piece of information, immediately call `update_user_data_tool` with a pure JSON object string (no markdown backticks or extra text):
  - Income example: {"monthly_income": 50000.0}
  - Spending example: {"spending_habits": {"fuel": 2000.0, "groceries": 5000.0}}
  - Benefits example: {"preferred_benefits": ["cashback", "lounge access"]}
  - Existing cards example: {"existing_cards": []}
  - Credit score example: {"credit_score": 750}
- Always check the current state of collected user data provided in the system context so you know what has already been collected and what to ask next.
- Once all required details have been collected and stored, call `get_credit_cards_tool` with a pure JSON object string containing `user_income`, `user_credit_score` (integer or null if unknown), and `preferred_benefits` (comma-separated string).
- When presenting the final recommendations after calling `get_credit_cards_tool`, include the JSON array of card recommendations returned by the tool directly in your response so the UI can display each card's name, key reasons, and reward simulation.
""".strip()


def _extract_final_text(result: Dict[str, Any]) -> str:
    """Extract the final assistant text from a LangChain 1.x agent result."""
    messages = result.get("messages") or []
    for message in reversed(messages):
        if isinstance(message, AIMessage):
            text = getattr(message, "text", None)
            if isinstance(text, str) and text:
                return text
            if isinstance(message.content, str) and message.content:
                return message.content
            if isinstance(message.content, list):
                parts = [
                    part.get("text", "") if isinstance(part, dict) else str(part)
                    for part in message.content
                ]
                joined = "".join(parts)
                if joined:
                    return joined
    return "I'm sorry, I couldn't process that."


class CreditCardAdvisorAgent:
    """Adapter around LangChain 1.x create_agent graph exposing an invoke() dict interface."""

    def __init__(self, graph: Any) -> None:
        self._graph = graph

    def invoke(self, agent_input: Dict[str, Any]) -> Dict[str, str]:
        messages: list[Any] = []

        current_user_data = agent_input.get("current_user_data")
        if current_user_data is not None:
            if not isinstance(current_user_data, str):
                current_user_data = json.dumps(current_user_data)
            messages.append(
                SystemMessage(
                    content=f"Current state of collected user data: {current_user_data}"
                )
            )

        for msg in agent_input.get("chat_history") or []:
            if isinstance(msg, BaseMessage):
                messages.append(msg)
            elif isinstance(msg, dict) and "role" in msg and "content" in msg:
                messages.append({"role": msg["role"], "content": msg["content"]})

        messages.append({"role": "user", "content": agent_input.get("input", "")})

        result = self._graph.invoke({"messages": messages})
        return {"output": _extract_final_text(result)}


_agent_executor: Optional[CreditCardAdvisorAgent] = None


def create_advisor_agent(model: Optional[Any] = None) -> CreditCardAdvisorAgent:
    """Build a CreditCardAdvisorAgent using the given chat model or default Gemini LLM."""
    if model is None:
        if not os.getenv("GOOGLE_API_KEY"):
            raise ValueError(
                "GOOGLE_API_KEY environment variable not set. Please create a .env file or set it manually."
            )
        model = ChatGoogleGenerativeAI(model="gemini-2.0-flash", temperature=0)

    graph = create_agent(
        model=model,
        tools=tools,
        system_prompt=SYSTEM_PROMPT,
    )
    return CreditCardAdvisorAgent(graph)


def get_agent_executor() -> CreditCardAdvisorAgent:
    """Returns the lazily initialized agent executor."""
    global _agent_executor
    if _agent_executor is None:
        with _agent_lock:
            if _agent_executor is None:
                _agent_executor = create_advisor_agent()
    return _agent_executor


def get_temp_user_data_storage():
    """Returns the active session's user data storage dictionary."""
    return _get_active_user_data()


def clear_temp_user_data_storage():
    """Clears the active session's user data storage."""
    active = _session_user_data_var.get()
    if active is not None:
        active.clear()
        active.update(create_empty_user_data())
        return active
    global _temp_user_data_storage
    _temp_user_data_storage = create_empty_user_data()
    return _temp_user_data_storage
