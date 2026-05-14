from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required, get_jwt_identity
from datetime import datetime, timedelta
from sqlalchemy import desc, func
from models_db import db, User, Assessment

staff_dashboard_bp = Blueprint('staff_dashboard', __name__)


def get_staff_scope(user_id):
    """
    Returns (user, allowed_hospital_id) or (None, None) if not authorized.
    Handles missing fields gracefully.
    """
    user = User.query.get(user_id)
    if not user:
        return None, None

    user_role = getattr(user, 'role', None)

    if user_role == 'super_admin':
        return user, 'ALL'

    if user_role in ('hospital_staff', 'hospital_admin'):
        verification = getattr(user, 'verification_status', 'verified')
        if verification != 'verified':
            return None, None
        hospital_id = getattr(user, 'hospital_id', None)
        return user, hospital_id

    return None, None


def filter_by_scope(query, hospital_id):
    """Apply hospital filter to a query of Users."""
    if hospital_id == 'ALL':
        return query  # super_admin sees all
    return query.filter(User.hospital_id == hospital_id)


# ============================================================
# GET /api/staff/dashboard — Main dashboard stats
# ============================================================
@staff_dashboard_bp.route('/staff/dashboard', methods=['GET'])
@jwt_required()
def staff_dashboard():
    user_id = get_jwt_identity()
    user, scope = get_staff_scope(user_id)

    if not user:
        return jsonify({'error': 'Staff access only'}), 403

    # ─── Get patients in scope ───────────────────────────
    patients_query = User.query.filter(User.role == 'patient')
    patients_query = filter_by_scope(patients_query, scope)
    all_patients = patients_query.all()
    patient_ids = [p.id for p in all_patients]
    total_patients = len(all_patients)

    # ─── Get assessments for these patients ──────────────
    if patient_ids:
        all_assessments = (
            Assessment.query
            .filter(Assessment.user_id.in_(patient_ids))
            .order_by(desc(Assessment.created_at))
            .all()
        )
    else:
        all_assessments = []

    total_assessments = len(all_assessments)

    # Latest assessment per patient (for risk distribution)
    latest_per_patient = {}
    for a in all_assessments:
        if a.user_id not in latest_per_patient:
            latest_per_patient[a.user_id] = a

    # ─── Risk distribution ───────────────────────────────
    high_risk_count = sum(
        1 for a in latest_per_patient.values()
        if (a.overall_risk or 0) >= 70
    )
    moderate_risk_count = sum(
        1 for a in latest_per_patient.values()
        if 30 <= (a.overall_risk or 0) < 70
    )
    low_risk_count = sum(
        1 for a in latest_per_patient.values()
        if (a.overall_risk or 0) < 30
    )

    # ─── Average hospital risk ───────────────────────────
    if latest_per_patient:
        avg_risk = sum(
            a.overall_risk or 0 for a in latest_per_patient.values()
        ) / len(latest_per_patient)
    else:
        avg_risk = 0

    # ─── Assessments this week ───────────────────────────
    week_ago = datetime.utcnow() - timedelta(days=7)
    week_count = sum(
        1 for a in all_assessments
        if a.created_at and a.created_at >= week_ago
    )

    # ─── Top 5 high-risk patients (newest first) ─────────
    high_risk_patients = []
    for patient in all_patients:
        latest = latest_per_patient.get(patient.id)
        if latest and (latest.overall_risk or 0) >= 70:
            # Find dominant disease
            risks = {
                'Diabetes': latest.diabetes_risk or 0,
                'Heart': latest.heart_risk or 0,
                'Kidney': latest.kidney_risk or 0,
            }
            dominant = max(risks, key=risks.get)

            high_risk_patients.append({
                'id': patient.id,
                'name': patient.name,
                'email': patient.email,
                'latest_risk': round(latest.overall_risk or 0, 1),
                'dominant_disease': dominant,
                'assessment_date': latest.created_at.isoformat() if latest.created_at else None,
                'assessment_id': latest.id,
            })

    # Sort by risk score descending, take top 10
    high_risk_patients.sort(key=lambda x: x['latest_risk'], reverse=True)
    high_risk_patients = high_risk_patients[:10]

    # ─── Disease trend (last 30 days, by week) ────────────
    trend_data = []
    today = datetime.utcnow().date()
    for week_offset in range(4, -1, -1):
        week_end = today - timedelta(days=week_offset * 7)
        week_start = week_end - timedelta(days=7)

        week_assessments = [
            a for a in all_assessments
            if a.created_at and week_start <= a.created_at.date() <= week_end
        ]

        if week_assessments:
            avg_diabetes = sum(a.diabetes_risk or 0 for a in week_assessments) / len(week_assessments)
            avg_heart = sum(a.heart_risk or 0 for a in week_assessments) / len(week_assessments)
            avg_kidney = sum(a.kidney_risk or 0 for a in week_assessments) / len(week_assessments)
        else:
            avg_diabetes = avg_heart = avg_kidney = 0

        trend_data.append({
            'week': week_end.strftime('%d %b'),
            'diabetes': round(avg_diabetes, 1),
            'heart': round(avg_heart, 1),
            'kidney': round(avg_kidney, 1),
            'count': len(week_assessments),
        })

    # ─── Recent assessments (last 10 across hospital) ────
    recent_assessments = []
    for a in all_assessments[:10]:
        patient = next((p for p in all_patients if p.id == a.user_id), None)
        if patient:
            recent_assessments.append({
                'assessment_id': a.id,
                'patient_id': patient.id,
                'patient_name': patient.name,
                'overall_risk': round(a.overall_risk or 0, 1),
                'created_at': a.created_at.isoformat() if a.created_at else None,
            })

