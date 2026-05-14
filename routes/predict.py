import os
import json
import joblib
import traceback

import numpy as np
from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity

from models_db import db, Assessment, User

predict_bp = Blueprint('predict', __name__)


# ============================================================================
# MODEL LOADING (done once at startup)
# ============================================================================

ML_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'ml_models')


def load_model_bundle(name):
    bundle = {
        'model': joblib.load(os.path.join(ML_DIR, f'{name}_model.pkl')),
        'scaler': joblib.load(os.path.join(ML_DIR, f'{name}_scaler.pkl')),
        'features': joblib.load(os.path.join(ML_DIR, f'{name}_features.pkl')),
    }
    selector_path = os.path.join(ML_DIR, f'{name}_selector.pkl')
    if os.path.exists(selector_path):
        bundle['selector'] = joblib.load(selector_path)
    else:
        bundle['selector'] = None
    return bundle


print("🤖 Loading ML models...")
DIABETES = HEART = KIDNEY = None
try:
    DIABETES = load_model_bundle('diabetes')
    HEART = load_model_bundle('heart')
    KIDNEY = load_model_bundle('kidney')
    print("✅ All ML models loaded successfully!")
    print(f"   Diabetes: {type(DIABETES['model']).__name__}")
    print(f"   Heart:    {type(HEART['model']).__name__}")
    print(f"   Kidney:   {type(KIDNEY['model']).__name__}")
except Exception as e:
    print(f"❌ Failed to load ML models: {e}")


# ============================================================================
# FEATURE NAME CLEANING
# ============================================================================

def clean_feature_name(raw_name):
    name_map = {
        'hemo': 'Hemoglobin', 'sc': 'Serum Creatinine', 'sg': 'Specific Gravity',
        'al': 'Albumin', 'bu': 'Blood Urea', 'sod': 'Sodium', 'pot': 'Potassium',
        'pcv': 'Packed Cell Volume', 'wc': 'White Blood Cells',
        'rc': 'Red Blood Cells', 'rbc': 'Red Blood Cells', 'pc': 'Pus Cells',
        'pcc': 'Pus Cell Clumps', 'ba': 'Bacteria', 'bgr': 'Blood Glucose',
        'bp': 'Blood Pressure', 'su': 'Sugar', 'htn': 'Hypertension',
        'dm': 'Diabetes Mellitus', 'cad': 'Coronary Artery Disease',
        'appet': 'Appetite', 'pe': 'Pedal Edema', 'ane': 'Anemia',
        'cp': 'Chest Pain Type', 'thalach': 'Max Heart Rate',
        'thal': 'Thalassemia', 'ca': 'Major Vessels',
        'oldpeak': 'ST Depression', 'exang': 'Exercise Angina',
        'fbs': 'Fasting Blood Sugar', 'restecg': 'Resting ECG',
        'chol': 'Cholesterol', 'trestbps': 'Resting BP', 'slope': 'ST Slope',
        'hba1c': 'HbA1C', 'maxheartrate': 'Max Heart Rate',
        'bloodpressure': 'Blood Pressure',
    }
    lower_name = raw_name.lower().strip()
    if lower_name in name_map:
        return name_map[lower_name]
    cleaned = raw_name.replace('_', ' ').title()
    if len(cleaned) > 22:
        cleaned = cleaned[:22] + '...'
    return cleaned


# ============================================================================
# CLINICAL FEATURE DERIVATION
# ============================================================================

