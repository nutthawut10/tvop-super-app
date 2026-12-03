# -*- coding: utf-8 -*-
"""
Rebuild BJC micro-learning as GROUPED courses from scrape cache.

One LMS course per category, many lessons inside.
Keeps CIRCULAR ECONOMY course untouched.

Usage:
  python rebuild_bjc_grouped.py
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sys
import time

from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

CACHE_PATH = os.path.join(os.path.dirname(__file__), 'bjc_micro_learning_data.json')
THUMB_MAP_PATH = os.path.join(os.path.dirname(__file__), 'bjc_thumbnails_map.json')

COURSE_SPECS = [
    {
        'category': 'ปฐมนิเทศพนักงานใหม่',
        'course_title': 'ปฐมนิเทศพนักงานใหม่ BJC Glass',
        'short': 'ปฐมนิเทศสำหรับพนักงานใหม่ TGI / TMG',
        'featured': True,
    },
    {
        'category': 'นิยามของ Six Key',
        'course_title': 'นิยามของ Six Key Managerial Competencies',
        'short': 'คำนิยามความสามารถทั้ง 6 ด้านตามกรอบ Six Key',
        'featured': True,
    },
    {
        'category': 'ด้านการสื่อสาร',
        'course_title': 'ด้านการสื่อสาร (Communication Competency)',
        'short': 'รวมบทเรียนทักษะการสื่อสาร พูด ฟัง เจรจา และ Coaching',
        'featured': True,
    },
    {
        'category': 'ด้านการวางแผนและการบริหารจัดการ',
        'course_title': 'ด้านการวางแผนและการบริหารจัดการ (Planning)',
        'short': 'รวมบทเรียนการวางแผน บริหารเวลา ตั้งเป้าหมาย และบริหารงาน',
        'featured': True,
    },
    {
        'category': 'ด้านการทำงานเป็นทีม',
        'course_title': 'ด้านการทำงานเป็นทีม (Teamwork Competency)',
        'short': 'รวมบทเรียนการทำงานเป็นทีม ความร่วมมือ และภาวะผู้นำทีม',
        'featured': True,
    },
    {
        'category': 'ด้านกลยุทธ์',
        'course_title': 'ด้านกลยุทธ์ (Strategic Action Competency)',
        'short': 'รวมบทเรียนการคิดเชิงกลยุทธ์และการวางแผนธุรกิจ',
        'featured': True,
    },
    {
        'category': 'ด้านการรับรู้เรื่องระหว่างประเทศ',
        'course_title': 'ด้านการรับรู้เรื่องระหว่างประเทศ (Global Awareness)',
        'short': 'รวมบทเรียนบริบทโลก วัฒนธรรม และการทำงานข้ามประเทศ',
        'featured': False,
    },
    {
        'category': 'ด้านการบริหารจัดการตนเอง',
        'course_title': 'ด้านการบริหารจัดการตนเอง (Self-Management)',
        'short': 'รวมบทเรียน Growth Mindset ความฉลาดทางอารมณ์ และการพัฒนาตนเอง',
        'featured': True,
    },
    {
        'category': 'การพัฒนาอย่างยั่งยืน (Sustainable Development)',
        'course_title': 'การพัฒนาอย่างยั่งยืน (Sustainable Development)',
        'short': 'รวมบทเรียน SDGs และแนวคิดความยั่งยืน',
        'featured': False,
    },
    {
        'category': 'เทคโนโลยีและการจัดการข้อมูล',
        'course_title': 'เทคโนโลยีและการจัดการข้อมูล',
        'short': 'รวมบทเรียนทักษะดิจิทัล ข้อมูล และเทคโนโลยีในงาน',
        'featured': False,
    },
    {
        'category': 'หลักสูตรอื่นๆ',
        'course_title': 'หลักสูตรอื่นๆ (เสริมทักษะ)',
        'short': 'รวมหลักสูตรเสริม เช่น ความปลอดภัย ภาษา SAP ทักษะอนาคต และเกษียณสุข',
        'featured': False,
    },
]

CATEGORY_META = {
    'ปฐมนิเทศพนักงานใหม่': {'icon': 'fas fa-user-plus', 'color': '#0ea5e9'},
    'นิยามของ Six Key': {'icon': 'fas fa-key', 'color': '#6366f1'},
    'ด้านการสื่อสาร': {'icon': 'fas fa-comments', 'color': '#8b5cf6'},
    'ด้านการวางแผนและการบริหารจัดการ': {'icon': 'fas fa-tasks', 'color': '#f59e0b'},
    'ด้านการทำงานเป็นทีม': {'icon': 'fas fa-users', 'color': '#10b981'},
    'ด้านกลยุทธ์': {'icon': 'fas fa-chess', 'color': '#ef4444'},
    'ด้านการรับรู้เรื่องระหว่างประเทศ': {'icon': 'fas fa-globe-asia', 'color': '#06b6d4'},
    'ด้านการบริหารจัดการตนเอง': {'icon': 'fas fa-user-check', 'color': '#ec4899'},
    'การพัฒนาอย่างยั่งยืน (Sustainable Development)': {'icon': 'fas fa-leaf', 'color': '#22c55e'},
    'เทคโนโลยีและการจัดการข้อมูล': {'icon': 'fas fa-database', 'color': '#3b82f6'},
    'หลักสูตรอื่นๆ': {'icon': 'fas fa-graduation-cap', 'color': '#64748b'},
}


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


def normalize_title(title: str) -> str:
    return re.sub(r'\s+', ' ', (title or '')).strip().lower()[:180]


def is_youtube(url: str | None) -> bool:
    if not url:
        return False
    u = url.lower()
    return 'youtube.com' in u or 'youtu.be' in u


def is_single_youtube(url: str | None) -> bool:
    if not url or not is_youtube(url):
        return False
    u = url.lower()
    if 'playlist' in u or 'list=' in u:
        return False
    if any(x in u for x in ('/channel/', '/c/', '/@', '/user/')):
        return False
    return True


def build_description(cat_name: str, short: str, lesson_titles: list[str]) -> str:
    lines = [
        f'หลักสูตร Micro Learning หมวด「{cat_name}」จาก BJC Glass',
        short,
        '',
        f'ประกอบด้วย {len(lesson_titles)} บทเรียน — กดเข้าไปเรียนทีละบทได้',
        '',
        'หัวข้อในหลักสูตร:',
    ]
    for i, t in enumerate(lesson_titles[:50], 1):
        lines.append(f'{i}. {t}')
    if len(lesson_titles) > 50:
        lines.append(f'… และอีก {len(lesson_titles) - 50} บท')
    return '\n'.join(lines)


def resolve_local_thumb(item: dict, thumb_by_title: dict, static_folder: str) -> str | None:
    """Map remote cover → local uploads/lms/courses/bjc_*.ext if file exists."""
    cover = None
    key = normalize_title(item.get('title') or '')
    if key in thumb_by_title:
        cover = thumb_by_title[key].get('cover_url')
    if not cover:
        cover = item.get('thumbnail_url')
    if not cover:
        return None

    # Already local
    if str(cover).startswith('uploads/'):
        full = os.path.join(static_folder, cover.replace('/', os.sep))
        return cover if os.path.isfile(full) else None

    digest = hashlib.sha1(cover.encode('utf-8')).hexdigest()[:16]
    for ext in ('jpg', 'png', 'webp', 'gif'):
        rel = f'uploads/lms/courses/bjc_{digest}.{ext}'
        full = os.path.join(static_folder, rel.replace('/', os.sep))
        if os.path.isfile(full):
            return rel

    # Fallback: YouTube default thumb as remote (catalog accepts https)
    yt = item.get('youtube_id')
    if yt:
        return f'https://img.youtube.com/vi/{yt}/hqdefault.jpg'
    return cover if str(cover).startswith('http') else None


def main():
    from app import create_app, db
    from app.models import (
        LMSCategory, LMSCourse, LMSLesson, LMSQuiz, LMSQuizQuestion,
        LMSLearningPath, LMSPathCourse,
    )
    from app.lms_routes import _delete_course_dependencies
    from app.lms_video import (
        extract_youtube_id, normalize_video_url, fetch_youtube_duration_seconds,
    )
    from seed_bjc_paths_quizzes import generate_questions
    from seed_circular_economy import COURSE_TITLE as CE_TITLE

    if not os.path.exists(CACHE_PATH):
        log(f'Missing cache: {CACHE_PATH}')
        sys.exit(1)

    with open(CACHE_PATH, encoding='utf-8') as f:
        payload = json.load(f)
    items = payload.get('courses') or []
    log(f'Loaded {len(items)} items from cache')

    thumb_by_title = {}
    if os.path.exists(THUMB_MAP_PATH):
        for t in json.load(open(THUMB_MAP_PATH, encoding='utf-8')):
            thumb_by_title[t.get('title_key') or normalize_title(t.get('title') or '')] = t

    # Group by category
    by_cat: dict[str, list[dict]] = {}
    for it in items:
        by_cat.setdefault(it.get('category') or 'หลักสูตรอื่นๆ', []).append(it)

    app = create_app()
    with app.app_context():
        static_folder = app.static_folder
        keep = LMSCourse.query.filter(
            LMSCourse.title.ilike('%CIRCULAR ECONOMY%')
        ).first()
        keep_id = keep.id if keep else None
        log(f'Keep Circular Economy id={keep_id}')

        # Delete all non-CE courses + BJC paths
        for course in list(LMSCourse.query.all()):
            if keep_id and course.id == keep_id:
                continue
            for quiz in list(course.quizzes):
                LMSQuizQuestion.query.filter_by(quiz_id=quiz.id).delete()
                db.session.delete(quiz)
            _delete_course_dependencies(course)
            db.session.delete(course)
        db.session.flush()

        for path in list(LMSLearningPath.query.all()):
            LMSPathCourse.query.filter_by(path_id=path.id).delete()
            db.session.delete(path)
        db.session.commit()
        log('Cleared old BJC courses/paths')

        masters: dict[str, LMSCourse] = {}

        for order, spec in enumerate(COURSE_SPECS):
            cat_name = spec['category']
            cat_items = by_cat.get(cat_name) or []
            if not cat_items:
                log(f'skip empty {cat_name}')
                continue

            # Ensure category
            meta = CATEGORY_META.get(cat_name, {})
            cat = LMSCategory.query.filter_by(name=cat_name).first()
            if not cat:
                cat = LMSCategory(
                    name=cat_name,
                    description=spec['short'],
                    icon=meta.get('icon', 'fas fa-book'),
                    color=meta.get('color', '#6366f1'),
                    order_index=order,
                    is_active=True,
                )
                db.session.add(cat)
                db.session.flush()
            else:
                cat.description = spec['short']
                cat.icon = meta.get('icon', cat.icon)
                cat.color = meta.get('color', cat.color)
                cat.order_index = order
                cat.is_active = True

            # Sort: definitions first
            def sort_key(it):
                t = (it.get('title') or '').lower()
                is_def = 0 if ('competency' in t or 'ความสามารถ' in t or it.get('is_article')) else 1
                return (is_def, it.get('title') or '')

            cat_items = sorted(cat_items, key=sort_key)
            # Dedup by title
            seen = set()
            uniq = []
            for it in cat_items:
                k = normalize_title(it.get('title') or '')
                if not k or k in seen:
                    continue
                seen.add(k)
                uniq.append(it)
            cat_items = uniq

            titles = [it['title'] for it in cat_items]
            course_thumb = None
            for it in cat_items:
                course_thumb = resolve_local_thumb(it, thumb_by_title, static_folder)
                if course_thumb and str(course_thumb).startswith('uploads/'):
                    break

            master = LMSCourse(
                title=spec['course_title'],
                description=build_description(cat_name, spec['short'], titles),
                short_description=spec['short'][:300],
                thumbnail_url=course_thumb,
                category_id=cat.id,
                difficulty='beginner',
                estimated_hours=0.25 * len(cat_items),
                is_published=True,
                is_featured=bool(spec.get('featured')),
            )
            db.session.add(master)
            db.session.flush()

            total_sec = 0
            for idx, it in enumerate(cat_items):
                source = it.get('source_url') or ''
                yt = it.get('youtube_id') or extract_youtube_id(source)
                article_body = it.get('article_body')
                is_article = bool(it.get('is_article') or article_body)

                if is_article:
                    content_type = 'article'
                    vurl, vtype = None, 'youtube'
                    external = source or None
                elif yt and is_single_youtube(source):
                    vurl, vtype = normalize_video_url(source or f'https://www.youtube.com/watch?v={yt}', 'youtube')
                    content_type = 'video'
                    external = None
                elif source:
                    content_type = 'link'
                    vurl, vtype = None, 'sharepoint'
                    external = source
                else:
                    content_type = 'article'
                    vurl, vtype = None, 'youtube'
                    external = None

                duration_min = 10
                duration_sec = None
                if content_type == 'video' and yt:
                    # quick sync — may be slow; do batch after
                    duration_min = 15

                les = LMSLesson(
                    course_id=master.id,
                    title=(it.get('title') or f'บทที่ {idx+1}')[:200],
                    description=it.get('lesson_description') or it.get('short_description') or it.get('description'),
                    content_type=content_type,
                    video_url=vurl,
                    video_type=vtype or 'youtube',
                    external_url=external,
                    article_body=article_body,
                    duration_minutes=duration_min,
                    video_duration_seconds=duration_sec,
                    order_index=idx,
                    is_preview=(idx == 0),
                )
                db.session.add(les)

            db.session.flush()

            # Quizzes
            qs = generate_questions(master, titles, cat_name)
            for quiz_type, label in (('pre_test', 'Pre-Test'), ('post_test', 'Post-Test')):
                quiz = LMSQuiz(
                    course_id=master.id,
                    quiz_type=quiz_type,
                    title=f'{label}: {master.title[:120]}',
                    description=(
                        f'แบบทดสอบ{"ก่อน" if quiz_type == "pre_test" else "หลัง"}เรียน '
                        f'หมวด {cat_name} — {len(qs)} ข้อ'
                    ),
                    time_limit_minutes=20,
                    passing_score=60,
                    max_attempts=0,
                    is_required=True,
                    is_active=True,
                )
                db.session.add(quiz)
                db.session.flush()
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
                        explanation=(item.get('exp') or '')[:500],
                        order_index=qi,
                        bank_category=cat_name[:100],
                    ))

            masters[cat_name] = master
            db.session.commit()
            log(f'✓ {master.title}: {len(cat_items)} บท (id={master.id})')

        # Sync YouTube durations
        log('Syncing YouTube durations...')
        yt_lessons = LMSLesson.query.filter(
            LMSLesson.video_type == 'youtube',
            LMSLesson.video_url.isnot(None),
            LMSLesson.video_url != '',
        ).all()
        ok = fail = 0
        for i, les in enumerate(yt_lessons, 1):
            vid = extract_youtube_id(les.video_url or '')
            if not vid:
                fail += 1
                continue
            sec = fetch_youtube_duration_seconds(vid)
            if not sec or sec < 30:
                time.sleep(0.5)
                sec = fetch_youtube_duration_seconds(vid)
            if sec and sec >= 30:
                les.video_duration_seconds = sec
                les.duration_minutes = max(1, int(math.ceil(sec / 60.0)))
                ok += 1
            else:
                fail += 1
            if i % 15 == 0:
                db.session.commit()
                log(f'  duration progress {i}/{len(yt_lessons)}')
            time.sleep(0.3)
        db.session.commit()

        for master in masters.values():
            mins = sum(l.display_duration_minutes for l in master.lessons)
            master.estimated_hours = round(mins / 60.0, 2)
        db.session.commit()
        log(f'Durations: ok={ok} fail={fail}')

        # Learning paths
        log('Creating Learning Paths...')
        path_specs = [
            ('Six Key Journey — ครบทั้ง 6 ด้าน', [
                'ด้านการสื่อสาร', 'ด้านการวางแผนและการบริหารจัดการ',
                'ด้านการทำงานเป็นทีม', 'ด้านกลยุทธ์',
                'ด้านการรับรู้เรื่องระหว่างประเทศ', 'ด้านการบริหารจัดการตนเอง',
            ], 'fas fa-route', '#6366f1',
             'เส้นทางพัฒนาตามกรอบ Six Key ทั้ง 6 ด้าน'),
            ('นิยาม Six Key Managerial Competencies', ['นิยามของ Six Key'],
             'fas fa-key', '#6366f1', 'เริ่มจากคำนิยาม Six Key'),
            ('Six Key: ด้านการสื่อสาร', ['ด้านการสื่อสาร'],
             'fas fa-comments', '#8b5cf6', 'หลักสูตรหลักด้านการสื่อสาร'),
            ('Six Key: ด้านการวางแผนและการบริหารจัดการ',
             ['ด้านการวางแผนและการบริหารจัดการ'],
             'fas fa-tasks', '#f59e0b', 'หลักสูตรหลักด้านการวางแผน'),
            ('Six Key: ด้านการทำงานเป็นทีม', ['ด้านการทำงานเป็นทีม'],
             'fas fa-users', '#10b981', 'หลักสูตรหลักด้านการทำงานเป็นทีม'),
            ('Six Key: ด้านกลยุทธ์', ['ด้านกลยุทธ์'],
             'fas fa-chess', '#ef4444', 'หลักสูตรหลักด้านกลยุทธ์'),
            ('Six Key: Global Awareness', ['ด้านการรับรู้เรื่องระหว่างประเทศ'],
             'fas fa-globe-asia', '#06b6d4', 'หลักสูตรหลักด้าน Global Awareness'),
            ('Six Key: Self-Management', ['ด้านการบริหารจัดการตนเอง'],
             'fas fa-user-check', '#ec4899', 'หลักสูตรหลักด้าน Self-Management'),
            ('ปฐมนิเทศพนักงานใหม่ BJC Glass', ['ปฐมนิเทศพนักงานใหม่'],
             'fas fa-user-plus', '#0ea5e9', 'ปฐมนิเทศพนักงานใหม่'),
            ('การพัฒนาอย่างยั่งยืน', ['การพัฒนาอย่างยั่งยืน (Sustainable Development)'],
             'fas fa-leaf', '#22c55e', 'หลักสูตรความยั่งยืน'),
            ('เทคโนโลยีและการจัดการข้อมูล', ['เทคโนโลยีและการจัดการข้อมูล'],
             'fas fa-database', '#3b82f6', 'หลักสูตรเทคโนโลยีและข้อมูล'),
            ('หลักสูตรอื่นๆ (เสริมทักษะ)', ['หลักสูตรอื่นๆ'],
             'fas fa-graduation-cap', '#64748b', 'หลักสูตรเสริมทักษะ'),
        ]
        for title, cats, icon, color, desc in path_specs:
            cids = [masters[c].id for c in cats if c in masters]
            if not cids:
                continue
            path = LMSLearningPath(
                title=title, description=desc, icon=icon, color=color, is_published=True
            )
            db.session.add(path)
            db.session.flush()
            for idx, cid in enumerate(cids):
                db.session.add(LMSPathCourse(path_id=path.id, course_id=cid, order_index=idx))
            log(f'  path: {title}')
        db.session.commit()

        log('\n=== Final ===')
        for c in LMSCourse.query.filter_by(is_published=True).order_by(LMSCourse.id).all():
            log(f'  [{c.id}] {c.title}: {len(c.lessons)} บท | {c.display_estimated_hours}')
        log('Done.')


if __name__ == '__main__':
    main()
