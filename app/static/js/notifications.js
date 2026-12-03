document.addEventListener("DOMContentLoaded", function () {

    const badges = document.querySelectorAll(".notification-badge");

    const desktopList = document.querySelector('#notificationDropdownContainerDesktop .notification-items');

    const mobileList = document.querySelector('.mobile-notif-body.notification-items');

    const markAllBtns = document.querySelectorAll(".mark-all-read-btn");



    const mobileOverlay = document.getElementById('mobileNotifOverlay');

    const mobileBell = document.getElementById('notificationBellMobile');

    const mobileCloseBtn = document.getElementById('mobileNotifCloseBtn');

    const nativeBells = document.querySelectorAll('.notification-bell-native');



    if (!mobileOverlay && nativeBells.length === 0 && !desktopList) return;



    const apiBase = window.NOTIF_API_BASE || '/api/notifications/';

    const tideSettingsUrl = window.TIDE_SETTINGS_URL || '';

    const tidePageUrl = window.TIDE_PAGE_URL || '/tide';

    const TIDE_READ_KEY = 'tideNotifReadIds';

    const MSG_CLAMP = 100;



    function esc(s) {

        const d = document.createElement('div');

        d.textContent = s == null ? '' : String(s);

        return d.innerHTML;

    }



    function truncateMsg(msg) {

        const t = (msg || '').trim();

        if (t.length <= MSG_CLAMP) return t;

        return t.slice(0, MSG_CLAMP).trim() + '…';

    }



    function openMobileNotif() {

        if (mobileOverlay) {

            mobileOverlay.classList.add('active');

            document.body.style.overflow = 'hidden';

            fetchNotifications();

        }

    }



    function closeMobileNotif() {

        if (mobileOverlay) {

            mobileOverlay.classList.remove('active');

            document.body.style.overflow = '';

        }

    }



    if (mobileBell) {

        mobileBell.addEventListener('click', function (e) {

            e.preventDefault();

            e.stopPropagation();

            openMobileNotif();

        });

    }



    nativeBells.forEach(function (btn) {

        if (btn === mobileBell) return;

        btn.addEventListener('click', function (e) {

            e.preventDefault();

            e.stopPropagation();

            openMobileNotif();

        });

    });



    if (mobileCloseBtn) {

        mobileCloseBtn.addEventListener('click', function (e) {

            e.preventDefault();

            e.stopPropagation();

            closeMobileNotif();

        });

    }



    if (mobileOverlay) {

        mobileOverlay.addEventListener('click', function (e) {

            if (e.target === mobileOverlay) closeMobileNotif();

        });

    }



    document.addEventListener('keydown', function (e) {

        if (e.key === 'Escape' && mobileOverlay && mobileOverlay.classList.contains('active')) {

            closeMobileNotif();

        }

    });



    function timeSince(dateString) {

        const seconds = Math.floor((new Date() - new Date(dateString)) / 1000);

        if (seconds < 0) return timeUntil(dateString);

        let interval = seconds / 31536000;

        var tt = window.t || function (k, f, v) { return f; };

        if (interval > 1) return tt('notif.years_ago', '{n} ปีที่แล้ว', { n: Math.floor(interval) });

        interval = seconds / 2592000;

        if (interval > 1) return tt('notif.months_ago', '{n} เดือนที่แล้ว', { n: Math.floor(interval) });

        interval = seconds / 86400;

        if (interval > 1) return tt('notif.days_ago', '{n} วันที่แล้ว', { n: Math.floor(interval) });

        interval = seconds / 3600;

        if (interval > 1) return tt('notif.hours_ago', '{n} ชม. ที่แล้ว', { n: Math.floor(interval) });

        interval = seconds / 60;

        if (interval > 1) return tt('notif.mins_ago', '{n} นาทีที่แล้ว', { n: Math.floor(interval) });

        return tt('notif.just_now', 'เมื่อสักครู่');

    }



    function timeUntil(date) {

        const ms = new Date(date) - new Date();

        var tt = window.t || function (k, f, v) { return f; };

        if (ms <= 0) return tt('notif.due_now', 'ถึงเวลาแล้ว');

        const hrs = ms / 3600000;

        if (hrs < 1) return tt('notif.in_mins', 'อีก {n} นาที', { n: Math.max(1, Math.round(hrs * 60)) });

        if (hrs < 24) return tt('notif.in_hours', 'อีก {n} ชม.', { n: hrs.toFixed(1) });

        return tt('notif.in_days', 'อีก {n} วัน', { n: Math.round(hrs / 24) });

    }



    function timeLabel(item) {

        if (item.source === 'tide' && item.eventTime) return timeUntil(item.eventTime);

        return timeSince(item.created_at);

    }



    function getTideReadSet() {

        try {

            return new Set(JSON.parse(localStorage.getItem(TIDE_READ_KEY) || '[]'));

        } catch (e) {

            return new Set();

        }

    }



    function markTideNotifRead(id) {

        const set = getTideReadSet();

        set.add(id);

        localStorage.setItem(TIDE_READ_KEY, JSON.stringify(Array.from(set).slice(-120)));

    }



    function markAllTideRead(ids) {

        const set = getTideReadSet();

        ids.forEach(function (id) { set.add(id); });

        localStorage.setItem(TIDE_READ_KEY, JSON.stringify(Array.from(set).slice(-120)));

    }



    function getIcon(type, source) {

        if (source === 'tide') {

            return '<div class="notification-icon tide-icon"><i class="fas fa-water"></i></div>';

        }

        if (source === 'lms') {

            return '<div class="notification-icon lms-icon"><i class="fas fa-graduation-cap"></i></div>';

        }

        switch (type) {

            case 'success':

                return '<div class="notification-icon bg-success bg-opacity-10 text-success"><i class="fas fa-check"></i></div>';

            case 'error':

                return '<div class="notification-icon bg-danger bg-opacity-10 text-danger"><i class="fas fa-times"></i></div>';

            case 'warning':

                return '<div class="notification-icon bg-warning bg-opacity-10 text-warning"><i class="fas fa-exclamation"></i></div>';

            default:

                return '<div class="notification-icon bg-primary bg-opacity-10 text-primary"><i class="fas fa-info"></i></div>';

        }

    }



    function categoryBadge(item) {

        const map = {

            tide: { label: (window.t && t('notif.cat.tide', 'น้ำ')) || 'น้ำ', cls: 'cat-tide' },

            car: { label: (window.t && t('notif.cat.car', 'รถ')) || 'รถ', cls: 'cat-car' },

            lms: { label: 'LMS', cls: 'cat-lms' },

            oil: { label: (window.t && t('notif.cat.oil', 'น้ำมัน')) || 'น้ำมัน', cls: 'cat-oil' },

            system: { label: (window.t && t('notif.cat.system', 'ระบบ')) || 'ระบบ', cls: 'cat-system' }

        };

        let key = item.category;

        if (!key) {

            if (item.source === 'tide') key = 'tide';

            else if (item.source === 'lms') key = 'lms';

            else key = 'system';

        }

        const c = map[key] || map.system;

        return '<span class="notif-cat-badge ' + c.cls + '">' + c.label + '</span>';

    }



    function buildTideNotifications(cfg) {

        if (!window.TideEngine || !cfg) return [];

        if (cfg.status === 'maintenance') return [];

        if (cfg.portal_alert_enabled === false) return [];



        const station = TideEngine.getStation(TideEngine.PRIMARY_STATION_KEY);

        const readSet = getTideReadSet();

        const alerts = TideEngine.findUpcomingAlerts(station, {

            hoursAhead: 48,

            highThreshold: cfg.alert_high_threshold != null ? cfg.alert_high_threshold : 3.0,

            lowThreshold: cfg.alert_low_threshold != null ? cfg.alert_low_threshold : 0.5,

            alertHigh: cfg.alert_enabled !== false,

            alertLow: cfg.alert_low_enabled !== false,

            limit: 6

        });



        return alerts.map(function (alert) {

            const id = 'tide-' + alert.kind + '-' + alert.time.getTime();

            const thr = alert.kind === 'high'

                ? (cfg.alert_high_threshold != null ? cfg.alert_high_threshold : 3.0)

                : (cfg.alert_low_threshold != null ? cfg.alert_low_threshold : 0.5);

            const kindLabel = alert.kind === 'high'
                ? ((window.t && t('notif.tide.high', 'น้ำขึ้นสูงสุด')) || 'น้ำขึ้นสูงสุด')
                : ((window.t && t('notif.tide.low', 'น้ำลงต่ำสุด')) || 'น้ำลงต่ำสุด');

            return {

                id: id,

                title: TideEngine.buildAlertTitle(alert),

                message: (station.shortName || station.name) + ' · ' + kindLabel + ' ' +

                    TideEngine.formatTime(alert.time) + ' ระดับ ' + alert.height.toFixed(2) +

                    ' ม. (เกณฑ์ ' + thr.toFixed(1) + ' ม.)',

                is_read: readSet.has(id),

                created_at: alert.time.toISOString(),

                eventTime: alert.time.toISOString(),

                link: tidePageUrl,

                type: TideEngine.alertLevelToType(alert.level),

                source: 'tide',

                category: 'tide'

            };

        });

    }



    function sortNotifications(data) {

        return data.slice().sort(function (a, b) {

            const aUnread = a.is_read ? 1 : 0;

            const bUnread = b.is_read ? 1 : 0;

            if (aUnread !== bUnread) return aUnread - bUnread;

            if (a.source === 'tide' && b.source === 'tide') {

                return new Date(a.eventTime) - new Date(b.eventTime);

            }

            if (a.source === 'tide') return -1;

            if (b.source === 'tide') return 1;

            return new Date(b.created_at) - new Date(a.created_at);

        });

    }



    function renderItemHtml(item, isMobile) {

        const unreadClass = item.is_read ? '' : ' unread';

        const tideClass = item.source === 'tide' ? ' tide-notif' : '';

        const icon = getIcon(item.type, item.source);

        const timeStr = esc(timeLabel(item));

        const title = esc(item.title);

        const msg = esc(truncateMsg(item.message));

        const cat = categoryBadge(item);

        const dot = item.is_read ? '' : '<span class="notif-unread-dot" aria-hidden="true"></span>';



        if (isMobile) {

            return (

                '<div class="notification-item' + tideClass + unreadClass + ' d-flex align-items-start py-2 px-3"' +

                ' data-id="' + esc(item.id) + '" data-link="' + esc(item.link || '#') + '" data-source="' + esc(item.source || 'main') + '">' +

                icon +

                '<div class="notif-content ms-2">' +

                '<div class="notif-head">' + dot + cat +

                '<span class="notif-title">' + title + '</span>' +

                '<span class="notif-time">' + timeStr + '</span></div>' +

                '<div class="notif-msg">' + msg + '</div></div></div>'

            );

        }



        return (

            '<li><a class="dropdown-item notification-item' + tideClass + unreadClass + ' d-flex align-items-start py-2 px-3 w-100 text-wrap"' +

            ' href="#" data-id="' + esc(item.id) + '" data-link="' + esc(item.link || '#') + '" data-source="' + esc(item.source || 'main') + '">' +

            icon +

            '<div class="notif-content ms-2">' +

            '<div class="notif-head">' + dot + cat +

            '<span class="notif-title">' + title + '</span>' +

            '<span class="notif-time">' + timeStr + '</span></div>' +

            '<div class="notif-msg">' + msg + '</div></div></a></li>'

        );

    }



    function updateBadges(unreadCount) {

        badges.forEach(function (badge) {

            if (unreadCount > 0) {

                badge.textContent = unreadCount > 99 ? '99+' : unreadCount;

                badge.style.display = 'block';

            } else {

                badge.style.display = 'none';

            }

        });

        markAllBtns.forEach(function (btn) {

            btn.style.display = unreadCount > 0 ? 'inline-block' : 'none';

        });

    }



    function renderNotifications(data) {

        const sorted = sortNotifications(data);

        let desktopHtml = '';

        let mobileHtml = '';

        let unreadCount = 0;

        let tideCount = 0;



        sorted.forEach(function (item) {

            if (!item.is_read) unreadCount++;

            if (item.source === 'tide') tideCount++;

        });



        if (sorted.length === 0) {

            var emptyLabel = (window.t && t('notif.empty', 'ไม่มีการแจ้งเตือน')) || 'ไม่มีการแจ้งเตือน';

            desktopHtml = '<li><span class="dropdown-item text-center text-muted small py-4"><i class="fas fa-bell-slash me-2 opacity-50"></i>' + emptyLabel + '</span></li>';

            mobileHtml = '<div class="text-center py-5"><div class="notif-empty-icon"><i class="fas fa-bell-slash"></i></div><p class="text-muted mb-0">' + emptyLabel + '</p></div>';

        } else {

            let tideHeaderAdded = false;

            let systemHeaderAdded = false;



            sorted.forEach(function (item) {

                if (item.source === 'tide' && !tideHeaderAdded) {

                    const label = '<div class="notification-section-label"><i class="fas fa-water me-1"></i>' + ((window.t && t('notif.section.tide', 'น้ำขึ้นน้ำลง · พระสมุทรเจดีย์')) || 'น้ำขึ้นน้ำลง · พระสมุทรเจดีย์') + '</div>';

                    desktopHtml += '<li>' + label + '</li>';

                    mobileHtml += label;

                    tideHeaderAdded = true;

                }

                if (item.source !== 'tide' && !systemHeaderAdded && tideCount > 0) {

                    const label = '<div class="notification-section-label"><i class="fas fa-inbox me-1"></i>' + ((window.t && t('notif.section.other', 'ระบบอื่น')) || 'ระบบอื่น') + '</div>';

                    desktopHtml += '<li>' + label + '</li>';

                    mobileHtml += label;

                    systemHeaderAdded = true;

                }

                desktopHtml += renderItemHtml(item, false);

                mobileHtml += renderItemHtml(item, true);

            });

        }



        if (desktopList) desktopList.innerHTML = desktopHtml;

        if (mobileList) mobileList.innerHTML = mobileHtml;

        updateBadges(unreadCount);

    }



    const getCsrfToken = function () {

        const meta = document.querySelector('meta[name="csrf-token"]');

        return meta ? meta.getAttribute('content') : '';

    };



    function parseApiPayload(raw) {

        if (Array.isArray(raw)) {

            return { notifications: raw, unread_count: null };

        }

        return {

            notifications: raw.notifications || [],

            unread_count: typeof raw.unread_count === 'number' ? raw.unread_count : null

        };

    }



    function fetchNotifications() {

        const requests = [fetch(apiBase).then(function (res) { return res.json(); })];

        if (tideSettingsUrl) {

            requests.push(

                fetch(tideSettingsUrl)

                    .then(function (res) { return res.ok ? res.json() : null; })

                    .catch(function () { return null; })

            );

        }



        Promise.all(requests)

            .then(function (results) {

                const parsed = parseApiPayload(results[0]);

                const mainData = parsed.notifications;

                const tideCfg = results[1] || null;

                const tideItems = tideCfg ? buildTideNotifications(tideCfg) : [];

                renderNotifications(mainData.concat(tideItems));

            })

            .catch(function (err) {

                console.error("Error fetching notifications:", err);

                if (desktopList) {

                    desktopList.innerHTML = '<li><span class="dropdown-item text-center text-danger small py-3">' + ((window.t && t('notif.load_fail', 'โหลดแจ้งเตือนไม่สำเร็จ')) || 'โหลดแจ้งเตือนไม่สำเร็จ') + '</span></li>';

                }

            });

    }



    document.addEventListener('click', function (e) {

        const item = e.target.closest('.notification-item');

        if (!item) return;



        e.preventDefault();

        const id = item.getAttribute('data-id');

        const link = item.getAttribute('data-link');

        const source = item.getAttribute('data-source') || 'main';



        if (item.classList.contains('unread')) {

            item.classList.remove('unread');

            const dot = item.querySelector('.notif-unread-dot');

            if (dot) dot.remove();

            badges.forEach(function (badge) {

                let currentCount = parseInt(badge.textContent, 10);

                if (!isNaN(currentCount) && badge.textContent !== '99+') {

                    currentCount--;

                    if (currentCount <= 0) badge.style.display = 'none';

                    else badge.textContent = currentCount;

                }

            });

            if (badges.length > 0 && badges[0].style.display === 'none') {

                markAllBtns.forEach(function (btn) { btn.style.display = 'none'; });

            }

        }



        if (source === 'tide') {

            markTideNotifRead(id);

            if (link && link !== 'null' && link !== '#') {

                closeMobileNotif();

                window.location.href = link;

            }

            return;

        }



        fetch(apiBase + id + '/read?source=' + encodeURIComponent(source), {

            method: 'POST',

            headers: { 'X-CSRFToken': getCsrfToken() }

        })

            .then(function () {

                if (link && link !== 'null' && link !== '#') {

                    closeMobileNotif();

                    window.location.href = link;

                }

            })

            .catch(function (err) { console.error("Error marking notification as read:", err); });

    });



    markAllBtns.forEach(function (btn) {

        btn.addEventListener('click', function (e) {

            e.preventDefault();

            e.stopPropagation();



            const tideIds = [];

            document.querySelectorAll('.notification-item[data-source="tide"]').forEach(function (el) {

                tideIds.push(el.getAttribute('data-id'));

            });

            if (tideIds.length) markAllTideRead(tideIds);



            fetch(apiBase + 'read_all', {

                method: 'POST',

                headers: { 'X-CSRFToken': getCsrfToken() }

            })

                .then(function (res) { return res.json(); })

                .then(function (data) {

                    if (data.success) fetchNotifications();

                });

        });

    });



    const desktopDropdown = document.getElementById('notificationDropdownDesktop');

    if (desktopDropdown) {

        desktopDropdown.addEventListener('show.bs.dropdown', fetchNotifications);

    }



    fetchNotifications();

    setInterval(fetchNotifications, 60000);

});

