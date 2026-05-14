from datetime import datetime
from flask import Blueprint, request, jsonify
from flask_jwt_extended import (
    create_access_token,
    jwt_required,
    get_jwt_identity,
)
from models_db import db, User, Roles, VerificationStatus
from routes.decorators import log_user_action
from datetime import datetime
from flask import send_file  # if not already

auth_bp = Blueprint('auth', __name__)


# ============================================================
# REGISTER
# ============================================================

@auth_bp.route('/register', methods=['POST'])
def register():
    """Register a new user. Patients are auto-verified, staff need approval."""
    data = request.get_json()

    if not data:
        return jsonify({'error': 'Request body must be JSON'}), 400

    email = data.get('email', '').strip().lower()
    password = data.get('password', '')
    first_name = data.get('first_name', '').strip()
    last_name = data.get('last_name', '').strip()

    if not email or '@' not in email:
        return jsonify({'error': 'Valid email is required'}), 400
    if len(password) < 8:
        return jsonify({'error': 'Password must be at least 8 characters'}), 400
    if not first_name or not last_name:
        return jsonify({'error': 'First and last name required'}), 400

    if User.query.filter_by(email=email).first():
        return jsonify({'error': 'Email already registered'}), 400

    role = data.get('role', Roles.PATIENT).lower()
    if role not in Roles.ALL:
        return jsonify({
            'error': 'Invalid role',
            'valid_roles': Roles.ALL,
        }), 400

    if role in Roles.HEALTHCARE_STAFF + Roles.ADMINS:
        verification_status = VerificationStatus.PENDING
        license_number = data.get('license_number')
        if not license_number:
            return jsonify({
                'error': 'License number required for healthcare staff'
            }), 400
    else:
        verification_status = VerificationStatus.VERIFIED

    user = User(
        email=email,
        first_name=first_name,
        last_name=last_name,
        dob=data.get('dob'),
        gender=data.get('gender'),
        country=data.get('country', 'Sri Lanka'),
        phone=data.get('phone'),
        role=role,
        verification_status=verification_status,
        license_number=data.get('license_number'),
        specialization=data.get('specialization'),
        department=data.get('department'),
        years_of_experience=data.get('years_of_experience'),
        hospital_id=data.get('hospital_id'),
    )
    user.set_password(password)

    db.session.add(user)
    db.session.commit()

    log_user_action(
        user_id=user.id,
        action='register',
        details=f'Role: {role}, Status: {verification_status}',
        status='success',
    )

    if user.is_verified():
        access_token = create_access_token(identity=str(user.id))
        return jsonify({
            'message': 'Registration successful',
            'token': access_token,
            'user': user.to_dict(),
        }), 201
    else:
        return jsonify({
            'message': 'Registration successful. Your account is pending verification.',
            'user': user.to_dict(),
            'next_steps': 'A hospital admin will review your credentials.',
        }), 201


# ============================================================
# LOGIN
# ============================================================

@auth_bp.route('/login', methods=['POST'])
def login():
    """Authenticate user and return JWT token."""
    data = request.get_json()

    if not data:
        return jsonify({'error': 'Request body must be JSON'}), 400

    email = data.get('email', '').strip().lower()
    password = data.get('password', '')

    if not email or not password:
        return jsonify({'error': 'Email and password required'}), 400

    user = User.query.filter_by(email=email).first()

    if not user or not user.check_password(password):
        log_user_action(
            user_id=None,
            action='login_failed',
            details=f'Failed login attempt for: {email}',
            status='failure',
        )
        return jsonify({'error': 'Invalid email or password'}), 401

    # Block staff with pending or rejected verification
    if user.role in Roles.HEALTHCARE_STAFF + Roles.ADMINS and not user.is_verified():
        status_messages = {
            'pending': 'Your account is pending verification by a hospital admin. You will be notified by email once approved.',
            'rejected': f'Your account application was rejected. Reason: {user.rejection_reason or "Contact administrator for details."}',
            'suspended': 'Your account has been suspended. Please contact your administrator.',
        }
        message = status_messages.get(
            user.verification_status,
            'Your account is not yet verified.'
        )

        log_user_action(
            user_id=user.id,
            action='login_blocked_unverified',
            details=f'Login blocked — status: {user.verification_status}',
            status='failure',
        )
        return jsonify({
            'error': message,
            'verification_status': user.verification_status,
        }), 403

    user.last_login = datetime.utcnow()
    db.session.commit()

    log_user_action(
        user_id=user.id,
        action='login',
        details='Successful login',
        status='success',
    )

    access_token = create_access_token(identity=str(user.id))

    return jsonify({
        'message': 'Login successful',
        'token': access_token,
        'user': user.to_dict(),
    }), 200


# ============================================================
# GET CURRENT USER (with role-specific stats)
# ============================================================

