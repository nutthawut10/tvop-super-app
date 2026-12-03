# -*- coding: utf-8 -*-
"""
Sync real YouTube clip length into LMS lessons + course estimated_hours.

Usage:
  python sync_youtube_durations.py
  python sync_youtube_durations.py --only-missing
"""
from __future__ import annotations

import argparse
import math
import os
import sys
import time

from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--only-missing', action='store_true',
                        help='Skip lessons that already have video_duration_seconds')
    parser.add_argument('--delay', type=float, default=0.35,
                        help='Delay between YouTube fetches (seconds)')
    args = parser.parse_args()

    from app import create_app, db
    from app.models import LMSLesson, LMSCourse
    from app.lms_video import extract_youtube_id, fetch_youtube_duration_seconds

    app = create_app()
    with app.app_context():
        q = LMSLesson.query.filter(
            LMSLesson.video_type == 'youtube',
            LMSLesson.video_url.isnot(None),
            LMSLesson.video_url != '',
        )
        lessons = q.all()
        if args.only_missing:
            lessons = [
                l for l in lessons
                if not l.video_duration_seconds or l.video_duration_seconds <= 0
            ]

        log(f'Syncing {len(lessons)} YouTube lessons...')
        ok = fail = skip = 0
        touched_courses = set()

        for i, lesson in enumerate(lessons, 1):
            vid = extract_youtube_id(lesson.video_url or '')
            if not vid:
                fail += 1
                log(f'  [{i}/{len(lessons)}] no video id: {lesson.title[:50]}')
                continue

            sec = fetch_youtube_duration_seconds(vid)
            if not sec or sec < 30:
                # retry once
                time.sleep(0.8)
                sec = fetch_youtube_duration_seconds(vid)
            if not sec or sec < 30:
                fail += 1
                log(f'  [{i}/{len(lessons)}] FAIL {vid}: {lesson.title[:45]}')
                time.sleep(args.delay)
                continue

            minutes = max(1, int(math.ceil(sec / 60.0)))
            changed = (
                lesson.video_duration_seconds != sec
                or lesson.duration_minutes != minutes
            )
            lesson.video_duration_seconds = sec
            lesson.duration_minutes = minutes
            touched_courses.add(lesson.course_id)
            if changed:
                ok += 1
                log(f'  [{i}/{len(lessons)}] OK {vid} {minutes} นาที ({sec}s) — {lesson.title[:40]}')
            else:
                skip += 1
                log(f'  [{i}/{len(lessons)}] same {vid} {minutes} นาที — {lesson.title[:40]}')

            if i % 20 == 0:
                db.session.commit()
            time.sleep(args.delay)

        db.session.commit()

        # Update course.estimated_hours from summed lesson durations
        updated_courses = 0
        for cid in touched_courses:
            course = LMSCourse.query.get(cid)
            if not course:
                continue
            total_min = sum(l.display_duration_minutes for l in course.lessons)
            hours = round(total_min / 60.0, 2)
            if float(course.estimated_hours or 0) != hours:
                course.estimated_hours = hours
                updated_courses += 1

        db.session.commit()
        log(
            f'Done. lessons_updated={ok} unchanged={skip} failed={fail} '
            f'courses_hours_updated={updated_courses}'
        )


if __name__ == '__main__':
    main()
