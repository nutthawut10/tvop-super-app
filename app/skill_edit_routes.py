"""Skill Matrix — routes เพิ่ม / แก้ / ลบ (รอบ, พนักงาน, สมรรถนะ, รหัสหน่วย, ผลประเมิน, IDP, ความพร้อม)

ทุก endpoint รับได้ทั้งฟอร์มปกติ (redirect + flash) และ fetch JSON (X-Requested-With) —
ตอบตามชนิดคำขอด้วย _done()/_fail() เพื่อให้หน้าเดียวใช้ได้ทั้ง modal ฟอร์มและ inline edit
"""
from __future__ import annotations

from flask import abort, current_app, flash, jsonify, make_response, redirect, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from werkzeug.exceptions import HTTPException

from app import db
from app.models import (
    SkillAssessment, SkillCompetency, SkillCycle, SkillEmployee, SkillIDP,
    SkillJD, SkillOrgCode, SkillPromotion, User, log_action,
)
from app.skill_routes import (
    _admin_required, _can_edit_employee, _cycle, _persist_args, _safe_back_url, skill_bp,
)
from app import skill_service as svc
from app.skill_service import SkillWriteError


# ---------------------------------------------------------------- helpers

def _wants_json():
    return request.is_json or request.headers.get('X-Requested-With') == 'XMLHttpRequest'


SUPERVISOR_ASSESSMENT_FIELDS = {
    'actual_level', 'evidence_note', 'evidence_level', 'evidence_index',
    'development_action', 'due_date', 'cycle', 'cycle_id',
}
SUPERVISOR_IDP_FIELDS = {
    'action_text', 'learning_method', 'owner_name', 'due_date', 'status',
    'follow_up', 'employee_id', 'employee_code', 'competency_id', 'cycle', 'cycle_id',
}


def _data(allowed=None):
    """รวม JSON body + form เป็น dict เดียว (JSON มาก่อน)

    allowed: หัวหน้างานส่งได้เฉพาะคีย์เหล่านี้ — กันลด required / แสตมป์ Reviewed
    """
    if request.is_json:
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            raise SkillWriteError('รูปแบบข้อมูลไม่ถูกต้อง')
        # รับเฉพาะค่าเดี่ยว — list/dict จะทำให้ validator สับสน
        data = {str(k): (v if isinstance(v, (str, int, float, bool)) or v is None else str(v)) for k, v in body.items()}
    else:
        data = request.form.to_dict(flat=True)
    if allowed is not None and not current_user.has_skill_access:
        data = {k: v for k, v in data.items() if k in allowed}
    return data


def _done(message, payload=None, redirect_to=None, category='success'):
    if _wants_json():
        out = {'success': True, 'message': message}
        if payload:
            out.update(payload)
        return jsonify(out)
    flash(message, category)
    return redirect(redirect_to or _safe_back_url())


def _fail(exc, status=None, redirect_to=None):
    is_user = isinstance(exc, SkillWriteError)
    if status is None:
        status = 400 if is_user else 500
    msg = str(exc) if is_user else 'บันทึกไม่สำเร็จ กรุณาลองใหม่'
    if not is_user:
        current_app.logger.exception('skill write failed')
    if _wants_json():
        return jsonify({'success': False, 'message': msg}), status
    flash(msg, 'warning' if is_user else 'danger')
    return redirect(redirect_to or _safe_back_url())


def _caught(exc, **kwargs):
    if isinstance(exc, HTTPException):
        raise exc
    db.session.rollback()
    if isinstance(exc, IntegrityError):
        return _fail(SkillWriteError('ข้อมูลซ้ำกับที่มีอยู่แล้ว'), **kwargs)
    return _fail(exc, **kwargs)


def _commit(action, target_type, target_id, details=None):
    db.session.commit()
    try:
        log_action(action, target_type, target_id, details or {})
    except Exception:
        current_app.logger.exception('log_action failed')


def _need_edit(emp):
    if not _can_edit_employee(emp):
        msg = 'ไม่มีสิทธิ์แก้ผลของพนักงานคนนี้'
        if _wants_json():
            abort(make_response(jsonify({'success': False, 'message': msg}), 403))
        flash(msg, 'warning')
        abort(redirect(_safe_back_url()))


