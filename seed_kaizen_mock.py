"""Seed detailed sample Kaizen submissions + realistic before/after mock photos for Administrator."""
import os
import uuid
from datetime import datetime, timedelta

from dotenv import load_dotenv

load_dotenv()

from PIL import Image, ImageDraw, ImageFont, ImageFilter

from app import create_app, db
from app.models import User, KaizenCategory, KaizenSubmission, KaizenPhoto

UPLOAD_ROOT = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), 'app', 'static', 'uploads', 'kaizen'
)
PHOTO_SIZE = (960, 640)

MOCK_SUBMISSIONS = [
    {
        'code_suffix': '0001',
        'scene': 'warehouse',
        'category_name': 'Efficiency / ประสิทธิภาพ',
        'title': 'จัดระเบียบพื้นที่เก็บอะไหล่หน้างาน — ลด Motion Waste',
        'location': 'คลังอะไหล่ ชั้น 1 โซน B (ใกล้ไลน์ประกอบ)',
        'submitter_department': 'Production',
        'submitter_position': 'Production Supervisor',
        'waste_type': 'motion',
        'status': 'pending',
        'points': 0,
        'days_ago': 2,
        'problem_date_offset': 5,
        'problem_statement': (
            'พนักงานหน้างานใช้เวลาเฉลี่ย 8–12 นาทีต่อครั้งในการเดินค้นหาอะไหล่ที่คลังชั้น 1 '
            'โดยเฉพาะช่วงเปลี่ยน model มีการหยิบผิดประเภท 2–3 ครั้ง/สัปดาห์\n\n'
            'สังเกตจาก Time Study 5 วันพบว่า:\n'
            '• การเดินวนไปมา (extra walking) คิดเป็น 45% ของเวลาทั้งหมด\n'
            '• อะไหล่ที่ใช้บ่อย (A-item) ถูกเก็บไว้ลึกในโซน C\n'
            '• ไม่มีป้ายบอกตำแหน่ง ทำให้พนักงานใหม่ใช้เวลานานเป็นพิเศษ'
        ),
        'root_cause': (
            '1) ไม่มีมาตรฐาน 5S และการจัดเก็บตามความถี่การใช้งาน (ABC classification)\n'
            '2) ไม่มี Visual Management — ไม่มีป้าย สีพื้นที่ หรือ floor marking\n'
            '3) ไม่มีการ review layout คลังเป็นระยะหลังเปลี่ยน product mix\n'
            '4) ขาด SOP การจัดเก็บหลังรับอะไหล่เข้าใหม่'
        ),
        'improvement_desc': (
            'แผนปรับปรุง 3 สัปดาห์:\n\n'
            'สัปดาห์ 1 — Sort & Set:\n'
            '• แยกอะไหล่ A/B/C ตามความถี่ใช้งาน 30 วัน\n'
            '• ย้าย A-item ไว้ชั้น eye-level โซน B ใกล้ทางเข้า\n'
            '• ทิ้ง/แยกอะไหล่ที่ไม่ใช้แล้ว (red tag)\n\n'
            'สัปดาห์ 2 — Visual Control:\n'
            '• ติดป้ายชื่อ + รหัสอะไหล่ + Min/Max stock\n'
            '• ทำ shadow board สำหรับเครื่องมือที่ใช้บ่อย\n'
            '• กำหนด one-way walk path ด้วย tape สีเหลือง\n\n'
            'สัปดาห์ 3 — Sustain:\n'
            '• ตรวจ 5S audit ทุกศุกร์ 15 นาที\n'
            '• อบรมพนักงานใหม่ 30 นาทีก่อนลงหน้างาน'
        ),
        'expected_result': (
            '• ลดเวลาเดินหาและหยิบอะไหล่จาก 10 นาที → ไม่เกิน 4 นาที (ลด 60%)\n'
            '• ลดการหยิกผิดประเภทจาก 2–3 ครั้ง/สัปดาห์ → 0 ครั้ง\n'
            '• เพิ่ม OEE ของไลน์ประกอบ 0.5–1%\n'
            '• ประหยัด labor cost ประมาณ 12 ชม./เดือน'
        ),
        'actual_result': None,
        'admin_comment': None,
    },
    {
        'code_suffix': '0002',
        'scene': 'machine',
        'category_name': 'Quality / คุณภาพ',
        'title': 'ลดของเสียจากการตั้งค่าเครื่องจักรผิด — Shift Handover Checklist',
        'location': 'ไลน์ผลิต A / Machine #3, #4',
        'submitter_department': 'Production',
        'submitter_position': 'Process Engineer',
        'waste_type': 'defect',
        'status': 'approved',
        'points': 75,
        'days_ago': 8,
        'problem_date_offset': 14,
        'problem_statement': (
            'Defect rate ของไลน์ A สูงขึ้นชัดเจนในช่วง 2 ชั่วโมงแรกหลังเปลี่ยนกะ (06:00 และ 14:00) '
            'จากค่าเฉลี่ย 0.8% เป็น 2.1% — สูงกว่าช่วงกลางกะเกือบ 3 เท่า\n\n'
            'ของเสียที่พบส่วนใหญ่เป็น:\n'
            '• รอยขีดข่วนผิว (scratch defect) 35%\n'
            '• ขนาดไม่ตรง spec (dimension out) 40%\n'
            '• อื่นๆ 25%\n\n'
            'Pareto analysis ชี้ว่า 80% เกิดหลัง changeover หรือเปลี่ยนกะ'
        ),
        'root_cause': (
            'Why-Why Analysis (5 Why):\n'
            '1. ทำไม defect สูงหลังเปลี่ยนกะ? → ค่า setting เครื่องไม่ตรง\n'
            '2. ทำไม setting ไม่ตรง? → กะใหม่ไม่ได้ verify ค่าก่อน start\n'
            '3. ทำไมไม่ verify? → ไม่มี checklist ส่งมอบกะ\n'
            '4. ทำไมไม่มี checklist? → ไม่เคย standardize หลัง expansion ไลน์\n'
            '5. ทำไมไม่ standardize? → ขาด OPL และ ownership ของหัวหน้ากะ\n\n'
            'สรุป: ไม่มี standardized work สำหรับ shift handover'
        ),
        'improvement_desc': (
            '1) ออกแบบ Shift Handover Checklist (A4 1 แผ่น ติดหน้าเครื่อง):\n'
            '   • Temperature / Pressure / Speed setpoint\n'
            '   • จำนวนของเสียค้างจากกะก่อน\n'
            '   • Abnormal ที่ต้อง follow up\n'
            '   • Sign-off ผู้ส่ง + ผู้รับ กะ\n\n'
            '2) จัดทำ One-Point Lesson (OPL) 15 นาที อบรมทุกกะ\n\n'
            '3) หัวหน้ากะ verify checklist ก่อน start production 100%\n\n'
            '4) ติด KPI board แสดง defect rate รายกะ — review ทุก daily meeting'
        ),
        'expected_result': (
            '• Defect rate ช่วง 2 ชม.แรกหลังเปลี่ยนกะ: จาก 2.1% → ≤ 1.0%\n'
            '• Overall defect rate ไลน์ A: จาก 1.2% → ≤ 0.9%\n'
            '• ลด scrap cost ประมาณ 18,000 บาท/เดือน\n'
            '• ลด rework man-hour 8 ชม./เดือน'
        ),
        'actual_result': None,
        'admin_comment': (
            'ไอเดียมีความเป็นไปได้สูง มี data รองรับชัดเจน (Pareto + 5 Why) '
            'แนะนำ pilot ที่ Machine #3 ก่อน 2 สัปดาห์ แล้วขยายไป #4 หากผลลัพธ์เป็นไปตาม target '
            'ให้คะแนน 75/100 — รอ follow-up ผลจริงหลัง pilot'
        ),
    },
    {
        'code_suffix': '0003',
        'scene': 'document',
        'category_name': '5S / ความสะอาด',
        'title': 'ปรับปรุงระบบจัดเก็บเอกสาร ISO — Digital Index + Naming Standard',
        'location': 'ห้องเอกสาร QA ชั้น 2 / ISO Document Room',
        'submitter_department': 'Quality Assurance',
        'submitter_position': 'QA Document Controller',
        'waste_type': 'waiting',
        'status': 'implemented',
        'points': 85,
        'days_ago': 21,
        'problem_date_offset': 30,
        'problem_statement': (
            'การเตรียมเอกสารสำหรับ ISO audit (internal & external) ใช้เวลาเฉลี่ย 2 วันทำงาน '
            '(16 ชม.) ต่อครั้ง โดยทีม QA 2 คนต้องค้นหาเอกสารจากแฟ้มกระดาษ 450+ เล่ม\n\n'
            'Pain points:\n'
            '• ค้นหาเอกสารที่ถูก revise ไม่เจอ 30–45 นาที/ฉบับ\n'
            '• มี controlled copy กับ uncontrolled copy ปนกัน\n'
            '• ไม่มี master list ที่ update real-time\n'
            '• External audit ครั้งก่อนพบ NC 1 ข้อเรื่อง document control'
        ),
        'root_cause': (
            '• เอกสารเก็บเป็น hard copy อย่างเดียว ไม่มี digital index\n'
            '• ไม่มี naming convention มาตรฐาน (แต่ละคนตั้งชื่อไฟล์/แฟ้มต่างกัน)\n'
            '• ไม่มีการ review เอกสารที่ obsolete ออกจาก shelf เป็นระยะ\n'
            '• ขาด document controller role ที่ชัดเจน — ทุกคนหยิบเก็บได้'
        ),
        'improvement_desc': (
            'Phase 1 (Week 1–2): Sort & Index\n'
            '• คัดแยกเอกสาร active / obsolete / archive\n'
            '• สร้าง Master Document List ใน Excel/SharePoint\n'
            '• กำหนด naming: [DEPT]-[DOC-TYPE]-[REV]-[YYYYMMDD]\n\n'
            'Phase 2 (Week 3–4): Digital Backup\n'
            '• Scan เอกสารที่ใช้บ่อย (Top 80 ฉบับ) เป็น PDF\n'
            '• เก็บใน shared drive พร้อม access control\n'
            '• ติด QR code บนแฟ้มเชื่อมไป digital copy\n\n'
            'Phase 3 (Week 5+): Sustain\n'
            '• Monthly document audit ทุกวันที่ 1\n'
            '• อบรมทีม QA + process owner 2 ชม.'
        ),
        'expected_result': (
            '• เวลาเตรียมเอกสาร audit: จาก 2 วัน → ≤ 4 ชม.\n'
            '• ลด NC ด้าน document control เป็น 0\n'
            '• พนักงานค้นหาเอกสารได้ภายใน 3 นาที/ฉบับ\n'
            '• ลด Waiting waste ประมาณ 24 man-hour/audit cycle'
        ),
        'actual_result': (
            'ผลหลังนำไปใช้ 1 เดือน (Internal Audit มิ.ย. 2026):\n'
            '• เวลาเตรียมเอกสาร: 3.5 ชม. (ลด 78%) ✓\n'
            '• ค้นหาเอกสารเฉลี่ย: 2.5 นาที/ฉบับ ✓\n'
            '• NC document control: 0 ข้อ ✓\n'
            '• Scan แล้ว 92 ฉบับ (เกิน target 80 ฉบับ)\n'
            '• ขยายแนวทางไป HR Document Room แล้ว (pending)'
        ),
        'admin_comment': (
            'ผลลัพธ์เกิน target ยอดเยี่ยม — นำไปใช้แล้วและ sustain ได้จริง '
            'เหมาะเป็น Best Practice แชร์ใน Kaizen Sharing Session '
            'คะแนน 85/100'
        ),
    },
    {
        'code_suffix': '0004',
        'scene': 'safety',
        'category_name': 'Safety / ความปลอดภัย',
        'title': 'จัดตั้ง PPE Station มาตรฐานหน้าไลน์ผลิต — ลด Near Miss จากการไม่ใส่อุปกรณ์',
        'location': 'ไลน์ผลิต B / Zone 2 — จุดเข้างาน Operator',
        'submitter_department': 'Safety & Environment',
        'submitter_position': 'Safety Officer',
        'waste_type': 'defect',
        'status': 'approved',
        'points': 72,
        'days_ago': 5,
        'problem_date_offset': 12,
        'problem_statement': (
            'ช่วง 3 เดือนที่ผ่านมา มี Near Miss ที่เกี่ยวกับ PPE สะสม 11 ครั้ง ในไลน์ B Zone 2\n\n'
            'รายละเอียดที่พบ:\n'
            '• ไม่สวม safety glasses ขณะ cleaning machine 4 ครั้ง\n'
            '• ถุงมือชำรุดแต่ยังใช้งาน 3 ครั้ง\n'
            '• ไม่มี cut-resistant glove ใกล้จุดทำงาน — ต้องเดินไปคลัง 80 m\n'
            '• PPE เก่า/ใหม่ปนกันในตู้เดียว ไม่มี label วันหมดอายุ\n\n'
            'STOP card observation: 23% ของ operator ไม่ผ่าน PPE check ก่อน start'
        ),
        'root_cause': (
            '1) ไม่มี Standard PPE Station — อุปกรณ์กระจายหลายจุดไม่ครบ\n'
            '2) ไม่มี Visual Standard ว่า PPE แต่ละประเภทต้องมีอะไรบ้าง\n'
            '3) ขาด daily inspection ของหัวหน้ากะ\n'
            '4) ตู้ PPE ไม่มี shadow board ทำให้ของหายไม่รู้ทันที\n'
            '5) ไม่มีระบบ reorder point — ของหมดแล้ว operator ข้ามการใส่'
        ),
        'improvement_desc': (
            'Kaizen Week — Safety Focus:\n\n'
            'Day 1–2: ออกแบบ PPE Station Layout\n'
            '• Shadow board สำหรับ glasses, gloves (3 sizes), ear plug, cut glove\n'
            '• ป้ายภาพ Before/After แสดงวิธีสวมที่ถูกต้อง\n'
            '• QR code ลิงก์ SOP PPE 1 หน้า\n\n'
            'Day 3: ติดตั้ง + Label\n'
            '• สีเขียว = พร้อมใช้ / สีแดง = รอเติม stock\n'
            '• Min/Max stock card ติดหน้าตู้\n\n'
            'Day 4–5: Training + Audit\n'
            '• Toolbox talk 15 นาทีทุกกะ\n'
            '• Leader standard work: check PPE station ทุก start shift\n'
            '• Safety walk ทุกวันพุธ 10:00'
        ),
        'expected_result': (
            '• Near Miss ด้าน PPE: จาก 11 ครั้ง/3 เดือน → 0 ครั้ง/3 เดือน\n'
            '• STOP card compliance: จาก 77% → ≥ 95%\n'
            '• เวลาเดินหา PPE: จาก 3–5 นาที → ≤ 30 วินาที\n'
            '• Zero recordable injury จาก PPE non-compliance'
        ),
        'actual_result': None,
        'admin_comment': (
            'แนวทางชัดเจน วัดผลได้ มี visual management ครบ '
            'แนะนำขยายไป Zone 1 และ Zone 3 หลัง pilot 2 สัปดาห์ '
            'คะแนน 72/100'
        ),
    },
    {
        'code_suffix': '0005',
        'scene': 'energy',
        'category_name': 'Cost / ลดต้นทุน',
        'title': 'ลดการสูญเสียลมอัด — Tag & Fix Air Leak ทั่วโรงงาน',
        'location': 'โรงงาน Block C — ระบบ Compressed Air ชั้น 1',
        'submitter_department': 'Maintenance',
        'submitter_position': 'Utility Engineer',
        'waste_type': 'overprocessing',
        'status': 'implemented',
        'points': 88,
        'days_ago': 18,
        'problem_date_offset': 25,
        'problem_statement': (
            'ค่าไฟ compressor สูงผิดปกติ 18% เมื่อเทียบกับเดือนเดียวกันปีก่อน '
            '(จาก 142,000 → 167,500 บาท/เดือน)\n\n'
            'Ultrasonic leak survey พบ:\n'
            '• รอยรั่วที่ coupling/fitting 47 จุด\n'
            '• Hose ชำรุด 12 จุด\n'
            '• Blow gun เปิดค้างหลังเลิกงาน 8 จุด\n'
            '• Pressure drop ไม่สม่ำเสมอใน Block C\n\n'
            'Leak load ประมาณ 28% ของ capacity compressor #2'
        ),
        'root_cause': (
            '• ไม่มี leak detection program เป็นระยะ\n'
            '• Operator ไม่รู้ว่า blow gun เปิดค้าง = waste สูง\n'
            '• Fitting เก่าไม่ได้เปลี่ยนตาม PM schedule\n'
            '• ไม่มี tag สีแดงสำหรับจุดรั่วที่รอซ่อม\n'
            '• ขาด KPI ติดตาม kWh/compressed air ต่อ unit output'
        ),
        'improvement_desc': (
            'Air Leak Kaizen Blitz (5 วัน):\n\n'
            '1) Tag ทุกจุดรั่วด้วย red tag + รหัสตำแหน่ง\n'
            '2) จัด priority: Critical (เปิดค้าง) → Major (coupling) → Minor\n'
            '3) Maintenance team ซ่อม 47 จุดใน 3 วัน\n'
            '4) ติด auto shut-off valve ที่ blow gun 8 จุด\n'
            '5) ติด sub-meter ที่ Block C วัด kWh รายสัปดาห์\n'
            '6) OPL: "ปิดลมเมื่อไม่ใช้" ติดทุกจุดใช้งาน\n'
            '7) Quarterly leak audit ทุกไตรมาส'
        ),
        'expected_result': (
            '• ลด leak load จาก 28% → ≤ 8%\n'
            '• ค่าไฟ compressor ลด 12–15% (≈ 20,000 บาท/เดือน)\n'
            '• CO₂ ลด ≈ 4.2 ตัน/ปี\n'
            '• Payback period < 2 เดือน (ค่า tag + fitting)'
        ),
        'actual_result': (
            'ผลหลัง 1 เดือน:\n'
            '• Leak load: 7.5% ✓\n'
            '• ค่าไฟ compressor: ลด 14.2% (ประหยัด 23,785 บาท) ✓\n'
            '• ซ่อมครบ 47/47 จุด ✓\n'
            '• ขยาย audit ไป Block A แล้ว'
        ),
        'admin_comment': (
            'ROI ชัดเจน มีตัวเลขก่อน-หลังครบ '
            'Best practice ด้าน Energy Kaizen — คะแนน 88/100'
        ),
    },
    {
        'code_suffix': '0006',
        'scene': 'environment',
        'category_name': 'Environment / สิ่งแวดล้อม',
        'title': 'แยกขยะ 3 ประเภทหน้างาน — Color Code Bin + ลด Mixed Waste',
        'location': 'Canteen & Production Floor — จุดทิ้งขยะ 12 จุด',
        'submitter_department': 'HR & Admin',
        'submitter_position': 'Facility Coordinator',
        'waste_type': 'inventory',
        'status': 'pending',
        'points': 0,
        'days_ago': 1,
        'problem_date_offset': 4,
        'problem_statement': (
            'Waste audit รายเดือนพบ mixed waste 68% ของถังขยะทั่วไป\n'
            'ทำให้ค่าจัดการขยะพิเศษสูง และไม่ผ่าน customer audit ด้าน environment\n\n'
            'Breakdown ปัจจุบัน:\n'
            '• General waste 45%\n'
            '• Recyclable (PET, กระดาษ, โลหะ) ปน general 35%\n'
            '• Hazardous (สี, ทินเนอร์, ถุงมือปนน้ำมัน) ปน 8%\n'
            '• Organic 12%\n\n'
            '12 จุดทิ้งขยะ — มีถังเดียว ไม่มีป้ายภาพ'
        ),
        'root_cause': (
            '• ไม่มี color code standard (ISO 14001 waste segregation)\n'
            '• พนักงานไม่รู้ว่าขยะแต่ละชนิดทิ้งถังไหน\n'
            '• ไม่มีจุดทิ้ง hazardous แยกใกล้หน้างาน\n'
            '• ขาด champion ต่อ zone ที่ follow up การแยกขยะ\n'
            '• ไม่มี KPI recycling rate'
        ),
        'improvement_desc': (
            'Waste Segregation Kaizen:\n\n'
            '1) ออกแบบ 3-bin system:\n'
            '   🟢 Recyclable (PET, กระดาษ, กล่อง)\n'
            '   🟡 General (non-recyclable)\n'
            '   🔴 Hazardous (สี, chemical, oily rag)\n\n'
            '2) ติดป้ายภาพ + ตัวอย่างของจริงบนฝาถัง\n'
            '3) เปลี่ยนถัง 12 จุด + จุด hazardous 3 จุดใหม่\n'
            '4) อบรม 30 นาที + quiz 5 ข้อ ทุกคน\n'
            '5) Waste champion ตรวจทุกศุกร์ + แจ้ง scoreboard\n'
            '6) ติด recycling rate KPI ที่ entrance board'
        ),
        'expected_result': (
            '• Mixed waste: จาก 68% → ≤ 15%\n'
            '• Recycling rate: จาก 22% → ≥ 55%\n'
            '• ลดค่าจัดการขยะ 8,000–12,000 บาท/เดือน\n'
            '• ผ่าน customer environment audit 100%'
        ),
        'actual_result': None,
        'admin_comment': None,
    },
    {
        'code_suffix': '0007',
        'scene': 'workstation',
        'category_name': 'Efficiency / ประสิทธิภาพ',
        'title': 'ลด Overproduction — ปรับ Batch Size ตาม Takt Time จริง',
        'location': 'Assembly Line 2 / Workstation WS-07 ถึง WS-12',
        'submitter_department': 'Production',
        'submitter_position': 'Line Leader',
        'waste_type': 'overproduction',
        'status': 'approved',
        'points': 68,
        'days_ago': 11,
        'problem_date_offset': 18,
        'problem_statement': (
            'Workstation WS-07 ถึง WS-12 ผลิต batch 50 ชิ้น/ครั้ง แต่ takt time จริงต้องการ 20 ชิ้น\n'
            'ทำให้ WIP ค้างหน้างาน 80–120 ชิ้น ตลอดเวลา\n\n'
            'ผลกระทบ:\n'
            '• พื้นที่ floor space ถูก WIP กิน 35%\n'
            '• ของเสียจาก scratch ขณะ transport WIP สูงขึ้น 0.4%\n'
            '• Operator ทำงานเร่งเพื่อ clear WIP ส่งต่อไลน์\n'
            '• FIFO ไม่เป็นไปตามจริง — ชิ้นเก่าค้างล่างกอง'
        ),
        'root_cause': (
            '• Batch size ตั้งจาก capacity เครื่อง ไม่ได้ sync กับ takt\n'
            '• ไม่มี heijunka box / kanban จำกัด WIP\n'
            '• Changeover นาน จึงผลิต batch ใหญ่เพื่อลด setup\n'
            '• ไม่มี visual WIP limit ที่แต่ละ workstation\n'
            '• KPI เน้น output ชิ้น/กะ มากกว่า flow'
        ),
        'improvement_desc': (
            '1) คำนวณ takt time ใหม่: 58 วินาที/ชิ้น → ideal batch = 20\n'
            '2) ติด WIP limit board สีแดงเมื่อเกิน 25 ชิ้น\n'
            '3) SMED ลด changeover จาก 45 นาที → 22 นาที\n'
            '4) ใช้ kanban card 2-bin ระหว่าง WS-07 ↔ WS-09\n'
            '5) ปรับ KPI เป็น flow efficiency + defect rate\n'
            '6) Daily stand-up review WIP ทุก 08:15'
        ),
        'expected_result': (
            '• WIP ค้าง: จาก 80–120 → ≤ 30 ชิ้น\n'
            '• Floor space ว่างเพิ่ม 25%\n'
            '• Scratch defect ลด 0.4% → ≤ 0.1%\n'
            '• Lead time ลด 18%'
        ),
        'actual_result': None,
        'admin_comment': (
            'Lean concept ถูกต้อง ควร pilot WS-07 ก่อน 1 สัปดาห์ '
            'แล้วค่อยขยาย — คะแนน 68/100'
        ),
    },
    {
        'code_suffix': '0008',
        'scene': 'logistics',
        'category_name': 'Efficiency / ประสิทธิภาพ',
        'title': 'ปรับ Milk Run Route ภายในโรงงาน — ลด Transportation Waste',
        'location': 'Block A → Block C / Internal Material Route',
        'submitter_department': 'Logistics',
        'submitter_position': 'Material Handler Lead',
        'waste_type': 'transportation',
        'status': 'implemented',
        'points': 80,
        'days_ago': 25,
        'problem_date_offset': 35,
        'problem_statement': (
            'การขนส่ง material ภายในโรงงานใช้ forklift 12 คัน วิ่งไม่เป็น route\n'
            'Spaghetti chart พบว่า รถวิ่งซ้ำเส้นทาง 340 km/สัปดาห์ (เกินจำเป็น 40%)\n\n'
            'Pain points:\n'
            '• Material handler เรียกรถ ad-hoc ผ่าน radio — ไม่มี schedule\n'
            '• รอ material 15–25 นาที/ครั้ง (Waiting waste)\n'
            '• Near miss รถส่งของ 2 ครั้ง/เดือน ที่ทางแยก\n'
            '• Empty return trip 55% ของทุก trip'
        ),
        'root_cause': (
            '• ไม่มี fixed milk run route และ time window\n'
            '• ไม่มี load plan — รถวิ่งครั้งละ 1 pallet\n'
            '• ทางเดินรถและคนเดินปนกัน 4 จุด\n'
            '• ไม่มี milk run board แสดง ETA\n'
            '• KPI เน้น "ส่งเร็ว" ไม่เน้น "ส่งรวม trip"'
        ),
        'improvement_desc': (
            'Milk Run Kaizen:\n\n'
            '1) ออกแบบ 3 fixed routes (A→C, B→C, A→B) ทุก 30 นาที\n'
            '2) ติด milk run board + LED ETA ที่ 6 จุดรับของ\n'
            '3) กำหนด max load 3 pallet/trip\n'
            '4) ทำ one-way lane + floor marking สีเหลือง\n'
            '5) ลด forklift active จาก 12 → 8 คัน\n'
            '6) Train material handler ใช้ pull system แทน call ad-hoc'
        ),
        'expected_result': (
            '• ระยะทางวิ่ง: ลด 40% (340 → 204 km/สัปดาห์)\n'
            '• Waiting material: จาก 15–25 นาที → ≤ 8 นาที\n'
            '• Near miss: 0 ครั้ง/เดือน\n'
            '• ลด diesel cost ≈ 9,500 บาท/เดือน'
        ),
        'actual_result': (
            'ผล 6 สัปดาห์:\n'
            '• ระยะทาง: ลด 38% ✓\n'
            '• Waiting: เฉลี่ย 7 นาที ✓\n'
            '• Near miss: 0 ✓\n'
            '• Forklift ใช้ 8 คัน peak, 6 คัน off-peak ✓'
        ),
        'admin_comment': 'นำไปใช้แล้ว sustain ดี — คะแนน 80/100',
    },
    {
        'code_suffix': '0009',
        'scene': 'training',
        'category_name': 'Other / อื่นๆ',
        'title': 'Skills Matrix + Cross-Training — ลด Unused Talent & Single Point of Failure',
        'location': 'HR Training Room / Production Floor ทุกไลน์',
        'submitter_department': 'Human Resources',
        'submitter_position': 'HR Development Specialist',
        'waste_type': 'unused_talent',
        'status': 'rejected',
        'points': 0,
        'days_ago': 14,
        'problem_date_offset': 20,
        'problem_statement': (
            '74% ของ operator ทำได้เฉพาะ 1 workstation — เมื่อคนขาด ไลน์หยุด\n'
            'ใน Q1 2026 มี downtime จาก manpower 47 ชม. (≈ 156,000 บาท)\n\n'
            'Skills gap analysis:\n'
            '• 3+ skills: 8 คน (6%)\n'
            '• 2 skills: 42 คน (32%)\n'
            '• 1 skill: 82 คน (62%)\n'
            '• ไม่มี skills matrix update มา 18 เดือน\n'
            '• OJT ไม่มี checklist มาตรฐาน'
        ),
        'root_cause': (
            '• ไม่มี skills matrix ที่ visible และ update สม่ำเสมอ\n'
            '• ไม่มี incentive สำหรับ cross-training\n'
            '• Line leader ไม่ปล่อยคนไป train เพราะกลัว output ลด\n'
            '• OJT ขึ้นกับ senior คนเดียว — ไม่ repeatable\n'
            '• HR ไม่มี training calendar รายไตรมาส'
        ),
        'improvement_desc': (
            '1) สร้าง Skills Matrix digital (Excel → SharePoint)\n'
            '   Level 1 = observe, 2 = do with help, 3 = independent, 4 = trainer\n'
            '2) Target: ทุกคน ≥ 3 skills ภายใน 6 เดือน\n'
            '3) OJT checklist 1 หน้า/workstation × 12 WS\n'
            '4) Cross-training slot 2 ชม./สัปดาห์ ใน off-peak\n'
            '5) Skill allowance +50 บาท/วัน เมื่อ certified level 3\n'
            '6) Monthly skills review ใน production meeting'
        ),
        'expected_result': (
            '• Downtime จาก manpower: จาก 47 ชม./Q → ≤ 15 ชม./Q\n'
            '• Operator ≥ 3 skills: จาก 6% → ≥ 50%\n'
            '• OJT time ลด 30% ด้วย standard checklist\n'
            '• Employee engagement score +10%'
        ),
        'actual_result': None,
        'admin_comment': (
            'แนวคิดดี แต่ skill allowance ต้องผ่าน HR policy & budget approval ก่อน '
            'ขอให้ revise โดยตัด allowance ออก ใช้ recognition program แทน แล้วส่งใหม่ '
            'สถานะ: ปฏิเสธ (รอ resubmit)'
        ),
    },
]


