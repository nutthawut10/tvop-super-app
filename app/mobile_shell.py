"""Mobile app shell — native body classes and bottom tab navigation."""

LMS_NO_BOTTOM_NAV = frozenset({
    'lms_bp.lesson_player',
    'lms_bp.take_quiz',
    'lms_bp.quiz_result',
    'lms_bp.certificate_print',
})

CAR_BOTTOM_NAV = frozenset({
    'car_bp.calendar',
    'car_bp.my_bookings',
})


def _lms_admin_path(path):
    return '/lms/admin' in (path or '')


def mobile_shell_context(request):
    """Return Jinja context for native mobile shell."""
    ep = request.endpoint or ''
    bp = request.blueprint or ''
    path = request.path or ''

    module = None
    bottom_nav = None

    if ep == 'main.index':
        module = 'portal'
        bottom_nav = 'portal/_tabbar.html'
    elif ep == 'main.profile':
        module = 'portal'
        bottom_nav = 'portal/_tabbar.html'
    elif bp == 'kaizen_bp':
        module = 'kaizen'
    elif bp == 'lms_bp' and not _lms_admin_path(path) and ep not in LMS_NO_BOTTOM_NAV:
        module = 'lms'
        bottom_nav = 'lms/_bottom_nav.html'
    elif ep in CAR_BOTTOM_NAV:
        module = 'car'
        bottom_nav = 'car/_bottom_nav.html'
    elif ep == 'main.user_dashboard':
        module = 'oil'
        bottom_nav = 'oil/_bottom_nav.html'
    elif bp == 'oil_sales_bp' and ep == 'oil_sales_bp.shop':
        module = 'oil-sales'
        bottom_nav = 'oil_sales/_bottom_nav.html'
    elif bp == 'uniform_bp' and not (path or '').startswith('/uniform/admin'):
        module = 'uniform'
        bottom_nav = 'uniform/_bottom_nav.html'
    elif bp == 'skill_bp' and not (path or '').startswith('/skill/admin'):
        module = 'skill'
        bottom_nav = 'skill/_bottom_nav.html'
    elif ep == 'main.tide_page':
        module = 'tide'
        bottom_nav = 'tide/_bottom_nav.html'

    classes = []
    if module:
        classes.append('app-native')
        classes.append(f'app-native-{module}')

    return {
        'app_native_classes': ' '.join(classes),
        'app_bottom_nav_template': bottom_nav,
    }
