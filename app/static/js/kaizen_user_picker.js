/**
 * Searchable user picker — single or multi select for Kaizen workflow.
 */
(function (global) {
    'use strict';

    function escHtml(str) {
        return String(str == null ? '' : str)
            .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    }

    function initials(name) {
        return escHtml((name || '?').charAt(0).toUpperCase());
    }

    function avatarHtml(user, staticUrl, sm) {
        var cls = sm ? ' kz-up-avatar-sm' : '';
        var pic = user.profile_picture;
        if (pic) {
            return '<img src="' + escHtml(staticUrl + pic) + '" alt="" class="kz-up-avatar-img' + cls + '" ' +
                'onerror="this.style.display=\'none\';this.nextElementSibling.style.display=\'flex\'">' +
                '<span class="kz-up-avatar-fallback' + cls + '" style="display:none">' + initials(user.name) + '</span>';
        }
        return '<span class="kz-up-avatar-fallback' + cls + '">' + initials(user.name) + '</span>';
    }

    function matchUser(user, q) {
        if (!q) return true;
        q = q.toLowerCase();
        var blob = [
            user.name, user.employee_id, user.department, user.job_title, user.email,
            user.job_level ? ('jl' + user.job_level) : ''
        ].join(' ').toLowerCase();
        return blob.indexOf(q) !== -1;
    }

    function jobLevelBadge(user) {
        var raw = String((user && user.job_title) || '');
        var m = raw.match(/(JL|PC)\s*-?\s*\d+/i);
        if (m) {
            return '<span class="kz-up-jl">' + escHtml(m[0].replace(/\s+/g, '').toUpperCase()) + '</span>';
        }
        if (user && user.job_level > 0) {
            return '<span class="kz-up-jl">JL' + user.job_level + '</span>';
        }
        return '';
    }

    function createUserPicker(opts) {
        var root = document.getElementById(opts.rootId);
        if (!root) return null;

        var multi = !!opts.multi;
        var hidden = document.getElementById(opts.hiddenId);
        var trigger = document.getElementById(opts.triggerId);
        var panel = document.getElementById(opts.panelId);
        var searchInput = document.getElementById(opts.searchId);
        var listEl = document.getElementById(opts.listId);
        var emptyEl = document.getElementById(opts.emptyId);
        var chipsEl = document.getElementById(opts.chipsId);
        var staticUrl = opts.staticUrl || '/static/';

        var users = [];
        var selected = multi ? [] : null;
        var open = false;

        var placeholderEl = trigger && trigger.querySelector('.kz-user-picker-placeholder');
        var valueEl = trigger && trigger.querySelector('.kz-user-picker-value');

        function isSelected(id) {
            if (multi) {
                return selected.some(function (u) { return u.id === id; });
            }
            return selected && selected.id === id;
        }

        function renderList(filter) {
            var q = (filter || '').trim();
            var filtered = users.filter(function (u) { return matchUser(u, q); });
            if (!listEl) return;

            if (!filtered.length) {
                listEl.innerHTML = '';
                if (emptyEl) emptyEl.hidden = false;
                return;
            }
            if (emptyEl) emptyEl.hidden = true;

            listEl.innerHTML = filtered.map(function (u) {
                var active = isSelected(u.id) ? ' is-selected' : '';
                var badge = u.can_review_kaizen
                    ? '<span class="kz-up-badge">Supervisor</span>' : '';
                var jl = jobLevelBadge(u);
                var check = multi
                    ? '<span class="kz-up-check-box' + (active ? ' checked' : '') + '"><i class="fas fa-check"></i></span>'
                    : (active ? '<i class="fas fa-check kz-up-check"></i>' : '');
                return '<li class="kz-up-item' + active + '" role="option" data-id="' + u.id + '" tabindex="0">' +
                    check +
                    '<span class="kz-up-avatar">' + avatarHtml(u, staticUrl, false) + '</span>' +
                    '<span class="kz-up-meta">' +
                        '<strong>' + escHtml(u.name) + '</strong>' +
                        '<em>' + escHtml(u.department || '—') + '</em>' +
                        (u.employee_id ? '<code>' + escHtml(u.employee_id) + '</code>' : '') +
                    '</span>' +
                    jl + badge +
                '</li>';
            }).join('');
        }

        function renderChips() {
            if (!multi) return;
            if (chipsEl) {
                if (!selected.length) {
                    chipsEl.innerHTML = '';
                    chipsEl.hidden = true;
                } else {
                    chipsEl.hidden = false;
                    chipsEl.innerHTML = selected.map(function (u) {
                        return '<span class="kz-up-chip" data-id="' + u.id + '">' +
                            '<span class="kz-up-avatar kz-up-avatar-sm">' + avatarHtml(u, staticUrl, true) + '</span>' +
                            '<span>' + escHtml(u.name) + '</span>' +
                            '<button type="button" class="kz-up-chip-remove" aria-label="ลบ"><i class="fas fa-times"></i></button>' +
                        '</span>';
                    }).join('');
                }
            }
            if (hidden) hidden.value = selected.map(function (u) { return u.id; }).join(',');
        }

        function updateTrigger() {
            if (multi) {
                renderChips();
                if (placeholderEl) placeholderEl.hidden = selected.length > 0;
                if (valueEl) valueEl.hidden = true;
                return;
            }
            if (selected) {
                if (placeholderEl) placeholderEl.hidden = true;
                if (valueEl) {
                    valueEl.hidden = false;
                    valueEl.innerHTML =
                        '<span class="kz-up-avatar kz-up-avatar-sm">' + avatarHtml(selected, staticUrl, true) + '</span>' +
                        '<span class="kz-up-selected-text">' +
                            '<strong>' + escHtml(selected.name) + '</strong>' +
                            '<em>' + escHtml(selected.department || '') + '</em>' +
                        '</span>';
                }
                if (hidden) hidden.value = String(selected.id);
            } else {
                if (placeholderEl) placeholderEl.hidden = false;
                if (valueEl) { valueEl.hidden = true; valueEl.innerHTML = ''; }
                if (hidden) hidden.value = '';
            }
        }

        function setOpen(next) {
            open = next;
            if (panel) {
                panel.hidden = !open;
                if (open && trigger) {
                    var r = trigger.getBoundingClientRect();
                    panel.style.position = 'fixed';
                    panel.style.left = r.left + 'px';
                    panel.style.top = (r.bottom + 6) + 'px';
                    panel.style.width = Math.max(r.width, 320) + 'px';
                    panel.style.zIndex = '2000';
                }
            }
            if (trigger) trigger.setAttribute('aria-expanded', open ? 'true' : 'false');
            if (open && searchInput) {
                searchInput.value = '';
                renderList('');
                setTimeout(function () { searchInput.focus(); }, 50);
            }
        }

        function toggleUser(user) {
            if (!user) return;
            if (multi) {
                var idx = selected.findIndex(function (u) { return u.id === user.id; });
                if (idx >= 0) selected.splice(idx, 1);
                else {
                    var maxSelect = opts.maxSelect || 0;
                    if (maxSelect === 1) {
                        selected = [user];
                    } else if (maxSelect > 0 && selected.length >= maxSelect) {
                        if (global.KzDialog) {
                            global.KzDialog.warn('เลือกหัวหน้าได้สูงสุด ' + maxSelect + ' คน', 'ลบรายการเดิมก่อนเพิ่มใหม่');
                        }
                        return;
                    } else {
                        selected.push(user);
                    }
                }
                updateTrigger();
                renderList(searchInput ? searchInput.value : '');
                if (opts.onChange) opts.onChange(selected.slice());
            } else {
                selected = user;
                updateTrigger();
                renderList('');
                setOpen(false);
                if (opts.onChange) opts.onChange(selected);
            }
        }

        function setUsers(list) {
            users = list || [];
            renderList(searchInput ? searchInput.value : '');
        }

        function setValue(id) {
            if (multi) {
                setValues(id ? [id] : []);
                return;
            }
            if (!id) { selected = null; updateTrigger(); return; }
            var found = users.find(function (u) { return String(u.id) === String(id); });
            selected = found || { id: id, name: 'User #' + id, department: '' };
            updateTrigger();
            renderList('');
        }

        function setValues(ids) {
            if (!multi) { setValue(ids && ids[0]); return; }
            selected = (ids || []).map(function (id) {
                return users.find(function (u) { return String(u.id) === String(id); }) ||
                    { id: id, name: 'User #' + id, department: '' };
            });
            updateTrigger();
            renderList('');
            if (opts.onChange) opts.onChange(selected.slice());
        }

        function getValue() {
            if (multi) return selected.map(function (u) { return u.id; });
            return selected ? selected.id : null;
        }

        function getValues() {
            return multi ? selected.map(function (u) { return u.id; }) : (selected ? [selected.id] : []);
        }

        function getSelected() {
            if (multi) return selected.slice();
            return selected ? [selected] : [];
        }

        function clear() {
            if (multi) { selected = []; updateTrigger(); renderList(''); }
            else { selected = null; updateTrigger(); }
        }

        if (trigger) {
            trigger.addEventListener('click', function (e) {
                if (e.target.closest('.kz-up-chip-remove')) return;
                e.stopPropagation();
                setOpen(!open);
            });
        }

        if (chipsEl) {
            chipsEl.addEventListener('click', function (e) {
                var btn = e.target.closest('.kz-up-chip-remove');
                if (!btn) return;
                e.stopPropagation();
                var chip = btn.closest('.kz-up-chip');
                if (!chip) return;
                var id = parseInt(chip.getAttribute('data-id'), 10);
                selected = selected.filter(function (u) { return u.id !== id; });
                updateTrigger();
                renderList(searchInput ? searchInput.value : '');
                if (opts.onChange) opts.onChange(selected.slice());
            });
        }

        if (searchInput) {
            var timer;
            searchInput.addEventListener('input', function () {
                clearTimeout(timer);
                var q = this.value;
                timer = setTimeout(function () { renderList(q); }, 120);
            });
            searchInput.addEventListener('keydown', function (e) {
                if (e.key === 'Escape') { setOpen(false); e.preventDefault(); }
            });
        }

        function activateItem(item) {
            if (!item) return;
            var id = parseInt(item.getAttribute('data-id'), 10);
            var user = users.find(function (u) { return u.id === id; });
            if (user) toggleUser(user);
        }

        if (listEl) {
            listEl.addEventListener('click', function (e) {
                activateItem(e.target.closest('.kz-up-item'));
            });
            listEl.addEventListener('keydown', function (e) {
                if (e.key !== 'Enter' && e.key !== ' ') return;
                var item = e.target.closest('.kz-up-item');
                if (!item) return;
                e.preventDefault();
                activateItem(item);
            });
        }

        document.addEventListener('click', function (e) {
            if (!open) return;
            if (root.contains(e.target) || (panel && panel.contains(e.target))) return;
            setOpen(false);
        });

        updateTrigger();

        return {
            setUsers: setUsers,
            setValue: setValue,
            setValues: setValues,
            getValue: getValue,
            getValues: getValues,
            getSelected: getSelected,
            clear: clear,
            open: function () { setOpen(true); }
        };
    }

    global.KaizenUserPicker = { create: createUserPicker };
})(window);
