"""วงจรอนุมัติอัตรา ข้อเสนอจ้าง ใบบันทึกคะแนน และการแจ้งเตือนของ Smart Recruit"""
from __future__ import annotations

from datetime import datetime, timedelta

from app import db
from app.recruit_models import RecruitCandidate, RecruitInterview, RecruitRequisition, RecruitScorecard
from app.recruit_service import public_referral_status, req_state, salary_band, weighted_score


def _notify(user_id, title, message, link=None, notif_type='info'):
    if not user_id:
        return
    from app.models import Notification
    from app.notification_routes import create_notification

    start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    exists = Notification.query.filter(
        Notification.user_id == user_id,
        Notification.title == title[:100],
        Notification.message == message,
        Notification.created_at >= start,
    ).first()
    if exists:
        return
    create_notification(user_id, title[:100], message, link=link, notif_type=notif_type)


def _recruiters():
    from app.models import User
    return [user for user in User.query.filter_by(is_active=True).all() if user.has_recruit_access]


def _managers():
    from app.models import User
    return [
        user for user in User.query.filter(User.recruit_dept.isnot(None), User.recruit_dept != '').all()
        if user.is_active and user.is_hiring_manager
    ]


def notify_referrer(cand):
    if not cand or not cand.referred_by_id:
        return
    status = public_referral_status(cand.stage)
    title = f'คนที่คุณแนะนำ · {cand.code}'
    job = cand.requisition.title if cand.requisition else 'ตำแหน่งที่เปิดรับ'
    _notify(
        cand.referred_by_id,
        title,
        f'{cand.full_name} สำหรับ {job} สถานะตอนนี้คือ {status}',
        link='/recruit/jobs',
        notif_type='info',
    )


def manager_for(req):
    from app.models import User
    if not req:
        return None
    if req.hiring_manager_id:
        person = User.query.get(req.hiring_manager_id)
        if person and person.is_active:
            return person
    dept = (req.department or '').strip()
    if not dept:
        return None
    for user in _managers():
        if (user.recruit_dept or '').strip() == dept:
            return user
    return None


def submit_requisition(req, actor):
    req.requested_by_id = actor.id
    boss = manager_for(req)
    if boss and not boss.has_recruit_access:
        req.approval_status = 'pending_manager'
        req.approval_note = ''
        _notify(boss.id, 'รออนุมัติเปิดอัตรา', f'{req.req_no} {req.title} แผนก {req.department}', link='/recruit/requisitions', notif_type='warning')
        return 'ส่งให้หัวหน้าแผนกแล้ว'
    req.approval_status = 'pending_owner'
    req.approval_note = 'ไม่มีหัวหน้าแผนกในระบบ จึงส่งต่อเจ้าของระบบ'
    for owner in _recruiters():
        if owner.is_recruit_owner:
            _notify(owner.id, 'รออนุมัติเปิดอัตรา', f'{req.req_no} {req.title}', link='/recruit/requisitions', notif_type='warning')
    return 'ส่งให้เจ้าของระบบแล้ว'


def decide_requisition(req, actor, action, note=''):
    note = (note or '').strip()[:400]
    status = req.approval_status or 'draft'
    if action == 'reject':
        if status == 'pending_manager' and not (actor.is_recruit_owner or (actor.is_hiring_manager and actor.recruit_dept == req.department)):
            return False, 'เฉพาะหัวหน้าแผนกนี้หรือเจ้าของระบบตีกลับได้'
        if status == 'pending_owner' and not actor.is_recruit_owner:
            return False, 'เฉพาะเจ้าของระบบตีกลับขั้นนี้ได้'
        if status not in ('pending_manager', 'pending_owner'):
            return False, 'ใบขอนี้ไม่ได้อยู่ระหว่างรออนุมัติ'
        req.approval_status = 'rejected'
        req.approval_note = note or 'ตีกลับให้ปรับใบขอ'
        _notify(req.requested_by_id, 'ใบขออัตราถูกตีกลับ', f'{req.req_no} {req.title} · {req.approval_note}', link=f'/recruit/requisitions/{req.id}/edit', notif_type='warning')
        return True, 'ตีกลับใบขอแล้ว'
    if status == 'pending_manager':
        if not (actor.is_recruit_owner or (actor.is_hiring_manager and (actor.recruit_dept or '') == (req.department or ''))):
            return False, 'เฉพาะหัวหน้าแผนกนี้อนุมัติขั้นนี้ได้'
        req.approval_status = 'pending_owner'
        req.approval_note = note
        for owner in _recruiters():
            if owner.is_recruit_owner:
                _notify(owner.id, 'รอเจ้าของระบบอนุมัติอัตรา', f'{req.req_no} {req.title} ผ่านหัวหน้าแผนกแล้ว', link='/recruit/requisitions', notif_type='warning')
        return True, 'หัวหน้าแผนกอนุมัติแล้ว รอเจ้าของระบบ'
    if status == 'pending_owner':
        if not actor.is_recruit_owner:
            return False, 'เฉพาะบัญชี admin และ 0949 อนุมัติขั้นสุดท้ายได้'
        today = datetime.now().date()
        req.approval_status = 'approved'
        req.approved_on = today
        req.approval_note = note
        if req.status == 'closed':
            req.status = 'open'
        _notify(req.requested_by_id, 'เปิดประกาศรับสมัครแล้ว', f'{req.req_no} {req.title} อนุมัติเมื่อ {today.strftime("%d/%m/%Y")}', link='/recruit/jobs', notif_type='success')
        return True, 'อนุมัติแล้ว ตำแหน่งนี้ขึ้นประกาศและเริ่มนับ SLA วันนี้'
    return False, 'ใบขอนี้ยังไม่พร้อมให้อนุมัติ'


