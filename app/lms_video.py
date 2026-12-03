"""LMS video URL helpers — SharePoint, OneDrive, YouTube, Google Drive, Canva, direct."""
import ipaddress
import os
import re
import socket
from urllib.parse import urlparse, parse_qs

from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired

STREAM_TOKEN_SALT = 'lms-video-stream'
STREAM_TOKEN_MAX_AGE = 4 * 3600  # 4 hours


SHAREPOINT_HOST_MARKERS = (
    'sharepoint.com', 'sharepoint.us', 'sharepoint.de', 'sharepoint.cn',
    'sharepoint-microsoft.com',
)
ONEDRIVE_MARKERS = ('onedrive.live.com', '1drv.ms')
STREAM_MARKERS = ('microsoftstream.com', 'web.microsoftstream.com')
CANVA_HOST_MARKERS = ('canva.com', 'www.canva.com')

# canva.com/design/{designId}/{accessKey}/watch|view|edit|...
_CANVA_DESIGN_RE = re.compile(
    r'(?:https?://)?(?:www\.)?canva\.com/design/([A-Za-z0-9_-]+)/([A-Za-z0-9_-]+)',
    re.I,
)


def detect_video_type(url):
    """Guess video platform from URL."""
    if not url or not url.strip():
        return 'sharepoint'
    u = url.strip().lower()
    if 'youtube.com' in u or 'youtu.be' in u:
        return 'youtube'
    if 'canva.com/design/' in u:
        return 'canva'
    if 'drive.google.com' in u or 'docs.google.com/file' in u:
        return 'google_drive'
    if any(m in u for m in SHAREPOINT_HOST_MARKERS + ONEDRIVE_MARKERS + STREAM_MARKERS):
        return 'sharepoint'
    if re.search(r'\.(mp4|webm|ogg|m3u8)(\?|$)', u):
        return 'direct'
    return 'sharepoint'


def _ensure_https(url):
    url = url.strip()
    if url.startswith('http://'):
        return 'https://' + url[7:]
    return url


def extract_youtube_id(url):
    """Extract YouTube video ID from common URL formats."""
    if not url:
        return ''
    u = _ensure_https(url.strip())
    patterns = (
        r'(?:youtube\.com/watch\?(?:[^#]*&)?v=|youtube\.com/embed/|youtu\.be/)([A-Za-z0-9_-]{11})',
        r'youtube\.com/shorts/([A-Za-z0-9_-]{11})',
        r'youtube\.com/live/([A-Za-z0-9_-]{11})',
    )
    for pat in patterns:
        m = re.search(pat, u, re.I)
        if m:
            return m.group(1)
    if re.fullmatch(r'[A-Za-z0-9_-]{11}', u):
        return u
    return ''


def normalize_youtube_url(url):
    url = _ensure_https(url)
    vid = extract_youtube_id(url)
    if vid:
        return f'https://www.youtube.com/watch?v={vid}'
    return url


def normalize_google_drive_url(url):
    url = _ensure_https(url)
    if '/file/d/' in url:
        file_id = url.split('/file/d/')[1].split('/')[0]
        return f'https://drive.google.com/file/d/{file_id}/preview'
    if '/open?id=' in url:
        file_id = url.split('/open?id=')[1].split('&')[0]
        return f'https://drive.google.com/file/d/{file_id}/preview'
    return url


def parse_canva_design(url):
    """Return (design_id, access_key) or (None, None)."""
    if not url:
        return None, None
    m = _CANVA_DESIGN_RE.search(url.strip())
    if not m:
        return None, None
    return m.group(1), m.group(2)


def canva_screen_url(url):
    """Public poster image for a Canva design (no upload)."""
    design_id, access_key = parse_canva_design(url)
    if not design_id or not access_key:
        return ''
    return f'https://www.canva.com/design/{design_id}/{access_key}/screen'


