# -*- coding: utf-8 -*-
"""
Seed BJC Micro-Learning:
  1) Learning Paths ตาม Six Key (+ หมวดเสริม)
  2) Pre-Test / Post-Test อัตโนมัติจากชื่อ + คำอธิบายหลักสูตร (5–8 ข้อ)

Usage:
  python seed_bjc_paths_quizzes.py
  python seed_bjc_paths_quizzes.py --force-quizzes   # regenerate existing quizzes
  python seed_bjc_paths_quizzes.py --paths-only
  python seed_bjc_paths_quizzes.py --quizzes-only
"""
from __future__ import annotations

import argparse
import hashlib
import os
import random
import re
import sys

from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

SIX_KEY_PATHS = [
    {
        'title': 'Six Key: ด้านการสื่อสาร (Communication)',
        'category': 'ด้านการสื่อสาร',
        'definition_title_contains': 'Communication Competency',
        'icon': 'fas fa-comments',
        'color': '#8b5cf6',
        'description': (
            'เส้นทางการพัฒนาความสามารถด้านการสื่อสารตามกรอบ Six Key — '
            'ฝึกการพูด ฟัง เจรจา Coaching และการสื่อสารในองค์กร'
        ),
    },
    {
        'title': 'Six Key: ด้านการวางแผนและการบริหารจัดการ (Planning)',
        'category': 'ด้านการวางแผนและการบริหารจัดการ',
        'definition_title_contains': 'Planning and Administration',
        'icon': 'fas fa-tasks',
        'color': '#f59e0b',
        'description': (
            'เส้นทางการวางแผน บริหารเวลา ตั้งเป้าหมาย และบริหารจัดการงาน '
            'ตามกรอบ Planning and Administration Competency'
        ),
    },
    {
        'title': 'Six Key: ด้านการทำงานเป็นทีม (Teamwork)',
        'category': 'ด้านการทำงานเป็นทีม',
        'definition_title_contains': 'Teamwork Competency',
        'icon': 'fas fa-users',
        'color': '#10b981',
        'description': (
            'เส้นทางการทำงานเป็นทีม ความร่วมมือ ภาวะผู้นำทีม '
            'และการสร้างความไว้วางใจตามกรอบ Teamwork Competency'
        ),
    },
    {
        'title': 'Six Key: ด้านกลยุทธ์ (Strategic Action)',
        'category': 'ด้านกลยุทธ์',
        'definition_title_contains': 'Strategic Action',
        'icon': 'fas fa-chess',
        'color': '#ef4444',
        'description': (
            'เส้นทางการคิดเชิงกลยุทธ์ การวางแผนธุรกิจ และภาวะผู้นำเชิงกลยุทธ์ '
            'ตามกรอบ Strategic Action Competency'
        ),
    },
    {
        'title': 'Six Key: ด้านการรับรู้เรื่องระหว่างประเทศ (Global Awareness)',
        'category': 'ด้านการรับรู้เรื่องระหว่างประเทศ',
        'definition_title_contains': 'Global Awareness',
        'icon': 'fas fa-globe-asia',
        'color': '#06b6d4',
        'description': (
            'เส้นทางความเข้าใจบริบทระหว่างประเทศ วัฒนธรรม และกระแสโลกาภิวัตน์ '
            'ตามกรอบ Global Awareness Competency'
        ),
    },
    {
        'title': 'Six Key: ด้านการบริหารจัดการตนเอง (Self-Management)',
        'category': 'ด้านการบริหารจัดการตนเอง',
        'definition_title_contains': 'Self-Management',
        'icon': 'fas fa-user-check',
        'color': '#ec4899',
        'description': (
            'เส้นทางการบริหารตนเอง Growth Mindset ความฉลาดทางอารมณ์ '
            'และการพัฒนาตัวเองตามกรอบ Self-Management Competency'
        ),
    },
]

