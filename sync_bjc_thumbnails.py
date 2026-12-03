# -*- coding: utf-8 -*-
"""
Scrape cover images from BJC Glass Micro-Learning cards, download locally
into static/uploads/lms/courses/, and attach to matching LMS courses.

Downloads happen immediately after each category page scrape (warm session)
to reduce Google 403 rate-limits. Falls back to YouTube / og:image when needed.

Usage:
  python sync_bjc_thumbnails.py
  python sync_bjc_thumbnails.py --only-missing
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
from urllib.parse import urlparse, parse_qs, quote

import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv

load_dotenv()
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

BASE = 'https://sites.google.com/view/bjcglassmicro-learning/'
SKIP_NAV = {'หน้าแรก'}
CACHE_PATH = os.path.join(os.path.dirname(__file__), 'bjc_thumbnails_map.json')
UPLOAD_REL = os.path.join('uploads', 'lms', 'courses')

HEADERS = {
    'User-Agent': (
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
        '(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36'
    ),
    'Accept-Language': 'th-TH,th;q=0.9,en;q=0.8',
    'Referer': 'https://sites.google.com/',
}
SESSION = requests.Session()
SESSION.headers.update(HEADERS)

BJC_CATEGORY_NAMES = [
    'ปฐมนิเทศพนักงานใหม่', 'นิยามของ Six Key', 'ด้านการสื่อสาร',
    'ด้านการวางแผนและการบริหารจัดการ', 'ด้านการทำงานเป็นทีม',
    'ด้านกลยุทธ์', 'ด้านการรับรู้เรื่องระหว่างประเทศ',
    'ด้านการบริหารจัดการตนเอง',
    'การพัฒนาอย่างยั่งยืน (Sustainable Development)',
    'เทคโนโลยีและการจัดการข้อมูล', 'หลักสูตรอื่นๆ',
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


def fetch(url: str, timeout: int = 45) -> str:
    r = SESSION.get(url, timeout=timeout, headers={'Referer': 'https://sites.google.com/'})
    r.raise_for_status()
    r.encoding = r.apparent_encoding or 'utf-8'
    return r.text


def resolve_url(href: str) -> str | None:
    if not href:
        return None
    if 'google.com/url' in href:
        qs = parse_qs(urlparse(href).query)
        for key in ('q', 'url'):
            if key in qs and qs[key]:
                return qs[key][0]
    return href


def normalize_title(title: str) -> str:
    t = re.sub(r'\s+', ' ', (title or '')).strip().lower()
    t = re.sub(r'\s+', ' ', t).strip()
    return t[:180]


def ascii_referer(url: str) -> str:
    """HTTP Referer must be latin-1 safe — encode non-ASCII path."""
    try:
        p = urlparse(url)
        path = quote(p.path, safe='/')
        return f'{p.scheme}://{p.netloc}{path}'
    except Exception:
        return 'https://sites.google.com/'


def extract_card_cover(card_node) -> str | None:
    if card_node is None:
        return None
    img = card_node.find('img', class_=re.compile(r'CENy8b'))
    if not img:
        img = card_node.find('img')
    if not img:
        return None
    src = (img.get('src') or '').strip()
    if not src:
        srcset = (img.get('srcset') or '').strip()
        if srcset:
            parts = [p.strip().split(' ')[0] for p in srcset.split(',') if p.strip()]
            src = parts[-1] if parts else ''
    if not src:
        return None
    if src.startswith('//'):
        src = 'https:' + src
    if 'googleusercontent.com' in src:
        if re.search(r'=[ws]\d+', src):
            src = re.sub(r'=[ws]\d+', '=w1280', src)
        else:
            src = src + '=w1280'
    return src


def parse_title_from_card(card_node) -> str:
    text = ' '.join(card_node.get_text(' ', strip=True).split())
    text = text.replace('คลิกเรียน', '').strip()
    m = re.search(r'เหมาะสำหรับ\s*[:：]', text)
    if m:
        text = text[: m.start()].strip()
    return re.sub(r'\s+', ' ', text).strip(' -–—|')


def scrape_page_covers(html: str, url: str, category: str) -> list[dict]:
    soup = BeautifulSoup(html, 'html.parser')
    items = []
    seen = set()

    for a in soup.find_all('a', href=True):
        label = ' '.join(a.get_text(' ', strip=True).split())
        aria = (a.get('aria-label') or '').strip()
        if label != 'คลิกเรียน' and aria != 'คลิกเรียน':
            continue

        node = a
        card = None
        for _ in range(12):
            node = node.parent
            if node is None:
                break
            t = ' '.join(node.get_text(' ', strip=True).split())
            if t.count('คลิกเรียน') == 1 and 'เหมาะสำหรับ' in t and 20 < len(t) < 400:
                card = node
                break
            if t.count('คลิกเรียน') == 1 and 20 < len(t) < 250:
                card = node
        if card is None:
            continue

        title = parse_title_from_card(card)
        cover = extract_card_cover(card)
        source = resolve_url(a.get('href'))
        if not title or not cover:
            continue
        key = (normalize_title(title), cover)
        if key in seen:
            continue
        seen.add(key)
        items.append({
            'title': title[:200],
            'title_key': normalize_title(title),
            'cover_url': cover,
            'source_url': source,
            'category': category,
            'page_url': url,
        })
    return items


def discover_categories() -> list[dict]:
    html = fetch(BASE)
    soup = BeautifulSoup(html, 'html.parser')
    cats = []
    seen = set()
    for a in soup.find_all('a', href=True):
        text = ' '.join(a.get_text(' ', strip=True).split())
        if not text or text in SKIP_NAV:
            continue
        href = a['href'].split('?')[0]
        if 'bjcglassmicro-learning' not in href:
            continue
        if 'aJHbb' not in ' '.join(a.get('class') or []):
            continue
        if text in seen:
            continue
        seen.add(text)
        if href.startswith('/'):
            href = 'https://sites.google.com' + href
        cats.append({'name': text, 'url': href})
    return cats


def discover_subpages(html: str, parent_url: str) -> list[dict]:
    soup = BeautifulSoup(html, 'html.parser')
    subs = []
    seen = set()
    main_names = set(BJC_CATEGORY_NAMES) | {'หน้าแรก'}
    for a in soup.find_all('a', href=True):
        if 'XqQF9c' not in ' '.join(a.get('class') or []):
            continue
        text = ' '.join(a.get_text(' ', strip=True).split())
        if not text or text in main_names:
            continue
        href = resolve_url(a['href']) or a['href']
        if href.startswith('/'):
            href = 'https://sites.google.com' + href
        href = href.split('?')[0]
        if href.rstrip('/') == parent_url.rstrip('/'):
            continue
        key = (text, href)
        if key in seen:
            continue
        seen.add(key)
        subs.append({'name': text, 'url': href})
    return subs


def guess_ext(content_type: str, content: bytes, url: str) -> str:
    ct = (content_type or '').lower()
    if content.startswith(b'\x89PNG'):
        return 'png'
    if content.startswith(b'\xff\xd8\xff'):
        return 'jpg'
    if content.startswith(b'GIF'):
        return 'gif'
    if content[:4] == b'RIFF' and b'WEBP' in content[:16]:
        return 'webp'
    if 'png' in ct:
        return 'png'
    if 'webp' in ct:
        return 'webp'
    if 'gif' in ct:
        return 'gif'
    return 'jpg'


def download_image(url: str, dest_dir: str, referer: str | None = None,
                   retries: int = 3) -> str | None:
    ref = ascii_referer(referer or 'https://sites.google.com/')
    candidates = [url]
    if 'googleusercontent.com' in url and '=w1280' in url:
        candidates.append(url.replace('=w1280', '=w800'))
        candidates.append(url.replace('=w1280', '=w640'))

    for attempt in range(retries):
        for candidate in candidates:
            try:
                r = SESSION.get(
                    candidate,
                    timeout=45,
                    headers={
                        'Referer': ref,
                        'Accept': 'image/avif,image/webp,image/apng,image/*,*/*;q=0.8',
                        'Sec-Fetch-Dest': 'image',
                        'Sec-Fetch-Mode': 'no-cors',
                        'Sec-Fetch-Site': 'cross-site',
                    },
                )
                if r.status_code == 403 or r.status_code == 429:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                if not r.ok or len(r.content) < 500:
                    continue
                ctype = r.headers.get('content-type', '')
                magic_ok = (
                    r.content.startswith(b'\xff\xd8\xff')
                    or r.content.startswith(b'\x89PNG')
                    or r.content.startswith(b'GIF')
                    or (r.content[:4] == b'RIFF' and b'WEBP' in r.content[:16])
                )
                if 'image' not in ctype and not magic_ok:
                    continue
                ext = guess_ext(ctype, r.content, candidate)
                digest = hashlib.sha1(url.encode('utf-8')).hexdigest()[:16]
                filename = f'bjc_{digest}.{ext}'
                os.makedirs(dest_dir, exist_ok=True)
                path = os.path.join(dest_dir, filename)
                with open(path, 'wb') as f:
                    f.write(r.content)
                return f'uploads/lms/courses/{filename}'.replace('\\', '/')
            except Exception:
                time.sleep(0.5)
        time.sleep(1.0 * (attempt + 1))
    return None


def youtube_thumb_url(source_url: str | None) -> str | None:
    if not source_url:
        return None
    m = re.search(r'(?:v=|/embed/|youtu\.be/|shorts/)([A-Za-z0-9_-]{11})', source_url)
    if not m:
        return None
    return f'https://i.ytimg.com/vi/{m.group(1)}/hqdefault.jpg'


def fetch_og_image(page_url: str) -> str | None:
    if not page_url or not page_url.startswith('http'):
        return None
    try:
        html = SESSION.get(page_url, timeout=20, headers={'Referer': 'https://sites.google.com/'}).text
        soup = BeautifulSoup(html, 'html.parser')
        for prop in ('og:image', 'twitter:image'):
            tag = soup.find('meta', property=prop) or soup.find('meta', attrs={'name': prop})
            if tag and tag.get('content'):
                src = tag['content'].strip()
                if src.startswith('//'):
                    src = 'https:' + src
                return src
    except Exception:
        return None
    return None


def download_with_fallbacks(item: dict, dest_dir: str) -> str | None:
    # 1) Google Sites card cover
    local = download_image(item['cover_url'], dest_dir, referer=item.get('page_url'))
    if local:
        return local
    # 2) YouTube thumbnail
    yt = youtube_thumb_url(item.get('source_url'))
    if yt:
        local = download_image(yt, dest_dir, referer='https://www.youtube.com/')
        if local:
            return local
    # 3) og:image from destination
    og = fetch_og_image(item.get('source_url') or '')
    if og:
        local = download_image(og, dest_dir, referer=item.get('source_url'))
        if local:
            return local
    return None


def existing_local(url: str, dest_dir: str) -> str | None:
    if not url:
        return None
    digest = hashlib.sha1(url.encode('utf-8')).hexdigest()[:16]
    for ext in ('jpg', 'jpeg', 'png', 'webp', 'gif'):
        fn = f'bjc_{digest}.{ext}'
        if os.path.isfile(os.path.join(dest_dir, fn)):
            return f'uploads/lms/courses/{fn}'.replace('\\', '/')
    return None


def download_cached(item: dict, dest_dir: str) -> str | None:
    """Prefer YouTube posters (fast/reliable), then already-downloaded files, then Sites covers."""
    yt = youtube_thumb_url(item.get('source_url'))
    if yt:
        local = existing_local(yt, dest_dir)
        if local:
            return local
        local = download_image(yt, dest_dir, referer='https://www.youtube.com/', retries=1)
        if local:
            return local
    cover = item.get('cover_url') or ''
    local = existing_local(cover, dest_dir)
    if local:
        return local
    if cover:
        local = download_image(cover, dest_dir, referer=item.get('page_url'), retries=1)
        if local:
            return local
    og = fetch_og_image(item.get('source_url') or '')
    if og:
        local = existing_local(og, dest_dir)
        if local:
            return local
        local = download_image(og, dest_dir, referer=item.get('source_url'), retries=1)
        if local:
            return local
    return None


SEED_PATH = os.path.join(os.path.dirname(__file__), 'bjc_micro_learning_data.json')


def load_cover_items() -> list[dict]:
    items: list[dict] = []
    seen: set[str] = set()

    def add_item(it: dict):
        key = it.get('title_key') or normalize_title(it.get('title') or '')
        if not key or key in seen:
            return
        cover = it.get('cover_url') or it.get('thumbnail_url')
        if not cover:
            return
        seen.add(key)
        items.append({
            'title': (it.get('title') or '')[:200],
            'title_key': key,
            'cover_url': cover,
            'source_url': it.get('source_url'),
            'category': it.get('category'),
            'page_url': it.get('page_url') or it.get('category_url') or BASE,
        })

    if os.path.isfile(CACHE_PATH):
        with open(CACHE_PATH, encoding='utf-8') as f:
            for it in json.load(f):
                add_item(it)
    if os.path.isfile(SEED_PATH):
        with open(SEED_PATH, encoding='utf-8') as f:
            data = json.load(f)
        for card in data.get('courses') or []:
            add_item(card)
    return items


def find_lesson(by_key: dict, title_key: str):
    if title_key in by_key:
        return by_key[title_key]
    for k, les in by_key.items():
        if k.startswith(title_key[:40]) or title_key.startswith(k[:40]):
            return les
        if title_key in k or k in title_key:
            return les
    return None


def process_lessons(items: list[dict], lessons, dest_dir: str, db, only_missing: bool) -> tuple[int, int, int]:
    by_key = {normalize_title(l.title): l for l in lessons}
    updated = skipped = missing = 0
    for item in items:
        if item.get('is_category_hero'):
            continue
        lesson = find_lesson(by_key, item.get('title_key') or '')
        if not lesson:
            missing += 1
            continue
        if only_missing and lesson.thumbnail_url and str(lesson.thumbnail_url).startswith('uploads/lms/'):
            skipped += 1
            continue
        local = download_cached(item, dest_dir)
        if not local:
            missing += 1
            log(f'  DL fail: {(item.get("title") or "")[:60]}')
            continue
        if lesson.thumbnail_url != local:
            lesson.thumbnail_url = local
            updated += 1
            log(f'  lesson OK: {lesson.title[:55]}')
        else:
            skipped += 1
        if updated and updated % 5 == 0:
            db.session.commit()
        time.sleep(0.05)
    return updated, skipped, missing


def fallback_unmatched_lessons(lessons, dest_dir: str, db, only_missing: bool) -> tuple[int, int]:
    updated = missing = 0
    for lesson in lessons:
        if lesson.thumbnail_url and str(lesson.thumbnail_url).startswith('uploads/lms/'):
            continue
        if only_missing and lesson.thumbnail_url:
            continue
        source = lesson.video_url or lesson.external_url
        local = None
        yt = youtube_thumb_url(source)
        if yt:
            local = existing_local(yt, dest_dir) or download_image(
                yt, dest_dir, referer='https://www.youtube.com/'
            )
        if not local and source and str(source).startswith('http'):
            og = fetch_og_image(source)
            if og:
                local = existing_local(og, dest_dir) or download_image(og, dest_dir, referer=source)
        if local:
            lesson.thumbnail_url = local
            updated += 1
            log(f'  fallback OK: {lesson.title[:55]}')
        else:
            missing += 1
        time.sleep(0.05)
    if updated:
        db.session.commit()
    return updated, missing


def fill_course_covers(courses, only_missing: bool) -> int:
    n = 0
    for course in courses:
        if only_missing and course.thumbnail_url:
            continue
        ordered = sorted(course.lessons, key=lambda l: (l.order_index or 0, l.id or 0))
        thumb = next((l.thumbnail_url for l in ordered if l.thumbnail_url and str(l.thumbnail_url).startswith('uploads/')), None)
        if thumb and course.thumbnail_url != thumb:
            course.thumbnail_url = thumb
            n += 1
            log(f'  course cover: {course.title[:55]}')
    return n


def find_course(course_list, title_key: str):
    # exact
    for c in course_list:
        if normalize_title(c.title) == title_key:
            return c
    # fuzzy
    for c in course_list:
        k = normalize_title(c.title)
        if k.startswith(title_key[:40]) or title_key.startswith(k[:40]):
            return c
        if title_key in k or k in title_key:
            return c
    return None


def process_items(items: list[dict], courses, dest_dir: str, db, only_missing: bool) -> tuple[int, int, int]:
    updated = missing = skipped = 0
    for item in items:
        if item.get('is_category_hero'):
            continue
        course = find_course(courses, item['title_key'])
        if not course:
            missing += 1
            continue

        if only_missing and course.thumbnail_url and str(course.thumbnail_url).startswith('uploads/lms/courses/bjc_'):
            skipped += 1
            continue

        local = download_cached(item, dest_dir)
        if not local:
            missing += 1
            log(f'  DL fail: {item["title"][:60]}')
            continue

        if course.thumbnail_url != local:
            course.thumbnail_url = local
            updated += 1
            log(f'  OK: {course.title[:55]}')
        else:
            skipped += 1

        if updated and updated % 5 == 0:
            db.session.commit()
        time.sleep(0.35)

    return updated, skipped, missing


def scrape_cover_map(courses, dest_dir, db, only_missing: bool) -> list[dict]:
    all_map: list[dict] = []
    try:
        fetch(BASE)
        time.sleep(1)
    except Exception as exc:
        log(f'Home fetch warn: {exc}')

    cats = discover_categories()
    for cat in cats:
        log(f'Page: {cat["name"]}')
        try:
            html = fetch(cat['url'])
        except Exception as exc:
            log(f'  page fail: {exc}')
            time.sleep(2)
            continue

        if cat['name'] == 'นิยามของ Six Key':
            soup = BeautifulSoup(html, 'html.parser')
            hero = soup.find('img', class_=re.compile(r'CENy8b'))
            if hero and hero.get('src'):
                src = hero['src']
                if 'googleusercontent.com' in src and not re.search(r'=[ws]\d+', src):
                    src += '=w1280'
                six_courses = [c for c in courses if c.category and c.category.name == 'นิยามของ Six Key']
                local = download_image(src, dest_dir, referer=cat['url'])
                if not local:
                    local = download_with_fallbacks({
                        'cover_url': src, 'source_url': cat['url'], 'page_url': cat['url'], 'title': 'six',
                    }, dest_dir)
                if local:
                    for c in six_courses:
                        if only_missing and c.thumbnail_url:
                            continue
                        c.thumbnail_url = local
                    db.session.commit()
                    log(f'  Six Key hero applied to {len(six_courses)} courses')
            time.sleep(1.2)
            continue

        if cat['name'] == 'หลักสูตรอื่นๆ':
            all_map.extend(scrape_page_covers(html, cat['url'], cat['name']))
            for sub in discover_subpages(html, cat['url']):
                log(f'  sub: {sub["name"]}')
                try:
                    sub_html = fetch(sub['url'])
                    sub_items = scrape_page_covers(sub_html, sub['url'], cat['name'])
                    log(f'    cards={len(sub_items)}')
                    all_map.extend(sub_items)
                except Exception as exc:
                    log(f'    fail {exc}')
                time.sleep(1.5)
        else:
            page_items = scrape_page_covers(html, cat['url'], cat['name'])
            log(f'  cards={len(page_items)}')
            all_map.extend(page_items)
        time.sleep(1.2)

    seen = set()
    uniq = []
    for it in all_map:
        key = it.get('title_key')
        if not key or key in seen:
            continue
        seen.add(key)
        uniq.append(it)
    with open(CACHE_PATH, 'w', encoding='utf-8') as f:
        json.dump(uniq, f, ensure_ascii=False, indent=2)
    log(f'Saved cover map: {len(uniq)} items')
    return uniq


def run(only_missing: bool = False, rescrape: bool = False) -> None:
    from app import create_app, db
    from app.models import LMSCourse, LMSCategory, LMSLesson

    app = create_app()
    with app.app_context():
        dest_dir = os.path.join(app.static_folder, UPLOAD_REL)
        os.makedirs(dest_dir, exist_ok=True)

        cat_rows = LMSCategory.query.filter(LMSCategory.name.in_(BJC_CATEGORY_NAMES)).all()
        cat_ids = {c.id for c in cat_rows}
        courses = LMSCourse.query.filter(LMSCourse.category_id.in_(cat_ids)).all()
        lessons = LMSLesson.query.join(LMSCourse).filter(LMSCourse.category_id.in_(cat_ids)).all()
        log(f'BJC courses={len(courses)} lessons={len(lessons)}')

        if rescrape:
            scrape_cover_map(courses, dest_dir, db, only_missing)

        items = load_cover_items()
        log(f'Cover map items: {len(items)}')
        u, s, m = process_lessons(items, lessons, dest_dir, db, only_missing)
        log(f'Lesson covers: updated={u} skipped={s} unmatched/fail={m}')
        db.session.commit()

        fu, fm = fallback_unmatched_lessons(lessons, dest_dir, db, only_missing)
        log(f'Lesson fallback: updated={fu} still_missing={fm}')

        # Refresh after assignment
        courses = LMSCourse.query.filter(LMSCourse.category_id.in_(cat_ids)).all()
        cn = fill_course_covers(courses, only_missing)
        db.session.commit()

        bjc_lesson_ids = [l.id for l in lessons]
        other_q = LMSLesson.query
        if bjc_lesson_ids:
            other_q = other_q.filter(~LMSLesson.id.in_(bjc_lesson_ids))
        other_lessons = other_q.all()
        if other_lessons:
            ou, om = fallback_unmatched_lessons(other_lessons, dest_dir, db, True)
            log(f'Other lessons fallback: updated={ou} still_missing={om}')
        oc = fill_course_covers(LMSCourse.query.all(), True)
        db.session.commit()
        if oc:
            log(f'Other course covers filled={oc}')

        with_course = LMSCourse.query.filter(
            LMSCourse.category_id.in_(cat_ids),
            LMSCourse.thumbnail_url.isnot(None),
        ).count()
        with_lesson = LMSLesson.query.join(LMSCourse).filter(
            LMSCourse.category_id.in_(cat_ids),
            LMSLesson.thumbnail_url.isnot(None),
        ).count()
        log(f'Done. course_covers={cn} courses_with_thumb={with_course}/{len(courses)} '
            f'lessons_with_thumb={with_lesson}/{len(lessons)}')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--only-missing', action='store_true',
                        help='Skip lessons/courses that already have a thumbnail')
    parser.add_argument('--rescrape', action='store_true',
                        help='Re-scrape Google Sites cards before downloading')
    args = parser.parse_args()
    run(only_missing=args.only_missing, rescrape=args.rescrape)


if __name__ == '__main__':
    main()
