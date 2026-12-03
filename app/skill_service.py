"""Skill Matrix — ชั้นเขียนข้อมูล (insert / update / delete) พร้อมกฎธุรกิจ

ทุกฟังก์ชัน flush แต่ *ไม่ commit* — route เป็นคนตัดสินใจ commit/rollback
เมื่อคะแนนเปลี่ยน ระบบจะคำนวณ gap / priority ใหม่, sync แถว IDP ของสมรรถนะนั้น
และคำนวณความพร้อมเลื่อนตำแหน่ง (critical/development gaps, readiness) ของคนนั้นในรอบนั้นใหม่เสมอ
"""
from __future__ import annotations

import math
import re
from datetime import date, datetime

from sqlalchemy import func
from sqlalchemy.orm import joinedload

from app import db
from app.models import (
    SkillAssessment, SkillCompetency, SkillCycle, SkillEmployee, SkillIDP,
    SkillJD, SkillJDRequirement, SkillOrgCode, SkillPromotion, User,
)
from app.skill_logic import (
    CATEGORY_ORDER, PRIORITY_ORDER, PRIORITY_TH, READINESS_ORDER,
    calc_gap, calc_priority, calc_system_readiness, emp_keys, gap_tone, norm_emp,
)

IDP_STATUSES = ('Open', 'In Progress', 'Closed')
REVIEW_STATUSES = ('Draft', 'Submitted', 'Reviewed', 'Imported')
REVIEW_TH = {'Draft': 'ร่าง', 'Submitted': 'ส่งแล้ว', 'Reviewed': 'ตรวจแล้ว', 'Imported': 'จาก Excel'}
RATING_CONFIDENCE = ('High', 'Medium', 'Low', 'No Rating')
RECOMMENDATIONS = ('Pending', 'Recommended', 'Not Recommended', 'Approved', 'Deferred')
CYCLE_STATUSES = ('draft', 'open', 'closed')
ORG_KINDS = ('Line Code', 'Unit Code')
LEARNING_METHODS = ('On-the-job', 'Coaching', 'Classroom', 'E-learning', 'Project', 'Job Rotation', 'Self-study')


class SkillWriteError(ValueError):
    """ข้อความสำหรับผู้ใช้ — route แสดงเป็น flash / JSON message ได้เลย"""


# ---------------------------------------------------------------- form helpers

def _s(data, key, maxlen=None, required=False, label=None):
    val = data.get(key)
    val = ' '.join(str(val).split()) if val is not None else ''
    if required and not val:
        raise SkillWriteError(f'กรุณากรอก{label or key}')
    if maxlen and len(val) > maxlen:
        raise SkillWriteError(f'{label or key} ยาวเกิน {maxlen} ตัวอักษร')
    return val or None


def _text(data, key, maxlen=4000):
    val = data.get(key)
    if val is None:
        return None
    val = str(val).strip()
    if len(val) > maxlen:
        raise SkillWriteError(f'ข้อความ {key} ยาวเกิน {maxlen} ตัวอักษร')
    return val or None


def _int(data, key, lo=None, hi=None, required=False, label=None, allow_blank=True):
    raw = data.get(key)
    if raw in (None, '', '—', '-'):
        if required:
            raise SkillWriteError(f'กรุณาระบุ{label or key}')
        return None
    try:
        num = float(raw)
        if not math.isfinite(num):
            raise ValueError
        val = int(round(num))
    except (TypeError, ValueError, OverflowError):
        raise SkillWriteError(f'{label or key} ต้องเป็นตัวเลข')
    if lo is not None and val < lo or hi is not None and val > hi:
        raise SkillWriteError(f'{label or key} ต้องอยู่ระหว่าง {lo}–{hi}')
    return val


def _float(data, key, lo=None, hi=None, label=None):
    raw = data.get(key)
    if raw in (None, ''):
        return None
    try:
        val = float(raw)
        if not math.isfinite(val):
            raise ValueError
    except (TypeError, ValueError, OverflowError):
        raise SkillWriteError(f'{label or key} ต้องเป็นตัวเลข')
    if lo is not None and val < lo or hi is not None and val > hi:
        raise SkillWriteError(f'{label or key} ต้องอยู่ระหว่าง {lo}–{hi}')
    return val


def _date(data, key, label=None):
    raw = data.get(key)
    if raw in (None, ''):
        return None
    if isinstance(raw, date):
        return raw
    text = str(raw).strip()
    for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%Y-%m-%dT%H:%M'):
        try:
            return datetime.strptime(text[:16], fmt).date()
        except ValueError:
            continue
    raise SkillWriteError(f'{label or key} รูปแบบวันที่ไม่ถูกต้อง (ใช้ ปปปป-ดด-วว)')