EXTRA_PATHS = [
    {
        'title': 'ปฐมนิเทศพนักงานใหม่ BJC Glass',
        'category': 'ปฐมนิเทศพนักงานใหม่',
        'definition_title_contains': None,
        'icon': 'fas fa-user-plus',
        'color': '#0ea5e9',
        'description': 'เส้นทางปฐมนิเทศสำหรับพนักงานใหม่ TGI / TMG',
    },
    {
        'title': 'นิยาม Six Key Managerial Competencies',
        'category': 'นิยามของ Six Key',
        'definition_title_contains': None,
        'icon': 'fas fa-key',
        'color': '#6366f1',
        'description': 'เรียนรู้คำนิยามทั้ง 6 ด้านของ Six Key ก่อนเข้าสู่เส้นทางพัฒนาแต่ละด้าน',
    },
    {
        'title': 'การพัฒนาอย่างยั่งยืน (Sustainable Development)',
        'category': 'การพัฒนาอย่างยั่งยืน (Sustainable Development)',
        'definition_title_contains': None,
        'icon': 'fas fa-leaf',
        'color': '#22c55e',
        'description': 'เส้นทางความยั่งยืน SDGs และแนวคิดเพื่อองค์กรและสังคม',
    },
    {
        'title': 'เทคโนโลยีและการจัดการข้อมูล',
        'category': 'เทคโนโลยีและการจัดการข้อมูล',
        'definition_title_contains': None,
        'icon': 'fas fa-database',
        'color': '#3b82f6',
        'description': 'เส้นทางทักษะดิจิทัล ข้อมูล และการประยุกต์ใช้เทคโนโลยีในงาน',
    },
    {
        'title': 'หลักสูตรอื่นๆ (เสริมทักษะ)',
        'category': 'หลักสูตรอื่นๆ',
        'definition_title_contains': None,
        'icon': 'fas fa-graduation-cap',
        'color': '#64748b',
        'description': (
            'เส้นทางหลักสูตรเสริม เช่น ความปลอดภัย ภาษา SAP '
            'ทักษะอนาคต และเกษียณสุข'
        ),
    },
]

# Category-specific application options (for quiz distractors / correct answers)
CATEGORY_APPLY = {
    'ด้านการสื่อสาร': 'สื่อสารกับทีมและผู้เกี่ยวข้องให้เข้าใจตรงกัน',
    'ด้านการวางแผนและการบริหารจัดการ': 'วางแผนงาน บริหารเวลา และติดตามผลให้บรรลุเป้าหมาย',
    'ด้านการทำงานเป็นทีม': 'ทำงานร่วมกับผู้อื่นอย่างมีประสิทธิภาพและสร้างผลลัพธ์ร่วม',
    'ด้านกลยุทธ์': 'คิดและตัดสินใจเชิงกลยุทธ์ให้สอดคล้องกับเป้าหมายองค์กร',
    'ด้านการรับรู้เรื่องระหว่างประเทศ': 'เข้าใจบริบทโลกและปรับตัวกับการทำงานข้ามวัฒนธรรม',
    'ด้านการบริหารจัดการตนเอง': 'บริหารอารมณ์ ทัศนคติ และการพัฒนาตนเองอย่างต่อเนื่อง',
    'การพัฒนาอย่างยั่งยืน (Sustainable Development)': 'ประยุกต์แนวคิดความยั่งยืนในงานและองค์กร',
    'เทคโนโลยีและการจัดการข้อมูล': 'ใช้เทคโนโลยีและข้อมูลช่วยทำงานได้อย่างมีประสิทธิภาพ',
    'ปฐมนิเทศพนักงานใหม่': 'เข้าใจวัฒนธรรมองค์กรและแนวปฏิบัติพื้นฐานของพนักงานใหม่',
    'นิยามของ Six Key': 'เข้าใจกรอบความสามารถ Six Key เพื่อนำไปพัฒนาตนเอง',
    'หลักสูตรอื่นๆ': 'นำความรู้จากหลักสูตรไปใช้พัฒนาทักษะการทำงาน',
}

GENERIC_WRONG_APPLY = [
    'ตรวจสอบสต็อกสินค้าในคลังเพียงอย่างเดียว',
    'ปิดระบบคอมพิวเตอร์ทุกเครื่องในออฟฟิศ',
    'คำนวณภาษีมูลค่าเพิ่มของแผนกบัญชีเท่านั้น',
    'ซ่อมบำรุงเครื่องจักรโรงงานด้วยตนเองทุกวัน',
]


