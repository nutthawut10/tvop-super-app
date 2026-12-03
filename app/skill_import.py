"""Import TVOP Skill Matrix + JD workbooks into the live database.

Excel name / department / JL / position are snapshot columns on skill_employees
for comparison only. Super App `users` remains the identity source of truth —
this import must never overwrite User.name, thai_name, department, or job_title.
"""
from __future__ import annotations

import os
import re
from datetime import datetime
from pathlib import Path

import openpyxl
from sqlalchemy import func

from app import db
from app.models import (
    SkillAssessment, SkillCompetency, SkillCycle, SkillEmployee, SkillIDP,
    SkillJD, SkillJDRequirement, SkillOrgCode, SkillPromotion, User,
)
from app.skill_logic import (
    apply_assessment_math, calc_system_readiness, emp_keys, link_employees_to_users,
    norm_emp, parse_date, parse_float, parse_level,
)

CORE_MATRIX_COMPS = [
    ('Analytical Thinking (การคิดวิเคราะห์)', 'Core', 'Core'),
    ('Creativity and Innovation (ความคิดสร้างสรรค์และนวัตกรรม)', 'Core', 'Core'),
    ('Reliability and Trust (ความน่าเชื่อถือและความไว้วางใจ)', 'Core', 'Core'),
    ('High-quality Focus (การมุ่งเน้นคุณภาพสูง)', 'Core', 'Core'),
    ('Vision and Strategic Planning (วิสัยทัศน์และการวางแผนเชิงกลยุทธ์)', 'Leadership', 'Leadership'),
    ('Decision Making (การตัดสินใจ)', 'Leadership', 'Leadership'),
    ('Coaching and Mentoring (การโค้ชและให้คำปรึกษา)', 'Leadership', 'Leadership'),
    ('Change Leadership (การนำการเปลี่ยนแปลง)', 'Leadership', 'Leadership'),
    ('Professional Expertise (ความเชี่ยวชาญในวิชาชีพ)', 'Professional/Specialist', 'Professional/Specialist'),
    ('Problem Solving & Advisory (การแก้ปัญหาและให้คำปรึกษา)', 'Professional/Specialist', 'Professional/Specialist'),
    ('Knowledge Sharing & Capability Building (การถ่ายทอดความรู้และพัฒนาความสามารถ)', 'Professional/Specialist', 'Professional/Specialist'),
    ('Continuous Improvement & Innovation (การปรับปรุงและนวัตกรรมอย่างต่อเนื่อง)', 'Professional/Specialist', 'Professional/Specialist'),
]


def default_excel_dir():
    root = Path(__file__).resolve().parents[1]
    return root / 'information' / 'skill matrix'


def _txt(v):
    if v is None:
        return ''
    s = str(v).strip()
    if s in ('None', '0') and not isinstance(v, (int, float)):
        return s
    return s


def _clean(v):
    s = _txt(v)
    if s in ('', 'None', '–', '-', '0') and v in (None, '', 0, '0'):
        return ''
    return s


def _live_action(text):
    """Keep Excel IDP / development copy; drop the SIM: authoring prefix only."""
    s = _txt(text)
    if s in ('', '0', 'None'):
        return None
    if s[:4].upper() == 'SIM:':
        s = s[4:].strip()
    return s or None


def _int(v, default=0):
    try:
        if v is None or v == '':
            return default
        return int(float(v))
    except (TypeError, ValueError):
        return default


def slug_cycle_code(text):
    raw = (text or '').strip()
    if not raw:
        return datetime.now().strftime('FY%Y-%m')
    ascii_part = re.sub(r'[^A-Za-z0-9._-]+', '', raw.replace(' ', '-'))
    if ascii_part:
        return ascii_part[:40].upper()
    return datetime.now().strftime('FY%Y-%m')


def unique_cycle_code(base, ignore_id=None):
    code = (base or slug_cycle_code(''))[:40]
    n = 2
    while True:
        q = SkillCycle.query.filter_by(code=code)
        if ignore_id:
            q = q.filter(SkillCycle.id != ignore_id)
        if q.first() is None:
            return code
        suffix = f'-{n}'
        code = f'{base[:40 - len(suffix)]}{suffix}'
        n += 1


def activate_cycle(cycle, reopen=False):
    """สลับรอบปัจจุบัน — ไม่เปิดรอบที่ปิด/ร่าง เว้นแต่ขอ reopen=True (เช่น สร้างรอบใหม่)"""
    SkillCycle.query.filter(SkillCycle.id != cycle.id).update({'is_active': False}, synchronize_session='fetch')
    cycle.is_active = True
    if reopen or not cycle.status:
        cycle.status = 'open'
    return cycle


