"""Kaizen multi-step approval workflow helpers."""
from datetime import datetime
import json

from app import db
from app.models import User, KaizenSubmission, KaizenWorkflowStep, KaizenSubmissionAssignee
from app.notification_routes import create_notification

# Workflow statuses
STATUS_PENDING = 'pending'  # returned for edit
STATUS_PENDING_SUPERVISOR = 'pending_supervisor'
STATUS_PENDING_ADMIN = 'pending_admin'
STATUS_APPROVED = 'approved'
STATUS_REJECTED = 'rejected'
STATUS_IMPLEMENTED = 'implemented'
STATUS_CANCELLED = 'cancelled'
STATUS_DRAFT = 'draft'

ACTIVE_REVIEW_STATUSES = (STATUS_PENDING, STATUS_PENDING_SUPERVISOR, STATUS_PENDING_ADMIN)
PENDING_QUEUE_STATUSES = (STATUS_PENDING, STATUS_PENDING_SUPERVISOR, STATUS_PENDING_ADMIN)
WITHDRAWABLE_STATUSES = PENDING_QUEUE_STATUSES
ADMIN_REVISABLE_STATUSES = (
    STATUS_PENDING_ADMIN, STATUS_APPROVED, STATUS_IMPLEMENTED, STATUS_REJECTED,
)
ADMIN_CONTENT_EDITABLE_STATUSES = (
    STATUS_APPROVED, STATUS_IMPLEMENTED, STATUS_REJECTED,
)

STATUS_LABELS = {
    STATUS_PENDING: 'ส่งกลับแก้ไข',
    STATUS_PENDING_SUPERVISOR: 'รอหัวหน้าตรวจ',
    STATUS_PENDING_ADMIN: 'รอ Admin ตรวจ',
    STATUS_APPROVED: 'อนุมัติ',
    STATUS_REJECTED: 'ปฏิเสธ',
    STATUS_IMPLEMENTED: 'นำไปใช้',
    STATUS_CANCELLED: 'ถอนการส่ง',
    STATUS_DRAFT: 'ร่าง',
}

STEP_LABELS = {
    'submit': 'ส่งงาน',
    'assign': 'มอบหมาย',
    'supervisor': 'หัวหน้างาน',
    'admin': 'Admin Kaizen',
}

ACTION_LABELS = {
    'submitted': 'ส่งงานแล้ว',
    'assigned': 'มอบหมายผู้ตรวจ',
    'reassigned': 'เปลี่ยนผู้ตรวจ',
    'approved': 'อนุมัติ',
    'rejected': 'ปฏิเสธ',
    'returned': 'ส่งกลับแก้ไข',
    'forwarded': 'ส่งต่อ Admin',
    'implemented': 'นำไปใช้แล้ว',
    'resubmitted': 'ส่งใหม่หลังแก้ไข',
    'revised': 'แก้ไขเนื้อหา',
    'skipped': 'ข้ามขั้นตอน (ไม่มีหัวหน้า)',
    'self_assigned': 'เลือกหัวหน้าเอง',
    'withdrawn': 'ถอนการส่ง',
    'cancelled': 'ยกเลิกขั้นตอน',
    'pending': 'กำลังดำเนินการ',
}


def format_duration(seconds):
    """Human-readable Thai duration."""
    if seconds is None:
        return '—'
    seconds = max(0, int(seconds))
    if seconds == 0:
        return 'ทันที'
    if seconds < 60:
        return f'{seconds} วินาที'
    minutes = seconds // 60
    if minutes < 60:
        return f'{minutes} นาที'
    hours = minutes // 60
    rem_m = minutes % 60
    if hours < 24:
        return f'{hours} ชม. {rem_m} น.' if rem_m else f'{hours} ชม.'
    days = hours // 24
    rem_h = hours % 24
    return f'{days} วัน {rem_h} ชม.' if rem_h else f'{days} วัน'


def _now():
    return datetime.now()