def log(msg: str) -> None:
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass
    try:
        print(msg, flush=True)
    except Exception:
        sys.stdout.buffer.write((msg + '\n').encode('utf-8', errors='replace'))
        sys.stdout.buffer.flush()


def _clean(text: str, limit: int = 180) -> str:
    t = re.sub(r'\s+', ' ', (text or '')).strip()
    return t[:limit]


def _rng_for(course_id: int, salt: str = '') -> random.Random:
    seed = int(hashlib.md5(f'{course_id}:{salt}'.encode()).hexdigest()[:8], 16)
    return random.Random(seed)


def _sentences(text: str) -> list[str]:
    parts = re.split(r'[\n.。!?]+', text or '')
    out = []
    for p in parts:
        p = _clean(p, 220)
        if len(p) >= 25:
            out.append(p)
    return out


def _keywords(title: str, description: str) -> list[str]:
    blob = f'{title} {description}'
    # Keep Thai/English tokens of useful length
    tokens = re.findall(r'[A-Za-z][A-Za-z0-9+/#-]{2,}|[\u0E00-\u0E7F]{3,}', blob)
    stop = {
        'และ', 'หรือ', 'สำหรับ', 'จาก', 'กับ', 'ใน', 'ของ', 'ที่', 'ให้', 'ได้', 'เป็น',
        'การ', 'ความ', 'เพื่อ', 'อย่าง', 'หลักสูตร', 'เรียนรู้', 'บทเรียน', 'เหมาะ',
        'พนักงาน', 'ผู้จัดการ', 'หัวหน้างาน', 'ทุกระดับ', 'the', 'and', 'for', 'with',
        'from', 'this', 'that', 'your', 'คุณ', 'เรา', 'โดย', 'ถึง', 'บน', 'ไป',
    }
    seen = set()
    keys = []
    for t in tokens:
        tl = t.lower()
        if tl in stop or t in seen:
            continue
        seen.add(t)
        keys.append(t)
        if len(keys) >= 12:
            break
    return keys


def _audience_from_course(course) -> str:
    text = f'{course.short_description or ""} {course.description or ""}'
    m = re.search(r'เหมาะสำหรับ\s*[:：]?\s*([^|\n]+)', text)
    if m:
        return _clean(m.group(1), 80)
    if (course.difficulty or '') == 'intermediate':
        return 'ผู้จัดการ หัวหน้างาน'
    return 'พนักงานทุกระดับ'


def _option_pack(correct: str, distractors: list[str], rng: random.Random) -> tuple[dict, str]:
    correct = _clean(correct, 220) or 'เนื้อหาตามหลักสูตร'
    opts = [correct]
    for d in distractors:
        d = _clean(d, 220)
        if d and d != correct and d not in opts:
            opts.append(d)
        if len(opts) >= 4:
            break
    fillers = [
        'ไม่มีข้อใดเกี่ยวข้อง',
        'ขึ้นอยู่กับดุลยพินิจส่วนบุคคลเท่านั้น โดยไม่มีหลักการ',
        'ไม่จำเป็นต้องเรียนรู้ในองค์กรสมัยใหม่',
        'เป็นเรื่องที่นอกเหนือจากเนื้อหาหลักสูตรนี้โดยสิ้นเชิง',
    ]
    for f in fillers:
        if len(opts) >= 4:
            break
        if f not in opts:
            opts.append(f)
    while len(opts) < 4:
        opts.append(f'ตัวเลือกสำรองที่ {len(opts)+1}')

    labeled = opts[:4]
    order = [0, 1, 2, 3]
    rng.shuffle(order)
    mapping = {}
    letters = ['a', 'b', 'c', 'd']
    correct_letter = 'a'
    for i, idx in enumerate(order):
        mapping[letters[i]] = labeled[idx]
        if idx == 0:
            correct_letter = letters[i]
    return {
        'a': mapping['a'],
        'b': mapping['b'],
        'c': mapping['c'],
        'd': mapping['d'],
    }, correct_letter


def generate_questions(course, sibling_titles: list[str], category_name: str) -> list[dict]:
    """Build 6–8 MCQs from title/description/category (deterministic per course)."""
    rng = _rng_for(course.id, 'quiz')
    title = _clean(course.title, 160)
    desc = course.description or course.short_description or ''
    short = _clean(course.short_description or title, 160)
    audience = _audience_from_course(course)
    sents = _sentences(desc)
    keys = _keywords(title, desc)
    apply_correct = CATEGORY_APPLY.get(category_name, CATEGORY_APPLY['หลักสูตรอื่นๆ'])

    other_titles = [t for t in sibling_titles if t and t != course.title]
    rng.shuffle(other_titles)

    other_cats = [c for c in CATEGORY_APPLY if c != category_name]
    rng.shuffle(other_cats)

    questions: list[dict] = []

    # 1) Title recognition
    distract = other_titles[:3] or [
        'การซ่อมบำรุงเครื่องจักรเบื้องต้น',
        'บัญชีต้นทุนสำหรับการผลิต',
        'กฎหมายแรงงานขั้นพื้นฐาน',
    ]
    opts, ans = _option_pack(title, distract, rng)
    questions.append({
        'q': f'หลักสูตรนี้มีหัวข้อหลักตรงกับข้อใดมากที่สุด?',
        'opts': opts, 'ans': ans,
        'exp': f'ชื่อหลักสูตรคือ「{title}」',
    })

    # 2) Category / Six Key
    opts, ans = _option_pack(
        category_name,
        other_cats[:3],
        rng,
    )
    questions.append({
        'q': 'หลักสูตรนี้อยู่ในหมวดการเรียนรู้ใด?',
        'opts': opts, 'ans': ans,
        'exp': f'หลักสูตรนี้อยู่ในหมวด「{category_name}」',
    })

    # 3) Audience
    aud_wrong = [
        'เฉพาะช่างเทคนิคโรงงานเท่านั้น',
        'เฉพาะเจ้าหน้าที่บัญชีและการเงินเท่านั้น',
        'เฉพาะพนักงานขับรถส่งของเท่านั้น',
        'ไม่เหมาะกับใครในองค์กร',
    ]
    if 'ผู้จัดการ' in audience or 'หัวหน้า' in audience:
        aud_wrong = [
            'เฉพาะพนักงานใหม่วันที่ 1 เท่านั้น',
            'เฉพาะช่างเทคนิคสายการผลิตเท่านั้น',
            'ไม่เหมาะกับผู้บริหารหรือหัวหน้างาน',
        ] + aud_wrong
    opts, ans = _option_pack(audience, aud_wrong, rng)
    questions.append({
        'q': 'กลุ่มผู้เรียนเป้าหมายหลักของหลักสูตรนี้คือใคร?',
        'opts': opts, 'ans': ans,
        'exp': f'เหมาะสำหรับ {audience}',
    })

    # 4) Description focus
    focus = sents[0] if sents else short
    focus = _clean(focus, 160)
    wrong_focus = []
    for t in other_titles[:5]:
        wrong_focus.append(_clean(f'เน้นเนื้อหาเกี่ยวกับ「{t}」เป็นหลัก', 160))
    wrong_focus += [
        'เน้นเฉพาะการซ่อมเครื่องจักรอุตสาหกรรมหนัก',
        'เน้นเฉพาะกฎหมายศุลกากรและการส่งออก',
        'เน้นเฉพาะสูตรเคมีในห้องแล็บ',
    ]
    opts, ans = _option_pack(
        _clean(f'เน้น「{title}」และแนวทางนำไปใช้ในงาน', 160),
        wrong_focus,
        rng,
    )
    questions.append({
        'q': 'จากคำอธิบายหลักสูตร ข้อใดสะท้อนจุดเน้นของเนื้อหาได้ดีที่สุด?',
        'opts': opts, 'ans': ans,
        'exp': focus,
    })

    # 5) Application after learning
    wrong_apply = [CATEGORY_APPLY[c] for c in other_cats[:2]] + GENERIC_WRONG_APPLY
    opts, ans = _option_pack(apply_correct, wrong_apply, rng)
    questions.append({
        'q': 'หลังเรียนจบ ผู้เรียนควรนำไปประยุกต์ใช้ในด้านใดมากที่สุด?',
        'opts': opts, 'ans': ans,
        'exp': apply_correct,
    })

    # 6) Irrelevant topic
    irrelevant = other_cats[0] if other_cats else 'การซ่อมบำรุงเครื่องจักร'
    opts, ans = _option_pack(
        irrelevant,
        [category_name, title[:80], _clean(keys[0], 80) if keys else 'ทักษะที่เกี่ยวข้องกับหลักสูตร'],
        rng,
    )
    questions.append({
        'q': 'ข้อใดเกี่ยวข้องกับหลักสูตรนี้น้อยที่สุด?',
        'opts': opts, 'ans': ans,
        'exp': f'「{irrelevant}」ไม่ใช่จุดเน้นหลักของหลักสูตรนี้',
    })

    # 7) Keyword / concept
    if keys:
        key = keys[0]
        wrong_keys = (keys[1:4] + ['ISO 9001 Audit Checklist', 'PLC Ladder Logic', 'ภาษีมูลค่าเพิ่ม'])[:3]
        opts, ans = _option_pack(key, wrong_keys, rng)
        questions.append({
            'q': f'คำหรือแนวคิดใดปรากฏ/เกี่ยวข้องกับหลักสูตร「{_clean(title, 60)}」ชัดเจน?',
            'opts': opts, 'ans': ans,
            'exp': f'หลักสูตรกล่าวถึงหรือเกี่ยวข้องกับ「{key}」',
        })

    # 8) Learning purpose
    purpose = _clean(
        f'เพื่อพัฒนาความรู้และทักษะด้าน「{_clean(title, 70)}」ให้นำไปใช้ได้จริง',
        160,
    )
    opts, ans = _option_pack(
        purpose,
        [
            'เพื่อใช้แทนการประเมินผลงานประจำปีของทุกแผนก',
            'เพื่อยกเลิกการทำงานเป็นทีมในองค์กร',
            'เพื่อทดสอบความเร็วในการพิมพ์เอกสารเท่านั้น',
        ],
        rng,
    )
    questions.append({
        'q': 'วัตถุประสงค์หลักของการเรียนหลักสูตรนี้คือข้อใด?',
        'opts': opts, 'ans': ans,
        'exp': purpose,
    })

    # Keep 6–8
    if len(questions) > 8:
        questions = questions[:8]
    return questions


def seed_paths(force: bool = False) -> None:
    from app import db
    from app.models import LMSCategory, LMSCourse, LMSLearningPath, LMSPathCourse

    created = updated = 0
    specs = SIX_KEY_PATHS + EXTRA_PATHS

    for spec in specs:
        cat = LMSCategory.query.filter_by(name=spec['category']).first()
        if not cat:
            log(f'  skip path (no category): {spec["category"]}')
            continue

        courses = (
            LMSCourse.query
            .filter_by(category_id=cat.id, is_published=True, is_archived=False)
            .order_by(LMSCourse.difficulty.asc(), LMSCourse.title.asc())
            .all()
        )
        if not courses:
            log(f'  skip path (no courses): {spec["title"]}')
            continue

        # Put definition course first when available
        def_key = spec.get('definition_title_contains')
        if def_key:
            from app.models import LMSCategory as C
            six_cat = C.query.filter_by(name='นิยามของ Six Key').first()
            if six_cat:
                def_course = (
                    LMSCourse.query
                    .filter(
                        LMSCourse.category_id == six_cat.id,
                        LMSCourse.title.ilike(f'%{def_key}%'),
                    )
                    .first()
                )
                if def_course and def_course not in courses:
                    courses = [def_course] + courses

        path = LMSLearningPath.query.filter_by(title=spec['title']).first()
        if not path:
            path = LMSLearningPath(
                title=spec['title'],
                description=spec['description'],
                icon=spec['icon'],
                color=spec['color'],
                is_published=True,
            )
            db.session.add(path)
            db.session.flush()
            created += 1
            log(f'  + path: {path.title} ({len(courses)} courses)')
        else:
            path.description = spec['description']
            path.icon = spec['icon']
            path.color = spec['color']
            path.is_published = True
            updated += 1
            log(f'  ~ path: {path.title} ({len(courses)} courses)')

        # Replace path courses order
        LMSPathCourse.query.filter_by(path_id=path.id).delete()
        for idx, course in enumerate(courses):
            db.session.add(LMSPathCourse(
                path_id=path.id,
                course_id=course.id,
                order_index=idx,
            ))

    db.session.commit()
    log(f'Paths done. created={created} updated={updated}')