def _load_font(size, bold=False):
    candidates = [
        'C:/Windows/Fonts/segoeuib.ttf' if bold else 'C:/Windows/Fonts/segoeui.ttf',
        'C:/Windows/Fonts/tahomabd.ttf' if bold else 'C:/Windows/Fonts/tahoma.ttf',
        '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf' if bold else '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',
    ]
    for path in candidates:
        if os.path.isfile(path):
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                pass
    return ImageFont.load_default()


def _gradient_bg(w, h, top, bottom):
    img = Image.new('RGB', (w, h))
    draw = ImageDraw.Draw(img)
    for y in range(h):
        t = y / max(h - 1, 1)
        r = int(top[0] + (bottom[0] - top[0]) * t)
        g = int(top[1] + (bottom[1] - top[1]) * t)
        b = int(top[2] + (bottom[2] - top[2]) * t)
        draw.line([(0, y), (w, y)], fill=(r, g, b))
    return img


def _add_photo_overlay(img, badge_text, badge_color, caption):
    """Banner + vignette for photo-like finish."""
    w, h = img.size
    overlay = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.rectangle([0, 0, w, 52], fill=(*badge_color, 210))
    od.text((18, 14), badge_text, fill=(255, 255, 255), font=_load_font(22, bold=True))
    if caption:
        od.text((18, h - 36), caption, fill=(255, 255, 255, 220), font=_load_font(16))
        od.rectangle([0, h - 52, w, h], fill=(0, 0, 0, 120))
    img = Image.alpha_composite(img.convert('RGBA'), overlay).convert('RGB')
    # subtle vignette
    vig = Image.new('L', (w, h), 0)
    vd = ImageDraw.Draw(vig)
    vd.ellipse([-w * 0.1, -h * 0.05, w * 1.1, h * 1.05], fill=220)
    vig = vig.filter(ImageFilter.GaussianBlur(40))
    dark = Image.new('RGB', (w, h), (0, 0, 0))
    return Image.composite(img, dark, vig)


