from datetime import datetime
import re
import threading
import time
from app import db
from flask_login import UserMixin
from sqlalchemy.dialects.mysql import MEDIUMTEXT



# ผู้ดูแลสูงสุดของแอปรับสมัคร มีได้สองบัญชีนี้เท่านั้น และมีเพียงสองบัญชีนี้ที่เลือกสิทธิ์ในแอปได้
RECRUIT_OWNER_IDS = frozenset({'admin', '0949'})


class User(db.Model, UserMixin):
    __tablename__ = 'users'
    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(db.String(20), unique=True, nullable=False)
    name = db.Column(db.String(100), nullable=False)
    thai_name = db.Column(db.String(100), nullable=True)  # ชื่อภาษาไทย สำหรับ TTS
    email = db.Column(db.String(120), unique=True, nullable=True) # Add email
    ad_oid = db.Column(db.String(64), unique=True, nullable=True) # Azure AD Object ID
    oneid_account_id = db.Column(db.String(64), unique=True, nullable=True) # OnePlatform Account ID
    password_hash = db.Column(db.String(128), nullable=False)
    role = db.Column(db.String(20), nullable=False, default='user') # 'superadmin', 'admin', or 'user'
    department = db.Column(db.String(50), nullable=False, default='General') # แผนก
    job_title = db.Column(db.String(100), nullable=True)  # ตำแหน่ง (จาก MS AD jobTitle)
    office_location = db.Column(db.String(100), nullable=True)  # สาขา (จาก MS AD officeLocation)
    profile_picture = db.Column(db.String(200), nullable=True)  # เส้นทางรูปโปรไฟล์
    is_active = db.Column(db.Boolean, default=True)
    last_ad_sync = db.Column(db.DateTime, nullable=True)  # เวลา sync ล่าสุดจาก MS AD
    force_logout_at = db.Column(db.DateTime, nullable=True)  # Timestamp to invalidate sessions before this
    force_reauth = db.Column(db.Boolean, default=False)  # If True, SSO must prompt=login
    car_booker_phone = db.Column(db.String(20), nullable=True)  # เบอร์ติดต่อจองรถ (จำไว้ใช้ครั้งถัดไป)
    
    # App-specific admin permissions
    can_manage_oil = db.Column(db.Boolean, default=False)
    can_manage_car = db.Column(db.Boolean, default=False)
    can_manage_lms = db.Column(db.Boolean, default=False)
    can_manage_kaizen = db.Column(db.Boolean, default=False)
    can_manage_ai = db.Column(db.Boolean, default=False)
    can_manage_uniform = db.Column(db.Boolean, default=False)
    can_manage_skill = db.Column(db.Boolean, default=False)
    can_manage_recruit = db.Column(db.Boolean, default=False)
    recruit_dept = db.Column(db.String(80), nullable=True)  # หัวหน้าแผนกเห็นเฉพาะผู้สมัครของแผนกนี้
    can_review_kaizen = db.Column(db.Boolean, default=False)  # หัวหน้างานตรวจ Kaizen
    kaizen_supervisor_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    lms_sub_role = db.Column(db.String(30), nullable=True)  # author, hr_viewer, instructor
    leaderboard_opt_out = db.Column(db.Boolean, default=False)
    preferred_lang = db.Column(db.String(8), nullable=True)  # th | en — Super App UI language
    org_unit_l3 = db.Column(db.String(80), nullable=True, index=True)  # หน่วยงานที่ 3 (ชุดยูนิฟอร์ม)
    uniform_group_override = db.Column(db.String(40), nullable=True)  # office_jl5 | factory_jl1_4 | null=ตามกฎ

    kaizen_supervisor = db.relationship(
        'User', remote_side='User.id', foreign_keys=[kaizen_supervisor_id],
        backref=db.backref('kaizen_supervisees', lazy='dynamic')
    )

    @property
    def is_superadmin(self):
        return self.role == 'superadmin'

    @property
    def has_oil_access(self):
        return self.is_superadmin or (self.role == 'admin' and self.can_manage_oil)

    @property
    def has_car_access(self):
        return self.is_superadmin or (self.role == 'admin' and self.can_manage_car)

    @property
    def has_lms_access(self):
        return self.is_superadmin or (self.role == 'admin' and self.can_manage_lms)

    @property
    def has_kaizen_access(self):
        return self.is_superadmin or (self.role == 'admin' and self.can_manage_kaizen)

    @property
    def has_ai_access(self):
        """Superadmin, App Admin, or admin ที่ถูกเปิดสิทธิ์ AI Chat โดยตรง"""
        return self.is_superadmin or self.role == 'admin' or bool(getattr(self, 'can_manage_ai', False))

    @property
    def has_uniform_access(self):
        return self.is_superadmin or (self.role == 'admin' and bool(getattr(self, 'can_manage_uniform', False)))

    @property
    def has_skill_access(self):
        return self.is_superadmin or (self.role == 'admin' and bool(getattr(self, 'can_manage_skill', False)))

    @property
    def is_recruit_owner(self):
        return (self.employee_id or '').strip().lower() in RECRUIT_OWNER_IDS

    @property
    def has_recruit_access(self):
        """เจ้าของสองบัญชี หรือผู้ที่ถูกสองบัญชีนั้นเลือกเป็นผู้สรรหา เห็นฐานผู้สมัคร"""
        return self.is_recruit_owner or bool(getattr(self, 'can_manage_recruit', False))

    @property
    def is_hiring_manager(self):
        """เห็นผู้สมัครได้เฉพาะแผนกที่ได้รับมอบ ถ้าไม่ได้เป็นผู้สรรหาทั้งระบบ"""
        return bool((getattr(self, 'recruit_dept', None) or '').strip()) and not self.has_recruit_access

    @property
    def has_kaizen_supervisor_access(self):
        return self.is_superadmin or bool(self.can_review_kaizen)

    @property
    def kaizen_job_level(self):
        """Numeric JL/PC from AD jobTitle (0 if unknown)."""
        if not self.job_title:
            return 0
        s = str(self.job_title).strip()
        m = re.search(r'(?:jl|pc)\s*-?\s*(\d+)', s, re.I)
        if m:
            return int(m.group(1))
        m = re.fullmatch(r'(\d+)', s)
        return int(m.group(1)) if m else 0

    @property
    def has_kaizen_team_dashboard(self):
        """JL≥7 supervisors (or Kaizen supervisors/admins) can open team analytics."""
        return (
            self.is_superadmin
            or self.has_kaizen_supervisor_access
            or self.has_kaizen_access
            or self.kaizen_job_level >= 7
        )

    @property
    def is_lms_author(self):
        return self.has_lms_access or self.lms_sub_role == 'author'

    @property
    def is_lms_hr_viewer(self):
        return self.has_lms_access or self.lms_sub_role in ('hr_viewer', 'instructor')

    @property
    def is_lms_instructor(self):
        return self.has_lms_access or self.lms_sub_role == 'instructor'

    @property
    def has_admin_access(self):
        return self.is_superadmin or self.role == 'admin'

    transactions = db.relationship('TransactionLog', backref='user', lazy=True, cascade="all, delete-orphan")

    def __repr__(self):
        return f"<User {self.name} ({self.department}/{self.role})>"

class OilPeriod(db.Model):
    __tablename__ = 'oil_periods'
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(50), nullable=False) # e.g. "January 2026"
    start_date = db.Column(db.DateTime, nullable=False)
    end_date = db.Column(db.DateTime, nullable=False)
    month_year = db.Column(db.String(7), nullable=False) # e.g. "2026-01" for grouping
    is_active_period = db.Column(db.Boolean, default=True)

    def __repr__(self):
        return f"<Period {self.title}>"

class TransactionLog(db.Model):
    __tablename__ = 'transaction_logs'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    timestamp = db.Column(db.DateTime, nullable=False, default=datetime.now, index=True)
    status = db.Column(db.String(20), nullable=False, default='approved', index=True)
    location_info = db.Column(db.String(100)) # Store location name or pickup point
    period_month = db.Column(db.String(7), nullable=False) # e.g. "2026-01" to check quota

    def __repr__(self):
        return f"<Transaction {self.user_id} - {self.timestamp}>"

class QRCode(db.Model):
    __tablename__ = 'qr_codes'
    id = db.Column(db.Integer, primary_key=True)
    location = db.Column(db.String(100), nullable=False)
    token = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.now)
    is_active = db.Column(db.Boolean, default=True)

    def __repr__(self):
        return f"<QRCode {self.location}>"

class SpecialExemption(db.Model):
    """
    กรณีพิเศษสำหรับผู้ที่ตกหล่นในช่วงวันที่รับน้ำมัน
    Admin สามารถอนุมัติให้ user สามารถ Scan รับน้ำมันได้แม้ไม่อยู่ในช่วงเวลาปกติ
    """
    __tablename__ = 'special_exemptions'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    period_month = db.Column(db.String(7), nullable=False)  # e.g. "2026-01"
    reason = db.Column(db.String(200))  # เหตุผลที่อนุมัติ
    approved_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    approved_at = db.Column(db.DateTime, default=datetime.now)
    is_used = db.Column(db.Boolean, default=False)  # ใช้สิทธิ์แล้วหรือยัง
    used_at = db.Column(db.DateTime, nullable=True)  # วันที่ใช้สิทธิ์
    expires_at = db.Column(db.DateTime, nullable=True)  # วันหมดอายุ (optional)
    
    # Relationships
    # Use backref object to specify cascade options for the back reference
    user = db.relationship('User', foreign_keys=[user_id], backref=db.backref('exemptions', cascade='all, delete-orphan'))
    approver = db.relationship('User', foreign_keys=[approved_by])

    def __repr__(self):
        return f"<SpecialExemption {self.user_id} - {self.period_month}>"


class SystemSetting(db.Model):
    """ตั้งค่าระบบกลาง (key-value store)"""
    __tablename__ = 'system_settings'
    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(100), unique=True, nullable=False)
    value = db.Column(db.String(500), nullable=False, default='')
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    def __repr__(self):
        return f"<SystemSetting {self.key}={self.value}>"


class AllowedDomain(db.Model):
    """Domain Email ที่อนุญาตให้เข้าสู่ระบบ"""
    __tablename__ = 'allowed_domains'
    id = db.Column(db.Integer, primary_key=True)
    domain = db.Column(db.String(255), unique=True, nullable=False)  # e.g. cook.co.th
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.now)

    def __repr__(self):
        return f"<AllowedDomain {self.domain} active={self.is_active}>"


class AuditLog(db.Model):
    """บันทึกประวัติการกระทำของ Admin (Audit Trail)"""
    __tablename__ = 'audit_logs'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    action = db.Column(db.String(50), nullable=False)       # e.g. user.create, period.delete
    target_type = db.Column(db.String(50), nullable=True)    # e.g. User, Period, QRCode
    target_id = db.Column(db.Integer, nullable=True)
    details = db.Column(db.Text, nullable=True)              # JSON-encoded details
    ip_address = db.Column(db.String(45), nullable=True)
    timestamp = db.Column(db.DateTime, default=datetime.now, nullable=False)

    # Relationship
    user = db.relationship('User', backref=db.backref('audit_logs', lazy='dynamic'))

    def __repr__(self):
        return f"<AuditLog {self.action} by user {self.user_id} at {self.timestamp}>"


def log_action(action, target_type=None, target_id=None, details=None):
    """บันทึก Audit Log สำหรับการกระทำของ Admin"""
    from flask_login import current_user
    from flask import request as flask_request
    import json

    try:
        entry = AuditLog(
            user_id=current_user.id if current_user and current_user.is_authenticated else None,
            action=action,
            target_type=target_type,
            target_id=target_id,
            details=json.dumps(details, ensure_ascii=False) if details else None,
            ip_address=flask_request.remote_addr if flask_request else None
        )
        db.session.add(entry)
        db.session.commit()
    except Exception as e:
        print(f"[AuditLog] Failed to log action: {e}")
        db.session.rollback()


def _setting_cache():
    """แคชค่า SystemSetting ต่อ 1 request — context processor หลายตัวอ่านคีย์เดิมซ้ำทุกหน้า (4–8 query/หน้า)"""
    try:
        from flask import g, has_request_context
        if has_request_context():
            cache = getattr(g, '_system_setting_cache', None)
            if cache is None:
                cache = {}
                g._system_setting_cache = cache
            return cache
    except Exception:
        pass
    return None


# ค่าตั้งค่าระบบเปลี่ยนไม่บ่อย — จำทั้งตารางไว้ในโปรเซสสั้น ๆ
# ทุก commit ล้างค่านี้ทันที ดังนั้นหน้าถัดไปเห็นค่าใหม่ทันที
_SETTINGS_MEM = {'rows': None, 'ts': 0.0}
_SETTINGS_LOCK = threading.Lock()
_SETTINGS_TTL = 15.0


def invalidate_setting_cache(key=None):
    try:
        from flask import g, has_request_context
        if has_request_context():
            g._system_setting_loaded = False
            g._system_setting_failed = False
    except Exception:
        pass
    with _SETTINGS_LOCK:
        _SETTINGS_MEM['rows'] = None
        _SETTINGS_MEM['ts'] = 0.0
    cache = _setting_cache()
    if cache is None:
        return
    if key is None:
        cache.clear()
    else:
        cache.pop(key, None)


