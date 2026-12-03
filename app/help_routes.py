"""Unified user-facing help manuals for every Super App."""

from __future__ import annotations

from flask import Blueprint, abort, current_app, flash, redirect, render_template, send_file, url_for
from flask_login import login_required

from app.help_content import get_all_help_manuals, get_help_manual
from app.help_figures import ensure_app_figures, figures_ready, list_available_figures

_THUMB_KINDS = ('home', 'shop', 'catalog', 'calendar', 'chat')
from app.i18n import t

help_bp = Blueprint('help_bp', __name__)

APP_ENTRY = {
    'oil': ('main.entry_point', {}),
    'tide': ('main.tide_page', {}),
    'kaizen': ('kaizen_bp.kaizen_home', {}),
    'oil_sales': ('oil_sales_bp.shop', {}),
    'uniform': ('uniform_bp.shop', {}),
    'car': ('car_bp.calendar', {}),
    'lms': ('lms_bp.catalog', {}),
    'skill': ('skill_bp.home', {}),
    'ai': ('ai_bp.chat_page', {}),
}

EXTRA_LINKS = {
    'oil': (('main.user_dashboard', {}, 'help.link.oil_history', 'fa-clock-rotate-left'),),
    'kaizen': (
        ('kaizen_bp.kaizen_submit', {}, 'help.link.kaizen_submit', 'fa-paper-plane'),
        ('kaizen_bp.kaizen_my', {}, 'help.link.kaizen_my', 'fa-folder-open'),
    ),
    'uniform': (
        ('uniform_bp.size_guide', {}, 'help.link.size_guide', 'fa-ruler-combined'),
        ('uniform_bp.my_page', {}, 'help.link.uniform_my', 'fa-box-open'),
    ),
    'car': (('car_bp.my_bookings', {}, 'help.link.car_mine', 'fa-list'),),
    'lms': (('lms_bp.my_courses', {}, 'help.link.lms_mine', 'fa-graduation-cap'),),
    'skill': (
        ('skill_bp.my_idp', {}, 'help.link.skill_idp', 'fa-list-check'),
        ('skill_bp.my_jd', {}, 'help.link.skill_jd', 'fa-file-lines'),
    ),
}


def _open_url(app_id):
    spec = APP_ENTRY.get(app_id)
    if not spec:
        return url_for('main.index')
    endpoint, kwargs = spec
    try:
        return url_for(endpoint, **kwargs)
    except Exception:
        return url_for('main.index')


def _extra_links(app_id):
    links = []
    for spec in EXTRA_LINKS.get(app_id, ()):
        endpoint, kwargs, label_key, icon = spec
        try:
            links.append({'label': t(label_key), 'url': url_for(endpoint, **kwargs), 'icon': icon})
        except Exception:
            continue
    return links


@help_bp.route('/help')
@login_required
def help_hub():
    manuals = get_all_help_manuals()
    for m in manuals:
        m['open_url'] = _open_url(m['id'])
        m['pdf_url'] = url_for('help_bp.help_app_pdf', app_id=m['id'])
        m['page_url'] = url_for('help_bp.help_app', app_id=m['id'])
        figs = list_available_figures(m['id'])
        m['thumb'] = next((figs[k] for k in _THUMB_KINDS if k in figs), next(iter(figs.values()), None))
    return render_template(
        'help/hub.html',
        manuals=manuals,
        all_pdf_url=url_for('help_bp.help_all_pdf'),
    )


@help_bp.route('/help/<app_id>')
@login_required
def help_app(app_id):
    manual = get_help_manual(app_id)
    if not manual:
        abort(404)
    if not figures_ready(app_id):
        try:
            ensure_app_figures(app_id, force=False)
        except Exception:
            current_app.logger.exception('help figures failed for %s', app_id)
    return render_template(
        'help/manual.html',
        manual=manual,
        figure_images=list_available_figures(app_id),
        open_url=_open_url(app_id),
        extra_links=_extra_links(app_id),
        pdf_url=url_for('help_bp.help_app_pdf', app_id=app_id),
        hub_url=url_for('help_bp.help_hub'),
    )


@help_bp.route('/help/<app_id>.pdf')
@login_required
def help_app_pdf(app_id):
    if not get_help_manual(app_id):
        abort(404)
    from app.help_pdf import build_app_pdf
    try:
        buf, filename = build_app_pdf(app_id)
    except Exception:
        current_app.logger.exception('help PDF failed for %s', app_id)
        flash(t('help.pdf_fail'), 'danger')
        return redirect(url_for('help_bp.help_app', app_id=app_id))
    return send_file(buf, as_attachment=True, download_name=filename, mimetype='application/pdf', max_age=86400)


@help_bp.route('/help.pdf')
@login_required
def help_all_pdf():
    from app.help_pdf import build_all_pdf
    try:
        buf, filename = build_all_pdf()
    except Exception:
        current_app.logger.exception('help all-PDF failed')
        flash(t('help.pdf_fail'), 'danger')
        return redirect(url_for('help_bp.help_hub'))
    return send_file(buf, as_attachment=True, download_name=filename, mimetype='application/pdf', max_age=86400)