def submit_offer(cand, actor, salary, reason):
    low, high = salary_band(cand.requisition)
    salary = max(0, int(salary or 0))
    if salary <= 0:
        return False, 'ใส่เงินเดือนที่เสนอ'
    outside = bool(low and high and (salary < low or salary > high))
    reason = (reason or '').strip()[:400]
    if outside and not reason:
        return False, 'เงินเดือนอยู่นอกกรอบ JL ต้องใส่เหตุผลก่อนส่งเจ้าของระบบ'
    cand.offer_salary = salary
    cand.offer_reason = reason
    cand.offer_status = 'pending_owner'
    if cand.stage != 'offer':
        cand.stage = 'offer'
        cand.stage_changed_at = datetime.now()
    if not cand.offer_expires:
        from app.recruit_service import offer_valid_days
        cand.offer_expires = datetime.now().date() + timedelta(days=offer_valid_days())
    for owner in _recruiters():
        if owner.is_recruit_owner:
            _notify(owner.id, 'รออนุมัติข้อเสนอจ้าง', f'{cand.full_name} · {salary:,} บาท', link=f'/recruit/candidates/{cand.id}', notif_type='warning')
    return True, 'ส่งข้อเสนอให้เจ้าของระบบอนุมัติแล้ว'


def approve_offer(cand, actor):
    if not actor.is_recruit_owner:
        return False, 'เฉพาะบัญชี admin และ 0949 ปล่อยข้อเสนอได้'
    if (cand.offer_status or '') != 'pending_owner':
        return False, 'ข้อเสนอนี้ไม่ได้อยู่ระหว่างรออนุมัติ'
    year = datetime.now().year
    seq = RecruitCandidate.query.filter(RecruitCandidate.offer_ref.like(f'OFF-{year}-%')).count() + 1
    cand.offer_ref = f'OFF-{year}-{seq:03d}'
    cand.offer_status = 'approved'
    cand.offer_approved_on = datetime.now().date()
    _notify(cand.referred_by_id, f'คนที่คุณแนะนำ · {cand.code}', f'{cand.full_name} อยู่ในขั้นตอนพิจารณา', link='/recruit/jobs')
    return True, f'อนุมัติข้อเสนอ {cand.offer_ref} แล้ว'


def expire_offers():
    today = datetime.now().date()
    rows = RecruitCandidate.query.filter(
        RecruitCandidate.stage == 'offer',
        RecruitCandidate.offer_expires.isnot(None),
        RecruitCandidate.offer_expires < today,
    ).all()
    changed = 0
    for cand in rows:
        if cand.offer_status == 'expired':
            continue
        cand.offer_status = 'expired'
        cand.stage = 'interview'
        cand.stage_changed_at = datetime.now()
        changed += 1
    if changed:
        db.session.commit()
    return changed


def save_scorecard(interview, actor, scores, recommendation, evidence):
    card = RecruitScorecard.query.filter_by(interview_id=interview.id, reviewer_id=actor.id).first()
    if card is None:
        card = RecruitScorecard(interview_id=interview.id, reviewer_id=actor.id)
        db.session.add(card)
    card.reviewer_name = (actor.name or '')[:80]
    for key in ('skill', 'safety', 'problem', 'communication', 'leadership'):
        setattr(card, key, min(5, max(1, int(scores.get(key) or 3))))
    card.recommendation = recommendation if recommendation in ('hire', 'compare', 'pass') else 'compare'
    card.evidence = (evidence or '')[:400]
    jl = ''
    if interview.candidate and interview.candidate.requisition:
        jl = interview.candidate.requisition.jl or ''
    interview.score = min(100, max(0, round(weighted_score(card, jl) / 5 * 100)))
    interview.status = 'done'
    interview.note = card.evidence or interview.note
    if interview.candidate:
        interview.candidate.score_hr = interview.score
    return card