def resolve_cycle(cycle_id=None, code='', name='', source='', activate=True, force_new=False):
    """Find or create the cycle an Excel import goes into.

    force_new=True never reuses an existing cycle by code — the code is made
    unique instead, so "สร้างรอบใหม่" cannot silently overwrite an old cycle.
    """
    cycle = db.session.get(SkillCycle, int(cycle_id)) if cycle_id else None
    code = (code or '').strip()
    name = (name or '').strip()
    if cycle is None and code and not force_new:
        cycle = SkillCycle.query.filter_by(code=code).first()
    if cycle is None:
        code = unique_cycle_code(code or slug_cycle_code(name))
        cycle = SkillCycle(code=code, name=name or code, source_file=source or None, is_active=False)
        db.session.add(cycle)
        db.session.flush()
    else:
        if name:
            cycle.name = name
        if code and code != cycle.code:
            cycle.code = unique_cycle_code(code, ignore_id=cycle.id)
        if source:
            cycle.source_file = source
    if activate:
        activate_cycle(cycle)
    return cycle


def get_or_create_cycle(code='FY2026-09', name='TVOP Assessment 4 Sep 2026', source=''):
    return resolve_cycle(code=code, name=name, source=source, activate=True)


def cycle_counts_all():
    """Counts for every cycle in 3 grouped queries instead of 4 per cycle."""
    out = {}

    def _bucket(cid):
        return out.setdefault(cid, {'assessments': 0, 'idps': 0, 'promotions': 0, 'people': 0})

    rows = (
        db.session.query(
            SkillAssessment.cycle_id,
            func.count(SkillAssessment.id),
            func.count(func.distinct(SkillAssessment.employee_id)),
        )
        .group_by(SkillAssessment.cycle_id)
        .all()
    )
    for cid, n, people in rows:
        b = _bucket(cid)
        b['assessments'] = int(n or 0)
        b['people'] = int(people or 0)
    for cid, n in db.session.query(SkillIDP.cycle_id, func.count(SkillIDP.id)).group_by(SkillIDP.cycle_id).all():
        _bucket(cid)['idps'] = int(n or 0)
    for cid, n in (
        db.session.query(SkillPromotion.cycle_id, func.count(SkillPromotion.id))
        .group_by(SkillPromotion.cycle_id).all()
    ):
        _bucket(cid)['promotions'] = int(n or 0)
    return out


def cycle_counts(cycle_id):
    return cycle_counts_all().get(cycle_id, {'assessments': 0, 'idps': 0, 'promotions': 0, 'people': 0})


def clear_cycle_results(cycle_id):
    n_a = SkillAssessment.query.filter_by(cycle_id=cycle_id).delete(synchronize_session=False)
    n_i = SkillIDP.query.filter_by(cycle_id=cycle_id).delete(synchronize_session=False)
    n_p = SkillPromotion.query.filter_by(cycle_id=cycle_id).delete(synchronize_session=False)
    return {'assessments': n_a, 'idps': n_i, 'promotions': n_p}


def _comp(name, category, comp_type, cache, description=None):
    name = (name or '').strip()
    if not name:
        return None
    if name in cache:
        obj = cache[name]
        if category and obj.category != category and obj.category == 'Functional':
            obj.category = category
            obj.comp_type = comp_type or obj.comp_type
        if description and not obj.description:
            obj.description = description
        return obj
    obj = SkillCompetency.query.filter_by(name=name).first()
    if obj is None:
        obj = SkillCompetency(
            name=name,
            category=category or 'Functional',
            comp_type=comp_type,
            description=description or None,
        )
        db.session.add(obj)
        db.session.flush()
    else:
        if category and not obj.category:
            obj.category = category
        if comp_type and not obj.comp_type:
            obj.comp_type = comp_type
        if description and not obj.description:
            obj.description = description
    cache[name] = obj
    return obj


def _set_if_empty(obj, attr, value):
    cur = getattr(obj, attr, None)
    if cur in (None, '') and value not in (None, ''):
        setattr(obj, attr, value)


_JD_SHEETS = {
    'JD Database', 'JD Index', 'Matrix-Core-Leadership', 'Matrix-Functional',
    'JD Code Map', 'Employee Active',
}
_TVOP_SHEETS = {'Individual Assessment', 'IDP Plan', 'Promotion Readiness'}
_TEMPLATE_SHEETS = {'Assessment', 'IDP', 'Promotion', 'Employees', 'ประเมิน', 'แผนพัฒนา'}


def inspect_skill_workbook(path):
    """ดูชีตในไฟล์ครั้งเดียว — ไม่ใช้ไฟล์เป็นแหล่งอ่านตอนแสดงผล"""
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    names = set(wb.sheetnames)
    wb.close()
    return {
        'sheets': names,
        'has_jd': bool(names & _JD_SHEETS),
        'has_tvop': bool(names & _TVOP_SHEETS),
        'has_template': bool(names & _TEMPLATE_SHEETS) and 'Individual Assessment' not in names,
    }