def seed_quizzes(force: bool = False) -> None:
    from app import db
    from app.models import LMSCategory, LMSCourse, LMSQuiz, LMSQuizQuestion

    bjc_names = [p['category'] for p in SIX_KEY_PATHS + EXTRA_PATHS] + ['หลักสูตรอื่นๆ']
    cats = LMSCategory.query.filter(LMSCategory.name.in_(bjc_names)).all()
    cat_ids = {c.id: c.name for c in cats}

    courses = (
        LMSCourse.query
        .filter(
            LMSCourse.category_id.in_(list(cat_ids.keys())),
            LMSCourse.is_published.is_(True),
        )
        .all()
    )

    # Sibling titles by category for distractors
    siblings: dict[int, list[str]] = {}
    for c in courses:
        siblings.setdefault(c.category_id, []).append(c.title)

    created = updated = skipped = 0
    for i, course in enumerate(courses, 1):
        cat_name = cat_ids.get(course.category_id, 'หลักสูตรอื่นๆ')
        qs = generate_questions(course, siblings.get(course.category_id, []), cat_name)

        for quiz_type, label in (('pre_test', 'Pre-Test'), ('post_test', 'Post-Test')):
            quiz = LMSQuiz.query.filter_by(course_id=course.id, quiz_type=quiz_type).first()
            if quiz and quiz.questions and not force:
                skipped += 1
                continue

            if not quiz:
                quiz = LMSQuiz(
                    course_id=course.id,
                    quiz_type=quiz_type,
                    title=f'{label}: {_clean(course.title, 120)}',
                    description=(
                        f'แบบทดสอบ{"ก่อน" if quiz_type == "pre_test" else "หลัง"}เรียน '
                        f'「{_clean(course.title, 80)}」 — {len(qs)} ข้อ '
                        f'(สร้างอัตโนมัติจากชื่อและคำอธิบายหลักสูตร)'
                    ),
                    time_limit_minutes=15,
                    passing_score=60,
                    max_attempts=0,
                    is_required=True,
                    is_active=True,
                )
                db.session.add(quiz)
                db.session.flush()
                created += 1
            else:
                LMSQuizQuestion.query.filter_by(quiz_id=quiz.id).delete()
                quiz.title = f'{label}: {_clean(course.title, 120)}'
                quiz.description = (
                    f'แบบทดสอบ{"ก่อน" if quiz_type == "pre_test" else "หลัง"}เรียน '
                    f'「{_clean(course.title, 80)}」 — {len(qs)} ข้อ '
                    f'(สร้างอัตโนมัติจากชื่อและคำอธิบายหลักสูตร)'
                )
                quiz.time_limit_minutes = 15
                quiz.passing_score = 60
                quiz.is_required = True
                quiz.is_active = True
                updated += 1

            for qi, item in enumerate(qs):
                db.session.add(LMSQuizQuestion(
                    quiz_id=quiz.id,
                    question_text=item['q'],
                    option_a=item['opts']['a'][:500],
                    option_b=item['opts']['b'][:500],
                    option_c=item['opts']['c'][:500],
                    option_d=item['opts']['d'][:500],
                    correct_answer=item['ans'],
                    question_type='mc_single',
                    explanation=_clean(item.get('exp') or '', 500),
                    order_index=qi,
                    bank_category=cat_name[:100],
                ))

        if i % 25 == 0:
            db.session.commit()
            log(f'  quizzes progress {i}/{len(courses)}')

    db.session.commit()
    log(f'Quizzes done. created={created} updated={updated} skipped={skipped} courses={len(courses)}')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--force-quizzes', action='store_true')
    parser.add_argument('--paths-only', action='store_true')
    parser.add_argument('--quizzes-only', action='store_true')
    args = parser.parse_args()

    from app import create_app
    app = create_app()
    with app.app_context():
        if not args.quizzes_only:
            log('Seeding Learning Paths...')
            seed_paths()
        if not args.paths_only:
            log('Seeding Pre/Post-tests...')
            seed_quizzes(force=args.force_quizzes)
        log('All done.')


if __name__ == '__main__':
    main()
