"""Precision tools the AI brain can invoke to fetch live user-scoped data."""

from datetime import datetime, timedelta

from sqlalchemy.orm import joinedload

from app.models import (
    OilPeriod, TransactionLog, Car, CarBooking, LMSCourse, LMSEnrollment,
    LMSCertificate, LMSLearningPath, LMSPathEnrollment, LMSUserBadge,
    KaizenSubmission, OilSalesOrder, OilProduct, OilSalesPeriod,
    QRCode, OilPickupRound, SpecialExemption,
    UniformCampaign, UniformOrder, UniformCartItem, UniformSizeProfile,
    SkillJD,
)
from app.ai_persona import (
    developer_context_block, is_developer_user,
)


# เครื่องมือที่ไม่ผูกกับ AIDataSource (เปิดเสมอ) — คู่มือ, ภาพรวม, ผู้พัฒนา, แอดมิน
ALWAYS_ON_TOOLS = ('app_guide', 'compare', 'developer', 'play', 'admin', 'jd')
DEFAULT_SOURCE_KEYS = (
    'oil', 'car', 'lms', 'kaizen', 'oil_sales', 'profile', 'app_guide',
    'skill', 'uniform', 'tide', 'jd',
)


def run_tools(user, intents, question=''):
    """Execute relevant tools and return (context_blocks, citations, tool_trace)."""
    enabled = _enabled_map()
    blocks, cites, trace = [], [], []

    runners = {
        'oil': tool_oil_deep,
        'car': tool_car_deep,
        'lms': tool_lms_deep,
        'kaizen': tool_kaizen_deep,
        'oil_sales': tool_oil_sales_deep,
        'skill': tool_skill_deep,
        'jd': None,
        'uniform': tool_uniform_deep,
        'tide': tool_tide,
        'profile': tool_profile,
        'app_guide': tool_app_guide,
        'compare': tool_quick_overview,
        'admin': tool_admin_guide,
        'developer': lambda u: tool_developer(u, question),
        'play': lambda u: tool_play(u, question),
    }

    # ใส่โปรไฟล์เฉพาะเมื่อถามถึงตัวเองชัดเจน — คำว่า "สถานะ" อย่างเดียวไม่พอ (กันปนแอป)
    q = (question or '').lower()
    personal = any(w in q for w in ('ของฉัน', 'ของผม', 'ของดิฉัน', 'ฉันเอง', 'ตัวเอง', 'my '))

    ordered = list(dict.fromkeys(intents))  # unique, keep order
    if personal and 'profile' not in ordered and len(ordered) <= 2 and 'play' not in ordered:
        ordered = ['profile'] + ordered

    domain = [k for k in ordered if k in HELP_APP_IDS]
    wants_steps = _question_wants_steps(q)
    # ถามวิธีใช้แอปที่ระบุแล้ว ดึงเฉพาะตอนในคู่มือแอปนั้น ไม่ยัดคู่มือทุกแอป
    focused = bool(domain) or (wants_steps and 'jd' in ordered)
    if focused and (wants_steps or 'app_guide' in ordered):
        ordered = [k for k in ordered if k != 'app_guide']

    for key in ordered:
        if key not in runners and key != 'jd':
            continue
        if key not in ALWAYS_ON_TOOLS and not enabled.get(key, True):
            continue
        try:
            if key == 'jd':
                block, cite = tool_jd_catalog(user, question)
            elif key == 'play':
                block, cite = tool_play(user, question)
            else:
                fn = runners.get(key)
                if not fn:
                    continue
                block, cite = fn(user)
        except Exception as exc:
            trace.append({'tool': key, 'ok': False, 'error': str(exc)[:120]})
            continue
        if block:
            blocks.append(block)
            for item in cite or []:
                item.setdefault('excerpt', block[:2500])
            cites.extend(cite or [])
            trace.append({'tool': key, 'ok': True, 'chars': len(block)})

    if domain and (wants_steps or 'app_guide' in intents):
        try:
            block, cite = tool_help_snippets(question, domain)
        except Exception as exc:
            trace.append({'tool': 'help', 'ok': False, 'error': str(exc)[:120]})
            block, cite = '', []
        if block:
            blocks.append(block)
            for item in cite or []:
                item.setdefault('excerpt', block[:2500])
            cites.extend(cite or [])
            trace.append({'tool': 'help', 'ok': True, 'chars': len(block)})

    return blocks, cites, trace


def _enabled_map():
    from app.models import AIDataSource
    rows = AIDataSource.query.all()
    out = {k: True for k in DEFAULT_SOURCE_KEYS}
    for r in rows:
        out[r.source_key] = bool(r.is_enabled)
    return out


def _quota_bottles():
    """จำนวนขวดต่อสิทธิ์ 1 ครั้ง — ตามสวัสดิการจริง (1 สแกน = ทั้งโควตารอบ)"""
    try:
        from flask import current_app
        return int(current_app.config.get('OIL_QUOTA_LIMIT', 3))
    except Exception:
        return 3


def _oil_claim_state(user):
    """สถานะเบิกน้ำมันพืชให้ตรงกับแอปจริง: 1 ครั้ง/รอบ = ครบโควตา (3 ขวด)

    ใช้นิยามเดียวกับ check_user_quota / หน้าแดชบอร์ด — ห้ามนับธุรกรรมเป็นรายขวด
    """
    from app.models import get_setting
    from app.utils import get_current_active_period
    from sqlalchemy import or_

    bottles = _quota_bottles()
    now = datetime.now()
    sys_status = (get_setting('oil_status', 'normal') or 'normal')
    period = get_current_active_period()
    claimed = False
    claim = None
    if period:
        claim = (
            TransactionLog.query.filter_by(
                user_id=user.id, period_month=period.month_year, status='approved'
            ).order_by(TransactionLog.timestamp.desc()).first()
        )
        claimed = claim is not None

    exemption = None
    month_key = period.month_year if period else now.strftime('%Y-%m')
    exemption = (
        SpecialExemption.query.filter_by(user_id=user.id, period_month=month_key, is_used=False)
        .filter(or_(SpecialExemption.expires_at.is_(None), SpecialExemption.expires_at >= now))
        .order_by(SpecialExemption.approved_at.desc()).first()
    )
    can_scan = bool(period and sys_status != 'maintenance' and not claimed)
    if not can_scan and exemption and not claimed and sys_status != 'maintenance':
        can_scan = True
    return {
        'bottles': bottles,
        'period': period,
        'claimed': claimed,
        'claim': claim,
        'exemption': exemption,
        'can_scan': can_scan,
        'maintenance': sys_status == 'maintenance',
        'used_bottles': bottles if claimed else 0,
        'left_bottles': 0 if claimed else bottles,
    }


def tool_profile(user):
    # ข้อมูลของ "ตัวผู้ถามเอง" — ไม่ต้อง mask (เจ้าของข้อมูลมีสิทธิ์เห็นข้อมูลตนเองครบถ้วน)
    thai = (getattr(user, 'thai_name', '') or '').strip()
    name = f'{thai} ({user.name})' if thai and thai != user.name else user.name
    jl = getattr(user, 'kaizen_job_level', 0) or 0
    title = (user.job_title or '').strip()
    title_line = title or '-'
    if jl and f'jl{jl}' not in title.lower().replace(' ', '').replace('-', ''):
        title_line += f' (JL{jl})'
    lines = [
        '[โปรไฟล์พนักงาน — ข้อมูลของผู้ถามเอง]',
        f'ชื่อ: {name}',
        f'รหัสพนักงาน: {user.employee_id}',
        f'แผนก: {user.department or "-"}',
        f'ตำแหน่ง: {title_line}',
        f'อีเมล: {user.email or "-"}',
        f'สิทธิ์ในระบบ: {user.role}',
    ]
    if getattr(user, 'office_location', None):
        lines.append(f'สายงาน/สำนักงาน: {user.office_location}')
    return '\n'.join(lines), [{'type': 'db', 'title': 'โปรไฟล์ของฉัน', 'source': 'profile'}]


def tool_developer(user, question=''):
    """ข้อมูลผู้พัฒนาระบบ (0949) — เปิดเผยได้เต็มที่ตามที่ผู้พัฒนาอนุญาต"""
    block = developer_context_block(for_self=is_developer_user(user), question=question)
    return block, [{'type': 'guide', 'title': 'ผู้พัฒนาระบบ', 'source': 'developer'}]


def tool_play(user, question=''):
    """เรื่องคุยเล่นที่แอดมินเปิดไว้ — ตอบตามสคริปต์ของเรื่องที่ตรงคำถาม"""
    from app.ai_play import match_play_topic, play_context_block
    topic = match_play_topic(question)
    if not topic:
        return '', []
    block = play_context_block(topic, question)
    return block, [{'type': 'guide', 'title': f'คุยเล่น: {topic.title}', 'source': 'play'}]


def tool_superlative(user, question=''):
    """คงชื่อเดิมไว้ เผื่อมี intent เก่า — ไปที่เรื่องคุยเล่น"""
    return tool_play(user, question)