def derive_missing_features(user_data):
    data = dict(user_data)

    def _num(key, default):
        v = data.get(key)
        try:
            return float(v) if v not in (None, '') else default
        except (TypeError, ValueError):
            return default

    glucose = _num('glucose', 100.0)
    cholesterol = _num('cholesterol', 200.0)
    bmi = _num('bmi', 25.0)
    age = _num('age', 45.0)
    bp = _num('blood_pressure', 120.0)
    insulin = _num('insulin', 80.0)
    hb = _num('haemoglobin', 14.0)
    creatinine = _num('creatinine', 1.0)
    gender_male = str(data.get('gender', 'Male')).lower() in ('male', 'm', '1')

    data.setdefault('hba1c', round((glucose + 46.7) / 28.7, 2))
    data.setdefault('glucose_postprandial', round(glucose * 1.3, 1))
    data.setdefault('glucose_fasting', glucose)
    data.setdefault('ldl_cholesterol', round(cholesterol * 0.65, 1))
    data.setdefault('cholesterol_total', cholesterol)
    base_whr = 0.90 if gender_male else 0.80
    bmi_excess = max(0.0, bmi - 22.0)
    data.setdefault('waist_to_hip_ratio', round(base_whr + bmi_excess * 0.01, 2))
    data.setdefault('family_history_diabetes', 0)

    activity_to_min = {
        'sedentary': 30, 'lightly active': 90,
        'moderately active': 150, 'very active': 300, 'extra active': 450,
    }
    if data.get('physical_activity_minutes_per_week') is None:
        label = str(data.get('activity', '')).strip().lower()
        data['physical_activity_minutes_per_week'] = activity_to_min.get(label, 90)

    data.setdefault('systolic_bp', bp)
    data.setdefault('insulin_level', insulin)

    data.setdefault('sex', 1 if gender_male else 0)
    data.setdefault('trestbps', bp)
    data.setdefault('chol', cholesterol)
    data.setdefault('thalach', max(60.0, 220.0 - age))
    data.setdefault('cp', 0)
    data.setdefault('exang', 0)
    data.setdefault('oldpeak', 0.0)
    data.setdefault('slope', 1)
    data.setdefault('ca', 0)
    data.setdefault('thal', 2)
    data.setdefault('fbs', 1 if glucose > 120 else 0)
    data.setdefault('restecg', 0)

    blood_urea = _num('blood_urea', 30.0)
    albumin_urine = _num('albumin_urine', 0)

    data.setdefault('Age of the patient', age)
    data.setdefault('Blood pressure (mm/Hg)', bp)
    data.setdefault('Specific gravity of urine', 1.020)
    data.setdefault('Albumin in urine', albumin_urine)
    data.setdefault('Sugar in urine', 0)
    data.setdefault('Red blood cells in urine', 0)
    data.setdefault('Pus cells in urine', 0)
    data.setdefault('Pus cell clumps in urine', 0)
    data.setdefault('Bacteria in urine', 0)
    data.setdefault('Random blood glucose level (mg/dl)', glucose)
    data.setdefault('Blood urea (mg/dl)', blood_urea)
    data.setdefault('Serum creatinine (mg/dl)', creatinine)
    data.setdefault('Sodium level (mEq/L)', 140.0)
    data.setdefault('Potassium level (mEq/L)', 4.5)
    data.setdefault('Hemoglobin level (gms)', hb)
    data.setdefault('Packed cell volume (%)', round(hb * 3.0, 1))
    data.setdefault('White blood cell count (cells/cumm)', 7500)
    data.setdefault('Red blood cell count (millions/cumm)', 4.7)
    data.setdefault('Hypertension (yes/no)', 1 if bp >= 140 else 0)
    data.setdefault('Diabetes mellitus (yes/no)', 1 if glucose >= 126 else 0)
    data.setdefault('Coronary artery disease (yes/no)', 0)
    data.setdefault('Appetite (good/poor)', 1)
    data.setdefault('Pedal edema (yes/no)', 0)
    data.setdefault('Anemia (yes/no)',
                    1 if (gender_male and hb < 13.5) or
                         (not gender_male and hb < 12.0) else 0)

    return data


# ============================================================================
# FEATURE VECTOR BUILDING
# ============================================================================

