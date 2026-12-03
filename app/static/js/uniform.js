(function () {
    function csrf() {
        var m = document.querySelector('meta[name="csrf-token"]');
        return m ? m.content : '';
    }
    function toast(msg, err) {
        var el = document.getElementById('ufToast');
        if (!el) {
            el = document.createElement('div');
            el.id = 'ufToast';
            el.className = 'uf-toast';
            el.setAttribute('role', 'status');
            el.setAttribute('aria-live', 'polite');
            document.body.appendChild(el);
        }
        el.textContent = msg;
        el.classList.toggle('err', !!err);
        el.classList.add('show');
        clearTimeout(el._t);
        el._t = setTimeout(function () { el.classList.remove('show'); }, 2400);
    }
    window.ufToast = toast;

    function api(path) {
        var p = window.UF_PREFIX || '/uniform';
        return p + path;
    }
    function updateCartBadges(count) {
        if (count == null) return;
        document.querySelectorAll('[data-uf-cart-count]').forEach(function (el) {
            el.textContent = count;
            if (el.hasAttribute('data-uf-cart-badge')) {
                el.hidden = !count;
            }
        });
        var n = document.getElementById('ufCartCount');
        if (n) n.textContent = count;
    }
    function post(url, body) {
        return fetch(url, {
            method: 'POST',
            credentials: 'same-origin',
            headers: {
                'Content-Type': 'application/json',
                'X-CSRFToken': csrf(),
                'X-Requested-With': 'XMLHttpRequest',
                'Accept': 'application/json'
            },
            body: JSON.stringify(body || {})
        }).then(function (r) {
            var ctype = (r.headers.get('content-type') || '');
            if (ctype.indexOf('application/json') === -1) {
                if (r.status === 401) {
                    return { success: false, message: 'กรุณาเข้าสู่ระบบ', _ok: false };
                }
                return { success: false, message: 'ตอบกลับไม่ถูกต้อง กรุณารีเฟรชหน้า', _ok: false };
            }
            return r.json().then(function (data) {
                data._ok = r.ok;
                return data;
            }).catch(function () {
                return { success: false, message: 'ตอบกลับไม่ถูกต้อง', _ok: false };
            });
        });
    }

    function ufConfirm(message, opts) {
        opts = opts || {};
        if (message && typeof message === 'object') { opts = message; message = opts.message || ''; }
        return new Promise(function (resolve) {
            var root = document.createElement('div');
            root.className = 'uf-confirm';
            root.setAttribute('role', 'dialog');
            root.setAttribute('aria-modal', 'true');
            var card = document.createElement('div');
            card.className = 'uf-confirm-card';
            var ico = document.createElement('div');
            ico.className = 'uf-confirm-ico' + (opts.danger ? ' is-danger' : '');
            var icon = document.createElement('i');
            icon.className = 'fas ' + (opts.icon || (opts.danger ? 'fa-triangle-exclamation' : 'fa-circle-question'));
            ico.appendChild(icon);
            var title = document.createElement('h2');
            title.textContent = opts.title || 'ยืนยัน';
            var body = document.createElement('p');
            body.textContent = message || opts.message || '';
            card.appendChild(ico);
            card.appendChild(title);
            card.appendChild(body);
            var matchInput = null;
            if (opts.match) {
                var typed = document.createElement('label');
                typed.className = 'uf-confirm-type';
                var hint = document.createElement('span');
                hint.appendChild(document.createTextNode('พิมพ์ '));
                var phrase = document.createElement('b');
                phrase.textContent = String(opts.match);
                hint.appendChild(phrase);
                hint.appendChild(document.createTextNode(' ให้ตรงทุกตัว'));
                matchInput = document.createElement('input');
                matchInput.className = 'uf-input';
                matchInput.type = 'text';
                matchInput.autocomplete = 'off';
                matchInput.spellcheck = false;
                matchInput.setAttribute('aria-label', 'พิมพ์ ' + opts.match + ' เพื่อยืนยัน');
                typed.appendChild(hint);
                typed.appendChild(matchInput);
                card.appendChild(typed);
            }
            if (opts.stats && opts.stats.length) {
                var stats = document.createElement('div');
                stats.className = 'uf-confirm-stats';
                opts.stats.forEach(function (s) {
                    var tile = document.createElement('div');
                    tile.className = 'uf-confirm-stat' + (s.short ? ' is-short' : '');
                    var lab = document.createElement('span');
                    lab.textContent = s.label;
                    var val = document.createElement('strong');
                    val.textContent = s.value;
                    tile.appendChild(lab);
                    tile.appendChild(val);
                    stats.appendChild(tile);
                });
                card.appendChild(stats);
            }
            var actions = document.createElement('div');
            actions.className = 'uf-confirm-actions';
            var cancel = document.createElement('button');
            cancel.type = 'button';
            cancel.className = 'uf-btn uf-btn-ghost';
            cancel.textContent = opts.cancel || 'ยกเลิก';
            var ok = document.createElement('button');
            ok.type = 'button';
            ok.className = 'uf-btn uf-btn-primary' + (opts.danger ? ' is-danger' : '');
            ok.textContent = opts.ok || 'ยืนยัน';
            actions.appendChild(cancel);
            actions.appendChild(ok);
            card.appendChild(actions);
            if (matchInput) {
                ok.disabled = true;
                ok.textContent = 'พิมพ์เลขที่ก่อน';
                matchInput.addEventListener('input', function () {
                    var ready = matchInput.value.trim() === String(opts.match);
                    ok.disabled = !ready;
                    ok.textContent = ready ? (opts.ok || 'ยืนยัน') : 'พิมพ์เลขที่ก่อน';
                });
                matchInput.addEventListener('keydown', function (ev) {
                    if (ev.key === 'Enter') {
                        ev.preventDefault();
                        if (!ok.disabled) finish(true);
                    }
                });
            }
            root.appendChild(card);
            var done = false;
            function finish(yes) {
                if (done) return;
                done = true;
                document.removeEventListener('keydown', onKey);
                root.remove();
                resolve(!!yes);
            }
            function onKey(ev) {
                if (ev.key === 'Escape') { ev.preventDefault(); finish(false); }
            }
            cancel.addEventListener('click', function () { finish(false); });
            ok.addEventListener('click', function () { finish(true); });
            root.addEventListener('click', function (ev) { if (ev.target === root) finish(false); });
            document.addEventListener('keydown', onKey);
            document.body.appendChild(root);
            if (matchInput) matchInput.focus();
            else ok.focus();
        });
    }
    window.ufConfirm = ufConfirm;

    // ฟอร์มธรรมดา: ยืนยันก่อนส่ง (data-uf-confirm) และกันส่งซ้ำ (data-uf-once / data-uf-confirm)
    // ฟังที่ document เพื่อให้ฟอร์มที่ถูกสร้างทีหลัง (เช่น เปิดการ์ดสินค้า) ใช้ชุดเดียวกัน
    document.addEventListener('submit', function (e) {
        var form = e.target;
        if (!form || form.nodeName !== 'FORM') return;
        if (!form.hasAttribute('data-uf-confirm') && !form.hasAttribute('data-uf-once')) return;
        if (form.getAttribute('data-busy') === '1' || form.getAttribute('data-uf-asking') === '1') {
            e.preventDefault();
            return;
        }
        if (form.getAttribute('data-uf-pass') === '1') return;
        var msg = form.getAttribute('data-uf-confirm');
        if (!msg) {
            form.setAttribute('data-busy', '1');
            var go = e.submitter || form.querySelector('button[type=submit]');
            if (go) go.disabled = true;
            return;
        }
        e.preventDefault();
        form.setAttribute('data-uf-asking', '1');
        ufConfirm(msg, { title: 'ยืนยันอีกครั้ง', ok: 'ยืนยัน', cancel: 'ยกเลิก', danger: true }).then(function (yes) {
            form.removeAttribute('data-uf-asking');
            if (!yes) return;
            form.setAttribute('data-uf-pass', '1');
            form.setAttribute('data-busy', '1');
            var submit = form.querySelector('button[type=submit]');
            if (submit) submit.disabled = true;
            form.submit();
        });
    }, true);

    function cartSizesReady() {
        var ok = true;
        document.querySelectorAll('[data-cart-variant]').forEach(function (s) {
            if (!s.value) ok = false;
        });
        document.querySelectorAll('[data-cart-extra]').forEach(function (s) {
            if (!s.value) ok = false;
        });
        document.querySelectorAll('[data-cart-cut]').forEach(function (s) {
            if (!s.value) ok = false;
        });
        return ok;
    }
    function syncCheckoutBtn() {
        var btn = document.getElementById('ufCheckoutBtn');
        var warn = document.getElementById('ufMissingSize');
        var ready = cartSizesReady();
        if (btn && !btn.getAttribute('data-locked')) {
            btn.disabled = !ready;
        }
        if (warn) warn.hidden = ready;
    }

    var packagePick = { id: '', data: null, gender: '', shirt: '', pants: [], cut: '' };

    function pantsNeed() {
        var data = packagePick.data;
        return data && data.pants_count ? data.pants_count : 0;
    }

    function pantsSum() {
        return (packagePick.pants || []).reduce(function (sum, row) { return sum + (row.qty || 0); }, 0);
    }

    function pantsRow(id) {
        return (packagePick.pants || []).filter(function (row) { return String(row.id) === String(id); })[0] || null;
    }

    function fillPick(box, items, selected, pick) {
        if (!box) return;
        box.innerHTML = '';
        if (!items.length) {
            var empty = document.createElement('p');
            empty.className = 'uf-note';
            empty.textContent = 'ยังไม่มีสินค้าเพศนี้ในแคตตาล็อก';
            box.appendChild(empty);
            return;
        }
        items.forEach(function (item) {
            var key = String(item.id != null ? item.id : item.code);
            var btn = document.createElement('button');
            btn.type = 'button';
            var caption = item.label || item.name || '';
            btn.className = 'uf-pick-opt' + (key === String(selected) ? ' on' : '');
            btn.textContent = caption;
            if (item.image) {
                btn.setAttribute('data-uf-sample', item.image);
                btn.setAttribute('data-uf-sample-name', caption);
            }
            btn.addEventListener('click', function () { pick(item, key); });
            box.appendChild(btn);
        });
    }

    function setPantsQty(id, next) {
        var row = pantsRow(id);
        var need = pantsNeed();
        if (!row || next < 1 || next > need || next === row.qty) return;
        if (next < row.qty) {
            row.qty = next;
            renderPackagePicker();
            return;
        }
        var steal = (pantsSum() - row.qty + next) - need;
        if (steal > 0) {
            var donors = packagePick.pants.filter(function (item) {
                return String(item.id) !== String(id) && item.qty > 1;
            }).sort(function (a, b) { return b.qty - a.qty; });
            donors.forEach(function (donor) {
                if (steal <= 0) return;
                var give = Math.min(steal, donor.qty - 1);
                donor.qty -= give;
                steal -= give;
            });
            if (steal > 0) {
                toast('รวมครบ ' + need + ' ตัวแล้ว ลดแบบอื่นก่อน', true);
                return;
            }
        }
        row.qty = next;
        renderPackagePicker();
    }

    function togglePants(id) {
        var need = pantsNeed();
        var row = pantsRow(id);
        if (row) {
            var leftover = row.qty;
            packagePick.pants = packagePick.pants.filter(function (item) { return String(item.id) !== String(id); });
            if (packagePick.pants.length) packagePick.pants[0].qty += leftover;
        } else if (!packagePick.pants.length) {
            packagePick.pants = [{ id: id, qty: need || 1 }];
        } else {
            var donor = packagePick.pants.slice().sort(function (a, b) { return b.qty - a.qty; })[0];
            if (!donor || donor.qty <= 1) {
                toast('ลดจำนวนแบบที่เลือกไว้ก่อน จึงจะเพิ่มแบบใหม่ได้', true);
                return;
            }
            donor.qty -= 1;
            packagePick.pants.push({ id: id, qty: 1 });
        }
        renderPackagePicker();
    }

    function fillPants(box, items) {
        if (!box) return;
        box.innerHTML = '';
        var meter = document.getElementById('ufPickPantsMeter');
        var need = pantsNeed();
        var sum = pantsSum();
        if (meter) {
            meter.textContent = need ? (sum + '/' + need + ' ตัว') : '';
            meter.className = sum === need && need ? 'is-ok' : 'is-short';
        }
        if (!items.length) {
            var empty = document.createElement('p');
            empty.className = 'uf-note';
            empty.textContent = 'ยังไม่มีกางเกงเพศนี้ในแคตตาล็อก';
            box.appendChild(empty);
            return;
        }
        items.forEach(function (item) {
            var key = String(item.id);
            var chosen = pantsRow(key);
            var card = document.createElement('div');
            card.className = 'uf-pick-opt uf-pick-pants' + (chosen ? ' on' : '');
            card.setAttribute('role', 'button');
            card.setAttribute('tabindex', '0');
            card.setAttribute('aria-pressed', chosen ? 'true' : 'false');
            if (item.image) {
                card.setAttribute('data-uf-sample', item.image);
                card.setAttribute('data-uf-sample-name', item.name || '');
            }
            var mark = document.createElement('i');
            mark.className = chosen ? 'fas fa-circle-check' : 'far fa-circle';
            mark.setAttribute('aria-hidden', 'true');
            var photo = document.createElement('span');
            photo.className = 'uf-pick-photo';
            if (item.image) {
                var img = document.createElement('img');
                img.src = item.image;
                img.alt = '';
                photo.appendChild(img);
            } else {
                photo.textContent = 'กางเกง';
            }
            var name = document.createElement('b');
            name.textContent = item.name || '';
            card.appendChild(mark);
            card.appendChild(photo);
            card.appendChild(name);
            if (chosen) {
                var qty = document.createElement('div');
                qty.className = 'uf-pick-qty';
                var minus = document.createElement('button');
                minus.type = 'button';
                minus.textContent = '−';
                minus.setAttribute('aria-label', 'ลดจำนวน');
                var count = document.createElement('strong');
                count.textContent = String(chosen.qty);
                var plus = document.createElement('button');
                plus.type = 'button';
                plus.textContent = '+';
                plus.setAttribute('aria-label', 'เพิ่มจำนวน');
                minus.addEventListener('click', function (e) {
                    e.stopPropagation();
                    if (chosen.qty <= 1) togglePants(key);
                    else setPantsQty(key, chosen.qty - 1);
                });
                plus.addEventListener('click', function (e) {
                    e.stopPropagation();
                    setPantsQty(key, chosen.qty + 1);
                });
                qty.appendChild(minus);
                qty.appendChild(count);
                qty.appendChild(plus);
                card.appendChild(qty);
            }
            card.addEventListener('click', function () { togglePants(key); });
            card.addEventListener('keydown', function (e) {
                if (e.key === 'Enter' || e.key === ' ') {
                    e.preventDefault();
                    togglePants(key);
                }
            });
            box.appendChild(card);
        });
    }

    function renderPackagePicker() {
        var data = packagePick.data;
        if (!data) return;
        var genderBox = document.getElementById('ufPickGender');
        function sampleFor(rows, gender) {
            var exact = (rows || []).filter(function (row) { return row.gender === gender && row.image; })[0];
            if (exact) return exact.image;
            var shared = (rows || []).filter(function (row) { return row.gender === 'unisex' && row.image; })[0];
            return shared ? shared.image : '';
        }
        fillPick(genderBox, [
            { code: 'male', name: 'ชาย', image: sampleFor(data.shirts, 'male') },
            { code: 'female', name: 'หญิง', image: sampleFor(data.shirts, 'female') }
        ], packagePick.gender, function (_item, key) {
            if (packagePick.gender !== key) {
                packagePick.shirt = '';
                packagePick.pants = [];
            }
            packagePick.gender = key;
            renderPackagePicker();
        });
        var shirtStep = document.getElementById('ufPickShirtStep');
        var pantsStep = document.getElementById('ufPickPantsStep');
        var cutStep = document.getElementById('ufPickCutStep');
        var showRest = !!packagePick.gender;
        if (shirtStep) shirtStep.hidden = !(showRest && data.needs_shirt);
        if (pantsStep) pantsStep.hidden = !(showRest && data.needs_pants);
        if (cutStep) cutStep.hidden = !(showRest && data.cuts && data.cuts.length);
        var pantsLabel = document.getElementById('ufPickPantsLabel');
        if (pantsLabel) pantsLabel.textContent = data.needs_shirt ? '3. กางเกง' : '2. กางเกง';
        if (!showRest) return;
        var shirts = (data.shirts || []).filter(function (row) {
            return row.gender === packagePick.gender || row.gender === 'unisex';
        });
        var pants = (data.pants || []).filter(function (row) {
            return row.gender === packagePick.gender || row.gender === 'unisex';
        });
        if (packagePick.shirt && !shirts.some(function (row) { return String(row.id) === String(packagePick.shirt); })) packagePick.shirt = '';
        packagePick.pants = (packagePick.pants || []).filter(function (row) {
            return pants.some(function (item) { return String(item.id) === String(row.id); });
        });
        fillPick(document.getElementById('ufPickShirt'), shirts, packagePick.shirt, function (_item, key) {
            packagePick.shirt = key;
            renderPackagePicker();
        });
        fillPants(document.getElementById('ufPickPants'), pants);
        fillPick(document.getElementById('ufPickCut'), data.cuts || [], packagePick.cut, function (_item, key) {
            packagePick.cut = key;
            renderPackagePicker();
        });
    }

    function closePackagePicker() {
        var modal = document.getElementById('ufPick');
        if (modal) modal.hidden = true;
        packagePick.data = null;
        if (typeof hideSample === 'function') hideSample();
    }

    function openPackagePicker(btn) {
        var modal = document.getElementById('ufPick');
        if (!modal) return;
        btn.disabled = true;
        post(api('/api/package-choices/' + btn.getAttribute('data-uf-package')), {}).then(function (data) {
            btn.disabled = false;
            if (!data.success) { toast(data.message || 'เปิดตัวเลือกไม่ได้', true); return; }
            packagePick = {
                id: btn.getAttribute('data-uf-package'),
                data: data,
                gender: '',
                shirt: '',
                pants: [],
                cut: ''
            };
            var title = document.getElementById('ufPickTitle');
            var lead = document.getElementById('ufPickLead');
            if (title) title.textContent = data.name || 'เลือกชนิดสินค้า';
            if (lead) {
                var hint = data.gender === 'female' ? 'หญิง' : 'ชาย';
                var cutNote = data.cuts && data.cuts.length && data.set_name ? ' และแบบ' + data.set_name : '';
                lead.textContent = 'เลือกเพศก่อน แล้วเลือกเสื้อและกางเกงได้หลายแบบ' + cutNote + ' · จากข้อมูลพนักงานแนะนำ ' + hint;
            }
            renderPackagePicker();
            modal.hidden = false;
        }).catch(function () {
            btn.disabled = false;
            toast('เครือข่ายมีปัญหา', true);
        });
    }

    var pickCancel = document.getElementById('ufPickCancel');
    if (pickCancel) pickCancel.addEventListener('click', closePackagePicker);
    var pickModal = document.getElementById('ufPick');
    if (pickModal) {
        pickModal.addEventListener('click', function (e) {
            if (e.target === pickModal) closePackagePicker();
        });
    }
    var pickOk = document.getElementById('ufPickOk');
    if (pickOk) {
        pickOk.addEventListener('click', function () {
            var data = packagePick.data;
            if (!data) return;
            if (!packagePick.gender) { toast('กรุณาเลือกเพศ', true); return; }
            if (data.needs_shirt && !packagePick.shirt) { toast('กรุณาเลือกเสื้อ', true); return; }
            if (data.needs_pants && !packagePick.pants.length) { toast('กรุณาเลือกกางเกงอย่างน้อย 1 แบบ', true); return; }
            if (data.needs_pants && pantsSum() !== pantsNeed()) {
                toast('จำนวนกางเกงรวมกันต้องเท่ากับ ' + pantsNeed() + ' ตัว', true);
                return;
            }
            if (data.cuts && data.cuts.length && !packagePick.cut) { toast('กรุณาเลือกแบบชุด', true); return; }
            pickOk.disabled = true;
            post(api('/api/apply-package'), {
                package_id: packagePick.id,
                gender: packagePick.gender,
                shirt_product_id: packagePick.shirt,
                pants: packagePick.pants.map(function (row) { return { id: row.id, qty: row.qty }; }),
                cut: packagePick.cut
            }).then(function (res) {
                pickOk.disabled = false;
                if (!res.success) { toast(res.message || 'ใส่รูปแบบไม่ได้', true); return; }
                toast(res.message || 'ใส่รูปแบบแล้ว');
                if (res.redirect) location.href = res.redirect;
            }).catch(function () {
                pickOk.disabled = false;
                toast('เครือข่ายมีปัญหา', true);
            });
        });
    }

    document.addEventListener('click', function (e) {
        var fav = e.target.closest('[data-uf-fav]');
        if (fav) {
            e.preventDefault();
            e.stopPropagation();
            if (fav.getAttribute('data-busy')) return;
            fav.setAttribute('data-busy', '1');
            var id = fav.getAttribute('data-uf-fav');
            post(api('/api/favorite/' + id), {}).then(function (data) {
                fav.removeAttribute('data-busy');
                if (!data.success) { toast(data.message || 'ไม่สำเร็จ', true); return; }
                fav.classList.toggle('on', data.favorited);
                fav.setAttribute('aria-pressed', data.favorited ? 'true' : 'false');
                var icon = fav.querySelector('i');
                if (icon) icon.className = data.favorited ? 'fas fa-heart' : 'far fa-heart';
                toast(data.favorited ? 'บันทึกในรายการโปรดแล้ว' : 'นำออกจากรายการโปรดแล้ว');
                if (!data.favorited) {
                    var card = fav.closest('[data-uf-fav-card]');
                    if (card) card.remove();
                }
            }).catch(function () {
                fav.removeAttribute('data-busy');
                toast('เครือข่ายมีปัญหา', true);
            });
        }

        var pkg = e.target.closest('[data-uf-package]');
        if (pkg) {
            if (pkg.disabled) return;
            openPackagePicker(pkg);
        }

        var qtyBtn = e.target.closest('[data-uf-card-qty]');
        if (qtyBtn) {
            e.preventDefault();
            var qtyCard = qtyBtn.closest('.uf-card');
            var countEl = qtyCard ? qtyCard.querySelector('[data-uf-card-count]') : null;
            if (!countEl) return;
            var now = parseInt(countEl.value, 10);
            if (!now || now < 1) now = 1;
            var step = parseInt(qtyBtn.getAttribute('data-uf-card-qty'), 10) || 0;
            countEl.value = String(Math.max(1, Math.min(20, now + step)));
            return;
        }

        var addCard = e.target.closest('[data-uf-card-add]');
        if (addCard) {
            e.preventDefault();
            if (addCard.disabled) return;
            var card = addCard.closest('.uf-card');
            var sizeEl = card ? card.querySelector('[data-uf-card-size]') : null;
            var variant = sizeEl ? sizeEl.value : '';
            if (!variant) { toast('กรุณาเลือกไซซ์', true); return; }
            var countEl = card ? card.querySelector('[data-uf-card-count]') : null;
            var qty = countEl ? parseInt(countEl.value, 10) : 1;
            if (!qty || qty < 1) qty = 1;
            if (qty > 20) qty = 20;
            if (countEl) countEl.value = String(qty);
            var hemEl = card ? card.querySelector('[data-uf-card-hem]') : null;
            addCard.disabled = true;
            post(api('/api/cart'), {
                product_id: addCard.getAttribute('data-uf-card-add'),
                variant_id: variant,
                extra_size: '',
                qty: qty,
                want_hemming: !!(hemEl && hemEl.checked)
            }).then(function (data) {
                addCard.disabled = false;
                if (!data.success) { toast(data.message || 'เพิ่มไม่สำเร็จ', true); return; }
                toast(data.message || 'เพิ่มลงตะกร้าแล้ว');
                var badge = card.querySelector('[data-uf-in-cart]');
                if (badge) {
                    var n = (parseInt(badge.getAttribute('data-uf-in-cart'), 10) || 0) + qty;
                    badge.setAttribute('data-uf-in-cart', String(n));
                    badge.textContent = 'ในตะกร้า ' + n;
                    badge.hidden = false;
                }
                paintShopTotals(data.totals);
            }).catch(function () {
                addCard.disabled = false;
                toast('เครือข่ายมีปัญหา', true);
            });
        }
    });

    function paintShopTotals(totals) {
        if (!totals) return;
        updateCartBadges(totals.count);
        ['shirts', 'pants'].forEach(function (key) {
            var label = document.querySelector('[data-uf-quota="' + key + '"]');
            var quota = totals[key + '_quota'];
            var used = totals[key];
            if (label && quota != null) label.textContent = used + '/' + quota;
            var meter = document.querySelector('[data-uf-meter="' + key + '"]');
            if (meter && quota) {
                var pct = Math.min(100, Math.round((used / quota) * 100));
                meter.style.width = pct + '%';
            }
        });
        var meta = document.getElementById('ufStickyMeta');
        if (meta) {
            meta.textContent = 'เสื้อ ' + totals.shirts + '/' + totals.shirt_quota + ' · กางเกง ' + totals.pants + '/' + totals.pants_quota;
        }
        document.querySelectorAll('[data-uf-hub-meta]').forEach(function (el) {
            el.textContent = 'เสื้อ ' + totals.shirts + ' · กางเกง ' + totals.pants;
        });
        var reorder = document.getElementById('ufReorder');
        if (reorder) reorder.setAttribute('data-cart', String(totals.count || 0));
    }

    var reorderBtn = document.getElementById('ufReorder');
    if (reorderBtn) {
        reorderBtn.addEventListener('click', function () {
            if (reorderBtn.disabled) return;
            var cartCount = parseInt(reorderBtn.getAttribute('data-cart') || '0', 10);
            var run = function () {
                reorderBtn.disabled = true;
                post(api('/api/cart/reorder'), {}).then(function (data) {
                    reorderBtn.disabled = false;
                    if (!data.success) { toast(data.message || 'เติมไม่ได้', true); return; }
                    toast(data.message || 'เติมจากรอบที่แล้วแล้ว');
                    window.location.reload();
                }).catch(function () {
                    reorderBtn.disabled = false;
                    toast('เครือข่ายมีปัญหา', true);
                });
            };
            if (cartCount > 0) {
                ufConfirm('ตะกร้ามีสินค้าอยู่ จะเติมจากรอบที่แล้วโดยไม่ลบของเดิม', {
                    title: 'ใช้รายการรอบที่แล้ว',
                    ok: 'เติมเข้าตะกร้า'
                }).then(function (yes) { if (yes) run(); });
            } else {
                run();
            }
        });
    }

    var addBtn = document.getElementById('ufAddCart');
    if (addBtn) {
        var selected = { variant: null, extra: '', cut: '', hemming: false };
        var needsExtra = !!document.querySelector('[data-uf-extra]');
        var needsCut = !!document.querySelector('[data-uf-cut]');
        var pantsStep = document.getElementById('ufPantsStep');
        document.querySelectorAll('[data-uf-size]').forEach(function (btn) {
            btn.addEventListener('click', function () {
                document.querySelectorAll('[data-uf-size]').forEach(function (b) {
                    b.classList.remove('on');
                    b.setAttribute('aria-pressed', 'false');
                });
                btn.classList.add('on');
                btn.setAttribute('aria-pressed', 'true');
                selected.variant = btn.getAttribute('data-uf-size');
                if (pantsStep) pantsStep.hidden = false;
            });
        });
        document.querySelectorAll('[data-uf-cut]').forEach(function (btn) {
            btn.addEventListener('click', function () {
                document.querySelectorAll('[data-uf-cut]').forEach(function (b) {
                    b.classList.remove('on');
                    b.setAttribute('aria-pressed', 'false');
                });
                btn.classList.add('on');
                btn.setAttribute('aria-pressed', 'true');
                selected.cut = btn.getAttribute('data-uf-cut');
            });
        });
        document.querySelectorAll('[data-uf-extra]').forEach(function (btn) {
            btn.addEventListener('click', function () {
                document.querySelectorAll('[data-uf-extra]').forEach(function (b) {
                    b.classList.remove('on');
                    b.setAttribute('aria-pressed', 'false');
                });
                btn.classList.add('on');
                btn.setAttribute('aria-pressed', 'true');
                selected.extra = btn.getAttribute('data-uf-extra');
            });
        });
        var hem = document.getElementById('ufHemming');
        if (hem) hem.addEventListener('change', function () { selected.hemming = hem.checked; });
        var rec = document.querySelector('[data-uf-size].rec');
        if (rec) rec.click();
        var recExtra = document.querySelector('[data-uf-extra].rec');
        if (recExtra) recExtra.click();
        var qtyEl = document.getElementById('ufQty');
        if (qtyEl) {
            qtyEl.addEventListener('change', function () {
                var n = parseInt(qtyEl.value, 10);
                if (!n || n < 1) n = 1;
                if (n > 20) n = 20;
                qtyEl.value = n;
            });
        }
        addBtn.addEventListener('click', function () {
            if (addBtn.disabled) return;
            var qty = qtyEl ? parseInt(qtyEl.value, 10) : 1;
            if (!qty || qty < 1) qty = 1;
            if (qty > 20) qty = 20;
            if (qtyEl) qtyEl.value = qty;
            if (!selected.variant) { toast('กรุณาเลือกขนาด', true); return; }
            if (needsCut && !selected.cut) { toast('กรุณาเลือกแบบชุด', true); return; }
            if (needsExtra && !selected.extra) { toast('กรุณาเลือกขนาดกางเกง (เอว)', true); return; }
            var extraValue = selected.extra;
            if (selected.cut) extraValue = selected.cut + '|' + (selected.extra || '');
            addBtn.disabled = true;
            post(api('/api/cart'), {
                product_id: addBtn.getAttribute('data-product'),
                variant_id: selected.variant,
                extra_size: extraValue,
                qty: qty,
                want_hemming: selected.hemming
            }).then(function (data) {
                addBtn.disabled = false;
                if (!data.success) { toast(data.message || 'เพิ่มไม่สำเร็จ', true); return; }
                toast(data.message || 'เพิ่มลงตะกร้าแล้ว');
                if (data.totals) updateCartBadges(data.totals.count);
                var go = document.getElementById('ufGoCart');
                if (go) go.hidden = false;
            }).catch(function () { addBtn.disabled = false; toast('เครือข่ายมีปัญหา', true); });
        });
    }

    var cartBusy = false;
    var clearBtn = document.getElementById('ufCartClear');
    if (clearBtn) {
        clearBtn.addEventListener('click', function () {
            if (cartBusy) return;
            var who = clearBtn.getAttribute('data-who') || '';
            var count = clearBtn.getAttribute('data-count') || '';
            var message = who
                ? 'สินค้าทุกชิ้นในตะกร้าของ ' + who + ' จะถูกลบ เลือกใหม่ได้จากร้านค้า'
                : 'สินค้าทุกชิ้นในตะกร้านี้จะถูกลบ เลือกใหม่ได้จากร้านค้า';
            ufConfirm(message, {
                title: 'ลบสินค้าทั้งหมด?',
                ok: 'ลบทั้งหมด',
                cancel: 'ยกเลิก',
                danger: true,
                icon: 'fa-trash-can',
                stats: count ? [{ label: 'ในตะกร้า', value: count + ' ชิ้น' }] : []
            }).then(function (yes) {
                if (!yes) return;
                cartBusy = true;
                clearBtn.disabled = true;
                post(api('/api/cart/clear'), {}).then(function (data) {
                    if (!data.success) {
                        cartBusy = false;
                        clearBtn.disabled = false;
                        toast(data.message || 'ลบไม่ได้', true);
                        return;
                    }
                    location.reload();
                }).catch(function () {
                    cartBusy = false;
                    clearBtn.disabled = false;
                    toast('เครือข่ายมีปัญหา', true);
                });
            });
        });
    }
    document.querySelectorAll('[data-cart-action]').forEach(function (el) {
        el.addEventListener('click', function () {
            if (cartBusy) return;
            var id = el.getAttribute('data-item');
            var action = el.getAttribute('data-cart-action');
            var body = { action: action };
            if (action === 'qty') body.qty = el.getAttribute('data-qty');
            cartBusy = true;
            post(api('/api/cart/' + id), body).then(function (data) {
                if (!data.success) {
                    cartBusy = false;
                    toast(data.message || 'ไม่สำเร็จ', true);
                    return;
                }
                location.reload();
            }).catch(function () {
                cartBusy = false;
                toast('เครือข่ายมีปัญหา', true);
            });
        });
    });
    function markCartChart(sel) {
        var pid = sel.getAttribute('data-product');
        if (!pid) return;
        var card = document.querySelector('[data-chart-for="' + pid + '"]');
        if (!card) return;
        var chosen = {};
        document.querySelectorAll('[data-cart-variant][data-product="' + pid + '"]').forEach(function (s) {
            if (!s.value || s.selectedIndex < 0) return;
            chosen[s.options[s.selectedIndex].textContent.trim()] = true;
        });
        card.querySelectorAll('tbody tr').forEach(function (tr) {
            tr.classList.toggle('is-on', !!chosen[tr.getAttribute('data-size')]);
        });
    }
    document.querySelectorAll('[data-cart-swap]').forEach(function (sel) {
        sel.addEventListener('change', function () {
            if (cartBusy) return;
            cartBusy = true;
            post(api('/api/cart/' + sel.getAttribute('data-item')), { swap_product_id: sel.value }).then(function (data) {
                if (!data.success) {
                    cartBusy = false;
                    toast(data.message || 'เปลี่ยนชนิดไม่ได้', true);
                    return;
                }
                toast(data.message || 'เปลี่ยนชนิดแล้ว');
                location.reload();
            }).catch(function () { cartBusy = false; toast('เครือข่ายมีปัญหา', true); });
        });
    });
    document.querySelectorAll('[data-cart-cut]').forEach(function (sel) {
        sel.addEventListener('change', function () {
            if (cartBusy || !sel.value) return;
            cartBusy = true;
            var waist = sel.getAttribute('data-waist') || '';
            post(api('/api/cart/' + sel.getAttribute('data-item')), { extra_size: sel.value + '|' + waist }).then(function (data) {
                if (!data.success) {
                    cartBusy = false;
                    toast(data.message || 'บันทึกแบบชุดไม่ได้', true);
                    return;
                }
                location.reload();
            }).catch(function () { cartBusy = false; toast('เครือข่ายมีปัญหา', true); });
        });
    });
    document.querySelectorAll('[data-cart-variant]').forEach(function (sel) {
        sel.addEventListener('change', function () {
            markCartChart(sel);
            post(api('/api/cart/' + sel.getAttribute('data-item')), { variant_id: sel.value }).then(function (data) {
                if (!data.success) { toast(data.message || 'ไม่สำเร็จ', true); return; }
                if (data.merged) { location.reload(); return; }
                syncCheckoutBtn();
            }).catch(function () { toast('เครือข่ายมีปัญหา', true); });
        });
    });
    document.querySelectorAll('[data-cart-extra]').forEach(function (sel) {
        sel.addEventListener('change', function () {
            post(api('/api/cart/' + sel.getAttribute('data-item')), { extra_size: sel.value }).then(function (data) {
                if (!data.success) { toast(data.message || 'ไม่สำเร็จ', true); return; }
                if (data.merged) { location.reload(); return; }
                syncCheckoutBtn();
            }).catch(function () { toast('เครือข่ายมีปัญหา', true); });
        });
    });
    document.querySelectorAll('[data-cart-hem]').forEach(function (cb) {
        cb.addEventListener('change', function () {
            post(api('/api/cart/' + cb.getAttribute('data-item')), { want_hemming: cb.checked }).then(function (data) {
                if (!data.success) { toast(data.message || 'บันทึกไม่สำเร็จ', true); return; }
                location.reload();
            }).catch(function () { toast('เครือข่ายมีปัญหา', true); });
        });
    });

    var checkoutForm = document.getElementById('ufCheckoutForm');
    if (checkoutForm) {
        syncCheckoutBtn();
        checkoutForm.addEventListener('submit', function (e) {
            if (checkoutForm.getAttribute('data-busy')) {
                e.preventDefault();
                return;
            }
            if (!cartSizesReady()) {
                e.preventDefault();
                toast('กรุณาเลือกขนาดให้ครบ', true);
                return;
            }
            var shirts = parseInt(checkoutForm.getAttribute('data-shirts') || '0', 10);
            var pants = parseInt(checkoutForm.getAttribute('data-pants') || '0', 10);
            var shirtQuota = parseInt(checkoutForm.getAttribute('data-shirt-quota') || '0', 10);
            var pantsQuota = parseInt(checkoutForm.getAttribute('data-pants-quota') || '0', 10);
            e.preventDefault();
            var short = shirts < shirtQuota || pants < pantsQuota;
            var ask = short
                ? {
                    title: 'โควต้ายังไม่ครบ',
                    message: 'ส่งคำขอด้วยจำนวนนี้ได้ แต่ตรวจให้ตรงที่ต้องการก่อน',
                    icon: 'fa-scale-balanced',
                    stats: [
                        { label: 'เสื้อ', value: shirts + '/' + shirtQuota, short: shirts < shirtQuota },
                        { label: 'กางเกง', value: pants + '/' + pantsQuota, short: pants < pantsQuota }
                    ],
                    ok: 'ส่งคำขอ',
                    cancel: 'กลับไปแก้'
                }
                : {
                    title: 'ส่งคำขอชุด',
                    message: 'ยืนยันส่งคำขอชุดยูนิฟอร์มรอบนี้',
                    icon: 'fa-paper-plane',
                    ok: 'ส่งคำขอ',
                    cancel: 'ยกเลิก'
                };
            ufConfirm(ask).then(function (yes) {
                if (!yes) return;
                checkoutForm.setAttribute('data-busy', '1');
                var btn = document.getElementById('ufCheckoutBtn');
                if (btn) btn.disabled = true;
                checkoutForm.submit();
            });
        });
    }

    var UF_LABELS = {
        submitted: 'ส่งคำขอแล้ว',
        confirmed: 'ยืนยันแล้ว',
        packing: 'กำลังจัดชุด',
        ready: 'พร้อมรับ',
        received: 'รับแล้ว',
        cancelled: 'ยกเลิก'
    };
    var UF_NEXT = {
        submitted: { to: 'confirmed', action: 'ยืนยัน' },
        confirmed: { to: 'packing', action: 'เริ่มจัด' },
        packing: { to: 'ready', action: 'พร้อมรับ' },
        ready: { to: 'received', action: 'รับแล้ว' }
    };
    function paintOrder(row, status) {
        if (!row) return;
        row.setAttribute('data-status', status);
        row.classList.remove('is-busy');
        var pill = row.querySelector('.uf-status');
        if (pill) {
            pill.className = 'uf-status ' + status;
            pill.textContent = UF_LABELS[status] || status;
        }
        var btn = row.querySelector('[data-uf-advance]');
        var nxt = UF_NEXT[status];
        if (btn) {
            if (!nxt) {
                btn.hidden = true;
            } else {
                btn.hidden = false;
                btn.disabled = false;
                btn.textContent = nxt.action;
                btn.setAttribute('data-uf-to', nxt.to);
            }
        }
        var sel = row.querySelector('[data-uf-status]');
        if (sel) {
            sel.value = status;
            sel.setAttribute('data-current', status);
            sel.disabled = false;
        }
    }
    function saveOrderStatus(id, status) {
        return post(api('/admin/orders/' + id + '/status'), { status: status });
    }
    document.querySelectorAll('[data-order-row]').forEach(function (row) {
        row.addEventListener('click', function (e) {
            if (e.target.closest('a, button, select, input, label, option')) return;
            var box = row.querySelector('.uf-ord-check');
            if (!box) return;
            box.checked = !box.checked;
            box.dispatchEvent(new Event('change', { bubbles: true }));
        });
        var adv = row.querySelector('[data-uf-advance]');
        if (adv) {
            adv.addEventListener('click', function () {
                if (adv.disabled) return;
                var id = row.getAttribute('data-order-row');
                var to = adv.getAttribute('data-uf-to');
                adv.disabled = true;
                row.classList.add('is-busy');
                saveOrderStatus(id, to).then(function (data) {
                    if (!data.success) {
                        adv.disabled = false;
                        row.classList.remove('is-busy');
                        toast(data.message || 'เปลี่ยนสถานะไม่สำเร็จ', true);
                        return;
                    }
                    paintOrder(row, data.status || to);
                    toast('เป็น' + (data.label || UF_LABELS[to] || ''));
                }).catch(function () {
                    adv.disabled = false;
                    row.classList.remove('is-busy');
                    toast('เครือข่ายมีปัญหา', true);
                });
            });
        }
        var peek = row.querySelector('[data-uf-peek]');
        if (peek) {
            peek.addEventListener('click', function () {
                var open = row.nextElementSibling;
                if (open && open.classList.contains('uf-ord-detail')) {
                    open.remove();
                    peek.setAttribute('aria-expanded', 'false');
                    peek.textContent = 'ดูของ';
                    return;
                }
                var node = row.querySelector('.uf-ord-brief');
                var data = { items: [] };
                try { data = JSON.parse(node ? node.textContent : '{}'); } catch (err) { data = { items: [] }; }
                var detail = document.createElement('tr');
                detail.className = 'uf-ord-detail';
                var td = document.createElement('td');
                td.colSpan = row.cells.length;
                var list = document.createElement('div');
                list.className = 'uf-ord-lines';
                (data.items || []).forEach(function (it) {
                    var line = document.createElement('span');
                    line.textContent = (it.name || 'รายการ')
                        + ' · ' + (it.size || '—')
                        + (it.extra ? ' · ' + it.extra : '')
                        + ' × ' + (it.qty || 0)
                        + (it.hem ? ' · ตัดขา' : '');
                    list.appendChild(line);
                });
                if (!list.childNodes.length) {
                    var empty = document.createElement('span');
                    empty.textContent = 'ไม่มีรายการในคำขอ';
                    list.appendChild(empty);
                }
                td.appendChild(list);
                detail.appendChild(td);
                row.after(detail);
                peek.setAttribute('aria-expanded', 'true');
                peek.textContent = 'ซ่อนของ';
            });
        }
        var del = row.querySelector('[data-uf-order-del]');
        if (del) {
            del.addEventListener('click', function () {
                if (del.disabled) return;
                var no = del.getAttribute('data-order-no') || '';
                var who = del.getAttribute('data-order-who') || '';
                ufConfirm(who
                    ? 'คำขอของ ' + who + ' จะหายจากคิวและรายงาน พนักงานจะส่งคำขอในรอบนี้ใหม่ได้'
                    : 'คำขอนี้จะหายจากคิวและรายงาน พนักงานจะส่งคำขอในรอบนี้ใหม่ได้', {
                    title: 'ลบคำขอ ' + no + '?',
                    ok: 'ลบคำขอ',
                    cancel: 'ไม่ลบ',
                    danger: true,
                    icon: 'fa-trash-can',
                    match: no
                }).then(function (yes) {
                    if (!yes) return;
                    del.disabled = true;
                    row.classList.add('is-busy');
                    post(api('/admin/orders/' + row.getAttribute('data-order-row') + '/delete'), {
                        confirm: no
                    }).then(function (data) {
                        if (!data.success) {
                            del.disabled = false;
                            row.classList.remove('is-busy');
                            toast(data.message || 'ลบไม่ได้', true);
                            return;
                        }
                        toast(data.message || 'ลบคำขอแล้ว');
                        window.location.reload();
                    }).catch(function () {
                        del.disabled = false;
                        row.classList.remove('is-busy');
                        toast('เครือข่ายมีปัญหา', true);
                    });
                });
            });
        }
        var sel = row.querySelector('[data-uf-status]');
        if (sel) {
            sel.setAttribute('data-current', sel.value);
            sel.addEventListener('change', function () {
                var prev = sel.getAttribute('data-current') || row.getAttribute('data-status');
                var next = sel.value;
                if (!next || next === prev) return;
                var danger = next === 'cancelled';
                ufConfirm(danger
                    ? 'คำขอนี้จะถูกยกเลิก พนักงานจะไม่ได้รับชุดตามรายการนี้'
                    : 'เปลี่ยนคำขอนี้เป็น' + (UF_LABELS[next] || next), {
                    title: danger ? 'ยกเลิกคำขอ' : 'เปลี่ยนสถานะ',
                    ok: danger ? 'ยกเลิกคำขอ' : 'เปลี่ยน',
                    cancel: 'กลับ',
                    danger: danger,
                    icon: danger ? 'fa-ban' : 'fa-arrow-right'
                }).then(function (yes) {
                    if (!yes) { sel.value = prev; return; }
                    sel.disabled = true;
                    row.classList.add('is-busy');
                    saveOrderStatus(row.getAttribute('data-order-row'), next).then(function (data) {
                        if (!data.success) {
                            sel.disabled = false;
                            sel.value = prev;
                            row.classList.remove('is-busy');
                            toast(data.message || 'เปลี่ยนสถานะไม่สำเร็จ', true);
                            return;
                        }
                        paintOrder(row, data.status || next);
                        toast('เป็น' + (data.label || UF_LABELS[next] || ''));
                    }).catch(function () {
                        sel.disabled = false;
                        sel.value = prev;
                        row.classList.remove('is-busy');
                        toast('เครือข่ายมีปัญหา', true);
                    });
                });
            });
        }
    });

    var dashSearch = document.getElementById('ufDashSearch');
    var quotaMode = 'all';
    function applyBoardFilter() {
        var q = dashSearch ? dashSearch.value.trim().toLowerCase() : '';
        var n = 0;
        var shortN = 0;
        document.querySelectorAll('#ufOrderBoard tr[data-order-row]').forEach(function (row) {
            if (row.getAttribute('data-short') === '1') shortN += 1;
            var textOk = !q || (row.getAttribute('data-search') || '').indexOf(q) !== -1;
            var quotaOk = quotaMode !== 'short' || row.getAttribute('data-short') === '1';
            var ok = textOk && quotaOk;
            row.hidden = !ok;
            var detail = row.nextElementSibling;
            if (detail && detail.classList.contains('uf-ord-detail')) detail.hidden = !ok;
            if (ok) n += 1;
        });
        var label = document.getElementById('ufDashCount');
        if (label) label.textContent = String(n);
        var badge = document.getElementById('ufShortCount');
        if (badge) badge.textContent = String(shortN);
    }
    if (dashSearch) dashSearch.addEventListener('input', applyBoardFilter);
    document.querySelectorAll('#ufQuotaFilters [data-quota]').forEach(function (btn) {
        btn.addEventListener('click', function () {
            quotaMode = btn.getAttribute('data-quota') || 'all';
            document.querySelectorAll('#ufQuotaFilters [data-quota]').forEach(function (chip) {
                chip.classList.toggle('active', chip === btn);
            });
            applyBoardFilter();
        });
    });
    if (document.getElementById('ufOrderBoard')) applyBoardFilter();

    var bulkBar = document.getElementById('ufBulkBar');
    if (bulkBar) {
        var bulkCount = document.getElementById('ufBulkCount');
        var allBox = document.getElementById('ufOrdAll');
        function selectedIds() {
            return Array.prototype.map.call(
                document.querySelectorAll('.uf-ord-check:checked'),
                function (box) { return box.value; }
            );
        }
        function syncBulk() {
            var ids = selectedIds();
            var boxes = document.querySelectorAll('.uf-ord-check');
            bulkBar.hidden = ids.length === 0;
            if (bulkCount) bulkCount.textContent = 'เลือก ' + ids.length + ' รายการ';
            if (allBox) allBox.checked = boxes.length > 0 && ids.length === boxes.length;
            document.querySelectorAll('[data-order-row]').forEach(function (row) {
                var box = row.querySelector('.uf-ord-check');
                row.classList.toggle('is-picked', !!(box && box.checked));
            });
        }
        document.querySelectorAll('.uf-ord-check').forEach(function (box) {
            box.addEventListener('change', syncBulk);
        });
        if (allBox) {
            allBox.addEventListener('change', function () {
                document.querySelectorAll('.uf-ord-check').forEach(function (box) {
                    box.checked = allBox.checked;
                });
                syncBulk();
            });
        }
        var clearBtn = document.getElementById('ufBulkClear');
        if (clearBtn) {
            clearBtn.addEventListener('click', function () {
                document.querySelectorAll('.uf-ord-check').forEach(function (box) { box.checked = false; });
                syncBulk();
            });
        }
        function applyBulk(ids, status) {
            bulkBar.querySelectorAll('button').forEach(function (b) { b.disabled = true; });
            post(api('/admin/orders/bulk-status'), { ids: ids, status: status }).then(function (data) {
                bulkBar.querySelectorAll('button').forEach(function (b) { b.disabled = false; });
                if (!data.success) { toast(data.message || 'เปลี่ยนสถานะไม่สำเร็จ', true); return; }
                (data.updated || []).forEach(function (id) {
                    var row = document.querySelector('[data-order-row="' + id + '"]');
                    var box = row && row.querySelector('.uf-ord-check');
                    if (box) box.checked = false;
                    paintOrder(row, data.status || status);
                });
                syncBulk();
                toast('อัปเดต ' + (data.count || 0) + ' รายการเป็น' + (data.label || ''));
            }).catch(function () {
                bulkBar.querySelectorAll('button').forEach(function (b) { b.disabled = false; });
                toast('เครือข่ายมีปัญหา', true);
            });
        }
        bulkBar.querySelectorAll('[data-uf-bulk]').forEach(function (btn) {
            btn.addEventListener('click', function () {
                var ids = selectedIds();
                if (!ids.length) return;
                var status = btn.getAttribute('data-uf-bulk');
                var danger = status === 'cancelled';
                ufConfirm(danger
                    ? 'จะยกเลิก ' + ids.length + ' คำขอที่เลือก'
                    : 'จะเปลี่ยน ' + ids.length + ' คำขอเป็น' + (UF_LABELS[status] || status), {
                    title: danger ? 'ยกเลิกที่เลือก' : 'เปลี่ยนสถานะที่เลือก',
                    ok: danger ? 'ยกเลิกคำขอ' : (status === 'confirmed' ? 'ยืนยันทั้งหมด' : 'เปลี่ยน'),
                    cancel: 'กลับ',
                    danger: danger,
                    icon: danger ? 'fa-ban' : 'fa-layer-group'
                }).then(function (yes) {
                    if (yes) applyBulk(ids, status);
                });
            });
        });
        var reviewBtn = document.getElementById('ufBulkReview');
        if (reviewBtn) {
            reviewBtn.addEventListener('click', openOrderReview);
        }
        var queueBtn = document.getElementById('ufConfirmQueue');
        if (queueBtn) {
            queueBtn.addEventListener('click', function () {
                var ids = [];
                document.querySelectorAll('[data-order-row]').forEach(function (row) {
                    if (row.getAttribute('data-status') === 'submitted') ids.push(row.getAttribute('data-order-row'));
                });
                if (!ids.length) { toast('ไม่มีคำขอที่รอตรวจในหน้านี้', true); return; }
                ufConfirm('จะเปลี่ยน ' + ids.length + ' คำขอที่รอตรวจเป็นยืนยันแล้ว', {
                    title: 'ยืนยันคำขอที่รอตรวจ',
                    ok: 'ยืนยันทั้งหมด',
                    cancel: 'กลับ',
                    icon: 'fa-circle-check'
                }).then(function (yes) {
                    if (yes) applyBulk(ids, 'confirmed');
                });
            });
        }
    }

    function escReview(s) {
        return String(s == null ? '' : s).replace(/[&<>"']/g, function (ch) {
            return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]);
        });
    }
    function openOrderReview() {
        var cards = [];
        document.querySelectorAll('.uf-ord-check:checked').forEach(function (box) {
            var row = box.closest('[data-order-row]');
            var node = row && row.querySelector('.uf-ord-brief');
            if (!node) return;
            try { cards.push(JSON.parse(node.textContent)); } catch (e) { /* skip */ }
        });
        if (!cards.length) return;
        var root = document.getElementById('ufReview');
        if (!root) {
            root = document.createElement('div');
            root.id = 'ufReview';
            root.className = 'uf-review';
            root.hidden = true;
            root.innerHTML = '<div class="uf-review-card" role="dialog" aria-modal="true" aria-labelledby="ufReviewTitle">'
                + '<header class="uf-review-h"><div><p class="uf-kicker">ตรวจพร้อมกัน</p><h2 id="ufReviewTitle">คำขอที่เลือก</h2></div>'
                + '<button type="button" class="uf-btn uf-btn-ghost" id="ufReviewClose">ปิด</button></header>'
                + '<div class="uf-review-list" id="ufReviewList"></div></div>';
            document.body.appendChild(root);
            root.addEventListener('click', function (e) {
                if (e.target === root) root.hidden = true;
            });
            root.querySelector('#ufReviewClose').addEventListener('click', function () { root.hidden = true; });
            document.addEventListener('keydown', function (e) {
                if (e.key === 'Escape' && !root.hidden) root.hidden = true;
            });
        }
        var html = cards.map(function (card) {
            var lines = (card.items || []).map(function (it) {
                var size = escReview(it.size || '');
                if (it.extra) size += ' · เอว ' + escReview(it.extra);
                var hem = it.hem ? ' · ตัดขา' : '';
                return '<li><span>' + escReview(it.name) + '</span><b>' + size + ' × ' + escReview(it.qty) + hem + '</b></li>';
            }).join('');
            if (!lines) lines = '<li><span>ไม่มีรายการสินค้า</span></li>';
            return '<article class="uf-review-item"><header><div><a href="' + escReview(card.href) + '">' + escReview(card.no) + '</a>'
                + '<p>' + escReview(card.name || '—') + (card.emp ? ' · ' + escReview(card.emp) : '') + '</p></div>'
                + '<strong>เสื้อ ' + escReview(card.shirts) + ' · กางเกง ' + escReview(card.pants)
                + (card.hem ? ' · ตัดขา ฿' + escReview(card.hem) : '') + '</strong></header><ul>' + lines + '</ul></article>';
        }).join('');
        root.querySelector('#ufReviewTitle').textContent = 'คำขอที่เลือก ' + cards.length + ' รายการ';
        root.querySelector('#ufReviewList').innerHTML = html;
        root.hidden = false;
    }

    var campForm = document.getElementById('ufCampForm');
    if (campForm) {
        function campField(id) { return document.getElementById(id); }
        function parseJson(r) {
            var ctype = (r.headers.get('content-type') || '');
            if (ctype.indexOf('application/json') === -1) {
                return Promise.reject(new Error('not-json'));
            }
            return r.json();
        }
        function esc(s) {
            return String(s == null ? '' : s).replace(/[&<>"']/g, function (ch) {
                return ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]);
            });
        }
        function markCampCard(id) {
            document.querySelectorAll('[data-camp-card]').forEach(function (el) {
                el.classList.toggle('is-on', String(el.getAttribute('data-camp-card')) === String(id || ''));
            });
        }
        function setActiveUi(on) {
            var hidden = campField('ufCampActive');
            if (hidden) hidden.value = on ? '1' : '0';
            var btn = document.getElementById('ufCampToggleBtn');
            if (btn) {
                btn.classList.toggle('on', !!on);
                btn.setAttribute('aria-checked', on ? 'true' : 'false');
                btn.setAttribute('aria-label', on ? 'ปิดรอบ' : 'เปิดรอบ');
            }
            var lab = document.getElementById('ufCampToggleLabel');
            if (lab) lab.textContent = on ? 'เปิดร้านอยู่' : 'ปิดร้านอยู่';
        }
        function fillCamp(c) {
            campField('ufCampId').value = c.id || '';
            campField('ufCampTitle').value = c.title || '';
            campField('ufCampYear').value = c.year || '';
            campField('ufCampShirt').value = c.shirt_quota != null ? c.shirt_quota : 6;
            campField('ufCampPants').value = c.pants_quota != null ? c.pants_quota : 5;
            campField('ufCampFee').value = c.hemming_fee != null ? c.hemming_fee : 30;
            campField('ufCampStart').value = c.start_date || '';
            campField('ufCampEnd').value = c.end_date || '';
            campField('ufCampNotes').value = c.notes || '';
            setActiveUi(!!c.is_active);
            campField('ufCampKicker').textContent = c.id ? 'ตั้งค่ารอบ' : 'สร้างรอบใหม่';
            campField('ufCampHeading').textContent = c.title || 'รอบเลือกชุดใหม่';
            campField('ufCampSave').textContent = c.id ? 'บันทึกรอบ' : 'สร้างรอบ';
            markCampCard(c.id);
            var url = api('/admin/campaigns') + (c.id ? ('?id=' + c.id) : '?new=1');
            if (window.history && history.replaceState) history.replaceState(null, '', url);
            if (window.ufLoadPackages) window.ufLoadPackages(c.id || '');
        }
        function blankCamp() {
            fillCamp({
                id: '', title: '', year: new Date().getFullYear(),
                shirt_quota: 6, pants_quota: 5, hemming_fee: 30,
                start_date: '', end_date: '', notes: '', is_active: false
            });
            campField('ufCampTitle').focus();
        }
        function campCardHtml(c, selectedId, liveId) {
            var on = String(c.id) === String(selectedId || '') ? ' is-on' : '';
            var live = String(c.id) === String(liveId || '') ? ' is-live' : '';
            var delAttr = c.can_delete ? ' title="ลบรอบ"' : ' disabled title="มีคำขอแล้ว ลบไม่ได้"';
            var editUrl = api('/admin/campaigns?id=' + c.id);
            return '<article class="uf-camp-card' + on + live + '" data-camp-card="' + c.id + '">' +
                '<a class="uf-camp-card-main" href="' + editUrl + '" data-camp-edit="' + c.id + '">' +
                '<p class="uf-camp-year">ปี ' + esc(c.year) + '</p>' +
                '<h3>' + esc(c.title) + '</h3>' +
                '<p class="uf-note">เสื้อ ' + esc(c.shirt_quota) + ' · กางเกง ' + esc(c.pants_quota) +
                ' · ตัดขา ฿' + esc(c.hemming_fee) + '</p>' +
                '<p class="uf-note">' + esc(c.period || 'ไม่กำหนดช่วงวัน') + '</p></a>' +
                '<div class="uf-camp-card-foot">' +
                '<span class="uf-camp-pill ' + esc(c.status) + '">' + esc(c.status_label) + '</span>' +
                '<div class="uf-camp-power">' +
                '<button type="button" class="uf-switch' + (c.is_active ? ' on' : '') + '" role="switch" data-camp-toggle="' + c.id +
                '" aria-checked="' + (c.is_active ? 'true' : 'false') +
                '" aria-label="' + (c.is_active ? 'ปิดรอบ' : 'เปิดรอบ') + '"><span></span></button></div>' +
                '<button type="button" class="uf-icon-btn is-danger" data-camp-delete="' + c.id + '"' + delAttr +
                '><i class="fas fa-trash"></i></button>' +
                '</div></article>';
        }
        function renderCampList(campaigns, selectedId, liveId) {
            var box = document.getElementById('ufCampCards');
            if (!box) return;
            if (!campaigns || !campaigns.length) {
                box.innerHTML = '<p class="uf-note" id="ufCampEmpty">ยังไม่มีรอบ — กดสร้างรอบใหม่</p>';
            } else {
                box.innerHTML = campaigns.map(function (c) {
                    return campCardHtml(c, selectedId, liveId);
                }).join('');
            }
            var countEl = document.getElementById('ufCampCount');
            if (countEl) countEl.textContent = campaigns ? campaigns.length : 0;
        }
        function loadCampList() {
            return fetch(api('/admin/campaigns?format=json'), {
                credentials: 'same-origin',
                headers: { 'Accept': 'application/json' }
            }).then(parseJson).then(function (data) {
                if (!data || !data.success || !data.campaigns) return data;
                var selected = campField('ufCampId').value;
                renderCampList(data.campaigns, selected || data.selected_id, data.live_id);
                return data;
            }).catch(function () {
                toast('โหลดรายการรอบไม่สำเร็จ', true);
                return null;
            });
        }
        function toggleCampaign(id, want) {
            var body = {};
            if (typeof want === 'boolean') body.is_active = want;
            return post(api('/admin/campaigns/' + id + '/toggle'), body).then(function (data) {
                if (!data.success) { toast(data.message || 'สลับสถานะไม่สำเร็จ', true); return data; }
                toast(data.message || 'อัปเดตแล้ว');
                if (String(campField('ufCampId').value) === String(id)) {
                    setActiveUi(!!data.is_active);
                }
                loadCampList();
                return data;
            });
        }
        document.querySelectorAll('[data-camp-new]').forEach(function (el) {
            el.addEventListener('click', function (e) {
                e.preventDefault();
                blankCamp();
                campForm.scrollIntoView({ block: 'start', behavior: 'smooth' });
            });
        });
        var toggleBtn = document.getElementById('ufCampToggleBtn');
        if (toggleBtn) {
            toggleBtn.addEventListener('click', function () {
                var prev = toggleBtn.classList.contains('on');
                var next = !prev;
                var id = campField('ufCampId').value;
                if (!id) { setActiveUi(next); return; }
                toggleBtn.disabled = true;
                toggleCampaign(id, next).then(function (data) {
                    toggleBtn.disabled = false;
                    if (!data || !data.success) setActiveUi(prev);
                }).catch(function () {
                    toggleBtn.disabled = false;
                    setActiveUi(prev);
                    toast('เครือข่ายมีปัญหา', true);
                });
            });
        }
        campForm.addEventListener('submit', function (e) {
            e.preventDefault();
            var saveBtn = campField('ufCampSave');
            if (saveBtn) saveBtn.disabled = true;
            fetch(api('/admin/campaigns'), {
                method: 'POST',
                credentials: 'same-origin',
                headers: {
                    'X-CSRFToken': csrf(),
                    'X-Requested-With': 'XMLHttpRequest',
                    'Accept': 'application/json'
                },
                body: new FormData(campForm)
            }).then(parseJson).then(function (data) {
                if (saveBtn) saveBtn.disabled = false;
                if (!data.success || !data.campaign) {
                    toast(data.message || 'บันทึกไม่สำเร็จ', true);
                    return;
                }
                toast(data.message || 'บันทึกแล้ว');
                fillCamp(data.campaign);
                loadCampList();
            }).catch(function () {
                if (saveBtn) saveBtn.disabled = false;
                toast('บันทึกไม่สำเร็จ กรุณาลองใหม่', true);
            });
        });
        var cards = document.getElementById('ufCampCards');
        if (cards) {
            cards.addEventListener('click', function (e) {
                var tog = e.target.closest('[data-camp-toggle]');
                var edit = e.target.closest('[data-camp-edit]');
                var del = e.target.closest('[data-camp-delete]');
                if (tog) {
                    e.preventDefault();
                    e.stopPropagation();
                    var tid = tog.getAttribute('data-camp-toggle');
                    var wantOn = !tog.classList.contains('on');
                    tog.disabled = true;
                    toggleCampaign(tid, wantOn).then(function () { tog.disabled = false; }).catch(function () { tog.disabled = false; });
                    return;
                }
                if (edit) {
                    e.preventDefault();
                    var id = edit.getAttribute('data-camp-edit');
                    var href = edit.getAttribute('href');
                    fetch(api('/admin/campaigns/' + id + '?format=json'), {
                        credentials: 'same-origin',
                        headers: { 'Accept': 'application/json' }
                    }).then(parseJson).then(function (data) {
                        if (!data.success || !data.campaign) {
                            if (href) location.href = href;
                            else toast(data.message || 'ดึงข้อมูลไม่สำเร็จ', true);
                            return;
                        }
                        fillCamp(data.campaign);
                        campForm.scrollIntoView({ block: 'start', behavior: 'smooth' });
                        toast('โหลดรอบ «' + data.campaign.title + '» แล้ว');
                    }).catch(function () {
                        if (href) location.href = href;
                        else toast('เครือข่ายมีปัญหา', true);
                    });
                    return;
                }
                if (del) {
                    if (del.disabled) return;
                    ufConfirm('ตะกร้าของรอบนี้จะถูกล้างด้วย แต่คำขอที่มีอยู่แล้วจะลบรอบไม่ได้', {
                        title: 'ลบรอบนี้?', ok: 'ลบรอบ', cancel: 'ยกเลิก', danger: true, icon: 'fa-trash-can'
                    }).then(function (yes) {
                        if (!yes) return;
                    var did = del.getAttribute('data-camp-delete');
                    post(api('/admin/campaigns/' + did + '/delete'), {}).then(function (data) {
                        if (!data.success) { toast(data.message || 'ลบไม่ได้', true); return; }
                        toast(data.message || 'ลบแล้ว');
                        location.href = api('/admin/campaigns');
                    }).catch(function () { toast('เครือข่ายมีปัญหา', true); });
                    });
                }
            });
        }
        loadCampList();
    }

    var pkgAdmin = document.getElementById('ufPkgAdmin');
    if (pkgAdmin) {
        function val(row, sel) {
            var el = row.querySelector(sel);
            return el ? el.value : '';
        }
        function num(row, sel) {
            var n = parseInt(val(row, sel), 10);
            return isNaN(n) ? 0 : n;
        }
        function pkgActions() {
            return '<td class="uf-pkg-row-actions">' +
                '<button type="button" class="uf-icon-btn" data-pkg-save title="บันทึกแถว"><i class="fas fa-check"></i></button> ' +
                '<button type="button" class="uf-icon-btn is-danger" data-pkg-del title="ลบรูปแบบ"><i class="fas fa-trash"></i></button></td>';
        }
        function officeRow(p) {
            return '<tr data-pkg-row="' + p.id + '" data-track="office">' +
                '<td><input class="uf-input" data-pkg-name value="' + String(p.name || '').replace(/"/g, '&quot;') + '" maxlength="80"></td>' +
                '<td><input class="uf-input uf-pkg-qty" data-pkg-safari type="number" min="0" max="20" value="' + (p.safari || 0) + '"' + (p.custom ? ' disabled' : '') + '></td>' +
                '<td><input class="uf-input uf-pkg-qty" data-pkg-polo type="number" min="0" max="20" value="' + (p.polo || 0) + '"' + (p.custom ? ' disabled' : '') + '></td>' +
                '<td><input class="uf-input uf-pkg-qty" data-pkg-slack type="number" min="0" max="20" value="' + (p.slack || 0) + '"' + (p.custom ? ' disabled' : '') + '></td>' +
                '<td><input type="checkbox" data-pkg-custom' + (p.custom ? ' checked' : '') + '></td>' +
                '<td><button type="button" class="uf-switch' + (p.is_active ? ' on' : '') + '" role="switch" data-pkg-toggle aria-checked="' + (p.is_active ? 'true' : 'false') + '" aria-label="' + (p.is_active ? 'ซ่อนจากหน้าร้าน' : 'แสดงในหน้าร้าน') + '"><span></span></button></td>' +
                pkgActions() + '</tr>';
        }
        function factoryRow(p, track) {
            var setKey = track === 'vest' ? 'vest' : 'jump';
            return '<tr data-pkg-row="' + p.id + '" data-track="' + track + '">' +
                '<td><input class="uf-input" data-pkg-name value="' + String(p.name || '').replace(/"/g, '&quot;') + '" maxlength="80"></td>' +
                '<td><input class="uf-input uf-pkg-qty" data-pkg-' + setKey + ' type="number" min="0" max="20" value="' + (p[setKey] || 0) + '"></td>' +
                '<td><input class="uf-input uf-pkg-qty" data-pkg-polo type="number" min="0" max="20" value="' + (p.polo || 0) + '"></td>' +
                '<td><input class="uf-input uf-pkg-qty" data-pkg-slack type="number" min="0" max="20" value="' + (p.slack || 0) + '"></td>' +
                '<td><button type="button" class="uf-switch' + (p.is_active ? ' on' : '') + '" role="switch" data-pkg-toggle aria-checked="' + (p.is_active ? 'true' : 'false') + '" aria-label="' + (p.is_active ? 'ซ่อนจากหน้าร้าน' : 'แสดงในหน้าร้าน') + '"><span></span></button></td>' +
                pkgActions() + '</tr>';
        }
        function fillPkgTables(groups) {
            groups = groups || { office: [], jump: [], vest: [] };
            var office = pkgAdmin.querySelector('[data-pkg-table="office"] tbody');
            var jump = pkgAdmin.querySelector('[data-pkg-table="jump"] tbody');
            var vest = pkgAdmin.querySelector('[data-pkg-table="vest"] tbody');
            if (office) {
                office.innerHTML = (groups.office || []).map(officeRow).join('') ||
                    '<tr class="uf-pkg-empty"><td colspan="7">ยังไม่มีรูปแบบ</td></tr>';
            }
            if (jump) {
                jump.innerHTML = (groups.jump || []).map(function (p) { return factoryRow(p, 'jump'); }).join('') ||
                    '<tr class="uf-pkg-empty"><td colspan="6">ยังไม่มีรูปแบบเอวจั๊ม</td></tr>';
            }
            if (vest) {
                vest.innerHTML = (groups.vest || []).map(function (p) { return factoryRow(p, 'vest'); }).join('') ||
                    '<tr class="uf-pkg-empty"><td colspan="6">ยังไม่มีรูปแบบเวสปอยท์</td></tr>';
            }
        }
        function campaignId() {
            return pkgAdmin.getAttribute('data-campaign-id') || '';
        }
        function loadPackages(id) {
            if (!id) {
                pkgAdmin.hidden = true;
                pkgAdmin.setAttribute('data-campaign-id', '');
                return;
            }
            pkgAdmin.hidden = false;
            pkgAdmin.setAttribute('data-campaign-id', id);
            fetch(api('/admin/campaigns/' + id + '/packages'), {
                credentials: 'same-origin',
                headers: { 'Accept': 'application/json' }
            }).then(function (r) { return r.json(); }).then(function (data) {
                if (data && data.success) fillPkgTables(data.groups);
                else toast((data && data.message) || 'โหลดรูปแบบไม่สำเร็จ', true);
            }).catch(function () { toast('โหลดรูปแบบไม่สำเร็จ', true); });
        }
        window.ufLoadPackages = loadPackages;
        function rowPayload(row) {
            var custom = !!(row.querySelector('[data-pkg-custom]') && row.querySelector('[data-pkg-custom]').checked);
            var tog = row.querySelector('[data-pkg-toggle]');
            var payload = {
                name: val(row, '[data-pkg-name]'),
                polo: num(row, '[data-pkg-polo]'),
                slack: num(row, '[data-pkg-slack]'),
                custom: custom,
                track: row.getAttribute('data-track') || '',
                is_active: tog ? tog.classList.contains('on') : true
            };
            ['safari', 'jump', 'vest'].forEach(function (key) {
                if (row.querySelector('[data-pkg-' + key + ']')) payload[key] = num(row, '[data-pkg-' + key + ']');
            });
            return payload;
        }
        function showPkgTrack(key) {
            var tab = pkgAdmin.querySelector('[data-pkg-tab="' + key + '"]');
            if (!tab) return;
            pkgAdmin.querySelectorAll('[data-pkg-tab]').forEach(function (t) {
                var on = t === tab;
                t.classList.toggle('on', on);
                t.setAttribute('aria-selected', on ? 'true' : 'false');
            });
            pkgAdmin.querySelectorAll('[data-pkg-pane]').forEach(function (pane) {
                pane.hidden = pane.getAttribute('data-pkg-pane') !== key;
            });
        }
        pkgAdmin.addEventListener('change', function (e) {
            var box = e.target.closest('[data-pkg-custom]');
            if (!box) return;
            var row = box.closest('tr');
            ['[data-pkg-safari]', '[data-pkg-polo]', '[data-pkg-slack]'].forEach(function (sel) {
                var el = row.querySelector(sel);
                if (el) el.disabled = box.checked;
            });
        });
        pkgAdmin.addEventListener('click', function (e) {
            var tab = e.target.closest('[data-pkg-tab]');
            if (tab) {
                e.preventDefault();
                showPkgTrack(tab.getAttribute('data-pkg-tab'));
                return;
            }
            var cid = campaignId();
            if (!cid) { toast('บันทึกรอบก่อน จึงจะแก้รูปแบบได้', true); return; }
            var add = e.target.closest('[data-pkg-add]');
            var save = e.target.closest('[data-pkg-save]');
            var del = e.target.closest('[data-pkg-del]');
            var tog = e.target.closest('[data-pkg-toggle]');
            if (add) {
                e.preventDefault();
                if (add.disabled) return;
                add.disabled = true;
                var track = add.getAttribute('data-pkg-add') || 'office';
                post(api('/admin/campaigns/' + cid + '/packages'), {
                    track: track
                }).then(function (data) {
                    add.disabled = false;
                    if (!data.success) { toast(data.message || 'เพิ่มไม่ได้', true); return; }
                    toast(data.message || 'เพิ่มแล้ว');
                    fillPkgTables(data.groups);
                    var landed = (data.package && data.package.track) || track;
                    showPkgTrack(landed);
                    var fresh = data.package && pkgAdmin.querySelector('[data-pkg-row="' + data.package.id + '"] [data-pkg-name]');
                    if (fresh) {
                        fresh.focus();
                        fresh.select();
                    }
                }).catch(function () {
                    add.disabled = false;
                    toast('เครือข่ายมีปัญหา', true);
                });
                return;
            }
            var row = e.target.closest('[data-pkg-row]');
            if (del) {
                e.preventDefault();
                e.stopPropagation();
                if (!row) return;
                ufConfirm('พนักงานจะไม่เห็นแถวนี้ในหน้าร้าน', {
                    title: 'ลบรูปแบบนี้?', ok: 'ลบ', cancel: 'ยกเลิก', danger: true, icon: 'fa-trash-can'
                }).then(function (yes) {
                    if (!yes) return;
                    var did = row.getAttribute('data-pkg-row');
                    del.disabled = true;
                    post(api('/admin/campaigns/' + cid + '/packages/' + did + '/delete'), {}).then(function (data) {
                        del.disabled = false;
                        if (!data.success) { toast(data.message || 'ลบไม่ได้', true); return; }
                        toast(data.message || 'ลบแล้ว');
                        fillPkgTables(data.groups);
                    }).catch(function () {
                        del.disabled = false;
                        toast('ลบไม่สำเร็จ กรุณาลองใหม่', true);
                    });
                });
                return;
            }
            if (!row) return;
            var pid = row.getAttribute('data-pkg-row');
            if (tog) {
                if (tog.disabled) return;
                tog.disabled = true;
                post(api('/admin/campaigns/' + cid + '/packages/' + pid + '/toggle'), {}).then(function (data) {
                    tog.disabled = false;
                    if (!data.success) { toast(data.message || 'ไม่สำเร็จ', true); return; }
                    tog.classList.toggle('on', data.is_active);
                    tog.setAttribute('aria-checked', data.is_active ? 'true' : 'false');
                    tog.setAttribute('aria-label', data.is_active ? 'ซ่อนจากหน้าร้าน' : 'แสดงในหน้าร้าน');
                    toast(data.message || 'อัปเดตแล้ว');
                }).catch(function () {
                    tog.disabled = false;
                    toast('เครือข่ายมีปัญหา', true);
                });
                return;
            }
            if (save) {
                save.disabled = true;
                post(api('/admin/campaigns/' + cid + '/packages/' + pid), rowPayload(row)).then(function (data) {
                    save.disabled = false;
                    if (!data.success) { toast(data.message || 'บันทึกไม่ได้', true); return; }
                    toast(data.message || 'บันทึกแล้ว');
                    if (data.groups) fillPkgTables(data.groups);
                }).catch(function () { save.disabled = false; toast('เครือข่ายมีปัญหา', true); });
                return;
            }
        });
        if (campaignId()) loadPackages(campaignId());
    }

    var sgNav = document.querySelector('.uf-sg-nav');
    if (sgNav) {
        var chips = sgNav.querySelectorAll('[data-sg-filter]');
        var cards = document.querySelectorAll('[data-sg-card]');
        var search = document.getElementById('ufSgSearch');
        var empty = document.getElementById('ufSgEmpty');
        var filter = 'all';
        function applyGuide() {
            var q = (search && search.value || '').trim().toLowerCase();
            var shown = 0;
            cards.forEach(function (card) {
                var cat = card.getAttribute('data-sg-cat') || '';
                var hay = card.getAttribute('data-sg-search') || '';
                var ok = filter === 'all' || cat === filter;
                if (q && hay.indexOf(q) === -1) ok = false;
                card.hidden = !ok;
                if (ok) shown += 1;
            });
            if (empty) empty.hidden = shown > 0;
        }
        chips.forEach(function (btn) {
            btn.addEventListener('click', function () {
                filter = btn.getAttribute('data-sg-filter') || 'all';
                chips.forEach(function (c) { c.classList.toggle('active', c === btn); });
                applyGuide();
            });
        });
        if (search) search.addEventListener('input', applyGuide);
    }

    var zoomStage = document.querySelector('[data-uf-zoom]');
    if (zoomStage) {
        var zoomImg = zoomStage.querySelector('img');
        var zoomSrc = zoomStage.getAttribute('data-uf-zoom');
        var zoomName = zoomStage.getAttribute('data-uf-zoom-name') || 'สินค้า';
        var finePointer = window.matchMedia('(hover: hover) and (pointer: fine)').matches;
        if (finePointer && zoomImg) {
            zoomStage.addEventListener('mousemove', function (e) {
                var box = zoomStage.getBoundingClientRect();
                var x = ((e.clientX - box.left) / box.width) * 100;
                var y = ((e.clientY - box.top) / box.height) * 100;
                zoomStage.classList.add('is-hot');
                zoomImg.style.transformOrigin = x + '% ' + y + '%';
                zoomImg.style.transform = 'scale(2.15)';
            });
            zoomStage.addEventListener('mouseleave', function () {
                zoomStage.classList.remove('is-hot');
                zoomImg.style.transform = '';
                zoomImg.style.transformOrigin = 'center';
            });
        }

        var modal = document.createElement('div');
        modal.className = 'uf-zoom-modal';
        modal.hidden = true;
        modal.setAttribute('role', 'dialog');
        modal.setAttribute('aria-modal', 'true');
        modal.setAttribute('aria-label', 'ซูมดู ' + zoomName);
        modal.innerHTML = '<button type="button" class="uf-zoom-close" aria-label="ปิด">×</button>'
            + '<div class="uf-zoom-view"><img alt=""></div>'
            + '<div class="uf-zoom-bar"><button type="button" data-zoom-step="-0.5" aria-label="ซูมออก">−</button>'
            + '<button type="button" data-zoom-step="0.5" aria-label="ซูมเข้า">+</button></div>';
        document.body.appendChild(modal);
        var view = modal.querySelector('.uf-zoom-view');
        var big = modal.querySelector('.uf-zoom-view img');
        big.alt = zoomName;
        big.draggable = false;
        var scale = 1;
        var panX = 0;
        var panY = 0;
        var pointers = {};
        var drag = null;
        var pinch = 0;
        var lastFocus = null;

        function paint() {
            big.style.transform = 'translate(' + panX + 'px,' + panY + 'px) scale(' + scale + ')';
        }
        function setScale(next) {
            scale = Math.min(4, Math.max(1, next));
            if (scale === 1) { panX = 0; panY = 0; }
            paint();
        }
        function openZoom() {
            lastFocus = document.activeElement;
            big.src = zoomSrc;
            setScale(1);
            modal.hidden = false;
            document.body.style.overflow = 'hidden';
            modal.querySelector('.uf-zoom-close').focus();
        }
        function closeZoom() {
            modal.hidden = true;
            document.body.style.overflow = '';
            pointers = {};
            drag = null;
            if (lastFocus && lastFocus.focus) lastFocus.focus();
        }
        zoomStage.addEventListener('click', openZoom);
        modal.querySelector('.uf-zoom-close').addEventListener('click', closeZoom);
        modal.addEventListener('click', function (e) {
            if (e.target === modal) closeZoom();
        });
        modal.querySelectorAll('[data-zoom-step]').forEach(function (btn) {
            btn.addEventListener('click', function () {
                setScale(scale + parseFloat(btn.getAttribute('data-zoom-step')));
            });
        });
        document.addEventListener('keydown', function (e) {
            if (modal.hidden) return;
            if (e.key === 'Escape') closeZoom();
            if (e.key === '+' || e.key === '=') setScale(scale + 0.5);
            if (e.key === '-' || e.key === '_') setScale(scale - 0.5);
        });
        view.addEventListener('wheel', function (e) {
            if (modal.hidden) return;
            e.preventDefault();
            setScale(scale * (e.deltaY < 0 ? 1.12 : 0.88));
        }, { passive: false });
        function pointerPos(id) { return pointers[id]; }
        function pairDistance() {
            var ids = Object.keys(pointers);
            if (ids.length < 2) return 0;
            var a = pointers[ids[0]];
            var b = pointers[ids[1]];
            var dx = a.x - b.x;
            var dy = a.y - b.y;
            return Math.sqrt(dx * dx + dy * dy);
        }
        view.addEventListener('pointerdown', function (e) {
            view.setPointerCapture(e.pointerId);
            pointers[e.pointerId] = { x: e.clientX, y: e.clientY };
            if (Object.keys(pointers).length === 1 && scale > 1) {
                drag = { x: e.clientX, y: e.clientY, panX: panX, panY: panY };
                view.classList.add('is-drag');
            } else {
                drag = null;
                pinch = pairDistance();
            }
        });
        view.addEventListener('pointermove', function (e) {
            if (!pointers[e.pointerId]) return;
            pointers[e.pointerId] = { x: e.clientX, y: e.clientY };
            if (Object.keys(pointers).length >= 2) {
                var dist = pairDistance();
                if (pinch && dist) setScale(scale * (dist / pinch));
                pinch = dist;
                drag = null;
                return;
            }
            if (!drag) return;
            panX = drag.panX + (e.clientX - drag.x);
            panY = drag.panY + (e.clientY - drag.y);
            paint();
        });
        function endPointer(e) {
            delete pointers[e.pointerId];
            drag = null;
            pinch = 0;
            view.classList.remove('is-drag');
        }
        view.addEventListener('pointerup', endPointer);
        view.addEventListener('pointercancel', endPointer);
    }

    var samplePop = document.createElement('div');
    samplePop.className = 'uf-sample-pop';
    samplePop.hidden = true;
    samplePop.innerHTML = '<img alt=""><b></b>';
    document.body.appendChild(samplePop);
    var sampleImg = samplePop.querySelector('img');
    var sampleName = samplePop.querySelector('b');
    var sampleHost = null;
    function hideSample() {
        samplePop.hidden = true;
        sampleHost = null;
    }
    function showSample(host) {
        var src = host.getAttribute('data-uf-sample') || '';
        if (!src) { hideSample(); return; }
        sampleImg.src = src;
        sampleName.textContent = host.getAttribute('data-uf-sample-name') || '';
        samplePop.hidden = false;
        sampleHost = host;
        var box = host.getBoundingClientRect();
        var width = samplePop.offsetWidth;
        var height = samplePop.offsetHeight;
        var left = box.right + 12;
        if (left + width > window.innerWidth - 8) left = box.left - width - 12;
        if (left < 8) left = 8;
        var top = box.top + (box.height / 2) - (height / 2);
        top = Math.max(8, Math.min(top, window.innerHeight - height - 8));
        samplePop.style.left = left + 'px';
        samplePop.style.top = top + 'px';
    }
    document.addEventListener('mouseover', function (e) {
        var host = e.target.closest ? e.target.closest('[data-uf-sample]') : null;
        if (!host || host === sampleHost) return;
        showSample(host);
    });
    document.addEventListener('mouseout', function (e) {
        var host = e.target.closest ? e.target.closest('[data-uf-sample]') : null;
        if (!host || host !== sampleHost) return;
        var next = e.relatedTarget;
        if (next && host.contains(next)) return;
        hideSample();
    });
    document.addEventListener('focusin', function (e) {
        var host = e.target.closest ? e.target.closest('[data-uf-sample]') : null;
        if (host) showSample(host);
    });
    document.addEventListener('focusout', function (e) {
        var host = e.target.closest ? e.target.closest('[data-uf-sample]') : null;
        if (host && host === sampleHost) hideSample();
    });
    window.addEventListener('scroll', hideSample, true);
    document.addEventListener('keydown', function (e) {
        if (e.key === 'Escape') hideSample();
    });

    var peekData = document.getElementById('ufPeekData');
    if (peekData) {
        var peekCatalog = {};
        try { peekCatalog = JSON.parse(peekData.textContent || '{}'); } catch (err) { peekCatalog = {}; }
        var peekPop = document.createElement('div');
        peekPop.className = 'uf-peek-pop';
        peekPop.hidden = true;
        peekPop.innerHTML = '<div class="uf-peek-body"></div>';
        document.body.appendChild(peekPop);
        var peekBody = peekPop.querySelector('.uf-peek-body');
        var peekTimer = null;
        var peekHost = null;
        function hidePeek() {
            peekPop.hidden = true;
            peekHost = null;
        }
        function showPeek(host) {
            var slugs = (host.getAttribute('data-uf-peek') || '').split(',');
            var items = [];
            slugs.forEach(function (slug) {
                if (peekCatalog[slug]) items.push(peekCatalog[slug]);
            });
            if (!items.length) return;
            peekBody.textContent = '';
            items.forEach(function (item) {
                var link = document.createElement('a');
                link.href = item.href;
                if (item.image) {
                    var img = document.createElement('img');
                    img.src = item.image;
                    img.alt = '';
                    link.appendChild(img);
                }
                var name = document.createElement('b');
                name.textContent = item.name;
                link.appendChild(name);
                peekBody.appendChild(link);
            });
            peekPop.hidden = false;
            peekHost = host;
            var box = host.getBoundingClientRect();
            var width = peekPop.offsetWidth;
            var height = peekPop.offsetHeight;
            var left = box.left + (box.width / 2) - (width / 2);
            left = Math.max(8, Math.min(left, window.innerWidth - width - 8));
            var top = box.top - height - 10;
            if (top < 8) top = box.bottom + 10;
            peekPop.style.left = left + 'px';
            peekPop.style.top = top + 'px';
        }
        function scheduleHide() {
            clearTimeout(peekTimer);
            peekTimer = setTimeout(hidePeek, 140);
        }
        document.querySelectorAll('[data-uf-peek]').forEach(function (host) {
            host.addEventListener('mouseenter', function () {
                clearTimeout(peekTimer);
                showPeek(host);
            });
            host.addEventListener('mouseleave', scheduleHide);
            host.addEventListener('focus', function () { showPeek(host); });
            host.addEventListener('blur', scheduleHide);
            host.addEventListener('click', function () {
                if (window.matchMedia('(hover: none)').matches) {
                    if (peekHost === host && !peekPop.hidden) hidePeek();
                    else showPeek(host);
                }
            });
        });
        peekPop.addEventListener('mouseenter', function () { clearTimeout(peekTimer); });
        peekPop.addEventListener('mouseleave', scheduleHide);
        document.addEventListener('keydown', function (e) {
            if (e.key === 'Escape') hidePeek();
        });
        window.addEventListener('scroll', hidePeek, true);
    }

    var impSearch = document.getElementById('ufImpSearch');
    if (impSearch) {
        var impCards = document.querySelectorAll('[data-imp-person]');
        var impEmpty = document.getElementById('ufImpEmpty');
        var impShown = document.getElementById('ufImpShown');
        function filterImport() {
            var q = impSearch.value.trim().toLowerCase();
            var shown = 0;
            impCards.forEach(function (card) {
                var ok = !q || (card.getAttribute('data-imp-search') || '').indexOf(q) !== -1;
                card.hidden = !ok;
                if (ok) shown += 1;
            });
            if (impShown) impShown.textContent = String(shown);
            if (impEmpty) impEmpty.hidden = shown !== 0 || impCards.length === 0;
        }
        impSearch.addEventListener('input', filterImport);
    }
})();
