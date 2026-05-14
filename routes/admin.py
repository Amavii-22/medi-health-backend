from datetime import datetime, timedelta
from flask import Blueprint, jsonify, request
from sqlalchemy import desc, or_
from flask_jwt_extended import jwt_required, get_jwt_identity
from models_db import db, User, Assessment

admin_bp = Blueprint('admin', __name__)


class Roles:
    PATIENT = 'patient'
    NURSE = 'nurse'
    DOCTOR = 'doctor'
    LAB_TECHNICIAN = 'lab_technician'
    HOSPITAL_ADMIN = 'hospital_admin'
    SUPER_ADMIN = 'super_admin'

    ALL = [PATIENT, NURSE, DOCTOR, LAB_TECHNICIAN, HOSPITAL_ADMIN, SUPER_ADMIN]
    HEALTHCARE_STAFF = [NURSE, DOCTOR, LAB_TECHNICIAN]
    ADMINS = [HOSPITAL_ADMIN, SUPER_ADMIN]
    STAFF_AND_ADMINS = HEALTHCARE_STAFF + ADMINS


class VerificationStatus:
    PENDING = 'pending'
    VERIFIED = 'verified'
    REJECTED = 'rejected'
    SUSPENDED = 'suspended'


def check_admin(user_id):
    user = User.query.get(user_id)
    if not user:
        return None, (jsonify({'error': 'User not found'}), 404)
    if not getattr(user, 'is_active', True):
        return None, (jsonify({'error': 'Account is deactivated'}), 403)
    user_role = getattr(user, 'role', 'patient')
    if user_role not in Roles.ADMINS:
        return None, (jsonify({
            'error': 'Insufficient permissions',
            'required_roles': Roles.ADMINS,
            'your_role': user_role,
        }), 403)
    return user, None


def check_staff_or_admin(user_id):
    user = User.query.get(user_id)
    if not user:
        return None, (jsonify({'error': 'User not found'}), 404)
    if not getattr(user, 'is_active', True):
        return None, (jsonify({'error': 'Account is deactivated'}), 403)
    user_role = getattr(user, 'role', 'patient')
    if user_role not in Roles.STAFF_AND_ADMINS:
        return None, (jsonify({'error': 'Staff access only', 'your_role': user_role}), 403)
    if user_role in Roles.HEALTHCARE_STAFF:
        if getattr(user, 'verification_status', 'verified') != VerificationStatus.VERIFIED:
            return None, (jsonify({'error': 'Your account is not verified yet'}), 403)
    return user, None


# ============================================================
# DASHBOARD STATISTICS
# ============================================================

@admin_bp.route('/admin/stats', methods=['GET'])
@jwt_required()
def get_admin_stats():
    user_id = get_jwt_identity()
    user, error = check_admin(user_id)
    if error:
        return error

    total_users = User.query.count()
    total_patients = User.query.filter_by(role=Roles.PATIENT).count()
    total_doctors = User.query.filter_by(role=Roles.DOCTOR).count()
    total_nurses = User.query.filter_by(role=Roles.NURSE).count()
    total_lab_techs = User.query.filter_by(role=Roles.LAB_TECHNICIAN).count()
    total_admins = User.query.filter(
        User.role.in_([Roles.HOSPITAL_ADMIN, Roles.SUPER_ADMIN])
    ).count()
    pending_verifications = User.query.filter_by(
        verification_status=VerificationStatus.PENDING
    ).count()
    total_assessments = Assessment.query.count()
    week_ago = datetime.utcnow() - timedelta(days=7)
    recent_users = User.query.filter(User.created_at >= week_ago).count()
    recent_assessments = Assessment.query.filter(
        Assessment.created_at >= week_ago
    ).count()

    return jsonify({
        'users': {
            'total': total_users,
            'patients': total_patients,
            'doctors': total_doctors,
            'nurses': total_nurses,
            'lab_technicians': total_lab_techs,
            'admins': total_admins,
            'pending': pending_verifications,
        },
        'assessments': {
            'total': total_assessments,
            'this_week': recent_assessments,
        },
        'activity': {
            'new_users_this_week': recent_users,
            'assessments_this_week': recent_assessments,
        }
    }), 200


