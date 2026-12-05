from typing import Optional
from flask import Flask, render_template, request, jsonify
import json
import re
import os

from agent import get_agent_executor, create_empty_user_data, set_session_user_data, reset_session_user_data
from database import init_db, populate_initial_data, clear_duplicate_cards

app = Flask(__name__)

agent_executor = None

user_sessions = {}


def _get_executor():
    global agent_executor
    if agent_executor is None:
        agent_executor = get_agent_executor()
    return agent_executor


def _extract_recommendations(raw_output: str) -> Optional[list]:
    """Extract a JSON array of card recommendations from the agent output, if present."""
    json_match = re.search(r'\[.*\]', raw_output, re.DOTALL)
    if not json_match:
        return None
    json_str = json_match.group(0)
    try:
        parsed = json.loads(json_str)
    except (json.JSONDecodeError, TypeError) as exc:
        app.logger.warning("Failed to parse potential JSON recommendations (%s...): %s", json_str[:100], exc)
        return None
    return parsed if isinstance(parsed, list) else None


@app.route('/')
def index():
    """Renders the main HTML page for the chat interface."""
    return render_template('index.html')


@app.route('/chat', methods=['POST'])
def chat():
    """
    Handles chat messages from the frontend, feeding them to the LangChain agent
    for dynamic conversation and recommendations.
    """
    if not request.is_json:
        app.logger.warning("Incoming /chat request is not JSON or has incorrect Content-Type.")
        return jsonify({"response": "Invalid request: Expected JSON content.", "recommendations": []}), 400

    request_data = request.get_json(silent=True)
    if not isinstance(request_data, dict):
        return jsonify({"response": "Invalid request: Expected a JSON object.", "recommendations": []}), 400
    user_message = request_data.get('message', '')
    session_id = request_data.get('session_id', 'default_session')

    if session_id not in user_sessions:
        user_sessions[session_id] = {
            'chat_history': [],
            'user_data': create_empty_user_data(),
        }

    session_data = user_sessions[session_id]
    chat_history = session_data['chat_history']
    current_user_data = session_data['user_data']

    response_text = ""
    recommendations = []

    agent_input = {
        "input": user_message,
        "chat_history": chat_history,
        "current_user_data": json.dumps(current_user_data)
    }

    ctx_token = set_session_user_data(current_user_data)
    try:
        agent_response = _get_executor().invoke(agent_input)
        raw_agent_output = agent_response.get(
            'output', "I'm sorry, I couldn't process that.")
        response_text = raw_agent_output

        parsed_recommendations = _extract_recommendations(raw_agent_output)
        if parsed_recommendations is not None:
            recommendations = parsed_recommendations
            response_text = "Here are some credit card recommendations based on your preferences:"

    except Exception as exc:
        app.logger.error("Error invoking agent: %s", exc)
        response_text = "I apologize, I encountered an internal error. Could you please rephrase or try again?"
        recommendations = []
    finally:
        reset_session_user_data(ctx_token)

    chat_history.append({"role": "user", "content": user_message})
    chat_history.append({"role": "assistant", "content": response_text})

    return jsonify({"response": response_text, "recommendations": recommendations})


@app.route('/reset', methods=['POST'])
def reset_session():
    """Clears stored chat history and user profile data for the given session."""
    if not request.is_json:
        return jsonify({"status": "error", "message": "Invalid request: Expected JSON content."}), 400

    request_data = request.get_json(silent=True)
    if not isinstance(request_data, dict):
        return jsonify({"status": "error", "message": "Invalid request: Expected a JSON object."}), 400

    session_id = request_data.get('session_id')
    if not isinstance(session_id, str) or not session_id.strip():
        return jsonify({"status": "error", "message": "Invalid request: 'session_id' must be a non-empty string."}), 400

    cleared = user_sessions.pop(session_id, None) is not None
    return jsonify({"status": "ok", "cleared": cleared})


if __name__ == '__main__':
    init_db()
    clear_duplicate_cards()
    populate_initial_data()

    # Default to 8080 for Cloud Run compatibility when PORT is unset
    port = int(os.environ.get('PORT', 8080))
    debug_mode = os.environ.get('FLASK_DEBUG', 'false').lower() in ('1', 'true', 'yes')
    app.run(host='0.0.0.0', port=port, debug=debug_mode)