def tool_oil_deep(user):
    st = _oil_claim_state(user)
    period = st['period']
    bottles = st['bottles']
    now = datetime.now()
    tx_th = {'approved': 'เบิกสำเร็จ', 'rejected': 'ไม่สำเร็จ', 'cancelled': 'ยกเลิก'}

    lines = [
        '[เครื่องมือ: โควตา/เบิกน้ำมันพืช — ข้อมูลลึกของฉัน]',
        f'กติกาจริง: สิทธิ์ 1 ครั้งต่อรอบ = {bottles} ขวด (สแกนครั้งเดียวได้ครบ ไม่ใช่เบิกทีละขวด)',
    ]
    if st['maintenance']:
        lines.append('สถานะระบบ: ปิดปรับปรุงชั่วคราว — ยังสแกนไม่ได้')
    if period:
        open_now = period.start_date <= now <= period.end_date
        days_left = (period.end_date - now).days if open_now else None
        lines += [
            f'รอบที่เปิดอยู่ตอนนี้: {period.title} ({period.month_year})',
            f'ช่วงรับ: {period.start_date:%d/%m/%Y %H:%M} – {period.end_date:%d/%m/%Y %H:%M}',
            f'สถานะรอบ: {"เปิดรับอยู่" if open_now else "อยู่นอกช่วงรับ"}',
        ]
        if open_now and days_left is not None:
            lines.append(f'เหลือเวลาในรอบนี้ประมาณ: {max(days_left, 0)} วัน')
    else:
        lines.append('ตอนนี้ไม่อยู่ในช่วงเปิดรับสวัสดิการน้ำมันพืช')

    if st['claimed']:
        when = f' เมื่อ {st["claim"].timestamp:%d/%m/%Y %H:%M}' if st['claim'] and st['claim'].timestamp else ''
        loc = f' ที่ {st["claim"].location_info}' if st['claim'] and st['claim'].location_info else ''
        lines.append(f'สิทธิ์รอบนี้: ใช้แล้ว{when}{loc} · ได้ {st["used_bottles"]} ขวด · เหลือ 0 ครั้ง / 0 ขวด')
        lines.append('คำแนะนำ: ใช้สิทธิ์รอบนี้ครบแล้ว — รอรอบถัดไป หรือติดต่อแอดมินหากเป็นกรณีพิเศษของรอบที่ตกหล่น')
    else:
        lines.append(f'สิทธิ์รอบนี้: ยังไม่ได้เบิก · เหลือ 1 ครั้ง ({st["left_bottles"]} ขวด)')
        if st['can_scan']:
            lines.append('คำแนะนำ: ไปจุดรับที่เปิด แล้วสแกน QR ในแอปสแกนรับน้ำมันพืช')
        elif st['maintenance']:
            lines.append('คำแนะนำ: รอระบบเปิดอีกครั้ง')
        else:
            lines.append('คำแนะนำ: ยังสแกนไม่ได้เพราะอยู่นอกช่วงเปิดรับ — ดูวันเปิดรอบในแอปอีกครั้ง')

    ex = st['exemption']
    if ex and not st['claimed']:
        lines.append(
            'มีสิทธิ์กรณีพิเศษ (แอดมินอนุมัติให้เบิกรอบที่ตกหล่น)'
            + (f' หมดอายุ {ex.expires_at:%d/%m/%Y %H:%M}' if ex.expires_at else '')
            + ' — สแกนได้นอกช่วงปกติ แต่ยังได้เพียง 1 ครั้งต่อรอบ'
        )

    recent = (
        TransactionLog.query.filter_by(user_id=user.id)
        .order_by(TransactionLog.timestamp.desc()).limit(6).all()
    )
    if recent:
        lines.append('ประวัติการเบิกล่าสุด:')
        for t in recent:
            lines.append(
                f'- {t.timestamp:%d/%m/%Y %H:%M} · {t.location_info or "-"} · '
                f'{tx_th.get(t.status, t.status)} · รอบ {t.period_month} ({bottles} ขวด)'
            )

    if st['can_scan']:
        qrs = QRCode.query.filter_by(is_active=True).limit(15).all()
        locs = [q.location for q in qrs if q.location]
        if locs:
            lines.append('จุดรับที่เปิดอยู่: ' + ', '.join(locs))

    lines.append('วิธีเบิก: เปิดแอปสแกนรับน้ำมันพืช → ไปจุดรับที่เปิด → สแกน QR (ใช้สิทธิ์ 1 ครั้ง ได้ 3 ขวด)')
    return '\n'.join(lines), [{'type': 'db', 'title': 'โควตาน้ำมันพืชของฉัน', 'source': 'oil'}]


def tool_car_deep(user):
    status_th = {
        'pending': 'รออนุมัติ', 'approved': 'อนุมัติแล้ว',
        'rejected': 'ไม่อนุมัติ', 'cancelled': 'ยกเลิก', 'maintenance': 'ซ่อมบำรุง',
        'completed': 'เสร็จสิ้น',
    }
    lines = ['[เครื่องมือ: จองรถบริษัท — ข้อมูลลึกของฉัน]']
    now = datetime.now()

    upcoming = (
        CarBooking.query.filter(
            CarBooking.user_id == user.id,
            CarBooking.end_time >= now,
            CarBooking.status.in_(['pending', 'approved']),
        ).options(joinedload(CarBooking.car))
        .order_by(CarBooking.start_time.asc()).limit(6).all()
    )
    if upcoming:
        lines.append('การจองที่กำลังจะถึง / รอผล:')
        for b in upcoming:
            car_name = b.car.registration if b.car else (b.custom_car_detail or 'ยังไม่ระบุรถ')
            driver = 'ต้องการคนขับ' if b.need_driver else 'ขับเอง'
            lines.append(
                f'- {b.start_time:%d/%m %H:%M}–{b.end_time:%d/%m %H:%M} · {b.title} · {car_name} · {driver} · [{status_th.get(b.status, b.status)}]'
            )
            if b.purpose:
                lines.append(f'  วัตถุประสงค์: {b.purpose[:120]}')
    else:
        lines.append('ยังไม่มีการจองที่กำลังจะถึง')

    recent = (
        CarBooking.query.filter_by(user_id=user.id)
        .options(joinedload(CarBooking.car))
        .order_by(CarBooking.start_time.desc()).limit(5).all()
    )
    past = [b for b in recent if b.end_time < now][:3]
    if past:
        lines.append('ประวัติล่าสุด:')
        for b in past:
            car_name = b.car.registration if b.car else (b.custom_car_detail or '-')
            lines.append(f'- {b.start_time:%d/%m} {b.title} / {car_name} [{status_th.get(b.status, b.status)}]')

    pending_n = CarBooking.query.filter_by(user_id=user.id, status='pending').count()
    if pending_n:
        lines.append(f'สรุป: มีคำขอรออนุมัติ {pending_n} รายการ — แอดมินจะตรวจสอบและแจ้งผลในระบบ')

    cars = Car.query.filter_by(is_active=True).limit(12).all()
    if cars:
        lines.append('รถที่ใช้งานได้: ' + ', '.join(
            f'{c.registration}' + (f' ({c.brand})' if c.brand else '') for c in cars
        ))
    lines.append('วิธีจอง: เปิดแอปจองรถบริษัท → เลือกวันเวลา → ระบุวัตถุประสงค์/ต้องการคนขับหรือไม่ → ส่งคำขอ')
    return '\n'.join(lines), [{'type': 'db', 'title': 'การจองรถของฉัน', 'source': 'car'}]


def tool_lms_deep(user):
    lines = ['[เครื่องมือ: LMS — ความคืบหน้าการเรียนของฉัน]']
    enrolls = (
        LMSEnrollment.query.filter_by(user_id=user.id)
        .options(joinedload(LMSEnrollment.course))
        .order_by(LMSEnrollment.enrolled_at.desc()).limit(12).all()
    )
    in_prog, done = [], []
    for e in enrolls:
        course = e.course
        title = course.title if course else f'คอร์ส #{e.course_id}'
        # ไม่เรียก progress_percent — property นั้น N+1 ต่อบทเรียน
        overdue = bool(getattr(e, 'is_overdue', False))
        label = 'เรียนจบแล้ว' if e.status == 'completed' else 'กำลังเรียน'
        item = f'- {title} · {label}' + (' · เลยกำหนด' if overdue else '')
        if e.status == 'completed':
            done.append(item)
        else:
            in_prog.append(item)

    if in_prog:
        lines.append(f'กำลังเรียน ({len(in_prog)}):')
        lines.extend(in_prog[:8])
    else:
        lines.append('ยังไม่มีคอร์สที่กำลังเรียน')
    if done:
        lines.append(f'เรียนจบแล้ว ({len(done)} รายการล่าสุด):')
        lines.extend(done[:5])

    certs = (
        LMSCertificate.query.filter_by(user_id=user.id)
        .options(joinedload(LMSCertificate.course))
        .order_by(LMSCertificate.issue_date.desc()).limit(6).all()
    )
    if certs:
        lines.append('ใบประกาศ:')
        for c in certs:
            ctitle = c.course.title if c.course else c.cert_code
            lines.append(f'- {ctitle} · ออกเมื่อ {c.issue_date:%d/%m/%Y}' if c.issue_date else f'- {ctitle}')

    try:
        paths = (
            LMSPathEnrollment.query.filter_by(user_id=user.id)
            .options(joinedload(LMSPathEnrollment.path))
            .order_by(LMSPathEnrollment.enrolled_at.desc()).limit(5).all()
        )
        if paths:
            lines.append('เส้นทางเรียน (Learning Path) ของฉัน:')
            for pe in paths:
                ptitle = pe.path.title if getattr(pe, 'path', None) else f'Path #{pe.path_id}'
                st = getattr(pe, 'status', '') or ''
                lines.append(f'- {ptitle}' + (f' · {st}' if st else ''))
    except Exception:
        pass
    try:
        badges = (
            LMSUserBadge.query.filter_by(user_id=user.id)
            .options(joinedload(LMSUserBadge.badge))
            .limit(6).all()
        )
        if badges:
            names = []
            for b in badges:
                title = b.badge.name if getattr(b, 'badge', None) else None
                if title:
                    names.append(title)
            if names:
                lines.append('เหรียญ/แบดจ์: ' + ', '.join(names))
    except Exception:
        pass

    published = (
        LMSCourse.query.filter_by(is_published=True, is_archived=False)
        .order_by(LMSCourse.created_at.desc()).limit(8).all()
    )
    if published:
        enrolled_ids = {e.course_id for e in enrolls}
        fresh = [c for c in published if c.id not in enrolled_ids][:5]
        if fresh:
            lines.append('หลักสูตรที่เปิดและยังไม่ได้ลงทะเบียน: ' + ', '.join(c.title for c in fresh))

    lines.append(
        'วิธีเรียน: เปิดแอปเรียนรู้ออนไลน์ → เลือกหลักสูตรหรือเส้นทางเรียน → ลงทะเบียน → '
        'เรียนบทเรียนตามลำดับ → ทำแบบทดสอบ/ควิซ → เมื่อผ่านเกณฑ์จะได้ใบประกาศในหน้าโปรไฟล์ LMS'
    )
    return '\n'.join(lines), [{'type': 'db', 'title': 'การเรียน LMS ของฉัน', 'source': 'lms'}]


