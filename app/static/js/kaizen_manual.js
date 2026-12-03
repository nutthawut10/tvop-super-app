/**
 * Kaizen user manual — TOC highlight, search, print, refresh shots.
 */
(function () {
    'use strict';

    var toc = document.getElementById('kzManualToc');
    var main = document.getElementById('kzManualMain');
    if (!main) return;

    var links = Array.prototype.slice.call(document.querySelectorAll('.kz-manual-toc-link'));
    var sections = Array.prototype.slice.call(document.querySelectorAll('.kz-manual-section'));

    function setActive(id) {
        links.forEach(function (link) {
            link.classList.toggle('is-active', link.getAttribute('data-section') === id);
        });
    }

    function onScroll() {
        var current = sections[0] ? sections[0].getAttribute('data-section') : '';
        var offset = 120;
        for (var i = 0; i < sections.length; i++) {
            var rect = sections[i].getBoundingClientRect();
            if (rect.top - offset <= 0) {
                current = sections[i].getAttribute('data-section');
            }
        }
        if (current) setActive(current);
    }

    window.addEventListener('scroll', onScroll, { passive: true });
    onScroll();

    links.forEach(function (link) {
        link.addEventListener('click', function () {
            var id = link.getAttribute('data-section');
            setActive(id);
        });
    });

    var search = document.getElementById('kzManualSearch');
    if (search) {
        search.addEventListener('input', function () {
            var q = (search.value || '').trim().toLowerCase();
            var any = false;
            sections.forEach(function (sec) {
                var text = sec.textContent.toLowerCase();
                var show = !q || text.indexOf(q) !== -1;
                if (show) any = true;
                sec.classList.toggle('is-dim', Boolean(q) && !show);
                var tocLink = toc
                    ? toc.querySelector('.kz-manual-toc-link[data-section="' + sec.getAttribute('data-section') + '"]')
                    : null;
                if (tocLink) tocLink.style.display = show ? '' : 'none';
            });
            // Zero matches: restore everything so TOC does not stay empty
            if (q && !any) {
                sections.forEach(function (sec) {
                    sec.classList.remove('is-dim');
                    var tocLink = toc
                        ? toc.querySelector('.kz-manual-toc-link[data-section="' + sec.getAttribute('data-section') + '"]')
                        : null;
                    if (tocLink) tocLink.style.display = '';
                });
            }
        });
    }

    var printBtn = document.getElementById('kzManualPrintBtn');
    if (printBtn) {
        printBtn.addEventListener('click', function () {
            document.body.classList.add('kz-print-manual');
            window.print();
        });
    }
    window.addEventListener('afterprint', function () {
        document.body.classList.remove('kz-print-manual');
    });

    var refreshBtn = document.getElementById('kzManualRefreshShots');
    if (refreshBtn) {
        refreshBtn.addEventListener('click', async function () {
            var url = refreshBtn.getAttribute('data-url');
            if (!url) return;
            refreshBtn.disabled = true;
            var old = refreshBtn.innerHTML;
            refreshBtn.innerHTML = '<i class="fas fa-spinner fa-spin"></i> กำลังแคป...';
            try {
                var token = '';
                var meta = document.querySelector('meta[name="csrf-token"]');
                if (meta) token = meta.getAttribute('content') || '';
                var res = await fetch(url, {
                    method: 'POST',
                    credentials: 'same-origin',
                    headers: {
                        'X-CSRFToken': token,
                        'Content-Type': 'application/json',
                        'Accept': 'application/json'
                    },
                    body: '{}'
                });
                var ct = (res.headers.get('content-type') || '');
                if (!res.ok || ct.indexOf('application/json') === -1) {
                    throw new Error(res.status === 401 || res.status === 403
                        ? 'กรุณาเข้าสู่ระบบใหม่แล้วลองอีกครั้ง'
                        : 'แคปไม่สำเร็จ (HTTP ' + res.status + ')');
                }
                var data = await res.json();
                if (!data.success) throw new Error(data.message || 'แคปไม่สำเร็จ');
                // Reload first so cache-busted figure URLs take effect
                window.location.reload();
            } catch (err) {
                if (window.KzDialog && window.KzDialog.error) {
                    window.KzDialog.error(err.message || 'แคปไม่สำเร็จ');
                } else {
                    alert(err.message || 'แคปไม่สำเร็จ');
                }
                refreshBtn.disabled = false;
                refreshBtn.innerHTML = old;
            }
        });
    }
})();