def _choice(data, key, choices, default=None, label=None):
    raw = str(data.get(key) if data.get(key) is not None else '').strip()
    if not raw:
        return default
    if raw not in choices:
        raise SkillWriteError(f'{label or key} ไม่ถูกต้อง')
    return raw


def _bool(data, key):
    raw = data.get(key)
    if isinstance(raw, bool):
        return raw
    return str(raw or '').strip().lower() in ('1', 'true', 'on', 'yes')


def _has(data, key):
    return key in data


# ---------------------------------------------------------------- cycles

def save_cycle(cycle, data):
    """สร้างหรือแก้รอบประเมิน — code ต้องไม่ซ้ำ"""
    from app.skill_import import slug_cycle_code, unique_cycle_code
    name = _s(data, 'name', 160, required=True, label='ชื่อรอบ')
    code = _s(data, 'code', 40) or slug_cycle_code(name)
    code = code.upper()
    clash = SkillCycle.query.filter(SkillCycle.code == code)
    if cycle and cycle.id:
        clash = clash.filter(SkillCycle.id != cycle.id)
    if clash.first():
        if cycle and cycle.id:
            raise SkillWriteError(f'รหัสรอบ {code} มีอยู่แล้ว')
        code = unique_cycle_code(code)
    starts = _date(data, 'starts_on', 'วันเริ่ม')
    ends = _date(data, 'ends_on', 'วันสิ้นสุด')
    if starts and ends and ends < starts:
        raise SkillWriteError('วันสิ้นสุดต้องไม่ก่อนวันเริ่ม')
    if cycle is None:
        cycle = SkillCycle(code=code, name=name, is_active=False)
        db.session.add(cycle)
    cycle.code = code
    cycle.name = name
    wanted_status = _choice(data, 'status', CYCLE_STATUSES, default=cycle.status or 'open', label='สถานะรอบ')
    cycle.starts_on = starts
    cycle.ends_on = ends
    cycle.note = _text(data, 'note', 2000)
    if _has(data, 'source_file'):
        cycle.source_file = _s(data, 'source_file', 200)
    db.session.flush()
    if _bool(data, 'activate') or SkillCycle.query.filter_by(is_active=True).count() == 0:
        from app.skill_import import activate_cycle
        activate_cycle(cycle, reopen=False)
    cycle.status = wanted_status  # ค่าที่เลือกในฟอร์มชนะ — อย่าให้ activate เปิดรอบปิดเงียบ ๆ
    return cycle


def clear_cycle(cycle):
    from app.skill_import import clear_cycle_results
    return clear_cycle_results(cycle.id)


def delete_cycle(cycle):
    """ลบรอบพร้อมผลทั้งหมดในรอบ — ห้ามลบรอบสุดท้ายที่ active ถ้ามีรอบอื่น จะสลับ active ให้"""
    counts = clear_cycle(cycle)
    was_active = cycle.is_active
    db.session.delete(cycle)
    db.session.flush()
    if was_active:
        other = SkillCycle.query.order_by(SkillCycle.id.desc()).first()
        if other:
            other.is_active = True
    return counts


def generate_cycle_rows(cycle, employees=None, overwrite_required=False):
    """สร้างแถวประเมินให้พนักงานจาก requirement ของ JD ที่ผูกไว้ (ไม่ทับคะแนน Actual ที่มีแล้ว)

    คืน stats: people, created, updated, skipped (ไม่มี JD / JD ไม่มี requirement)
    """
    if employees is None:
        employees = SkillEmployee.query.filter(SkillEmployee.is_active.is_(True)).all()
    codes = {e.jd_code for e in employees if e.jd_code}
    jds = {j.jd_code: j for j in SkillJD.query.filter(SkillJD.jd_code.in_(list(codes) or ['-'])).all()}
    existing = {}
    emp_ids = [e.id for e in employees] or [-1]
    for a in SkillAssessment.query.filter(
        SkillAssessment.cycle_id == cycle.id, SkillAssessment.employee_id.in_(emp_ids)
    ).all():
        existing[(a.employee_id, a.competency_id)] = a
    stats = {'people': 0, 'created': 0, 'updated': 0, 'skipped': 0}
    touched = set()
    overwritten = []
    for emp in employees:
        jd = jds.get(emp.jd_code) if emp.jd_code else None
        if not jd or not jd.requirements:
            stats['skipped'] += 1
            continue
        stats['people'] += 1
        for req in jd.requirements:
            rec = existing.get((emp.id, req.competency_id))
            if rec is None:
                rec = SkillAssessment(
                    cycle_id=cycle.id, employee_id=emp.id, competency_id=req.competency_id,
                    jd_code=jd.jd_code, required_level=req.required_level,
                    expected_behavior=req.expected_behavior, review_status='Draft',
                )
                rec.gap = calc_gap(rec.required_level, rec.actual_level)
                rec.priority = calc_priority(rec.gap, rec.actual_level)
                db.session.add(rec)
                existing[(emp.id, req.competency_id)] = rec
                stats['created'] += 1
            elif overwrite_required and rec.required_level != req.required_level:
                rec.required_level = req.required_level
                rec.expected_behavior = req.expected_behavior or rec.expected_behavior
                rec.gap = calc_gap(rec.required_level, rec.actual_level)
                rec.priority = calc_priority(rec.gap, rec.actual_level)
                overwritten.append(rec)
                stats['updated'] += 1
        touched.add(emp.id)
    db.session.flush()
    for rec in overwritten:
        _sync_idp_from_assessment(rec)
    for emp in employees:
        if emp.id in touched:
            # ทุกคนที่มีแถวประเมินในรอบต้องมีแถวความพร้อม (เหมือนไฟล์ Excel ที่มี Promotion ครบทุกคนที่ถูกประเมิน)
            recompute_promotion(cycle, emp, create=True)
    return stats


