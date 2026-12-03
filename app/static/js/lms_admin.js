/** LMS Admin — sidebar toggle + collapsible nav groups */
(function () {
    'use strict';

    var STORAGE_KEY = 'lms-admin-nav-groups';

    function toggleSidebar() {
        document.querySelector('.lms-admin-sidebar')?.classList.toggle('show');
        document.getElementById('lmsSidebarOverlay')?.classList.toggle('show');
    }

    function closeSidebar() {
        document.querySelector('.lms-admin-sidebar')?.classList.remove('show');
        document.getElementById('lmsSidebarOverlay')?.classList.remove('show');
    }

    function readGroupState() {
        try {
            return JSON.parse(localStorage.getItem(STORAGE_KEY) || '{}');
        } catch (e) {
            return {};
        }
    }

    function writeGroupState(state) {
        try {
            localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
        } catch (e) { /* ignore quota */ }
    }

    function setGroupOpen(group, open) {
        group.classList.toggle('is-open', open);
        var toggle = group.querySelector('.lms-nav-group-toggle');
        if (toggle) {
            toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
        }
    }

    function initNavGroups() {
        var groups = document.querySelectorAll('.lms-nav-group');
        if (!groups.length) return;

        var saved = readGroupState();

        groups.forEach(function (group) {
            var id = group.dataset.group;
            var hasActive = !!group.querySelector('.lms-sidebar-link.active');
            var open = false;

            if (hasActive) {
                open = true;
            } else if (saved[id] === true) {
                open = true;
            } else if (saved[id] === false) {
                open = false;
            }

            setGroupOpen(group, open);

            var toggle = group.querySelector('.lms-nav-group-toggle');
            toggle?.addEventListener('click', function () {
                var next = !group.classList.contains('is-open');
                setGroupOpen(group, next);
                saved = readGroupState();
                saved[id] = next;
                writeGroupState(saved);
            });
        });
    }

    function initSidebarLinks() {
        document.querySelectorAll('.lms-admin-sidebar .lms-sidebar-link').forEach(function (link) {
            link.addEventListener('click', function () {
                if (window.matchMedia('(max-width: 991.98px)').matches) {
                    closeSidebar();
                }
            });
        });
    }

    window.toggleSidebar = toggleSidebar;

    document.getElementById('lmsSidebarToggle')?.addEventListener('click', toggleSidebar);
    document.getElementById('lmsSidebarOverlay')?.addEventListener('click', toggleSidebar);

    document.addEventListener('DOMContentLoaded', function () {
        initNavGroups();
        initSidebarLinks();
    });
})();