def _draw_shelf(draw, x, y, w, h, color, label=None):
    draw.rectangle([x, y, x + w, y + h], fill=color, outline=(80, 80, 80), width=2)
    for i in range(1, 4):
        ly = y + int(h * i / 4)
        draw.line([(x, ly), (x + w, ly)], fill=(100, 100, 100), width=1)


def _draw_box(draw, x, y, w, h, color):
    draw.rectangle([x, y, x + w, y + h], fill=color, outline=(60, 60, 60), width=2)
    draw.line([(x, y), (x + 8, y - 8), (x + w + 8, y - 8), (x + w, y)], fill=(max(0, color[0] - 30), max(0, color[1] - 30), max(0, color[2] - 30)))


def _scene_warehouse_before(variant=1):
    w, h = PHOTO_SIZE
    img = _gradient_bg(w, h, (210, 200, 190), (170, 160, 150))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, h - 120, w, h], fill=(140, 130, 120))
    _draw_shelf(draw, 40, 80, 280, 380, (165, 150, 135))
    _draw_shelf(draw, 360, 60, 280, 400, (155, 140, 125))
    _draw_shelf(draw, 680, 100, 240, 360, (160, 145, 130))
    if variant == 1:
        _draw_box(draw, 60, 420, 90, 70, (190, 120, 90))
        _draw_box(draw, 150, 440, 110, 55, (200, 140, 100))
        _draw_box(draw, 380, 400, 130, 80, (180, 110, 85))
        _draw_box(draw, 520, 430, 95, 60, (195, 130, 95))
        _draw_box(draw, 700, 410, 100, 75, (185, 115, 88))
        draw.text((400, 520), 'กล่องวางพื้น — ไม่มีป้าย', fill=(220, 60, 60), font=_load_font(18, bold=True))
    else:
        for i, bx in enumerate([80, 200, 340, 480, 620, 760]):
            _draw_box(draw, bx, 300 + (i % 3) * 25, 70, 55, (170 + i * 5, 130, 100))
        draw.text((320, 520), 'อะไหล่ปนกัน — หาไม่เจอ', fill=(220, 60, 60), font=_load_font(18, bold=True))
    return _add_photo_overlay(img, 'BEFORE', (185, 70, 55), 'คลังอะไหล่ — ก่อนปรับปรุง 5S')