# ============================================================
# LIST USERS
# ============================================================

@admin_bp.route('/admin/users', methods=['GET'])
@jwt_required()
def list_users():
    user_id = get_jwt_identity()
    admin_user, error = check_admin(user_id)
    if error:
        return error

    role = request.args.get('role')
    status = request.args.get('status')
    search = request.args.get('search', '').strip()
    page = request.args.get('page', 1, type=int)
    limit = min(request.args.get('limit', 20, type=int), 100)

    query = User.query
    if role:
        query = query.filter_by(role=role)
    if status:
        query = query.filter_by(verification_status=status)
    if search:
        search_term = f'%{search}%'
        query = query.filter(
            or_(
                User.email.ilike(search_term),
                User.first_name.ilike(search_term),
                User.last_name.ilike(search_term),
            )
        )

    total = query.count()
    users = query.order_by(desc(User.created_at))\
        .offset((page - 1) * limit)\
        .limit(limit)\
        .all()

    users_data = []
    for u in users:
        if hasattr(u, 'to_dict'):
            try:
                users_data.append(u.to_dict(include_sensitive=True))
            except TypeError:
                users_data.append(u.to_dict())
        else:
            users_data.append({
                'id': u.id,
                'email': u.email,
                'first_name': u.first_name,
                'last_name': u.last_name,
                'role': getattr(u, 'role', 'patient'),
                'verification_status': getattr(u, 'verification_status', 'verified'),
                'created_at': u.created_at.isoformat() if u.created_at else None,
            })

    return jsonify({
        'users': users_data,
        'total': total,
        'page': page,
        'limit': limit,
    }), 200


# ============================================================
# VERIFY USER — with notification
# ============================================================

@admin_bp.route('/admin/users/<int:target_id>/verify', methods=['POST'])
@jwt_required()
def verify_user(target_id):
    user_id = get_jwt_identity()
    admin_user, error = check_admin(user_id)
    if error:
        return error

    target = User.query.get(target_id)
    if not target:
        return jsonify({'error': 'User not found'}), 404

    current_status = getattr(target, 'verification_status', 'verified')
    if current_status != VerificationStatus.PENDING:
        return jsonify({
            'error': 'User is not pending verification',
            'current_status': current_status,
        }), 400

    target.verification_status = VerificationStatus.VERIFIED
    if hasattr(target, 'verified_by'):
        target.verified_by = int(user_id)
    if hasattr(target, 'verified_at'):
        target.verified_at = datetime.utcnow()
    db.session.commit()

    # 🔔 Notify the verified user
    try:
        from services.notification_service import notify_account_verified
        notify_account_verified(target)
    except Exception as e:
        print(f"⚠️ Notification error: {e}")

    return jsonify({
        'message': f'{target.first_name} {target.last_name} verified successfully',
        'user': {
            'id': target.id,
            'email': target.email,
            'verification_status': target.verification_status,
            'verified_by': int(user_id),
            'verified_at': datetime.utcnow().isoformat(),
        }
    }), 200


# ============================================================
# REJECT USER — with notification
# ============================================================

@admin_bp.route('/admin/users/<int:target_id>/reject', methods=['POST'])
@jwt_required()
def reject_user(target_id):
    user_id = get_jwt_identity()
    admin_user, error = check_admin(user_id)
    if error:
        return error

    target = User.query.get(target_id)
    if not target:
        return jsonify({'error': 'User not found'}), 404

    data = request.get_json() or {}
    reason = data.get('reason', 'No reason provided')

    target.verification_status = VerificationStatus.REJECTED
    if hasattr(target, 'rejection_reason'):
        target.rejection_reason = reason
    if hasattr(target, 'verified_by'):
        target.verified_by = int(user_id)
    if hasattr(target, 'verified_at'):
        target.verified_at = datetime.utcnow()
    db.session.commit()

    # 🔔 Notify the rejected user
    try:
        from services.notification_service import notify_account_rejected
        notify_account_rejected(target, reason)
    except Exception as e:
        print(f"⚠️ Notification error: {e}")

    return jsonify({
        'message': 'User rejected',
        'user': {
            'id': target.id,
            'email': target.email,
            'verification_status': target.verification_status,
            'rejection_reason': reason,
        }
    }), 200


