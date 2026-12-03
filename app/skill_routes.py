"""TVOP Skill Matrix — user dashboards, admin calibration, JD library."""
from __future__ import annotations

import csv
import io
import os
import tempfile
from datetime import datetime
from functools import wraps

from flask import (
    Blueprint, Response, abort, current_app, flash, jsonify, redirect,
    render_template, request, send_file, url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import case, func, or_
from sqlalchemy.orm import contains_eager, joinedload, load_only, noload

from app import db
from app.models import (
    SkillAssessment, SkillCompetency, SkillCycle, SkillEmployee, SkillIDP,
    SkillJD, SkillJDRequirement, SkillOrgCode, SkillPromotion, User, log_action,
)

from app.skill_logic import (
    CATEGORY_ORDER, PRIORITY_ORDER, PRIORITY_TH, READINESS_EXPLAIN, READINESS_ORDER, READINESS_TH, READINESS_TONE,
    STATUS_TH, active_cycle,
    can_view_employee, can_view_team, data_ready, development_text,
    employee_search_filters, find_employee_for_user,
    heatmap_payload, individual_dashboard, org_dashboard,
    employee_briefing,
    _filtered_emp_query, report_group_employees, list_cycles,
    employee_cycle_history, org_cycle_trends,
    org_filters, recommendation_text, strength_text,
)

skill_bp = Blueprint('skill_bp', __name__, url_prefix='/skill')


@skill_bp.app_template_filter('skfill')
def _skfill(value):
    """JSON สำหรับใส่ใน data-sk-fill='...' (single quote)

    ต่างจาก |tojson ตรงที่ไม่แปลงไทยเป็น \\uXXXX (ลดขนาดหน้า ~6 เท่าสำหรับข้อความไทย)
    แต่ยังหนี < > & ' เพื่อให้ปลอดภัยใน attribute และไม่ปิด <script> ได้
    """
    import json
    from markupsafe import Markup
    text = json.dumps(value, ensure_ascii=False, separators=(',', ':'), default=str)
    text = (
        text.replace('&', '\\u0026').replace('<', '\\u003c').replace('>', '\\u003e')
        .replace("'", '\\u0027').replace('\u2028', '\\u2028').replace('\u2029', '\\u2029')
    )
    return Markup(text)


def _admin_required(f):
    @wraps(f)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.has_skill_access:
            if request.is_json or request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'success': False, 'message': 'ไม่มีสิทธิ์ผู้ดูแล Skill Matrix'}), 403
            flash('คุณไม่มีสิทธิ์เข้าถึงหน้าผู้ดูแล Skill Matrix', 'warning')
            return redirect(url_for('skill_bp.home'))
        return f(*args, **kwargs)
    return wrapped


def _can_import_skill(user):
    return bool(user and user.is_authenticated and user.has_skill_access)


def _import_required(f):
    @wraps(f)
    def wrapped(*args, **kwargs):
        if not _can_import_skill(current_user):
            if request.is_json or request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                return jsonify({'success': False, 'message': 'นำเข้าได้เฉพาะ Admin / Superadmin'}), 403
            flash('นำเข้า Excel ได้เฉพาะ Admin / Superadmin ของ Skill Matrix', 'warning')
            return redirect(url_for('skill_bp.home'))
        return f(*args, **kwargs)
    return wrapped


def _safe_back_url():
    """Referrer ที่เป็น path ในโฮสต์เดียวกันเท่านั้น — กัน open redirect ผ่าน Referer ปลอม"""
    ref = request.referrer or ''
    if ref:
        from urllib.parse import urlparse
        parsed = urlparse(ref)
        path = parsed.path or '/'
        # path ต้องเริ่มด้วย "/" ตัวเดียว — "//evil.com/x" หรือ "/\evil.com" จะถูก redirect() ตีความเป็นโฮสต์อื่น
        safe_path = path.startswith('/') and not path.startswith('//') and not path.startswith('/\\')
        if parsed.netloc and parsed.netloc == request.host and parsed.scheme in ('http', 'https') and safe_path:
            return path + (f'?{parsed.query}' if parsed.query else '')
    return url_for('skill_bp.home')


def _can_edit_employee(emp):
    """แก้คะแนน/แผนได้เฉพาะผู้ดูแล Skill — user ทั่วไปเห็นของตัวเองอย่างเดียว แก้ไม่ได้"""
    return bool(emp and current_user.is_authenticated and current_user.has_skill_access)


def _cycle():
    """รอบที่กำลังดู — อ่านอย่างเดียว (ห้ามเขียน DB ใน GET).

    ถ้ายังไม่มีรอบใดเลย คืน placeholder ที่ไม่ persist เพื่อให้หน้าว่างแสดงได้
    รอบจริงจะถูกสร้างตอน Admin นำเข้า Excel เท่านั้น
    """
    cid = request.args.get('cycle', type=int) or request.values.get('cycle', type=int)
    if cid:
        picked = db.session.get(SkillCycle, cid)
        if picked:
            return picked
    cycle = active_cycle()
    if cycle:
        return cycle
    return SkillCycle(code='—', name='ยังไม่มีรอบประเมิน', is_active=True, status='draft')


def _persist_args(**extra):
    args = {}
    cid = request.args.get('cycle') or extra.get('cycle')
    preview = request.args.get('as') or extra.get('as')
    if cid:
        args['cycle'] = cid
    if preview and current_user.is_authenticated and current_user.has_skill_access:
        args['as'] = preview
    for key, value in extra.items():
        if key in ('cycle', 'as') or value in (None, ''):
            continue
        args[key] = value
    return args


def _resolve_employee():
    emp = find_employee_for_user(current_user)
    preview = (request.args.get('as') or '').strip()
    if preview and current_user.has_skill_access:
        from app.skill_logic import employee_by_code
        picked = employee_by_code(preview)
        if picked:
            return picked
    return emp


def _skill_counts():
    from flask import g
    if hasattr(g, '_skill_counts'):
        return g._skill_counts
    g._skill_counts = {
        'employees': SkillEmployee.query.count(),
        'jds': SkillJD.query.count(),
        'assessments': SkillAssessment.query.count(),
    }
    return g._skill_counts