def extract_skill_workbook(path, cycle=None, stats=None):
    """สกัดทุกชีตที่รองรับจากไฟล์หนึ่งไฟล์เข้า MySQL แล้วจบ — หลังจากนี้ระบบอ่านจาก DB เท่านั้น"""
    stats = stats if stats is not None else {}
    info = inspect_skill_workbook(path)
    if info['has_jd']:
        import_jd_workbook(path, stats)
    if cycle is not None:
        if info['has_template']:
            from app.skill_workbook import import_template_workbook
            import_template_workbook(path, cycle, stats)
        elif info['has_tvop']:
            import_assessment_workbook(path, cycle=cycle, stats=stats)
    extracted = any(
        stats.get(k)
        for k in (
            'jds', 'employees', 'assessments', 'idps', 'promotions',
            'org_codes', 'core_requirements', 'functional_requirements',
        )
    )
    if not extracted:
        raise ValueError(
            'ไฟล์ไม่มีชีต JD หรือผลประเมินที่รองรับ '
            '(ต้องมี JD Database / JD Index / Matrix หรือ Individual Assessment / Assessment)'
        )
    return stats


def _user_index():
    idx = {}
    for u in User.query.all():
        for k in emp_keys(u.employee_id):
            idx[k] = u.id
    return idx


_EMP_CACHE = None
_USER_CACHE = None
_TAKEN_USERS = None


def _prime_user_link_cache():
    global _USER_CACHE, _TAKEN_USERS
    if _USER_CACHE is None:
        _USER_CACHE = _user_index()
    if _TAKEN_USERS is None:
        _TAKEN_USERS = {
            row[0] for row in SkillEmployee.query.with_entities(SkillEmployee.user_id)
            .filter(SkillEmployee.user_id.isnot(None)).all()
        }


def _link_if_free(emp, uid):
    """ผูก users.id ให้พนักงานเมื่อยังว่าง และบัญชีนั้นยังไม่ถูกผูกกับคนอื่น"""
    if not uid or getattr(emp, 'user_id', None):
        return
    _prime_user_link_cache()
    if uid in _TAKEN_USERS:
        return
    emp.user_id = uid
    _TAKEN_USERS.add(uid)


def upsert_employee_from_row(code, name='', unit='', dept='', jl='', track='', jd_code='', position=''):
    """Create/update Excel snapshot only. Never writes Super App users."""
    global _EMP_CACHE, _USER_CACHE
    key = norm_emp(code)
    if not key or key == '0':
        return None
    if _EMP_CACHE is None:
        _EMP_CACHE = {}
        for e in SkillEmployee.query.all():
            for k in emp_keys(e.employee_code):
                _EMP_CACHE.setdefault(k, e)
    _prime_user_link_cache()
    emp = _find_employee_any_key(key)
    if emp is None:
        emp = SkillEmployee(employee_code=key, full_name=name or key)
        db.session.add(emp)
        db.session.flush()
    if name:
        emp.full_name = name
    if unit:
        emp.unit_code = unit
    if dept:
        emp.source_department = dept
    if jl:
        emp.jl_label = str(jl).replace(' ', '')
        digits = ''.join(ch for ch in str(jl) if ch.isdigit())
        if digits:
            emp.jl_number = int(digits)
    if track and track not in ('–', '-', '0'):
        emp.track = track
    if jd_code:
        emp.jd_code = jd_code
    if position and not emp.position_title:
        emp.position_title = position
    if not emp.user_id:
        for k in emp_keys(key):
            if k in _USER_CACHE:
                _link_if_free(emp, _USER_CACHE[k])
                break
    emp.is_active = True
    for k in emp_keys(key):
        _EMP_CACHE[k] = emp
    return emp


def _find_employee_any_key(code):
    """หา SkillEmployee โดยเทียบทุกรูปแบบรหัส (0949 / 949 / 00949) กันสร้างซ้ำเมื่อ Excel เติม/ตัดศูนย์"""
    keys = list(emp_keys(code))
    if not keys:
        return None
    if _EMP_CACHE is not None:
        for k in keys:
            hit = _EMP_CACHE.get(k)
            if hit is not None:
                return hit
    return SkillEmployee.query.filter(SkillEmployee.employee_code.in_(keys)).first()


def _pad_row(row, width):
    row = tuple(row or ())
    return row if len(row) >= width else row + (None,) * (width - len(row))


def reset_import_caches():
    global _EMP_CACHE, _USER_CACHE, _TAKEN_USERS
    _EMP_CACHE = None
    _USER_CACHE = None
    _TAKEN_USERS = None