# ============================================================
# DEACTIVATE / ACTIVATE / DELETE / ASSESSMENTS
# ============================================================

@admin_bp.route('/admin/users/<int:target_id>/deactivate', methods=['POST'])
@jwt_required()
def deactivate_user(target_id):
    user_id = get_jwt_identity()
    admin_user, error = check_admin(user_id)
    if error:
        return error

    target = User.query.get(target_id)
    if not target:
        return jsonify({'error': 'User not found'}), 404

    if hasattr(target, 'is_active'):
        target.is_active = False
    if hasattr(target, 'verification_status'):
        target.verification_status = VerificationStatus.SUSPENDED
    db.session.commit()

    return jsonify({
        'message': 'User deactivated',
        'user': {
            'id': target.id,
            'email': target.email,
            'is_active': False,
            'verification_status': VerificationStatus.SUSPENDED,
        }
    }), 200


@admin_bp.route('/admin/users/<int:target_id>/activate', methods=['POST'])
@jwt_required()
def activate_user(target_id):
    user_id = get_jwt_identity()
    admin_user, error = check_admin(user_id)
    if error:
        return error

    target = User.query.get(target_id)
    if not target:
        return jsonify({'error': 'User not found'}), 404

    if hasattr(target, 'is_active'):
        target.is_active = True
    if hasattr(target, 'verification_status'):
        target.verification_status = VerificationStatus.VERIFIED
    db.session.commit()

    return jsonify({
        'message': 'User activated',
        'user': {
            'id': target.id,
            'email': target.email,
            'is_active': True,
            'verification_status': VerificationStatus.VERIFIED,
        }
    }), 200


@admin_bp.route('/admin/users/<int:target_id>', methods=['DELETE'])
@jwt_required()
def delete_user(target_id):
    user_id = get_jwt_identity()
    admin_user, error = check_admin(user_id)
    if error:
        return error

    if admin_user.role != Roles.SUPER_ADMIN:
        return jsonify({'error': 'Only super admins can permanently delete users'}), 403

    target = User.query.get(target_id)
    if not target:
        return jsonify({'error': 'User not found'}), 404

    if target.id == admin_user.id:
        return jsonify({'error': 'Cannot delete your own account'}), 400

    email = target.email
    db.session.delete(target)
    db.session.commit()

    return jsonify({'message': f'User {email} permanently deleted'}), 200


@admin_bp.route('/admin/assessments', methods=['GET'])
@jwt_required()
def list_all_assessments():
    user_id = get_jwt_identity()
    admin_user, error = check_admin(user_id)
    if error:
        return error

    page = request.args.get('page', 1, type=int)
    limit = min(request.args.get('limit', 20, type=int), 100)
    total = Assessment.query.count()
    assessments = Assessment.query.order_by(desc(Assessment.created_at))\
        .offset((page - 1) * limit)\
        .limit(limit)\
        .all()

    return jsonify({
        'assessments': [a.to_dict() for a in assessments],
        'total': total,
        'page': page,
        'limit': limit,
    }), 200


# ============================================================
# STAFF DASHBOARD ENDPOINTS
# ============================================================

def _calc_risk_category(score):
    if score is None:
        return 'NONE'
    if score >= 70:
        return 'HIGH'
    if score >= 30:
        return 'MODERATE'
    return 'LOW'


def _get_relative_time(dt):
    if not dt:
        return '—'
    delta = datetime.utcnow() - dt
    if delta.days == 0:
        if delta.seconds < 60:
            return 'Just now'
        if delta.seconds < 3600:
            return f'{delta.seconds // 60} min ago'
        return f'{delta.seconds // 3600} hours ago'
    if delta.days == 1:
        return 'Yesterday'
    if delta.days < 7:
        return f'{delta.days} days ago'
    if delta.days < 30:
        return f'{delta.days // 7} week{"s" if delta.days // 7 > 1 else ""} ago'
    return dt.strftime('%b %d, %Y')