def _pager(query, per=50):
    total = query.count()
    pages = max(1, (total + per - 1) // per) if total else 1
    page = request.args.get('page', 1, type=int) or 1
    page = min(max(1, page), pages)
    items = query.offset((page - 1) * per).limit(per).all()
    args = request.args.to_dict(flat=True)
    def href(target):
        args['page'] = target
        return url_for(request.endpoint, **args)
    return items, {
        'page': page,
        'pages': pages,
        'total': total,
        'per': per,
        'prev': href(page - 1) if page > 1 else None,
        'next': href(page + 1) if page < pages else None,
    }


def _ctx(**extra):
    ready = extra.pop('data_ready', None)
    if ready is None:
        ready = data_ready()
    counts = extra.pop('skill_counts', None)
    view = extra.pop('view_employee', None)
    dash = extra.get('dash')
    if view is None and isinstance(dash, dict):
        view = dash.get('employee')
    mine = find_employee_for_user(current_user) if current_user.is_authenticated else None
    if view is None:
        view = mine
    if counts is None and (not ready or view is None):
        counts = _skill_counts()
    if counts is None:
        counts = {'employees': 1 if ready else 0, 'jds': 0, 'assessments': 0}
    cycle = extra.get('cycle') or _cycle()
    extra.setdefault('cycle', cycle)
    data = {
        'cycle': cycle,
        'cycles': list_cycles(),
        'cycle_editable': bool(current_user.is_authenticated and current_user.has_skill_access),
        'skill_readonly': False,
        'can_edit_view': _can_edit_employee(view) if view is not None else False,
        'viewing_history': bool(cycle and not cycle.is_active),
        'qs': _persist_args(),
        'my_employee': mine,
        'view_employee': view,
        'can_team': can_view_team(current_user) if current_user.is_authenticated else False,
        'is_skill_admin': bool(current_user.is_authenticated and current_user.has_skill_access),
        'can_import_skill': _can_import_skill(current_user),
        'priority_th': PRIORITY_TH,
        'readiness_th': READINESS_TH,
        'readiness_tone': READINESS_TONE,
        'readiness_explain': READINESS_EXPLAIN,
        'readiness_order': READINESS_ORDER,
        'readiness_options': [(k, READINESS_TH.get(k, k)) for k in READINESS_ORDER],
        'status_th': STATUS_TH,
        'skill_counts': counts,
        'data_ready': ready,
        'preview_code': (request.args.get('as') or '').strip(),
        'need_chart': False,
    }
    data.update(extra)
    return data


@skill_bp.route('/')
@login_required
def home():
    cycle = _cycle()
    emp = _resolve_employee()
    dash = individual_dashboard(emp, cycle) if emp else None
    history = employee_cycle_history(emp) if emp else None
    report = None
    org_trends = None
    if dash is None and current_user.has_skill_access and data_ready():
        report = org_dashboard(cycle, include_people=False)
        org_trends = org_cycle_trends()
    return render_template(
        'skill_home.html',
        **_ctx(
            dash=dash, report=report, history=history, org_trends=org_trends,
            brief=employee_briefing(dash) if dash else None,
            view_employee=emp, page='home',
            # org_trends ไม่ได้วาดกราฟในหน้านี้ — ไม่ต้องโหลด Chart.js เพราะมันอย่างเดียว
            need_chart=bool(
                (dash and (dash.get('chart') or {}).get('labels'))
                or (history and history.get('points'))
            ),
        ),
    )


@skill_bp.route('/matrix')
@login_required
def my_matrix():
    cycle = _cycle()
    emp = _resolve_employee()
    dash = individual_dashboard(emp, cycle) if emp else None
    return render_template('skill_matrix.html', **_ctx(dash=dash, view_employee=emp, page='matrix'))


@skill_bp.route('/idp')
@login_required
def my_idp():
    cycle = _cycle()
    emp = _resolve_employee()
    view = (request.args.get('view') or 'focus').strip()
    items = []
    if emp:
        q = (
            SkillIDP.query.filter_by(cycle_id=cycle.id, employee_id=emp.id)
            .join(SkillCompetency)
            .options(contains_eager(SkillIDP.competency))
            .order_by(SkillIDP.status.desc(), SkillIDP.gap.desc(), SkillCompetency.name)
        )
        if view != 'all':
            q = q.filter(or_(SkillIDP.status != 'Closed', SkillIDP.gap > 0))
        items = q.all()
    return render_template(
        'skill_idp.html',
        **_ctx(items=items, view_employee=emp, page='idp', idp_view=view),
    )


def _jd_search_query(search):
    q = SkillJD.query
    if not search:
        return q
    like = f'%{search}%'
    emp_codes = [
        code
        for (code,) in (
            db.session.query(SkillEmployee.jd_code)
            .outerjoin(User, SkillEmployee.user_id == User.id)
            .filter(employee_search_filters(search), SkillEmployee.jd_code.isnot(None))
            .distinct()
            .all()
        )
        if code
    ]
    conds = [
        SkillJD.jd_code.ilike(like),
        SkillJD.position.ilike(like),
        SkillJD.department.ilike(like),
        SkillJD.function_name.ilike(like),
        SkillJD.line_name.ilike(like),
        SkillJD.legacy_jd_id.ilike(like),
        SkillJD.section.ilike(like),
    ]
    if emp_codes:
        conds.append(SkillJD.jd_code.in_(emp_codes))
    return q.filter(or_(*conds))


def _jd_holder_map(codes):
    if not codes:
        return {}
    rows = (
        SkillEmployee.query.options(joinedload(SkillEmployee.user))
        .filter(SkillEmployee.is_active.is_(True), SkillEmployee.jd_code.in_(codes))
        .all()
    )
    by = {}
    for e in rows:
        by.setdefault(e.jd_code, []).append(e.live_name)
    return by


def _own_jd():
    emp = _resolve_employee()
    if emp and emp.jd_code:
        return SkillJD.query.filter_by(jd_code=emp.jd_code).first()
    return None


def _can_see_jd(jd):
    """JD ของตำแหน่งตัวเอง — คลังทั้งองค์กรเปิดเฉพาะผู้ดูแล Skill (มีรายชื่อผู้ดำรงตำแหน่ง)"""
    if not jd or not current_user.is_authenticated:
        return False
    if current_user.has_skill_access or getattr(current_user, 'has_recruit_access', False) or getattr(current_user, 'is_hiring_manager', False):
        return True
    mine = find_employee_for_user(current_user)
    return bool(mine and mine.jd_code and mine.jd_code == jd.jd_code)


@skill_bp.route('/jd')
@login_required
def my_jd():
    from app.skill_jd_doc import jd_document
    emp = _resolve_employee()
    my_row = _own_jd()
    results = None
    pager = None
    my_doc = None
    search = ''
    show_all = False
    # user ทั่วไปเห็นเฉพาะ JD ของตำแหน่งตัวเอง — ห้ามค้นคลัง / รายชื่อผู้ดำรงตำแหน่ง
    if current_user.has_skill_access or getattr(current_user, 'has_recruit_access', False) or getattr(current_user, 'is_hiring_manager', False):
        search = (request.args.get('q') or '').strip()
        show_all = request.args.get('all') == '1'
        if search or show_all or not my_row:
            q = _jd_search_query(search).order_by(SkillJD.line_code, SkillJD.jd_code)
            rows, pager = _pager(q, per=30)
            holders = _jd_holder_map([j.jd_code for j in rows])
            results = [{'jd': j, 'holders': holders.get(j.jd_code, [])} for j in rows]
        elif my_row:
            my_doc = jd_document(my_row)
    elif my_row:
        my_doc = jd_document(my_row)
    return render_template(
        'skill_jd.html',
        **_ctx(
            page='jd', q=search, results=results, pager=pager, show_all=show_all,
            my_jd=my_row, my_doc=my_doc, doc=my_doc, view_employee=emp,
        ),
    )


@skill_bp.route('/jd/<int:jd_id>')
@login_required
def jd_view(jd_id):
    from app.skill_jd_doc import jd_document
    jd = db.session.get(SkillJD, jd_id) or abort(404)
    if not _can_see_jd(jd):
        abort(404)
    holders = _jd_holder_map([jd.jd_code]).get(jd.jd_code, []) if current_user.has_skill_access else []
    return render_template(
        'skill_jd_view.html',
        **_ctx(jd=jd, doc=jd_document(jd), holders=holders, recruit_reqs=__import__('app.recruit_models', fromlist=['RecruitRequisition']).RecruitRequisition.query.filter_by(jd_code=jd.jd_code).order_by(__import__('app.recruit_models', fromlist=['RecruitRequisition']).RecruitRequisition.id.desc()).all(), can_recruit=bool(getattr(current_user, 'has_recruit_access', False)), page='jd', admin_page='jds'),
    )


@skill_bp.route('/jd/<int:jd_id>/print')
@login_required
def jd_print(jd_id):
    from app.skill_jd_doc import jd_document
    jd = db.session.get(SkillJD, jd_id) or abort(404)
    if not _can_see_jd(jd):
        abort(404)
    return render_template('skill_jd_print.html', **_ctx(jd=jd, doc=jd_document(jd), page='jd'))


@skill_bp.route('/jd/<int:jd_id>/pdf')
@login_required
def jd_pdf(jd_id):
    from app.skill_jd_doc import export_jd_pdf
    jd = db.session.get(SkillJD, jd_id) or abort(404)
    if not _can_see_jd(jd):
        abort(404)
    data = export_jd_pdf(jd)
    return send_file(
        io.BytesIO(data),
        as_attachment=True,
        download_name=f'{jd.jd_code}.pdf',
        mimetype='application/pdf',
    )


@skill_bp.route('/jd/<int:jd_id>/excel')
@login_required
def jd_excel(jd_id):
    from app.skill_jd_doc import export_jd_excel
    jd = db.session.get(SkillJD, jd_id) or abort(404)
    if not _can_see_jd(jd):
        abort(404)
    data = export_jd_excel(jd)
    return send_file(
        io.BytesIO(data),
        as_attachment=True,
        download_name=f'{jd.jd_code}_JD_Print.xlsx',
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )


@skill_bp.route('/promotion')
@login_required
def my_promotion():
    cycle = _cycle()
    emp = _resolve_employee()
    promo = None
    dash = None
    if emp:
        dash = individual_dashboard(emp, cycle)
        promo = dash['promotion']
    return render_template(
        'skill_promotion.html',
        **_ctx(promo=promo, dash=dash, view_employee=emp, page='promotion'),
    )


@skill_bp.route('/print')
@skill_bp.route('/print/<int:emp_id>')
@login_required
def print_assessment(emp_id=None):
    cycle = _cycle()
    if emp_id:
        emp = db.session.get(SkillEmployee, emp_id)
        if not emp or not can_view_employee(current_user, emp):
            abort(404)
    else:
        emp = _resolve_employee()
    if not emp:
        flash('ยังไม่มีข้อมูล Skill Matrix ของคุณ', 'warning')
        return redirect(url_for('skill_bp.home'))
    dash = individual_dashboard(emp, cycle)
    return render_template(
        'skill_print.html',
        **_ctx(
            dash=dash,
            page='print',
            strength=strength_text(dash['summary'], dash['summary']['by_category']),
            development=development_text(dash['gaps']),
            recommend=recommendation_text(dash['summary'], dash['promotion']),
        ),
    )


@skill_bp.route('/jd/print')
@login_required
def print_jd():
    jd = _own_jd()
    if not jd:
        flash('ยังไม่มีใบกำหนดหน้าที่งานของตำแหน่งคุณ', 'warning')
        return redirect(url_for('skill_bp.my_jd'))
    return redirect(url_for('skill_bp.jd_print', jd_id=jd.id))


@skill_bp.route('/team')
@login_required
@_admin_required
def team():
    if not can_view_team(current_user):
        flash('หน้าทีมเปิดสำหรับผู้ดูแล Skill Matrix เท่านั้น', 'warning')
        return redirect(url_for('skill_bp.home'))
    cycle = _cycle()
    mine = find_employee_for_user(current_user)
    scoped = not current_user.has_skill_access
    if scoped:
        # หัวหน้างานทั่วไปเห็นได้เฉพาะหน่วยตัวเอง — ห้ามสลับหน่วยผ่าน ?unit= (person_view ก็กันชั้นเดียวกัน)
        unit = mine.unit_code if mine else ''
    else:
        unit = request.args.get('unit') or (mine.unit_code if mine else '')
    dept = request.args.get('department') or ''
    report = org_dashboard(cycle, unit=unit or None, department=dept or None, include_people=True, light=True)
    return render_template(
        'skill_team.html',
        **_ctx(report=report, page='team', filter_unit=unit, filter_dept=dept, team_scoped=scoped),
    )


@skill_bp.route('/person/<int:emp_id>')
@login_required
def person_view(emp_id):
    emp = db.session.get(SkillEmployee, emp_id)
    if not emp or not can_view_employee(current_user, emp):
        abort(404)
    cycle = _cycle()
    dash = individual_dashboard(emp, cycle)
    return render_template('skill_person.html', **_ctx(dash=dash, page='team', view_employee=emp))


# ---------- Admin ----------

@skill_bp.route('/admin')
@login_required
@_admin_required
def admin_dashboard():
    cycle = _cycle()
    report = org_dashboard(
        cycle,
        unit=request.args.get('unit') or None,
        department=request.args.get('department') or None,
        jl=request.args.get('jl') or None,
        track=request.args.get('track') or None,
    )
    return render_template(
        'skill_admin_dashboard.html',
        **_ctx(
            report=report, org_trends=org_cycle_trends(),
            page='admin-dashboard', admin_page='dashboard', need_chart=True,
        ),
    )


@skill_bp.route('/admin/cycles', methods=['GET', 'POST'])
@login_required
@_admin_required
def admin_cycles():
    from app.skill_import import cycle_counts_all
    if request.method == 'POST':
        from app.skill_edit_routes import admin_cycle_create
        return admin_cycle_create()
    all_counts = cycle_counts_all()
    rows = []
    for cycle in list_cycles():
        item = dict(all_counts.get(cycle.id, {'assessments': 0, 'idps': 0, 'promotions': 0, 'people': 0}))
        item['cycle'] = cycle
        rows.append(item)
    return render_template(
        'skill_admin_cycles.html',
        **_ctx(rows=rows, page='admin-cycles', admin_page='cycles'),
    )


@skill_bp.route('/admin/matrix')
@login_required
@_admin_required
def admin_matrix():
    cycle = _cycle()
    unit = request.args.get('unit') or ''
    dept = request.args.get('department') or ''
    jl = request.args.get('jl') or ''
    track = request.args.get('track') or ''
    search = (request.args.get('q') or '').strip()
    category = (request.args.get('cat') or '').strip()
    per = request.args.get('limit', 40, type=int) or 40
    per = min(120, max(20, per))
    q = _filtered_emp_query(unit or None, dept or None, jl or None, track or None)
    if search:
        q = q.filter(employee_search_filters(search))
    people, pager = _pager(
        q.order_by(SkillEmployee.unit_code, SkillEmployee.jl_number, SkillEmployee.full_name),
        per=per,
    )
    heat = heatmap_payload(cycle, people, category=category or None)
    filters = org_filters()
    return render_template(
        'skill_admin_matrix.html',
        **_ctx(
            heat=heat, filters=filters, pager=pager,
            filter_unit=unit, filter_dept=dept, filter_jl=jl, filter_track=track,
            q=search, cat=category, limit=per,
            page='admin-matrix', admin_page='matrix',
        ),
    )


@skill_bp.route('/admin/people')
@login_required
@_admin_required
def admin_people():
    cycle = _cycle()
    unit = request.args.get('unit') or ''
    dept = request.args.get('department') or ''
    jl = request.args.get('jl') or ''
    search = (request.args.get('q') or '').strip()
    q = _filtered_emp_query(unit or None, dept or None, jl or None)
    if search:
        q = q.filter(employee_search_filters(search))
    people, pager = _pager(
        q.order_by(SkillEmployee.unit_code, SkillEmployee.jl_number, SkillEmployee.full_name),
        per=50,
    )
    promos = {
        p.employee_id: p
        for p in SkillPromotion.query.filter(
            SkillPromotion.cycle_id == cycle.id,
            SkillPromotion.employee_id.in_([e.id for e in people] or [-1]),
        ).all()
    }
    filters = org_filters()
    link_stats = {
        'unlinked': SkillEmployee.query.filter(SkillEmployee.user_id.is_(None), SkillEmployee.is_active.is_(True)).count(),
    }
    return render_template(
        'skill_admin_people.html',
        **_ctx(people=people, promos=promos, filters=filters, pager=pager, link_stats=link_stats,
               page='admin-people', admin_page='people',
               q=search, filter_unit=unit, filter_dept=dept, filter_jl=jl),
    )


@skill_bp.route('/admin/people/<int:emp_id>')
@login_required
@_admin_required
def admin_person(emp_id):
    emp = SkillEmployee.query.options(joinedload(SkillEmployee.user)).get(emp_id)
    if not emp:
        abort(404)
    from app.skill_service import employee_result_counts
    cycle = _cycle()
    dash = individual_dashboard(emp, cycle)
    used = {r['competency_id'] for r in dash['rows']}
    comps = SkillCompetency.query.order_by(SkillCompetency.category, SkillCompetency.name).all()
    return render_template(
        'skill_admin_person.html',
        **_ctx(
            dash=dash, view_employee=emp, page='admin-people', admin_page='people',
            competencies=comps,
            comp_options=[(c.id, f'{c.category} · {c.name}') for c in comps if c.id not in used],
            units=[c.code for c in SkillOrgCode.query.filter_by(kind='Unit Code').order_by(SkillOrgCode.code)],
            result_counts=employee_result_counts(emp),
        ),
    )


@skill_bp.route('/admin/idp')
@login_required
@_admin_required
def admin_idp():
    cycle = _cycle()
    status = request.args.get('status') or 'Open'
    q = SkillIDP.query.filter_by(cycle_id=cycle.id)
    if status and status != 'all':
        q = q.filter(SkillIDP.status == status)
    pri = request.args.get('priority') or ''
    if pri:
        q = q.filter(SkillIDP.priority == pri)
    # เรียงตามความเร่งด่วนจริง (Critical → Develop → รอผล → ผ่าน) ไม่ใช่ตามตัวอักษร
    # ไม่งั้น "Pending" (ยังไม่มีผล ไม่มีแผน) จะขึ้นหน้าแรกทั้งหน้าจนดูเหมือนข้อมูลว่าง
    pri_rank = case(
        {p: i for i, p in enumerate(PRIORITY_ORDER)},
        value=SkillIDP.priority, else_=len(PRIORITY_ORDER),
    )
    items, pager = _pager(
        q.join(SkillEmployee).join(SkillCompetency)
        .options(
            joinedload(SkillIDP.employee).joinedload(SkillEmployee.user),
            joinedload(SkillIDP.competency),
        )
        .order_by(
            pri_rank,
            SkillIDP.gap.is_(None), SkillIDP.gap.desc(),          # MySQL ไม่มี NULLS LAST → ใช้ IS NULL เป็นคีย์แรก
            SkillIDP.due_date.is_(None), SkillIDP.due_date.asc(),
            SkillEmployee.full_name,
            SkillCompetency.name,
        ),
        per=50,
    )
    # ยอดแยกตามความสำคัญของรอบนี้ (ตามตัวกรองสถานะ) — ให้เห็นภาพรวมก่อนไล่ดูรายแถว
    cq = db.session.query(SkillIDP.priority, func.count(SkillIDP.id)).filter(SkillIDP.cycle_id == cycle.id)
    if status and status != 'all':
        cq = cq.filter(SkillIDP.status == status)
    pri_counts = dict(cq.group_by(SkillIDP.priority).all())
    return render_template(
        'skill_admin_idp.html',
        **_ctx(items=items, pager=pager, page='admin-idp', admin_page='idp',
               filter_status=status, filter_priority=pri,
               pri_counts=pri_counts, pri_order=PRIORITY_ORDER,
               comp_options=[
                   (c.id, f'{c.category} · {c.name}')
                   for c in SkillCompetency.query.order_by(SkillCompetency.category, SkillCompetency.name).all()
               ]),
    )


@skill_bp.route('/admin/promotion')
@login_required
@_admin_required
def admin_promotion():
    cycle = _cycle()
    ready = request.args.get('readiness') or ''
    search = (request.args.get('q') or '').strip()
    q = (
        SkillPromotion.query.filter_by(cycle_id=cycle.id)
        .join(SkillEmployee)
        .outerjoin(User, SkillEmployee.user_id == User.id)
    )
    if ready:
        q = q.filter(SkillPromotion.system_readiness == ready)
    if search:
        q = q.filter(employee_search_filters(search))
    items, pager = _pager(
        q.options(contains_eager(SkillPromotion.employee).contains_eager(SkillEmployee.user))
        .order_by(SkillEmployee.jl_number.desc(), SkillEmployee.full_name),
        per=50,
    )
    count_rows = (
        db.session.query(SkillPromotion.system_readiness, func.count(SkillPromotion.id))
        .filter(SkillPromotion.cycle_id == cycle.id)
        .group_by(SkillPromotion.system_readiness)
        .all()
    )
    ready_counts = {key: int(value or 0) for key, value in count_rows}
    return render_template(
        'skill_admin_promotion.html',
        **_ctx(
            items=items, pager=pager, page='admin-promotion', admin_page='promotion',
            filter_readiness=ready, q=search,
            ready_counts=ready_counts,
            ready_total=sum(ready_counts.values()),
        ),
    )


_JD_TEXT_FIELDS = (
    'position', 'source_titles', 'line_name', 'function_name', 'department',
    'section', 'jl_uc', 'track', 'structure_status', 'reports_to', 'people_scope',
    'role_purpose', 'key_duties', 'kra', 'decision_scope', 'impact_scope',
    'work_location', 'working_time', 'decision_authority', 'operational_authority',
    'job_complexity', 'education', 'certificate', 'experience', 'language',
    'core_text', 'leadership_text', 'functional_text', 'internal_coord',
    'external_coord', 'internal_challenges', 'external_challenges',
    'approval_status', 'revision', 'functional_profile', 'line_code',
    'unit_code', 'reporting_basis', 'reviewer', 'legacy_jd_id',
)


def _jd_catalog_options(with_competencies=True):
    lines = [c.code for c in SkillOrgCode.query.filter_by(kind='Line Code').order_by(SkillOrgCode.code)]
    units = [c.code for c in SkillOrgCode.query.filter_by(kind='Unit Code').order_by(SkillOrgCode.code)]
    tracks = [
        t for (t,) in db.session.query(SkillJD.track)
        .filter(SkillJD.track.isnot(None), SkillJD.track != '')
        .distinct().order_by(SkillJD.track).all()
    ]
    for extra in ('Managerial', 'Professional/Specialist'):
        if extra not in tracks:
            tracks.append(extra)
    jls = [
        j for (j,) in db.session.query(SkillJD.jl_uc)
        .filter(SkillJD.jl_uc.isnot(None), SkillJD.jl_uc != '')
        .distinct().order_by(SkillJD.jl_uc).all()
    ]
    comps = []
    if with_competencies:
        comps = SkillCompetency.query.order_by(SkillCompetency.category, SkillCompetency.name).all()
    return {'lines': lines, 'units': units, 'tracks': tracks, 'jls': jls, 'competencies': comps}


def _apply_jd_form(jd):
    form = request.form
    code = (form.get('jd_code') or '').strip()
    if not code:
        raise ValueError('กรุณากรอกรหัส JD')
    if len(code) > 40:
        raise ValueError('รหัส JD ยาวเกิน 40 ตัวอักษร')
    clash = SkillJD.query.filter(SkillJD.jd_code == code)
    if jd.id:
        clash = clash.filter(SkillJD.id != jd.id)
    if clash.first():
        raise ValueError(f'รหัส {code} มีอยู่ในคลังแล้ว')
    old_code = jd.jd_code
    jd.jd_code = code
    for key in _JD_TEXT_FIELDS:
        val = (form.get(key) or '').strip()
        setattr(jd, key, val or None)
    jd.position = (form.get('position') or '').strip() or code
    try:
        jd.headcount = max(0, int(form.get('headcount') or 0))
    except (TypeError, ValueError):
        jd.headcount = 0
    raw_date = (form.get('approval_date') or '').strip()
    jd.approval_date = None
    if raw_date:
        for fmt in ('%Y-%m-%d', '%d/%m/%Y'):
            try:
                jd.approval_date = datetime.strptime(raw_date, fmt).date()
                break
            except ValueError:
                continue
    if old_code and old_code != code:
        SkillEmployee.query.filter_by(jd_code=old_code).update(
            {SkillEmployee.jd_code: code}, synchronize_session=False
        )
    return old_code


def _sync_jd_requirements(jd):
    ids = request.form.getlist('req_comp_id')
    levels = request.form.getlist('req_level')
    behaviors = request.form.getlist('req_behavior')
    wanted = {}
    for i, raw in enumerate(ids):
        try:
            cid = int(raw)
        except (TypeError, ValueError):
            continue
        if cid <= 0:
            continue
        try:
            lvl = int(levels[i]) if i < len(levels) else 3
        except (TypeError, ValueError):
            lvl = 3
        beh = ((behaviors[i] if i < len(behaviors) else '') or '').strip()
        wanted[cid] = (min(5, max(1, lvl)), beh[:2000] or None)
    existing = {r.competency_id: r for r in list(jd.requirements or [])}
    for cid, rec in existing.items():
        if cid not in wanted:
            db.session.delete(rec)
    for cid, (lvl, beh) in wanted.items():
        rec = existing.get(cid)
        if rec:
            if rec.required_level != lvl or (rec.expected_behavior or None) != beh:
                rec.source_matrix = None  # แก้ในฟอร์มแล้ว — นำเข้า replace ห้ามลบ
            rec.required_level = lvl
            rec.expected_behavior = beh
        else:
            db.session.add(SkillJDRequirement(
                jd=jd, competency_id=cid, required_level=lvl, expected_behavior=beh,
            ))


def _render_jd_form(jd, is_new=False):
    return render_template(
        'skill_admin_jd_form.html',
        **_ctx(jd=jd, is_new=is_new, page='admin-jds', admin_page='jds', **_jd_catalog_options()),
    )


def _jd_dept_label(j):
    return (
        (j.department or j.function_name or j.unit_code or '').strip()
        or 'ยังไม่ระบุหน่วยงาน'
    )


def _jd_status_label(j):
    return (j.approval_status or j.structure_status or '').strip()


_JD_SORTS = {
    'code': lambda j: (j.jd_code or '').lower(),
    'position': lambda j: (j.position or '').lower(),
    'jl': lambda j: (j.jl_uc or ''),
    'track': lambda j: (j.track or '').lower(),
    'status': lambda j: _jd_status_label(j).lower(),
    'dept': lambda j: _jd_dept_label(j).lower(),
}


@skill_bp.route('/admin/jds')
@login_required
@_admin_required
def admin_jds():
    search = (request.args.get('q') or '').strip()
    line = request.args.get('line') or ''
    unit = request.args.get('unit') or ''
    dept = (request.args.get('dept') or '').strip()
    jl = (request.args.get('jl') or '').strip()
    track = (request.args.get('track') or '').strip()
    status = (request.args.get('status') or '').strip()
    sort = request.args.get('sort') or 'code'
    direction = request.args.get('dir') or 'asc'
    if sort not in _JD_SORTS:
        sort = 'code'
    if direction not in ('asc', 'desc'):
        direction = 'asc'

    q = _jd_search_query(search) if search else SkillJD.query
    # หน้ารายการใช้แค่คอลัมน์สั้น ๆ — ไม่ดึง Text ยาว 20+ คอลัมน์ (role_purpose, key_duties, ...) ของ 200+ JD
    # และปิด selectin ของ requirements (≈3,000 แถว + competency) ที่หน้ารายการไม่ได้ใช้
    q = q.options(
        load_only(
            SkillJD.id, SkillJD.jd_code, SkillJD.position, SkillJD.department, SkillJD.function_name,
            SkillJD.unit_code, SkillJD.line_code, SkillJD.jl_uc, SkillJD.track,
            SkillJD.approval_status, SkillJD.structure_status,
        ),
        noload(SkillJD.requirements),
    )
    if line:
        q = q.filter(SkillJD.line_code == line)
    if unit:
        q = q.filter(SkillJD.unit_code == unit)
    if jl:
        q = q.filter(SkillJD.jl_uc == jl)
    if track:
        q = q.filter(SkillJD.track == track)
    if status:
        q = q.filter(or_(SkillJD.approval_status == status, SkillJD.structure_status == status))

    pool = q.all()
    rows = [j for j in pool if _jd_dept_label(j) == dept] if dept else list(pool)

    reverse = direction == 'desc'
    rows.sort(key=_JD_SORTS[sort], reverse=reverse)

    from collections import OrderedDict, Counter
    grouped = OrderedDict()
    for j in rows:
        grouped.setdefault(_jd_dept_label(j), []).append(j)
    groups = sorted(
        grouped.items(),
        key=lambda item: item[0].lower(),
        reverse=(sort == 'dept' and reverse),
    )

    rail_counts = Counter(_jd_dept_label(j) for j in pool)
    dept_counts = sorted(rail_counts.items(), key=lambda x: (-x[1], x[0].lower()))

    opts = _jd_catalog_options(with_competencies=False)
    statuses = sorted({
        s for (s,) in db.session.query(SkillJD.approval_status)
        .filter(SkillJD.approval_status.isnot(None), SkillJD.approval_status != '')
        .distinct().all()
    } | {
        s for (s,) in db.session.query(SkillJD.structure_status)
        .filter(SkillJD.structure_status.isnot(None), SkillJD.structure_status != '')
        .distinct().all()
    })
    departments = [name for name, _n in dept_counts]

    filters = {
        'q': search, 'line': line, 'unit': unit, 'dept': dept,
        'jl': jl, 'track': track, 'status': status, 'sort': sort, 'dir': direction,
    }

    def jd_link(**overrides):
        merged = dict(filters)
        merged.update(overrides)
        return url_for('skill_bp.admin_jds', **_persist_args(**merged))

    # url_for ต่อแถว ×5 กับ 200+ JD กินเวลาเกือบครึ่งของหน้า — สร้าง prefix/suffix ครั้งเดียวแล้วต่อ id ใน template
    def _url_tpl(endpoint):
        head, _sep, tail = url_for(endpoint, jd_id=0).partition('/0')
        return (head + '/', tail)

    from app.recruit_models import RecruitRequisition
    recruit_req_map = {}
    for _r in RecruitRequisition.query.filter(RecruitRequisition.jd_code.isnot(None), RecruitRequisition.status != 'closed').all():
        recruit_req_map.setdefault(_r.jd_code, []).append(_r)
    jd_urls = {
        'view': _url_tpl('skill_bp.jd_view'),
        'edit': _url_tpl('skill_bp.admin_jd_edit'),
        'excel': _url_tpl('skill_bp.jd_excel'),
        'pdf': _url_tpl('skill_bp.jd_pdf'),
        'delete': _url_tpl('skill_bp.admin_jd_delete') + ('',)[:0],
    }

    return render_template(
        'skill_admin_jds.html',
        **_ctx(
            groups=groups, total=len(rows), pool_total=len(pool), jd_urls=jd_urls,
            recruit_req_map=recruit_req_map,
            can_recruit=bool(getattr(current_user, 'has_recruit_access', False)),
            lines=opts['lines'], units=opts['units'], tracks=opts['tracks'], jls=opts['jls'],
            statuses=statuses, departments=departments, dept_counts=dept_counts,
            page='admin-jds', admin_page='jds',
            q=search, filter_line=line, filter_unit=unit, filter_dept=dept,
            filter_jl=jl, filter_track=track, filter_status=status,
            sort=sort, direction=direction, jd_link=jd_link, filters=filters,
        ),
    )


@skill_bp.route('/admin/jds/new', methods=['GET', 'POST'])
@login_required
@_admin_required
def admin_jd_new():
    jd = SkillJD(jd_code='', position='', headcount=0)
    if request.method == 'POST':
        try:
            _apply_jd_form(jd)
            db.session.add(jd)
            db.session.flush()
            _sync_jd_requirements(jd)
            db.session.commit()
            log_action('skill.jd.create', 'SkillJD', jd.id, {'jd_code': jd.jd_code})
            flash(f'เพิ่ม JD {jd.jd_code} แล้ว', 'success')
            return redirect(url_for('skill_bp.jd_view', jd_id=jd.id))
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), 'warning')
        except Exception:
            db.session.rollback()
            current_app.logger.exception('JD create failed')
            flash('บันทึก JD ไม่สำเร็จ กรุณาลองใหม่', 'danger')
    return _render_jd_form(jd, is_new=True)