def normalize_canva_url(url):
    """
    Normalize Canva watch/view/share links to an embeddable iframe URL.

    Video designs (shared as /watch) must use /watch?embed — that is Canva's
    design_watcher player. /view?embed is the presentation embed and often
    looks blank / non-playable for video links.

    Real browser iframes send Sec-Fetch-Dest: iframe; Canva then allows framing
    (no X-Frame-Options / frame-ancestors deny).
    """
    url = _ensure_https(url or '')
    design_id, access_key = parse_canva_design(url)
    if not design_id or not access_key:
        return url
    lower = url.lower()
    # Keep view embeds for presentation-style links; default video LMS → watch
    mode = 'view' if '/view' in lower and '/watch' not in lower else 'watch'
    return f'https://www.canva.com/design/{design_id}/{access_key}/{mode}?embed'


def normalize_sharepoint_embed(url):
    """
    Convert SharePoint / OneDrive / Stream view links to embed-friendly URLs.
    Returns the best-effort embed URL (original URL if conversion is unclear).
    """
    url = _ensure_https(url)
    if not url:
        return ''

    lower = url.lower()

    # Already an embed URL
    if any(x in lower for x in (
        '/embed', 'embed.aspx', 'action=embedview',
        'onedrive.live.com/embed', 'embed=true',
    )):
        return url

    # Microsoft Stream
    if any(m in lower for m in STREAM_MARKERS):
        if '?' in url:
            if 'embed' not in lower:
                url = url + '&embed=true'
        else:
            url = url + '?embed=true'
        return url

    # OneDrive consumer
    if 'onedrive.live.com' in lower:
        if '/embed' not in lower:
            url = url.replace('/view.aspx', '/embed')
            if '/embed' not in url.lower() and 'resid=' in lower:
                url = re.sub(r'(onedrive\.live\.com)/', r'\1/embed/', url, count=1)
        return url

    # Short links — cannot expand server-side; user should paste full URL
    if '1drv.ms' in lower:
        return url

    # Query param: action=view → action=embedview
    if re.search(r'action=view\b', url, re.I):
        url = re.sub(r'action=view\b', 'action=embedview', url, flags=re.I)

    # Classic SharePoint pages
    if re.search(r'view\.aspx', url, re.I) and 'embed.aspx' not in lower:
        url = re.sub(r'view\.aspx', 'embed.aspx', url, flags=re.I)

    # Path /view → /embed (SharePoint document viewer)
    if any(m in lower for m in SHAREPOINT_HOST_MARKERS):
        if '/embed' not in lower and re.search(r'/view(?:\.aspx)?(?=\?|$|/)', url, re.I):
            url = re.sub(r'/view(?:\.aspx)?(?=\?|$|/)', '/embed', url, count=1, flags=re.I)

    # Modern sharing links (:v: / :g: / :i:)
    if re.search(r'/:[vgi]:/', url):
        parsed = urlparse(url)
        qs = parse_qs(parsed.query)
        if 'e' not in qs:
            sep = '&' if parsed.query else '?'
            url = url + sep + 'e=embed'

    return url


def normalize_video_url(url, video_type=None):
    """Return (normalized_url, video_type)."""
    url = (url or '').strip()
    if not url:
        vt = video_type or 'sharepoint'
        return '', vt

    vt = video_type or detect_video_type(url)
    if vt == 'youtube':
        return normalize_youtube_url(url), vt
    if vt == 'canva':
        return normalize_canva_url(url), vt
    if vt == 'google_drive':
        return normalize_google_drive_url(url), vt
    if vt == 'sharepoint':
        return normalize_sharepoint_embed(url), vt
    return _ensure_https(url), vt


def get_video_platform_label(video_type, url=''):
    """Human-readable platform name for UI badges."""
    u = (url or '').lower()
    labels = {
        'youtube': 'YouTube',
        'canva': 'Canva',
        'google_drive': 'Google Drive',
        'direct': 'Direct MP4',
        'sharepoint': 'SharePoint',
    }
    if video_type == 'sharepoint':
        if any(m in u for m in STREAM_MARKERS):
            return 'Microsoft Stream'
        if any(m in u for m in ONEDRIVE_MARKERS) or 'onedrive.live.com' in u:
            return 'OneDrive'
        if '-my.sharepoint.com' in u or '/personal/' in u:
            return 'OneDrive for Business'
    return labels.get(video_type, video_type.replace('_', ' ').title())


