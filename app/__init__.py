from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_bcrypt import Bcrypt
from flask_wtf.csrf import CSRFProtect
from flask_talisman import Talisman
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from config import Config
import os
import time
from types import SimpleNamespace

try:
    from flask_compress import Compress
except ImportError:
    Compress = None

# สร้าง Instance ของ Extensions
db = SQLAlchemy()
login_manager = LoginManager()
bcrypt = Bcrypt()
csrf = CSRFProtect()
talisman = Talisman()
# Default สูงพอสำหรับออฟฟิศที่ออกเน็ตไอพีเดียวกัน และหน้า LMS ที่ยิง heartbeat ทุก 10 วินาที
# จุดเสี่ยง (login, TTS) ใส่ลิมิตเฉพาะเส้นทางเอง
limiter = Limiter(key_func=get_remote_address, default_limits=["5000 per minute", "100000 per day"])

def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)
    # Pick up template/CSS edits without requiring a process restart (dev only —
    # ใน production ปิดไว้เพื่อลดการ stat ไฟล์ template ทุกครั้งที่ render)
    _is_dev = os.environ.get('FLASK_ENV', '') == 'dev' or os.environ.get('FLASK_DEBUG', '0') == '1'
    app.config['TEMPLATES_AUTO_RELOAD'] = _is_dev
    app.jinja_env.auto_reload = _is_dev

    # Performance: gzip/brotli compression สำหรับ HTML/CSS/JS/JSON responses
    if Compress is not None:
        app.config.setdefault('COMPRESS_MIMETYPES', [
            'text/html', 'text/css', 'text/plain', 'text/xml',
            'application/json', 'application/javascript', 'text/javascript',
            'image/svg+xml',
        ])
        app.config.setdefault('COMPRESS_MIN_SIZE', 1024)
        Compress(app)

    # Performance: ผูก ?v=<mtime> ให้ URL ของไฟล์ static อัตโนมัติ
    # ทำให้ตั้ง Cache-Control ยาวได้โดยไม่มีปัญหาไฟล์เก่าค้างใน browser
    _static_version_cache = {}

    @app.url_defaults
    def add_static_asset_version(endpoint, values):
        if endpoint != 'static' or 'v' in values:
            return
        filename = values.get('filename')
        if not filename:
            return
        cached = _static_version_cache.get(filename)
        now = time.time()
        if cached and now - cached[1] < 60:
            if cached[0] is not None:
                values['v'] = cached[0]
            return
        try:
            mtime = int(os.stat(os.path.join(app.static_folder, filename)).st_mtime)
        except OSError:
            mtime = None
        _static_version_cache[filename] = (mtime, now)
        if mtime is not None:
            values['v'] = mtime

    # Init Extensions
    db.init_app(app)
    login_manager.init_app(app)
    bcrypt.init_app(app)
    csrf.init_app(app)
    limiter.init_app(app)

    @limiter.request_filter
    def _skip_rate_limit_for_static():
        from flask import request
        return (request.endpoint or '') == 'static'
    
    # Talisman Configuration (Security Headers)
    csp = {
        'default-src': '\'self\'',
        'script-src': ['\'self\'', '\'unsafe-inline\'', 'https://cdn.jsdelivr.net', 'https://unpkg.com', 'https://cdnjs.cloudflare.com', 'https://www.youtube.com', 'https://s.ytimg.com'],
        'style-src': ['\'self\'', '\'unsafe-inline\'', 'https://cdn.jsdelivr.net', 'https://fonts.googleapis.com', 'https://cdnjs.cloudflare.com'],
        'font-src': ['\'self\'', 'https://fonts.gstatic.com', 'https://cdnjs.cloudflare.com'],
        'img-src': ['\'self\'', 'data:', 'blob:', 'https:'],
        'connect-src': ['\'self\'', 'https://translate.googleapis.com'],
        # https: allows LMS external-link lessons to embed readable pages in-app.
        'frame-src': [
            '\'self\'', 'https:',
            'https://*.sharepoint.com', 'https://*.sharepoint.us',
            'https://*.onedrive.com', 'https://onedrive.live.com',
            'https://www.youtube.com', 'https://www.youtube-nocookie.com',
            'https://drive.google.com',
            'https://*.microsoftstream.com', 'https://web.microsoftstream.com',
            'https://www.canva.com', 'https://canva.com',
        ],
    }
    
    # ตรวจสอบว่าควรบังคับ HTTPS หรือไม่
    force_https = os.environ.get('FORCE_HTTPS', 'False').lower() in ('true', '1', 't')
    
    talisman.init_app(app, 
        content_security_policy=csp, 
        force_https=force_https,
        session_cookie_secure=force_https
    )
    
    login_manager.login_view = 'auth.login'
    login_manager.login_message_category = 'info'
    login_manager.remember_cookie_name = 'oil3unit_remember'
    login_manager.remember_cookie_duration = app.config.get('REMEMBER_COOKIE_DURATION')

    # Import Models (ต้อง Import หลังจาก db init แล้วเพื่อป้องกัน Circular Import)
    from app.models import User
    
    @login_manager.user_loader
    def load_user(user_id):
        user = User.query.get(int(user_id))
        if user and user.force_logout_at:
            from flask import session as flask_session
            login_time = flask_session.get('login_time')
            if not login_time or login_time < user.force_logout_at.timestamp():
                # Session is older than force_logout_at → invalidate
                if user.force_reauth:
                    flask_session['force_reauth_flag'] = True
                flask_session.pop('login_time', None)
                return None
        return user
        
    # Register Blueprints
    from app.routes import main, auth, admin
    from app.car_routes import car_bp
    from app.notification_routes import notification_bp
    from app.lms_routes import lms_bp
    from app.oil_sales_routes import oil_sales_bp
    from app.kaizen_routes import kaizen_bp
    from app.ai_chat_routes import ai_bp
    from app.uniform_routes import uniform_bp
    from app.skill_routes import skill_bp
    from app.recruit_routes import recruit_bp
    from app.help_routes import help_bp
    app.register_blueprint(main)
    app.register_blueprint(auth)
    app.register_blueprint(admin)
    app.register_blueprint(car_bp)
    app.register_blueprint(notification_bp)
    app.register_blueprint(lms_bp)
    app.register_blueprint(oil_sales_bp)
    app.register_blueprint(kaizen_bp)
    app.register_blueprint(ai_bp)
    app.register_blueprint(uniform_bp)
    app.register_blueprint(skill_bp)
    app.register_blueprint(recruit_bp)
    app.register_blueprint(help_bp)

    # Dev auto-login เปิดเฉพาะเมื่อตั้ง ALLOW_DEV_LOGIN=1 ชัดเจน
    # FLASK_ENV=dev อย่างเดียวไม่พอ — กันคนภายนอกเข้า /dev-login แล้วได้สิทธิ์ผู้ใช้คนแรก
    if os.environ.get('FLASK_ENV', '') == 'dev' and os.environ.get('ALLOW_DEV_LOGIN', '') == '1':
        @app.route('/dev-login')
        @app.route('/dev-login/<int:user_id>')
        def dev_login(user_id=None):
            from flask_login import login_user
            from app.models import User
            if user_id:
                user = db.session.get(User, user_id)
            else:
                user = User.query.first()  # Login as first user (admin)
            if user:
                login_user(user, remember=True)
                return redirect('/')
            return 'No users found', 404

        from flask import redirect
    
    from app.i18n import init_i18n
    init_i18n(app)

    # Register Jinja2 filters
    from app.utils import format_thai_date
    app.jinja_env.filters['thaidate'] = format_thai_date
    from app.lms_extensions import lms_media_url, sanitize_lms_html
    app.jinja_env.filters['lms_media_url'] = lms_media_url
    app.jinja_env.filters['sanitize_lms_html'] = sanitize_lms_html

    # Inject developer profile (employee 0949) into all templates
    # Performance: cache ผลไว้ 10 นาที แทนการ query DB ทุก request
    _dev_user_cache = {'data': None, 'ts': 0.0}

    @app.context_processor
    def inject_dev_user():
        now = time.time()
        if now - _dev_user_cache['ts'] < 600:
            return {'dev_user': _dev_user_cache['data']}
        try:
            from app.models import User
            dev = User.query.filter_by(employee_id='0949').first()
            # เก็บเป็น snapshot ธรรมดา ป้องกัน DetachedInstanceError ข้าม request
            data = SimpleNamespace(
                name=dev.name,
                employee_id=dev.employee_id,
                department=dev.department,
                email=dev.email,
                office_location=getattr(dev, 'office_location', None),
                profile_picture=dev.profile_picture,
            ) if dev else None
            _dev_user_cache['data'] = data
            _dev_user_cache['ts'] = now
            return {'dev_user': data}
        except Exception:
            return {'dev_user': _dev_user_cache['data']}

    @app.context_processor
    def inject_mobile_shell():
        from flask import request
        from app.mobile_shell import mobile_shell_context
        return mobile_shell_context(request)

    # Ensure ALL sessions stay permanent (prevents random logouts)
    @app.before_request
    def make_session_permanent():
        from flask import session as flask_session
        flask_session.permanent = True

    # Auto-Migration (Fix for Missing Columns on Deploy)
    from app.auto_migrate import run_auto_migrations
    run_auto_migrations(app, db)

    with app.app_context():
        try:
            from app.lms_extensions import publish_due_courses
            publish_due_courses()
        except Exception:
            db.session.rollback()

    _lms_publish_last_check = {'ts': 0}

    @app.before_request
    def lms_auto_publish_scheduled():
        from flask import request
        path = request.path or ''
        if '/lms' not in path:
            return
        import time
        now = time.time()
        if now - _lms_publish_last_check['ts'] < 300:
            return
        _lms_publish_last_check['ts'] = now
        try:
            from app.lms_extensions import publish_due_courses
            publish_due_courses()
        except Exception:
            db.session.rollback()


    # Fix for Reverse Proxy (Nginx)
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(
        app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1
    )

    # Apply SCRIPT_NAME for Nginx sub-path deployment (e.g. /scan)
    # This ensures url_for() generates correct prefixed URLs on production.
    # Set FORCE_SCRIPT_NAME=/scan in production .env, or / for local dev.
    script_name = os.environ.get('FORCE_SCRIPT_NAME', '/')
    if script_name and script_name != '/':
        class ScriptNameMiddleware:
            def __init__(self, wsgi_app, script_name):
                self.app = wsgi_app
                self.script_name = script_name

            def __call__(self, environ, start_response):
                environ['SCRIPT_NAME'] = self.script_name
                path_info = environ.get('PATH_INFO', '/')
                if path_info.startswith(self.script_name):
                    environ['PATH_INFO'] = path_info[len(self.script_name):] or '/'
                return self.app(environ, start_response)

        app.wsgi_app = ScriptNameMiddleware(app.wsgi_app, script_name)

    @app.after_request
    def _cache_versioned_static(response):
        # ไฟล์ static ถูกใส่ ?v=<mtime> อยู่แล้ว — บอกเบราว์เซอร์ให้เก็บยาวโดยไม่ต้องเช็คใหม่ทุกหน้า
        from flask import request
        try:
            if (
                request.endpoint == 'static'
                and response.status_code == 200
                and request.args.get('v')
            ):
                response.headers['Cache-Control'] = 'public, max-age=31536000, immutable'
        except Exception:
            pass
        return response

    return app