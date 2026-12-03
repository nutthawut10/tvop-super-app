/* Shared portal / admin favorites — same /api/favorites store */
(function (window) {
    'use strict';

    function getCSRF() {
        var el = document.querySelector('meta[name="csrf-token"]');
        return el ? el.getAttribute('content') : '';
    }

    function escapeHtml(str) {
        if (!str) return '';
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    }

    function initPortalFavorites(opts) {
        opts = opts || {};
        var FAV_API = opts.api;
        var gridSel = opts.grid || '#appGrid';
        var extraSel = opts.extra || '';
        var searchId = opts.searchId || 'portalSearch';
        var _favCache = [];
        var _activeCat = 'all';
        var _favBusy = false;

        function cards() {
            return document.querySelectorAll(gridSel + ' .sa-app' + (extraSel ? ', ' + extraSel : ''));
        }

        function favIds() {
            return _favCache.map(function (f) { return f.id; });
        }

        function isFavorited(id) {
            return favIds().indexOf(id) >= 0;
        }

        function cardPayload(card) {
            return {
                id: card.dataset.favId,
                name: card.dataset.favName || '',
                icon: card.dataset.favIcon || 'fas fa-th',
                color: card.dataset.favColor || '#64748b',
                url: card.dataset.favUrl || '',
                logo: card.dataset.favLogo || ''
            };
        }

        function setFavButtonState(btn, active) {
            if (!btn) return;
            btn.classList.toggle('active', active);
            btn.setAttribute('aria-pressed', active ? 'true' : 'false');
            var icon = btn.querySelector('i');
            if (icon) icon.className = active ? 'fas fa-star' : 'far fa-star';
        }

        function syncFavButtons() {
            document.querySelectorAll('[data-fav-id]').forEach(function (card) {
                setFavButtonState(card.querySelector('.sa-fav-btn'), isFavorited(card.dataset.favId));
            });
        }

        function pageFavIds() {
            var ids = [];
            document.querySelectorAll('[data-fav-id]').forEach(function (el) {
                if (el.dataset.favId) ids.push(el.dataset.favId);
            });
            return ids;
        }

        async function loadFavs() {
            try {
                var resp = await fetch(FAV_API, { credentials: 'same-origin' });
                if (!resp.ok) throw new Error('HTTP ' + resp.status);
                var data = await resp.json();
                _favCache = Array.isArray(data) ? data : [];
            } catch (e) {
                _favCache = [];
            }
            syncFavButtons();
            return _favCache;
        }

        async function toggleFav(btn) {
            if (_favBusy) return;
            var card = btn.closest('[data-fav-id]');
            if (!card) return;
            var payload = cardPayload(card);
            if (!payload.id || !payload.url) return;

            var idx = favIds().indexOf(payload.id);
            var removing = idx >= 0;
            _favBusy = true;
            btn.disabled = true;

            try {
                if (removing) {
                    var delResp = await fetch(FAV_API + '/' + encodeURIComponent(payload.id), {
                        method: 'DELETE',
                        headers: { 'X-CSRFToken': getCSRF() },
                        credentials: 'same-origin'
                    });
                    var delData = await delResp.json().catch(function () { return {}; });
                    if (!delResp.ok || delData.success === false) throw new Error((delData && delData.message) || 'ลบไม่สำเร็จ');
                    _favCache.splice(idx, 1);
                } else {
                    var addResp = await fetch(FAV_API, {
                        method: 'POST',
                        headers: {
                            'Content-Type': 'application/json',
                            'X-CSRFToken': getCSRF()
                        },
                        credentials: 'same-origin',
                        body: JSON.stringify(payload)
                    });
                    var addData = await addResp.json().catch(function () { return {}; });
                    if (!addResp.ok || addData.success === false) throw new Error((addData && addData.message) || 'บันทึกไม่สำเร็จ');
                    _favCache.push(payload);
                }
                syncFavButtons();
                renderFavs();
                applyFilters();
            } catch (err) {
                alert(err.message || 'ไม่สามารถจัดการรายการโปรดได้');
                await loadFavs();
                renderFavs();
                applyFilters();
            } finally {
                _favBusy = false;
                btn.disabled = false;
            }
        }

        async function removeFav(id) {
            if (_favBusy) return;
            _favBusy = true;
            try {
                var resp = await fetch(FAV_API + '/' + encodeURIComponent(id), {
                    method: 'DELETE',
                    headers: { 'X-CSRFToken': getCSRF() },
                    credentials: 'same-origin'
                });
                var data = await resp.json().catch(function () { return {}; });
                if (!resp.ok || data.success === false) throw new Error((data && data.message) || 'ลบไม่สำเร็จ');
                _favCache = _favCache.filter(function (f) { return f.id !== id; });
                syncFavButtons();
                renderFavs();
                applyFilters();
            } catch (err) {
                alert(err.message || 'ลบรายการโปรดไม่สำเร็จ');
                await loadFavs();
                renderFavs();
                applyFilters();
            } finally {
                _favBusy = false;
            }
        }

        function dockFavs() {
            var known = pageFavIds();
            if (!opts.onlyPageFavs) return _favCache;
            return _favCache.filter(function (f) { return known.indexOf(f.id) >= 0; });
        }

        function renderFavs() {
            var section = document.getElementById('favSection');
            var grid = document.getElementById('favGrid');
            var emptyHint = document.getElementById('favEmptyHint');
            var showAllBtn = document.getElementById('favShowAllBtn');
            if (!section || !grid) return;

            if (_activeCat === 'favorites') {
                section.style.display = 'none';
                if (showAllBtn) showAllBtn.hidden = true;
                return;
            }

            section.style.display = '';
            grid.innerHTML = '';
            var list = dockFavs();

            if (!list.length) {
                if (emptyHint) emptyHint.hidden = false;
                if (showAllBtn) showAllBtn.hidden = true;
                return;
            }

            if (emptyHint) emptyHint.hidden = true;
            if (showAllBtn) showAllBtn.hidden = false;

            list.forEach(function (f) {
                var a = document.createElement('a');
                a.href = f.url || '#';
                a.className = 'sa-quick-item';
                a.style.setProperty('--app-color', f.color || '#64748b');
                if (f.id) a.dataset.favId = f.id;
                var iconHtml = f.logo
                    ? '<div class="sa-quick-icon sa-quick-icon--logo"><img loading="lazy" decoding="async" src="' + escapeHtml(f.logo) + '" alt=""></div>'
                    : '<div class="sa-quick-icon"><i class="' + escapeHtml(f.icon || 'fas fa-th') + '"></i></div>';
                a.innerHTML = '<button type="button" class="sa-quick-remove" data-fav-remove="' + escapeHtml(f.id) + '" aria-label="ลบออกจากรายการโปรด"><i class="fas fa-times"></i></button>'
                    + iconHtml
                    + '<span class="sa-quick-label">' + escapeHtml(f.name || f.id) + '</span>';
                grid.appendChild(a);
            });
        }

        function applyFilters() {
            var searchEl = document.getElementById(searchId);
            var q = ((searchEl && searchEl.value) || '').trim().toLowerCase();
            var favSet = favIds();
            var hasVisible = false;
            var favOnly = _activeCat === 'favorites';

            cards().forEach(function (app) {
                var name = (app.dataset.favName || app.textContent || '').toLowerCase();
                var descEl = app.querySelector('.sa-app-desc');
                var desc = descEl ? descEl.textContent : '';
                var cat = app.dataset.cat || '';
                var favId = app.dataset.favId || '';
                var matchSearch = !q || name.indexOf(q) >= 0 || desc.toLowerCase().indexOf(q) >= 0;
                var matchCat = !favOnly && (_activeCat === 'all' || cat === _activeCat);
                var matchFav = favOnly && favSet.indexOf(favId) >= 0;
                var show = matchSearch && (matchCat || matchFav);
                app.style.display = show ? '' : 'none';
                if (show) hasVisible = true;
            });

            var favSec = document.getElementById('favSection');
            if (favSec && !favOnly) {
                favSec.style.display = (q || (_activeCat !== 'all' && _activeCat !== 'favorites')) ? 'none' : '';
            }

            var empty = document.getElementById('searchEmpty');
            var favEmpty = document.getElementById('favFilterEmpty');
            if (empty) {
                empty.style.display = (q && !favOnly && !hasVisible) ? '' : 'none';
                var term = document.getElementById('searchEmptyTerm');
                if (q && term) term.textContent = q;
            }
            if (favEmpty) {
                favEmpty.style.display = (favOnly && !hasVisible) ? '' : 'none';
            }

            renderFavs();
        }

        window.clearSearch = function () {
            var input = document.getElementById(searchId);
            if (!input) return;
            input.value = '';
            var clr = document.getElementById('searchClear');
            var kbd = document.getElementById('searchKbd');
            if (clr) clr.style.display = 'none';
            if (kbd) kbd.style.display = '';
            applyFilters();
            input.focus();
        };

        var searchInput = document.getElementById(searchId);
        var searchClear = document.getElementById('searchClear');
        var searchKbd = document.getElementById('searchKbd');
        if (searchKbd && /Mac/i.test(navigator.platform)) searchKbd.textContent = '⌘ K';

        if (searchInput) {
            searchInput.addEventListener('input', function () {
                var q = this.value.trim();
                if (searchClear) searchClear.style.display = q ? 'flex' : 'none';
                if (searchKbd) searchKbd.style.display = q ? 'none' : '';
                applyFilters();
            });
        }

        document.addEventListener('keydown', function (e) {
            if ((e.ctrlKey || e.metaKey) && e.key === 'k' && searchInput) {
                e.preventDefault();
                searchInput.focus();
                searchInput.select();
            }
            if (e.key === 'Escape' && searchInput && document.activeElement === searchInput) {
                window.clearSearch();
                searchInput.blur();
            }
        });

        document.querySelectorAll('.sa-cat-btn').forEach(function (btn) {
            btn.addEventListener('click', function () {
                document.querySelectorAll('.sa-cat-btn').forEach(function (b) { b.classList.remove('active'); });
                btn.classList.add('active');
                _activeCat = btn.dataset.cat || 'all';
                applyFilters();
            });
        });

        document.addEventListener('click', function (e) {
            var favBtn = e.target.closest('[data-fav-toggle]');
            if (favBtn) {
                e.preventDefault();
                e.stopPropagation();
                toggleFav(favBtn);
                return;
            }
            var removeBtn = e.target.closest('[data-fav-remove]');
            if (removeBtn) {
                e.preventDefault();
                e.stopPropagation();
                removeFav(removeBtn.getAttribute('data-fav-remove'));
            }
        });

        var favShowAllBtn = document.getElementById('favShowAllBtn');
        if (favShowAllBtn) {
            favShowAllBtn.addEventListener('click', function () {
                var favTab = document.querySelector('.sa-cat-btn[data-cat="favorites"]');
                if (favTab) favTab.click();
            });
        }

        (async function () {
            await loadFavs();
            renderFavs();
            applyFilters();
        })();
    }

    window.initPortalFavorites = initPortalFavorites;
})(window);