def _preload_settings(cache):
    """โหลด SystemSetting ทั้งตารางครั้งเดียว แล้วใช้ซ้ำระหว่างหน้าในช่วงสั้น ๆ"""
    from flask import g
    if getattr(g, '_system_setting_loaded', False):
        return True
    if getattr(g, '_system_setting_loading', False) or getattr(g, '_system_setting_failed', False):
        return False
    now = time.time()
    with _SETTINGS_LOCK:
        rows = _SETTINGS_MEM['rows']
        fresh = rows is not None and (now - _SETTINGS_MEM['ts']) < _SETTINGS_TTL
    if fresh:
        cache.update(rows)
        g._system_setting_loaded = True
        return True
    g._system_setting_loading = True
    try:
        loaded = {}
        for row in SystemSetting.query.all():
            loaded[row.key] = row.value
        with _SETTINGS_LOCK:
            _SETTINGS_MEM['rows'] = dict(loaded)
            _SETTINGS_MEM['ts'] = time.time()
        cache.update(loaded)
        g._system_setting_loaded = True
        return True
    except Exception:
        g._system_setting_failed = True
        return False
    finally:
        g._system_setting_loading = False


def _clear_setting_cache_before_commit(session):
    # ล้างแคชเฉพาะตอนที่แถว system_settings ถูกแก้จริง
    # การบันทึกอย่างอื่น (จองรถ, heartbeat) ไม่ทำให้ทุกหน้าไป query ค่าตั้งค่าใหม่
    try:
        pending = list(session.new) + list(session.dirty) + list(session.deleted)
    except Exception:
        invalidate_setting_cache()
        return
    for obj in pending:
        if getattr(obj, '__tablename__', None) == 'system_settings':
            invalidate_setting_cache()
            return


try:
    from sqlalchemy import event as _sa_event
    _sa_event.listen(db.session, 'before_commit', _clear_setting_cache_before_commit)
except Exception:  # pragma: no cover - ไม่ให้แอปล้มเพราะแคชเสริม
    pass


def get_setting(key, default=None):
    """ดึงค่าตั้งค่าระบบจาก SystemSetting table (แคชภายใน request)"""
    cache = _setting_cache()
    if cache is not None and _preload_settings(cache):
        if key in cache:
            value = cache[key]
            return default if value is None else value
        return default
    setting = SystemSetting.query.filter_by(key=key).first()
    value = setting.value if setting else None
    if cache is not None:
        cache[key] = value
    return default if value is None else value


def set_setting(key, value):
    """ตั้งค่าระบบใน SystemSetting table"""
    setting = SystemSetting.query.filter_by(key=key).first()
    if setting:
        setting.value = str(value)
    else:
        setting = SystemSetting(key=key, value=str(value))
        db.session.add(setting)
    db.session.commit()
    invalidate_setting_cache(key)
    try:
        from app.portal_branding import invalidate_portal_branding_cache
        invalidate_portal_branding_cache()
    except Exception:
        pass


class Car(db.Model):
    __tablename__ = 'cars'
    id = db.Column(db.Integer, primary_key=True)
    registration = db.Column(db.String(50), unique=True, nullable=False) # ทะเบียนรถ
    brand = db.Column(db.String(50), nullable=True) # ยี่ห้อ/รุ่น
    capacity = db.Column(db.Integer, nullable=True) # จำนวนที่นั่ง
    details = db.Column(db.Text, nullable=True) # รายละเอียดเพิ่มเติม เช่น สี, ประเภท
    image_path = db.Column(db.String(255), nullable=True) # รูปรถ
    is_active = db.Column(db.Boolean, default=True) # สถานะใช้งานได้/ไม่ได้
    
    bookings = db.relationship('CarBooking', backref='car', lazy=True, cascade="all, delete-orphan")

    def __repr__(self):
        return f"<Car {self.registration}>"


class CarBooking(db.Model):
    __tablename__ = 'car_bookings'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    booking_id = db.Column(db.String(30), unique=True, nullable=True) # Unique booking tracker
    car_id = db.Column(db.Integer, db.ForeignKey('cars.id'), nullable=True) # สามารถว่างได้ถ้าไม่ได้เลือกรถ
    custom_car_detail = db.Column(db.String(150), nullable=True) # กรณีรถจัดเองที่ไม่มีในระบบ
    title = db.Column(db.String(150), nullable=False) # หัวข้อการจอง
    purpose = db.Column(db.Text, nullable=False) # จุดประสงค์การใช้งาน/สถานที่
    
    # ข้อมูลผู้จองและการเดินทางเพิ่มเติม
    booker_phone = db.Column(db.String(20), nullable=True)
    need_driver = db.Column(db.Boolean, default=False)
    driver_name = db.Column(db.String(100), nullable=True)
    driver_phone = db.Column(db.String(20), nullable=True)  # เบอร์มือถือคนขับ
    # ผู้จองเลือกเมื่อระบุต้องการพนักงานขับ TVOP (เมนูหลายทางเลือก — เก็บรายละเอียดใน tvop_driver_choice)
    external_hire_requested = db.Column(db.Boolean, default=False)
    cancel_if_no_tvop_driver = db.Column(db.Boolean, default=False)
    google_maps_link = db.Column(db.String(512), nullable=True)  # เมื่อเลือกทางเลือก TVOP — ลิงก์ปลายทางจาก Google Maps (ให้แอดมิน)
    tvop_driver_choice = db.Column(db.String(32), nullable=True)  # hire_if_no_tvop | cancel_if_no_tvop | hire_with_driver (เมื่อ need_driver)

    start_time = db.Column(db.DateTime, nullable=False)
    end_time = db.Column(db.DateTime, nullable=False)
    
    # เวลาเข้า-ออกจริง (รปภ. เป็นคนกรอก)
    actual_start_time = db.Column(db.DateTime, nullable=True)
    actual_end_time = db.Column(db.DateTime, nullable=True)
    
    status = db.Column(db.String(20), nullable=False, default='pending') # pending, approved, rejected, cancelled
    reason = db.Column(db.Text, nullable=True) # เหตุผลการแก้ไข, ปฏิเสธ หรือยกเลิก
    approver_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    user = db.relationship('User', foreign_keys=[user_id], backref=db.backref('car_bookings', lazy=True))
    approver = db.relationship('User', foreign_keys=[approver_id])

    def __repr__(self):
        return f"<CarBooking {self.user_id} - {self.car_id} ({self.start_time} to {self.end_time})>"

class CompanyDriver(db.Model):
    """คนขับรถของบริษัท (Master data)"""
    __tablename__ = 'company_drivers'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    phone = db.Column(db.String(20), nullable=True)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.now)

    def __repr__(self):
        return f"<CompanyDriver {self.name}>"


class Notification(db.Model):
    __tablename__ = 'notifications'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True) # Null for broadcast/all admins
    title = db.Column(db.String(100), nullable=False)
    message = db.Column(db.Text, nullable=False)
    is_read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.now)
    link = db.Column(db.String(255), nullable=True) # URL to redirect to
    type = db.Column(db.String(50), default='info') # info, success, warning, error (for styling)
    
    # Optional relation to User to easily access recipient details
    user = db.relationship('User', foreign_keys=[user_id], backref=db.backref('notifications', lazy='dynamic', cascade="all, delete-orphan"))

    def __repr__(self):
        return f"<Notification {self.title} to User {self.user_id}>"


class NotificationRead(db.Model):
    """Per-user read tracking for broadcast notifications (user_id IS NULL on Notification)."""
    __tablename__ = 'notification_reads'
    id = db.Column(db.Integer, primary_key=True)
    notification_id = db.Column(db.Integer, db.ForeignKey('notifications.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    read_at = db.Column(db.DateTime, default=datetime.now)

    __table_args__ = (db.UniqueConstraint('notification_id', 'user_id', name='uq_notif_read_user'),)


# ============================================================
# LMS (Learning Management System) Models
# ============================================================

class LMSCategory(db.Model):
    """หมวดหมู่หลักสูตร"""
    __tablename__ = 'lms_categories'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False, unique=True)
    description = db.Column(db.String(255), nullable=True)
    icon = db.Column(db.String(50), default='fas fa-folder')  # FontAwesome icon class
    color = db.Column(db.String(20), default='#6366f1')  # Brand color
    order_index = db.Column(db.Integer, default=0)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.now)

    courses = db.relationship('LMSCourse', backref='category', lazy=True)

    def __repr__(self):
        return f"<LMSCategory {self.name}>"


class LMSCourse(db.Model):
    """หลักสูตร"""
    __tablename__ = 'lms_courses'
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=True)
    short_description = db.Column(db.String(300), nullable=True)
    thumbnail_url = db.Column(db.String(500), nullable=True)
    category_id = db.Column(db.Integer, db.ForeignKey('lms_categories.id'), nullable=True)
    difficulty = db.Column(db.String(20), default='beginner')  # beginner, intermediate, advanced
    estimated_hours = db.Column(db.Float, default=0)
    is_published = db.Column(db.Boolean, default=False)
    is_featured = db.Column(db.Boolean, default=False)
    is_mandatory = db.Column(db.Boolean, default=False)
    is_archived = db.Column(db.Boolean, default=False)
    prerequisite_course_id = db.Column(db.Integer, db.ForeignKey('lms_courses.id'), nullable=True)
    preview_token = db.Column(db.String(64), nullable=True, unique=True)
    scheduled_publish_at = db.Column(db.DateTime, nullable=True)
    mandatory_targets_json = db.Column(db.Text, nullable=True)
    ac_mode = db.Column(db.String(20), default='global')  # global, custom, off
    ac_config_json = db.Column(db.Text, nullable=True)
    # inherit = use global ac_sequential_lessons; sequential = lock order; free = allow skip
    lesson_access_mode = db.Column(db.String(20), default='inherit')
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    lessons = db.relationship('LMSLesson', backref='course', lazy=True, cascade="all, delete-orphan",
                              order_by='LMSLesson.order_index')
    enrollments = db.relationship('LMSEnrollment', backref='course', lazy=True, cascade="all, delete-orphan")
    ratings = db.relationship('LMSCourseRating', backref='course', lazy=True, cascade="all, delete-orphan")
    creator = db.relationship('User', foreign_keys=[created_by])
    prerequisite = db.relationship('LMSCourse', remote_side='LMSCourse.id', foreign_keys=[prerequisite_course_id])

    @property
    def avg_rating(self):
        if not self.ratings:
            return 0
        return round(sum(r.score for r in self.ratings) / len(self.ratings), 1)

    @property
    def total_lessons(self):
        return len(self.lessons)

    @property
    def total_enrolled(self):
        return len(self.enrollments)

    def __repr__(self):
        return f"<LMSCourse {self.title}>"

    @property
    def computed_duration_minutes(self):
        """Sum of lesson durations (prefers synced video length)."""
        total = 0
        for lesson in self.lessons:
            total += lesson.display_duration_minutes
        return total

    @property
    def display_estimated_hours(self):
        """Hours label for UI — prefers summed lesson time when larger than stored estimate."""
        computed_h = self.computed_duration_minutes / 60.0
        stored = float(self.estimated_hours or 0)
        hours = max(computed_h, stored) if (computed_h or stored) else 0
        if hours <= 0:
            return None
        if hours < 1:
            return f'{int(round(self.computed_duration_minutes))} นาที'
        if abs(hours - round(hours)) < 0.05:
            return f'{int(round(hours))} ชม.'
        return f'{hours:.1f} ชม.'

    @property
    def display_thumbnail_url(self):
        """Course cover, or first lesson cover / YouTube thumb if the course has none."""
        if self.thumbnail_url:
            return self.thumbnail_url
        lessons = sorted(self.lessons or [], key=lambda l: (l.order_index or 0, l.id or 0))
        for lesson in lessons:
            url = lesson.display_thumbnail_url
            if url:
                return url
        return None


