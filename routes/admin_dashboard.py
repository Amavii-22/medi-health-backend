from datetime import datetime, timedelta
from flask import Blueprint, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from sqlalchemy import func, desc
from models_db import (
    db, User, Hospital, Assessment, ChatMessage,
    Roles, VerificationStatus
)

admin_dashboard_bp = Blueprint('admin_dashboard', __name__)


def require_admin():
    """Ensure caller is admin. Returns (user, error_response)."""
    user_id = get_jwt_identity()
    user = User.query.get(user_id)
    if not user:
        return None, (jsonify({'error': 'User not found'}), 404)
    if not user.is_admin():
        return None, (jsonify({'error': 'Admin access required'}), 403)
    return user, None


@admin_dashboard_bp.route('/admin/dashboard', methods=['GET'])
@jwt_required()
def dashboard():
    """Return everything the admin dashboard needs in one call."""
    admin, err = require_admin()
    if err:
        return err

    # ─── User counts ───
    total_users = User.query.count()
    patient_count = User.query.filter_by(role=Roles.PATIENT).count()
    admin_count = User.query.filter(User.role.in_(Roles.ADMINS)).count()

    staff_q = User.query.filter(User.role.in_(Roles.HEALTHCARE_STAFF))
    staff_total = staff_q.count()
    staff_pending = staff_q.filter_by(verification_status=VerificationStatus.PENDING).count()
    staff_verified = staff_q.filter_by(verification_status=VerificationStatus.VERIFIED).count()
    staff_rejected = staff_q.filter_by(verification_status=VerificationStatus.REJECTED).count()

    # ─── Hospital counts ───
    total_hospitals = Hospital.query.count()
    active_hospitals = Hospital.query.filter_by(is_active=True).count()

    # ─── Assessment counts ───
    total_assessments = Assessment.query.count()
    seven_days_ago = datetime.utcnow() - timedelta(days=7)
    recent_assessments_count = Assessment.query.filter(
        Assessment.created_at >= seven_days_ago
    ).count()
    high_risk_count = Assessment.query.filter(Assessment.overall_risk >= 70).count()

    # ─── Chat counts ───
    total_messages = ChatMessage.query.count()
    unique_sessions = (
        db.session.query(func.count(func.distinct(ChatMessage.session_id))).scalar() or 0
    )

    # ─── Role distribution (for pie chart) ───
    role_dist_query = (
        db.session.query(User.role, func.count(User.id))
        .group_by(User.role)
        .all()
    )
    role_labels = {
        'patient': 'Patient',
        'doctor': 'Doctor',
        'nurse': 'Nurse',
        'lab_technician': 'Lab Technician',
        'hospital_admin': 'Hospital Admin',
        'super_admin': 'Super Admin',
    }
    role_colors = {
        'patient': '#7dd3fc',
        'doctor': '#10d996',
        'nurse': '#a78bfa',
        'lab_technician': '#ffb938',
        'hospital_admin': '#4ade80',
        'super_admin': '#ff4f7b',
    }
    role_distribution = [
        {
            'role': role,
            'name': role_labels.get(role, role),
            'value': count,
            'color': role_colors.get(role, '#92a39e'),
        }
        for role, count in role_dist_query
    ]

    # ─── Hospital staff distribution ───
    hospital_dist = (
        db.session.query(
            Hospital.id,
            Hospital.name,
            Hospital.city,
            func.count(User.id).label('staff_count'),
        )
        .outerjoin(User, User.hospital_id == Hospital.id)
        .filter(Hospital.is_active == True)  # noqa: E712
        .group_by(Hospital.id, Hospital.name, Hospital.city)
        .order_by(desc('staff_count'))
        .all()
    )
    hospital_distribution = [
        {
            'id': h.id,
            'name': h.name,
            'city': h.city,
            'staff_count': h.staff_count,
        }
        for h in hospital_dist
    ]

    # ─── Recent users (last 10) ───
    recent_users = (
        User.query.order_by(desc(User.created_at)).limit(10).all()
    )

    # ─── Recent assessments (last 10) ───
    recent_assessments = (
        Assessment.query.order_by(desc(Assessment.created_at)).limit(10).all()
    )
    recent_assessments_data = []
    for a in recent_assessments:
        u = User.query.get(a.user_id)
        recent_assessments_data.append({
            'id': a.id,
            'user_name': f"{u.first_name} {u.last_name}" if u else 'Unknown',
            'user_email': u.email if u else '—',
            'overall_risk': a.overall_risk or 0,
            'diabetes_risk': a.diabetes_risk or 0,
            'heart_risk': a.heart_risk or 0,
            'kidney_risk': a.kidney_risk or 0,
            'created_at': a.created_at.isoformat() if a.created_at else None,
        })

    # ─── Pending staff (top 5) ───
    pending_staff = (
        User.query
        .filter(User.role.in_(Roles.HEALTHCARE_STAFF))
        .filter_by(verification_status=VerificationStatus.PENDING)
        .order_by(desc(User.created_at))
        .limit(5)
        .all()
    )

    # ─── Registration trend (last 7 days, grouped by date) ───
    trend_data = []
    for i in range(6, -1, -1):
        day = datetime.utcnow().date() - timedelta(days=i)
        next_day = day + timedelta(days=1)
        count = User.query.filter(
            User.created_at >= day,
            User.created_at < next_day,
        ).count()
        trend_data.append({
            'date': day.strftime('%b %d'),
            'count': count,
        })

    return jsonify({
        'stats': {
            'users': {
                'total': total_users,
                'patients': patient_count,
                'admins': admin_count,
                'staff': {
                    'total': staff_total,
                    'pending': staff_pending,
                    'verified': staff_verified,
                    'rejected': staff_rejected,
                },
            },
            'hospitals': {
                'total': total_hospitals,
                'active': active_hospitals,
            },
            'assessments': {
                'total': total_assessments,
                'last_7_days': recent_assessments_count,
                'high_risk': high_risk_count,
            },
            'chats': {
                'total_messages': total_messages,
                'total_sessions': unique_sessions,
            },
        },
        'role_distribution': role_distribution,
        'hospital_distribution': hospital_distribution,
        'recent_users': [u.to_dict(include_sensitive=True) for u in recent_users],
        'recent_assessments': recent_assessments_data,
        'pending_staff': [u.to_dict(include_sensitive=True) for u in pending_staff],
        'registration_trend': trend_data,
        'admin': {
            'name': f"{admin.first_name} {admin.last_name}",
            'role': admin.role,
        },
    }), 200