# ---------------------------------------------------------------- employees

_JL_RE = re.compile(r'(\d+)')


def _jl_pair(raw):
    raw = str(raw or '').strip()
    if not raw:
        return None, None
    m = _JL_RE.search(raw)
    n = int(m.group(1)) if m else None
    label = raw.upper().replace(' ', '')
    if n is not None and not label.startswith(('JL', 'PC')):
        label = f'JL{n}'
    return label[:20], n


_JL_ONLY_TITLE = re.compile(r'^(?:jl|pc)\s*-?\s*\d+$', re.I)


def sync_employee_from_user(emp):
    """ระบบหลัก (users) เป็นเจ้าของตัวตน — คัดลอก ชื่อ / ตำแหน่ง / JL / แผนก ทับ snapshot ใน skill_employees

    snapshot ยังต้องมี เพราะตัวกรอง/ค้นหา/Export ใช้คอลัมน์ของ skill_employees ใน SQL
    คืนรายชื่อฟิลด์ที่เปลี่ยน (ว่าง = ตรงกันอยู่แล้ว)
    """
    u = emp.user
    if not u:
        return []
    changed = []
    name = (u.thai_name or '').strip() or (u.name or '').strip()
    if name and emp.full_name != name:
        emp.full_name = name
        changed.append('ชื่อ')
    title = (u.job_title or '').strip()
    # AD jobTitle บางคนเป็นแค่ "JL9" — ไม่ใช่ชื่อตำแหน่ง ไม่ทับ
    if title and not _JL_ONLY_TITLE.match(title) and emp.position_title != title:
        emp.position_title = title
        changed.append('ตำแหน่ง')
    n = u.kaizen_job_level
    if n and emp.jl_number != n:
        emp.jl_label, emp.jl_number = f'JL{n}', n
        changed.append('JL')
    dept = (u.department or '').strip()
    if dept and dept.lower() not in ('general', 'none') and emp.source_department != dept:
        emp.source_department = dept
        changed.append('แผนก')
    return changed


def _identity_locked(emp):
    return bool(emp is not None and emp.user_id)


def save_employee(emp, data):
    """เพิ่ม/แก้พนักงาน — ถ้าผูกผู้ใช้ระบบหลักแล้ว ฟิลด์ตัวตนจะถูกซิงก์จาก users แทนค่าที่พิมพ์มา"""
    # ปิด autoflush ตลอดฟังก์ชัน: แถวใหม่ยังไม่มีรหัส ห้ามหลุดลง DB ก่อนตรวจซ้ำ
    with db.session.no_autoflush:
        emp = _save_employee(emp, data)
    db.session.flush()
    return emp