def _complete_open_step(submission, step_type, action, actor_id, comment=None):
    """Complete the latest open step of a given type."""
    step = submission.workflow_steps.filter(
        KaizenWorkflowStep.step_type == step_type,
        KaizenWorkflowStep.completed_at.is_(None),
    ).order_by(KaizenWorkflowStep.started_at.desc()).first()
    if not step:
        return None
    now = _now()
    step.action = action
    step.actor_id = actor_id
    step.comment = comment
    step.completed_at = now
    if step.started_at:
        step.duration_seconds = int((now - step.started_at).total_seconds())
    return step


def _add_step(submission, step_type, action, actor_id=None, assignee_id=None,
              comment=None, started_at=None, completed_at=None, meta=None):
    now = _now()
    started = started_at or now
    completed = completed_at
    duration = None
    if completed and started:
        duration = int((completed - started).total_seconds())
    step = KaizenWorkflowStep(
        submission_id=submission.id,
        step_type=step_type,
        action=action,
        actor_id=actor_id,
        assignee_id=assignee_id,
        comment=comment,
        started_at=started,
        completed_at=completed,
        duration_seconds=duration,
        meta_json=json.dumps(meta, ensure_ascii=False) if meta else None,
    )
    db.session.add(step)
    return step


def _start_step(submission, step_type, assignee_id=None):
    return _add_step(submission, step_type, 'pending', assignee_id=assignee_id)


def _resolve_supervisor_for_user(user):
    """Default supervisor from user profile."""
    if not user or not user.kaizen_supervisor_id:
        return None
    sup = User.query.get(user.kaizen_supervisor_id)
    if not sup or not sup.is_active:
        return None
    if not sup.has_kaizen_supervisor_access:
        return None
    return sup


def _ensure_supervisor_access(user):
    if user and not user.has_kaizen_supervisor_access:
        user.can_review_kaizen = True


def _resolve_supervisors_for_user(user):
    """Default supervisor(s) from user profile — single primary supervisor."""
    sup = _resolve_supervisor_for_user(user)
    return [sup] if sup else []


def _sync_primary_supervisor_id(submission):
    """Keep legacy column in sync with first active assignee."""
    first = submission.assignees.filter_by(is_active=True).order_by(
        KaizenSubmissionAssignee.assigned_at.asc()
    ).first()
    submission.assigned_supervisor_id = first.user_id if first else None


def _is_assigned_supervisor(submission, user_id):
    if not user_id:
        return False
    return submission.assignees.filter_by(
        user_id=user_id, is_active=True
    ).first() is not None


def is_assigned_supervisor(submission, user_id):
    """Public check: user is an active assignee on this submission."""
    return _is_assigned_supervisor(submission, user_id)


def _set_assignees(submission, user_ids, actor_id, reactivate=False):
    """Replace active assignees with given user id list."""
    now = _now()
    user_ids = list(dict.fromkeys(int(uid) for uid in (user_ids or []) if uid))

    for row in submission.assignees.filter_by(is_active=True).all():
        row.is_active = False
        if not row.review_action:
            row.review_action = 'replaced'

    for uid in user_ids:
        existing = submission.assignees.filter_by(user_id=uid).first()
        if existing:
            existing.is_active = True
            existing.assigned_by_id = actor_id
            existing.assigned_at = now
            existing.reviewed_at = None
            existing.review_action = None
        else:
            db.session.add(KaizenSubmissionAssignee(
                submission_id=submission.id,
                user_id=uid,
                assigned_by_id=actor_id,
                assigned_at=now,
                is_active=True,
            ))

    _sync_primary_supervisor_id(submission)
    return user_ids


def get_assigned_supervisor_users(submission):
    return [
        row.user for row in submission.assignees.filter_by(is_active=True).all()
        if row.user
    ]


def submission_visible_to_supervisor_query(user_id):
    """Subquery filter: submissions assigned to supervisor."""
    return KaizenSubmission.id.in_(
        db.session.query(KaizenSubmissionAssignee.submission_id).filter(
            KaizenSubmissionAssignee.user_id == user_id,
            KaizenSubmissionAssignee.is_active.is_(True),
        )
    )


def _kaizen_admin_link(fragment=''):
    from flask import url_for
    base = url_for('kaizen_bp.kaizen_admin_dashboard')
    return base + (fragment or '')


