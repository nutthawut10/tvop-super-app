"""
LMS extended features — routes and helpers (excluding email/LINE notify and PWA).
Registered onto lms_bp via register_lms_extensions().
"""
import csv
import io
import json
import re
import uuid
from markupsafe import Markup
from datetime import datetime, timedelta, date
from functools import wraps

from flask import (
    render_template, redirect, url_for, flash, request, jsonify,
    abort, Response, current_app, send_from_directory,
)
from flask_login import login_required, current_user
from sqlalchemy import func, desc, or_, and_
from sqlalchemy.exc import IntegrityError

from app import db
from app.models import (
    User, LMSCourse, LMSLesson, LMSEnrollment, LMSProgress, LMSCertificate,
    LMSCategory, LMSQuiz, LMSQuizQuestion, LMSQuizAttempt,
    LMSLearningPath, LMSPathCourse, LMSBadge, LMSUserBadge,
    LMSPathEnrollment, LMSPathCertificate,
    LMSDiscussion, LMSDiscussionReply, LMSCourseVersion,
    LMSAntiCheatEvent, LMSProctorSession, LMSQuestionBankItem, LMSQuestionTopic,
    AuditLog, log_action, get_setting,
)


# ── Decorators ──────────────────────────────────────────────

def lms_staff_required(f):
    @wraps(f)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated:
            return redirect(url_for('auth.login'))
        if not (current_user.has_lms_access or current_user.is_lms_hr_viewer
                or current_user.is_lms_author or current_user.is_lms_instructor):
            flash('ไม่มีสิทธิ์เข้าถึง', 'danger')
            return redirect(url_for('lms_bp.catalog'))
        return f(*args, **kwargs)
    return wrapped


def lms_full_admin_required(f):
    from app.lms_routes import lms_admin_required
    return lms_admin_required(f)


# ── Shared helpers ──────────────────────────────────────────

def prerequisite_met(user_id, course):
    if not course or not course.prerequisite_course_id:
        return True
    enr = LMSEnrollment.query.filter_by(
        user_id=user_id, course_id=course.prerequisite_course_id, status='completed'
    ).first()
    return enr is not None


def path_course_block_info(user_id, course_id):
    """If user is on a learning path, block until prior path course is completed."""
    path_links = LMSPathCourse.query.filter_by(course_id=course_id).all()
    if not path_links:
        return None
    for pc in path_links:
        if not LMSPathEnrollment.query.filter_by(user_id=user_id, path_id=pc.path_id).first():
            continue
        path_courses = LMSPathCourse.query.filter_by(path_id=pc.path_id).order_by(
            LMSPathCourse.order_index
        ).all()
        idx = next((i for i, x in enumerate(path_courses) if x.course_id == course_id), -1)
        if idx <= 0:
            continue
        prev_pc = path_courses[idx - 1]
        prev_done = LMSEnrollment.query.filter_by(
            user_id=user_id, course_id=prev_pc.course_id, status='completed'
        ).first()
        if not prev_done:
            prev_course = LMSCourse.query.get(prev_pc.course_id)
            path = LMSLearningPath.query.get(pc.path_id)
            if prev_course and path:
                return {
                    'path': path,
                    'previous_course': prev_course,
                    'message': f'กรุณาเรียนจบ "{prev_course.title}" ในเส้นทาง "{path.title}" ก่อน',
                }
    return None


def path_course_access_allowed(user_id, course_id):
    return path_course_block_info(user_id, course_id) is None


def publish_due_courses():
    """Publish courses whose scheduled_publish_at has passed."""
    now = datetime.now()
    due = LMSCourse.query.filter(
        LMSCourse.scheduled_publish_at.isnot(None),
        LMSCourse.scheduled_publish_at <= now,
        LMSCourse.is_published == False,
    ).all()
    if not due:
        return 0
    for course in due:
        course.is_published = True
        course.scheduled_publish_at = None
    db.session.commit()
    return len(due)


_LMS_HTML_TAG_ALLOW = frozenset({
    'p', 'br', 'strong', 'em', 'b', 'i', 'u', 'ul', 'ol', 'li',
    'h1', 'h2', 'h3', 'h4', 'blockquote', 'span', 'div', 'a', 'img',
})


def sanitize_lms_html(html):
    """Strip dangerous HTML from lesson article bodies (XSS mitigation)."""
    if not html:
        return Markup('')
    text = str(html)
    text = re.sub(r'<script\b[^>]*>.*?</script>', '', text, flags=re.I | re.S)
    text = re.sub(r'<style\b[^>]*>.*?</style>', '', text, flags=re.I | re.S)
    text = re.sub(r'<!--.*?-->', '', text, flags=re.S)
    text = re.sub(r'\s+on\w+\s*=\s*("[^"]*"|\'[^\']*\'|[^\s>]+)', '', text, flags=re.I)
    text = re.sub(r'javascript:\s*', '', text, flags=re.I)

    def _clean_tag(match):
        tag = match.group(0)
        m = re.match(r'</?(\w+)', tag, re.I)
        if not m or m.group(1).lower() not in _LMS_HTML_TAG_ALLOW:
            return ''
        return tag

    text = re.sub(r'</?[^>]+>', _clean_tag, text)
    return Markup(text)


def mandatory_for_user(user, course):
    if not course or not course.is_mandatory:
        return False
    if not user:
        return False
    if course.mandatory_targets_json:
        try:
            targets = json.loads(course.mandatory_targets_json)
            depts = [str(d).strip() for d in (targets.get('departments') or []) if str(d).strip()]
            pcs = [str(p).strip() for p in (targets.get('personal_classes') or []) if str(p).strip()]
            udept = (user.department or '').strip()
            ujob = (user.job_title or '').strip()
            if depts and udept not in depts:
                return False
            if pcs and ujob not in pcs:
                return False
        except (json.JSONDecodeError, TypeError):
            # Corrupt targeting JSON must not hide all enrollments from HR reports
            return True
    return True


def _mandatory_target_lists(course):
    """Return (departments, personal_classes); empty lists mean unrestricted."""
    if not course or not course.mandatory_targets_json:
        return [], []
    try:
        targets = json.loads(course.mandatory_targets_json)
        depts = [str(d).strip() for d in (targets.get('departments') or []) if str(d).strip()]
        pcs = [str(p).strip() for p in (targets.get('personal_classes') or []) if str(p).strip()]
        return depts, pcs
    except (json.JSONDecodeError, TypeError):
        return [], []


def _compliance_status(enrollment):
    if not enrollment:
        return 'not_enrolled'
    if enrollment.status == 'completed':
        return 'completed'
    if enrollment.is_overdue:
        return 'overdue'
    return 'in_progress'