def _save_employee(emp, data):
    jd_code = _s(data, 'jd_code', 40)
    if jd_code and not SkillJD.query.filter_by(jd_code=jd_code).first():
        raise SkillWriteError(f'ไม่พบ JD รหัส {jd_code} ในคลัง')

    # 1) ผูกผู้ใช้ก่อน — จะได้รู้ว่าตัวตนมาจากระบบหลักหรือกรอกเอง
    is_new = emp is None
    if is_new:
        emp = SkillEmployee(employee_code='', full_name='')
    if _has(data, 'user_id'):
        link_employee_user(emp, data.get('user_id'), sync=False, strict=False)

    # 2) ตัวตน: ระบบหลักเป็นหลัก / กรอกเองได้เฉพาะคนที่ยังไม่ผูก
    if _identity_locked(emp):
        u = emp.user
        code = norm_emp(u.employee_id) or emp.employee_code
        if not code or code == '0':
            raise SkillWriteError(f'ผู้ใช้ {u.name} ไม่มีรหัสพนักงานในระบบหลัก')
        emp.employee_code = emp.employee_code or code
        # ถ้ารหัสใน Skill ต่างจากระบบหลักจริง ๆ (ไม่ใช่แค่เลข 0 นำหน้า) ให้ตามระบบหลัก
        if emp.employee_code and norm_emp(emp.employee_code) not in emp_keys(code):
            emp.employee_code = code
        if not emp.full_name:
            emp.full_name = (u.thai_name or u.name or code).strip()
        sync_employee_from_user(emp)
    else:
        code = norm_emp(_s(data, 'employee_code', 20, required=True, label='รหัสพนักงาน'))
        if not code or code == '0':
            raise SkillWriteError('รหัสพนักงานไม่ถูกต้อง')
        emp.employee_code = code
        emp.full_name = _s(data, 'full_name', 160, required=True, label='ชื่อ-สกุล')
        emp.position_title = _s(data, 'position_title', 200)
        emp.jl_label, emp.jl_number = _jl_pair(data.get('jl_label'))
        emp.source_department = _s(data, 'source_department', 160)
    clash = SkillEmployee.query.filter(SkillEmployee.employee_code.in_(list(emp_keys(emp.employee_code))))
    if emp.id:
        clash = clash.filter(SkillEmployee.id != emp.id)
    if clash.first():
        raise SkillWriteError(f'รหัสพนักงาน {emp.employee_code} มีอยู่แล้ว')

    # 3) ข้อมูลที่ Skill Matrix เป็นเจ้าของ — แก้ได้เสมอ
    emp.unit_code = (_s(data, 'unit_code', 20) or '').upper() or None
    emp.manager_dept = _s(data, 'manager_dept', 200) or emp.manager_dept
    emp.section = _s(data, 'section', 160)
    emp.line_name = _s(data, 'line_name', 160)
    emp.track = _s(data, 'track', 40)
    emp.jd_code = jd_code
    if _has(data, 'is_active'):
        emp.is_active = _bool(data, 'is_active')
    elif emp.is_active is None:
        emp.is_active = True
    if is_new:
        db.session.add(emp)
    return emp


def bulk_sync_employees():
    """ผูกคนที่ยังไม่ผูกด้วยรหัสพนักงาน แล้วซิงก์ตัวตนทุกคนที่ผูกแล้วจากระบบหลัก"""
    from sqlalchemy.orm import joinedload
    by_key = {}
    for u in User.query.filter(User.employee_id.isnot(None)).all():
        for k in emp_keys(u.employee_id):
            by_key.setdefault(k, u)
    taken = {e.user_id for e in SkillEmployee.query.filter(SkillEmployee.user_id.isnot(None)).with_entities(SkillEmployee.user_id)}
    linked = 0
    for emp in SkillEmployee.query.filter(SkillEmployee.user_id.is_(None)).all():
        user = next((by_key[k] for k in emp_keys(emp.employee_code) if k in by_key), None)
        if user and user.id not in taken:
            emp.user_id = user.id
            taken.add(user.id)
            linked += 1
    db.session.flush()
    updated = 0
    for emp in SkillEmployee.query.options(joinedload(SkillEmployee.user)).filter(SkillEmployee.user_id.isnot(None)).all():
        if sync_employee_from_user(emp):
            updated += 1
    unlinked = SkillEmployee.query.filter(SkillEmployee.user_id.is_(None), SkillEmployee.is_active.is_(True)).count()
    db.session.flush()
    return {'linked': linked, 'updated': updated, 'unlinked': unlinked}


def link_employee_user(emp, user_id, sync=True, strict=True):
    """ผูก/ปลด user Super App — ว่าง = ปลด, 'auto' = จับคู่ด้วยรหัสพนักงาน, 'keep' = คงเดิม

    sync=True → คัดลอกตัวตนจากระบบหลักทับ snapshot ทันทีหลังผูก
    strict=False → auto ที่ไม่เจอบัญชีไม่ถือเป็น error (ใช้ตอนบันทึกฟอร์ม)
    """
    raw = (str(user_id) if user_id is not None else '').strip()
    if raw == 'keep':
        return emp.user
    if not raw:
        emp.user_id = None
        emp.user = None
        return None
    if raw == 'auto':
        keys = list(emp_keys(emp.employee_code))
        user = User.query.filter(User.employee_id.in_(keys)).first() if keys else None
        if not user:
            if strict:
                raise SkillWriteError(f'ไม่พบผู้ใช้ Super App ที่มีรหัส {emp.employee_code}')
            return emp.user if getattr(emp, 'user_id', None) else None
    else:
        try:
            user = db.session.get(User, int(raw))
        except (TypeError, ValueError):
            user = None
        if not user:
            raise SkillWriteError('ไม่พบผู้ใช้ที่เลือก')
    taken = SkillEmployee.query.filter(SkillEmployee.user_id == user.id, SkillEmployee.id != (emp.id or -1)).first()
    if taken:
        raise SkillWriteError(f'ผู้ใช้นี้ผูกกับพนักงาน {taken.employee_code} {taken.full_name} อยู่แล้ว')
    emp.user_id = user.id
    emp.user = user
    if sync:
        sync_employee_from_user(emp)
    return user