class LMSLesson(db.Model):
    """บทเรียน"""
    __tablename__ = 'lms_lessons'
    id = db.Column(db.Integer, primary_key=True)
    course_id = db.Column(db.Integer, db.ForeignKey('lms_courses.id'), nullable=False)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=True)
    video_url = db.Column(db.String(500), nullable=True)  # SharePoint/OneDrive embed URL
    video_type = db.Column(db.String(20), default='sharepoint')  # sharepoint, youtube, canva, direct, google_drive
    duration_minutes = db.Column(db.Integer, default=0)  # Duration in minutes
    video_duration_seconds = db.Column(db.Integer, nullable=True)  # Actual clip length (YouTube/MP4)
    order_index = db.Column(db.Integer, default=0)
    is_preview = db.Column(db.Boolean, default=False)  # Free preview lesson
    content_type = db.Column(db.String(20), default='video')  # video, article, document, link, checklist
    article_body = db.Column(db.Text, nullable=True)
    document_path = db.Column(db.String(500), nullable=True)
    external_url = db.Column(db.String(500), nullable=True)
    resources_json = db.Column(db.Text, nullable=True)
    checklist_json = db.Column(db.Text, nullable=True)
    thumbnail_url = db.Column(db.String(500), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.now)

    progress_records = db.relationship('LMSProgress', backref='lesson', lazy=True, cascade="all, delete-orphan")

    @property
    def display_duration_minutes(self):
        if self.video_duration_seconds and self.video_duration_seconds > 0:
            return max(1, (int(self.video_duration_seconds) + 59) // 60)
        return max(int(self.duration_minutes or 0), 1)

    @property
    def display_duration_seconds(self):
        if self.video_duration_seconds and self.video_duration_seconds > 0:
            return int(self.video_duration_seconds)
        return self.display_duration_minutes * 60

    @property
    def display_duration_label(self):
        """Exact clip clock when known (3:22), otherwise rounded minutes."""
        if self.video_duration_seconds and self.video_duration_seconds > 0:
            sec = int(self.video_duration_seconds)
            return f'{sec // 60}:{sec % 60:02d}'
        return f'{self.display_duration_minutes} นาที'

    @property
    def display_thumbnail_url(self):
        """Stored lesson cover, YouTube poster, or Canva screen image."""
        if self.thumbnail_url:
            return self.thumbnail_url
        vid = None
        for url in (self.video_url, self.external_url):
            if not url:
                continue
            m = re.search(r'(?:v=|/embed/|youtu\.be/|shorts/)([A-Za-z0-9_-]{11})', url)
            if m:
                vid = m.group(1)
                break
            cm = re.search(
                r'(?:https?://)?(?:www\.)?canva\.com/design/([A-Za-z0-9_-]+)/([A-Za-z0-9_-]+)',
                url, re.I,
            )
            if cm:
                return f'https://www.canva.com/design/{cm.group(1)}/{cm.group(2)}/screen'
        if vid:
            return f'https://i.ytimg.com/vi/{vid}/hqdefault.jpg'
        return None

    def __repr__(self):
        return f"<LMSLesson {self.title}>"


class LMSEnrollment(db.Model):
    """การลงทะเบียนเรียน"""
    __tablename__ = 'lms_enrollments'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    course_id = db.Column(db.Integer, db.ForeignKey('lms_courses.id'), nullable=False)
    enrolled_at = db.Column(db.DateTime, default=datetime.now)
    completed_at = db.Column(db.DateTime, nullable=True)
    status = db.Column(db.String(20), default='in_progress')  # in_progress, completed
    enrollment_source = db.Column(db.String(20), default='self')  # self, assigned
    due_date = db.Column(db.DateTime, nullable=True)

    @property
    def is_assigned(self):
        return (self.enrollment_source or 'self') == 'assigned'

    @property
    def is_overdue(self):
        """Overdue after the due calendar day ends (date-only assigns count through that day)."""
        if not self.due_date or self.status == 'completed':
            return False
        due_day = self.due_date.date() if hasattr(self.due_date, 'date') else self.due_date
        from datetime import date as _date
        return _date.today() > due_day

    user = db.relationship('User', foreign_keys=[user_id], backref=db.backref('lms_enrollments', lazy=True))

    # Unique constraint: one enrollment per user per course
    __table_args__ = (db.UniqueConstraint('user_id', 'course_id', name='uq_enrollment_user_course'),)

    @property
    def progress_percent(self):
        """Calculate overall progress percentage based on video position reached"""
        course = LMSCourse.query.get(self.course_id)
        if not course or not course.lessons:
            return 0

        total_pct = 0

        for lesson in course.lessons:
            prog = LMSProgress.query.filter_by(
                user_id=self.user_id, lesson_id=lesson.id
            ).first()
            if not prog:
                continue
            if prog.status == 'completed':
                total_pct += 100
            else:
                if lesson.video_duration_seconds and lesson.video_duration_seconds > 0:
                    total_sec = int(lesson.video_duration_seconds)
                else:
                    total_sec = max(int(lesson.duration_minutes or 0), 1) * 60
                watch_pct = (prog.watch_seconds or 0) / total_sec * 100
                pos_pct = (prog.max_position or 0) / total_sec * 100
                total_pct += min(100, max(watch_pct, pos_pct))

        return round(total_pct / len(course.lessons))

    def __repr__(self):
        return f"<LMSEnrollment user={self.user_id} course={self.course_id}>"


class LMSProgress(db.Model):
    """ความก้าวหน้าแต่ละบทเรียน"""
    __tablename__ = 'lms_progress'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    lesson_id = db.Column(db.Integer, db.ForeignKey('lms_lessons.id'), nullable=False)
    last_position = db.Column(db.Integer, default=0)  # Last second watched
    max_position = db.Column(db.Integer, default=0)  # Maximum second reached (for seekbar lock)
    watch_seconds = db.Column(db.Integer, default=0)  # Total seconds actively watched
    status = db.Column(db.String(20), default='not_started')  # not_started, in_progress, completed
    started_at = db.Column(db.DateTime, nullable=True)
    completed_at = db.Column(db.DateTime, nullable=True)
    link_opened_at = db.Column(db.DateTime, nullable=True)  # First tracked click to external lesson URL
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    user = db.relationship('User', foreign_keys=[user_id])

    __table_args__ = (db.UniqueConstraint('user_id', 'lesson_id', name='uq_progress_user_lesson'),)

    def __repr__(self):
        return f"<LMSProgress user={self.user_id} lesson={self.lesson_id} status={self.status}>"


class LMSCertificate(db.Model):
    """ใบประกาศนียบัตร"""
    __tablename__ = 'lms_certificates'
    __table_args__ = (
        db.UniqueConstraint('user_id', 'course_id', name='uq_lms_cert_user_course'),
    )
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    course_id = db.Column(db.Integer, db.ForeignKey('lms_courses.id'), nullable=False)
    cert_code = db.Column(db.String(50), unique=True, nullable=False)  # Unique verification code
    issue_date = db.Column(db.DateTime, default=datetime.now)

    user = db.relationship('User', foreign_keys=[user_id], backref=db.backref('lms_certificates', lazy=True))
    course = db.relationship('LMSCourse', foreign_keys=[course_id])

    def __repr__(self):
        return f"<LMSCertificate {self.cert_code}>"


class LMSCourseRating(db.Model):
    """Feedback / Rating หลักสูตร"""
    __tablename__ = 'lms_course_ratings'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    course_id = db.Column(db.Integer, db.ForeignKey('lms_courses.id'), nullable=False)
    score = db.Column(db.Integer, nullable=False)  # 1-5
    comment = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.now)

    user = db.relationship('User', foreign_keys=[user_id])

    __table_args__ = (db.UniqueConstraint('user_id', 'course_id', name='uq_rating_user_course'),)

    def __repr__(self):
        return f"<LMSCourseRating user={self.user_id} course={self.course_id} score={self.score}>"


class LMSBadge(db.Model):
    """เหรียญตราดิจิทัล"""
    __tablename__ = 'lms_badges'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.String(255), nullable=True)
    icon = db.Column(db.String(50), default='fas fa-award')
    color = db.Column(db.String(20), default='#f59e0b')
    criteria_type = db.Column(db.String(50), default='category_complete')  # category_complete, courses_count, hours
    criteria_value = db.Column(db.String(100), nullable=True)  # e.g. category_id or count
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.now)

    user_badges = db.relationship('LMSUserBadge', backref='badge', lazy=True, cascade="all, delete-orphan")

    def __repr__(self):
        return f"<LMSBadge {self.name}>"


class LMSUserBadge(db.Model):
    """Badge ที่ user ได้รับ"""
    __tablename__ = 'lms_user_badges'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    badge_id = db.Column(db.Integer, db.ForeignKey('lms_badges.id'), nullable=False)
    earned_at = db.Column(db.DateTime, default=datetime.now)

    user = db.relationship('User', foreign_keys=[user_id], backref=db.backref('lms_badges_earned', lazy=True))

    __table_args__ = (db.UniqueConstraint('user_id', 'badge_id', name='uq_user_badge'),)

    def __repr__(self):
        return f"<LMSUserBadge user={self.user_id} badge={self.badge_id}>"


class LMSLearningPath(db.Model):
    """Learning Path — ชุดหลักสูตรต่อเนื่อง"""
    __tablename__ = 'lms_learning_paths'
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=True)
    icon = db.Column(db.String(50), default='fas fa-route')
    color = db.Column(db.String(20), default='#8b5cf6')
    is_published = db.Column(db.Boolean, default=False)
    target_personal_classes = db.Column(db.Text, nullable=True)  # comma-separated PC values
    created_at = db.Column(db.DateTime, default=datetime.now)

    path_courses = db.relationship('LMSPathCourse', backref='learning_path', lazy=True,
                                   cascade="all, delete-orphan", order_by='LMSPathCourse.order_index')

    def __repr__(self):
        return f"<LMSLearningPath {self.title}>"


class LMSPathCourse(db.Model):
    """ลำดับ Course ใน Learning Path"""
    __tablename__ = 'lms_path_courses'
    id = db.Column(db.Integer, primary_key=True)
    path_id = db.Column(db.Integer, db.ForeignKey('lms_learning_paths.id'), nullable=False)
    course_id = db.Column(db.Integer, db.ForeignKey('lms_courses.id'), nullable=False)
    order_index = db.Column(db.Integer, default=0)

    course = db.relationship('LMSCourse', foreign_keys=[course_id])

    def __repr__(self):
        return f"<LMSPathCourse path={self.path_id} course={self.course_id}>"


class LMSNotification(db.Model):
    """LMS Notification — ระบบแจ้งเตือน"""
    __tablename__ = 'lms_notifications'
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    message = db.Column(db.Text, nullable=False)
    type = db.Column(db.String(30), default='info')  # info, success, warning, course, badge, system
    icon = db.Column(db.String(50), default='fas fa-bell')
    color = db.Column(db.String(20), default='#6366f1')
    action_url = db.Column(db.String(500), nullable=True)  # optional link to navigate to

    # Target audience
    target = db.Column(db.String(20), default='all')  # all, user, admin, superadmin
    to_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)  # specific user (null=broadcast)

    # Meta
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.now)
    is_active = db.Column(db.Boolean, default=True)

    creator = db.relationship('User', foreign_keys=[created_by])

    def __repr__(self):
        return f"<LMSNotification {self.title}>"


class LMSNotificationRead(db.Model):
    """Tracking which notifications a user has read"""
    __tablename__ = 'lms_notification_reads'
    id = db.Column(db.Integer, primary_key=True)
    notification_id = db.Column(db.Integer, db.ForeignKey('lms_notifications.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    read_at = db.Column(db.DateTime, default=datetime.now)

    __table_args__ = (db.UniqueConstraint('notification_id', 'user_id', name='uq_notif_user_read'),)


class LMSSettings(db.Model):
    """LMS Settings — key-value config store"""
    __tablename__ = 'lms_settings'
    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(100), unique=True, nullable=False)
    value = db.Column(db.String(500), nullable=True)
    description = db.Column(db.String(255), nullable=True)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    @staticmethod
    def get(key, default=None):
        s = LMSSettings.query.filter_by(key=key).first()
        return s.value if s else default

    @staticmethod
    def set(key, value, description=None):
        s = LMSSettings.query.filter_by(key=key).first()
        if s:
            s.value = str(value)
            if description:
                s.description = description
        else:
            s = LMSSettings(key=key, value=str(value), description=description)
            db.session.add(s)
        db.session.commit()
        return s

    def __repr__(self):
        return f"<LMSSettings {self.key}={self.value}>"


class LMSQuiz(db.Model):
    """Quiz — pre-test / post-test per course"""
    __tablename__ = 'lms_quizzes'
    id = db.Column(db.Integer, primary_key=True)
    course_id = db.Column(db.Integer, db.ForeignKey('lms_courses.id'), nullable=False)
    lesson_id = db.Column(db.Integer, db.ForeignKey('lms_lessons.id'), nullable=True)
    quiz_type = db.Column(db.String(30), nullable=False)  # pre_test, post_test, lesson_N
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=True)
    time_limit_minutes = db.Column(db.Integer, default=0)  # 0 = no limit
    passing_score = db.Column(db.Integer, default=60)  # percentage
    max_attempts = db.Column(db.Integer, default=0)  # 0 = unlimited
    is_required = db.Column(db.Boolean, default=True)  # enforce pre/post test
    randomize_mode = db.Column(db.String(20), default='none')  # none, shuffle, random
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.now)

    course = db.relationship('LMSCourse', backref=db.backref('quizzes', lazy=True, cascade="all, delete-orphan"))
    questions = db.relationship('LMSQuizQuestion', backref='quiz', lazy=True,
                                cascade="all, delete-orphan", order_by='LMSQuizQuestion.order_index')
    attempts = db.relationship('LMSQuizAttempt', backref='quiz', lazy=True, cascade="all, delete-orphan")

    __table_args__ = (db.UniqueConstraint('course_id', 'quiz_type', name='uq_quiz_course_type'),)

    def __repr__(self):
        return f"<LMSQuiz {self.quiz_type} for course={self.course_id}>"


class LMSQuizQuestion(db.Model):
    """Quiz Question — multiple choice (4 options)"""
    __tablename__ = 'lms_quiz_questions'
    id = db.Column(db.Integer, primary_key=True)
    quiz_id = db.Column(db.Integer, db.ForeignKey('lms_quizzes.id'), nullable=False)
    question_text = db.Column(db.Text, nullable=False)
    option_a = db.Column(db.String(500), nullable=False)
    option_b = db.Column(db.String(500), nullable=False)
    option_c = db.Column(db.String(500), nullable=False)
    option_d = db.Column(db.String(500), nullable=False)
    correct_answer = db.Column(db.String(10), nullable=False)  # a, b, c, d or comma for multi
    question_type = db.Column(db.String(20), default='mc_single')  # mc_single, mc_multi, true_false
    correct_answers_json = db.Column(db.Text, nullable=True)
    bank_category = db.Column(db.String(100), nullable=True)
    bank_item_id = db.Column(db.Integer, db.ForeignKey('lms_question_bank.id'), nullable=True)
    explanation = db.Column(db.Text, nullable=True)
    order_index = db.Column(db.Integer, default=0)

    def __repr__(self):
        return f"<LMSQuizQuestion {self.id} quiz={self.quiz_id}>"