def build_compliance_rows(department='', overdue_only=False, limit=500):
    """
    Build Compliance HR rows from:
      1) mandatory courses × targeted/enrolled users (incl. not yet enrolled)
      2) assigned enrollments that have a due_date (even if course is not marked mandatory)
    """
    dept = (department or '').strip()
    seen_pairs = set()
    rows = []

    def _append_row(user, course, enr, source):
        key = (user.id if user else None, course.id if course else None)
        if key in seen_pairs:
            return False
        status = _compliance_status(enr)
        is_od = bool(enr and enr.is_overdue)
        if overdue_only and not is_od:
            return False
        seen_pairs.add(key)
        rows.append({
            'enrollment': enr,
            'user': user,
            'course': course,
            'status': status,
            'is_overdue': is_od,
            'source': source,  # mandatory | assigned
        })
        return True

    # ── 1) Mandatory courses ──
    courses = LMSCourse.query.filter(
        LMSCourse.is_mandatory == True,
        LMSCourse.is_archived == False,
    ).order_by(LMSCourse.title).all()
    course_ids = [c.id for c in courses]
    enr_map = {}
    if course_ids:
        for e in LMSEnrollment.query.filter(LMSEnrollment.course_id.in_(course_ids)).all():
            enr_map[(e.user_id, e.course_id)] = e

    user_ids = {uid for (uid, _cid) in enr_map.keys()}
    has_targeted = any(_mandatory_target_lists(c)[0] or _mandatory_target_lists(c)[1] for c in courses)
    if has_targeted or dept:
        tq = User.query.filter(User.is_active == True)
        if dept:
            tq = tq.filter(User.department == dept)
        for u in tq.all():
            user_ids.add(u.id)

    users = []
    if user_ids:
        uq = User.query.filter(User.id.in_(list(user_ids)))
        if dept:
            uq = uq.filter(User.department == dept)
        users = uq.order_by(User.name).all()

    for course in courses:
        depts, pcs = _mandatory_target_lists(course)
        scoped = bool(depts or pcs or dept)
        for user in users:
            if not mandatory_for_user(user, course):
                continue
            enr = enr_map.get((user.id, course.id))
            if not scoped and enr is None:
                continue
            _append_row(user, course, enr, 'mandatory')
            if limit and len(rows) >= limit:
                return rows, _compliance_department_options()

    # ── 2) Assigned enrollments with due dates ──
    aq = db.session.query(LMSEnrollment, User, LMSCourse).join(
        User, User.id == LMSEnrollment.user_id
    ).join(LMSCourse, LMSCourse.id == LMSEnrollment.course_id).filter(
        LMSEnrollment.enrollment_source == 'assigned',
        LMSEnrollment.due_date.isnot(None),
        LMSCourse.is_archived == False,
    )
    if dept:
        aq = aq.filter(User.department == dept)
    if overdue_only:
        # Incomplete + due calendar day already passed
        aq = aq.filter(
            LMSEnrollment.status != 'completed',
            func.date(LMSEnrollment.due_date) < date.today(),
        )
    assigned_rows = aq.order_by(User.name, LMSEnrollment.due_date).all()
    for enr, user, course in assigned_rows:
        _append_row(user, course, enr, 'assigned')
        if limit and len(rows) >= limit:
            break

    # Stable sort: overdue first, then by name
    rows.sort(key=lambda r: (
        0 if r.get('is_overdue') else 1,
        (r['user'].name or '') if r.get('user') else '',
        (r['course'].title or '') if r.get('course') else '',
    ))
    if limit:
        rows = rows[:limit]
    return rows, _compliance_department_options()


def _compliance_department_options():
    """Departments useful for compliance filters (mandatory + assigned-due + active)."""
    seen = set()
    out = []
    q1 = db.session.query(User.department).join(
        LMSEnrollment, LMSEnrollment.user_id == User.id
    ).join(LMSCourse, LMSCourse.id == LMSEnrollment.course_id).filter(
        or_(
            LMSCourse.is_mandatory == True,
            and_(
                LMSEnrollment.enrollment_source == 'assigned',
                LMSEnrollment.due_date.isnot(None),
            ),
        ),
        LMSCourse.is_archived == False,
        User.department.isnot(None),
        User.department != '',
    ).distinct().all()
    q2 = db.session.query(User.department).filter(
        User.is_active == True,
        User.department.isnot(None),
        User.department != '',
    ).distinct().all()
    for chunk in (q1, q2):
        for (d,) in chunk:
            if d and d not in seen:
                seen.add(d)
                out.append(d)
    out.sort()
    return out


def course_visible_extended(course):
    if not course or course.is_archived:
        return False
    if course.scheduled_publish_at and course.scheduled_publish_at > datetime.now():
        return False
    return course.is_published


def log_anticheat_event(user_id, event_type, course_id=None, lesson_id=None, details=None, severity='warning'):
    """Persist anti-cheat incident with light rate-limiting."""
    try:
        if lesson_id and not course_id:
            lesson = LMSLesson.query.get(lesson_id)
            if lesson:
                course_id = lesson.course_id

        cutoff = datetime.now() - timedelta(seconds=25)
        recent = LMSAntiCheatEvent.query.filter(
            LMSAntiCheatEvent.user_id == user_id,
            LMSAntiCheatEvent.event_type == event_type,
            LMSAntiCheatEvent.lesson_id == lesson_id,
            LMSAntiCheatEvent.created_at >= cutoff,
        ).first()
        if recent:
            return recent

        ev = LMSAntiCheatEvent(
            user_id=user_id, course_id=course_id, lesson_id=lesson_id,
            event_type=event_type,
            details_json=json.dumps(details, ensure_ascii=False) if details else None,
            severity=severity,
        )
        db.session.add(ev)
        db.session.commit()
        return ev
    except Exception:
        db.session.rollback()
        return None


ANTICHEAT_EVENT_LABELS = {
    'tab_switch': 'สลับแท็บ / ออกจากหน้า',
    'multi_tab': 'เปิดหลายแท็บ',
    'idle_timeout': 'ไม่มีการใช้งาน',
    'devtools': 'เปิด DevTools',
    'heartbeat_cheat': 'เวลาเรียนไม่สัมพันธ์',
    'proctor_photo': 'ยืนยันตัวตน (รูป)',
    'verify_timeout': 'หมดเวลายืนยันตน',
    'verify_fail': 'ตอบคำถามยืนยันผิด',
    'pip_blocked': 'Picture-in-Picture',
    'fullscreen_exit': 'ออกจาก Fullscreen',
}


CLIENT_ANTICHEAT_EVENTS = frozenset({
    'tab_switch', 'multi_tab', 'idle_timeout', 'devtools',
    'verify_timeout', 'verify_fail', 'pip_blocked', 'fullscreen_exit',
})

_ANTICHEAT_DETAIL_VALUE_LABELS = {
    'leave': 'ออกจากหน้า',
    'blocked': 'ถูกบล็อก',
    'detected': 'ตรวจพบ',
}

_ANTICHEAT_DETAIL_KEY_LABELS = {
    'action': 'การกระทำ',
    'flags': 'ครั้งที่สงสัย',
    'client_delta': 'เวลา client (วิ)',
    'elapsed': 'เวลาจริง (วิ)',
    'minutes': 'นาที',
    'round': 'รอบ',
    'path': 'ไฟล์',
}


def format_anticheat_details(details_json):
    """Human-readable one-line summary from stored JSON."""
    if not details_json:
        return ''
    try:
        data = json.loads(details_json)
    except (TypeError, ValueError, json.JSONDecodeError):
        return str(details_json)[:60]
    if not isinstance(data, dict):
        return str(data)[:60]
    parts = []
    for key, value in data.items():
        label = _ANTICHEAT_DETAIL_KEY_LABELS.get(key, key)
        if isinstance(value, bool):
            text = 'ใช่' if value else 'ไม่'
        elif isinstance(value, (int, float)):
            text = str(int(value)) if float(value).is_integer() else f'{value:.1f}'
        else:
            text = _ANTICHEAT_DETAIL_VALUE_LABELS.get(str(value), str(value))
        parts.append(f'{label}: {text}')
    return ' · '.join(parts)


def truncate_text(text, max_len=42):
    text = (text or '').strip()
    if len(text) <= max_len:
        return text
    return text[: max_len - 1].rstrip() + '…'


def _recent_notification_exists(user_id, title, hours=20):
    """Avoid duplicate in-app reminders on every dashboard visit."""
    from app.models import LMSNotification
    cutoff = datetime.now() - timedelta(hours=hours)
    return LMSNotification.query.filter(
        LMSNotification.to_user_id == user_id,
        LMSNotification.title == title,
        LMSNotification.created_at >= cutoff,
    ).first() is not None


def send_due_date_reminders(user_id):
    """In-app reminders for upcoming/overdue assignments (no email)."""
    from app.lms_routes import create_lms_notification
    now = datetime.now()
    enrollments = LMSEnrollment.query.filter_by(user_id=user_id, status='in_progress').filter(
        LMSEnrollment.due_date.isnot(None)
    ).all()
    for enr in enrollments:
        if not enr.due_date:
            continue
        days_left = (enr.due_date.date() - now.date()).days
        course = LMSCourse.query.get(enr.course_id)
        if not course:
            continue
        if days_left in (7, 3, 1):
            title = f'ใกล้ครบกำหนด: {course.title}'
            if _recent_notification_exists(user_id, title):
                continue
            create_lms_notification(
                title=title,
                message=f'เหลืออีก {days_left} วัน (ครบ {enr.due_date.strftime("%d/%m/%Y")})',
                type='warning', target='user', to_user_id=user_id,
                action_url=url_for('lms_bp.course_detail', course_id=course.id),
            )
        elif enr.is_overdue:
            title = f'เกินกำหนด: {course.title}'
            if _recent_notification_exists(user_id, title):
                continue
            create_lms_notification(
                title=title,
                message='กรุณาเรียนให้จบโดยเร็ว',
                type='warning', target='user', to_user_id=user_id,
                action_url=url_for('lms_bp.course_detail', course_id=course.id),
            )


