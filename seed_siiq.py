# -*- coding: utf-8 -*-
"""
Seed SIIQ (การนำ SIIQ สู่การปฏิบัติ) into LMS.

Source: https://sites.google.com/view/tvop-siiq/หน้าแรก
Videos stay as Canva watch links (not uploaded). Covers stay as remote image URLs.

Usage:
  python seed_siiq.py
"""
from __future__ import annotations

import json
import os
import sys

from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

DATA_PATH = os.path.join(os.path.dirname(__file__), 'siiq_lms_data.json')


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


def load_data() -> dict:
    if not os.path.exists(DATA_PATH):
        raise FileNotFoundError(f'Missing {DATA_PATH}')
    with open(DATA_PATH, encoding='utf-8') as f:
        return json.load(f)


def seed():
    from app import create_app, db
    from app.models import LMSCategory, LMSCourse, LMSLesson, LMSQuiz, LMSQuizQuestion

    data = load_data()
    cat_spec = data['category']
    course_spec = data['course']
    lessons_spec = data['lessons']
    quiz_spec = data['quiz']
    questions = quiz_spec['questions']

    app = create_app()
    with app.app_context():
        cat = LMSCategory.query.filter_by(name=cat_spec['name']).first()
        if not cat:
            max_order = db.session.query(db.func.max(LMSCategory.order_index)).scalar() or 0
            cat = LMSCategory(
                name=cat_spec['name'],
                description=cat_spec['description'][:255],
                icon=cat_spec.get('icon', 'fas fa-heart'),
                color=cat_spec.get('color', '#c2410c'),
                order_index=int(max_order) + 1,
                is_active=True,
            )
            db.session.add(cat)
            db.session.flush()
            log(f'Created category: {cat.name} (id={cat.id})')
        else:
            cat.description = cat_spec['description'][:255]
            cat.icon = cat_spec.get('icon', cat.icon)
            cat.color = cat_spec.get('color', cat.color)
            cat.is_active = True
            log(f'Updated category: {cat.name} (id={cat.id})')

        course = LMSCourse.query.filter_by(title=course_spec['title']).first()
        if not course:
            course = LMSCourse(
                title=course_spec['title'][:200],
                description=course_spec['description'],
                short_description=course_spec['short_description'][:300],
                thumbnail_url=course_spec.get('thumbnail_url'),
                category_id=cat.id,
                difficulty=course_spec.get('difficulty', 'beginner'),
                estimated_hours=float(course_spec.get('estimated_hours') or 1.5),
                is_published=bool(course_spec.get('is_published', True)),
                is_featured=bool(course_spec.get('is_featured', True)),
            )
            db.session.add(course)
            db.session.flush()
            log(f'Created course: {course.title} (id={course.id})')
        else:
            course.description = course_spec['description']
            course.short_description = course_spec['short_description'][:300]
            course.thumbnail_url = course_spec.get('thumbnail_url') or course.thumbnail_url
            course.category_id = cat.id
            course.difficulty = course_spec.get('difficulty', 'beginner')
            course.estimated_hours = float(course_spec.get('estimated_hours') or 1.5)
            course.is_published = True
            course.is_featured = bool(course_spec.get('is_featured', True))
            log(f'Updated course: {course.title} (id={course.id})')

        keep_orders = set()
        for item in lessons_spec:
            idx = int(item['order_index'])
            keep_orders.add(idx)
            lesson = LMSLesson.query.filter_by(course_id=course.id, order_index=idx).first()
            watch_url = (item.get('watch_url') or '').strip()
            thumb = (item.get('thumbnail_url') or item.get('cover_card_url') or '')[:500]
            from app.lms_video import normalize_video_url, canva_screen_url
            vurl, vtype = normalize_video_url(watch_url, 'canva') if watch_url else (None, 'canva')
            if not thumb and watch_url:
                thumb = (canva_screen_url(watch_url) or '')[:500]
            dur_sec = int(item.get('duration_seconds') or 0)
            dur_min = int(item.get('duration_minutes') or 10)
            if dur_sec >= 30:
                dur_min = max(1, (dur_sec + 59) // 60)
            payload = dict(
                title=item['title'][:200],
                description=item.get('description') or '',
                content_type='video',
                video_url=(watch_url or vurl or '')[:500] or None,
                video_type='canva',
                external_url=None,
                thumbnail_url=thumb or None,
                duration_minutes=dur_min,
                video_duration_seconds=dur_sec if dur_sec >= 30 else None,
                is_preview=bool(item.get('is_preview')),
                order_index=idx,
            )
            if lesson:
                for key, val in payload.items():
                    setattr(lesson, key, val)
                log(f'  ~ lesson {idx}: {lesson.title}')
            else:
                lesson = LMSLesson(course_id=course.id, **payload)
                db.session.add(lesson)
                log(f'  + lesson {idx}: {payload["title"]}')

        extras = LMSLesson.query.filter(
            LMSLesson.course_id == course.id,
            LMSLesson.order_index.notin_(list(keep_orders)),
        ).all()
        for extra in extras:
            log(f'  - remove extra lesson: {extra.title}')
            db.session.delete(extra)

        for quiz_type, label, required in (
            ('pre_test', 'Pre-Test', False),
            ('post_test', 'Post-Test', True),
        ):
            quiz = LMSQuiz.query.filter_by(course_id=course.id, quiz_type=quiz_type).first()
            title = f'{label}: {quiz_spec["title"]}'[:200]
            desc = (
                f'แบบทดสอบ{"ก่อน" if quiz_type == "pre_test" else "หลัง"}เรียน '
                f'{course_spec["title"]} — {len(questions)} ข้อ '
                f'(จาก Google Form ต้นทาง)'
            )
            if quiz:
                LMSQuizQuestion.query.filter_by(quiz_id=quiz.id).delete()
                quiz.title = title
                quiz.description = desc
                quiz.time_limit_minutes = int(quiz_spec.get('time_limit_minutes') or 30)
                quiz.passing_score = int(quiz_spec.get('passing_score') or 90)
                quiz.max_attempts = 0
                quiz.is_required = required
                quiz.is_active = True
                log(f'Updated {quiz_type} (id={quiz.id})')
            else:
                quiz = LMSQuiz(
                    course_id=course.id,
                    quiz_type=quiz_type,
                    title=title,
                    description=desc,
                    time_limit_minutes=int(quiz_spec.get('time_limit_minutes') or 30),
                    passing_score=int(quiz_spec.get('passing_score') or 90),
                    max_attempts=0,
                    is_required=required,
                    is_active=True,
                )
                db.session.add(quiz)
                db.session.flush()
                log(f'Created {quiz_type} (id={quiz.id})')

            for qi, q in enumerate(questions):
                db.session.add(LMSQuizQuestion(
                    quiz_id=quiz.id,
                    question_text=q['q'],
                    option_a=q['a'][:500],
                    option_b=q['b'][:500],
                    option_c=q['c'][:500],
                    option_d=q['d'][:500],
                    correct_answer=q['ans'],
                    question_type='mc_single',
                    explanation=(q.get('exp') or '')[:500],
                    order_index=qi,
                    bank_category=cat_spec['name'][:100],
                ))
            log(f'  Added {len(questions)} questions to {quiz_type}')

        db.session.commit()
        log('\nDone. SIIQ course seeded.')
        log(f'  category={cat.name}')
        log(f'  course id={course.id} lessons={len(lessons_spec)} quiz={len(questions)} ข้อ')


if __name__ == '__main__':
    seed()