@admin_bp.route('/admin/staff/overview', methods=['GET'])
@jwt_required()
def staff_overview():
    user_id = get_jwt_identity()
    staff_user, error = check_staff_or_admin(user_id)
    if error:
        return error

    all_patients = User.query.filter_by(role=Roles.PATIENT).all()
    total_patients = len(all_patients)

    latest_per_patient = {}
    for patient in all_patients:
        latest = (
            Assessment.query
            .filter_by(user_id=patient.id)
            .order_by(desc(Assessment.created_at))
            .first()
        )
        if latest:
            latest_per_patient[patient.id] = (patient, latest)

    high_risk = []
    moderate_risk = []
    low_risk = []
    for patient_id, (patient, latest) in latest_per_patient.items():
        cat = _calc_risk_category(latest.overall_risk)
        if cat == 'HIGH':
            high_risk.append((patient, latest))
        elif cat == 'MODERATE':
            moderate_risk.append((patient, latest))
        elif cat == 'LOW':
            low_risk.append((patient, latest))

    avg_risk = 0
    if latest_per_patient:
        total = sum(l.overall_risk or 0 for _, l in latest_per_patient.values())
        avg_risk = total / len(latest_per_patient)

    week_ago = datetime.utcnow() - timedelta(days=7)
    assessments_this_week = Assessment.query.filter(
        Assessment.created_at >= week_ago
    ).count()
    total_assessments = Assessment.query.count()

    high_risk_sorted = sorted(
        high_risk, key=lambda x: x[1].overall_risk or 0, reverse=True
    )[:10]

    high_risk_patients = []
    for patient, latest in high_risk_sorted:
        risks = {
            'Diabetes': latest.diabetes_risk or 0,
            'Heart': latest.heart_risk or 0,
            'Kidney': latest.kidney_risk or 0,
        }
        dominant = max(risks, key=risks.get)
        high_risk_patients.append({
            'id': patient.id,
            'name': f"{patient.first_name or ''} {patient.last_name or ''}".strip(),
            'email': patient.email,
            'risk': round(latest.overall_risk or 0, 1),
            'disease': dominant,
            'lastAssessed': _get_relative_time(latest.created_at),
        })

    trend_data = []
    today = datetime.utcnow().date()
    for week_offset in range(4, -1, -1):
        week_end = today - timedelta(days=week_offset * 7)
        week_start = week_end - timedelta(days=7)
        week_assessments = Assessment.query.filter(
            Assessment.created_at >= datetime.combine(week_start, datetime.min.time()),
            Assessment.created_at <= datetime.combine(week_end, datetime.max.time()),
        ).all()
        if week_assessments:
            avg_d = sum(a.diabetes_risk or 0 for a in week_assessments) / len(week_assessments)
            avg_h = sum(a.heart_risk or 0 for a in week_assessments) / len(week_assessments)
            avg_k = sum(a.kidney_risk or 0 for a in week_assessments) / len(week_assessments)
        else:
            avg_d = avg_h = avg_k = 0
        trend_data.append({
            'week': week_end.strftime('%d %b'),
            'diabetes': round(avg_d, 1),
            'heart': round(avg_h, 1),
            'kidney': round(avg_k, 1),
        })

    recent_assessments = (
        Assessment.query.order_by(desc(Assessment.created_at)).limit(5).all()
    )
    recent_list = []
    for a in recent_assessments:
        patient = User.query.get(a.user_id)
        if patient:
            recent_list.append({
                'id': a.id,
                'patient': f"{patient.first_name or ''} {patient.last_name or ''}".strip(),
                'patient_id': patient.id,
                'risk': round(a.overall_risk or 0, 1),
                'date': _get_relative_time(a.created_at),
            })

    return jsonify({
        'staff': {
            'name': f"{staff_user.first_name or ''} {staff_user.last_name or ''}".strip(),
            'role': staff_user.role,
            'hospital': staff_user.hospital.name if staff_user.hospital else 'MediHealth Predict',
        },
        'stats': {
            'totalPatients': total_patients,
            'highRiskCount': len(high_risk),
            'moderateRiskCount': len(moderate_risk),
            'lowRiskCount': len(low_risk),
            'averageRisk': round(avg_risk, 1),
            'assessmentsThisWeek': assessments_this_week,
            'totalAssessments': total_assessments,
            'pendingReviews': Assessment.query.filter_by(is_reviewed=False).count(),
        },
        'highRiskPatients': high_risk_patients,
        'trendData': trend_data,
        'recentAssessments': recent_list,
    }), 200