@auth_bp.route('/me', methods=['GET'])
@jwt_required()
def get_current_user():
    """Get the currently authenticated user's info + role-specific stats."""
    from models_db import Assessment, Hospital

    user_id = get_jwt_identity()
    user = User.query.get(user_id)

    if not user:
        return jsonify({'error': 'User not found'}), 404

    # Get hospital name if applicable
    hospital_name = None
    if getattr(user, 'hospital_id', None):
        try:
            hospital = Hospital.query.get(user.hospital_id)
            if hospital:
                hospital_name = hospital.name
        except Exception as e:
            print(f"⚠️ Hospital lookup error: {e}")

    # ============================================================
    # ROLE-SPECIFIC STATS
    # ============================================================
    stats = {}

    if user.role == Roles.PATIENT:
        # ─── PATIENT: their own assessments ───
        own_assessments = Assessment.query.filter_by(user_id=user.id).all()
        if own_assessments:
            risks = [a.overall_risk or 0 for a in own_assessments]
            latest = max(
                own_assessments,
                key=lambda a: a.created_at or datetime.min,
            )
            stats = {
                'total_assessments': len(own_assessments),
                'average_risk': round(sum(risks) / len(risks), 1),
                'latest_risk': round(latest.overall_risk or 0, 1),
            }
        else:
            stats = {
                'total_assessments': 0,
                'average_risk': 0,
                'latest_risk': None,
            }

    elif user.role in Roles.HEALTHCARE_STAFF:
        # ─── STAFF: assessments they performed for patients ───
        try:
            from models_db import ClinicalNote
            assessments_performed = Assessment.query.filter_by(
                assessed_by_id=user.id
            ).all()
            unique_patients = set(a.user_id for a in assessments_performed)
            notes_written = ClinicalNote.query.filter_by(author_id=user.id).count()
        except Exception as e:
            print(f"⚠️ Staff stats error: {e}")
            assessments_performed = []
            unique_patients = set()
            notes_written = 0

        stats = {
            'assessments_performed': len(assessments_performed),
            'patients_assessed': len(unique_patients),
            'notes_written': notes_written,
        }

    elif user.role in Roles.ADMINS:
        # ─── ADMIN: hospital or system-wide stats ───
        try:
            if user.role == Roles.SUPER_ADMIN:
                # Super admin: system-wide
                total_users = User.query.count()
                total_patients = User.query.filter_by(role=Roles.PATIENT).count()
                pending = User.query.filter_by(
                    verification_status=VerificationStatus.PENDING
                ).count()
                total_assessments = Assessment.query.count()
            else:
                # Hospital admin: their hospital only
                total_users = User.query.filter_by(
                    hospital_id=user.hospital_id
                ).count() if user.hospital_id else 0
                total_patients = User.query.filter_by(role=Roles.PATIENT).count()
                pending = User.query.filter_by(
                    verification_status=VerificationStatus.PENDING,
                    hospital_id=user.hospital_id
                ).count() if user.hospital_id else 0
                total_assessments = Assessment.query.count()
        except Exception as e:
            print(f"⚠️ Admin stats error: {e}")
            total_users = 0
            total_patients = 0
            pending = 0
            total_assessments = 0

        stats = {
            'users_managed': total_users,
            'total_patients': total_patients,
            'pending_reviews': pending,
            'total_assessments': total_assessments,
        }

    return jsonify({
        'user': user.to_dict(include_sensitive=True),
        'hospital_name': hospital_name,
        'stats': stats,
    }), 200


# ============================================================
# UPDATE CURRENT USER PROFILE
# ============================================================

@auth_bp.route('/me', methods=['PUT'])
@jwt_required()
def update_current_user():
    """Update current user's profile (name, email, phone, etc.)."""
    user_id = get_jwt_identity()
    user = User.query.get(user_id)

    if not user:
        return jsonify({'error': 'User not found'}), 404

    data = request.get_json()
    if not data:
        return jsonify({'error': 'Request body must be JSON'}), 400

    # ─── Update first name ───
    if 'first_name' in data:
        new_first = (data['first_name'] or '').strip()
        if len(new_first) < 2:
            return jsonify({'error': 'First name must be at least 2 characters'}), 400
        user.first_name = new_first

    # ─── Update last name ───
    if 'last_name' in data:
        new_last = (data['last_name'] or '').strip()
        if len(new_last) < 2:
            return jsonify({'error': 'Last name must be at least 2 characters'}), 400
        user.last_name = new_last

    # ─── Update email (check uniqueness) ───
    if 'email' in data:
        new_email = (data['email'] or '').strip().lower()
        if '@' not in new_email or '.' not in new_email:
            return jsonify({'error': 'Invalid email format'}), 400

        existing = User.query.filter(
            User.email == new_email,
            User.id != user.id
        ).first()
        if existing:
            return jsonify({'error': 'Email already in use by another account'}), 400
        user.email = new_email

    # ─── Update optional fields ───
    if 'phone' in data:
        user.phone = (data['phone'] or '').strip() or None

    if 'country' in data:
        user.country = (data['country'] or '').strip() or None

    if 'gender' in data:
        user.gender = data['gender'] or None

    if 'dob' in data:
        user.dob = data['dob'] or None

    db.session.commit()

    log_user_action(
        user_id=user.id,
        action='profile_updated',
        details='User profile information updated',
        status='success',
    )

    return jsonify({
        'message': 'Profile updated successfully',
        'user': user.to_dict(include_sensitive=True),
    }), 200


