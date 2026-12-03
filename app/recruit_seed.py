"""ข้อมูลตัวอย่างสำหรับเริ่มใช้ระบบรับสมัคร ใส่ครั้งเดียวเมื่อยังไม่มีตำแหน่ง"""
from datetime import datetime, timedelta

from app import db
from app.recruit_models import RecruitActivity, RecruitCandidate, RecruitInterview, RecruitRequisition


def seed_if_empty():
    if RecruitRequisition.query.first():
        return
    today = datetime.now().date()
    now = datetime.now().replace(minute=0, second=0, microsecond=0)

    specs = [
        ('REQ-2026-001', 'Production Engineer', 'Production', 'JL4', 3, today + timedelta(days=18), today - timedelta(days=40),
         'ดูแลไลน์ผลิต ปรับปรุง OEE และทำงานกับทีมซ่อมบำรุง'),
        ('REQ-2026-002', 'Cost Accountant', 'Finance', 'JL4', 1, today - timedelta(days=12), today - timedelta(days=44),
         'วิเคราะห์ต้นทุนการผลิตและปิดงบรายเดือน'),
        ('REQ-2026-003', 'Safety Manager', 'SHE', 'JL6', 1, today - timedelta(days=4), today - timedelta(days=50),
         'นำระบบความปลอดภัยโรงงานและรายงาน ISO'),
        ('REQ-2026-004', 'Electrical Technician', 'Engineering', 'JL3', 4, today + timedelta(days=28), today - timedelta(days=20),
         'ซ่อมบำรุงระบบไฟฟ้าและตู้คอนโทรล'),
        ('REQ-2026-005', 'Employer Branding Officer', 'Human Resources', 'JL4', 1, today + timedelta(days=6), today - timedelta(days=24),
         'สื่อสารภาพลักษณ์องค์กรและช่องทางรับสมัคร'),
        ('REQ-2026-006', 'Warehouse Supervisor', 'Logistics', 'JL5', 2, today + timedelta(days=21), today - timedelta(days=15),
         'ควบคุมคลังวัตถุดิบและสินค้าสำเร็จรูป'),
        ('REQ-2026-007', 'QC Inspector', 'Quality', 'JL3', 2, today + timedelta(days=30), today - timedelta(days=12),
         'ตรวจคุณภาพตามแผนสุ่มและบันทึกผล'),
        ('REQ-2026-008', 'Maintenance Technician', 'Engineering', 'JL2', 3, today + timedelta(days=16), today - timedelta(days=18),
         'บำรุงรักษาเชิงป้องกันของเครื่องจักร'),
    ]
    from app.recruit_service import DEFAULT_REQ_JD_MAP, sync_candidate_jd_matches
    reqs = {}
    for no, title, dept, jl, vacancy, target, opened, desc in specs:
        row = RecruitRequisition(
            req_no=no, jd_code=DEFAULT_REQ_JD_MAP.get(no), title=title, department=dept, jl=jl, vacancy=vacancy,
            recruiter='Recruitment Team', company='TVOP', description=desc,
            target_date=target, opened_on=opened, status='open',
            created_at=datetime.combine(opened, datetime.min.time()),
        )
        db.session.add(row)
        reqs[no] = row
    db.session.flush()

    people = [
        ('Kittipong W.', 'Production Engineer', 'REQ-2026-001', 'interview', 'JobThai', 3, 35000, 31000, 88, 84, 86,
         'B.Eng. Industrial Engineering KMUTL', '3.21', 'ABC Manufacturing', 'Production Engineer',
         'PLC, Lean, AutoCAD, OEE', 'วิศวกรผลิต 3 ปี ถนัด PLC และปรับปรุงประสิทธิภาพไลน์', 'valid', False),
        ('Supawadee P.', 'Cost Accountant', 'REQ-2026-002', 'screening', 'JobsDB', 2, 32000, 28000, 84, 0, 0,
         'บช.บ. จุฬาลงกรณ์มหาวิทยาลัย', '3.40', 'North Ledger', 'Accountant',
         'Costing, Excel, ERP', 'บัญชีต้นทุนโรงงาน 2 ปี', 'valid', False),
        ('Thanakorn S.', 'Safety Manager', 'REQ-2026-003', 'talent_pool', 'Referral', 5, 65000, 58000, 76, 70, 0,
         'วศ.บ. ความปลอดภัย', '2.90', 'Plant Safe Co.', 'Safety Officer',
         'ISO 45001, จป.วิชาชีพ', 'มีประสบการณ์โรงงาน แต่ระดับตำแหน่งยังไม่ถึงผู้จัดการ', 'valid', True),
        ('Pannipa N.', 'Employer Branding Officer', 'REQ-2026-005', 'shortlisted', 'Website', 4, 42000, 38000, 91, 0, 0,
         'นศ.บ. ประชาสัมพันธ์', '3.55', 'Brand House', 'Content Lead',
         'Content, LinkedIn, Campaign', 'ทำแคมเปญนายจ้างและคอนเทนต์องค์กร', 'valid', False),
        ('Anucha C.', 'Electrical Technician', 'REQ-2026-004', 'screening', 'JobThai', 6, 28000, 25000, 79, 0, 0,
         'ปวส. ไฟฟ้า', '', 'Factory Electric', 'Technician',
         'PLC, Motor, Panel', 'ช่างไฟฟ้าโรงงาน 6 ปี', 'pending', False),
        ('Narin K.', 'Production Engineer', 'REQ-2026-001', 'new', 'JobsDB', 1, 34000, 0, 82, 0, 0,
         'วศ.บ. อุตสาหการ', '3.10', '', '',
         'Lean, Excel', 'จบใหม่ มีสหกิจในโรงงานอาหาร', 'valid', False),
        ('Ploypailin S.', 'Cost Accountant', 'REQ-2026-002', 'new', 'JobsDB', 2, 32000, 27000, 78, 0, 0,
         'บช.บ.', '3.05', 'Local Books', 'Staff Accountant',
         'Excel, VAT', 'ใบสมัครค้างคัดกรองเกินกำหนด', 'valid', False),
        ('Sirinya R.', 'Safety Manager', 'REQ-2026-003', 'hired', 'Referral', 8, 48000, 45000, 93, 90, 88,
         'วท.ม. อาชีวอนามัย', '3.60', 'SHE Partner', 'Safety Manager',
         'ISO, Incident, Training', 'รับเข้าทำงานแล้ว เริ่มเดือนนี้', 'valid', False),
        ('Chayut P.', 'Electrical Technician', 'REQ-2026-004', 'offer', 'JobsDB', 7, 52000, 47000, 89, 86, 84,
         'วศ.บ. ไฟฟ้า', '3.15', 'Power Line', 'Supervisor',
         'High voltage, PLC', 'รอตอบรับข้อเสนอ เงินเดือนตามที่ตกลง', 'valid', False),
        ('Waranya T.', 'Production Engineer', 'REQ-2026-001', 'interview', 'Referral', 4, 65000, 60000, 86, 82, 80,
         'วศ.ม. อุตสาหการ', '3.45', 'Process Co.', 'Process Engineer',
         'Six Sigma, DOE', 'นัดสัมภาษณ์ผู้จัดการฝ่ายผลิต', 'valid', False),
        ('Manee J.', 'QC Inspector', 'REQ-2026-007', 'new', 'Website', 2, 22000, 20000, 80, 0, 0,
         'วท.บ. วิทยาศาสตร์', '3.00', 'Lab One', 'QC',
         'ISO 9001, Sampling', 'สมัครผ่านเว็บไซต์บริษัท', 'pending', False),
        ('Somchai D.', 'Warehouse Supervisor', 'REQ-2026-006', 'shortlisted', 'JobThai', 9, 38000, 35000, 85, 0, 0,
         'บธ.บ.', '2.80', 'Logi Plus', 'Warehouse Lead',
         'WMS, Forklift, 5S', 'คุมคลังวัตถุดิบมาก่อน', 'valid', False),
        ('Kittipong S.', 'Maintenance Technician', 'REQ-2026-008', 'screening', 'JobThai', 3, 24000, 22000, 74, 0, 0,
         'ปวส. เครื่องกล', '', 'Mech Shop', 'Technician',
         'PM, Bearing, Welding', 'ชื่อใกล้เคียงผู้สมัครอีกคน ระบบตั้งธงซ้ำให้ตรวจ', 'valid', True),
        ('Arisa P.', 'Employer Branding Officer', 'REQ-2026-005', 'interview', 'Referral', 3, 40000, 36000, 87, 83, 0,
         'นศ.บ.', '3.30', 'Media Lab', 'Social Lead',
         'TikTok, Design, Copy', 'พนักงานภายในแนะนำ', 'valid', False),
    ]
    created = {}
    for i, row in enumerate(people, 1):
        (name, title, req_no, stage, source, years, expect, current, match, hr, siiq,
         edu, gpa, company, job, skills, summary, pdpa, duplicate) = row
        req = reqs[req_no]
        created_at = now - timedelta(days=18 - i)
        hired_at = now - timedelta(days=3) if stage == 'hired' else None
        offer_salary = 50000 if stage == 'offer' else (48000 if stage == 'hired' else 0)
        cand = RecruitCandidate(
            code=f'CAN-2026-{i:04d}',
            full_name=name,
            email=name.split()[0].lower() + '@email.com',
            phone='08X-XXX-XXXX',
            location='Bangkok, Thailand',
            requisition_id=req.id,
            experience_years=years,
            expected_salary=expect,
            current_salary=current,
            source=source,
            stage=stage,
            education=edu,
            gpa=gpa,
            current_company=company,
            current_title=job or title,
            skills=skills,
            summary=summary,
            pdpa=pdpa,
            available_days=30,
            jd_match=match,
            score_hr=hr,
            score_siiq=siiq,
            is_duplicate=duplicate,
            offer_salary=offer_salary,
            offer_expires=(today + timedelta(days=9)) if stage == 'offer' else None,
            start_date=(today + timedelta(days=20)) if stage == 'hired' else None,
            created_at=created_at,
            last_activity_at=hired_at or (now - timedelta(days=max(0, 6 - (i % 5)))),
            hired_at=hired_at,
        )
        db.session.add(cand)
        created[name] = cand
    db.session.flush()

    for cand in created.values():
        db.session.add(RecruitActivity(
            candidate_id=cand.id, title='ได้รับใบสมัคร',
            detail=cand.source, happened_at=cand.created_at,
        ))
        if cand.stage != 'new':
            db.session.add(RecruitActivity(
                candidate_id=cand.id, title='ผ่านการคัดกรอง',
                happened_at=cand.created_at + timedelta(days=2),
            ))
        if cand.stage in ('interview', 'offer', 'hired'):
            db.session.add(RecruitActivity(
                candidate_id=cand.id, title='สัมภาษณ์ HR เสร็จแล้ว',
                happened_at=cand.last_activity_at - timedelta(days=4),
            ))
        if cand.stage == 'hired':
            db.session.add(RecruitActivity(
                candidate_id=cand.id, title='ตอบรับและเริ่มงาน',
                happened_at=cand.hired_at,
            ))

    kit = created['Kittipong W.']
    db.session.add(RecruitInterview(
        candidate_id=kit.id, requisition_id=kit.requisition_id,
        title='Manager Interview', starts_at=now.replace(hour=10) + timedelta(days=1),
        interviewer='Production Manager', place='ห้องประชุม A', status='scheduled',
    ))
    db.session.add(RecruitInterview(
        candidate_id=created['Waranya T.'].id, requisition_id=created['Waranya T.'].requisition_id,
        title='HR Interview', starts_at=now.replace(hour=14),
        interviewer='Recruitment Team', place='ออนไลน์', status='scheduled',
    ))
    db.session.add(RecruitInterview(
        candidate_id=created['Arisa P.'].id, requisition_id=created['Arisa P.'].requisition_id,
        title='HR Interview', starts_at=now - timedelta(days=2),
        interviewer='HR Manager', place='ห้องประชุม B', status='scheduled',
    ))
    db.session.commit()
    sync_candidate_jd_matches()