class LMSQuizAttempt(db.Model):
    """Quiz Attempt — user's test results"""
    __tablename__ = 'lms_quiz_attempts'
    id = db.Column(db.Integer, primary_key=True)
    quiz_id = db.Column(db.Integer, db.ForeignKey('lms_quizzes.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    score = db.Column(db.Integer, default=0)  # number of correct answers
    total_questions = db.Column(db.Integer, default=0)
    score_percent = db.Column(db.Float, default=0)
    passed = db.Column(db.Boolean, default=False)
    answers_json = db.Column(db.Text, nullable=True)  # JSON: {question_id: selected_answer}
    started_at = db.Column(db.DateTime, default=datetime.now)
    completed_at = db.Column(db.DateTime, nullable=True)

    user = db.relationship('User', foreign_keys=[user_id])

    def __repr__(self):
        return f"<LMSQuizAttempt user={self.user_id} quiz={self.quiz_id} score={self.score_percent}%>"


class VideoHeartbeat(db.Model):
    """
    Anti-Cheat: Transient heartbeat tracking per video session.
    Stores server-side timestamps to detect time-skipping cheats by comparing
    real wall-clock elapsed time vs client-reported video progress.
    
    SECURITY NOTES:
    - For HLS Streaming: Consider using hls.js with Video.js for chunked delivery.
      This prevents users from downloading the full video file and allows token-based
      access to individual segments (e.g., /video/segment_001.ts?token=SIGNED_TOKEN).
    - For Signed URLs: Generate time-limited, HMAC-signed URLs on the server for each
      video segment request. Example: url = f"/stream/{video_id}/{segment}?expires={ts}&sig={hmac_sign(ts)}"
      Verify signature + expiry on each request to prevent URL sharing.
    """
    __tablename__ = 'video_heartbeats'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    lesson_id = db.Column(db.Integer, db.ForeignKey('lms_lessons.id'), nullable=False)
    session_token = db.Column(db.String(64), nullable=False, index=True)
    last_heartbeat_at = db.Column(db.DateTime, default=datetime.now)
    last_client_time = db.Column(db.Float, default=0)  # Video second reported by client
    cheat_flags = db.Column(db.Integer, default=0)  # Count of suspicious heartbeats
    created_at = db.Column(db.DateTime, default=datetime.now)

    user = db.relationship('User', foreign_keys=[user_id])

    def __repr__(self):
        return f"<VideoHeartbeat user={self.user_id} lesson={self.lesson_id} token={self.session_token[:8]}>"


class LMSPathEnrollment(db.Model):
    """Learning path enrollment"""
    __tablename__ = 'lms_path_enrollments'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    path_id = db.Column(db.Integer, db.ForeignKey('lms_learning_paths.id'), nullable=False)
    enrolled_at = db.Column(db.DateTime, default=datetime.now)
    completed_at = db.Column(db.DateTime, nullable=True)
    status = db.Column(db.String(20), default='in_progress')
    __table_args__ = (db.UniqueConstraint('user_id', 'path_id', name='uq_path_enrollment'),)
    user = db.relationship('User', foreign_keys=[user_id])
    path = db.relationship('LMSLearningPath', backref=db.backref('enrollments', lazy=True))


class LMSPathCertificate(db.Model):
    """Certificate for completing a learning path"""
    __tablename__ = 'lms_path_certificates'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    path_id = db.Column(db.Integer, db.ForeignKey('lms_learning_paths.id'), nullable=False)
    cert_code = db.Column(db.String(50), unique=True, nullable=False)
    issue_date = db.Column(db.DateTime, default=datetime.now)
    __table_args__ = (db.UniqueConstraint('user_id', 'path_id', name='uq_path_cert_user'),)
    user = db.relationship('User', foreign_keys=[user_id])
    path = db.relationship('LMSLearningPath', foreign_keys=[path_id])


class LMSDiscussion(db.Model):
    """Course Q&A thread"""
    __tablename__ = 'lms_discussions'
    id = db.Column(db.Integer, primary_key=True)
    course_id = db.Column(db.Integer, db.ForeignKey('lms_courses.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    lesson_id = db.Column(db.Integer, db.ForeignKey('lms_lessons.id'), nullable=True)
    title = db.Column(db.String(300), nullable=False)
    body = db.Column(db.Text, nullable=False)
    is_pinned = db.Column(db.Boolean, default=False)
    is_resolved = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.now)
    user = db.relationship('User', foreign_keys=[user_id])
    course = db.relationship('LMSCourse', foreign_keys=[course_id])
    replies = db.relationship('LMSDiscussionReply', backref='thread', lazy=True, cascade='all, delete-orphan')


class LMSDiscussionReply(db.Model):
    __tablename__ = 'lms_discussion_replies'
    id = db.Column(db.Integer, primary_key=True)
    thread_id = db.Column(db.Integer, db.ForeignKey('lms_discussions.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    body = db.Column(db.Text, nullable=False)
    is_instructor = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.now)
    user = db.relationship('User', foreign_keys=[user_id])


class LMSCourseVersion(db.Model):
    """Course version snapshot for rollback"""
    __tablename__ = 'lms_course_versions'
    id = db.Column(db.Integer, primary_key=True)
    course_id = db.Column(db.Integer, db.ForeignKey('lms_courses.id'), nullable=False)
    version_num = db.Column(db.Integer, nullable=False)
    snapshot_json = db.Column(db.Text, nullable=False)
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.now)
    course = db.relationship('LMSCourse', foreign_keys=[course_id])


class LMSAntiCheatEvent(db.Model):
    """Anti-cheat incident log"""
    __tablename__ = 'lms_anticheat_events'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    course_id = db.Column(db.Integer, db.ForeignKey('lms_courses.id'), nullable=True)
    lesson_id = db.Column(db.Integer, db.ForeignKey('lms_lessons.id'), nullable=True)
    event_type = db.Column(db.String(50), nullable=False)
    details_json = db.Column(db.Text, nullable=True)
    severity = db.Column(db.String(20), default='warning')
    created_at = db.Column(db.DateTime, default=datetime.now)
    user = db.relationship('User', foreign_keys=[user_id])


class LMSProctorSession(db.Model):
    """Light proctoring session metadata"""
    __tablename__ = 'lms_proctor_sessions'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    lesson_id = db.Column(db.Integer, db.ForeignKey('lms_lessons.id'), nullable=False)
    device_fingerprint = db.Column(db.String(128), nullable=True)
    ip_address = db.Column(db.String(45), nullable=True)
    verify_photo_path = db.Column(db.String(500), nullable=True)
    fullscreen_ok = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.now)
    user = db.relationship('User', foreign_keys=[user_id])


class LMSQuestionBankItem(db.Model):
    """Reusable question bank"""
    __tablename__ = 'lms_question_bank'
    id = db.Column(db.Integer, primary_key=True)
    course_id = db.Column(db.Integer, db.ForeignKey('lms_courses.id'), nullable=True)
    topic_id = db.Column(db.Integer, db.ForeignKey('lms_question_topics.id'), nullable=True)
    category = db.Column(db.String(100), nullable=True)  # legacy / free tag
    question_text = db.Column(db.Text, nullable=False)
    question_type = db.Column(db.String(20), default='mc_single')
    option_a = db.Column(db.String(500), nullable=False)
    option_b = db.Column(db.String(500), nullable=False)
    option_c = db.Column(db.String(500), nullable=True)
    option_d = db.Column(db.String(500), nullable=True)
    correct_answer = db.Column(db.String(10), nullable=False)
    correct_answers_json = db.Column(db.Text, nullable=True)
    explanation = db.Column(db.Text, nullable=True)
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.now)

    course = db.relationship('LMSCourse', foreign_keys=[course_id])
    topic = db.relationship('LMSQuestionTopic', backref='bank_items', foreign_keys=[topic_id])


class LMSQuestionTopic(db.Model):
    """หมวดเนื้อหาคำถาม — แยกตามหลักสูตร"""
    __tablename__ = 'lms_question_topics'
    id = db.Column(db.Integer, primary_key=True)
    course_id = db.Column(db.Integer, db.ForeignKey('lms_courses.id'), nullable=True)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.String(255), nullable=True)
    color = db.Column(db.String(20), default='#6366f1')
    order_index = db.Column(db.Integer, default=0)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.now)

    course = db.relationship('LMSCourse', foreign_keys=[course_id])


# ============================================================
# Oil Sales Welfare (สั่งซื้อน้ำมันราคาพิเศษ) Models
# ============================================================

class OilPackage(db.Model):
    """แพ็กเกจน้ำมันราคาพิเศษ (ล็อค 6 ประเภท, ขนาด 1 ลิตร, 6 ขวด/แพ็กเกจ)"""
    __tablename__ = 'oil_packages'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)          # e.g. "ถั่วเหลือง 6 ขวด"
    description = db.Column(db.String(255), nullable=True)    # รายละเอียดเพิ่มเติม
    price = db.Column(db.Float, nullable=False, default=0)    # ราคาล็อค (บาท)
    items_json = db.Column(db.Text, nullable=False, default='[]')  # JSON: [{"oil_type":"ถั่วเหลือง","qty":6}]
    icon = db.Column(db.String(50), default='fas fa-oil-can') # FontAwesome icon
    color = db.Column(db.String(20), default='#f59e0b')       # Accent color
    is_active = db.Column(db.Boolean, default=True)
    order_index = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.now)

    def __repr__(self):
        return f"<OilPackage {self.name} ฿{self.price}>"


class OilProduct(db.Model):
    """สินค้าน้ำมันพืช"""
    __tablename__ = 'oil_products'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)  # e.g. ถั่วเหลือง, ทานตะวัน, คาโนล่า
    description = db.Column(db.String(255), nullable=True)
    price_per_bottle = db.Column(db.Float, nullable=False, default=0)  # ราคาต่อขวด
    price_per_box = db.Column(db.Float, nullable=False, default=0)  # ราคาต่อหีบ
    bottles_per_box = db.Column(db.Integer, default=12)  # จำนวนขวดต่อหีบ
    image_url = db.Column(db.String(500), nullable=True)
    is_active = db.Column(db.Boolean, default=True)
    bottle_enabled = db.Column(db.Boolean, default=True)   # เปิดขายรายขวด
    box_enabled = db.Column(db.Boolean, default=True)      # เปิดขายรายหีบ
    auto_lock_qty = db.Column(db.Boolean, default=True)    # ล็อกจำนวนขวดอัตโนมัติตามโควต้า
    locked_variant_id = db.Column(db.Integer, db.ForeignKey('oil_product_variants.id'), nullable=True)  # ล็อกขนาดขวด
    is_selling = db.Column(db.Boolean, default=True)       # เปิด/หยุดขายรายสินค้า
    bottle_size = db.Column(db.String(50), nullable=True, default='1 ลิตร')  # ขนาดขวด
    order_index = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.now)

    def __repr__(self):
        return f"<OilProduct {self.name}>"


class OilProductVariant(db.Model):
    """ขนาดขวดสินค้า + ราคาแยกตามขนาด"""
    __tablename__ = 'oil_product_variants'
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey('oil_products.id'), nullable=False)
    size_label = db.Column(db.String(50), nullable=False)  # e.g. "500 มล.", "1 ลิตร"
    price_per_bottle = db.Column(db.Float, nullable=False, default=0)
    price_per_box = db.Column(db.Float, nullable=False, default=0)
    is_default = db.Column(db.Boolean, default=False)
    order_index = db.Column(db.Integer, default=0)

    product = db.relationship('OilProduct', foreign_keys=[product_id], backref=db.backref('variants', lazy=True, order_by='OilProductVariant.order_index'))

    def __repr__(self):
        return f"<OilProductVariant {self.product_id}:{self.size_label}>"


class OilBoxProduct(db.Model):
    """สินค้าน้ำมันหีบ — แยกจาก OilProduct โดยสิ้นเชิง"""
    __tablename__ = 'oil_box_products'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)       # เช่น "ขนาด 1 ลิตร ถั่วเหลือง"
    oil_type = db.Column(db.String(50), nullable=False)    # เช่น "ถั่วเหลือง", "ทานตะวัน", "คาโนล่า"
    size_label = db.Column(db.String(50), nullable=False)  # เช่น "1 ลิตร", "470 มิลลิลิตร"
    unit = db.Column(db.String(20), nullable=False, default='หีบ')  # "หีบ" หรือ "ชิ้น"
    price_per_box = db.Column(db.Float, nullable=False, default=0)
    is_active = db.Column(db.Boolean, default=True)
    order_index = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.now)

    def __repr__(self):
        return f"<OilBoxProduct {self.name}>"

class OilSalesPeriod(db.Model):
    """รอบเปิดขายน้ำมัน (แยกจาก OilPeriod สวัสดิการ)"""
    __tablename__ = 'oil_sales_periods'
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(100), nullable=False)
    start_date = db.Column(db.DateTime, nullable=False)
    end_date = db.Column(db.DateTime, nullable=False)
    month_year = db.Column(db.String(7), nullable=False)  # e.g. "2026-03"
    qr_image_path = db.Column(db.String(500), nullable=True)  # QR code for payment
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.now)

    orders = db.relationship('OilSalesOrder', backref='period', lazy=True)

    def __repr__(self):
        return f"<OilSalesPeriod {self.title}>"


