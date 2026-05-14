from datetime import timedelta
from flask import Flask, jsonify
from flask_cors import CORS
from flask_jwt_extended import JWTManager
from config import Config
from models_db import db


def create_app():
    """Application factory pattern."""
    app = Flask(__name__)
    app.config.from_object(Config)
    app.config['JWT_ACCESS_TOKEN_EXPIRES'] = timedelta(hours=24)

    # CORS — allow React frontend (using resources pattern for reliability)
    CORS(
        app,
        resources={
            r"/api/*": {
                "origins": ["http://localhost:5173"],
                "supports_credentials": True,
                "allow_headers": ["Content-Type", "Authorization"],
                "expose_headers": ["Content-Type", "Authorization"],
                "methods": ["GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH"],
            }
        }
    )

    # Initialize extensions
    db.init_app(app)
    JWTManager(app)

    # Create tables on startup
    with app.app_context():
        db.create_all()
        print("Database tables created!")

    # ==========================================================
    # REGISTER ROUTE BLUEPRINTS
    # ==========================================================

    from routes.auth import auth_bp
    app.register_blueprint(auth_bp, url_prefix='/api/auth')

    from routes.predict import predict_bp
    app.register_blueprint(predict_bp, url_prefix='/api')

    from routes.history import history_bp
    app.register_blueprint(history_bp, url_prefix='/api')

    from routes.admin import admin_bp
    app.register_blueprint(admin_bp, url_prefix='/api')

    from routes.chat import chat_bp
    app.register_blueprint(chat_bp, url_prefix='/api')

    from routes.hospitals import hospitals_bp
    app.register_blueprint(hospitals_bp, url_prefix='/api')

    from routes.staff_admin import staff_admin_bp
    app.register_blueprint(staff_admin_bp, url_prefix='/api')

    from routes.admin_dashboard import admin_dashboard_bp
    app.register_blueprint(admin_dashboard_bp, url_prefix='/api')

    from routes.notifications import notifications_bp
    app.register_blueprint(notifications_bp, url_prefix='/api')



    # ==========================================================
    # ROOT & HEALTH CHECK ROUTES
    # ==========================================================

    @app.route('/')
    def home():
        return jsonify({
            "message": "MediHealth Predict API is running!",
            "status": "online",
            "version": "1.0",
        })

    @app.route('/api/health')
    def health():
        return jsonify({
            "status": "ok",
            "version": "1.0",
            "service": "medihealth-backend"
        })

    return app


# ==========================================================
# RUN THE APP
# ==========================================================

if __name__ == '__main__':
    app = create_app()
    app.run(debug=True, port=5000, use_reloader=False)