def _emp_from(data):
    """หา SkillEmployee จาก employee_id หรือ employee_code (ฟอร์มพิมพ์รหัสได้)"""
    raw_id = data.get('employee_id')
    if raw_id not in (None, ''):
        try:
            emp = db.session.get(SkillEmployee, int(raw_id))
        except (TypeError, ValueError):
            emp = None
        if emp:
            return emp
    code = str(data.get('employee_code') or '').strip()
    if code:
        from app.skill_logic import employee_by_code
        emp = employee_by_code(code)
        if emp:
            return emp
        raise SkillWriteError(f'ไม่พบพนักงานรหัส {code}')
    raise SkillWriteError('กรุณาระบุพนักงาน')


def _cycle_for_write(data=None):
    """รอบที่จะเขียน = รอบที่หน้ากำลังดู (cycle_id ในฟอร์ม/JSON) ไม่ใช่รอบ active ขององค์กร"""
    raw = None
    if data:
        raw = data.get('cycle_id') or data.get('cycle')
    if raw in (None, ''):
        raw = request.values.get('cycle_id') or request.values.get('cycle')
    cycle = None
    if raw not in (None, ''):
        try:
            cycle = db.session.get(SkillCycle, int(raw))
        except (TypeError, ValueError):
            cycle = None
    if cycle is None:
        cycle = _cycle()
    if not cycle or not cycle.id:
        raise SkillWriteError('ยังไม่มีรอบประเมิน — สร้างรอบก่อนที่หน้า รอบผล')
    if cycle.status_key == 'closed' and not current_user.has_skill_access:
        raise SkillWriteError('รอบนี้ปิดแล้ว แก้ไขได้เฉพาะผู้ดูแล')
    return cycle


# ================================================================ cycles

@login_required
@_admin_required
def admin_cycle_create():
    """เรียกจาก admin_cycles (POST) ใน skill_routes"""
    try:
        cycle = svc.save_cycle(None, request.form)
        _commit('skill.cycle.create', 'SkillCycle', cycle.id, {'code': cycle.code})
        return _done(f'สร้างรอบ {cycle.name} แล้ว', redirect_to=url_for('skill_bp.admin_cycles'))
    except Exception as exc:
        return _caught(exc, redirect_to=url_for('skill_bp.admin_cycles'))


@skill_bp.route('/admin/cycles/<int:cycle_id>/edit', methods=['POST'])
@skill_bp.route('/admin/import/cycles/<int:cycle_id>/edit', methods=['POST'], endpoint='admin_cycle_edit')
@login_required
@_admin_required
def admin_cycle_update(cycle_id):
    cycle = db.session.get(SkillCycle, cycle_id) or abort(404)
    try:
        svc.save_cycle(cycle, request.form)
        _commit('skill.cycle.update', 'SkillCycle', cycle.id, {'code': cycle.code})
        return _done(f'บันทึกรอบ {cycle.name} แล้ว', redirect_to=url_for('skill_bp.admin_cycles'))
    except Exception as exc:
        return _caught(exc, redirect_to=url_for('skill_bp.admin_cycles'))


def _confirm_wipe(cycle, verb='ล้างผล'):
    """พิมพ์รหัสรอบให้ตรง + ถ้าฟอร์มขอ ack ต้องติ๊กยอมรับก่อนลบถาวร"""
    typed = (request.form.get('confirm') or '').strip()
    if typed != (cycle.code or ''):
        raise SkillWriteError(f'พิมพ์รหัสรอบ "{cycle.code}" ให้ตรงเพื่อยืนยันการ{verb}')
    if request.form.get('require_ack') == '1' and request.form.get('ack') != '1':
        raise SkillWriteError('กรุณาติ๊กยืนยันว่าเข้าใจว่ากู้คืนไม่ได้')


@skill_bp.route('/admin/import/cycles/<int:cycle_id>/clear', methods=['POST'])
@login_required
@_admin_required
def admin_cycle_clear(cycle_id):
    """ลบผลที่นำเข้าจาก Excel ของรอบนี้ทั้งก้อน (ผลประเมิน / IDP / ความพร้อม) — ไม่แตะรายชื่อพนักงานและ JD"""
    cycle = db.session.get(SkillCycle, cycle_id) or abort(404)
    try:
        _confirm_wipe(cycle, 'ล้างผล')
        counts = svc.clear_cycle(cycle)
        _commit('skill.cycle.clear', 'SkillCycle', cycle.id, counts)
        return _done(
            f'ลบผลที่นำเข้าของรอบ {cycle.name} แล้ว — {counts["assessments"]} ผล, {counts["idps"]} IDP, {counts["promotions"]} ความพร้อม',
            redirect_to=_safe_back_url() or url_for('skill_bp.admin_import', cycle_id=cycle.id),
        )
    except Exception as exc:
        return _caught(exc, redirect_to=_safe_back_url() or url_for('skill_bp.admin_import', cycle_id=cycle.id))