def _scene_warehouse_after(variant=1):
    w, h = PHOTO_SIZE
    img = _gradient_bg(w, h, (225, 235, 230), (190, 210, 200))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, h - 120, w, h], fill=(180, 190, 185))
    draw.rectangle([30, h - 118, w - 30, h - 108], fill=(250, 204, 21))
    _draw_shelf(draw, 40, 80, 280, 380, (200, 215, 205))
    _draw_shelf(draw, 360, 80, 280, 380, (195, 210, 200))
    _draw_shelf(draw, 680, 80, 240, 380, (200, 215, 205))
    labels = ['A-001', 'A-002', 'B-014', 'B-015', 'C-220', 'C-221']
    for i, lx in enumerate([70, 170, 390, 490, 710, 810]):
        draw.rectangle([lx, 130, lx + 70, 155], fill=(16, 185, 129))
        draw.text((lx + 6, 134), labels[i % len(labels)], fill=(255, 255, 255), font=_load_font(14, bold=True))
    if variant == 1:
        draw.rectangle([620, 140, 880, 320], fill=(240, 245, 242), outline=(16, 185, 129), width=3)
        draw.text((640, 160), 'Shadow Board', fill=(5, 100, 70), font=_load_font(18, bold=True))
        for tx, ty in [(650, 210), (720, 210), (790, 210), (650, 260), (720, 260)]:
            draw.rectangle([tx, ty, tx + 45, ty + 35], outline=(100, 100, 100), width=2)
    else:
        draw.text((350, 520), 'Walk Path — One Way', fill=(5, 120, 80), font=_load_font(18, bold=True))
    return _add_photo_overlay(img, 'AFTER', (16, 130, 100), 'คลังอะไหล่ — หลังจัด 5S + Visual Control')


