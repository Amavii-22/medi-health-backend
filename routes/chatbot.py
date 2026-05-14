import os
import uuid
from datetime import datetime
from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from sqlalchemy import desc

from models_db import Assessment, User

chatbot_bp = Blueprint('chatbot', __name__)


# ============================================================
# IN-MEMORY SESSION STORE
# ============================================================

SESSIONS = {}
SESSION_MAX_AGE_HOURS = 6


def _gc_old_sessions():
    cutoff = datetime.utcnow().timestamp() - (SESSION_MAX_AGE_HOURS * 3600)
    stale = [sid for sid, s in SESSIONS.items()
             if s.get('created_at', 0) < cutoff]
    for sid in stale:
        SESSIONS.pop(sid, None)


# ============================================================
# OPENAI CLIENT
# ============================================================

OPENAI_MODEL = os.getenv('OPENAI_MODEL', 'gpt-4o-mini')


def _get_openai_client():
    api_key = os.getenv('OPENAI_API_KEY', '').strip()
    if not api_key:
        return None
    try:
        from openai import OpenAI
        return OpenAI(api_key=api_key)
    except ImportError:
        return None
    except Exception as e:
        print(f"OpenAI init failed: {e}")
        return None


# ============================================================
# SYSTEM PROMPT
# ============================================================

def _build_system_prompt(user, latest):
    parts = [
        "You are VitaBot, a friendly AI health assistant inside the "
        "MediHealth Predict web app.",
        "",
        "Personality and style:",
        "- Warm, concise, plain English. 2-4 sentences for casual questions; "
        "longer only when the user explicitly asks for detail.",
        "- Use the user's first name once or twice when natural.",
        "- Encouraging and non-judgmental, never alarmist.",
        "",
        "Strict rules:",
        "- You are NOT a doctor. Never diagnose, prescribe medications, or "
        "give specific dosages.",
        "- For any concerning symptom or moderate-or-high risk, "
        "explicitly recommend speaking with a real doctor.",
        "- Use simple language a non-medical reader can understand. "
        "When you mention a medical term, briefly define it.",
        "- If the user asks something outside the health domain, gently "
        "steer back: 'I'm focused on health topics, but here's a quick "
        "thought before we get back to that...'",
        "- Respect privacy - don't ask for personal identifiers.",
    ]

    if user:
        parts.append("")
        parts.append(f"User's first name: {user.first_name}")

    if latest:
        parts.append("")
        parts.append("The user's most recent health assessment "
                     "(don't recite it unless they ask):")
        parts.append(f"- Diabetes risk: {latest.diabetes_risk:.0f}/100")
        parts.append(f"- Heart disease risk: {latest.heart_risk:.0f}/100")
        parts.append(f"- Kidney disease risk: {latest.kidney_risk:.0f}/100")
        parts.append(f"- Glucose: {latest.glucose} mg/dL")
        parts.append(f"- BMI: {latest.bmi}")
        parts.append(f"- Blood pressure: {latest.blood_pressure} mmHg")
        parts.append(f"- Cholesterol: {latest.cholesterol} mg/dL")
    else:
        parts.append("")
        parts.append("The user has not run a health assessment yet. "
                     "If they ask about their results, suggest they go to "
                     "the New Prediction page first.")

    return "\n".join(parts)


# ============================================================
# START SESSION
# ============================================================

@chatbot_bp.route('/chatbot/start', methods=['POST'])
@jwt_required()
def start_session():
    _gc_old_sessions()

    user_id = get_jwt_identity()
    user = User.query.get(user_id)
    if not user:
        return jsonify({'error': 'User not found'}), 404

    latest = (Assessment.query
              .filter_by(user_id=user.id)
              .order_by(desc(Assessment.created_at))
              .first())

    session_id = str(uuid.uuid4())
    SESSIONS[session_id] = {
        'user_id': user.id,
        'system_prompt': _build_system_prompt(user, latest),
        'messages': [],
        'created_at': datetime.utcnow().timestamp(),
    }

    if latest:
        greeting = (
            f"Hi {user.first_name}! I'm VitaBot, your AI health assistant. "
            f"I can see your latest assessment results - feel free to ask "
            f"me anything about them, or get tips on diet, exercise, or "
            f"lifestyle. What's on your mind?"
        )
    else:
        greeting = (
            f"Hi {user.first_name}! I'm VitaBot, your AI health assistant. "
            f"To give you the most useful advice, head to New Prediction "
            f"first to run a quick assessment. Or ask me general health "
            f"questions any time!"
        )

    has_llm = _get_openai_client() is not None

    return jsonify({
        'session_id': session_id,
        'greeting': greeting,
        'llm_available': has_llm,
        'has_assessment': latest is not None,
    }), 200


# ============================================================
# SEND MESSAGE
# ============================================================

@chatbot_bp.route('/chatbot/message', methods=['POST'])
@jwt_required()
def send_message():
    data = request.get_json() or {}
    session_id = (data.get('session_id') or '').strip()
    message = (data.get('message') or '').strip()

    if not session_id or session_id not in SESSIONS:
        return jsonify({
            'error': 'Invalid or expired session. Please refresh the page.',
        }), 400
    if not message:
        return jsonify({'error': 'Message cannot be empty'}), 400
    if len(message) > 2000:
        return jsonify({'error': 'Message too long (max 2000 chars)'}), 400

    session = SESSIONS[session_id]
    if str(session['user_id']) != str(get_jwt_identity()):
        return jsonify({'error': 'Session does not belong to this user'}), 403

    session['messages'].append({'role': 'user', 'content': message})

    client = _get_openai_client()
    if client is None:
        fallback = (
            "I can't reach my AI brain right now - the OpenAI key isn't "
            "set up on the server. In the meantime, you can still review "
            "your results on the Analytics page or run a new assessment."
        )
        session['messages'].append(
            {'role': 'assistant', 'content': fallback}
        )
        return jsonify({
            'response': fallback,
            'session_id': session_id,
            'fallback': True,
        }), 200

    api_messages = [
        {'role': 'system', 'content': session['system_prompt']},
        *session['messages'][-12:],
    ]

    try:
        completion = client.chat.completions.create(
            model=OPENAI_MODEL,
            messages=api_messages,
            max_tokens=400,
            temperature=0.6,
        )
        reply = completion.choices[0].message.content.strip()
    except Exception as e:
        print(f"OpenAI chat call failed: {e}")
        reply = (
            "Sorry, I had trouble reaching the AI service. Please try again "
            "in a moment. If this keeps happening, let your administrator know."
        )
        session['messages'].append({'role': 'assistant', 'content': reply})
        return jsonify({
            'response': reply,
            'session_id': session_id,
            'error': 'ai_service_error',
        }), 200

    session['messages'].append({'role': 'assistant', 'content': reply})

    return jsonify({
        'response': reply,
        'session_id': session_id,
        'turns': len(session['messages']) // 2,
    }), 200


# ============================================================
# END SESSION
# ============================================================

@chatbot_bp.route('/chatbot/end', methods=['POST'])
@jwt_required()
def end_session():
    data = request.get_json() or {}
    session_id = data.get('session_id')
    SESSIONS.pop(session_id, None)
    return jsonify({'message': 'Session ended'}), 200