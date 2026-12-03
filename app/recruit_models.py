"""โมเดลระบบรับสมัคร TVOP Smart Recruit"""
from datetime import datetime

from app import db


class RecruitRequisition(db.Model):
    __tablename__ = 'recruit_requisitions'
    id = db.Column(db.Integer, primary_key=True)
    req_no = db.Column(db.String(24), unique=True, nullable=False, index=True)
    jd_code = db.Column(db.String(40), nullable=True, index=True)
    title = db.Column(db.String(160), nullable=False)
    department = db.Column(db.String(80), nullable=False, default='')
    company = db.Column(db.String(80), nullable=False, default='TVOP')
    jl = db.Column(db.String(12), nullable=False, default='')
    vacancy = db.Column(db.Integer, nullable=False, default=1)
    recruiter = db.Column(db.String(80), nullable=False, default='')
    description = db.Column(db.Text, nullable=True)
    target_date = db.Column(db.Date, nullable=True)
    opened_on = db.Column(db.Date, nullable=False)
    status = db.Column(db.String(20), nullable=False, default='open')  # open, filled, closed
    approval_status = db.Column(db.String(20), nullable=False, default='draft')  # draft, pending_manager, pending_owner, approved, rejected
    approved_on = db.Column(db.Date, nullable=True)
    approval_note = db.Column(db.String(400), nullable=True)
    requested_by_id = db.Column(db.Integer, nullable=True)
    hiring_manager_id = db.Column(db.Integer, nullable=True)
    salary_min = db.Column(db.Integer, default=0)
    salary_max = db.Column(db.Integer, default=0)
    interview_pack = db.Column(db.Text, nullable=True)
    apply_token = db.Column(db.String(64), unique=True, nullable=True)
    apply_open = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, default=datetime.now)

    candidates = db.relationship('RecruitCandidate', backref='requisition', lazy='select')

    @property
    def skill_jd(self):
        from app.recruit_service import resolve_req_jd
        return resolve_req_jd(self)


class RecruitCandidate(db.Model):
    __tablename__ = 'recruit_candidates'
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(24), unique=True, nullable=False, index=True)
    full_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(160), nullable=True)
    phone = db.Column(db.String(40), nullable=True)
    location = db.Column(db.String(80), nullable=True)
    requisition_id = db.Column(db.Integer, db.ForeignKey('recruit_requisitions.id'), nullable=True, index=True)
    experience_years = db.Column(db.Integer, default=0)
    expected_salary = db.Column(db.Integer, default=0)
    current_salary = db.Column(db.Integer, default=0)
    source = db.Column(db.String(40), nullable=False, default='Website')
    stage = db.Column(db.String(24), nullable=False, default='new', index=True)
    education = db.Column(db.String(160), nullable=True)
    degree = db.Column(db.String(80), nullable=True)
    major = db.Column(db.String(120), nullable=True)
    university = db.Column(db.String(160), nullable=True)
    graduation_year = db.Column(db.String(24), nullable=True)
    certificate = db.Column(db.String(240), nullable=True)
    gpa = db.Column(db.String(12), nullable=True)
    current_company = db.Column(db.String(120), nullable=True)
    current_title = db.Column(db.String(120), nullable=True)
    employment_period = db.Column(db.String(80), nullable=True)
    previous_title = db.Column(db.String(120), nullable=True)
    previous_company = db.Column(db.String(120), nullable=True)
    previous_period = db.Column(db.String(80), nullable=True)
    skills = db.Column(db.Text, nullable=True)
    achievements = db.Column(db.Text, nullable=True)
    summary = db.Column(db.Text, nullable=True)
    pdpa = db.Column(db.String(20), nullable=False, default='pending')
    available_days = db.Column(db.Integer, default=30)
    jd_match = db.Column(db.Integer, default=0)
    score_hr = db.Column(db.Integer, default=0)
    score_siiq = db.Column(db.Integer, default=0)
    is_duplicate = db.Column(db.Boolean, default=False)
    referred_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    offer_salary = db.Column(db.Integer, default=0)
    offer_expires = db.Column(db.Date, nullable=True)
    start_date = db.Column(db.Date, nullable=True)
    resume_path = db.Column(db.String(260), nullable=True)
    resume_name = db.Column(db.String(160), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.now)
    last_activity_at = db.Column(db.DateTime, default=datetime.now)
    hired_at = db.Column(db.DateTime, nullable=True)
    stage_changed_at = db.Column(db.DateTime, nullable=True)
    pool_tags = db.Column(db.String(200), nullable=True)
    pool_ready_on = db.Column(db.Date, nullable=True)
    pool_reason = db.Column(db.String(400), nullable=True)
    sensitive_hidden = db.Column(db.Integer, default=0)
    offer_status = db.Column(db.String(20), nullable=False, default='')  # draft, pending_owner, approved, expired, declined
    offer_ref = db.Column(db.String(32), nullable=True)
    offer_reason = db.Column(db.String(400), nullable=True)
    offer_approved_on = db.Column(db.Date, nullable=True)
    uniform_size = db.Column(db.String(20), nullable=True)
    training_note = db.Column(db.String(200), nullable=True)
    buddy_name = db.Column(db.String(80), nullable=True)

    activities = db.relationship(
        'RecruitActivity', backref='candidate', lazy='select',
        cascade='all, delete-orphan', order_by='RecruitActivity.happened_at.desc()',
    )
    interviews = db.relationship(
        'RecruitInterview', backref='candidate', lazy='select',
        cascade='all, delete-orphan', order_by='RecruitInterview.starts_at',
    )


