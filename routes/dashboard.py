from flask import Blueprint, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from datetime import datetime
from sqlalchemy import desc
from models_db import db, User, Assessment, ChatMessage

dashboard_bp = Blueprint('dashboard', __name__)


@dashboard_bp.route('/dashboard', methods=['GET'])
@jwt_required()
def get_dashboard():
    """
    GET /api/dashboard
    Returns all data needed for the patient dashboard in a single call.
    
    Response includes:
      - user info
      - stats (total assessments, days since last, average risk, trend)
      - latest assessment summary
      - trend data (last 7 assessments)
      - chat sessions count
    """
    user_id = get_jwt_identity()
    user = User.query.get(user_id)

    if not user:
        return jsonify({'error': 'User not found'}), 404

    # ─── 1. User Info ───────────────────────────────────────
    user_info = {
        'id': user.id,
        'name': user.name,
        'email': user.email,
        'role': user.role,
        'created_at': user.created_at.isoformat() if user.created_at else None,
    }

    # ─── 2. Get all assessments for this user (newest first) ───
    assessments = (
        Assessment.query
        .filter_by(user_id=user_id)
        .order_by(desc(Assessment.created_at))
        .all()
    )

    total_assessments = len(assessments)
    latest = assessments[0] if assessments else None

    # ─── 3. Calculate Stats ─────────────────────────────────
    days_since_last = None
    if latest and latest.created_at:
        delta = datetime.utcnow() - latest.created_at
        days_since_last = max(0, delta.days)

    # Average risk across all assessments
    avg_overall = 0
    if assessments:
        avg_overall = sum(a.overall_risk or 0 for a in assessments) / len(assessments)

    # Trend: comparing latest vs previous
    trend = 'stable'
    trend_change = 0
    if len(assessments) >= 2:
        latest_risk = assessments[0].overall_risk or 0
        previous_risk = assessments[1].overall_risk or 0
        trend_change = round(latest_risk - previous_risk, 1)
        if trend_change < -5:
            trend = 'improving'
        elif trend_change > 5:
            trend = 'worsening'

    # Highest risk disease in latest assessment
    highest_risk_disease = None
    if latest:
        risks = {
            'diabetes': latest.diabetes_risk or 0,
            'heart': latest.heart_risk or 0,
            'kidney': latest.kidney_risk or 0,
        }
        highest_risk_disease = max(risks, key=risks.get)

    stats = {
        'total_assessments': total_assessments,
        'days_since_last': days_since_last,
        'average_risk': round(avg_overall, 1),
        'trend': trend,
        'trend_change': trend_change,
        'highest_risk_disease': highest_risk_disease,
    }

    # ─── 4. Latest Assessment Summary ───────────────────────
    latest_summary = None
    if latest:
        latest_summary = {
            'id': latest.id,
            'overall_risk': round(latest.overall_risk or 0, 1),
            'diabetes_risk': round(latest.diabetes_risk or 0, 1),
            'heart_risk': round(latest.heart_risk or 0, 1),
            'kidney_risk': round(latest.kidney_risk or 0, 1),
            'glucose': latest.glucose,
            'blood_pressure': latest.blood_pressure,
            'creatinine': latest.creatinine,
            'bmi': latest.bmi,
            'created_at': latest.created_at.isoformat() if latest.created_at else None,
        }

    # ─── 5. Trend Data (last 7 assessments, oldest first for chart) ───
    recent_assessments = assessments[:7]
    trend_data = [
        {
            'date': a.created_at.isoformat() if a.created_at else None,
            'overall': round(a.overall_risk or 0, 1),
            'diabetes': round(a.diabetes_risk or 0, 1),
            'heart': round(a.heart_risk or 0, 1),
            'kidney': round(a.kidney_risk or 0, 1),
        }
        for a in reversed(recent_assessments)  # oldest → newest
    ]

    # ─── 6. Chat Sessions Count ─────────────────────────────
    chat_count = 0
    try:
        chat_count = (
            db.session.query(ChatMessage.session_id)
            .filter_by(user_id=user_id)
            .distinct()
            .count()
        )
    except Exception as e:
        print(f"⚠️ Chat count error: {e}")

    # ─── 7. Recent Assessments List (last 5 for table) ──────
    recent_list = [
        {
            'id': a.id,
            'created_at': a.created_at.isoformat() if a.created_at else None,
            'overall_risk': round(a.overall_risk or 0, 1),
            'diabetes_risk': round(a.diabetes_risk or 0, 1),
            'heart_risk': round(a.heart_risk or 0, 1),
            'kidney_risk': round(a.kidney_risk or 0, 1),
        }
        for a in assessments[:5]
    ]

    return jsonify({
        'user': user_info,
        'stats': stats,
        'latest_assessment': latest_summary,
        'trend_data': trend_data,
        'chat_sessions_count': chat_count,
        'recent_assessments': recent_list,
    }), 200