def recommendation_stage(interview):
    cards = list(interview.cards or [])
    if not cards:
        return None
    counts = {'hire': 0, 'compare': 0, 'pass': 0}
    for card in cards:
        counts[card.recommendation if card.recommendation in counts else 'compare'] += 1
    winner = max(counts, key=counts.get)
    return {'hire': 'offer', 'compare': 'shortlisted', 'pass': 'rejected'}[winner]


def refresh_recruit_alerts():
    """สรุปงานที่ต้องทำวันนี้ ส่งเข้ากระดิ่งครั้งเดียวต่อหัวข้อต่อวัน"""
    now = datetime.now()
    tomorrow = (now + timedelta(days=1)).date()
    soon = now + timedelta(days=2)
    recruiters = _recruiters()
    managers = _managers()
    if not recruiters and not managers:
        return

    interviews = RecruitInterview.query.filter(RecruitInterview.status == 'scheduled').all()
    tomorrow_rows = [row for row in interviews if row.starts_at and row.starts_at.date() == tomorrow]
    late_cards = [
        row for row in interviews
        if row.starts_at and row.starts_at <= now - timedelta(hours=4) and not list(row.cards or [])
    ]
    open_reqs = RecruitRequisition.query.filter_by(approval_status='approved', status='open').all()
    risky = []
    for req in open_reqs:
        state = req_state(req)
        if state['tone'] in ('warn', 'bad'):
            risky.append((req, state))
    stuck_cutoff = now - timedelta(days=7)
    stuck = RecruitCandidate.query.filter(
        RecruitCandidate.stage.in_(['new', 'screening', 'shortlisted', 'interview', 'offer']),
        RecruitCandidate.stage_changed_at.isnot(None),
        RecruitCandidate.stage_changed_at < stuck_cutoff,
    ).count()
    pdpa = RecruitCandidate.query.filter_by(pdpa='pending').count()
    offers = RecruitCandidate.query.filter(
        RecruitCandidate.stage == 'offer',
        RecruitCandidate.offer_status == 'approved',
        RecruitCandidate.offer_expires.isnot(None),
        RecruitCandidate.offer_expires <= soon.date(),
        RecruitCandidate.offer_expires >= now.date(),
    ).all()

    def blast(people, title, message, link, kind='warning'):
        for person in people:
            _notify(person.id, title, message, link=link, notif_type=kind)

    if tomorrow_rows:
        names = ', '.join((row.candidate.full_name if row.candidate else row.title) for row in tomorrow_rows[:3])
        blast(recruiters + managers, 'สัมภาษณ์พรุ่งนี้', f'{len(tomorrow_rows)} นัด · {names}', '/recruit/interviews')
    if late_cards:
        blast(recruiters + managers, 'รอใบบันทึกคะแนน', f'{len(late_cards)} นัดจบเกิน 4 ชั่วโมงแล้วยังไม่มีใบบันทึก', '/recruit/interviews', 'warning')
    if offers:
        names = ', '.join(cand.full_name for cand in offers[:3])
        blast(recruiters, 'ข้อเสนอใกล้หมดอายุ', f'{len(offers)} ใบจะครบกำหนดใน 2 วัน · {names}', '/recruit/interviews')
    if risky:
        names = ', '.join(f"{req.req_no} ({state['label']})" for req, state in risky[:3])
        blast(recruiters, 'ตำแหน่งเสี่ยง SLA', f'{len(risky)} ตำแหน่ง · {names}', '/recruit/requisitions')
        for manager in managers:
            mine = [(req, state) for req, state in risky if req.department == manager.recruit_dept]
            if mine:
                _notify(manager.id, 'ตำแหน่งเสี่ยง SLA', f'{len(mine)} ตำแหน่งในแผนก {manager.recruit_dept}', link='/recruit/requisitions')
    if stuck:
        blast(recruiters, 'ผู้สมัครค้างในขั้นเดิม', f'{stuck} คนอยู่ขั้นเดิมเกิน 7 วัน', '/recruit/candidates')
    if pdpa:
        blast(recruiters, 'รอความยินยอม PDPA', f'{pdpa} คนยังไม่ยืนยันความยินยอม', '/recruit/candidates')