# ============================================================
# CHANGE PASSWORD
# ============================================================

@auth_bp.route('/change-password', methods=['POST'])
@jwt_required()
def change_password():
    """Change current user's password."""
    user_id = get_jwt_identity()
    user = User.query.get(user_id)

    if not user:
        return jsonify({'error': 'User not found'}), 404

    data = request.get_json()
    if not data:
        return jsonify({'error': 'Request body must be JSON'}), 400

    current_password = data.get('current_password', '')
    new_password = data.get('new_password', '')

    if not current_password or not new_password:
        return jsonify({'error': 'Current and new password required'}), 400

    if not user.check_password(current_password):
        log_user_action(
            user_id=user.id,
            action='password_change_failed',
            details='Wrong current password',
            status='failure',
        )
        return jsonify({'error': 'Current password is incorrect'}), 401

    if len(new_password) < 8:
        return jsonify({'error': 'New password must be at least 8 characters'}), 400

    user.set_password(new_password)
    db.session.commit()

    log_user_action(
        user_id=user.id,
        action='password_changed',
        details='Password updated successfully',
        status='success',
    )

    return jsonify({'message': 'Password changed successfully'}), 200

# ============================================================
# SETTINGS + DATA EXPORT (added)
# ============================================================

@auth_bp.route('/settings', methods=['GET'])
@jwt_required()
def get_settings():
    """Get current user settings."""
    user_id = int(get_jwt_identity())
    user = User.query.get(user_id)
    if not user:
        return jsonify({'error': 'User not found'}), 404

    # Defaults
    defaults = {
        'notify_email': True,
        'notify_monthly': True,
        'notify_chatbot_tips': True,
    }
    current = user.settings or {}
    merged = {**defaults, **current}
    return jsonify({'settings': merged}), 200


@auth_bp.route('/settings', methods=['PUT'])
@jwt_required()
def update_settings():
    """Update user settings."""
    user_id = int(get_jwt_identity())
    user = User.query.get(user_id)
    if not user:
        return jsonify({'error': 'User not found'}), 404

    data = request.get_json() or {}
    allowed = ['notify_email', 'notify_monthly', 'notify_chatbot_tips']
    new_settings = dict(user.settings or {})
    for key in allowed:
        if key in data:
            new_settings[key] = bool(data[key])

    user.settings = new_settings
    from sqlalchemy.orm.attributes import flag_modified
    flag_modified(user, 'settings')
    db.session.commit()

    return jsonify({'settings': new_settings, 'message': 'Settings updated'}), 200


@auth_bp.route('/download-data', methods=['GET'])
@jwt_required()
def download_data():
    """GDPR-style: download all my data as JSON."""
    user_id = int(get_jwt_identity())
    user = User.query.get(user_id)
    if not user:
        return jsonify({'error': 'User not found'}), 404

    from models_db import Assessment, ChatMessage
    assessments = Assessment.query.filter_by(user_id=user_id).all()
    messages = ChatMessage.query.filter_by(user_id=user_id).all()

    data = {
        'export_date': datetime.utcnow().isoformat(),
        'profile': user.to_dict(),
        'assessments': [a.to_dict() for a in assessments],
        'chat_messages_count': len(messages),
        'note': 'This is your complete personal data export from MediHealth Predict.',
    }
    return jsonify(data), 200


@auth_bp.route('/me', methods=['DELETE'])
@jwt_required()
def delete_account():
    """Soft-delete (deactivate) current account."""
    user_id = int(get_jwt_identity())
    user = User.query.get(user_id)
    if not user:
        return jsonify({'error': 'User not found'}), 404

    user.is_active = False
    db.session.commit()
    return jsonify({'message': 'Account deactivated'}), 200


@auth_bp.route('/export-my-report', methods=['GET'])
@jwt_required()
def export_my_report():
    """Patient downloads their own health report as PDF."""
    user_id = int(get_jwt_identity())
    user = User.query.get(user_id)
    if not user:
        return jsonify({'error': 'User not found'}), 404

    from models_db import Assessment
    from services.pdf_export import generate_patient_report

    assessments = (Assessment.query
                   .filter_by(user_id=user_id)
                   .order_by(Assessment.created_at.desc())
                   .all())

    pdf = generate_patient_report(user, assessments)
    filename = f'health_report_{user.first_name}_{user.last_name}_{datetime.now().strftime("%Y%m%d")}.pdf'
    return send_file(
        pdf, mimetype='application/pdf',
        as_attachment=True, download_name=filename
    )