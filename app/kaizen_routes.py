from flask import (
    Blueprint, render_template, request, jsonify, redirect, url_for, flash,
    current_app, send_file, make_response
)
from app.i18n import flash_t
from flask_login import login_required, current_user
from flask_wtf.csrf import CSRFError
from app import db, csrf
from app.models import (
    User, get_setting, log_action, KaizenCategory, KaizenSubmission, KaizenPhoto,
    KaizenAttachment,
    KaizenVote, KaizenComment, KaizenWorkflowStep, KaizenSubmissionAssignee,
    MANUAL_LIKE_FLOOR,
)
from app import kaizen_workflow as kz_wf
from app import kaizen_scoring as kz_score
from datetime import datetime, timedelta
from werkzeug.utils import secure_filename
from sqlalchemy.exc import IntegrityError
import hashlib
import os
import re
import uuid
import json
import io
import openpyxl
from openpyxl.styles import Font, Alignment, PatternFill

kaizen_bp = Blueprint('kaizen_bp', __name__)

# ============================================================
# Constants & Helpers
# ============================================================
UPLOAD_FOLDER = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), 'static', 'uploads', 'kaizen'
)
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}
DOC_ALLOWED_EXTENSIONS = {'pdf', 'doc', 'docx', 'xls', 'xlsx'}
MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB per file
MAX_DOC_SIZE = 15 * 1024 * 1024  # 15 MB per document
MAX_PHOTOS_PER_TYPE = 10
MAX_ATTACHMENTS = 5
MAX_ADMIN_PER_PAGE = 100
MAX_ADMIN_COMMENT_LEN = 2000
MAX_EXPORT_ROWS = 5000
GALLERY_LOAD_LIMIT = 500
MAX_TITLE_LEN = 200
MAX_LOCATION_LEN = 100
MAX_POSITION_LEN = 100
MAX_TEXT_LEN = 10000
CODE_GEN_RETRIES = 8

WASTE_TYPES = [
    {'value': 'waiting', 'label': 'Waiting', 'label_th': 'รอคอย', 'icon': 'fas fa-hourglass-half'},
    {'value': 'motion', 'label': 'Motion', 'label_th': 'การเคลื่อนไหว', 'icon': 'fas fa-person-walking'},
    {'value': 'defect', 'label': 'Defect', 'label_th': 'ของเสีย', 'icon': 'fas fa-times-circle'},
    {'value': 'overprocessing', 'label': 'Overprocessing', 'label_th': 'ทำเกินจำเป็น', 'icon': 'fas fa-layer-group'},
    {'value': 'inventory', 'label': 'Inventory', 'label_th': 'สินค้าคงคลัง', 'icon': 'fas fa-boxes'},
    {'value': 'transportation', 'label': 'Transportation', 'label_th': 'การขนส่ง', 'icon': 'fas fa-truck'},
    {'value': 'overproduction', 'label': 'Overproduction', 'label_th': 'ผลิตเกิน', 'icon': 'fas fa-industry'},
    {'value': 'unused_talent', 'label': 'Unused Talent', 'label_th': 'ศักยภาพไม่ได้ใช้', 'icon': 'fas fa-user-slash'},
    {'value': 'other', 'label': 'Other', 'label_th': 'อื่นๆ', 'icon': 'fas fa-ellipsis'},
]

WASTE_TYPE_SEP = ','


def _parse_waste_types(raw):
    """Parse checkbox list or stored comma string into unique waste keys."""
    if not raw:
        return []
    if isinstance(raw, str):
        parts = [p.strip() for p in raw.split(WASTE_TYPE_SEP) if p.strip()]
    else:
        parts = [str(p).strip() for p in raw if str(p).strip()]
    seen = set()
    result = []
    for p in parts:
        if p not in seen:
            seen.add(p)
            result.append(p)
    return result


def _waste_types_to_storage(types):
    return WASTE_TYPE_SEP.join(types) if types else ''


def _waste_types_from_storage(stored):
    return _parse_waste_types(stored or '')


def _allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def _allowed_doc_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in DOC_ALLOWED_EXTENSIONS


def _is_valid_image(file):
    """Verify file content matches a supported image format."""
    if not file:
        return False
    header = file.read(16)
    file.seek(0)
    if len(header) < 3:
        return False
    if header[:2] == b'\xff\xd8':
        return True
    if header[:8] == b'\x89PNG\r\n\x1a\n':
        return True
    if header[:6] in (b'GIF87a', b'GIF89a'):
        return True
    if len(header) >= 12 and header[:4] == b'RIFF' and header[8:12] == b'WEBP':
        return True
    return False


def _save_upload(file, subfolder=''):
    """Save uploaded file and return relative path from /static/."""
    if not file or not file.filename or not _allowed_file(file.filename):
        return None
    if not _is_valid_image(file):
        return None
    file.seek(0, os.SEEK_END)
    size = file.tell()
    file.seek(0)
    if size > MAX_FILE_SIZE:
        return None
    ext = file.filename.rsplit('.', 1)[1].lower()
    unique_name = f"{uuid.uuid4().hex}.{ext}"
    folder = os.path.join(UPLOAD_FOLDER, subfolder) if subfolder else UPLOAD_FOLDER
    os.makedirs(folder, exist_ok=True)
    filepath = os.path.join(folder, unique_name)
    file.save(filepath)
    return f"uploads/kaizen/{subfolder}/{unique_name}" if subfolder else f"uploads/kaizen/{unique_name}"


def _save_document_upload(file):
    """Save PDF/Word/Excel attachment; return dict with path and original_name."""
    from werkzeug.utils import secure_filename
    if not file or not file.filename or not _allowed_doc_file(file.filename):
        return None
    file.seek(0, os.SEEK_END)
    size = file.tell()
    file.seek(0)
    if size > MAX_DOC_SIZE:
        return None
    ext = file.filename.rsplit('.', 1)[1].lower()
    original_name = secure_filename(file.filename) or f'document.{ext}'
    unique_name = f"{uuid.uuid4().hex}.{ext}"
    folder = os.path.join(UPLOAD_FOLDER, 'documents')
    os.makedirs(folder, exist_ok=True)
    filepath = os.path.join(folder, unique_name)
    file.save(filepath)
    return {
        'path': f'uploads/kaizen/documents/{unique_name}',
        'original_name': original_name[:255],
    }


def _next_monthly_code(prefix, user_id=None, offset=0):
    """Next free code. offset skips numbers already tried after a collision."""
    query = KaizenSubmission.query.filter(KaizenSubmission.code.like(f"{prefix}%"))
    if user_id is not None:
        query = query.filter(KaizenSubmission.user_id == user_id)
    taken = set()
    max_num = 0
    for (code,) in query.with_entities(KaizenSubmission.code).all():
        taken.add(code)
        tail = code[len(prefix):] if code.startswith(prefix) else ''
        digits = re.sub(r'\D', '', tail)
        if digits:
            max_num = max(max_num, int(digits))
    candidate = max_num + 1 + max(0, offset)
    while True:
        code = f"{prefix}{candidate:04d}"
        if code not in taken:
            return code
        candidate += 1


def _generate_code(offset=0):
    """Generate unique code like KZ-2026090001."""
    prefix = f"KZ-{datetime.now().strftime('%Y%m')}"
    return _next_monthly_code(prefix, offset=offset)


def _generate_draft_code(user_id, offset=0):
    """Generate draft code like DRF-202609-0001 (per user)."""
    prefix = f"DRF-{datetime.now().strftime('%Y%m')}-"
    return _next_monthly_code(prefix, user_id=user_id, offset=offset)


def _get_owned_draft(submission_id, flash_errors=True):
    """Return user's draft submission or None."""
    submission = KaizenSubmission.query.get(submission_id)
    if not submission or submission.user_id != current_user.id:
        if flash_errors:
            flash('ไม่พบร่างงาน', 'warning')
        return None
    if submission.status != kz_wf.STATUS_DRAFT:
        if flash_errors:
            flash('รายการนี้ไม่ใช่ร่าง', 'warning')
        return None
    return submission


def _parse_optional_text(raw, max_len, field_label):
    val = (raw or '').strip()
    if not val:
        return None, None
    if len(val) > max_len:
        return None, f'{field_label}ยาวเกินกำหนด'
    return val, None


def _parse_draft_form():
    """Parse POST form for draft save — partial fields allowed."""
    title = (request.form.get('title') or '').strip()
    if not title:
        title = f"ร่าง {datetime.now().strftime('%d/%m/%Y %H:%M')}"
    elif len(title) > MAX_TITLE_LEN:
        return None, f'หัวข้อยาวเกิน {MAX_TITLE_LEN} ตัวอักษร'

    location, err = _parse_optional_text(request.form.get('location'), MAX_LOCATION_LEN, 'สถานที่')
    if err:
        return None, err

    submitter_department = (request.form.get('submitter_department') or '').strip()
    if submitter_department:
        if len(submitter_department) > MAX_LOCATION_LEN:
            return None, 'ชื่อแผนกยาวเกินกำหนด'
        allowed_depts = _get_departments()
        if allowed_depts and submitter_department not in allowed_depts:
            user_dept = (current_user.department or '').strip()
            if submitter_department != user_dept:
                return None, 'กรุณาเลือกแผนกจากรายการที่กำหนด'

    submitter_position, err = _parse_optional_text(
        request.form.get('submitter_position'), MAX_POSITION_LEN, 'ตำแหน่ง'
    )
    if err:
        return None, err

    problem, err = _parse_optional_text(
        request.form.get('problem_statement'), MAX_TEXT_LEN, 'รายละเอียดปัญหา'
    )
    if err:
        return None, err

    root_cause, err = _parse_optional_text(
        request.form.get('root_cause'), MAX_TEXT_LEN, 'สาเหตุ'
    )
    if err:
        return None, err

    improvement, err = _parse_optional_text(
        request.form.get('improvement_desc'), MAX_TEXT_LEN, 'แนวทางแก้ไข'
    )
    if err:
        return None, err

    expected, err = _parse_optional_text(
        request.form.get('expected_result'), MAX_TEXT_LEN, 'ผลประโยชน์'
    )
    if err:
        return None, err

    self_scores, score_err = kz_score.parse_topic_from_form(request.form, require=False)
    if score_err:
        return None, score_err

    waste_types = _parse_waste_types(request.form.getlist('waste_types'))
    valid_waste = {w['value'] for w in WASTE_TYPES}
    if waste_types and not all(w in valid_waste for w in waste_types):
        return None, 'ประเภท Waste ไม่ถูกต้อง'
    waste_type = _waste_types_to_storage(waste_types) if waste_types else None

    problem_date = None
    problem_date_raw = (request.form.get('problem_date') or '').strip()
    if problem_date_raw:
        try:
            problem_date = datetime.strptime(problem_date_raw, '%Y-%m-%d').date()
        except ValueError:
            return None, 'รูปแบบวันที่ไม่ถูกต้อง'

    category_id_int = None
    category_id = request.form.get('category_id')
    if category_id:
        try:
            category_id_int = int(category_id)
            cat = KaizenCategory.query.get(category_id_int)
            if not cat or not cat.is_active:
                category_id_int = None
        except (ValueError, TypeError):
            category_id_int = None

    try:
        wizard_step = max(1, min(5, int(request.form.get('wizard_step') or 1)))
    except (ValueError, TypeError):
        wizard_step = 1

    # None = keep assignees already stored. [] = user cleared the pick.
    # An invalid pick must not block saving the rest of the draft.
    sup_warning = None
    sup_raw = _parse_supervisor_ids_from_form()
    if sup_raw is None:
        sup_ids = None
    else:
        sup_ids, sup_err = _validate_supervisor_picks(sup_raw, current_user.id)
        if sup_err:
            sup_ids = None
            sup_warning = sup_err

    return {
        'title': title,
        'category_id': category_id_int,
        'location': location,
        'submitter_department': submitter_department or current_user.department,
        'submitter_position': submitter_position or (current_user.job_title or ''),
        'problem_date': problem_date,
        'problem_statement': problem,
        'root_cause': root_cause,
        'waste_type': waste_type,
        'improvement_desc': improvement,
        'expected_result': expected,
        'benefit_topic': self_scores,
        'supervisor_ids': list(sup_ids) if sup_ids is not None else None,
        'supervisor_warning': sup_warning,
        'wizard_step': wizard_step,
    }, None


def _apply_draft_fields(submission, data):
    """Apply draft field values (safe before first DB flush)."""
    _apply_submission_fields(submission, data)
    if not submission.title:
        submission.title = data.get('title') or f"ร่าง {datetime.now().strftime('%d/%m/%Y %H:%M')}"
    submission.status = kz_wf.STATUS_DRAFT
    submission.draft_step = data['wizard_step']
    submission.points = 0


MAX_SUBMIT_SUPERVISORS = 1


def _parse_supervisor_ids_raw(raw):
    """Parse comma-separated or list of supervisor user ids."""
    if raw is None:
        return None
    if isinstance(raw, str):
        if not raw.strip():
            return []
        parts = [p.strip() for p in raw.split(',') if p.strip()]
    else:
        parts = [str(p).strip() for p in raw if str(p).strip()]
    ids = []
    seen = set()
    for p in parts:
        if p.isdigit():
            uid = int(p)
            if uid not in seen:
                seen.add(uid)
                ids.append(uid)
    return ids


def _parse_supervisor_ids_from_form():
    """Read supervisor_ids hidden field from POST (empty list if field present but blank)."""
    if 'supervisor_ids' not in request.form:
        return None
    return _parse_supervisor_ids_raw(request.form.get('supervisor_ids') or '')


def _validate_supervisor_picks(supervisor_ids, submitter_id):
    """Validate user-selected supervisors; return (ids, error message)."""
    if not supervisor_ids:
        return [], None
    if submitter_id in supervisor_ids:
        return None, 'ไม่สามารถเลือกตัวเองเป็นหัวหน้างานได้'
    if len(supervisor_ids) > MAX_SUBMIT_SUPERVISORS:
        return None, f'เลือกหัวหน้าได้ไม่เกิน {MAX_SUBMIT_SUPERVISORS} คน'
    submitter = User.query.get(submitter_id)
    submitter_jl = _parse_job_level(submitter.job_title) if submitter else 0
    min_jl = 7
    # If submitter is already JL7+, supervisor must be strictly higher.
    need_jl = (submitter_jl + 1) if submitter_jl >= min_jl else min_jl
    valid = []
    for uid in supervisor_ids:
        u = User.query.get(uid)
        if not u or not u.is_active:
            return None, 'พบผู้ใช้ที่เลือกไม่ถูกต้องหรือถูกปิดใช้งาน'
        if u.id == submitter_id:
            return None, 'ไม่สามารถเลือกตัวเองเป็นหัวหน้างานได้'
        jl = _parse_job_level(u.job_title)
        if jl < need_jl:
            if submitter_jl >= min_jl:
                return None, f'หัวหน้าต้องมีระดับ JL{need_jl} ขึ้นไป (สูงกว่าคุณ)'
            return None, f'หัวหน้าต้องมีระดับ JL{min_jl} ขึ้นไป'
        valid.append(u.id)
    return valid, None


def _parse_job_level(job_title):
    """Numeric job level from AD jobTitle (JL7, PC7, or a bare number)."""
    if not job_title:
        return 0
    s = str(job_title).strip()
    m = re.search(r'(?:jl|pc)\s*-?\s*(\d+)', s, re.I)
    if m:
        return int(m.group(1))
    m = re.fullmatch(r'(\d+)', s)
    return int(m.group(1)) if m else 0