def recommend_courses(user_id, limit=6):
    completed_ids = {e.course_id for e in LMSEnrollment.query.filter_by(
        user_id=user_id, status='completed').all()}
    enrolled_ids = {e.course_id for e in LMSEnrollment.query.filter_by(user_id=user_id).all()}
    user = User.query.get(user_id)
    q = LMSCourse.query.filter(
        LMSCourse.is_published == True,
        LMSCourse.is_archived == False,
        ~LMSCourse.id.in_(enrolled_ids) if enrolled_ids else True,
    )
    if user and user.job_title:
        path_course_ids = set()
        for path in LMSLearningPath.query.filter_by(is_published=True).all():
            pcs = (path.target_personal_classes or '').split(',')
            if user.job_title in [p.strip() for p in pcs if p.strip()]:
                for pc in path.path_courses:
                    path_course_ids.add(pc.course_id)
        if path_course_ids:
            q = q.filter(LMSCourse.id.in_(path_course_ids))
    courses = q.order_by(desc(LMSCourse.created_at)).limit(limit * 2).all()
    out = []
    for c in courses:
        if c.id in completed_ids:
            continue
        out.append(c)
        if len(out) >= limit:
            break
    return out


def snapshot_course(course):
    lessons = [{
        'id': l.id,
        'title': l.title, 'description': l.description, 'video_url': l.video_url,
        'video_type': l.video_type, 'duration_minutes': l.duration_minutes,
        'order_index': l.order_index, 'is_preview': l.is_preview,
        'content_type': getattr(l, 'content_type', 'video'),
        'article_body': getattr(l, 'article_body', None),
        'document_path': getattr(l, 'document_path', None),
        'external_url': getattr(l, 'external_url', None),
        'resources_json': getattr(l, 'resources_json', None),
        'checklist_json': getattr(l, 'checklist_json', None),
        'thumbnail_url': getattr(l, 'thumbnail_url', None),
        'video_duration_seconds': getattr(l, 'video_duration_seconds', None),
    } for l in course.lessons]
    quizzes = []
    for q in LMSQuiz.query.filter_by(course_id=course.id).order_by(LMSQuiz.id).all():
        quizzes.append({
            'lesson_id': q.lesson_id,
            'quiz_type': q.quiz_type,
            'title': q.title,
            'description': q.description,
            'time_limit_minutes': q.time_limit_minutes,
            'passing_score': q.passing_score,
            'max_attempts': q.max_attempts,
            'is_required': q.is_required,
            'randomize_mode': getattr(q, 'randomize_mode', 'none'),
            'is_active': q.is_active,
            'questions': [{
                'question_text': qq.question_text,
                'option_a': qq.option_a,
                'option_b': qq.option_b,
                'option_c': qq.option_c,
                'option_d': qq.option_d,
                'correct_answer': qq.correct_answer,
                'question_type': getattr(qq, 'question_type', 'mc_single'),
                'correct_answers_json': getattr(qq, 'correct_answers_json', None),
                'bank_category': getattr(qq, 'bank_category', None),
                'bank_item_id': getattr(qq, 'bank_item_id', None),
                'explanation': getattr(qq, 'explanation', None),
                'order_index': qq.order_index,
            } for qq in (q.questions or [])],
        })
    return json.dumps({
        'title': course.title, 'description': course.description,
        'short_description': course.short_description,
        'difficulty': course.difficulty, 'estimated_hours': course.estimated_hours,
        'is_mandatory': getattr(course, 'is_mandatory', False),
        'is_featured': getattr(course, 'is_featured', False),
        'prerequisite_course_id': getattr(course, 'prerequisite_course_id', None),
        'mandatory_targets_json': getattr(course, 'mandatory_targets_json', None),
        'lessons': lessons,
        'quizzes': quizzes,
    }, ensure_ascii=False)


def _clone_course_quizzes(src_course, clone_course, lesson_id_map):
    """Copy quizzes + questions from src to clone; remap lesson_* quiz types and lesson_id."""
    for q in LMSQuiz.query.filter_by(course_id=src_course.id).order_by(LMSQuiz.id).all():
        qtype = q.quiz_type or 'post_test'
        new_lesson_id = None
        if q.lesson_id and q.lesson_id in lesson_id_map:
            new_lesson_id = lesson_id_map[q.lesson_id]
        if qtype.startswith('lesson_'):
            try:
                old_lid = int(qtype.split('_', 1)[1])
            except (TypeError, ValueError):
                old_lid = None
            if old_lid and old_lid in lesson_id_map:
                qtype = f'lesson_{lesson_id_map[old_lid]}'
                new_lesson_id = lesson_id_map[old_lid]
        new_quiz = LMSQuiz(
            course_id=clone_course.id,
            lesson_id=new_lesson_id,
            quiz_type=qtype,
            title=q.title,
            description=q.description,
            time_limit_minutes=q.time_limit_minutes,
            passing_score=q.passing_score,
            max_attempts=q.max_attempts,
            is_required=q.is_required,
            randomize_mode=getattr(q, 'randomize_mode', 'none') or 'none',
            is_active=bool(q.is_active),
        )
        db.session.add(new_quiz)
        db.session.flush()
        for qq in (q.questions or []):
            db.session.add(LMSQuizQuestion(
                quiz_id=new_quiz.id,
                question_text=qq.question_text,
                option_a=qq.option_a,
                option_b=qq.option_b,
                option_c=qq.option_c,
                option_d=qq.option_d,
                correct_answer=qq.correct_answer,
                question_type=getattr(qq, 'question_type', 'mc_single') or 'mc_single',
                correct_answers_json=getattr(qq, 'correct_answers_json', None),
                bank_category=getattr(qq, 'bank_category', None),
                bank_item_id=getattr(qq, 'bank_item_id', None),
                explanation=getattr(qq, 'explanation', None),
                order_index=qq.order_index or 0,
            ))


def save_course_version(course, user_id):
    last = LMSCourseVersion.query.filter_by(course_id=course.id).order_by(
        desc(LMSCourseVersion.version_num)).first()
    num = (last.version_num + 1) if last else 1
    v = LMSCourseVersion(
        course_id=course.id, version_num=num,
        snapshot_json=snapshot_course(course), created_by=user_id,
    )
    db.session.add(v)
    db.session.commit()
    return v


def issue_path_certificate(user_id, path_id):
    existing = LMSPathCertificate.query.filter_by(user_id=user_id, path_id=path_id).first()
    if existing:
        return existing
    path = LMSLearningPath.query.get(path_id)
    if not path:
        return None
    course_ids = [pc.course_id for pc in path.path_courses]
    if not course_ids:
        return None
    done = LMSEnrollment.query.filter(
        LMSEnrollment.user_id == user_id,
        LMSEnrollment.course_id.in_(course_ids),
        LMSEnrollment.status == 'completed',
    ).count()
    if done < len(course_ids):
        return None
    cert = LMSPathCertificate(
        user_id=user_id, path_id=path_id,
        cert_code='LP-' + uuid.uuid4().hex[:10].upper(),
    )
    db.session.add(cert)
    pe = LMSPathEnrollment.query.filter_by(user_id=user_id, path_id=path_id).first()
    if pe:
        pe.status = 'completed'
        pe.completed_at = datetime.now()
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return LMSPathCertificate.query.filter_by(user_id=user_id, path_id=path_id).first()
    return cert


def award_badges_from_db(user_id):
    from app.lms_routes import create_lms_notification
    awarded = []
    for badge in LMSBadge.query.filter_by(is_active=True).all():
        if LMSUserBadge.query.filter_by(user_id=user_id, badge_id=badge.id).first():
            continue
        if _badge_criteria_met(user_id, badge):
            db.session.add(LMSUserBadge(user_id=user_id, badge_id=badge.id))
            awarded.append(badge.name)
            create_lms_notification(
                title=f'ได้รับ Badge: {badge.name}',
                message=badge.description or badge.name,
                type='badge', icon=badge.icon, color=badge.color,
                target='user', to_user_id=user_id,
                action_url=url_for('lms_bp.my_courses'),
            )
    if awarded:
        db.session.commit()
    return awarded