@skill_bp.route('/admin/import/cycles/<int:cycle_id>/delete', methods=['POST'])
@login_required
@_admin_required
def admin_cycle_delete(cycle_id):
    cycle = db.session.get(SkillCycle, cycle_id) or abort(404)
    try:
        _confirm_wipe(cycle, 'ลบรอบ')
        name, code = cycle.name, cycle.code
        counts = svc.delete_cycle(cycle)
        _commit('skill.cycle.delete', 'SkillCycle', cycle_id, {'code': code, **counts})
        return _done(
            f'ลบรอบ {name} พร้อมผลที่นำเข้าทั้งหมดแล้ว',
            redirect_to=url_for('skill_bp.admin_import'),
        )
    except Exception as exc:
        return _caught(exc, redirect_to=_safe_back_url() or url_for('skill_bp.admin_import'))


@skill_bp.route('/admin/cycles/<int:cycle_id>/generate', methods=['POST'])
@login_required
@_admin_required
def admin_cycle_generate(cycle_id):
    """สร้างแถวประเมินให้ทุกคนจาก JD ที่ผูก — ใช้เริ่มรอบใหม่โดยไม่ต้องมี Excel"""
    cycle = db.session.get(SkillCycle, cycle_id) or abort(404)
    try:
        stats = svc.generate_cycle_rows(cycle, overwrite_required=request.form.get('overwrite') == '1')
        _commit('skill.cycle.generate', 'SkillCycle', cycle.id, stats)
        return _done(
            f'สร้างแถวประเมินรอบ {cycle.name}: {stats["people"]} คน, เพิ่ม {stats["created"]} แถว, '
            f'ปรับ Required {stats["updated"]} แถว, ข้าม {stats["skipped"]} คน (ไม่มี JD/requirement)',
            payload={'stats': stats},
            redirect_to=url_for('skill_bp.admin_cycles'),
        )
    except Exception as exc:
        return _caught(exc, redirect_to=url_for('skill_bp.admin_cycles'))


# ================================================================ employees

@skill_bp.route('/admin/people/new', methods=['POST'])
@login_required
@_admin_required
def admin_person_create():
    try:
        emp = svc.save_employee(None, request.form)
        extra = ''
        if request.form.get('generate') == '1':
            try:
                cycle = _cycle_for_write()
                svc.generate_cycle_rows(cycle, employees=[emp])
            except SkillWriteError as ge:
                extra = f' (ยังไม่สร้างแถวประเมิน: {ge})'
        _commit('skill.employee.create', 'SkillEmployee', emp.id, {'code': emp.employee_code})
        return _done(
            f'เพิ่มพนักงาน {emp.full_name} แล้ว{extra}',
            payload={'id': emp.id},
            redirect_to=url_for('skill_bp.admin_person', emp_id=emp.id, **_persist_args()),
        )
    except Exception as exc:
        return _caught(exc, redirect_to=url_for('skill_bp.admin_people', **_persist_args()))


@skill_bp.route('/admin/people/<int:emp_id>/edit', methods=['POST'])
@skill_bp.route('/admin/import/people/<int:emp_id>/update', methods=['POST'], endpoint='admin_import_person_update')
@login_required
@_admin_required
def admin_person_update(emp_id):
    emp = db.session.get(SkillEmployee, emp_id) or abort(404)
    try:
        svc.save_employee(emp, request.form)
        _commit('skill.employee.update', 'SkillEmployee', emp.id, {'code': emp.employee_code})
        return _done(f'บันทึกข้อมูล {emp.full_name} แล้ว')
    except Exception as exc:
        return _caught(exc)


@skill_bp.route('/admin/people/<int:emp_id>/link', methods=['POST'])
@login_required
@_admin_required
def admin_person_link(emp_id):
    emp = db.session.get(SkillEmployee, emp_id) or abort(404)
    try:
        user = svc.link_employee_user(emp, request.form.get('user_id', 'auto'))
        _commit('skill.employee.link', 'SkillEmployee', emp.id, {'user_id': emp.user_id})
        return _done(
            f'ผูก {emp.employee_code} กับบัญชี {user.thai_name or user.name} แล้ว — ตัวตนซิงก์จากระบบหลัก' if user
            else 'ปลดการผูกบัญชีแล้ว — ใช้ค่าที่กรอกใน Skill แทน'
        )
    except Exception as exc:
        return _caught(exc)


