"""Free LLM providers: Groq (primary), Gemini (fallback), extractive local fallback."""

import os
import re
import time

import requests

from app.ai_governance import get_ai_setting


GROQ_URL = 'https://api.groq.com/openai/v1/chat/completions'
GEMINI_URL_TMPL = 'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent'

# Current free-tier friendly defaults (older llama/gemini IDs may be retired)
DEFAULT_GROQ_MODEL = 'qwen/qwen3.8-27b'
DEFAULT_GEMINI_MODEL = 'gemini-3.6-flash'
GROQ_FALLBACK_MODELS = (
    'qwen/qwen3.8-27b',
    'qwen/qwen3.6-27b',
    'openai/gpt-oss-20b',
    'groq/compound-mini',
)
GEMINI_FALLBACK_MODELS = (
    'gemini-3.6-flash',
    'gemini-flash-latest',
    'gemini-2.5-flash',
)


THINK_RE = re.compile(r'<think>[\s\S]*?(?:</think>|$)', re.I)


def _clean_answer(text):
    """โมเดล reasoning (เช่น qwen) อาจแทรก <think>…</think> — ตัดออกก่อนแสดงผล"""
    if not text:
        return text
    return THINK_RE.sub('', text).strip()


def _setting_or_env(setting_key, env_key, default=''):
    val = (get_ai_setting(setting_key, '') or '').strip()
    if val:
        return val
    return (os.environ.get(env_key) or default).strip()


def groq_api_key():
    return _setting_or_env('groq_api_key', 'GROQ_API_KEY')


def gemini_api_key():
    return _setting_or_env('gemini_api_key', 'GEMINI_API_KEY')


def configured_provider():
    return (get_ai_setting('provider', 'auto') or 'auto').strip().lower()


def groq_model():
    return get_ai_setting('groq_model', DEFAULT_GROQ_MODEL) or DEFAULT_GROQ_MODEL


def gemini_model():
    return get_ai_setting('gemini_model', DEFAULT_GEMINI_MODEL) or DEFAULT_GEMINI_MODEL


def temperature():
    try:
        return float(get_ai_setting('temperature', '0.3') or 0.3)
    except ValueError:
        return 0.3


def provider_status():
    return {
        'provider': configured_provider(),
        'groq_ready': bool(groq_api_key()),
        'gemini_ready': bool(gemini_api_key()),
        'groq_model': groq_model(),
        'gemini_model': gemini_model(),
        'fallback': 'extractive' if not (groq_api_key() or gemini_api_key()) else None,
    }


def resolve_provider():
    mode = configured_provider()
    if mode == 'groq' and groq_api_key():
        return 'groq'
    if mode == 'gemini' and gemini_api_key():
        return 'gemini'
    if groq_api_key():
        return 'groq'
    if gemini_api_key():
        return 'gemini'
    return 'extractive'


def chat_complete(messages, system_prompt=None, extra_context=None, temperature_override=None):
    """
    messages: list of {role, content}
    Returns dict: text, provider, model, prompt_tokens, completion_tokens, latency_ms, error
    """
    payload_messages = []
    sys = system_prompt or get_ai_setting('system_prompt', '')
    if extra_context:
        sys = (sys or '') + '\n\n--- ข้อมูลอ้างอิง ---\n' + extra_context
    if sys:
        payload_messages.append({'role': 'system', 'content': sys})
    payload_messages.extend(messages)

    provider = resolve_provider()
    started = time.time()
    last_error = None

    if provider == 'groq':
        result = _call_groq(payload_messages, temperature_override)
    elif provider == 'gemini':
        result = _call_gemini(payload_messages, temperature_override)
    else:
        result = _extractive_answer(payload_messages, reason='missing_key')

    errors = []
    if result.get('error'):
        errors.append(f'{provider}/{result.get("model")}: {result["error"]}')
    if result.get('error') and provider == 'groq' and gemini_api_key():
        result = _call_gemini(payload_messages, temperature_override)
        if result.get('error'):
            errors.append(f'gemini/{result.get("model")}: {result["error"]}')
    elif result.get('error') and provider == 'gemini' and groq_api_key():
        result = _call_groq(payload_messages, temperature_override)
        if result.get('error'):
            errors.append(f'groq/{result.get("model")}: {result["error"]}')
    if errors:
        _log_llm_errors(errors, fell_back=bool(result.get('error')))
    if (result.get('error') or not (result.get('text') or '').strip()) and provider != 'extractive':
        result = _extractive_answer(payload_messages, reason='api_error', error=' | '.join(errors)[:200])
        result['note'] = 'ใช้คำตอบจากเอกสารโดยตรง เนื่องจาก LLM ตอบไม่สำเร็จ'

    result['latency_ms'] = int((time.time() - started) * 1000)
    return result