def get_video_url_warnings(url, embed_url, video_type):
    """Return list of warning strings for admin UI."""
    warnings = []
    if not url:
        return warnings
    u = url.lower()
    if url.startswith('http://'):
        warnings.append('เปลี่ยนเป็น HTTPS อัตโนมัติแล้ว — แนะนำใช้ลิงก์ https://')
    if '1drv.ms' in u:
        warnings.append('ลิงก์สั้น OneDrive (1drv.ms) อาจ embed ไม่ได้ — แนะนำใช้ลิงก์เต็มจากปุ่ม Embed ใน OneDrive')
    if video_type == 'sharepoint' and url == embed_url and '/embed' not in u and 'embedview' not in u:
        if '/:v:/' in u or '/:g:/' in u:
            warnings.append('ลิงก์แชร์แบบ :v: — ถ้าเล่นไม่ได้ ให้ copy ลิงก์จากเมนู Embed ใน SharePoint')
    if video_type == 'sharepoint' and not any(
        m in u for m in SHAREPOINT_HOST_MARKERS + ONEDRIVE_MARKERS + STREAM_MARKERS
    ):
        warnings.append('URL นี้ไม่ใช่โดเมน SharePoint/OneDrive ที่รู้จัก — ตรวจสอบลิงก์อีกครั้ง')
    if video_type == 'canva':
        design_id, access_key = parse_canva_design(url)
        if not design_id or not access_key:
            warnings.append('ลิงก์ Canva ต้องเป็นรูปแบบ canva.com/design/.../watch หรือ /view')
        else:
            warnings.append(
                'Canva ฝังด้วย /watch?embed (วิดีโอ) — ลิงก์ต้องแชร์แบบ Public '
                'ระบบกันโกงนับเวลาขณะอยู่หน้า LMS (Canva ไม่มี API กรอเหมือน YouTube)'
            )
    return warnings


_CANVA_DURATION_PAIR_RE = re.compile(
    r'"width":(\d+),"height":(\d+),"durationSeconds":(\d+(?:\.\d+)?)'
)


def fetch_canva_duration_seconds(url):
    """Best-effort exported clip length from a Canva /watch page (no API key).

    Canva pages embed many stock clip durations. Prefer the longest full-frame
    (1280px+) asset hosted on media.canva.com — that is the exported video.
    """
    design_id, access_key = parse_canva_design(url)
    if not design_id or not access_key:
        return None
    watch_url = f'https://www.canva.com/design/{design_id}/{access_key}/watch'
    try:
        import requests
        resp = requests.get(
            watch_url,
            timeout=15,
            headers={
                'User-Agent': (
                    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                    '(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36'
                ),
                'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
                'Accept-Language': 'en-US,en;q=0.9,th;q=0.8',
            },
        )
        resp.raise_for_status()
        html = resp.text or ''
        scored = []
        for m in _CANVA_DURATION_PAIR_RE.finditer(html):
            width = int(m.group(1))
            seconds = float(m.group(3))
            if seconds < 20:
                continue
            tail = html[m.end(): m.end() + 220]
            is_export = 'media.canva.com' in tail
            is_full = width >= 1280
            rank = (1 if is_export else 0) + (1 if is_full else 0)
            scored.append((rank, seconds, width))
        if not scored:
            fallback = [
                float(m.group(3))
                for m in _CANVA_DURATION_PAIR_RE.finditer(html)
                if float(m.group(3)) >= 10 and int(m.group(1)) >= 640
            ]
            if not fallback:
                return None
            return max(1, int(round(max(fallback))))
        best_rank = max(item[0] for item in scored)
        pool = [item for item in scored if item[0] == best_rank]
        seconds = max(item[1] for item in pool)
        return max(1, int(round(seconds)))
    except Exception:
        return None


