from models_db import db, Notification, Roles


def create_notification(user_id, title, message, type='info', link=None):
    """Create a notification for a user."""
    notif = Notification(
        user_id=user_id,
        title=title,
        message=message,
        type=type,
        link=link,
    )
    db.session.add(notif)
    db.session.commit()
    return notif


def notify_high_risk(patient, assessment):
    """Notify patient + all staff when high risk detected."""
    overall = assessment.overall_risk or 0
    if overall < 70:
        return  # Only for high risk

    # Notify the patient
    create_notification(
        user_id=patient.id,
        title='⚠️ High Risk Detected',
        message=f'Your latest assessment shows a high overall risk of {overall:.0f}%. Please consult a doctor.',
        type='high_risk',
        link='/analytics',
    )

    # Notify all doctors/nurses/admins
    from models_db import User
    staff_users = User.query.filter(
        User.role.in_(['doctor', 'nurse', 'hospital_admin', 'super_admin']),
        User.is_active == True,
    ).all()

    for staff in staff_users:
        create_notification(
            user_id=staff.id,
            title='🚨 High Risk Patient Alert',
            message=f'Patient {patient.first_name} {patient.last_name} has a high risk score of {overall:.0f}%.',
            type='high_risk',
            link=f'/staff/patients/{patient.id}',
        )


def notify_new_assessment(patient, assessment):
    """Notify patient when a new assessment is completed."""
    overall = assessment.overall_risk or 0
    risk_label = 'HIGH' if overall >= 70 else 'MODERATE' if overall >= 30 else 'LOW'

    create_notification(
        user_id=patient.id,
        title='✅ Assessment Complete',
        message=f'Your health assessment is complete. Overall risk: {overall:.0f}% ({risk_label}).',
        type='assessment',
        link='/analytics',
    )


def notify_account_verified(user):
    """Notify staff when their account is verified."""
    create_notification(
        user_id=user.id,
        title='✅ Account Verified',
        message='Your account has been verified. You can now log in and access all features.',
        type='system',
        link='/dashboard',
    )


def notify_account_rejected(user, reason=None):
    """Notify staff when their account is rejected."""
    create_notification(
        user_id=user.id,
        title='❌ Account Rejected',
        message=f'Your account application was rejected. Reason: {reason or "Contact administrator."}',
        type='system',
    )