@admin_bp.route('/admin/staff/patients', methods=['GET'])
@jwt_required()
def staff_patients_list():
    user_id = get_jwt_identity()
    staff_user, error = check_staff_or_admin(user_id)
    if error:
        return error

    search = request.args.get('search', '').strip().lower()
    risk_filter = request.args.get('risk', '').strip().upper()
    query = User.query.filter_by(role=Roles.PATIENT)

    if search:
        search_term = f'%{search}%'
        query = query.filter(
            or_(
                User.email.ilike(search_term),
                User.first_name.ilike(search_term),
                User.last_name.ilike(search_term),
            )
        )

    all_patients = query.order_by(desc(User.created_at)).all()
    result = []
    for patient in all_patients:
        latest = (
            Assessment.query
            .filter_by(user_id=patient.id)
            .order_by(desc(Assessment.created_at))
            .first()
        )
        count = Assessment.query.filter_by(user_id=patient.id).count()
        latest_risk = latest.overall_risk if latest else None
        risk_category = _calc_risk_category(latest_risk)

        if risk_filter and risk_filter in ('HIGH', 'MODERATE', 'LOW'):
            if risk_category != risk_filter:
                continue

        age = None
        if patient.dob:
            try:
                dob = datetime.strptime(patient.dob, '%Y-%m-%d')
                age = (datetime.utcnow() - dob).days // 365
            except (ValueError, TypeError):
                pass

        result.append({
            'id': patient.id,
            'name': f"{patient.first_name or ''} {patient.last_name or ''}".strip() or 'Unknown',
            'email': patient.email,
            'age': age,
            'assessmentCount': count,
            'latestRisk': round(latest_risk, 1) if latest_risk is not None else None,
            'riskCategory': risk_category,
            'lastAssessed': _get_relative_time(latest.created_at) if latest else 'Never',
        })

    return jsonify({'patients': result, 'total': len(result)}), 200


@admin_bp.route('/admin/staff/patients/<int:patient_id>', methods=['GET'])
@jwt_required()
def staff_patient_detail(patient_id):
    user_id = get_jwt_identity()
    staff_user, error = check_staff_or_admin(user_id)
    if error:
        return error

    patient = User.query.filter_by(id=patient_id, role=Roles.PATIENT).first()
    if not patient:
        return jsonify({'error': 'Patient not found'}), 404

    assessments = (
        Assessment.query
        .filter_by(user_id=patient.id)
        .order_by(desc(Assessment.created_at))
        .all()
    )

    age = None
    if patient.dob:
        try:
            dob = datetime.strptime(patient.dob, '%Y-%m-%d')
            age = (datetime.utcnow() - dob).days // 365
        except (ValueError, TypeError):
            pass

    from models_db import ClinicalNote
    notes = (
        ClinicalNote.query
        .filter_by(patient_id=patient.id)
        .order_by(desc(ClinicalNote.created_at))
        .all()
    )

    return jsonify({
        'patient': {
            'id': patient.id,
            'name': f"{patient.first_name or ''} {patient.last_name or ''}".strip(),
            'email': patient.email,
            'phone': patient.phone or '—',
            'age': age,
            'gender': patient.gender or '—',
            'joined': patient.created_at.strftime('%b %d, %Y') if patient.created_at else '—',
            'total_assessments': len(assessments),
        },
        'assessments': [
            {
                'id': a.id,
                'date': a.created_at.strftime('%b %d, %Y') if a.created_at else '—',
                'overall': round(a.overall_risk or 0, 1),
                'diabetes': round(a.diabetes_risk or 0, 1),
                'heart': round(a.heart_risk or 0, 1),
                'kidney': round(a.kidney_risk or 0, 1),
                'bmi': a.bmi,
                'glucose': a.glucose,
                'bp': a.blood_pressure,
                'creatinine': a.creatinine,
            }
            for a in assessments
        ],
        'notes': [n.to_dict() for n in notes],
    }), 200