@skill_bp.route('/admin/people/<int:emp_id>/sync', methods=['POST'])
@login_required
@_admin_required
def admin_person_sync(emp_id):
    """คัดลอกตัวตน (ชื่อ / ตำแหน่ง / JL / แผนก) จากบัญชีระบบหลักทับ snapshot ของคนเดียว"""
    emp = db.session.get(SkillEmployee, emp_id) or abort(404)
    try:
        if not emp.user_id:
            svc.link_employee_user(emp, 'auto')
        changed = svc.sync_employee_from_user(emp)
        _commit('skill.employee.sync', 'SkillEmployee', emp.id, {'changed': changed})
        msg = f'ซิงก์ {emp.employee_code} จากระบบหลักแล้ว — ปรับ {", ".join(changed)}' if changed else f'{emp.employee_code} ตรงกับระบบหลักอยู่แล้ว'
        return _done(msg)
    except Exception as exc:
        return _caught(exc)


@skill_bp.route('/admin/people/sync', methods=['POST'])
@login_required
@_admin_required
def admin_people_sync():
    """ทั้งรายชื่อ: จับคู่บัญชีด้วยรหัสพนักงาน + ซิงก์ตัวตนทุกคนที่ผูกแล้ว"""
    try:
        stats = svc.bulk_sync_employees()
        _commit('skill.employee.sync_all', 'SkillEmployee', 0, stats)
        msg = (
            f'ซิงก์จากระบบหลักแล้ว — ผูกบัญชีเพิ่ม {stats["linked"]} คน, ปรับตัวตน {stats["updated"]} คน'
            + (f', ยังไม่มีบัญชีระบบหลัก {stats["unlinked"]} คน (กรอกเอง)' if stats['unlinked'] else ', ผูกครบทุกคนแล้ว')
        )
        return _done(msg, payload=stats, redirect_to=url_for('skill_bp.admin_people', **_persist_args()))
    except Exception as exc:
        return _caught(exc, redirect_to=url_for('skill_bp.admin_people', **_persist_args()))


@skill_bp.route('/admin/people/<int:emp_id>/delete', methods=['POST'])
@skill_bp.route('/admin/import/people/<int:emp_id>/delete', methods=['POST'], endpoint='admin_import_person_delete')
@login_required
@_admin_required
def admin_person_delete(emp_id):
    emp = db.session.get(SkillEmployee, emp_id) or abort(404)
    hard = request.form.get('hard') == '1'
    if hard and (request.form.get('confirm') or '') != emp.employee_code:
        return _fail(SkillWriteError(f'พิมพ์รหัส "{emp.employee_code}" เพื่อยืนยันการลบถาวร'))
    name = emp.full_name
    try:
        result = svc.delete_employee(emp, hard=hard)
        _commit('skill.employee.delete', 'SkillEmployee', emp_id, result)
        msg = (
            f'ลบ {name} พร้อมผลทุกรอบแล้ว' if result['mode'] == 'deleted'
            else f'ปิดใช้งาน {name} แล้ว (เก็บผล {result["assessments"]} แถวไว้ — ลบถาวรได้จากหน้าพนักงาน)'
        )
        return _done(msg, redirect_to=url_for('skill_bp.admin_people', **_persist_args()))
    except Exception as exc:
        return _caught(exc)


@skill_bp.route('/admin/people/<int:emp_id>/generate', methods=['POST'])
@login_required
def admin_person_generate(emp_id):
    """สร้างแถวประเมินของคนนี้ในรอบปัจจุบันจาก JD"""
    emp = db.session.get(SkillEmployee, emp_id) or abort(404)
    _need_edit(emp)
    try:
        cycle = _cycle_for_write()
        if not emp.jd_code:
            raise SkillWriteError('พนักงานคนนี้ยังไม่ผูก JD — ระบุรหัส JD ก่อน')
        stats = svc.generate_cycle_rows(cycle, employees=[emp], overwrite_required=request.form.get('overwrite') == '1')
        if stats['skipped']:
            raise SkillWriteError(f'JD {emp.jd_code} ยังไม่มี requirement หรือไม่พบในคลัง — เพิ่มที่หน้า JD ก่อน')
        _commit('skill.employee.generate', 'SkillEmployee', emp.id, {'cycle': cycle.code, **stats})
        return _done(f'เพิ่ม {stats["created"]} แถว ปรับ {stats["updated"]} แถว จาก JD {emp.jd_code}', payload={'stats': stats})
    except Exception as exc:
        return _caught(exc)