def _supervisor_link(fragment=''):
    from flask import url_for
    base = url_for('kaizen_bp.kaizen_supervisor_dashboard')
    return base + (fragment or '')


def _my_submission_link(submission_id):
    from flask import url_for
    return url_for('kaizen_bp.kaizen_my') + f'#kz-{submission_id}'


def notify_user(user_id, title, message, link=None, notif_type='info'):
    if not user_id:
        return
    create_notification(user_id, title, message, link=link, notif_type=notif_type)


def notify_kaizen_admins(title, message, link=None, notif_type='warning'):
    """Broadcast to Kaizen admins (superadmin + kaizen app admins)."""
    link = link or _kaizen_admin_link('#submissionsSection')
    admins = User.query.filter(
        User.is_active.is_(True),
        db.or_(
            User.role == 'superadmin',
            db.and_(User.role == 'admin', User.can_manage_kaizen.is_(True)),
        ),
    ).all()
    for admin in admins:
        notify_user(admin.id, title, message, link=link, notif_type=notif_type)


def notify_supervisor(supervisor, submission, title=None, message=None):
    if not supervisor:
        return
    title = title or f'งาน Kaizen รอตรวจ: {submission.code}'
    message = message or f'{submission.title} — จาก {submission.user.name if submission.user else "ผู้ส่ง"}'
    notify_user(
        supervisor.id,
        title,
        message,
        link=_supervisor_link(f'?review={submission.id}'),
        notif_type='warning',
    )


def init_submission_workflow(submission, submitter, log_submit=True, supervisor_ids=None):
    """Route new/resubmitted work through supervisor then admin.

    supervisor_ids: list of user ids chosen by submitter (may be empty).
    When None, falls back to submitter profile default supervisor.
    """
    now = _now()

    for step in submission.workflow_steps.filter(KaizenWorkflowStep.completed_at.is_(None)).all():
        step.completed_at = now
        if step.action == 'pending':
            step.action = 'cancelled'
        if step.started_at:
            step.duration_seconds = int((now - step.started_at).total_seconds())

    user_chose_supervisors = supervisor_ids is not None
    if user_chose_supervisors:
        requested = [uid for uid in (supervisor_ids or []) if uid]
        supervisors = []
        for uid in requested:
            u = User.query.get(uid)
            if u and u.is_active and u.id != submitter.id:
                supervisors.append(u)
        sup_ids = [s.id for s in supervisors]
        # Fail loud: user picked someone but none survived filtering.
        if requested and not sup_ids:
            raise ValueError('หัวหน้าที่เลือกไม่ถูกต้องหรือถูกปิดใช้งาน กรุณาเลือกใหม่')
        assign_action = 'self_assigned'
    else:
        supervisors = _resolve_supervisors_for_user(submitter)
        sup_ids = [s.id for s in supervisors]
        assign_action = 'assigned'

    submission.supervisor_id = None
    submission.supervisor_comment = None
    submission.supervisor_reviewed_at = None
    submission.reviewer_id = None
    submission.reviewed_at = None
    submission.admin_comment = None
    submission.rejection_reason = None

    if log_submit:
        _add_step(
            submission, 'submit', 'submitted',
            actor_id=submitter.id,
            started_at=now, completed_at=now,
        )

    if sup_ids:
        for sup in supervisors:
            _ensure_supervisor_access(sup)
        submission.status = STATUS_PENDING_SUPERVISOR
        _set_assignees(submission, sup_ids, submitter.id)
        names = [s.name for s in supervisors]
        _add_step(
            submission, 'assign', assign_action,
            actor_id=submitter.id,
            assignee_id=sup_ids[0],
            started_at=now, completed_at=now,
            meta={'supervisor_names': names, 'supervisor_ids': sup_ids},
        )
        _start_step(submission, 'supervisor', assignee_id=sup_ids[0])
        for sup in supervisors:
            notify_supervisor(sup, submission)
    else:
        submission.status = STATUS_PENDING_ADMIN
        _set_assignees(submission, [], submitter.id)
        _add_step(
            submission, 'assign', 'skipped',
            actor_id=submitter.id,
            started_at=now, completed_at=now,
            comment='ไม่มีหัวหน้างานที่กำหนด — ส่งตรง Admin',
        )
        _start_step(submission, 'admin', assignee_id=None)
        notify_kaizen_admins(
            f'งาน Kaizen ใหม่: {submission.code}',
            f'{submission.title} — รอ Admin ตรวจ (ยังไม่มีหัวหน้างาน)',
        )