def tool_kaizen_deep(user):
    from app.kaizen_workflow import STATUS_LABELS as status_th
    lines = ['[เครื่องมือ: Kaizen / SPARK — ข้อเสนอของฉัน]']
    subs = (
        KaizenSubmission.query.filter_by(user_id=user.id)
        .order_by(KaizenSubmission.created_at.desc()).limit(10).all()
    )
    if not subs:
        lines.append('ยังไม่มีข้อเสนอ — สามารถส่งไอเดียใหม่ได้จากแอป SPARK Idea')
    else:
        total_pts = sum((s.points or 0) for s in subs)
        lines.append(f'จำนวนข้อเสนอ: {len(subs)} · คะแนนรวมจากรายการเหล่านี้: {total_pts}')
        for s in subs[:8]:
            lines.append(f'- {s.code} · {s.title} · [{status_th.get(s.status, s.status)}] · {s.points or 0} คะแนน')
            if s.status == 'returned' and s.rejection_reason:
                lines.append(f'  หมายเหตุส่งกลับ: {s.rejection_reason[:100]}')
            if s.status == 'rejected' and s.rejection_reason:
                lines.append(f'  เหตุผล: {s.rejection_reason[:100]}')
    lines.append(
        'วิธีส่ง: เปิดแอป TVOP SPARK Idea → "ส่งไอเดีย" → กรอกปัญหา / สาเหตุ / แนวทาง / ผลที่คาด '
        '(SPARK = Simplify · Productivity · Action · Result · Kaizen) → บันทึกร่างหรือส่งให้หัวหน้าตรวจ '
        '→ ติดตามที่ "ของฉัน" / กระดานคะแนน / คู่มือในแอป'
    )
    return '\n'.join(lines), [{'type': 'db', 'title': 'Kaizen ของฉัน', 'source': 'kaizen'}]


def tool_oil_sales_deep(user):
    status_th = {
        'pending': 'รอชำระ / รออัปโหลดสลิป',
        'reviewing': 'อัปโหลดสลิปแล้ว รอแอดมินตรวจ',
        'paid': 'ชำระแล้ว รอรับของ',
        'received': 'รับของแล้ว',
        'cancelled': 'ยกเลิก',
    }
    lines = ['[เครื่องมือ: สั่งซื้อน้ำมัน — ออเดอร์ของฉัน]']
    orders = (
        OilSalesOrder.query.filter_by(user_id=user.id)
        .order_by(OilSalesOrder.created_at.desc()).limit(10).all()
    )
    if orders:
        for o in orders:
            lines.append(f'- {o.order_no} · {o.total_amount:,.0f} บาท · [{status_th.get(o.status, o.status)}]')
            if o.status == 'pending':
                lines.append('  ขั้นตอนถัดไป: ชำระเงินแล้วอัปโหลดสลิปในแอปสั่งซื้อน้ำมัน')
            elif o.status == 'reviewing':
                lines.append('  ขั้นตอนถัดไป: รอแอดมินตรวจสลิป — ยังแก้สลิปหรือยกเลิกได้')
            elif o.status == 'paid':
                lines.append('  ขั้นตอนถัดไป: จองรอบรับของ (ถ้ายังไม่ได้จอง) แล้วไปรับพร้อม QR')
    else:
        lines.append('ยังไม่มีคำสั่งซื้อ')

    from app.oil_sales_routes import get_active_sales_period
    period = get_active_sales_period()
    products = OilProduct.query.filter_by(is_active=True, is_selling=True).limit(10).all()
    if period and products:
        lines.append('สินค้าที่เปิดขาย: ' + ', '.join(p.name for p in products if p.name))
    if period:
        lines.append(f'รอบขายที่เปิดอยู่: {period.title} ({period.start_date:%d/%m}–{period.end_date:%d/%m})')
        lines.append('สั่งซื้อใหม่ได้ในรอบนี้')
    else:
        lines.append('รอบขาย: ยังไม่เปิดรับสั่งซื้อน้ำมัน — แจ้งผู้ใช้ว่าส่งคำสั่งซื้อใหม่ไม่ได้ ห้ามชวนให้ยืนยันสั่งซื้อ')
        upcoming = OilSalesPeriod.query.filter(
            OilSalesPeriod.is_active.is_(True),
            OilSalesPeriod.start_date > datetime.now(),
        ).order_by(OilSalesPeriod.start_date.asc()).first()
        if upcoming and upcoming.start_date:
            lines.append(f'รอบถัดไป: {upcoming.title} เริ่ม {upcoming.start_date:%d/%m/%Y}')

    rounds = OilPickupRound.query.filter_by(is_active=True).order_by(OilPickupRound.pickup_start_date.desc()).limit(3).all()
    if rounds:
        lines.append('รอบรับของที่เปิด:')
        for r in rounds:
            loc = f' · {r.location}' if r.location else ''
            slot = ''
            try:
                left = r.slots_left
                if left >= 0:
                    slot = f' · เหลือคิว {left}'
            except Exception:
                pass
            lines.append(
                f'- {r.title}: {r.pickup_start_date:%d/%m}–{r.pickup_end_date:%d/%m} '
                f'{r.start_time or ""}–{r.end_time or ""}{loc}{slot}'
            )

    if period:
        lines.append('วิธีสั่ง: เปิดแอปสั่งซื้อน้ำมัน → เลือกสินค้า/แพ็ก → ชำระเงิน → อัปโหลดสลิป → ไปรับตามรอบ')
    return '\n'.join(lines), [{'type': 'db', 'title': 'คำสั่งซื้อน้ำมันของฉัน', 'source': 'oil_sales'}]


