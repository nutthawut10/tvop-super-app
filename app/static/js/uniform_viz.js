(function () {
    var node = document.getElementById('ufVizData');
    if (!node || typeof Chart === 'undefined') return;
    var DATA = JSON.parse(node.textContent);
    if (window.ChartDataLabels) {
        Chart.register(window.ChartDataLabels);
        Chart.defaults.plugins.datalabels.display = false;
    }
    Chart.register({
        id: 'ufHole',
        afterDraw: function (chart) {
            var plugin = chart.options.plugins && chart.options.plugins.ufHole;
            var lines = plugin && plugin.lines;
            if (!lines || !lines.length || chart.config.type !== 'doughnut') return;
            var meta = chart.getDatasetMeta(0);
            var arc = meta.data && meta.data[0];
            if (!arc) return;
            var ctx = chart.ctx;
            var maxW = Math.max(40, (arc.innerRadius || 40) * 1.65);
            ctx.save();
            ctx.textAlign = 'center';
            ctx.textBaseline = 'middle';
            ctx.fillStyle = ink();
            var prepared = lines.map(function (line, index) {
                var size = index === lines.length - 1 ? 22 : 13;
                var text = String(line);
                ctx.font = '800 ' + size + 'px ' + Chart.defaults.font.family;
                while (size > 11 && ctx.measureText(text).width > maxW) {
                    size -= 1;
                    ctx.font = '800 ' + size + 'px ' + Chart.defaults.font.family;
                }
                return { text: text, size: size };
            });
            var gap = 2;
            var totalH = prepared.reduce(function (height, line) { return height + line.size; }, 0) + gap * (prepared.length - 1);
            var y = arc.y - totalH / 2;
            prepared.forEach(function (line) {
                ctx.font = '800 ' + line.size + 'px ' + Chart.defaults.font.family;
                ctx.fillText(line.text, arc.x, y + line.size / 2);
                y += line.size + gap;
            });
            ctx.restore();
        }
    });
    Chart.defaults.font.family = getComputedStyle(document.body).fontFamily || 'Prompt, sans-serif';

    var COLORS = ['#1e3a5f', '#c4a35a', '#0f766e', '#b45309', '#7c3aed', '#be123c', '#0369a1', '#65a30d'];
    var charts = [];
    var dept = '';

    function ink() {
        return document.body.classList.contains('dark-mode') ? '#f5f0e8' : '#152238';
    }
    function muted() {
        return document.body.classList.contains('dark-mode') ? '#a8a29e' : '#78716c';
    }
    function gridColor() {
        return document.body.classList.contains('dark-mode') ? 'rgba(245,240,232,0.1)' : 'rgba(21,34,56,0.08)';
    }
    function fmt(n) {
        return Number(n || 0).toLocaleString('th-TH');
    }
    function money(n) {
        return '฿' + fmt(n);
    }
    function sum(list, pick) {
        return list.reduce(function (acc, row) { return acc + (pick ? pick(row) : 1); }, 0);
    }
    function numSum(list) {
        return (list || []).reduce(function (acc, n) { return acc + (Number(n) || 0); }, 0);
    }
    function tally(list, key, pick) {
        var map = {};
        list.forEach(function (row) {
            var name = key(row) || '—';
            map[name] = (map[name] || 0) + (pick ? pick(row) : 1);
        });
        return map;
    }
    function pairs(map) {
        return Object.keys(map).map(function (key) {
            return [key, map[key]];
        }).sort(function (a, b) {
            return b[1] - a[1] || String(a[0]).localeCompare(String(b[0]), 'th');
        });
    }
    function byDept(list) {
        if (!dept) return list;
        return list.filter(function (row) { return row.dept === dept; });
    }
    function splitPolo(label) {
        var raw = String(label || '');
        if (raw.indexOf('หญิง') === 0) return { gender: 'หญิง', size: raw.replace(/^หญิง\s*/, '') };
        if (raw.indexOf('ชาย') === 0) return { gender: 'ชาย', size: raw.replace(/^ชาย\s*/, '') };
        return { gender: '', size: raw };
    }
    function sizeMap(rows, gender) {
        var map = {};
        rows.forEach(function (row) {
            var parts = splitPolo(row.size);
            if (gender && parts.gender !== gender) return;
            map[parts.size] = (map[parts.size] || 0) + row.qty;
        });
        return map;
    }
    function mapSum(rows, field) {
        var map = {};
        rows.forEach(function (row) {
            var bucket = row[field] || {};
            Object.keys(bucket).forEach(function (key) {
                map[key] = (map[key] || 0) + bucket[key];
            });
        });
        return map;
    }
    function values(labels, map) {
        return labels.map(function (label) { return map[label] || 0; });
    }
    function topName(list) {
        if (!list.length || !list[0][1]) return '—';
        return list[0][0] + ' (' + fmt(list[0][1]) + ')';
    }
    function uniqueCount(list, type) {
        var seen = {};
        list.forEach(function (row) {
            if (type && row.type !== type) return;
            if (!row.qty) return;
            seen[row.who || (row.dept + '|' + row.type)] = 1;
        });
        return Object.keys(seen).length;
    }

    function barCard(title, labels, datasets, extra) {
        extra = extra || {};
        var has = datasets.some(function (set) {
            return set.data.some(function (n) { return n; });
        });
        return {
            title: title,
            note: extra.note || '',
            wide: !!extra.wide,
            type: has ? 'bar' : 'empty',
            horizontal: !!extra.horizontal,
            money: !!extra.money,
            labels: labels,
            labelText: extra.labelText || null,
            datasets: datasets,
            table: extra.table || null
        };
    }

    function deptCard(title, pairList, extra) {
        extra = extra || {};
        var all = pairList.filter(function (pair) { return pair[1]; });
        var shown = all.slice(0, 12);
        var card = barCard(title, shown.map(function (pair) { return pair[0]; }), [{
            label: extra.label || 'จำนวน',
            data: shown.map(function (pair) { return pair[1]; }),
            color: extra.color || COLORS[0]
        }], {
            horizontal: true,
            money: extra.money,
            note: all.length > 12 ? 'กราฟแสดง 12 อันดับแรก ตารางครบทุกแผนก' : '',
            labelText: extra.labelText || null,
            wide: shown.length > 6
        });
        if (all.length) {
            card.table = {
                head: ['แผนก', extra.label || 'จำนวน'],
                rows: all.map(function (pair) {
                    return [pair[0], extra.money ? money(pair[1]) : fmt(pair[1])];
                })
            };
        }
        return card;
    }

    function onColor(hex) {
        var raw = String(hex || '#1e3a5f').replace('#', '');
        if (raw.length !== 6) return '#ffffff';
        var r = parseInt(raw.slice(0, 2), 16);
        var g = parseInt(raw.slice(2, 4), 16);
        var b = parseInt(raw.slice(4, 6), 16);
        return (0.299 * r + 0.587 * g + 0.114 * b) > 165 ? '#152238' : '#ffffff';
    }

    function doughnutCard(title, labels, data, extra) {
        extra = extra || {};
        var keptLabels = [];
        var keptData = [];
        labels.forEach(function (label, index) {
            if (!data[index]) return;
            keptLabels.push(label);
            keptData.push(data[index]);
        });
        var total = numSum(keptData);
        var max = keptData.length ? Math.max.apply(null, keptData) : 0;
        var top = keptLabels[keptData.indexOf(max)] || '';
        var center = !keptData.length ? [] : (keptData.length === 1 || max / total >= 0.85)
            ? [top, (extra.money ? money(max) : fmt(max))]
            : ['รวม', (extra.money ? money(total) : fmt(total))];
        return {
            title: title,
            note: extra.note || '',
            type: keptData.length ? 'doughnut' : 'empty',
            money: !!extra.money,
            labels: keptLabels,
            center: center,
            datasets: [{ label: title, data: keptData, color: null }]
        };
    }

    function emptyCard(title) {
        return { title: title, type: 'empty', note: 'ยังไม่มีรายการในช่วงที่เลือก' };
    }

    function axisCeiling(peak) {
        var max = Number(peak) || 0;
        if (max <= 0) return 1;
        var padded = max + Math.max(1, Math.ceil(max * 0.25));
        var step = padded <= 8 ? 1 : (padded <= 20 ? 2 : (padded <= 50 ? 5 : 10));
        return Math.ceil(padded / step) * step;
    }

    function shareAxis(cards) {
        var peak = 0;
        cards.forEach(function (card) {
            if (!card || card.type !== 'bar') return;
            (card.datasets || []).forEach(function (set) {
                (set.data || []).forEach(function (n) { if (n > peak) peak = n; });
            });
        });
        var ceiling = axisCeiling(peak);
        cards.forEach(function (card) {
            if (card && card.type === 'bar') card.axisMax = ceiling;
        });
        return cards;
    }

    function view() {
        return {
            polo: byDept(DATA.polo),
            pants: byDept(DATA.pants),
            hemming: byDept(DATA.hemming),
            sets: byDept(DATA.sets),
            employees: byDept(DATA.employees),
            missing: byDept(DATA.missing),
            people: byDept(DATA.people),
            orders: byDept(DATA.orders),
            female_pants: byDept(DATA.female_pants || []),
            overview_lines: byDept(DATA.overview_lines || [])
        };
    }

    var RENDER = {
        'สรุป Overview': function (v) {
            var lines = v.overview_lines || [];
            var kinds = ['เสื้อ', 'กางเกง', 'ชุด'];
            var kindMap = {};
            var products = {};
            lines.forEach(function (row) {
                var kind = kindMap[row.kind] || (kindMap[row.kind] = { pieces: 0, shirts: 0, pants: 0 });
                kind.pieces += row.qty;
                kind.shirts += row.shirts;
                kind.pants += row.pants;
                var name = row.product || '—';
                var bucket = products[name] || (products[name] = { kind: row.kind, pieces: 0, shirts: 0, pants: 0 });
                bucket.pieces += row.qty;
                bucket.shirts += row.shirts;
                bucket.pants += row.pants;
            });
            var ranked = Object.keys(products).map(function (name) {
                return [name, products[name]];
            }).sort(function (a, b) { return b[1].pieces - a[1].pieces; });
            var shown = ranked.slice(0, 10);
            var shirtSum = sum(lines, function (row) { return row.shirts; });
            var pantSum = sum(lines, function (row) { return row.pants; });
            var orderShirts = sum(v.orders, function (row) { return row.shirts; });
            var orderPants = sum(v.orders, function (row) { return row.pants; });
            var ok = shirtSum === orderShirts && pantSum === orderPants;
            var kindCard = barCard('จำนวนตามประเภท', kinds, [
                { label: 'ชิ้นที่สั่ง', data: kinds.map(function (key) { return (kindMap[key] || {}).pieces || 0; }), color: '#1e3a5f' },
                { label: 'รวมเสื้อ', data: kinds.map(function (key) { return (kindMap[key] || {}).shirts || 0; }), color: '#0f766e' },
                { label: 'รวมกางเกง', data: kinds.map(function (key) { return (kindMap[key] || {}).pants || 0; }), color: '#b45309' }
            ], { wide: true, note: 'ชุดถูกแตกเป็นเสื้อและกางเกงแล้ว' });
            var productCard = barCard('สินค้าที่สั่งมากสุด', shown.map(function (pair) { return pair[0]; }), [
                { label: 'เสื้อ', data: shown.map(function (pair) { return pair[1].shirts; }), color: '#0f766e' },
                { label: 'กางเกง', data: shown.map(function (pair) { return pair[1].pants; }), color: '#b45309' }
            ], {
                horizontal: true,
                wide: true,
                note: ranked.length > 10 ? 'กราฟแสดง 10 รายการแรก ตารางครบทุกรายการ' : 'เสื้อและกางเกงหลังแตกชุด'
            });
            if (ranked.length) {
                productCard.table = {
                    head: ['สินค้า', 'ประเภท', 'ชิ้น', 'เสื้อ', 'กางเกง'],
                    rows: ranked.map(function (pair) {
                        return [pair[0], pair[1].kind, fmt(pair[1].pieces), fmt(pair[1].shirts), fmt(pair[1].pants)];
                    })
                };
            }
            return {
                insight: 'รวมเสื้อ ' + fmt(shirtSum) + ' ตัว · รวมกางเกง ' + fmt(pantSum) + ' ตัว'
                    + (ok ? ' · ยอดตรงกับคำขอ' : ' · ยอดไม่ตรงกับคำขอ'),
                cards: lines.length ? [kindCard, productCard] : [emptyCard('สรุป Overview')]
            };
        },
        'โปโล ForPrint': function (v) {
            var women = sizeMap(v.polo, 'หญิง');
            var men = sizeMap(v.polo, 'ชาย');
            var labels = DATA.sizes.polo_w;
            var gender = tally(v.polo, function (row) { return splitPolo(row.size).gender || row.gender; }, function (row) { return row.qty; });
            var depts = pairs(tally(v.polo, function (row) { return row.dept; }, function (row) { return row.qty; }));
            var qty = sum(v.polo, function (row) { return row.qty; });
            return {
                insight: v.polo.length
                    ? ('มี ' + fmt(v.polo.length) + ' รายการ รวม ' + fmt(qty) + ' ตัว ไซซ์ที่สั่งมากสุดคือ ' + topName(pairs(tally(v.polo, function (row) { return row.size; }, function (row) { return row.qty; }))))
                    : 'ยังไม่มีรายการเสื้อโปโลสำหรับพิมพ์',
                cards: [
                    barCard('จำนวนตามไซซ์', labels, [
                        { label: 'หญิง', data: values(labels, women), color: '#7c3aed' },
                        { label: 'ชาย', data: values(labels, men), color: '#1e3a5f' }
                    ], { wide: true, note: 'ตัวเลขบนแท่งคือจำนวนตัว' }),
                    doughnutCard('สัดส่วนเพศ', Object.keys(gender), Object.keys(gender).map(function (key) { return gender[key]; })),
                    deptCard('แผนกที่สั่งโปโลมากสุด', depts, { label: 'ตัว' })
                ]
            };
        },
        'โปโล ลงชื่อ': function (v) {
            var sizes = pairs(tally(v.polo, function (row) { return row.size; }, function (row) { return row.qty; }));
            var lines = pairs(tally(v.polo, function (row) { return row.dept; }));
            var qty = sum(v.polo, function (row) { return row.qty; });
            return {
                insight: v.polo.length
                    ? ('รอลงชื่อรับ ' + fmt(v.polo.length) + ' รายการ รวม ' + fmt(qty) + ' ตัว')
                    : 'ยังไม่มีรายการให้ลงชื่อรับ',
                cards: [
                    barCard('ขนาดที่ต้องลงชื่อ', sizes.map(function (pair) { return pair[0]; }), [{
                        label: 'ตัว', data: sizes.map(function (pair) { return pair[1]; }), color: '#0f766e'
                    }], { horizontal: sizes.length > 8, wide: true }),
                    deptCard('จำนวนบรรทัดลงชื่อตามแผนก', lines, { label: 'รายการ', color: '#0369a1' })
                ]
            };
        },
        'เสื้อโปโล': function (v) {
            var women = mapSum(v.people, 'w');
            var men = mapSum(v.people, 'm');
            var labels = DATA.sizes.polo_w;
            var wQty = numSum(values(labels, women));
            var mQty = numSum(values(DATA.sizes.polo_m, men));
            return {
                insight: (wQty + mQty)
                    ? ('ตารางรายคนรวมเสื้อโปโลหญิง ' + fmt(wQty) + ' ตัว และชาย ' + fmt(mQty) + ' ตัว')
                    : 'ยังไม่มียอดในตารางเสื้อโปโล',
                cards: shareAxis([
                    barCard('เสื้อโปโลหญิง แยกไซซ์', labels, [{
                        label: 'หญิง', data: values(labels, women), color: '#7c3aed'
                    }], { note: 'สเกลเดียวกับกราฟชาย' }),
                    barCard('เสื้อโปโลชาย แยกไซซ์', labels, [{
                        label: 'ชาย', data: values(labels, men), color: '#1e3a5f'
                    }], { note: 'สเกลเดียวกับกราฟหญิง' })
                ])
            };
        },
        'กางเกงชาย ForPrint': function (v) {
            var types = DATA.sizes.pant_types;
            var qtyMap = tally(v.pants, function (row) { return row.type; }, function (row) { return row.qty; });
            var hem = sum(v.pants.filter(function (row) { return row.hemming; }), function (row) { return row.qty; });
            var plain = sum(v.pants, function (row) { return row.qty; }) - hem;
            return {
                insight: v.pants.length
                    ? ('พิมพ์กางเกงชาย ' + fmt(sum(v.pants, function (row) { return row.qty; })) + ' ตัว จาก ' + fmt(v.pants.length) + ' รายการ ประเภทมากสุดคือ ' + topName(pairs(qtyMap)))
                    : 'ยังไม่มีกางเกงสำนักงานชายสำหรับพิมพ์',
                cards: [
                    doughnutCard('ประเภทกางเกง', types, types.map(function (type) { return qtyMap[type] || 0; })),
                    doughnutCard('ตัดขา', ['ตัดขา', 'ไม่ตัดขา'], [hem, plain])
                ]
            };
        },
        'เกงเกงชาย': function (v) {
            var types = DATA.sizes.pant_types;
            var people = types.map(function (type) { return uniqueCount(v.pants, type); });
            var qtyMap = tally(v.pants, function (row) { return row.type; }, function (row) { return row.qty; });
            return {
                insight: v.pants.length
                    ? ('ชีตรายคนมีผู้สั่งกางเกงชาย ' + fmt(uniqueCount(v.pants)) + ' คน')
                    : 'ยังไม่มีแถวกางเกงชายรายคน',
                cards: [
                    barCard('จำนวนคนตามประเภท', types, [{
                        label: 'คน', data: people, color: '#b45309'
                    }], { note: 'หนึ่งคนนับครั้งเดียวต่อประเภท' }),
                    barCard('จำนวนตัวตามประเภท', types, [{
                        label: 'ตัว', data: types.map(function (type) { return qtyMap[type] || 0; }), color: '#1e3a5f'
                    }])
                ]
            };
        },
        'EmployeeActive': function (v) {
            var yes = v.employees.filter(function (row) { return row.check === 'Yes'; }).length;
            var no = v.employees.length - yes;
            var gender = tally(v.employees, function (row) { return row.gender || 'ไม่ระบุ'; });
            var by = {};
            v.employees.forEach(function (row) {
                var name = row.dept || '—';
                by[name] = by[name] || { yes: 0, all: 0 };
                by[name].all += 1;
                if (row.check === 'Yes') by[name].yes += 1;
            });
            var ranked = Object.keys(by).map(function (name) {
                return [name, by[name].all ? Math.round(by[name].yes * 100 / by[name].all) : 0, by[name]];
            }).sort(function (a, b) { return b[2].yes - a[2].yes || b[2].all - a[2].all; });
            var shown = ranked.filter(function (row) { return row[2].yes; }).slice(0, 12);
            var card = barCard('แผนกที่เลือกไซซ์แล้ว', shown.map(function (row) { return row[0]; }), [{
                label: 'คน', data: shown.map(function (row) { return row[2].yes; }), color: '#0f766e'
            }], {
                horizontal: true,
                wide: true,
                labelText: shown.map(function (row) { return row[2].yes + '/' + row[2].all; }),
                note: 'ป้ายบนแท่งคือ คนที่เลือก / คนทั้งหมดในแผนก แผนกที่ยังไม่มีคนเลือกอยู่ในตาราง'
            });
            card.table = {
                head: ['แผนก', 'เลือกแล้ว', 'ทั้งหมด', '%'],
                rows: ranked.map(function (row) {
                    return [row[0], fmt(row[2].yes), fmt(row[2].all), row[1] + '%'];
                })
            };
            var rate = v.employees.length ? Math.round(yes * 100 / v.employees.length) : 0;
            var named = Object.keys(gender).some(function (key) { return key !== 'ไม่ระบุ' && gender[key]; });
            return {
                insight: 'พนักงานในชีต ' + fmt(v.employees.length) + ' คน เลือกไซซ์แล้ว ' + fmt(yes) + ' คน (' + rate + '%)'
                    + (named ? '' : ' ชื่อในชีตไม่มีคำนำหน้า จึงยังแยกเพศไม่ได้'),
                cards: [
                    doughnutCard('สถานะ Check', ['เลือกแล้ว', 'ยังไม่เลือก'], [yes, no]),
                    doughnutCard('เพศจากคำนำหน้า', Object.keys(gender), Object.keys(gender).map(function (key) { return gender[key]; })),
                    card
                ]
            };
        },
        'ขนาดชุดที่เลือก': function (v) {
            var poloW = numSum(values(DATA.sizes.polo_w, mapSum(v.people, 'w')));
            var poloM = numSum(values(DATA.sizes.polo_m, mapSum(v.people, 'm')));
            var p1 = numSum(values(DATA.sizes.female, mapSum(v.people, 'p1')));
            var p2 = numSum(values(DATA.sizes.female, mapSum(v.people, 'p2')));
            var malePants = sum(v.pants, function (row) { return row.qty; });
            var labels = ['โปโลหญิง', 'โปโลชาย', 'กางเกงหญิง 1 เม็ด', 'กางเกงหญิง 2 เม็ด', 'กางเกงชาย'];
            var data = [poloW, poloM, p1, p2, malePants];
            return {
                insight: 'ชิ้นงานในตารางไซซ์รวม ' + fmt(numSum(data)) + ' ชิ้น จาก ' + fmt(v.people.length) + ' คนที่เลือกแล้ว',
                cards: [
                    doughnutCard('สัดส่วนชิ้นงาน', labels, data),
                    barCard('จำนวนชิ้นงาน', labels, [{ label: 'ชิ้น', data: data, color: '#1e3a5f' }], { wide: true })
                ]
            };
        },
        'คนยังไม่เลือก Size': function (v) {
            var depts = pairs(tally(v.missing, function (row) { return row.dept; }));
            return {
                insight: v.missing.length
                    ? ('ยังไม่เลือก ' + fmt(v.missing.length) + ' คน แผนกที่ค้างมากสุดคือ ' + topName(depts))
                    : 'ทุกคนในตัวกรองนี้เลือกไซซ์แล้ว',
                cards: [deptCard('คนที่ยังไม่เลือก แยกแผนก', depts, { label: 'คน', color: '#be123c' })]
            };
        },
        'ขนาดชุดที่เลือก (ส่งร้าน)': function (v) {
            var names = {};
            function touch(name) { names[name] = names[name] || { poloW: 0, poloM: 0, p1: 0, p2: 0, pants: 0 }; }
            v.people.forEach(function (row) {
                touch(row.dept);
                names[row.dept].poloW += numSum(values(DATA.sizes.polo_w, row.w));
                names[row.dept].poloM += numSum(values(DATA.sizes.polo_m, row.m));
                names[row.dept].p1 += numSum(values(DATA.sizes.female, row.p1));
                names[row.dept].p2 += numSum(values(DATA.sizes.female, row.p2));
            });
            v.pants.forEach(function (row) {
                touch(row.dept);
                names[row.dept].pants += row.qty;
            });
            var ranked = Object.keys(names).map(function (name) {
                var item = names[name];
                item.total = item.poloW + item.poloM + item.p1 + item.p2 + item.pants;
                return [name, item];
            }).filter(function (pair) { return pair[1].total; }).sort(function (a, b) { return b[1].total - a[1].total; });
            var shown = ranked.slice(0, 10);
            var fields = [
                ['โปโลหญิง', 'poloW', '#7c3aed'],
                ['โปโลชาย', 'poloM', '#1e3a5f'],
                ['กางเกงหญิง 1 เม็ด', 'p1', '#0f766e'],
                ['กางเกงหญิง 2 เม็ด', 'p2', '#65a30d'],
                ['กางเกงชาย', 'pants', '#b45309']
            ];
            var card = barCard('ชิ้นงานตามแผนก', shown.map(function (pair) { return pair[0]; }), fields.map(function (field) {
                return {
                    label: field[0],
                    data: shown.map(function (pair) { return pair[1][field[1]]; }),
                    color: field[2]
                };
            }), {
                horizontal: true,
                wide: true,
                note: ranked.length > 10 ? 'กราฟแสดง 10 แผนกที่ชิ้นงานมากสุด' : 'แยกตามคอลัมน์ของชีตส่งร้าน'
            });
            card.table = {
                head: ['แผนก'].concat(fields.map(function (field) { return field[0]; }), ['รวม']),
                rows: ranked.map(function (pair) {
                    return [pair[0]].concat(fields.map(function (field) { return fmt(pair[1][field[1]]); }), [fmt(pair[1].total)]);
                })
            };
            return {
                insight: ranked.length
                    ? ('ส่งร้านครอบคลุม ' + fmt(ranked.length) + ' แผนก ชิ้นงานมากสุดที่ ' + ranked[0][0] + ' (' + fmt(ranked[0][1].total) + ')')
                    : 'ยังไม่มีไซซ์ให้ส่งร้าน',
                cards: [card]
            };
        },
        'สรุปส่งร้าน': function (v) {
            var women = sizeMap(v.polo, 'หญิง');
            var men = sizeMap(v.polo, 'ชาย');
            var wQty = numSum(values(DATA.sizes.polo_w, women));
            var mQty = numSum(values(DATA.sizes.polo_m, men));
            return {
                insight: 'ยอดส่งร้านเสื้อโปโลหญิง ' + fmt(wQty) + ' ตัว ชาย ' + fmt(mQty) + ' ตัว รวม ' + fmt(wQty + mQty) + ' ตัว',
                cards: shareAxis([
                    barCard('POLO หญิง', DATA.sizes.polo_w, [{
                        label: 'ตัว', data: values(DATA.sizes.polo_w, women), color: '#7c3aed'
                    }], { note: 'สเกลเดียวกับ POLO ชาย' }),
                    barCard('POLO ชาย', DATA.sizes.polo_m, [{
                        label: 'ตัว', data: values(DATA.sizes.polo_m, men), color: '#1e3a5f'
                    }], { note: 'สเกลเดียวกับ POLO หญิง' })
                ])
            };
        },
        'สรุปกางเกงหญิง': function (v) {
            var rows = v.female_pants || [];
            var kinds = [];
            rows.forEach(function (row) {
                if (kinds.indexOf(row.kind) < 0) kinds.push(row.kind);
            });
            var sizes = (DATA.sizes.female_report || DATA.sizes.female || []).filter(function (size) {
                return rows.some(function (row) { return row.size === size && row.qty; });
            });
            var qty = sum(rows, function (row) { return row.qty; });
            return {
                insight: qty ? ('กางเกงผู้หญิงรวม ' + fmt(qty) + ' ตัว') : 'ยังไม่มียอดกางเกงผู้หญิง',
                cards: [barCard('จำนวนตามแบบและไซซ์', sizes, kinds.map(function (kind, index) {
                    var map = tally(rows.filter(function (row) { return row.kind === kind; }), function (row) { return row.size; }, function (row) { return row.qty; });
                    return { label: kind, data: values(sizes, map), color: COLORS[index % COLORS.length] };
                }), { wide: true, note: 'รวมไซซ์วัดตัว' })]
            };
        },
        'สรุปกางเกงสำนักงานชาย': function (v) {
            function block(title, types) {
                var used = DATA.sizes.waist.filter(function (waist) {
                    return v.pants.some(function (row) {
                        return types.indexOf(row.type) >= 0 && row.waist === waist && row.qty;
                    });
                });
                return barCard(title, used, types.map(function (type, index) {
                    var map = tally(v.pants.filter(function (row) { return row.type === type; }), function (row) { return row.waist; }, function (row) { return row.qty; });
                    return { label: type.replace('ชาย', ''), data: values(used, map), color: COLORS[index + 2] };
                }), { wide: true, note: 'แสดงเฉพาะเอวที่มียอดสั่ง' });
            }
            var known = ['ชายไม่จีบหนา', 'ชายไม่จีบบาง', 'ชายมีจีบบาง', 'ชายมีจีบหนา'];
            var extra = [];
            v.pants.forEach(function (row) {
                if (row.qty && known.indexOf(row.type) < 0 && extra.indexOf(row.type) < 0) extra.push(row.type);
            });
            var qty = sum(v.pants, function (row) { return row.qty; });
            var cards = shareAxis([
                block('ไม่จีบ · ผ้าหนา / ผ้าบาง', ['ชายไม่จีบหนา', 'ชายไม่จีบบาง']),
                block('มีจีบ · ผ้าบาง / ผ้าหนา', ['ชายมีจีบบาง', 'ชายมีจีบหนา'])
            ]);
            if (extra.length) cards.push(block('กางเกงโรงงาน', extra));
            return {
                insight: qty ? ('กางเกงชายรวม ' + fmt(qty) + ' ตัว รวมกางเกงโรงงานและมีจีบผ้าหนา') : 'ยังไม่มียอดเอวกางเกงชาย',
                cards: cards
            };
        },
        'จ่ายค่าตัดขากางเกงขาย': function (v) {
            var total = sum(v.hemming, function (row) { return row.total; });
            var pcs = sum(v.hemming, function (row) { return row.qty; });
            var depts = pairs(tally(v.hemming, function (row) { return row.dept; }, function (row) { return row.total; }));
            var types = DATA.sizes.pant_types;
            var qtyMap = tally(v.hemming, function (row) { return row.type; }, function (row) { return row.qty; });
            return {
                insight: pcs
                    ? ('เบิกค่าตัดขา ' + fmt(pcs) + ' ตัว เป็นเงิน ' + money(total) + ' (ตัวละ ฿' + fmt(DATA.fee) + ')')
                    : 'ยังไม่มีรายการเบิกค่าตัดขา',
                cards: [
                    deptCard('ยอดเบิกตามแผนก', depts, { label: 'บาท', money: true, color: '#9a3412' }),
                    barCard('จำนวนตัวที่ตัดขา', types, [{
                        label: 'ตัว', data: types.map(function (type) { return qtyMap[type] || 0; }), color: '#b45309'
                    }])
                ]
            };
        },
        'ชุดเซ็ต ForPrint': function (v) {
            var products = pairs(tally(v.sets, function (row) { return row.product; }, function (row) { return row.qty; }));
            var sizes = pairs(tally(v.sets, function (row) { return row.size; }, function (row) { return row.qty; }));
            var hem = sum(v.sets.filter(function (row) { return row.hemming; }), function (row) { return row.qty; });
            return {
                insight: v.sets.length
                    ? ('ชุดเซ็ต ' + fmt(sum(v.sets, function (row) { return row.qty; })) + ' ตัว ตัดขา ' + fmt(hem) + ' ตัว')
                    : 'ยังไม่มีชุดเซ็ตในรอบนี้',
                cards: [
                    barCard('ตามสินค้า', products.map(function (pair) { return pair[0]; }), [{
                        label: 'ตัว', data: products.map(function (pair) { return pair[1]; }), color: '#4338ca'
                    }], { horizontal: true }),
                    barCard('ตามขนาด', sizes.map(function (pair) { return pair[0]; }), [{
                        label: 'ตัว', data: sizes.map(function (pair) { return pair[1]; }), color: '#0369a1'
                    }], { horizontal: sizes.length > 8 })
                ]
            };
        },
        'คำขอชุด': function (v) {
            var statuses = pairs(tally(v.orders, function (row) { return row.status; }));
            var months = Object.keys(tally(v.orders, function (row) { return row.month || 'ไม่ระบุ'; })).sort();
            var monthMap = tally(v.orders, function (row) { return row.month || 'ไม่ระบุ'; });
            var shirts = sum(v.orders, function (row) { return row.shirts; });
            var pants = sum(v.orders, function (row) { return row.pants; });
            var hem = sum(v.orders, function (row) { return row.hemming; });
            return {
                insight: v.orders.length
                    ? ('คำขอ ' + fmt(v.orders.length) + ' ใบ เสื้อ ' + fmt(shirts) + ' ตัว กางเกง ' + fmt(pants) + ' ตัว ค่าตัดขาในคำขอ ' + money(hem))
                    : 'ยังไม่มีคำขอในช่วงที่เลือก',
                cards: [
                    doughnutCard('สถานะคำขอ', statuses.map(function (pair) { return pair[0]; }), statuses.map(function (pair) { return pair[1]; })),
                    barCard('เสื้อและกางเกงในคำขอ', ['เสื้อ', 'กางเกง'], [{
                        label: 'ตัว', data: [shirts, pants], color: '#1e3a5f'
                    }]),
                    barCard('คำขอรายเดือน', months, [{
                        label: 'ใบ', data: months.map(function (month) { return monthMap[month] || 0; }), color: '#c4a35a'
                    }], { wide: true })
                ]
            };
        }
    };

    function destroyCharts() {
        charts.forEach(function (chart) { chart.destroy(); });
        charts = [];
    }

    function axisLabel(scale, value) {
        var label = String(scale.getLabelForValue(value));
        if (label.length <= 14) return label;
        var cut = label.lastIndexOf(' ', 14);
        if (cut < 4) cut = 14;
        return [label.slice(0, cut), label.slice(cut).trim()];
    }

    function draw(canvas, spec) {
        var labelColor = ink();
        var options = {
            responsive: true,
            maintainAspectRatio: false,
            indexAxis: spec.horizontal ? 'y' : 'x',
            cutout: spec.type === 'doughnut' ? '66%' : undefined,
            layout: { padding: spec.type === 'doughnut' ? 6 : { top: 26, right: spec.horizontal ? 56 : 12, bottom: 4 } },
            plugins: {
                legend: { display: false },
                tooltip: { enabled: true },
                ufHole: { lines: spec.center || [] },
                datalabels: {
                    display: function (ctx) {
                        var value = ctx.dataset.data[ctx.dataIndex];
                        if (spec.type === 'doughnut') {
                            if (!value || spec.labels.length < 2) return false;
                            var total = numSum(ctx.dataset.data);
                            return total && value / total >= 0.08;
                        }
                        if (spec.labelText) return !!spec.labelText[ctx.dataIndex] && !!value;
                        return !!value;
                    },
                    clamp: true,
                    clip: false,
                    color: function (ctx) {
                        if (spec.type !== 'doughnut') return labelColor;
                        var bg = ctx.dataset.backgroundColor;
                        var color = Array.isArray(bg) ? bg[ctx.dataIndex] : bg;
                        return onColor(color);
                    },
                    font: { weight: 800, size: 12 },
                    anchor: spec.type === 'doughnut' ? 'center' : 'end',
                    align: spec.type === 'doughnut' ? 'center' : 'end',
                    offset: 4,
                    formatter: function (value, ctx) {
                        if (!value && !spec.labelText) return '';
                        if (spec.labelText) return spec.labelText[ctx.dataIndex];
                        return spec.money ? money(value) : fmt(value);
                    }
                }
            }
        };
        if (spec.type !== 'doughnut') {
            var categoryTicks = {
                color: muted(),
                font: { size: 11, weight: 600 },
                autoSkip: false,
                maxRotation: 0,
                minRotation: 0,
                callback: function (value) { return axisLabel(this, value); }
            };
            var valueTicks = { color: muted(), font: { size: 11 }, precision: 0 };
            var peak = 0;
            spec.datasets.forEach(function (set) {
                (set.data || []).forEach(function (n) { if (n > peak) peak = n; });
            });
            var ceiling = spec.axisMax || axisCeiling(peak);
            options.scales = {
                x: {
                    ticks: spec.horizontal ? valueTicks : categoryTicks,
                    grid: { display: spec.horizontal, color: gridColor() },
                    beginAtZero: true,
                    max: spec.horizontal ? ceiling : undefined,
                    grace: 0
                },
                y: {
                    ticks: spec.horizontal ? categoryTicks : valueTicks,
                    grid: { display: !spec.horizontal, color: gridColor() },
                    beginAtZero: true,
                    max: spec.horizontal ? undefined : ceiling,
                    grace: 0
                }
            };
        }
        var datasets = spec.datasets.map(function (set, index) {
            var color = set.color || COLORS[index % COLORS.length];
            if (spec.type === 'doughnut') {
                return {
                    label: set.label,
                    data: set.data,
                    backgroundColor: set.data.map(function (_, i) { return COLORS[i % COLORS.length]; }),
                    borderWidth: 0
                };
            }
            return {
                label: set.label,
                data: set.data,
                backgroundColor: color,
                borderRadius: 8,
                maxBarThickness: 28
            };
        });
        charts.push(new Chart(canvas, {
            type: spec.type === 'doughnut' ? 'doughnut' : 'bar',
            data: { labels: spec.labels, datasets: datasets },
            options: options
        }));
    }

    function cardHtml(spec) {
        var article = document.createElement('article');
        article.className = 'uf-viz-card' + (spec.wide ? ' is-wide' : '');
        var title = document.createElement('h3');
        title.textContent = spec.title;
        article.appendChild(title);
        var note = document.createElement('p');
        note.className = 'uf-viz-note';
        note.textContent = spec.note || '\u00a0';
        article.appendChild(note);
        if (spec.type === 'empty') {
            var empty = document.createElement('div');
            empty.className = 'uf-viz-empty';
            empty.textContent = 'ยังไม่มีข้อมูลให้วาดกราฟ';
            article.appendChild(empty);
        } else {
            var plot = document.createElement('div');
            plot.className = 'uf-viz-plot' + (spec.type === 'doughnut' ? ' is-ring' : '');
            if (spec.horizontal && spec.labels.length > 5) {
                plot.style.height = Math.min(560, 36 + spec.labels.length * 42) + 'px';
            }
            var canvas = document.createElement('canvas');
            plot.appendChild(canvas);
            article.appendChild(plot);
            draw(canvas, spec);
            var legendItems = [];
            if (spec.type === 'doughnut') {
                legendItems = spec.labels.map(function (label, index) {
                    return {
                        name: label,
                        color: COLORS[index % COLORS.length],
                        value: spec.money ? money(spec.datasets[0].data[index]) : fmt(spec.datasets[0].data[index])
                    };
                });
            } else if (spec.datasets.length > 1) {
                legendItems = spec.datasets.map(function (set, index) {
                    return { name: set.label, color: set.color || COLORS[index % COLORS.length], value: '' };
                });
            }
            if (legendItems.length) {
                var list = document.createElement('ul');
                list.className = 'uf-viz-legend';
                legendItems.forEach(function (item) {
                    var li = document.createElement('li');
                    var swatch = document.createElement('i');
                    swatch.style.background = item.color;
                    var name = document.createElement('span');
                    name.textContent = item.name;
                    li.appendChild(swatch);
                    li.appendChild(name);
                    if (item.value) {
                        var value = document.createElement('b');
                        value.textContent = item.value;
                        li.appendChild(value);
                    }
                    list.appendChild(li);
                });
                article.appendChild(list);
            }
        }
        if (spec.table && spec.table.rows.length) {
            var details = document.createElement('details');
            var summary = document.createElement('summary');
            summary.textContent = 'ดูตารางตัวเลขครบ (' + fmt(spec.table.rows.length) + ' แถว)';
            details.appendChild(summary);
            var table = document.createElement('table');
            table.className = 'uf-viz-table';
            var head = document.createElement('tr');
            spec.table.head.forEach(function (cell) {
                var th = document.createElement('th');
                th.textContent = cell;
                head.appendChild(th);
            });
            var thead = document.createElement('thead');
            thead.appendChild(head);
            table.appendChild(thead);
            var body = document.createElement('tbody');
            spec.table.rows.forEach(function (row) {
                var tr = document.createElement('tr');
                row.forEach(function (cell) {
                    var td = document.createElement('td');
                    td.textContent = cell;
                    tr.appendChild(td);
                });
                body.appendChild(tr);
            });
            table.appendChild(body);
            details.appendChild(table);
            article.appendChild(details);
        }
        return article;
    }

    function paintKpis(v) {
        var yes = v.employees.filter(function (row) { return row.check === 'Yes'; }).length;
        var items = [
            ['พนักงาน', v.employees.length],
            ['เลือกแล้ว', yes],
            ['ยังไม่เลือก', v.missing.length],
            ['คำขอ', v.orders.length],
            ['เสื้อโปโล', sum(v.polo, function (row) { return row.qty; })],
            ['กางเกงชาย', sum(v.pants, function (row) { return row.qty; })],
            ['กางเกงหญิง', sum(v.female_pants || [], function (row) { return row.qty; })],
            ['ชุดเซ็ต', sum(v.sets, function (row) { return row.qty; })],
            ['ค่าตัดขา', money(sum(v.hemming, function (row) { return row.total; }))]
        ];
        var host = document.getElementById('ufVizKpi');
        host.innerHTML = '';
        items.forEach(function (item) {
            var card = document.createElement('div');
            card.className = 'uf-kpi-card';
            var span = document.createElement('span');
            span.textContent = item[0];
            var strong = document.createElement('b');
            strong.textContent = typeof item[1] === 'number' ? fmt(item[1]) : item[1];
            card.appendChild(span);
            card.appendChild(strong);
            host.appendChild(card);
        });
        var head = document.getElementById('ufVizHead');
        head.innerHTML = '';
        [['เลือกแล้ว', yes], ['ยังไม่เลือก', v.missing.length], ['คำขอ', v.orders.length]].forEach(function (item) {
            var box = document.createElement('div');
            var strong = document.createElement('b');
            strong.textContent = fmt(item[1]);
            var span = document.createElement('span');
            span.textContent = item[0];
            box.appendChild(strong);
            box.appendChild(span);
            head.appendChild(box);
        });
    }

    function paint() {
        destroyCharts();
        var current = view();
        paintKpis(current);
        var host = document.getElementById('ufVizSheets');
        host.innerHTML = '';
        DATA.sheets.forEach(function (sheet, index) {
            var built = (RENDER[sheet.name] || function () {
                return { insight: sheet.hint, cards: [emptyCard(sheet.name)] };
            })(current);
            var section = document.createElement('section');
            section.className = 'uf-viz-sheet';
            section.id = 'ufVizSheet' + index;
            var head = document.createElement('div');
            head.className = 'uf-viz-sheet-head';
            var no = document.createElement('span');
            no.className = 'uf-viz-no';
            no.textContent = String(index + 1).padStart(2, '0');
            var copy = document.createElement('div');
            var title = document.createElement('h2');
            title.textContent = sheet.name;
            var hint = document.createElement('p');
            hint.className = 'uf-viz-hint';
            hint.textContent = sheet.hint;
            var insight = document.createElement('p');
            insight.className = 'uf-viz-insight';
            insight.textContent = built.insight;
            copy.appendChild(title);
            copy.appendChild(hint);
            head.appendChild(no);
            head.appendChild(copy);
            head.appendChild(insight);
            section.appendChild(head);
            var grid = document.createElement('div');
            grid.className = 'uf-viz-grid';
            (built.cards || []).forEach(function (card) {
                if (!card) return;
                if (card.type !== 'bar' && card.type !== 'doughnut') card = emptyCard(card.title || sheet.name);
                grid.appendChild(cardHtml(card));
            });
            section.appendChild(grid);
            host.appendChild(section);
        });
    }

    function fillDepts() {
        var names = {};
        ['polo', 'pants', 'hemming', 'sets', 'employees', 'missing', 'people', 'orders'].forEach(function (key) {
            (DATA[key] || []).forEach(function (row) {
                if (row.dept) names[row.dept] = 1;
            });
        });
        var select = document.getElementById('ufVizDept');
        Object.keys(names).sort(function (a, b) { return a.localeCompare(b, 'th'); }).forEach(function (name) {
            var option = document.createElement('option');
            option.value = name;
            option.textContent = name;
            select.appendChild(option);
        });
        select.addEventListener('change', function () {
            dept = select.value;
            paint();
        });
    }

    function fillJump() {
        var nav = document.getElementById('ufVizJump');
        DATA.sheets.forEach(function (sheet, index) {
            var link = document.createElement('a');
            link.href = '#ufVizSheet' + index;
            link.textContent = (index + 1) + '. ' + sheet.name;
            nav.appendChild(link);
        });
        if (!('IntersectionObserver' in window)) return;
        var links = Array.prototype.slice.call(nav.querySelectorAll('a'));
        var observer = new IntersectionObserver(function (entries) {
            entries.forEach(function (entry) {
                if (!entry.isIntersecting) return;
                links.forEach(function (link) {
                    link.classList.toggle('is-on', link.getAttribute('href') === '#' + entry.target.id);
                });
            });
        }, { rootMargin: '-20% 0px -60% 0px', threshold: 0.1 });
        window.setTimeout(function () {
            document.querySelectorAll('.uf-viz-sheet').forEach(function (section) { observer.observe(section); });
        }, 0);
    }

    fillDepts();
    fillJump();
    paint();
    new MutationObserver(function () { paint(); }).observe(document.body, { attributes: true, attributeFilter: ['class'] });
})();