# ─── Hospital info (defensive) ───────────────────────
    hospital_info = {
        'name': 'All Hospitals' if scope == 'ALL' else 'My Hospital',
        'scope': 'all' if scope == 'ALL' else 'single',
    }
    if scope != 'ALL' and scope:
        try:
            from models_db import Hospital
            hospital = Hospital.query.get(scope)
            if hospital:
                hospital_info['name'] = hospital.name
                hospital_info['id'] = hospital.id
        except Exception as e:
            print(f"⚠️ Hospital lookup error: {e}")

    return jsonify({
        'staff': {
            'id': user.id,
            'name': user.name,
            'role': user.role,
            'hospital': hospital_info,
        },
        'stats': {
            'total_patients': total_patients,
            'high_risk_count': high_risk_count,
            'moderate_risk_count': moderate_risk_count,
            'low_risk_count': low_risk_count,
            'average_risk': round(avg_risk, 1),
            'total_assessments': total_assessments,
            'assessments_this_week': week_count,
        },
        'high_risk_patients': high_risk_patients,
        'trend_data': trend_data,
        'recent_assessments': recent_assessments,
    }), 200


# ============================================================
# GET /api/staff/patients — List all patients with search
# ============================================================
@staff_dashboard_bp.route('/staff/patients', methods=['GET'])
@jwt_required()
def list_patients():
    user_id = get_jwt_identity()
    user, scope = get_staff_scope(user_id)

    if not user:
        return jsonify({'error': 'Staff access only'}), 403

    search = request.args.get('search', '').strip().lower()
    risk_filter = request.args.get('risk', '').strip().lower()  # 'high', 'moderate', 'low'

    # Get patients in scope
    patients_query = User.query.filter(User.role == 'patient')
    patients_query = filter_by_scope(patients_query, scope)
    all_patients = patients_query.order_by(desc(User.created_at)).all()

    result = []
    for patient in all_patients:
        # Apply name/email search filter
        if search:
            name_match = search in (patient.name or '').lower()
            email_match = search in (patient.email or '').lower()
            if not (name_match or email_match):
                continue

        # Get latest assessment
        latest = (
            Assessment.query
            .filter_by(user_id=patient.id)
            .order_by(desc(Assessment.created_at))
            .first()
        )

        latest_risk = latest.overall_risk if latest else None
        risk_category = 'NONE'
        if latest_risk is not None:
            if latest_risk >= 70:
                risk_category = 'HIGH'
            elif latest_risk >= 30:
                risk_category = 'MODERATE'
            else:
                risk_category = 'LOW'

        # Apply risk filter
        if risk_filter == 'high' and risk_category != 'HIGH':
            continue
        if risk_filter == 'moderate' and risk_category != 'MODERATE':
            continue
        if risk_filter == 'low' and risk_category != 'LOW':
            continue

        # Count total assessments
        assessment_count = Assessment.query.filter_by(user_id=patient.id).count()

        result.append({
            'id': patient.id,
            'name': patient.name,
            'email': patient.email,
            'created_at': patient.created_at.isoformat() if patient.created_at else None,
            'assessment_count': assessment_count,
            'latest_risk': round(latest_risk, 1) if latest_risk is not None else None,
            'risk_category': risk_category,
            'last_assessed': latest.created_at.isoformat() if latest and latest.created_at else None,
        })

    return jsonify({
        'patients': result,
        'total': len(result),
    }), 200


# ============================================================
# GET /api/staff/patients/<id> — Single patient with full history
# ============================================================
@staff_dashboard_bp.route('/staff/patients/<int:patient_id>', methods=['GET'])
@jwt_required()
def patient_detail(patient_id):
    user_id = get_jwt_identity()
    user, scope = get_staff_scope(user_id)

    if not user:
        return jsonify({'error': 'Staff access only'}), 403

    patient = User.query.filter_by(id=patient_id, role='patient').first()
    if not patient:
        return jsonify({'error': 'Patient not found'}), 404

    # Check hospital scope
    if scope != 'ALL' and patient.hospital_id != scope:
        return jsonify({'error': 'This patient is not in your hospital'}), 403

    # Get all assessments
    assessments = (
        Assessment.query
        .filter_by(user_id=patient.id)
        .order_by(desc(Assessment.created_at))
        .all()
    )

    return jsonify({
        'patient': {
            'id': patient.id,
            'name': patient.name,
            'email': patient.email,
            'created_at': patient.created_at.isoformat() if patient.created_at else None,
        },
        'assessments': [
            {
                'id': a.id,
                'created_at': a.created_at.isoformat() if a.created_at else None,
                'age': a.age,
                'gender': a.gender,
                'bmi': a.bmi,
                'glucose': a.glucose,
                'blood_pressure': a.blood_pressure,
                'cholesterol': a.cholesterol,
                'haemoglobin': a.haemoglobin,
                'creatinine': a.creatinine,
                'overall_risk': round(a.overall_risk or 0, 1),
                'diabetes_risk': round(a.diabetes_risk or 0, 1),
                'heart_risk': round(a.heart_risk or 0, 1),
                'kidney_risk': round(a.kidney_risk or 0, 1),
            }
            for a in assessments
        ],
    }), 200