@skill_bp.route('/admin/jds/<int:jd_id>')
@login_required
@_admin_required
def admin_jd(jd_id):
    return redirect(url_for('skill_bp.jd_view', jd_id=jd_id))


@skill_bp.route('/admin/jds/<int:jd_id>/edit', methods=['GET', 'POST'])
@login_required
@_admin_required
def admin_jd_edit(jd_id):
    jd = db.session.get(SkillJD, jd_id) or abort(404)
    if request.method == 'POST':
        try:
            _apply_jd_form(jd)
            _sync_jd_requirements(jd)
            db.session.commit()
            log_action('skill.jd.update', 'SkillJD', jd.id, {'jd_code': jd.jd_code})
            flash(f'บันทึก JD {jd.jd_code} แล้ว', 'success')
            return redirect(url_for('skill_bp.jd_view', jd_id=jd.id))
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), 'warning')
        except Exception:
            db.session.rollback()
            current_app.logger.exception('JD update failed')
            flash('บันทึก JD ไม่สำเร็จ กรุณาลองใหม่', 'danger')
    return _render_jd_form(jd, is_new=False)


@skill_bp.route('/admin/jds/<int:jd_id>/delete', methods=['POST'])
@login_required
@_admin_required
def admin_jd_delete(jd_id):
    jd = db.session.get(SkillJD, jd_id) or abort(404)
    holders = SkillEmployee.query.filter_by(jd_code=jd.jd_code).count()
    if holders:
        flash(f'ลบไม่ได้ — มีพนักงานผูก JD นี้ {holders} คน เปลี่ยนรหัส JD ของพนักงานก่อน', 'warning')
        return redirect(url_for('skill_bp.admin_jds', **_persist_args()))
    code = jd.jd_code
    try:
        db.session.delete(jd)
        db.session.commit()
    except Exception as exc:
        db.session.rollback()
        flash(f'ลบ JD {code} ไม่สำเร็จ: {exc}', 'danger')
        return redirect(url_for('skill_bp.admin_jds', **_persist_args()))
    log_action('skill.jd.delete', 'SkillJD', jd_id, {'jd_code': code})
    flash(f'ลบ JD {code} แล้ว', 'success')
    return redirect(url_for('skill_bp.admin_jds', **_persist_args()))


