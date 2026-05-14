import uuid
from datetime import datetime
from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required, get_jwt_identity
from sqlalchemy import desc, func

from models_db import db, User, Assessment, ChatMessage
from services.chatbot import chat as vitabot_chat

chat_bp = Blueprint('chat', __name__)


# ============================================================
# GET /api/chat/sessions — list all sessions for current user
# ============================================================

@chat_bp.route('/chat/sessions', methods=['GET'])
@jwt_required()
def list_sessions():
    """List all chat sessions with title from first user message."""
    user_id = get_jwt_identity()

    # Group messages by session_id
    sessions_query = (
        db.session.query(
            ChatMessage.session_id,
            func.min(ChatMessage.created_at).label('created_at'),
            func.max(ChatMessage.created_at).label('updated_at'),
            func.count(ChatMessage.id).label('message_count'),
        )
        .filter_by(user_id=user_id)
        .group_by(ChatMessage.session_id)
        .order_by(desc('updated_at'))
        .all()
    )

    sessions = []
    for s in sessions_query:
        # Find the first user message in this session for the title
        first_user_msg = (
            ChatMessage.query
            .filter_by(user_id=user_id, session_id=s.session_id, role='user')
            .order_by(ChatMessage.created_at)
            .first()
        )

        title = "New conversation"
        if first_user_msg:
            content = first_user_msg.content
            title = content[:50] + ('...' if len(content) > 50 else '')

        sessions.append({
            'session_id': s.session_id,
            'title': title,
            'message_count': s.message_count,
            'created_at': s.created_at.isoformat() if s.created_at else None,
            'updated_at': s.updated_at.isoformat() if s.updated_at else None,
        })

    return jsonify({'sessions': sessions, 'count': len(sessions)}), 200


# ============================================================
# DELETE /api/chat/sessions/<session_id> — delete one session
# ============================================================

@chat_bp.route('/chat/sessions/<session_id>', methods=['DELETE'])
@jwt_required()
def delete_session(session_id):
    """Delete all messages in a specific session."""
    user_id = get_jwt_identity()

    deleted = (
        ChatMessage.query
        .filter_by(user_id=user_id, session_id=session_id)
        .delete()
    )
    db.session.commit()

    return jsonify({
        'message': f'Deleted {deleted} messages',
        'deleted_count': deleted,
    }), 200


# ============================================================
# POST /api/chat — send message in a session
# ============================================================

@chat_bp.route('/chat', methods=['POST'])
@jwt_required()
def send_message():
    """Send message to VitaBot in a specific session."""
    user_id = get_jwt_identity()
    user = User.query.get(user_id)

    if not user:
        return jsonify({'error': 'User not found'}), 404

    data = request.get_json()
    if not data or not data.get('message'):
        return jsonify({'error': 'Message is required'}), 400

    user_message = data['message'].strip()
    if len(user_message) > 1000:
        return jsonify({'error': 'Message too long (max 1000 chars)'}), 400

    # Get session_id (or generate new one if not provided)
    session_id = data.get('session_id') or f"session_{uuid.uuid4().hex[:12]}"

    # Get latest assessment for context
    latest = (
        Assessment.query
        .filter_by(user_id=user.id)
        .order_by(desc(Assessment.created_at))
        .first()
    )

    user_context = None
    if latest:
        user_context = {
            'age': latest.age,
            'gender': latest.gender,
            'bmi': latest.bmi,
            'glucose': latest.glucose,
            'blood_pressure': latest.blood_pressure,
            'diabetes_risk': latest.diabetes_risk,
            'heart_risk': latest.heart_risk,
            'kidney_risk': latest.kidney_risk,
        }

    # Get conversation history for THIS session (last 10 messages)
    recent = (
        ChatMessage.query
        .filter_by(user_id=user.id, session_id=session_id)
        .order_by(desc(ChatMessage.created_at))
        .limit(10)
        .all()
    )

    history = [
        {"role": msg.role, "content": msg.content}
        for msg in reversed(recent)
    ]

    try:
        # Get response from GPT
        response_text = vitabot_chat(
            user_message=user_message,
            conversation_history=history,
            user_context=user_context,
        )

        # Save user message
        user_msg = ChatMessage(
            user_id=user.id,
            session_id=session_id,
            role='user',
            content=user_message,
        )
        db.session.add(user_msg)

        # Save assistant response
        assistant_msg = ChatMessage(
            user_id=user.id,
            session_id=session_id,
            role='assistant',
            content=response_text,
        )
        db.session.add(assistant_msg)
        db.session.commit()

        return jsonify({
            'response': response_text,
            'message_id': assistant_msg.id,
            'session_id': session_id,
            'timestamp': datetime.utcnow().isoformat(),
        }), 200

    except Exception as e:
        return jsonify({'error': f'Chat failed: {str(e)}'}), 500


# ============================================================
# GET /api/chat/history?session_id=xxx — get session messages
# ============================================================

@chat_bp.route('/chat/history', methods=['GET'])
@jwt_required()
def get_history():
    """Get messages for a specific session."""
    user_id = get_jwt_identity()

    session_id = request.args.get('session_id')
    if not session_id:
        return jsonify({'messages': [], 'count': 0}), 200

    messages = (
        ChatMessage.query
        .filter_by(user_id=user_id, session_id=session_id)
        .order_by(ChatMessage.created_at)
        .all()
    )

    return jsonify({
        'messages': [
            {
                'id': msg.id,
                'role': msg.role,
                'content': msg.content,
                'created_at': msg.created_at.isoformat() if msg.created_at else None,
            }
            for msg in messages
        ],
        'count': len(messages),
        'session_id': session_id,
    }), 200