# ================================================================ competencies

@skill_bp.route('/admin/competencies/new', methods=['POST'])
@login_required
@_admin_required
def admin_competency_create():
    try:
        comp = svc.save_competency(None, request.form)
        _commit('skill.competency.create', 'SkillCompetency', comp.id, {'name': comp.name})
        return _done(f'เพิ่มสมรรถนะ "{comp.name}" แล้ว', payload={'id': comp.id})
    except Exception as exc:
        return _caught(exc)


@skill_bp.route('/admin/competencies/<int:comp_id>/edit', methods=['POST'])
@login_required
@_admin_required
def admin_competency_update(comp_id):
    comp = db.session.get(SkillCompetency, comp_id) or abort(404)
    try:
        svc.save_competency(comp, request.form)
        _commit('skill.competency.update', 'SkillCompetency', comp.id, {'name': comp.name})
        return _done(f'บันทึก "{comp.name}" แล้ว')
    except Exception as exc:
        return _caught(exc)


@skill_bp.route('/admin/competencies/<int:comp_id>/delete', methods=['POST'])
@login_required
@_admin_required
def admin_competency_delete(comp_id):
    comp = db.session.get(SkillCompetency, comp_id) or abort(404)
    name = comp.name
    try:
        svc.delete_competency(comp)
        _commit('skill.competency.delete', 'SkillCompetency', comp_id, {'name': name})
        return _done(f'ลบ "{name}" แล้ว')
    except Exception as exc:
        return _caught(exc)


# ================================================================ org codes

@skill_bp.route('/admin/orgcodes/new', methods=['POST'])
@login_required
@_admin_required
def admin_orgcode_create():
    try:
        row = svc.save_org_code(None, request.form)
        _commit('skill.orgcode.create', 'SkillOrgCode', row.id, {'kind': row.kind, 'code': row.code})
        return _done(f'เพิ่ม {row.kind} {row.code} แล้ว')
    except Exception as exc:
        return _caught(exc)


@skill_bp.route('/admin/orgcodes/<int:row_id>/edit', methods=['POST'])
@login_required
@_admin_required
def admin_orgcode_update(row_id):
    row = db.session.get(SkillOrgCode, row_id) or abort(404)
    try:
        svc.save_org_code(row, request.form)
        _commit('skill.orgcode.update', 'SkillOrgCode', row.id, {'kind': row.kind, 'code': row.code})
        return _done(f'บันทึก {row.code} แล้ว')
    except Exception as exc:
        return _caught(exc)


@skill_bp.route('/admin/orgcodes/<int:row_id>/delete', methods=['POST'])
@login_required
@_admin_required
def admin_orgcode_delete(row_id):
    row = db.session.get(SkillOrgCode, row_id) or abort(404)
    code = row.code
    try:
        svc.delete_org_code(row)
        _commit('skill.orgcode.delete', 'SkillOrgCode', row_id, {'code': code})
        return _done(f'ลบ {code} แล้ว')
    except Exception as exc:
        return _caught(exc)


# ================================================================ assessments

def _assessment_response(rec, promo, message):
    payload = {'row': svc.assessment_payload(rec), 'summary': svc.person_summary(rec.cycle, rec.employee)}
    if promo:
        payload['promotion'] = svc.promotion_payload(promo)
    return _done(message, payload=payload)


@skill_bp.route('/api/assessment/<int:aid>', methods=['POST', 'PATCH'])
@login_required
def api_save_assessment(aid):
    rec = db.session.get(SkillAssessment, aid) or abort(404)
    _need_edit(rec.employee)
    try:
        if rec.cycle.status_key == 'closed' and not current_user.has_skill_access:
            raise SkillWriteError('รอบนี้ปิดแล้ว แก้ไขได้เฉพาะผู้ดูแล')
        rec, promo = svc.save_assessment(rec, _data(SUPERVISOR_ASSESSMENT_FIELDS), current_user)
        _commit('skill.assessment.update', 'SkillAssessment', rec.id, {'actual': rec.actual_level, 'gap': rec.gap})
        return _assessment_response(rec, promo, 'บันทึกคะแนนแล้ว')
    except Exception as exc:
        return _caught(exc)