def fetch_youtube_duration_seconds(video_id):
    """Best-effort clip length from YouTube page metadata (no API key)."""
    if not video_id:
        return None
    try:
        import requests
        url = f'https://www.youtube.com/watch?v={video_id}'
        resp = requests.get(
            url,
            timeout=12,
            headers={
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
                'Accept-Language': 'en-US,en;q=0.9',
            },
        )
        resp.raise_for_status()
        match = re.search(r'"lengthSeconds":"(\d+)"', resp.text)
        if match:
            return int(match.group(1))
        match = re.search(r'"approxDurationMs":"(\d+)"', resp.text)
        if match:
            return max(1, int(match.group(1)) // 1000)
    except Exception:
        pass
    return None


def get_youtube_iframe_src(url):
    """YouTube watch/share URLs must use /embed/ for iframe preview."""
    vid = extract_youtube_id(url)
    if vid:
        return f'https://www.youtube.com/embed/{vid}?rel=0&modestbranding=1'
    return ''


def get_video_embed_info(url, video_type=None):
    """Full embed metadata for templates and API."""
    embed_url, vt = normalize_video_url(url, video_type)
    iframe_src = embed_url
    if vt == 'youtube':
        iframe_src = get_youtube_iframe_src(url) or get_youtube_iframe_src(embed_url) or embed_url
    elif vt == 'canva':
        iframe_src = normalize_canva_url(url) or embed_url
    return {
        'original_url': (url or '').strip(),
        'embed_url': embed_url,
        'iframe_src': iframe_src,
        'video_type': vt,
        'platform': get_video_platform_label(vt, url or embed_url),
        'is_iframe': vt in ('sharepoint', 'google_drive', 'youtube', 'canva'),
        'is_canva': vt == 'canva',
        'is_sharepoint_family': vt == 'sharepoint' or any(
            m in (url or '').lower() for m in SHAREPOINT_HOST_MARKERS + ONEDRIVE_MARKERS + STREAM_MARKERS
        ),
        'poster_url': canva_screen_url(url) if vt == 'canva' else '',
        'warnings': get_video_url_warnings(url, embed_url, vt),
        'valid': bool(embed_url),
    }


def generate_lesson_stream_token(lesson_id, user_id, secret_key):
    """Signed, time-limited token for direct MP4 streaming (hides raw URL from HTML)."""
    s = URLSafeTimedSerializer(secret_key, salt=STREAM_TOKEN_SALT)
    return s.dumps({'lid': int(lesson_id), 'uid': int(user_id)})


def verify_lesson_stream_token(token, secret_key, max_age=STREAM_TOKEN_MAX_AGE):
    """Return payload dict {lid, uid} or None if invalid/expired."""
    if not token:
        return None
    s = URLSafeTimedSerializer(secret_key, salt=STREAM_TOKEN_SALT)
    try:
        return s.loads(token, max_age=max_age)
    except (BadSignature, SignatureExpired):
        return None


def resolve_direct_video_source(url):
    """
    Map stored video URL to local static relative path or remote URL.
    Returns ('local', rel_path) | ('remote', https_url) | (None, None).
    """
    url = (url or '').strip()
    if not url:
        return None, None

    if url.startswith('/static/'):
        return 'local', url[len('/static/'):].lstrip('/')
    if url.startswith('static/'):
        return 'local', url[len('static/'):].lstrip('/')
    if not url.lower().startswith(('http://', 'https://')):
        return 'local', url.lstrip('/')

    normalized = _ensure_https(url)
    parsed = urlparse(normalized)
    if parsed.path.startswith('/static/'):
        return 'local', parsed.path[len('/static/'):].lstrip('/')
    if not is_safe_remote_video_url(normalized):
        return None, None
    return 'remote', normalized


def is_safe_remote_video_url(url):
    """Block SSRF to private/link-local addresses."""
    try:
        parsed = urlparse(url)
    except Exception:
        return False
    if parsed.scheme not in ('http', 'https'):
        return False
    host = (parsed.hostname or '').strip().lower()
    if not host or host in ('localhost', '127.0.0.1', '0.0.0.0', '::1'):
        return False
    if host.endswith('.local') or host.endswith('.internal'):
        return False
    try:
        for info in socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == 'https' else 80)):
            ip = ipaddress.ip_address(info[4][0])
            if (ip.is_private or ip.is_loopback or ip.is_link_local
                    or ip.is_reserved or ip.is_multicast):
                return False
    except (socket.gaierror, ValueError):
        return False
    return True


def local_video_abspath(app, relative_path):
    """Absolute path under app/static with traversal protection."""
    static_dir = os.path.normpath(os.path.join(app.root_path, 'static'))
    full = os.path.normpath(os.path.join(static_dir, relative_path))
    if not full.startswith(static_dir + os.sep) and full != static_dir:
        return None
    if not os.path.isfile(full):
        return None
    return full
