import time

from flask import Blueprint, jsonify, request
from flask_login import login_required, current_user
from app import db
from app.models import Notification, LMSNotification, LMSNotificationRead, NotificationRead

notification_bp = Blueprint('notification_bp', __name__, url_prefix='/api/notifications')

# กระดิ่งถูกเรียกทุกครั้งที่เปิดหน้า — จำผลลัพธ์รายคนไว้สั้น ๆ
# การกดอ่านหรือมีแจ้งเตือนใหม่จะล้างค่านี้ทันที
_NOTIF_CACHE = {}
_NOTIF_TTL = 20.0
_NOTIF_CACHE_MAX = 400


def _notif_cached(user_id):
    hit = _NOTIF_CACHE.get(user_id)
    if not hit:
        return None
    if time.time() - hit[0] > _NOTIF_TTL:
        _NOTIF_CACHE.pop(user_id, None)
        return None
    return hit[1]


def _notif_store(user_id, payload):
    _NOTIF_CACHE[user_id] = (time.time(), payload)
    if len(_NOTIF_CACHE) > _NOTIF_CACHE_MAX:
        oldest = min(_NOTIF_CACHE, key=lambda key: _NOTIF_CACHE[key][0])
        _NOTIF_CACHE.pop(oldest, None)


def _notif_drop(user_id=None):
    if user_id is None:
        _NOTIF_CACHE.clear()
    else:
        _NOTIF_CACHE.pop(user_id, None)


def _admin_broadcast_visible(n, user):
    """Whether a broadcast notification (user_id=NULL) is visible to this admin."""
    if not user.has_admin_access:
        return False
    if user.is_superadmin:
        return True
    link = n.link or ''
    if user.has_car_access and '/car/' in link:
        return True
    if user.has_oil_access and '/admin/oil' in link:
        return True
    return False


def _main_notification_visible(n, user):
    if n.user_id is not None:
        return n.user_id == user.id
    return _admin_broadcast_visible(n, user)


def _lms_notification_visible(n, user):
    role = getattr(user, 'role', 'user')
    if n.to_user_id and n.to_user_id != user.id:
        return False
    if n.target == 'user':
        return bool(n.to_user_id and n.to_user_id == user.id)
    if n.target == 'admin' and role not in ('admin', 'superadmin', 'it'):
        return False
    if n.target == 'superadmin' and role != 'superadmin':
        return False
    return True


def _main_read_set(user_id):
    try:
        return set(
            r[0] for r in db.session.query(NotificationRead.notification_id).filter_by(
                user_id=user_id
            ).all()
        )
    except Exception:
        return set()


def _is_main_read(n, broadcast_read_set):
    if n.user_id is not None:
        return bool(n.is_read)
    return n.id in broadcast_read_set


def _category_for_main(n):
    link = n.link or ''
    if '/kaizen/' in link or '/scan/kaizen' in link:
        return 'kaizen'
    if '/car/' in link:
        return 'car'
    if '/lms/' in link or '/scan/lms' in link:
        return 'lms'
    if '/admin/oil' in link or '/oil' in link:
        return 'oil'
    return 'system'


def _main_notification_filters(user):
    """SQLAlchemy OR filters for notifications visible to user."""
    filters = [Notification.user_id == user.id]
    if user.has_admin_access:
        admin_filters = []
        if user.is_superadmin:
            admin_filters.append(Notification.user_id.is_(None))
        else:
            if user.has_car_access:
                admin_filters.append(db.and_(
                    Notification.user_id.is_(None),
                    Notification.link.like('%/car/%')
                ))
            if user.has_oil_access:
                admin_filters.append(db.and_(
                    Notification.user_id.is_(None),
                    Notification.link.like('%/admin/oil%')
                ))
            if user.has_kaizen_access:
                admin_filters.append(db.and_(
                    Notification.user_id.is_(None),
                    Notification.link.like('%/kaizen/%')
                ))
        if admin_filters:
            filters.append(db.or_(*admin_filters))
    return filters


@notification_bp.route('/', methods=['GET'])
@login_required
def get_notifications():
    """Fetch recent notifications for the current user (main + LMS merged)."""
    cached = _notif_cached(current_user.id)
    if cached is not None:
        return jsonify(cached)
    broadcast_read_set = _main_read_set(current_user.id)
    main_filters = _main_notification_filters(current_user)
    main_notifs = Notification.query.filter(
        db.or_(*main_filters)
    ).order_by(Notification.created_at.desc()).limit(30).all()

    results = []
    for n in main_notifs:
        if not _main_notification_visible(n, current_user):
            continue
        results.append({
            'id': n.id,
            'title': n.title,
            'message': n.message,
            'is_read': _is_main_read(n, broadcast_read_set),
            'created_at': n.created_at.isoformat() if n.created_at else '',
            'link': n.link,
            'type': n.type or 'info',
            'source': 'main',
            'category': _category_for_main(n),
        })

    try:
        role_name = getattr(current_user, 'role', 'user')
        lms_read_set = set(
            r[0] for r in db.session.query(LMSNotificationRead.notification_id).filter_by(
                user_id=current_user.id
            ).all()
        )
        lms_notifs = LMSNotification.query.filter_by(is_active=True).order_by(
            LMSNotification.created_at.desc()
        ).limit(30).all()

        for n in lms_notifs:
            if not _lms_notification_visible(n, current_user):
                continue
            results.append({
                'id': n.id,
                'title': n.title,
                'message': n.message,
                'is_read': n.id in lms_read_set,
                'created_at': n.created_at.isoformat() if n.created_at else '',
                'link': n.action_url,
                'type': n.type or 'info',
                'source': 'lms',
                'category': 'lms',
            })
    except Exception:
        pass

    results.sort(key=lambda x: x.get('created_at', ''), reverse=True)
    results = results[:30]
    unread_count = sum(1 for r in results if not r['is_read'])
    payload = {'notifications': results, 'unread_count': unread_count}
    _notif_store(current_user.id, payload)
    return jsonify(payload)