def _scene_machine_before(variant=1):
    w, h = PHOTO_SIZE
    img = _gradient_bg(w, h, (200, 195, 190), (150, 145, 140))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, h - 100, w, h], fill=(120, 115, 110))
    draw.rectangle([120, 120, 720, 480], fill=(130, 135, 140), outline=(90, 90, 95), width=4)
    draw.rectangle([180, 160, 660, 420], fill=(100, 105, 110))
    draw.ellipse([300, 200, 540, 380], fill=(80, 85, 90), outline=(60, 60, 65), width=3)
    if variant == 1:
        draw.text((740, 140), 'DEFECT\n2.1%', fill=(220, 50, 50), font=_load_font(24, bold=True))
        for tx, ty in [(760, 280), (800, 320), (840, 260)]:
            draw.rectangle([tx, ty, tx + 50, ty + 40], fill=(190, 130, 90))
        draw.text((130, 500), 'ไม่มี Checklist ส่งมอบกะ', fill=(220, 60, 60), font=_load_font(18, bold=True))
    else:
        draw.line([(760, 200), (820, 260), (780, 340)], fill=(220, 80, 60), width=4)
        draw.text((740, 380), 'Setting\nไม่ verify', fill=(220, 50, 50), font=_load_font(20, bold=True))
    return _add_photo_overlay(img, 'BEFORE', (185, 70, 55), 'Machine #3 — ก่อน Shift Handover')


def _scene_machine_after(variant=1):
    w, h = PHOTO_SIZE
    img = _gradient_bg(w, h, (220, 228, 235), (180, 190, 200))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, h - 100, w, h], fill=(160, 170, 175))
    draw.rectangle([120, 120, 620, 480], fill=(150, 160, 170), outline=(100, 110, 120), width=3)
    draw.ellipse([280, 200, 500, 360], fill=(110, 120, 130), outline=(80, 90, 100), width=2)
    draw.rectangle([660, 100, 920, 460], fill=(255, 255, 255), outline=(16, 185, 129), width=3)
    draw.text((680, 120), 'Shift Handover', fill=(5, 100, 70), font=_load_font(20, bold=True))
    draw.text((680, 150), 'Checklist', fill=(5, 100, 70), font=_load_font(20, bold=True))
    checks = ['Temp OK', 'Pressure OK', 'Speed OK', 'Scrap log', 'Sign-off']
    for i, item in enumerate(checks):
        cy = 190 + i * 42
        draw.rectangle([680, cy, 705, cy + 22], outline=(16, 185, 129), width=2)
        draw.line([(685, cy + 11), (693, cy + 19), (702, cy + 5)], fill=(16, 185, 129), width=2)
        draw.text((720, cy + 2), item, fill=(40, 60, 50), font=_load_font(16))
    if variant == 2:
        draw.text((680, 420), 'Defect: 0.9%', fill=(16, 130, 100), font=_load_font(18, bold=True))
    return _add_photo_overlay(img, 'AFTER', (16, 130, 100), 'Machine #3 — หลัง Checklist + OPL')


def _scene_document_before(variant=1):
    w, h = PHOTO_SIZE
    img = _gradient_bg(w, h, (215, 205, 195), (175, 165, 155))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, h - 90, w, h], fill=(130, 120, 110))
    for i, x in enumerate([30, 200, 370, 540, 710]):
        _draw_shelf(draw, x, 70, 150, 420, (180, 165, 150))
    if variant == 1:
        for sx in [50, 220, 390, 560, 730]:
            for row in range(4):
                draw.rectangle([sx + 10, 100 + row * 55, sx + 120, 140 + row * 55], fill=(240, 235, 220), outline=(160, 150, 140))
                draw.line([(sx + 15, 110 + row * 55), (sx + 110, 125 + row * 55)], fill=(200, 190, 175), width=2)
        draw.text((320, 510), 'เอกสารซ้อนกัน — ไม่มี Index', fill=(220, 60, 60), font=_load_font(18, bold=True))
    else:
        draw.rectangle([780, 200, 930, 380], fill=(230, 220, 210), outline=(180, 160, 140), width=2)
        draw.text((790, 220), 'Obsolete', fill=(180, 80, 60), font=_load_font(16, bold=True))
        draw.text((790, 250), 'Uncontrolled', fill=(180, 80, 60), font=_load_font(14, bold=True))
        for row in range(5):
            draw.rectangle([795, 280 + row * 18, 920, 295 + row * 18], fill=(210, 200, 190))
    return _add_photo_overlay(img, 'BEFORE', (185, 70, 55), 'ห้องเอกสาร ISO — ก่อนปรับปรุง')