def _initial_supervisor_ids(submission=None, form_data=None):
    """Saved supervisor ids for submit form picker (new form starts empty — JS auto-fills)."""
    if form_data is not None:
        raw = form_data.get('supervisor_ids')
        if raw is not None:
            return raw if isinstance(raw, list) else _parse_supervisor_ids_raw(raw)
    if submission:
        return [
            row.user_id for row in submission.assignees.filter_by(is_active=True).all()
            if row.user_id
        ]
    return []


def _serialize_picker_users(users):
    return [{
        'id': u.id,
        'name': u.name,
        'employee_id': u.employee_id or '',
        'department': u.department or '',
        'job_title': u.job_title or '',
        'job_level': _parse_job_level(u.job_title),
        'can_review_kaizen': bool(u.can_review_kaizen or u.is_superadmin),
        'profile_picture': u.profile_picture or '',
    } for u in users]


def _form_data_from_request():
    """Capture raw form values for re-display after validation errors."""
    topic, _ = kz_score.parse_topic_from_form(request.form, require=False)
    return {
        'title': (request.form.get('title') or '').strip(),
        'category_id': request.form.get('category_id') or '',
        'location': (request.form.get('location') or '').strip(),
        'submitter_department': (request.form.get('submitter_department') or '').strip(),
        'submitter_position': (request.form.get('submitter_position') or '').strip(),
        'problem_date': (request.form.get('problem_date') or '').strip(),
        'problem_statement': (request.form.get('problem_statement') or '').strip(),
        'root_cause': (request.form.get('root_cause') or '').strip(),
        'waste_types': _parse_waste_types(
            request.form.getlist('waste_types') or request.form.get('waste_type')
        ),
        'improvement_desc': (request.form.get('improvement_desc') or '').strip(),
        'expected_result': (request.form.get('expected_result') or '').strip(),
        'benefit_topic': topic,
        'supervisor_ids': (
            _parse_supervisor_ids_from_form()
            if 'supervisor_ids' in request.form else None
        ),
    }


def _preserved_draft_id(submission=None):
    """Keep draft_id across POST validation errors (AJAX draft or draft_mode)."""
    raw = (request.form.get('draft_id') or '').strip()
    if raw.isdigit():
        return int(raw)
    if submission and submission.status == kz_wf.STATUS_DRAFT:
        return submission.id
    return None


def _wizard_start_from_request(error_msg=None):
    """Open the wizard on the step that failed validation, not always step 5."""
    try:
        step = int(request.form.get('wizard_step') or 0)
        if 1 <= step <= 4:
            return step
    except (ValueError, TypeError):
        pass
    if error_msg:
        msg = error_msg
        step_keywords = (
            (1, ('หัวข้อ', 'แผนก', 'ตำแหน่ง', 'สถานที่', 'หัวหน้า', 'supervisor')),
            (2, ('ปัญหา', 'สาเหตุ', 'Waste', 'waste')),
            (3, ('แนวทาง', 'ปรับปรุง', 'แก้ไข')),
            (4, ('ผลประโยชน์', 'เกณฑ์', 'หัวข้อเกณฑ์', 'benefit')),
        )
        for step, keys in step_keywords:
            if any(k in msg for k in keys):
                return step
    return 4


def _submit_form_error_context(submission=None, prefill_location='', error_msg=None, admin_edit=False):
    """Re-render submit form after validation failure with preserved state."""
    return _submit_form_context(
        submission=submission,
        prefill_location=prefill_location or (request.form.get('location') or '').strip(),
        form_data=_form_data_from_request(),
        wizard_start_step=_wizard_start_from_request(error_msg),
        admin_edit=admin_edit,
    )


def _kaizen_supervisor_required():
    if not current_user.is_authenticated or not current_user.has_kaizen_supervisor_access:
        flash_t('flash.access_denied', 'danger')
        return redirect(url_for('main.index'))
    return None


def _kaizen_supervisor_required_api():
    if not current_user.is_authenticated or not current_user.has_kaizen_supervisor_access:
        return jsonify({'success': False, 'message': 'Forbidden'}), 403
    return None


def _kaizen_admin_required():
    if not current_user.is_authenticated or not current_user.has_kaizen_access:
        flash_t('flash.access_denied', 'danger')
        return redirect(url_for('main.index'))
    return None


def _kaizen_admin_required_api():
    if not current_user.is_authenticated or not current_user.has_kaizen_access:
        return jsonify({'success': False, 'message': 'Forbidden'}), 403
    return None


def _kaizen_team_dashboard_required():
    if not current_user.is_authenticated or not current_user.has_kaizen_team_dashboard:
        flash_t('flash.access_denied_jl7', 'danger')
        return redirect(url_for('kaizen_bp.kaizen_home'))
    return None


def _kaizen_team_dashboard_required_api():
    if not current_user.is_authenticated or not current_user.has_kaizen_team_dashboard:
        return jsonify({'success': False, 'message': 'Forbidden'}), 403
    return None


def _resolve_supervisor_team_members(supervisor):
    """Team = explicit kaizen_supervisees + same-dept users with lower JL (when supervisor JL≥7)."""
    members = {}
    for u in supervisor.kaizen_supervisees.filter_by(is_active=True).all():
        if u and u.id != supervisor.id:
            members[u.id] = {'user': u, 'sources': ['profile']}

    jl = _parse_job_level(supervisor.job_title)
    dept = (supervisor.department or '').strip()
    if jl >= 7 and dept:
        peers = User.query.filter_by(is_active=True, department=dept).all()
        for u in peers:
            if not u or u.id == supervisor.id:
                continue
            ujl = _parse_job_level(u.job_title)
            if ujl <= 0 or ujl >= jl:
                continue
            row = members.get(u.id)
            if row:
                if 'department' not in row['sources']:
                    row['sources'].append('department')
            else:
                members[u.id] = {'user': u, 'sources': ['department']}

    return sorted(members.values(), key=lambda r: (r['user'].name or '').lower())


def _supervisor_assigned_submission_ids(user_id):
    """Submission ids ever/currently assigned to this supervisor."""
    ids = {
        sid for (sid,) in db.session.query(KaizenSubmissionAssignee.submission_id).filter(
            KaizenSubmissionAssignee.user_id == user_id,
        ).all()
    }
    legacy = KaizenSubmission.query.filter(
        db.or_(
            KaizenSubmission.assigned_supervisor_id == user_id,
            KaizenSubmission.supervisor_id == user_id,
        )
    ).with_entities(KaizenSubmission.id).all()
    for (sid,) in legacy:
        ids.add(sid)
    return ids


def _supervisor_scope_submission_query(supervisor, scope='team'):
    """Base query of non-draft submissions for supervisor team/assigned analytics."""
    scope = (scope or 'team').strip().lower()
    if scope not in ('team', 'assigned', 'all'):
        scope = 'team'

    query = KaizenSubmission.query.filter(KaizenSubmission.status != kz_wf.STATUS_DRAFT)
    team_ids = [m['user'].id for m in _resolve_supervisor_team_members(supervisor)]
    assigned_ids = _supervisor_assigned_submission_ids(supervisor.id)

    if scope == 'assigned':
        if not assigned_ids:
            return query.filter(db.literal(False)), team_ids, assigned_ids
        return query.filter(KaizenSubmission.id.in_(assigned_ids)), team_ids, assigned_ids

    if scope == 'all':
        # Team submitters OR assigned-to-me (union).
        clauses = []
        if team_ids:
            clauses.append(KaizenSubmission.user_id.in_(team_ids))
        if assigned_ids:
            clauses.append(KaizenSubmission.id.in_(assigned_ids))
        if not clauses:
            return query.filter(db.literal(False)), team_ids, assigned_ids
        return query.filter(db.or_(*clauses)), team_ids, assigned_ids

    # team: submissions by team members
    if not team_ids:
        return query.filter(db.literal(False)), team_ids, assigned_ids
    return query.filter(KaizenSubmission.user_id.in_(team_ids)), team_ids, assigned_ids


def _can_view_submission(submission):
    """Owner, Kaizen admin and assigned supervisors always; peers only for gallery statuses."""
    if not current_user.is_authenticated:
        return False
    if submission.user_id == current_user.id:
        return True
    if current_user.has_kaizen_access:
        return True
    if kz_wf.is_assigned_supervisor(submission, current_user.id):
        return True
    return submission.status in GALLERY_STATUSES


def _static_photo_path(relative_path):
    return os.path.join(current_app.root_path, 'static', relative_path)


def _remove_photo_file(relative_path):
    if not relative_path:
        return
    try:
        full = _static_photo_path(relative_path)
        if os.path.exists(full):
            os.remove(full)
    except OSError:
        pass


def _remove_photo_files(relative_paths):
    for path in relative_paths:
        _remove_photo_file(path)


def _get_submission_or_json_error(submission_id):
    submission = KaizenSubmission.query.get(submission_id)
    if not submission:
        return None, (jsonify({'success': False, 'message': 'ไม่พบผลงาน'}), 404)
    return submission, None


def _get_comment_or_json_error(comment_id):
    comment = KaizenComment.query.get(comment_id)
    if not comment:
        return None, (jsonify({'success': False, 'message': 'ไม่พบความคิดเห็น'}), 404)
    return comment, None


def _can_delete_kaizen_comment(comment, user):
    if not user.is_authenticated:
        return False
    if comment.user_id == user.id:
        return True
    return user.has_kaizen_access or user.has_admin_access


def _log_kaizen_action(action, target_id, details=None):
    log_action(action, 'KaizenSubmission', target_id, details)


def _waste_label(value):
    if not value:
        return ''
    labels = []
    for t in _waste_types_from_storage(value):
        for w in WASTE_TYPES:
            if w['value'] == t:
                labels.append(f"{w['label_th']} ({w['label']})")
                break
        else:
            labels.append(t)
    return ', '.join(labels)


@kaizen_bp.app_template_filter('waste_label')
def waste_label_filter(value):
    return _waste_label(value)


def _get_departments():
    return [
        r[0] for r in db.session.query(User.department).distinct().order_by(User.department).all()
        if r[0]
    ]


def _department_thai_labels():
    """Map English department code → Thai label from users.office_location (AD).

    Uses the most common non-empty office_location per department, matching
    the Thai subtitle shown on the admin users page.
    """
    from collections import Counter

    rows = (
        db.session.query(User.department, User.office_location)
        .filter(User.department.isnot(None), User.department != '')
        .all()
    )
    counts = {}
    for dept, loc in rows:
        dept = (dept or '').strip()
        loc = (loc or '').strip()
        if not dept or not loc:
            continue
        counts.setdefault(dept, Counter())[loc] += 1
    return {
        dept: counter.most_common(1)[0][0]
        for dept, counter in counts.items()
        if counter
    }


def _get_department_options():
    """Department dropdown options: value=English code, label='EN — ไทย'."""
    labels = _department_thai_labels()
    options = []
    for code in _get_departments():
        thai = labels.get(code)
        options.append({
            'value': code,
            'label': f'{code} — {thai}' if thai and thai != code else code,
        })
    options.sort(key=lambda o: (o['value'].lower(), o['label']))
    return options


def _parse_and_validate_kaizen_form(extra_allowed_department=None, skip_supervisor=False):
    """Parse POST form; return (data dict, error message)."""
    title = (request.form.get('title') or '').strip()
    category_id = request.form.get('category_id')
    location = (request.form.get('location') or '').strip()
    submitter_department = (request.form.get('submitter_department') or '').strip()
    submitter_position = (request.form.get('submitter_position') or '').strip()
    problem_date_raw = (request.form.get('problem_date') or '').strip()
    problem = (request.form.get('problem_statement') or '').strip()
    root_cause = (request.form.get('root_cause') or '').strip()
    waste_types = _parse_waste_types(request.form.getlist('waste_types'))
    improvement = (request.form.get('improvement_desc') or '').strip()
    expected = (request.form.get('expected_result') or '').strip()

    if not title:
        return None, 'กรุณาระบุหัวข้อ Kaizen'
    if len(title) > MAX_TITLE_LEN:
        return None, f'หัวข้อยาวเกิน {MAX_TITLE_LEN} ตัวอักษร'
    if not submitter_department:
        return None, 'กรุณาเลือกแผนก'
    if len(submitter_department) > MAX_LOCATION_LEN:
        return None, 'ชื่อแผนกยาวเกินกำหนด'
    allowed_depts = _get_departments()
    if allowed_depts and submitter_department not in allowed_depts:
        extras = {
            (current_user.department or '').strip(),
            (extra_allowed_department or '').strip(),
        }
        if submitter_department not in extras:
            return None, 'กรุณาเลือกแผนกจากรายการที่กำหนด'
    if not submitter_position:
        return None, 'กรุณาระบุตำแหน่ง'
    if len(submitter_position) > MAX_POSITION_LEN:
        return None, 'ตำแหน่งยาวเกินกำหนด'
    if not location:
        return None, 'กรุณาระบุสถานที่'
    if len(location) > MAX_LOCATION_LEN:
        return None, f'สถานที่ยาวเกิน {MAX_LOCATION_LEN} ตัวอักษร'
    if not problem:
        return None, 'กรุณาระบุปัญหาที่พบ'
    if len(problem) > MAX_TEXT_LEN:
        return None, 'รายละเอียดปัญหายาวเกินกำหนด'
    if not root_cause:
        return None, 'กรุณาระบุสาเหตุ'
    if len(root_cause) > MAX_TEXT_LEN:
        return None, 'สาเหตุยาวเกินกำหนด'
    valid_waste = {w['value'] for w in WASTE_TYPES}
    if not waste_types:
        return None, 'กรุณาเลือกประเภท Waste อย่างน้อย 1 ประเภท'
    if not all(w in valid_waste for w in waste_types):
        return None, 'ประเภท Waste ไม่ถูกต้อง'
    waste_type = _waste_types_to_storage(waste_types)
    if not improvement:
        return None, 'กรุณาระบุแนวทางการปรับปรุง'
    if len(improvement) > MAX_TEXT_LEN:
        return None, 'แนวทางแก้ไขยาวเกินกำหนด'
    if not expected:
        return None, 'กรุณาระบุผลประโยชน์ที่คาดหวัง'
    if len(expected) > MAX_TEXT_LEN:
        return None, 'ผลประโยชน์ยาวเกินกำหนด'

    benefit_topic, topic_err = kz_score.parse_topic_from_form(request.form, require=True)
    if topic_err:
        return None, topic_err

    problem_date = None
    if problem_date_raw:
        try:
            problem_date = datetime.strptime(problem_date_raw, '%Y-%m-%d').date()
        except ValueError:
            return None, 'รูปแบบวันที่ไม่ถูกต้อง'

    category_id_int = None
    if category_id:
        try:
            category_id_int = int(category_id)
            cat = KaizenCategory.query.get(category_id_int)
            if not cat or not cat.is_active:
                return None, 'หมวดหมู่ไม่ถูกต้องหรือไม่เปิดใช้งาน'
        except (ValueError, TypeError):
            return None, 'หมวดหมู่ไม่ถูกต้อง'

    if skip_supervisor:
        sup_ids = []
    else:
        sup_raw = _parse_supervisor_ids_from_form()
        sup_ids, sup_err = _validate_supervisor_picks(
            sup_raw if sup_raw is not None else [], current_user.id
        )
        if sup_err:
            return None, sup_err

    return {
        'title': title,
        'category_id': category_id_int,
        'location': location,
        'submitter_department': submitter_department or current_user.department,
        'submitter_position': submitter_position or (current_user.job_title or ''),
        'problem_date': problem_date,
        'problem_statement': problem,
        'root_cause': root_cause,
        'waste_type': waste_type,
        'improvement_desc': improvement,
        'expected_result': expected,
        'benefit_topic': benefit_topic,
        'supervisor_ids': list(sup_ids) if sup_ids is not None else [],
    }, None


