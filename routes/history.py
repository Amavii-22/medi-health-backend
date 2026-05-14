import json
from datetime import datetime, timedelta
from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required, get_jwt_identity
from sqlalchemy import desc
from models_db import db, Assessment, User

history_bp = Blueprint('history', __name__)


# ============================================================
# GET /api/history — Full assessment history
# ============================================================

@history_bp.route('/history', methods=['GET'])
@jwt_required()
def get_history():
    """
    Get current user's complete assessment history.
    Optional query param: ?limit=10 (default 50)
    """
    user_id = get_jwt_identity()
    user = User.query.get(user_id)

    if not user:
        return jsonify({'error': 'User not found'}), 404

    limit = request.args.get('limit', default=50, type=int)
    limit = min(limit, 100)

    assessments = Assessment.query.filter_by(user_id=user.id)\
        .order_by(desc(Assessment.created_at))\
        .limit(limit)\
        .all()

    result = []
    for a in assessments:
        item = a.to_dict()

        # Parse SHAP values JSON
        if a.shap_values:
            try:
                item['shap_values'] = json.loads(a.shap_values)
            except (json.JSONDecodeError, TypeError):
                item['shap_values'] = {}
        else:
            item['shap_values'] = {}

        # Parse AI recommendations JSON
        if a.recommendations:
            try:
                item['recommendations'] = json.loads(a.recommendations)
            except (json.JSONDecodeError, TypeError):
                item['recommendations'] = None
        else:
            item['recommendations'] = None

        result.append(item)

    return jsonify({
        'assessments': result,
        'count': len(result),
        'user': {
            'id': user.id,
            'name': f"{user.first_name} {user.last_name}",
        }
    }), 200


# ============================================================
# GET /api/history/stats — Aggregated statistics
# ============================================================

@history_bp.route('/history/stats', methods=['GET'])
@jwt_required()
def get_stats():
    """Get aggregated statistics for the analytics dashboard."""
    user_id = get_jwt_identity()
    user = User.query.get(user_id)

    if not user:
        return jsonify({'error': 'User not found'}), 404

    all_assessments = Assessment.query.filter_by(user_id=user.id)\
        .order_by(desc(Assessment.created_at))\
        .all()

    if len(all_assessments) == 0:
        return jsonify({
            'message': 'No assessments yet',
            'has_data': False,
            'total_assessments': 0,
            'averages': {},
            'latest': None,
            'trend': [],
        }), 200

    total = len(all_assessments)

    avg_diabetes = sum(a.diabetes_risk or 0 for a in all_assessments) / total
    avg_heart = sum(a.heart_risk or 0 for a in all_assessments) / total
    avg_kidney = sum(a.kidney_risk or 0 for a in all_assessments) / total
    avg_overall = sum(a.overall_risk or 0 for a in all_assessments) / total

    latest = all_assessments[0]
    latest_dict = latest.to_dict()

    # Parse SHAP values JSON
    if latest.shap_values:
        try:
            latest_dict['shap_values'] = json.loads(latest.shap_values)
        except (json.JSONDecodeError, TypeError):
            latest_dict['shap_values'] = {}

    # Parse AI recommendations JSON
    if latest.recommendations:
        try:
            latest_dict['recommendations'] = json.loads(latest.recommendations)
        except (json.JSONDecodeError, TypeError):
            latest_dict['recommendations'] = None
    else:
        latest_dict['recommendations'] = None
    trend_assessments = all_assessments[:8]
    trend = []
    for a in reversed(trend_assessments):
        date = a.created_at if a.created_at else datetime.utcnow()
        trend.append({
            'month': date.strftime('%b'),
            'date': date.strftime('%Y-%m-%d'),
            'diabetes': round(a.diabetes_risk or 0),
            'heart': round(a.heart_risk or 0),
            'kidney': round(a.kidney_risk or 0),
            'overall': round(a.overall_risk or 0),
        })

    if total >= 2:
        oldest = all_assessments[-1]
        improvement = {
            'diabetes': round((oldest.diabetes_risk or 0) - (latest.diabetes_risk or 0), 1),
            'heart': round((oldest.heart_risk or 0) - (latest.heart_risk or 0), 1),
            'kidney': round((oldest.kidney_risk or 0) - (latest.kidney_risk or 0), 1),
            'overall': round((oldest.overall_risk or 0) - (latest.overall_risk or 0), 1),
        }
    else:
        improvement = {'diabetes': 0, 'heart': 0, 'kidney': 0, 'overall': 0}

    highest = {
        'diabetes': max((a.diabetes_risk or 0) for a in all_assessments),
        'heart': max((a.heart_risk or 0) for a in all_assessments),
        'kidney': max((a.kidney_risk or 0) for a in all_assessments),
        'overall': max((a.overall_risk or 0) for a in all_assessments),
    }

    thirty_days_ago = datetime.utcnow() - timedelta(days=30)
    recent_count = Assessment.query.filter(
        Assessment.user_id == user.id,
        Assessment.created_at >= thirty_days_ago
    ).count()

    return jsonify({
        'has_data': True,
        'total_assessments': total,
        'recent_30_days': recent_count,
        'averages': {
            'diabetes': round(avg_diabetes, 1),
            'heart': round(avg_heart, 1),
            'kidney': round(avg_kidney, 1),
            'overall': round(avg_overall, 1),
        },
        'latest': latest_dict,
        'highest': {
            'diabetes': round(highest['diabetes'], 1),
            'heart': round(highest['heart'], 1),
            'kidney': round(highest['kidney'], 1),
            'overall': round(highest['overall'], 1),
        },
        'improvement': improvement,
        'trend': trend,
        'first_assessment_date': all_assessments[-1].created_at.isoformat() if all_assessments[-1].created_at else None,
        'latest_assessment_date': latest.created_at.isoformat() if latest.created_at else None,
    }), 200


