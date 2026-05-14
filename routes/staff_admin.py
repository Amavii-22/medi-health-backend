from datetime import datetime
from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required, get_jwt_identity
from models_db import db, User, Hospital, Roles, VerificationStatus
from routes.decorators import log_user_action

staff_admin_bp = Blueprint('staff_admin', __name__)


# ============================================================
# Helper — check admin permission
# ============================================================

def require_admin():
    """Return (user, error_response). Caller checks if error is None."""
    user_id = get_jwt_identity()
    user = User.query.get(user_id)

    if not user:
        return None, (jsonify({'error': 'User not found'}), 404)
    if not user.is_admin():
        return None, (jsonify({'error': 'Admin access required'}), 403)
    return user, None


# ============================================================
# GET /api/admin/pending-staff — list pending applications
# ============================================================

@staff_admin_bp.route('/admin/pending-staff', methods=['GET'])
@jwt_required()
def list_pending_staff():
    """List all staff awaiting verification."""
    admin, err = require_admin()
    if err:
        return err

    pending = (
        User.query
        .filter(User.role.in_(Roles.HEALTHCARE_STAFF + Roles.ADMINS))
        .filter_by(verification_status=VerificationStatus.PENDING)
        .order_by(User.created_at.desc())
        .all()
    )

    return jsonify({
        'staff': [u.to_dict(include_sensitive=True) for u in pending],
        'count': len(pending),
    }), 200


# ============================================================
# GET /api/admin/all-staff — list all staff
# ============================================================

@staff_admin_bp.route('/admin/all-staff', methods=['GET'])
@jwt_required()
def list_all_staff():
    """List all healthcare staff regardless of status."""
    admin, err = require_admin()
    if err:
        return err

    status_filter = request.args.get('status')

    query = User.query.filter(
        User.role.in_(Roles.HEALTHCARE_STAFF + Roles.ADMINS)
    )

    if status_filter and status_filter in [
        VerificationStatus.PENDING,
        VerificationStatus.VERIFIED,
        VerificationStatus.REJECTED,
        VerificationStatus.SUSPENDED,
    ]:
        query = query.filter_by(verification_status=status_filter)

    staff = query.order_by(User.created_at.desc()).all()

    return jsonify({
        'staff': [u.to_dict(include_sensitive=True) for u in staff],
        'count': len(staff),
    }), 200


# ============================================================
# POST /api/admin/verify-staff/<id> — approve staff
# ============================================================

@staff_admin_bp.route('/admin/verify-staff/<int:user_id>', methods=['POST'])
@jwt_required()
def verify_staff(user_id):
    """Approve a pending staff member."""
    admin, err = require_admin()
    if err:
        return err

    target = User.query.get(user_id)
    if not target:
        return jsonify({'error': 'User not found'}), 404

    if target.role not in Roles.HEALTHCARE_STAFF + Roles.ADMINS:
        return jsonify({'error': 'User is not a staff member'}), 400

    target.verification_status = VerificationStatus.VERIFIED
    target.verified_by = admin.id
    target.verified_at = datetime.utcnow()
    target.rejection_reason = None
    target.is_active = True
    db.session.commit()

    log_user_action(
        user_id=admin.id,
        action='staff_approved',
        target_user_id=target.id,
        details=f'Approved {target.role}: {target.email}',
        status='success',
    )

    return jsonify({
        'message': f'{target.first_name} {target.last_name} has been approved',
        'user': target.to_dict(include_sensitive=True),
    }), 200


# ============================================================
# POST /api/admin/reject-staff/<id> — reject with reason
# ============================================================

@staff_admin_bp.route('/admin/reject-staff/<int:user_id>', methods=['POST'])
@jwt_required()
def reject_staff(user_id):
    """Reject a staff member with reason."""
    admin, err = require_admin()
    if err:
        return err

    data = request.get_json() or {}
    reason = data.get('reason', '').strip()

    if not reason:
        return jsonify({'error': 'Rejection reason is required'}), 400

    target = User.query.get(user_id)
    if not target:
        return jsonify({'error': 'User not found'}), 404

    if target.role not in Roles.HEALTHCARE_STAFF + Roles.ADMINS:
        return jsonify({'error': 'User is not a staff member'}), 400

    target.verification_status = VerificationStatus.REJECTED
    target.verified_by = admin.id
    target.verified_at = datetime.utcnow()
    target.rejection_reason = reason
    db.session.commit()

    log_user_action(
        user_id=admin.id,
        action='staff_rejected',
        target_user_id=target.id,
        details=f'Rejected {target.email}: {reason}',
        status='success',
    )

    return jsonify({
        'message': f'{target.first_name} {target.last_name} has been rejected',
        'user': target.to_dict(include_sensitive=True),
    }), 200


# ============================================================
# GET /api/admin/staff-stats — overview counts
# ============================================================

@staff_admin_bp.route('/admin/staff-stats', methods=['GET'])
@jwt_required()
def staff_stats():
    """Counts of staff by status."""
    admin, err = require_admin()
    if err:
        return err

    base_q = User.query.filter(
        User.role.in_(Roles.HEALTHCARE_STAFF + Roles.ADMINS)
    )

    return jsonify({
        'pending': base_q.filter_by(verification_status=VerificationStatus.PENDING).count(),
        'verified': base_q.filter_by(verification_status=VerificationStatus.VERIFIED).count(),
        'rejected': base_q.filter_by(verification_status=VerificationStatus.REJECTED).count(),
        'total': base_q.count(),
    }), 200