class OilPickupRound(db.Model):
    """รอบเปิดรับของที่หน้างาน"""
    __tablename__ = 'oil_pickup_rounds'
    id = db.Column(db.Integer, primary_key=True)
    period_id = db.Column(db.Integer, db.ForeignKey('oil_sales_periods.id'), nullable=True)
    title = db.Column(db.String(100), nullable=False)  # e.g. "รอบที่ 1"
    pickup_start_date = db.Column(db.Date, nullable=False)
    pickup_end_date = db.Column(db.Date, nullable=False)
    start_time = db.Column(db.String(5), nullable=False, default='08:00')  # HH:MM
    end_time = db.Column(db.String(5), nullable=False, default='16:00')
    location = db.Column(db.String(200), nullable=True, default='')
    max_slots = db.Column(db.Integer, default=0)  # 0 = unlimited
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.now)

    period = db.relationship('OilSalesPeriod', backref=db.backref('pickup_rounds', lazy=True))

    @property
    def booked_count(self):
        """จำนวนคนที่จองรอบนี้แล้ว (ไม่นับ cancelled)"""
        return OilSalesOrder.query.filter(
            OilSalesOrder.pickup_round_id == self.id,
            OilSalesOrder.status.in_(['pending', 'paid', 'received'])
        ).count()

    @property
    def slots_left(self):
        if self.max_slots <= 0:
            return -1  # unlimited
        return max(0, self.max_slots - self.booked_count)

    def __repr__(self):
        return f"<OilPickupRound {self.title} {self.pickup_start_date}-{self.pickup_end_date}>"


class OilSalesOrder(db.Model):
    """คำสั่งซื้อน้ำมัน"""
    __tablename__ = 'oil_sales_orders'
    id = db.Column(db.Integer, primary_key=True)
    order_no = db.Column(db.String(30), unique=True, nullable=False)  # e.g. OS-2026030001
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    period_id = db.Column(db.Integer, db.ForeignKey('oil_sales_periods.id'), nullable=True)
    
    # Status flow: pending → paid → received (or cancelled)
    status = db.Column(db.String(20), nullable=False, default='pending')
    total_amount = db.Column(db.Float, default=0)
    package_id = db.Column(db.Integer, db.ForeignKey('oil_packages.id'), nullable=True)  # แพ็กเกจที่เลือก
    
    # Payment info
    payment_ref = db.Column(db.String(100), nullable=True)
    slip_image_path = db.Column(db.String(500), nullable=True)  # User-uploaded payment slip
    paid_at = db.Column(db.DateTime, nullable=True)
    paid_confirmed_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    
    # Receive info
    received_at = db.Column(db.DateTime, nullable=True)
    received_confirmed_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    received_confirmed_by_staff = db.Column(db.String(100), nullable=True)  # ชื่อเจ้าหน้าที่ (non-login staff)
    
    # Cancellation
    cancelled_at = db.Column(db.DateTime, nullable=True)
    cancel_reason = db.Column(db.String(255), nullable=True)
    
    # Pickup verification (anti-fraud QR)
    pickup_token = db.Column(db.String(64), unique=True, nullable=True)
    pickup_token_expires = db.Column(db.DateTime, nullable=True)
    
    # Pickup round
    pickup_round_id = db.Column(db.Integer, db.ForeignKey('oil_pickup_rounds.id'), nullable=True)
    
    created_at = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    # Relationships
    user = db.relationship('User', foreign_keys=[user_id], backref=db.backref('oil_sales_orders', lazy=True))
    payment_confirmer = db.relationship('User', foreign_keys=[paid_confirmed_by])
    receive_confirmer = db.relationship('User', foreign_keys=[received_confirmed_by])
    items = db.relationship('OilSalesOrderItem', backref='order', lazy=True, cascade="all, delete-orphan")
    pickup_round = db.relationship('OilPickupRound', foreign_keys=[pickup_round_id], backref=db.backref('orders', lazy=True))
    package = db.relationship('OilPackage', foreign_keys=[package_id])

    def __repr__(self):
        return f"<OilSalesOrder {self.order_no} status={self.status}>"


class OilSalesOrderItem(db.Model):
    """รายการสินค้าในคำสั่งซื้อ"""
    __tablename__ = 'oil_sales_order_items'
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('oil_sales_orders.id'), nullable=False)
    product_id = db.Column(db.Integer, db.ForeignKey('oil_products.id'), nullable=True)
    variant_id = db.Column(db.Integer, db.ForeignKey('oil_product_variants.id'), nullable=True)
    size_label = db.Column(db.String(50), nullable=True)  # snapshot ขนาดที่สั่ง
    quantity_bottles = db.Column(db.Integer, default=0)
    quantity_boxes = db.Column(db.Integer, default=0)
    unit_price = db.Column(db.Float, default=0)
    subtotal = db.Column(db.Float, default=0)

    product = db.relationship('OilProduct', foreign_keys=[product_id])
    variant = db.relationship('OilProductVariant', foreign_keys=[variant_id])

    def __repr__(self):
        return f"<OilSalesOrderItem order={self.order_id} product={self.product_id}>"


class OilSalesSetting(db.Model):
    """ตั้งค่าระบบน้ำมัน (key-value store)"""
    __tablename__ = 'oil_sales_settings'
    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(100), unique=True, nullable=False)
    value = db.Column(db.String(500), nullable=True)

    @classmethod
    def get_value(cls, key, default=''):
        setting = cls.query.filter_by(key=key).first()
        return setting.value if setting else default

    @classmethod
    def set_value(cls, key, value):
        setting = cls.query.filter_by(key=key).first()
        if setting:
            setting.value = value
        else:
            setting = cls(key=key, value=value)
            db.session.add(setting)


class LoginActivity(db.Model):
    """บันทึกการ Login ของ user"""
    __tablename__ = 'login_activities'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    login_at = db.Column(db.DateTime, default=datetime.now)
    ip_address = db.Column(db.String(50), nullable=True)
    user_agent = db.Column(db.String(300), nullable=True)
    method = db.Column(db.String(20), default='manual')  # manual, sso, oneid

    user = db.relationship('User', foreign_keys=[user_id], backref=db.backref('login_activities', lazy=True))

    def __repr__(self):
        return f"<LoginActivity user={self.user_id} at={self.login_at}>"


class OilSalesStaffScanner(db.Model):
    """Token สำหรับเจ้าหน้าที่ Scan QR โดยไม่ต้อง Login"""
    __tablename__ = 'oil_sales_staff_scanners'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)                     # ชื่อเจ้าหน้าที่
    token = db.Column(db.String(64), unique=True, nullable=False)        # unique URL token
    is_active = db.Column(db.Boolean, default=True)                      # เปิด/ปิด
    expires_at = db.Column(db.DateTime, nullable=True)                   # วันหมดอายุ (optional)
    note = db.Column(db.String(200), nullable=True)                      # หมายเหตุ
    created_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.now)
    last_used_at = db.Column(db.DateTime, nullable=True)
    scan_count = db.Column(db.Integer, default=0)

    creator = db.relationship('User', foreign_keys=[created_by])

    def __repr__(self):
        return f"<OilSalesStaffScanner {self.name} active={self.is_active}>"


class UserFavorite(db.Model):
    """Portal favorites — per-user bookmarked services."""
    __tablename__ = 'user_favorites'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    service_id = db.Column(db.String(50), nullable=False)       # e.g. 'oil', 'car', 'lms', 'oil_sales'
    service_name = db.Column(db.String(100), nullable=True)     # display name
    service_icon = db.Column(db.String(100), nullable=True)     # FA icon class
    service_color = db.Column(db.String(20), nullable=True)     # hex color
    service_url = db.Column(db.String(500), nullable=True)      # link URL
    service_logo = db.Column(db.String(500), nullable=True)     # optional logo URL
    created_at = db.Column(db.DateTime, default=datetime.now)

    user = db.relationship('User', backref=db.backref('favorites', lazy='dynamic'))

    __table_args__ = (
        db.UniqueConstraint('user_id', 'service_id', name='uq_user_favorite'),
    )

    def __repr__(self):
        return f"<UserFavorite user={self.user_id} service={self.service_id}>"


class FeedbackRound(db.Model):
    """Feedback evaluation round/period"""
    __tablename__ = 'feedback_rounds'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)  # e.g. "รอบที่ 1/2569"
    start_date = db.Column(db.Date, nullable=True)
    end_date = db.Column(db.Date, nullable=True)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.now)

    feedbacks = db.relationship('AppFeedback', backref='round', lazy='dynamic')

    def __repr__(self):
        return f"<FeedbackRound {self.name}>"


class AppFeedback(db.Model):
    __tablename__ = 'app_feedbacks'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    app_name = db.Column(db.String(30), nullable=False)  # oil_claim, oil_sales, car_booking, lms
    rating = db.Column(db.Integer, nullable=False)  # 1-5
    comment = db.Column(db.Text, nullable=True)
    round_id = db.Column(db.Integer, db.ForeignKey('feedback_rounds.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.now)

    user = db.relationship('User', backref=db.backref('feedbacks', lazy='dynamic'))

    def __repr__(self):
        return f"<AppFeedback user={self.user_id} app={self.app_name} rating={self.rating}>"


# ============================================================
# Kaizen (Continuous Improvement) Models
# ============================================================

class KaizenCategory(db.Model):
    """หมวดหมู่ Kaizen"""
    __tablename__ = 'kaizen_categories'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False, unique=True)
    description = db.Column(db.String(255), nullable=True)
    icon = db.Column(db.String(50), default='fas fa-lightbulb')
    color = db.Column(db.String(20), default='#10b981')
    order_index = db.Column(db.Integer, default=0)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.now)

    submissions = db.relationship('KaizenSubmission', backref='category', lazy='dynamic')

    def __repr__(self):
        return f"<KaizenCategory {self.name}>"


class KaizenSubmission(db.Model):
    """ข้อเสนอ Kaizen ของพนักงาน"""
    __tablename__ = 'kaizen_submissions'
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(30), unique=True, nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    category_id = db.Column(db.Integer, db.ForeignKey('kaizen_categories.id'), nullable=True)

    title = db.Column(db.String(200), nullable=False)
    location = db.Column(db.String(100), nullable=True)
    submitter_department = db.Column(db.String(100), nullable=True)
    submitter_position = db.Column(db.String(100), nullable=True)
    problem_date = db.Column(db.Date, nullable=True)
    problem_statement = db.Column(db.Text, nullable=True)
    root_cause = db.Column(db.Text, nullable=True)
    waste_type = db.Column(db.String(255), nullable=True)
    improvement_desc = db.Column(db.Text, nullable=True)
    expected_result = db.Column(db.Text, nullable=True)
    self_assessment_scores = db.Column(db.Text, nullable=True)
    actual_result = db.Column(db.Text, nullable=True)

    status = db.Column(db.String(30), default='pending_supervisor')
    points = db.Column(db.Integer, default=0)
    admin_score_breakdown = db.Column(db.Text, nullable=True)
    admin_comment = db.Column(db.Text, nullable=True)
    rejection_reason = db.Column(db.Text, nullable=True)
    assigned_supervisor_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    supervisor_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    supervisor_comment = db.Column(db.Text, nullable=True)
    supervisor_reviewed_at = db.Column(db.DateTime, nullable=True)
    reviewer_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    reviewed_at = db.Column(db.DateTime, nullable=True)
    implemented_at = db.Column(db.DateTime, nullable=True)
    draft_step = db.Column(db.Integer, nullable=True)
    is_pinned = db.Column(db.Boolean, default=False, nullable=False)
    pinned_at = db.Column(db.DateTime, nullable=True)
    pinned_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)

    created_at = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    user = db.relationship('User', foreign_keys=[user_id], backref=db.backref('kaizen_submissions', lazy='dynamic'))
    assigned_supervisor = db.relationship('User', foreign_keys=[assigned_supervisor_id])
    supervisor = db.relationship('User', foreign_keys=[supervisor_id])
    reviewer = db.relationship('User', foreign_keys=[reviewer_id])
    workflow_steps = db.relationship(
        'KaizenWorkflowStep', backref='submission', lazy='dynamic',
        cascade='all, delete-orphan', order_by='KaizenWorkflowStep.started_at'
    )
    assignees = db.relationship(
        'KaizenSubmissionAssignee', backref='submission', lazy='dynamic',
        cascade='all, delete-orphan', foreign_keys='KaizenSubmissionAssignee.submission_id'
    )
    photos = db.relationship('KaizenPhoto', backref='submission', lazy='dynamic', cascade='all, delete-orphan')
    attachments = db.relationship(
        'KaizenAttachment', backref='submission', lazy='dynamic', cascade='all, delete-orphan'
    )
    votes = db.relationship('KaizenVote', backref='submission', lazy='dynamic', cascade='all, delete-orphan')
    comments = db.relationship('KaizenComment', backref='submission', lazy='dynamic', cascade='all, delete-orphan')

    @property
    def vote_count(self):
        return self.like_count

    @property
    def like_count(self):
        real = self.votes.filter_by(reaction_type='like').count()
        floor = MANUAL_LIKE_FLOOR.get(self.id)
        if not floor:
            return real
        return max(real, floor)

    @property
    def dislike_count(self):
        return self.votes.filter_by(reaction_type='dislike').count()

    @property
    def comment_count(self):
        return self.comments.count()

    @property
    def active_assignees(self):
        return self.assignees.filter_by(is_active=True).all()

    @property
    def before_photos(self):
        return [p for p in self.photos if p.photo_type == 'before']

    @property
    def after_photos(self):
        return [p for p in self.photos if p.photo_type == 'after']

    def __repr__(self):
        return f"<KaizenSubmission {self.code} {self.title}>"


