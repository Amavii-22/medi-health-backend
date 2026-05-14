from flask_sqlalchemy import SQLAlchemy
from datetime import datetime
import bcrypt

db = SQLAlchemy()


# ============================================================
# ROLE CONSTANTS (single source of truth)
# ============================================================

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


class VerificationStatus:
    PENDING = 'pending'
    VERIFIED = 'verified'
    REJECTED = 'rejected'
    SUSPENDED = 'suspended'


# ============================================================
# HOSPITAL MODEL
# ============================================================

class Hospital(db.Model):
    __tablename__ = 'hospitals'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    registration_number = db.Column(db.String(100), unique=True, nullable=False)
    address = db.Column(db.Text)
    city = db.Column(db.String(100))
    country = db.Column(db.String(100), default='Sri Lanka')
    phone = db.Column(db.String(30))
    email = db.Column(db.String(120))
    license_number = db.Column(db.String(100))
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    users = db.relationship('User', backref='hospital', lazy=True)

    def to_dict(self):
        return {
            'id': self.id,
            'name': self.name,
            'registration_number': self.registration_number,
            'address': self.address,
            'city': self.city,
            'country': self.country,
            'phone': self.phone,
            'email': self.email,
            'is_active': self.is_active,
            'staff_count': len(self.users),
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


# ============================================================
# USER MODEL (with RBAC)
# ============================================================

class User(db.Model):
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)
    first_name = db.Column(db.String(50))
    last_name = db.Column(db.String(50))
    dob = db.Column(db.String(20))
    gender = db.Column(db.String(20))
    country = db.Column(db.String(50), default='Sri Lanka')
    phone = db.Column(db.String(20))

    # ========== RBAC FIELDS ==========
    role = db.Column(db.String(30), default=Roles.PATIENT, nullable=False)
    verification_status = db.Column(db.String(20), default=VerificationStatus.VERIFIED)

    # Healthcare staff fields
    license_number = db.Column(db.String(100))
    specialization = db.Column(db.String(100))
    department = db.Column(db.String(100))
    years_of_experience = db.Column(db.Integer)
    hospital_id = db.Column(db.Integer, db.ForeignKey('hospitals.id'), nullable=True)

    # Approval audit trail
    verified_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    verified_at = db.Column(db.DateTime)
    rejection_reason = db.Column(db.Text)

    # Account status
    is_active = db.Column(db.Boolean, default=True)
    last_login = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # ========== USER PREFERENCES ==========
    settings = db.Column(db.JSON, default=dict, nullable=True)

    # ========== RELATIONSHIPS ==========
    assessments = db.relationship(
        'Assessment',
        backref='user',
        lazy=True,
        cascade='all, delete',
        foreign_keys='Assessment.user_id'
    )
    chat_messages = db.relationship(
        'ChatMessage',
        backref='user',
        lazy=True,
        cascade='all, delete'
    )

    # ========== PASSWORD METHODS ==========

    def set_password(self, password):
        self.password_hash = bcrypt.hashpw(
            password.encode('utf-8'),
            bcrypt.gensalt()
        ).decode('utf-8')

    def check_password(self, password):
        return bcrypt.checkpw(
            password.encode('utf-8'),
            self.password_hash.encode('utf-8')
        )

    # ========== ROLE HELPERS ==========

    def is_patient(self):
        return self.role == Roles.PATIENT

    def is_doctor(self):
        return self.role == Roles.DOCTOR

    def is_nurse(self):
        return self.role == Roles.NURSE

    def is_lab_technician(self):
        return self.role == Roles.LAB_TECHNICIAN

    def is_healthcare_staff(self):
        return self.role in Roles.HEALTHCARE_STAFF

    def is_staff(self):
        """Alias for is_healthcare_staff — used by PDF export routes."""
        return self.role in Roles.HEALTHCARE_STAFF

    def is_admin(self):
        return self.role in Roles.ADMINS

    def is_super_admin(self):
        return self.role == Roles.SUPER_ADMIN

    def is_verified(self):
        return self.verification_status == VerificationStatus.VERIFIED

    def can_assess_patients(self):
        return self.role in Roles.HEALTHCARE_STAFF + Roles.ADMINS and self.is_verified()

    def can_manage_users(self):
        return self.role in Roles.ADMINS

    # ========== SERIALIZATION ==========

    def to_dict(self, include_sensitive=False):
        data = {
            'id': self.id,
            'email': self.email,
            'first_name': self.first_name,
            'last_name': self.last_name,
            'full_name': f"{self.first_name or ''} {self.last_name or ''}".strip(),
            'dob': self.dob,
            'gender': self.gender,
            'country': self.country,
            'phone': self.phone,
            'role': self.role,
            'role_display': self.get_role_display(),
            'verification_status': self.verification_status,
            'is_active': self.is_active,
            'is_verified': self.is_verified(),
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }

        if self.is_healthcare_staff() or self.is_admin():
            data.update({
                'license_number': self.license_number,
                'specialization': self.specialization,
                'department': self.department,
                'years_of_experience': self.years_of_experience,
                'hospital_id': self.hospital_id,
                'hospital_name': self.hospital.name if self.hospital else None,
            })

        if include_sensitive:
            data.update({
                'verified_by': self.verified_by,
                'verified_at': self.verified_at.isoformat() if self.verified_at else None,
                'rejection_reason': self.rejection_reason,
                'last_login': self.last_login.isoformat() if self.last_login else None,
            })

        return data

    def get_role_display(self):
        return {
            Roles.PATIENT: '👤 Patient',
            Roles.NURSE: '👩‍⚕️ Nurse',
            Roles.DOCTOR: '👨‍⚕️ Doctor',
            Roles.LAB_TECHNICIAN: '🔬 Lab Technician',
            Roles.HOSPITAL_ADMIN: '🏥 Hospital Admin',
            Roles.SUPER_ADMIN: '🔴 Super Admin',
        }.get(self.role, self.role)