@admin_bp.route('/admin/staff/patients/<int:patient_id>/notes', methods=['POST'])
@jwt_required()
def staff_add_note(patient_id):
    user_id = get_jwt_identity()
    staff_user, error = check_staff_or_admin(user_id)
    if error:
        return error

    patient = User.query.filter_by(id=patient_id, role=Roles.PATIENT).first()
    if not patient:
        return jsonify({'error': 'Patient not found'}), 404

    data = request.get_json()
    if not data:
        return jsonify({'error': 'Request body must be JSON'}), 400

    note_text = (data.get('note_text') or '').strip()
    if not note_text:
        return jsonify({'error': 'Note text is required'}), 400
    if len(note_text) > 5000:
        return jsonify({'error': 'Note too long (max 5000 characters)'}), 400

    from models_db import ClinicalNote
    note = ClinicalNote(
        patient_id=patient.id,
        author_id=int(user_id),
        note_text=note_text,
    )
    db.session.add(note)
    db.session.commit()

    return jsonify({'message': 'Note added successfully', 'note': note.to_dict()}), 201


@admin_bp.route('/admin/staff/patients', methods=['POST'])
@jwt_required()
def staff_create_patient():
    import secrets
    user_id = get_jwt_identity()
    staff_user, error = check_staff_or_admin(user_id)
    if error:
        return error

    data = request.get_json()
    if not data:
        return jsonify({'error': 'Request body must be JSON'}), 400

    first_name = (data.get('first_name') or '').strip()
    last_name = (data.get('last_name') or '').strip()
    email = (data.get('email') or '').strip().lower()

    if not first_name or not last_name:
        return jsonify({'error': 'First and last name are required'}), 400
    if not email or '@' not in email:
        return jsonify({'error': 'Valid email is required'}), 400

    existing = User.query.filter_by(email=email).first()
    if existing:
        return jsonify({
            'error': 'A user with this email already exists',
            'existing_patient_id': existing.id if existing.role == Roles.PATIENT else None,
        }), 400

    random_password = secrets.token_urlsafe(16)
    patient = User(
        email=email,
        first_name=first_name,
        last_name=last_name,
        dob=data.get('dob'),
        gender=data.get('gender'),
        country=data.get('country', 'Sri Lanka'),
        phone=data.get('phone'),
        role=Roles.PATIENT,
        verification_status=VerificationStatus.VERIFIED,
        is_active=True,
    )
    patient.set_password(random_password)
    db.session.add(patient)
    db.session.commit()

    return jsonify({
        'message': 'Patient created successfully',
        'patient': {
            'id': patient.id,
            'name': f"{patient.first_name} {patient.last_name}",
            'email': patient.email,
            'phone': patient.phone,
            'dob': patient.dob,
            'gender': patient.gender,
        }
    }), 201


@admin_bp.route('/admin/staff/patients/<int:patient_id>', methods=['PUT'])
@jwt_required()
def staff_update_patient(patient_id):
    user_id = get_jwt_identity()
    staff_user, error = check_staff_or_admin(user_id)
    if error:
        return error

    patient = User.query.filter_by(id=patient_id, role=Roles.PATIENT).first()
    if not patient:
        return jsonify({'error': 'Patient not found'}), 404

    data = request.get_json()
    if not data:
        return jsonify({'error': 'Request body must be JSON'}), 400

    if 'first_name' in data:
        new_first = (data['first_name'] or '').strip()
        if len(new_first) < 2:
            return jsonify({'error': 'First name must be at least 2 characters'}), 400
        patient.first_name = new_first

    if 'last_name' in data:
        new_last = (data['last_name'] or '').strip()
        if len(new_last) < 2:
            return jsonify({'error': 'Last name must be at least 2 characters'}), 400
        patient.last_name = new_last

    if 'email' in data:
        new_email = (data['email'] or '').strip().lower()
        if '@' not in new_email:
            return jsonify({'error': 'Invalid email format'}), 400
        existing = User.query.filter(
            User.email == new_email, User.id != patient.id
        ).first()
        if existing:
            return jsonify({'error': 'Email already in use'}), 400
        patient.email = new_email

    if 'phone' in data:
        patient.phone = (data['phone'] or '').strip() or None
    if 'dob' in data:
        patient.dob = data['dob'] or None
    if 'gender' in data:
        patient.gender = data['gender'] or None
    if 'country' in data:
        patient.country = (data['country'] or '').strip() or None

    db.session.commit()

    age = None
    if patient.dob:
        try:
            dob = datetime.strptime(patient.dob, '%Y-%m-%d')
            age = (datetime.utcnow() - dob).days // 365
        except (ValueError, TypeError):
            pass

    return jsonify({
        'message': 'Patient updated successfully',
        'patient': {
            'id': patient.id,
            'name': f"{patient.first_name} {patient.last_name}",
            'email': patient.email,
            'phone': patient.phone,
            'dob': patient.dob,
            'gender': patient.gender,
            'age': age,
        }
    }), 200