def employee_result_counts(emp):
    return {
        'assessments': SkillAssessment.query.filter_by(employee_id=emp.id).count(),
        'idps': SkillIDP.query.filter_by(employee_id=emp.id).count(),
        'promotions': SkillPromotion.query.filter_by(employee_id=emp.id).count(),
    }


def delete_employee(emp, hard=False):
    """hard=False → ปิดใช้งาน (เก็บผลไว้) ; hard=True → ลบพร้อมผลทุกรอบ"""
    counts = employee_result_counts(emp)
    has_results = any(counts.values())
    if not hard:
        emp.is_active = False
        db.session.flush()
        return {'mode': 'deactivated', **counts}
    SkillAssessment.query.filter_by(employee_id=emp.id).delete(synchronize_session=False)
    SkillIDP.query.filter_by(employee_id=emp.id).delete(synchronize_session=False)
    SkillPromotion.query.filter_by(employee_id=emp.id).delete(synchronize_session=False)
    db.session.delete(emp)
    db.session.flush()
    return {'mode': 'deleted', **counts}


# ---------------------------------------------------------------- competencies

def save_competency(comp, data):
    name = _s(data, 'name', 200, required=True, label='ชื่อสมรรถนะ')
    clash = SkillCompetency.query.filter(SkillCompetency.name == name)
    if comp and comp.id:
        clash = clash.filter(SkillCompetency.id != comp.id)
    if clash.first():
        raise SkillWriteError(f'สมรรถนะ "{name}" มีอยู่แล้ว')
    category = _s(data, 'category', 40, required=True, label='กลุ่ม')
    if category not in CATEGORY_ORDER:
        raise SkillWriteError('กลุ่มต้องเป็น ' + ' / '.join(CATEGORY_ORDER))
    if comp is None:
        comp = SkillCompetency(name=name, category=category)
        db.session.add(comp)
    comp.name = name
    comp.category = category
    comp.comp_type = _s(data, 'comp_type', 40) or category
    comp.description = _text(data, 'description', 4000)
    db.session.flush()
    return comp


def competency_usage(comp):
    return {
        'requirements': SkillJDRequirement.query.filter_by(competency_id=comp.id).count(),
        'assessments': SkillAssessment.query.filter_by(competency_id=comp.id).count(),
        'idps': SkillIDP.query.filter_by(competency_id=comp.id).count(),
    }


def delete_competency(comp):
    usage = competency_usage(comp)
    if any(usage.values()):
        raise SkillWriteError(
            f'ลบไม่ได้ — ถูกใช้ใน JD {usage["requirements"]} รายการ, ผลประเมิน {usage["assessments"]} แถว, '
            f'IDP {usage["idps"]} แถว (ลบการใช้งานก่อน)'
        )
    db.session.delete(comp)
    db.session.flush()


# ---------------------------------------------------------------- org codes

def save_org_code(row, data):
    kind = _choice(data, 'kind', ORG_KINDS, label='ชนิดรหัส')
    if not kind:
        raise SkillWriteError('กรุณาเลือกชนิดรหัส (Line Code / Unit Code)')
    code = (_s(data, 'code', 20, required=True, label='รหัส') or '').upper()
    clash = SkillOrgCode.query.filter_by(kind=kind, code=code)
    if row and row.id:
        clash = clash.filter(SkillOrgCode.id != row.id)
    if clash.first():
        raise SkillWriteError(f'{kind} {code} มีอยู่แล้ว')
    if row is None:
        row = SkillOrgCode(kind=kind, code=code, name='')
        db.session.add(row)
    row.kind = kind
    row.code = code
    row.name = _s(data, 'name', 160, required=True, label='ชื่อหน่วย/สายงาน')
    row.parent_name = _s(data, 'parent_name', 160)
    row.example = _s(data, 'example', 80)
    row.rule_text = _s(data, 'rule_text', 200)
    db.session.flush()
    return row


def delete_org_code(row):
    db.session.delete(row)
    db.session.flush()


# ---------------------------------------------------------------- assessments