# ============================================================
# ASSESSMENT MODEL
# ============================================================

class Assessment(db.Model):
    __tablename__ = 'assessments'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    assessed_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    assessment_type = db.Column(db.String(20), default='self')

    age = db.Column(db.Integer)
    gender = db.Column(db.String(20))
    bmi = db.Column(db.Float)
    glucose = db.Column(db.Float)
    blood_pressure = db.Column(db.Float)
    cholesterol = db.Column(db.Float)
    insulin = db.Column(db.Float)
    haemoglobin = db.Column(db.Float)
    creatinine = db.Column(db.Float)
    smoking = db.Column(db.String(50))
    activity = db.Column(db.String(50))
    pregnancies = db.Column(db.Integer, default=0)

    diabetes_risk = db.Column(db.Float)
    heart_risk = db.Column(db.Float)
    kidney_risk = db.Column(db.Float)
    overall_risk = db.Column(db.Float)
    shap_values = db.Column(db.Text)
    recommendations = db.Column(db.Text)

    doctor_notes = db.Column(db.Text)
    diagnosis = db.Column(db.String(200))
    is_reviewed = db.Column(db.Boolean, default=False)
    reviewed_at = db.Column(db.DateTime)

    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'assessed_by_id': self.assessed_by_id,
            'assessment_type': self.assessment_type,
            'age': self.age,
            'gender': self.gender,
            'bmi': self.bmi,
            'glucose': self.glucose,
            'blood_pressure': self.blood_pressure,
            'cholesterol': self.cholesterol,
            'insulin': self.insulin,
            'haemoglobin': self.haemoglobin,
            'creatinine': self.creatinine,
            'smoking': self.smoking,
            'activity': self.activity,
            'pregnancies': self.pregnancies,
            'diabetes_risk': self.diabetes_risk,
            'heart_risk': self.heart_risk,
            'kidney_risk': self.kidney_risk,
            'overall_risk': self.overall_risk,
            'shap_values': self.shap_values,
            'recommendations': self.recommendations,
            'doctor_notes': self.doctor_notes,
            'diagnosis': self.diagnosis,
            'is_reviewed': self.is_reviewed,
            'reviewed_at': self.reviewed_at.isoformat() if self.reviewed_at else None,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


# ============================================================
# CHAT MESSAGE MODEL
# ============================================================

class ChatMessage(db.Model):
    __tablename__ = 'chat_messages'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    session_id = db.Column(db.String(50), nullable=False)
    role = db.Column(db.String(20))
    content = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'session_id': self.session_id,
            'role': self.role,
            'content': self.content,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


# ============================================================
# AUDIT LOG
# ============================================================

class AuditLog(db.Model):
    __tablename__ = 'audit_logs'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    action = db.Column(db.String(100), nullable=False)
    target_user_id = db.Column(db.Integer)
    target_resource = db.Column(db.String(100))
    details = db.Column(db.Text)
    ip_address = db.Column(db.String(50))
    user_agent = db.Column(db.String(300))
    status = db.Column(db.String(20), default='success')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'action': self.action,
            'target_user_id': self.target_user_id,
            'target_resource': self.target_resource,
            'details': self.details,
            'ip_address': self.ip_address,
            'status': self.status,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


# ============================================================
# CLINICAL NOTES
# ============================================================

class ClinicalNote(db.Model):
    __tablename__ = 'clinical_notes'

    id = db.Column(db.Integer, primary_key=True)
    patient_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    author_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    note_text = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    patient = db.relationship('User', foreign_keys=[patient_id])
    author = db.relationship('User', foreign_keys=[author_id])

    def to_dict(self):
        return {
            'id': self.id,
            'patient_id': self.patient_id,
            'author_id': self.author_id,
            'author_name': f"{self.author.first_name or ''} {self.author.last_name or ''}".strip() if self.author else 'Unknown',
            'note_text': self.note_text,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


# ============================================================
# NOTIFICATIONS
# ============================================================

class Notification(db.Model):
    __tablename__ = 'notifications'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    message = db.Column(db.Text, nullable=False)
    type = db.Column(db.String(50), default='info')  # 'high_risk', 'assessment', 'system', 'info'
    is_read = db.Column(db.Boolean, default=False)
    link = db.Column(db.String(200), nullable=True)  # optional frontend route
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    user = db.relationship('User', foreign_keys=[user_id])

    def to_dict(self):
        return {
            'id': self.id,
            'user_id': self.user_id,
            'title': self.title,
            'message': self.message,
            'type': self.type,
            'is_read': self.is_read,
            'link': self.link,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }