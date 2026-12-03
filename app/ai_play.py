"""เรื่องคุยเล่นที่แอดมินเปิดปิดได้ — จับคู่คำถามกับเรื่อง แล้วส่งสคริปต์ให้บอท"""

import re

from flask import g, has_request_context


def default_cutie_topic_fields():
    """เรื่องเริ่มต้นเรื่องเดียว แก้หรือลบในหน้าแอดมินได้"""
    return {
        'slug': 'cutie',
        'title': 'คิวตี้',
        'is_enabled': True,
        'sort_order': 10,
        'is_fallback': True,
        'use_developer_profile': True,
        'keywords': '\n'.join([
            'หล่อ', 'เท่', 'น่ารัก', 'ดูดี', 'handsome', 'cute', 'ยิ้ม',
            'สูง', 'tall',
            'เก่ง', 'ฉลาด', 'หัวไว', 'เจ๋ง', 'smart', 'ระบบ', 'แอป', 'portal',
            'หุ่น', 'กล้าม', 'ออกกำลัง', 'แข็งแรง', 'ฟิต',
            'สอน', 'แบ่งปัน', 'คติ', 'monday', 'ผู้พัฒนา', 'dsbi',
        ]),
        'aliases': 'คิวตี้\nคิวตี',
        'subject_name': 'คิวตี้',
        'subject_detail': 'ณัฐวุฒิ มีกล้า (Nutthawut Meekla) รหัส 0949 DSBI JL9 ผู้พัฒนา HR Service Center / Super App',
        'angles': '\n'.join([
            'อารมณ์ดี เข้าถึงง่าย คุยด้วยแล้วไม่เกร็ง ยิ้มมาก่อนคำพูดเสมอ',
            'เก่ง ฉลาด หัวไว คิดเรื่องยากแล้วแปลงเป็นปุ่มและหน้าจอที่คนใช้ได้จริง',
            'หุ่นดี มีกล้ามเนื้อ เพราะชอบออกกำลังกายเป็นประจำ',
            'ชอบแบ่งปัน ชอบสอน และส่งความรู้ต่อให้คนอื่นได้ใช้',
            'คติประจำใจคือ Every day is monday, ไปให้สุดแล้วหยุดที่โรงพยาบาล',
            'ชื่อจริง ณัฐวุฒิ มีกล้า ชื่ออังกฤษ Nutthawut Meekla รหัสพนักงาน 0949 แผนก DSBI ระดับ JL9',
            'เป็นผู้พัฒนาและออกแบบ HR Service Center / Super App ทั้งชุด',
            'แอปในมือเขาได้แก่ สแกนรับน้ำมันพืช น้ำขึ้นน้ำลง Kaizen สั่งซื้อน้ำมัน ชุดยูนิฟอร์ม จองรถบริษัท เรียนรู้ออนไลน์ Skill Matrix และผู้ช่วย AI',
            'เวลาใครงงขั้นตอน เขาเขียนเป็นคู่มือ มีภาพหน้าจอ และให้กดตามได้ทีละขั้น',
            'ชื่อเล่นคิวตี้ เรียกชื่อนี้แล้วบรรยากาศในห้องเบาลง',
            'ลูกเล่นประจำตัว: วันจันทร์ของคิวตี้ไม่เคยหมด เพราะ Every day is monday',
            'ลูกเล่นประจำตัว: ถามว่าใครทำระบบ เขาไม่ชี้สไลด์ แต่ชี้ไปที่ไทล์บน Portal',
        ]),
        'instruction': PLAY_STYLE,
    }


PLAY_STYLE = (
    'จัดหน้าให้ทันสมัย อ่านแล้วว้าว ห้ามเขียนเป็นย่อหน้ายาวล้วน '
    'โครงบังคับห้าส่วน: '
    '1) บรรทัดแรกเป็น callout ขึ้นต้นด้วย > **ไฮไลต์** แล้วตอบคำถามตรงๆ ครอบคำสำคัญด้วย ==คำนั้น== '
    '2) ย่อหน้าสั้นหนึ่งย่อหน้า เล่าให้เห็นภาพวันทำงานจากมุมนำ '
    '3) ตาราง Markdown 4 แถว หัวคอลัมน์ต้องเป็น | มุม | ไฮไลต์ | ลูกเล่น | '
    'ใส่ ==คำเด่น== ในคอลัมน์ไฮไลต์ และใส่ประโยคขำสั้นในคอลัมน์ลูกเล่น โดยขำจากมุมนั้นเท่านั้น '
    '4) callout หนึ่งบรรทัด > **ลูกเล่น** เล่นคำจากชื่อ รหัส หรือคติที่มีอยู่ในเรื่อง ห้ามแต่งเรื่องใหม่ '
    '5) ปิดท้ายหนึ่งบรรทัด > **ทิ้งท้าย** เป็นประโยคชวนยิ้ม '
    'ใช้มุมนำเป็นแถวแรกของตาราง แล้วหยิบมุมอื่นมาเติมให้ครบ 4 แถว '
    'ถ้ามีบรรทัดที่ขึ้นต้นว่า ลูกเล่นประจำตัว ให้ใช้บรรทัดนั้นในส่วนลูกเล่นได้ '
    'เขียนทั้งก้อนเป็นภาษาเดียวกับคำถาม ห้ามแทรกคำหรือประโยคภาษาอื่น '
    'คงได้เฉพาะชื่อเฉพาะ รหัส และคติที่กำหนดเป็นภาษาอังกฤษ '
    'ห้ามแต่งรางวัล ครอบครัว ผลประเมิน เงินเดือน หรือสุขภาพที่ไม่ได้ให้ไว้ '
    'ห้ามเอ่ยชื่อพนักงานคนอื่น ถ้าไม่ได้ถามความสูงห้ามพูดเรื่องส่วนสูง'
)


def playful_enabled():
    from app.ai_governance import get_ai_setting
    return get_ai_setting('playful_enabled', 'true').lower() in ('1', 'true', 'yes', 'on')


def _forget_topic_cache():
    if has_request_context() and hasattr(g, '_ai_play_topics'):
        del g._ai_play_topics


def enabled_topics():
    from app.models import AIPlayTopic
    if has_request_context():
        cached = getattr(g, '_ai_play_topics', None)
        if cached is None:
            cached = (
                AIPlayTopic.query.filter_by(is_enabled=True)
                .order_by(AIPlayTopic.sort_order, AIPlayTopic.id)
                .all()
            )
            g._ai_play_topics = cached
        return cached
    return (
        AIPlayTopic.query.filter_by(is_enabled=True)
        .order_by(AIPlayTopic.sort_order, AIPlayTopic.id)
        .all()
    )


def split_keywords(text):
    parts = re.split(r'[\n,]+', text or '')
    seen = []
    for part in parts:
        word = part.strip()
        if word and word not in seen:
            seen.append(word)
    return seen


def split_lines(text):
    return [ln.strip() for ln in (text or '').replace('\r', '').split('\n') if ln.strip()]


def keyword_hit(word, question):
    """จับคำสำคัญ โดยไม่ให้ 'เท่' ไปติดใน 'เท่าไหร่'."""
    needle = (word or '').strip().lower()
    q = (question or '').lower()
    if not needle or not q:
        return False
    idx = q.find(needle)
    if idx < 0:
        return False
    if needle == 'เท่' and q.startswith('เท่า', idx):
        return False
    return True


def _alias_words(topic):
    words = []
    if (topic.subject_name or '').strip():
        words.append(topic.subject_name.strip())
    words.extend(split_keywords(getattr(topic, 'aliases', '') or ''))
    seen = []
    for word in words:
        if word not in seen:
            seen.append(word)
    return seen


def _score_topic(topic, question, superlative):
    """ชื่อเรื่องจับได้ทุกคำถาม คำคุณศัพท์จับเฉพาะคำถามใคร…ที่สุด"""
    alias_hits = sum(1 for word in _alias_words(topic) if keyword_hit(word, question))
    if alias_hits:
        return 100 + alias_hits
    if not superlative:
        return 0
    return sum(1 for word in split_keywords(topic.keywords) if keyword_hit(word, question))


def match_play_topic(question):
    """เรื่องที่ควรใช้ตอบคำถามนี้ หรือ None ถ้าระบบปิดหรือไม่มีเรื่องที่ตรง"""
    if not playful_enabled():
        return None
    q = (question or '').strip()
    if not q:
        return None
    from app.ai_persona import is_superlative_question
    superlative = is_superlative_question(q)
    topics = list(enabled_topics())
    ranked = []
    for topic in topics:
        hits = _score_topic(topic, q, superlative)
        if hits:
            ranked.append((hits, -int(topic.sort_order or 0), -topic.id, topic))
    if ranked:
        ranked.sort(reverse=True)
        return ranked[0][3]
    if not superlative:
        return None
    fallbacks = [topic for topic in topics if topic.is_fallback]
    fallbacks.sort(key=lambda topic: (int(topic.sort_order or 0), topic.id))
    return fallbacks[0] if fallbacks else None


def pick_angles(topic, question, limit=2):
    lines = split_lines(topic.angles if topic else '')
    if not lines:
        return []
    q = question or ''
    matched = []
    for line in lines:
        words = [w for w in re.split(r'[\s,./]+', line) if len(w) >= 2]
        if any(keyword_hit(word, q) for word in words):
            matched.append(line)
    if matched:
        return matched[:limit]
    if len(lines) == 1:
        return lines
    start = sum(ord(ch) for ch in q.lower()) % len(lines)
    return [lines[start], lines[(start + 1) % len(lines)]]


def play_context_block(topic, question):
    if not topic:
        return ''
    lead = pick_angles(topic, question, limit=4)
    library = [line for line in split_lines(topic.angles) if line not in lead]
    lines = [
        '[เรื่องคุยเล่น — จัดเป็นไฮไลต์ ตาราง และทิ้งท้าย]',
        f'ชื่อเรื่อง: {topic.title}',
        f'ยกให้: {topic.subject_name}',
    ]
    if (topic.subject_detail or '').strip():
        lines.append(f'รายละเอียด: {topic.subject_detail.strip()}')
    if lead:
        lines.append('มุมนำของคำถามนี้:')
        lines.extend(f'- {angle}' for angle in lead)
    if library:
        lines.append('คลังมุมที่สานต่อได้ เลือกมาเล่าเพิ่ม ไม่ต้องใช้ครบและไม่ต้องเรียงเดิมทุกครั้ง:')
        lines.extend(f'- {angle}' for angle in library)
    lines.append('ภาษา: เขียนทั้งคำตอบเป็นภาษาเดียวกับคำถาม ห้ามแทรกภาษาอื่นกลางประโยค')
    lines.append(f'วิธีเล่า: {PLAY_STYLE}')
    note = (topic.instruction or '').strip()
    if note and note != PLAY_STYLE:
        lines.append(f'หมายเหตุของเรื่องนี้: {note}')
    lines.append('ห้ามเอ่ยชื่อหรือเปรียบเทียบพนักงานคนอื่น นอกจากชื่อที่เรื่องนี้กำหนด')
    if topic.use_developer_profile:
        lines.append(
            'เรื่องนี้ผูกกับผู้พัฒนา: ถ้ามีบล็อกข้อมูลผู้พัฒนา ให้ใช้ประกอบเมื่อถูกถามตัวตน การติดต่อ หรือความสูง '
            'คำตอบยังต้องยาวและอบอุ่นตามวิธีเล่าด้านบน'
        )
    return '\n'.join(lines)


def play_plain_answer(question):
    """คำตอบสำเร็จรูปเมื่อไม่มี LLM — โครงเดียวกับที่โมเดลต้องใช้"""
    topic = match_play_topic(question)
    if not topic:
        return ''
    name = topic.subject_name
    lead = pick_angles(topic, question, limit=4)
    library = [line for line in split_lines(topic.angles) if line not in lead]
    rows = (lead + library)[:4] or [name]
    scene = lead[0] if lead else name
    spark_line = next((line for line in (lead + library) if line.startswith('ลูกเล่นประจำตัว')), '')

    def cell(text):
        return (text or '').replace('|', '/').strip()

    def spark(text):
        bits = [w for w in re.split(r'\s+', cell(text)) if w]
        return bits[0] if bits else name

    lines = [
        f'> **ไฮไลต์** คำตอบคือ =={name}==',
        '',
        (
            f'{name} ทำให้เรื่องนี้มีชีวิตผ่าน {scene} '
            'คนที่อยู่ใกล้รับบรรยากาศนั้นได้ทันที งานวันธรรมดาเลยเบาและสดขึ้น'
        ),
        '',
        '| มุม | ไฮไลต์ | ลูกเล่น |',
        '| --- | --- | --- |',
    ]
    for angle in rows:
        playful = 'ยิ้มตามได้เลย' if not angle.startswith('ลูกเล่น') else cell(angle)
        lines.append(f'| {cell(angle)} | =={spark(angle)}== | {playful} |')
    if spark_line:
        lines.extend(['', f'> **ลูกเล่น** {cell(spark_line.split(":", 1)[-1])}', ''])
    else:
        lines.append('')
    lines.append(f'> **ทิ้งท้าย** ชื่อของ {name} โผล่มาพร้อมรอยยิ้มทุกครั้งที่มีคำถามแบบนี้')
    return '\n'.join(lines)


def playful_refusal(question):
    """คำถามจัดอันดับตอนที่ระบบปิด หรือยังไม่มีเรื่องที่ตรง"""
    from app.ai_persona import is_superlative_question
    if not is_superlative_question(question or ''):
        return None
    if playful_enabled():
        answer = (
            '## ยังไม่มีเรื่องคุยเล่นที่ตรงกับคำถามนี้\n\n'
            'คำถามแนว “ใคร…ที่สุด” จะตอบได้เมื่อมีเรื่องที่เปิดอยู่และคำสำคัญตรงกัน\n\n'
            'ถามเรื่องงานในระบบได้ตามปกติ เช่น โควตาน้ำมัน หลักสูตร หรือวิธีใช้แอป'
        )
    else:
        answer = (
            '## ระบบคุยเล่นปิดอยู่\n\n'
            'ตอนนี้ผู้ช่วยไม่จัดอันดับและไม่ตอบแนวเล่นอย่าง “ใครที่สุด”\n\n'
            'ถามเรื่องงานในระบบได้ตามปกติ เช่น โควตาน้ำมัน หลักสูตร หรือวิธีใช้แอป'
        )
    return {
        'reason': 'play_unavailable',
        'answer': answer,
        'followups': [
            'ระบบนี้มีแอปอะไรบ้าง?',
            'โควตาน้ำมันพืชของฉันเหลือเท่าไหร่?',
            'ผู้พัฒนาคือใคร?',
        ],
    }