def build_feature_vector(user_data, feature_names):
    mapping = {
        'age': ['age', 'Age', 'Age of the patient'],
        'gender': ['gender', 'Gender', 'sex', 'Sex'],
        'bmi': ['bmi', 'BMI', 'Body Mass Index (BMI)'],
        'glucose': [
            'glucose', 'Glucose', 'glucose_fasting',
            'Random blood glucose level (mg/dl)', 'bgr',
        ],
        'blood_pressure': [
            'BloodPressure', 'blood_pressure',
            'Blood pressure (mm/Hg)', 'systolic_bp', 'trestbps', 'bp',
        ],
        'cholesterol': [
            'cholesterol', 'Cholesterol', 'cholesterol_total',
            'chol', 'Cholesterol level',
        ],
        'insulin': ['insulin', 'Insulin', 'insulin_level'],
        'haemoglobin': [
            'haemoglobin', 'Hemoglobin', 'Haemoglobin',
            'hemo', 'Hemoglobin level (gms)',
        ],
        'creatinine': [
            'creatinine', 'Creatinine',
            'sc', 'Serum creatinine (mg/dl)',
        ],
        'blood_urea': [
            'blood_urea', 'Blood Urea', 'bu', 'Blood urea (mg/dl)',
        ],
        'albumin_urine': [
            'albumin_urine', 'Albumin in urine', 'al', 'Albumin',
        ],
        'smoking': ['smoking', 'smoking_status', 'Smoking status'],
        'activity': [
            'activity', 'physical_activity_minutes_per_week',
            'Physical activity level',
        ],
        'pregnancies': ['Pregnancies', 'pregnancies'],
        'max_heart_rate': ['MaxHeartRate', 'max_heart_rate', 'thalach'],
    }

    vector = []
    for feature_name in feature_names:
        value = None
        for user_key, db_keys in mapping.items():
            if feature_name in db_keys:
                value = user_data.get(user_key)
                break

        if value is None or value == '':
            value = user_data.get(feature_name)

        if value is None or value == '':
            lower_name = feature_name.lower()
            for k, v in user_data.items():
                if isinstance(k, str) and k.lower() == lower_name:
                    value = v
                    break

        if value is None or value == '':
            if 'heart' in feature_name.lower() or 'thalach' in feature_name.lower():
                age = user_data.get('age', 45)
                value = 220 - age
            else:
                value = 0

        if isinstance(value, str):
            value = value.lower().strip()
            encoding = {
                'male': 1, 'female': 0,
                'never smoked': 0, 'former smoker': 1,
                'occasional': 2, 'current smoker': 3,
                'sedentary': 0, 'lightly active': 1,
                'moderately active': 2, 'very active': 3,
                'extra active': 4,
                'low': 0, 'moderate': 1, 'high': 2,
                'yes': 1, 'no': 0,
                'normal': 0, 'abnormal': 1,
                'good': 1, 'poor': 0,
                'present': 1, 'notpresent': 0, 'not present': 0,
            }
            value = encoding.get(value, 0)

        try:
            vector.append(float(value))
        except (ValueError, TypeError):
            vector.append(0.0)

    return np.array(vector).reshape(1, -1)


# ============================================================================
# FEATURE IMPORTANCE
# ============================================================================

def get_feature_importance(model, n_features):
    if hasattr(model, 'feature_importances_'):
        return model.feature_importances_
    elif hasattr(model, 'coef_'):
        coef = model.coef_
        if coef.ndim > 1:
            return np.abs(coef[0])
        return np.abs(coef)
    else:
        return np.ones(n_features) / n_features


# ============================================================================
# SINGLE DISEASE PREDICTION
# ============================================================================

def predict_disease(model_data, user_data, disease_name=''):
    if model_data is None:
        return {'risk': 50.0, 'confidence': 50.0, 'features': []}

    X = build_feature_vector(user_data, model_data['features'])
    X_scaled = model_data['scaler'].transform(X)
    proba = model_data['model'].predict_proba(X_scaled)[0]

    if len(proba) == 2:
        risk_score = proba[1] * 100
    else:
        weights = np.linspace(0, 1, len(proba))
        risk_score = np.sum(proba * weights) * 100

    confidence = float(np.max(proba) * 100)

    feature_importance = get_feature_importance(
        model_data['model'], len(model_data['features'])
    )

    if feature_importance.max() > 0:
        normalized = feature_importance / feature_importance.max()
    else:
        normalized = feature_importance

    top_indices = np.argsort(normalized)[-3:][::-1]

    if risk_score >= 70:
        color = '#ff4f7b'
    elif risk_score >= 30:
        color = '#ffb938'
    else:
        color = '#4ade80'

    top_features = [
        {
            'name': clean_feature_name(model_data['features'][i]),
            'value': round(float(normalized[i]) * 100, 1),
            'color': color,
        }
        for i in top_indices
    ]

    return {
        'risk': round(float(risk_score), 1),
        'confidence': round(confidence, 1),
        'features': top_features,
    }


# ============================================================================
# UTILITIES
# ============================================================================

def get_status(risk):
    if risk < 30:
        return 'LOW'
    elif risk < 70:
        return 'MODERATE'
    else:
        return 'HIGH'


def get_color(risk):
    if risk >= 70:
        return '#ff4f7b'
    elif risk >= 30:
        return '#ffb938'
    else:
        return '#4ade80'


# ============================================================================
# PREDICTION ENDPOINT
# ============================================================================