def assign_supervisors(submission, supervisor_ids, actor_id, comment=None):
    """Admin assigns one or more supervisors."""
    if submission.status == STATUS_CANCELLED:
        raise ValueError('งานถูกถอนแล้ว ไม่สามารถมอบหมายได้')
    now = _now()
    had_assignees = submission.assignees.filter_by(is_active=True).count() > 0

    submission.supervisor_id = None
    submission.supervisor_comment = None
    submission.supervisor_reviewed_at = None

    _complete_open_step(submission, 'supervisor', 'reassigned', actor_id, comment)
    _complete_open_step(submission, 'admin', 'reassigned', actor_id, comment)

    supervisor_ids = _set_assignees(submission, supervisor_ids, actor_id)
    supervisors = [User.query.get(uid) for uid in supervisor_ids]
    supervisors = [s for s in supervisors if s and s.is_active]

    for sup in supervisors:
        _ensure_supervisor_access(sup)

    names = [s.name for s in supervisors]
    action = 'reassigned' if had_assignees else 'assigned'
    _add_step(
        submission, 'assign', action,
        actor_id=actor_id,
        assignee_id=supervisor_ids[0] if supervisor_ids else None,
        started_at=now, completed_at=now,
        comment=comment,
        meta={'supervisor_names': names, 'supervisor_ids': supervisor_ids},
    )

    if supervisors:
        submission.status = STATUS_PENDING_SUPERVISOR
        _start_step(submission, 'supervisor', assignee_id=supervisor_ids[0])
        for sup in supervisors:
            notify_supervisor(
                sup, submission,
                title=f'มอบหมายตรวจ Kaizen: {submission.code}',
                message=f'Admin มอบหมายให้ตรวจ "{submission.title}"',
            )
    else:
        submission.status = STATUS_PENDING_ADMIN
        _start_step(submission, 'admin')
        notify_kaizen_admins(
            f'งาน Kaizen รอ Admin: {submission.code}',
            f'{submission.title} — ถอดหัวหน้าออกจากงาน',
        )


def assign_supervisor(submission, supervisor, actor_id, comment=None):
    """Backward-compatible single assign."""
    ids = [supervisor.id] if supervisor else []
    assign_supervisors(submission, ids, actor_id, comment)