@skill_bp.route('/admin/jds/<int:jd_id>/print')
@login_required
@_admin_required
def admin_jd_print(jd_id):
    return redirect(url_for('skill_bp.jd_print', jd_id=jd_id))


@skill_bp.route('/admin/competencies')
@login_required
@_admin_required
def admin_competencies():
    cycle = _cycle()
    comps = SkillCompetency.query.order_by(SkillCompetency.category, SkillCompetency.name).all()
    # นับเฉพาะรอบที่ดู — ให้ตรงกับหน้าอื่นที่ผูกกับ cycle bar
    counts = dict(
        db.session.query(SkillAssessment.competency_id, func.count(SkillAssessment.id))
        .filter(SkillAssessment.cycle_id == cycle.id)
        .group_by(SkillAssessment.competency_id).all()
    )
    # จำนวน JD ที่ใช้สมรรถนะนี้ — บอกได้ว่าลบได้หรือไม่
    req_counts = dict(
        db.session.query(SkillJDRequirement.competency_id, func.count(SkillJDRequirement.id))
        .group_by(SkillJDRequirement.competency_id).all()
    )
    org_codes = SkillOrgCode.query.order_by(SkillOrgCode.kind, SkillOrgCode.code).all()
    return render_template(
        'skill_admin_competencies.html',
        **_ctx(
            comps=comps, counts=counts, req_counts=req_counts, org_codes=org_codes,
            category_order=CATEGORY_ORDER, page='admin-comps', admin_page='competencies',
        ),
    )