def _badge_criteria_met(user_id, badge):
    ct = badge.criteria_type or 'courses_count'
    val = badge.criteria_value or '1'
    try:
        n = int(val)
    except ValueError:
        n = 1
    if ct == 'courses_count':
        return LMSEnrollment.query.filter_by(user_id=user_id, status='completed').count() >= n
    if ct == 'category_complete':
        cat_id = int(val)
        courses = LMSCourse.query.filter_by(category_id=cat_id, is_published=True).all()
        if not courses:
            return False
        done = sum(1 for c in courses if LMSEnrollment.query.filter_by(
            user_id=user_id, course_id=c.id, status='completed').first())
        return done >= len(courses)
    if ct == 'quiz_pass':
        return LMSQuizAttempt.query.filter_by(user_id=user_id, passed=True).count() >= n
    return False


def parse_bank_question_form(form):
    """Parse shared question form fields for bank add/edit."""
    qtype = form.get('question_type', 'mc_single') or 'mc_single'
    if qtype not in ('mc_single', 'mc_multi', 'true_false'):
        qtype = 'mc_single'
    correct_multi = form.getlist('correct_answers_multi')
    correct_answers_json = None
    correct_answer = (form.get('correct_answer') or 'a').lower()
    if qtype == 'mc_multi':
        correct_answers_json = json.dumps(sorted(set(x.lower() for x in correct_multi if x)))
        correct_answer = correct_multi[0].lower() if correct_multi else 'a'
    return {
        'question_type': qtype,
        'question_text': (form.get('question_text') or '').strip(),
        'option_a': form.get('option_a', ''),
        'option_b': form.get('option_b', ''),
        'option_c': form.get('option_c', ''),
        'option_d': form.get('option_d', ''),
        'correct_answer': correct_answer,
        'correct_answers_json': correct_answers_json,
        'explanation': form.get('explanation', ''),
        'course_id': form.get('course_id', type=int) or None,
        'topic_id': form.get('topic_id', type=int) or None,
    }


def apply_bank_fields(item, data):
    item.question_type = data['question_type']
    item.question_text = data['question_text']
    item.option_a = data['option_a']
    item.option_b = data['option_b']
    item.option_c = data['option_c']
    item.option_d = data['option_d']
    item.correct_answer = data['correct_answer']
    item.correct_answers_json = data['correct_answers_json']
    item.explanation = data['explanation']
    item.course_id = data['course_id']
    item.topic_id = data['topic_id']


def quiz_question_to_bank_item(question, course_id, created_by=None, topic_id=None):
    """Copy an inline quiz question into the bank and link it."""
    item = LMSQuestionBankItem(
        course_id=course_id,
        topic_id=topic_id,
        category=question.bank_category,
        question_text=question.question_text,
        question_type=question.question_type or 'mc_single',
        option_a=question.option_a,
        option_b=question.option_b,
        option_c=question.option_c,
        option_d=question.option_d,
        correct_answer=question.correct_answer,
        correct_answers_json=question.correct_answers_json,
        explanation=question.explanation,
        created_by=created_by,
    )
    db.session.add(item)
    db.session.flush()
    question.bank_item_id = item.id
    if item.topic and not question.bank_category:
        question.bank_category = item.topic.name
    return item


def migrate_quiz_questions_to_bank(quiz, created_by=None):
    """Move legacy inline questions into the bank for one quiz."""
    moved = 0
    for q in quiz.questions:
        if q.bank_item_id:
            continue
        quiz_question_to_bank_item(q, quiz.course_id, created_by=created_by)
        moved += 1
    return moved


def copy_bank_item_to_quiz(bank_item, quiz, order_index):
    from app.models import LMSQuizQuestion
    topic_label = bank_item.topic.name if bank_item.topic else (bank_item.category or '')
    q = LMSQuizQuestion(
        quiz_id=quiz.id,
        question_text=bank_item.question_text,
        question_type=bank_item.question_type or 'mc_single',
        option_a=bank_item.option_a,
        option_b=bank_item.option_b,
        option_c=bank_item.option_c or '',
        option_d=bank_item.option_d or '',
        correct_answer=bank_item.correct_answer,
        correct_answers_json=bank_item.correct_answers_json,
        explanation=bank_item.explanation,
        bank_category=topic_label,
        bank_item_id=bank_item.id,
        order_index=order_index,
    )
    db.session.add(q)
    return q


def grade_question(q, selected_raw):
    qtype = getattr(q, 'question_type', None) or 'mc_single'
    if qtype == 'true_false':
        return (selected_raw or '').lower().strip() == (q.correct_answer or '').lower()
    if qtype == 'mc_multi':
        try:
            correct = set(json.loads(q.correct_answers_json or '[]'))
        except json.JSONDecodeError:
            correct = set((q.correct_answer or '').split(','))
        selected = set((selected_raw or '').split(',')) if selected_raw else set()
        return selected == correct
    return (selected_raw or '').lower().strip() == (q.correct_answer or '').lower()


def leaderboard_data(month_only=True, department=None, pc=None, limit=20):
    now = datetime.now()
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    quiz_sq = db.session.query(
        LMSQuizAttempt.user_id.label('user_id'),
        func.coalesce(func.sum(LMSQuizAttempt.score_percent), 0).label('quiz_pts'),
    )
    if month_only:
        quiz_sq = quiz_sq.filter(LMSQuizAttempt.completed_at >= month_start)
    quiz_sq = quiz_sq.group_by(LMSQuizAttempt.user_id).subquery()

    q = db.session.query(
        User.id, User.name, User.department, User.job_title,
        func.count(LMSProgress.id).label('lessons_done'),
        func.coalesce(quiz_sq.c.quiz_pts, 0).label('quiz_pts'),
    ).join(LMSProgress, LMSProgress.user_id == User.id).outerjoin(
        quiz_sq, quiz_sq.c.user_id == User.id
    ).filter(
        LMSProgress.status == 'completed',
        User.leaderboard_opt_out == False,
        User.is_active == True,
    )
    if month_only:
        q = q.filter(LMSProgress.completed_at >= month_start)
    if department:
        q = q.filter(User.department == department)
    if pc:
        q = q.filter(User.job_title == pc)
    rows = q.group_by(User.id).order_by(desc('lessons_done')).limit(limit).all()
    return [{
        'user_id': r.id, 'name': r.name, 'department': r.department,
        'pc': r.job_title,
        'score': int(r.lessons_done) * 10 + int(r.quiz_pts or 0) // 10,
        'lessons_done': r.lessons_done,
    } for r in rows]


def lms_media_url(path):
    """Resolve static paths, /static/ prefixes, or external URLs for templates."""
    if not path:
        return ''
    path = str(path).strip()
    if path.startswith(('http://', 'https://', '//')):
        return path
    if path.startswith('/static/'):
        path = path[len('/static/'):]
    elif path.startswith('static/'):
        path = path[len('static/'):]
    return url_for('static', filename=path.lstrip('/'))


# ── Route registration ──────────────────────────────────────