@skill_bp.route('/api/assessment', methods=['POST'])
@login_required
@_admin_required
def api_create_assessment():
    try:
        data = _data()
        emp = _emp_from(data)
        cycle = _cycle_for_write(data)
        rec, promo = svc.create_assessment(cycle, emp, data, current_user)
        _commit('skill.assessment.create', 'SkillAssessment', rec.id, {'employee': emp.employee_code, 'competency_id': rec.competency_id})
        return _assessment_response(rec, promo, 'เพิ่มสมรรถนะในรอบนี้แล้ว')
    except Exception as exc:
        return _caught(exc)


@skill_bp.route('/api/assessment/<int:aid>/delete', methods=['POST'])
@skill_bp.route('/api/assessment/<int:aid>', methods=['DELETE'])
@login_required
@_admin_required
def api_delete_assessment(aid):
    rec = db.session.get(SkillAssessment, aid) or abort(404)
    emp, cycle = rec.employee, rec.cycle
    try:
        svc.delete_assessment(rec, current_user)
        _commit('skill.assessment.delete', 'SkillAssessment', aid, {'employee': emp.employee_code})
        return _done('ลบแถวประเมินแล้ว', payload={'summary': svc.person_summary(cycle, emp)})
    except Exception as exc:
        return _caught(exc)


# ================================================================ IDP

@skill_bp.route('/api/idp/<int:iid>', methods=['POST', 'PATCH'])
@login_required
def api_save_idp(iid):
    rec = db.session.get(SkillIDP, iid) or abort(404)
    _need_edit(rec.employee)
    try:
        if rec.cycle.status_key == 'closed' and not current_user.has_skill_access:
            raise SkillWriteError('รอบนี้ปิดแล้ว แก้ไขได้เฉพาะผู้ดูแล')
        svc.save_idp(rec, _data(SUPERVISOR_IDP_FIELDS), current_user)
        _commit('skill.idp.update', 'SkillIDP', rec.id, {'status': rec.status})
        return _done('บันทึกแผน IDP แล้ว', payload={'idp': svc.idp_payload(rec)})
    except Exception as exc:
        return _caught(exc)


@skill_bp.route('/api/idp', methods=['POST'])
@login_required
def api_create_idp():
    try:
        data = _data(SUPERVISOR_IDP_FIELDS)
        emp = _emp_from(data)
        _need_edit(emp)
        cycle = _cycle_for_write(data)
        rec = svc.create_idp(cycle, emp, data, current_user)
        _commit('skill.idp.create', 'SkillIDP', rec.id, {'employee': emp.employee_code})
        return _done('เพิ่มแผน IDP แล้ว', payload={'idp': svc.idp_payload(rec)})
    except Exception as exc:
        return _caught(exc)


@skill_bp.route('/api/idp/<int:iid>/delete', methods=['POST'])
@skill_bp.route('/api/idp/<int:iid>', methods=['DELETE'])
@login_required
def api_delete_idp(iid):
    rec = db.session.get(SkillIDP, iid) or abort(404)
    _need_edit(rec.employee)
    try:
        if rec.cycle.status_key == 'closed' and not current_user.has_skill_access:
            raise SkillWriteError('รอบนี้ปิดแล้ว แก้ไขได้เฉพาะผู้ดูแล')
        svc.delete_idp(rec)
        _commit('skill.idp.delete', 'SkillIDP', iid, {})
        return _done('ลบแผน IDP แล้ว')
    except Exception as exc:
        return _caught(exc)


# ================================================================ promotion

@skill_bp.route('/api/promotion/<int:pid>', methods=['POST', 'PATCH'])
@login_required
@_admin_required
def api_save_promotion(pid):
    promo = db.session.get(SkillPromotion, pid) or abort(404)
    try:
        svc.save_promotion(promo, _data(), current_user)
        _commit('skill.promotion.update', 'SkillPromotion', promo.id, {'readiness': promo.system_readiness})
        return _done('บันทึกความพร้อมเลื่อนตำแหน่งแล้ว', payload={'promotion': svc.promotion_payload(promo)})
    except Exception as exc:
        return _caught(exc)


