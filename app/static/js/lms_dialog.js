/**
 * LMS unified alert / confirm dialogs (replaces native alert & confirm)
 */
(function () {
    'use strict';

    const nativeAlert = window.alert.bind(window);
    const nativeConfirm = window.confirm.bind(window);

    const ICONS = {
        info: { cls: 'is-info', icon: 'fa-circle-info' },
        success: { cls: 'is-success', icon: 'fa-circle-check' },
        warning: { cls: 'is-warning', icon: 'fa-triangle-exclamation' },
        danger: { cls: 'is-danger', icon: 'fa-trash-can' },
        error: { cls: 'is-danger', icon: 'fa-circle-xmark' }
    };

    let _pending = null;

    function getEls() {
        return {
            modal: document.getElementById('lmsDialogModal'),
            icon: document.getElementById('lmsDialogIcon'),
            title: document.getElementById('lmsDialogTitle'),
            message: document.getElementById('lmsDialogMessage'),
            cancel: document.getElementById('lmsDialogCancel'),
            ok: document.getElementById('lmsDialogOk')
        };
    }

    function applyType(el, type) {
        const cfg = ICONS[type] || ICONS.info;
        el.icon.className = 'lms-dialog-icon ' + cfg.cls;
        el.icon.innerHTML = '<i class="fas ' + cfg.icon + '"></i>';
    }

    function cleanup() {
        const el = getEls();
        if (!el.modal) return;
        el.ok.onclick = null;
        el.cancel.onclick = null;
        _pending = null;
    }

    function showDialog(opts) {
        return new Promise(function (resolve) {
            const el = getEls();
            if (!el.modal || typeof bootstrap === 'undefined') {
                if (opts.mode === 'confirm') {
                    resolve(nativeConfirm(opts.message || ''));
                } else {
                    nativeAlert(opts.message || '');
                    resolve(true);
                }
                return;
            }

            cleanup();
            _pending = resolve;

            const type = opts.type || (opts.mode === 'confirm' ? 'warning' : 'info');
            applyType(el, type);

            el.title.textContent = opts.title || (opts.mode === 'confirm' ? 'ยืนยันการดำเนินการ' : 'แจ้งเตือน');
            el.message.textContent = opts.message || '';

            const isConfirm = opts.mode === 'confirm';
            el.cancel.hidden = !isConfirm;
            el.cancel.style.display = isConfirm ? '' : 'none';
            el.ok.textContent = opts.okText || (isConfirm ? (opts.confirmText || 'ยืนยัน') : 'ตกลง');
            el.cancel.textContent = opts.cancelText || 'ยกเลิก';

            el.ok.className = 'lms-dialog-btn lms-dialog-btn-ok';
            if (opts.danger || type === 'danger' || type === 'error') {
                el.ok.classList.add('is-danger');
            } else if (type === 'success') {
                el.ok.classList.add('is-success');
            }

            function hideModalSafe() {
                if (typeof bootstrap === 'undefined' || !el.modal) return;
                const inst = bootstrap.Modal.getInstance(el.modal)
                    || bootstrap.Modal.getOrCreateInstance(el.modal);
                inst.hide();
            }

            el.ok.onclick = function () {
                const done = _pending;
                cleanup();
                if (done) done(true);
                hideModalSafe();
            };

            el.cancel.onclick = function () {
                const done = _pending;
                cleanup();
                if (done) done(false);
                hideModalSafe();
            };

            const bsOpts = {
                backdrop: isConfirm ? 'static' : true,
                keyboard: true
            };

            el.modal.addEventListener('hidden.bs.modal', function onHide() {
                el.modal.removeEventListener('hidden.bs.modal', onHide);
                if (_pending) {
                    const done = _pending;
                    cleanup();
                    done(!isConfirm);
                }
            }, { once: true });

            bootstrap.Modal.getOrCreateInstance(el.modal, bsOpts).show();
        });
    }

    window.lmsAlert = function (message, options) {
        options = options || {};
        return showDialog({
            mode: 'alert',
            message: message,
            title: options.title,
            type: options.type || 'info',
            okText: options.okText
        });
    };

    window.lmsConfirm = function (message, options) {
        options = options || {};
        return showDialog({
            mode: 'confirm',
            message: message,
            title: options.title,
            type: options.type || (options.danger ? 'danger' : 'warning'),
            danger: options.danger,
            confirmText: options.confirmText,
            cancelText: options.cancelText,
            okText: options.confirmText
        });
    };

    document.addEventListener('submit', function (e) {
        const form = e.target.closest('form[data-lms-confirm]');
        if (!form || form.dataset.lmsSubmitting === '1') return;

        e.preventDefault();
        e.stopPropagation();

        const msg = form.getAttribute('data-lms-confirm') || 'ยืนยันการดำเนินการ?';
        const title = form.getAttribute('data-lms-confirm-title') || 'ยืนยันการดำเนินการ';
        const danger = form.hasAttribute('data-lms-confirm-danger');

        lmsConfirm(msg, { title: title, danger: danger, type: danger ? 'danger' : 'warning' }).then(function (ok) {
            if (!ok) return;
            form.dataset.lmsSubmitting = '1';
            if (typeof form.requestSubmit === 'function') {
                form.requestSubmit();
            } else {
                form.submit();
            }
        });
    }, true);

    window.alert = function (msg) {
        return lmsAlert(String(msg || ''), { type: 'info' });
    };
})();
