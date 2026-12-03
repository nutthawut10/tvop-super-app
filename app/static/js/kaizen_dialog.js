/**
 * TVOP SPARK Idea — shared SweetAlert2 dialogs (no native alert/confirm).
 */
(function (global) {
    'use strict';

    var BTN_PRIMARY = '#1b5e3b';
    var BTN_DANGER = '#dc2626';
    var BTN_CANCEL = '#64748b';
    var POPUP_CLASS = 'kz-swal';

    function swal() {
        return global.Swal;
    }

    function baseOpts(extra) {
        var opts = {
            buttonsStyling: true,
            customClass: {
                popup: POPUP_CLASS,
                confirmButton: 'kz-swal-btn kz-swal-btn--confirm',
                cancelButton: 'kz-swal-btn kz-swal-btn--cancel',
                denyButton: 'kz-swal-btn kz-swal-btn--deny'
            },
            confirmButtonColor: BTN_PRIMARY,
            cancelButtonColor: BTN_CANCEL
        };
        if (extra) {
            Object.keys(extra).forEach(function (k) { opts[k] = extra[k]; });
        }
        return opts;
    }

    function fire(opts) {
        var S = swal();
        if (!S || !S.fire) {
            return Promise.resolve({ isConfirmed: false, isDismissed: true });
        }
        return S.fire(baseOpts(opts));
    }

    function toast(title, icon) {
        return fire({
            icon: icon || 'success',
            title: title || '',
            timer: 2200,
            timerProgressBar: true,
            showConfirmButton: false
        });
    }

    function alert(title, text, icon) {
        return fire({
            icon: icon || 'info',
            title: title || '',
            text: text || '',
            confirmButtonText: 'ตกลง'
        });
    }

    function success(title, text) {
        if (text) {
            return fire({
                icon: 'success',
                title: title || 'สำเร็จ',
                text: text,
                confirmButtonText: 'ตกลง'
            });
        }
        return toast(title || 'สำเร็จ', 'success');
    }

    function error(title, text) {
        return fire({
            icon: 'error',
            title: title || 'ไม่สำเร็จ',
            text: text || '',
            confirmButtonText: 'ตกลง',
            confirmButtonColor: BTN_DANGER
        });
    }

    function warn(title, text) {
        return fire({
            icon: 'warning',
            title: title || 'แจ้งเตือน',
            text: text || '',
            confirmButtonText: 'ตกลง'
        });
    }

    function confirm(opts) {
        opts = opts || {};
        return fire({
            icon: opts.icon || 'warning',
            title: opts.title || 'ยืนยัน?',
            text: opts.text || undefined,
            html: opts.html || undefined,
            input: opts.input,
            inputPlaceholder: opts.inputPlaceholder,
            inputAttributes: opts.inputAttributes,
            showCancelButton: true,
            confirmButtonText: opts.confirmButtonText || 'ยืนยัน',
            cancelButtonText: opts.cancelButtonText || 'ยกเลิก',
            confirmButtonColor: opts.confirmButtonColor || BTN_DANGER,
            reverseButtons: true
        });
    }

    global.KzDialog = {
        fire: fire,
        alert: alert,
        success: success,
        error: error,
        warn: warn,
        confirm: confirm,
        toast: toast
    };
})(window);