def _log_llm_errors(errors, fell_back=False):
    """บันทึกสาเหตุที่ LLM ล้มเหลวลง log ของแอป (เดิมเงียบ ทำให้วินิจฉัยไม่ได้)"""
    try:
        from flask import current_app
        msg = 'AI LLM error%s: %s' % (' (all providers failed → extractive)' if fell_back else ' (fallback ok)', ' | '.join(errors))
        if fell_back:
            current_app.logger.error(msg)
        else:
            current_app.logger.warning(msg)
    except Exception:
        print('[AI LLM]', errors)


# timeout ต่อคำขอ — ถ้าผู้ให้บริการค้าง ผู้ใช้ไม่ควรรอเกิน ~40 วิ ก่อน fallback
LLM_TIMEOUT = 40


def _resolved_temperature(override):
    if override is None:
        return temperature()
    try:
        value = float(override)
    except (TypeError, ValueError):
        return temperature()
    return min(max(value, 0.0), 1.2)


def _call_groq(messages, temperature_override=None):
    key = groq_api_key()
    models = []
    primary = groq_model()
    if primary:
        models.append(primary)
    for m in GROQ_FALLBACK_MODELS:
        if m not in models:
            models.append(m)

    last = {
        'text': '', 'provider': 'groq', 'model': primary, 'error': 'ไม่พบโมเดลที่ใช้งานได้',
        'prompt_tokens': 0, 'completion_tokens': 0,
    }
    for model in models:
        last = _call_groq_once(messages, key, model, temperature_override=temperature_override)
        if not last.get('error') and (last.get('text') or '').strip():
            return last
        # Groq free tier จำกัด output tokens/นาที (OTPM) — ถ้า max_tokens เกินลิมิต ให้ลดแล้วยิงซ้ำโมเดลเดิม
        smaller = _otpm_retry_budget(last.get('error'))
        if smaller:
            last = _call_groq_once(messages, key, model, max_tokens=smaller, temperature_override=temperature_override)
            if not last.get('error') and (last.get('text') or '').strip():
                return last
        if not _should_try_next_model(last.get('error')):
            return last
    return last


_OTPM_LIMIT_RE = re.compile(r'\bLimit\s+(\d+)', re.I)


def _otpm_retry_budget(error):
    """คืน max_tokens ใหม่ถ้า error คือ 'Request too large ... output tokens per minute' มิฉะนั้น None"""
    err = error or ''
    if 'output tokens' not in err.lower() and 'reduce max_tokens' not in err.lower():
        return None
    m = _OTPM_LIMIT_RE.search(err)
    limit = int(m.group(1)) if m else 1000
    budget = max(min(limit - 64, GROQ_MAX_TOKENS - 1), 400)
    return budget


def _should_try_next_model(error):
    """ลองโมเดลสำรองเฉพาะกรณีโมเดลนั้นใช้ไม่ได้/ตอบว่าง — ถ้าเป็น timeout/เครือข่าย/คีย์/โควตา ให้หยุดทันที
    (เดิมวนครบทุกโมเดลแม้ network ล่ม → รอ 60 วิ × จำนวนโมเดล)"""
    err = (error or '').lower()
    if not err:
        return False
    retry_markers = (
        'does not exist', 'not found', 'decommissioned', 'no longer available',
        'not supported', 'โมเดลตอบว่าง', 'model_not_found', 'invalid model',
    )
    return any(m in err for m in retry_markers)


GROQ_MAX_TOKENS = 1800