def _scene_document_after(variant=1):
    w, h = PHOTO_SIZE
    img = _gradient_bg(w, h, (225, 232, 228), (190, 205, 195))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, h - 90, w, h], fill=(165, 175, 168))
    for i, x in enumerate([30, 200, 370, 540]):
        _draw_shelf(draw, x, 70, 150, 420, (205, 215, 208))
        for row in range(5):
            draw.rectangle([x + 12, 95 + row * 58, x + 130, 135 + row * 58], fill=(255, 255, 255), outline=(16, 185, 129), width=1)
            draw.text((x + 18, 108 + row * 58), f'QA-{i + 1:02d}-R{row + 1}', fill=(5, 100, 70), font=_load_font(12))
            draw.rectangle([x + 100, 100 + row * 58, x + 125, 125 + row * 58], fill=(240, 240, 240), outline=(100, 100, 100))
    draw.rectangle([710, 80, 930, 440], fill=(30, 40, 55))
    draw.rectangle([730, 100, 910, 280], fill=(60, 130, 200))
    draw.text((740, 120), 'Master Document List', fill=(255, 255, 255), font=_load_font(16, bold=True))
    for row in range(6):
        draw.rectangle([740, 155 + row * 18, 900, 170 + row * 18], fill=(80, 150, 210))
    if variant == 2:
        draw.text((730, 300), 'QR → Digital PDF', fill=(180, 230, 200), font=_load_font(16, bold=True))
        draw.rectangle([760, 330, 820, 390], fill=(255, 255, 255))
        for row in range(6):
            for col in range(6):
                if (row + col) % 2 == 0:
                    x0, y0 = 768 + col * 8, 338 + row * 8
                    draw.rectangle([x0, y0, x0 + 6, y0 + 6], fill=(0, 0, 0))
    return _add_photo_overlay(img, 'AFTER', (16, 130, 100), 'ห้องเอกสาร ISO — หลัง Digital Index')


def _scene_safety_before(variant=1):
    w, h = PHOTO_SIZE
    img = _gradient_bg(w, h, (210, 200, 195), (170, 160, 155))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, h - 100, w, h], fill=(130, 125, 120))
    draw.rectangle([80, 100, 400, 450], fill=(150, 145, 140), outline=(100, 95, 90), width=3)
    draw.text((120, 130), 'PPE Cabinet', fill=(80, 75, 70), font=_load_font(18, bold=True))
    for row in range(4):
        draw.rectangle([100, 170 + row * 55, 380, 215 + row * 55], fill=(190, 185, 180))
        draw.line([(110, 185 + row * 55), (360, 200 + row * 55)], fill=(160, 150, 140), width=3)
    if variant == 1:
        draw.text((450, 150), 'NO\nGLASSES', fill=(220, 50, 50), font=_load_font(22, bold=True))
        draw.ellipse([520, 280, 620, 380], fill=(200, 190, 180))
        draw.text((530, 320), '?', fill=(180, 60, 50), font=_load_font(40, bold=True))
    else:
        for gx in [450, 550, 650, 750]:
            draw.rectangle([gx, 350, gx + 80, 420], fill=(180, 170, 160))
        draw.text((420, 460), 'ถุงมือชำรุด — ปนกัน', fill=(220, 60, 60), font=_load_font(18, bold=True))
    return _add_photo_overlay(img, 'BEFORE', (185, 70, 55), 'PPE Station — ก่อนจัดมาตรฐาน')


def _scene_safety_after(variant=1):
    w, h = PHOTO_SIZE
    img = _gradient_bg(w, h, (225, 235, 228), (190, 205, 195))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, h - 100, w, h], fill=(165, 175, 168))
    draw.rectangle([60, 80, 880, 470], fill=(240, 245, 242), outline=(16, 185, 129), width=4)
    draw.text((80, 100), 'Standard PPE Station', fill=(5, 100, 70), font=_load_font(22, bold=True))
    items = ['Safety Glasses', 'Gloves S/M/L', 'Ear Plugs', 'Cut Gloves', 'First Aid']
    for i, label in enumerate(items):
        x = 90 + (i % 3) * 280
        y = 150 + (i // 3) * 150
        draw.rectangle([x, y, x + 240, y + 120], outline=(16, 185, 129), width=2)
        draw.rectangle([x + 10, y + 10, x + 60, y + 60], fill=(200, 220, 210))
        draw.text((x + 70, y + 30), label, fill=(40, 60, 50), font=_load_font(16, bold=True))
        draw.text((x + 10, y + 85), 'OK', fill=(16, 130, 100), font=_load_font(14, bold=True))
    if variant == 2:
        draw.rectangle([720, 150, 840, 270], fill=(255, 255, 255), outline=(80, 80, 80))
        for row in range(6):
            for col in range(6):
                if (row + col) % 2 == 0:
                    draw.rectangle([730 + col * 18, 160 + row * 18, 744 + col * 18, 174 + row * 18], fill=(0, 0, 0))
        draw.text((720, 280), 'QR → SOP', fill=(5, 100, 70), font=_load_font(14, bold=True))
    return _add_photo_overlay(img, 'AFTER', (16, 130, 100), 'PPE Station — หลัง Shadow Board')


def _scene_energy_before(variant=1):
    w, h = PHOTO_SIZE
    img = _gradient_bg(w, h, (200, 195, 190), (160, 155, 150))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, h - 90, w, h], fill=(120, 115, 110))
    draw.rectangle([100, 150, 500, 400], fill=(130, 135, 140), outline=(90, 90, 95), width=3)
    draw.text((180, 180), 'COMPRESSOR', fill=(220, 220, 220), font=_load_font(24, bold=True))
    draw.text((680, 120), 'kWh +18%', fill=(220, 50, 50), font=_load_font(26, bold=True))
    if variant == 1:
        for i, (lx, ly) in enumerate([(600, 200), (720, 280), (640, 360), (780, 220)]):
            draw.ellipse([lx, ly, lx + 40, ly + 40], fill=(200, 200, 200))
            draw.text((lx - 10, ly + 45), 'LEAK', fill=(220, 60, 60), font=_load_font(12, bold=True))
        draw.line([(540, 250), (600, 220), (660, 260)], fill=(180, 180, 190), width=8)
    else:
        draw.rectangle([550, 300, 650, 380], fill=(100, 150, 200))
        draw.text((560, 330), 'BLOW\nGUN ON', fill=(255, 255, 255), font=_load_font(16, bold=True))
        draw.text((400, 430), '47 leak points tagged', fill=(220, 60, 60), font=_load_font(16, bold=True))
    return _add_photo_overlay(img, 'BEFORE', (185, 70, 55), 'Compressed Air — ก่อน Leak Audit')


def _scene_energy_after(variant=1):
    w, h = PHOTO_SIZE
    img = _gradient_bg(w, h, (220, 228, 235), (185, 195, 205))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, h - 90, w, h], fill=(160, 170, 175))
    draw.rectangle([100, 150, 500, 400], fill=(140, 150, 160), outline=(16, 185, 129), width=3)
    draw.text((180, 180), 'COMPRESSOR', fill=(230, 235, 240), font=_load_font(24, bold=True))
    draw.text((650, 120), 'kWh -14%', fill=(16, 130, 100), font=_load_font(26, bold=True))
    draw.line([(540, 250), (720, 250)], fill=(16, 185, 129), width=10)
    for lx, ly in [(600, 230), (720, 230), (660, 310)]:
        draw.rectangle([lx, ly, lx + 50, ly + 30], fill=(16, 185, 129))
        draw.text((lx + 8, ly + 6), 'FIXED', fill=(255, 255, 255), font=_load_font(12, bold=True))
    if variant == 2:
        draw.rectangle([550, 320, 700, 400], fill=(255, 255, 255), outline=(16, 185, 129), width=2)
        draw.text((570, 340), 'Sub-meter\nBlock C', fill=(5, 100, 70), font=_load_font(16, bold=True))
    return _add_photo_overlay(img, 'AFTER', (16, 130, 100), 'Compressed Air — หลัง Tag & Fix')