def import_jd_workbook(path, stats=None):
    stats = stats if stats is not None else {}
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)

    # Code map
    if 'JD Code Map' in wb.sheetnames:
        ws = wb['JD Code Map']
        rows = list(ws.iter_rows(min_row=6, values_only=True))
        for row in rows:
            kind = _txt(row[0] if row else '')
            code = _txt(row[1] if row and len(row) > 1 else '')
            if kind not in ('Line Code', 'Unit Code') or not code:
                continue
            obj = SkillOrgCode.query.filter_by(kind=kind, code=code).first()
            if obj is None:
                obj = SkillOrgCode(kind=kind, code=code, name=_txt(row[2]))
                db.session.add(obj)
            obj.name = _txt(row[2]) or obj.name
            obj.parent_name = _txt(row[3]) if len(row) > 3 else None
            obj.example = _txt(row[4]) if len(row) > 4 else None
            obj.rule_text = _txt(row[5]) if len(row) > 5 else None
        stats['org_codes'] = SkillOrgCode.query.count()

    # JD Database
    jd_cache = {}
    if 'JD Database' in wb.sheetnames:
        ws = wb['JD Database']
        n = 0
        for row in ws.iter_rows(min_row=5, values_only=True):
            jd_code = _txt(row[0] if row else '')
            if not jd_code.startswith('JD-'):
                continue
            obj = SkillJD.query.filter_by(jd_code=jd_code).first()
            if obj is None:
                obj = SkillJD(jd_code=jd_code, position=_txt(row[1]) or jd_code)
                db.session.add(obj)
            vals = list(row) + [None] * 41
            obj.position = _txt(vals[1]) or obj.position
            obj.source_titles = _txt(vals[2]) or None
            obj.line_name = _txt(vals[3]) or None
            obj.function_name = _txt(vals[4]) or None
            obj.department = _txt(vals[5]) or None
            obj.section = _txt(vals[6]) or None
            obj.jl_uc = _txt(vals[7]) or None
            obj.track = _txt(vals[8]) or None
            obj.structure_status = _txt(vals[9]) or None
            obj.headcount = _int(vals[10], 0)
            obj.reports_to = _txt(vals[11]) or None
            obj.people_scope = _txt(vals[12]) or None
            obj.role_purpose = _txt(vals[13]) or None
            obj.key_duties = _txt(vals[14]) or None
            obj.kra = _txt(vals[15]) or None
            obj.decision_scope = _txt(vals[16]) or None
            obj.impact_scope = _txt(vals[17]) or None
            obj.work_location = _txt(vals[18]) or None
            obj.working_time = _txt(vals[19]) or None
            obj.decision_authority = _txt(vals[20]) or None
            obj.operational_authority = _txt(vals[21]) or None
            obj.job_complexity = _txt(vals[22]) or None
            obj.education = _txt(vals[23]) or None
            obj.certificate = _txt(vals[24]) or None
            obj.experience = _txt(vals[25]) or None
            obj.language = _txt(vals[26]) or None
            obj.core_text = _txt(vals[27]) or None
            obj.leadership_text = _txt(vals[28]) or None
            obj.functional_text = _txt(vals[29]) or None
            obj.internal_coord = _txt(vals[30]) or None
            obj.external_coord = _txt(vals[31]) or None
            obj.internal_challenges = _txt(vals[32]) or None
            obj.external_challenges = _txt(vals[33]) or None
            obj.approval_status = _txt(vals[34]) or None
            obj.revision = _txt(vals[35]) or None
            obj.functional_profile = _txt(vals[36]) or None
            obj.legacy_jd_id = _txt(vals[37]) or None
            obj.line_code = _txt(vals[38]) or None
            obj.unit_code = _txt(vals[39]) or None
            obj.reporting_basis = _txt(vals[40]) or None
            jd_cache[jd_code] = obj
            n += 1
            if n % 50 == 0:
                db.session.flush()
        db.session.flush()
        stats['jds'] = n

    # JD Index — สร้าง JD ถ้ายังไม่มี และเติมช่องว่างจาก Index (Database มาก่อน)
    if 'JD Index' in wb.sheetnames:
        ws = wb['JD Index']
        idx_n = 0
        for row in ws.iter_rows(min_row=5, values_only=True):
            row = _pad_row(row, 19)
            jd_code = _txt(row[0])
            if not jd_code.startswith('JD-'):
                continue
            obj = jd_cache.get(jd_code) or SkillJD.query.filter_by(jd_code=jd_code).first()
            created = False
            if obj is None:
                obj = SkillJD(jd_code=jd_code, position=_txt(row[8]) or jd_code)
                db.session.add(obj)
                db.session.flush()
                created = True
            _set_if_empty(obj, 'legacy_jd_id', _txt(row[1]) or None)
            _set_if_empty(obj, 'line_code', _txt(row[2]) or None)
            _set_if_empty(obj, 'unit_code', _txt(row[3]) or None)
            _set_if_empty(obj, 'line_name', _txt(row[4]) or None)
            _set_if_empty(obj, 'function_name', _txt(row[5]) or None)
            _set_if_empty(obj, 'department', _txt(row[6]) or None)
            _set_if_empty(obj, 'section', _txt(row[7]) or None)
            if (not obj.position or obj.position == obj.jd_code) and _txt(row[8]):
                obj.position = _txt(row[8])
            _set_if_empty(obj, 'jl_uc', _txt(row[9]) or None)
            _set_if_empty(obj, 'track', _txt(row[10]) or None)
            _set_if_empty(obj, 'structure_status', _txt(row[11]) or None)
            if not obj.headcount:
                obj.headcount = _int(row[12], 0)
            _set_if_empty(obj, 'reports_to', _txt(row[13]) or None)
            _set_if_empty(obj, 'functional_profile', _txt(row[14]) or None)
            _set_if_empty(obj, 'approval_status', _txt(row[15]) or None)
            _set_if_empty(obj, 'reviewer', _txt(row[16]) or None)
            if row[17] and not obj.approval_date:
                obj.approval_date = parse_date(row[17])
            _set_if_empty(obj, 'reporting_basis', _txt(row[18]) or None)
            jd_cache[jd_code] = obj
            idx_n += 1
            if created:
                stats['jds'] = stats.get('jds', 0) + 1
        stats['jd_index'] = idx_n

    comp_cache = {c.name: c for c in SkillCompetency.query.all()}

    req_cache = {
        (r.jd_id, r.competency_id): r
        for r in SkillJDRequirement.query.all()
    }

    # Core / Leadership / Professional matrix
    if 'Matrix-Core-Leadership' in wb.sheetnames:
        ws = wb['Matrix-Core-Leadership']
        n = 0
        for row in ws.iter_rows(min_row=5, values_only=True):
            jd_code = _txt(row[0] if row else '')
            if not jd_code.startswith('JD-'):
                continue
            jd = jd_cache.get(jd_code) or SkillJD.query.filter_by(jd_code=jd_code).first()
            if jd is None:
                continue
            for idx, (name, cat, typ) in enumerate(CORE_MATRIX_COMPS):
                level = parse_level(row[10 + idx] if len(row) > 10 + idx else None)
                if level is None:
                    continue
                comp = _comp(name, cat, typ, comp_cache)
                req = req_cache.get((jd.id, comp.id))
                if req is None:
                    req = SkillJDRequirement(jd_id=jd.id, competency_id=comp.id, required_level=level)
                    db.session.add(req)
                    req_cache[(jd.id, comp.id)] = req
                req.required_level = level
                req.source_matrix = 'core'
                n += 1
        db.session.flush()
        stats['core_requirements'] = n

    # Functional matrix
    if 'Matrix-Functional' in wb.sheetnames:
        ws = wb['Matrix-Functional']
        n = 0
        for row in ws.iter_rows(min_row=5, values_only=True):
            jd_code = _txt(row[0] if row else '')
            if not jd_code.startswith('JD-'):
                continue
            jd = jd_cache.get(jd_code) or SkillJD.query.filter_by(jd_code=jd_code).first()
            if jd is None:
                continue
            comp_name = _txt(row[12] if len(row) > 12 else '')
            level = parse_level(row[13] if len(row) > 13 else None)
            if not comp_name or level is None:
                continue
            typ = _txt(row[11] if len(row) > 11 else '') or 'Specialized'
            behavior = _txt(row[14] if len(row) > 14 else '') or None
            comp = _comp(comp_name, 'Functional', typ, comp_cache, description=behavior)
            req = req_cache.get((jd.id, comp.id))
            if req is None:
                req = SkillJDRequirement(jd_id=jd.id, competency_id=comp.id, required_level=level)
                db.session.add(req)
                req_cache[(jd.id, comp.id)] = req
            req.required_level = level
            req.expected_behavior = behavior
            req.source_matrix = 'functional'
            n += 1
            if n % 200 == 0:
                db.session.flush()
        db.session.flush()
        stats['functional_requirements'] = n

    # Employee Active
    users = _user_index()
    if 'Employee Active' in wb.sheetnames:
        ws = wb['Employee Active']
        n = 0
        for row in ws.iter_rows(min_row=2, values_only=True):
            row = _pad_row(row, 11)
            code = norm_emp(row[0])
            if not code or code == '0':
                continue
            name = _txt(row[1])
            if not name:
                continue
            obj = _find_employee_any_key(code)
            if obj is None:
                obj = SkillEmployee(employee_code=code, full_name=name)
                db.session.add(obj)
                db.session.flush()
                if _EMP_CACHE is not None:
                    for k in emp_keys(code):
                        _EMP_CACHE[k] = obj
            obj.full_name = name  # Excel snapshot only; UI reads users
            obj.position_title = _txt(row[2]) or None
            obj.jl_label = (_txt(row[3]) or '').replace(' ', '') or None
            obj.jl_number = parse_level(row[4]) if row[4] not in (None, '', 0) else parse_level(
                ''.join(ch for ch in _txt(row[3]) if ch.isdigit())
            )
            obj.line_name = _txt(row[5]) or None
            obj.directorate = _txt(row[6]) or None
            obj.manager_dept = _txt(row[7]) or None
            section = _txt(row[8])
            obj.section = None if section in ('', 'None') else section
            obj.track = _txt(row[9]) or None
            obj.jd_code = _txt(row[10]) or None
            if obj.jd_code and obj.jd_code.startswith('JD-'):
                jd = jd_cache.get(obj.jd_code) or SkillJD.query.filter_by(jd_code=obj.jd_code).first()
                if jd:
                    obj.unit_code = obj.unit_code or jd.unit_code
            for k in emp_keys(code):
                if k in users:
                    _link_if_free(obj, users[k])
                    break
            obj.is_active = True
            n += 1
        db.session.flush()
        stats['employees'] = n

    wb.close()
    return stats


