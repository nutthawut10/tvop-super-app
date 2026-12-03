import os
from datetime import timedelta

class Config:
    # ใช้ค่าคงที่เพื่ออ้างอิง path ปัจจุบัน ป้องกันหาไฟล์ไม่เจอ
    BASE_DIR = os.path.abspath(os.path.dirname(__file__))
    
    SECRET_KEY = os.environ.get('SECRET_KEY') or 'dev-secret-key-change-in-prod'
    
    # แก้ไข Database URI ให้ชี้ไปที่ instance/site.db อย่างถูกต้อง
    # ถ้าหาไม่เจอจะสร้างไว้ที่ instance/site.db โดยอัตโนมัติ
    SQLALCHEMY_DATABASE_URI = os.environ.get('SQLALCHEMY_DATABASE_URI') or \
        'sqlite:///' + os.path.join(BASE_DIR, 'instance', 'site.db')
        
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Performance: DB connection pooling (สำคัญมากเมื่อใช้ MySQL ผ่านเครือข่าย)
    # pool_pre_ping ป้องกัน "MySQL server has gone away", pool_recycle < wait_timeout
    SQLALCHEMY_ENGINE_OPTIONS = {
        'pool_pre_ping': True,
        'pool_recycle': 280,
        'pool_size': 10,
        'max_overflow': 20,
    }

    # Performance: ให้ browser cache ไฟล์ static ได้ยาว
    # (URL ของ static ถูกผูก ?v=<mtime> อัตโนมัติใน create_app จึงไม่มีปัญหาไฟล์ค้าง)
    SEND_FILE_MAX_AGE_DEFAULT = timedelta(days=365)
    
    # Security Configuration
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    
    # บังคับ HTTPS เฉพาะตอนอยู่บน Production จริงๆ (ป้องกัน Error บน Localhost)
    SESSION_COOKIE_SECURE = os.environ.get('FORCE_HTTPS', 'False').lower() in ('true', '1', 't')
    
    # App Specific Config
    OIL_QUOTA_LIMIT = 3
    
    # Go-Live Date: เดือนแรกที่ระบบเริ่มใช้งานจริง (format: YYYY-MM)
    # Periods ก่อนเดือนนี้จะไม่ถูกนับเป็น "พลาดโอกาส" หรือรวมในสถิติ
    GO_LIVE_DATE = '2026-03'

    # Remember Me Cookie (ตลอดการ — 10 ปี)
    REMEMBER_COOKIE_DURATION = timedelta(days=3650)
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = 'Lax'
    REMEMBER_COOKIE_SECURE = os.environ.get('FORCE_HTTPS', 'False').lower() in ('true', '1', 't')

    # Permanent Session (10 ปี — login ค้างยาวๆ ไม่ต้อง login ซ้ำ)
    PERMANENT_SESSION_LIFETIME = timedelta(days=3650)
    SESSION_REFRESH_EACH_REQUEST = True  # Refresh session expiry on every visit

    # Microsoft AD Config
    MS_CLIENT_ID = os.environ.get('MS_CLIENT_ID') or ''
    MS_CLIENT_SECRET = os.environ.get('MS_CLIENT_SECRET') or ''
    MS_TENANT_ID = os.environ.get('MS_TENANT_ID') or ''
    MS_AUTHORITY = f"https://login.microsoftonline.com/{MS_TENANT_ID}"
    MS_REDIRECT_PATH = os.environ.get('MS_REDIRECT_PATH') or '/login/callback'
    MS_SCOPE = ["User.Read"]

    # OnePlatform (OneID) Configuration - Production (one.th)
    ONEID_CLIENT_ID = os.environ.get('ONEID_CLIENT_ID') or ''
    ONEID_CLIENT_SECRET = os.environ.get('ONEID_CLIENT_SECRET') or ''
    ONEID_REFCODE = os.environ.get('ONEID_REFCODE') or ''
    ONEID_BASE_URL = os.environ.get('ONEID_BASE_URL') or 'https://one.th'
    # Redirect URL registered with OneID
    ONEID_REDIRECT_URL = 'https://waste.cook.co.th/scan/login/oneid/callback'
