/**
 * Supervisor Team Dashboard — roster + scoped analytics + export.
 */
(function () {
    'use strict';

    var cfg = document.getElementById('kzSupervisorTeamData');
    if (!cfg) return;

    var teamUrl = cfg.getAttribute('data-team-url') || '';
    var analyticsUrl = cfg.getAttribute('data-analytics-url') || '';
    var exportUrl = cfg.getAttribute('data-export-url') || '';
    var staticUrl = cfg.getAttribute('data-static-url') || '/static/';
    var scope = cfg.getAttribute('data-default-scope') || 'team';
    var teamMembers = [];
    var analyticsReady = false;

    function esc(str) {
        return String(str == null ? '' : str)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;')
            .replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    }

    function initials(name) {
        var parts = String(name || '').trim().split(/\s+/);
        if (!parts.length) return '?';
        if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
        return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
    }

    function setText(id, val) {
        var el = document.getElementById(id);
        if (el) el.textContent = val;
    }

    function exportHref() {
        var base = exportUrl;
        var sep = base.indexOf('?') >= 0 ? '&' : '?';
        return base + sep + 'scope=' + encodeURIComponent(scope);
    }

    function syncExportLinks() {
        var href = exportHref();
        var topBtn = document.getElementById('supTeamExportBtn');
        if (topBtn) topBtn.setAttribute('href', href);
        var reportLink = document.querySelector('#kzAnalytics .kz-analytics-export');
        if (reportLink) reportLink.setAttribute('href', href);
    }

    function analyticsUrlWithScope() {
        var sep = analyticsUrl.indexOf('?') >= 0 ? '&' : '?';
        return analyticsUrl + sep + 'scope=' + encodeURIComponent(scope);
    }

    function sourceBadge(sources) {
        var labels = {
            profile: 'ตั้งหัวหน้า',
            department: 'แผนก'
        };
        return (sources || []).map(function (s) {
            return '<span class="kz-team-source kz-team-source--' + esc(s) + '">' +
                esc(labels[s] || s) + '</span>';
        }).join('');
    }

    function renderRoster(filterQ) {
        var grid = document.getElementById('teamRosterGrid');
        var meta = document.getElementById('teamRosterMeta');
        if (!grid) return;

        var q = (filterQ || '').trim().toLowerCase();
        var rows = teamMembers.filter(function (m) {
            if (!q) return true;
            return [m.name, m.employee_id, m.job_title, m.department]
                .join(' ').toLowerCase().indexOf(q) !== -1;
        });

        if (meta) {
            meta.textContent = rows.length + ' คน' +
                (q ? ' (กรองจาก ' + teamMembers.length + ')' : '') +
                ' · คลิกการ์ดเพื่อกรอง Analytics ตามชื่อ';
        }

        if (!rows.length) {
            grid.innerHTML = '<div class="kz-team-roster-empty">' +
                '<i class="fas fa-user-slash"></i>' +
                '<p>ยังไม่พบสมาชิกทีมในขอบเขตนี้</p>' +
                '<span>ระบบนับคนในแผนกเดียวกันที่ JL ต่ำกว่าคุณ หรือผู้ที่ตั้งคุณเป็นหัวหน้า Kaizen</span>' +
                '</div>';
            return;
        }

        grid.innerHTML = rows.map(function (m) {
            var st = m.stats || {};
            var pic = m.profile_picture
                ? '<img src="' + esc(staticUrl + m.profile_picture) + '" alt="" loading="lazy" ' +
                  'onerror="this.style.display=\'none\';this.nextElementSibling.style.display=\'flex\'">' +
                  '<span class="kz-team-avatar-fallback" style="display:none">' + esc(initials(m.name)) + '</span>'
                : '<span class="kz-team-avatar-fallback">' + esc(initials(m.name)) + '</span>';
            var jl = m.job_level ? ('JL' + m.job_level) : (m.job_title || '—');
            return '<article class="kz-team-card" role="listitem" data-user-id="' + m.id + '" tabindex="0">' +
                '<div class="kz-team-card-top">' +
                    '<div class="kz-team-avatar">' + pic + '</div>' +
                    '<div class="kz-team-card-id">' +
                        '<strong>' + esc(m.name) + '</strong>' +
                        '<span>' + esc(m.employee_id || '') +
                        (m.department ? ' · ' + esc(m.department) : '') + '</span>' +
                        '<em>' + esc(jl) + (m.job_title && m.job_level ? ' · ' + esc(m.job_title) : '') + '</em>' +
                    '</div>' +
                '</div>' +
                '<div class="kz-team-card-sources">' + sourceBadge(m.sources) + '</div>' +
                '<div class="kz-team-card-stats">' +
                    '<span><b>' + (st.total || 0) + '</b> งาน</span>' +
                    '<span><b>' + (st.pending || 0) + '</b> ค้าง</span>' +
                    '<span><b>' + ((st.approved || 0) + (st.implemented || 0)) + '</b> ผ่าน</span>' +
                    '<span><b>' + (st.points || 0) + '</b> คะแนน</span>' +
                '</div>' +
            '</article>';
        }).join('');

        grid.querySelectorAll('.kz-team-card').forEach(function (card) {
            card.addEventListener('click', function () {
                var id = parseInt(card.getAttribute('data-user-id'), 10);
                var member = teamMembers.find(function (x) { return x.id === id; });
                if (!member || !window.KaizenAnalytics) return;
                // Re-render report filtered via analytics chip path if available.
                var leaders = document.querySelectorAll('#kzDashTopSubmitters [data-user-id]');
                var matched = false;
                leaders.forEach(function (el) {
                    if (parseInt(el.getAttribute('data-user-id'), 10) === id) {
                        el.click();
                        matched = true;
                    }
                });
                if (!matched) {
                    var analyticsEl = document.getElementById('kzAnalytics');
                    if (analyticsEl && analyticsEl.scrollIntoView) {
                        analyticsEl.scrollIntoView({ behavior: 'smooth', block: 'start' });
                    }
                }
            });
        });
    }

    function applySummary(summary) {
        summary = summary || {};
        setText('teamStatSize', String(summary.team_size || 0));
        setText('teamStatSubmitters', String(summary.active_submitters || 0));
        setText('teamStatParticipation', (summary.participation_rate || 0) + '%');
        setText('teamStatMyPending', String(summary.my_review_pending || 0));

        if (scope === 'assigned') {
            setText('teamStatIdeas', String(summary.assigned_ideas || 0));
            setText('teamStatPending', String(summary.assigned_pending || 0));
        } else if (scope === 'all') {
            setText('teamStatIdeas', String(summary.all_ideas || 0));
            setText('teamStatPending', String(summary.all_pending || 0));
        } else {
            setText('teamStatIdeas', String(summary.team_ideas || 0));
            setText('teamStatPending', String(summary.team_pending || 0));
        }
    }

    async function loadTeam() {
        try {
            var res = await fetch(teamUrl, { credentials: 'same-origin' });
            var data = await res.json();
            if (!data.success) throw new Error(data.message || 'โหลดทีมไม่สำเร็จ');
            teamMembers = data.team || [];
            applySummary(data.summary);
            var searchEl = document.getElementById('teamRosterSearch');
            renderRoster(searchEl ? searchEl.value : '');
        } catch (err) {
            var grid = document.getElementById('teamRosterGrid');
            if (grid) {
                grid.innerHTML = '<div class="kz-team-roster-empty"><p>' +
                    esc(err.message || 'โหลดไม่สำเร็จ') + '</p></div>';
            }
        }
    }

    function initAnalytics() {
        if (!window.KaizenAnalytics || !analyticsUrl) return;
        var url = analyticsUrlWithScope();
        if (!analyticsReady) {
            window.KaizenAnalytics.init({
                analyticsUrl: url,
                mode: 'supervisor'
            });
            analyticsReady = true;
        } else if (typeof window.KaizenAnalytics.setAnalyticsUrl === 'function') {
            window.KaizenAnalytics.setAnalyticsUrl(url);
        } else {
            window.KaizenAnalytics.init({
                analyticsUrl: url,
                mode: 'supervisor'
            });
        }
        syncExportLinks();
    }

    function bindScope() {
        document.querySelectorAll('.kz-team-scope-btn').forEach(function (btn) {
            btn.addEventListener('click', function () {
                document.querySelectorAll('.kz-team-scope-btn').forEach(function (b) {
                    b.classList.remove('active');
                });
                btn.classList.add('active');
                scope = btn.getAttribute('data-scope') || 'team';
                syncExportLinks();
                initAnalytics();
                loadTeam();
            });
        });
    }

    function bindSearch() {
        var input = document.getElementById('teamRosterSearch');
        if (!input) return;
        var timer;
        input.addEventListener('input', function () {
            clearTimeout(timer);
            timer = setTimeout(function () {
                renderRoster(input.value);
            }, 180);
        });
    }

    bindScope();
    bindSearch();
    syncExportLinks();
    loadTeam();
    initAnalytics();
})();
