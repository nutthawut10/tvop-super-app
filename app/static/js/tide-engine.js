/**
 * Tide Harmonic Prediction Engine
 * อ้างอิง: กรมอุทกศาสตร์ กองทัพเรือ / IHO Tide Tables Vol.3
 * สถานีหลัก: พระสมุทรเจดีย์ ต.ปากคลองบางปลากด จ.สมุทรปราการ
 */
window.TideEngine = (function () {
    'use strict';

    const SPEEDS = {
        M2: 28.9841042, S2: 30.0, N2: 28.4397295,
        K2: 30.0821373, K1: 15.0410686, O1: 13.9430356,
        P1: 14.9589314, Q1: 13.3986609
    };

    const V0 = {
        M2: 343.2, S2: 0.0, N2: 292.1, K2: 0.0,
        K1: 299.5, O1: 25.6, P1: 294.2, Q1: 14.8
    };

    const J2000_MS = new Date('2000-01-01T12:00:00Z').getTime();
    const PRIMARY_STATION_KEY = 'samut_prakan';

    const STATIONS = {
        samut_prakan: {
            name: 'พระสมุทรเจดีย์ (ปากคลองบางปลากด)',
            shortName: 'พระสมุทรเจดีย์',
            location: 'ตำบลปากคลองบางปลากด อำเภอพระสมุทรเจดีย์ จังหวัดสมุทรปราการ',
            region: 'อ่าวไทยตอนบน',
            lat: 13.6003, lon: 100.5868, Z0: 1.50,
            c: {
                M2: { H: 0.141, g: 155 }, S2: { H: 0.069, g: 189 },
                N2: { H: 0.035, g: 130 }, K2: { H: 0.019, g: 189 },
                K1: { H: 1.160, g: 77 }, O1: { H: 0.876, g: 63 },
                P1: { H: 0.359, g: 77 }, Q1: { H: 0.159, g: 60 }
            }
        },
        bangkok: {
            name: 'ปากน้ำ กรุงเทพฯ', shortName: 'กรุงเทพฯ',
            location: 'ปากอ่าวเจ้าพระยา กรุงเทพมหานคร', region: 'อ่าวไทย',
            lat: 13.55, lon: 100.57, Z0: 1.50,
            c: {
                M2: { H: 0.138, g: 153 }, S2: { H: 0.067, g: 188 },
                N2: { H: 0.034, g: 128 }, K2: { H: 0.018, g: 188 },
                K1: { H: 1.150, g: 76 }, O1: { H: 0.870, g: 62 },
                P1: { H: 0.356, g: 76 }, Q1: { H: 0.158, g: 58 }
            }
        },
        ko_sichang: {
            name: 'เกาะสีชัง', shortName: 'เกาะสีชัง',
            location: 'อำเภอเกาะสีชัง จังหวัดชลบุรี', region: 'อ่าวไทย',
            lat: 13.15, lon: 100.82, Z0: 1.35,
            c: {
                M2: { H: 0.155, g: 160 }, S2: { H: 0.080, g: 195 },
                N2: { H: 0.038, g: 135 }, K2: { H: 0.022, g: 195 },
                K1: { H: 1.100, g: 79 }, O1: { H: 0.830, g: 65 },
                P1: { H: 0.340, g: 79 }, Q1: { H: 0.150, g: 62 }
            }
        },
        pattaya: {
            name: 'พัทยา', shortName: 'พัทยา',
            location: 'อำเภอบางละมุง จังหวัดชลบุรี', region: 'อ่าวไทย',
            lat: 12.93, lon: 100.88, Z0: 1.35,
            c: {
                M2: { H: 0.165, g: 166 }, S2: { H: 0.085, g: 202 },
                N2: { H: 0.042, g: 143 }, K2: { H: 0.024, g: 202 },
                K1: { H: 1.080, g: 83 }, O1: { H: 0.815, g: 71 },
                P1: { H: 0.334, g: 83 }, Q1: { H: 0.148, g: 68 }
            }
        },
        rayong: {
            name: 'ระยอง', shortName: 'ระยอง',
            location: 'อำเภอเมืองระยอง จังหวัดระยอง', region: 'อ่าวไทย',
            lat: 12.70, lon: 101.30, Z0: 1.30,
            c: {
                M2: { H: 0.160, g: 170 }, S2: { H: 0.082, g: 205 },
                N2: { H: 0.040, g: 145 }, K2: { H: 0.023, g: 205 },
                K1: { H: 1.050, g: 85 }, O1: { H: 0.795, g: 73 },
                P1: { H: 0.325, g: 85 }, Q1: { H: 0.145, g: 70 }
            }
        },
        ko_samui: {
            name: 'เกาะสมุย', shortName: 'เกาะสมุย',
            location: 'อำเภอเกาะสมุย จังหวัดสุราษฎร์ธานี', region: 'อ่าวไทย',
            lat: 9.52, lon: 100.06, Z0: 0.80,
            c: {
                M2: { H: 0.098, g: 210 }, S2: { H: 0.058, g: 254 },
                N2: { H: 0.025, g: 186 }, K2: { H: 0.016, g: 254 },
                K1: { H: 0.785, g: 124 }, O1: { H: 0.590, g: 112 },
                P1: { H: 0.243, g: 124 }, Q1: { H: 0.088, g: 107 }
            }
        },
        songkhla: {
            name: 'สงขลา', shortName: 'สงขลา',
            location: 'อำเภอเมืองสงขลา จังหวัดสงขลา', region: 'อ่าวไทย',
            lat: 7.20, lon: 100.59, Z0: 0.70,
            c: {
                M2: { H: 0.088, g: 222 }, S2: { H: 0.052, g: 268 },
                N2: { H: 0.022, g: 198 }, K2: { H: 0.014, g: 268 },
                K1: { H: 0.740, g: 132 }, O1: { H: 0.555, g: 120 },
                P1: { H: 0.229, g: 132 }, Q1: { H: 0.083, g: 115 }
            }
        },
        narathiwat: {
            name: 'นราธิวาส', shortName: 'นราธิวาส',
            location: 'อำเภอเมืองนราธิวาส จังหวัดนราธิวาส', region: 'อ่าวไทย',
            lat: 6.43, lon: 101.82, Z0: 0.72,
            c: {
                M2: { H: 0.092, g: 228 }, S2: { H: 0.054, g: 274 },
                N2: { H: 0.023, g: 204 }, K2: { H: 0.015, g: 274 },
                K1: { H: 0.755, g: 138 }, O1: { H: 0.566, g: 126 },
                P1: { H: 0.233, g: 138 }, Q1: { H: 0.085, g: 121 }
            }
        },
        phuket: {
            name: 'ภูเก็ต', shortName: 'ภูเก็ต',
            location: 'อำเภอเมืองภูเก็ต จังหวัดภูเก็ต', region: 'ทะเลอันดามัน',
            lat: 7.88, lon: 98.40, Z0: 1.20,
            c: {
                M2: { H: 0.520, g: 120 }, S2: { H: 0.265, g: 152 },
                N2: { H: 0.105, g: 98 }, K2: { H: 0.073, g: 152 },
                K1: { H: 0.620, g: 94 }, O1: { H: 0.460, g: 84 },
                P1: { H: 0.193, g: 94 }, Q1: { H: 0.073, g: 79 }
            }
        },
        ranong: {
            name: 'ระนอง', shortName: 'ระนอง',
            location: 'อำเภอเมืองระนอง จังหวัดระนอง', region: 'ทะเลอันดามัน',
            lat: 9.97, lon: 98.67, Z0: 2.20,
            c: {
                M2: { H: 0.870, g: 112 }, S2: { H: 0.420, g: 140 },
                N2: { H: 0.175, g: 90 }, K2: { H: 0.116, g: 140 },
                K1: { H: 0.680, g: 88 }, O1: { H: 0.505, g: 78 },
                P1: { H: 0.211, g: 88 }, Q1: { H: 0.076, g: 73 }
            }
        },
        krabi: {
            name: 'กระบี่', shortName: 'กระบี่',
            location: 'อำเภอเมืองกระบี่ จังหวัดกระบี่', region: 'ทะเลอันดามัน',
            lat: 8.08, lon: 98.91, Z0: 1.65,
            c: {
                M2: { H: 0.580, g: 118 }, S2: { H: 0.300, g: 148 },
                N2: { H: 0.122, g: 95 }, K2: { H: 0.083, g: 148 },
                K1: { H: 0.650, g: 91 }, O1: { H: 0.482, g: 81 },
                P1: { H: 0.201, g: 91 }, Q1: { H: 0.073, g: 76 }
            }
        },
        trang: {
            name: 'ตรัง', shortName: 'ตรัง',
            location: 'อำเภอเมืองตรัง จังหวัดตรัง', region: 'ทะเลอันดามัน',
            lat: 7.56, lon: 99.62, Z0: 1.55,
            c: {
                M2: { H: 0.550, g: 119 }, S2: { H: 0.285, g: 150 },
                N2: { H: 0.116, g: 96 }, K2: { H: 0.079, g: 150 },
                K1: { H: 0.638, g: 92 }, O1: { H: 0.473, g: 82 },
                P1: { H: 0.197, g: 92 }, Q1: { H: 0.071, g: 77 }
            }
        },
        satun: {
            name: 'สตูล', shortName: 'สตูล',
            location: 'อำเภอเมืองสตูล จังหวัดสตูล', region: 'ทะเลอันดามัน',
            lat: 6.63, lon: 99.69, Z0: 1.45,
            c: {
                M2: { H: 0.520, g: 122 }, S2: { H: 0.270, g: 152 },
                N2: { H: 0.110, g: 99 }, K2: { H: 0.075, g: 152 },
                K1: { H: 0.625, g: 93 }, O1: { H: 0.464, g: 83 },
                P1: { H: 0.193, g: 93 }, Q1: { H: 0.069, g: 78 }
            }
        }
    };

    function calcTideAt(station, date) {
        const tHours = (date.getTime() - J2000_MS) / 3600000;
        let h = station.Z0;
        for (const [name, { H, g }] of Object.entries(station.c)) {
            if (!SPEEDS[name]) continue;
            const angle = (V0[name] + SPEEDS[name] * tHours - g) * Math.PI / 180;
            h += H * Math.cos(angle);
        }
        return h;
    }

    function generateTideSeries(station, startDate, hours, stepMinutes = 10) {
        const points = [];
        const steps = Math.ceil((hours * 60) / stepMinutes);
        for (let i = 0; i <= steps; i++) {
            const d = new Date(startDate.getTime() + i * stepMinutes * 60000);
            points.push({ time: d, height: calcTideAt(station, d) });
        }
        return points;
    }

    function refinePeak(series, idx, type) {
        const p0 = series[idx - 1];
        const p1 = series[idx];
        const p2 = series[idx + 1];
        const denom = p0.height - 2 * p1.height + p2.height;
        if (Math.abs(denom) < 1e-9) {
            return { time: p1.time, height: p1.height, type: type };
        }
        const delta = 0.5 * (p0.height - p2.height) / denom;
        const clamped = Math.max(-0.5, Math.min(0.5, delta));
        const stepMs = p2.time.getTime() - p1.time.getTime();
        const refinedTime = new Date(p1.time.getTime() + clamped * stepMs);
        const refinedHeight = p1.height - 0.25 * (p0.height - p2.height) * clamped;
        return { time: refinedTime, height: refinedHeight, type: type };
    }

    function findTideEvents(series, refine = true) {
        const events = [];
        for (let i = 1; i < series.length - 1; i++) {
            const prev = series[i - 1].height;
            const curr = series[i].height;
            const next = series[i + 1].height;
            if (curr > prev && curr > next) {
                events.push(refine ? refinePeak(series, i, 'high') : {
                    time: series[i].time, height: curr, type: 'high'
                });
            } else if (curr < prev && curr < next) {
                events.push(refine ? refinePeak(series, i, 'low') : {
                    time: series[i].time, height: curr, type: 'low'
                });
            }
        }
        return events;
    }

    function getHighLevel(h, threshold) {
        if (h >= threshold + 0.4) return 'danger';
        if (h >= threshold + 0.2) return 'warning';
        if (h >= threshold) return 'watch';
        return null;
    }

    function getLowLevel(h, threshold) {
        if (h <= threshold - 0.4) return 'low-danger';
        if (h <= threshold - 0.2) return 'low-warning';
        if (h <= threshold) return 'low-watch';
        return null;
    }

    /**
     * Find the next tide event that triggers an alert.
     * Uses actual high/low tide peaks — not sampled heights between peaks.
     */
    function findNextAlert(station, options) {
        const opts = options || {};
        const now = opts.now || new Date();
        const hoursAhead = opts.hoursAhead || 48;
        const highThreshold = opts.highThreshold != null ? opts.highThreshold : 3.0;
        const lowThreshold = opts.lowThreshold != null ? opts.lowThreshold : 0.5;
        const alertHigh = opts.alertHigh !== false;
        const alertLow = opts.alertLow !== false;
        const bannerHours = opts.bannerHours || 24;

        const series = generateTideSeries(station, now, hoursAhead, 10);
        const events = findTideEvents(series, true).filter(function (e) { return e.time > now; });

        let highAlert = null;
        let lowAlert = null;

        if (alertHigh) {
            for (let i = 0; i < events.length; i++) {
                const ev = events[i];
                if (ev.type !== 'high') continue;
                const level = getHighLevel(ev.height, highThreshold);
                if (level) {
                    highAlert = Object.assign({}, ev, { level: level, kind: 'high' });
                    break;
                }
            }
        }

        if (alertLow) {
            for (let j = 0; j < events.length; j++) {
                const ev = events[j];
                if (ev.type !== 'low') continue;
                const level = getLowLevel(ev.height, lowThreshold);
                if (level) {
                    lowAlert = Object.assign({}, ev, { level: level, kind: 'low' });
                    break;
                }
            }
        }

        if (!highAlert && !lowAlert) return null;

        let chosen = null;
        if (highAlert && lowAlert) {
            chosen = highAlert.time <= lowAlert.time ? highAlert : lowAlert;
            if (highAlert.time.getTime() === lowAlert.time.getTime()) chosen = highAlert;
        } else {
            chosen = highAlert || lowAlert;
        }

        const msUntil = chosen.time.getTime() - now.getTime();
        chosen.hoursUntil = msUntil / 3600000;
        chosen.withinBannerWindow = msUntil <= bannerHours * 3600000;
        return chosen;
    }

    /**
     * Return all upcoming tide events that exceed alert thresholds (sorted by time).
     */
    function findUpcomingAlerts(station, options) {
        const opts = options || {};
        const now = opts.now || new Date();
        const hoursAhead = opts.hoursAhead || 48;
        const highThreshold = opts.highThreshold != null ? opts.highThreshold : 3.0;
        const lowThreshold = opts.lowThreshold != null ? opts.lowThreshold : 0.5;
        const alertHigh = opts.alertHigh !== false;
        const alertLow = opts.alertLow !== false;
        const limit = opts.limit || 8;

        const series = generateTideSeries(station, now, hoursAhead, 10);
        const events = findTideEvents(series, true).filter(function (e) { return e.time > now; });
        const alerts = [];

        for (let i = 0; i < events.length; i++) {
            const ev = events[i];
            if (ev.type === 'high' && alertHigh) {
                const level = getHighLevel(ev.height, highThreshold);
                if (level) {
                    alerts.push(Object.assign({}, ev, { level: level, kind: 'high' }));
                }
            } else if (ev.type === 'low' && alertLow) {
                const level = getLowLevel(ev.height, lowThreshold);
                if (level) {
                    alerts.push(Object.assign({}, ev, { level: level, kind: 'low' }));
                }
            }
        }

        alerts.sort(function (a, b) { return a.time - b.time; });
        return alerts.slice(0, limit);
    }

    function alertLevelToType(level) {
        if (!level) return 'info';
        if (level === 'danger' || level === 'low-danger') return 'error';
        if (level === 'warning' || level === 'low-warning') return 'warning';
        return 'info';
    }

    function buildAlertTitle(alert) {
        if (alert.kind === 'high') {
            return {
                danger: '🚨 อันตราย — น้ำขึ้นสูงสุด',
                warning: '🔶 คำเตือน — น้ำขึ้นสูงสุด',
                watch: '⚠️ เฝ้าระวัง — น้ำขึ้นสูงสุด'
            }[alert.level] || '⚠️ แจ้งเตือนน้ำขึ้น';
        }
        const lv = (alert.level || '').replace('low-', '');
        return {
            danger: '🟠 อันตราย — น้ำลงต่ำสุด',
            warning: '🟡 คำเตือน — น้ำลงต่ำสุด',
            watch: '🟢 เฝ้าระวัง — น้ำลงต่ำสุด'
        }[lv] || '🟢 แจ้งเตือนน้ำลง';
    }

    function formatTime(date) {
        const pad = function (n) { return String(n).padStart(2, '0'); };
        return pad(date.getHours()) + ':' + pad(date.getMinutes()) + ' น.';
    }

    function getStation(key) {
        return STATIONS[key] || STATIONS[PRIMARY_STATION_KEY];
    }

    return {
        SPEEDS: SPEEDS,
        V0: V0,
        J2000_MS: J2000_MS,
        PRIMARY_STATION_KEY: PRIMARY_STATION_KEY,
        STATIONS: STATIONS,
        calcTideAt: calcTideAt,
        generateTideSeries: generateTideSeries,
        findTideEvents: findTideEvents,
        findNextAlert: findNextAlert,
        findUpcomingAlerts: findUpcomingAlerts,
        alertLevelToType: alertLevelToType,
        buildAlertTitle: buildAlertTitle,
        getHighLevel: getHighLevel,
        getLowLevel: getLowLevel,
        formatTime: formatTime,
        getStation: getStation
    };
})();