class KaizenAttachment(db.Model):
    """เอกสารแนบ Kaizen (SOP/WI/Checklist ฯลฯ)"""
    __tablename__ = 'kaizen_attachments'
    id = db.Column(db.Integer, primary_key=True)
    submission_id = db.Column(db.Integer, db.ForeignKey('kaizen_submissions.id'), nullable=False)
    file_path = db.Column(db.String(500), nullable=False)
    original_name = db.Column(db.String(255), nullable=True)
    uploaded_at = db.Column(db.DateTime, default=datetime.now)

    def __repr__(self):
        return f"<KaizenAttachment {self.original_name or self.file_path}>"


class KaizenPhoto(db.Model):
    """รูปภาพประกอบ Kaizen (before/after)"""
    __tablename__ = 'kaizen_photos'
    id = db.Column(db.Integer, primary_key=True)
    submission_id = db.Column(db.Integer, db.ForeignKey('kaizen_submissions.id'), nullable=False)
    photo_type = db.Column(db.String(20), default='extra')  # before, after, extra
    file_path = db.Column(db.String(500), nullable=False)
    uploaded_at = db.Column(db.DateTime, default=datetime.now)

    def __repr__(self):
        return f"<KaizenPhoto {self.photo_type} {self.file_path}>"


# Shown like total for one joke card. Not a vote and not tied to any employee.
MANUAL_LIKE_FLOOR = {557: 3856}