def tool_skill_deep(user):
    """Skill Matrix — ผลประเมินสมรรถนะของผู้ถามเอง (ดูอย่างเดียว ข้อมูลจาก Excel ที่ HR นำเข้า)"""
    from app.skill_logic import (
        find_employee_for_user, active_cycle, individual_dashboard, employee_cycle_history,
        READINESS_TH, STATUS_TH as IDP_STATUS_TH,
    )

    lines = ['[เครื่องมือ: Skill Matrix — ผลประเมินสมรรถนะของฉัน (ดูอย่างเดียว)]']
    cite = [{'type': 'db', 'title': 'Skill Matrix ของฉัน', 'source': 'skill'}]
    emp = find_employee_for_user(user)
    cycle = active_cycle()
    if not emp or not cycle:
        lines.append(
            'ยังไม่พบข้อมูลประเมินของคุณในระบบ — ผล Skill Matrix มาจากไฟล์ Excel ที่ HR นำเข้าเท่านั้น '
            'หากคิดว่าควรมีข้อมูล ให้ติดต่อ HR'
        )
        lines.append('เกี่ยวกับแอป: Skill Matrix เป็นระบบ "ดูผล" ไม่มีการประเมิน/แก้ไข/ลบในระบบ ทุกอย่างมาจาก Excel')
        return '\n'.join(lines), cite

    dash = individual_dashboard(emp, cycle)
    s = dash['summary']
    lines += [
        f'รอบที่กำลังแสดง: {cycle.name} ({cycle.code}) · ดูผลอย่างเดียว ไม่ประเมินในระบบ'
        + (f' · {cycle.period_label}' if cycle.period_label else ''),
        f'JD: {emp.jd_code or "-"} · ตำแหน่ง {emp.live_position or "-"} · {emp.live_jl or "-"} · Track {emp.track or "-"}',
        f'สมรรถนะที่ต้องมี {s["total"]} ข้อ · มีผลแล้ว {s["assessed"]} · รอผล {s["pending"]}',
        f'ผ่านมาตรฐาน {s["pass"]} (เกินเกณฑ์ {s["exceed"]}) · ต้องพัฒนา {s["develop"]} · วิกฤต {s["critical"]}',
        f'อัตราบรรลุ (Achievement): {s["achievement"]}% · ระดับที่ต้องการเฉลี่ย {s["avg_required"]} · ระดับจริงเฉลี่ย {s["avg_actual"]}',
    ]
    cats = [
        f'{cat} {v["pass"]}/{v["total"]} ({v["pct"]}%)'
        for cat, v in s['by_category'].items() if v['total']
    ]
    if cats:
        lines.append('แยกตามหมวด: ' + ' · '.join(cats))

    gaps = dash['gaps'][:6]
    if gaps:
        lines.append('ช่องว่างที่ควรพัฒนา (เรียงจากวิกฤต):')
        for g in gaps:
            lines.append(
                f'- {g["name"]} [{g["category"]}] ต้องการ {g["required"]} / ได้ {g["actual"]} '
                f'(gap {g["gap"]}) · {g["priority_th"]}'
                + (f' · แนวทาง: {g["action"][:90]}' if g['action'] else '')
                + (f' · IDP {IDP_STATUS_TH.get(g["idp_status"], g["idp_status"])}' if g['idp_status'] else '')
            )
    strengths = dash['strengths'][:5]
    if strengths:
        lines.append('จุดแข็ง: ' + ', '.join(f'{x["name"]} ({x["actual"]}/{x["required"]})' for x in strengths))
    if dash['open_idp']:
        lines.append(f'แผนพัฒนา (IDP) ที่ยังเปิดอยู่: {dash["open_idp"]} รายการ')

    promo = dash.get('promotion')
    if promo:
        ready = READINESS_TH.get(promo.system_readiness, promo.system_readiness or '-')
        lines.append(
            f'ความพร้อมเลื่อนตำแหน่ง (จากระบบ): {ready}'
            + (f' · เป้าหมาย {promo.target_position} {promo.target_jl or ""}'.rstrip() if promo.target_position else '')
            + (f' · Talent: {promo.talent_indicator}' if promo.talent_indicator else '')
        )

    try:
        hist = employee_cycle_history(emp)
        pts = [p for p in hist.get('points', []) if p.get('assessed')]
        if len(pts) > 1:
            trend = ' → '.join(f'{p["code"]} {p["achievement"]}%' for p in pts[-4:])
            lines.append(f'แนวโน้มข้ามรอบ: {trend}')
    except Exception:
        pass

    lines.append(
        'หมายเหตุ: Skill Matrix เป็นระบบดูผลอย่างเดียว — ไม่มีการประเมิน แก้ไข หรือลบในระบบ '
        'คะแนนและ JD ทั้งหมดมาจาก Excel ที่ HR/แอดมินนำเข้า หากข้อมูลไม่ตรงให้แจ้ง HR'
    )
    lines.append('ดูรายละเอียด: แอป Skill Matrix → "ผลของฉัน" (กราฟเรดาร์ + รายข้อ) / "แผนพัฒนา (IDP)" / "ประวัติรอบ"')
    return '\n'.join(lines), cite


_JD_STOP = {
    'ของ', 'ใน', 'และ', 'ที่', 'มี', 'ให้', 'หน่อย', 'บอก', 'ข้อมูล', 'รายละเอียด',
    'อะไร', 'ยังไง', 'อย่างไร', 'บ้าง', 'ทั้งหมด', 'สรุป', 'ช่วย', 'ขอ', 'ดู',
    'ไหน', 'ไหม', 'มั้ย', 'หรือ', 'ได้', 'ไหนมี', 'มีไหม',
    'แผนก', 'หน่วยงาน', 'ตำแหน่ง', 'หน้าที่', 'คลัง', 'ใบกำหนด', 'งาน',
    'jd', 'เจดี', 'ใบ', 'รหัส',
    'job', 'description', 'the', 'for', 'and', 'with', 'from',
}

_JD_QUERY_PREFIXES = (
    'jd ของแผนก', 'jd ของหน่วยงาน', 'jd ของฝ่าย', 'jd ของ', 'jdของ',
    'ใบ jd ของ', 'คลัง jd', 'job description ของ', 'เจดี ของ',
)
_JD_QUERY_TAILS = (
    'มีตำแหน่งอะไรบ้าง', 'มีตำแหน่งอะไร', 'มีอะไรบ้าง', 'อะไรบ้าง',
    'มีอะไร', 'บ้างไหม', 'บ้างมั้ย', 'หรือไม่', 'บ้าง',
)
_JD_ALIASES = {
    'จัดซื้อ': ('procurement', 'จัดซื้อจัดจ้าง'),
    'จัดซื้อจัดจ้าง': ('procurement', 'จัดซื้อ'),
    'จัดซื้อวัตถุดิบ': ('raw material purchase', 'ซื้อวัตถุดิบ', 'จัดซื้อ'),
    'ซื้อวัตถุดิบ': ('raw material purchase', 'จัดซื้อวัตถุดิบ'),
    'พัสดุ': ('procurement',),
    'ขาย': ('sales', 'commercial', 'products sales'),
    'พาณิชย์': ('commercial', 'products sales'),
    'บัญชี': ('accounting', 'financial accounting', 'management accounting'),
    'การเงิน': ('financial', 'treasury', 'accounting'),
    'บุคคล': ('human resources', 'hr', 'employee engagement'),
    'ทรัพยากรบุคคล': ('human resources', 'hr'),
    'hr': ('human resources', 'employee engagement'),
    'ซ่อมบำรุง': ('maintenance',),
    'บำรุงรักษา': ('maintenance',),
    'ผลิต': ('production', 'refinery', 'extraction', 'vegetable oil'),
    'โรงกลั่น': ('refinery', 'filling'),
    'สกัด': ('extraction',),
    'ไอที': ('information technology', 'digital'),
    'ดิจิทัล': ('digital solution', 'digital technology', 'dsbi'),
    'dsbi': ('digital solution', 'business innovation'),
    'โลจิสติกส์': ('supply chain', 'sc operations'),
    'ซัพพลาย': ('supply chain',),
    'วิศวกรรม': ('project engineering', 'engineering'),
    'ความปลอดภัย': ('safety', 'occupational health'),
    'กฎหมาย': ('legal', 'government'),
    'การตลาด': ('marketing',),
    'วิจัย': ('research', 'rd'),
    'ประกันคุณภาพ': ('quality', 'rd & qa', 'quality assurance'),
    'ผู้บริหาร': ('executive',),
    'ยูทิลิตี้': ('utilities', 'operation technology'),
}


def _jd_dept_of(j):
    return (j.department or j.function_name or j.unit_code or '').strip() or 'ยังไม่ระบุหน่วยงาน'


def _clip(text, n=360):
    s = (text or '').strip()
    if len(s) <= n:
        return s
    return s[: n - 1].rstrip() + '…'


def _format_jd_detail(jd, mine=False):
    lines = [
        '[เครื่องมือ: คลัง Job Description — รายละเอียดตำแหน่ง]',
        f'{"JD ของคุณ: " if mine else ""}{jd.jd_code} | {jd.position}',
        f'หน่วยงาน: {_jd_dept_of(jd)}'
        + (f' · {jd.section}' if jd.section else '')
        + (f' · {jd.jl_uc}' if jd.jl_uc else '')
        + (f' · {jd.track}' if jd.track else ''),
    ]
    if jd.reports_to:
        lines.append(f'ขึ้นตรงต่อ: {jd.reports_to}')
    if jd.role_purpose:
        lines.append('วัตถุประสงค์: ' + _clip(jd.role_purpose, 420))
    duties = [x.strip() for x in (jd.key_duties or '').splitlines() if x.strip()][:8]
    if duties:
        lines.append('หน้าที่หลัก:')
        for d in duties:
            lines.append('- ' + _clip(d, 180))
    if jd.kra:
        lines.append('KRA: ' + _clip(jd.kra, 280))
    quals = []
    if jd.education:
        quals.append('การศึกษา: ' + _clip(jd.education, 160))
    if jd.experience:
        quals.append('ประสบการณ์: ' + _clip(jd.experience, 160))
    if jd.certificate:
        quals.append('ใบรับรอง: ' + _clip(jd.certificate, 120))
    if quals:
        lines.append('คุณสมบัติ: ' + ' · '.join(quals))
    reqs = list(jd.requirements or [])[:8]
    if reqs:
        bits = []
        for r in reqs:
            name = r.competency.name if r.competency else f'#{r.competency_id}'
            bits.append(f'{name} ระดับ {r.required_level}')
        lines.append('สมรรถนะที่ตำแหน่งต้องการ: ' + ' · '.join(bits))
    lines.append(
        'นี่คือข้อมูลตำแหน่งในคลัง JD (ไม่ใช่ผลประเมินบุคคล) — '
        'ดูเอกสารเต็มที่แอป Skill Matrix → แท็บ JD'
    )
    return '\n'.join(lines)


def _score_jd_row(j, tokens, ql):
    meaningful = [t for t in tokens if t not in _JD_STOP and len(t) >= 2]
    org = ' '.join([
        j.department or '', j.function_name or '', j.section or '',
        j.line_name or '',
    ]).lower()
    pos = (j.position or '').lower()
    codes = ' '.join([j.unit_code or '', j.line_code or '', j.jd_code or '']).lower()
    hay = f'{org} {pos} {codes}'
    score = 0
    if j.jd_code and j.jd_code.lower() in ql:
        score += 24
    for t in meaningful:
        if t == (j.unit_code or '').lower() or t == (j.line_code or '').lower():
            score += 8
        if t in org:
            score += 8
        if t in pos:
            score += 6
        elif t in hay:
            score += 2
    return score


