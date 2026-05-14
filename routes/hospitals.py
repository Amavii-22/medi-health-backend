from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required, get_jwt_identity
from models_db import db, Hospital, User

hospitals_bp = Blueprint('hospitals', __name__)


# ============================================================
# GET /api/hospitals — Public list for registration dropdown
# ============================================================

@hospitals_bp.route('/hospitals', methods=['GET'])
def list_hospitals():
    """List all active hospitals (public — used by registration form)."""
    hospitals = (
        Hospital.query
        .filter_by(is_active=True)
        .order_by(Hospital.name)
        .all()
    )

    return jsonify({
        'hospitals': [
            {
                'id': h.id,
                'name': h.name,
                'city': h.city,
                'country': h.country,
            }
            for h in hospitals
        ],
        'count': len(hospitals),
    }), 200


# ============================================================
# POST /api/hospitals — Admin only (create new hospital)
# ============================================================

@hospitals_bp.route('/hospitals', methods=['POST'])
@jwt_required()
def create_hospital():
    """Create a new hospital. Only super_admin or hospital_admin can do this."""
    user_id = get_jwt_identity()
    user = User.query.get(user_id)

    if not user or not user.is_admin():
        return jsonify({'error': 'Admin access required'}), 403

    data = request.get_json()
    if not data:
        return jsonify({'error': 'Request body must be JSON'}), 400

    name = data.get('name', '').strip()
    reg_number = data.get('registration_number', '').strip()

    if not name or not reg_number:
        return jsonify({'error': 'Name and registration_number required'}), 400

    if Hospital.query.filter_by(registration_number=reg_number).first():
        return jsonify({'error': 'Hospital with this registration number already exists'}), 400

    hospital = Hospital(
        name=name,
        registration_number=reg_number,
        address=data.get('address'),
        city=data.get('city'),
        country=data.get('country', 'Sri Lanka'),
        phone=data.get('phone'),
        email=data.get('email'),
        license_number=data.get('license_number'),
    )

    db.session.add(hospital)
    db.session.commit()

    return jsonify({
        'message': 'Hospital created successfully',
        'hospital': hospital.to_dict(),
    }), 201