def _apply_submission_fields(submission, data):
    submission.title = data['title']
    submission.category_id = data['category_id']
    submission.location = data['location']
    submission.submitter_department = data['submitter_department']
    submission.submitter_position = data['submitter_position']
    submission.problem_date = data['problem_date']
    submission.problem_statement = data['problem_statement']
    submission.root_cause = data['root_cause']
    submission.waste_type = data['waste_type']
    submission.improvement_desc = data['improvement_desc']
    submission.expected_result = data['expected_result']
    submission.self_assessment_scores = kz_score.topic_to_storage(data.get('benefit_topic'))
    submission.updated_at = datetime.now()


def _sha256_storage(storage):
    storage.stream.seek(0)
    digest = hashlib.sha256()
    size = 0
    while True:
        chunk = storage.stream.read(65536)
        if not chunk:
            break
        size += len(chunk)
        digest.update(chunk)
    storage.stream.seek(0)
    return digest.hexdigest(), size


def _sha256_path(relative_path):
    full = _static_photo_path(relative_path)
    if not relative_path or not os.path.isfile(full):
        return None
    digest = hashlib.sha256()
    with open(full, 'rb') as handle:
        for chunk in iter(lambda: handle.read(65536), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _known_upload_digests(relative_paths):
    found = set()
    for path in relative_paths:
        digest = _sha256_path(path)
        if digest:
            found.add(digest)
    return found


def _attach_uploaded_photos(submission):
    """Save uploads and DB rows; return (skipped_count, saved_relative_paths)."""
    skipped = 0
    saved_paths = []
    before_rows = submission.photos.filter_by(photo_type='before').all()
    after_rows = submission.photos.filter_by(photo_type='after').all()
    before_count = len(before_rows)
    after_count = len(after_rows)
    incoming_before = [f for f in request.files.getlist('before_photos') if f and f.filename]
    incoming_after = [f for f in request.files.getlist('after_photos') if f and f.filename]
    before_digests = _known_upload_digests(p.file_path for p in before_rows) if incoming_before else set()
    after_digests = _known_upload_digests(p.file_path for p in after_rows) if incoming_after else set()

    def _take_photo(storage, photo_type, count, digests):
        nonlocal skipped
        if not storage or not storage.filename:
            return count
        if count >= MAX_PHOTOS_PER_TYPE:
            skipped += 1
            return count
        digest, size = _sha256_storage(storage)
        if size > MAX_FILE_SIZE:
            skipped += 1
            return count
        if digest in digests:
            return count
        path = _save_upload(storage)
        if not path:
            skipped += 1
            return count
        db.session.add(KaizenPhoto(submission_id=submission.id, photo_type=photo_type, file_path=path))
        saved_paths.append(path)
        digests.add(digest)
        return count + 1

    for storage in incoming_before:
        before_count = _take_photo(storage, 'before', before_count, before_digests)
    for storage in incoming_after:
        after_count = _take_photo(storage, 'after', after_count, after_digests)
    return skipped, saved_paths


def _attach_uploaded_documents(submission):
    """Save standard document uploads; return (skipped_count, saved_relative_paths)."""
    skipped = 0
    saved_paths = []
    existing = submission.attachments.all()
    doc_count = len(existing)
    incoming_docs = [f for f in request.files.getlist('standard_docs') if f and f.filename]
    digests = _known_upload_digests(a.file_path for a in existing) if incoming_docs else set()

    for storage in incoming_docs:
        if not storage or not storage.filename:
            continue
        if doc_count >= MAX_ATTACHMENTS:
            skipped += 1
            continue
        digest, size = _sha256_storage(storage)
        if size > MAX_DOC_SIZE:
            skipped += 1
            continue
        if digest in digests:
            continue
        saved = _save_document_upload(storage)
        if saved:
            db.session.add(KaizenAttachment(
                submission_id=submission.id,
                file_path=saved['path'],
                original_name=saved['original_name'],
            ))
            saved_paths.append(saved['path'])
            digests.add(digest)
            doc_count += 1
        else:
            skipped += 1
    return skipped, saved_paths


def _mark_attachments_for_deletion(submission):
    """Remove selected attachments from DB; return file paths to delete after commit."""
    paths_to_remove = []
    for aid_raw in request.form.getlist('delete_attachment_ids'):
        try:
            aid = int(aid_raw)
        except (ValueError, TypeError):
            continue
        att = KaizenAttachment.query.filter_by(id=aid, submission_id=submission.id).first()
        if not att:
            continue
        paths_to_remove.append(att.file_path)
        db.session.delete(att)
    return paths_to_remove


def _submission_upload_paths(submission):
    """Collect all upload file paths for a submission."""
    paths = [p.file_path for p in submission.photos]
    paths.extend(a.file_path for a in submission.attachments)
    return paths


def _mark_photos_for_deletion(submission):
    """Mark photos for deletion in DB only; return file paths to remove after commit."""
    paths_to_remove = []
    for pid_raw in request.form.getlist('delete_photo_ids'):
        try:
            pid = int(pid_raw)
        except (ValueError, TypeError):
            continue
        photo = KaizenPhoto.query.filter_by(id=pid, submission_id=submission.id).first()
        if not photo:
            continue
        paths_to_remove.append(photo.file_path)
        db.session.delete(photo)
    return paths_to_remove


def _saved_uploads_payload(submission):
    """Files already stored, so the browser can drop its pending copies."""
    def photo(row):
        return {
            'id': row.id,
            'url': url_for('static', filename=row.file_path),
        }

    def doc(row):
        name = row.original_name or (row.file_path or '').rsplit('/', 1)[-1]
        return {'id': row.id, 'name': name}

    return {
        'before': [photo(row) for row in submission.photos.filter_by(photo_type='before').all()],
        'after': [photo(row) for row in submission.photos.filter_by(photo_type='after').all()],
        'docs': [doc(row) for row in submission.attachments.all()],
    }


def _apply_draft_assignees(submission, data):
    ids = data.get('supervisor_ids')
    if ids is None:
        return
    kz_wf._set_assignees(submission, ids, current_user.id)


def _process_submission_uploads(submission):
    """Delete marked files, attach new photos/docs. Returns (remove_paths, skipped, uploaded_paths)."""
    paths_to_remove = _mark_photos_for_deletion(submission)
    paths_to_remove.extend(_mark_attachments_for_deletion(submission))
    skipped_photos, photo_paths = _attach_uploaded_photos(submission)
    skipped_docs, doc_paths = _attach_uploaded_documents(submission)
    uploaded_paths = photo_paths + doc_paths
    skipped = skipped_photos + skipped_docs
    return paths_to_remove, skipped, uploaded_paths


def _get_editable_submission(submission_id):
    """Own submission returned for edit only."""
    submission = KaizenSubmission.query.get_or_404(submission_id)
    if submission.user_id != current_user.id:
        flash('ไม่มีสิทธิ์แก้ไขงานนี้', 'danger')
        return None
    if submission.status != kz_wf.STATUS_PENDING:
        flash('แก้ไขได้เฉพาะงานที่อยู่ในสถานะรอตรวจสอบเท่านั้น', 'warning')
        return None
    return submission


def _get_admin_editable_submission(submission_id):
    """Admin may edit content after approve / reject / implement."""
    denied = _kaizen_admin_required()
    if denied:
        return None, denied
    submission = KaizenSubmission.query.get_or_404(submission_id)
    if not kz_wf.can_admin_edit_content(submission):
        flash('แก้ไขเนื้อหาได้หลังอนุมัติ ปฏิเสธ หรือนำไปใช้แล้ว', 'warning')
        return None, redirect(url_for('kaizen_bp.kaizen_admin_dashboard'))
    return submission, None


def _submit_benefit_payload(submission=None, form_data=None):
    """Selected benefit topics + follow-up details for the submit form."""
    if form_data is not None and 'benefit_topic' in form_data:
        raw = form_data.get('benefit_topic')
        if isinstance(raw, dict):
            return kz_score.payload_from_storage(raw)
        if raw:
            return kz_score.payload_from_storage({'topics': [raw], 'details': {}})
        return {'topics': [], 'details': {}}
    if submission and submission.self_assessment_scores:
        return kz_score.payload_from_storage(submission.self_assessment_scores)
    return {'topics': [], 'details': {}}


def _submit_form_context(submission=None, prefill_location='', form_data=None, wizard_start_step=1, admin_edit=False):
    categories = KaizenCategory.query.filter_by(is_active=True).order_by(KaizenCategory.order_index).all()
    department_options = _get_department_options()
    departments = [o['value'] for o in department_options]
    draft_mode = submission is not None and submission.status == kz_wf.STATUS_DRAFT and not admin_edit
    edit_mode = admin_edit or (submission is not None and submission.status == kz_wf.STATUS_PENDING)
    payload = _submit_benefit_payload(submission, form_data)
    ctx = {
        'categories': categories,
        'waste_types': WASTE_TYPES,
        'score_criteria': kz_score.KAIZEN_SCORE_CRITERIA,
        'user_benefit_criteria': kz_score.USER_BENEFIT_CRITERIA,
        'benefit_topics': payload.get('topics') or [],
        'benefit_details': payload.get('details') or {},
        'benefit_topic': (payload.get('topics') or [None])[0],
        'departments': departments,
        'department_options': department_options,
        'edit_mode': edit_mode,
        'admin_edit': admin_edit,
        'draft_mode': draft_mode,
        'submission': submission,
        'form_data': form_data,
        'wizard_start_step': wizard_start_step,
        'active_page': 'admin' if admin_edit else ('my' if (edit_mode or draft_mode) else 'submit'),
    }
    if draft_mode:
        ctx.update({
            'form_action': url_for('kaizen_bp.kaizen_submit'),
            'cancel_url': url_for('kaizen_bp.kaizen_my') + f'#kz-{submission.id}',
            'prefill_location': submission.location or '',
            'prefill_department': submission.submitter_department or current_user.department,
            'prefill_position': submission.submitter_position or (current_user.job_title or ''),
        })
    elif admin_edit:
        ctx.update({
            'form_action': url_for('kaizen_bp.kaizen_admin_edit', submission_id=submission.id),
            'cancel_url': url_for('kaizen_bp.kaizen_admin_dashboard'),
            'prefill_location': submission.location or '',
            'prefill_department': submission.submitter_department or '',
            'prefill_position': submission.submitter_position or '',
        })
    elif edit_mode:
        ctx.update({
            'form_action': url_for('kaizen_bp.kaizen_edit', submission_id=submission.id),
            'cancel_url': url_for('kaizen_bp.kaizen_my') + f'#kz-{submission.id}',
            'prefill_location': submission.location or '',
            'prefill_department': submission.submitter_department or current_user.department,
            'prefill_position': submission.submitter_position or (current_user.job_title or ''),
        })
    else:
        ctx.update({
            'form_action': url_for('kaizen_bp.kaizen_submit'),
            'cancel_url': url_for('kaizen_bp.kaizen_home'),
            'prefill_location': prefill_location,
            'prefill_department': current_user.department,
            'prefill_position': current_user.job_title or '',
        })
    ctx['initial_supervisor_ids'] = _initial_supervisor_ids(submission, form_data)
    ctx['preserved_draft_id'] = _preserved_draft_id(submission)
    ctx['current_user_job_level'] = _parse_job_level(current_user.job_title)
    ctx['profile_supervisor_name'] = (
        current_user.kaizen_supervisor.name
        if current_user.kaizen_supervisor else ''
    )
    return ctx


# Handle CSRF errors gracefully
@kaizen_bp.errorhandler(CSRFError)
def handle_csrf_error(e):
    if request.path.startswith('/kaizen/api/') or request.is_json:
        return jsonify({'success': False, 'message': 'CSRF token หมดอายุ กรุณารีเฟรชหน้าแล้วลองใหม่'}), 400
    flash('เซสชันหมดอายุ กรุณารีเฟรชหน้าแล้วลองใหม่', 'danger')
    if request.path.endswith('/submit') or '/edit' in request.path:
        return render_template(
            'kaizen_submit.html',
            **_submit_form_error_context(prefill_location=(request.form.get('location') or '').strip()),
        ), 400
    return redirect(request.referrer or url_for('kaizen_bp.kaizen_home'))


# ============================================================
# User Pages
# ============================================================
@kaizen_bp.route('/kaizen/manual')
@login_required
def kaizen_manual():
    """Legacy URL — manuals now live in the portal navbar help hub."""
    return redirect(url_for('help_bp.help_app', app_id='kaizen'))


@kaizen_bp.route('/kaizen/manual.pdf')
@login_required
def kaizen_manual_pdf():
    return redirect(url_for('help_bp.help_app_pdf', app_id='kaizen'))


@kaizen_bp.route('/kaizen/manual/refresh-images', methods=['POST'])
@login_required
@csrf.exempt
def kaizen_manual_refresh_images():
    """Admin helper: re-capture UI screenshots for the manual."""
    if not (current_user.has_kaizen_access or current_user.is_superadmin):
        return jsonify({'success': False, 'message': 'Forbidden'}), 403
    from app.kaizen_manual_images import ensure_manual_images, list_available_figures
    try:
        # Capture against an in-process temp server (current code), not the
        # possibly-stale main process.
        paths = ensure_manual_images(force=True, base_url=None)
    except Exception as exc:
        current_app.logger.exception('manual image refresh failed')
        return jsonify({'success': False, 'message': str(exc)}), 500
    return jsonify({
        'success': True,
        'captured': len(paths),
        'images': list_available_figures(),
        'message': f'อัปเดตภาพประกอบ {len(paths)} รายการแล้ว',
    })


@kaizen_bp.route('/kaizen/manual/_capture-auth')
def kaizen_manual_capture_auth():
    """One-time signed login used only by the screenshot capture tooling."""
    from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
    token = (request.args.get('token') or '').strip()
    nxt = (request.args.get('next') or url_for('kaizen_bp.kaizen_home')).strip()
    if not token:
        return redirect(url_for('main.login'))
    # Prevent open redirect
    if not nxt.startswith('/') or nxt.startswith('//'):
        nxt = url_for('kaizen_bp.kaizen_home')
    ser = URLSafeTimedSerializer(current_app.config['SECRET_KEY'], salt='kz-manual-capture')
    try:
        data = ser.loads(token, max_age=120)
    except SignatureExpired:
        flash('ลิงก์แคปภาพหมดอายุ', 'warning')
        return redirect(url_for('main.login'))
    except BadSignature:
        flash('ลิงก์แคปภาพไม่ถูกต้อง', 'danger')
        return redirect(url_for('main.login'))
    from app.models import User
    from flask import session as flask_session
    from flask_login import login_user
    import time as _time
    user = User.query.get(int(data.get('uid') or 0))
    if not user or not user.is_active:
        flash('ไม่พบผู้ใช้สำหรับแคปภาพ', 'danger')
        return redirect(url_for('main.login'))
    login_user(user, remember=False)
    # Required when user.force_logout_at is set — see load_user() in app/__init__.py
    flask_session['login_time'] = _time.time()
    flask_session.permanent = True
    return redirect(nxt)


@kaizen_bp.route('/kaizen/')
@login_required
def kaizen_home():
    """Kaizen hub — personal stats + community gallery."""
    total = KaizenSubmission.query.filter_by(user_id=current_user.id).count()
    reviewing = KaizenSubmission.query.filter(
        KaizenSubmission.user_id == current_user.id,
        KaizenSubmission.status.in_(kz_wf.PENDING_QUEUE_STATUSES),
    ).count()
    approved = KaizenSubmission.query.filter_by(user_id=current_user.id, status='approved').count()
    implemented = KaizenSubmission.query.filter_by(user_id=current_user.id, status='implemented').count()
    stats = {
        'total': total,
        'submitted': total,
        'reviewing': reviewing,
        'completed': approved + implemented,
        'approved': approved,
        'pending': reviewing,
        'points': db.session.query(db.func.coalesce(db.func.sum(KaizenSubmission.points), 0)) \
            .filter_by(user_id=current_user.id).scalar() or 0,
    }
    my_recent = KaizenSubmission.query.filter_by(user_id=current_user.id) \
        .order_by(KaizenSubmission.created_at.desc()).limit(3).all()
    community = _gallery_community_stats()
    gallery = _fetch_gallery_submissions(limit=GALLERY_LOAD_LIMIT)
    gallery_loaded = len(gallery)
    gallery_truncated = gallery_loaded < community['total']
    engagement = _submission_engagement([s.id for s in gallery], current_user.id)
    categories = KaizenCategory.query.filter_by(is_active=True).order_by(KaizenCategory.order_index).all()
    departments = sorted({
        (s.submitter_department or (s.user.department if s.user else '') or 'ไม่ระบุ')
        for s in gallery
    })
    top = _top_submitters(limit=5)
    lean_tips = [
        'Kaizen เริ่มจากการสังเกตปัญหาเล็กๆ ในหน้างานของคุณ — 1 คน 1 ไอเดีย',
        'เลือกประเภท Waste ให้ตรงกับปัญหา เพื่อให้คณะกรรมการประเมินได้แม่นยำ',
        'ถ่ายรูป Before/After ช่วยให้ไอเดียของคุณโดดเด่นและเข้าใจง่ายขึ้น',
        'ชมผลงานเพื่อนร่วมงานเพื่อหาแรงบันดาลใจ — แล้วส่งไอเดียของคุณต่อได้เลย',
    ]
    tip_index = datetime.now().isocalendar()[1] % len(lean_tips)
    return render_template(
        'kaizen_home.html',
        stats=stats,
        my_recent=my_recent,
        gallery=gallery,
        engagement=engagement,
        community=community,
        filter_categories=categories,
        filter_departments=departments,
        leaderboard=top,
        lean_tip=lean_tips[tip_index],
        active_page='home',
        gallery_loaded=gallery_loaded,
        gallery_truncated=gallery_truncated,
    )


@kaizen_bp.route('/kaizen/<int:submission_id>')
@login_required
def kaizen_view(submission_id):
    """Public read-only view of a peer's Kaizen submission."""
    submission = KaizenSubmission.query.get_or_404(submission_id)
    is_owner = submission.user_id == current_user.id
    if not _can_view_submission(submission):
        flash('ไม่สามารถดูผลงานนี้ได้', 'warning')
        return redirect(url_for('kaizen_bp.kaizen_home'))
    eng = _submission_engagement([submission.id], current_user.id).get(submission.id, _empty_engagement())
    return render_template(
        'kaizen_view.html',
        submission=submission,
        is_owner=is_owner,
        engagement=eng,
        score_criteria=kz_score.KAIZEN_SCORE_CRITERIA,
        benefit_rows=kz_score.payload_view_rows(submission.self_assessment_scores),
        benefit_topic=kz_score.topic_from_storage(submission.self_assessment_scores),
        active_page='home',
    )


@kaizen_bp.route('/kaizen/<int:submission_id>/export.pdf')
@login_required
def kaizen_export_pdf(submission_id):
    """Export a Kaizen submission as PDF with embedded photos."""
    submission = KaizenSubmission.query.get_or_404(submission_id)
    if not _can_view_submission(submission):
        flash('ไม่สามารถส่งออกผลงานนี้ได้', 'warning')
        return redirect(url_for('kaizen_bp.kaizen_home'))

    from app.kaizen_branding import get_kaizen_branding
    from app.kaizen_pdf import build_kaizen_pdf

    try:
        branding = get_kaizen_branding()
        pdf_buffer = build_kaizen_pdf(submission, app_name=branding['app_name'])
    except Exception as exc:
        current_app.logger.exception('Kaizen PDF export failed: %s', exc)
        flash('ส่งออก PDF ไม่สำเร็จ — กรุณาลองใหม่หรือติดต่อผู้ดูแลระบบ', 'danger')
        return redirect(url_for('kaizen_bp.kaizen_view', submission_id=submission_id))

    safe_code = (submission.code or f'KZ-{submission.id}').replace('/', '-')
    filename = f'{safe_code}_kaizen.pdf'
    return send_file(
        pdf_buffer,
        mimetype='application/pdf',
        as_attachment=True,
        download_name=filename,
    )


@kaizen_bp.route('/kaizen/submit', methods=['GET', 'POST'])
@login_required
def kaizen_submit():
    """Submit a new Kaizen idea."""
    if request.method == 'POST':
        data, err = _parse_and_validate_kaizen_form()
        if err:
            flash(err, 'danger')
            return render_template(
                'kaizen_submit.html',
                **_submit_form_error_context(
                    prefill_location=(request.form.get('location') or '').strip(),
                    error_msg=err,
                ),
            )

        for attempt in range(CODE_GEN_RETRIES):
            uploaded_paths = []
            paths_to_remove = []
            try:
                draft_id_raw = (request.form.get('draft_id') or '').strip()
                draft_submission = None
                if draft_id_raw:
                    try:
                        draft_submission = _get_owned_draft(int(draft_id_raw), flash_errors=False)
                    except (ValueError, TypeError):
                        draft_submission = None
                if draft_id_raw and not draft_submission:
                    flash('ไม่พบร่างงาน กรุณาบันทึกร่างใหม่', 'danger')
                    return render_template(
                        'kaizen_submit.html',
                        **_submit_form_error_context(error_msg='ไม่พบร่างงาน'),
                    )

                if draft_submission:
                    submission = draft_submission
                    _apply_submission_fields(submission, data)
                    paths_to_remove, skipped_files, uploaded_paths = _process_submission_uploads(submission)
                    submission.code = _generate_code(offset=attempt)
                    submission.draft_step = None
                    kz_wf.init_submission_workflow(
                        submission, current_user,
                        supervisor_ids=data.get('supervisor_ids'),
                    )
                else:
                    submission = KaizenSubmission(
                        code=_generate_code(offset=attempt),
                        user_id=current_user.id,
                        points=0,
                    )
                    _apply_submission_fields(submission, data)
                    db.session.add(submission)
                    db.session.flush()

                    paths_to_remove, skipped_files, uploaded_paths = _process_submission_uploads(submission)
                    kz_wf.init_submission_workflow(
                        submission, current_user,
                        supervisor_ids=data.get('supervisor_ids'),
                    )
                db.session.commit()
                _remove_photo_files(paths_to_remove)
                _log_kaizen_action('kaizen.submit', submission.id, {'code': submission.code, 'title': data['title']})
                if skipped_files:
                    flash(
                        f'ส่งงาน Kaizen หมายเลข {submission.code} เรียบร้อยแล้ว '
                        f'(ข้ามไฟล์ {skipped_files} รายการ — ขนาด ประเภท หรือจำนวนไม่รองรับ)',
                        'warning',
                    )
                else:
                    flash(f'ส่งงาน Kaizen หมายเลข {submission.code} เรียบร้อยแล้ว', 'success')
                return redirect(url_for('kaizen_bp.kaizen_my'))
            except IntegrityError:
                db.session.rollback()
                _remove_photo_files(uploaded_paths)
                if attempt == CODE_GEN_RETRIES - 1:
                    flash('ไม่สามารถสร้างรหัสงานได้ กรุณาลองใหม่อีกครั้ง', 'danger')
                    return render_template(
                        'kaizen_submit.html',
                        **_submit_form_error_context(error_msg='ไม่สามารถสร้างรหัสงานได้'),
                    )
            except ValueError as exc:
                db.session.rollback()
                _remove_photo_files(uploaded_paths)
                msg = str(exc) or 'ไม่สามารถเริ่ม workflow ได้'
                flash(msg, 'danger')
                return render_template(
                    'kaizen_submit.html',
                    **_submit_form_error_context(error_msg=msg),
                )
            except Exception:
                db.session.rollback()
                _remove_photo_files(uploaded_paths)
                current_app.logger.exception('Kaizen submit failed')
                flash('เกิดข้อผิดพลาดในการบันทึก กรุณาลองใหม่อีกครั้ง', 'danger')
                return render_template(
                    'kaizen_submit.html',
                    **_submit_form_error_context(error_msg='เกิดข้อผิดพลาดในการบันทึก'),
                )

    location = (request.args.get('location') or '').strip()
    title = (request.args.get('title') or '').strip()[:200]
    problem = (request.args.get('problem') or '').strip()[:2000]
    cause = (request.args.get('cause') or '').strip()[:2000]
    improve = (request.args.get('improve') or '').strip()[:2000]
    form_data = None
    if any((title, problem, cause, improve)):
        form_data = {
            'title': title,
            'problem_statement': problem,
            'root_cause': cause,
            'improvement_desc': improve,
            'location': location[:100],
            'submitter_department': current_user.department or '',
            'submitter_position': current_user.job_title or '',
        }
    return render_template(
        'kaizen_submit.html',
        **_submit_form_context(prefill_location=location, form_data=form_data),
    )


@kaizen_bp.route('/kaizen/<int:submission_id>/edit', methods=['GET', 'POST'])
@login_required
def kaizen_edit(submission_id):
    """Edit own pending Kaizen submission."""
    submission = _get_editable_submission(submission_id)
    if not submission:
        return redirect(url_for('kaizen_bp.kaizen_my'))

    if request.method == 'POST':
        data, err = _parse_and_validate_kaizen_form()
        if err:
            flash(err, 'danger')
            return render_template(
                'kaizen_submit.html',
                **_submit_form_error_context(submission=submission, error_msg=err),
            )

        uploaded_paths = []
        paths_to_remove = []
        try:
            _apply_submission_fields(submission, data)
            paths_to_remove, skipped_files, uploaded_paths = _process_submission_uploads(submission)
            kz_wf.resubmit_after_edit(
                submission, current_user,
                supervisor_ids=data.get('supervisor_ids'),
            )
            db.session.commit()
            _remove_photo_files(paths_to_remove)
            _log_kaizen_action('kaizen.update', submission.id, {'code': submission.code, 'title': data['title']})
            if skipped_files:
                flash(
                    f'บันทึกการแก้ไข {submission.code} เรียบร้อยแล้ว '
                    f'(ข้ามรูป {skipped_files} ไฟล์ — ขนาด ประเภท หรือจำนวนไม่รองรับ)',
                    'warning',
                )
            else:
                flash(f'บันทึกการแก้ไข {submission.code} เรียบร้อยแล้ว', 'success')
            return redirect(url_for('kaizen_bp.kaizen_my') + f'#kz-{submission.id}')
        except ValueError as exc:
            db.session.rollback()
            _remove_photo_files(uploaded_paths)
            msg = str(exc) or 'ไม่สามารถส่งงานใหม่ได้'
            flash(msg, 'danger')
            return render_template(
                'kaizen_submit.html',
                **_submit_form_error_context(submission=submission, error_msg=msg),
            )
        except Exception:
            db.session.rollback()
            _remove_photo_files(uploaded_paths)
            current_app.logger.exception('Kaizen edit failed')
            flash('เกิดข้อผิดพลาดในการบันทึก กรุณาลองใหม่อีกครั้ง', 'danger')
            return render_template(
                'kaizen_submit.html',
                **_submit_form_error_context(submission=submission, error_msg='เกิดข้อผิดพลาดในการบันทึก'),
            )

    return render_template('kaizen_submit.html', **_submit_form_context(submission=submission))


@kaizen_bp.route('/kaizen/submit/draft/<int:submission_id>')
@login_required
def kaizen_submit_draft(submission_id):
    """Resume a saved draft."""
    submission = _get_owned_draft(submission_id)
    if not submission:
        return redirect(url_for('kaizen_bp.kaizen_my'))
    flash(f'กำลังกรอกต่อร่าง {submission.code}', 'info')
    return render_template(
        'kaizen_submit.html',
        **_submit_form_context(
            submission=submission,
            wizard_start_step=submission.draft_step or 1,
        ),
    )


@kaizen_bp.route('/kaizen/api/draft', methods=['POST'])
@login_required
def api_save_draft():
    """Save or update an in-progress Kaizen draft."""
    data, err = _parse_draft_form()
    if err:
        return jsonify({'success': False, 'message': err}), 400

    draft_id_raw = (request.form.get('draft_id') or '').strip()
    draft = None
    if draft_id_raw:
        try:
            draft = _get_owned_draft(int(draft_id_raw), flash_errors=False)
        except (ValueError, TypeError):
            draft = None
        if draft_id_raw and not draft:
            return jsonify({'success': False, 'message': 'ไม่พบร่างงาน'}), 404

    for attempt in range(CODE_GEN_RETRIES):
        uploaded_paths = []
        paths_to_remove = []
        skipped_files = 0
        try:
            if draft:
                submission = draft
                _apply_draft_fields(submission, data)
                paths_to_remove, skipped_files, uploaded_paths = _process_submission_uploads(submission)
                _apply_draft_assignees(submission, data)
            else:
                submission = KaizenSubmission(
                    code=_generate_draft_code(current_user.id, offset=attempt),
                    user_id=current_user.id,
                    points=0,
                )
                _apply_draft_fields(submission, data)
                db.session.add(submission)
                db.session.flush()
                paths_to_remove, skipped_files, uploaded_paths = _process_submission_uploads(submission)
                _apply_draft_assignees(submission, data)

            db.session.commit()
            _remove_photo_files(paths_to_remove)
            _log_kaizen_action('kaizen.draft.save', submission.id, {
                'code': submission.code,
                'wizard_step': data['wizard_step'],
            })
            msg = 'บันทึกร่างแล้ว — กลับมากรอกต่อได้จาก「งานของฉัน」'
            if skipped_files:
                msg += f' (ข้ามไฟล์ {skipped_files} รายการ)'
            warning = data.get('supervisor_warning')
            if warning:
                msg += ' · ' + warning
            return jsonify({
                'success': True,
                'draft_id': submission.id,
                'code': submission.code,
                'wizard_step': submission.draft_step,
                'message': msg,
                'warning': warning or '',
                'uploads': _saved_uploads_payload(submission),
                'resume_url': url_for('kaizen_bp.kaizen_submit_draft', submission_id=submission.id),
            })
        except IntegrityError:
            db.session.rollback()
            _remove_photo_files(uploaded_paths)
            if draft or attempt == CODE_GEN_RETRIES - 1:
                current_app.logger.exception('Kaizen draft save failed (code collision)')
                return jsonify({'success': False, 'message': 'บันทึกร่างไม่สำเร็จ กรุณาลองใหม่'}), 500
        except Exception:
            db.session.rollback()
            _remove_photo_files(uploaded_paths)
            current_app.logger.exception('Kaizen draft save failed')
            return jsonify({'success': False, 'message': 'บันทึกร่างไม่สำเร็จ กรุณาลองใหม่'}), 500

    return jsonify({'success': False, 'message': 'บันทึกร่างไม่สำเร็จ กรุณาลองใหม่'}), 500


@kaizen_bp.route('/kaizen/api/draft/<int:submission_id>', methods=['DELETE'])
@login_required
def api_delete_draft(submission_id):
    """Delete own draft."""
    submission = _get_owned_draft(submission_id, flash_errors=False)
    if not submission:
        return jsonify({'success': False, 'message': 'ไม่พบร่างงาน'}), 404

    code = submission.code
    upload_paths = _submission_upload_paths(submission)
    _log_kaizen_action('kaizen.draft.delete', submission.id, {'code': code})
    db.session.delete(submission)
    db.session.commit()
    _remove_photo_files(upload_paths)
    return jsonify({'success': True, 'message': f'ลบร่าง {code} แล้ว'})


MY_PAGE_GROUPS = (
    ('active', 'กำลังดำเนินการ', 'รอตรวจ · ส่งกลับแก้ไข', 'fa-clock'),
    ('draft', 'ร่าง', 'ยังไม่ส่งเข้า workflow', 'fa-save'),
    ('done', 'สำเร็จ', 'อนุมัติ · นำไปใช้แล้ว', 'fa-check-circle'),
    ('closed', 'ปิด / ยกเลิก', 'ปฏิเสธ · ถอนการส่ง', 'fa-archive'),
)


def _my_page_group_key(status):
    if status == kz_wf.STATUS_DRAFT:
        return 'draft'
    if status in kz_wf.PENDING_QUEUE_STATUSES:
        return 'active'
    if status in (kz_wf.STATUS_APPROVED, kz_wf.STATUS_IMPLEMENTED):
        return 'done'
    if status in (kz_wf.STATUS_REJECTED, kz_wf.STATUS_CANCELLED):
        return 'closed'
    return 'other'


def _my_page_submission_groups(submissions):
    buckets = {group_id: [] for group_id, *_ in MY_PAGE_GROUPS}
    buckets['other'] = []
    for submission in submissions:
        buckets[_my_page_group_key(submission.status)].append(submission)
    return [
        {
            'id': group_id,
            'label': label,
            'hint': hint,
            'icon': icon,
            'items': buckets[group_id],
        }
        for group_id, label, hint, icon in MY_PAGE_GROUPS
        if buckets[group_id]
    ]


@kaizen_bp.route('/kaizen/my')
@login_required
def kaizen_my():
    """My Kaizen submissions."""
    submissions = KaizenSubmission.query.filter_by(user_id=current_user.id) \
        .order_by(KaizenSubmission.created_at.desc()).all()
    stats = {
        'total': len(submissions),
        'pending': sum(1 for s in submissions if s.status in kz_wf.PENDING_QUEUE_STATUSES),
        'pending_supervisor': sum(1 for s in submissions if s.status == kz_wf.STATUS_PENDING_SUPERVISOR),
        'pending_admin': sum(1 for s in submissions if s.status == kz_wf.STATUS_PENDING_ADMIN),
        'returned': sum(1 for s in submissions if s.status == kz_wf.STATUS_PENDING),
        'approved': sum(1 for s in submissions if s.status == kz_wf.STATUS_APPROVED),
        'implemented': sum(1 for s in submissions if s.status == kz_wf.STATUS_IMPLEMENTED),
        'rejected': sum(1 for s in submissions if s.status == kz_wf.STATUS_REJECTED),
        'cancelled': sum(1 for s in submissions if s.status == kz_wf.STATUS_CANCELLED),
        'drafts': sum(1 for s in submissions if s.status == kz_wf.STATUS_DRAFT),
        'points': sum(s.points or 0 for s in submissions),
    }
    return render_template(
        'kaizen_my.html',
        submissions=submissions,
        submission_groups=_my_page_submission_groups(submissions),
        stats=stats,
        active_page='my',
    )


@kaizen_bp.route('/kaizen/api/my/workflows')
@login_required
def api_my_workflows():
    """Bulk workflow data for the owner's My Kaizen page."""
    submissions = KaizenSubmission.query.filter_by(user_id=current_user.id).filter(
        KaizenSubmission.status != kz_wf.STATUS_DRAFT,
    ).all()
    workflows = {str(s.id): kz_wf.workflow_to_dict(s) for s in submissions}
    return jsonify({'success': True, 'workflows': workflows})


@kaizen_bp.route('/kaizen/leaderboard')
@login_required
def kaizen_leaderboard():
    return render_template('kaizen_leaderboard.html', leaderboard=_top_submitters(limit=50), active_page='leaderboard')


@kaizen_bp.route('/kaizen/api/leaderboard')
@login_required
def api_leaderboard():
    return jsonify({'success': True, 'data': _top_submitters(limit=50)})


@kaizen_bp.route('/kaizen/api/vote', methods=['POST'])
@login_required
def api_vote():
    """Backward-compatible like toggle."""
    data = request.get_json(silent=True) or {}
    return _handle_reaction(data.get('submission_id'), 'like')


@kaizen_bp.route('/kaizen/api/reaction', methods=['POST'])
@login_required
def api_reaction():
    data = request.get_json(silent=True) or {}
    reaction = data.get('reaction')
    if reaction not in ('like', 'dislike'):
        return jsonify({'success': False, 'message': 'ประเภทการโต้ตอบไม่ถูกต้อง'}), 400
    return _handle_reaction(data.get('submission_id'), reaction)


def _handle_reaction(submission_id, reaction):
    if not submission_id:
        return jsonify({'success': False, 'message': 'ไม่พบผลงาน'}), 400
    submission, err = _get_submission_or_json_error(submission_id)
    if err:
        return err
    if submission.status not in ENGAGEMENT_STATUSES:
        return jsonify({'success': False, 'message': 'ไม่สามารถโต้ตอบกับผลงานนี้ได้'}), 400

    existing = KaizenVote.query.filter_by(
        submission_id=submission.id, user_id=current_user.id
    ).first()
    user_reaction = None
    if existing:
        if existing.reaction_type == reaction:
            db.session.delete(existing)
        else:
            existing.reaction_type = reaction
            user_reaction = reaction
    else:
        db.session.add(KaizenVote(
            submission_id=submission.id,
            user_id=current_user.id,
            reaction_type=reaction,
        ))
        user_reaction = reaction

    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        existing = KaizenVote.query.filter_by(
            submission_id=submission.id, user_id=current_user.id
        ).first()
        if existing:
            if existing.reaction_type == reaction:
                db.session.delete(existing)
                user_reaction = None
            else:
                existing.reaction_type = reaction
                user_reaction = reaction
            db.session.commit()
        else:
            return jsonify({'success': False, 'message': 'ไม่สามารถบันทึกการโต้ตอบได้ กรุณาลองใหม่'}), 409

    return jsonify({
        'success': True,
        'reaction': user_reaction,
        'likes': submission.like_count,
        'dislikes': submission.dislike_count,
        'voted': user_reaction == 'like',
        'count': submission.like_count,
    })


@kaizen_bp.route('/kaizen/api/<int:submission_id>/comments', methods=['GET'])
@login_required
def api_comments_list(submission_id):
    submission, err = _get_submission_or_json_error(submission_id)
    if err:
        return err
    if submission.status not in ENGAGEMENT_STATUSES:
        return jsonify({'success': False, 'message': 'ไม่สามารถดูความคิดเห็นได้'}), 400
    offset = max(request.args.get('offset', 0, type=int), 0)
    limit = min(max(request.args.get('limit', 100, type=int), 1), 100)
    total_count = submission.comment_count
    rows = KaizenComment.query.filter_by(submission_id=submission.id) \
        .order_by(KaizenComment.created_at.asc()).offset(offset).limit(limit).all()
    return jsonify({
        'success': True,
        'comments': [_comment_to_dict(c, current_user) for c in rows],
        'count': total_count,
        'offset': offset,
        'has_more': offset + len(rows) < total_count,
    })


@kaizen_bp.route('/kaizen/api/<int:submission_id>/comments', methods=['POST'])
@login_required
def api_comments_create(submission_id):
    submission, err = _get_submission_or_json_error(submission_id)
    if err:
        return err
    if submission.status not in ENGAGEMENT_STATUSES:
        return jsonify({'success': False, 'message': 'ไม่สามารถแสดงความคิดเห็นได้'}), 400
    data = request.get_json(silent=True) or {}
    body = (data.get('body') or '').strip()
    if not body:
        return jsonify({'success': False, 'message': 'กรุณาพิมพ์ความคิดเห็น'}), 400
    if len(body) > 500:
        return jsonify({'success': False, 'message': 'ความคิดเห็นยาวเกิน 500 ตัวอักษร'}), 400

    comment = KaizenComment(
        submission_id=submission.id,
        user_id=current_user.id,
        body=body,
    )
    db.session.add(comment)
    db.session.commit()
    return jsonify({
        'success': True,
        'comment': _comment_to_dict(comment, current_user),
        'count': submission.comment_count,
    })


@kaizen_bp.route('/kaizen/api/comments/<int:comment_id>', methods=['PUT', 'DELETE'])
@login_required
def api_comment_update(comment_id):
    comment, err = _get_comment_or_json_error(comment_id)
    if err:
        return err
    submission = comment.submission
    if not submission or submission.status not in ENGAGEMENT_STATUSES:
        return jsonify({'success': False, 'message': 'ไม่สามารถจัดการความคิดเห็นได้'}), 400

    if request.method == 'DELETE':
        if not _can_delete_kaizen_comment(comment, current_user):
            return jsonify({'success': False, 'message': 'ไม่มีสิทธิ์ลบความคิดเห็นนี้'}), 403
        submission_id = submission.id
        comment_id_val = comment.id
        db.session.delete(comment)
        db.session.commit()
        _log_kaizen_action(
            'kaizen_comment_delete',
            submission_id,
            f'comment_id={comment_id_val} by user={current_user.id}',
        )
        remaining = KaizenSubmission.query.get(submission_id)
        return jsonify({
            'success': True,
            'comment_id': comment_id_val,
            'count': remaining.comment_count if remaining else 0,
        })

    if comment.user_id != current_user.id:
        return jsonify({'success': False, 'message': 'แก้ไขได้เฉพาะความคิดเห็นของตนเอง'}), 403
    data = request.get_json(silent=True) or {}
    body = (data.get('body') or '').strip()
    if not body:
        return jsonify({'success': False, 'message': 'กรุณาพิมพ์ความคิดเห็น'}), 400
    if len(body) > 500:
        return jsonify({'success': False, 'message': 'ความคิดเห็นยาวเกิน 500 ตัวอักษร'}), 400
    comment.body = body
    comment.updated_at = datetime.now()
    db.session.commit()
    return jsonify({
        'success': True,
        'comment': _comment_to_dict(comment, current_user),
    })


# ============================================================
# Admin Pages & APIs
# ============================================================
@kaizen_bp.route('/kaizen/admin/dashboard')
@login_required
def kaizen_admin_dashboard():
    resp = _kaizen_admin_required()
    if resp:
        return resp
    return render_template('kaizen_admin_dashboard.html', active_page='admin')


@kaizen_bp.route('/kaizen/admin/<int:submission_id>/edit', methods=['GET', 'POST'])
@login_required
def kaizen_admin_edit(submission_id):
    """Admin edits approved/rejected/implemented content without restarting workflow."""
    submission, denied = _get_admin_editable_submission(submission_id)
    if denied:
        return denied
    if not submission:
        return redirect(url_for('kaizen_bp.kaizen_admin_dashboard'))

    if request.method == 'POST':
        data, err = _parse_and_validate_kaizen_form(
            extra_allowed_department=submission.submitter_department,
            skip_supervisor=True,
        )
        if err:
            flash(err, 'danger')
            return render_template(
                'kaizen_submit.html',
                **_submit_form_error_context(submission=submission, error_msg=err, admin_edit=True),
            )

        uploaded_paths = []
        paths_to_remove = []
        try:
            _apply_submission_fields(submission, data)
            paths_to_remove, skipped_files, uploaded_paths = _process_submission_uploads(submission)
            kz_wf.admin_edit_content(submission, current_user)
            db.session.commit()
            _remove_photo_files(paths_to_remove)
            _log_kaizen_action('kaizen.admin_edit', submission.id, {
                'code': submission.code, 'title': data['title'],
            })
            if skipped_files:
                flash(
                    f'บันทึกการแก้ไข {submission.code} เรียบร้อยแล้ว '
                    f'(ข้ามรูป {skipped_files} ไฟล์ — ขนาด ประเภท หรือจำนวนไม่รองรับ)',
                    'warning',
                )
            else:
                flash(f'บันทึกการแก้ไข {submission.code} เรียบร้อยแล้ว — สถานะยังเป็น{kz_wf.STATUS_LABELS.get(submission.status, submission.status)}', 'success')
            return redirect(url_for('kaizen_bp.kaizen_admin_dashboard'))
        except ValueError as exc:
            db.session.rollback()
            _remove_photo_files(uploaded_paths)
            msg = str(exc) or 'ไม่สามารถบันทึกการแก้ไขได้'
            flash(msg, 'danger')
            return render_template(
                'kaizen_submit.html',
                **_submit_form_error_context(submission=submission, error_msg=msg, admin_edit=True),
            )
        except Exception:
            db.session.rollback()
            _remove_photo_files(uploaded_paths)
            current_app.logger.exception('Kaizen admin edit failed')
            flash('เกิดข้อผิดพลาดในการบันทึก กรุณาลองใหม่อีกครั้ง', 'danger')
            return render_template(
                'kaizen_submit.html',
                **_submit_form_error_context(
                    submission=submission, error_msg='เกิดข้อผิดพลาดในการบันทึก', admin_edit=True,
                ),
            )

    return render_template(
        'kaizen_submit.html',
        **_submit_form_context(submission=submission, admin_edit=True),
    )


def _kaizen_personal_class(user):
    """Personal Class (Job Level) from main member profile — User.job_title."""
    if not user:
        return 'ไม่ระบุ'
    pc = (user.job_title or '').strip()
    return pc or 'ไม่ระบุ'


def _kaizen_month_key(dt):
    if not dt:
        return None
    return dt.strftime('%Y-%m')


def _kaizen_available_months(limit=18):
    """Distinct YYYY-MM keys for submissions (newest first)."""
    rows = db.session.query(KaizenSubmission.created_at).filter(
        KaizenSubmission.status != kz_wf.STATUS_DRAFT,
        KaizenSubmission.created_at.isnot(None)
    ).order_by(KaizenSubmission.created_at.desc()).all()
    seen = []
    for (created_at,) in rows:
        key = _kaizen_month_key(created_at)
        if key and key not in seen:
            seen.append(key)
        if len(seen) >= limit:
            break
    if not seen:
        now = datetime.now()
        seen.append(now.strftime('%Y-%m'))
    return seen


def _build_kaizen_analytics_payload(month='', base_query=None, total_employees=None):
    """Row-level Kaizen data for interactive analytics dashboards.

    base_query: optional SQLAlchemy query already scoped (team/assigned/admin).
    total_employees: denominator for participation (team size when scoped).
    """
    month = (month or '').strip()
    if base_query is None:
        query = KaizenSubmission.query.filter(
            KaizenSubmission.status != kz_wf.STATUS_DRAFT
        )
    else:
        query = base_query

    query = query.outerjoin(User, KaizenSubmission.user_id == User.id)

    if month:
        if db.engine.dialect.name == 'sqlite':
            query = query.filter(db.func.strftime('%Y-%m', KaizenSubmission.created_at) == month)
        else:
            query = query.filter(db.func.date_format(KaizenSubmission.created_at, '%Y-%m') == month)

    submissions = query.order_by(KaizenSubmission.created_at.desc()).all()
    records = []
    for s in submissions:
        dept = s.submitter_department or (s.user.department if s.user else '') or 'ไม่ระบุ'
        personal_class = _kaizen_personal_class(s.user)
        benefit_payload = kz_score.payload_from_storage(s.self_assessment_scores)
        impact = kz_score.impact_from_payload(benefit_payload)
        records.append({
            'id': s.id,
            'month': _kaizen_month_key(s.created_at),
            'created_on': s.created_at.strftime('%Y-%m-%d') if s.created_at else '',
            'user_id': s.user_id,
            'user_name': s.user.name if s.user else '—',
            'department': dept,
            'job_level': personal_class,
            'personal_class': personal_class,
            'submitter_position': s.submitter_position or '—',
            'location': (s.location or '').strip() or 'ไม่ระบุ',
            'category_id': s.category_id,
            'category_name': s.category.name if s.category else 'ไม่ระบุ',
            'category_color': (s.category.color if s.category else None) or '#94a3b8',
            'status': s.status,
            'points': int(s.points or 0),
            'waste_types': _waste_types_from_storage(s.waste_type),
            'benefit_topics': impact['topics'],
            'time_hours_month': impact['time_hours_month'],
            'cost_baht_year': impact['cost_baht_year'],
            'people_impact': impact['people'],
        })

    # Trend uses the same scope (without month filter).
    if base_query is None:
        trend_base = KaizenSubmission.query.filter(KaizenSubmission.status != kz_wf.STATUS_DRAFT)
    else:
        trend_base = base_query

    month_labels = []
    month_counts = []
    months_for_trend = _kaizen_available_months(limit=6)[::-1]
    for key in months_for_trend:
        month_labels.append(datetime.strptime(key + '-01', '%Y-%m-%d').strftime('%b %Y'))
        if db.engine.dialect.name == 'sqlite':
            cnt = trend_base.filter(
                db.func.strftime('%Y-%m', KaizenSubmission.created_at) == key
            ).count()
        else:
            cnt = trend_base.filter(
                db.func.date_format(KaizenSubmission.created_at, '%Y-%m') == key
            ).count()
        month_counts.append(cnt)

    if total_employees is None:
        total_employees = User.query.filter_by(is_active=True).count()

    return {
        'records': records,
        'available_months': _kaizen_available_months(),
        'selected_month': month,
        'month_labels': month_labels,
        'month_keys': months_for_trend,
        'month_counts': month_counts,
        'total_employees': int(total_employees or 0),
        'benefit_meta': [
            {'key': c['key'], 'label_th': c['label_th'], 'label_en': c['label_en']}
            for c in kz_score.USER_BENEFIT_CRITERIA
        ],
        'waste_meta': [
            {'key': w['value'], 'label': w['label'], 'label_th': w['label_th']}
            for w in WASTE_TYPES
        ],
    }


def _build_kaizen_export_workbook(submissions, report_title='รายงานสรุป Kaizen — ข้อมูลจากฟอร์มส่งงาน'):
    """Build Excel workbook for Kaizen submission export."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Kaizen Submissions'
    headers = ['รหัส', 'สถานะ', 'วันที่ส่ง', 'ผู้ส่ง', 'แผนก', 'ตำแหน่ง', 'สถานที่', 'หมวดหมู่', 'หัวข้อ',
               'Waste', 'หัวข้อผลประโยชน์', 'ชม./เดือน', 'บาท/ปี', 'ผู้ได้ประโยชน์',
               'คะแนน', 'Like', 'Comment', 'ผู้ตรวจสอบ', 'ความคิดเห็น Admin']
    ws.append(headers)
    for h in ws[1]:
        h.font = Font(bold=True, color='FFFFFF')
        h.fill = PatternFill(start_color='6366F1', end_color='6366F1', fill_type='solid')
        h.alignment = Alignment(horizontal='center')

    benefit_counts = {}
    waste_counts = {}
    time_total = 0.0
    cost_total = 0.0
    people_total = 0
    for s in submissions:
        impact = kz_score.impact_from_payload(s.self_assessment_scores)
        wastes = _waste_types_from_storage(s.waste_type)
        benefit_labels = [kz_score.criteria_label(k) for k in impact['topics']]
        waste_labels = []
        for key in wastes:
            waste_counts[key] = waste_counts.get(key, 0) + 1
            for w in WASTE_TYPES:
                if w['value'] == key:
                    waste_labels.append(f"{w['label']} ({w['label_th']})")
                    break
        for key in impact['topics']:
            benefit_counts[key] = benefit_counts.get(key, 0) + 1
        time_total += impact['time_hours_month']
        cost_total += impact['cost_baht_year']
        people_total += impact['people']
        ws.append([
            s.code,
            s.status,
            s.created_at.strftime('%d/%m/%Y %H:%M') if s.created_at else '',
            s.user.name if s.user else '',
            s.submitter_department or (s.user.department if s.user else ''),
            s.submitter_position or '',
            s.location or '',
            s.category.name if s.category else 'ไม่ระบุ',
            s.title,
            ', '.join(waste_labels),
            ', '.join(benefit_labels),
            impact['time_hours_month'],
            impact['cost_baht_year'],
            impact['people'],
            s.points,
            s.like_count,
            s.comment_count,
            s.reviewer.name if s.reviewer else '',
            s.admin_comment or ''
        ])

    summary = wb.create_sheet('สรุปผลประโยชน์')
    summary.append([report_title])
    summary['A1'].font = Font(bold=True, size=14, color='312E81')
    summary.append([])
    summary.append(['ตัวชี้วัดผลกระทบ (ผู้ส่งกรอก)', 'ค่า'])
    for cell in summary[3]:
        cell.font = Font(bold=True, color='FFFFFF')
        cell.fill = PatternFill(start_color='10B981', end_color='10B981', fill_type='solid')
    summary.append(['จำนวนงาน', len(submissions)])
    summary.append(['ประหยัดเวลารวม (ชม./เดือน)', round(time_total, 1)])
    summary.append(['ประหยัดต้นทุนรวม (บาท/ปี)', round(cost_total, 0)])
    summary.append(['ผู้ได้รับประโยชน์รวม (คน)', people_total])
    summary.append([])
    summary.append(['หัวข้อผลประโยชน์', 'จำนวนงาน'])
    for cell in summary[9]:
        cell.font = Font(bold=True, color='FFFFFF')
        cell.fill = PatternFill(start_color='6366F1', end_color='6366F1', fill_type='solid')
    for c in kz_score.USER_BENEFIT_CRITERIA:
        summary.append([f"{c['label_th']} ({c['label_en']})", benefit_counts.get(c['key'], 0)])
    summary.append([])
    summary.append(['ประเภท Waste', 'จำนวนงาน'])
    waste_header_row = summary.max_row
    for cell in summary[waste_header_row]:
        cell.font = Font(bold=True, color='FFFFFF')
        cell.fill = PatternFill(start_color='F59E0B', end_color='F59E0B', fill_type='solid')
    for w in WASTE_TYPES:
        summary.append([f"{w['label']} ({w['label_th']})", waste_counts.get(w['value'], 0)])
    summary.column_dimensions['A'].width = 42
    summary.column_dimensions['B'].width = 18

    for col in ws.columns:
        max_length = 0
        col_letter = col[0].column_letter
        for cell in col:
            try:
                if cell.value:
                    max_length = max(max_length, len(str(cell.value)))
            except Exception:
                pass
        ws.column_dimensions[col_letter].width = min(max_length + 4, 60)

    return wb


def _build_kaizen_stats_payload():
    """Aggregate Kaizen stats for dashboard charts (public + admin)."""
    total = KaizenSubmission.query.filter(KaizenSubmission.status != kz_wf.STATUS_DRAFT).count()
    pending_admin = KaizenSubmission.query.filter_by(status=kz_wf.STATUS_PENDING_ADMIN).count()
    pending_supervisor = KaizenSubmission.query.filter_by(status=kz_wf.STATUS_PENDING_SUPERVISOR).count()
    pending_return = KaizenSubmission.query.filter_by(status=kz_wf.STATUS_PENDING).count()
    pending = pending_admin + pending_supervisor + pending_return
    approved = KaizenSubmission.query.filter_by(status=kz_wf.STATUS_APPROVED).count()
    rejected = KaizenSubmission.query.filter_by(status=kz_wf.STATUS_REJECTED).count()
    implemented = KaizenSubmission.query.filter_by(status=kz_wf.STATUS_IMPLEMENTED).count()
    total_points = db.session.query(db.func.coalesce(db.func.sum(KaizenSubmission.points), 0)).scalar() or 0

    total_employees = User.query.filter_by(is_active=True).count()
    submitter_count = db.session.query(db.func.count(db.func.distinct(KaizenSubmission.user_id))).scalar() or 0
    participation_rate = round((submitter_count / total_employees * 100), 1) if total_employees else 0
    quick_wins = KaizenSubmission.query.filter(
        KaizenSubmission.status == 'approved',
        KaizenSubmission.points >= 70
    ).count()

    dept_rows = db.session.query(
        db.func.coalesce(KaizenSubmission.submitter_department, User.department, 'ไม่ระบุ'),
        db.func.count(KaizenSubmission.id)
    ).outerjoin(User, KaizenSubmission.user_id == User.id) \
        .group_by(db.func.coalesce(KaizenSubmission.submitter_department, User.department, 'ไม่ระบุ')) \
        .order_by(db.desc(db.func.count(KaizenSubmission.id))).limit(8).all()

    cats = db.session.query(
        KaizenCategory.id, KaizenCategory.name, KaizenCategory.color,
        db.func.count(KaizenSubmission.id)
    ).outerjoin(KaizenSubmission, KaizenSubmission.category_id == KaizenCategory.id) \
        .group_by(KaizenCategory.id).order_by(KaizenCategory.order_index).all()

    now = datetime.now()
    labels = []
    counts = []
    year, month = now.year, now.month
    for i in range(5, -1, -1):
        m = month - i
        y = year
        while m <= 0:
            m += 12
            y -= 1
        key = f'{y:04d}-{m:02d}'
        labels.append(datetime(y, m, 1).strftime('%b %Y'))
        if db.engine.dialect.name == 'sqlite':
            cnt = KaizenSubmission.query.filter(
                db.func.strftime('%Y-%m', KaizenSubmission.created_at) == key
            ).count()
        else:
            cnt = KaizenSubmission.query.filter(
                db.func.date_format(KaizenSubmission.created_at, '%Y-%m') == key
            ).count()
        counts.append(cnt)

    return {
        'total': total,
        'pending': pending,
        'pending_admin': pending_admin,
        'pending_supervisor': pending_supervisor,
        'pending_return': pending_return,
        'approved': approved,
        'rejected': rejected,
        'implemented': implemented,
        'total_points': total_points,
        'total_employees': total_employees,
        'quick_wins': quick_wins,
        'participation_rate': participation_rate,
        'departments': [{'name': d[0], 'count': d[1]} for d in dept_rows],
        'categories': [{'id': c[0], 'name': c[1], 'color': c[2], 'count': c[3]} for c in cats],
        'month_labels': labels,
        'month_counts': counts,
        'top_submitters': _top_submitters(limit=5),
        'cost_saving_estimate': approved + implemented,
        'time_saving_estimate': total_points,
    }


@kaizen_bp.route('/kaizen/api/stats')
@login_required
def api_kaizen_stats():
    """Public dashboard stats for all logged-in users."""
    return jsonify({'success': True, **_build_kaizen_stats_payload()})


@kaizen_bp.route('/kaizen/api/analytics')
@login_required
def api_kaizen_analytics():
    """Interactive analytics for public Kaizen home dashboard."""
    month = request.args.get('month', '').strip()
    return jsonify({'success': True, **_build_kaizen_analytics_payload(month=month)})


@kaizen_bp.route('/kaizen/api/admin/stats')
@login_required
def api_admin_stats():
    denied = _kaizen_admin_required_api()
    if denied:
        return denied
    return jsonify({'success': True, **_build_kaizen_stats_payload()})


@kaizen_bp.route('/kaizen/api/admin/analytics')
@login_required
def api_admin_analytics():
    denied = _kaizen_admin_required_api()
    if denied:
        return denied
    month = request.args.get('month', '').strip()
    return jsonify({'success': True, **_build_kaizen_analytics_payload(month=month)})


@kaizen_bp.route('/kaizen/api/admin/submissions')
@login_required
def api_admin_submissions():
    denied = _kaizen_admin_required_api()
    if denied:
        return denied

    status = request.args.get('status', '').strip()
    q = request.args.get('q', '').strip()
    department = request.args.get('department', '').strip()
    category_id = request.args.get('category_id', type=int)
    scored = request.args.get('scored', '').strip()
    sort = request.args.get('sort', 'newest').strip()
    page = request.args.get('page', 1, type=int)
    per_page = min(max(request.args.get('per_page', 20, type=int), 1), MAX_ADMIN_PER_PAGE)

    query = KaizenSubmission.query.filter(KaizenSubmission.status != kz_wf.STATUS_DRAFT)
    joined_user = False

    def _ensure_user_join():
        nonlocal query, joined_user
        if not joined_user:
            query = query.outerjoin(User, KaizenSubmission.user_id == User.id)
            joined_user = True

    if status:
        if status == 'pending_queue':
            query = query.filter(KaizenSubmission.status.in_(kz_wf.PENDING_QUEUE_STATUSES))
        else:
            query = query.filter_by(status=status)
    if category_id:
        query = query.filter(KaizenSubmission.category_id == category_id)
    if department:
        _ensure_user_join()
        query = query.filter(
            db.func.coalesce(KaizenSubmission.submitter_department, User.department) == department
        )
    if scored == 'has_points':
        query = query.filter(KaizenSubmission.points > 0)
    elif scored == 'no_points':
        query = query.filter(db.or_(KaizenSubmission.points.is_(None), KaizenSubmission.points == 0))
    if q:
        _ensure_user_join()
        query = query.filter(
            db.or_(
                KaizenSubmission.title.contains(q),
                KaizenSubmission.code.contains(q),
                KaizenSubmission.location.contains(q),
                User.name.contains(q)
            )
        )

    if sort == 'oldest':
        order_by = KaizenSubmission.created_at.asc()
    elif sort == 'points_desc':
        order_by = db.desc(KaizenSubmission.points), KaizenSubmission.created_at.desc()
    elif sort == 'points_asc':
        order_by = KaizenSubmission.points.asc(), KaizenSubmission.created_at.desc()
    elif sort == 'title':
        order_by = KaizenSubmission.title.asc()
    else:
        order_by = KaizenSubmission.created_at.desc()

    paginated = query.order_by(order_by).paginate(
        page=page, per_page=per_page, error_out=False
    )
    page_ids = [s.id for s in paginated.items]
    engagement_map = _submission_engagement(page_ids)
    items = []
    for s in paginated.items:
        eng = engagement_map.get(s.id, _empty_engagement())
        items.append(_serialize_submission_item(s, eng))

    return jsonify({
        'success': True,
        'items': items,
        'total': paginated.total,
        'pages': paginated.pages,
        'page': page
    })


@kaizen_bp.route('/kaizen/api/admin/<int:submission_id>/review', methods=['POST'])
@login_required
def api_admin_review(submission_id):
    denied = _kaizen_admin_required_api()
    if denied:
        return denied

    data = request.get_json(silent=True) or {}
    status = data.get('status', '').strip()
    points_raw = data.get('points', 0)
    comment = (data.get('admin_comment') or '').strip()
    scores = kz_score.parse_admin_review_scores(data.get('scores'))

    if status not in ('approved', 'rejected', 'implemented', 'pending'):
        return jsonify({'success': False, 'message': 'สถานะไม่ถูกต้อง'}), 400

    if len(comment) > MAX_ADMIN_COMMENT_LEN:
        return jsonify({'success': False, 'message': f'ความคิดเห็น Admin ยาวเกิน {MAX_ADMIN_COMMENT_LEN} ตัวอักษร'}), 400

    try:
        points = int(points_raw) if points_raw not in (None, '') else 0
    except (ValueError, TypeError):
        return jsonify({'success': False, 'message': 'คะแนนต้องเป็นตัวเลข'}), 400

    if status in ('approved', 'implemented'):
        if scores is not None:
            points = kz_score.admin_review_scores_total(scores)
        if points < 0 or points > 100:
            return jsonify({'success': False, 'message': 'คะแนนต้องอยู่ระหว่าง 0–100'}), 400
        if data.get('scores') is not None and scores is None:
            return jsonify({'success': False, 'message': 'คะแนนรายเกณฑ์ไม่ถูกต้อง'}), 400
    else:
        points = 0
        scores = None

    submission, err = _get_submission_or_json_error(submission_id)
    if err:
        return err

    try:
        kz_wf.admin_review(submission, current_user, status, points, comment, scores=scores)
    except ValueError as exc:
        return jsonify({'success': False, 'message': str(exc)}), 400

    db.session.commit()
    _log_kaizen_action('kaizen.review', submission.id, {
        'status': status, 'points': points, 'comment': comment, 'scores': scores
    })
    return jsonify({'success': True, 'message': 'บันทึกการตรวจสอบเรียบร้อย'})


@kaizen_bp.route('/kaizen/api/admin/<int:submission_id>/pin', methods=['POST'])
@login_required
def api_admin_pin(submission_id):
    denied = _kaizen_admin_required_api()
    if denied:
        return denied

    submission, err = _get_submission_or_json_error(submission_id)
    if err:
        return err
    if submission.status not in GALLERY_STATUSES:
        return jsonify({'success': False, 'message': 'ปักหมุดได้เฉพาะผลงานที่แสดงในแกลเลอรี'}), 400

    data = request.get_json(silent=True) or {}
    want = data.get('pinned')
    submission.is_pinned = (not bool(submission.is_pinned)) if want is None else bool(want)
    if submission.is_pinned:
        submission.pinned_at = datetime.now()
        submission.pinned_by_id = current_user.id
    else:
        submission.pinned_at = None
        submission.pinned_by_id = None
    db.session.commit()
    _log_kaizen_action('kaizen.pin', submission.id, {'pinned': bool(submission.is_pinned)})
    return jsonify({
        'success': True,
        'pinned': bool(submission.is_pinned),
        'message': 'ปักหมุดแล้ว งานนี้จะอยู่การ์ดแรก' if submission.is_pinned else 'เลิกปักหมุดแล้ว',
    })


@kaizen_bp.route('/kaizen/api/admin/<int:submission_id>/delete', methods=['POST'])
@login_required
def api_admin_delete(submission_id):
    denied = _kaizen_admin_required_api()
    if denied:
        return denied

    submission, err = _get_submission_or_json_error(submission_id)
    if err:
        return err
    data = request.get_json(silent=True) or {}
    confirm_code = (data.get('confirm_code') or '').strip()
    if confirm_code != submission.code:
        return jsonify({
            'success': False,
            'message': 'รหัสยืนยันไม่ถูกต้อง กรุณาพิมพ์รหัสงานให้ตรงกันทุกตัวอักษร',
        }), 400

    code = submission.code
    upload_paths = _submission_upload_paths(submission)
    _log_kaizen_action('kaizen.delete', submission.id, {'code': code})
    db.session.delete(submission)
    db.session.commit()
    _remove_photo_files(upload_paths)
    return jsonify({'success': True, 'message': f'ลบรายการ {code} เรียบร้อยแล้ว'})


@kaizen_bp.route('/kaizen/api/admin/export')
@login_required
def api_admin_export():
    denied = _kaizen_admin_required_api()
    if denied:
        return denied

    submissions = KaizenSubmission.query.filter(
        KaizenSubmission.status != kz_wf.STATUS_DRAFT,
    ).order_by(
        KaizenSubmission.created_at.desc()
    ).limit(MAX_EXPORT_ROWS).all()
    wb = _build_kaizen_export_workbook(submissions)
    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    filename = f"kaizen_export_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return send_file(output, as_attachment=True, download_name=filename,
                     mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


@kaizen_bp.route('/kaizen/api/picker-users')
@login_required
def api_kaizen_picker_users():
    """Active users for submitter supervisor picker (searchable)."""
    q = request.args.get('q', '').strip()
    query = User.query.filter(User.is_active.is_(True))
    if q:
        query = query.filter(db.or_(
            User.name.contains(q),
            User.employee_id.contains(q),
            User.department.contains(q),
            User.job_title.contains(q),
        ))
    users = query.order_by(User.name).limit(500).all()
    return jsonify({
        'success': True,
        'data': _serialize_picker_users(users),
        'total': len(users),
    })


@kaizen_bp.route('/kaizen/api/admin/users')
@login_required
def api_admin_users():
    """All active users for supervisor assignment picker."""
    denied = _kaizen_admin_required_api()
    if denied:
        return denied
    q = request.args.get('q', '').strip()
    query = User.query.filter(User.is_active.is_(True))
    if q:
        query = query.filter(db.or_(
            User.name.contains(q),
            User.employee_id.contains(q),
            User.department.contains(q),
            User.job_title.contains(q),
            User.email.contains(q),
        ))
    users = query.order_by(User.name).limit(500).all()
    return jsonify({'success': True, 'data': _serialize_picker_users(users), 'total': len(users)})


@kaizen_bp.route('/kaizen/api/admin/supervisors')
@login_required
def api_admin_supervisors():
    """Backward-compatible alias — returns all active users."""
    return api_admin_users()


@kaizen_bp.route('/kaizen/api/admin/<int:submission_id>/assign-supervisor', methods=['POST'])
@login_required
def api_admin_assign_supervisor(submission_id):
    denied = _kaizen_admin_required_api()
    if denied:
        return denied

    data = request.get_json(silent=True) or {}
    supervisor_ids = data.get('supervisor_ids')
    supervisor_id = data.get('supervisor_id')
    comment = (data.get('comment') or '').strip()

    if supervisor_ids is None and supervisor_id is not None:
        supervisor_ids = [supervisor_id] if supervisor_id else []
    if supervisor_ids is None:
        supervisor_ids = []
    if not isinstance(supervisor_ids, list):
        return jsonify({'success': False, 'message': 'รูปแบบ supervisor_ids ไม่ถูกต้อง'}), 400

    submission, err = _get_submission_or_json_error(submission_id)
    if err:
        return err

    supervisors = []
    for sid in supervisor_ids:
        try:
            sid = int(sid)
        except (TypeError, ValueError):
            continue
        sup = User.query.get(sid)
        if not sup or not sup.is_active:
            return jsonify({'success': False, 'message': f'ผู้ใช้ ID {sid} ไม่ถูกต้องหรือถูกปิดใช้งาน'}), 400
        kz_wf._ensure_supervisor_access(sup)
        supervisors.append(sup)

    if submission.status in (
        kz_wf.STATUS_APPROVED, kz_wf.STATUS_IMPLEMENTED,
        kz_wf.STATUS_REJECTED, kz_wf.STATUS_CANCELLED,
    ):
        return jsonify({'success': False, 'message': 'งานปิดแล้ว ไม่สามารถมอบหมายใหม่ได้'}), 400

    kz_wf.assign_supervisors(submission, [s.id for s in supervisors], current_user.id, comment)
    db.session.commit()
    _log_kaizen_action('kaizen.assign_supervisor', submission.id, {
        'supervisor_ids': [s.id for s in supervisors],
    })
    names = ', '.join(s.name for s in supervisors) if supervisors else ''
    msg = f'มอบหมาย {len(supervisors)} คนเรียบร้อย' if supervisors else 'ล้างการมอบหมายเรียบร้อย'
    return jsonify({'success': True, 'message': msg, 'assignees': names})


@kaizen_bp.route('/kaizen/api/submissions/<int:submission_id>/workflow')
@login_required
def api_submission_workflow(submission_id):
    submission, err = _get_submission_or_json_error(submission_id)
    if err:
        return err

    is_owner = submission.user_id == current_user.id
    is_admin = current_user.has_kaizen_access
    is_supervisor = (
        current_user.has_kaizen_supervisor_access
        and kz_wf._is_assigned_supervisor(submission, current_user.id)
    )
    if not (is_owner or is_admin or is_supervisor or current_user.is_superadmin):
        return jsonify({'success': False, 'message': 'Forbidden'}), 403

    return jsonify({'success': True, 'workflow': kz_wf.workflow_to_dict(submission)})


@kaizen_bp.route('/kaizen/api/submissions/<int:submission_id>/withdraw', methods=['POST'])
@login_required
def api_submission_withdraw(submission_id):
    """Submitter withdraws their own submission from the review workflow."""
    submission, err = _get_submission_or_json_error(submission_id)
    if err:
        return err

    if not kz_wf.can_user_withdraw(submission, current_user):
        return jsonify({
            'success': False,
            'message': 'ถอนได้เฉพาะงานของคุณที่ยังอยู่ในขั้นตอนตรวจเท่านั้น',
        }), 403

    data = request.get_json(silent=True) or {}
    comment = (data.get('comment') or data.get('reason') or '').strip()
    if len(comment) > MAX_ADMIN_COMMENT_LEN:
        return jsonify({'success': False, 'message': 'เหตุผลยาวเกินกำหนด'}), 400

    try:
        kz_wf.withdraw_submission(submission, current_user, comment=comment or None)
    except ValueError as exc:
        return jsonify({'success': False, 'message': str(exc)}), 400

    db.session.commit()
    _log_kaizen_action('kaizen.withdraw', submission.id, {
        'code': submission.code,
        'comment': comment or None,
    })
    return jsonify({
        'success': True,
        'message': 'ถอนการส่งเรียบร้อยแล้ว',
        'status': submission.status,
    })


@kaizen_bp.route('/kaizen/supervisor/dashboard')
@login_required
def kaizen_supervisor_dashboard():
    resp = _kaizen_supervisor_required()
    if resp:
        return resp
    pending_count = KaizenSubmission.query.filter(
        KaizenSubmission.status == kz_wf.STATUS_PENDING_SUPERVISOR,
        kz_wf.submission_visible_to_supervisor_query(current_user.id),
    ).count()
    return render_template(
        'kaizen_supervisor_dashboard.html',
        active_page='supervisor',
        pending_count=pending_count,
    )


@kaizen_bp.route('/kaizen/supervisor/team')
@login_required
def kaizen_supervisor_team():
    """Team analytics dashboard for JL≥7 supervisors (and Kaizen supervisors)."""
    resp = _kaizen_team_dashboard_required()
    if resp:
        return resp
    team_members = _resolve_supervisor_team_members(current_user)
    return render_template(
        'kaizen_supervisor_team.html',
        active_page='supervisor_team',
        team_count=len(team_members),
        supervisor_jl=current_user.kaizen_job_level,
        can_review_queue=current_user.has_kaizen_supervisor_access,
        analytics_mode='supervisor',
        analytics_export_url=url_for('kaizen_bp.api_supervisor_export', scope='team'),
    )


@kaizen_bp.route('/kaizen/api/supervisor/team')
@login_required
def api_supervisor_team():
    denied = _kaizen_team_dashboard_required_api()
    if denied:
        return denied

    members = _resolve_supervisor_team_members(current_user)
    team_ids = [m['user'].id for m in members]
    assigned_ids = _supervisor_assigned_submission_ids(current_user.id)

    # Per-member submission stats (non-draft).
    stats_by_user = {}
    if team_ids:
        rows = db.session.query(
            KaizenSubmission.user_id,
            KaizenSubmission.status,
            db.func.count(KaizenSubmission.id),
            db.func.coalesce(db.func.sum(KaizenSubmission.points), 0),
        ).filter(
            KaizenSubmission.user_id.in_(team_ids),
            KaizenSubmission.status != kz_wf.STATUS_DRAFT,
        ).group_by(KaizenSubmission.user_id, KaizenSubmission.status).all()
        for uid, status, cnt, pts in rows:
            bucket = stats_by_user.setdefault(uid, {
                'total': 0, 'points': 0, 'pending': 0, 'approved': 0,
                'implemented': 0, 'rejected': 0,
            })
            bucket['total'] += cnt
            bucket['points'] += int(pts or 0)
            if status in (
                kz_wf.STATUS_PENDING_SUPERVISOR,
                kz_wf.STATUS_PENDING_ADMIN,
                kz_wf.STATUS_PENDING,
            ):
                bucket['pending'] += cnt
            elif status == kz_wf.STATUS_APPROVED:
                bucket['approved'] += cnt
            elif status == kz_wf.STATUS_IMPLEMENTED:
                bucket['implemented'] += cnt
            elif status == kz_wf.STATUS_REJECTED:
                bucket['rejected'] += cnt

    team_payload = []
    active_submitters = 0
    for m in members:
        u = m['user']
        st = stats_by_user.get(u.id, {
            'total': 0, 'points': 0, 'pending': 0, 'approved': 0,
            'implemented': 0, 'rejected': 0,
        })
        if st['total']:
            active_submitters += 1
        team_payload.append({
            'id': u.id,
            'name': u.name,
            'employee_id': u.employee_id or '',
            'department': u.department or '',
            'job_title': u.job_title or '',
            'job_level': _parse_job_level(u.job_title),
            'profile_picture': u.profile_picture or '',
            'sources': m['sources'],
            'stats': st,
        })

    team_query, _, _ = _supervisor_scope_submission_query(current_user, 'team')
    assigned_query, _, _ = _supervisor_scope_submission_query(current_user, 'assigned')
    all_query, _, _ = _supervisor_scope_submission_query(current_user, 'all')
    pending_statuses = (
        kz_wf.STATUS_PENDING_SUPERVISOR,
        kz_wf.STATUS_PENDING_ADMIN,
        kz_wf.STATUS_PENDING,
    )
    team_pending = team_query.filter(KaizenSubmission.status.in_(pending_statuses)).count() if team_ids else 0
    assigned_pending = (
        assigned_query.filter(KaizenSubmission.status.in_(pending_statuses)).count()
        if assigned_ids else 0
    )
    all_pending = all_query.filter(KaizenSubmission.status.in_(pending_statuses)).count()
    my_pending = KaizenSubmission.query.filter(
        KaizenSubmission.status == kz_wf.STATUS_PENDING_SUPERVISOR,
        kz_wf.submission_visible_to_supervisor_query(current_user.id),
    ).count()

    participation = round((active_submitters / len(team_ids) * 100), 1) if team_ids else 0.0

    return jsonify({
        'success': True,
        'supervisor': {
            'id': current_user.id,
            'name': current_user.name,
            'department': current_user.department or '',
            'job_title': current_user.job_title or '',
            'job_level': current_user.kaizen_job_level,
        },
        'team': team_payload,
        'summary': {
            'team_size': len(team_ids),
            'active_submitters': active_submitters,
            'participation_rate': participation,
            'team_ideas': team_query.count() if team_ids else 0,
            'team_pending': team_pending,
            'assigned_ideas': assigned_query.count() if assigned_ids else 0,
            'assigned_pending': assigned_pending,
            'all_ideas': all_query.count(),
            'all_pending': all_pending,
            'my_review_pending': my_pending,
            'assigned_count': len(assigned_ids),
        },
    })


@kaizen_bp.route('/kaizen/api/supervisor/analytics')
@login_required
def api_supervisor_analytics():
    denied = _kaizen_team_dashboard_required_api()
    if denied:
        return denied

    month = request.args.get('month', '').strip()
    scope = (request.args.get('scope') or 'team').strip().lower()
    query, team_ids, _assigned_ids = _supervisor_scope_submission_query(current_user, scope)
    employees = len(team_ids) if scope in ('team', 'all') else max(len(_assigned_ids), 1)
    # For assigned scope, participation denominator = distinct submitters on those jobs
    # is computed client-side from records; pass team size when team-scoped.
    if scope == 'assigned':
        employees = db.session.query(
            db.func.count(db.func.distinct(KaizenSubmission.user_id))
        ).filter(KaizenSubmission.id.in_(_assigned_ids) if _assigned_ids else db.literal(False)).scalar() or 0

    payload = _build_kaizen_analytics_payload(
        month=month,
        base_query=query,
        total_employees=employees if scope != 'assigned' else max(employees, 0),
    )
    payload['scope'] = scope
    payload['team_size'] = len(team_ids)
    return jsonify({'success': True, **payload})


@kaizen_bp.route('/kaizen/api/supervisor/export')
@login_required
def api_supervisor_export():
    denied = _kaizen_team_dashboard_required_api()
    if denied:
        return denied

    scope = (request.args.get('scope') or 'team').strip().lower()
    query, team_ids, assigned_ids = _supervisor_scope_submission_query(current_user, scope)
    submissions = query.order_by(KaizenSubmission.created_at.desc()).limit(MAX_EXPORT_ROWS).all()
    scope_label = {
        'team': 'ทีมแผนก',
        'assigned': 'งานที่มอบหมาย',
        'all': 'ทีม + มอบหมาย',
    }.get(scope, scope)
    title = (
        f'รายงานหัวหน้างาน ({scope_label}) — {current_user.name} · '
        f'{current_user.department or ""}'
    )
    wb = _build_kaizen_export_workbook(submissions, report_title=title)
    # Extra sheet: team roster
    if team_ids:
        roster = wb.create_sheet('ทีม')
        roster.append(['ชื่อ', 'รหัส', 'แผนก', 'ตำแหน่ง', 'JL', 'แหล่งที่มา'])
        for cell in roster[1]:
            cell.font = Font(bold=True, color='FFFFFF')
            cell.fill = PatternFill(start_color='0EA5E9', end_color='0EA5E9', fill_type='solid')
        for m in _resolve_supervisor_team_members(current_user):
            u = m['user']
            roster.append([
                u.name,
                u.employee_id or '',
                u.department or '',
                u.job_title or '',
                _parse_job_level(u.job_title) or '',
                ', '.join(m['sources']),
            ])
        roster.column_dimensions['A'].width = 28
        roster.column_dimensions['B'].width = 14
        roster.column_dimensions['C'].width = 18
        roster.column_dimensions['D'].width = 18
        roster.column_dimensions['E'].width = 8
        roster.column_dimensions['F'].width = 20

    output = io.BytesIO()
    wb.save(output)
    output.seek(0)
    filename = f"kaizen_team_{scope}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx"
    return send_file(output, as_attachment=True, download_name=filename,
                     mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')



@kaizen_bp.route('/kaizen/api/supervisor/stats')
@login_required
def api_supervisor_stats():
    denied = _kaizen_supervisor_required_api()
    if denied:
        return denied

    base = KaizenSubmission.query.filter(
        kz_wf.submission_visible_to_supervisor_query(current_user.id),
    )
    pending = base.filter_by(status=kz_wf.STATUS_PENDING_SUPERVISOR).count()
    approved_forward = base.filter(
        KaizenSubmission.supervisor_id == current_user.id,
        KaizenSubmission.status.in_((kz_wf.STATUS_PENDING_ADMIN, kz_wf.STATUS_APPROVED, kz_wf.STATUS_IMPLEMENTED)),
    ).count()
    rejected = base.filter(
        KaizenSubmission.supervisor_id == current_user.id,
        KaizenSubmission.status == kz_wf.STATUS_REJECTED,
    ).count()
    returned = base.filter(
        KaizenSubmission.supervisor_id == current_user.id,
        KaizenSubmission.status == kz_wf.STATUS_PENDING,
    ).count()

    return jsonify({
        'success': True,
        'pending': pending,
        'approved_forward': approved_forward,
        'rejected': rejected,
        'returned': returned,
    })


@kaizen_bp.route('/kaizen/api/supervisor/submissions')
@login_required
def api_supervisor_submissions():
    denied = _kaizen_supervisor_required_api()
    if denied:
        return denied

    status = request.args.get('status', kz_wf.STATUS_PENDING_SUPERVISOR).strip()
    q = request.args.get('q', '').strip()
    page = request.args.get('page', 1, type=int)
    per_page = min(max(request.args.get('per_page', 20, type=int), 1), MAX_ADMIN_PER_PAGE)

    query = KaizenSubmission.query.filter(
        kz_wf.submission_visible_to_supervisor_query(current_user.id),
    )
    if status and status != 'all':
        query = query.filter_by(status=status)
    if q:
        query = query.outerjoin(User, KaizenSubmission.user_id == User.id).filter(
            db.or_(
                KaizenSubmission.title.contains(q),
                KaizenSubmission.code.contains(q),
                KaizenSubmission.location.contains(q),
                User.name.contains(q),
                KaizenSubmission.submitter_department.contains(q),
            )
        ).distinct()

    paginated = query.order_by(KaizenSubmission.created_at.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )
    page_ids = [s.id for s in paginated.items]
    engagement_map = _submission_engagement(page_ids)
    items = [_serialize_submission_item(s, engagement_map.get(s.id, _empty_engagement()))
             for s in paginated.items]

    return jsonify({
        'success': True,
        'items': items,
        'total': paginated.total,
        'pages': paginated.pages,
        'page': page,
    })


@kaizen_bp.route('/kaizen/api/supervisor/<int:submission_id>/review', methods=['POST'])
@login_required
def api_supervisor_review(submission_id):
    denied = _kaizen_supervisor_required_api()
    if denied:
        return denied

    data = request.get_json(silent=True) or {}
    action = (data.get('action') or '').strip()
    comment = (data.get('comment') or '').strip()

    if action not in ('approve', 'reject', 'return'):
        return jsonify({'success': False, 'message': 'การดำเนินการไม่ถูกต้อง'}), 400
    if len(comment) > MAX_ADMIN_COMMENT_LEN:
        return jsonify({'success': False, 'message': f'ความคิดเห็นยาวเกิน {MAX_ADMIN_COMMENT_LEN} ตัวอักษร'}), 400
    if action in ('reject', 'return') and not comment:
        return jsonify({'success': False, 'message': 'กรุณาระบุเหตุผล/ความคิดเห็น'}), 400

    submission, err = _get_submission_or_json_error(submission_id)
    if err:
        return err

    try:
        kz_wf.supervisor_review(submission, current_user, action, comment)
    except ValueError as exc:
        return jsonify({'success': False, 'message': str(exc)}), 400

    db.session.commit()
    _log_kaizen_action('kaizen.supervisor_review', submission.id, {
        'action': action, 'comment': comment,
    })
    return jsonify({'success': True, 'message': 'บันทึกการตรวจสอบเรียบร้อย'})


@kaizen_bp.route('/kaizen/api/admin/categories')
@login_required
def api_admin_categories():
    denied = _kaizen_admin_required_api()
    if denied:
        return denied
    cats = KaizenCategory.query.filter_by(is_active=True).order_by(KaizenCategory.order_index).all()
    return jsonify({'success': True, 'data': [
        {'id': c.id, 'name': c.name, 'icon': c.icon, 'color': c.color} for c in cats
    ]})


# ============================================================
# Shared Helpers
# ============================================================
GALLERY_STATUSES = ('approved', 'implemented')
ENGAGEMENT_STATUSES = ('approved', 'implemented')


def _serialize_submission_item(s, eng=None):
    eng = eng or _empty_engagement()
    return {
        'id': s.id,
        'code': s.code,
        'title': s.title,
        'status': s.status,
        'status_label': kz_wf.STATUS_LABELS.get(s.status, s.status),
        'points': s.points,
        'score_breakdown': kz_score.admin_review_scores_from_storage(
            getattr(s, 'admin_score_breakdown', None)
        ),
        'location': s.location,
        'category': s.category.name if s.category else 'ไม่ระบุ',
        'category_color': s.category.color if s.category else '#94a3b8',
        'user_name': s.user.name if s.user else '',
        'user_department': s.submitter_department or (s.user.department if s.user else ''),
        'user_profile_picture': s.user.profile_picture if s.user else None,
        'like_count': eng['likes'],
        'dislike_count': eng['dislikes'],
        'comment_count': eng['comments'],
        'created_at': s.created_at.strftime('%d/%m/%Y %H:%M') if s.created_at else '',
        'reviewer_name': s.reviewer.name if s.reviewer else '',
        'admin_comment': s.admin_comment or '',
        'supervisor_name': ', '.join(
            u.name for u in kz_wf.get_assigned_supervisor_users(s)
        ) or (s.assigned_supervisor.name if s.assigned_supervisor else ''),
        'supervisor_reviewer_name': s.supervisor.name if s.supervisor else '',
        'supervisor_comment': s.supervisor_comment or '',
        'supervisor_reviewed_at': s.supervisor_reviewed_at.strftime('%d/%m/%Y %H:%M')
        if s.supervisor_reviewed_at else '',
        'assigned_supervisor_id': s.assigned_supervisor_id,
        'assigned_supervisor_ids': [u.id for u in kz_wf.get_assigned_supervisor_users(s)],
        'assigned_supervisors': [{
            'id': u.id,
            'name': u.name,
            'department': u.department or '',
        } for u in kz_wf.get_assigned_supervisor_users(s)],
        'vote_count': s.vote_count,
        'problem_statement': s.problem_statement or '',
        'root_cause': s.root_cause or '',
        'waste_type': s.waste_type or '',
        'improvement_desc': s.improvement_desc or '',
        'expected_result': s.expected_result or '',
        'submitter_department': s.submitter_department or '',
        'submitter_position': s.submitter_position or '',
        'photos': [{'type': p.photo_type, 'path': p.file_path} for p in s.photos],
        'attachments': [{
            'name': a.original_name or (a.file_path.rsplit('/', 1)[-1] if a.file_path else 'ไฟล์แนบ'),
            'path': a.file_path,
        } for a in s.attachments],
    }


def _empty_engagement():
    return {'likes': 0, 'dislikes': 0, 'comments': 0, 'user_reaction': None}


def _comment_to_dict(comment, viewer=None):
    user = comment.user
    viewer_id = viewer.id if viewer else None
    edited = bool(
        comment.updated_at and comment.created_at
        and comment.updated_at > comment.created_at
    )
    return {
        'id': comment.id,
        'body': comment.body,
        'created_at': comment.created_at.strftime('%d/%m/%Y %H:%M') if comment.created_at else '',
        'updated_at': comment.updated_at.strftime('%d/%m/%Y %H:%M') if edited and comment.updated_at else '',
        'edited': edited,
        'is_mine': viewer_id is not None and comment.user_id == viewer_id,
        'can_delete': _can_delete_kaizen_comment(comment, viewer) if viewer else False,
        'user': {
            'id': user.id if user else None,
            'name': user.name if user else '—',
            'profile_picture': user.profile_picture if user else None,
        },
    }


def _submission_engagement(submission_ids, user_id=None):
    if not submission_ids:
        return {}
    result = {sid: _empty_engagement() for sid in submission_ids}

    like_rows = db.session.query(
        KaizenVote.submission_id, db.func.count(KaizenVote.id)
    ).filter(
        KaizenVote.submission_id.in_(submission_ids),
        KaizenVote.reaction_type == 'like',
    ).group_by(KaizenVote.submission_id).all()
    for sid, cnt in like_rows:
        result[sid]['likes'] = cnt
    for sid, floor in MANUAL_LIKE_FLOOR.items():
        if sid in result:
            result[sid]['likes'] = max(result[sid]['likes'], floor)

    dislike_rows = db.session.query(
        KaizenVote.submission_id, db.func.count(KaizenVote.id)
    ).filter(
        KaizenVote.submission_id.in_(submission_ids),
        KaizenVote.reaction_type == 'dislike',
    ).group_by(KaizenVote.submission_id).all()
    for sid, cnt in dislike_rows:
        result[sid]['dislikes'] = cnt

    comment_rows = db.session.query(
        KaizenComment.submission_id, db.func.count(KaizenComment.id)
    ).filter(
        KaizenComment.submission_id.in_(submission_ids)
    ).group_by(KaizenComment.submission_id).all()
    for sid, cnt in comment_rows:
        result[sid]['comments'] = cnt

    if user_id:
        user_votes = KaizenVote.query.filter(
            KaizenVote.submission_id.in_(submission_ids),
            KaizenVote.user_id == user_id,
        ).all()
        for vote in user_votes:
            result[vote.submission_id]['user_reaction'] = vote.reaction_type

    return result


def _gallery_submissions_query():
    """Submissions shown in community gallery (exclude rejected)."""
    return KaizenSubmission.query.filter(
        KaizenSubmission.status.in_(GALLERY_STATUSES)
    )


def _fetch_gallery_submissions(limit=48):
    return _gallery_submissions_query().order_by(
        KaizenSubmission.is_pinned.desc(),
        KaizenSubmission.pinned_at.desc(),
        KaizenSubmission.created_at.desc(),
    ).limit(limit).all()


def _gallery_community_stats():
    base = _gallery_submissions_query()
    total = base.count()
    pending = 0
    implemented = base.filter_by(status='implemented').count()
    approved = base.filter_by(status='approved').count()
    submitters = db.session.query(
        db.func.count(db.func.distinct(KaizenSubmission.user_id))
    ).filter(KaizenSubmission.status.in_(GALLERY_STATUSES)).scalar() or 0
    month_key = datetime.now().strftime('%Y-%m')
    if db.engine.dialect.name == 'sqlite':
        this_month = base.filter(
            db.func.strftime('%Y-%m', KaizenSubmission.created_at) == month_key
        ).count()
    else:
        this_month = base.filter(
            db.func.date_format(KaizenSubmission.created_at, '%Y-%m') == month_key
        ).count()
    return {
        'total': total,
        'pending': pending,
        'implemented': implemented,
        'approved': approved,
        'submitters': submitters,
        'this_month': this_month,
    }


def _top_submitters(limit=10):
    """Return top users by total kaizen points."""
    rows = db.session.query(
        User.id, User.name, User.department,
        db.func.coalesce(db.func.sum(KaizenSubmission.points), 0).label('total_points'),
        db.func.count(KaizenSubmission.id).label('sub_count')
    ).join(KaizenSubmission, KaizenSubmission.user_id == User.id) \
        .filter(KaizenSubmission.status.in_(['approved', 'implemented'])) \
        .filter(db.or_(User.leaderboard_opt_out == False, User.leaderboard_opt_out.is_(None))) \
        .group_by(User.id).order_by(db.desc('total_points'), db.desc('sub_count')).limit(limit).all()
    return [
        {
            'user_id': r[0],
            'name': r[1],
            'department': r[2] or '',
            'points': int(r[3] or 0),
            'submissions': int(r[4] or 0)
        } for r in rows
    ]


@kaizen_bp.app_context_processor
def inject_kaizen_branding():
    from app.kaizen_branding import get_kaizen_branding
    branding = get_kaizen_branding()
    return {
        'kz_branding': branding,
        'kz_app_name': branding['app_name'],
        'kz_app_tagline': branding['tagline'],
        'kz_app_logo_url': branding['logo_url'],
        'kz_spark_items': branding['spark_items'],
    }
