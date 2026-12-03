document.addEventListener('DOMContentLoaded', function () {
    var sheet = document.getElementById('portalMobileSheet');
    var menuBtn = document.getElementById('portalMobileMenuBtn');
    var closeBtn = document.getElementById('portalMobileSheetClose');
    var backdrop = document.getElementById('portalMobileSheetBackdrop');

    function openSheet() {
        if (!sheet) return;
        sheet.classList.add('is-open');
        sheet.setAttribute('aria-hidden', 'false');
        document.body.classList.add('portal-mobile-sheet-open');
        if (menuBtn) menuBtn.setAttribute('aria-expanded', 'true');
    }

    function closeSheet() {
        if (!sheet) return;
        sheet.classList.remove('is-open');
        sheet.setAttribute('aria-hidden', 'true');
        document.body.classList.remove('portal-mobile-sheet-open');
        if (menuBtn) {
            menuBtn.setAttribute('aria-expanded', 'false');
            menuBtn.focus();
        }
    }

    if (menuBtn) {
        menuBtn.addEventListener('click', function (e) {
            e.preventDefault();
            if (sheet && sheet.classList.contains('is-open')) closeSheet();
            else openSheet();
        });
    }

    if (closeBtn) closeBtn.addEventListener('click', closeSheet);
    if (backdrop) backdrop.addEventListener('click', closeSheet);

    if (sheet) {
        sheet.querySelectorAll('.portal-nav-link, .portal-btn-logout, .portal-user-chip').forEach(function (el) {
            el.addEventListener('click', function () {
                if (el.classList.contains('portal-help-toggle')) return;
                closeSheet();
            });
        });
        sheet.querySelectorAll('.portal-help-item').forEach(function (el) {
            el.addEventListener('click', closeSheet);
        });
    }

    document.querySelectorAll('[data-help-nav-toggle]').forEach(function (btn) {
        var wrap = btn.closest('.portal-help-nav');
        var menu = wrap && wrap.querySelector('.portal-help-menu');
        if (!menu) return;
        btn.addEventListener('click', function (e) {
            e.preventDefault();
            e.stopPropagation();
            var open = wrap.classList.toggle('is-open');
            menu.hidden = !open;
            btn.setAttribute('aria-expanded', open ? 'true' : 'false');
        });
    });

    document.addEventListener('click', function (e) {
        document.querySelectorAll('.portal-help-nav.is-open').forEach(function (wrap) {
            if (wrap.contains(e.target)) return;
            wrap.classList.remove('is-open');
            var menu = wrap.querySelector('.portal-help-menu');
            var btn = wrap.querySelector('[data-help-nav-toggle]');
            if (menu) menu.hidden = true;
            if (btn) btn.setAttribute('aria-expanded', 'false');
        });
    });

    document.addEventListener('keydown', function (e) {
        if (e.key === 'Escape' && sheet && sheet.classList.contains('is-open')) {
            closeSheet();
        }
    });

    var collapse = document.getElementById('navbarNav');
    if (collapse) {
        collapse.addEventListener('show.bs.collapse', function () {
            document.body.classList.add('portal-nav-open');
        });
        collapse.addEventListener('hidden.bs.collapse', function () {
            document.body.classList.remove('portal-nav-open');
        });
    }
});