def _jd_catalog_stats():
    from collections import Counter
    rows = SkillJD.query.with_entities(
        SkillJD.department, SkillJD.function_name, SkillJD.unit_code,
    ).all()
    counts = Counter(
        ((d or f or u or '').strip() or 'ยังไม่ระบุหน่วยงาน') for d, f, u in rows
    )
    return counts


def _jd_query_needles(question):
    """แยกคำค้นจากประโยคไทยที่พิมพ์ติดกัน เช่น 'JD ของแผนกจัดซื้อมีอะไรบ้าง' → จัดซื้อ"""
    import re
    raw = (question or '').strip().lower()
    ql = raw
    for p in _JD_QUERY_PREFIXES:
        if ql.startswith(p):
            ql = ql[len(p):].strip()
            break
    for tail in _JD_QUERY_TAILS:
        if ql.endswith(tail):
            ql = ql[:-len(tail)].strip()
            break
    for p in ('แผนก', 'หน่วยงาน', 'ฝ่าย', 'งาน'):
        if ql.startswith(p):
            ql = ql[len(p):].strip()
    ql = re.sub(r'(มีตำแหน่งอะไรบ้าง|มีอะไรบ้าง|อะไรบ้าง|มีอะไร|บ้างไหม|บ้างมั้ย|บ้าง)$', '', ql).strip()

    needles = []
    if ql and ql not in _JD_STOP and len(ql) >= 2:
        needles.append(ql)
    for t in re.findall(r'[a-z0-9][a-z0-9\-]{1,}|[\u0e00-\u0e7f]{2,}', ql):
        if t not in _JD_STOP and t not in needles:
            needles.append(t)
    for key in _JD_ALIASES:
        if key in raw and key not in needles and key not in _JD_STOP:
            needles.append(key)

    expanded = []
    for n in needles:
        if n in _JD_STOP:
            continue
        if n not in expanded:
            expanded.append(n)
        for alias in _JD_ALIASES.get(n, ()):
            if alias not in expanded:
                expanded.append(alias)
        for key, aliases in _JD_ALIASES.items():
            if n == key:
                continue
            contains_key = len(key) >= 3 and key in n
            reverse = n in aliases and n not in _JD_ALIASES
            if not contains_key and not reverse:
                continue
            if key not in expanded:
                expanded.append(key)
            for alias in aliases:
                if alias not in expanded:
                    expanded.append(alias)
    cleaned = []
    for n in expanded:
        if not n or n in _JD_STOP:
            continue
        parts = re.findall(r'[a-z0-9][a-z0-9\-]{1,}|[\u0e00-\u0e7f]{2,}', n)
        if parts and all(p in _JD_STOP for p in parts):
            continue
        cleaned.append(n)
    return cleaned[:12]


def _looks_like_jd_code(token):
    t = (token or '').lower()
    return t.startswith('jd-') or (t.startswith('jd') and '-' in t)


def _search_jds(needles):
    from sqlalchemy import or_
    found = {}
    for t in needles:
        if len(t) < 2 or t in _JD_STOP:
            continue
        like = f'%{t}%'
        filters = [
            SkillJD.position.ilike(like),
            SkillJD.department.ilike(like),
            SkillJD.function_name.ilike(like),
            SkillJD.section.ilike(like),
            SkillJD.line_name.ilike(like),
        ]
        if len(t) >= 3:
            filters.append(SkillJD.unit_code.ilike(like))
            filters.append(SkillJD.line_code.ilike(like))
        if _looks_like_jd_code(t):
            filters.append(SkillJD.jd_code.ilike(like))
        for j in SkillJD.query.filter(or_(*filters)).limit(200).all():
            found[j.id] = j
    return list(found.values())


def _format_jd_list(rows, title, asked=''):
    from collections import OrderedDict
    total = SkillJD.query.count()
    depts = _jd_catalog_stats()
    lines = [
        title,
        f'คลังในฐานข้อมูลจริง: {total} ตำแหน่ง · {len(depts)} หน่วยงาน (ไม่จำกัดเฉพาะแผนกใดแผนกหนึ่ง)',
    ]
    if asked:
        lines.append(f'คำค้น: {asked}')
    by_dept = OrderedDict()
    for j in rows:
        by_dept.setdefault(_jd_dept_of(j), []).append(j)
    shown = 0
    for dept, items in list(by_dept.items())[:12]:
        lines.append(f'{dept} ({len(items)} ตำแหน่ง):')
        for j in items[:12]:
            lines.append(
                f'- {j.jd_code} · {j.position}'
                + (f' · {j.jl_uc}' if j.jl_uc else '')
                + (f' · {j.track}' if j.track else '')
            )
            shown += 1
        if len(items) > 12:
            lines.append(f'  …อีก {len(items) - 12} ตำแหน่งในหน่วยงานนี้')
        if shown >= 48:
            break
    if any(d.lower().startswith('procurement') for d in by_dept) and not any(
        'raw material' in d.lower() and len(items) > 2 for d, items in by_dept.items()
    ):
        lines.append(
            'หน่วยงานใกล้เคียงในคลัง: Raw Material Purchase and Products Sales Department '
            '— ถามต่อว่า "JD ของแผนกจัดซื้อวัตถุดิบ"'
        )
    lines.append('ถามรหัส JD หรือ "หน้าที่ของตำแหน่ง …" เพื่อดูรายละเอียดใบกำหนดหน้าที่งาน')
    return '\n'.join(lines)


def tool_jd_catalog(user, question=''):
    """คลัง JD จาก MySQL จริงทั้งก้อน — ไม่เปิดรายชื่อผู้ดำรงหรือคะแนนคนอื่น"""
    import re

    q = (question or '').strip()
    ql = q.lower()
    cite = [{'type': 'db', 'title': 'คลัง Job Description', 'source': 'jd'}]
    self_ask = any(w in ql for w in ('ของฉัน', 'ของผม', 'ของดิฉัน', 'jd ฉัน', 'ใบ jd ของฉัน'))

    if self_ask:
        from app.skill_logic import find_employee_for_user
        emp = find_employee_for_user(user)
        if emp and emp.jd_code:
            jd = (
                SkillJD.query.options(joinedload(SkillJD.requirements))
                .filter_by(jd_code=emp.jd_code).first()
            )
            if jd:
                return _format_jd_detail(jd, mine=True), cite
        return (
            '[เครื่องมือ: คลัง Job Description]\n'
            'ยังไม่พบรหัส JD ที่ผูกกับบัญชีของคุณ — ดูคลังได้ที่แอป Skill Matrix → แท็บ JD '
            'หรือถามชื่อแผนก/รหัส เช่น "JD ของแผนกจัดซื้อ"',
            cite,
        )

    code_m = re.search(r'jd-[a-z0-9-]{3,}', ql, re.I)
    if code_m:
        code = code_m.group(0)
        jd = (
            SkillJD.query.options(joinedload(SkillJD.requirements))
            .filter(SkillJD.jd_code.ilike(code)).first()
        )
        if jd:
            return _format_jd_detail(jd), cite
        return f'[เครื่องมือ: คลัง Job Description]\nไม่พบรหัส {code} ในคลังฐานข้อมูลจริง', cite

    needles = _jd_query_needles(q)
    named_search = bool(needles)
    wants_detail = any(w in ql for w in (
        'หน้าที่', 'kra', 'คุณสมบัติ', 'รายละเอียด', 'วัตถุประสงค์',
        'สมรรถนะที่ต้องการ', 'ขึ้นตรง', 'ต้องทำอะไร',
    ))
    wants_depts = any(w in ql for w in (
        'แผนกไหน', 'หน่วยงานไหน', 'หน่วยงานอะไร', 'มีแผนก', 'สรุปหน่วยงาน',
        'ทุกแผนก', 'กี่แผนก', 'มีหน่วยงาน',
    )) and not named_search

    if wants_depts or (not needles and ('jd' in ql or 'คลัง' in ql)):
        counts = _jd_catalog_stats()
        lines = [
            '[เครื่องมือ: คลัง Job Description — หน่วยงานในฐานข้อมูลจริง]',
            f'มี {sum(counts.values())} ตำแหน่ง ใน {len(counts)} หน่วยงาน:',
        ]
        for name, n in counts.most_common(30):
            lines.append(f'- {name} · {n} ตำแหน่ง')
        if len(counts) > 30:
            lines.append(f'…อีก {len(counts) - 30} หน่วยงาน')
        lines.append('ถามต่อได้ เช่น "JD ของแผนกจัดซื้อ" หรือระบุรหัส JD-…')
        return '\n'.join(lines), cite

    rows = _search_jds(needles) if named_search else []
    scored = [(_score_jd_row(j, needles, ql), j) for j in rows]
    scored = [(s, j) for s, j in scored if s >= 6]
    scored.sort(key=lambda x: -x[0])
    matched = [j for _s, j in scored]

    if matched and wants_detail and scored and scored[0][0] >= 8:
        top = [j for s, j in scored if s >= scored[0][0] - 2][:2]
        if len(top) == 1:
            jd = (
                SkillJD.query.options(joinedload(SkillJD.requirements))
                .get(top[0].id)
            )
            return _format_jd_detail(jd), cite

    if matched:
        asked = ' / '.join(needles[:4])
        return _format_jd_list(
            matched,
            '[เครื่องมือ: คลัง Job Description — ตำแหน่งจากฐานข้อมูลจริง]',
            asked,
        ), cite

    counts = _jd_catalog_stats()
    asked = ' / '.join(needles[:4]) or q
    lines = [
        '[เครื่องมือ: คลัง Job Description — ฐานข้อมูลจริง]',
        f'ไม่พบตำแหน่งที่ตรงกับ "{asked}"',
        f'คลังตอนนี้มี {sum(counts.values())} ตำแหน่ง ใน {len(counts)} หน่วยงาน เช่น:',
    ]
    for name, n in counts.most_common(12):
        lines.append(f'- {name} · {n} ตำแหน่ง')
    lines.append('ลองถามชื่อภาษาอังกฤษของหน่วยงาน หรือรหัส JD-…')
    return '\n'.join(lines), cite