def _call_groq_once(messages, key, model, max_tokens=GROQ_MAX_TOKENS, temperature_override=None):
    try:
        resp = requests.post(
            GROQ_URL,
            headers={
                'Authorization': f'Bearer {key}',
                'Content-Type': 'application/json',
            },
            json={
                'model': model,
                'messages': messages,
                'temperature': _resolved_temperature(temperature_override),
                'max_tokens': max_tokens,
            },
            timeout=LLM_TIMEOUT,
        )
        data = resp.json() if resp.content else {}
        if resp.status_code >= 400:
            err = data.get('error', {}).get('message') or resp.text[:300]
            return {'text': '', 'provider': 'groq', 'model': model, 'error': err,
                    'prompt_tokens': 0, 'completion_tokens': 0}
        choice = (data.get('choices') or [{}])[0]
        message = choice.get('message') or {}
        # ห้ามใช้ message['reasoning'] เป็นคำตอบ — เป็น chain-of-thought ภายใน
        text = _clean_answer(message.get('content') or '')
        usage = data.get('usage') or {}
        return {
            'text': text,
            'provider': 'groq',
            'model': model,
            'error': None if text else 'โมเดลตอบว่าง',
            'prompt_tokens': usage.get('prompt_tokens') or 0,
            'completion_tokens': usage.get('completion_tokens') or 0,
        }
    except Exception as exc:
        return {'text': '', 'provider': 'groq', 'model': model, 'error': str(exc),
                'prompt_tokens': 0, 'completion_tokens': 0}


def _call_gemini(messages, temperature_override=None):
    key = gemini_api_key()
    models = []
    primary = gemini_model()
    if primary:
        models.append(primary)
    for m in GEMINI_FALLBACK_MODELS:
        if m not in models:
            models.append(m)

    last = {
        'text': '', 'provider': 'gemini', 'model': primary, 'error': 'ไม่พบโมเดลที่ใช้งานได้',
        'prompt_tokens': 0, 'completion_tokens': 0,
    }
    for model in models:
        last = _call_gemini_once(messages, key, model, temperature_override=temperature_override)
        if not last.get('error') and (last.get('text') or '').strip():
            return last
        if not _should_try_next_model(last.get('error')):
            return last
    return last


def gemini_ocr_images(image_jpegs, prompt=None):
    """ถอดข้อความจากภาพด้วย Gemini Vision — ไม่ใช้ Tesseract"""
    key = gemini_api_key()
    if not key:
        return {'text': '', 'error': 'ยังไม่ได้ตั้งค่า Gemini API key', 'model': ''}
    if not image_jpegs:
        return {'text': '', 'error': 'ไม่มีภาพ', 'model': ''}
    prompt = prompt or (
        'ถอดข้อความทั้งหมดในภาพเอกสารเป็นภาษาไทยและอังกฤษตามต้นฉบับ '
        'คงลำดับย่อหน้า หัวข้อ และหมายเลขข้อ ให้ครบทุกบรรทัดที่อ่านได้ '
        'อย่าสรุป อย่าแปล อย่าใส่คำอธิบายเพิ่ม'
    )
    import base64
    parts = [{'text': prompt}]
    for raw in image_jpegs:
        if not raw:
            continue
        parts.append({
            'inline_data': {
                'mime_type': 'image/jpeg',
                'data': base64.b64encode(raw).decode('ascii'),
            }
        })
    models = []
    primary = gemini_model()
    if primary:
        models.append(primary)
    for m in GEMINI_FALLBACK_MODELS:
        if m not in models:
            models.append(m)
    last = {'text': '', 'error': 'ไม่พบโมเดลที่ใช้งานได้', 'model': primary or ''}
    body = {
        'contents': [{'role': 'user', 'parts': parts}],
        'generationConfig': {'temperature': 0.1, 'maxOutputTokens': 8192},
    }
    for model in models:
        url = GEMINI_URL_TMPL.format(model=model) + f'?key={key}'
        for attempt in range(3):
            try:
                resp = requests.post(url, json=body, timeout=90)
                data = resp.json() if resp.content else {}
                if resp.status_code >= 400:
                    err = (data.get('error') or {}).get('message') or resp.text[:300]
                    last = {'text': '', 'error': err, 'model': model}
                    busy = resp.status_code == 429 or 'high demand' in (err or '').lower() or 'resource exhausted' in (err or '').lower()
                    if busy and attempt < 2:
                        time.sleep(8 * (attempt + 1))
                        continue
                    if not _should_try_next_model(err):
                        return last
                    break
                cands = data.get('candidates') or []
                gem_parts = (((cands[0] if cands else {}).get('content') or {}).get('parts') or [])
                text = ''.join(p.get('text') or '' for p in gem_parts).strip()
                if text:
                    return {'text': _clean_answer(text), 'error': None, 'model': model}
                last = {'text': '', 'error': 'โมเดลตอบว่าง', 'model': model}
                break
            except Exception as exc:
                last = {'text': '', 'error': str(exc), 'model': model}
                if attempt < 2:
                    time.sleep(5)
                    continue
                break
    return last


