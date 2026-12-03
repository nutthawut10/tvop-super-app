"""Lightweight TH/EN i18n for the Super App. Default locale is Thai."""

import json
import os
from functools import lru_cache

from flask import g, has_request_context, request, session

LOCALES = ('th', 'en')
DEFAULT_LOCALE = 'th'
COOKIE_NAME = 'app_lang'
COOKIE_MAX_AGE = 60 * 60 * 24 * 365

_CATALOG_PATH = os.path.join(os.path.dirname(__file__), 'translations', 'ui.json')


def parse_lang(value):
    if not value:
        return None
    code = str(value).strip().lower()[:2]
    return code if code in LOCALES else None


@lru_cache(maxsize=1)
def _load_catalog():
    with open(_CATALOG_PATH, encoding='utf-8') as fh:
        data = json.load(fh)
    flat = {loc: {} for loc in LOCALES}
    for key, bundle in data.items():
        if not isinstance(bundle, dict):
            continue
        for loc in LOCALES:
            text = bundle.get(loc)
            if text:
                flat[loc][key] = text
    return flat


def reload_catalog():
    _load_catalog.cache_clear()
    _js_catalog_cached.cache_clear()
    return _load_catalog()


def get_locale():
    try:
        loc = getattr(g, 'locale', None)
        if loc:
            return loc
    except RuntimeError:
        pass
    return DEFAULT_LOCALE


def t(key, default=None, **kwargs):
    catalogs = _load_catalog()
    locale = get_locale()
    text = catalogs.get(locale, {}).get(key)
    if text is None:
        text = catalogs.get(DEFAULT_LOCALE, {}).get(key)
    if text is None:
        text = default if default is not None else key
    if kwargs:
        try:
            text = text.format(**kwargs)
        except (KeyError, IndexError, ValueError):
            pass
    return text


def catalog_for(locale=None):
    return dict(_load_catalog().get(locale or get_locale(), {}))


_JS_PREFIXES = (
    'nav.', 'greet.', 'day.', 'month.', 'date.', 'notif.', 'common.',
    'portal.', 'admin.', 'ai.', 'help.', 'status.', 'lang.', 'oil.',
    'tab.', 'lms.', 'os.', 'car.', 'tide.',
)


@lru_cache(maxsize=4)
def _js_catalog_cached(locale):
    src = _load_catalog().get(locale, {})
    return tuple((key, text) for key, text in src.items() if key.startswith(_JS_PREFIXES))


def js_catalog_for(locale=None):
    """Only keys the browser needs — keeps every HTML page small."""
    return dict(_js_catalog_cached(locale or get_locale()))


def flash_t(key, category='message', **kwargs):
    from flask import flash
    flash(t(key, **kwargs), category)


def branded_name(brand):
    app_id = brand.get('id') if isinstance(brand, dict) else brand
    if not app_id:
        return (brand.get('name') if isinstance(brand, dict) else '') or ''
    if get_locale() == 'en':
        return t(f'app.{app_id}.name')
    if isinstance(brand, dict) and brand.get('name'):
        return brand['name']
    return t(f'app.{app_id}.name')


def branded_desc(brand):
    app_id = brand.get('id') if isinstance(brand, dict) else brand
    if not app_id:
        if isinstance(brand, dict):
            return brand.get('portal_desc') or brand.get('desc') or ''
        return ''
    if get_locale() == 'en':
        return t(f'app.{app_id}.desc')
    if isinstance(brand, dict) and (brand.get('portal_desc') or brand.get('desc')):
        return brand.get('portal_desc') or brand.get('desc')
    return t(f'app.{app_id}.desc')


def remember_locale(lang, user=None):
    """Write locale into session (and user row when logged in)."""
    code = parse_lang(lang) or DEFAULT_LOCALE
    session['app_lang'] = code
    session.modified = True
    if user is not None and getattr(user, 'is_authenticated', False):
        current = (getattr(user, 'preferred_lang', None) or '').strip().lower()
        if current != code:
            try:
                from app import db
                user.preferred_lang = code
                db.session.commit()
            except Exception:
                from app import db
                db.session.rollback()
    return code


def attach_locale_cookie(response, lang):
    code = parse_lang(lang) or DEFAULT_LOCALE
    response.set_cookie(
        COOKIE_NAME, code,
        max_age=COOKIE_MAX_AGE,
        samesite='Lax',
        path='/',
    )
    return response


def resolve_request_locale():
    from flask_login import current_user

    lang = parse_lang(session.get('app_lang'))
    if not lang:
        lang = parse_lang(request.cookies.get(COOKIE_NAME))
    if not lang and getattr(current_user, 'is_authenticated', False):
        lang = parse_lang(getattr(current_user, 'preferred_lang', None))
    g.locale = lang or DEFAULT_LOCALE
    return g.locale


def init_i18n(app):
    @app.before_request
    def _bind_locale():
        resolve_request_locale()

    @app.after_request
    def _persist_locale_cookie(response):
        loc = getattr(g, 'locale', None)
        if loc and not request.cookies.get(COOKIE_NAME):
            attach_locale_cookie(response, loc)
        return response

    @app.context_processor
    def _inject_i18n():
        locale = get_locale()
        return {
            't': t,
            '_': t,
            'lang': locale,
            'locale': locale,
            'lang_html': locale,
            'i18n_js': js_catalog_for(locale),
            'branded_name': branded_name,
            'branded_desc': branded_desc,
        }

    app.jinja_env.globals['t'] = t
    app.jinja_env.globals['_'] = t
    app.jinja_env.globals['branded_name'] = branded_name
    app.jinja_env.globals['branded_desc'] = branded_desc