def _scene_environment_before(variant=1):
    w, h = PHOTO_SIZE
    img = _gradient_bg(w, h, (215, 210, 200), (175, 170, 160))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, h - 90, w, h], fill=(130, 125, 115))
    draw.rectangle([200, 200, 400, 450], fill=(120, 115, 110), outline=(80, 75, 70), width=3)
    draw.text((240, 220), 'GENERAL', fill=(200, 195, 190), font=_load_font(20, bold=True))
    draw.text((220, 260), 'WASTE ONLY', fill=(180, 175, 170), font=_load_font(16))
    if variant == 1:
        draw.rectangle([230, 300, 280, 350], fill=(0, 150, 200))
        draw.rectangle([300, 320, 360, 380], fill=(200, 180, 100))
        draw.text((420, 300), 'Mixed\n68%', fill=(220, 60, 60), font=_load_font(22, bold=True))
    else:
        draw.rectangle([230, 300, 370, 420], fill=(190, 185, 180))
        draw.text((250, 350), 'PET+Paper+General', fill=(180, 80, 60), font=_load_font(14, bold=True))
        draw.text((450, 400), 'ไม่มีป้ายแยก', fill=(220, 60, 60), font=_load_font(18, bold=True))
    return _add_photo_overlay(img, 'BEFORE', (185, 70, 55), 'จุดทิ้งขยะ — ก่อนแยก 3 ประเภท')


def _scene_environment_after(variant=1):
    w, h = PHOTO_SIZE
    img = _gradient_bg(w, h, (225, 232, 225), (190, 200, 190))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, h - 90, w, h], fill=(165, 170, 160))
    bins = [
        (120, 200, (34, 197, 94), 'RECYCLE'),
        (360, 200, (234, 179, 8), 'GENERAL'),
        (600, 200, (239, 68, 68), 'HAZARD'),
    ]
    for x, y, color, label in bins:
        draw.rectangle([x, y, x + 200, y + 250], fill=color, outline=(255, 255, 255), width=3)
        draw.text((x + 30, y + 20), label, fill=(255, 255, 255), font=_load_font(18, bold=True))
        draw.rectangle([x + 20, y + 60, x + 180, y + 200], fill=(255, 255, 255, 180) if False else (255, 255, 255))
    if variant == 2:
        draw.text((720, 250), 'Recycle\n55%', fill=(16, 130, 100), font=_load_font(22, bold=True))
    return _add_photo_overlay(img, 'AFTER', (16, 130, 100), 'จุดทิ้งขยะ — หลัง Color Code 3-bin')


def _scene_workstation_before(variant=1):
    w, h = PHOTO_SIZE
    img = _gradient_bg(w, h, (205, 200, 195), (165, 160, 155))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, h - 90, w, h], fill=(125, 120, 115))
    draw.rectangle([80, 280, 880, 480], fill=(140, 135, 130))
    for i in range(8):
        bx = 100 + i * 95
        draw.rectangle([bx, 200 - (i % 3) * 30, bx + 70, 280], fill=(190, 130, 90))
    draw.text((350, 120), 'WIP: 120 pcs', fill=(220, 50, 50), font=_load_font(28, bold=True))
    if variant == 2:
        draw.text((300, 500), 'Batch 50 — เกิน takt', fill=(220, 60, 60), font=_load_font(18, bold=True))
    return _add_photo_overlay(img, 'BEFORE', (185, 70, 55), 'WS-07 — WIP สูง Overproduction')


def _scene_workstation_after(variant=1):
    w, h = PHOTO_SIZE
    img = _gradient_bg(w, h, (225, 232, 228), (190, 200, 195))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, h - 90, w, h], fill=(165, 170, 165))
    draw.rectangle([80, 300, 880, 450], fill=(180, 190, 185))
    for i in range(3):
        bx = 200 + i * 220
        draw.rectangle([bx, 220, bx + 80, 300], fill=(16, 185, 129))
    draw.rectangle([650, 100, 900, 200], fill=(255, 255, 255), outline=(16, 185, 129), width=2)
    draw.text((670, 120), 'WIP LIMIT: 25', fill=(5, 100, 70), font=_load_font(20, bold=True))
    draw.text((670, 155), 'Kanban 2-bin', fill=(5, 100, 70), font=_load_font(16))
    if variant == 2:
        draw.text((350, 500), 'Batch 20 = Takt OK', fill=(16, 130, 100), font=_load_font(18, bold=True))
    return _add_photo_overlay(img, 'AFTER', (16, 130, 100), 'WS-07 — หลัง Kanban + WIP Limit')


def _scene_logistics_before(variant=1):
    w, h = PHOTO_SIZE
    img = _gradient_bg(w, h, (210, 205, 200), (170, 165, 160))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, h - 100, w, h], fill=(130, 125, 120))
    draw.line([(100, 400), (300, 200), (500, 350), (700, 180), (850, 400)], fill=(220, 80, 60), width=4)
    draw.line([(150, 420), (400, 250), (650, 380), (820, 220)], fill=(220, 120, 80), width=3)
    draw.rectangle([420, 300, 520, 380], fill=(255, 200, 50))
    draw.text((430, 320), 'FORK', fill=(80, 60, 40), font=_load_font(16, bold=True))
    draw.text((600, 100), '340 km/wk', fill=(220, 50, 50), font=_load_font(22, bold=True))
    if variant == 2:
        draw.text((280, 480), 'Spaghetti route — ไม่ fixed', fill=(220, 60, 60), font=_load_font(16, bold=True))
    return _add_photo_overlay(img, 'BEFORE', (185, 70, 55), 'Internal Route — ก่อน Milk Run')


def _scene_logistics_after(variant=1):
    w, h = PHOTO_SIZE
    img = _gradient_bg(w, h, (225, 232, 228), (190, 200, 195))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, h - 100, w, h], fill=(165, 170, 165))
    draw.rectangle([30, h - 118, w - 30, h - 108], fill=(250, 204, 21))
    draw.line([(100, 400), (850, 400)], fill=(16, 185, 129), width=6)
    draw.line([(100, 400), (100, 200), (850, 200), (850, 400)], fill=(16, 185, 129), width=4)
    for x, label in [(100, 'A'), (475, 'C'), (850, 'B')]:
        draw.ellipse([x - 25, 370, x + 25, 420], fill=(16, 185, 129))
        draw.text((x - 8, 382), label, fill=(255, 255, 255), font=_load_font(16, bold=True))
    draw.text((600, 100), '204 km/wk', fill=(16, 130, 100), font=_load_font(22, bold=True))
    if variant == 2:
        draw.rectangle([650, 250, 820, 320], fill=(255, 255, 255), outline=(16, 185, 129), width=2)
        draw.text((670, 265), 'Milk Run ETA', fill=(5, 100, 70), font=_load_font(16, bold=True))
    return _add_photo_overlay(img, 'AFTER', (16, 130, 100), 'Internal Route — หลัง Fixed Milk Run')


def _scene_training_before(variant=1):
    w, h = PHOTO_SIZE
    img = _gradient_bg(w, h, (215, 210, 205), (175, 170, 165))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, h - 90, w, h], fill=(130, 125, 120))
    draw.rectangle([100, 120, 860, 480], fill=(240, 238, 235), outline=(180, 175, 170), width=2)
    draw.text((120, 140), 'Skills Matrix (Outdated 18 mo)', fill=(180, 80, 60), font=_load_font(18, bold=True))
    for row in range(6):
        for col in range(8):
            fill = (220, 220, 220) if col < 2 else (200, 200, 200)
            draw.rectangle([130 + col * 90, 190 + row * 40, 210 + col * 90, 225 + row * 40], fill=fill, outline=(160, 160, 160))
    draw.text((400, 450), '62% = 1 skill only', fill=(220, 60, 60), font=_load_font(18, bold=True))
    if variant == 2:
        draw.text((650, 200), 'SPOF\nRisk', fill=(220, 50, 50), font=_load_font(20, bold=True))
    return _add_photo_overlay(img, 'BEFORE', (185, 70, 55), 'Skills Matrix — ก่อน Cross-Training')


