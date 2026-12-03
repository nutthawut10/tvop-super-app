"""TVOP Smart Recruit — แดชบอร์ด ตำแหน่ง ผู้สมัคร Pipeline สัมภาษณ์ และรายงาน"""
from __future__ import annotations

import io
import os
import re
import secrets
import time
import uuid
from datetime import datetime, timedelta
from functools import wraps

from flask import Blueprint, abort, current_app, flash, jsonify, make_response, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from werkzeug.exceptions import TooManyRequests
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from sqlalchemy import or_
from werkzeug.utils import secure_filename

from app import db, limiter
from app.recruit_models import RecruitActivity, RecruitCandidate, RecruitInterview, RecruitRequisition, RecruitScorecard
from app.recruit_service import (
    SOURCES, STAGE_LABEL, STAGES, activity_ago, build_dashboard,
    candidate_insight, company_name, compute_jd_match, greeting_text,
    PERIOD_CHOICES, compose_posting, compose_questions, hired_count, initials,
    jd_posting_from_skill_jd, money, offer_valid_days, parse_recruit_period,
    pool_matches, posting_parts, posting_blurb, parse_posting_sections, profile_extra_text, public_referral_status,
    question_slots, req_state, resolve_req_jd, salary_band, sla_days,
    sync_candidate_jd_matches,
)

recruit_bp = Blueprint('recruit_bp', __name__, url_prefix='/recruit')
PAGE_SIZE = 8
ALLOWED_RESUME_EXTS = {'pdf', 'doc', 'docx', 'png', 'jpg', 'jpeg'}


def _scope_department():
    """None คือเห็นทุกแผนก สตริงคือหัวหน้าแผนกที่เห็นได้แค่แผนกนั้น"""
    if getattr(current_user, 'has_recruit_access', False):
        return None
    return (getattr(current_user, 'recruit_dept', None) or '').strip()


def _candidate_visible(cand):
    dept = _scope_department()
    if dept is None:
        return True
    return bool(cand and cand.requisition and cand.requisition.department == dept)


def _load_visible():
    reqs, candidates, interviews = _load()
    dept = _scope_department()
    if dept is None:
        return reqs, candidates, interviews
    if not dept:
        return [], [], []
    reqs = [row for row in reqs if (row.department or '') == dept]
    ids = {row.id for row in reqs}
    candidates = [row for row in candidates if row.requisition_id in ids]
    interviews = [row for row in interviews if row.requisition_id in ids]
    return reqs, candidates, interviews


def _ats_required(view):
    @login_required
    @wraps(view)
    def wrapped(*args, **kwargs):
        allowed = getattr(current_user, 'has_recruit_access', False) or getattr(current_user, 'is_hiring_manager', False)
        if not allowed:
            if request.is_json or request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'success': False, 'message': 'ไม่มีสิทธิ์สำหรับทีมรับสมัคร'}), 403
            flash('หน้านี้สำหรับทีมรับสมัครหรือหัวหน้าแผนกที่ได้รับมอบหมาย', 'info')
            return redirect(url_for('recruit_bp.jobs'))
        return view(*args, **kwargs)
    return wrapped


def _recruiter_required(view):
    @login_required
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not getattr(current_user, 'has_recruit_access', False):
            if request.is_json or request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'success': False, 'message': 'ไม่มีสิทธิ์สำหรับทีมรับสมัคร'}), 403
            flash('หน้านี้สำหรับทีมรับสมัคร ผู้ใช้งานทั่วไปดูตำแหน่งที่เปิดรับและแนะนำผู้สมัครได้', 'info')
            return redirect(url_for('recruit_bp.jobs'))
        return view(*args, **kwargs)
    return wrapped


def _load():
    reqs = RecruitRequisition.query.order_by(RecruitRequisition.req_no).all()
    candidates = RecruitCandidate.query.order_by(RecruitCandidate.last_activity_at.desc()).all()
    interviews = RecruitInterview.query.order_by(RecruitInterview.starts_at).all()
    sync_candidate_jd_matches(reqs, candidates)
    return reqs, candidates, interviews


def _next_req_no():
    year = datetime.now().year
    prefix = f'REQ-{year}-'
    last = (
        RecruitRequisition.query.filter(RecruitRequisition.req_no.like(prefix + '%'))
        .order_by(RecruitRequisition.id.desc()).first()
    )
    number = 1
    if last and last.req_no.rsplit('-', 1)[-1].isdigit():
        number = int(last.req_no.rsplit('-', 1)[-1]) + 1
    return f'{prefix}{number:03d}'


def _next_code():
    year = datetime.now().year
    prefix = f'CAN-{year}-'
    last = (
        RecruitCandidate.query.filter(RecruitCandidate.code.like(prefix + '%'))
        .order_by(RecruitCandidate.id.desc()).first()
    )
    number = 1
    if last and last.code.rsplit('-', 1)[-1].isdigit():
        number = int(last.code.rsplit('-', 1)[-1]) + 1
    return f'{prefix}{number:04d}'


def _save_resume(file_storage):
    if not file_storage or not file_storage.filename:
        return None, None, None
    original = file_storage.filename.strip()
    if '.' not in original:
        return None, None, 'ไฟล์เรซูเม่ต้องมีนามสกุล (.pdf, .docx, .jpg, .png)'
    ext = original.rsplit('.', 1)[-1].lower()
    if ext not in ALLOWED_RESUME_EXTS:
        return None, None, 'รองรับเฉพาะไฟล์ .pdf, .doc, .docx, .png, .jpg'
    safe_base = secure_filename(original.rsplit('.', 1)[0])[:60] or 'resume'
    unique_name = f'{safe_base}_{uuid.uuid4().hex[:8]}.{ext}'
    folder = os.path.join(current_app.static_folder, 'uploads', 'recruit')
    os.makedirs(folder, exist_ok=True)
    file_storage.save(os.path.join(folder, unique_name))
    return f'uploads/recruit/{unique_name}', original[:160], None


def _mark_duplicate(candidate):
    if not candidate.email and not candidate.phone and not candidate.full_name:
        return
    query = RecruitCandidate.query.filter(RecruitCandidate.id != (candidate.id or 0))
    clauses = []
    if candidate.email:
        clauses.append(RecruitCandidate.email == candidate.email)
    if candidate.phone and candidate.phone not in ('', '08X-XXX-XXXX'):
        clauses.append(RecruitCandidate.phone == candidate.phone)
    first = (candidate.full_name or '').split()
    if first:
        clauses.append(RecruitCandidate.full_name.ilike(first[0] + '%'))
    if not clauses:
        return
    match = query.filter(or_(*clauses)).first()
    if match and (match.email == candidate.email or (candidate.phone and match.phone == candidate.phone)):
        candidate.is_duplicate = True
        match.is_duplicate = True


def _touch(candidate, title, detail=''):
    candidate.last_activity_at = datetime.now()
    db.session.add(RecruitActivity(
        candidate_id=candidate.id, title=title, detail=(detail or '')[:400], happened_at=datetime.now(),
    ))


def _sync_hired(candidate, previous):
    if candidate.stage == 'hired' and previous != 'hired':
        candidate.hired_at = datetime.now()
        if not candidate.start_date:
            candidate.start_date = datetime.now().date() + timedelta(days=14)
    if previous == 'hired' and candidate.stage != 'hired':
        candidate.hired_at = None
    req = candidate.requisition
    if not req:
        return
    hired = hired_count(req)
    if req.status != 'closed':
        req.status = 'filled' if hired >= (req.vacancy or 1) else 'open'


def _llm_ready():
    try:
        from app.ai_llm import provider_status
        status = provider_status()
        return bool(status.get('groq_ready') or status.get('gemini_ready'))
    except Exception:
        return False


@recruit_bp.app_context_processor
def _inject():
    return {
        'rc_stages': STAGES,
        'rc_stage_label': STAGE_LABEL,
        'rc_sources': SOURCES,
        'rc_initials': initials,
        'rc_money': money,
        'rc_ago': activity_ago,
        'rc_company': company_name(),
        'rc_greeting': greeting_text(),
        'rc_is_recruiter': bool(getattr(current_user, 'is_authenticated', False) and getattr(current_user, 'has_recruit_access', False)),
        'rc_is_owner': bool(getattr(current_user, 'is_authenticated', False) and getattr(current_user, 'is_recruit_owner', False)),
        'rc_is_manager': bool(getattr(current_user, 'is_authenticated', False) and getattr(current_user, 'is_hiring_manager', False)),
        'rc_managed_dept': (getattr(current_user, 'recruit_dept', None) or '') if getattr(current_user, 'is_authenticated', False) else '',
        'rc_public_status': public_referral_status,
        'rc_posting': posting_parts,
        'rc_blurb': posting_blurb,
        'rc_parsed_posting': parse_posting_sections,
        'rc_llm_ready': _llm_ready,
    }


@recruit_bp.route('/')
@login_required
def home():
    if getattr(current_user, 'has_recruit_access', False) or getattr(current_user, 'is_hiring_manager', False):
        return redirect(url_for('recruit_bp.dashboard'))
    return redirect(url_for('recruit_bp.jobs'))


@recruit_bp.route('/dashboard')
@_ats_required
def dashboard():
    from app.recruit_flow import expire_offers, refresh_recruit_alerts
    expire_offers()
    refresh_recruit_alerts()
    all_reqs, all_candidates, all_interviews = _load_visible()
    depts = sorted({r.department for r in all_reqs if r.department})
    dept = (request.args.get('dept') or '').strip()
    status = (request.args.get('status') or '').strip()
    q = (request.args.get('q') or '').strip().lower()
    period = parse_recruit_period(request.args)

    full_states = {r.id: req_state(r) for r in all_reqs}
    scoped_reqs = []
    for r in all_reqs:
        if dept and r.department != dept:
            continue
        if status and full_states[r.id]['label'] != status:
            continue
        if q:
            blob = f'{r.req_no} {r.title} {r.department} {r.jl}'.lower()
            if q not in blob:
                continue
        scoped_reqs.append(r)

    if dept or status or q:
        scoped_req_ids = {r.id for r in scoped_reqs}
        scoped_candidates = [c for c in all_candidates if c.requisition_id in scoped_req_ids]
        scoped_cand_ids = {c.id for c in scoped_candidates}
        scoped_interviews = [
            i for i in all_interviews
            if i.requisition_id in scoped_req_ids or i.candidate_id in scoped_cand_ids
        ]
    else:
        scoped_candidates = all_candidates
        scoped_interviews = all_interviews

    metrics = build_dashboard(scoped_reqs, scoped_candidates, scoped_interviews, months_window=period['months'])
    if dept or status or q:
        full_metrics = build_dashboard(all_reqs, all_candidates, all_interviews, months_window=period['months'])
        all_departments = full_metrics['departments']
    else:
        all_departments = metrics['departments']

    return render_template(
        'recruit/dashboard.html',
        metrics=metrics,
        reqs=scoped_reqs,
        all_reqs=all_reqs,
        depts=depts,
        all_departments=all_departments,
        dept=dept,
        status=status,
        q=q,
        period=period,
        period_choices=PERIOD_CHOICES,
        pool_groups=pool_matches(scoped_reqs, scoped_candidates),
        pending_reqs=[row for row in scoped_reqs if (row.approval_status or 'approved') != 'approved'],
    )


