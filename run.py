from dotenv import load_dotenv
import os
import sys

# Load environment variables from .env file
load_dotenv()

from app import create_app, db
from app.models import User, OilPeriod, TransactionLog

app = create_app()

@app.shell_context_processor
def make_shell_context():
    return {'db': db, 'User': User, 'OilPeriod': OilPeriod, 'TransactionLog': TransactionLog}

if __name__ == '__main__':
    # ตรวจสอบว่ามีโฟลเดอร์ instance หรือไม่ ถ้าไม่มีให้สร้าง
    if not os.path.exists('instance'):
        os.makedirs('instance')
        print("Created 'instance' directory.")

    # SECURITY: Debug mode should be False in production
    debug_mode = os.environ.get('FLASK_DEBUG', '0') == '1'
    port = int(os.environ.get('PORT', '2000'))

    print(f"Starting app on port {port}... (Debug: {debug_mode})", flush=True)
    print(f"Database URI: {app.config['SQLALCHEMY_DATABASE_URI']}", flush=True)

    if debug_mode:
        app.run(debug=True, host='0.0.0.0', port=port, use_reloader=False)
    else:
        # Production: ใช้ waitress (WSGI server จริง เร็วและรองรับ concurrent requests
        # ได้ดีกว่า Flask dev server มาก) — ถ้าไม่มี waitress จะ fallback เป็นแบบเดิม
        try:
            from waitress import serve
            print("Serving with waitress (production WSGI server, 8 threads)", flush=True)
            serve(app, host='0.0.0.0', port=port, threads=8)
        except ImportError:
            app.run(debug=False, host='0.0.0.0', port=port, use_reloader=False)