def tool_uniform_deep(user):
    """ยูนิฟอร์ม — รอบเลือกชุด โควตา คำขอ และตะกร้าของผู้ถามเอง"""
    from app.uniform_routes import STATUS_LABELS, get_active_campaign

    lines = ['[เครื่องมือ: เลือกชุดยูนิฟอร์ม — ข้อมูลของฉัน]']
    cite = [{'type': 'db', 'title': 'ยูนิฟอร์มของฉัน', 'source': 'uniform'}]
    campaign = get_active_campaign()
    now = datetime.now()
    if not campaign:
        lines.append('ยังไม่มีรอบเลือกชุดยูนิฟอร์มที่เปิดใช้งาน')
    else:
        open_now = campaign.is_open
        period = ''
        if campaign.start_date or campaign.end_date:
            period = (
                f'{campaign.start_date:%d/%m/%Y}' if campaign.start_date else '…'
            ) + ' – ' + (f'{campaign.end_date:%d/%m/%Y}' if campaign.end_date else '…')
        lines.append(f'รอบ: {campaign.title} (ปี {campaign.year})' + (f' · ช่วง {period}' if period else ''))
        if open_now:
            left = (campaign.end_date - now).days if campaign.end_date else None
            lines.append('สถานะรอบ: เปิดรับคำขออยู่' + (f' · เหลืออีกประมาณ {max(left, 0)} วัน' if left is not None else ''))
        elif campaign.start_date and campaign.start_date > now:
            lines.append(f'สถานะรอบ: ยังไม่เปิด — จะเปิดในอีกประมาณ {(campaign.start_date - now).days} วัน')
        else:
            lines.append('สถานะรอบ: ปิดรับคำขอแล้ว')
        lines.append(
            f'โควตาต่อคน: เสื้อ {campaign.shirt_quota} ตัว · กางเกง {campaign.pants_quota} ตัว'
            + (f' · ค่าเก็บขากางเกง {campaign.hemming_fee} บาท/ตัว' if campaign.hemming_fee else '')
        )

        orders = (
            UniformOrder.query.filter_by(user_id=user.id, campaign_id=campaign.id)
            .order_by(UniformOrder.submitted_at.desc()).limit(3).all()
        )
        live = [o for o in orders if o.status != 'cancelled']
        if live:
            o = live[0]
            lines.append(
                f'คำขอของฉัน: {o.order_no} · [{STATUS_LABELS.get(o.status, o.status)}] · '
                f'เสื้อ {o.shirt_total or 0} · กางเกง {o.pants_total or 0}'
                + (f' · เก็บขา {o.hemming_qty} ตัว ({o.hemming_amount or 0} บาท)' if o.hemming_qty else '')
                + (f' · ส่งเมื่อ {o.submitted_at:%d/%m/%Y}' if o.submitted_at else '')
            )
            for it in (o.items or [])[:8]:
                size = it.size_label + (f' / {it.extra_size}' if it.extra_size else '')
                lines.append(f'- {it.product_name} · ไซซ์ {size} · {it.qty} ตัว')
            nxt = {
                'submitted': 'รอแอดมินยืนยันคำขอ — ยังยกเลิก/แก้ได้ก่อนยืนยัน',
                'confirmed': 'ยืนยันแล้ว รอจัดชุด',
                'packing': 'กำลังจัดชุด — รอแจ้งวันรับ',
                'ready': 'ชุดพร้อมรับแล้ว — ไปรับตามที่แอดมินแจ้ง',
                'received': 'รับชุดเรียบร้อยแล้ว',
            }.get(o.status)
            if nxt:
                lines.append(f'ขั้นตอนถัดไป: {nxt}')
        else:
            cart_n = UniformCartItem.query.filter_by(user_id=user.id, campaign_id=campaign.id).count()
            if cart_n:
                lines.append(f'ยังไม่ได้ส่งคำขอ — มีของในตะกร้า {cart_n} รายการ กด "ส่งคำขอ" ในหน้าตะกร้าก่อนรอบปิด')
            elif open_now:
                lines.append('ยังไม่ได้เลือกชุดในรอบนี้ — เข้าแอปยูนิฟอร์มเพื่อเลือกได้เลย')
            else:
                lines.append('ยังไม่มีคำขอในรอบนี้')
        cancelled = [o for o in orders if o.status == 'cancelled']
        if cancelled and not live:
            c = cancelled[0]
            lines.append(f'คำขอล่าสุดถูกยกเลิก: {c.order_no}' + (f' · เหตุผล {c.cancel_reason}' if c.cancel_reason else ''))

    try:
        profiles = (
            UniformSizeProfile.query.filter_by(employee_code=user.employee_id)
            .order_by(UniformSizeProfile.category, UniformSizeProfile.style).limit(6).all()
        )
        if profiles:
            lines.append('ไซซ์ที่เคยสำรวจไว้: ' + ', '.join(
                f'{p.category}/{p.style} {p.size_label}' for p in profiles
            ))
    except Exception:
        pass

    lines.append(
        'วิธีเลือกชุด: เปิดแอปยูนิฟอร์ม → เลือกรูปแบบชุด (แพ็กเกจ) หรือเลือกทีละชิ้น → เลือกไซซ์ (ดู "คู่มือไซซ์" ได้) '
        '→ ตรวจตะกร้าไม่เกินโควตา → ส่งคำขอ → ติดตามสถานะที่ "ของฉัน"'
    )
    return '\n'.join(lines), cite


HELP_APP_IDS = ('oil', 'tide', 'kaizen', 'oil_sales', 'uniform', 'car', 'lms', 'skill', 'ai')
_STEP_WORDS = (
    'ยังไง', 'อย่างไร', 'วิธี', 'ขั้นตอน', 'ทำไง', 'ใช้ยังไง', 'คู่มือ', 'ทำอย่างไร',
    'คืออะไร', 'ใช้ทำอะไร', 'ทำอะไรได้', 'อธิบาย',
)


def _question_wants_steps(question):
    q = (question or '').lower()
    return any(w in q for w in _STEP_WORDS)


def _help_tokens(text):
    import re
    return set(re.findall(r'[a-z0-9]+|[\u0e00-\u0e7f]{2,}', (text or '').lower()))


def _help_block_text(block):
    kind = (block or {}).get('type')
    if kind == 'p':
        return block.get('text') or ''
    if kind == 'ul':
        return '\n'.join(f'- {e}' for e in (block.get('entries') or []))
    if kind == 'steps':
        lines = []
        for i, step in enumerate(block.get('entries') or [], 1):
            title = (step.get('title') or '').strip()
            body = (step.get('text') or '').strip()
            lines.append(f'{i}. {title}: {body}'.strip())
        return '\n'.join(lines)
    if kind == 'faq':
        lines = []
        for item in block.get('entries') or []:
            lines.append(f'ถาม: {item.get("q") or ""}\nตอบ: {item.get("a") or ""}')
        return '\n'.join(lines)
    if kind == 'callout':
        return f'{block.get("title") or ""}: {block.get("text") or ""}'.strip(': ')
    if kind == 'table':
        rows = [' | '.join(block.get('headers') or [])]
        rows.extend(' | '.join(str(c) for c in row) for row in (block.get('rows') or [])[:6])
        return '\n'.join(rows)
    return ''


def _help_section_text(section):
    parts = [section.get('summary') or '']
    for block in section.get('blocks') or []:
        if block.get('type') == 'figure':
            continue
        text = _help_block_text(block)
        if text:
            parts.append(text)
    return '\n'.join(p for p in parts if p).strip()