@recruit_bp.route('/requisitions')
@_ats_required
def requisitions():
    reqs, candidates, _interviews = _load_visible()
    metrics = build_dashboard(reqs, candidates, [])
    q = (request.args.get('q') or '').strip().lower()
    dept = (request.args.get('dept') or '').strip()
    status = (request.args.get('status') or '').strip()
    jl = (request.args.get('jl') or '').strip()
    view = request.args.get('view') or 'table'
    rows = []
    for req in reqs:
        state = metrics['states'][req.id]
        blob = f'{req.req_no} {req.title} {req.department}'.lower()
        if q and q not in blob:
            continue
        if dept and req.department != dept:
            continue
        if jl and req.jl != jl:
            continue
        if status and state['label'] != status:
            continue
        cand = [c for c in candidates if c.requisition_id == req.id]
        rows.append({'req': req, 'state': state, 'candidates': cand})
    page = max(1, request.args.get('page', type=int) or 1)
    start = (page - 1) * PAGE_SIZE
    depts = sorted({r.department for r in reqs if r.department})
    levels = sorted({r.jl for r in reqs if r.jl})
    return render_template(
        'recruit/requisitions.html',
        rows=rows[start:start + PAGE_SIZE],
        total=len(rows),
        page=page,
        pages=max(1, (len(rows) + PAGE_SIZE - 1) // PAGE_SIZE),
        metrics=metrics,
        depts=depts,
        levels=levels,
        q=q, dept=dept, status=status, jl=jl, view=view,
    )


@recruit_bp.route('/requisitions/new', methods=['GET', 'POST'])
@recruit_bp.route('/requisitions/<int:req_id>/edit', methods=['GET', 'POST'])
@_recruiter_required
def requisition_form(req_id=None):
    from app.models import SkillJD, User
    req = RecruitRequisition.query.get(req_id) if req_id else None
    if req_id and not req:
        flash('ไม่พบตำแหน่ง', 'warning')
        return redirect(url_for('recruit_bp.requisitions'))
    if request.method == 'POST':
        title = (request.form.get('title') or '').strip()
        if not title:
            flash('กรุณาใส่ชื่อตำแหน่ง', 'warning')
            return redirect(request.url)
        if req is None:
            req = RecruitRequisition(
                req_no=_next_req_no(), opened_on=datetime.now().date(), status='open', approval_status='draft',
            )
            db.session.add(req)
        req.jd_code = (request.form.get('jd_code') or '').strip()[:40] or None
        if hasattr(req, '_skill_jd_cache'):
            delattr(req, '_skill_jd_cache')
        req.title = title[:160]
        req.department = (request.form.get('department') or '').strip()[:80]
        req.company = (request.form.get('company') or company_name()).strip()[:80]
        req.jl = (request.form.get('jl') or '').strip()[:12]
        req.vacancy = max(1, request.form.get('vacancy', type=int) or 1)
        req.recruiter = (request.form.get('recruiter') or 'Recruitment Team').strip()[:80]
        req.description = compose_posting(
            request.form.get('post_overview'),
            request.form.get('post_duties'),
            request.form.get('post_requirements'),
            request.form.get('post_benefits'),
        )
        req.salary_min = max(0, request.form.get('salary_min', type=int) or 0)
        req.salary_max = max(0, request.form.get('salary_max', type=int) or 0)
        req.hiring_manager_id = request.form.get('hiring_manager_id', type=int) or None
        req.interview_pack = compose_questions([request.form.get(f'question_{i}') for i in range(1, 7)])
        target = (request.form.get('target_date') or '').strip()
        try:
            req.target_date = datetime.strptime(target, '%Y-%m-%d').date() if target else None
        except ValueError:
            req.target_date = None
        action = (request.form.get('status') or '').strip()
        if action in ('open', 'filled', 'closed'):
            req.status = action
        db.session.flush()
        for cand in (req.candidates or []):
            cand.jd_match = candidate_insight(cand)['match']
        if request.form.get('submit_approval') == '1' and (req.approval_status or 'draft') in ('draft', 'rejected'):
            from app.recruit_flow import submit_requisition
            message = submit_requisition(req, current_user)
            db.session.commit()
            flash(message, 'success')
            return redirect(url_for('recruit_bp.requisitions'))
        db.session.commit()
        flash('บันทึกตำแหน่งแล้ว ยังไม่ขึ้นประกาศจนกว่าจะอนุมัติ', 'success')
        return redirect(url_for('recruit_bp.requisition_form', req_id=req.id))

    skill_jds = SkillJD.query.order_by(SkillJD.jd_code).all()
    prefill_code = (request.args.get('jd_code') or '').strip()
    linked_jd = resolve_req_jd(req) if req else (SkillJD.query.filter_by(jd_code=prefill_code).first() if prefill_code else None)
    prefill_pack = jd_posting_from_skill_jd(linked_jd) if (not req and linked_jd) else None

    people = User.query.filter_by(is_active=True).order_by(User.name).all()
    departments = sorted({(person.department or '').strip() for person in people if (person.department or '').strip()})
    for j in skill_jds:
        jd_dept = (j.department or j.function_name or '').strip()
        if jd_dept and jd_dept not in departments:
            departments.append(jd_dept)
    current_dept = (req.department if req else (prefill_pack['department'] if prefill_pack else '')).strip()
    if current_dept and current_dept not in departments:
        departments.append(current_dept)
    departments.sort(key=str.lower)

    if req:
        posting = posting_parts(req.description)
        questions = question_slots(req.interview_pack)
        band = salary_band(req)
    elif prefill_pack:
        posting = posting_parts(prefill_pack['description'])
        questions = question_slots('\n'.join(prefill_pack['questions']))
        band = (prefill_pack['salary_min'], prefill_pack['salary_max'])
    else:
        posting = posting_parts('')
        questions = question_slots('')
        band = (0, 0)

    return render_template(
        'recruit/requisition_form.html',
        req=req,
        prefill_pack=prefill_pack,
        linked_jd=linked_jd,
        skill_jds=skill_jds,
        people=people,
        departments=departments,
        band=band,
        posting=posting,
        questions=questions,
    )


@recruit_bp.route('/api/jd-template', methods=['GET', 'POST'])
@_recruiter_required
def api_jd_template():
    from app.models import SkillJD
    payload = (request.get_json(silent=True) or request.form) if request.method == 'POST' else request.args
    jd_code = (payload.get('jd_code') or '').strip()
    if not jd_code:
        return jsonify({'success': False, 'message': 'กรุณาเลือก JD จากคลัง Skill Matrix'}), 400
    jd = SkillJD.query.filter_by(jd_code=jd_code).first()
    if not jd:
        return jsonify({'success': False, 'message': f'ไม่พบ JD รหัส {jd_code}'}), 404
    pack = jd_posting_from_skill_jd(jd)
    pack['jd_view_url'] = url_for('skill_bp.jd_view', jd_id=jd.id)
    pack['success'] = True
    return jsonify(pack)


@recruit_bp.route('/requisitions/<int:req_id>/approval', methods=['POST'])
@_ats_required
def requisition_approval(req_id):
    from app.recruit_flow import decide_requisition
    req = RecruitRequisition.query.get_or_404(req_id)
    action = (request.form.get('action') or '').strip()
    ok, message = decide_requisition(req, current_user, action, request.form.get('note') or '')
    if ok:
        db.session.commit()
        flash(message, 'success')
    else:
        flash(message, 'warning')
    return redirect(request.referrer or url_for('recruit_bp.requisitions'))


@recruit_bp.route('/api/draft-jd', methods=['POST'])
@_recruiter_required
def api_draft_jd():
    from app.recruit_ai import draft_job_pack
    payload = request.get_json(silent=True) or request.form
    pack = draft_job_pack(
        payload.get('title') or '',
        payload.get('department') or '',
        payload.get('jl') or '',
        payload.get('jd_code') or '',
    )
    conf = pack.get('confidence') or {}
    return jsonify({
        'success': True,
        'description': pack['description'],
        'duties': pack.get('duties') or '',
        'requirements': pack.get('requirements') or '',
        'benefits': pack.get('benefits') or '',
        'questions': pack['questions'],
        'jd_code': pack.get('jd_code') or '',
        'provider': pack.get('provider') or '',
        'confidence': conf,
        'confidence_avg': conf.get('avg') or 0,
    })


def _candidate_filters():
    return {
        'q': (request.args.get('q') or '').strip().lower(),
        'source': (request.args.get('source') or '').strip(),
        'stage': (request.args.get('stage') or '').strip(),
        'req_id': request.args.get('req', type=int),
        'flag': (request.args.get('flag') or '').strip(),
    }


def _candidate_matches(cand, filters):
    blob = ' '.join(filter(None, [
        cand.full_name, cand.code, cand.skills, cand.current_title, cand.education,
        cand.degree, cand.major, cand.university, cand.certificate,
        cand.previous_title, cand.current_company, cand.achievements,
    ])).lower()
    q = filters['q']
    if q and q not in blob:
        return False
    if filters['source'] and cand.source != filters['source']:
        return False
    if filters['stage'] and cand.stage != filters['stage']:
        return False
    if filters['req_id'] and cand.requisition_id != filters['req_id']:
        return False
    if filters['flag'] == 'dup' and not cand.is_duplicate:
        return False
    if filters['flag'] == 'pdpa' and cand.pdpa == 'valid':
        return False
    if filters['flag'] == 'attention' and not (cand.is_duplicate or cand.pdpa != 'valid'):
        return False
    return True


def _filtered_candidates(filters=None, only_ids=None):
    rows = _load_visible()[1]
    if only_ids is not None:
        return [cand for cand in rows if cand.id in only_ids]
    filters = filters or _candidate_filters()
    return [cand for cand in rows if _candidate_matches(cand, filters)]


@recruit_bp.route('/candidates')
@_ats_required
def candidates():
    reqs, rows, _interviews = _load_visible()
    filters = _candidate_filters()
    q = filters['q']
    source = filters['source']
    stage = filters['stage']
    req_id = filters['req_id']
    flag = filters['flag']
    view = request.args.get('view') or 'table'
    selected_id = request.args.get('id', type=int)
    filtered = [cand for cand in rows if _candidate_matches(cand, filters)]
    page = max(1, request.args.get('page', type=int) or 1)
    start = (page - 1) * PAGE_SIZE
    selected = next((c for c in rows if c.id == selected_id), None) if selected_id else None
    new_month = sum(1 for c in rows if c.created_at and c.created_at.month == datetime.now().month and c.created_at.year == datetime.now().year)
    return render_template(
        'recruit/candidates.html',
        rows=filtered[start:start + PAGE_SIZE],
        total=len(filtered),
        all_count=len(rows),
        new_month=new_month,
        in_process=sum(1 for c in rows if c.stage in ('screening', 'shortlisted', 'interview', 'offer')),
        pool=sum(1 for c in rows if c.stage == 'talent_pool'),
        duplicates=sum(1 for c in rows if c.is_duplicate),
        pdpa_pending=sum(1 for c in rows if c.pdpa != 'valid'),
        page=page,
        pages=max(1, (len(filtered) + PAGE_SIZE - 1) // PAGE_SIZE),
        reqs=reqs, q=q, source=source, stage=stage, req_id=req_id, flag=flag, view=view, selected=selected,
    )


@recruit_bp.route('/candidates/export-pdf')
@_ats_required
def candidates_pdf():
    raw_ids = [int(item) for item in request.args.getlist('ids') if str(item).isdigit()]
    if raw_ids:
        picked = _filtered_candidates(only_ids=set(raw_ids))
    else:
        picked = _filtered_candidates()
    if not picked:
        flash('ไม่มีผู้สมัครให้ส่งออก', 'warning')
        return redirect(request.referrer or url_for('recruit_bp.candidates'))
    if len(picked) > 80:
        flash('ส่งออก PDF ได้ครั้งละไม่เกิน 80 คน กรองรายการหรือเลือกเฉพาะคนที่ต้องการ', 'warning')
        return redirect(request.referrer or url_for('recruit_bp.candidates'))
    from app.models import User
    from app.recruit_pdf import build_candidates_pdf
    referrer_ids = {cand.referred_by_id for cand in picked if cand.referred_by_id}
    referrers = {}
    if referrer_ids:
        for user in User.query.filter(User.id.in_(referrer_ids)):
            referrers[user.id] = user.name or user.employee_id
    try:
        payload = build_candidates_pdf(picked, referrers)
    except Exception:
        current_app.logger.exception('recruit pdf export failed')
        flash('สร้างแฟ้ม PDF ไม่สำเร็จ', 'warning')
        return redirect(request.referrer or url_for('recruit_bp.candidates'))
    stamp = datetime.now().strftime('%Y%m%d')
    filename = f'{picked[0].code}.pdf' if len(picked) == 1 else f'recruit-candidates-{len(picked)}-{stamp}.pdf'
    return send_file(
        io.BytesIO(payload),
        mimetype='application/pdf',
        as_attachment=True,
        download_name=filename,
    )


@recruit_bp.route('/candidates/new', methods=['GET', 'POST'])
@recruit_bp.route('/candidates/<int:candidate_id>/edit', methods=['GET', 'POST'])
@_recruiter_required
def candidate_new(candidate_id=None):
    cand = RecruitCandidate.query.get(candidate_id) if candidate_id else None
    if candidate_id and not cand:
        flash('ไม่พบผู้สมัคร', 'warning')
        return redirect(url_for('recruit_bp.candidates'))
    reqs = RecruitRequisition.query.filter(RecruitRequisition.status != 'closed').order_by(RecruitRequisition.title).all()
    if request.method == 'POST':
        name = (request.form.get('full_name') or '').strip()
        if not name:
            flash('กรุณาใส่ชื่อผู้สมัคร', 'warning')
            return redirect(request.url)
        is_new = cand is None
        req_obj = RecruitRequisition.query.get(request.form.get('requisition_id', type=int) or 0)
        if is_new:
            cand = RecruitCandidate(
                code=_next_code(),
                stage='new',
                created_at=datetime.now(),
            )
            db.session.add(cand)
        cand.full_name = name[:120]
        cand.requisition_id = req_obj.id if req_obj else cand.requisition_id
        cand.source = (request.form.get('source') or 'Website').strip()[:40]
        _assign_profile(cand, request.form)
        if req_obj:
            cand.requisition = req_obj
        hidden_count = request.form.get('sensitive_hidden', type=int)
        if hidden_count:
            cand.sensitive_hidden = hidden_count
        cand.pdpa = 'valid' if request.form.get('pdpa') == 'valid' else 'pending'
        cand.jd_match = candidate_insight(cand)['match']
        cand.last_activity_at = datetime.now()

        resume_file = request.files.get('resume_file')
        pre_uploaded_path = (request.form.get('uploaded_resume_path') or '').strip()
        pre_uploaded_name = (request.form.get('uploaded_resume_name') or '').strip()
        if resume_file and resume_file.filename:
            rel_path, orig_name, err = _save_resume(resume_file)
            if err:
                flash(err, 'warning')
                return redirect(request.url)
            cand.resume_path = rel_path
            cand.resume_name = orig_name
        elif pre_uploaded_path.startswith('uploads/recruit/') and '..' not in pre_uploaded_path:
            cand.resume_path = pre_uploaded_path[:260]
            cand.resume_name = (pre_uploaded_name or os.path.basename(pre_uploaded_path))[:160]

        db.session.flush()
        _mark_duplicate(cand)
        _touch(cand, 'เพิ่มผู้สมัครโดยทีมรับสมัคร' if is_new else 'แก้ไขประวัติผู้สมัคร', cand.source)
        db.session.commit()
        flash(f'บันทึกข้อมูล {cand.full_name} แล้ว', 'success')
        return redirect(url_for('recruit_bp.profile', candidate_id=cand.id))
    from app.ai_llm import provider_status
    return render_template('recruit/candidate_form.html', reqs=reqs, cand=cand, ai_status=provider_status())


@recruit_bp.route('/api/parse-resume', methods=['POST'])
@login_required
def api_parse_resume():
    from app.recruit_ai import parse_resume_with_ai
    resume_file = request.files.get('resume_file')
    if not resume_file or not resume_file.filename:
        return jsonify({'success': False, 'message': 'กรุณาเลือกไฟล์เรซูเม่ (.pdf, .docx, .jpg, .png)'}), 400
    rel_path, orig_name, err = _save_resume(resume_file)
    if err or not rel_path:
        return jsonify({'success': False, 'message': err or 'ไม่สามารถบันทึกไฟล์ได้'}), 400

    abs_path = os.path.join(current_app.static_folder, rel_path.replace('/', os.sep))
    reqs = RecruitRequisition.query.filter(RecruitRequisition.status != 'closed').order_by(RecruitRequisition.title).all()
    req_id = request.form.get('requisition_id', type=int)
    selected_req = next((r for r in reqs if r.id == req_id), None) if req_id else None

    try:
        result = parse_resume_with_ai(abs_path, orig_name, reqs=reqs, selected_req=selected_req)
    except Exception as exc:
        return jsonify({'success': False, 'message': f'สกัดข้อมูลไม่สำเร็จ: {exc}'}), 500

    return jsonify({
        'success': True,
        'resume_path': rel_path,
        'resume_name': orig_name,
        'resume_url': url_for('static', filename=rel_path),
        'fields': result['fields'],
        'confidence': result.get('confidence') or {},
        'confidence_avg': result.get('confidence_avg') or 0,
        'provider': result['provider'],
        'model': result['model'],
        'extractor': result['extractor'],
        'text_preview': result['text_preview'],
        'has_raw_text': result['has_raw_text'],
        'sensitive_hidden': result.get('sensitive_hidden') or 0,
    })


@recruit_bp.route('/api/score-preview', methods=['POST'])
@login_required
def api_score_preview():
    """พรีวิวคะแนนจากช่องที่กำลังกรอก ใช้สูตรเดียวกับหน้าโปรไฟล์"""
    from types import SimpleNamespace
    data = request.get_json(silent=True) or {}

    def _num(value):
        try:
            return max(0, int(value or 0))
        except (TypeError, ValueError):
            return 0

    req = RecruitRequisition.query.get(_num(data.get('requisition_id')))
    draft = SimpleNamespace(
        requisition=req,
        education=(data.get('education') or ''),
        degree=(data.get('degree') or ''),
        major=(data.get('major') or ''),
        university=(data.get('university') or ''),
        graduation_year=(data.get('graduation_year') or ''),
        certificate=(data.get('certificate') or ''),
        gpa=(data.get('gpa') or ''),
        current_title=(data.get('current_title') or ''),
        previous_title=(data.get('previous_title') or ''),
        skills=(data.get('skills') or ''),
        summary=(data.get('summary') or ''),
        achievements=(data.get('achievements') or ''),
        experience_years=_num(data.get('experience_years')),
        current_salary=_num(data.get('current_salary')),
        expected_salary=_num(data.get('expected_salary')),
        available_days=_num(data.get('available_days')),
    )
    pack = candidate_insight(draft)
    return jsonify({'success': True, 'match': pack['match'], 'bars': pack['bars'], 'note': pack['note']})


@recruit_bp.route('/candidates/<int:candidate_id>')
@_ats_required
def profile(candidate_id):
    from app.models import SkillEmployee
    cand = RecruitCandidate.query.get_or_404(candidate_id)
    if not _candidate_visible(cand):
        flash('ผู้สมัครนี้อยู่นอกแผนกที่คุณดูแล', 'warning')
        return redirect(url_for('recruit_bp.candidates'))
    now = datetime.now()
    next_interview = next(
        (i for i in cand.interviews if i.status == 'scheduled' and i.starts_at and i.starts_at >= now - timedelta(hours=2)),
        None,
    )
    cards = RecruitScorecard.query.join(RecruitInterview).filter(RecruitInterview.candidate_id == cand.id).all()
    low, high = salary_band(cand.requisition)
    insights = candidate_insight(cand)
    if cand.jd_match != insights['match']:
        cand.jd_match = insights['match']
        db.session.commit()
    skill_emp = SkillEmployee.query.filter(
        (SkillEmployee.full_name == cand.full_name) | (SkillEmployee.employee_code == cand.code)
    ).first()
    return render_template(
        'recruit/profile.html',
        cand=cand,
        req_state=req_state(cand.requisition) if cand.requisition else None,
        insights=insights,
        linked_jd=insights.get('jd'),
        skill_emp=skill_emp,
        next_interview=next_interview,
        scorecards=cards,
        salary_low=low,
        salary_high=high,
    )


@recruit_bp.route('/candidates/<int:candidate_id>/sync-skill-matrix', methods=['POST'])
@_recruiter_required
def sync_candidate_to_skill_matrix(candidate_id):
    """ส่งต่อผู้สมัครที่รับเข้าทำงาน (หรือเลือกซิงก์) ไปยัง Skill Matrix พร้อมผูก JD และสร้างแถวประเมินสมรรถนะ"""
    from app.models import SkillCycle, SkillEmployee
    from app import skill_service as sk_svc

    cand = RecruitCandidate.query.get_or_404(candidate_id)
    req = cand.requisition
    jd = resolve_req_jd(req) if req else None
    jd_code = jd.jd_code if jd else (getattr(req, 'jd_code', None) or '')
    emp_code = (request.form.get('employee_code') or '').strip() or cand.code
    emp = SkillEmployee.query.filter(
        (SkillEmployee.employee_code == emp_code) | (SkillEmployee.full_name == cand.full_name)
    ).first()
    is_new = emp is None
    if is_new:
        emp = SkillEmployee(employee_code=emp_code, full_name=cand.full_name, is_active=True)
        db.session.add(emp)
    emp.full_name = cand.full_name
    emp.position = (jd.position if jd else (req.title if req else cand.current_title or 'พนักงานใหม่'))[:200]
    emp.department = (jd.department if jd and jd.department else (req.department if req else ''))[:160]
    emp.function_name = (jd.function_name if jd and jd.function_name else emp.department)[:160]
    emp.unit_code = (jd.unit_code if jd and jd.unit_code else 'PROD')[:20]
    emp.line_code = (jd.line_code if jd and jd.line_code else 'FAC')[:20]
    jl_raw = (jd.jl_uc if jd and jd.jl_uc else (req.jl if req else 'JL4'))[:20]
    emp.jl = jl_raw
    m_jl = re.search(r'(\d+)', jl_raw or '')
    emp.jl_number = int(m_jl.group(1)) if m_jl else 4
    emp.track = (jd.track if jd and jd.track else 'Professional/Specialist')[:40]
    if jd_code:
        emp.jd_code = jd_code
    db.session.flush()

    created_rows = 0
    cycle = SkillCycle.query.filter_by(is_active=True).order_by(SkillCycle.id.desc()).first()
    if not cycle:
        cycle = SkillCycle.query.order_by(SkillCycle.id.desc()).first()
    if cycle and emp.jd_code:
        try:
            stats = sk_svc.generate_cycle_rows(cycle, employees=[emp], overwrite_required=True)
            created_rows = (stats.get('created') or 0) + (stats.get('updated') or 0)
        except Exception:
            pass

    _touch(
        cand,
        'ซิงก์ข้อมูลเข้า Skill Matrix',
        f'รหัส {emp.employee_code} · ผูก {emp.jd_code or "ไม่ระบุ JD"} · สร้างสมรรถนะ {created_rows} รายการ',
    )
    db.session.commit()
    flash(
        f'ส่งต่อ {cand.full_name} ไปยัง Skill Matrix เรียบร้อย (รหัส {emp.employee_code} · JD {emp.jd_code or "-"} · สมรรถนะ {created_rows} ข้อ)',
        'success',
    )
    return redirect(url_for('recruit_bp.profile', candidate_id=cand.id))


@recruit_bp.route('/candidates/<int:candidate_id>/offer', methods=['POST'])
@_recruiter_required
def offer_submit(candidate_id):
    from app.recruit_flow import submit_offer
    cand = RecruitCandidate.query.get_or_404(candidate_id)
    ok, message = submit_offer(cand, current_user, request.form.get('offer_salary', type=int) or 0, request.form.get('offer_reason') or '')
    if ok:
        _touch(cand, 'ส่งข้อเสนอให้เจ้าของระบบ', message)
        db.session.commit()
        flash(message, 'success')
    else:
        flash(message, 'warning')
    return redirect(url_for('recruit_bp.profile', candidate_id=cand.id))


@recruit_bp.route('/candidates/<int:candidate_id>/offer/approve', methods=['POST'])
@_recruiter_required
def offer_approve(candidate_id):
    from app.recruit_flow import approve_offer
    cand = RecruitCandidate.query.get_or_404(candidate_id)
    ok, message = approve_offer(cand, current_user)
    if ok:
        _touch(cand, 'อนุมัติข้อเสนอจ้าง', cand.offer_ref or '')
        db.session.commit()
        flash(message, 'success')
    else:
        flash(message, 'warning')
    return redirect(url_for('recruit_bp.profile', candidate_id=cand.id))


@recruit_bp.route('/candidates/<int:candidate_id>/offer/letter')
@_ats_required
def offer_letter(candidate_id):
    cand = RecruitCandidate.query.get_or_404(candidate_id)
    if not _candidate_visible(cand) or cand.offer_status != 'approved':
        flash('ข้อเสนอนี้ยังไม่ได้รับการอนุมัติ', 'warning')
        return redirect(url_for('recruit_bp.profile', candidate_id=cand.id))
    low, high = salary_band(cand.requisition)
    return render_template('recruit/offer_letter.html', cand=cand, salary_low=low, salary_high=high)


@recruit_bp.route('/candidates/<int:candidate_id>/pool', methods=['POST'])
@_recruiter_required
def save_pool(candidate_id):
    cand = RecruitCandidate.query.get_or_404(candidate_id)
    cand.stage = 'talent_pool'
    cand.stage_changed_at = datetime.now()
    cand.pool_tags = (request.form.get('pool_tags') or '').strip()[:200]
    cand.pool_reason = (request.form.get('pool_reason') or '').strip()[:400]
    ready = (request.form.get('pool_ready_on') or '').strip()
    try:
        cand.pool_ready_on = datetime.strptime(ready, '%Y-%m-%d').date() if ready else None
    except ValueError:
        cand.pool_ready_on = None
    _touch(cand, 'เก็บเข้า Talent Pool', cand.pool_tags or cand.pool_reason or '')
    db.session.commit()
    from app.recruit_flow import notify_referrer
    notify_referrer(cand)
    flash('บันทึก Talent Pool แล้ว', 'success')
    return redirect(url_for('recruit_bp.profile', candidate_id=cand.id))


@recruit_bp.route('/candidates/<int:candidate_id>/pool/assign', methods=['POST'])
@_recruiter_required
def assign_pool(candidate_id):
    cand = RecruitCandidate.query.get_or_404(candidate_id)
    req = RecruitRequisition.query.get(request.form.get('requisition_id', type=int) or 0)
    if not req or (req.approval_status or '') != 'approved':
        flash('เลือกตำแหน่งที่อนุมัติแล้ว', 'warning')
        return redirect(request.referrer or url_for('recruit_bp.dashboard'))
    cand.requisition_id = req.id
    cand.stage = 'screening'
    cand.stage_changed_at = datetime.now()
    cand.jd_match = compute_jd_match(
        req, ', '.join(filter(None, [cand.skills or '', cand.pool_tags or ''])),
        cand.summary or '', cand.current_title or '', cand.experience_years or 0,
        extra=profile_extra_text(cand),
    )
    _touch(cand, 'ดึงจาก Talent Pool', req.title)
    db.session.commit()
    flash(f'{cand.full_name} เข้า Pipeline ของ {req.title} แล้ว', 'success')
    return redirect(url_for('recruit_bp.pipeline', req=req.id))


@recruit_bp.route('/candidates/<int:candidate_id>/onboarding', methods=['POST'])
@_recruiter_required
def save_onboarding(candidate_id):
    cand = RecruitCandidate.query.get_or_404(candidate_id)
    start = (request.form.get('start_date') or '').strip()
    try:
        cand.start_date = datetime.strptime(start, '%Y-%m-%d').date() if start else cand.start_date
    except ValueError:
        pass
    cand.uniform_size = (request.form.get('uniform_size') or '').strip()[:20]
    cand.training_note = (request.form.get('training_note') or '').strip()[:200]
    cand.buddy_name = (request.form.get('buddy_name') or '').strip()[:80]
    _touch(cand, 'บันทึกการส่งต่องานวันแรก', f"ยูนิฟอร์ม {cand.uniform_size or '-'} · พี่เลี้ยง {cand.buddy_name or '-'}")
    db.session.commit()
    flash('บันทึกการส่งต่อไปโรงงานแล้ว', 'success')
    return redirect(url_for('recruit_bp.profile', candidate_id=cand.id))


@recruit_bp.route('/candidates/<int:candidate_id>/resume', methods=['POST'])
@_recruiter_required
def upload_candidate_resume(candidate_id):
    cand = RecruitCandidate.query.get_or_404(candidate_id)
    resume_file = request.files.get('resume_file')
    rel_path, orig_name, err = _save_resume(resume_file)
    if err or not rel_path:
        flash(err or 'กรุณาเลือกไฟล์เรซูเม่', 'warning')
        return redirect(url_for('recruit_bp.profile', candidate_id=cand.id))
    cand.resume_path = rel_path
    cand.resume_name = orig_name
    _touch(cand, 'อัปโหลดไฟล์เรซูเม่', orig_name)
    db.session.commit()
    flash('อัปโหลดไฟล์เรซูเม่เรียบร้อยแล้ว', 'success')
    return redirect(url_for('recruit_bp.profile', candidate_id=cand.id, tab='documents'))


_RESUME_MIME = {
    'pdf': 'application/pdf',
    'png': 'image/png',
    'jpg': 'image/jpeg',
    'jpeg': 'image/jpeg',
    'gif': 'image/gif',
    'webp': 'image/webp',
}


def _resume_on_disk(cand):
    path = _owned_resume_path(cand.resume_path)
    if not path:
        return None, None
    abs_path = os.path.join(current_app.static_folder, path.replace('/', os.sep))
    ext = path.rsplit('.', 1)[-1].lower()
    return abs_path, ext


def _docx_preview_html(abs_path, title):
    from html import escape
    from docx import Document
    doc = Document(abs_path)
    parts = []
    for paragraph in doc.paragraphs:
        text = (paragraph.text or '').strip()
        if text:
            parts.append(f'<p>{escape(text)}</p>')
    for table in doc.tables:
        rows = []
        for row in table.rows:
            cells = ''.join(f'<td>{escape((cell.text or "").strip())}</td>' for cell in row.cells)
            rows.append(f'<tr>{cells}</tr>')
        if rows:
            parts.append('<table>' + ''.join(rows) + '</table>')
    body = ''.join(parts) or '<p>ไฟล์นี้ไม่มีข้อความที่อ่านได้</p>'
    safe_title = escape(title or 'เอกสารแนบ')
    return (
        '<!doctype html><html lang="th"><head><meta charset="utf-8">'
        f'<title>{safe_title}</title><style>'
        'body{font-family:Segoe UI,Tahoma,sans-serif;margin:28px;color:#17211c;line-height:1.6;font-size:15px}'
        'table{border-collapse:collapse;width:100%;margin:12px 0}td{border:1px solid #d5ddd8;padding:6px 8px;vertical-align:top}'
        '</style></head><body>' + body + '</body></html>'
    )


@recruit_bp.route('/candidates/<int:candidate_id>/resume/file')
@_ats_required
def candidate_resume_file(candidate_id):
    cand = RecruitCandidate.query.get_or_404(candidate_id)
    if not _candidate_visible(cand):
        abort(404)
    abs_path, ext = _resume_on_disk(cand)
    if not abs_path:
        abort(404)
    name = cand.resume_name or os.path.basename(abs_path)
    download = request.args.get('download') == '1'
    if not download and ext == 'docx':
        try:
            html = _docx_preview_html(abs_path, name)
        except Exception:
            html = (
                '<!doctype html><html lang="th"><meta charset="utf-8">'
                '<body style="font-family:sans-serif;padding:24px">เปิดตัวอย่างไฟล์ Word ไม่ได้ ใช้ปุ่มดาวน์โหลดแล้วเปิดด้วย Word</body></html>'
            )
        resp = make_response(html)
        resp.headers['Content-Type'] = 'text/html; charset=utf-8'
        resp.headers['X-Frame-Options'] = 'SAMEORIGIN'
        return resp
    if not download and ext == 'doc':
        resp = make_response(
            '<!doctype html><html lang="th"><meta charset="utf-8">'
            '<body style="font-family:sans-serif;padding:24px">ไฟล์ .doc รุ่นเก่าเปิดในหน้านี้ไม่ได้ ใช้ปุ่มดาวน์โหลดแล้วเปิดด้วย Word</body></html>'
        )
        resp.headers['Content-Type'] = 'text/html; charset=utf-8'
        resp.headers['X-Frame-Options'] = 'SAMEORIGIN'
        return resp
    return send_file(
        abs_path,
        mimetype=_RESUME_MIME.get(ext, 'application/octet-stream'),
        as_attachment=download,
        download_name=name,
    )


@recruit_bp.route('/candidates/<int:candidate_id>/stage', methods=['POST'])
@_recruiter_required
def move_stage(candidate_id):
    cand = RecruitCandidate.query.get_or_404(candidate_id)
    payload = request.get_json(silent=True) if request.is_json else None
    stage = ((payload.get('stage') if payload else None) or request.form.get('stage') or '').strip()
    if stage not in STAGE_LABEL:
        if request.is_json or request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({'success': False, 'message': 'สถานะไม่ถูกต้อง'}), 400
        flash('สถานะไม่ถูกต้อง', 'warning')
        return redirect(request.referrer or url_for('recruit_bp.profile', candidate_id=cand.id))
    previous = cand.stage
    cand.stage = stage
    cand.stage_changed_at = datetime.now()
    if stage == 'offer' and not cand.offer_expires:
        cand.offer_expires = datetime.now().date() + timedelta(days=offer_valid_days())
    if stage == 'offer' and not cand.offer_status:
        cand.offer_status = 'draft'
    _sync_hired(cand, previous)
    _touch(cand, f'ย้ายสถานะเป็น {STAGE_LABEL[stage]}')
    db.session.commit()
    from app.recruit_flow import notify_referrer
    notify_referrer(cand)
    if request.is_json or request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        st = req_state(cand.requisition) if cand.requisition else None
        return jsonify({
            'success': True,
            'candidate_id': cand.id,
            'stage': stage,
            'stage_label': STAGE_LABEL[stage],
            'req_state': st,
            'message': f'{cand.full_name} ย้ายไปขั้น {STAGE_LABEL[stage]}',
        })
    flash(f'{cand.full_name} อยู่ที่ขั้น {STAGE_LABEL[stage]}', 'success')
    return redirect(request.referrer or url_for('recruit_bp.profile', candidate_id=cand.id))


@recruit_bp.route('/candidates/bulk', methods=['POST'])
@_recruiter_required
def bulk_candidates():
    ids = request.form.getlist('candidate_ids', type=int)
    action = (request.form.get('bulk_action') or '').strip()
    if not ids or not action:
        flash('กรุณาเลือกผู้สมัครและคำสั่งที่ต้องการ', 'warning')
        return redirect(request.referrer or url_for('recruit_bp.candidates'))
    rows = RecruitCandidate.query.filter(RecruitCandidate.id.in_(ids)).all()
    count = 0
    for cand in rows:
        if action == 'pdpa_valid':
            cand.pdpa = 'valid'
            _touch(cand, 'ยืนยันความยินยอม PDPA (Bulk)')
            count += 1
        elif action == 'clear_dup':
            cand.is_duplicate = False
            _touch(cand, 'ล้างธงข้อมูลซ้ำ (Bulk)')
            count += 1
        elif action in STAGE_LABEL:
            prev = cand.stage
            cand.stage = action
            cand.stage_changed_at = datetime.now()
            if action == 'offer' and not cand.offer_expires:
                cand.offer_expires = datetime.now().date() + timedelta(days=offer_valid_days())
            if action == 'offer' and not cand.offer_status:
                cand.offer_status = 'draft'
            _sync_hired(cand, prev)
            _touch(cand, f'ย้ายสถานะเป็น {STAGE_LABEL[action]} (Bulk)')
            count += 1
    db.session.commit()
    flash(f'อัปเดตผู้สมัคร {count} รายการเรียบร้อยแล้ว', 'success')
    return redirect(request.referrer or url_for('recruit_bp.candidates'))


@recruit_bp.route('/candidates/<int:candidate_id>/update', methods=['POST'])
@_recruiter_required
def update_candidate(candidate_id):
    cand = RecruitCandidate.query.get_or_404(candidate_id)
    jd_match = request.form.get('jd_match', type=int)
    score_hr = request.form.get('score_hr', type=int)
    score_siiq = request.form.get('score_siiq', type=int)
    offer_salary = request.form.get('offer_salary', type=int)
    expected_salary = request.form.get('expected_salary', type=int)
    pdpa = (request.form.get('pdpa') or '').strip()
    offer_exp_str = (request.form.get('offer_expires') or '').strip()
    start_str = (request.form.get('start_date') or '').strip()

    if jd_match is not None:
        cand.jd_match = max(0, min(100, jd_match))
    if score_hr is not None:
        cand.score_hr = max(0, min(100, score_hr))
    if score_siiq is not None:
        cand.score_siiq = max(0, min(100, score_siiq))
    if offer_salary is not None:
        cand.offer_salary = max(0, offer_salary)
    if expected_salary is not None:
        cand.expected_salary = max(0, expected_salary)
    if pdpa in ('valid', 'pending'):
        cand.pdpa = pdpa
    if offer_exp_str:
        try:
            cand.offer_expires = datetime.strptime(offer_exp_str, '%Y-%m-%d').date()
        except ValueError:
            pass
    if start_str:
        try:
            cand.start_date = datetime.strptime(start_str, '%Y-%m-%d').date()
        except ValueError:
            pass
    if 'clear_duplicate' in request.form:
        cand.is_duplicate = False

    _touch(cand, 'อัปเดตผลการประเมิน/ข้อเสนอ', f'JD {cand.jd_match}% · HR {cand.score_hr}%')
    db.session.commit()
    flash('บันทึกข้อมูลผู้สมัครแล้ว', 'success')
    return redirect(url_for('recruit_bp.profile', candidate_id=cand.id))


@recruit_bp.route('/candidates/<int:candidate_id>/note', methods=['POST'])
@_recruiter_required
def add_note(candidate_id):
    cand = RecruitCandidate.query.get_or_404(candidate_id)
    note = (request.form.get('note') or '').strip()
    if note:
        _touch(cand, 'บันทึกโน้ต', note[:400])
        db.session.commit()
        flash('บันทึกโน้ตแล้ว', 'success')
    return redirect(url_for('recruit_bp.profile', candidate_id=cand.id))


@recruit_bp.route('/pipeline')
@_ats_required
def pipeline():
    reqs, candidates, _interviews = _load_visible()
    req_id = request.args.get('req', type=int)
    source = (request.args.get('source') or '').strip()
    q = (request.args.get('q') or '').strip().lower()
    chosen = next((r for r in reqs if r.id == req_id), None)
    if chosen is None and req_id != 0:
        chosen = next((r for r in reqs if r.status != 'closed'), reqs[0] if reqs else None)
    scoped = []
    for c in candidates:
        if chosen and c.requisition_id != chosen.id:
            continue
        if source and c.source != source:
            continue
        if q:
            blob = ' '.join(filter(None, [
                c.full_name, c.code, c.skills, c.current_title, c.major, c.previous_title,
            ])).lower()
            if q not in blob:
                continue
        scoped.append(c)
    total_scoped = max(1, len([c for c in scoped if c.stage not in ('talent_pool', 'rejected')]))
    columns = []
    from app.recruit_service import STAGE_ORDER
    for idx, (key, label) in enumerate(STAGES):
        people = [c for c in scoped if c.stage == key]
        reached = sum(
            1 for c in scoped
            if STAGE_ORDER.get(c.stage, -1) >= idx and c.stage not in ('talent_pool', 'rejected')
        )
        conv_pct = round(100 * reached / total_scoped) if scoped else 0
        columns.append({'key': key, 'label': label, 'people': people, 'conv_pct': conv_pct})
    pool_people = [c for c in scoped if c.stage == 'talent_pool']
    rejected_people = [c for c in scoped if c.stage == 'rejected']
    state = req_state(chosen) if chosen else None
    return render_template(
        'recruit/pipeline.html',
        reqs=reqs,
        chosen=chosen,
        columns=columns,
        pool_people=pool_people,
        rejected_people=rejected_people,
        state=state,
        source=source,
        q=q,
        total_candidates=len(scoped),
        hired_candidates=sum(1 for c in scoped if c.stage == 'hired'),
    )


@recruit_bp.route('/interviews', methods=['GET', 'POST'])
@_ats_required
def interviews():
    if request.method == 'POST':
        cand = RecruitCandidate.query.get(request.form.get('candidate_id', type=int) or 0)
        raw = (request.form.get('starts_at') or '').strip()
        title = (request.form.get('title') or 'Interview').strip()
        if not cand or not raw or not _candidate_visible(cand):
            flash('เลือกผู้สมัครในแผนกที่คุณดูแลและวันเวลาสัมภาษณ์', 'warning')
            return redirect(url_for('recruit_bp.interviews'))
        try:
            starts = datetime.strptime(raw, '%Y-%m-%dT%H:%M')
        except ValueError:
            flash('รูปแบบวันเวลาไม่ถูกต้อง', 'warning')
            return redirect(url_for('recruit_bp.interviews'))
        row = RecruitInterview(
            candidate_id=cand.id,
            requisition_id=cand.requisition_id,
            title=title[:120],
            starts_at=starts,
            interviewer=(request.form.get('interviewer') or '').strip()[:80],
            place=(request.form.get('place') or '').strip()[:80],
            status='scheduled',
        )
        db.session.add(row)
        if cand.stage in ('new', 'screening', 'shortlisted'):
            previous = cand.stage
            cand.stage = 'interview'
            _sync_hired(cand, previous)
        _touch(cand, f'นัด{title}', starts.strftime('%d/%m/%Y %H:%M'))
        db.session.commit()
        flash('นัดสัมภาษณ์แล้ว', 'success')
        return redirect(url_for('recruit_bp.interviews'))
    _reqs, candidates, rows = _load_visible()
    preselect_cand_id = request.args.get('cand', type=int)
    now = datetime.now()
    upcoming = [i for i in rows if i.starts_at and i.starts_at >= now - timedelta(hours=2) and i.status == 'scheduled']
    pending = [i for i in rows if i.starts_at and i.starts_at < now and i.status == 'scheduled' and i.score is None]
    completed = [i for i in rows if i.status == 'done' or i.score is not None]
    offers = [c for c in candidates if c.stage == 'offer']
    return render_template(
        'recruit/interviews.html',
        upcoming=upcoming,
        pending=pending,
        completed=completed[:10],
        offers=offers,
        candidates=candidates,
        preselect_cand_id=preselect_cand_id,
        scorecards=RecruitScorecard.query.filter(RecruitScorecard.interview_id.in_([row.id for row in rows] or [0])).all(),
    )


@recruit_bp.route('/interviews/<int:interview_id>/card', methods=['POST'])
@_ats_required
def interview_card(interview_id):
    from app.recruit_flow import save_scorecard
    row = RecruitInterview.query.get_or_404(interview_id)
    if row.candidate and not _candidate_visible(row.candidate):
        flash('นัดนี้อยู่นอกแผนกที่คุณดูแล', 'warning')
        return redirect(url_for('recruit_bp.interviews'))
    scores = {key: request.form.get(key, type=int) or 3 for key in ('skill', 'safety', 'problem', 'communication', 'leadership')}
    card = save_scorecard(row, current_user, scores, (request.form.get('recommendation') or '').strip(), request.form.get('evidence') or '')
    if row.candidate:
        _touch(row.candidate, f'ใบบันทึกคะแนน {row.title}', card.recommendation)
    db.session.commit()
    flash('บันทึกใบบันทึกคะแนนแล้ว ขั้นของผู้สมัครยังไม่เปลี่ยนจนกว่าผู้สรรหายืนยัน', 'success')
    return redirect(url_for('recruit_bp.interviews'))


@recruit_bp.route('/interviews/<int:interview_id>/apply', methods=['POST'])
@_recruiter_required
def interview_apply(interview_id):
    from app.recruit_flow import recommendation_stage
    row = RecruitInterview.query.get_or_404(interview_id)
    stage = recommendation_stage(row)
    if not stage or not row.candidate:
        flash('ยังไม่มีใบบันทึกคะแนนให้ยืนยัน', 'warning')
        return redirect(url_for('recruit_bp.interviews'))
    cand = row.candidate
    previous = cand.stage
    cand.stage = stage
    cand.stage_changed_at = datetime.now()
    if stage == 'offer' and not cand.offer_expires:
        cand.offer_expires = datetime.now().date() + timedelta(days=offer_valid_days())
    if stage == 'offer' and not cand.offer_status:
        cand.offer_status = 'draft'
    _sync_hired(cand, previous)
    _touch(cand, f'ยืนยันย้ายขั้นตามใบบันทึกเป็น {STAGE_LABEL.get(stage, stage)}')
    db.session.commit()
    from app.recruit_flow import notify_referrer
    notify_referrer(cand)
    flash(f'{cand.full_name} ย้ายไปขั้น {STAGE_LABEL.get(stage, stage)}', 'success')
    return redirect(url_for('recruit_bp.profile', candidate_id=cand.id))


@recruit_bp.route('/interviews/<int:interview_id>/score', methods=['POST'])
@_recruiter_required
def interview_score(interview_id):
    row = RecruitInterview.query.get_or_404(interview_id)
    row.score = min(100, max(0, request.form.get('score', type=int) or 0))
    siiq = request.form.get('score_siiq', type=int)
    row.note = (request.form.get('note') or '').strip()[:400]
    row.status = 'done'
    next_stage = (request.form.get('next_stage') or '').strip()
    if row.candidate:
        row.candidate.score_hr = row.score
        if siiq is not None and siiq > 0:
            row.candidate.score_siiq = min(100, max(0, siiq))
        if next_stage in STAGE_LABEL:
            prev = row.candidate.stage
            row.candidate.stage = next_stage
            if next_stage == 'offer' and not row.candidate.offer_expires:
                row.candidate.offer_expires = datetime.now().date() + timedelta(days=offer_valid_days())
            _sync_hired(row.candidate, prev)
        _touch(row.candidate, f'ประเมิน{row.title}', f'คะแนน {row.score}%' + (f' · {row.note}' if row.note else ''))
    db.session.commit()
    flash('บันทึกผลสัมภาษณ์แล้ว', 'success')
    return redirect(request.referrer or url_for('recruit_bp.interviews'))


@recruit_bp.route('/interviews/<int:interview_id>/cancel', methods=['POST'])
@_recruiter_required
def interview_cancel(interview_id):
    row = RecruitInterview.query.get_or_404(interview_id)
    row.status = 'cancelled'
    if row.candidate:
        _touch(row.candidate, f'ยกเลิกนัด{row.title}')
    db.session.commit()
    flash('ยกเลิกนัดสัมภาษณ์แล้ว', 'info')
    return redirect(request.referrer or url_for('recruit_bp.interviews'))


@recruit_bp.route('/reports')
@_recruiter_required
def reports():
    all_reqs, all_candidates, all_interviews = _load()
    depts_list = sorted({r.department for r in all_reqs if r.department})
    levels_list = sorted({r.jl for r in all_reqs if r.jl})
    dept_filter = (request.args.get('dept') or '').strip()
    jl_filter = (request.args.get('jl') or '').strip()
    period = parse_recruit_period(request.args)

    reqs = [
        r for r in all_reqs
        if (not dept_filter or r.department == dept_filter)
        and (not jl_filter or r.jl == jl_filter)
    ]
    req_ids = {r.id for r in reqs}
    candidates = [c for c in all_candidates if not (dept_filter or jl_filter) or c.requisition_id in req_ids]
    interviews_rows = [i for i in all_interviews if not (dept_filter or jl_filter) or i.requisition_id in req_ids]

    metrics = build_dashboard(reqs, candidates, interviews_rows, months_window=period['months'])
    by_dept = {}
    for req in reqs:
        state = metrics['states'][req.id]
        bucket = by_dept.setdefault(req.department or '—', {'days': [], 'hires': 0, 'open_days': [], 'vacancies': 0})
        bucket['open_days'].append(state['aging'])
        bucket['vacancies'] += max(1, req.vacancy or 1)
        for c in req.candidates or []:
            if c.stage == 'hired':
                bucket['hires'] += 1
                if c.hired_at and req.opened_on:
                    bucket['days'].append(max(0, (c.hired_at.date() - req.opened_on).days))
    departments = []
    for name, bucket in by_dept.items():
        sample = bucket['days'] if bucket['days'] else bucket['open_days']
        avg = round(sum(sample) / len(sample)) if sample else 0
        departments.append({'name': name, 'days': avg, 'hires': bucket['hires'], 'vacancies': bucket['vacancies']})
    departments.sort(key=lambda row: row['days'], reverse=True)
    dept_max = max([1] + [row['days'] for row in departments])
    source_rows = []
    cursor = 0
    sources = metrics['sources']
    for index, source in enumerate(sources):
        start = cursor
        end = 100 if index == len(sources) - 1 else min(100, cursor + source['pct'])
        cursor = end
        source_rows.append({
            'name': source['name'],
            'color': source['color'],
            'count': source['count'],
            'hires': source['hired'],
            'conversion': source['conversion'],
            'pct': source['pct'],
            'pct_start': start,
            'pct_end': end,
        })
    open_reqs = [r for r in reqs if metrics['states'][r.id]['label'] in ('เปิดรับ', 'เสี่ยง', 'เกินกำหนด')]
    aging = {'ok': 0, 'warn': 0, 'bad': 0}
    for req in open_reqs:
        aging[metrics['states'][req.id]['tone']] += 1
    aging_total = sum(aging.values()) or 1
    insights = []
    if departments and departments[0]['days']:
        insights.append(('slow', f"{departments[0]['name']} ใช้เวลาดำเนินการเฉลี่ยสูงสุด {departments[0]['days']} วัน"))
    best = max(source_rows, key=lambda row: row['conversion'], default=None)
    if best and best['hires']:
        insights.append(('good', f"{best['name']} มีอัตราการรับเข้าทำงานสูงสุด {best['conversion']}% ({best['hires']} คน)"))
    if metrics['overdue']:
        insights.append(('bad', f"มี {metrics['overdue']} ตำแหน่งเกินกำหนด ควรเร่งปิดหรือขยายวันเป้าหมาย"))
    if metrics['pdpa_pending']:
        insights.append(('slow', f"มีผู้สมัคร {metrics['pdpa_pending']} คนที่ยังรอการยืนยันความยินยอม PDPA"))
    plan = metrics['total_target_headcount']
    actual = metrics['hired']
    overall_conversion = round(100 * actual / (len(candidates) or 1), 1) if candidates else 0
    return render_template(
        'recruit/reports.html',
        metrics=metrics,
        departments=departments,
        dept_max=dept_max,
        source_rows=source_rows,
        aging=aging,
        aging_total=aging_total,
        insights=insights,
        plan=plan,
        actual=actual,
        gap=max(0, plan - actual),
        overall_conversion=overall_conversion,
        depts_list=depts_list,
        levels_list=levels_list,
        dept_filter=dept_filter,
        jl_filter=jl_filter,
        period=period,
        period_choices=PERIOD_CHOICES,
    )


def _recruit_people():
    from app.models import User
    people = User.query.filter(
        or_(User.is_active.is_(True), User.can_manage_recruit.is_(True))
    ).all()

    def _rank(user):
        if user.is_recruit_owner:
            return 0
        if user.role == 'superadmin':
            return 1
        if user.can_manage_recruit:
            return 2
        return 3

    people.sort(key=lambda user: (_rank(user), (user.name or '').lower(), user.employee_id or ''))
    return people


@recruit_bp.route('/settings', methods=['GET', 'POST'])
@_recruiter_required
def settings():
    from app.models import User, get_setting, set_setting
    if request.method == 'POST' and request.form.get('form') == 'roles':
        if not current_user.is_recruit_owner:
            flash('เฉพาะบัญชี admin และ 0949 เลือกสิทธิ์ในระบบรับสมัครได้', 'warning')
            return redirect(url_for('recruit_bp.settings'))
        changed = 0
        for user in User.query.all():
            if user.is_recruit_owner:
                continue
            key = f'role_{user.id}'
            if key not in request.form:
                continue
            granted = request.form.get(key) in ('recruiter', 'grant')
            if bool(user.can_manage_recruit) != granted:
                user.can_manage_recruit = granted
                changed += 1
            dept_key = f'mgrdept_{user.id}'
            if dept_key in request.form:
                dept = (request.form.get(dept_key) or '').strip()[:80]
                if (user.recruit_dept or '') != dept:
                    user.recruit_dept = dept or None
                    changed += 1
        db.session.commit()
        flash('บันทึกสิทธิ์ผู้สรรหาแล้ว' if changed else 'สิทธิ์ผู้สรรหาเป็นค่าเดิม', 'success')
        return redirect(url_for('recruit_bp.settings'))
    if request.method == 'POST':
        days = request.form.get('sla_days', type=int) or 7
        offer_days = request.form.get('offer_valid_days', type=int) or 14
        set_setting('recruit_sla_days', str(max(1, min(60, days))))
        set_setting('recruit_offer_days', str(max(3, min(60, offer_days))))
        set_setting('recruit_company_name', (request.form.get('company') or 'TVOP').strip()[:80])
        flash('บันทึกการตั้งค่าระบบรับสมัครแล้ว', 'success')
        return redirect(url_for('recruit_bp.settings'))
    offer_days = int(get_setting('recruit_offer_days', '14') or 14)
    return render_template(
        'recruit/settings.html',
        sla=sla_days(),
        offer_days=offer_days,
        company=company_name(),
        people=_recruit_people(),
        can_assign=current_user.is_recruit_owner,
        manager_depts=sorted({row.department for row in RecruitRequisition.query.all() if row.department}),
    )


def _clip(value, limit):
    text = (value or '').strip()
    return text[:limit] or None


def _form_int(form, name):
    raw = (form.get(name) or '').strip()
    return max(0, int(raw)) if raw.isdigit() else 0


def _assign_profile(cand, form, summary_name='summary'):
    """บันทึกช่องที่แยกจากเรซูเม่ลงคอลัมน์เดียวกัน ทั้งฟอร์มประกาศและฟอร์มทีมสรรหา"""
    cand.email = _clip(form.get('email'), 160)
    cand.phone = _clip(form.get('phone'), 40)
    cand.location = _clip(form.get('location'), 80)
    cand.degree = _clip(form.get('degree'), 80)
    cand.major = _clip(form.get('major'), 120)
    cand.university = _clip(form.get('university'), 160)
    cand.graduation_year = _clip(form.get('graduation_year'), 24)
    cand.certificate = _clip(form.get('certificate'), 240)
    cand.gpa = _clip(form.get('gpa'), 12)
    cand.current_title = _clip(form.get('current_title'), 120)
    cand.current_company = _clip(form.get('current_company'), 120)
    cand.employment_period = _clip(form.get('employment_period'), 80)
    cand.previous_title = _clip(form.get('previous_title'), 120)
    cand.previous_company = _clip(form.get('previous_company'), 120)
    cand.previous_period = _clip(form.get('previous_period'), 80)
    cand.skills = _clip(form.get('skills'), 1500)
    cand.achievements = _clip(form.get('achievements'), 4000)
    cand.summary = _clip(form.get(summary_name), 4000)
    cand.education = _clip(form.get('education'), 160)
    if not cand.education:
        composed = ' '.join(part for part in (cand.degree, cand.major, cand.university, cand.graduation_year) if part)
        cand.education = composed[:160] or None
    cand.experience_years = _form_int(form, 'experience_years')
    cand.current_salary = _form_int(form, 'current_salary')
    cand.expected_salary = _form_int(form, 'expected_salary')
    cand.available_days = _form_int(form, 'available_days')


def _owned_resume_path(raw_path):
    path = (raw_path or '').replace('\\', '/').strip()
    if not path.startswith('uploads/recruit/') or '..' in path:
        return None
    abs_path = os.path.join(current_app.static_folder, path.replace('/', os.sep))
    if not os.path.isfile(abs_path):
        return None
    return path


_EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
_PUBLIC_FIELDS = (
    'full_name', 'email', 'phone', 'location', 'degree', 'major', 'university',
    'graduation_year', 'certificate', 'gpa',
    'current_title', 'current_company', 'employment_period',
    'previous_title', 'previous_company', 'previous_period',
    'experience_years', 'current_salary', 'expected_salary', 'available_days',
    'skills', 'achievements', 'summary',
)
_APPLY_MAX_RESUME = 5 * 1024 * 1024


def _new_apply_token():
    for _ in range(5):
        token = secrets.token_urlsafe(18)
        if not RecruitRequisition.query.filter_by(apply_token=token).first():
            return token
    return secrets.token_urlsafe(24)


def _apply_is_open(req):
    if not req or not req.apply_open or not req.apply_token:
        return False
    if (req.approval_status or '') != 'approved' or req.status == 'closed':
        return False
    return req_state(req)['label'] != 'รับครบ'


def _apply_serializer():
    return URLSafeTimedSerializer(current_app.secret_key, salt='tvop-recruit-apply')


def _issue_stamp(token):
    return _apply_serializer().dumps({'t': token, 'iat': int(time.time())})


def _read_stamp(token, raw):
    try:
        data = _apply_serializer().loads(raw or '', max_age=3 * 3600)
    except SignatureExpired:
        return 'expired'
    except BadSignature:
        return 'bad'
    if not isinstance(data, dict) or data.get('t') != token:
        return 'bad'
    if time.time() - int(data.get('iat') or 0) < 3:
        return 'fast'
    return 'ok'


def _public_values(form):
    return {key: (form.get(key) or '').strip() for key in _PUBLIC_FIELDS}


def _public_error(values):
    name = values['full_name']
    compact = name.replace(' ', '')
    if len(name) < 2 or len(name) > 120 or 'http' in name.lower() or compact.isdigit() or len(set(compact)) < 2:
        return 'กรุณากรอกชื่อ-นามสกุล'
    email = values['email'].lower()
    if not _EMAIL_RE.match(email) or len(email) > 160:
        return 'กรุณากรอกอีเมลที่ใช้ติดต่อได้'
    digits = re.sub(r'\D', '', values['phone'])
    if len(digits) < 9 or len(digits) > 15:
        return 'กรุณากรอกเบอร์โทรศัพท์'
    blob = f"{values['summary']} {values['skills']}".lower()
    if blob.count('http') > 3:
        return 'ข้อความมีลิงก์มากเกินไป'
    limits = {
        'location': 80, 'degree': 80, 'major': 120, 'university': 160, 'graduation_year': 24,
        'certificate': 240, 'gpa': 12, 'current_title': 120, 'current_company': 120,
        'employment_period': 80, 'previous_title': 120, 'previous_company': 120, 'previous_period': 80,
        'skills': 1500, 'achievements': 4000, 'summary': 4000,
    }
    if any(len(values[key]) > limit for key, limit in limits.items()):
        return 'ข้อความยาวเกินที่รับได้'
    return None


def _resume_too_big(file_storage):
    try:
        file_storage.seek(0, os.SEEK_END)
        size = file_storage.tell()
        file_storage.seek(0)
    except Exception:
        return False
    return size > _APPLY_MAX_RESUME


def _apply_limited(_request_limit):
    return make_response(render_template('recruit/apply_public.html', mode='limited', job=None, jobs=[]), 429)


def _parse_limited(_request_limit):
    return make_response(jsonify({'success': False, 'message': 'อัปโหลดเรซูเม่ถี่เกินไป กรุณารอสักครู่แล้วลองใหม่'}), 429)


@recruit_bp.route('/careers')
@limiter.limit('60 per minute')
def careers_public():
    reqs = RecruitRequisition.query.filter(
        RecruitRequisition.apply_open.is_(True),
        RecruitRequisition.approval_status == 'approved',
        RecruitRequisition.status != 'closed',
    ).order_by(RecruitRequisition.title).all()
    jobs = [req for req in reqs if _apply_is_open(req)]
    if getattr(current_user, 'is_authenticated', False) and getattr(current_user, 'has_recruit_access', False):
        return render_template('recruit/careers.html', jobs=jobs)
    return render_template('recruit/apply_public.html', mode='board', job=None, jobs=jobs)


@recruit_bp.route('/apply/<token>', methods=['GET', 'POST'])
@limiter.limit('40 per minute', methods=['GET'])
@limiter.limit('8 per hour; 5 per minute', methods=['POST'], on_breach=_apply_limited)
def apply_public(token):
    req = RecruitRequisition.query.filter_by(apply_token=token).first()
    if not req:
        abort(404)
    if not _apply_is_open(req):
        return render_template('recruit/apply_public.html', mode='closed', job=req, jobs=[])
    if request.method == 'GET':
        return render_template(
            'recruit/apply_public.html', mode='form', job=req, jobs=[],
            form_key=_issue_stamp(token), values={},
        )
    if (request.form.get('fax_number') or '').strip():
        return render_template('recruit/apply_public.html', mode='done', job=req, jobs=[], receipt='')
    stamp = _read_stamp(token, request.form.get('form_key'))
    values = _public_values(request.form)
    form_key = request.form.get('form_key') if stamp == 'ok' else _issue_stamp(token)
    if stamp == 'fast':
        return render_template(
            'recruit/apply_public.html', mode='form', job=req, jobs=[], form_key=form_key, values=values,
            error='ระบบเพิ่งเปิดฟอร์มนี้ กรุณารอสักครู่แล้วส่งอีกครั้ง',
        )
    if stamp != 'ok':
        return render_template(
            'recruit/apply_public.html', mode='form', job=req, jobs=[], form_key=form_key, values=values,
            error='หน้านี้หมดเวลาแล้ว กรุณาตรวจสอบข้อมูลแล้วส่งอีกครั้ง',
        )
    if request.form.get('pdpa') != 'valid':
        return render_template(
            'recruit/apply_public.html', mode='form', job=req, jobs=[], form_key=form_key, values=values,
            error='ต้องยินยอมให้เก็บข้อมูลส่วนบุคคลก่อนส่งใบสมัคร',
        )
    error = _public_error(values)
    if error:
        return render_template(
            'recruit/apply_public.html', mode='form', job=req, jobs=[], form_key=form_key, values=values, error=error,
        )
    resume_file = request.files.get('resume_file')
    saved_resume = _owned_resume_path(request.form.get('uploaded_resume_path'))
    if not saved_resume and resume_file and resume_file.filename and _resume_too_big(resume_file):
        return render_template(
            'recruit/apply_public.html', mode='form', job=req, jobs=[], form_key=form_key, values=values,
            error='ไฟล์เรซูเม่ต้องมีขนาดไม่เกิน 5 MB',
        )
    email = values['email'].lower()
    since = datetime.now() - timedelta(days=30)
    duplicate = RecruitCandidate.query.filter(
        RecruitCandidate.requisition_id == req.id,
        RecruitCandidate.created_at >= since,
        or_(RecruitCandidate.email == email, RecruitCandidate.phone == _clip(values['phone'], 40)),
    ).first()
    if duplicate:
        return render_template('recruit/apply_public.html', mode='duplicate', job=req, jobs=[])
    day_ago = datetime.now() - timedelta(days=1)
    recent = RecruitCandidate.query.filter(
        RecruitCandidate.email == email,
        RecruitCandidate.source == 'Website',
        RecruitCandidate.created_at >= day_ago,
    ).count()
    if recent >= 4:
        return render_template(
            'recruit/apply_public.html', mode='form', job=req, jobs=[], form_key=form_key, values=values,
            error='อีเมลนี้ส่งใบสมัครครบจำนวนที่รับได้ในวันนี้แล้ว',
        )
    now = datetime.now()
    cand = RecruitCandidate(
        code=_next_code(),
        full_name=values['full_name'][:120],
        requisition_id=req.id,
        source='Website',
        stage='new',
        pdpa='valid',
        sensitive_hidden=max(0, request.form.get('sensitive_hidden', type=int) or 0),
        created_at=now,
        last_activity_at=now,
        stage_changed_at=now,
    )
    _assign_profile(cand, request.form)
    cand.email = email
    cand.requisition = req
    cand.jd_match = candidate_insight(cand)['match']
    if saved_resume:
        cand.resume_path = saved_resume
        cand.resume_name = (request.form.get('uploaded_resume_name') or 'resume').strip()[:160]
    elif resume_file and resume_file.filename:
        rel_path, orig_name, err = _save_resume(resume_file)
        if err:
            return render_template(
                'recruit/apply_public.html', mode='form', job=req, jobs=[], form_key=form_key, values=values, error=err,
            )
        if rel_path:
            cand.resume_path = rel_path
            cand.resume_name = orig_name
    receipt = secrets.token_hex(3).upper()
    db.session.add(cand)
    db.session.flush()
    _mark_duplicate(cand)
    _touch(cand, 'สมัครจากลิงก์ภายนอก', f'{req.title} · REF-{receipt}')
    db.session.commit()
    return render_template('recruit/apply_public.html', mode='done', job=req, jobs=[], receipt=receipt)


@recruit_bp.route('/apply/<token>/parse-resume', methods=['POST'])
@limiter.limit('6 per hour; 2 per minute', methods=['POST'], on_breach=_parse_limited)
def apply_parse_resume(token):
    """อ่านเรซูเม่ด้วย LLM ชุดเดียวกับฟอร์มทีมสรรหา ใช้ได้เฉพาะลิงก์ที่เปิดอยู่"""
    from app.recruit_ai import parse_resume_with_ai
    req = RecruitRequisition.query.filter_by(apply_token=token).first()
    if not req or not _apply_is_open(req):
        return jsonify({'success': False, 'message': 'ลิงก์นี้ไม่เปิดรับสมัครแล้ว'}), 404
    resume_file = request.files.get('resume_file')
    if not resume_file or not resume_file.filename:
        return jsonify({'success': False, 'message': 'กรุณาเลือกไฟล์เรซูเม่ (.pdf, .docx, .jpg, .png)'}), 400
    if _resume_too_big(resume_file):
        return jsonify({'success': False, 'message': 'ไฟล์เรซูเม่ต้องมีขนาดไม่เกิน 5 MB'}), 400
    rel_path, orig_name, err = _save_resume(resume_file)
    if err or not rel_path:
        return jsonify({'success': False, 'message': err or 'ไม่สามารถบันทึกไฟล์ได้'}), 400
    abs_path = os.path.join(current_app.static_folder, rel_path.replace('/', os.sep))
    try:
        result = parse_resume_with_ai(abs_path, orig_name, reqs=[req], selected_req=req)
    except Exception:
        return jsonify({'success': False, 'message': 'สกัดข้อมูลเรซูเม่ไม่สำเร็จ กรุณากรอกเองหรือลองไฟล์อื่น'}), 500
    fields = dict(result.get('fields') or {})
    fields.pop('recommended_req_id', None)
    confidence = dict(result.get('confidence') or {})
    confidence.pop('recommended_req_id', None)
    return jsonify({
        'success': True,
        'resume_path': rel_path,
        'resume_name': orig_name,
        'resume_url': url_for('static', filename=rel_path),
        'fields': fields,
        'confidence': confidence,
        'confidence_avg': result.get('confidence_avg') or 0,
        'provider': result['provider'],
        'model': result['model'],
        'extractor': result['extractor'],
        'text_preview': result['text_preview'],
        'has_raw_text': result['has_raw_text'],
        'sensitive_hidden': result.get('sensitive_hidden') or 0,
    })


@recruit_bp.route('/requisitions/<int:req_id>/apply-link', methods=['POST'])
@_recruiter_required
def requisition_apply_link(req_id):
    req = RecruitRequisition.query.get_or_404(req_id)
    action = (request.form.get('action') or 'open').strip()
    if action == 'close':
        req.apply_open = False
        db.session.commit()
        flash('ปิดลิงก์สมัครภายนอกแล้ว ลิงก์เดิมใช้ไม่ได้', 'success')
        return redirect(request.referrer or url_for('recruit_bp.requisitions'))
    if (req.approval_status or '') != 'approved' or req.status == 'closed' or req_state(req)['label'] == 'รับครบ':
        flash('เปิดลิงก์ได้เมื่อตำแหน่งอนุมัติแล้วและยังรับสมัครอยู่', 'warning')
        return redirect(request.referrer or url_for('recruit_bp.requisition_form', req_id=req.id))
    if action == 'rotate' or not req.apply_token:
        req.apply_token = _new_apply_token()
    req.apply_open = True
    db.session.commit()
    flash('ออกลิงก์ใหม่แล้ว ลิงก์เดิมใช้ไม่ได้' if action == 'rotate' else 'เปิดลิงก์สมัครภายนอกแล้ว', 'success')
    return redirect(request.referrer or url_for('recruit_bp.requisition_form', req_id=req.id))


@recruit_bp.errorhandler(TooManyRequests)
def _recruit_rate_limited(err):
    if request.endpoint == 'recruit_bp.apply_public':
        return _apply_limited(None)
    return err.get_response()


@recruit_bp.route('/jobs', methods=['GET', 'POST'])
@login_required
def jobs():
    if request.method == 'POST':
        name = (request.form.get('full_name') or '').strip()
        req = RecruitRequisition.query.get(request.form.get('requisition_id', type=int) or 0)
        if not name or not req or req.status == 'closed' or (req.approval_status or '') != 'approved':
            flash('เลือกตำแหน่งและใส่ชื่อผู้ที่ต้องการแนะนำ', 'warning')
            return redirect(url_for('recruit_bp.jobs'))
        if request.form.get('pdpa') != 'valid':
            flash('ต้องยืนยันความยินยอม PDPA ก่อนส่งข้อมูล', 'warning')
            return redirect(url_for('recruit_bp.jobs'))
        mode = (request.form.get('apply_mode') or 'referral').strip()
        cand = RecruitCandidate(
            code=_next_code(),
            full_name=name[:120],
            requisition_id=req.id,
            source='Referral',
            stage='new',
            pdpa='valid',
            referred_by_id=current_user.id,
            created_at=datetime.now(),
            last_activity_at=datetime.now(),
            stage_changed_at=datetime.now(),
            sensitive_hidden=max(0, request.form.get('sensitive_hidden', type=int) or 0),
        )
        _assign_profile(cand, request.form)
        cand.requisition = req
        cand.jd_match = candidate_insight(cand)['match']
        saved_path = _owned_resume_path(request.form.get('uploaded_resume_path'))
        if saved_path:
            cand.resume_path = saved_path
            cand.resume_name = (request.form.get('uploaded_resume_name') or 'resume').strip()[:160]
        else:
            resume_file = request.files.get('resume_file')
            if resume_file and resume_file.filename:
                rel_path, orig_name, err = _save_resume(resume_file)
                if not err and rel_path:
                    cand.resume_path = rel_path
                    cand.resume_name = orig_name
        db.session.add(cand)
        db.session.flush()
        _mark_duplicate(cand)
        action_lbl = 'สมัครย้ายสายงานภายในโดย' if mode == 'internal' else 'พนักงานแนะนำโดย'
        _touch(cand, f"{action_lbl} {current_user.name}", req.title)
        db.session.commit()
        from app.recruit_flow import notify_referrer
        notify_referrer(cand)
        flash('ส่งข้อมูลเข้าสู่ระบบสรรหาแล้ว ทีมรับสมัครจะติดต่อกลับ', 'success')
        return redirect(url_for('recruit_bp.jobs'))
    from app.recruit_flow import expire_offers
    expire_offers()
    reqs = RecruitRequisition.query.filter(
        RecruitRequisition.status != 'closed',
        RecruitRequisition.approval_status == 'approved',
    ).order_by(RecruitRequisition.title).all()
    q = (request.args.get('q') or '').strip().lower()
    dept = (request.args.get('dept') or '').strip()
    depts = sorted({r.department for r in reqs if r.department})
    open_rows = []
    for req in reqs:
        state = req_state(req)
        if state['label'] == 'รับครบ':
            continue
        if dept and req.department != dept:
            continue
        if q and q not in f'{req.title} {req.department} {req.description or ""}'.lower():
            continue
        open_rows.append({'req': req, 'state': state})
    mine = []
    if current_user.is_authenticated:
        mine = (
            RecruitCandidate.query.filter_by(referred_by_id=current_user.id)
            .order_by(RecruitCandidate.created_at.desc()).all()
        )
    return render_template('recruit/jobs.html', rows=open_rows, mine=mine, depts=depts, dept=dept, q=q)


@recruit_bp.route('/export/<string:kind>')
@_recruiter_required
def export(kind):
    wb = Workbook()
    header_fill = PatternFill(start_color='0F3D32', end_color='0F3D32', fill_type='solid')
    header_font = Font(bold=True, color='FFFFFF')

    def _style_sheet(ws):
        for cell in ws[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal='center', vertical='center')
        for col in ws.columns:
            max_len = max(len(str(cell.value or '')) for cell in col)
            ws.column_dimensions[col[0].column_letter].width = min(42, max(12, max_len + 4))

    if kind == 'requisitions':
        ws = wb.active
        ws.title = 'Requisitions'
        ws.append(['เลขที่', 'ตำแหน่ง', 'แผนก', 'JL', 'อัตราที่ขอ', 'รับแล้ว', 'คงเหลือ', 'วันเป้าหมาย', 'สถานะ', 'อายุเปิดรับ (วัน)'])
        for req in RecruitRequisition.query.order_by(RecruitRequisition.req_no).all():
            state = req_state(req)
            ws.append([
                req.req_no, req.title, req.department, req.jl, req.vacancy, state['hired'], state['open_slots'],
                req.target_date.isoformat() if req.target_date else '', state['label'], state['aging'],
            ])
        _style_sheet(ws)
        filename = 'tvop-recruit-requisitions.xlsx'
    elif kind == 'summary':
        reqs, candidates, interviews_rows = _load()
        metrics = build_dashboard(reqs, candidates, interviews_rows)
        ws = wb.active
        ws.title = 'สรุปภาพรวม'
        ws.append(['ตัวชี้วัด (KPI)', 'ค่า', 'รายละเอียด'])
        ws.append(['ตำแหน่งที่เปิดรับ', metrics['open_positions'], f"จากทั้งหมด {metrics['total_positions']} ตำแหน่ง"])
        ws.append(['อัตราว่างคงเหลือ', metrics['vacancies'], f"เป้าหมายรวม {metrics['total_target_headcount']} อัตรา"])
        ws.append(['ผู้สมัครทั้งหมด', metrics['candidates'], f"กำลังคัดเลือก {metrics['in_process']} คน"])
        ws.append(['รับเข้าทำงานแล้ว', metrics['hired'], f"อัตราตอบรับข้อเสนอ {metrics['offer_rate']}%"])
        ws.append(['เวลาเฉลี่ยจนรับเข้า (วัน)', metrics['avg_hire'], f"เวลาเฉลี่ยปิดใบขอ {metrics['avg_fill']} วัน"])
        ws.append(['ตามเกณฑ์ SLA (%)', f"{metrics['sla']}%", f"ตามแผน {metrics['on_track']} / เสี่ยง {metrics['at_risk']} / เกินกำหนด {metrics['overdue']}"])
        _style_sheet(ws)

        ws_req = wb.create_sheet('ตำแหน่งงาน')
        ws_req.append(['เลขที่', 'ตำแหน่ง', 'แผนก', 'JL', 'อัตรา', 'รับแล้ว', 'คงเหลือ', 'วันเป้าหมาย', 'สถานะ', 'อายุ (วัน)'])
        for req in reqs:
            st = metrics['states'][req.id]
            ws_req.append([
                req.req_no, req.title, req.department, req.jl, req.vacancy,
                st['hired'], st['open_slots'],
                req.target_date.isoformat() if req.target_date else '', st['label'], st['aging'],
            ])
        _style_sheet(ws_req)

        ws_cand = wb.create_sheet('ผู้สมัคร')
        ws_cand.append(['รหัส', 'ชื่อ-สกุล', 'ตำแหน่งที่สมัคร', 'แผนก', 'วุฒิ', 'สาขา', 'สถาบัน', 'ตำแหน่งปัจจุบัน', 'บริษัท', 'ตำแหน่งก่อนหน้า', 'ทักษะ', 'แหล่งที่มา', 'ขั้นปัจจุบัน', 'JD Match (%)', 'HR Score (%)', 'SIIQ (%)', 'เงินเดือนที่คาด', 'PDPA', 'ซ้ำ'])
        for cand in candidates:
            ws_cand.append([
                cand.code, cand.full_name,
                cand.requisition.title if cand.requisition else '',
                cand.requisition.department if cand.requisition else '',
                cand.degree or cand.education or '', cand.major or '', cand.university or '',
                cand.current_title or '', cand.current_company or '', cand.previous_title or '',
                cand.skills or '',
                cand.source, STAGE_LABEL.get(cand.stage, cand.stage),
                cand.jd_match, cand.score_hr, cand.score_siiq, cand.expected_salary,
                cand.pdpa, 'ใช่' if cand.is_duplicate else '',
            ])
        _style_sheet(ws_cand)
        filename = 'tvop-smart-recruit-report.xlsx'
    else:
        ws = wb.active
        ws.title = 'Candidates'
        ws.append(['รหัส', 'ชื่อ', 'ตำแหน่งที่สมัคร', 'แผนก', 'วุฒิ', 'สาขา', 'สถาบัน', 'ตำแหน่งปัจจุบัน', 'บริษัท', 'ทักษะ', 'แหล่งที่มา', 'ขั้น', 'JD Match (%)', 'HR Score (%)', 'เงินเดือนที่คาด', 'ซ้ำ', 'PDPA'])
        for cand in RecruitCandidate.query.order_by(RecruitCandidate.code).all():
            ws.append([
                cand.code, cand.full_name,
                cand.requisition.title if cand.requisition else '',
                cand.requisition.department if cand.requisition else '',
                cand.degree or cand.education or '', cand.major or '', cand.university or '',
                cand.current_title or '', cand.current_company or '', cand.skills or '',
                cand.source, STAGE_LABEL.get(cand.stage, cand.stage),
                cand.jd_match, cand.score_hr, cand.expected_salary,
                'ใช่' if cand.is_duplicate else '', cand.pdpa,
            ])
        _style_sheet(ws)
        filename = 'tvop-recruit-candidates.xlsx'
    bio = io.BytesIO()
    wb.save(bio)
    bio.seek(0)
    return send_file(
        bio, as_attachment=True, download_name=filename,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