def _save_xlsx(storage):
    if not storage or not storage.filename:
        return None
    name = storage.filename.lower()
    if not name.endswith(('.xlsx', '.xlsm')):
        raise ValueError('รองรับเฉพาะไฟล์ .xlsx / .xlsm')
    limit = 25 * 1024 * 1024
    fd, path = tempfile.mkstemp(suffix='.xlsx' if name.endswith('.xlsx') else '.xlsm')
    os.close(fd)
    # เขียนเป็นก้อนแล้วนับขนาดจริง — ไม่พึ่ง seek/tell ที่บาง stream ไม่รองรับ (กันข้าม limit)
    size = 0
    try:
        with open(path, 'wb') as out:
            while True:
                chunk = storage.stream.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > limit:
                    raise ValueError('ไฟล์ใหญ่เกิน 25 MB')
                out.write(chunk)
    except Exception:
        try:
            os.unlink(path)
        except OSError:
            pass
        raise
    return path


def _selected_cycle():
    cid = request.values.get('cycle_id', type=int)
    if cid:
        cycle = db.session.get(SkillCycle, cid)
        if cycle:
            return cycle
    return _cycle()


@skill_bp.route('/admin/import')
@login_required
@_admin_required
def admin_import():
    from app.skill_import import cycle_counts_all, default_excel_dir, excel_source_qa
    cycle = _selected_cycle()
    excel_dir = default_excel_dir()
    cycles = list_cycles()
    all_counts = cycle_counts_all()
    empty = {'assessments': 0, 'idps': 0, 'promotions': 0, 'people': 0}
    cycle_stats = {c.id: all_counts.get(c.id, dict(empty)) for c in cycles}
    search = (request.args.get('q') or '').strip()
    emp_ids = {
        row[0] for row in db.session.query(SkillAssessment.employee_id).filter_by(cycle_id=cycle.id).distinct()
    }
    emp_ids.update(row[0] for row in db.session.query(SkillIDP.employee_id).filter_by(cycle_id=cycle.id).distinct())
    emp_ids.update(row[0] for row in db.session.query(SkillPromotion.employee_id).filter_by(cycle_id=cycle.id).distinct())
    q = SkillEmployee.query.options(joinedload(SkillEmployee.user)).filter(SkillEmployee.id.in_(emp_ids or [-1]))
    if search:
        q = q.outerjoin(User, SkillEmployee.user_id == User.id).filter(employee_search_filters(search))
    people, pager = _pager(q.order_by(SkillEmployee.full_name), per=50)
    assess_n = dict(
        db.session.query(SkillAssessment.employee_id, func.count(SkillAssessment.id))
        .filter(SkillAssessment.cycle_id == cycle.id)
        .group_by(SkillAssessment.employee_id)
        .all()
    )
    counts = {
        'employees': SkillEmployee.query.count(),
        'jds': SkillJD.query.count(),
        'assessments': cycle_stats.get(cycle.id, {}).get('assessments', 0),
        'idps': cycle_stats.get(cycle.id, {}).get('idps', 0),
        'promotions': cycle_stats.get(cycle.id, {}).get('promotions', 0),
        'cycle_people': cycle_stats.get(cycle.id, {}).get('people', 0),
        'linked': SkillEmployee.query.filter(SkillEmployee.user_id.isnot(None)).count(),
    }
    return render_template(
        'skill_admin_import.html',
        **_ctx(
            counts=counts, page='admin-import', admin_page='import',
            selected_cycle=cycle, cycles=cycles, cycle_stats=cycle_stats,
            people=people, pager=pager, assess_n=assess_n, q=search,
            source_qa=excel_source_qa(cycle),
            folder_files=sorted(p.name for p in excel_dir.glob('*.xlsx')) if excel_dir.exists() else [],
            folder_path=str(excel_dir),
        ),
    )