@notification_bp.route('/count', methods=['GET'])
@login_required
def get_unread_count():
    """Lightweight unread count (main + LMS; tide handled client-side)."""
    broadcast_read_set = _main_read_set(current_user.id)
    main_filters = _main_notification_filters(current_user)
    main_notifs = Notification.query.filter(db.or_(*main_filters)).all()
    unread = 0
    for n in main_notifs:
        if not _main_notification_visible(n, current_user):
            continue
        if not _is_main_read(n, broadcast_read_set):
            unread += 1

    try:
        lms_read_set = set(
            r[0] for r in db.session.query(LMSNotificationRead.notification_id).filter_by(
                user_id=current_user.id
            ).all()
        )
        for n in LMSNotification.query.filter_by(is_active=True).all():
            if n.id in lms_read_set:
                continue
            if _lms_notification_visible(n, current_user):
                unread += 1
    except Exception:
        pass

    return jsonify({'unread_count': unread})


@notification_bp.route('/<int:notification_id>/read', methods=['POST'])
@login_required
def mark_as_read(notification_id):
    """Mark a specific notification as read (main or LMS)."""
    source = request.args.get('source', 'main')

    if source == 'lms':
        n = LMSNotification.query.get_or_404(notification_id)
        if not _lms_notification_visible(n, current_user):
            return jsonify({'success': False, 'message': 'Unauthorized'}), 403
        existing = LMSNotificationRead.query.filter_by(
            notification_id=notification_id, user_id=current_user.id
        ).first()
        if not existing:
            db.session.add(LMSNotificationRead(
                notification_id=notification_id,
                user_id=current_user.id
            ))
            db.session.commit()
        _notif_drop(current_user.id)
        return jsonify({'success': True})

    notification = Notification.query.get_or_404(notification_id)
    if not _main_notification_visible(notification, current_user):
        return jsonify({'success': False, 'message': 'Unauthorized'}), 403

    if notification.user_id is None:
        existing = NotificationRead.query.filter_by(
            notification_id=notification_id, user_id=current_user.id
        ).first()
        if not existing:
            db.session.add(NotificationRead(
                notification_id=notification_id,
                user_id=current_user.id
            ))
    else:
        notification.is_read = True
    db.session.commit()
    _notif_drop(current_user.id)
    return jsonify({'success': True})


@notification_bp.route('/read_all', methods=['POST'])
@login_required
def mark_all_as_read():
    """Mark all visible notifications as read for the current user."""
    broadcast_read_set = _main_read_set(current_user.id)

    Notification.query.filter_by(
        user_id=current_user.id, is_read=False
    ).update({'is_read': True}, synchronize_session=False)

    main_filters = _main_notification_filters(current_user)
    broadcasts = Notification.query.filter(
        db.or_(*main_filters),
        Notification.user_id.is_(None)
    ).all()
    for n in broadcasts:
        if not _admin_broadcast_visible(n, current_user):
            continue
        if n.id in broadcast_read_set:
            continue
        db.session.add(NotificationRead(
            notification_id=n.id, user_id=current_user.id
        ))

    try:
        lms_read_set = set(
            r[0] for r in db.session.query(LMSNotificationRead.notification_id).filter_by(
                user_id=current_user.id
            ).all()
        )
        for n in LMSNotification.query.filter_by(is_active=True).all():
            if n.id in lms_read_set:
                continue
            if not _lms_notification_visible(n, current_user):
                continue
            db.session.add(LMSNotificationRead(
                notification_id=n.id, user_id=current_user.id
            ))
    except Exception:
        pass

    db.session.commit()
    _notif_drop(current_user.id)
    return jsonify({'success': True})


def create_notification(user_id, title, message, link=None, notif_type='info'):
    """Helper function to create a notification."""
    try:
        new_notif = Notification(
            user_id=user_id,
            title=title,
            message=message,
            link=link,
            type=notif_type
        )
        db.session.add(new_notif)
        db.session.commit()
        _notif_drop(user_id)
        return True
    except Exception as e:
        db.session.rollback()
        import logging
        logging.getLogger(__name__).warning('Error creating notification: %s', e)
        return False