def tool_help_snippets(question, app_ids):
    """ดึงเฉพาะหัวข้อในคู่มือที่ตรงคำถาม ไม่ส่งคู่มือทั้งเล่ม"""
    from app.help_content import get_help_manual

    q_tokens = _help_tokens(question)
    per_app = 1 if len(app_ids) > 1 else 2
    budget = 1400 if len(app_ids) > 1 else 1800
    chunks, cites = [], []
    for app_id in app_ids[:2]:
        manual = get_help_manual(app_id)
        if not manual:
            continue
        ranked = []
        sections = manual.get('sections') or []
        for index, section in enumerate(sections):
            blob = _help_section_text(section)
            title_tokens = _help_tokens(section.get('title') or '')
            score = len(q_tokens & _help_tokens(blob)) + len(q_tokens & title_tokens) * 3
            if score <= 0 and index == 0:
                score = 0.1
            ranked.append((score, section, blob))
        ranked.sort(key=lambda item: -item[0])
        picked = [item for item in ranked if item[0] > 0][:per_app] or ranked[:1]
        lines = [f'[คู่มือแอป — {manual.get("name") or app_id}]']
        if manual.get('tagline'):
            lines.append(manual['tagline'])
        used = 0
        for _score, section, blob in picked:
            piece = f'## {section.get("title") or ""}\n{blob}'.strip()
            room = budget - used
            if room < 80:
                break
            if len(piece) > room:
                piece = piece[:room].rstrip() + '…'
            lines.append(piece)
            used += len(piece)
        tips = manual.get('tips') or []
        if tips and used < budget:
            tip = 'เคล็ดลับ: ' + ' · '.join(
                f'{(t.get("title") or "").strip()} {(t.get("text") or "").strip()}'.strip()
                for t in tips[:2]
            )
            lines.append(tip[:220])
        chunks.append('\n'.join(lines))
        cites.append({
            'type': 'guide',
            'title': f'คู่มือ {manual.get("name") or app_id}',
            'source': f'help:{app_id}',
        })
    return '\n\n'.join(chunks).strip(), cites


def _portal_app_names():
    """ชื่อแอปตามที่แอดมินตั้งใน Portal (fallback เป็นค่าเริ่มต้น)"""
    try:
        from app.portal_branding import get_all_portal_branding
        brands = get_all_portal_branding() or {}
        return {k: (v.get('name') or k) for k, v in brands.items()}
    except Exception:
        return {}


def tool_app_guide(user):
    names = _portal_app_names()
    oil = names.get('oil', 'สแกนรับน้ำมันพืช')
    tide = names.get('tide', 'น้ำขึ้นน้ำลง')
    kz = names.get('kaizen', 'TVOP SPARK Idea')
    sales = names.get('oil_sales', 'สั่งซื้อน้ำมัน')
    uf = names.get('uniform', 'ชุดยูนิฟอร์ม')
    car = names.get('car', 'จองรถบริษัท')
    lms = names.get('lms', 'เรียนรู้ออนไลน์')
    skill = names.get('skill', 'Skill Matrix')
    ai = names.get('ai', 'ผู้ช่วย AI')
    is_admin = bool(getattr(user, 'has_admin_access', False))

    text = f"""[คู่มือ Super App / HR Service Center — ทุกแอปใน Portal]
เข้าสู่ระบบด้วยบัญชีองค์กร แล้วเลือกแอปจากหน้า Portal (สามารถปักหมุดรายการโปรดได้)
กระดิ่งแจ้งเตือนมุมบนขวา แสดงสถานะจองรถ / น้ำมัน / LMS / ชุด ฯลฯ ของคุณเอง
โปรไฟล์ (รูปมุมขวา) = ดู/แก้ข้อมูลติดต่อของตนเอง · สลับโหมดมืดได้

แอปทั้งหมดใน Portal:
1) {oil}
   สวัสดิการน้ำมันพืช: สิทธิ์ 1 ครั้งต่อรอบ = 3 ขวด (สแกนครั้งเดียวได้ครบ)
   เปิดแอป → ดูว่าใช้สิทธิ์แล้วหรือยัง → ไปจุดรับที่เปิด → สแกน QR ในช่วงรอบ
   ถ้ามีสิทธิ์กรณีพิเศษ (แอดมินอนุมัติรอบที่ตกหล่น) สแกนได้นอกช่วงปกติ แต่ยังได้แค่ 1 ครั้งต่อรอบ
2) {tide}
   ดูตารางน้ำขึ้น-น้ำลงและสภาพทะเลตามสถานี (อ่าวไทย / อันดามัน) · เลือกสถานี · ดูกราฟคาดการณ์ · แจ้งเตือนน้ำสูง/ต่ำตามที่แอดมินตั้ง
   ไม่มีข้อมูลส่วนบุคคล — ใช้ได้ทุกคน
3) {kz}
   ส่งไอเดียปรับปรุงงาน (SPARK = Simplify · Productivity · Action · Result · Kaizen)
   เปิดแอป → ส่งไอเดีย → กรอกปัญหา/สาเหตุ/แนวทาง → ส่งหัวหน้า → ติดตามที่ "ของฉัน"
   คู่มือทุกแอปอยู่ที่เมนู "คู่มือ" บนแถบหลักของ Portal (แยกตามแอป + ส่งออก PDF)
4) {sales}
   สั่งซื้อน้ำมันราคาพนักงาน — เลือกสินค้า/แพ็ก → ชำระเงิน → อัปโหลดสลิป → รอแอดมินตรวจ → ไปรับตามรอบรับของ
5) {uf}
   เลือกเสื้อ/กางเกงตามโควตารอบที่เปิด → เลือกไซซ์ (มีคู่มือไซซ์) → ตรวจตะกร้า → ส่งคำขอ → ติดตามที่ "ของฉัน" จนรับชุด
6) {car}
   จองรถส่วนกลาง — เปิดปฏิทิน → เลือกวันเวลา → ระบุวัตถุประสงค์/ต้องการคนขับหรือไม่ → ส่งคำขอ → รอแอดมินอนุมัติ
   ดู/ยกเลิกการจองของตนเองได้ในแอป
7) {lms}
   เลือกหลักสูตรหรือเส้นทางเรียน → ลงทะเบียน → เรียนบทเรียน → ทำควิซ → ได้ใบประกาศ/เหรียญ
8) {skill}
   ดูผลประเมินสมรรถนะของตนเอง: เรดาร์, รายข้อ, ช่องว่าง, แผน IDP, ความพร้อมเลื่อนตำแหน่ง, ประวัติรอบ
   ดูอย่างเดียว — ไม่ประเมิน/แก้/ลบในระบบ คะแนนมาจาก Excel ที่ HR นำเข้า
   ถามคลัง JD ได้ เช่น "JD ของแผนก DSBI" / "JD-… มีหน้าที่อะไร" — เป็นข้อมูลตำแหน่ง ไม่ใช่คะแนนคนอื่น
9) {ai} (ตัวนี้)
   ถามสถานะของตนเองข้ามแอป, วิธีใช้แต่ละแอป, ค้นเอกสารที่แอดมินอัปโหลด, ถาม JD ตามหน่วยงาน
   ตอบได้เฉพาะข้อมูลของผู้ถามเอง (PDPA) — ถามข้อมูลคนอื่นหรือเรื่องอ่อนไหวจะถูกปฏิเสธและแนะนำให้ติดต่อ HR
   คู่มือการใช้งานทุกแอป (มุมผู้ใช้ + รูปหน้าจอ + PDF) เปิดจากเมนู "คู่มือ" บนแถบหลัก
"""
    if is_admin:
        text += (
            '\n10) Admin Portal — เปิดจากไทล์โล่ใน Portal (เฉพาะแอดมิน)\n'
            '    จัดการผู้ใช้, รอบน้ำมัน/QR, อนุมัติจองรถ, LMS, SPARK, ออเดอร์น้ำมัน, ยูนิฟอร์ม, '
            'นำเข้า Skill Matrix, น้ำขึ้นน้ำลง, ผู้ช่วย AI, ตั้งค่า Portal\n'
        )
    text += (
        '\nถามเจาะได้ เช่น "โควตาเหลือกี่ขวด" / "จองรถยังไง" / "น้ำขึ้นน้ำลงใช้ยังไง" / '
        '"ผล Skill Matrix ของฉัน" / "JD ของแผนก DSBI" / "สถานะชุดยูนิฟอร์ม" / "สรุปสถานะของฉันทั้งหมด"'
    )
    return text.strip(), [{'type': 'guide', 'title': 'คู่มือการใช้งานระบบ', 'source': 'app_guide'}]


