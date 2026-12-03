/**
 * Car booking step wizard + calendar UX helpers
 */
(function (global) {
    'use strict';

    function qs(id) { return document.getElementById(id); }

    function fmtDtLocal(val) {
        if (!val) return '—';
        var s = String(val).trim().replace('T', ' ');
        if (s.length >= 16) {
            var p = s.slice(0, 16).split(/[- :]/);
            if (p.length >= 5) return p[2] + '/' + p[1] + '/' + p[0] + ' ' + p[3] + ':' + p[4];
        }
        return s;
    }

    function getDatetimeInputValue(el) {
        if (!el) return '';
        if (el._flatpickr && el._flatpickr.selectedDates && el._flatpickr.selectedDates.length) {
            return el._flatpickr.formatDate(el._flatpickr.selectedDates[0], 'Y-m-d\\TH:i');
        }
        return (el.value || '').trim();
    }

    function parseDatetimeMs(val) {
        if (!val) return NaN;
        var s = String(val).trim().replace('T', ' ');
        if (s.length === 16) s += ':00';
        return new Date(s.replace(' ', 'T')).getTime();
    }

    function escHtml(val) {
        return String(val == null ? '' : val)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;');
    }

    function initBookingWizard(cfg) {
        var form = qs('bookingForm');
        if (!form) return;

        form.setAttribute('novalidate', 'novalidate');

        var steps = [1, 2, 3, 4, 5];
        var currentStep = 1;
        var btnPrev = qs('btnBookingPrev');
        var btnNext = qs('btnBookingNext');
        var submitBtn = qs('submitBtn');
        var reviewBox = qs('bookingReviewSummary');

        function panel(id) { return qs('bookingStep' + id); }

        function setStep(n) {
            currentStep = n;
            steps.forEach(function (s) {
                var p = panel(s);
                if (p) p.classList.toggle('d-none', s !== n);
            });
            document.querySelectorAll('.booking-step-dot').forEach(function (dot) {
                var sn = parseInt(dot.getAttribute('data-step'), 10);
                dot.classList.toggle('active', sn === n);
                dot.classList.toggle('done', sn < n);
            });
            if (btnPrev) btnPrev.classList.toggle('d-none', n <= 1);
            if (btnNext) btnNext.classList.toggle('d-none', n >= 5);
            if (submitBtn) submitBtn.classList.toggle('d-none', n !== 5);
            if (n === 5) populateReview();
        }

        function warn(title, text) {
            if (global.Swal) {
                Swal.fire({ icon: 'warning', title: title, text: text, confirmButtonColor: '#475569' });
            }
        }

        function validateStep(n) {
            if (n === 1) {
                var st = qs('start_time');
                var en = qs('end_time');
                var ph = qs('booker_phone');
                var startVal = getDatetimeInputValue(st);
                var endVal = getDatetimeInputValue(en);
                if (!startVal) {
                    warn('กรุณาระบุเวลา', 'เลือกวันที่เริ่มต้น');
                    st && st.focus();
                    return false;
                }
                if (!endVal) {
                    warn('กรุณาระบุเวลา', 'เลือกวันที่สิ้นสุด');
                    en && en.focus();
                    return false;
                }
                var t0 = parseDatetimeMs(startVal);
                var t1 = parseDatetimeMs(endVal);
                if (isNaN(t0) || isNaN(t1)) {
                    warn('รูปแบบเวลาไม่ถูกต้อง', 'กรุณาเลือกวันที่และเวลาใหม่');
                    return false;
                }
                if (t0 >= t1) {
                    warn('เวลาไม่ถูกต้อง', 'เวลาสิ้นสุดต้องหลังเวลาเริ่มต้น');
                    return false;
                }
                if (!ph || !ph.value.trim()) {
                    warn('กรุณาระบุเบอร์โทร', 'เบอร์ติดต่อจำเป็นสำหรับการจอง');
                    ph && ph.focus();
                    return false;
                }
                return true;
            }
            if (n === 2) {
                var title = qs('title');
                var purpose = qs('purpose');
                if (!title || !title.value.trim()) {
                    title && title.focus();
                    warn('กรุณาระบุหัวข้อ', 'ระบุหัวข้อการจอง');
                    return false;
                }
                if (!purpose || !purpose.value.trim()) {
                    purpose && purpose.focus();
                    warn('กรุณาระบุปลายทาง', 'ระบุวัตถุประสงค์/สถานที่');
                    return false;
                }
                return true;
            }
            if (n === 3) {
                var needDrv = qs('need_driver_true');
                if (needDrv && needDrv.checked) {
                    var dsd = qs('driverShortageDecision');
                    var tvopAllowed = ['hire_if_no_tvop', 'cancel_if_no_tvop', 'hire_with_driver'];
                    if (!dsd || !dsd.value || tvopAllowed.indexOf(dsd.value) < 0) {
                        warn('กรุณาเลือกทางเลือก TVOP', 'เลือกจากเมนูทางเลือกตามพนักงานขับ TVOP');
                        dsd && dsd.focus();
                        return false;
                    }
                    var gm = qs('google_maps_link_input');
                    if (!gm || !String(gm.value || '').trim()) {
                        warn('กรุณาระบุลิงก์ Google Maps', 'กรุณาวางลิงก์ตำแหน่งปลายทางจาก Google Maps');
                        gm && gm.focus();
                        return false;
                    }
                } else {
                    var dn = qs('driver_name');
                    if (dn && !dn.value.trim()) {
                        dn.focus();
                        warn('กรุณาระบุชื่อผู้ขับ', '');
                        return false;
                    }
                }
                return true;
            }
            if (n === 4) {
                return true;
            }
            return true;
        }

        function saveBookerPhoneQuiet() {
            var ph = qs('booker_phone');
            if (!ph || !ph.value.trim() || !cfg.savePhoneUrl || !cfg.csrf) {
                return Promise.resolve();
            }
            return fetch(cfg.savePhoneUrl, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': cfg.csrf },
                body: JSON.stringify({ phone: ph.value.trim() })
            }).catch(function () { /* non-blocking */ });
        }

        function populateReview() {
            if (!reviewBox) return;
            var needDrv = qs('need_driver_true') && qs('need_driver_true').checked;
            var carSel = qs('car_id');
            var carId = carSel && carSel.value;
            var cars = global._availableCarsCache || [];
            var picked = null;
            if (carId) {
                for (var i = 0; i < cars.length; i++) {
                    if (String(cars[i].id) === String(carId)) {
                        picked = cars[i];
                        break;
                    }
                }
            }
            var carHtml = 'ไม่ระบุ (ให้ Admin จัดการ)';
            if (picked) {
                var imgPart = '';
                if (picked.image_path && global.CAR_STATIC_BASE) {
                    imgPart = '<img src="' + escHtml(global.CAR_STATIC_BASE + picked.image_path) + '" class="booking-review-car-img" alt="">';
                } else {
                    imgPart = '<span class="booking-review-car-img booking-review-car-img--placeholder"><i class="fas fa-car"></i></span>';
                }
                var label = picked.registration + (picked.brand ? ' (' + picked.brand + ')' : '');
                carHtml = '<div class="booking-review-car">' + imgPart + '<span class="fw-semibold">' + escHtml(label) + '</span></div>';
            } else if (carSel && carSel.selectedIndex >= 0 && carSel.value) {
                carHtml = escHtml(carSel.options[carSel.selectedIndex].text);
            }
            var driverText = needDrv ? 'ต้องการพนักงานขับ TVOP' : ('ขับเอง — ' + ((qs('driver_name') && qs('driver_name').value) || '—'));
            reviewBox.innerHTML =
                '<div class="booking-review-grid">' +
                '<div><span class="text-muted small">ช่วงเวลา</span><div class="fw-semibold">' + escHtml(fmtDtLocal(getDatetimeInputValue(qs('start_time')))) + ' – ' + escHtml(fmtDtLocal(getDatetimeInputValue(qs('end_time')))) + '</div></div>' +
                '<div><span class="text-muted small">เบอร์ติดต่อ</span><div class="fw-semibold">' + escHtml((qs('booker_phone') && qs('booker_phone').value) || '—') + '</div></div>' +
                '<div><span class="text-muted small">หัวข้อ</span><div class="fw-semibold">' + escHtml((qs('title') && qs('title').value) || '—') + '</div></div>' +
                '<div><span class="text-muted small">ปลายทาง</span><div class="fw-semibold">' + escHtml((qs('purpose') && qs('purpose').value) || '—') + '</div></div>' +
                '<div><span class="text-muted small">คนขับ</span><div class="fw-semibold">' + escHtml(driverText) + '</div></div>' +
                '<div><span class="text-muted small">รถ</span><div>' + carHtml + '</div></div>' +
                '</div>' +
                '<p class="small text-muted mt-3 mb-0"><i class="fas fa-info-circle me-1"></i>หลังส่งคำขอ แอดมินจะตรวจสอบและแจ้งผลผ่านการแจ้งเตือนในระบบ</p>';
        }

        if (btnNext) {
            btnNext.addEventListener('click', function () {
                if (!validateStep(currentStep)) return;

                function goNext() {
                    if (currentStep === 3 && typeof global.syncDriverNeedChoicePanel === 'function') {
                        global.syncDriverNeedChoicePanel();
                    }
                    setStep(Math.min(5, currentStep + 1));
                }

                if (currentStep === 1) {
                    saveBookerPhoneQuiet();
                    if (typeof global.checkAvailability === 'function') {
                        global.checkAvailability()
                            .then(goNext)
                            .catch(function () {
                                warn('โหลดรถว่างไม่สำเร็จ', 'ตรวจสอบช่วงเวลาและการเชื่อมต่อ แล้วลองกดถัดไปอีกครั้ง');
                            });
                        return;
                    }
                }
                goNext();
            });
        }
        if (btnPrev) {
            btnPrev.addEventListener('click', function () { setStep(Math.max(1, currentStep - 1)); });
        }

        var modal = qs('bookingModal');
        if (modal) {
            modal.addEventListener('shown.bs.modal', function () {
                setStep(1);
                var phEl = qs('booker_phone');
                if (phEl && !phEl.value.trim() && cfg.defaultPhone) {
                    phEl.value = cfg.defaultPhone;
                }
                if (cfg.defaultDriverName && qs('driver_name') && !qs('driver_name').value) {
                    qs('driver_name').value = cfg.defaultDriverName;
                }
            });
            modal.addEventListener('hidden.bs.modal', function () {
                setStep(1);
            });
        }

        global.resetBookingWizard = function () { setStep(1); };
        global.getBookingDatetimeValue = getDatetimeInputValue;
        setStep(1);
    }

    function initMyTripsToggle(isAdmin, userId) {
        var btn = qs('btnMyTripsOnly');
        var showMyOnly = false;
        global.CAR_SHOW_MY_TRIPS_ONLY = showMyOnly;

        function syncBtn() {
            if (!btn) return;
            btn.classList.toggle('active', showMyOnly);
            btn.setAttribute('aria-pressed', showMyOnly ? 'true' : 'false');
        }
        syncBtn();

        if (btn) {
            btn.addEventListener('click', function () {
                showMyOnly = !showMyOnly;
                global.CAR_SHOW_MY_TRIPS_ONLY = showMyOnly;
                syncBtn();
                if (global.carCalendarInstance) {
                    global.carCalendarInstance.refetchEvents();
                }
                if (typeof global.updateCalFilterChips === 'function') {
                    global.updateCalFilterChips();
                }
            });
        }

        global.shouldHideCalendarEvent = function (ep) {
            if (!global.CAR_SHOW_MY_TRIPS_ONLY) return false;
            if (ep.status === 'maintenance') return false;
            return !ep.is_mine;
        };

        global.resetMyTripsFilter = function () {
            showMyOnly = false;
            global.CAR_SHOW_MY_TRIPS_ONLY = false;
            syncBtn();
            if (global.carCalendarInstance) {
                global.carCalendarInstance.refetchEvents();
            }
        };
    }

    function initEventUserActions(cfg) {
        var wrap = qs('eventUserActions');
        if (!wrap) return;

        global.updateEventUserActions = function (ep, bookingId) {
            wrap.innerHTML = '';
            wrap.classList.add('d-none');
            if (!ep || !ep.is_mine || ep.status === 'maintenance') return;

            wrap.classList.remove('d-none');
            var html = '';

            if (ep.status === 'approved') {
                html += '<a href="' + cfg.receiptUrlTpl.replace('0', String(bookingId)) + '" target="_blank" rel="noopener" class="btn btn-sm btn-outline-primary"><i class="fas fa-file-invoice me-1"></i>ใบยืนยัน</a>';
            }
            if (ep.status === 'pending') {
                html += '<a href="' + cfg.myBookingsEditUrl.replace('0', String(bookingId)) + '" class="btn btn-sm btn-outline-secondary"><i class="fas fa-edit me-1"></i>แก้ไขคำขอ</a>';
                html += '<button type="button" class="btn btn-sm btn-outline-danger" id="btnEventCancelBooking"><i class="fas fa-times me-1"></i>ยกเลิก</button>';
            }
            html += '<a href="' + cfg.myBookingsUrl + '" class="btn btn-sm btn-light ms-auto"><i class="fas fa-list me-1"></i>รายการของฉัน</a>';
            wrap.innerHTML = html;

            var cancelBtn = qs('btnEventCancelBooking');
            if (cancelBtn) {
                cancelBtn.addEventListener('click', function () {
                    if (!global.Swal) return;
                    Swal.fire({
                        title: 'ยกเลิกคำขอจอง?',
                        input: 'textarea',
                        inputPlaceholder: 'ระบุเหตุผล...',
                        showCancelButton: true,
                        confirmButtonText: 'ยืนยันยกเลิก',
                        confirmButtonColor: '#ef4444',
                        cancelButtonText: 'ไม่ยกเลิก',
                        inputValidator: function (v) { if (!v || !v.trim()) return 'กรุณาระบุเหตุผล'; }
                    }).then(function (result) {
                        if (!result.isConfirmed) return;
                        fetch(cfg.cancelUrlTpl.replace('0', String(bookingId)), {
                            method: 'POST',
                            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': cfg.csrf },
                            body: JSON.stringify({ reason: result.value.trim() })
                        }).then(function (r) { return r.json().then(function (d) {
                            if (r.ok && d.success) {
                                Swal.fire({ icon: 'success', title: 'ยกเลิกแล้ว', timer: 1800, showConfirmButton: false });
                                var m = bootstrap.Modal.getInstance(qs('eventModal'));
                                if (m) m.hide();
                                if (global.carCalendarInstance) global.carCalendarInstance.refetchEvents();
                            } else {
                                Swal.fire('ไม่สำเร็จ', (d && d.message) || 'ลองใหม่', 'error');
                            }
                        }); }).catch(function () { Swal.fire('ข้อผิดพลาด', 'เชื่อมต่อเซิร์ฟเวอร์ไม่ได้', 'error'); });
                    });
                });
            }
        };
    }

    function applyPrefillFromStorage(openModalFn) {
        try {
            var raw = sessionStorage.getItem('car_booking_prefill');
            if (!raw) return;
            sessionStorage.removeItem('car_booking_prefill');
            var data = JSON.parse(raw);
            if (!data) return;
            if (data.title && qs('title')) qs('title').value = data.title;
            if (data.purpose && qs('purpose')) qs('purpose').value = data.purpose;
            if (data.booker_phone && qs('booker_phone')) qs('booker_phone').value = data.booker_phone;
            if (data.driver_name && qs('driver_name')) qs('driver_name').value = data.driver_name;
            if (typeof openModalFn === 'function') openModalFn();
        } catch (e) { /* ignore */ }
    }

    global.CarBookingUX = {
        init: function (cfg) {
            initBookingWizard(cfg);
            initMyTripsToggle(cfg.isAdmin, cfg.userId);
            initEventUserActions(cfg);
            applyPrefillFromStorage(cfg.openBookingModal);
        }
    };
})(window);