def excel_source_qa(cycle=None):
    """เทียบยอดในฐานกับไฟล์ต้นทาง information/skill matrix (1 ก.ย. 69 / 4 ก.ย. 26).

    ยอดผล/IDP/ความพร้อมนับเฉพาะรอบที่ดู — ไฟล์ต้นทางคือ 1 รอบ ถ้านับรวมทุกรอบตัวเลขจะเบิ้ล
    """
    from app.models import SkillAssessment, SkillEmployee, SkillIDP, SkillJD, SkillPromotion

    expect = {
        'jds': 217,
        'employees': 366,
        'assessed_people': 356,
        'assessments': 4444,
        'promotions': 356,
    }
    cid = getattr(cycle, 'id', None)

    def _scoped(q, model):
        return q.filter(model.cycle_id == cid) if cid else q

    have = {
        'jds': SkillJD.query.count(),
        'employees': SkillEmployee.query.filter_by(is_active=True).count(),
        'assessed_people': _scoped(
            db.session.query(func.count(func.distinct(SkillAssessment.employee_id))), SkillAssessment
        ).scalar() or 0,
        'assessments': _scoped(SkillAssessment.query, SkillAssessment).count(),
        'promotions': _scoped(SkillPromotion.query, SkillPromotion).count(),
        'idps': _scoped(SkillIDP.query, SkillIDP).count(),
        'open_idps': _scoped(SkillIDP.query.filter_by(status='Open'), SkillIDP).count(),
        'org_codes': SkillOrgCode.query.count(),
    }
    checks = []
    for key, target in expect.items():
        value = int(have.get(key) or 0)
        checks.append({
            'key': key,
            'have': value,
            'expect': target,
            'ok': value >= target,
        })
    return {'expect': expect, 'have': have, 'checks': checks}