# ============================================================
# GET /api/history/<id> — Single assessment details
# ============================================================

@history_bp.route('/history/<int:assessment_id>', methods=['GET'])
@jwt_required()
def get_assessment(assessment_id):
    """Get details of a specific assessment."""
    user_id = get_jwt_identity()
    user = User.query.get(user_id)

    if not user:
        return jsonify({'error': 'User not found'}), 404

    assessment = Assessment.query.filter_by(
        id=assessment_id,
        user_id=user.id
    ).first()

    if not assessment:
        return jsonify({'error': 'Assessment not found'}), 404

    result = assessment.to_dict()

    # Parse SHAP values JSON
    if assessment.shap_values:
        try:
            result['shap_values'] = json.loads(assessment.shap_values)
        except (json.JSONDecodeError, TypeError):
            result['shap_values'] = {}

    # Parse AI recommendations JSON
    if assessment.recommendations:
        try:
            result['recommendations'] = json.loads(assessment.recommendations)
        except (json.JSONDecodeError, TypeError):
            result['recommendations'] = None
    else:
        result['recommendations'] = None

    return jsonify(result), 200


# ============================================================
# DELETE /api/history/<id> — Delete an assessment
# ============================================================

@history_bp.route('/history/<int:assessment_id>', methods=['DELETE'])
@jwt_required()
def delete_assessment(assessment_id):
    """Delete a specific assessment (must belong to current user)."""
    user_id = get_jwt_identity()
    user = User.query.get(user_id)

    if not user:
        return jsonify({'error': 'User not found'}), 404

    assessment = Assessment.query.filter_by(
        id=assessment_id,
        user_id=user.id
    ).first()

    if not assessment:
        return jsonify({'error': 'Assessment not found'}), 404

    db.session.delete(assessment)
    db.session.commit()

    return jsonify({
        'message': 'Assessment deleted successfully',
        'deleted_id': assessment_id,
    }), 200


# ============================================================
# DELETE /api/history — Delete ALL user's assessments
# ============================================================

@history_bp.route('/history', methods=['DELETE'])
@jwt_required()
def clear_history():
    """Delete all assessments for the current user (with confirmation)."""
    user_id = get_jwt_identity()
    user = User.query.get(user_id)

    if not user:
        return jsonify({'error': 'User not found'}), 404

    data = request.get_json() or {}
    if data.get('confirm') != 'DELETE_ALL':
        return jsonify({
            'error': 'To delete all assessments, send {"confirm": "DELETE_ALL"} in body'
        }), 400

    deleted_count = Assessment.query.filter_by(user_id=user.id).delete()
    db.session.commit()

    return jsonify({
        'message': f'Deleted {deleted_count} assessments',
        'deleted_count': deleted_count,
    }), 200