def register_lms_extensions(bp):

    @bp.app_template_filter('ac_details')
    def _ac_details_filter(value):
        return format_anticheat_details(value)

    @bp.app_template_filter('ac_truncate')
    def _ac_truncate_filter(value, max_len=42):
        return truncate_text(value, max_len)

    @bp.route('/lms/dashboard')
    @login_required
    def learner_dashboard():
        send_due_date_reminders(current_user.id)
        uid = current_user.id
        mandatory = []
        for c in LMSCourse.query.filter_by(is_published=True, is_mandatory=True, is_archived=False).all():
            if mandatory_for_user(current_user, c):
                enr = LMSEnrollment.query.filter_by(user_id=uid, course_id=c.id).first()
                if not enr or enr.status != 'completed':
                    mandatory.append({'course': c, 'enrollment': enr})

        in_progress = LMSEnrollment.query.filter_by(user_id=uid, status='in_progress').order_by(
            LMSEnrollment.enrolled_at.desc()).all()
        overdue = [e for e in in_progress if e.is_overdue]
        due_soon = [e for e in in_progress if e.due_date and not e.is_overdue
                    and (e.due_date - datetime.now()).days <= 7]
        completed_count = LMSEnrollment.query.filter_by(user_id=uid, status='completed').count()
        badges = LMSUserBadge.query.filter_by(user_id=uid).order_by(LMSUserBadge.earned_at.desc()).limit(8).all()
        recommendations = recommend_courses(uid, 4)
        path_enrollments = LMSPathEnrollment.query.filter_by(user_id=uid).all()

        return render_template('lms_dashboard.html',
                               mandatory=mandatory, in_progress=in_progress,
                               overdue=overdue, due_soon=due_soon,
                               completed_count=completed_count, badges=badges,
                               recommendations=recommendations,
                               path_enrollments=path_enrollments)

    @bp.route('/lms/verify-cert', methods=['GET', 'POST'])
    def verify_certificate():
        result = None
        if request.method == 'POST':
            code = (request.form.get('cert_code') or '').strip().upper()
            cert = LMSCertificate.query.filter_by(cert_code=code).first()
            if not cert:
                pc = LMSPathCertificate.query.filter_by(cert_code=code).first()
                if pc:
                    result = {'type': 'path', 'cert': pc, 'user': pc.user, 'path': pc.path}
                else:
                    flash('ไม่พบใบประกาศ', 'warning')
            else:
                result = {'type': 'course', 'cert': cert, 'user': cert.user, 'course': cert.course}
        return render_template('lms_verify_cert.html', result=result)

    @bp.route('/lms/preview/<token>')
    def course_preview(token):
        course = LMSCourse.query.filter_by(preview_token=token).first_or_404()
        if not current_user.is_authenticated:
            return redirect(url_for('auth.login', next=request.url))
        if not (current_user.has_lms_access or current_user.is_lms_author
                or current_user.is_lms_instructor):
            flash('ไม่มีสิทธิ์ดูตัวอย่างหลักสูตร', 'warning')
            return redirect(url_for('lms_bp.catalog'))
        lessons = sorted(course.lessons, key=lambda x: x.order_index)
        return render_template('lms_course_preview.html', course=course, lessons=lessons)

    @bp.route('/lms/course/<int:course_id>/discussions', methods=['GET', 'POST'])
    @login_required
    def course_discussions(course_id):
        course = LMSCourse.query.get_or_404(course_id)
        enr = LMSEnrollment.query.filter_by(user_id=current_user.id, course_id=course_id).first()
        if request.method == 'POST':
            if not enr:
                flash('ต้องลงทะเบียนก่อนตั้งคำถาม', 'warning')
                return redirect(url_for('lms_bp.course_discussions', course_id=course_id))
            t = LMSDiscussion(
                course_id=course_id, user_id=current_user.id,
                title=request.form.get('title', '').strip()[:300],
                body=request.form.get('body', '').strip(),
                lesson_id=request.form.get('lesson_id', type=int),
            )
            if t.title and t.body:
                db.session.add(t)
                db.session.commit()
                flash('ตั้งคำถามแล้ว', 'success')
            return redirect(url_for('lms_bp.course_discussions', course_id=course_id))
        if not enr and not (current_user.has_lms_access or current_user.is_lms_instructor):
            flash('ต้องลงทะเบียนหลักสูตรก่อนดูกระดานถาม-ตอบ', 'warning')
            return redirect(url_for('lms_bp.course_detail', course_id=course_id))
        threads = LMSDiscussion.query.filter_by(course_id=course_id).order_by(
            desc(LMSDiscussion.is_pinned), desc(LMSDiscussion.created_at)).all()
        return render_template('lms_discussions.html', course=course, threads=threads, enrollment=enr)

    @bp.route('/lms/discussion/<int:thread_id>/reply', methods=['POST'])
    @login_required
    def discussion_reply(thread_id):
        thread = LMSDiscussion.query.get_or_404(thread_id)
        enr = LMSEnrollment.query.filter_by(
            user_id=current_user.id, course_id=thread.course_id
        ).first()
        is_staff = current_user.has_lms_access or current_user.is_lms_instructor
        if not enr and not is_staff:
            flash('ต้องลงทะเบียนหลักสูตรก่อนตอบกระทู้', 'warning')
            return redirect(url_for('lms_bp.course_discussions', course_id=thread.course_id))
        body = request.form.get('body', '').strip()
        if not body:
            flash('กรุณากรอกข้อความ', 'warning')
            return redirect(url_for('lms_bp.course_discussions', course_id=thread.course_id))
        is_inst = current_user.is_lms_instructor or current_user.has_lms_access
        db.session.add(LMSDiscussionReply(
            thread_id=thread_id, user_id=current_user.id,
            body=body, is_instructor=is_inst,
        ))
        if is_inst:
            thread.is_resolved = 'resolve' in request.form
        db.session.commit()
        return redirect(url_for('lms_bp.course_discussions', course_id=thread.course_id))

    @bp.route('/lms/path/<int:path_id>/enroll', methods=['POST'])
    @login_required
    def enroll_learning_path(path_id):
        from app.lms_routes import _user_can_access_learning_path
        path = LMSLearningPath.query.get_or_404(path_id)
        if not path.is_published:
            abort(404)
        if not _user_can_access_learning_path(path, current_user):
            flash('คุณไม่มีสิทธิ์ลงทะเบียนเส้นทางนี้', 'warning')
            return redirect(url_for('lms_bp.learning_paths'))
        existing = LMSPathEnrollment.query.filter_by(user_id=current_user.id, path_id=path_id).first()
        if not existing:
            try:
                db.session.add(LMSPathEnrollment(user_id=current_user.id, path_id=path_id))
                db.session.commit()
                flash(f'ลงทะเบียนเส้นทาง "{path.title}" แล้ว', 'success')
            except IntegrityError:
                db.session.rollback()
        return redirect(url_for('lms_bp.learning_paths'))

    @bp.route('/lms/api/recommendations')
    @login_required
    def api_recommendations():
        courses = recommend_courses(current_user.id, 6)
        return jsonify([{'id': c.id, 'title': c.title, 'url': url_for('lms_bp.course_detail', course_id=c.id)} for c in courses])

    @bp.route('/lms/proctor/start', methods=['POST'])
    @login_required
    def proctor_start():
        from app.lms_routes import _lesson_progress_access
        data = request.get_json() or {}
        lesson_id = int(data.get('lesson_id', 0))
        _, access_err = _lesson_progress_access(lesson_id, current_user.id)
        if access_err:
            return jsonify({'error': access_err}), 403
        ps = LMSProctorSession(
            user_id=current_user.id, lesson_id=lesson_id,
            device_fingerprint=(data.get('fingerprint') or '')[:128],
            ip_address=request.remote_addr,
            fullscreen_ok=bool(data.get('fullscreen')),
        )
        db.session.add(ps)
        db.session.commit()
        return jsonify({'session_id': ps.id})

    @bp.route('/lms/proctor/verify', methods=['POST'])
    @login_required
    def proctor_verify_photo():
        from app.lms_upload import save_lms_image
        from app.lms_routes import _lesson_progress_access
        lesson_id = request.form.get('lesson_id', type=int)
        if not lesson_id:
            return jsonify({'ok': False, 'error': 'lesson_id required'}), 400
        _, access_err = _lesson_progress_access(lesson_id, current_user.id)
        if access_err:
            return jsonify({'ok': False, 'error': access_err}), 403
        file = request.files.get('photo')
        path = save_lms_image(file, folder='general') if file else None
        if path:
            log_anticheat_event(current_user.id, 'proctor_photo', lesson_id=lesson_id,
                                details={'path': path}, severity='info')
        return jsonify({'ok': bool(path)})

    @bp.route('/lms/api/anticheat-event', methods=['POST'])
    @login_required
    def api_anticheat_event():
        """Client-reported anti-cheat incidents from the lesson player."""
        from app.lms_routes import _validate_lms_session_token, _lesson_progress_access
        data = request.get_json() or {}
        lesson_id = int(data.get('lesson_id', 0) or 0)
        event_type = (data.get('event_type') or '').strip()
        client_token = data.get('session_token', '')

        if not lesson_id or event_type not in CLIENT_ANTICHEAT_EVENTS:
            return jsonify({'ok': False, 'error': 'Invalid request'}), 400
        if not _validate_lms_session_token(lesson_id, client_token):
            return jsonify({'ok': False, 'error': 'Session expired'}), 403

        lesson, access_err = _lesson_progress_access(lesson_id, current_user.id)
        if access_err:
            return jsonify({'ok': False, 'error': access_err}), 403

        severity = (data.get('severity') or 'warning').strip()
        if severity not in ('info', 'warning', 'high'):
            severity = 'warning'

        details = data.get('details')
        if details is not None and not isinstance(details, dict):
            details = {'value': str(details)[:500]}

        log_anticheat_event(
            current_user.id, event_type,
            course_id=lesson.course_id, lesson_id=lesson_id,
            details=details, severity=severity,
        )
        return jsonify({'ok': True})

    # ── Admin routes ──

    @bp.route('/lms/admin/compliance')
    @login_required
    @lms_staff_required
    def admin_compliance():
        dept = (request.args.get('department') or '').strip()
        overdue_only = request.args.get('overdue') == '1'
        data, depts = build_compliance_rows(department=dept, overdue_only=overdue_only, limit=500)
        overdue_count = sum(1 for r in data if r.get('is_overdue'))
        not_enrolled_count = sum(1 for r in data if r.get('status') == 'not_enrolled')
        return render_template(
            'lms_admin_compliance.html',
            rows=data,
            depts=depts,
            selected_dept=dept,
            overdue_only=overdue_only,
            overdue_count=overdue_count,
            not_enrolled_count=not_enrolled_count,
        )

    @bp.route('/lms/admin/compliance/export')
    @login_required
    @lms_staff_required
    def admin_compliance_export():
        dept = (request.args.get('department') or '').strip()
        overdue_only = request.args.get('overdue') == '1'
        data, _depts = build_compliance_rows(department=dept, overdue_only=overdue_only, limit=None)
        status_label = {
            'not_enrolled': 'ยังไม่ลงทะเบียน',
            'in_progress': 'กำลังเรียน',
            'overdue': 'เกินกำหนด',
            'completed': 'เรียนจบ',
        }
        output = io.StringIO()
        w = csv.writer(output)
        w.writerow(['ชื่อ', 'แผนก', 'หลักสูตร', 'แหล่ง', 'สถานะ', 'ครบกำหนด', 'เกินกำหนด'])
        for row in data:
            enr = row.get('enrollment')
            user = row.get('user')
            course = row.get('course')
            w.writerow([
                user.name if user else '',
                user.department if user else '',
                course.title if course else '',
                'มอบหมาย' if row.get('source') == 'assigned' else 'บังคับ',
                status_label.get(row.get('status'), row.get('status') or ''),
                enr.due_date.strftime('%d/%m/%Y') if enr and enr.due_date else '-',
                'ใช่' if row.get('is_overdue') else 'ไม่',
            ])
        resp = Response(output.getvalue(), mimetype='text/csv; charset=utf-8-sig')
        resp.headers['Content-Disposition'] = 'attachment; filename=lms_compliance.csv'
        return resp

    def _anticheat_apply_filters(q, days, user_q, course_id, event_type, severity):
        if days and days != 'all':
            try:
                cutoff = datetime.now() - timedelta(days=max(1, int(days)))
                q = q.filter(LMSAntiCheatEvent.created_at >= cutoff)
            except (TypeError, ValueError):
                pass
        if course_id:
            q = q.filter(LMSAntiCheatEvent.course_id == course_id)
        if event_type:
            q = q.filter(LMSAntiCheatEvent.event_type == event_type)
        if severity:
            q = q.filter(LMSAntiCheatEvent.severity == severity)
        if user_q:
            if user_q.isdigit():
                q = q.filter(LMSAntiCheatEvent.user_id == int(user_q))
            else:
                q = q.join(User, User.id == LMSAntiCheatEvent.user_id).filter(
                    or_(User.name.ilike(f'%{user_q}%'), User.employee_id.ilike(f'%{user_q}%'))
                )
        return q

    @bp.route('/lms/admin/anticheat')
    @login_required
    @lms_full_admin_required
    def admin_anticheat_report():
        days = request.args.get('days', '30')
        user_q = (request.args.get('user') or '').strip()
        course_id = request.args.get('course_id', type=int)
        event_type = (request.args.get('event_type') or '').strip()
        severity = (request.args.get('severity') or '').strip()
        do_export = request.args.get('export') == 'csv'

        q = _anticheat_apply_filters(
            LMSAntiCheatEvent.query, days, user_q, course_id, event_type, severity
        )
        events = q.order_by(desc(LMSAntiCheatEvent.created_at)).limit(500 if do_export else 200).all()

        summary_q = _anticheat_apply_filters(
            db.session.query(LMSAntiCheatEvent.user_id, func.count(LMSAntiCheatEvent.id)),
            days, user_q, course_id, event_type, severity,
        )
        summary = summary_q.group_by(LMSAntiCheatEvent.user_id).order_by(
            desc(func.count(LMSAntiCheatEvent.id))
        ).limit(20).all()

        stats_base = _anticheat_apply_filters(
            LMSAntiCheatEvent.query, days, user_q, course_id, event_type, severity
        )
        today_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        stats = {
            'total': stats_base.count(),
            'today': stats_base.filter(LMSAntiCheatEvent.created_at >= today_start).count(),
            'warning': stats_base.filter(LMSAntiCheatEvent.severity == 'warning').count(),
            'high': stats_base.filter(LMSAntiCheatEvent.severity == 'high').count(),
        }

        user_ids = {s[0] for s in summary} | {e.user_id for e in events}
        users_map = {u.id: u for u in User.query.filter(User.id.in_(user_ids)).all()} if user_ids else {}

        course_ids = {e.course_id for e in events if e.course_id}
        courses_map = {c.id: c for c in LMSCourse.query.filter(LMSCourse.id.in_(course_ids)).all()} if course_ids else {}

        lesson_ids = {e.lesson_id for e in events if e.lesson_id}
        lessons_map = {l.id: l for l in LMSLesson.query.filter(LMSLesson.id.in_(lesson_ids)).all()} if lesson_ids else {}

        event_types = [r[0] for r in db.session.query(
            LMSAntiCheatEvent.event_type
        ).distinct().order_by(LMSAntiCheatEvent.event_type).all()]
        courses = LMSCourse.query.filter_by(is_archived=False).order_by(LMSCourse.title).all()

        if do_export:
            output = io.StringIO()
            writer = csv.writer(output)
            writer.writerow(['เมื่อ', 'ผู้เรียน', 'รหัสพนักงาน', 'หลักสูตร', 'บทเรียน', 'ประเภท', 'ระดับ', 'รายละเอียด'])
            for ev in events:
                u = users_map.get(ev.user_id)
                c = courses_map.get(ev.course_id)
                l = lessons_map.get(ev.lesson_id)
                writer.writerow([
                    ev.created_at.strftime('%d/%m/%Y %H:%M') if ev.created_at else '',
                    u.name if u else ev.user_id,
                    u.employee_id if u else '',
                    c.title if c else (ev.course_id or ''),
                    l.title if l else (ev.lesson_id or ''),
                    ANTICHEAT_EVENT_LABELS.get(ev.event_type, ev.event_type),
                    ev.severity,
                    ev.details_json or '',
                ])
            resp = Response(output.getvalue(), mimetype='text/csv; charset=utf-8-sig')
            resp.headers['Content-Disposition'] = 'attachment; filename=lms_anticheat_events.csv'
            return resp

        return render_template(
            'lms_admin_anticheat.html',
            events=events,
            summary=summary,
            users_map=users_map,
            courses_map=courses_map,
            lessons_map=lessons_map,
            stats=stats,
            event_types=event_types,
            event_labels=ANTICHEAT_EVENT_LABELS,
            courses=courses,
            filters={
                'days': days,
                'user': user_q,
                'course_id': course_id,
                'event_type': event_type,
                'severity': severity,
            },
        )

    @bp.route('/lms/admin/audit-log')
    @login_required
    @lms_full_admin_required
    def admin_lms_audit_log():
        q_text = (request.args.get('q') or '').strip()
        days = request.args.get('days', '30')
        page = max(1, request.args.get('page', 1, type=int) or 1)
        per_page = 100
        do_export = request.args.get('export') == 'csv'

        q = AuditLog.query.filter(AuditLog.action.like('lms.%'))
        if days and days != 'all':
            try:
                cutoff = datetime.now() - timedelta(days=max(1, int(days)))
                q = q.filter(AuditLog.timestamp >= cutoff)
            except (TypeError, ValueError):
                pass
        if q_text:
            like = f'%{q_text}%'
            q = q.filter(or_(
                AuditLog.action.ilike(like),
                AuditLog.details.ilike(like),
                AuditLog.target_type.ilike(like),
            ))
        q = q.order_by(desc(AuditLog.timestamp))
        total = q.count()

        if do_export:
            logs = q.limit(2000).all()
            output = io.StringIO()
            writer = csv.writer(output)
            writer.writerow(['เวลา', 'การกระทำ', 'user_id', 'เป้าหมาย', 'target_id', 'รายละเอียด'])
            for log in logs:
                writer.writerow([
                    log.timestamp.strftime('%d/%m/%Y %H:%M:%S') if log.timestamp else '',
                    log.action,
                    log.user_id or '',
                    log.target_type or '',
                    log.target_id or '',
                    log.details or '',
                ])
            resp = Response(output.getvalue(), mimetype='text/csv; charset=utf-8-sig')
            resp.headers['Content-Disposition'] = 'attachment; filename=lms_audit_log.csv'
            return resp

        logs = q.offset((page - 1) * per_page).limit(per_page).all()
        total_pages = max(1, (total + per_page - 1) // per_page)
        return render_template(
            'lms_admin_audit_log.html',
            logs=logs,
            filters={'q': q_text, 'days': days, 'page': page},
            total=total,
            total_pages=total_pages,
            page=page,
        )

    @bp.route('/lms/admin/badges', methods=['GET', 'POST'])
    @login_required
    @lms_full_admin_required
    def admin_badges():
        if request.method == 'POST':
            action = request.form.get('action')
            if action == 'add':
                b = LMSBadge(
                    name=request.form.get('name', '').strip(),
                    description=request.form.get('description', ''),
                    icon=request.form.get('icon', 'fas fa-award'),
                    color=request.form.get('color', '#f59e0b'),
                    criteria_type=request.form.get('criteria_type', 'courses_count'),
                    criteria_value=request.form.get('criteria_value', '1'),
                )
                db.session.add(b)
                db.session.commit()
                flash('สร้าง Badge แล้ว', 'success')
            elif action == 'delete':
                bid = request.form.get('badge_id', type=int)
                b = LMSBadge.query.get(bid)
                if b:
                    LMSUserBadge.query.filter_by(badge_id=bid).delete()
                    db.session.delete(b)
                    db.session.commit()
            return redirect(url_for('lms_bp.admin_badges'))
        badges = LMSBadge.query.order_by(LMSBadge.name).all()
        return render_template('lms_admin_badges.html', badges=badges)

    @bp.route('/lms/admin/question-bank', methods=['GET', 'POST'])
    @login_required
    @lms_full_admin_required
    def admin_question_bank():
        course_id = request.args.get('course_id', type=int) or request.form.get('course_id', type=int)
        topic_id = request.args.get('topic_id', type=int) or request.form.get('topic_id', type=int)

        if request.method == 'POST':
            action = request.form.get('action', 'add_item')
            if action == 'add_topic':
                name = (request.form.get('topic_name') or '').strip()
                if not name:
                    flash('กรุณาระบุชื่อหมวดเนื้อหา', 'warning')
                else:
                    db.session.add(LMSQuestionTopic(
                        course_id=request.form.get('course_id', type=int) or None,
                        name=name,
                        description=(request.form.get('topic_description') or '').strip() or None,
                        color=(request.form.get('topic_color') or '#6366f1')[:20],
                        order_index=request.form.get('topic_order', 0, type=int),
                    ))
                    db.session.commit()
                    flash(f'สร้างหมวด "{name}" แล้ว', 'success')
                return redirect(url_for('lms_bp.admin_question_bank',
                                       course_id=course_id, topic_id=topic_id))

            if action == 'delete_topic':
                tid = request.form.get('topic_id', type=int)
                topic = LMSQuestionTopic.query.get_or_404(tid)
                LMSQuestionBankItem.query.filter_by(topic_id=tid).update({'topic_id': None})
                db.session.delete(topic)
                db.session.commit()
                flash('ลบหมวดเนื้อหาแล้ว', 'info')
                return redirect(url_for('lms_bp.admin_question_bank', course_id=course_id))

            data = parse_bank_question_form(request.form)
            if not data['question_text']:
                flash('กรุณากรอกโจทย์', 'warning')
                return redirect(url_for('lms_bp.admin_question_bank',
                                       course_id=course_id or data['course_id'],
                                       topic_id=topic_id or data['topic_id']))

            if action == 'edit_item':
                item = LMSQuestionBankItem.query.get_or_404(request.form.get('item_id', type=int))
                apply_bank_fields(item, data)
                db.session.commit()
                flash('อัปเดตคำถามในคลังแล้ว', 'success')
            else:
                item = LMSQuestionBankItem(created_by=current_user.id)
                apply_bank_fields(item, data)
                db.session.add(item)
                db.session.commit()
                flash('เพิ่มคำถามในคลังแล้ว', 'success')
            return redirect(url_for('lms_bp.admin_question_bank',
                                   course_id=item.course_id, topic_id=item.topic_id))

        courses = LMSCourse.query.order_by(LMSCourse.title).all()
        topics_q = LMSQuestionTopic.query.filter_by(is_active=True)
        if course_id:
            topics_q = topics_q.filter(
                or_(LMSQuestionTopic.course_id == course_id, LMSQuestionTopic.course_id.is_(None))
            )
        topics = topics_q.order_by(LMSQuestionTopic.order_index, LMSQuestionTopic.name).all()

        items_q = LMSQuestionBankItem.query
        if course_id:
            items_q = items_q.filter(
                or_(LMSQuestionBankItem.course_id == course_id,
                    LMSQuestionBankItem.course_id.is_(None))
            )
        if topic_id:
            items_q = items_q.filter_by(topic_id=topic_id)
        search = (request.args.get('q') or '').strip()
        if search:
            items_q = items_q.filter(LMSQuestionBankItem.question_text.contains(search))
        items = items_q.order_by(desc(LMSQuestionBankItem.created_at)).limit(200).all()

        topic_counts = {}
        for t in topics:
            topic_counts[t.id] = LMSQuestionBankItem.query.filter_by(topic_id=t.id).count()

        edit_item = None
        edit_multi = []
        edit_id = request.args.get('edit', type=int)
        if edit_id:
            edit_item = LMSQuestionBankItem.query.get(edit_id)
            if edit_item and edit_item.correct_answers_json:
                try:
                    edit_multi = json.loads(edit_item.correct_answers_json)
                except (json.JSONDecodeError, TypeError):
                    edit_multi = []

        return render_template(
            'lms_admin_question_bank.html',
            items=items, courses=courses, topics=topics,
            selected_course_id=course_id, selected_topic_id=topic_id,
            search=search, topic_counts=topic_counts,
            edit_item=edit_item, edit_multi=edit_multi,
        )

    @bp.route('/lms/admin/question-bank/item/<int:item_id>/delete', methods=['POST'])
    @login_required
    @lms_full_admin_required
    def admin_question_bank_delete(item_id):
        from app.models import LMSQuizQuestion
        item = LMSQuestionBankItem.query.get_or_404(item_id)
        cid, tid = item.course_id, item.topic_id
        LMSQuizQuestion.query.filter_by(bank_item_id=item.id).update({'bank_item_id': None})
        db.session.delete(item)
        db.session.commit()
        flash('ลบคำถามจากคลังแล้ว', 'info')
        return redirect(url_for('lms_bp.admin_question_bank', course_id=cid, topic_id=tid))

    @bp.route('/lms/admin/bulk-assign', methods=['GET', 'POST'])
    @login_required
    @lms_full_admin_required
    def admin_bulk_assign():
        if request.method == 'POST':
            f = request.files.get('csv_file')
            if not f:
                flash('กรุณาเลือกไฟล์ CSV', 'warning')
                return redirect(url_for('lms_bp.admin_bulk_assign'))
            text = f.stream.read().decode('utf-8-sig', errors='replace')
            reader = csv.DictReader(io.StringIO(text))
            count = 0
            for row in reader:
                emp = (row.get('employee_id') or row.get('รหัสพนักงาน') or '').strip()
                cid = row.get('course_id') or row.get('หลักสูตร_id')
                due = row.get('due_date') or row.get('ครบกำหนด')
                user = User.query.filter_by(employee_id=emp).first()
                if not user or not cid:
                    continue
                try:
                    cid = int(cid)
                except (TypeError, ValueError):
                    continue
                if not LMSCourse.query.get(cid):
                    continue
                due_dt = None
                if due:
                    for fmt in ('%d/%m/%Y', '%Y-%m-%d'):
                        try:
                            due_dt = datetime.strptime(due.strip(), fmt)
                            break
                        except ValueError:
                            pass
                ex = LMSEnrollment.query.filter_by(user_id=user.id, course_id=cid).first()
                if not ex:
                    db.session.add(LMSEnrollment(
                        user_id=user.id, course_id=cid,
                        enrollment_source='assigned', due_date=due_dt,
                    ))
                    count += 1
                elif due_dt and not ex.due_date:
                    ex.due_date = due_dt
            db.session.commit()
            flash(f'มอบหมาย/อัปเดต {count} รายการ', 'success')
            return redirect(url_for('lms_bp.admin_bulk_assign'))
        return render_template('lms_admin_bulk_assign.html')

    @bp.route('/lms/admin/course/<int:course_id>/clone', methods=['POST'])
    @login_required
    @lms_full_admin_required
    def admin_clone_course(course_id):
        src = LMSCourse.query.get_or_404(course_id)
        # Snapshot without committing mid-clone (avoid orphan versions on failure)
        last = LMSCourseVersion.query.filter_by(course_id=src.id).order_by(
            desc(LMSCourseVersion.version_num)).first()
        num = (last.version_num + 1) if last else 1
        db.session.add(LMSCourseVersion(
            course_id=src.id, version_num=num,
            snapshot_json=snapshot_course(src), created_by=current_user.id,
        ))
        clone = LMSCourse(
            title=src.title + ' (Copy)',
            description=src.description, short_description=src.short_description,
            category_id=src.category_id, difficulty=src.difficulty,
            estimated_hours=src.estimated_hours, is_published=False,
            created_by=current_user.id, ac_mode=src.ac_mode,
            thumbnail_url=getattr(src, 'thumbnail_url', None),
            ac_config_json=getattr(src, 'ac_config_json', None),
            is_mandatory=bool(getattr(src, 'is_mandatory', False)),
            is_featured=False,
            prerequisite_course_id=getattr(src, 'prerequisite_course_id', None),
            mandatory_targets_json=getattr(src, 'mandatory_targets_json', None),
        )
        db.session.add(clone)
        db.session.flush()
        lesson_id_map = {}
        for l in sorted(src.lessons or [], key=lambda x: (x.order_index or 0, x.id or 0)):
            nl = LMSLesson(
                course_id=clone.id, title=l.title, description=l.description,
                video_url=l.video_url, video_type=l.video_type,
                duration_minutes=l.duration_minutes, order_index=l.order_index,
                is_preview=l.is_preview,
                content_type=getattr(l, 'content_type', 'video'),
                article_body=getattr(l, 'article_body', None),
                document_path=getattr(l, 'document_path', None),
                external_url=getattr(l, 'external_url', None),
                thumbnail_url=getattr(l, 'thumbnail_url', None),
                resources_json=getattr(l, 'resources_json', None),
                checklist_json=getattr(l, 'checklist_json', None),
                video_duration_seconds=getattr(l, 'video_duration_seconds', None),
            )
            db.session.add(nl)
            db.session.flush()
            lesson_id_map[l.id] = nl.id
        _clone_course_quizzes(src, clone, lesson_id_map)
        db.session.commit()
        log_action('lms.course.clone', 'LMSCourse', clone.id, {
            'from': course_id, 'lessons': len(lesson_id_map),
        })
        flash('คัดลอกหลักสูตรพร้อมบทเรียนและ Quiz แล้ว (ยังไม่เผยแพร่)', 'success')
        return redirect(url_for('lms_bp.admin_courses'))

    @bp.route('/lms/admin/course/<int:course_id>/archive', methods=['POST'])
    @login_required
    @lms_full_admin_required
    def admin_archive_course(course_id):
        course = LMSCourse.query.get_or_404(course_id)
        course.is_archived = not course.is_archived
        if course.is_archived:
            course.is_published = False
        db.session.commit()
        flash('เก็บถาวร/กู้คืนหลักสูตรแล้ว', 'success')
        return redirect(url_for('lms_bp.admin_courses'))

    @bp.route('/lms/admin/course/<int:course_id>/versions')
    @login_required
    @lms_full_admin_required
    def admin_course_versions(course_id):
        course = LMSCourse.query.get_or_404(course_id)
        versions = LMSCourseVersion.query.filter_by(course_id=course_id).order_by(
            desc(LMSCourseVersion.version_num)).all()
        return render_template('lms_admin_course_versions.html', course=course, versions=versions)

    @bp.route('/lms/admin/course/<int:course_id>/version/save', methods=['POST'])
    @login_required
    @lms_full_admin_required
    def admin_save_course_version(course_id):
        course = LMSCourse.query.get_or_404(course_id)
        save_course_version(course, current_user.id)
        flash('บันทึกเวอร์ชันแล้ว', 'success')
        return redirect(url_for('lms_bp.admin_course_versions', course_id=course_id))

    @bp.route('/lms/admin/course/<int:course_id>/preview-token', methods=['POST'])
    @login_required
    @lms_full_admin_required
    def admin_generate_preview_token(course_id):
        course = LMSCourse.query.get_or_404(course_id)
        course.preview_token = uuid.uuid4().hex
        db.session.commit()
        preview_url = url_for('lms_bp.course_preview', token=course.preview_token, _external=True)
        flash(f'สร้างลิงก์ Preview แล้ว: {preview_url}', 'success')
        return redirect(url_for('lms_bp.admin_courses'))

    @bp.route('/lms/admin/course/<int:course_id>/schedule', methods=['POST'])
    @login_required
    @lms_full_admin_required
    def admin_schedule_publish(course_id):
        course = LMSCourse.query.get_or_404(course_id)
        dt_str = request.form.get('scheduled_publish_at', '').strip()
        if dt_str:
            try:
                course.scheduled_publish_at = datetime.strptime(dt_str, '%Y-%m-%dT%H:%M')
                course.is_published = False
            except ValueError:
                flash('รูปแบบวันที่ไม่ถูกต้อง', 'warning')
        else:
            course.scheduled_publish_at = None
        db.session.commit()
        flash('ตั้งเวลาเผยแพร่แล้ว', 'success')
        return redirect(url_for('lms_bp.admin_courses'))

    @bp.route('/lms/admin/users/roles', methods=['GET', 'POST'])
    @login_required
    @lms_full_admin_required
    def admin_lms_user_roles():
        if request.method == 'POST':
            uid = request.form.get('user_id', type=int)
            user = User.query.get_or_404(uid)
            user.lms_sub_role = request.form.get('lms_sub_role') or None
            allowed_roles = {None, 'author', 'hr_viewer', 'instructor'}
            if user.lms_sub_role not in allowed_roles:
                user.lms_sub_role = None
            user.leaderboard_opt_out = 'leaderboard_opt_out' in request.form
            db.session.commit()
            flash('อัปเดตบทบาทแล้ว', 'success')
            return redirect(url_for('lms_bp.admin_lms_user_roles'))
        users = User.query.filter_by(is_active=True).order_by(User.name).limit(300).all()
        return render_template('lms_admin_user_roles.html', users=users)

    @bp.route('/lms/admin/lesson/<int:lesson_id>/quiz/create', methods=['POST'])
    @login_required
    @lms_full_admin_required
    def admin_create_lesson_quiz(lesson_id):
        lesson = LMSLesson.query.get_or_404(lesson_id)
        qtype = f'lesson_{lesson_id}'
        if LMSQuiz.query.filter_by(course_id=lesson.course_id, quiz_type=qtype).first():
            flash('Quiz บทเรียนนี้มีแล้ว', 'warning')
            return redirect(url_for('lms_bp.admin_quizzes', course_id=lesson.course_id))
        quiz = LMSQuiz(
            course_id=lesson.course_id, lesson_id=lesson_id, quiz_type=qtype,
            title=f'Quiz: {lesson.title}', passing_score=60, is_required=False,
        )
        db.session.add(quiz)
        db.session.commit()
        flash('สร้าง Quiz บทเรียนแล้ว', 'success')
        return redirect(url_for('lms_bp.admin_quizzes', course_id=lesson.course_id))

    @bp.route('/lms/admin/publish-scheduled', methods=['POST'])
    @login_required
    @lms_full_admin_required
    def admin_publish_scheduled_courses():
        updated = publish_due_courses()
        flash(f'เผยแพร่ {updated} หลักสูตรที่ครบกำหนด', 'success')
        return redirect(url_for('lms_bp.admin_courses'))

    @bp.app_template_filter('lms_media_url')
    def _lms_media_url_filter(path):
        return lms_media_url(path)

    @bp.app_template_filter('from_json')
    def _from_json_filter(value):
        try:
            return json.loads(value or '{}')
        except (json.JSONDecodeError, TypeError):
            return {}