def import_assessment_workbook(path, cycle=None, stats=None):
    stats = stats if stats is not None else {}
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    cycle = cycle or get_or_create_cycle(source=os.path.basename(path))
    comp_cache = {c.name: c for c in SkillCompetency.query.all()}
    reset_import_caches()

    def get_emp(code, name='', unit='', dept='', jl='', track='', jd_code='', position=''):
        return upsert_employee_from_row(code, name, unit, dept, jl, track, jd_code, position)

    wanted = ('Individual Assessment', 'IDP Plan', 'Promotion Readiness')
    present = [s for s in wanted if s in wb.sheetnames]
    if not present:
        wb.close()
        raise ValueError('ไฟล์ประเมินไม่มีชีต Individual Assessment / IDP Plan / Promotion Readiness')

    if 'Individual Assessment' in wb.sheetnames:
        ws = wb['Individual Assessment']
        assess_cache = {
            (a.employee_id, a.competency_id): a
            for a in SkillAssessment.query.filter_by(cycle_id=cycle.id).all()
        }
        n = 0
        for row in ws.iter_rows(min_row=4, values_only=True):
            row = _pad_row(row, 23)
            code = row[0]
            if code is None or norm_emp(code) in ('', '0'):
                continue
            emp = get_emp(code, _txt(row[1]), _txt(row[2]), _txt(row[3]), _txt(row[4]), _txt(row[5]), _txt(row[6]), _txt(row[7]))
            if emp is None:
                continue
            cat = _txt(row[8]) or 'Functional'
            typ = _txt(row[9]) or cat
            cname = _txt(row[10])
            if not cname:
                continue
            comp = _comp(cname, cat, typ, comp_cache)
            rec = assess_cache.get((emp.id, comp.id))
            if rec is None:
                rec = SkillAssessment(cycle_id=cycle.id, employee_id=emp.id, competency_id=comp.id)
                db.session.add(rec)
                assess_cache[(emp.id, comp.id)] = rec
            rec.jd_code = _txt(row[6]) or emp.jd_code
            rec.expected_behavior = _txt(row[11]) or None
            rec.required_level = parse_level(row[12])
            rec.evidence_index = parse_float(row[13])
            rec.evidence_level = parse_level(row[14])
            rec.actual_level = parse_level(row[15])
            apply_assessment_math(rec)
            excel_gap = parse_level(row[16]) if row[16] not in (None, '') else None
            excel_pri = _txt(row[17]) or None
            if rec.gap is None and excel_gap is not None:
                rec.gap = excel_gap
            if not rec.priority and excel_pri:
                rec.priority = excel_pri
            rec.evidence_note = _txt(row[18]) or None
            rec.development_action = _live_action(row[19])
            rec.due_date = parse_date(row[20])
            rec.assessor_name = _txt(row[21]) or None
            rec.review_status = _txt(row[22]) or 'Imported'
            n += 1
            if n % 400 == 0:
                db.session.flush()
        db.session.flush()
        stats['assessments'] = n

    if 'IDP Plan' in wb.sheetnames:
        ws = wb['IDP Plan']
        idp_cache = {
            (i.employee_id, i.competency_id): i
            for i in SkillIDP.query.filter_by(cycle_id=cycle.id).all()
        }
        n = 0
        for row in ws.iter_rows(min_row=5, values_only=True):
            row = _pad_row(row, 16)
            code = row[0]
            if code is None or norm_emp(code) in ('', '0'):
                continue
            emp = get_emp(code, _txt(row[1]), _txt(row[2]))
            if emp is None:
                continue
            cname = _txt(row[5])
            if not cname:
                continue
            cat = _txt(row[4]) or 'Functional'
            comp = _comp(cname, cat, cat, comp_cache)
            rec = idp_cache.get((emp.id, comp.id))
            if rec is None:
                rec = SkillIDP(cycle_id=cycle.id, employee_id=emp.id, competency_id=comp.id)
                db.session.add(rec)
                idp_cache[(emp.id, comp.id)] = rec
            rec.required_level = parse_level(row[6])
            rec.actual_level = parse_level(row[7])
            rec.gap = parse_level(row[8]) if row[8] not in (None, '') else None
            if rec.gap is None and rec.required_level is not None and rec.actual_level is not None:
                rec.gap = rec.required_level - rec.actual_level
            rec.priority = _txt(row[9]) or None
            rec.action_text = _live_action(row[10])
            rec.learning_method = _txt(row[11]) or None
            rec.owner_name = _txt(row[12]) or None
            rec.due_date = parse_date(row[13])
            rec.status = _txt(row[14]) or 'Open'
            rec.follow_up = _txt(row[15]) or None
            n += 1
            if n % 400 == 0:
                db.session.flush()
        db.session.flush()
        stats['idps'] = n

    if 'Promotion Readiness' in wb.sheetnames:
        ws = wb['Promotion Readiness']
        promo_cache = {
            p.employee_id: p
            for p in SkillPromotion.query.filter_by(cycle_id=cycle.id).all()
        }
        n = 0
        for row in ws.iter_rows(min_row=5, values_only=True):
            row = _pad_row(row, 24)
            code = row[0]
            if code is None or norm_emp(code) in ('', '0'):
                continue
            emp = get_emp(code, _txt(row[1]), _txt(row[2]), _txt(row[3]), _txt(row[4]), None, _txt(row[6]), _txt(row[5]))
            if emp is None:
                continue
            rec = promo_cache.get(emp.id)
            if rec is None:
                rec = SkillPromotion(cycle_id=cycle.id, employee_id=emp.id)
                db.session.add(rec)
                promo_cache[emp.id] = rec
            rec.role_tenure_years = parse_float(row[7])
            rec.weighted_rating = parse_float(row[8])
            rec.rating_years = _int(row[9], 0)
            rec.rating_confidence = _txt(row[10]) or None
            rec.talent_indicator = _txt(row[11]) or None
            rec.evidence_index = parse_float(row[12])
            rec.evidence_level = parse_level(row[13])
            rec.assessment_complete = bool(row[14] in (1, '1', True, 1.0))
            rec.critical_gaps = _int(row[15], 0)
            rec.development_gaps = _int(row[16], 0)
            rec.system_readiness = _txt(row[17]) or calc_system_readiness(
                rec.assessment_complete, rec.rating_confidence, rec.critical_gaps, rec.development_gaps
            )
            rec.target_position = _txt(row[18]) or None
            rec.target_jl = _txt(row[19]) or None
            rec.manager_recommendation = _txt(row[20]) or 'Pending'
            rec.committee_decision = _txt(row[21]) or 'Pending'
            rec.effective_date = parse_date(row[22])
            rec.comments = _txt(row[23]) or None
            n += 1
        db.session.flush()
        stats['promotions'] = n
    wb.close()
    return stats