def _call_gemini_once(messages, key, model, temperature_override=None):
    contents = []
    system_text = ''
    for m in messages:
        role = m.get('role')
        if role == 'system':
            system_text += (m.get('content') or '') + '\n'
            continue
        gem_role = 'user' if role == 'user' else 'model'
        contents.append({'role': gem_role, 'parts': [{'text': m.get('content') or ''}]})
    body = {'contents': contents, 'generationConfig': {
        'temperature': _resolved_temperature(temperature_override),
        'maxOutputTokens': 1800,
    }}
    if system_text.strip():
        body['systemInstruction'] = {'parts': [{'text': system_text.strip()}]}
    try:
        url = GEMINI_URL_TMPL.format(model=model) + f'?key={key}'
        resp = requests.post(url, json=body, timeout=LLM_TIMEOUT)
        data = resp.json() if resp.content else {}
        if resp.status_code >= 400:
            err = (data.get('error') or {}).get('message') or resp.text[:300]
            return {'text': '', 'provider': 'gemini', 'model': model, 'error': err,
                    'prompt_tokens': 0, 'completion_tokens': 0}
        cands = data.get('candidates') or []
        parts = (((cands[0] if cands else {}).get('content') or {}).get('parts') or [])
        text = ''.join(p.get('text') or '' for p in parts).strip()
        usage = data.get('usageMetadata') or {}
        return {
            'text': text,
            'provider': 'gemini',
            'model': model,
            'error': None if text else 'โมเดลตอบว่าง',
            'prompt_tokens': usage.get('promptTokenCount') or 0,
            'completion_tokens': usage.get('candidatesTokenCount') or 0,
        }
    except Exception as exc:
        return {'text': '', 'provider': 'gemini', 'model': model, 'error': str(exc),
                'prompt_tokens': 0, 'completion_tokens': 0}


def _extractive_answer(messages, reason='missing_key', error=None):
    """No-API / failed-API fallback: stitch context already in the system message."""
    context = ''
    for m in messages:
        if m.get('role') == 'system':
            context += m.get('content') or ''
    snippets = []
    # บล็อก meta ไม่ใช่คำตอบ — ข้าม; ถ้ามีข้อมูลเครื่องมือเฉพาะแอป ให้ตัดคู่มือยาวๆ ออกเพื่อไม่ให้ทับตัวเลขจริง
    meta_prefixes = ('[เวลาปัจจุบัน', '[ผู้ใช้ปัจจุบัน', '[ระดับคำตอบ', '[ความจำ', '[คำสั่งพิเศษ')
    skip_if_data = ('[คู่มือ Super App', '[คู่มือระบบ', '[คู่มือ Admin')
    if '--- ข้อมูลอ้างอิง ---' in context:
        body = context.split('--- ข้อมูลอ้างอิง ---', 1)[-1].strip()
        blocks = [b.strip() for b in body.split('\n\n') if b.strip() and not b.strip().startswith(meta_prefixes)]
        has_live = any(b.startswith('[เครื่องมือ:') or b.startswith('[ภาพรวมสถานะ') for b in blocks)
        for block in blocks:
            if has_live and block.startswith(skip_if_data):
                continue
            snippets.append(block[:900])
            if len(snippets) >= 3:
                break

    if reason == 'api_error':
        header = 'ตอนนี้เชื่อมต่อ LLM ไม่สำเร็จ จึงสรุปจากข้อมูลในระบบแทน:\n\n'
    else:
        header = (
            'ยังไม่ได้ตั้งค่า LLM (Groq/Gemini) — สรุปจากข้อมูลในระบบที่มีอยู่:\n\n'
        )

    if snippets:
        joined = '\n\n'.join(f'• {s}' for s in snippets)
        text = header + joined
        if reason == 'missing_key':
            text += '\n\nผู้ดูแลระบบสามารถใส่ Groq API Key ฟรีได้ที่หน้าตั้งค่า AI Chat'
    else:
        text = (
            header
            + 'ยังไม่มีข้อมูลที่ตรงกับคำถามใน knowledge base\n\n'
            'กรุณาถามเกี่ยวกับโควตาน้ำมัน จองรถ คอร์สเรียน คำสั่งซื้อ หรืออัปโหลดเอกสารในหน้า Admin'
        )
    return {
        'text': text,
        'provider': 'extractive',
        'model': 'local-rag',
        'error': None,
        'prompt_tokens': 0,
        'completion_tokens': 0,
    }
