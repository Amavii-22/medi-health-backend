from functools import wraps
from datetime import datetime
from flask import request
from flask_jwt_extended import get_jwt_identity, verify_jwt_in_request
 
 
# ============================================================
# DECORATOR — wraps a route to auto-log on success/failure
# ============================================================
 
def log_action(action_name):
    """
    Decorator that logs a user action AFTER the route runs.
 
    Usage:
        @auth_bp.route('/login', methods=['POST'])
        @log_action('user_login')
        def login():
            ...
    """
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            response = func(*args, **kwargs)
            try:
                _record_action(action_name, response)
            except Exception as e:
                print(f"⚠️  log_action('{action_name}') failed: {e}")
            return response
        return wrapper
    return decorator
 
 
def _record_action(action_name, response):
    """Internal helper used by the decorator."""
    user_id = None
    try:
        verify_jwt_in_request(optional=True)
        user_id = get_jwt_identity()
    except Exception:
        user_id = None
 
    ip_address = request.remote_addr or 'unknown'
    user_agent = request.headers.get('User-Agent', 'unknown')[:255]
 
    status_code = 200
    if isinstance(response, tuple) and len(response) >= 2:
        status_code = response[1]
    elif hasattr(response, 'status_code'):
        status_code = response.status_code
 
    status = 'success' if 200 <= status_code < 400 else 'failure'
 
    try:
        from models_db import db, AuditLog
        log = AuditLog(
            user_id=user_id,
            action=action_name,
            ip_address=ip_address,
            user_agent=user_agent,
            status=status,
            details=f'auto-logged via decorator (HTTP {status_code})',
        )
        db.session.add(log)
        db.session.commit()
    except Exception as e:
        try:
            from models_db import db
            db.session.rollback()
        except Exception:
            pass
        print(f"📝 [LOG-FALLBACK] action={action_name} user={user_id} "
              f"status={status_code} (db error: {e})")
 
 
# ============================================================
# DIRECT LOGGING HELPER — call inline with rich context
# ============================================================
 
def log_user_action(user_id=None, action='', details='', status='success'):
    """
    Direct logging helper (NOT a decorator). Call this inline from inside
    a route when you want to log with explicit user_id / details / status.
 
    Example:
        log_user_action(
            user_id=user.id,
            action='login',
            details='Successful login from web',
            status='success',
        )
 
    Silently swallows errors so it never breaks the calling route.
    """
    try:
        from models_db import db, AuditLog
 
        try:
            ip_address = request.remote_addr or 'unknown'
            user_agent = request.headers.get('User-Agent', 'unknown')[:255]
        except RuntimeError:
            # Called outside a request context
            ip_address = 'unknown'
            user_agent = 'unknown'
 
        log = AuditLog(
            user_id=user_id,
            action=action or 'unknown',
            details=details or None,
            ip_address=ip_address,
            user_agent=user_agent,
            status=status or 'success',
        )
        db.session.add(log)
        db.session.commit()
    except Exception as e:
        try:
            from models_db import db
            db.session.rollback()
        except Exception:
            pass
        print(f"⚠️  log_user_action(action={action!r}) failed: {e}")