def import_skill_excels(base_dir=None, replace=False):
    base = Path(base_dir) if base_dir else default_excel_dir()
    jd_path = base / 'TVOP_JD_All_Positions_1.9.69.xlsx'
    as_path = base / 'TVOP_Assessment_4_9_26_Enhanced.xlsx'
    if not jd_path.exists() or not as_path.exists():
        return {
            'ok': False,
            'message': f'ไม่พบไฟล์ผลประเมินใน {base}',
        }
    stats = {'ok': True}
    reset_import_caches()
    try:
        cycle = get_or_create_cycle(source=as_path.name)
        activate_cycle(cycle)
        if replace:
            # ล้างเฉพาะรอบที่กำลังนำเข้า + JD requirement (master ที่ไฟล์ JD สร้างใหม่ทั้งชุด)
            # ไม่แตะรอบอื่น และอยู่ใน transaction เดียว — ถ้านำเข้าพัง การล้างจะ rollback ด้วย
            stats['cleared'] = clear_cycle_results(cycle.id)
            # ล้างเฉพาะ requirement ที่มาจากไฟล์ Matrix (source_matrix มีค่า)
            # แถวที่ Admin แก้ในหน้า JD (source_matrix ว่าง) ต้องไม่หายเพราะนำเข้าโฟลเดอร์
            SkillJDRequirement.query.filter(
                SkillJDRequirement.source_matrix.isnot(None)
            ).delete(synchronize_session=False)
            db.session.flush()
        import_jd_workbook(jd_path, stats)
        import_assessment_workbook(as_path, cycle=cycle, stats=stats)
        linked = link_employees_to_users()
        stats['linked_users'] = linked
        promote_imported_skill_to_live()
        db.session.commit()
    finally:
        reset_import_caches()
    stats['message'] = (
        f"นำเข้า {stats.get('employees', 0)} พนักงาน, {stats.get('jds', 0)} JD, "
        f"{stats.get('assessments', 0)} รายการประเมิน, {stats.get('idps', 0)} IDP, "
        f"{stats.get('promotions', 0)} ความพร้อมเลื่อนตำแหน่ง"
    )
    return stats


