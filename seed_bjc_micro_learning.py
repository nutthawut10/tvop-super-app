# -*- coding: utf-8 -*-
"""
Scrape BJC Glass Micro-Learning (Google Sites) and seed into LMS.

Source: https://sites.google.com/view/bjcglassmicro-learning/
Categories follow the left navigation (Six Key + other curricula).

Usage:
  python seed_bjc_micro_learning.py              # scrape + seed
  python seed_bjc_micro_learning.py --scrape-only
  python seed_bjc_micro_learning.py --seed-only
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from html import unescape
from urllib.parse import urlparse, parse_qs, unquote

import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv

load_dotenv()

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

BASE = 'https://sites.google.com/view/bjcglassmicro-learning/'
CACHE_PATH = os.path.join(os.path.dirname(__file__), 'bjc_micro_learning_data.json')
HEADERS = {
    'User-Agent': (
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
        '(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36'
    ),
    'Accept-Language': 'th-TH,th;q=0.9,en;q=0.8',
}

# Skip home page — not a course catalog
SKIP_NAV = {'หน้าแรก'}

CATEGORY_META = {
    'ปฐมนิเทศพนักงานใหม่': {
        'icon': 'fas fa-user-plus', 'color': '#0ea5e9',
        'description': 'หลักสูตรปฐมนิเทศสำหรับพนักงานใหม่',
    },
    'นิยามของ Six Key': {
        'icon': 'fas fa-key', 'color': '#6366f1',
        'description': 'นิยามและกรอบความสามารถ Six Key ขององค์กร',
    },
    'ด้านการสื่อสาร': {
        'icon': 'fas fa-comments', 'color': '#8b5cf6',
        'description': 'ทักษะการสื่อสารในองค์กรและการนำเสนอ',
    },
    'ด้านการวางแผนและการบริหารจัดการ': {
        'icon': 'fas fa-tasks', 'color': '#f59e0b',
        'description': 'การวางแผน บริหารจัดการ และขับเคลื่อนงาน',
    },
    'ด้านการทำงานเป็นทีม': {
        'icon': 'fas fa-users', 'color': '#10b981',
        'description': 'การทำงานเป็นทีม ความร่วมมือ และภาวะผู้นำทีม',
    },
    'ด้านกลยุทธ์': {
        'icon': 'fas fa-chess', 'color': '#ef4444',
        'description': 'การคิดเชิงกลยุทธ์และการแข่งขันทางธุรกิจ',
    },
    'ด้านการรับรู้เรื่องระหว่างประเทศ': {
        'icon': 'fas fa-globe-asia', 'color': '#06b6d4',
        'description': 'ความเข้าใจบริบทระหว่างประเทศและวัฒนธรรม',
    },
    'ด้านการบริหารจัดการตนเอง': {
        'icon': 'fas fa-user-check', 'color': '#ec4899',
        'description': 'การบริหารตนเอง ความรับผิดชอบ และการพัฒนาตัวเอง',
    },
    'การพัฒนาอย่างยั่งยืน (Sustainable Development)': {
        'icon': 'fas fa-leaf', 'color': '#22c55e',
        'description': 'ความยั่งยืน สิ่งแวดล้อม และความรับผิดชอบต่อสังคม',
    },
    'เทคโนโลยีและการจัดการข้อมูล': {
        'icon': 'fas fa-database', 'color': '#3b82f6',
        'description': 'เทคโนโลยีดิจิทัลและการจัดการข้อมูล',
    },
    'หลักสูตรอื่นๆ': {
        'icon': 'fas fa-graduation-cap', 'color': '#64748b',
        'description': 'หลักสูตรเสริมและหัวข้อการเรียนรู้อื่นๆ',
    },
}

SESSION = requests.Session()
SESSION.headers.update(HEADERS)


def log(msg: str) -> None:
    # Avoid Windows console encoding crashes (cp1252)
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
    r = SESSION.get(url, timeout=timeout)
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


def youtube_id(url: str | None) -> str | None:
    if not url:
        return None
    m = re.search(r'(?:v=|/embed/|youtu\.be/|shorts/)([A-Za-z0-9_-]{11})', url)
    return m.group(1) if m else None


def is_youtube(url: str | None) -> bool:
    if not url:
        return False
    u = url.lower()
    return 'youtube.com' in u or 'youtu.be' in u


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
        # Nav items use class aJHbb
        classes = ' '.join(a.get('class') or [])
        if 'aJHbb' not in classes:
            continue
        if text in seen:
            continue
        seen.add(text)
        # Prefer absolute
        if href.startswith('/'):
            href = 'https://sites.google.com' + href
        cats.append({'name': text, 'url': href})
    return cats


def parse_card_node(node, link_a) -> dict | None:
    text = ' '.join(node.get_text(' ', strip=True).split())
    text = text.replace('คลิกเรียน', '').strip()
    if not text:
        return None

    audience = ''
    title = text
    m = re.search(r'เหมาะสำหรับ\s*[:：]\s*(.+)$', text)
    if m:
        audience = re.sub(r'\s+', ' ', m.group(1)).strip()
        title = text[: m.start()].strip()
    title = re.sub(r'\s+', ' ', title).strip(' -–—|')
    if not title or len(title) < 3:
        return None

    video_url = resolve_url(link_a.get('href'))
    # Prefer Google Sites card poster (class CENy8b) — keep full URL incl. =w1280
    thumb = None
    img = node.find('img', class_=re.compile(r'CENy8b')) or node.find('img')
    if img and img.get('src'):
        thumb = img['src'].strip()
        if thumb.startswith('//'):
            thumb = 'https:' + thumb
        if 'googleusercontent.com' in thumb and '=w' not in thumb and '=s' not in thumb:
            thumb += '=w1280'

    yt = youtube_id(video_url)
    if yt and not thumb:
        thumb = f'https://img.youtube.com/vi/{yt}/hqdefault.jpg'

    return {
        'title': title[:200],
        'audience': audience[:200],
        'source_url': video_url,
        'youtube_id': yt,
        'thumbnail_url': thumb,
        'is_video': bool(yt) or is_youtube(video_url),
    }


def scrape_click_cards(html: str, category_name: str, category_url: str) -> list[dict]:
    soup = BeautifulSoup(html, 'html.parser')
    cards = []
    seen_keys = set()

    for a in soup.find_all('a', href=True):
        label = ' '.join(a.get_text(' ', strip=True).split())
        aria = (a.get('aria-label') or '').strip()
        if label != 'คลิกเรียน' and aria != 'คลิกเรียน':
            continue

        # Climb to smallest parent that contains title + audience for THIS button only
        node = a
        card_node = None
        for _ in range(12):
            node = node.parent
            if node is None:
                break
            t = ' '.join(node.get_text(' ', strip=True).split())
            if t.count('คลิกเรียน') == 1 and 'เหมาะสำหรับ' in t and 20 < len(t) < 400:
                card_node = node
                break
            if t.count('คลิกเรียน') == 1 and 20 < len(t) < 250:
                card_node = node

        if card_node is None:
            continue

        card = parse_card_node(card_node, a)
        if not card:
            continue
        key = (card['title'], card['source_url'])
        if key in seen_keys:
            continue
        seen_keys.add(key)
        card['category'] = category_name
        card['category_url'] = category_url
        cards.append(card)

    return cards


SIX_KEY_DEFS = [
    {
        'en': 'Communication Competency',
        'th': 'ความสามารถในการสื่อสาร',
        'aliases': ['Communication Competency'],
    },
    {
        'en': 'Planning and Administration Competency',
        'th': 'ความสามารถในการวางแผนและการบริหารจัดการ',
        'aliases': ['Planning and Administration Competency'],
    },
    {
        'en': 'Teamwork Competency',
        'th': 'ความสามารถในการทำงานเป็นทีม',
        'aliases': ['Teamwork Competency'],
    },
    {
        'en': 'Strategic Action Competency',
        'th': 'ความสามารถเชิงกลยุทธ์',
        'aliases': ['Strategic Action Competency'],
    },
    {
        'en': 'Global Awareness Competency',
        'th': 'ความสามารถในการรับรู้เรื่องระหว่างประเทศ',
        'aliases': ['Global Awareness Competency'],
    },
    {
        'en': 'Self-Management Competency',
        'th': 'ความสามารถในการบริหารจัดการตนเอง',
        'aliases': ['Self-Management Competency'],
    },
]


def scrape_six_key_definitions(cat: dict) -> list[dict]:
    """นิยามของ Six Key is an article page (no คลิกเรียน buttons)."""
    html = fetch(cat['url'])
    soup = BeautifulSoup(html, 'html.parser')
    full_text = soup.get_text('\n', strip=True)
    cards = []

    for i, item in enumerate(SIX_KEY_DEFS):
        # Find paragraph after the English heading
        pattern = re.compile(
            re.escape(item['en']) + r'.*?\n(?:\([^)]+\)\n)?(.+?)(?=\n(?:'
            + '|'.join(re.escape(x['en']) for x in SIX_KEY_DEFS)
            + r'|สอบถามเพิ่มเติม)|$)',
            re.S,
        )
        m = pattern.search(full_text)
        body = clean_meta(m.group(1) if m else '', 1200)
        title = f"{item['en']} ({item['th']})"
        desc = body or f"นิยาม {item['en']} — {item['th']} ตามกรอบ Six Key Managerial Competencies"
        cards.append({
            'title': title[:200],
            'audience': 'ผู้จัดการ หัวหน้างาน พนักงานทุกระดับ',
            'source_url': cat['url'],
            'youtube_id': None,
            'thumbnail_url': None,
            'is_video': False,
            'is_article': True,
            'article_body': desc,
            'category': cat['name'],
            'category_url': cat['url'],
            'description': (
                f"นิยาม Six Key: {title}\n\n{desc}\n\n"
                f"แหล่งที่มา: {cat['url']}"
            ),
            'short_description': f"นิยาม {item['th']} ตามกรอบ Six Key Managerial Competencies"[:300],
            'lesson_description': desc,
        })
    return cards


def discover_subpages(html: str, parent_url: str) -> list[dict]:
    """Find child pages under หลักสูตรอื่นๆ (class XqQF9c links)."""
    soup = BeautifulSoup(html, 'html.parser')
    subs = []
    seen = set()
    for a in soup.find_all('a', href=True):
        classes = ' '.join(a.get('class') or [])
        if 'XqQF9c' not in classes:
            continue
        text = ' '.join(a.get_text(' ', strip=True).split())
        if not text:
            continue
        href = resolve_url(a['href']) or a['href']
        if href.startswith('/'):
            href = 'https://sites.google.com' + href
        href = href.split('?')[0]
        # Skip nav back to main orientation already covered
        if href.rstrip('/') == parent_url.rstrip('/'):
            continue
        if text in SKIP_NAV:
            continue
        key = (text, href)
        if key in seen:
            continue
        seen.add(key)
        subs.append({'name': text, 'url': href})
    return subs


def scrape_category(cat: dict) -> list[dict]:
    if cat['name'] == 'นิยามของ Six Key':
        return scrape_six_key_definitions(cat)

    html = fetch(cat['url'])
    cards = scrape_click_cards(html, cat['name'], cat['url'])

    # หลักสูตรอื่นๆ has nested subpages — scrape each
    if cat['name'] == 'หลักสูตรอื่นๆ' or (not cards and '/หลกสตรอนๆ' in cat['url']):
        subs = discover_subpages(html, cat['url'])
        main_cat_names = set(CATEGORY_META.keys()) | {'หน้าแรก'}
        for sub in subs:
            # Already covered as a top-level category
            if sub['name'] in main_cat_names:
                log(f'  subpage skip (top-level): {sub["name"]}')
                continue
            log(f'  subpage: {sub["name"]}')
            try:
                sub_html = fetch(sub['url'])
            except Exception as exc:
                log(f'    skip ({exc})')
                # Still keep as external link course
                cards.append({
                    'title': sub['name'][:200],
                    'audience': 'พนักงานทุกระดับ',
                    'source_url': sub['url'],
                    'youtube_id': None,
                    'thumbnail_url': None,
                    'is_video': False,
                    'category': cat['name'],
                    'category_url': cat['url'],
                })
                continue

            sub_cards = scrape_click_cards(sub_html, cat['name'], sub['url'])
            if sub_cards:
                log(f'    -> {len(sub_cards)} items')
                cards.extend(sub_cards)
            else:
                # No lesson buttons — keep the subpage itself as a link course
                cards.append({
                    'title': sub['name'][:200],
                    'audience': 'พนักงานทุกระดับ',
                    'source_url': sub['url'],
                    'youtube_id': None,
                    'thumbnail_url': None,
                    'is_video': False,
                    'category': cat['name'],
                    'category_url': cat['url'],
                })
                log('    -> link page')
            time.sleep(0.25)

    return cards


def clean_meta(text: str | None, limit: int = 600) -> str:
    if not text:
        return ''
    text = unescape(text)
    text = re.sub(r'\s+', ' ', text).strip()
    return text[:limit]


def fetch_youtube_meta(yt: str) -> dict:
    """oEmbed + watch-page meta for description."""
    meta = {'title': '', 'description': '', 'author': '', 'thumbnail': f'https://img.youtube.com/vi/{yt}/hqdefault.jpg'}
    try:
        o = SESSION.get(
            'https://www.youtube.com/oembed',
            params={'url': f'https://www.youtube.com/watch?v={yt}', 'format': 'json'},
            timeout=15,
        )
        if o.ok:
            data = o.json()
            meta['title'] = data.get('title') or ''
            meta['author'] = data.get('author_name') or ''
            if data.get('thumbnail_url'):
                meta['thumbnail'] = data['thumbnail_url']
    except Exception:
        pass

    try:
        html = fetch(f'https://www.youtube.com/watch?v={yt}', timeout=20)
        # shortDescription in ytInitialPlayerResponse (JSON string escapes)
        m = re.search(r'"shortDescription":"(.*?)"(?:,|})', html)
        if m:
            raw = m.group(1)
            try:
                desc = json.loads(f'"{raw}"')
            except Exception:
                desc = (
                    raw.replace('\\n', '\n')
                       .replace('\\"', '"')
                       .replace('\\\\', '\\')
                )
                # Decode \uXXXX sequences without breaking UTF-8 Thai
                desc = re.sub(
                    r'\\u([0-9a-fA-F]{4})',
                    lambda x: chr(int(x.group(1), 16)),
                    desc,
                )
            meta['description'] = clean_meta(desc, 800)
        if not meta['description']:
            m2 = re.search(
                r'<meta\s+(?:name|property)="(?:og:)?description"\s+content="([^"]*)"',
                html, re.I,
            )
            if m2:
                meta['description'] = clean_meta(unescape(m2.group(1)), 800)
    except Exception:
        pass
    return meta


def fetch_page_meta(url: str) -> dict:
    meta = {'title': '', 'description': '', 'author': '', 'thumbnail': ''}
    try:
        html = fetch(url, timeout=20)
        soup = BeautifulSoup(html, 'html.parser')
        if soup.title:
            meta['title'] = clean_meta(soup.title.get_text(), 200)
        for prop in ('og:description', 'twitter:description'):
            tag = soup.find('meta', property=prop) or soup.find('meta', attrs={'name': prop})
            if tag and tag.get('content'):
                meta['description'] = clean_meta(tag['content'], 800)
                break
        if not meta['description']:
            tag = soup.find('meta', attrs={'name': 'description'})
            if tag and tag.get('content'):
                meta['description'] = clean_meta(tag['content'], 800)
        for prop in ('og:image', 'twitter:image'):
            tag = soup.find('meta', property=prop) or soup.find('meta', attrs={'name': prop})
            if tag and tag.get('content'):
                meta['thumbnail'] = tag['content']
                break
        # First meaningful paragraph as fallback
        if not meta['description']:
            for p in soup.find_all('p'):
                t = clean_meta(p.get_text(' ', strip=True), 500)
                if len(t) > 60:
                    meta['description'] = t
                    break
    except Exception:
        pass
    return meta


def build_description(card: dict, remote: dict) -> tuple[str, str]:
    """Return (full_description, short_description)."""
    parts = []
    parts.append(f"หลักสูตร Micro Learning: {card['title']}")
    if card.get('audience'):
        parts.append(f"เหมาะสำหรับ: {card['audience']}")
    if remote.get('author'):
        parts.append(f"แหล่งที่มา / วิทยากร: {remote['author']}")

    body = remote.get('description') or ''
    if body:
        parts.append('')
        parts.append(body)
    else:
        # Synthesize a useful Thai description from title + category + audience
        parts.append('')
        parts.append(
            f"บทเรียนในหมวด「{card['category']}」จาก BJC Glass Micro-Learning "
            f"ครอบคลุมหัวข้อ「{card['title']}」"
            + (f" เหมาะสำหรับ{card['audience']}" if card.get('audience') else '')
            + " ผู้เรียนสามารถศึกษาเนื้อหาจากสื่อต้นทางผ่านลิงก์ในบทเรียน "
            "แล้วนำแนวคิดไปประยุกต์ใช้ในงานประจำวันได้ทันที"
        )

    if card.get('source_url'):
        parts.append('')
        parts.append(f"ลิงก์ต้นทาง: {card['source_url']}")

    full = '\n'.join(parts).strip()
    short_bits = [card['title']]
    if card.get('audience'):
        short_bits.append(f"เหมาะสำหรับ {card['audience']}")
    short = ' — '.join(short_bits)
    if len(short) > 280:
        short = short[:277] + '...'
    return full, short


def enrich_cards(cards: list[dict]) -> list[dict]:
    total = len(cards)
    for i, card in enumerate(cards, 1):
        # Already fully described (e.g. Six Key definitions)
        if card.get('description') and card.get('short_description') and card.get('is_article'):
            log(f'  [{i}/{total}] skip enrich (article): {card["title"][:60]}')
            continue

        log(f'  [{i}/{total}] enrich: {card["title"][:60]}')
        remote = {'title': '', 'description': '', 'author': '', 'thumbnail': ''}
        if card.get('youtube_id'):
            remote = fetch_youtube_meta(card['youtube_id'])
        elif card.get('source_url'):
            remote = fetch_page_meta(card['source_url'])

        full, short = build_description(card, remote)
        card['description'] = full
        card['short_description'] = short
        card['lesson_description'] = (
            remote.get('description')
            or card.get('article_body')
            or f"เรียนรู้หัวข้อ「{card['title']}」ในหมวด {card['category']}"
              + (f" (เหมาะสำหรับ {card['audience']})" if card.get('audience') else '')
        )
        if remote.get('thumbnail') and not card.get('thumbnail_url'):
            card['thumbnail_url'] = remote['thumbnail']
        if remote.get('author'):
            card['author'] = remote['author']
        time.sleep(0.15)  # be polite
    return cards


def scrape_all(enrich: bool = True) -> dict:
    log('Discovering categories...')
    cats = discover_categories()
    log(f'Found {len(cats)} categories')

    all_cards: list[dict] = []
    by_cat: dict[str, int] = {}
    for cat in cats:
        log(f'Scraping: {cat["name"]}')
        cards = scrape_category(cat)
        by_cat[cat['name']] = len(cards)
        log(f'  -> {len(cards)} items')
        all_cards.extend(cards)
        time.sleep(0.3)

    if enrich:
        log(f'Enriching descriptions for {len(all_cards)} items...')
        enrich_cards(all_cards)

    payload = {
        'source': BASE,
        'scraped_at': time.strftime('%Y-%m-%d %H:%M:%S'),
        'categories': cats,
        'counts': by_cat,
        'total': len(all_cards),
        'courses': all_cards,
    }
    with open(CACHE_PATH, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    log(f'Saved cache -> {CACHE_PATH} (total={len(all_cards)})')
    return payload


def difficulty_for(audience: str) -> str:
    a = audience or ''
    if any(k in a for k in ('ผู้จัดการ', 'หัวหน้า', 'ผู้บริหาร', 'CEO')):
        return 'intermediate'
    return 'beginner'


def seed_to_db(payload: dict) -> None:
    from app import create_app, db
    from app.models import LMSCategory, LMSCourse, LMSLesson
    from app.lms_video import normalize_video_url, detect_video_type

    app = create_app()
    with app.app_context():
        # Ensure categories
        cat_ids: dict[str, int] = {}
        order = 0
        for cat in payload['categories']:
            name = cat['name']
            if name in SKIP_NAV:
                continue
            meta = CATEGORY_META.get(name, {
                'icon': 'fas fa-book',
                'color': '#6366f1',
                'description': f'หลักสูตร {name} จาก BJC Glass Micro-Learning',
            })
            row = LMSCategory.query.filter_by(name=name).first()
            if not row:
                row = LMSCategory(
                    name=name,
                    description=meta['description'],
                    icon=meta['icon'],
                    color=meta['color'],
                    order_index=order,
                    is_active=True,
                )
                db.session.add(row)
                db.session.flush()
                log(f'Created category: {name}')
            else:
                row.description = meta['description']
                row.icon = meta['icon']
                row.color = meta['color']
                row.order_index = order
                row.is_active = True
                log(f'Updated category: {name}')
            cat_ids[name] = row.id
            order += 1

        created = updated = 0
        for idx, item in enumerate(payload['courses']):
            title = item['title']
            cat_id = cat_ids.get(item['category'])
            course = LMSCourse.query.filter_by(title=title, category_id=cat_id).first()
            if not course:
                # fallback: title only within any BJC category
                course = LMSCourse.query.filter_by(title=title).first()

            thumb = item.get('thumbnail_url')
            short = item.get('short_description') or title
            desc = item.get('description') or short
            diff = difficulty_for(item.get('audience') or '')

            if course:
                course.description = desc
                course.short_description = short[:300]
                course.thumbnail_url = thumb or course.thumbnail_url
                course.category_id = cat_id or course.category_id
                course.difficulty = diff
                course.is_published = True
                course.estimated_hours = max(float(course.estimated_hours or 0), 0.25)
                updated += 1
            else:
                course = LMSCourse(
                    title=title,
                    description=desc,
                    short_description=short[:300],
                    thumbnail_url=thumb,
                    category_id=cat_id,
                    difficulty=diff,
                    estimated_hours=0.25,
                    is_published=True,
                    is_featured=(idx < 6 and item['category'] == 'ด้านการทำงานเป็นทีม'),
                )
                db.session.add(course)
                db.session.flush()
                created += 1

            # One lesson per source item
            source = item.get('source_url') or ''
            lesson = LMSLesson.query.filter_by(course_id=course.id, order_index=0).first()
            lesson_title = title[:200]
            lesson_desc = item.get('lesson_description') or desc
            article_body = item.get('article_body')

            if item.get('is_article') or article_body:
                vurl, vtype = None, None
                content_type = 'article'
                external = source or None
            elif item.get('is_video') and source:
                vurl, vtype = normalize_video_url(source, 'youtube')
                content_type = 'video'
                external = None
            elif source:
                # External article / podcast / LMS link
                vurl, vtype = None, None
                content_type = 'link'
                external = source
            else:
                vurl, vtype = None, None
                content_type = 'article'
                external = None

            if lesson:
                lesson.title = lesson_title
                lesson.description = lesson_desc
                lesson.content_type = content_type
                lesson.video_url = vurl
                lesson.video_type = vtype or 'youtube'
                lesson.external_url = external
                lesson.article_body = article_body or lesson.article_body
                lesson.is_preview = True
                lesson.duration_minutes = max(int(lesson.duration_minutes or 0), 15)
            else:
                lesson = LMSLesson(
                    course_id=course.id,
                    title=lesson_title,
                    description=lesson_desc,
                    content_type=content_type,
                    video_url=vurl,
                    video_type=vtype or 'youtube',
                    external_url=external,
                    article_body=article_body,
                    duration_minutes=15,
                    order_index=0,
                    is_preview=True,
                )
                db.session.add(lesson)

            if (created + updated) % 25 == 0:
                db.session.commit()

        db.session.commit()
        log(f'Seed done. courses created={created} updated={updated} total_items={len(payload["courses"])}')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--scrape-only', action='store_true')
    parser.add_argument('--seed-only', action='store_true')
    parser.add_argument('--no-enrich', action='store_true', help='Skip remote description fetch')
    args = parser.parse_args()

    if args.seed_only:
        if not os.path.exists(CACHE_PATH):
            log(f'Missing cache {CACHE_PATH}. Run without --seed-only first.')
            sys.exit(1)
        with open(CACHE_PATH, encoding='utf-8') as f:
            payload = json.load(f)
        seed_to_db(payload)
        return

    payload = scrape_all(enrich=not args.no_enrich)
    if args.scrape_only:
        return
    seed_to_db(payload)


if __name__ == '__main__':
    main()