def supervisor_review(submission, actor, action, comment=''):
    """Supervisor approve / reject / return."""
    if submission.status == STATUS_CANCELLED:
        raise ValueError('งานถูกถอนแล้ว')
    if submission.status != STATUS_PENDING_SUPERVISOR:
        raise ValueError('งานไม่อยู่ในขั้นตอนรอหัวหน้าตรวจ')
    if not _is_assigned_supervisor(submission, actor.id):
        if not actor.is_superadmin:
            raise ValueError('คุณไม่ใช่หัวหน้าที่ได้รับมอบหมาย')

    now = _now()
    submission.supervisor_id = actor.id
    submission.supervisor_comment = comment or None
    submission.supervisor_reviewed_at = now

    actor_row = submission.assignees.filter_by(user_id=actor.id, is_active=True).first()
    if actor_row:
        actor_row.reviewed_at = now
        actor_row.review_action = action if action != 'approve' else 'approved'

    for row in submission.assignees.filter_by(is_active=True).all():
        if row.user_id != actor.id:
            row.is_active = False
            row.review_action = 'skipped'
            row.reviewed_at = now

    submitter = submission.user

    if action == 'approve':
        _complete_open_step(submission, 'supervisor', 'approved', actor.id, comment)
        submission.status = STATUS_PENDING_ADMIN
        _start_step(submission, 'admin')
        notify_kaizen_admins(
            f'หัวหน้าอนุมัติแล้ว: {submission.code}',
            f'{submission.title} — พร้อมให้ Admin ให้คะแนน/อนุมัติ',
        )
        if submitter:
            notify_user(
                submitter.id,
                f'หัวหน้าอนุมัติแล้ว: {submission.code}',
                f'งาน "{submission.title}" ส่งต่อ Admin แล้ว',
                link=_my_submission_link(submission.id),
                notif_type='success',
            )
    elif action == 'reject':
        _complete_open_step(submission, 'supervisor', 'rejected', actor.id, comment)
        submission.status = STATUS_REJECTED
        submission.rejection_reason = comment or None
        submission.points = 0
        if submitter:
            notify_user(
                submitter.id,
                f'งานถูกปฏิเสธ: {submission.code}',
                comment or f'งาน "{submission.title}" ถูกปฏิเสธโดยหัวหน้างาน',
                link=_my_submission_link(submission.id),
                notif_type='danger',
            )
    elif action == 'return':
        _complete_open_step(submission, 'supervisor', 'returned', actor.id, comment)
        submission.status = STATUS_PENDING
        if submitter:
            notify_user(
                submitter.id,
                f'ส่งกลับแก้ไข: {submission.code}',
                comment or f'กรุณาแก้ไขงาน "{submission.title}"',
                link=_my_submission_link(submission.id),
                notif_type='warning',
            )
    else:
        raise ValueError('การดำเนินการไม่ถูกต้อง')


def _record_admin_decision(submission, action, actor_id, comment, now, prev_status, is_revision):
    """Complete the open admin step, or append a revision step after a decision."""
    if _complete_open_step(submission, 'admin', action, actor_id, comment):
        return
    _add_step(
        submission, 'admin', action,
        actor_id=actor_id,
        started_at=now, completed_at=now,
        comment=comment,
        meta={'revision': True, 'from_status': prev_status} if is_revision else None,
    )


def can_admin_edit_content(submission):
    """Admin may edit fields after a decision without restarting the workflow."""
    return bool(submission) and submission.status in ADMIN_CONTENT_EDITABLE_STATUSES


def admin_edit_content(submission, actor, comment=None):
    """Log an admin content revision; status and score stay as-is."""
    if submission.status == STATUS_CANCELLED:
        raise ValueError('งานถูกถอนแล้ว')
    if not can_admin_edit_content(submission):
        raise ValueError('แก้ไขเนื้อหาได้หลังอนุมัติ ปฏิเสธ หรือนำไปใช้แล้ว')
    now = _now()
    _add_step(
        submission, 'admin', 'revised',
        actor_id=actor.id,
        started_at=now, completed_at=now,
        comment=(comment or '').strip() or 'แก้ไขเนื้อหา',
    )