def import_uploaded(assessment_path, cycle, replace=False, jd_path=None):
    reset_import_caches()
    stats = {'ok': True, 'cycle_code': cycle.code, 'cycle_name': cycle.name}
    try:
        if replace:
            stats['cleared'] = clear_cycle_results(cycle.id)
            db.session.flush()
        seen = set()
        extracted_any = False
        for path in (jd_path, assessment_path):
            if not path or path in seen:
                continue
            seen.add(path)
            extract_skill_workbook(path, cycle=cycle, stats=stats)
            extracted_any = True
        if not extracted_any:
            raise ValueError('กรุณาเลือกไฟล์ Excel (ผลประเมิน หรือ JD)')
        stats['linked_users'] = link_employees_to_users()
        promote_imported_skill_to_live()
        db.session.commit()
    finally:
        reset_import_caches()
    stats['message'] = (
        f"รอบ {cycle.code} · {cycle.name}: "
        f"JD {stats.get('jds', 0)}, "
        f"พนักงาน {stats.get('employees', 0)}, "
        f"ประเมิน {stats.get('assessments', 0)}, "
        f"IDP {stats.get('idps', 0)}, "
        f"เลื่อนตำแหน่ง {stats.get('promotions', 0)}"
    )
    return stats


def backfill_competency_descriptions():
    """เติมคำอธิบายสมรรถนะจากพฤติกรรมใน JD requirement ที่มีอยู่แล้วใน DB"""
    n = 0
    rows = (
        SkillJDRequirement.query
        .filter(
            SkillJDRequirement.source_matrix == 'functional',
            SkillJDRequirement.expected_behavior.isnot(None),
            SkillJDRequirement.expected_behavior != '',
        )
        .all()
    )
    seen = set()
    for req in rows:
        comp = req.competency
        if not comp or comp.id in seen:
            continue
        if not comp.description:
            comp.description = req.expected_behavior
            n += 1
        seen.add(comp.id)
    return n


def promote_imported_skill_to_live():
    """Present imported Excel rows as live results — drop SIM: prefixes and simulation notes."""
    cleaned = 0
    for rec in SkillIDP.query.filter(SkillIDP.action_text.like('SIM:%')).all():
        rec.action_text = _live_action(rec.action_text)
        cleaned += 1
    for rec in SkillAssessment.query.filter(SkillAssessment.development_action.like('SIM:%')).all():
        rec.development_action = _live_action(rec.development_action)
        cleaned += 1
    for cycle in SkillCycle.query.filter(SkillCycle.note.isnot(None)).all():
        note = cycle.note or ''
        if 'SIMULATION' in note.upper() or 'ข้อมูลจำลอง' in note:
            cycle.note = None
            cleaned += 1
    return cleaned


def seed_if_empty():
    try:
        has_data = bool(SkillEmployee.query.first() or SkillJD.query.first())
    except Exception:
        db.session.rollback()
        try:
            has_data = bool(SkillEmployee.query.first() or SkillJD.query.first())
        except Exception:
            db.session.rollback()
            has_data = False
    if has_data:
        try:
            if promote_imported_skill_to_live():
                db.session.commit()
        except Exception as exc:
            db.session.rollback()
            print(f'Skill Matrix live-normalize note: {exc}')
        return False
    try:
        import_skill_excels()
        print('Seeded Skill Matrix from Excel.')
        return True
    except Exception as exc:
        db.session.rollback()
        print(f'Skill Matrix seed note: {exc}')
        return False