def tool_tide(user):
    """น้ำขึ้นน้ำลง — คู่มือ + สถานี + การตั้งค่าปัจจุบัน (ไม่มีข้อมูลส่วนบุคคล)"""
    from app.models import get_setting
    from app.routes import TIDE_STATIONS

    lines = ['[เครื่องมือ: น้ำขึ้นน้ำลง — วิธีใช้และสถานี]']
    status = get_setting('tide_status', 'normal') or 'normal'
    if status == 'maintenance':
        msg = (get_setting('tide_maintenance_message', '') or '').strip()
        lines.append('สถานะแอป: ปิดปรับปรุงชั่วคราว' + (f' — {msg}' if msg else ''))
        lines.append('เมื่อเปิดอีกครั้ง เข้าได้จากไทล์ "น้ำขึ้นน้ำลง" ใน Portal')
        return '\n'.join(lines), [{'type': 'guide', 'title': 'น้ำขึ้นน้ำลง', 'source': 'tide'}]

    default_key = get_setting('tide_default_station', 'samut_prakan') or 'samut_prakan'
    default = TIDE_STATIONS.get(default_key) or TIDE_STATIONS.get('samut_prakan') or {}
    high = get_setting('tide_alert_high_threshold', '3.0')
    low = get_setting('tide_alert_low_threshold', '0.5')
    alert_hi = (get_setting('tide_alert_enabled', 'true') or 'true').lower() in ('1', 'true', 'yes')
    alert_lo = (get_setting('tide_alert_low_enabled', 'true') or 'true').lower() in ('1', 'true', 'yes')
    portal_alert = (get_setting('tide_portal_alert_enabled', 'true') or 'true').lower() in ('1', 'true', 'yes')

    lines += [
        f'สถานีเริ่มต้น: {default.get("name") or default_key} ({default.get("region") or "-"})',
        'แจ้งเตือนน้ำสูง: ' + (f'เปิด ที่ {high} ม.' if alert_hi else 'ปิด'),
        'แจ้งเตือนน้ำต่ำ: ' + (f'เปิด ที่ {low} ม.' if alert_lo else 'ปิด'),
        'แบนเนอร์บน Portal: ' + ('เปิด' if portal_alert else 'ปิด'),
    ]
    gulf = [v['short'] for v in TIDE_STATIONS.values() if v.get('region') == 'อ่าวไทย']
    andaman = [v['short'] for v in TIDE_STATIONS.values() if v.get('region') == 'ทะเลอันดามัน']
    if gulf:
        lines.append('สถานีอ่าวไทย: ' + ', '.join(gulf))
    if andaman:
        lines.append('สถานีอันดามัน: ' + ', '.join(andaman))
    lines.append(
        'วิธีใช้: เปิดแอปน้ำขึ้นน้ำลงจาก Portal (หรือแบนเนอร์น้ำบนหน้าแรก) → เลือกสถานี → '
        'ดูกราฟน้ำขึ้น-น้ำลงและคาดการณ์ → หากระบบเตือนน้ำสูง/ต่ำ ให้ปฏิบัติตามคำแนะนำความปลอดภัยของหน่วยงาน'
    )
    lines.append('หมายเหตุ: แอปนี้ไม่มีข้อมูลส่วนบุคคลของพนักงาน — เป็นข้อมูลสาธารณะด้านสิ่งแวดล้อม')
    return '\n'.join(lines), [{'type': 'guide', 'title': 'น้ำขึ้นน้ำลง', 'source': 'tide'}]


def tool_admin_guide(user):
    """คู่มือแอดมิน — เฉพาะผู้มีสิทธิ์ ไม่วางข้อมูลพนักงานคนอื่น"""
    if not getattr(user, 'has_admin_access', False):
        return '', []
    names = _portal_app_names()
    lines = [
        '[คู่มือ Admin Portal — สำหรับผู้ดูแล]',
        f'คุณเข้าสู่ระบบด้วยสิทธิ์ {user.role} — เปิด Admin Portal จากไทล์โล่ในหน้า Portal',
        'ห้ามให้บอทดึงหรือเล่าข้อมูลพนักงานคนอื่น (PDPA) แม้ผู้ถามจะเป็นแอดมิน — ให้ใช้หน้าแอดมินของแต่ละแอป',
        'เมนูหลักที่แอดมินใช้ได้ (ตามสิทธิ์ที่ถูกเปิด):',
        f'- ผู้ใช้: เพิ่ม/แก้บัญชี สิทธิ์แอป บังคับออกจากระบบ',
        f'- {names.get("oil", "น้ำมันพืช")}: เปิดรอบเบิก, QR จุดรับ, รายงานการเบิก, กรณีพิเศษ',
        f'- {names.get("car", "จองรถ")}: อนุมัติ/ปฏิเสธการจอง, จัดการรถและคนขับ',
        f'- {names.get("lms", "LMS")}: หลักสูตร บทเรียน ควิซ เส้นทางเรียน รายงานความคืบหน้า',
        f'- {names.get("kaizen", "SPARK")}: ตรวจไอเดีย, ตั้งค่าแบรนด์, แดชบอร์ดทีม (หัวหน้า JL≥7)',
        f'- {names.get("oil_sales", "สั่งซื้อน้ำมัน")}: สินค้า รอบขาย ตรวจสลิป รอบรับของ',
        f'- {names.get("uniform", "ยูนิฟอร์ม")}: รอบเลือกชุด แคตตาล็อก ยืนยันคำขอ',
        f'- {names.get("skill", "Skill Matrix")}: นำเข้า Excel เท่านั้น (ดูผล — ไม่แก้คะแนนในระบบ)',
        f'- {names.get("tide", "น้ำขึ้นน้ำลง")}: สถานีเริ่มต้น เกณฑ์แจ้งเตือน ปิดปรับปรุง',
        f'- {names.get("ai", "ผู้ช่วย AI")}: Knowledge Base, แหล่งข้อมูล, กติกา PDPA, คำถามแนะนำ',
        '- ตั้งค่า Portal: ชื่อ/โลโก้แอป, โหมดปิดปรับปรุงรายแอป, SSO/เข้าสู่ระบบ',
    ]
    return '\n'.join(lines), [{'type': 'guide', 'title': 'คู่มือแอดมิน', 'source': 'admin'}]


def tool_quick_overview(user):
    """Cross-app snapshot for questions like 'สรุปสถานะของฉัน'."""
    lines = ['[ภาพรวมสถานะของฉันข้ามแอป]']
    try:
        oil = _oil_claim_state(user)
        if oil['maintenance']:
            lines.append('น้ำมันพืช: ระบบปิดปรับปรุง')
        elif oil['claimed']:
            lines.append(
                f'น้ำมันพืช: ใช้สิทธิ์แล้ว ({oil["used_bottles"]} ขวด) · เหลือ 0'
                + (f' · รอบ {oil["period"].month_year}' if oil['period'] else '')
            )
        elif oil['period']:
            lines.append(
                f'น้ำมันพืช: ยังไม่ได้เบิก · เหลือ 1 ครั้ง ({oil["left_bottles"]} ขวด) · รอบ {oil["period"].month_year}'
                + (' · เปิดรับอยู่' if oil['can_scan'] else ' · นอกช่วงรับ')
            )
        else:
            lines.append(f'น้ำมันพืช: ไม่อยู่ในช่วงเปิดรับ · สิทธิ์รอบละ 1 ครั้ง ({oil["bottles"]} ขวด)')
    except Exception:
        pass
    try:
        pending_car = CarBooking.query.filter_by(user_id=user.id, status='pending').count()
        upcoming = CarBooking.query.filter(
            CarBooking.user_id == user.id,
            CarBooking.end_time >= datetime.now(),
            CarBooking.status == 'approved',
        ).count()
        lines.append(f'จองรถ: รออนุมัติ {pending_car} · อนุมัติแล้วที่จะถึง {upcoming}')
    except Exception:
        pass
    try:
        learning = LMSEnrollment.query.filter_by(user_id=user.id, status='in_progress').count()
        done = LMSEnrollment.query.filter_by(user_id=user.id, status='completed').count()
        lines.append(f'LMS: กำลังเรียน {learning} · จบแล้ว {done}')
    except Exception:
        pass
    try:
        open_orders = OilSalesOrder.query.filter(
            OilSalesOrder.user_id == user.id,
            OilSalesOrder.status.in_(['pending', 'reviewing', 'paid']),
        ).count()
        lines.append(f'ออเดอร์น้ำมัน: ค้างดำเนินการ {open_orders}')
    except Exception:
        pass
    try:
        kz = KaizenSubmission.query.filter_by(user_id=user.id).count()
        lines.append(f'Kaizen: ข้อเสนอทั้งหมด {kz}')
    except Exception:
        pass
    try:
        from app.uniform_routes import STATUS_LABELS, get_active_campaign
        camp = get_active_campaign()
        if camp:
            o = (
                UniformOrder.query.filter(
                    UniformOrder.user_id == user.id,
                    UniformOrder.campaign_id == camp.id,
                    UniformOrder.status != 'cancelled',
                ).order_by(UniformOrder.submitted_at.desc()).first()
            )
            lines.append(
                f'ยูนิฟอร์ม ({camp.title}): '
                + (f'{o.order_no} [{STATUS_LABELS.get(o.status, o.status)}]' if o else ('ยังไม่ได้ส่งคำขอ' + (' — รอบเปิดอยู่' if camp.is_open else '')))
            )
    except Exception:
        pass
    try:
        from app.skill_logic import find_employee_for_user, active_cycle, individual_dashboard
        emp = find_employee_for_user(user)
        cyc = active_cycle()
        if emp and cyc:
            s = individual_dashboard(emp, cyc)['summary']
            lines.append(
                f'Skill Matrix ({cyc.code}): บรรลุ {s["achievement"]}% · ผ่าน {s["pass"]}/{s["assessed"]} · '
                f'ต้องพัฒนา {s["develop"]} · วิกฤต {s["critical"]}'
            )
    except Exception:
        pass
    try:
        from app.models import get_setting
        from app.routes import TIDE_STATIONS
        key = get_setting('tide_default_station', 'samut_prakan') or 'samut_prakan'
        st = TIDE_STATIONS.get(key) or {}
        tide_status = get_setting('tide_status', 'normal') or 'normal'
        lines.append(
            'น้ำขึ้นน้ำลง: '
            + ('ปิดปรับปรุง' if tide_status == 'maintenance'
               else f'เปิดอยู่ · สถานีเริ่มต้น {st.get("short") or key}')
        )
    except Exception:
        pass
    return '\n'.join(lines), [{'type': 'db', 'title': 'ภาพรวมสถานะของฉัน', 'source': 'overview'}]