def admin_review(submission, actor, status, points, comment='', scores=None):
    """Final admin review, or revise score/status after a previous decision."""
    if submission.status == STATUS_CANCELLED:
        raise ValueError('งานถูกถอนแล้ว')
    can_review = submission.status in ADMIN_REVISABLE_STATUSES
    if not can_review and submission.status == STATUS_PENDING and submission.reviewer_id:
        can_review = True  # legacy return-for-edit
    if not can_review:
        raise ValueError('งานไม่อยู่ในขั้นตอนรอ Admin ตรวจ')

    now = _now()
    prev_status = submission.status
    prev_points = submission.points or 0
    is_revision = prev_status in (STATUS_APPROVED, STATUS_IMPLEMENTED, STATUS_REJECTED)
    next_points = points if status in (STATUS_APPROVED, STATUS_IMPLEMENTED) else 0

    submission.reviewer_id = actor.id
    submission.reviewed_at = now
    submission.admin_comment = comment or None
    submission.points = next_points
    if next_points == 0:
        submission.admin_score_breakdown = None
    elif scores:
        submission.admin_score_breakdown = json.dumps(scores, ensure_ascii=False)

    submitter = submission.user
    status_changed = prev_status != status
    points_changed = prev_points != next_points
    notify_decision = (not is_revision) or status_changed or points_changed

    if status == STATUS_PENDING:
        _record_admin_decision(
            submission, 'returned', actor.id, comment, now, prev_status, is_revision,
        )
        submission.status = STATUS_PENDING
        submission.implemented_at = None
        submission.rejection_reason = None
        if submitter:
            notify_user(
                submitter.id,
                f'Admin ส่งกลับแก้ไข: {submission.code}',
                comment or f'กรุณาแก้ไข "{submission.title}"',
                link=_my_submission_link(submission.id),
                notif_type='warning',
            )
        sups = get_assigned_supervisor_users(submission)
        if not sups and submission.assigned_supervisor:
            sups = [submission.assigned_supervisor]
        for sup in sups:
            notify_supervisor(
                sup, submission,
                title=f'งานถูกส่งกลับแก้ไข: {submission.code}',
                message=f'ผู้ส่งต้องแก้ไข "{submission.title}"',
            )
    elif status == STATUS_REJECTED:
        _record_admin_decision(
            submission, 'rejected', actor.id, comment, now, prev_status, is_revision,
        )
        submission.status = STATUS_REJECTED
        submission.rejection_reason = comment or None
        submission.implemented_at = None
        if submitter and notify_decision:
            notify_user(
                submitter.id,
                f'งานถูกปฏิเสธ: {submission.code}',
                comment or f'"{submission.title}" ถูกปฏิเสธ',
                link=_my_submission_link(submission.id),
                notif_type='danger',
            )
    elif status == STATUS_IMPLEMENTED:
        _record_admin_decision(
            submission, 'implemented', actor.id, comment, now, prev_status, is_revision,
        )
        submission.status = STATUS_IMPLEMENTED
        submission.implemented_at = submission.implemented_at or now
        submission.rejection_reason = None
        if submitter and notify_decision:
            notify_user(
                submitter.id,
                f'นำไปใช้แล้ว: {submission.code}',
                f'งาน "{submission.title}" ได้รับ {points} คะแนน',
                link=_my_submission_link(submission.id),
                notif_type='success',
            )
    elif status == STATUS_APPROVED:
        _record_admin_decision(
            submission, 'approved', actor.id, comment, now, prev_status, is_revision,
        )
        submission.status = STATUS_APPROVED
        submission.implemented_at = None
        submission.rejection_reason = None
        if submitter and notify_decision:
            notify_user(
                submitter.id,
                f'อนุมัติแล้ว: {submission.code}' if status_changed or not is_revision
                else f'อัปเดตคะแนน: {submission.code}',
                f'งาน "{submission.title}" ได้รับ {points} คะแนน',
                link=_my_submission_link(submission.id),
                notif_type='success',
            )
    else:
        raise ValueError('สถานะไม่ถูกต้อง')


def resubmit_after_edit(submission, submitter, supervisor_ids=None):
    """User saved edits after return — restart workflow."""
    if submission.status == STATUS_CANCELLED:
        raise ValueError('งานถูกถอนแล้ว ไม่สามารถส่งใหม่ได้')
    now = _now()
    _add_step(
        submission, 'submit', 'resubmitted',
        actor_id=submitter.id,
        started_at=now, completed_at=now,
    )
    init_submission_workflow(
        submission, submitter, log_submit=False, supervisor_ids=supervisor_ids,
    )


def can_user_withdraw(submission, user):
    """Owner may withdraw while workflow is still in review queue."""
    if not user or not submission:
        return False
    if submission.user_id != user.id:
        return False
    return submission.status in WITHDRAWABLE_STATUSES