class KaizenVote(db.Model):
    """โหวต/ชื่นชมไอเดีย Kaizen (like / dislike)"""
    __tablename__ = 'kaizen_votes'
    id = db.Column(db.Integer, primary_key=True)
    submission_id = db.Column(db.Integer, db.ForeignKey('kaizen_submissions.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    reaction_type = db.Column(db.String(10), default='like')  # like, dislike
    created_at = db.Column(db.DateTime, default=datetime.now)

    user = db.relationship('User', backref=db.backref('kaizen_votes', lazy='dynamic'))

    __table_args__ = (
        db.UniqueConstraint('submission_id', 'user_id', name='uq_kaizen_vote_user'),
    )

    def __repr__(self):
        return f"<KaizenVote submission={self.submission_id} user={self.user_id} {self.reaction_type}>"


class KaizenComment(db.Model):
    """ความคิดเห็นบนผลงาน Kaizen"""
    __tablename__ = 'kaizen_comments'
    id = db.Column(db.Integer, primary_key=True)
    submission_id = db.Column(db.Integer, db.ForeignKey('kaizen_submissions.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    body = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, nullable=True)

    user = db.relationship('User', backref=db.backref('kaizen_comments', lazy='dynamic'))

    def __repr__(self):
        return f"<KaizenComment submission={self.submission_id} user={self.user_id}>"


class KaizenSubmissionAssignee(db.Model):
    """หัวหน้างานที่ได้รับมอบหมายตรวจ (รองรับหลายคน)"""
    __tablename__ = 'kaizen_submission_assignees'
    id = db.Column(db.Integer, primary_key=True)
    submission_id = db.Column(db.Integer, db.ForeignKey('kaizen_submissions.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    assigned_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    assigned_at = db.Column(db.DateTime, default=datetime.now)
    reviewed_at = db.Column(db.DateTime, nullable=True)
    review_action = db.Column(db.String(20), nullable=True)  # approved, rejected, returned, skipped
    is_active = db.Column(db.Boolean, default=True)

    user = db.relationship('User', foreign_keys=[user_id])
    assigned_by = db.relationship('User', foreign_keys=[assigned_by_id])

    __table_args__ = (
        db.UniqueConstraint('submission_id', 'user_id', name='uq_kaizen_submission_assignee'),
    )

    def __repr__(self):
        return f"<KaizenSubmissionAssignee sub={self.submission_id} user={self.user_id}>"


class KaizenWorkflowStep(db.Model):
    """Audit trail สำหรับ Digital Workflow ตรวจสอบ Kaizen"""
    __tablename__ = 'kaizen_workflow_steps'
    id = db.Column(db.Integer, primary_key=True)
    submission_id = db.Column(db.Integer, db.ForeignKey('kaizen_submissions.id'), nullable=False)
    step_type = db.Column(db.String(30), nullable=False)  # submit, assign, supervisor, admin
    action = db.Column(db.String(30), nullable=False)
    actor_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    assignee_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    comment = db.Column(db.Text, nullable=True)
    started_at = db.Column(db.DateTime, nullable=False, default=datetime.now)
    completed_at = db.Column(db.DateTime, nullable=True)
    duration_seconds = db.Column(db.Integer, nullable=True)
    meta_json = db.Column(db.Text, nullable=True)

    actor = db.relationship('User', foreign_keys=[actor_id])
    assignee = db.relationship('User', foreign_keys=[assignee_id])

    def __repr__(self):
        return f"<KaizenWorkflowStep {self.step_type}:{self.action} sub={self.submission_id}>"


# ---------------------------------------------------------------------------
# AI Chatbot — knowledge base, conversations, governance
# ---------------------------------------------------------------------------

class AIChatSetting(db.Model):
    """ตั้งค่า AI Chat (รองรับข้อความยาว เช่น system prompt / API key)"""
    __tablename__ = 'ai_chat_settings'
    id = db.Column(db.Integer, primary_key=True)
    setting_key = db.Column(db.String(100), unique=True, nullable=False)
    value = db.Column(db.Text, nullable=False, default='')
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    updated_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)

    def __repr__(self):
        return f"<AIChatSetting {self.setting_key}>"


class AIDataSource(db.Model):
    """แหล่งข้อมูลจากฐานข้อมูลแอป — เปิด/ปิด และระดับการจัดประเภท"""
    __tablename__ = 'ai_data_sources'
    id = db.Column(db.Integer, primary_key=True)
    source_key = db.Column(db.String(50), unique=True, nullable=False)
    display_name = db.Column(db.String(120), nullable=False)
    description = db.Column(db.String(300), nullable=True)
    is_enabled = db.Column(db.Boolean, default=True)
    classification = db.Column(db.String(30), default='internal')  # public, internal, confidential, restricted
    access_scope = db.Column(db.String(30), default='owner')  # public, owner, admin, department
    mask_pii = db.Column(db.Boolean, default=True)
    allow_aggregates = db.Column(db.Boolean, default=False)  # สถิติรวมสำหรับ admin
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    def __repr__(self):
        return f"<AIDataSource {self.source_key} enabled={self.is_enabled}>"


class AIKnowledgeDoc(db.Model):
    """เอกสาร knowledge base ที่ admin อัปโหลด"""
    __tablename__ = 'ai_knowledge_docs'
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(255), nullable=False)
    original_filename = db.Column(db.String(255), nullable=False)
    stored_path = db.Column(db.String(500), nullable=False)
    file_ext = db.Column(db.String(20), nullable=True)
    mime_type = db.Column(db.String(120), nullable=True)
    file_size = db.Column(db.Integer, default=0)
    category = db.Column(db.String(80), nullable=True)
    classification = db.Column(db.String(30), default='internal')
    access_scope = db.Column(db.String(30), default='all')  # all, admin, department
    department = db.Column(db.String(80), nullable=True)
    status = db.Column(db.String(20), default='processing')  # processing, ready, failed, archived
    error_message = db.Column(db.String(500), nullable=True)
    chunk_count = db.Column(db.Integer, default=0)
    version = db.Column(db.Integer, default=1)
    retention_until = db.Column(db.DateTime, nullable=True)
    uploaded_by = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    published_at = db.Column(db.DateTime, nullable=True)

    uploader = db.relationship('User', foreign_keys=[uploaded_by])
    chunks = db.relationship('AIKnowledgeChunk', backref='document', lazy=True, cascade='all, delete-orphan')

    def __repr__(self):
        return f"<AIKnowledgeDoc {self.title} status={self.status}>"


class AIKnowledgeChunk(db.Model):
    """ชิ้นข้อความสำหรับ RAG retrieval"""
    __tablename__ = 'ai_knowledge_chunks'
    id = db.Column(db.Integer, primary_key=True)
    doc_id = db.Column(db.Integer, db.ForeignKey('ai_knowledge_docs.id'), nullable=False, index=True)
    chunk_index = db.Column(db.Integer, default=0)
    content = db.Column(db.Text, nullable=False)
    token_count = db.Column(db.Integer, default=0)
    page_hint = db.Column(db.String(80), nullable=True)

    def __repr__(self):
        return f"<AIKnowledgeChunk doc={self.doc_id} #{self.chunk_index}>"


class AIConversation(db.Model):
    __tablename__ = 'ai_conversations'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    title = db.Column(db.String(200), nullable=True)
    is_archived = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    last_message_at = db.Column(db.DateTime, default=datetime.now)

    user = db.relationship('User', foreign_keys=[user_id])
    messages = db.relationship(
        'AIMessage', backref='conversation', lazy=True, cascade='all, delete-orphan',
        order_by='AIMessage.id'
    )

    def __repr__(self):
        return f"<AIConversation {self.id} user={self.user_id}>"


class AIMessage(db.Model):
    __tablename__ = 'ai_messages'
    id = db.Column(db.Integer, primary_key=True)
    conversation_id = db.Column(db.Integer, db.ForeignKey('ai_conversations.id'), nullable=False, index=True)
    role = db.Column(db.String(20), nullable=False)  # user, assistant, system
    content = db.Column(db.Text, nullable=False)
    sources_json = db.Column(db.Text, nullable=True)
    provider = db.Column(db.String(40), nullable=True)
    model = db.Column(db.String(80), nullable=True)
    prompt_tokens = db.Column(db.Integer, default=0)
    completion_tokens = db.Column(db.Integer, default=0)
    latency_ms = db.Column(db.Integer, default=0)
    created_at = db.Column(db.DateTime, default=datetime.now)

    feedback = db.relationship('AIMessageFeedback', backref='message', uselist=False, cascade='all, delete-orphan')

    def __repr__(self):
        return f"<AIMessage {self.id} {self.role}>"


class AIMessageFeedback(db.Model):
    __tablename__ = 'ai_message_feedback'
    id = db.Column(db.Integer, primary_key=True)
    message_id = db.Column(db.Integer, db.ForeignKey('ai_messages.id'), unique=True, nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    rating = db.Column(db.Integer, nullable=False)  # 1 = up, -1 = down
    comment = db.Column(db.String(500), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.now)

    def __repr__(self):
        return f"<AIMessageFeedback msg={self.message_id} {self.rating}>"


class AIGovernanceEvent(db.Model):
    """บันทึกการเข้าถึงข้อมูล / การกระทำด้าน data governance"""
    __tablename__ = 'ai_governance_events'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    event_type = db.Column(db.String(50), nullable=False)
    source_key = db.Column(db.String(50), nullable=True)
    classification = db.Column(db.String(30), nullable=True)
    details = db.Column(db.Text, nullable=True)
    ip_address = db.Column(db.String(45), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.now, index=True)

    user = db.relationship('User', foreign_keys=[user_id])

    def __repr__(self):
        return f"<AIGovernanceEvent {self.event_type} user={self.user_id}>"


class AIActionDraft(db.Model):
    """ร่างคำสั่งที่ผู้ใช้ต้องกดยืนยันในแชทก่อนระบบจะบันทึกจริง"""
    __tablename__ = 'ai_action_drafts'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    conversation_id = db.Column(db.Integer, db.ForeignKey('ai_conversations.id'), nullable=False, index=True)
    message_id = db.Column(db.Integer, db.ForeignKey('ai_messages.id'), nullable=True)
    action_key = db.Column(db.String(40), nullable=False)
    status = db.Column(db.String(20), nullable=False, default='collecting')
    token = db.Column(db.String(64), nullable=False)
    payload_json = db.Column(db.Text, nullable=True)
    result_json = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    def __repr__(self):
        return f"<AIActionDraft {self.id} {self.action_key} {self.status}>"


class AIPlayTopic(db.Model):
    """เรื่องคุยเล่นที่แอดมินเปิดปิดและแก้คำตอบได้ เช่น คิวตี้ หรือ ใครสวยที่สุด"""
    __tablename__ = 'ai_play_topics'
    id = db.Column(db.Integer, primary_key=True)
    slug = db.Column(db.String(40), unique=True, nullable=False)
    title = db.Column(db.String(120), nullable=False)
    is_enabled = db.Column(db.Boolean, default=True)
    sort_order = db.Column(db.Integer, default=100)
    is_fallback = db.Column(db.Boolean, default=False)
    use_developer_profile = db.Column(db.Boolean, default=False)
    keywords = db.Column(db.Text, nullable=True)
    aliases = db.Column(db.Text, nullable=True)
    subject_name = db.Column(db.String(120), nullable=False)
    subject_detail = db.Column(db.String(300), nullable=True)
    angles = db.Column(db.Text, nullable=True)
    instruction = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    @staticmethod
    def _joined(text):
        return ' · '.join(part.strip() for part in (text or '').splitlines() if part.strip())

    @property
    def keyword_text(self):
        return self._joined(self.keywords)

    @property
    def alias_text(self):
        return self._joined(self.aliases)

    def __repr__(self):
        return f"<AIPlayTopic {self.slug} enabled={self.is_enabled}>"


class AISuggestedPrompt(db.Model):
    """คำถามแนะนำที่แสดงบนหน้าแชท"""
    __tablename__ = 'ai_suggested_prompts'
    id = db.Column(db.Integer, primary_key=True)
    text = db.Column(db.String(255), nullable=False)
    icon = db.Column(db.String(50), default='fa-comment')
    sort_order = db.Column(db.Integer, default=0)
    is_active = db.Column(db.Boolean, default=True)

    def __repr__(self):
        return f"<AISuggestedPrompt {self.text[:40]}>"


# ── Uniform Shop (เครื่องแบบพนักงาน) ──────────────────────────

class UniformOrgRule(db.Model):
    """แมปหน่วยงานที่ 3 → ชุดที่ยูนิฟอร์มใช้จัดกลุ่ม"""
    __tablename__ = 'uniform_org_rules'
    id = db.Column(db.Integer, primary_key=True)
    org_unit_l3 = db.Column(db.String(80), unique=True, nullable=False, index=True)
    uniform_group = db.Column(db.String(40), nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    def __repr__(self):
        return f"<UniformOrgRule {self.org_unit_l3} {self.uniform_group}>"


class UniformOrgVersion(db.Model):
    """สแนปช็อตกฎหน่วยงานและชุดรายคน ใช้ย้อนกลับหลังอัปโหลด Excel"""
    __tablename__ = 'uniform_org_versions'
    id = db.Column(db.Integer, primary_key=True)
    version_no = db.Column(db.Integer, nullable=False, index=True)
    source = db.Column(db.String(20), nullable=False, default='upload')
    note = db.Column(db.String(200), nullable=True)
    filename = db.Column(db.String(255), nullable=True)
    restored_from_id = db.Column(db.Integer, nullable=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.now)
    payload_json = db.Column(MEDIUMTEXT().with_variant(db.Text(), 'sqlite'), nullable=False)

    author = db.relationship('User', foreign_keys=[created_by_id])

    def __repr__(self):
        return f"<UniformOrgVersion v{self.version_no} {self.source}>"


class UniformCampaign(db.Model):
    """รอบเลือก/จ่ายชุดยูนิฟอร์ม"""
    __tablename__ = 'uniform_campaigns'
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(120), nullable=False)
    year = db.Column(db.Integer, nullable=False, default=2026)
    start_date = db.Column(db.DateTime, nullable=True)
    end_date = db.Column(db.DateTime, nullable=True)
    shirt_quota = db.Column(db.Integer, nullable=False, default=6)
    pants_quota = db.Column(db.Integer, nullable=False, default=5)
    hemming_fee = db.Column(db.Integer, nullable=False, default=30)
    notes = db.Column(db.Text, nullable=True)
    is_active = db.Column(db.Boolean, default=True)

    def __repr__(self):
        return f"<UniformCampaign {self.title}>"

    @property
    def is_open(self):
        if not self.is_active:
            return False
        now = datetime.now()
        if self.start_date and now < self.start_date:
            return False
        if self.end_date and now > self.end_date:
            return False
        return True


class UniformProduct(db.Model):
    """สินค้าแคตตาล็อกชุดยูนิฟอร์ม"""
    __tablename__ = 'uniform_products'
    id = db.Column(db.Integer, primary_key=True)
    sku = db.Column(db.String(40), unique=True, nullable=False)
    slug = db.Column(db.String(80), unique=True, nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)
    category = db.Column(db.String(20), nullable=False)  # shirt, pants, set
    gender = db.Column(db.String(20), nullable=False, default='unisex')
    style = db.Column(db.String(40), nullable=False)
    fabric = db.Column(db.String(20), nullable=True)  # thick, thin
    pleat = db.Column(db.String(20), nullable=True)  # none, pleated
    button_count = db.Column(db.Integer, nullable=True)
    eligible_group = db.Column(db.String(40), nullable=False, default='all')
    description = db.Column(db.Text, nullable=True)
    care_notes = db.Column(db.String(300), nullable=True)
    fabric_info = db.Column(db.String(200), nullable=True)
    image_path = db.Column(db.String(255), nullable=True)
    accent_color = db.Column(db.String(20), nullable=True)
    icon = db.Column(db.String(50), nullable=True)
    counts_as = db.Column(db.String(20), nullable=False, default='shirt')  # shirt, pants, both
    shirt_units = db.Column(db.Integer, nullable=False, default=0)
    pants_units = db.Column(db.Integer, nullable=False, default=0)
    size_mode = db.Column(db.String(30), nullable=False, default='single')  # single, waist, female, set
    size_chart_json = db.Column(db.Text, nullable=True)
    is_active = db.Column(db.Boolean, default=True)
    is_featured = db.Column(db.Boolean, default=False)
    needs_hemming = db.Column(db.Boolean, default=False)
    option_group = db.Column(db.String(20), nullable=False, default='')  # shirt, pants — สลับในรูปแบบและตะกร้า
    cuts_json = db.Column(db.Text, nullable=True)  # [{"code","label"}] แบบชุดที่ลูกค้าเลือก None = ใช้ค่าเริ่มต้น
    sort_order = db.Column(db.Integer, default=0)

    variants = db.relationship(
        'UniformVariant', backref='product', lazy='selectin',
        cascade='all, delete-orphan', order_by='UniformVariant.sort_order'
    )

    def __repr__(self):
        return f"<UniformProduct {self.sku}>"


class UniformVariant(db.Model):
    """ขนาดของสินค้า"""
    __tablename__ = 'uniform_variants'
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey('uniform_products.id'), nullable=False, index=True)
    size_label = db.Column(db.String(40), nullable=False)
    gender_cut = db.Column(db.String(20), nullable=True)
    sort_order = db.Column(db.Integer, default=0)
    is_available = db.Column(db.Boolean, default=True)

    __table_args__ = (
        db.UniqueConstraint('product_id', 'size_label', name='uq_uniform_variant_size'),
    )

    def __repr__(self):
        return f"<UniformVariant {self.product_id} {self.size_label}>"


class UniformPackage(db.Model):
    """รูปแบบชุดตาม Template (รูปแบบ 1–6)"""
    __tablename__ = 'uniform_packages'
    id = db.Column(db.Integer, primary_key=True)
    campaign_id = db.Column(db.Integer, db.ForeignKey('uniform_campaigns.id'), nullable=True, index=True)
    eligible_group = db.Column(db.String(40), nullable=False)
    code = db.Column(db.String(20), nullable=False)
    name = db.Column(db.String(80), nullable=False)
    description = db.Column(db.String(255), nullable=True)
    sort_order = db.Column(db.Integer, default=0)
    is_active = db.Column(db.Boolean, default=True)

    items = db.relationship(
        'UniformPackageItem', backref='package', lazy='selectin',
        cascade='all, delete-orphan'
    )

    def __repr__(self):
        return f"<UniformPackage {self.code} {self.eligible_group}>"


class UniformPackageItem(db.Model):
    __tablename__ = 'uniform_package_items'
    id = db.Column(db.Integer, primary_key=True)
    package_id = db.Column(db.Integer, db.ForeignKey('uniform_packages.id'), nullable=False, index=True)
    product_id = db.Column(db.Integer, db.ForeignKey('uniform_products.id'), nullable=False)
    qty = db.Column(db.Integer, nullable=False, default=1)

    product = db.relationship('UniformProduct')


class UniformCartItem(db.Model):
    __tablename__ = 'uniform_cart_items'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    campaign_id = db.Column(db.Integer, db.ForeignKey('uniform_campaigns.id'), nullable=False, index=True)
    product_id = db.Column(db.Integer, db.ForeignKey('uniform_products.id'), nullable=False)
    variant_id = db.Column(db.Integer, db.ForeignKey('uniform_variants.id'), nullable=True)
    extra_size = db.Column(db.String(40), nullable=False, default='')
    qty = db.Column(db.Integer, nullable=False, default=1)
    want_hemming = db.Column(db.Boolean, default=False)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    product = db.relationship('UniformProduct')
    variant = db.relationship('UniformVariant')

    __table_args__ = (
        db.UniqueConstraint(
            'user_id', 'campaign_id', 'product_id', 'variant_id', 'extra_size',
            name='uq_uniform_cart_line'
        ),
    )


class UniformOrder(db.Model):
    __tablename__ = 'uniform_orders'
    id = db.Column(db.Integer, primary_key=True)
    order_no = db.Column(db.String(24), unique=True, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    campaign_id = db.Column(db.Integer, db.ForeignKey('uniform_campaigns.id'), nullable=False, index=True)
    package_id = db.Column(db.Integer, db.ForeignKey('uniform_packages.id'), nullable=True)
    status = db.Column(db.String(20), nullable=False, default='submitted', index=True)
    note = db.Column(db.String(400), nullable=True)
    admin_note = db.Column(db.String(400), nullable=True)
    shirt_total = db.Column(db.Integer, default=0)
    pants_total = db.Column(db.Integer, default=0)
    hemming_qty = db.Column(db.Integer, default=0)
    hemming_amount = db.Column(db.Integer, default=0)
    submitted_at = db.Column(db.DateTime, default=datetime.now)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    received_at = db.Column(db.DateTime, nullable=True)
    cancelled_at = db.Column(db.DateTime, nullable=True)
    cancel_reason = db.Column(db.String(255), nullable=True)
    org_unit_l3 = db.Column(db.String(80), nullable=True)
    uniform_group = db.Column(db.String(40), nullable=True)

    user = db.relationship('User', foreign_keys=[user_id])
    campaign = db.relationship('UniformCampaign')
    package = db.relationship('UniformPackage')
    items = db.relationship(
        'UniformOrderItem', backref='order', lazy='selectin',
        cascade='all, delete-orphan'
    )

    def __repr__(self):
        return f"<UniformOrder {self.order_no}>"


class UniformOrderItem(db.Model):
    __tablename__ = 'uniform_order_items'
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('uniform_orders.id'), nullable=False, index=True)
    product_id = db.Column(db.Integer, db.ForeignKey('uniform_products.id'), nullable=True)
    variant_id = db.Column(db.Integer, db.ForeignKey('uniform_variants.id'), nullable=True)
    product_name = db.Column(db.String(120), nullable=False)
    size_label = db.Column(db.String(80), nullable=False)
    extra_size = db.Column(db.String(40), nullable=True)
    qty = db.Column(db.Integer, nullable=False, default=1)
    counts_as = db.Column(db.String(20), nullable=False, default='shirt')
    shirt_units = db.Column(db.Integer, default=0)
    pants_units = db.Column(db.Integer, default=0)
    want_hemming = db.Column(db.Boolean, default=False)

    product = db.relationship('UniformProduct')
    variant = db.relationship('UniformVariant')


class UniformFavorite(db.Model):
    __tablename__ = 'uniform_favorites'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    product_id = db.Column(db.Integer, db.ForeignKey('uniform_products.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.now)

    product = db.relationship('UniformProduct')

    __table_args__ = (
        db.UniqueConstraint('user_id', 'product_id', name='uq_uniform_fav'),
    )


class UniformSizeProfile(db.Model):
    """ไซซ์ที่เคยเลือกจากการสำรวจ (นำเข้า Excel)"""
    __tablename__ = 'uniform_size_profiles'
    id = db.Column(db.Integer, primary_key=True)
    employee_code = db.Column(db.String(20), nullable=False, index=True)
    employee_name = db.Column(db.String(120), nullable=True)
    department = db.Column(db.String(120), nullable=True)
    gender = db.Column(db.String(20), nullable=True)
    category = db.Column(db.String(20), nullable=False)
    style = db.Column(db.String(40), nullable=False)
    size_label = db.Column(db.String(80), nullable=False)
    qty = db.Column(db.Integer, default=1)
    source_sheet = db.Column(db.String(80), nullable=True)


class UniformSizeHistory(db.Model):
    """ประวัติไซซ์สำหรับวิเคราะห์ คงไว้ทุกครั้ง ไม่ทับของเก่า"""
    __tablename__ = 'uniform_size_history'
    id = db.Column(db.Integer, primary_key=True)
    employee_code = db.Column(db.String(20), nullable=False, index=True)
    user_id = db.Column(db.Integer, nullable=True, index=True)
    campaign_id = db.Column(db.Integer, nullable=True, index=True)
    order_id = db.Column(db.Integer, nullable=True, index=True)
    source = db.Column(db.String(20), nullable=False, default='survey', index=True)
    category = db.Column(db.String(20), nullable=False)
    style = db.Column(db.String(40), nullable=False)
    size_label = db.Column(db.String(80), nullable=False)
    qty = db.Column(db.Integer, default=1)
    created_at = db.Column(db.DateTime, default=datetime.now, index=True)


class SkillCycle(db.Model):
    """รอบประเมินสมรรถนะ"""
    __tablename__ = 'skill_cycles'
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(40), unique=True, nullable=False)
    name = db.Column(db.String(160), nullable=False)
    source_file = db.Column(db.String(200), nullable=True)
    is_active = db.Column(db.Boolean, default=True, index=True)
    status = db.Column(db.String(20), default='open', index=True)
    starts_on = db.Column(db.Date, nullable=True)
    ends_on = db.Column(db.Date, nullable=True)
    note = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.now)

    STATUS_TH = {
        'draft': 'ร่าง',
        'open': 'เปิดประเมิน',
        'closed': 'ปิดรอบ',
    }

    @property
    def status_key(self):
        return self.status or ('open' if self.is_active else 'closed')

    @property
    def status_label(self):
        return self.STATUS_TH.get(self.status_key, self.status_key)

    @property
    def is_open(self):
        return self.status_key == 'open'

    @property
    def period_label(self):
        if self.starts_on and self.ends_on:
            return f'{self.starts_on.strftime("%d/%m/%Y")} – {self.ends_on.strftime("%d/%m/%Y")}'
        if self.starts_on:
            return f'เริ่ม {self.starts_on.strftime("%d/%m/%Y")}'
        if self.ends_on:
            return f'ถึง {self.ends_on.strftime("%d/%m/%Y")}'
        return ''


class SkillCompetency(db.Model):
    """คลังสมรรถนะ Core / Leadership / Professional / Functional"""
    __tablename__ = 'skill_competencies'
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), unique=True, nullable=False)
    category = db.Column(db.String(40), nullable=False, index=True)
    comp_type = db.Column(db.String(40), nullable=True, index=True)
    description = db.Column(db.Text, nullable=True)


class SkillOrgCode(db.Model):
    """แผนที่ Line Code / Unit Code จาก JD Code Map"""
    __tablename__ = 'skill_org_codes'
    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(20), nullable=False, index=True)
    code = db.Column(db.String(20), nullable=False, index=True)
    name = db.Column(db.String(160), nullable=False)
    parent_name = db.Column(db.String(160), nullable=True)
    example = db.Column(db.String(80), nullable=True)
    rule_text = db.Column(db.String(200), nullable=True)

    __table_args__ = (
        db.UniqueConstraint('kind', 'code', name='uq_skill_org_code'),
    )


class SkillJD(db.Model):
    """ใบกำหนดหน้าที่งาน — แหล่งความจริงจาก JD Database"""
    __tablename__ = 'skill_jds'
    id = db.Column(db.Integer, primary_key=True)
    jd_code = db.Column(db.String(40), unique=True, nullable=False, index=True)
    legacy_jd_id = db.Column(db.String(40), nullable=True, index=True)
    position = db.Column(db.String(200), nullable=False)
    source_titles = db.Column(db.Text, nullable=True)
    line_name = db.Column(db.String(120), nullable=True)
    function_name = db.Column(db.String(160), nullable=True)
    department = db.Column(db.String(160), nullable=True)
    section = db.Column(db.String(160), nullable=True)
    jl_uc = db.Column(db.String(20), nullable=True, index=True)
    track = db.Column(db.String(40), nullable=True, index=True)
    structure_status = db.Column(db.String(40), nullable=True)
    headcount = db.Column(db.Integer, default=0)
    reports_to = db.Column(db.String(200), nullable=True)
    people_scope = db.Column(db.Text, nullable=True)
    role_purpose = db.Column(db.Text, nullable=True)
    key_duties = db.Column(db.Text, nullable=True)
    kra = db.Column(db.Text, nullable=True)
    decision_scope = db.Column(db.Text, nullable=True)
    impact_scope = db.Column(db.Text, nullable=True)
    work_location = db.Column(db.String(160), nullable=True)
    working_time = db.Column(db.String(160), nullable=True)
    decision_authority = db.Column(db.Text, nullable=True)
    operational_authority = db.Column(db.Text, nullable=True)
    job_complexity = db.Column(db.Text, nullable=True)
    education = db.Column(db.Text, nullable=True)
    certificate = db.Column(db.Text, nullable=True)
    experience = db.Column(db.Text, nullable=True)
    language = db.Column(db.String(160), nullable=True)
    core_text = db.Column(db.Text, nullable=True)
    leadership_text = db.Column(db.Text, nullable=True)
    functional_text = db.Column(db.Text, nullable=True)
    internal_coord = db.Column(db.Text, nullable=True)
    external_coord = db.Column(db.Text, nullable=True)
    internal_challenges = db.Column(db.Text, nullable=True)
    external_challenges = db.Column(db.Text, nullable=True)
    approval_status = db.Column(db.String(60), nullable=True)
    revision = db.Column(db.String(40), nullable=True)
    functional_profile = db.Column(db.String(160), nullable=True)
    line_code = db.Column(db.String(20), nullable=True, index=True)
    unit_code = db.Column(db.String(20), nullable=True, index=True)
    reporting_basis = db.Column(db.String(160), nullable=True)
    reviewer = db.Column(db.String(120), nullable=True)
    approval_date = db.Column(db.Date, nullable=True)

    requirements = db.relationship(
        'SkillJDRequirement', backref='jd', lazy='selectin',
        cascade='all, delete-orphan'
    )


class SkillJDRequirement(db.Model):
    """ระดับที่ตำแหน่งต้องการต่อสมรรถนะ (Core-Leadership + Functional)"""
    __tablename__ = 'skill_jd_requirements'
    id = db.Column(db.Integer, primary_key=True)
    jd_id = db.Column(db.Integer, db.ForeignKey('skill_jds.id'), nullable=False, index=True)
    competency_id = db.Column(db.Integer, db.ForeignKey('skill_competencies.id'), nullable=False, index=True)
    required_level = db.Column(db.Integer, nullable=False)
    expected_behavior = db.Column(db.Text, nullable=True)
    source_matrix = db.Column(db.String(30), nullable=True)

    # Competencies are a small lookup table; join them with the requirement rows
    # so rendering a JD (web / PDF / Excel) is 1 statement instead of 1 + N.
    competency = db.relationship('SkillCompetency', lazy='joined')

    __table_args__ = (
        db.UniqueConstraint('jd_id', 'competency_id', name='uq_skill_jd_req'),
    )


class SkillEmployee(db.Model):
    """แถวรอบประเมิน/JD จาก Excel — ชื่อ แผนก ตำแหน่ง JL อ่านจาก users เป็นหลัก"""
    __tablename__ = 'skill_employees'
    id = db.Column(db.Integer, primary_key=True)
    employee_code = db.Column(db.String(20), unique=True, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True, index=True)
    full_name = db.Column(db.String(160), nullable=False)
    position_title = db.Column(db.String(200), nullable=True)
    jl_label = db.Column(db.String(20), nullable=True)
    jl_number = db.Column(db.Integer, nullable=True, index=True)
    line_name = db.Column(db.String(160), nullable=True)
    directorate = db.Column(db.String(200), nullable=True)
    manager_dept = db.Column(db.String(200), nullable=True)
    section = db.Column(db.String(160), nullable=True)
    source_department = db.Column(db.String(160), nullable=True, index=True)
    unit_code = db.Column(db.String(20), nullable=True, index=True)
    track = db.Column(db.String(40), nullable=True, index=True)
    jd_code = db.Column(db.String(40), nullable=True, index=True)
    is_active = db.Column(db.Boolean, default=True, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    user = db.relationship('User', foreign_keys=[user_id])

    @property
    def live_name(self):
        u = self.user
        if u:
            thai = (u.thai_name or '').strip()
            if thai:
                return thai
            name = (u.name or '').strip()
            if name:
                return name
        return self.full_name

    @property
    def live_department(self):
        u = self.user
        if u:
            dept = (u.department or '').strip()
            if dept and dept.lower() not in ('general', 'none'):
                return dept
        return self.source_department or self.manager_dept

    @property
    def live_position(self):
        u = self.user
        title = (u.job_title or '').strip() if u else ''
        # AD jobTitle is often only "JL9" — keep Excel position in that case
        if title and not re.fullmatch(r'(?:jl|pc)\s*-?\s*\d+', title, re.I):
            return title
        return self.position_title

    @property
    def live_jl_number(self):
        u = self.user
        if u and u.kaizen_job_level:
            return u.kaizen_job_level
        return self.jl_number

    @property
    def live_jl(self):
        n = self.live_jl_number
        if n:
            return f'JL{n}'
        return self.jl_label

    @staticmethod
    def _norm_compare(value):
        s = ' '.join(str(value or '').split()).lower()
        return s.replace('jl-', 'jl').replace('jl ', 'jl')

    @property
    def excel_mismatches(self):
        """Excel snapshot vs Super App — ใช้เทียบเฉย ๆ ไม่ใช่แหล่งจริง."""
        if not self.user:
            return []
        pairs = (
            ('ชื่อ', self.live_name, self.full_name),
            ('แผนก', self.live_department, self.source_department or self.manager_dept),
            ('JL', self.live_jl, self.jl_label),
            ('ตำแหน่ง', self.live_position, self.position_title),
        )
        diffs = []
        for label, live, excel in pairs:
            a, b = self._norm_compare(live), self._norm_compare(excel)
            if b and a != b:
                diffs.append({'field': label, 'live': live or '—', 'excel': excel or '—'})
        return diffs


class SkillAssessment(db.Model):
    """ผลการประเมินสมรรถนะรายบุคคล"""
    __tablename__ = 'skill_assessments'
    id = db.Column(db.Integer, primary_key=True)
    cycle_id = db.Column(db.Integer, db.ForeignKey('skill_cycles.id'), nullable=False, index=True)
    employee_id = db.Column(db.Integer, db.ForeignKey('skill_employees.id'), nullable=False, index=True)
    competency_id = db.Column(db.Integer, db.ForeignKey('skill_competencies.id'), nullable=False, index=True)
    jd_code = db.Column(db.String(40), nullable=True)
    expected_behavior = db.Column(db.Text, nullable=True)
    required_level = db.Column(db.Integer, nullable=True)
    evidence_index = db.Column(db.Float, nullable=True)
    evidence_level = db.Column(db.Integer, nullable=True)
    actual_level = db.Column(db.Integer, nullable=True)
    gap = db.Column(db.Integer, nullable=True)
    priority = db.Column(db.String(30), nullable=True, index=True)
    evidence_note = db.Column(db.Text, nullable=True)
    development_action = db.Column(db.String(300), nullable=True)
    due_date = db.Column(db.Date, nullable=True)
    assessor_name = db.Column(db.String(160), nullable=True)
    assessor_user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    review_status = db.Column(db.String(40), nullable=True, default='Draft')
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    updated_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)

    cycle = db.relationship('SkillCycle')
    employee = db.relationship('SkillEmployee', backref=db.backref('assessments', lazy='dynamic'))
    competency = db.relationship('SkillCompetency')

    __table_args__ = (
        db.UniqueConstraint('cycle_id', 'employee_id', 'competency_id', name='uq_skill_assessment'),
    )


class SkillIDP(db.Model):
    """แผนพัฒนารายบุคคล"""
    __tablename__ = 'skill_idps'
    id = db.Column(db.Integer, primary_key=True)
    cycle_id = db.Column(db.Integer, db.ForeignKey('skill_cycles.id'), nullable=False, index=True)
    employee_id = db.Column(db.Integer, db.ForeignKey('skill_employees.id'), nullable=False, index=True)
    competency_id = db.Column(db.Integer, db.ForeignKey('skill_competencies.id'), nullable=False, index=True)
    required_level = db.Column(db.Integer, nullable=True)
    actual_level = db.Column(db.Integer, nullable=True)
    gap = db.Column(db.Integer, nullable=True)
    priority = db.Column(db.String(30), nullable=True, index=True)
    action_text = db.Column(db.String(300), nullable=True)
    learning_method = db.Column(db.String(80), nullable=True)
    owner_name = db.Column(db.String(120), nullable=True)
    due_date = db.Column(db.Date, nullable=True)
    status = db.Column(db.String(20), nullable=False, default='Open', index=True)
    follow_up = db.Column(db.Text, nullable=True)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    updated_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)

    cycle = db.relationship('SkillCycle')
    employee = db.relationship('SkillEmployee', backref=db.backref('idps', lazy='dynamic'))
    competency = db.relationship('SkillCompetency')

    __table_args__ = (
        db.UniqueConstraint('cycle_id', 'employee_id', 'competency_id', name='uq_skill_idp'),
    )