def _sync_idp_from_assessment(rec, user_id=None):
    """แถว IDP ต้องสะท้อนคะแนนล่าสุดเสมอ — มี gap>0 → ต้องมี IDP (Open) ; ไม่มี gap → ปิด IDP ที่ยังไม่มีแผน"""
    idp = SkillIDP.query.filter_by(
        cycle_id=rec.cycle_id, employee_id=rec.employee_id, competency_id=rec.competency_id
    ).first()
    has_gap = rec.gap is not None and rec.gap > 0
    if has_gap:
        if idp is None:
            idp = SkillIDP(cycle_id=rec.cycle_id, employee_id=rec.employee_id, competency_id=rec.competency_id, status='Open')
            db.session.add(idp)
        idp.required_level = rec.required_level
        idp.actual_level = rec.actual_level
        idp.gap = rec.gap
        idp.priority = rec.priority
        if not idp.action_text and rec.development_action:
            idp.action_text = rec.development_action
        if not idp.due_date and rec.due_date:
            idp.due_date = rec.due_date
        if idp.status == 'Closed' and not idp.follow_up:
            idp.status = 'Open'
        idp.updated_by_id = user_id
    elif idp is not None:
        idp.required_level = rec.required_level
        idp.actual_level = rec.actual_level
        idp.gap = rec.gap
        idp.priority = rec.priority
        if rec.actual_level is not None and idp.status != 'Closed' and not idp.action_text:
            idp.status = 'Closed'
        idp.updated_by_id = user_id
    return idp


def save_assessment(rec, data, user=None):
    """แก้คะแนน/หลักฐานของแถวประเมิน แล้วคำนวณทุกอย่างที่ขึ้นกับมันใหม่"""
    uid = getattr(user, 'id', None)
    if _has(data, 'required_level'):
        rec.required_level = _int(data, 'required_level', 1, 5, label='ระดับที่ต้องการ')
    if _has(data, 'actual_level'):
        rec.actual_level = _int(data, 'actual_level', 1, 5, label='ระดับที่ประเมินได้')
    if _has(data, 'evidence_level'):
        rec.evidence_level = _int(data, 'evidence_level', 1, 5, label='ระดับหลักฐาน')
    if _has(data, 'evidence_index'):
        rec.evidence_index = _float(data, 'evidence_index', 0, 100, label='Evidence Index')
    if _has(data, 'evidence_note'):
        rec.evidence_note = _text(data, 'evidence_note', 4000)
    if _has(data, 'expected_behavior'):
        rec.expected_behavior = _text(data, 'expected_behavior', 4000)
    if _has(data, 'development_action'):
        rec.development_action = _s(data, 'development_action', 300)
    if _has(data, 'due_date'):
        rec.due_date = _date(data, 'due_date', 'กำหนดเสร็จ')
    if _has(data, 'review_status'):
        rec.review_status = _choice(data, 'review_status', REVIEW_STATUSES, default=rec.review_status or 'Draft', label='สถานะตรวจ')
    if _has(data, 'assessor_name'):
        rec.assessor_name = _s(data, 'assessor_name', 160)
    if user is not None and _has(data, 'actual_level'):
        rec.assessor_user_id = uid
        if not rec.assessor_name:
            rec.assessor_name = (getattr(user, 'thai_name', None) or getattr(user, 'name', None) or '').strip() or None
        if (rec.review_status or 'Draft') in ('Draft', 'Imported'):
            rec.review_status = 'Submitted'
    rec.gap = calc_gap(rec.required_level, rec.actual_level)
    rec.priority = calc_priority(rec.gap, rec.actual_level)
    rec.updated_by_id = uid
    db.session.flush()
    _sync_idp_from_assessment(rec, uid)
    promo = recompute_promotion(rec.cycle, rec.employee, create=True)
    db.session.flush()
    return rec, promo


def create_assessment(cycle, emp, data, user=None):
    comp_id = _int(data, 'competency_id', required=True, label='สมรรถนะ')
    comp = db.session.get(SkillCompetency, comp_id)
    if not comp:
        raise SkillWriteError('ไม่พบสมรรถนะที่เลือก')
    dup = SkillAssessment.query.filter_by(cycle_id=cycle.id, employee_id=emp.id, competency_id=comp.id).first()
    if dup:
        raise SkillWriteError(f'"{comp.name}" มีในรอบนี้แล้ว')
    rec = SkillAssessment(
        cycle_id=cycle.id, employee_id=emp.id, competency_id=comp.id,
        jd_code=emp.jd_code, review_status='Draft',
    )
    payload = dict(data)
    payload.setdefault('required_level', 3)
    db.session.add(rec)
    db.session.flush()
    return save_assessment(rec, payload, user)


def delete_assessment(rec, user=None):
    cycle, emp = rec.cycle, rec.employee
    idp = SkillIDP.query.filter_by(cycle_id=rec.cycle_id, employee_id=rec.employee_id, competency_id=rec.competency_id).first()
    if idp and not idp.action_text and not idp.follow_up:
        db.session.delete(idp)
    db.session.delete(rec)
    db.session.flush()
    recompute_promotion(cycle, emp)
    db.session.flush()


