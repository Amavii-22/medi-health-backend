from app import create_app
from models_db import db, User, Roles, VerificationStatus

app = create_app()

with app.app_context():
    # Check if super admin already exists
    existing = User.query.filter_by(role=Roles.SUPER_ADMIN).first()
    if existing:
        print(f"⚠️  Super admin already exists: {existing.email}")
    else:
        admin = User(
            email='admin@medihealth.com',
            first_name='Super',
            last_name='Admin',
            role=Roles.SUPER_ADMIN,
            verification_status=VerificationStatus.VERIFIED,
            country='Sri Lanka',
        )
        admin.set_password('Admin@123456')
        db.session.add(admin)
        db.session.commit()
        print("✅ Super admin created!")
        print("   Email: admin@medihealth.com")
        print("   Password: Admin@123456")
        print("   ⚠️  Change this password after first login!")