class SkillPromotion(db.Model):
    """ความพร้อมเลื่อนตำแหน่ง / Calibration"""
    __tablename__ = 'skill_promotions'
    id = db.Column(db.Integer, primary_key=True)
    cycle_id = db.Column(db.Integer, db.ForeignKey('skill_cycles.id'), nullable=False, index=True)
    employee_id = db.Column(db.Integer, db.ForeignKey('skill_employees.id'), nullable=False, index=True)
    role_tenure_years = db.Column(db.Float, nullable=True)
    weighted_rating = db.Column(db.Float, nullable=True)
    rating_years = db.Column(db.Integer, nullable=True)
    rating_confidence = db.Column(db.String(30), nullable=True)
    talent_indicator = db.Column(db.String(40), nullable=True, index=True)
    evidence_index = db.Column(db.Float, nullable=True)
    evidence_level = db.Column(db.Integer, nullable=True)
    assessment_complete = db.Column(db.Boolean, default=False)
    critical_gaps = db.Column(db.Integer, default=0)
    development_gaps = db.Column(db.Integer, default=0)
    system_readiness = db.Column(db.String(40), nullable=True, index=True)
    target_position = db.Column(db.String(200), nullable=True)
    target_jl = db.Column(db.String(20), nullable=True)
    manager_recommendation = db.Column(db.String(40), nullable=True, default='Pending')
    committee_decision = db.Column(db.String(40), nullable=True, default='Pending')
    effective_date = db.Column(db.Date, nullable=True)
    comments = db.Column(db.Text, nullable=True)
    updated_at = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)
    updated_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)

    cycle = db.relationship('SkillCycle')
    employee = db.relationship('SkillEmployee', backref=db.backref('promotions', lazy='dynamic'))

    __table_args__ = (
        db.UniqueConstraint('cycle_id', 'employee_id', name='uq_skill_promotion'),
    )

