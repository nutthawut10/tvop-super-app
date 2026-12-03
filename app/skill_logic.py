"""Skill Matrix calculations — dashboards, gaps, readiness, IDP templates."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime
import re

from sqlalchemy import and_, case, func, or_
from sqlalchemy.orm import contains_eager, joinedload

from app import db
from app.models import (
    SkillAssessment, SkillCompetency, SkillCycle, SkillEmployee, SkillIDP,
    SkillJD, SkillJDRequirement, SkillOrgCode, SkillPromotion, User,
)

CATEGORY_ORDER = ('Core', 'Leadership', 'Professional/Specialist', 'Functional')
PRIORITY_ORDER = ('Critical', 'Develop', 'Pending', 'Meets/Exceeds')
READINESS_ORDER = (
    'Ready for Calibration',
    'Nearly Ready',
    'Development Required',
    'Rating Data Review',
    'Assessment Pending',
)
READINESS_TH = {
    'Ready for Calibration': 'พร้อมสอบเทียบ',
    'Nearly Ready': 'ใกล้พร้อม',
    'Development Required': 'ต้องพัฒนา',
    'Rating Data Review': 'ตรวจข้อมูลคะแนน',
    'Assessment Pending': 'รอประเมิน',
}
READINESS_TONE = {
    'Ready for Calibration': 'pass',
    'Nearly Ready': 'develop',
    'Development Required': 'critical',
    'Rating Data Review': 'pending',
    'Assessment Pending': 'pending',
}
READINESS_EXPLAIN = {
    'Ready for Calibration': {
        'why': 'ผลประเมินครบ ไม่มี Critical Gap และไม่มีช่องว่างที่ต้องพัฒนา ความเชื่อมั่นของคะแนนอยู่ในเกณฑ์',
        'next': 'พร้อมเข้าที่ประชุมสอบเทียบ — ยังไม่ใช่คำสั่งเลื่อนตำแหน่ง',
    },
    'Nearly Ready': {
        'why': 'ผลครบและไม่มี Critical Gap แต่ยังมีช่องว่างที่ต้องพัฒนา (ขาด 1 ระดับ)',
        'next': 'ปิดแผน IDP ของข้อที่ยังขาด แล้วจึงเข้าคิวสอบเทียบ',
    },
    'Development Required': {
        'why': 'ยังมี Critical Gap (ขาดตั้งแต่ 2 ระดับขึ้นไป) ในสมรรถนะของตำแหน่ง',
        'next': 'เร่งแผนพัฒนาและติดตามก่อนพิจารณาเลื่อนตำแหน่ง',
    },
    'Rating Data Review': {
        'why': 'ผลอาจมีแล้ว แต่คะแนนสะสมมีความเชื่อมั่นต่ำ หรือประวัติคะแนนยังไม่พอ',
        'next': 'ตรวจประวัติคะแนนและระยะเวลาในตำแหน่งให้ครบก่อนสรุป',
    },
    'Assessment Pending': {
        'why': 'ผลประเมินในรอบนี้ยังไม่ครบทุกสมรรถนะของตำแหน่ง',
        'next': 'รอผลให้ครบ แล้วระบบจะจัดสถานะใหม่อัตโนมัติ',
    },
}
PRIORITY_TH = {
    'Critical': 'วิกฤต',
    'Develop': 'ต้องพัฒนา',
    'Pending': 'รอผล',
    'Meets/Exceeds': 'ผ่านมาตรฐาน',
}
STATUS_TH = {
    'Open': 'เปิดอยู่',
    'Closed': 'ปิดแล้ว',
    'In Progress': 'กำลังดำเนินการ',
}
HEAT_COLORS = {
    None: '#e2e8f0',
    'pending': '#fde68a',
    'pass': '#86efac',
    'exceed': '#4ade80',
    'develop': '#fdba74',
    'critical': '#f87171',
}


def norm_emp(code):
    if code is None:
        return ''
    s = str(code).strip()
    if s.endswith('.0') and s[:-2].replace('-', '', 1).isdigit():
        s = s[:-2]
    if s.replace('.', '', 1).isdigit() and '.' in s:
        try:
            s = str(int(float(s)))
        except ValueError:
            pass
    s = s.lstrip('0') or '0'
    return s


def emp_keys(code):
    raw = str(code or '').strip()
    n = norm_emp(code)
    keys = {n, raw}
    digits = ''.join(ch for ch in raw if ch.isdigit())
    if digits:
        keys.add(digits)
        keys.add(norm_emp(digits))
        if digits.isdigit():
            keys.add(digits.lstrip('0') or '0')
            keys.add(digits.zfill(4))
            keys.add(digits.zfill(5))
    if n.isdigit():
        keys.add(n.zfill(4))
        keys.add(n.zfill(5))
    return {k for k in keys if k}


def parse_level(value):
    if value is None or value == '' or value == 0 or value == '0':
        return None
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        return None


def parse_float(value):
    if value is None or value == '':
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def parse_date(value):
    if value is None or value == '' or value == 0:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%Y-%m-%d %H:%M:%S'):
        try:
            return datetime.strptime(text[:19], fmt).date()
        except ValueError:
            continue
    return None


def calc_gap(required, actual):
    if required is None or actual is None:
        return None
    return int(required) - int(actual)


def calc_priority(gap, actual):
    if actual is None or gap is None:
        return 'Pending'
    if gap >= 2:
        return 'Critical'
    if gap == 1:
        return 'Develop'
    return 'Meets/Exceeds'


def gap_tone(gap, actual):
    if actual is None or gap is None:
        return 'pending'
    if gap >= 2:
        return 'critical'
    if gap == 1:
        return 'develop'
    if gap < 0:
        return 'exceed'
    return 'pass'


def calc_system_readiness(complete, rating_confidence, critical_gaps, development_gaps):
    if not complete:
        return 'Assessment Pending'
    conf = (rating_confidence or '').strip()
    if conf in ('Low', 'No Rating'):
        return 'Rating Data Review'
    if (critical_gaps or 0) > 0:
        return 'Development Required'
    if (development_gaps or 0) > 0:
        return 'Nearly Ready'
    return 'Ready for Calibration'


def find_employee_for_user(user):
    if not user:
        return None
    cache = None
    try:
        from flask import g, has_request_context
        if has_request_context():
            cache = getattr(g, '_skill_emp_by_user', None)
            if cache is None:
                cache = {}
                g._skill_emp_by_user = cache
            if user.id in cache:
                return cache[user.id]
    except Exception:
        cache = None
    if user.id:
        linked = (
            SkillEmployee.query.options(joinedload(SkillEmployee.user))
            .filter_by(user_id=user.id).first()
        )
        if linked:
            if cache is not None:
                cache[user.id] = linked
            return linked
    # จับคู่ด้วยรหัสพนักงานเท่านั้น (ไม่เดาจากชื่อ) และไม่เขียน DB ระหว่าง GET —
    # การผูก user_id ทำตอนนำเข้า Excel ผ่าน link_employees_to_users() เท่านั้น
    keys = emp_keys(user.employee_id)
    found = None
    if keys:
        found = (
            SkillEmployee.query.options(joinedload(SkillEmployee.user))
            .filter(SkillEmployee.employee_code.in_(list(keys)))
            .filter(or_(SkillEmployee.user_id.is_(None), SkillEmployee.user_id == user.id))
            .first()
        )
    if cache is not None and user.id:
        cache[user.id] = found
    return found


def employee_by_code(code):
    keys = emp_keys(code)
    if not keys:
        return None
    return (
        SkillEmployee.query.options(joinedload(SkillEmployee.user))
        .filter(SkillEmployee.employee_code.in_(list(keys))).first()
    )


def _g_cache(key, factory):
    try:
        from flask import g, has_request_context
        if has_request_context():
            if hasattr(g, key):
                return getattr(g, key)
            value = factory()
            setattr(g, key, value)
            return value
    except Exception:
        pass
    return factory()


def data_ready():
    return _g_cache('_skill_data_ready', lambda: db.session.query(SkillEmployee.id).limit(1).first() is not None)


def employee_search_filters(search):
    """Match name/position/JD plus zero-padded employee codes (0949 == 949)."""
    from sqlalchemy import or_
    like = f'%{search}%'
    conds = [
        SkillEmployee.full_name.ilike(like),
        SkillEmployee.employee_code.ilike(like),
        SkillEmployee.position_title.ilike(like),
        SkillEmployee.jd_code.ilike(like),
        User.name.ilike(like),
        User.thai_name.ilike(like),
        User.department.ilike(like),
        User.job_title.ilike(like),
        User.employee_id.ilike(like),
    ]
    keys = emp_keys(search)
    if keys:
        conds.append(SkillEmployee.employee_code.in_(list(keys)))
        norms = {norm_emp(k) for k in keys}
        if norms:
            # also catch codes stored with different padding
            conds.append(SkillEmployee.employee_code.in_(list(norms)))
    return or_(*conds)


def list_cycles():
    """All cycles, active first then newest — cached per request."""
    return _g_cache(
        '_skill_cycle_list',
        lambda: SkillCycle.query.order_by(SkillCycle.is_active.desc(), SkillCycle.id.desc()).all(),
    )


def active_cycle():
    def _load():
        cycles = list_cycles()
        for c in cycles:
            if c.is_active:
                return c
        return cycles[0] if cycles else None
    return _g_cache('_skill_cycle', _load)


def employee_cycle_history(employee):
    """Per-cycle scores + competency comparison for one person."""
    cycles = _cycles_asc()
    if not employee or not cycles:
        return {'points': [], 'chart': {}, 'compare': []}
    rows = (
        SkillAssessment.query.filter(
            SkillAssessment.employee_id == employee.id,
            SkillAssessment.cycle_id.in_([c.id for c in cycles]),
        )
        .options(joinedload(SkillAssessment.competency))
        .all()
    )
    by_cycle = defaultdict(list)
    grid = defaultdict(dict)
    names = {}
    cats = {}
    for row in rows:
        by_cycle[row.cycle_id].append(row)
        if row.competency:
            names[row.competency_id] = row.competency.name
            cats[row.competency_id] = row.competency.category
            grid[row.competency_id][row.cycle_id] = {
                'actual': row.actual_level,
                'required': row.required_level,
                'gap': row.gap,
                'tone': gap_tone(row.gap, row.actual_level),
            }
    points = []
    for cycle in cycles:
        summary = _summarize_rows(by_cycle.get(cycle.id, []))
        points.append({
            'id': cycle.id,
            'code': cycle.code,
            'name': cycle.name,
            'status': cycle.status_key,
            'is_active': cycle.is_active,
            **summary,
        })
    compare = []
    for cid, name in sorted(names.items(), key=lambda kv: (cats.get(kv[0]) or '', kv[1])):
        cells = []
        prev = None
        for cycle in cycles:
            cell = grid.get(cid, {}).get(cycle.id) or {}
            actual = cell.get('actual')
            delta = None
            if actual is not None and prev is not None:
                delta = actual - prev
            if actual is not None:
                prev = actual
            cells.append({
                'cycle_id': cycle.id,
                'actual': actual,
                'required': cell.get('required'),
                'gap': cell.get('gap'),
                'tone': cell.get('tone') or 'pending',
                'delta': delta,
            })
        compare.append({
            'name': name,
            'category': cats.get(cid) or '',
            'cells': cells,
        })
    return {
        'points': points,
        'cycles': cycles,
        'chart': {
            'labels': [p['code'] for p in points],
            'names': [p['name'] for p in points],
            'achievement': [p['achievement'] for p in points],
            'pass': [p['pass'] for p in points],
            'develop': [p['develop'] for p in points],
            'critical': [p['critical'] for p in points],
            'avg_actual': [p['avg_actual'] for p in points],
            'avg_required': [p['avg_required'] for p in points],
        },
        'compare': compare,
        'has_history': len([p for p in points if p['assessed']]) > 1,
    }


def _cycles_asc():
    return _g_cache(
        '_skill_cycles_asc',
        lambda: sorted(list_cycles(), key=lambda c: c.id),
    )


def org_cycle_trends():
    cycles = _cycles_asc()
    if not cycles:
        return {'points': [], 'chart': {}, 'has_history': False}
    assessed_expr = case((SkillAssessment.actual_level.isnot(None), 1), else_=0)
    passed_expr = case((and_(SkillAssessment.actual_level.isnot(None), SkillAssessment.gap <= 0), 1), else_=0)
    crit_expr = case((SkillAssessment.gap >= 2, 1), else_=0)
    totals_by = {
        cid: (int(people or 0), int(assessed or 0), int(passed or 0), int(crit or 0))
        for cid, people, assessed, passed, crit in db.session.query(
            SkillAssessment.cycle_id,
            func.count(func.distinct(SkillAssessment.employee_id)),
            func.coalesce(func.sum(assessed_expr), 0),
            func.coalesce(func.sum(passed_expr), 0),
            func.coalesce(func.sum(crit_expr), 0),
        ).filter(SkillAssessment.cycle_id.in_([c.id for c in cycles]))
        .group_by(SkillAssessment.cycle_id)
        .all()
    }
    points = []
    for cycle in cycles:
        people, assessed, passed, crit = totals_by.get(cycle.id, (0, 0, 0, 0))
        points.append({
            'id': cycle.id,
            'code': cycle.code,
            'name': cycle.name,
            'people': people,
            'achievement': round(passed / assessed * 100) if assessed else 0,
            'critical': crit,
            'is_active': cycle.is_active,
        })
    return {
        'points': points,
        'chart': {
            'labels': [p['code'] for p in points],
            'names': [p['name'] for p in points],
            'people': [p['people'] for p in points],
            'achievement': [p['achievement'] for p in points],
            'critical': [p['critical'] for p in points],
        },
        'has_history': len(points) > 1,
    }


def can_view_employee(user, employee):
    """ผลประเมินเป็นข้อมูลส่วนตัว — เห็นได้เฉพาะของตัวเอง หรือผู้ดูแล Skill / superadmin"""
    if not user or not employee:
        return False
    if getattr(user, 'has_skill_access', False):
        return True
    mine = find_employee_for_user(user)
    return bool(mine and mine.id == employee.id)


def can_view_team(user):
    """รายชื่อ/ผลทั้งหน่วย — เปิดเฉพาะผู้ดูแล Skill Matrix (admin ที่ถูกให้สิทธิ์ หรือ superadmin)"""
    return bool(user and getattr(user, 'has_skill_access', False))


def link_employees_to_users():
    users = User.query.all()
    by_key = {}
    for u in users:
        for k in emp_keys(u.employee_id):
            by_key[k] = u
    updated = 0
    taken = {row[0] for row in SkillEmployee.query.with_entities(SkillEmployee.user_id).filter(SkillEmployee.user_id.isnot(None)).all()}
    for emp in SkillEmployee.query.filter(SkillEmployee.user_id.is_(None)).all():
        user = by_key.get(emp.employee_code) or next((by_key[k] for k in emp_keys(emp.employee_code) if k in by_key), None)
        if user and user.id not in taken:
            emp.user_id = user.id
            taken.add(user.id)
            updated += 1
    # ระบบหลักเป็นเจ้าของตัวตน — Excel ที่เพิ่งนำเข้าห้ามทับ ชื่อ / ตำแหน่ง / JL / แผนก ของคนที่ผูกบัญชีแล้ว
    from app.skill_service import sync_employee_from_user  # local: เลี่ยง circular import
    for emp in SkillEmployee.query.options(joinedload(SkillEmployee.user)).filter(SkillEmployee.user_id.isnot(None)).all():
        sync_employee_from_user(emp)
    db.session.flush()
    if updated:
        db.session.commit()
    return updated


def apply_assessment_math(row):
    row.gap = calc_gap(row.required_level, row.actual_level)
    row.priority = calc_priority(row.gap, row.actual_level)
    return row


def _summarize_rows(rows):
    total = len(rows)
    assessed = [r for r in rows if r.actual_level is not None]
    passed = [r for r in assessed if (r.gap or 0) <= 0]
    develop = [r for r in assessed if r.gap == 1]
    critical = [r for r in assessed if (r.gap or 0) >= 2]
    exceed = [r for r in assessed if (r.gap or 0) < 0]
    pending = [r for r in rows if r.actual_level is None]
    reqs = [r.required_level for r in assessed if r.required_level is not None]
    acts = [r.actual_level for r in assessed if r.actual_level is not None]
    by_cat = {}
    for cat in CATEGORY_ORDER:
        cat_rows = [r for r in rows if r.competency and r.competency.category == cat]
        cat_pass = [r for r in cat_rows if r.actual_level is not None and (r.gap or 0) <= 0]
        cat_gap = [r for r in cat_rows if r.actual_level is not None and (r.gap or 0) > 0]
        by_cat[cat] = {
            'total': len(cat_rows),
            'pass': len(cat_pass),
            'gap': len(cat_gap),
            'pct': round(len(cat_pass) / len(cat_rows) * 100) if cat_rows else 0,
        }
    return {
        'total': total,
        'assessed': len(assessed),
        'pass': len(passed),
        'develop': len(develop),
        'critical': len(critical),
        'exceed': len(exceed),
        'pending': len(pending),
        'achievement': round(len(passed) / len(assessed) * 100) if assessed else 0,
        'avg_required': round(sum(reqs) / len(reqs), 1) if reqs else 0,
        'avg_actual': round(sum(acts) / len(acts), 1) if acts else 0,
        'by_category': by_cat,
    }


def individual_dashboard(employee, cycle):
    rows = (
        SkillAssessment.query.filter_by(cycle_id=cycle.id, employee_id=employee.id)
        .options(joinedload(SkillAssessment.competency))
        .outerjoin(SkillCompetency)
        .order_by(SkillCompetency.category, SkillCompetency.name)
        .all()
    )
    idps = {
        i.competency_id: i
        for i in SkillIDP.query.filter_by(cycle_id=cycle.id, employee_id=employee.id).all()
    }
    promo = SkillPromotion.query.filter_by(cycle_id=cycle.id, employee_id=employee.id).first()
    items = []
    for row in rows:
        idp = idps.get(row.competency_id)
        items.append({
            'id': row.id,
            'category': row.competency.category if row.competency else '',
            'comp_type': row.competency.comp_type if row.competency else '',
            'name': row.competency.name if row.competency else '',
            'competency_id': row.competency_id,
            'behavior': row.expected_behavior or '',
            'required': row.required_level,
            'actual': row.actual_level,
            'gap': row.gap,
            'priority': row.priority,
            'priority_th': PRIORITY_TH.get(row.priority, row.priority or ''),
            'tone': gap_tone(row.gap, row.actual_level),
            'evidence': row.evidence_note or '',
            'evidence_index': row.evidence_index,
            'evidence_level': row.evidence_level,
            'action': (idp.action_text if idp else row.development_action) or '',
            'method': (idp.learning_method if idp else '') or '',
            'due': (idp.due_date if idp else row.due_date),
            'idp_status': (idp.status if idp else ''),
            'idp_id': idp.id if idp else None,
            'idp_owner': (idp.owner_name if idp else '') or '',
            'idp_follow_up': (idp.follow_up if idp else '') or '',
            'review_status': row.review_status or '',
            'assessor': row.assessor_name or '',
        })
    summary = _summarize_rows(rows)
    gaps = [i for i in items if i['tone'] in ('develop', 'critical')]
    gaps.sort(key=lambda x: (0 if x['tone'] == 'critical' else 1, -(x['gap'] or 0)))
    strengths = [i for i in items if i['tone'] in ('pass', 'exceed')]
    return {
        'employee': employee,
        'cycle': cycle,
        'rows': items,
        'summary': summary,
        'gaps': gaps,
        'strengths': strengths,
        'promotion': promo,
        'jd': SkillJD.query.filter_by(jd_code=employee.jd_code).first() if employee.jd_code else None,
        'open_idp': sum(1 for i in idps.values() if i.status == 'Open'),
        'chart': {
            'labels': [i['name'] for i in items],
            'required': [i['required'] or 0 for i in items],
            'actual': [i['actual'] if i['actual'] is not None else 0 for i in items],
            'colors': [HEAT_COLORS[i['tone']] for i in items],
        },
    }


def _filtered_emp_query(unit=None, department=None, jl=None, track=None):
    q = (
        SkillEmployee.query
        .outerjoin(User, SkillEmployee.user_id == User.id)
        .options(contains_eager(SkillEmployee.user))
        .filter(SkillEmployee.is_active.is_(True))
    )
    if unit:
        q = q.filter(SkillEmployee.unit_code == unit)
    if department:
        q = q.filter(or_(
            User.department == department,
            and_(SkillEmployee.user_id.is_(None), SkillEmployee.source_department == department),
            and_(
                or_(User.department.is_(None), User.department.in_(('', 'General'))),
                SkillEmployee.source_department == department,
            ),
        ))
    if jl:
        digits = ''.join(ch for ch in str(jl) if ch.isdigit())
        jl_conds = [
            SkillEmployee.jl_label == jl,
            SkillEmployee.jl_label == str(jl).replace('JL', 'JL-'),
            User.job_title.ilike(f'%{jl}%'),
        ]
        if digits:
            jl_conds.extend([
                SkillEmployee.jl_number == int(digits),
                User.job_title.ilike(f'%JL-{digits}%'),
                User.job_title.ilike(f'%JL {digits}%'),
                User.job_title.ilike(f'%PC-{digits}%'),
            ])
        q = q.filter(or_(*jl_conds))
    if track:
        q = q.filter(SkillEmployee.track == track)
    return q


def _live_jl_key(excel_jl, job_title):
    n = _jl_from_job_title(job_title)
    return f'JL{n}' if n else (excel_jl or '—')


def report_group_employees(kind, key, unit=None, department=None, jl=None, track=None):
    """People behind a headcount cell on the management report."""
    q = _filtered_emp_query(unit, department, jl, track)
    key = (key or '—').strip() or '—'
    if kind == 'unit':
        if key in ('—', '-', '_blank'):
            q = q.filter(or_(SkillEmployee.unit_code.is_(None), SkillEmployee.unit_code == ''))
        else:
            q = q.filter(SkillEmployee.unit_code == key)
        return q.order_by(SkillEmployee.unit_code, SkillEmployee.jl_number, SkillEmployee.full_name).all()
    rows = q.order_by(SkillEmployee.unit_code, SkillEmployee.jl_number, SkillEmployee.full_name).all()
    if kind != 'jl':
        return rows
    want = '—' if key in ('-', '_blank') else key
    matched = []
    for emp in rows:
        title = emp.user.job_title if emp.user else None
        if _live_jl_key(emp.jl_label, title) == want:
            matched.append(emp)
    return matched


def _jl_from_job_title(job_title):
    if not job_title:
        return None
    m = re.search(r'(?:jl|pc)\s*-?\s*(\d+)', str(job_title), re.I)
    return int(m.group(1)) if m else None


def _live_jl_series(summary_by, unit=None, department=None, jl=None, track=None):
    q = (
        db.session.query(
            SkillEmployee.id,
            SkillEmployee.jl_label,
            User.job_title,
        )
        .outerjoin(User, SkillEmployee.user_id == User.id)
        .filter(SkillEmployee.is_active.is_(True))
    )
    if unit:
        q = q.filter(SkillEmployee.unit_code == unit)
    if department:
        q = q.filter(or_(
            User.department == department,
            and_(SkillEmployee.user_id.is_(None), SkillEmployee.source_department == department),
        ))
    if jl:
        digits = ''.join(ch for ch in str(jl) if ch.isdigit())
        jl_conds = [
            User.job_title.ilike(f'%{jl}%'),
            SkillEmployee.jl_label == jl,
            SkillEmployee.jl_label == str(jl).replace('JL', 'JL-'),
        ]
        if digits:
            jl_conds.extend([
                SkillEmployee.jl_number == int(digits),
                User.job_title.ilike(f'%JL-{digits}%'),
                User.job_title.ilike(f'%PC-{digits}%'),
            ])
        q = q.filter(or_(*jl_conds))
    if track:
        q = q.filter(SkillEmployee.track == track)
    acc = defaultdict(lambda: {'people': 0, 'passed': 0, 'assessed': 0, 'critical': 0})
    for eid, excel_jl, job_title in q.all():
        n = _jl_from_job_title(job_title)
        key = f'JL{n}' if n else (excel_jl or '—')
        acc[key]['people'] += 1
        stats = summary_by.get(eid)
        if stats:
            acc[key]['assessed'] += stats['assessed']
            acc[key]['passed'] += stats['pass']
            acc[key]['critical'] += stats['critical']
    items = []
    for key, row in acc.items():
        items.append({
            'key': key,
            'people': row['people'],
            'achievement': round(row['passed'] / row['assessed'] * 100) if row['assessed'] else 0,
            'critical': row['critical'],
        })
    items.sort(key=lambda x: (len(str(x['key'])), str(x['key'])))
    return items


def _apply_emp_scope(query, emp_col, id_query):
    if id_query is not None:
        return query.filter(emp_col.in_(id_query))
    return query


def org_dashboard(cycle, unit=None, department=None, jl=None, track=None, include_people=False, light=False):
    """Organization KPIs via SQL aggregates — does not load 4k+ assessment rows.

    light=True: หน้าทีม — คืนแค่ KPI + รายชื่อ ไม่คำนวณกราฟ/insight/at-risk (ตัด query ไปราวครึ่ง)
    """
    emp_q = _filtered_emp_query(unit, department, jl, track)
    people = emp_q.count()
    id_query = None
    if any((unit, department, jl, track)):
        id_query = emp_q.with_entities(SkillEmployee.id)

    assessed_expr = case((SkillAssessment.actual_level.isnot(None), 1), else_=0)
    passed_expr = case((and_(SkillAssessment.actual_level.isnot(None), (SkillAssessment.gap <= 0)), 1), else_=0)
    crit_expr = case((SkillAssessment.gap >= 2, 1), else_=0)
    dev_expr = case((SkillAssessment.gap == 1, 1), else_=0)
    gap_item_expr = case(
        (and_(SkillAssessment.actual_level.isnot(None), SkillAssessment.gap > 0), 1),
        else_=0,
    )

    gap_totals = _apply_emp_scope(
        db.session.query(
            func.coalesce(func.sum(crit_expr), 0),
            func.coalesce(func.sum(dev_expr), 0),
        ).filter(SkillAssessment.cycle_id == cycle.id),
        SkillAssessment.employee_id,
        id_query,
    ).first()
    critical_items = int(gap_totals[0] or 0)
    develop_items = int(gap_totals[1] or 0)

    per_emp = _apply_emp_scope(
        db.session.query(
            SkillAssessment.employee_id,
            func.count(SkillAssessment.id),
            func.coalesce(func.sum(assessed_expr), 0),
            func.coalesce(func.sum(passed_expr), 0),
            func.coalesce(func.sum(crit_expr), 0),
            func.coalesce(func.sum(dev_expr), 0),
        ).filter(SkillAssessment.cycle_id == cycle.id).group_by(SkillAssessment.employee_id),
        SkillAssessment.employee_id,
        id_query,
    ).all()

    summary_by = {}
    assessed_people = 0
    complete_people = 0
    ach_sum = 0
    for eid, total, assessed, passed, crit, dev in per_emp:
        total = int(total or 0)
        assessed = int(assessed or 0)
        passed = int(passed or 0)
        crit = int(crit or 0)
        dev = int(dev or 0)
        ach = round(passed / assessed * 100) if assessed else 0
        summary_by[eid] = {
            'total': total, 'assessed': assessed, 'pass': passed,
            'develop': dev, 'critical': crit, 'achievement': ach,
        }
        if assessed:
            assessed_people += 1
            ach_sum += ach
        if total and assessed == total:
            complete_people += 1
    avg_ach = round(ach_sum / assessed_people) if assessed_people else 0

    open_idp_q = SkillIDP.query.filter_by(cycle_id=cycle.id, status='Open')
    if id_query is not None:
        open_idp_q = open_idp_q.filter(SkillIDP.employee_id.in_(id_query))
    open_idp = open_idp_q.count()

    def load_recs(emp_ids, limit):
        ids = [i for i in emp_ids if i][:limit]
        if not ids:
            return []
        emps = {
            e.id: e for e in SkillEmployee.query.options(joinedload(SkillEmployee.user))
            .filter(SkillEmployee.id.in_(ids)).all()
        }
        promos = {
            p.employee_id: p
            for p in SkillPromotion.query.filter(
                SkillPromotion.cycle_id == cycle.id,
                SkillPromotion.employee_id.in_(ids),
            ).all()
        }
        recs = []
        for eid in ids:
            emp = emps.get(eid)
            if not emp:
                continue
            promo = promos.get(eid)
            recs.append({
                'employee': emp,
                'summary': summary_by.get(eid, {
                    'total': 0, 'assessed': 0, 'pass': 0,
                    'develop': 0, 'critical': 0, 'achievement': 0,
                }),
                'promotion': promo,
                'readiness': promo.system_readiness if promo else 'Assessment Pending',
                'talent': promo.talent_indicator if promo else '',
            })
        return recs

    people_rows = []
    if include_people:
        top_ids = [
            eid for eid, _s in sorted(
                summary_by.items(),
                key=lambda kv: (kv[1]['critical'], kv[1]['develop']),
                reverse=True,
            )[:80]
        ]
        if len(top_ids) < 80:
            extra = [
                row[0] for row in emp_q.with_entities(SkillEmployee.id)
                .order_by(SkillEmployee.full_name)
                .limit(80)
                .all()
                if row[0] not in top_ids
            ]
            top_ids = (top_ids + extra)[:80]
        people_rows = load_recs(top_ids, 80)

    coverage_pct = round(complete_people / people * 100) if people else 0
    if light:
        return {
            'cycle': cycle,
            'people': people,
            'assessed_people': assessed_people,
            'complete_people': complete_people,
            'avg_achievement': avg_ach,
            'open_idp': open_idp,
            'critical_items': critical_items,
            'develop_items': develop_items,
            'people_rows': people_rows,
            'filters': org_filters(),
            'coverage_pct': coverage_pct,
            'pending_people': max(people - assessed_people, 0),
            'critical_people': sum(1 for s in summary_by.values() if s['critical'] > 0),
        }

    readiness_map = dict(_apply_emp_scope(
        db.session.query(SkillPromotion.system_readiness, func.count(SkillPromotion.id))
        .filter(SkillPromotion.cycle_id == cycle.id)
        .group_by(SkillPromotion.system_readiness),
        SkillPromotion.employee_id,
        id_query,
    ).all())
    talent_rows = _apply_emp_scope(
        db.session.query(SkillPromotion.talent_indicator, func.count(SkillPromotion.id))
        .filter(SkillPromotion.cycle_id == cycle.id)
        .group_by(SkillPromotion.talent_indicator),
        SkillPromotion.employee_id,
        id_query,
    ).all()
    pri_map = dict(_apply_emp_scope(
        db.session.query(SkillAssessment.priority, func.count(SkillAssessment.id))
        .filter(SkillAssessment.cycle_id == cycle.id)
        .group_by(SkillAssessment.priority),
        SkillAssessment.employee_id,
        id_query,
    ).all())
    cat_rows = {
        cat: (int(total), int(gaps))
        for cat, total, gaps in _apply_emp_scope(
            db.session.query(
                SkillCompetency.category,
                func.count(SkillAssessment.id),
                func.coalesce(func.sum(gap_item_expr), 0),
            )
            .join(SkillCompetency, SkillCompetency.id == SkillAssessment.competency_id)
            .filter(SkillAssessment.cycle_id == cycle.id)
            .group_by(SkillCompetency.category),
            SkillAssessment.employee_id,
            id_query,
        ).all()
    }
    top_gap_skills = (
        _apply_emp_scope(
            db.session.query(SkillCompetency.name, func.count(SkillAssessment.id))
            .join(SkillCompetency, SkillCompetency.id == SkillAssessment.competency_id)
            .filter(
                SkillAssessment.cycle_id == cycle.id,
                SkillAssessment.actual_level.isnot(None),
                SkillAssessment.gap > 0,
            ),
            SkillAssessment.employee_id,
            id_query,
        )
        .group_by(SkillCompetency.name)
        .order_by(func.count(SkillAssessment.id).desc())
        .limit(12)
        .all()
    )

    def grouped_emp(col):
        rows = (
            emp_q.with_entities(col, func.count(SkillEmployee.id))
            .group_by(col)
            .all()
        )
        return sorted(((k or '—', c) for k, c in rows), key=lambda x: (-x[1], str(x[0])))

    risk_ids = [
        eid for eid, summary in sorted(
            summary_by.items(),
            key=lambda kv: (kv[1]['critical'], kv[1]['develop']),
            reverse=True,
        ) if summary['critical'] > 0
    ][:20]
    ready_ids = [
        row[0] for row in _apply_emp_scope(
            db.session.query(SkillPromotion.employee_id).filter(
                SkillPromotion.cycle_id == cycle.id,
                SkillPromotion.system_readiness == 'Ready for Calibration',
            ),
            SkillPromotion.employee_id,
            id_query,
        ).limit(20).all()
    ]

    def _emp_assess_group(col):
        q = (
            db.session.query(
                col,
                func.count(func.distinct(SkillAssessment.employee_id)),
                func.coalesce(func.sum(passed_expr), 0),
                func.coalesce(func.sum(assessed_expr), 0),
                func.coalesce(func.sum(crit_expr), 0),
            )
        .select_from(SkillEmployee)
        .outerjoin(User, SkillEmployee.user_id == User.id)
        .join(SkillAssessment, and_(
            SkillAssessment.employee_id == SkillEmployee.id,
            SkillAssessment.cycle_id == cycle.id,
        ))
        .filter(SkillEmployee.is_active.is_(True))
        .group_by(col)
        )
        if unit:
            q = q.filter(SkillEmployee.unit_code == unit)
        if department:
            q = q.filter(or_(
                User.department == department,
                and_(SkillEmployee.user_id.is_(None), SkillEmployee.source_department == department),
                and_(
                    or_(User.department.is_(None), User.department.in_(('', 'General'))),
                    SkillEmployee.source_department == department,
                ),
            ))
        if jl:
            digits = ''.join(ch for ch in str(jl) if ch.isdigit())
            jl_conds = [
                SkillEmployee.jl_label == jl,
                SkillEmployee.jl_label == str(jl).replace('JL', 'JL-'),
                User.job_title.ilike(f'%{jl}%'),
            ]
            if digits:
                jl_conds.extend([
                    SkillEmployee.jl_number == int(digits),
                    User.job_title.ilike(f'%JL-{digits}%'),
                    User.job_title.ilike(f'%PC-{digits}%'),
                ])
            q = q.filter(or_(*jl_conds))
        if track:
            q = q.filter(SkillEmployee.track == track)
        return q.all()

    def _series(rows, sort='people'):
        items = []
        for label, headcount, passed, assessed, crit in rows:
            assessed = int(assessed or 0)
            items.append({
                'key': label or '—',
                'people': int(headcount or 0),
                'achievement': round(int(passed or 0) / assessed * 100) if assessed else 0,
                'critical': int(crit or 0),
            })
        if sort == 'jl':
            items.sort(key=lambda x: (len(str(x['key'])), str(x['key'])))
        elif sort == 'critical':
            items.sort(key=lambda x: (-x['critical'], -x['people']))
        else:
            items.sort(key=lambda x: (-x['people'], str(x['key'])))
        return items

    by_jl = _series(_emp_assess_group(SkillEmployee.jl_label), sort='jl')
    by_jl = _live_jl_series(summary_by, unit, department, jl, track) or by_jl
    live_dept_col = func.coalesce(
        func.nullif(User.department, 'General'),
        SkillEmployee.source_department,
        SkillEmployee.unit_code,
    )
    by_unit = _series(_emp_assess_group(live_dept_col), sort='people')[:8]
    by_track = _series(_emp_assess_group(SkillEmployee.track), sort='people')
    idp_status_map = dict(_apply_emp_scope(
        db.session.query(SkillIDP.status, func.count(SkillIDP.id))
        .filter(SkillIDP.cycle_id == cycle.id)
        .group_by(SkillIDP.status),
        SkillIDP.employee_id,
        id_query,
    ).all())
    pending_people = max(people - assessed_people, 0)
    ready_count = int(readiness_map.get('Ready for Calibration') or 0)
    critical_people = sum(1 for s in summary_by.values() if s['critical'] > 0)
    top_skill = top_gap_skills[0][0] if top_gap_skills else ''
    worst_cat = max(cat_rows.items(), key=lambda kv: kv[1][1] / kv[1][0] if kv[1][0] else 0)[0] if cat_rows else ''
    insights = []
    insights.append({
        'tone': 'pass' if coverage_pct >= 85 else 'develop',
        'title': f'ประเมินครบ {coverage_pct}%',
        'text': f'{complete_people} จาก {people} คนปิดผลประเมินครบทุกสมรรถนะ',
    })
    insights.append({
        'tone': 'pass' if ready_count else 'pending',
        'title': f'{ready_count} คนพร้อมสอบเทียบ',
        'text': 'Ready for Calibration — พร้อมเข้าที่ประชุม Calibration',
    })
    insights.append({
        'tone': 'critical' if critical_items else 'pass',
        'title': f'{critical_people} คนมี Critical Gap',
        'text': (f'ช่องว่างสูงสุดที่ {top_skill}' if top_skill else f'{critical_items} รายการวิกฤตทั้งองค์กร'),
    })
    insights.append({
        'tone': 'develop' if open_idp else 'pass',
        'title': f'{open_idp} IDP ยังเปิดอยู่',
        'text': (f'กลุ่มที่ควรเร่งคือ {worst_cat}' if worst_cat else 'แผนพัฒนารายบุคคลที่ยังไม่ปิด'),
    })

    def _short(name, n=26):
        text = str(name or '')
        return text if len(text) <= n else text[:n - 1] + '…'

    def _wrap_label(text, width=12, max_lines=2):
        s = ' '.join(str(text or '—').split())
        if not s:
            return '—'
        if len(s) <= width:
            return s
        for token in ('และ', 'ของ', ' '):
            idx = s.find(token)
            if 3 <= idx <= 14:
                left, right = s[:idx].strip(), s[idx:].strip()
                if len(right) > 12:
                    right = right[:11] + '…'
                return [left, right]
        rest = s[10:]
        if len(rest) <= 2:
            return s
        if len(rest) > 12:
            rest = rest[:11] + '…'
        return [s[:10], rest]

    def _dept_thai_names(live_keys):
        """One grouped query: most common Excel (Thai) department name per live department key."""
        keys = [k for k in live_keys if k and k != '—']
        if not keys:
            return {}
        rows = (
            db.session.query(live_dept_col, SkillEmployee.source_department, func.count(SkillEmployee.id))
            .outerjoin(User, SkillEmployee.user_id == User.id)
            .filter(
                SkillEmployee.is_active.is_(True),
                SkillEmployee.source_department.isnot(None),
                SkillEmployee.source_department != '',
                live_dept_col.in_(keys),
            )
            .group_by(live_dept_col, SkillEmployee.source_department)
            .all()
        )
        best, best_n = {}, {}
        for live_key, thai, n in rows:
            if thai and n > best_n.get(live_key, 0):
                best_n[live_key] = n
                best[live_key] = thai
        return best

    READINESS_COLORS = {
        'Ready for Calibration': '#059669',
        'Nearly Ready': '#84cc16',
        'Development Required': '#d97706',
        'Rating Data Review': '#f59e0b',
        'Assessment Pending': '#94a3b8',
    }
    PRIORITY_COLORS = {
        'Critical': '#dc2626',
        'Develop': '#d97706',
        'Pending': '#ca8a04',
        'Meets/Exceeds': '#059669',
    }
    CAT_COLORS = {
        'Core': '#0f766e',
        'Leadership': '#6366f1',
        'Professional/Specialist': '#0284c7',
        'Functional': '#d97706',
    }
    thai_by_key = _dept_thai_names([x['key'] for x in by_unit])
    unit_thai = [thai_by_key.get(x['key'], x['key']) for x in by_unit]
    thai_dupes = Counter(unit_thai)
    unit_thai = [
        name if thai_dupes[name] == 1 else f'{name} ({row["key"]})'
        for name, row in zip(unit_thai, by_unit)
    ]
    charts = {
        'readiness': {
            'labels': [x['label'] for x in [
                {'key': k, 'label': READINESS_TH.get(k, k), 'count': int(readiness_map.get(k) or 0)}
                for k in READINESS_ORDER
            ]],
            'values': [int(readiness_map.get(k) or 0) for k in READINESS_ORDER],
            'colors': [READINESS_COLORS[k] for k in READINESS_ORDER],
        },
        'priority': {
            'labels': [PRIORITY_TH.get(k, k) for k in PRIORITY_ORDER],
            'values': [int(pri_map.get(k) or 0) for k in PRIORITY_ORDER],
            'colors': [PRIORITY_COLORS[k] for k in PRIORITY_ORDER],
        },
        'category': {
            'labels': [k for k in CATEGORY_ORDER if k in cat_rows],
            'totals': [cat_rows[k][0] for k in CATEGORY_ORDER if k in cat_rows],
            'gaps': [cat_rows[k][1] for k in CATEGORY_ORDER if k in cat_rows],
            'colors': [CAT_COLORS.get(k, '#0f766e') for k in CATEGORY_ORDER if k in cat_rows],
        },
        'topGaps': {
            'labels': [_short(name) for name, _c in top_gap_skills[:8]],
            'values': [int(c) for _name, c in top_gap_skills[:8]],
        },
        'byJl': {
            'labels': [x['key'] for x in by_jl],
            'achievement': [x['achievement'] for x in by_jl],
            'people': [x['people'] for x in by_jl],
        },
        'byUnit': {
            'labels': [_wrap_label(n) for n in unit_thai],
            'fullLabels': unit_thai,
            'achievement': [x['achievement'] for x in by_unit],
            'critical': [x['critical'] for x in by_unit],
        },
        'talent': {
            'labels': [k or '—' for k, _c in talent_rows],
            'values': [int(c) for _k, c in talent_rows],
        },
        'idp': {
            'labels': [STATUS_TH.get(k, k) for k in ('Open', 'In Progress', 'Closed')],
            'values': [int(idp_status_map.get(k) or 0) for k in ('Open', 'In Progress', 'Closed')],
            'colors': ['#d97706', '#0284c7', '#059669'],
        },
        'coverage': {
            'complete': complete_people,
            'pending': max(people - complete_people, 0),
        },
    }

    return {
        'cycle': cycle,
        'people': people,
        'assessed_people': assessed_people,
        'complete_people': complete_people,
        'avg_achievement': avg_ach,
        'open_idp': open_idp,
        'critical_items': critical_items,
        'develop_items': develop_items,
        'readiness': [
            {'key': k, 'label': READINESS_TH.get(k, k), 'count': int(readiness_map.get(k) or 0)}
            for k in READINESS_ORDER
        ],
        'talent': [{'key': k or '—', 'count': c} for k, c in sorted(talent_rows, key=lambda x: -x[1])],
        'units': grouped_emp(SkillEmployee.unit_code),
        'departments': grouped_emp(func.coalesce(func.nullif(User.department, 'General'), SkillEmployee.source_department)),
        'jls': [(x['key'], x['people']) for x in by_jl],
        'tracks': grouped_emp(SkillEmployee.track),
        'priority': [
            {'key': k, 'label': PRIORITY_TH.get(k, k), 'count': int(pri_map.get(k) or 0)}
            for k in PRIORITY_ORDER
        ],
        'category_gaps': [
            {
                'key': k,
                'total': cat_rows[k][0],
                'gaps': cat_rows[k][1],
                'pct': round(cat_rows[k][1] / cat_rows[k][0] * 100) if cat_rows[k][0] else 0,
            }
            for k in CATEGORY_ORDER if k in cat_rows
        ],
        'top_gap_skills': top_gap_skills,
        'at_risk': load_recs(risk_ids, 20),
        'ready': load_recs(ready_ids, 20),
        'people_rows': people_rows,
        'filters': org_filters(),
        'by_jl': by_jl,
        'by_unit': by_unit,
        'by_track': by_track,
        'idp_status': [
            {'key': k, 'label': STATUS_TH.get(k, k), 'count': int(idp_status_map.get(k) or 0)}
            for k in ('Open', 'In Progress', 'Closed')
        ],
        'coverage_pct': coverage_pct,
        'pending_people': pending_people,
        'ready_count': ready_count,
        'critical_people': critical_people,
        'insights': insights,
        'charts': charts,
    }


def unit_display_map():
    """Unit code + English name from org map + Thai name from employee snapshot."""
    def _load():
        org = {
            o.code: (o.name or '').strip()
            for o in SkillOrgCode.query.filter_by(kind='Unit Code').all()
            if o.code
        }
        rows = (
            db.session.query(
                SkillEmployee.unit_code,
                SkillEmployee.source_department,
                func.count(SkillEmployee.id),
            )
            .filter(
                SkillEmployee.is_active.is_(True),
                SkillEmployee.unit_code.isnot(None),
                SkillEmployee.unit_code != '',
            )
            .group_by(SkillEmployee.unit_code, SkillEmployee.source_department)
            .all()
        )
        best_th, best_n = {}, {}
        codes = set(org)
        for code, thai, n in rows:
            if not code:
                continue
            codes.add(code)
            thai = (thai or '').strip()
            if thai and n > best_n.get(code, 0):
                best_n[code] = n
                best_th[code] = thai
        out = {}
        for code in codes:
            en = org.get(code) or ''
            th = best_th.get(code) or ''
            label = code
            if th:
                label = f'{code} · {th}'
            elif en:
                label = f'{code} · {en}'
            out[code] = {'code': code, 'en': en, 'th': th, 'label': label}
        return out
    return _g_cache('_skill_unit_labels', _load)


def org_filters():
    def _load():
        def distinct_col(col, key=None):
            rows = (
                db.session.query(col)
                .filter(SkillEmployee.is_active.is_(True), col.isnot(None), col != '')
                .distinct()
                .all()
            )
            values = [row[0] for row in rows if row[0]]
            return sorted(values, key=key) if key else sorted(values)
        user_depts = [
            row[0] for row in db.session.query(User.department)
            .join(SkillEmployee, SkillEmployee.user_id == User.id)
            .filter(
                SkillEmployee.is_active.is_(True),
                User.department.isnot(None),
                User.department != '',
                User.department != 'General',
            )
            .distinct()
            .all()
            if row[0]
        ]
        excel_depts = distinct_col(SkillEmployee.source_department)
        depts = sorted(set(user_depts) | set(excel_depts))
        jls = set(distinct_col(SkillEmployee.jl_label, key=lambda x: (len(x), x)))
        for title, in db.session.query(User.job_title).join(
            SkillEmployee, SkillEmployee.user_id == User.id
        ).filter(SkillEmployee.is_active.is_(True), User.job_title.isnot(None)).distinct():
            n = _jl_from_job_title(title)
            if n:
                jls.add(f'JL{n}')
        return {
            'units': distinct_col(SkillEmployee.unit_code),
            'unit_labels': unit_display_map(),
            'departments': depts,
            'jls': sorted(jls, key=lambda x: (len(str(x)), str(x))),
            'tracks': distinct_col(SkillEmployee.track),
        }
    return _g_cache('_skill_org_filters', _load)


def _comp_short(name):
    text = (name or '').strip()
    if '(' in text and text.endswith(')'):
        inner = text[text.rfind('(') + 1:-1].strip()
        if inner:
            return inner
    return text[:22]


def _tone_rank(tone):
    return {
        'critical': 0,
        'develop': 1,
        'pending': 2,
        'empty': 3,
        'pass': 4,
        'exceed': 4,
    }.get(tone or 'empty', 5)


def heatmap_payload(cycle, employees, category=None):
    """Lean heat grid for a page of employees already filtered / paginated."""
    emp_ids = [e.id for e in employees]
    grid = {}
    used_ids = set()
    if emp_ids and cycle and getattr(cycle, 'id', None):
        rows = (
            db.session.query(
                SkillAssessment.employee_id,
                SkillAssessment.competency_id,
                SkillAssessment.required_level,
                SkillAssessment.actual_level,
                SkillAssessment.gap,
            )
            .filter(
                SkillAssessment.cycle_id == cycle.id,
                SkillAssessment.employee_id.in_(emp_ids),
            )
            .all()
        )
        for eid, cid, required, actual, gap in rows:
            if not cid:
                continue
            used_ids.add(cid)
            grid[(eid, cid)] = (required, actual, gap)

    comps = []
    if used_ids:
        comps = (
            SkillCompetency.query
            .filter(SkillCompetency.id.in_(list(used_ids)))
            .order_by(SkillCompetency.category, SkillCompetency.name)
            .all()
        )

    want = (category or '').strip()
    coreish = [c for c in comps if c.category in ('Core', 'Leadership', 'Professional/Specialist')]
    functional = [c for c in comps if c.category == 'Functional']
    gap_count = Counter()
    if functional:
        for (_eid, cid), (_req, _act, gap) in grid.items():
            if gap and gap > 0:
                gap_count[cid] += 1
        functional.sort(key=lambda c: (-gap_count.get(c.id, 0), c.name))

    if want == 'Functional':
        columns = functional[:36]
    elif want in ('Core', 'Leadership', 'Professional/Specialist'):
        columns = [c for c in coreish if c.category == want]
    else:
        columns = coreish + functional[:12]

    col_meta = [{
        'id': c.id,
        'name': c.name,
        'short': _comp_short(c.name),
        'category': c.category or 'Functional',
    } for c in columns]

    groups = []
    for cat in CATEGORY_ORDER:
        count = sum(1 for c in col_meta if c['category'] == cat)
        if count:
            groups.append({'category': cat, 'count': count})

    people = []
    stats = Counter()
    ach_sum = 0
    ach_n = 0
    for e in employees:
        cells = []
        worst = 'empty'
        assessed = 0
        passed = 0
        for c in col_meta:
            rec = grid.get((e.id, c['id']))
            if rec is None:
                required = actual = gap = None
                tone = 'empty'
            else:
                required, actual, gap = rec
                tone = gap_tone(gap, actual)
            cells.append({
                'required': required,
                'actual': actual,
                'gap': gap,
                'tone': tone,
                'category': c['category'],
                'name': c['name'],
            })
            stats[tone] += 1
            if _tone_rank(tone) < _tone_rank(worst):
                worst = tone
            if actual is not None:
                assessed += 1
                if (gap or 0) <= 0:
                    passed += 1
        pct = round(passed / assessed * 100) if assessed else None
        if pct is not None:
            ach_sum += pct
            ach_n += 1
        people.append({
            'employee': e,
            'cells': cells,
            'achievement': pct,
            'assessed': assessed,
            'pass': passed,
            'worst': worst,
            'tones': ' '.join(sorted({c['tone'] for c in cells})),
        })

    return {
        'employees': people,
        'columns': col_meta,
        'groups': groups,
        'stats': {
            'people': len(employees),
            'columns': len(col_meta),
            'pass': stats['pass'],
            'exceed': stats['exceed'],
            'ok': stats['pass'] + stats['exceed'],
            'develop': stats['develop'],
            'critical': stats['critical'],
            'pending': stats['pending'],
            'empty': stats['empty'],
            'assessed': stats['pass'] + stats['exceed'] + stats['develop'] + stats['critical'] + stats['pending'],
            'achievement': round(ach_sum / ach_n) if ach_n else 0,
        },
        'category': want,
    }


def jd_matrix_payload(jd):
    reqs = (
        SkillJDRequirement.query.filter_by(jd_id=jd.id)
        .join(SkillCompetency)
        .order_by(SkillCompetency.category, SkillCompetency.name)
        .all()
    )
    grouped = defaultdict(list)
    for r in reqs:
        grouped[r.competency.category].append(r)
    return grouped


def strength_text(summary, by_cat):
    parts = [f"ผ่านมาตรฐาน {summary['pass']}/{summary['total']} สมรรถนะ ({summary['achievement']}%)"]
    cat_bits = [f"{k} {v['pass']}/{v['total']}" for k, v in by_cat.items() if v['total']]
    if cat_bits:
        parts.append('ผลรายกลุ่ม: ' + ' • '.join(cat_bits))
    return ' | '.join(parts)


def development_text(gaps):
    if not gaps:
        return 'ไม่มีช่องว่างที่ต้องพัฒนาในรอบนี้'
    bits = [f"{g['name']} (Gap {g['gap']})" for g in gaps[:6]]
    return f"พบ Gap {len(gaps)} รายการ → " + ' • '.join(bits)


def recommendation_text(summary, promo):
    if summary['critical']:
        return 'พบ Critical Gap ควรเร่งจัดทำแผน IDP และติดตามรายเดือนก่อนพิจารณาเลื่อนตำแหน่ง'
    if summary['develop']:
        return 'ผลการประเมินโดยรวมพัฒนาได้ด้วย Coaching และมอบหมายงาน ควรดำเนินการตามแผน IDP และติดตามผลรายไตรมาส'
    if promo and promo.system_readiness == 'Ready for Calibration':
        return 'ผ่านมาตรฐานครบถ้วน พร้อมเข้าสู่กระบวนการสอบเทียบ / Calibration'
    return 'ควรรอผลการประเมินให้ครบถ้วนก่อนสรุปความพร้อม'


def employee_briefing(dash):
    """ข้อความสั้น ๆ สำหรับหน้าพนักงาน — ไม่คำนวณคะแนนใหม่ ใช้ผลที่นำเข้าแล้วเท่านั้น"""
    if not dash:
        return None
    summary = dash['summary']
    promo = dash.get('promotion')
    gaps = list(dash.get('gaps') or [])
    strengths = list(dash.get('strengths') or [])
    strengths.sort(key=lambda x: (0 if x.get('tone') == 'exceed' else 1, -(x.get('actual') or 0)))
    due = [g for g in gaps if g.get('due')]
    due.sort(key=lambda x: x['due'])
    key = promo.system_readiness if promo else None
    # key จากไฟล์ Excel อาจเป็นข้อความอิสระที่ไม่อยู่ในตาราง → ต้องมี fallback ไม่ให้เทมเพลตพัง
    explain = (READINESS_EXPLAIN.get(key) if key else None) or (
        {
            'why': f'ระบบบันทึกความพร้อมเป็น "{key}" ซึ่งยังไม่มีคำอธิบายในระบบ',
            'next': 'สอบถาม HR เพื่อยืนยันเกณฑ์ และดูผลสมรรถนะ/แผน IDP ของรอบนี้ควบคู่ไป',
        } if key else {
            'why': 'รอบนี้ยังไม่มีแถวความพร้อมเลื่อนตำแหน่ง',
            'next': 'ดูผลสมรรถนะและแผน IDP ของรอบนี้ก่อน',
        }
    )
    return {
        'recommend': recommendation_text(summary, promo),
        'focus': gaps[:3],
        'strengths': strengths[:3],
        'due': due[:3],
        'readiness_key': key,
        'explain': explain,
    }