@predict_bp.route('/predict', methods=['POST'])
@jwt_required()
def predict():
    # ─── 1. Authenticate ───
    user_id = get_jwt_identity()
    user = User.query.get(user_id)
    if not user:
        return jsonify({'error': 'User not found'}), 404

    # ─── 2. Validate Input ───
    data = request.get_json()
    if not data:
        return jsonify({'error': 'Request body must be JSON'}), 400

    required_fields = ['age', 'gender', 'bmi', 'glucose', 'blood_pressure']
    for field in required_fields:
        if data.get(field) is None:
            return jsonify({'error': f'{field} is required'}), 400

    # ─── 2b. Clinical Assessment ───
    STAFF_AND_ADMIN_ROLES = [
        'doctor', 'nurse', 'lab_technician',
        'hospital_admin', 'super_admin',
    ]
    patient_id = data.get('patient_id')
    target_user = user
    assessment_type = 'self'
    assessed_by_id = None

    if patient_id and user.role in STAFF_AND_ADMIN_ROLES:
        patient = User.query.filter_by(id=patient_id, role='patient').first()
        if not patient:
            return jsonify({'error': 'Selected patient not found'}), 404
        target_user = patient
        assessment_type = 'clinical'
        assessed_by_id = user.id
        print(f"🩺 Clinical assessment: {user.first_name} → patient #{patient.id}")

    # ─── 3. Run Predictions ───
    try:
        enriched_data = derive_missing_features(data)

        diabetes_result = predict_disease(DIABETES, enriched_data, 'diabetes')
        heart_result = predict_disease(HEART, enriched_data, 'heart')
        kidney_result = predict_disease(KIDNEY, enriched_data, 'kidney')

        overall_risk = round(
            (diabetes_result['risk'] +
             heart_result['risk'] +
             kidney_result['risk']) / 3,
            1
        )

        response = {
            'overall': overall_risk,
            'overall_status': get_status(overall_risk),
            'overall_color': get_color(overall_risk),
            'diabetes': {
                'score': diabetes_result['risk'],
                'confidence': diabetes_result['confidence'],
                'status': get_status(diabetes_result['risk']),
                'color': get_color(diabetes_result['risk']),
                'shap': diabetes_result['features'],
            },
            'heart': {
                'score': heart_result['risk'],
                'confidence': heart_result['confidence'],
                'status': get_status(heart_result['risk']),
                'color': get_color(heart_result['risk']),
                'shap': heart_result['features'],
            },
            'kidney': {
                'score': kidney_result['risk'],
                'confidence': kidney_result['confidence'],
                'status': get_status(kidney_result['risk']),
                'color': get_color(kidney_result['risk']),
                'shap': kidney_result['features'],
            },
        }

        # ─── 4. AI Recommendations ───
        recommendations = None
        try:
            from services.ai_recommendations import generate_recommendations
            recommendations = generate_recommendations(
                user_data=data,
                predictions={
                    'diabetes': diabetes_result['risk'],
                    'heart': heart_result['risk'],
                    'kidney': kidney_result['risk'],
                    'overall': overall_risk,
                }
            )
        except Exception as ai_error:
            print(f"⚠️  AI recommendations error: {ai_error}")

        # ─── 5. Save Assessment ───
        assessment = Assessment(
            user_id=target_user.id,
            assessed_by_id=assessed_by_id,
            assessment_type=assessment_type,
            age=data.get('age'),
            gender=data.get('gender'),
            bmi=data.get('bmi'),
            glucose=data.get('glucose'),
            blood_pressure=data.get('blood_pressure'),
            cholesterol=data.get('cholesterol'),
            insulin=data.get('insulin'),
            haemoglobin=data.get('haemoglobin'),
            creatinine=data.get('creatinine'),
            smoking=data.get('smoking'),
            activity=data.get('activity'),
            pregnancies=data.get('pregnancies', 0),
            diabetes_risk=diabetes_result['risk'],
            heart_risk=heart_result['risk'],
            kidney_risk=kidney_result['risk'],
            overall_risk=overall_risk,
            shap_values=json.dumps({
                'diabetes': diabetes_result['features'],
                'heart': heart_result['features'],
                'kidney': kidney_result['features'],
            }),
            recommendations=json.dumps(recommendations) if recommendations else None,
        )

        db.session.add(assessment)
        db.session.commit()

        # ─── 6. 🔔 Trigger Notifications ───
        try:
            from services.notification_service import notify_new_assessment, notify_high_risk
            notify_new_assessment(target_user, assessment)
            notify_high_risk(target_user, assessment)  # only fires if risk >= 70
        except Exception as notif_error:
            print(f"⚠️  Notification error: {notif_error}")

        response['assessment_id'] = assessment.id
        response['recommendations'] = recommendations

        return jsonify(response), 200

    except Exception as e:
        traceback.print_exc()
        return jsonify({'error': f'Prediction failed: {str(e)}'}), 500