class RecruitActivity(db.Model):
    __tablename__ = 'recruit_activities'
    id = db.Column(db.Integer, primary_key=True)
    candidate_id = db.Column(db.Integer, db.ForeignKey('recruit_candidates.id'), nullable=False, index=True)
    title = db.Column(db.String(200), nullable=False)
    detail = db.Column(db.String(400), nullable=True)
    happened_at = db.Column(db.DateTime, default=datetime.now)


class RecruitInterview(db.Model):
    __tablename__ = 'recruit_interviews'
    id = db.Column(db.Integer, primary_key=True)
    candidate_id = db.Column(db.Integer, db.ForeignKey('recruit_candidates.id'), nullable=False, index=True)
    requisition_id = db.Column(db.Integer, db.ForeignKey('recruit_requisitions.id'), nullable=True)
    title = db.Column(db.String(120), nullable=False)
    starts_at = db.Column(db.DateTime, nullable=False, index=True)
    interviewer = db.Column(db.String(80), nullable=False, default='')
    place = db.Column(db.String(80), nullable=True)
    status = db.Column(db.String(20), nullable=False, default='scheduled')
    score = db.Column(db.Integer, nullable=True)
    note = db.Column(db.String(400), nullable=True)

    cards = db.relationship(
        'RecruitScorecard', backref='interview', lazy='select',
        cascade='all, delete-orphan',
    )


class RecruitScorecard(db.Model):
    """ใบบันทึกคะแนนสัมภาษณ์ แยกตามผู้ให้คะแนน ไม่ย้ายขั้นเอง"""
    __tablename__ = 'recruit_scorecards'
    id = db.Column(db.Integer, primary_key=True)
    interview_id = db.Column(db.Integer, db.ForeignKey('recruit_interviews.id'), nullable=False, index=True)
    reviewer_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    reviewer_name = db.Column(db.String(80), nullable=False, default='')
    skill = db.Column(db.Integer, default=0)
    safety = db.Column(db.Integer, default=0)
    problem = db.Column(db.Integer, default=0)
    communication = db.Column(db.Integer, default=0)
    leadership = db.Column(db.Integer, default=0)
    recommendation = db.Column(db.String(20), nullable=False, default='compare')  # hire, compare, pass
    evidence = db.Column(db.String(400), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.now)