def assessment_payload(rec):
    return {
        'id': rec.id,
        'required': rec.required_level,
        'actual': rec.actual_level,
        'gap': rec.gap,
        'priority': rec.priority,
        'priority_th': PRIORITY_TH.get(rec.priority, rec.priority or ''),
        'tone': gap_tone(rec.gap, rec.actual_level),
        'evidence': rec.evidence_note or '',
        'evidence_index': rec.evidence_index,
        'evidence_level': rec.evidence_level,
        'review_status': rec.review_status or '',
        'review_status_th': REVIEW_TH.get(rec.review_status, rec.review_status or ''),
        'assessor': rec.assessor_name or '',
    }


# ---------------------------------------------------------------- IDP

def save_idp(rec, data, user=None):
    uid = getattr(user, 'id', None)
    if _has(data, 'required_level'):
        rec.required_level = _int(data, 'required_level', 1, 5, label='ระดับที่ต้องการ')
    if _has(data, 'actual_level'):
        rec.actual_level = _int(data, 'actual_level', 1, 5, label='ระดับที่ได้')
    if _has(data, 'required_level') or _has(data, 'actual_level'):
        rec.gap = calc_gap(rec.required_level, rec.actual_level)
        rec.priority = calc_priority(rec.gap, rec.actual_level)
    if _has(data, 'priority'):
        rec.priority = _choice(data, 'priority', PRIORITY_ORDER, default=rec.priority, label='ความสำคัญ')
    if _has(data, 'action_text'):
        rec.action_text = _s(data, 'action_text', 300)
    if _has(data, 'learning_method'):
        rec.learning_method = _s(data, 'learning_method', 80)
    if _has(data, 'owner_name'):
        rec.owner_name = _s(data, 'owner_name', 120)
    if _has(data, 'due_date'):
        rec.due_date = _date(data, 'due_date', 'กำหนดเสร็จ')
    if _has(data, 'status'):
        rec.status = _choice(data, 'status', IDP_STATUSES, default=rec.status or 'Open', label='สถานะ')
    if _has(data, 'follow_up'):
        rec.follow_up = _text(data, 'follow_up', 4000)
    rec.updated_by_id = uid
    db.session.flush()
    return rec


def create_idp(cycle, emp, data, user=None):
    comp_id = _int(data, 'competency_id', required=True, label='สมรรถนะ')
    comp = db.session.get(SkillCompetency, comp_id)
    if not comp:
        raise SkillWriteError('ไม่พบสมรรถนะที่เลือก')
    dup = SkillIDP.query.filter_by(cycle_id=cycle.id, employee_id=emp.id, competency_id=comp.id).first()
    if dup:
        raise SkillWriteError(f'มีแผน IDP ของ "{comp.name}" ในรอบนี้แล้ว — แก้แถวเดิมแทน')
    rec = SkillIDP(cycle_id=cycle.id, employee_id=emp.id, competency_id=comp.id, status='Open')
    # ดึงคะแนนจากผลประเมินถ้ามี เพื่อให้ gap/priority ตรงกัน
    a = SkillAssessment.query.filter_by(cycle_id=cycle.id, employee_id=emp.id, competency_id=comp.id).first()
    if a:
        rec.required_level, rec.actual_level, rec.gap, rec.priority = a.required_level, a.actual_level, a.gap, a.priority
    db.session.add(rec)
    db.session.flush()
    return save_idp(rec, data, user)


def delete_idp(rec):
    db.session.delete(rec)
    db.session.flush()


def idp_payload(rec):
    return {
        'id': rec.id,
        'competency_id': rec.competency_id,
        'competency': rec.competency.name if rec.competency else '',
        'required': rec.required_level, 'actual': rec.actual_level, 'gap': rec.gap,
        'priority': rec.priority, 'priority_th': PRIORITY_TH.get(rec.priority, rec.priority or ''),
        'action_text': rec.action_text or '', 'learning_method': rec.learning_method or '',
        'owner_name': rec.owner_name or '',
        'due_date': rec.due_date.isoformat() if rec.due_date else '',
        'status': rec.status, 'follow_up': rec.follow_up or '',
    }


# ---------------------------------------------------------------- promotion

def ensure_promotion(cycle, emp):
    promo = SkillPromotion.query.filter_by(cycle_id=cycle.id, employee_id=emp.id).first()
    if promo is None:
        promo = SkillPromotion(cycle_id=cycle.id, employee_id=emp.id)
        db.session.add(promo)
        db.session.flush()
    return promo