@skill_bp.route('/admin/import/upload', methods=['POST'])
@login_required
@_import_required
def admin_import_upload():
    from app.skill_import import import_uploaded, resolve_cycle
    paths = []
    try:
        mode = request.form.get('mode') or 'new'
        name = (request.form.get('cycle_name') or '').strip()
        code = (request.form.get('cycle_code') or '').strip()
        if mode != 'existing' and not name:
            # โหมด "ทับรอบเดิม" ใช้ชื่อ/รหัสของรอบนั้นถ้าไม่ได้พิมพ์มา (กรณี JS ไม่ทำงาน)
            raise ValueError('กรุณาตั้งชื่อรอบประเมิน')
        upload = request.files.get('file')
        file_path = _save_xlsx(upload)
        if file_path:
            paths.append(file_path)
        jd_upload = request.files.get('jd_file')
        jd_path = _save_xlsx(jd_upload)
        if jd_path:
            paths.append(jd_path)
        if not file_path and not jd_path:
            raise ValueError('กรุณาเลือกไฟล์ Excel (ผลประเมิน หรือ JD)')
        cycle_id = request.form.get('cycle_id', type=int) if mode == 'existing' else None
        if mode == 'existing' and (not cycle_id or not db.session.get(SkillCycle, cycle_id)):
            raise ValueError('กรุณาเลือกรอบที่ต้องการนำเข้าทับ')
        source_name = (
            os.path.basename(upload.filename or '')
            or os.path.basename((jd_upload.filename if jd_upload else '') or '')
            or 'upload.xlsx'
        )
        cycle = resolve_cycle(
            cycle_id=cycle_id,
            code=code,
            name=name,
            source=source_name,
            activate=(mode != 'existing'),
            force_new=(mode != 'existing'),
        )
        result = import_uploaded(
            file_path,
            cycle,
            replace=request.form.get('replace') == '1',
            jd_path=jd_path,
        )
        log_action('skill.import.upload', 'SkillCycle', cycle.id, result)
        flash(result.get('message') or 'นำเข้าแล้ว', 'success')
        return redirect(url_for('skill_bp.admin_import', cycle_id=cycle.id))
    except Exception as exc:
        db.session.rollback()
        flash(f'นำเข้าไม่สำเร็จ: {exc}', 'danger')
        return redirect(url_for('skill_bp.admin_import'))
    finally:
        for path in paths:
            try:
                os.remove(path)
            except OSError:
                pass