def _scene_training_after(variant=1):
    w, h = PHOTO_SIZE
    img = _gradient_bg(w, h, (225, 232, 235), (190, 200, 210))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, h - 90, w, h], fill=(165, 170, 175))
    draw.rectangle([100, 120, 860, 480], fill=(255, 255, 255), outline=(16, 185, 129), width=3)
    draw.text((120, 140), 'Skills Matrix v2 — Live', fill=(5, 100, 70), font=_load_font(18, bold=True))
    colors = [(16, 185, 129), (59, 130, 246), (234, 179, 8)]
    for row in range(6):
        for col in range(8):
            lvl = (row + col) % 3
            draw.rectangle([130 + col * 90, 190 + row * 40, 210 + col * 90, 225 + row * 40], fill=colors[lvl], outline=(255, 255, 255))
    draw.text((350, 450), 'Target: 3+ skills / person', fill=(16, 130, 100), font=_load_font(18, bold=True))
    if variant == 2:
        draw.rectangle([650, 200, 820, 350], fill=(240, 245, 250), outline=(59, 130, 246), width=2)
        draw.text((670, 220), 'OJT Checklist\n12 WS', fill=(5, 80, 120), font=_load_font(16, bold=True))
    return _add_photo_overlay(img, 'AFTER', (16, 130, 100), 'Skills Matrix — หลัง OJT Standard')


SCENE_RENDERERS = {
    'warehouse': {
        'before': [_scene_warehouse_before, lambda: _scene_warehouse_before(2)],
        'after': [_scene_warehouse_after, lambda: _scene_warehouse_after(2)],
    },
    'machine': {
        'before': [_scene_machine_before, lambda: _scene_machine_before(2)],
        'after': [_scene_machine_after, lambda: _scene_machine_after(2)],
    },
    'document': {
        'before': [_scene_document_before, lambda: _scene_document_before(2)],
        'after': [_scene_document_after, lambda: _scene_document_after(2)],
    },
    'safety': {
        'before': [_scene_safety_before, lambda: _scene_safety_before(2)],
        'after': [_scene_safety_after, lambda: _scene_safety_after(2)],
    },
    'energy': {
        'before': [_scene_energy_before, lambda: _scene_energy_before(2)],
        'after': [_scene_energy_after, lambda: _scene_energy_after(2)],
    },
    'environment': {
        'before': [_scene_environment_before, lambda: _scene_environment_before(2)],
        'after': [_scene_environment_after, lambda: _scene_environment_after(2)],
    },
    'workstation': {
        'before': [_scene_workstation_before, lambda: _scene_workstation_before(2)],
        'after': [_scene_workstation_after, lambda: _scene_workstation_after(2)],
    },
    'logistics': {
        'before': [_scene_logistics_before, lambda: _scene_logistics_before(2)],
        'after': [_scene_logistics_after, lambda: _scene_logistics_after(2)],
    },
    'training': {
        'before': [_scene_training_before, lambda: _scene_training_before(2)],
        'after': [_scene_training_after, lambda: _scene_training_after(2)],
    },
}


def save_scene_image(relative_dir, photo_type, renderer):
    os.makedirs(os.path.join(UPLOAD_ROOT, relative_dir), exist_ok=True)
    filename = f'{photo_type}_{uuid.uuid4().hex[:10]}.jpg'
    abs_path = os.path.join(UPLOAD_ROOT, relative_dir, filename)
    img = renderer()
    img.save(abs_path, 'JPEG', quality=88, optimize=True)
    return f'uploads/kaizen/{relative_dir}/{filename}'.replace('\\', '/')


def _resolve_category(name):
    if not name:
        return KaizenCategory.query.filter_by(is_active=True).order_by(KaizenCategory.order_index).first()
    cat = KaizenCategory.query.filter_by(name=name).first()
    if cat:
        return cat
    return KaizenCategory.query.filter_by(is_active=True).order_by(KaizenCategory.order_index).first()


def apply_submission_data(submission, item, admin, created_at):
    category = _resolve_category(item.get('category_name'))
    reviewed_at = None
    reviewer_id = None
    implemented_at = None

    if item['status'] in ('approved', 'implemented', 'rejected'):
        reviewed_at = created_at + timedelta(days=3)
        reviewer_id = admin.id
    if item['status'] == 'implemented':
        implemented_at = created_at + timedelta(days=10)

    submission.user_id = admin.id
    submission.category_id = category.id if category else None
    submission.title = item['title']
    submission.location = item['location']
    submission.submitter_department = item.get('submitter_department') or admin.department or 'IT'
    submission.submitter_position = item.get('submitter_position') or admin.job_title or 'System Administrator'
    submission.problem_date = (created_at - timedelta(days=item.get('problem_date_offset', 3))).date()
    submission.problem_statement = item['problem_statement']
    submission.root_cause = item['root_cause']
    submission.waste_type = item['waste_type']
    submission.improvement_desc = item['improvement_desc']
    submission.expected_result = item['expected_result']
    submission.actual_result = item.get('actual_result')
    submission.status = item['status']
    submission.points = item['points']
    submission.admin_comment = item.get('admin_comment')
    submission.rejection_reason = item.get('admin_comment') if item['status'] == 'rejected' else None
    submission.reviewer_id = reviewer_id
    submission.reviewed_at = reviewed_at
    submission.implemented_at = implemented_at
    submission.created_at = created_at
    submission.updated_at = datetime.now()


def attach_mock_photos(submission, item, force_refresh=False):
    """Add 2 before + 2 after scene photos per submission."""
    if submission.photos.count() > 0 and not force_refresh:
        return 0

    if force_refresh:
        for photo in submission.photos.all():
            try:
                abs_path = os.path.join(
                    os.path.dirname(os.path.abspath(__file__)), 'app', 'static', photo.file_path
                )
                if os.path.isfile(abs_path):
                    os.remove(abs_path)
            except OSError:
                pass
            db.session.delete(photo)

    scene = item.get('scene', 'warehouse')
    renderers = SCENE_RENDERERS.get(scene, SCENE_RENDERERS['warehouse'])
    rel_dir = f'mock/{submission.code.lower()}/photos'
    added = 0
    for ptype in ('before', 'after'):
        for fn in renderers[ptype]:
            path = save_scene_image(rel_dir, ptype, fn)
            db.session.add(KaizenPhoto(submission_id=submission.id, photo_type=ptype, file_path=path))
            added += 1
    return added


def seed(force_photos=False):
    app = create_app()
    with app.app_context():
        admin = User.query.filter(
            db.or_(User.employee_id == 'admin', User.name == 'Administrator')
        ).first()
        if not admin:
            print('ERROR: Administrator user not found')
            return

        prefix = f"KZ-{datetime.now().strftime('%Y%m')}"
        created = 0
        updated = 0
        photos_added = 0

        for item in MOCK_SUBMISSIONS:
            code = f"{prefix}{item['code_suffix']}"
            created_at = datetime.now() - timedelta(days=item['days_ago'])
            submission = KaizenSubmission.query.filter_by(code=code).first()

            if submission and submission.user_id != admin.id:
                print(f'SKIP: {code} belongs to another user (id={submission.user_id})')
                continue

            if not submission:
                submission = KaizenSubmission(
                    code=code,
                    user_id=admin.id,
                    title=item['title'],
                    status='pending',
                    points=0,
                )
                db.session.add(submission)
                created += 1
                needs_photos = True
            else:
                updated += 1
                needs_photos = force_photos or submission.photos.count() == 0

            apply_submission_data(submission, item, admin, created_at)
            db.session.flush()
            photos_added += attach_mock_photos(submission, item, force_refresh=needs_photos)

        db.session.commit()
        print(f'Done: {created} created, {updated} updated with full detail')
        print(f'Photos: {photos_added} image(s) generated')
        print(f'User: {admin.name} (id={admin.id})')


if __name__ == '__main__':
    import sys
    seed(force_photos='--refresh-photos' in sys.argv or '--force-photos' in sys.argv)
