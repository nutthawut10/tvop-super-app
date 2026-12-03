"""ตรวจภาษาคำตอบของแชท ไม่ให้ภาษาอื่นหลุดมาแทรกกลางประโยค"""

import re

# ประโยคที่ตั้งใจให้เป็นภาษาอังกฤษ แม้คำตอบทั้งก้อนจะเป็นภาษาไทย
_KEEP_PHRASES = (
    'every day is monday',
    'commercial and administration',
    'hr service center',
    'super app',
    'skill matrix',
    'job description',
)

_FOREIGN_SCRIPT = re.compile(
    r'[\u0400-\u04FF\u0590-\u05FF\u0600-\u06FF\u3040-\u30FF\u3400-\u9FFF\uAC00-\uD7AF\uFF00-\uFFEF]+'
)
_THAI = re.compile(r'[\u0E00-\u0E7F]')
_LATIN = re.compile(r'[A-Za-z]')
# คำอังกฤษที่โมเดลมักแทรกกลางประโยคไทย ไม่รวมชื่อเฉพาะที่เป็นตัวพิมพ์ใหญ่
_EN_GLUE = re.compile(
    r'\b(?:the|a|an|and|or|but|very|really|so|just|wow|beautiful|handsome|cute|smart|tall|'
    r'strong|nice|good|best|highlight|spotlight|vibe|energy|positive|amazing|awesome|'
    r'of|to|for|with|in|on|at|is|are|was|were|be|this|that|it|you|your|he|she|his|her|'
    r'who|most|person|guy|girl|man|woman|answer|looks|because|really)\b',
    re.I,
)
_NAME_LINE = re.compile(
    r'^(?:[A-Z][A-Za-z0-9.&-]{1,24}\s+){0,5}[A-Z][A-Za-z0-9.&-]{1,24}$'
)


def expected_language(question, locale='th'):
    """ภาษาที่คำตอบควรใช้ ตามภาษาของหน้าจอ แล้วตามภาษาของคำถาม"""
    if (locale or '').lower().startswith('en'):
        return 'en'
    thai, latin = _counts(question or '')
    if latin >= 8 and latin > thai * 2:
        return 'en'
    return 'th'


def polish_answer(text, question='', locale='th'):
    lang = expected_language(question, locale)
    cleaned = _polish_body(text or '', lang).strip()
    if len(_THAI.findall(cleaned)) + len(_LATIN.findall(cleaned)) < 8:
        cleaned = _FOREIGN_SCRIPT.sub('', text or '')
        cleaned = re.sub(r'[ \t]{2,}', ' ', cleaned)
        cleaned = re.sub(r'\n{3,}', '\n\n', cleaned).strip()
    return cleaned


def polish_items(items, question='', locale='th'):
    lang = expected_language(question, locale)
    out = []
    for item in items or []:
        line = _polish_body(str(item or ''), lang).strip()
        if not line or _drop_line(line, lang):
            continue
        out.append(line)
    return out


def _counts(text):
    return len(_THAI.findall(text or '')), len(_LATIN.findall(text or ''))


def _protect(text):
    saved = []

    def repl(match):
        saved.append(match.group(0))
        return f'⟦{len(saved) - 1}⟧'

    pattern = re.compile('|'.join(re.escape(p) for p in _KEEP_PHRASES), re.I)
    return pattern.sub(repl, text), saved


def _restore(text, saved):
    for i, phrase in enumerate(saved):
        text = text.replace(f'⟦{i}⟧', phrase)
    return text


def _polish_body(text, lang):
    protected, saved = _protect(text or '')
    protected = _FOREIGN_SCRIPT.sub('', protected)
    lines = []
    for line in protected.split('\n'):
        if lang == 'th':
            line = _EN_GLUE.sub('', line)
        line = re.sub(r'[ \t]{2,}', ' ', line).strip()
        line = re.sub(r'==\s*==', '', line)
        line = re.sub(r'\s+([,.:;!?])', r'\1', line)
        if _drop_line(line, lang):
            continue
        lines.append(line)
    body = _restore('\n'.join(lines), saved)
    return re.sub(r'\n{3,}', '\n\n', body)


def _drop_line(line, lang):
    plain = re.sub(r'[|*#>`=\-\[\]⟦⟧0-9]+', ' ', line or '')
    plain = re.sub(r'\s+', ' ', plain).strip()
    if not plain or _NAME_LINE.match(plain):
        return False
    if re.fullmatch(r'[:\-| ]+', line or ''):
        return False
    thai, latin = _counts(plain)
    if lang == 'th':
        return thai == 0 and latin >= 12
    return latin == 0 and thai >= 12