@skill_bp.route('/api/promotion', methods=['POST'])
@login_required
@_admin_required
def api_create_promotion():
    try:
        data = _data()
        emp = _emp_from(data)
        cycle = _cycle_for_write(data)
        promo = svc.ensure_promotion(cycle, emp)
        svc.save_promotion(promo, data, current_user)
        _commit('skill.promotion.create', 'SkillPromotion', promo.id, {'employee': emp.employee_code})
        return _done('เพิ่มแถวความพร้อมเลื่อนตำแหน่งแล้ว', payload={'promotion': svc.promotion_payload(promo)})
    except Exception as exc:
        return _caught(exc)


@skill_bp.route('/api/promotion/<int:pid>/recompute', methods=['POST'])
@login_required
@_admin_required
def api_recompute_promotion(pid):
    promo = db.session.get(SkillPromotion, pid) or abort(404)
    try:
        svc.recompute_promotion(promo.cycle, promo.employee)
        _commit('skill.promotion.recompute', 'SkillPromotion', promo.id, {'readiness': promo.system_readiness})
        return _done('คำนวณความพร้อมใหม่จากผลประเมินแล้ว', payload={'promotion': svc.promotion_payload(promo)})
    except Exception as exc:
        return _caught(exc)


@skill_bp.route('/api/promotion/<int:pid>/delete', methods=['POST'])
@skill_bp.route('/api/promotion/<int:pid>', methods=['DELETE'])
@login_required
@_admin_required
def api_delete_promotion(pid):
    promo = db.session.get(SkillPromotion, pid) or abort(404)
    try:
        svc.delete_promotion(promo)
        _commit('skill.promotion.delete', 'SkillPromotion', pid, {})
        return _done('ลบแถวความพร้อมแล้ว')
    except Exception as exc:
        return _caught(exc)


# ================================================================ JD → cycle

@skill_bp.route('/admin/jds/<int:jd_id>/sync', methods=['POST'])
@login_required
@_admin_required
def admin_jd_sync(jd_id):
    jd = db.session.get(SkillJD, jd_id) or abort(404)
    try:
        cycle = _cycle_for_write()
        stats = svc.sync_jd_to_cycle(jd, cycle, overwrite_required=request.form.get('overwrite', '1') == '1')
        if not stats['people']:
            raise SkillWriteError(f'ยังไม่มีพนักงานที่ผูก JD {jd.jd_code} หรือ JD ยังไม่มี requirement')
        _commit('skill.jd.sync', 'SkillJD', jd.id, {'cycle': cycle.code, **stats})
        return _done(
            f'ปรับผลรอบ {cycle.name} ให้ผู้ดำรง JD {jd.jd_code} {stats["people"]} คน — เพิ่ม {stats["created"]} แถว ปรับ Required {stats["updated"]} แถว',
            payload={'stats': stats},
        )
    except Exception as exc:
        return _caught(exc)


# ================================================================ lookup for pickers

@skill_bp.route('/api/users/search')
@login_required
@_admin_required
def api_user_search():
    q = (request.args.get('q') or '').strip()
    query = User.query
    if q:
        like = f'%{q}%'
        query = query.filter(or_(
            User.name.ilike(like), User.thai_name.ilike(like), User.employee_id.ilike(like), User.department.ilike(like),
        ))
    rows = query.order_by(User.is_active.desc(), User.employee_id).limit(20).all()
    # บอกด้วยว่าบัญชีไหนถูกผูกกับพนักงาน Skill คนอื่นแล้ว — จะได้ไม่ผูกซ้ำ
    linked = {
        e.user_id: e.employee_code
        for e in SkillEmployee.query.with_entities(SkillEmployee.user_id, SkillEmployee.employee_code)
        .filter(SkillEmployee.user_id.in_([u.id for u in rows] or [-1])).all()
    }
    return jsonify({'success': True, 'items': [{
        'id': u.id, 'code': u.employee_id or '', 'name': (u.thai_name or u.name or ''), 'dept': u.department or '',
        'title': u.job_title or '', 'jl': f'JL{u.kaizen_job_level}' if u.kaizen_job_level else '', 'email': u.email or '',
        'active': bool(u.is_active), 'linked_code': linked.get(u.id, ''),
    } for u in rows]})


@skill_bp.route('/api/competencies')
@login_required
def api_competencies():
    rows = SkillCompetency.query.order_by(SkillCompetency.category, SkillCompetency.name).all()
    return jsonify({'success': True, 'items': [{'id': c.id, 'name': c.name, 'category': c.category} for c in rows]})