@skill_bp.route('/admin/import/folder', methods=['POST'])
@login_required
@_import_required
def admin_import_folder():
    from app.skill_import import import_skill_excels
    try:
        result = import_skill_excels(replace=request.form.get('replace') == '1')
        log_action('skill.import.folder', 'SkillCycle', None, result)
        flash(result.get('message') or 'นำเข้าแล้ว', 'success' if result.get('ok') else 'danger')
    except Exception as exc:
        db.session.rollback()
        flash(f'นำเข้าจากโฟลเดอร์ไม่สำเร็จ: {exc}', 'danger')
    return redirect(url_for('skill_bp.admin_import'))


@skill_bp.route('/admin/import/template')
@login_required
@_admin_required
def admin_import_template():
    from app.skill_workbook import build_template_workbook, workbook_bytes
    data = workbook_bytes(build_template_workbook(include_sample=True))
    return send_file(
        io.BytesIO(data),
        as_attachment=True,
        download_name='Skill_Matrix_Template.xlsx',
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )


@skill_bp.route('/admin/import/export')
@login_required
@_admin_required
def admin_import_export():
    from app.skill_workbook import export_cycle_workbook, workbook_bytes
    cycle = _selected_cycle()
    data = workbook_bytes(export_cycle_workbook(cycle))
    return send_file(
        io.BytesIO(data),
        as_attachment=True,
        download_name=f'Skill_Matrix_{cycle.code}.xlsx',
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )


@skill_bp.route('/admin/import/cycles/<int:cycle_id>/activate', methods=['POST'])
@login_required
@_admin_required
def admin_cycle_activate(cycle_id):
    from app.skill_import import activate_cycle
    cycle = db.session.get(SkillCycle, cycle_id) or abort(404)
    try:
        activate_cycle(cycle)
        db.session.commit()
    except Exception as exc:
        db.session.rollback()
        flash(f'สลับรอบไม่สำเร็จ: {exc}', 'danger')
        return redirect(url_for('skill_bp.admin_import'))
    log_action('skill.cycle.activate', 'SkillCycle', cycle.id, {'code': cycle.code})
    flash(f'ใช้รอบ {cycle.name} เป็นรอบปัจจุบันแล้ว', 'success')
    return redirect(url_for('skill_bp.admin_import', cycle_id=cycle.id))


@skill_bp.route('/admin/reports')
@login_required
@_admin_required
def admin_reports():
    cycle = _cycle()
    unit = request.args.get('unit') or None
    department = request.args.get('department') or None
    jl = request.args.get('jl') or None
    track = request.args.get('track') or None
    report = org_dashboard(cycle, unit=unit, department=department, jl=jl, track=track)
    return render_template(
        'skill_admin_reports.html',
        **_ctx(report=report, page='admin-reports', admin_page='reports'),
    )


def _report_people_payload(list_kind, list_key, unit=None, department=None, jl=None, track=None):
    key = (list_key or '—').strip() or '—'
    if key in ('_blank', '-'):
        key = '—'
    people = report_group_employees(list_kind, key, unit=unit, department=department, jl=jl, track=track)
    labels = (org_filters() or {}).get('unit_labels') or {}
    if list_kind == 'unit':
        meta = labels.get(key) or {}
        extra = f' · {meta["th"]}' if meta.get('th') else ''
        title = f'กำลังคนหน่วย {key}{extra}'
    else:
        title = f'ตาม Job Level {key}'
    cycle = _cycle()
    promos = {
        p.employee_id: p
        for p in SkillPromotion.query.filter(
            SkillPromotion.cycle_id == cycle.id,
            SkillPromotion.employee_id.in_([e.id for e in people] or [-1]),
        ).all()
    }
    items = []
    for emp in people:
        promo = promos.get(emp.id)
        items.append({
            'id': emp.id,
            'name': emp.live_name,
            'code': emp.employee_code,
            'jl': emp.live_jl or '—',
            'unit': emp.unit_code or '—',
            'department': emp.live_department or '',
            'position': emp.live_position or '',
            'url': url_for('skill_bp.admin_person', emp_id=emp.id, **_persist_args()),
            'ready': bool(promo and promo.system_readiness == 'Ready for Calibration'),
        })
    return {'success': True, 'title': title, 'count': len(items), 'people': items}


@skill_bp.route('/admin/reports/people')
@login_required
@_admin_required
def admin_reports_people():
    list_kind = (request.args.get('list') or '').strip()
    if list_kind not in ('unit', 'jl'):
        return jsonify({'success': False, 'message': 'กลุ่มไม่ถูกต้อง'}), 400
    return jsonify(_report_people_payload(
        list_kind,
        request.args.get('key'),
        unit=request.args.get('unit') or None,
        department=request.args.get('department') or None,
        jl=request.args.get('jl') or None,
        track=request.args.get('track') or None,
    ))


@skill_bp.route('/admin/export/<kind>')
@login_required
@_admin_required
def admin_export(kind):
    cycle = _cycle()
    buf = io.StringIO()
    writer = csv.writer(buf)
    filename = f'skill_{kind}_{datetime.now().strftime("%Y%m%d")}.csv'
    if kind == 'assessment':
        writer.writerow([
            'Employee Code', 'Employee Name', 'Unit', 'Department', 'JL', 'Track', 'JD',
            'Category', 'Competency', 'Required', 'Actual', 'Gap', 'Priority',
        ])
        rows = (
            SkillAssessment.query.filter_by(cycle_id=cycle.id)
            .options(
                joinedload(SkillAssessment.employee).joinedload(SkillEmployee.user),
                joinedload(SkillAssessment.competency),
            )
            .all()
        )
        for r in rows:
            comp = r.competency
            writer.writerow([
                r.employee.employee_code, r.employee.live_name, r.employee.unit_code,
                r.employee.live_department, r.employee.live_jl, r.employee.track,
                r.jd_code, comp.category if comp else '', comp.name if comp else '',
                r.required_level, r.actual_level, r.gap, r.priority,
            ])
    elif kind == 'idp':
        writer.writerow([
            'Employee Code', 'Name', 'Competency', 'Required', 'Actual', 'Gap',
            'Priority', 'Action', 'Method', 'Owner', 'Due', 'Status', 'Follow-up',
        ])
        idp_rows = (
            SkillIDP.query.filter_by(cycle_id=cycle.id)
            .options(
                joinedload(SkillIDP.employee).joinedload(SkillEmployee.user),
                joinedload(SkillIDP.competency),
            )
            .all()
        )
        for r in idp_rows:
            writer.writerow([
                r.employee.employee_code, r.employee.live_name, r.competency.name if r.competency else '',
                r.required_level, r.actual_level, r.gap, r.priority, r.action_text,
                r.learning_method, r.owner_name, r.due_date, r.status, r.follow_up,
            ])
    elif kind == 'promotion':
        writer.writerow([
            'Employee Code', 'Name', 'Unit', 'JL', 'Tenure', 'Rating', 'Talent',
            'Critical Gaps', 'Dev Gaps', 'Readiness', 'Manager', 'Committee',
        ])
        promo_rows = (
            SkillPromotion.query.filter_by(cycle_id=cycle.id)
            .options(joinedload(SkillPromotion.employee).joinedload(SkillEmployee.user))
            .all()
        )
        for r in promo_rows:
            writer.writerow([
                r.employee.employee_code, r.employee.live_name, r.employee.unit_code,
                r.employee.live_jl, r.role_tenure_years, r.weighted_rating,
                r.talent_indicator, r.critical_gaps, r.development_gaps,
                r.system_readiness, r.manager_recommendation, r.committee_decision,
            ])
    else:
        abort(404)
    data = buf.getvalue()
    return Response(
        '\ufeff' + data,
        mimetype='text/csv; charset=utf-8',
        headers={'Content-Disposition': f'attachment; filename={filename}'},
    )


# ---------- APIs ----------

@skill_bp.route('/api/search')
@login_required
def api_search():
    if not current_user.has_skill_access:
        return jsonify({'success': False, 'items': []}), 403
    q = (request.args.get('q') or '').strip()
    query = _filtered_emp_query()
    if q:
        query = query.filter(employee_search_filters(q))
    items = query.order_by(SkillEmployee.full_name).limit(20).all()
    return jsonify({
        'success': True,
        'items': [{
            'id': e.id,
            'code': e.employee_code,
            'name': e.live_name,
            'dept': e.live_department or '',
            'jl': e.live_jl or '',
        } for e in items],
    })


# routes แก้ไข/เพิ่ม/ลบ อยู่แยกไฟล์ — import ท้ายสุดเพื่อให้ผูกกับ skill_bp ก่อน register
from app import skill_edit_routes  # noqa: E402,F401