# ============================================================
# PDF EXPORT
# ============================================================

@admin_bp.route('/admin/staff/patients/<int:patient_id>/export-pdf', methods=['GET'])
@jwt_required()
def export_patient_pdf(patient_id):
    user_id = int(get_jwt_identity())
    user = User.query.get(user_id)
    if not user or not (user.is_healthcare_staff() or user.is_admin()):
        return jsonify({'error': 'Forbidden'}), 403
    if not user.is_verified():
        return jsonify({'error': 'Account not verified'}), 403

    patient = User.query.filter_by(id=patient_id, role='patient').first()
    if not patient:
        return jsonify({'error': 'Patient not found'}), 404

    from models_db import ClinicalNote, Hospital
    from services.pdf_export import generate_clinical_patient_report
    from flask import send_file

    assessments = (Assessment.query
                   .filter_by(user_id=patient_id)
                   .order_by(Assessment.created_at.desc())
                   .all())
    notes = (ClinicalNote.query
             .filter_by(patient_id=patient_id)
             .order_by(ClinicalNote.created_at.desc())
             .all())

    hospital_name = None
    if user.hospital_id:
        h = Hospital.query.get(user.hospital_id)
        hospital_name = h.name if h else None

    doctor_name = f'{user.first_name} {user.last_name}'.strip() or user.email
    pdf = generate_clinical_patient_report(
        patient, assessments, notes, doctor_name, hospital_name)
    filename = f'patient_{patient.id}_{patient.last_name}_{datetime.now().strftime("%Y%m%d")}.pdf'
    return send_file(pdf, mimetype='application/pdf',
                     as_attachment=True, download_name=filename)


@admin_bp.route('/admin/staff/patients/export-all-pdf', methods=['GET'])
@jwt_required()
def export_all_patients_pdf():
    user_id = int(get_jwt_identity())
    user = User.query.get(user_id)
    if not user or not (user.is_healthcare_staff() or user.is_admin()):
        return jsonify({'error': 'Forbidden'}), 403
    if not user.is_verified():
        return jsonify({'error': 'Account not verified'}), 403

    from services.pdf_export import generate_all_patients_summary
    from flask import send_file

    patients = User.query.filter_by(role='patient', is_active=True).all()
    patients_data = []
    for p in patients:
        latest = (Assessment.query
                  .filter_by(user_id=p.id)
                  .order_by(Assessment.created_at.desc())
                  .first())
        count = Assessment.query.filter_by(user_id=p.id).count()
        patients_data.append({
            'id': p.id,
            'name': f'{p.first_name or ""} {p.last_name or ""}'.strip() or '—',
            'email': p.email,
            'total_assessments': count,
            'latest_overall': latest.overall_risk if latest else None,
            'last_visit': latest.created_at.strftime('%Y-%m-%d') if (latest and latest.created_at) else '—',
        })

    patients_data.sort(key=lambda x: (-(x.get('latest_overall') or 0), x.get('name', '')))
    doctor_name = f'{user.first_name} {user.last_name}'.strip() or user.email
    pdf = generate_all_patients_summary(patients_data, doctor_name)
    filename = f'all_patients_summary_{datetime.now().strftime("%Y%m%d")}.pdf'
    return send_file(pdf, mimetype='application/pdf',
                     as_attachment=True, download_name=filename)