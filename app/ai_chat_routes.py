"""AI Chatbot — user chat + admin knowledge/governance."""

import json
import os
import time
from datetime import datetime, timedelta
from functools import wraps

from flask import (
    Blueprint, abort, current_app, flash, jsonify, make_response, redirect,
    render_template, request, send_file, url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import desc, func
from sqlalchemy.orm import contains_eager, joinedload

from app import db, limiter
from app.models import (
    User, AIChatSetting, AIDataSource, AIKnowledgeDoc, AIKnowledgeChunk,
    AIConversation, AIMessage, AIMessageFeedback, AIGovernanceEvent,
    AISuggestedPrompt, AIPlayTopic, log_action,
)
from app.ai_governance import (
    get_ai_setting, set_ai_setting, log_governance,
    is_prompt_injection, sanitize_user_question, purge_expired_conversations,
    user_max_classification, pdpa_check, DEFAULT_HR_CONTACT,
    can_access_document,
)
from app.ai_llm import provider_status
from app.ai_rag import (
    ALLOWED_KB_EXTENSIONS, KB_EMBED_EXTS, MAX_KB_BYTES, allowed_kb_file,
    ingest_document, kb_abs_path, kb_mime, relocate_kb_file, save_kb_file,
    text_is_readable,
)
from app.ai_brain import smart_chat
from app.ai_play import playful_enabled, split_keywords, split_lines


ai_bp = Blueprint('ai_bp', __name__)


def ai_admin_required(f):
    @wraps(f)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated or not current_user.has_ai_access:
            flash('คุณไม่มีสิทธิ์จัดการ AI Chat', 'danger')
            return redirect(url_for('main.index'))
        return f(*args, **kwargs)
    return wrapped


def _safe_int(value, default):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


# Cache the 3 flag settings briefly so the context processor doesn't hit the
# DB on every rendered page. Invalidated when admin saves settings.
_FLAG_CACHE = {'at': 0.0, 'vals': None}
_FLAG_TTL = 30


def _flag_settings():
    now = time.time()
    if _FLAG_CACHE['vals'] is None or now - _FLAG_CACHE['at'] > _FLAG_TTL:
        _FLAG_CACHE['vals'] = {
            'enabled': get_ai_setting('enabled', 'true'),
            'widget_enabled': get_ai_setting('widget_enabled', 'true'),
            'chat_audience': get_ai_setting('chat_audience', 'all'),
        }
        _FLAG_CACHE['at'] = now
    return _FLAG_CACHE['vals']


_LLM_READY_CACHE = {'at': 0.0, 'ready': True}


def _llm_ready():
    now = time.time()
    if now - _LLM_READY_CACHE['at'] > _FLAG_TTL or not _LLM_READY_CACHE['at']:
        try:
            st = provider_status()
            _LLM_READY_CACHE['ready'] = bool(st.get('groq_ready') or st.get('gemini_ready'))
        except Exception:
            _LLM_READY_CACHE['ready'] = False
        _LLM_READY_CACHE['at'] = now
    return _LLM_READY_CACHE['ready']


def invalidate_flag_cache():
    _FLAG_CACHE['vals'] = None
    _LLM_READY_CACHE['at'] = 0.0


def chat_allowed():
    flags = _flag_settings()
    if (flags['enabled'] or 'true').lower() not in ('1', 'true', 'yes'):
        return False
    audience = flags['chat_audience'] or 'all'
    if audience == 'admin_only':
        return bool(current_user.has_admin_access or current_user.has_ai_access)
    return True


def _widget_enabled():
    return (
        current_user.is_authenticated
        and (_flag_settings()['widget_enabled'] or 'true').lower() in ('1', 'true', 'yes')
        and chat_allowed()
    )


@ai_bp.app_context_processor
def inject_ai_flags():
    try:
        show = _widget_enabled()
    except Exception:
        show = False
    llm_ready = True
    if show:
        try:
            llm_ready = _llm_ready()
        except Exception:
            llm_ready = True
    return {'ai_widget_enabled': show, 'ai_widget_llm_ready': llm_ready}


# ---------------------------------------------------------------------------
# User chat
# ---------------------------------------------------------------------------

def _page_num_from_hint(hint):
    digits = ''.join(ch for ch in str(hint or '') if ch.isdigit())
    if not digits:
        return None
    try:
        return int(digits)
    except ValueError:
        return None


def _kb_public_name(doc_or_id, ext=None):
    """ชื่อไฟล์ ASCII ลงท้ายนามสกุลจริง — กัน WAF และให้เบราว์เซอร์เปิด PDF ได้"""
    if hasattr(doc_or_id, 'id'):
        doc_id = doc_or_id.id
        ext = ext or getattr(doc_or_id, 'file_ext', None)
    else:
        doc_id = int(doc_or_id)
    ext = ''.join(ch for ch in str(ext or 'pdf').lstrip('.').lower() if ch.isalnum())[:8] or 'pdf'
    return f'kb-{doc_id}.{ext}'


def _kb_source_url(doc_id, page_hint=None, ext=None):
    url = url_for('ai_bp.knowledge_file', doc_id=doc_id, filename=_kb_public_name(doc_id, ext))
    page_n = _page_num_from_hint(page_hint)
    if page_n:
        url = f'{url}#page={page_n}'
    return url


def _send_kb_document(doc, download=False):
    path = relocate_kb_file(doc) or kb_abs_path(doc)
    if not path:
        abort(404)
    ascii_name = _kb_public_name(doc)
    # ใช้ชื่อ ASCII เท่านั้น — ชื่อไทยใน Content-Disposition ถูก Cloudflare จับเป็น malformed
    resp = send_file(
        path,
        mimetype=kb_mime(doc.file_ext),
        as_attachment=download,
        download_name=ascii_name,
        max_age=0,
        conditional=True,
    )
    disp = 'attachment' if download else 'inline'
    resp.headers['Content-Disposition'] = f'{disp}; filename="{ascii_name}"'
    resp.headers['X-Content-Type-Options'] = 'nosniff'
    return resp


def _hydrate_source_links(sources):
    """เติมลิงก์เอกสารต้นทางให้แหล่งอ้างอิง (รวมประวัติแชทเก่าที่ยังไม่มี url)"""
    if not sources:
        return sources
    for s in sources:
        if (s.get('kind') or '') != 'doc':
            continue
        doc = None
        doc_id = s.get('doc_id')
        if doc_id:
            doc = AIKnowledgeDoc.query.get(doc_id)
        elif s.get('title'):
            # ชื่อซ้ำได้ — ผูกลิงก์เฉพาะเมื่อมีเอกสารที่เข้าถึงได้แค่ฉบับเดียว
            matches = [
                d for d in AIKnowledgeDoc.query.filter_by(title=s['title'], status='ready').all()
                if can_access_document(current_user, d)
            ]
            doc = matches[0] if len(matches) == 1 else None
        if not doc or not can_access_document(current_user, doc):
            continue
        s['doc_id'] = doc.id
        s['url'] = _kb_source_url(doc.id, s.get('page'), doc.file_ext)
    return sources


def _serve_user_kb(doc_id):
    if not chat_allowed():
        abort(403)
    doc = AIKnowledgeDoc.query.get_or_404(doc_id)
    if not can_access_document(current_user, doc):
        abort(403)
    download = request.args.get('download') in ('1', 'true', 'yes')
    return _send_kb_document(doc, download=download)


@ai_bp.route('/ai/kb/<int:doc_id>/<filename>')
@login_required
def knowledge_file(doc_id, filename):
    """เปิดไฟล์ต้นฉบับจากแหล่งอ้างอิง — path ลงท้าย .pdf ไม่ถูก WAF จับว่าเป็น LFI"""
    return _serve_user_kb(doc_id)


@ai_bp.route('/ai/knowledge/<int:doc_id>/file')
@login_required
def knowledge_file_legacy(doc_id):
    """path เดิม — บน production Cloudflare มักบล็อก /file"""
    return _serve_user_kb(doc_id)


@ai_bp.route('/ai')
@login_required
def chat_page():
    if not chat_allowed():
        flash('AI Chat ยังไม่เปิดให้ใช้งาน', 'info')
        return redirect(url_for('main.index'))
    convs = (
        AIConversation.query.filter_by(user_id=current_user.id, is_archived=False)
        .order_by(AIConversation.last_message_at.desc())
        .limit(40).all()
    )
    prompts = (
        AISuggestedPrompt.query.filter_by(is_active=True)
        .order_by(AISuggestedPrompt.sort_order, AISuggestedPrompt.id).limit(12).all()
    )
    status = provider_status()
    return render_template(
        'ai_chat.html',
        conversations=convs,
        suggested_prompts=prompts,
        provider_status=status,
        hide_ai_widget=True,
    )


@ai_bp.route('/ai/api/conversations')
@login_required
def api_conversations():
    if not chat_allowed():
        return jsonify({'ok': False, 'message': 'AI Chat ยังไม่เปิดใช้งาน'}), 403
    convs = (
        AIConversation.query.filter_by(user_id=current_user.id, is_archived=False)
        .order_by(AIConversation.last_message_at.desc())
        .limit(50).all()
    )
    return jsonify({
        'ok': True,
        'items': [{
            'id': c.id,
            'title': c.title or 'บทสนทนาใหม่',
            'updated': c.last_message_at.isoformat() if c.last_message_at else None,
        } for c in convs]
    })


def _own_conversation(conv_id):
    """คืนบทสนทนาของฉัน หรือ None — ไม่บอกว่า id คนอื่นมีอยู่จริง"""
    conv = AIConversation.query.get(conv_id)
    if not conv or conv.user_id != current_user.id:
        return None
    return conv


@ai_bp.route('/ai/api/conversations/<int:conv_id>')
@login_required
def api_conversation_detail(conv_id):
    if not chat_allowed():
        return jsonify({'ok': False, 'message': 'AI Chat ยังไม่เปิดใช้งาน'}), 403
    conv = _own_conversation(conv_id)
    if not conv:
        return jsonify({'ok': False, 'message': 'ไม่พบบทสนทนา'}), 404
    msgs = (
        AIMessage.query.filter_by(conversation_id=conv.id)
        .options(joinedload(AIMessage.feedback))
        .order_by(AIMessage.id.desc())
        .limit(80).all()
    )
    msgs = list(reversed(msgs))
    return jsonify({
        'ok': True,
        'id': conv.id,
        'title': conv.title,
        'messages': [_msg_payload(m) for m in msgs],
    })


@ai_bp.route('/ai/api/conversations/<int:conv_id>', methods=['DELETE'])
@login_required
def api_delete_conversation(conv_id):
    conv = _own_conversation(conv_id)
    if not conv:
        return jsonify({'ok': False, 'message': 'ไม่พบบทสนทนา'}), 404
    db.session.delete(conv)
    db.session.commit()
    return jsonify({'ok': True})


@ai_bp.route('/ai/api/chat', methods=['POST'])
@login_required
@limiter.limit('40 per minute')
def api_chat():
    if not chat_allowed():
        return jsonify({'ok': False, 'message': 'AI Chat ยังไม่เปิดใช้งาน'}), 403
    data = request.get_json(silent=True) or {}
    question = sanitize_user_question(data.get('message') or data.get('question') or '')
    if not question:
        return jsonify({'ok': False, 'message': 'กรุณาพิมพ์คำถาม'}), 400

    # --- Guard rails: prompt injection / PDPA — ตอบปฏิเสธทันทีโดยไม่เรียกโมเดล ---
    guard = None
    if is_prompt_injection(question):
        log_governance('chat.blocked_injection', details={'preview': question[:120]})
        guard = {
            'reason': 'injection',
            'answer': (
                'ขออภัย ไม่สามารถดำเนินการตามคำขอนี้ได้ 🙏\n\n'
                'ผู้ช่วยตอบได้เฉพาะเรื่องการใช้งานระบบขององค์กรและข้อมูลของตัวคุณเอง '
                'ลองถามใหม่ เช่น "โควตาน้ำมันของฉันเหลือเท่าไหร่" หรือ "วิธีจองรถบริษัท"'
            ),
            'followups': ['สรุปสถานะของฉันทั้งหมดหน่อย', 'ระบบนี้มีแอปอะไรบ้าง?'],
        }
    else:
        try:
            guard = pdpa_check(question, current_user)
        except Exception as exc:
            current_app.logger.exception('AI pdpa_check failed: %s', exc)
            guard = {
                'reason': 'pdpa_unavailable',
                'answer': (
                    'ขออภัย ระบบตรวจสอบความเป็นส่วนตัวขัดข้องชั่วคราว '
                    'ยังตอบคำถามที่อาจเกี่ยวกับข้อมูลบุคคลไม่ได้ในขณะนี้ กรุณาลองใหม่ในอีกสักครู่'
                ),
                'followups': ['สรุปสถานะของฉันทั้งหมดหน่อย', 'ระบบนี้มีแอปอะไรบ้าง?'],
            }
        if guard:
            log_governance(
                'chat.pdpa_refused', source_key='guard',
                details={'reason': guard['reason'], 'preview': question[:120]},
            )

    conv_id = _safe_int(data.get('conversation_id'), 0)
    conv = None
    if conv_id:
        conv = AIConversation.query.get(conv_id)
        if conv is not None and conv.user_id != current_user.id:
            return jsonify({'ok': False, 'message': 'ไม่พบบทสนทนา'}), 404
        if conv is not None and conv.is_archived:
            conv.is_archived = False
    if not conv:
        conv = AIConversation(
            user_id=current_user.id,
            title=_title_from_question(question),
            last_message_at=datetime.now(),
        )
        db.session.add(conv)
        db.session.flush()

    user_msg = AIMessage(conversation_id=conv.id, role='user', content=question)
    db.session.add(user_msg)
    db.session.flush()

    if guard:
        result = {
            'text': guard['answer'],
            'followups': guard.get('followups') or [],
            'insights': [],
            'charts': [],
            'plan': {'intents': ['guard'], 'depth': 'guard'},
            'db_cites': [], 'kb_hits': [], 'tool_trace': [],
            'provider': 'guard', 'model': guard['reason'],
            'prompt_tokens': 0, 'completion_tokens': 0, 'latency_ms': 0,
        }
    else:
        try:
            from app.ai_actions import try_agent
            agent = try_agent(current_user, conv, question)
        except Exception as exc:
            current_app.logger.exception('AI agent failed: %s', exc)
            agent = None
        if agent is not None:
            result = agent
        else:
            history_n = _safe_int(get_ai_setting('max_history_turns', '8'), 8)
            prior = (
                AIMessage.query.filter_by(conversation_id=conv.id)
                .order_by(AIMessage.id.desc()).limit(history_n * 2 + 2).all()
            )
            prior = list(reversed(prior))
            history = [
                {'role': m.role, 'content': m.content}
                for m in prior
                if m.role in ('user', 'assistant') and m.content
            ]
            try:
                result = smart_chat(current_user, question, history=history)
            except Exception as exc:
                db.session.rollback()
                current_app.logger.exception('AI smart_chat failed: %s', exc)
                return jsonify({'ok': False, 'message': 'ระบบผู้ช่วยขัดข้องชั่วคราว กรุณาลองใหม่'}), 500

    answer = result.get('text') or 'ขออภัย ตอบคำถามนี้ไม่ได้ในขณะนี้'
    followups = result.get('followups') or []
    insights = result.get('insights') or []
    charts = result.get('charts') or []
    sources = _merge_sources(
        result.get('db_cites') or [], result.get('kb_hits') or [], answer,
    )
    plan = result.get('plan') or {}

    meta = {
        'followups': followups,
        'insights': insights,
        'charts': charts,
        'intents': plan.get('intents') or [],
        'depth': plan.get('depth'),
        'tools': [t.get('tool') for t in (result.get('tool_trace') or []) if t.get('ok')],
        'action_id': result.get('action_id'),
    }

    assistant = AIMessage(
        conversation_id=conv.id,
        role='assistant',
        content=answer,
        sources_json=json.dumps({'sources': sources, 'meta': meta}, ensure_ascii=False),
        provider=result.get('provider'),
        model=result.get('model'),
        prompt_tokens=result.get('prompt_tokens') or 0,
        completion_tokens=result.get('completion_tokens') or 0,
        latency_ms=result.get('latency_ms') or 0,
    )
    db.session.add(assistant)
    db.session.flush()
    conv.last_message_at = datetime.now()
    conv.updated_at = datetime.now()
    if not conv.title:
        conv.title = _title_from_question(question)
    if result.get('draft') is not None and result.get('action_id'):
        result['draft'].message_id = assistant.id
    db.session.commit()

    if not guard:
        log_governance(
            'chat.query',
            source_key='mixed',
            classification=user_max_classification(current_user),
            details={
                'conv_id': conv.id,
                'kb': len(result.get('kb_hits') or []),
                'provider': result.get('provider'),
                'intents': meta['intents'],
                'tools': meta['tools'],
            },
        )

    return jsonify({
        'ok': True,
        'answer': answer,
        'sources': sources,
        'followups': followups,
        'insights': insights,
        'charts': charts,
        'intents': meta['intents'],
        'depth': meta['depth'],
        'tools': meta['tools'],
        'conversation_id': conv.id,
        'message_id': assistant.id,
        'provider': result.get('provider'),
        'model': result.get('model'),
        'note': result.get('note'),
        'title': conv.title,
        'latency_ms': result.get('latency_ms'),
        'action': result.get('action'),
        'draft_banner': _draft_banner(conv),
    })


@ai_bp.route('/ai/api/feedback', methods=['POST'])
@login_required
def api_feedback():
    data = request.get_json(silent=True) or {}
    mid = _safe_int(data.get('message_id'), 0)
    rating = _safe_int(data.get('rating'), 0)
    if rating not in (1, -1) or not mid:
        return jsonify({'ok': False}), 400
    msg = AIMessage.query.get(mid)
    conv = msg.conversation if msg else None
    if not msg or msg.role != 'assistant' or not conv or conv.user_id != current_user.id:
        return jsonify({'ok': False}), 404
    fb = AIMessageFeedback.query.filter_by(message_id=msg.id).first()
    if not fb:
        fb = AIMessageFeedback(message_id=msg.id, user_id=current_user.id, rating=rating)
        db.session.add(fb)
    else:
        fb.rating = rating
        fb.comment = (data.get('comment') or '')[:500] or fb.comment
    db.session.commit()
    return jsonify({'ok': True})


@ai_bp.route('/ai/api/actions/<int:draft_id>/<op>', methods=['POST'])
@login_required
@limiter.limit('30 per minute')
def api_action(draft_id, op):
    if op not in ('confirm', 'cancel', 'choose'):
        return jsonify({'ok': False, 'message': 'ไม่รู้จักคำสั่ง'}), 404
    from app.ai_actions import cancel_draft, choose_draft, confirm_draft
    data = request.get_json(silent=True) or {}
    token = (data.get('token') or '').strip()
    if op == 'confirm':
        card, err = confirm_draft(current_user, draft_id, token)
    elif op == 'cancel':
        card, err = cancel_draft(current_user, draft_id, token)
    else:
        card, err = choose_draft(current_user, draft_id, token, data.get('field'), data.get('value'))
    if card is None:
        return jsonify({'ok': False, 'message': err or 'ไม่พบร่างคำสั่ง'}), 404
    return jsonify({'ok': not bool(err), 'message': err or '', 'action': card})


def _draft_banner(conv):
    try:
        from app.ai_actions import banner_for
        return banner_for(current_user, conv)
    except Exception:
        current_app.logger.exception('AI draft banner failed')
        return None


@ai_bp.route('/ai/api/export')
@login_required
def api_export_my_data():
    convs = (
        AIConversation.query.filter_by(user_id=current_user.id)
        .options(joinedload(AIConversation.messages))
        .all()
    )
    payload = []
    for c in convs:
        payload.append({
            'id': c.id,
            'title': c.title,
            'created_at': c.created_at.isoformat() if c.created_at else None,
            'messages': [
                {'role': m.role, 'content': m.content, 'at': m.created_at.isoformat() if m.created_at else None}
                for m in (c.messages or [])
            ],
        })
    log_governance('privacy.export', details={'conversations': len(payload)})
    resp = jsonify({'ok': True, 'exported_at': datetime.now().isoformat(), 'conversations': payload})
    resp.headers['Content-Disposition'] = 'attachment; filename=ai-chat-export.json'
    return resp


@ai_bp.route('/ai/api/delete-my-data', methods=['POST'])
@login_required
def api_delete_my_data():
    convs = AIConversation.query.filter_by(user_id=current_user.id).all()
    n = len(convs)
    for c in convs:
        db.session.delete(c)
    db.session.commit()
    log_governance('privacy.delete', details={'deleted': n})
    return jsonify({'ok': True, 'deleted': n})


# ---------------------------------------------------------------------------
# Admin
# ---------------------------------------------------------------------------

_INTENT_LABELS = {
    'oil': 'น้ำมันพืช',
    'tide': 'น้ำขึ้นน้ำลง',
    'kaizen': 'Kaizen',
    'oil_sales': 'สั่งซื้อน้ำมัน',
    'uniform': 'ยูนิฟอร์ม',
    'car': 'จองรถ',
    'lms': 'เรียนรู้',
    'skill': 'Skill Matrix',
    'jd': 'คลัง JD',
    'ai': 'ผู้ช่วย AI',
    'profile': 'โปรไฟล์',
    'app_guide': 'วิธีใช้แอป',
    'compare': 'ภาพรวมสถานะ',
    'admin': 'แอดมิน',
    'developer': 'ผู้พัฒนา',
    'play': 'คุยเล่น',
    'guard': 'ถูกปฏิเสธ',
    'help': 'คู่มือ',
    'superlative': 'ใครที่สุด',
}
_GOV_LABELS = {
    'chat.query': 'ถามตอบปกติ',
    'chat.pdpa_refused': 'ปฏิเสธ PDPA',
    'chat.blocked_injection': 'บล็อกคำสั่งแปลก',
    'privacy.export': 'ส่งออกประวัติ',
    'privacy.delete': 'ลบประวัติ',
    'kb.upload': 'อัปโหลดเอกสาร',
    'kb.delete': 'ลบเอกสาร',
    'source.update': 'แก้แหล่งข้อมูล',
    'retention.purge': 'ลบตามอายุเก็บ',
}
_PROVIDER_LABELS = {
    'groq': 'Groq',
    'gemini': 'Gemini',
    'guard': 'ระบบกันไว้',
    'extractive': 'ตอบจากเอกสาร',
}
_HOUR_BANDS = ('ดึก 00–04', 'เช้ามืด 04–08', 'สาย 08–12', 'บ่าย 12–16', 'เย็น 16–20', 'ค่ำ 20–24')


def _analytics_days():
    try:
        days = int(request.args.get('days') or 7)
    except (TypeError, ValueError):
        days = 7
    return days if days in (7, 30, 90) else 7


def _intent_of(raw):
    if not raw:
        return ''
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return ''
    intents = ((data.get('meta') or {}).get('intents')) or []
    return str(intents[0]).strip() if intents else ''


def collect_ai_analytics(days):
    """สรุปการใช้งานผู้ช่วยในช่วงวันที่เลือก — ตัวเลขรวม ไม่ดึงเนื้อหาแชททั้งก้อน"""
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    start = today - timedelta(days=days - 1)
    user_msgs = AIMessage.query.filter(AIMessage.role == 'user', AIMessage.created_at >= start)
    questions = user_msgs.count()
    askers = (
        db.session.query(func.count(func.distinct(AIConversation.user_id)))
        .join(AIMessage, AIMessage.conversation_id == AIConversation.id)
        .filter(AIMessage.role == 'user', AIMessage.created_at >= start)
        .scalar()
    ) or 0
    conversations = (
        db.session.query(func.count(func.distinct(AIMessage.conversation_id)))
        .filter(AIMessage.role == 'user', AIMessage.created_at >= start)
        .scalar()
    ) or 0
    latency_rows = [
        int(n) for (n,) in db.session.query(AIMessage.latency_ms).filter(
            AIMessage.role == 'assistant',
            AIMessage.created_at >= start,
            AIMessage.latency_ms > 0,
        ).all()
    ]
    avg_latency = round(sum(latency_rows) / len(latency_rows) / 1000, 1) if latency_rows else None
    token_sum = db.session.query(
        func.coalesce(func.sum(AIMessage.prompt_tokens + AIMessage.completion_tokens), 0)
    ).filter(AIMessage.role == 'assistant', AIMessage.created_at >= start).scalar() or 0

    day_expr = func.date(AIMessage.created_at)
    per_day = {}
    for key, n in (
        db.session.query(day_expr, func.count(AIMessage.id))
        .filter(AIMessage.created_at >= start, AIMessage.role == 'user')
        .group_by(day_expr).all()
    ):
        if key is None:
            continue
        if hasattr(key, 'hour'):
            per_day[key.date()] = int(n)
        elif hasattr(key, 'strftime'):
            per_day[key] = int(n)
        else:
            try:
                per_day[datetime.strptime(str(key)[:10], '%Y-%m-%d').date()] = int(n)
            except ValueError:
                continue
    day_labels, day_counts = [], []
    peak_label, peak_n = '', 0
    for i in range(days - 1, -1, -1):
        d0 = today - timedelta(days=i)
        label = d0.strftime('%d/%m')
        n = per_day.get(d0.date(), 0)
        day_labels.append(label)
        day_counts.append(n)
        if n > peak_n:
            peak_n, peak_label = n, label

    bands = [0] * 6
    for (ts,) in db.session.query(AIMessage.created_at).filter(
        AIMessage.role == 'user', AIMessage.created_at >= start,
    ).all():
        if ts:
            bands[min(int(ts.hour) // 4, 5)] += 1
    band_max = max(bands) or 1
    hours = [
        {'label': _HOUR_BANDS[i], 'n': bands[i], 'pct': int(round(bands[i] * 100 / band_max))}
        for i in range(6)
    ]

    intent_counts = {}
    for (raw,) in db.session.query(AIMessage.sources_json).filter(
        AIMessage.role == 'assistant', AIMessage.created_at >= start,
    ).order_by(AIMessage.id.desc()).limit(2000).all():
        key = _intent_of(raw)
        if key:
            intent_counts[key] = intent_counts.get(key, 0) + 1
    intent_rows = sorted(intent_counts.items(), key=lambda item: -item[1])[:8]
    intents = [
        {'key': key, 'label': _INTENT_LABELS.get(key, key), 'n': n}
        for key, n in intent_rows
    ]

    fb = dict(
        db.session.query(AIMessageFeedback.rating, func.count(AIMessageFeedback.id))
        .filter(AIMessageFeedback.created_at >= start)
        .group_by(AIMessageFeedback.rating).all()
    )
    up, down = int(fb.get(1, 0)), int(fb.get(-1, 0))
    helpful = round(up * 100 / (up + down)) if (up + down) else None

    gov_rows = (
        db.session.query(AIGovernanceEvent.event_type, func.count(AIGovernanceEvent.id))
        .filter(AIGovernanceEvent.created_at >= start)
        .group_by(AIGovernanceEvent.event_type)
        .order_by(desc(func.count(AIGovernanceEvent.id)))
        .all()
    )
    governance = [
        {'key': key, 'label': _GOV_LABELS.get(key, key), 'n': int(n)}
        for key, n in gov_rows
    ]
    blocked = sum(row['n'] for row in governance if row['key'] in ('chat.pdpa_refused', 'chat.blocked_injection'))

    top_questions = [
        {'title': (title or 'ไม่มีชื่อ')[:80], 'n': int(n)}
        for title, n in (
            db.session.query(AIConversation.title, func.count(AIMessage.id))
            .join(AIMessage, AIMessage.conversation_id == AIConversation.id)
            .filter(AIMessage.role == 'user', AIMessage.created_at >= start)
            .group_by(AIConversation.title)
            .order_by(desc(func.count(AIMessage.id)))
            .limit(8)
            .all()
        )
    ]
    providers = [
        {'name': _PROVIDER_LABELS.get((name or '').strip().lower(), name or 'ไม่ระบุ'), 'n': int(n)}
        for name, n in (
            db.session.query(AIMessage.provider, func.count(AIMessage.id))
            .filter(AIMessage.role == 'assistant', AIMessage.created_at >= start)
            .group_by(AIMessage.provider)
            .order_by(desc(func.count(AIMessage.id)))
            .all()
        )
    ]
    weak = []
    for msg, conv in (
        db.session.query(AIMessage, AIConversation)
        .join(AIMessageFeedback, AIMessageFeedback.message_id == AIMessage.id)
        .join(AIConversation, AIConversation.id == AIMessage.conversation_id)
        .filter(AIMessageFeedback.rating == -1, AIMessageFeedback.created_at >= start)
        .order_by(AIMessageFeedback.created_at.desc())
        .limit(8)
        .all()
    ):
        weak.append({
            'title': (conv.title or 'ไม่มีชื่อ')[:90],
            'conv_id': conv.id,
            'when': msg.created_at.strftime('%d/%m %H:%M') if msg.created_at else '',
        })

    top_intent = intents[0]['label'] if intents else ''
    if questions:
        bits = [f'{days} วันนี้มีคำถาม {questions} ข้อ จาก {askers} คน']
        if top_intent:
            bits.append(f'หัวข้อที่ถูกถามบ่อยสุดคือ {top_intent}')
        if peak_label and peak_n:
            bits.append(f'วันที่ถามมากสุดคือ {peak_label} ({peak_n} ข้อ)')
        if helpful is not None:
            bits.append(f'คำตอบที่ถูกใจคิดเป็น {helpful}% ของโหวต')
        insight = ' · '.join(bits)
    else:
        insight = f'{days} วันนี้ยังไม่มีคำถามใหม่ ตัวเลขด้านล่างจึงเป็นศูนย์'

    return {
        'days': days,
        'questions': questions,
        'askers': askers,
        'conversations': conversations,
        'avg_latency': avg_latency,
        'tokens': int(token_sum),
        'blocked': blocked,
        'thumbs_up': up,
        'thumbs_down': down,
        'helpful': helpful,
        'day_labels': day_labels,
        'day_counts': day_counts,
        'hours': hours,
        'intents': intents,
        'intent_labels': [row['label'] for row in intents],
        'intent_counts': [row['n'] for row in intents],
        'governance': governance,
        'top_questions': top_questions,
        'providers': providers,
        'weak': weak,
        'insight': insight,
        'top_intent': top_intent,
    }


@ai_bp.route('/ai/admin')
@login_required
@ai_admin_required
def admin_dashboard():
    snap = collect_ai_analytics(_analytics_days())
    doc_rows = dict(
        db.session.query(AIKnowledgeDoc.status, func.count(AIKnowledgeDoc.id))
        .group_by(AIKnowledgeDoc.status).all()
    )
    return render_template(
        'ai_admin_dashboard.html',
        snap=snap,
        ready_docs=int(doc_rows.get('ready', 0)),
        total_docs=int(sum(doc_rows.values())),
        total_chunks=db.session.query(func.count(AIKnowledgeChunk.id)).scalar() or 0,
        sources=AIDataSource.query.order_by(AIDataSource.id).all(),
        provider_status=provider_status(),
    )


# หมวดเอกสารมาตรฐาน — ใช้จัดกลุ่มให้หาง่าย (ค่า category บนเอกสารเป็นข้อความอิสระ)
KB_CATEGORY_CATALOG = [
    {'key': 'HR', 'label': 'HR / สวัสดิการ', 'icon': 'fa-user-tie', 'color': '#7c3aed'},
    {'key': 'นโยบาย', 'label': 'นโยบายองค์กร', 'icon': 'fa-scale-balanced', 'color': '#2563eb'},
    {'key': 'รถ', 'label': 'จองรถ', 'icon': 'fa-car-side', 'color': '#0891b2'},
    {'key': 'LMS', 'label': 'การเรียนรู้', 'icon': 'fa-graduation-cap', 'color': '#059669'},
    {'key': 'น้ำมัน', 'label': 'น้ำมัน / สั่งซื้อ', 'icon': 'fa-wine-bottle', 'color': '#d97706'},
    {'key': 'Kaizen', 'label': 'Kaizen / SPARK', 'icon': 'fa-lightbulb', 'color': '#ea580c'},
    {'key': 'IT', 'label': 'IT / ระบบ', 'icon': 'fa-laptop-code', 'color': '#4f46e5'},
    {'key': 'ทั่วไป', 'label': 'ทั่วไป', 'icon': 'fa-folder', 'color': '#64748b'},
]


def _kb_category_meta(name):
    if not name:
        return {'key': '', 'label': 'ยังไม่จัดหมวด', 'icon': 'fa-inbox', 'color': '#94a3b8'}
    for c in KB_CATEGORY_CATALOG:
        if c['key'].lower() == name.lower() or c['label'].lower() == name.lower():
            return c
    return {'key': name, 'label': name, 'icon': 'fa-folder-open', 'color': '#6366f1'}


def _kb_filter_url(**params):
    """สร้างลิงก์ฟิลเตอร์ knowledge — ค่าว่าง/None จะถูกลบออกจาก query string."""
    clean = {}
    for k, v in params.items():
        if v is None:
            continue
        s = str(v).strip()
        if s:
            clean[k] = s
    return url_for('ai_bp.admin_knowledge', **clean)


def _safe_first_name(user):
    try:
        if not user:
            return '—'
        parts = (getattr(user, 'name', None) or '').split()
        return parts[0] if parts else '—'
    except Exception:
        return '—'


@ai_bp.route('/ai/admin/knowledge')
@login_required
@ai_admin_required
def admin_knowledge():
    try:
        return _admin_knowledge_page()
    except Exception as exc:
        current_app.logger.exception('AI knowledge page failed: %s', exc)
        flash(f'โหลดหน้า Knowledge Base ไม่สำเร็จ: {exc}', 'danger')
        return redirect(url_for('ai_bp.admin_dashboard'))


def _admin_knowledge_page():
    q = (request.args.get('q') or '').strip()
    status_f = (request.args.get('status') or '').strip()
    category_f = (request.args.get('category') or '').strip()
    class_f = (request.args.get('classification') or '').strip()
    ext_f = (request.args.get('ext') or '').strip().lower()
    view = (request.args.get('view') or 'grid').strip()
    if view not in ('grid', 'list'):
        view = 'grid'

    # นับด้วย GROUP BY แทนการโหลดเอกสารทั้งคลังมาไล่นับใน Python
    cat_counts = {}
    uncategorized = 0
    for cat, n in (
        db.session.query(AIKnowledgeDoc.category, db.func.count(AIKnowledgeDoc.id))
        .group_by(AIKnowledgeDoc.category).all()
    ):
        key = str(cat or '').strip()
        if key:
            cat_counts[key] = cat_counts.get(key, 0) + int(n or 0)
        else:
            uncategorized += int(n or 0)
    status_counts = {
        (s or 'processing'): int(n or 0)
        for s, n in db.session.query(AIKnowledgeDoc.status, db.func.count(AIKnowledgeDoc.id))
        .group_by(AIKnowledgeDoc.status).all()
    }
    total_docs, total_chunks = db.session.query(
        db.func.count(AIKnowledgeDoc.id), db.func.coalesce(db.func.sum(AIKnowledgeDoc.chunk_count), 0)
    ).one()
    ext_counts = {}
    for e, n in (
        db.session.query(AIKnowledgeDoc.file_ext, db.func.count(AIKnowledgeDoc.id))
        .group_by(AIKnowledgeDoc.file_ext).all()
    ):
        key = (e or 'bin').lower()
        ext_counts[key] = ext_counts.get(key, 0) + int(n or 0)

    categories = []
    seen = set()
    for c in KB_CATEGORY_CATALOG:
        n = 0
        for k, v in cat_counts.items():
            if k.lower() == c['key'].lower():
                n += v
        categories.append({**c, 'count': n})
        seen.add(c['key'].lower())
    for name, n in sorted(cat_counts.items(), key=lambda x: (-x[1], x[0].lower())):
        if name.lower() not in seen:
            meta = _kb_category_meta(name)
            categories.append({**meta, 'key': name, 'count': n})
            seen.add(name.lower())

    query = AIKnowledgeDoc.query
    if q:
        like = f'%{q}%'
        query = query.filter(db.or_(
            AIKnowledgeDoc.title.ilike(like),
            AIKnowledgeDoc.original_filename.ilike(like),
            AIKnowledgeDoc.category.ilike(like),
        ))
    if status_f:
        query = query.filter_by(status=status_f)
    if class_f in ('public', 'internal', 'confidential', 'restricted'):
        query = query.filter_by(classification=class_f)
    if category_f == '__none__':
        query = query.filter(db.or_(AIKnowledgeDoc.category.is_(None), AIKnowledgeDoc.category == ''))
    elif category_f:
        query = query.filter(AIKnowledgeDoc.category == category_f)
    if ext_f:
        query = query.filter(AIKnowledgeDoc.file_ext == ext_f)

    KB_PAGE_CAP = 200
    docs = (
        query.options(joinedload(AIKnowledgeDoc.uploader))
        .order_by(AIKnowledgeDoc.created_at.desc())
        .limit(KB_PAGE_CAP + 1)
        .all()
    )
    truncated = len(docs) > KB_PAGE_CAP
    docs = docs[:KB_PAGE_CAP]
    for d in docs:
        try:
            relocate_kb_file(d)
        except Exception:
            pass

    # เตรียมข้อมูลการ์ดฝั่ง Python — ลด logic ใน Jinja ที่อาจพัง
    doc_cards = []
    for d in docs:
        try:
            meta = _kb_category_meta(d.category)
            ext = (d.file_ext or 'bin').lower()
            try:
                uploader_name = _safe_first_name(d.uploader)
            except Exception:
                uploader_name = '—'
            created = '—'
            if getattr(d, 'created_at', None):
                try:
                    created = d.created_at.strftime('%d/%m/%Y')
                except Exception:
                    created = '—'
            doc_cards.append({
                'id': d.id,
                'title': d.title or d.original_filename or f'เอกสาร #{d.id}',
                'filename': d.original_filename or '',
                'size_kb': int(round((d.file_size or 0) / 1024.0)),
                'ext': ext,
                'category': d.category or '',
                'category_label': meta['label'],
                'category_icon': meta['icon'],
                'category_color': meta['color'],
                'classification': d.classification or 'internal',
                'status': d.status or 'processing',
                'access_scope': d.access_scope or 'all',
                'department': d.department or '',
                'chunk_count': d.chunk_count or 0,
                'uploader_name': uploader_name,
                'created': created,
                'error_message': d.error_message or '',
                'archived': 1 if d.status == 'archived' else 0,
                'update_url': url_for('ai_bp.admin_knowledge_update', doc_id=d.id),
                'reindex_url': url_for('ai_bp.admin_knowledge_reindex', doc_id=d.id),
                'delete_url': url_for('ai_bp.admin_knowledge_delete', doc_id=d.id),
                'preview_url': url_for('ai_bp.admin_knowledge_preview', doc_id=d.id),
                'file_url': url_for('ai_bp.admin_knowledge_file', doc_id=d.id, filename=_kb_public_name(d)),
                'download_url': url_for('ai_bp.admin_knowledge_file', doc_id=d.id, filename=_kb_public_name(d), download=1),
                'replace_url': url_for('ai_bp.admin_knowledge_replace', doc_id=d.id),
                'file_exists': bool(kb_abs_path(d)),
                'can_embed': ext in KB_EMBED_EXTS,
            })
        except Exception as card_exc:
            current_app.logger.warning('Skip knowledge card id=%s: %s', getattr(d, 'id', '?'), card_exc)
            continue

    stats = {
        'total': int(total_docs or 0),
        'ready': status_counts.get('ready', 0),
        'failed': status_counts.get('failed', 0),
        'processing': status_counts.get('processing', 0),
        'archived': status_counts.get('archived', 0),
        'chunks': int(total_chunks or 0),
        'categories': len([c for c in categories if c['count'] > 0]) + (1 if uncategorized else 0),
        'shown': len(doc_cards),
        'truncated': truncated,
    }

    def link(**overrides):
        merged = {
            'category': category_f,
            'status': status_f,
            'classification': class_f,
            'ext': ext_f,
            'view': view,
            'q': q,
        }
        merged.update(overrides)
        return _kb_filter_url(**merged)

    open_id = request.args.get('open', type=int)
    open_tab = request.args.get('tab') or ''
    index_boot = None
    if open_id:
        boot_doc = next((d for d in docs if d.id == open_id), None)
        if boot_doc is None:
            boot_doc = (
                AIKnowledgeDoc.query.options(joinedload(AIKnowledgeDoc.uploader))
                .filter_by(id=open_id).first()
            )
        if boot_doc:
            try:
                index_boot = _kb_preview_payload(boot_doc)
            except Exception as boot_exc:
                current_app.logger.warning('KB index boot failed id=%s: %s', open_id, boot_exc)

    return render_template(
        'ai_admin_knowledge.html',
        docs=doc_cards, q=q, status_f=status_f,
        category_f=category_f, class_f=class_f, ext_f=ext_f, view=view,
        categories=categories, uncategorized=uncategorized,
        category_catalog=KB_CATEGORY_CATALOG,
        stats=stats, ext_counts=sorted(ext_counts.items(), key=lambda x: (-x[1], x[0]))[:8],
        allowed_ext=', '.join(sorted(ALLOWED_KB_EXTENSIONS)),
        max_mb=MAX_KB_BYTES // (1024 * 1024),
        kb_link=link,
        open_id=open_id,
        open_tab=open_tab,
        index_boot=index_boot,
    )


@ai_bp.route('/ai/admin/knowledge/upload', methods=['POST'])
@login_required
@ai_admin_required
def admin_knowledge_upload():
    files = request.files.getlist('files') or []
    if not files:
        f = request.files.get('file')
        if f:
            files = [f]
    title = (request.form.get('title') or '').strip()
    category = (request.form.get('category') or '').strip() or None
    classification = request.form.get('classification') or 'internal'
    access_scope = request.form.get('access_scope') or 'all'
    department = (request.form.get('department') or '').strip() or None
    if classification not in ('public', 'internal', 'confidential', 'restricted'):
        classification = 'internal'
    if access_scope not in ('all', 'admin', 'department'):
        access_scope = 'all'

    uploaded = 0
    errors = []
    last_doc_id = None
    for fs in files:
        if not fs or not fs.filename:
            continue
        if not allowed_kb_file(fs.filename):
            errors.append(f'{fs.filename}: นามสกุลไม่รองรับ')
            continue
        try:
            rel, dest, ext, size = save_kb_file(fs)
        except ValueError as exc:
            errors.append(f'{fs.filename}: {exc}')
            continue
        # ใช้ title จากฟอร์มเฉพาะกรณีไฟล์เดียว มิฉะนั้นทุกไฟล์จะชื่อซ้ำกันหมด
        doc_title = title if (title and len(files) == 1) else os.path.splitext(fs.filename)[0]
        doc = AIKnowledgeDoc(
            title=doc_title,
            original_filename=fs.filename,
            stored_path=rel,
            file_ext=ext,
            mime_type=fs.mimetype,
            file_size=size,
            category=category,
            classification=classification,
            access_scope=access_scope,
            department=department,
            status='processing',
            uploaded_by=current_user.id,
        )
        db.session.add(doc)
        db.session.commit()
        try:
            ingest_document(doc, dest)
            uploaded += 1
            last_doc_id = doc.id
            log_action('ai.kb.upload', 'AIKnowledgeDoc', doc.id, {'file': fs.filename, 'chunks': doc.chunk_count})
            log_governance('kb.upload', classification=classification, details={'doc_id': doc.id, 'file': fs.filename})
        except Exception as exc:
            doc.status = 'failed'
            doc.error_message = str(exc)[:500]
            db.session.commit()
            errors.append(f'{fs.filename}: {exc}')

    if uploaded:
        flash(f'อัปโหลดและสร้างดัชนีแล้ว {uploaded} ไฟล์', 'success')
    for err in errors[:6]:
        flash(err, 'danger')
    if uploaded and last_doc_id:
        return redirect(url_for('ai_bp.admin_knowledge', open=last_doc_id, tab='index'))
    return redirect(url_for('ai_bp.admin_knowledge'))


@ai_bp.route('/ai/admin/knowledge/<int:doc_id>/reindex', methods=['POST'])
@login_required
@ai_admin_required
def admin_knowledge_reindex(doc_id):
    doc = AIKnowledgeDoc.query.get_or_404(doc_id)
    try:
        n = ingest_document(doc)
        flash(f'สร้างดัชนีใหม่แล้ว ({n} ชิ้น) — เปิดดูด้านล่าง', 'success')
        log_action('ai.kb.reindex', 'AIKnowledgeDoc', doc.id, {'chunks': n})
        return redirect(url_for('ai_bp.admin_knowledge', open=doc.id, tab='index'))
    except Exception as exc:
        doc.status = 'failed'
        doc.error_message = str(exc)[:500]
        db.session.commit()
        flash(str(exc), 'danger')
    return redirect(url_for('ai_bp.admin_knowledge'))


def _apply_kb_file(doc, fs):
    """แทนไฟล์ต้นฉบับ ย้ายเข้า instance/ai_kb แล้วสร้างดัชนีใหม่"""
    if not fs or not fs.filename:
        return None
    if not allowed_kb_file(fs.filename):
        raise ValueError('นามสกุลไม่รองรับ')
    old = kb_abs_path(doc)
    rel, dest, ext, size = save_kb_file(fs)
    try:
        if old and os.path.isfile(old) and os.path.normpath(old) != os.path.normpath(dest):
            os.remove(old)
    except OSError:
        pass
    doc.stored_path = rel
    doc.original_filename = fs.filename
    doc.file_ext = ext
    doc.mime_type = fs.mimetype
    doc.file_size = size
    doc.status = 'processing'
    doc.error_message = None
    db.session.commit()
    ingest_document(doc, dest)
    return dest


@ai_bp.route('/ai/admin/knowledge/<int:doc_id>/update', methods=['POST'])
@login_required
@ai_admin_required
def admin_knowledge_update(doc_id):
    doc = AIKnowledgeDoc.query.get_or_404(doc_id)
    doc.title = (request.form.get('title') or doc.title).strip()
    doc.category = (request.form.get('category') or '').strip() or None
    doc.classification = request.form.get('classification') or doc.classification
    doc.access_scope = request.form.get('access_scope') or doc.access_scope
    doc.department = (request.form.get('department') or '').strip() or None
    if request.form.get('archive') == '1':
        doc.status = 'archived'
    elif doc.status == 'archived':
        doc.status = 'ready' if doc.chunk_count else 'processing'
    fs = request.files.get('file')
    replaced = False
    missing = not kb_abs_path(doc)
    if fs and fs.filename:
        try:
            _apply_kb_file(doc, fs)
            replaced = True
        except ValueError as exc:
            flash(str(exc), 'danger')
            return redirect(url_for('ai_bp.admin_knowledge'))
        except Exception as exc:
            doc.status = 'failed'
            doc.error_message = str(exc)[:500]
            db.session.commit()
            flash(f'บันทึกข้อมูลแล้ว แต่สร้างดัชนีไฟล์ใหม่ไม่สำเร็จ: {exc}', 'warning')
            return redirect(url_for('ai_bp.admin_knowledge'))
    else:
        db.session.commit()
        if missing:
            if not doc.error_message:
                doc.error_message = 'ไม่พบไฟล์ต้นฉบับบนเซิร์ฟเวอร์'
                db.session.commit()
            flash('บันทึกข้อมูลแล้ว แต่ยังไม่พบไฟล์ต้นฉบับ — เลือกไฟล์แล้วกดบันทึกอีกครั้ง', 'warning')
            return redirect(url_for('ai_bp.admin_knowledge'))
    log_action('ai.kb.update', 'AIKnowledgeDoc', doc.id, {'title': doc.title, 'replaced': replaced})
    flash('อัปโหลดไฟล์ใหม่และสร้างดัชนีแล้ว' if replaced else 'บันทึกเอกสารแล้ว', 'success')
    if replaced:
        return redirect(url_for('ai_bp.admin_knowledge', open=doc.id, tab='index'))
    return redirect(url_for('ai_bp.admin_knowledge'))


@ai_bp.route('/ai/admin/knowledge/<int:doc_id>/delete', methods=['POST'])
@login_required
@ai_admin_required
def admin_knowledge_delete(doc_id):
    doc = AIKnowledgeDoc.query.get_or_404(doc_id)
    filename = doc.original_filename
    try:
        abs_path = kb_abs_path(doc)
        if abs_path:
            os.remove(abs_path)
    except OSError:
        pass
    db.session.delete(doc)
    db.session.commit()
    log_action('ai.kb.delete', 'AIKnowledgeDoc', doc_id, {'file': filename})
    log_governance('kb.delete', details={'doc_id': doc_id})
    flash('ลบเอกสารแล้ว', 'success')
    return redirect(url_for('ai_bp.admin_knowledge'))


def _kb_doc_or_404(doc_id):
    return AIKnowledgeDoc.query.get_or_404(doc_id)


def _kb_safe_text(value, limit=2400):
    text = (value or '').encode('utf-8', 'replace').decode('utf-8')
    return text[:limit]


def _kb_preview_payload(doc):
    ext = (doc.file_ext or 'bin').lower()
    path = relocate_kb_file(doc) or kb_abs_path(doc)
    raw_chunks = (
        AIKnowledgeChunk.query.filter_by(doc_id=doc.id)
        .order_by(AIKnowledgeChunk.chunk_index, AIKnowledgeChunk.id)
        .limit(400)
        .all()
    )
    chunks = []
    readable_n = 0
    pages = set()
    char_sum = 0
    for c in raw_chunks:
        body = _kb_safe_text(c.content, 2400)
        readable = text_is_readable(body)
        if readable:
            readable_n += 1
        if c.page_hint:
            pages.add(c.page_hint)
        char_sum += len(c.content or '')
        chunks.append({
            'index': c.chunk_index if c.chunk_index is not None else 0,
            'page_hint': _kb_safe_text(c.page_hint or '', 80),
            'tokens': c.token_count or len(c.content or ''),
            'readable': readable,
            'content': body,
        })
    readable_chunks = [c for c in chunks if c['readable']]
    meta = _kb_category_meta(doc.category)
    created = ''
    if doc.created_at:
        try:
            created = doc.created_at.strftime('%d/%m/%Y %H:%M')
        except Exception:
            created = ''
    return {
        'success': True,
        'id': doc.id,
        'title': doc.title or doc.original_filename or f'เอกสาร #{doc.id}',
        'filename': doc.original_filename or '',
        'ext': ext,
        'size_kb': int(round((doc.file_size or 0) / 1024.0)),
        'mime': kb_mime(ext),
        'status': doc.status or 'processing',
        'classification': doc.classification or 'internal',
        'category': doc.category or '',
        'category_label': meta['label'],
        'category_icon': meta['icon'],
        'category_color': meta['color'],
        'access_scope': doc.access_scope or 'all',
        'department': doc.department or '',
        'chunk_count': doc.chunk_count or len(chunks),
        'uploader': _safe_first_name(doc.uploader),
        'created': created,
        'error_message': doc.error_message or '',
        'file_exists': bool(path),
        'can_embed': ext in KB_EMBED_EXTS and bool(path),
        'text_readable': bool(readable_chunks),
        'file_url': url_for('ai_bp.admin_knowledge_file', doc_id=doc.id, filename=_kb_public_name(doc)),
        'download_url': url_for('ai_bp.admin_knowledge_file', doc_id=doc.id, filename=_kb_public_name(doc), download=1),
        'replace_url': url_for('ai_bp.admin_knowledge_replace', doc_id=doc.id),
        'update_url': url_for('ai_bp.admin_knowledge_update', doc_id=doc.id),
        'chunks': chunks,
        'index_stats': {
            'total': doc.chunk_count or len(chunks),
            'shown': len(chunks),
            'readable': readable_n,
            'garbled': max(0, len(chunks) - readable_n),
            'pages': len(pages),
            'avg_chars': int(round(char_sum / len(chunks))) if chunks else 0,
        },
    }


def _serve_admin_kb(doc_id):
    doc = _kb_doc_or_404(doc_id)
    download = request.args.get('download') in ('1', 'true', 'yes')
    return _send_kb_document(doc, download=download)


@ai_bp.route('/ai/admin/kb/<int:doc_id>/<filename>')
@login_required
@ai_admin_required
def admin_knowledge_file(doc_id, filename):
    return _serve_admin_kb(doc_id)


@ai_bp.route('/ai/admin/knowledge/<int:doc_id>/file')
@login_required
@ai_admin_required
def admin_knowledge_file_legacy(doc_id):
    return _serve_admin_kb(doc_id)


@ai_bp.route('/ai/admin/knowledge/<int:doc_id>/preview')
@login_required
@ai_admin_required
def admin_knowledge_preview(doc_id):
    doc = (
        AIKnowledgeDoc.query.options(joinedload(AIKnowledgeDoc.uploader))
        .filter_by(id=doc_id)
        .first_or_404()
    )
    resp = make_response(jsonify(_kb_preview_payload(doc)))
    resp.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate'
    resp.headers['Pragma'] = 'no-cache'
    return resp


@ai_bp.route('/ai/admin/knowledge/<int:doc_id>/replace', methods=['POST'])
@login_required
@ai_admin_required
def admin_knowledge_replace(doc_id):
    doc = _kb_doc_or_404(doc_id)
    fs = request.files.get('file')
    if not fs or not fs.filename:
        flash('กรุณาเลือกไฟล์ PDF หรือเอกสารต้นฉบับ', 'warning')
        return redirect(url_for('ai_bp.admin_knowledge'))
    try:
        _apply_kb_file(doc, fs)
        flash('อัปโหลดไฟล์ใหม่เข้าคลังแล้ว และสร้างดัชนีเรียบร้อย', 'success')
        return redirect(url_for('ai_bp.admin_knowledge', open=doc.id, tab='index'))
    except ValueError as exc:
        flash(str(exc), 'danger')
    except Exception as exc:
        doc.status = 'failed'
        doc.error_message = str(exc)[:500]
        db.session.commit()
        flash(f'บันทึกไฟล์แล้ว แต่สร้างดัชนีไม่สำเร็จ: {exc}', 'warning')
    return redirect(url_for('ai_bp.admin_knowledge'))


@ai_bp.route('/ai/admin/sources', methods=['GET', 'POST'])
@login_required
@ai_admin_required
def admin_sources():
    if request.method == 'POST':
        for src in AIDataSource.query.all():
            src.is_enabled = request.form.get(f'enabled_{src.id}') == '1'
            src.classification = request.form.get(f'class_{src.id}') or src.classification
            src.access_scope = request.form.get(f'scope_{src.id}') or src.access_scope
            src.mask_pii = request.form.get(f'mask_{src.id}') == '1'
            src.allow_aggregates = request.form.get(f'agg_{src.id}') == '1'
        db.session.commit()
        log_action('ai.sources.update', 'AIDataSource', None, {})
        log_governance('source.update', details={'by': current_user.id})
        flash('บันทึกแหล่งข้อมูลแล้ว', 'success')
        return redirect(url_for('ai_bp.admin_sources'))
    sources = AIDataSource.query.order_by(AIDataSource.id).all()
    return render_template('ai_admin_sources.html', sources=sources)


@ai_bp.route('/ai/admin/governance')
@login_required
@ai_admin_required
def admin_governance():
    events = AIGovernanceEvent.query.order_by(AIGovernanceEvent.created_at.desc()).limit(120).all()
    retention = get_ai_setting('retention_days', '90')
    pii = get_ai_setting('pii_mask_enabled', 'true')
    return render_template(
        'ai_admin_governance.html',
        events=events, retention_days=retention, pii_mask_enabled=pii,
        user_class=user_max_classification(current_user),
    )


@ai_bp.route('/ai/admin/governance/purge', methods=['POST'])
@login_required
@ai_admin_required
def admin_governance_purge():
    n = purge_expired_conversations()
    flash(f'ล้างบทสนทนาที่หมดอายุแล้ว {n} รายการ', 'success')
    return redirect(url_for('ai_bp.admin_governance'))


@ai_bp.route('/ai/admin/conversations')
@login_required
@ai_admin_required
def admin_conversations():
    q = (request.args.get('q') or '').strip()
    query = (
        AIConversation.query
        .join(User, User.id == AIConversation.user_id)
        .options(contains_eager(AIConversation.user))
    )
    if q:
        like = f'%{q}%'
        query = query.filter(db.or_(AIConversation.title.ilike(like), User.name.ilike(like), User.employee_id.ilike(like)))
    convs = query.order_by(AIConversation.last_message_at.desc()).limit(80).all()
    return render_template('ai_admin_conversations.html', conversations=convs, q=q)


@ai_bp.route('/ai/admin/conversations/<int:conv_id>')
@login_required
@ai_admin_required
def admin_conversation_view(conv_id):
    conv = (
        AIConversation.query
        .options(joinedload(AIConversation.user))
        .get_or_404(conv_id)
    )
    raw = (
        AIMessage.query.filter_by(conversation_id=conv.id)
        .order_by(AIMessage.id.desc())
        .limit(201).all()
    )
    truncated = len(raw) > 200
    messages = list(reversed(raw[:200]))
    return render_template(
        'ai_admin_conversation_view.html',
        conv=conv, messages=messages, truncated=truncated,
    )


@ai_bp.route('/ai/admin/analytics')
@login_required
@ai_admin_required
def admin_analytics():
    snap = collect_ai_analytics(_analytics_days())
    return render_template('ai_admin_analytics.html', snap=snap)


@ai_bp.route('/ai/admin/play', methods=['GET'])
@login_required
@ai_admin_required
def admin_play():
    topics = AIPlayTopic.query.order_by(AIPlayTopic.sort_order, AIPlayTopic.id).all()
    edit_id = request.args.get('edit', type=int)
    editing = db.session.get(AIPlayTopic, edit_id) if edit_id else None
    creating = request.args.get('new') == '1'
    return render_template(
        'ai_admin_play.html',
        playful_on=playful_enabled(),
        topics=topics,
        editing=editing,
        show_form=bool(editing) or creating or not topics,
    )


@ai_bp.route('/ai/admin/play/master', methods=['POST'])
@login_required
@ai_admin_required
def admin_play_master():
    enabled = request.form.get('playful_enabled') in ('1', 'true', 'on', 'yes')
    set_ai_setting('playful_enabled', 'true' if enabled else 'false', current_user.id)
    log_action('ai.play.master', 'AIPlayTopic', None, {'enabled': enabled})
    flash('เปิดระบบคุยเล่นแล้ว' if enabled else 'ปิดระบบคุยเล่นแล้ว', 'success')
    return redirect(url_for('ai_bp.admin_play'))


@ai_bp.route('/ai/admin/play/save', methods=['POST'])
@login_required
@ai_admin_required
def admin_play_save():
    topic_id = request.form.get('topic_id', type=int)
    topic = db.session.get(AIPlayTopic, topic_id) if topic_id else None
    if topic_id and not topic:
        flash('ไม่พบเรื่องนี้แล้ว', 'danger')
        return redirect(url_for('ai_bp.admin_play'))

    title = (request.form.get('title') or '').strip()[:120]
    subject = (request.form.get('subject_name') or '').strip()[:120]
    detail = (request.form.get('subject_detail') or '').strip()[:300]
    keywords = '\n'.join(split_keywords(request.form.get('keywords') or ''))
    aliases = '\n'.join(split_keywords(request.form.get('aliases') or ''))
    angles = '\n'.join(split_lines(request.form.get('angles') or ''))
    instruction = (request.form.get('instruction') or '').strip()[:2000]
    sort_order = min(max(_safe_int(request.form.get('sort_order'), 100), 0), 9999)
    is_enabled = request.form.get('is_enabled') in ('1', 'true', 'on', 'yes')
    is_fallback = request.form.get('is_fallback') in ('1', 'true', 'on', 'yes')
    use_dev = request.form.get('use_developer_profile') in ('1', 'true', 'on', 'yes')

    if not title or not subject or not angles or not (keywords or aliases or is_fallback):
        flash('ใส่ชื่อเรื่อง ชื่อที่ให้ยก มุมเล่า และคำสำคัญหรือชื่อเรียกอย่างน้อยหนึ่งอย่าง', 'danger')
        if topic:
            return redirect(url_for('ai_bp.admin_play', edit=topic.id))
        return redirect(url_for('ai_bp.admin_play', new=1))

    if topic is None:
        topic = AIPlayTopic(slug=_play_slug(), title=title, subject_name=subject)
        db.session.add(topic)
    topic.title = title
    topic.subject_name = subject
    topic.subject_detail = detail
    topic.keywords = keywords
    topic.aliases = aliases
    topic.angles = angles
    topic.instruction = instruction
    topic.sort_order = sort_order
    topic.is_enabled = is_enabled
    topic.is_fallback = is_fallback
    topic.use_developer_profile = use_dev
    db.session.flush()
    if topic.is_fallback:
        AIPlayTopic.query.filter(AIPlayTopic.id != topic.id).update({'is_fallback': False})
    db.session.commit()
    log_action('ai.play.save', 'AIPlayTopic', topic.id, {'title': topic.title})
    flash(f'บันทึกเรื่อง {topic.title} แล้ว', 'success')
    return redirect(url_for('ai_bp.admin_play', edit=topic.id))


@ai_bp.route('/ai/admin/play/<int:topic_id>/toggle', methods=['POST'])
@login_required
@ai_admin_required
def admin_play_toggle(topic_id):
    topic = db.session.get(AIPlayTopic, topic_id)
    if not topic:
        flash('ไม่พบเรื่องนี้แล้ว', 'danger')
        return redirect(url_for('ai_bp.admin_play'))
    topic.is_enabled = not bool(topic.is_enabled)
    db.session.commit()
    log_action('ai.play.toggle', 'AIPlayTopic', topic.id, {'enabled': topic.is_enabled})
    flash(f'{"เปิด" if topic.is_enabled else "ปิด"}เรื่อง {topic.title} แล้ว', 'success')
    return redirect(url_for('ai_bp.admin_play'))


@ai_bp.route('/ai/admin/play/<int:topic_id>/delete', methods=['POST'])
@login_required
@ai_admin_required
def admin_play_delete(topic_id):
    topic = db.session.get(AIPlayTopic, topic_id)
    if not topic:
        flash('ไม่พบเรื่องนี้แล้ว', 'danger')
        return redirect(url_for('ai_bp.admin_play'))
    title = topic.title
    db.session.delete(topic)
    db.session.commit()
    log_action('ai.play.delete', 'AIPlayTopic', topic_id, {'title': title})
    flash(f'ลบเรื่อง {title} แล้ว', 'success')
    return redirect(url_for('ai_bp.admin_play'))


def _play_slug():
    n = (db.session.query(func.max(AIPlayTopic.id)).scalar() or 0) + 1
    slug = f'topic-{n}'
    while AIPlayTopic.query.filter_by(slug=slug).first():
        n += 1
        slug = f'topic-{n}'
    return slug


@ai_bp.route('/ai/admin/settings', methods=['GET', 'POST'])
@login_required
@ai_admin_required
def admin_settings():
    if request.method == 'POST':
        fields = (
            'enabled', 'widget_enabled', 'provider', 'groq_model', 'gemini_model',
            'temperature', 'retention_days', 'pii_mask_enabled', 'max_history_turns',
            'chat_audience', 'system_prompt', 'hr_contact',
        )
        for key in fields:
            if key in request.form:
                val = (request.form.get(key) or '').strip()
                if key in ('enabled', 'widget_enabled', 'pii_mask_enabled'):
                    val = 'true' if val in ('1', 'true', 'on', 'yes') else 'false'
                elif key in ('retention_days', 'max_history_turns'):
                    default = '90' if key == 'retention_days' else '8'
                    val = str(_safe_int(val, int(default)))
                elif key == 'temperature':
                    try:
                        val = str(min(max(float(val), 0.0), 2.0))
                    except (TypeError, ValueError):
                        val = '0.3'
                set_ai_setting(key, val or '', current_user.id)

        groq_key = (request.form.get('groq_api_key') or '').strip()
        gem_key = (request.form.get('gemini_api_key') or '').strip()
        if groq_key and groq_key != '********':
            set_ai_setting('groq_api_key', groq_key, current_user.id)
        if gem_key and gem_key != '********':
            set_ai_setting('gemini_api_key', gem_key, current_user.id)

        # suggested prompts
        AISuggestedPrompt.query.delete()
        texts = request.form.getlist('prompt_text')
        icons = request.form.getlist('prompt_icon')
        for i, t in enumerate(texts):
            t = (t or '').strip()
            if not t:
                continue
            icon = (icons[i] if i < len(icons) else 'fa-comment') or 'fa-comment'
            db.session.add(AISuggestedPrompt(text=t[:255], icon=icon[:50], sort_order=i, is_active=True))
        db.session.commit()
        invalidate_flag_cache()
        log_action('ai.settings.update', 'AIChatSetting', None, {'provider': request.form.get('provider')})
        flash('บันทึกการตั้งค่าแล้ว', 'success')
        return redirect(url_for('ai_bp.admin_settings'))

    keys = (
        'enabled', 'widget_enabled', 'provider', 'groq_model', 'gemini_model',
        'temperature', 'retention_days', 'pii_mask_enabled', 'max_history_turns',
        'chat_audience', 'system_prompt', 'hr_contact',
    )
    settings = {k: get_ai_setting(k, '') for k in keys}
    groq_set = bool(get_ai_setting('groq_api_key') or os.environ.get('GROQ_API_KEY'))
    gem_set = bool(get_ai_setting('gemini_api_key') or os.environ.get('GEMINI_API_KEY'))
    prompts = AISuggestedPrompt.query.order_by(AISuggestedPrompt.sort_order).all()
    return render_template(
        'ai_admin_settings.html',
        settings=settings, groq_set=groq_set, gem_set=gem_set,
        prompts=prompts, default_hr_contact=DEFAULT_HR_CONTACT,
    )


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _title_from_question(q):
    q = (q or '').strip().replace('\n', ' ')
    return (q[:48] + '…') if len(q) > 48 else (q or 'บทสนทนาใหม่')


def _msg_payload(m):
    sources = []
    followups, insights, charts, intents, tools = [], [], [], [], []
    depth = None
    action_id = None
    if m.sources_json:
        try:
            parsed = json.loads(m.sources_json)
            if isinstance(parsed, dict) and 'sources' in parsed:
                sources = parsed.get('sources') or []
                meta = parsed.get('meta') or {}
                followups = meta.get('followups') or []
                insights = meta.get('insights') or []
                charts = meta.get('charts') or []
                intents = meta.get('intents') or []
                tools = meta.get('tools') or []
                depth = meta.get('depth')
                action_id = meta.get('action_id')
            elif isinstance(parsed, list):
                sources = parsed
        except Exception:
            sources = []
    fb = m.feedback.rating if m.feedback else 0
    return {
        'id': m.id,
        'role': m.role,
        'content': m.content,
        'sources': _hydrate_source_links(_sources_cited_by(m.content, sources)),
        'followups': followups,
        'insights': insights,
        'charts': charts,
        'intents': intents,
        'tools': tools,
        'depth': depth,
        'created': m.created_at.isoformat() if m.created_at else None,
        'feedback': fb,
        'provider': m.provider,
        'action': _action_card(action_id),
    }


def _action_card(action_id):
    if not action_id:
        return None
    try:
        from app.ai_actions import card_for_message
        return card_for_message(action_id, current_user.id)
    except Exception:
        current_app.logger.exception('AI action card failed')
        return None


def _sources_cited_by(answer, sources):
    """ซ่อนชิปที่คำตอบไม่ได้ใช้ ข้อความเก่ามีแค่ชื่อแหล่ง ให้ยึดชื่อที่โผล่ในคำตอบ"""
    from app.ai_rag import answer_uses_source
    kept = []
    for s in sources or []:
        if answer_uses_source(answer, s.get('title') or '', s.get('excerpt') or ''):
            kept.append(s)
    return kept


def _merge_sources(db_cites, kb_hits, answer=''):
    from app.ai_rag import answer_uses_source
    out = []
    seen = set()
    excerpts = {}
    for h in kb_hits:
        excerpts.setdefault(h.get('doc_id'), [])
        if h.get('content'):
            excerpts[h.get('doc_id')].append(h['content'][:1200])
    for c in db_cites:
        title = c.get('title') or c.get('source')
        key = ('db', title)
        if key in seen:
            continue
        if answer and not answer_uses_source(answer, title, c.get('excerpt') or ''):
            continue
        seen.add(key)
        kind = 'guide' if c.get('type') == 'guide' else 'db'
        out.append({'kind': kind, 'title': title, 'source': c.get('source')})
    for h in kb_hits:
        key = ('kb', h.get('doc_id'))
        if key in seen:
            continue
        title = h.get('title')
        excerpt = '\n'.join(excerpts.get(h.get('doc_id')) or [])
        if answer and not answer_uses_source(answer, title, excerpt):
            continue
        seen.add(key)
        doc_id = h.get('doc_id')
        page = h.get('page_hint')
        out.append({
            'kind': 'doc',
            'title': title,
            'page': page,
            'classification': h.get('classification'),
            'doc_id': doc_id,
            'url': _kb_source_url(doc_id, page, h.get('file_ext')) if doc_id else '',
        })
    return out[:8]