def withdraw_submission(submission, actor, comment=None):
    """Submitter cancels / withdraws their own submission from the workflow."""
    if not can_user_withdraw(submission, actor):
        raise ValueError('ไม่สามารถถอนงานนี้ได้ (เฉพาะเจ้าของงานที่ยังอยู่ในขั้นตอนตรวจ)')

    now = _now()
    prev_status = submission.status
    notify_supervisor_ids = [
        row.user_id for row in submission.assignees.filter_by(is_active=True).all()
        if row.user_id
    ]

    for step in submission.workflow_steps.filter(KaizenWorkflowStep.completed_at.is_(None)).all():
        step.completed_at = now
        if step.action == 'pending':
            step.action = 'cancelled'
        if step.started_at:
            step.duration_seconds = int((now - step.started_at).total_seconds())

    _add_step(
        submission, 'submit', 'withdrawn',
        actor_id=actor.id,
        started_at=now, completed_at=now,
        comment=(comment or '').strip() or None,
    )

    for row in submission.assignees.filter_by(is_active=True).all():
        row.is_active = False
        if not row.review_action:
            row.review_action = 'withdrawn'

    _sync_primary_supervisor_id(submission)

    submission.status = STATUS_CANCELLED
    submission.points = 0
    submission.admin_score_breakdown = None
    submission.supervisor_id = None
    submission.supervisor_comment = None
    submission.supervisor_reviewed_at = None
    submission.reviewer_id = None
    submission.reviewed_at = None
    submission.admin_comment = None
    submission.rejection_reason = None

    title = f'ถอนงาน Kaizen: {submission.code}'
    message = f'{actor.name} ถอนการส่ง "{submission.title}"'
    for uid in notify_supervisor_ids:
        notify_user(
            uid, title, message,
            link=_supervisor_link(''),
            notif_type='info',
        )
    if prev_status == STATUS_PENDING_ADMIN:
        notify_kaizen_admins(title, message)


def workflow_to_dict(submission):
    """Serialize workflow steps for API/UI."""
    steps = submission.workflow_steps.order_by(KaizenWorkflowStep.started_at.asc()).all()
    items = []
    for s in steps:
        actor = s.actor.name if s.actor else None
        assignee = s.assignee.name if s.assignee else None
        items.append({
            'id': s.id,
            'step_type': s.step_type,
            'step_label': STEP_LABELS.get(s.step_type, s.step_type),
            'action': s.action,
            'action_label': ACTION_LABELS.get(s.action, s.action),
            'actor_id': s.actor_id,
            'actor_name': actor,
            'assignee_id': s.assignee_id,
            'assignee_name': assignee,
            'comment': s.comment or '',
            'started_at': s.started_at.strftime('%d/%m/%Y %H:%M') if s.started_at else '',
            'started_at_iso': s.started_at.isoformat() if s.started_at else '',
            'completed_at': s.completed_at.strftime('%d/%m/%Y %H:%M') if s.completed_at else '',
            'completed_at_iso': s.completed_at.isoformat() if s.completed_at else '',
            'duration': format_duration(s.duration_seconds),
            'duration_seconds': s.duration_seconds if s.duration_seconds is not None else (
                int((_now() - s.started_at).total_seconds()) if s.started_at and not s.completed_at else None
            ),
            'is_open': s.completed_at is None,
        })
    assignees = get_assigned_supervisor_users(submission)
    assignee_payload = [{
        'id': u.id,
        'name': u.name,
        'department': u.department or '',
    } for u in assignees]

    return {
        'status': submission.status,
        'status_label': STATUS_LABELS.get(submission.status, submission.status),
        'assigned_supervisors': assignee_payload,
        'assigned_supervisor': {
            'id': submission.assigned_supervisor_id,
            'name': ', '.join(u['name'] for u in assignee_payload) if assignee_payload else (
                submission.assigned_supervisor.name if submission.assigned_supervisor else ''
            ),
        },
        'supervisor_review': {
            'name': submission.supervisor.name if submission.supervisor else '',
            'comment': submission.supervisor_comment or '',
            'reviewed_at': submission.supervisor_reviewed_at.strftime('%d/%m/%Y %H:%M')
            if submission.supervisor_reviewed_at else '',
        },
        'admin_review': {
            'name': submission.reviewer.name if submission.reviewer else '',
            'comment': submission.admin_comment or '',
            'reviewed_at': submission.reviewed_at.strftime('%d/%m/%Y %H:%M')
            if submission.reviewed_at else '',
        },
        'steps': items,
    }