def recompute_promotion(cycle, emp, create=False):
    """นับ Critical / Development gaps และความครบของผล แล้วจัด readiness ใหม่

    ไม่สร้างแถวถ้ายังไม่มี (create=False) — คนที่ไม่มีแถว Promotion ไม่ต้องถูกจัดสถานะ
    """
    promo = SkillPromotion.query.filter_by(cycle_id=cycle.id, employee_id=emp.id).first()
    if promo is None:
        if not create:
            return None
        promo = ensure_promotion(cycle, emp)
    rows = SkillAssessment.query.options(joinedload(SkillAssessment.competency)).filter_by(cycle_id=cycle.id, employee_id=emp.id).all()
    assessed = [r for r in rows if r.actual_level is not None]
    promo.critical_gaps = sum(1 for r in assessed if (r.gap or 0) >= 2)
    promo.development_gaps = sum(1 for r in assessed if r.gap == 1)
    promo.assessment_complete = bool(rows) and len(assessed) == len(rows)
    idx = [r.evidence_index for r in assessed if r.evidence_index is not None]
    if idx:
        promo.evidence_index = round(sum(idx) / len(idx), 2)
    lvl = [r.evidence_level for r in assessed if r.evidence_level is not None]
    if lvl:
        promo.evidence_level = round(sum(lvl) / len(lvl))
    promo.system_readiness = calc_system_readiness(
        promo.assessment_complete, promo.rating_confidence, promo.critical_gaps, promo.development_gaps
    )
    return promo


def save_promotion(promo, data, user=None):
    uid = getattr(user, 'id', None)
    if _has(data, 'role_tenure_years'):
        promo.role_tenure_years = _float(data, 'role_tenure_years', 0, 60, label='Tenure')
    if _has(data, 'weighted_rating'):
        promo.weighted_rating = _float(data, 'weighted_rating', 0, 5, label='Rating')
    if _has(data, 'rating_years'):
        promo.rating_years = _int(data, 'rating_years', 0, 30, label='จำนวนปีที่มีคะแนน')
    if _has(data, 'rating_confidence'):
        promo.rating_confidence = _choice(data, 'rating_confidence', RATING_CONFIDENCE, default=None, label='ความเชื่อมั่นคะแนน')
    if _has(data, 'talent_indicator'):
        promo.talent_indicator = _s(data, 'talent_indicator', 40)
    if _has(data, 'target_position'):
        promo.target_position = _s(data, 'target_position', 200)
    if _has(data, 'target_jl'):
        promo.target_jl = _s(data, 'target_jl', 20)
    if _has(data, 'manager_recommendation'):
        promo.manager_recommendation = _choice(data, 'manager_recommendation', RECOMMENDATIONS, default='Pending', label='ความเห็นหัวหน้า')
    if _has(data, 'committee_decision'):
        promo.committee_decision = _choice(data, 'committee_decision', RECOMMENDATIONS, default='Pending', label='มติคณะกรรมการ')
    if _has(data, 'effective_date'):
        promo.effective_date = _date(data, 'effective_date', 'วันที่มีผล')
    if _has(data, 'comments'):
        promo.comments = _text(data, 'comments', 4000)
    promo.updated_by_id = uid
    recompute_promotion(promo.cycle, promo.employee)
    if _has(data, 'system_readiness') and (data.get('system_readiness') or '').strip():
        # ผู้ดูแลยืนยันสถานะเอง (override) — ใช้เมื่อคณะกรรมการตัดสินต่างจากระบบ
        promo.system_readiness = _choice(data, 'system_readiness', READINESS_ORDER, default=promo.system_readiness, label='ความพร้อม')
    db.session.flush()
    return promo


def delete_promotion(promo):
    db.session.delete(promo)
    db.session.flush()


def promotion_payload(promo):
    from app.skill_logic import READINESS_TH, READINESS_TONE
    return {
        'id': promo.id,
        'critical_gaps': promo.critical_gaps or 0,
        'development_gaps': promo.development_gaps or 0,
        'assessment_complete': bool(promo.assessment_complete),
        'system_readiness': promo.system_readiness,
        'readiness_th': READINESS_TH.get(promo.system_readiness, promo.system_readiness or ''),
        'readiness_tone': READINESS_TONE.get(promo.system_readiness, 'pending'),
        'manager_recommendation': promo.manager_recommendation,
        'committee_decision': promo.committee_decision,
    }


# ---------------------------------------------------------------- JD → cycle

def sync_jd_to_cycle(jd, cycle, overwrite_required=True):
    """ให้ผู้ดำรง JD นี้ทุกคนมีแถวประเมินครบตาม requirement ปัจจุบัน (อัปเดต Required ที่เปลี่ยน)"""
    holders = SkillEmployee.query.filter_by(jd_code=jd.jd_code, is_active=True).all()
    if not holders:
        return {'people': 0, 'created': 0, 'updated': 0, 'skipped': 0}
    return generate_cycle_rows(cycle, employees=holders, overwrite_required=overwrite_required)


def person_summary(cycle, emp):
    """สรุปย่อหลังแก้คะแนน — ให้หน้าเว็บอัปเดตการ์ด KPI ได้โดยไม่ต้องรีโหลด"""
    from app.skill_logic import _summarize_rows
    rows = SkillAssessment.query.options(joinedload(SkillAssessment.competency)).filter_by(cycle_id=cycle.id, employee_id=emp.id).all()
    return _summarize_rows(rows)
