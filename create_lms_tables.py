"""Seed Pre-Test & Post-Test quizzes with questions for all LMS courses"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dotenv import load_dotenv
load_dotenv()
from app import create_app, db
from app.models import LMSCourse, LMSQuiz, LMSQuizQuestion

QUIZ_DATA = {
    "Python Programming": {
        "pre_test": [
            ("Python เป็นภาษาโปรแกรมประเภทใด?", "Compiled Language", "Interpreted Language", "Assembly Language", "Machine Language", "b", "Python เป็นภาษา Interpreted"),
            ("คำสั่งใดใช้แสดงผลลัพธ์ใน Python?", "echo()", "print()", "console.log()", "printf()", "b", "print() เป็นฟังก์ชันแสดงผลใน Python"),
            ("ตัวแปรใน Python ต้องประกาศ type ก่อนใช้หรือไม่?", "ต้องประกาศเสมอ", "ไม่ต้องประกาศ", "ประกาศเฉพาะตัวเลข", "ประกาศเฉพาะ string", "b", "Python เป็น dynamically typed"),
            ("Loop ประเภทใดมีใน Python?", "for และ while", "do-while เท่านั้น", "repeat-until", "foreach เท่านั้น", "a", "Python มี for loop และ while loop"),
            ("List ใน Python คืออะไร?", "ตัวแปรเก็บค่าเดียว", "โครงสร้างข้อมูลเก็บหลายค่า", "ฟังก์ชัน", "คลาส", "b", "List เก็บข้อมูลหลายค่าในตัวแปรเดียว"),
        ],
        "post_test": [
            ("ผลลัพธ์ของ len([1,2,3]) คืออะไร?", "1", "2", "3", "4", "c", "len() นับจำนวนสมาชิกใน list"),
            ("Dictionary ใน Python ใช้โครงสร้างแบบใด?", "Index-based", "Key-Value pairs", "Stack", "Queue", "b", "Dict ใช้ key-value pairs"),
            ("def ใช้สำหรับอะไร?", "สร้างตัวแปร", "สร้างฟังก์ชัน", "สร้าง loop", "สร้าง class", "b", "def ใช้ประกาศฟังก์ชัน"),
            ("try-except ใช้สำหรับอะไร?", "สร้าง loop", "จัดการ error", "สร้างไฟล์", "import module", "b", "try-except จัดการ exception"),
            ("f-string ใน Python คืออะไร?", "ไฟล์ format", "String formatting", "Function", "Float string", "b", "f-string ใช้แทรกตัวแปรใน string"),
        ]
    },
    "ภาวะผู้นำ": {
        "pre_test": [
            ("ภาวะผู้นำคืออะไร?", "การสั่งการ", "ความสามารถในการนำและสร้างแรงบันดาลใจ", "ตำแหน่งงาน", "อำนาจในองค์กร", "b", "ภาวะผู้นำคือความสามารถในการนำ ไม่ใช่แค่ตำแหน่ง"),
            ("Growth Mindset คืออะไร?", "คิดว่าความสามารถเปลี่ยนไม่ได้", "เชื่อว่าพัฒนาได้เสมอ", "คิดบวกตลอด", "ไม่ยอมรับความผิดพลาด", "b", "Growth Mindset เชื่อว่าพัฒนาตัวเองได้"),
            ("Coaching คืออะไร?", "การสอนตรงๆ", "การช่วยให้ผู้อื่นค้นพบคำตอบด้วยตัวเอง", "การประเมินผล", "การลงโทษ", "b", "Coaching ช่วยให้คนค้นพบศักยภาพตัวเอง"),
            ("Emotional Intelligence (EQ) หมายถึง?", "ความฉลาดทางวิชาการ", "ความสามารถจัดการอารมณ์", "ระดับ IQ สูง", "ทักษะคอมพิวเตอร์", "b", "EQ คือความฉลาดทางอารมณ์"),
            ("Servant Leadership เน้นอะไร?", "อำนาจของผู้นำ", "การรับใช้และสนับสนุนทีม", "ผลกำไร", "การแข่งขัน", "b", "Servant Leadership เน้นการรับใช้ทีม"),
        ],
        "post_test": [
            ("ทักษะใดสำคัญที่สุดสำหรับผู้นำ?", "การพิมพ์เร็ว", "การสื่อสารและฟัง", "การเขียนโค้ด", "การท่องจำ", "b", "การสื่อสารเป็นทักษะหลักของผู้นำ"),
            ("Feedback ที่ดีควรเป็นอย่างไร?", "วิจารณ์เชิงลบ", "เฉพาะเจาะจง สร้างสรรค์ ทันเวลา", "ไม่ต้องให้เลย", "ชมอย่างเดียว", "b", "Feedback ดีต้องเฉพาะเจาะจงและสร้างสรรค์"),
            ("Delegation คืออะไร?", "ทำทุกอย่างเอง", "มอบหมายงานอย่างเหมาะสม", "หลีกเลี่ยงงาน", "สั่งงานไม่ชัดเจน", "b", "Delegation คือการมอบหมายงานอย่างมีประสิทธิภาพ"),
            ("Conflict Resolution ควรทำอย่างไร?", "เลี่ยงปัญหา", "หาทางออกร่วมกัน (Win-Win)", "บังคับใช้อำนาจ", "ไม่สนใจ", "b", "ควรหา Win-Win solution"),
            ("การสร้างทีมที่ดีเริ่มจากอะไร?", "จ้างคนเก่งที่สุด", "สร้างความไว้วางใจและเป้าหมายร่วม", "ให้เงินเดือนสูง", "มีกฎระเบียบเข้มงวด", "b", "ทีมดีเริ่มจากความไว้วางใจ"),
        ]
    },
    "Project Management": {
        "pre_test": [
            ("Agile คืออะไร?", "วิธีทำงานแบบตายตัว", "แนวคิดพัฒนาแบบยืดหยุ่น ทำซ้ำ", "ซอฟต์แวร์", "ตำแหน่งงาน", "b", "Agile เน้นความยืดหยุ่นและ iteration"),
            ("Scrum Master ทำหน้าที่อะไร?", "เขียนโค้ด", "อำนวยความสะดวกให้ทีม", "ออกแบบ UI", "ขายสินค้า", "b", "Scrum Master ช่วยทีมทำงานได้ราบรื่น"),
            ("Sprint คืออะไร?", "การวิ่ง", "ช่วงเวลาทำงานที่กำหนด (1-4 สัปดาห์)", "ซอฟต์แวร์", "การประชุม", "b", "Sprint คือรอบการทำงานใน Scrum"),
            ("Gantt Chart ใช้ทำอะไร?", "เขียนโค้ด", "แสดงแผนงานและไทม์ไลน์", "คำนวณเงิน", "ออกแบบ", "b", "Gantt Chart แสดงแผนงานตามเวลา"),
            ("Stakeholder คือใคร?", "เฉพาะลูกค้า", "ผู้มีส่วนได้ส่วนเสียทุกฝ่าย", "เฉพาะหัวหน้า", "เฉพาะทีม IT", "b", "Stakeholder คือทุกคนที่เกี่ยวข้อง"),
        ],
        "post_test": [
            ("WBS (Work Breakdown Structure) คืออะไร?", "ระบบบัญชี", "การแตกงานเป็นชิ้นย่อย", "แผนผังองค์กร", "ระบบ IT", "b", "WBS แบ่งงานใหญ่เป็นงานย่อย"),
            ("Critical Path คืออะไร?", "ทางลัด", "เส้นทางงานยาวที่สุดที่กำหนดระยะเวลาโครงการ", "ทางสำรอง", "ทางด่วน", "b", "Critical Path กำหนดระยะเวลาโครงการ"),
            ("Risk Management คืออะไร?", "หลีกเลี่ยงทุกความเสี่ยง", "ระบุ วิเคราะห์ และจัดการความเสี่ยง", "ไม่สนใจปัญหา", "โยนให้คนอื่น", "b", "Risk Management จัดการความเสี่ยงอย่างเป็นระบบ"),
            ("Daily Standup ใน Scrum ควรนานเท่าไร?", "1 ชั่วโมง", "15 นาที", "30 นาที", "ครึ่งวัน", "b", "Daily Standup ควรไม่เกิน 15 นาที"),
            ("Definition of Done คืออะไร?", "เสร็จเมื่อเขียนโค้ดเสร็จ", "เกณฑ์ที่ทีมตกลงว่างานเสร็จสมบูรณ์", "เสร็จเมื่อหัวหน้าบอก", "ไม่มีนิยาม", "b", "DoD คือเกณฑ์ที่ทีมตกลงร่วมกัน"),
        ]
    },
    "ความปลอดภัย": {
        "pre_test": [
            ("PPE ย่อมาจากอะไร?", "Personal Phone Equipment", "Personal Protective Equipment", "Professional Project Engineer", "Private Protection Entity", "b", "PPE = อุปกรณ์ป้องกันส่วนบุคคล"),
            ("อุปกรณ์ PPE ข้อใดใช้ป้องกันศีรษะ?", "แว่นตา", "หมวกนิรภัย", "ถุงมือ", "รองเท้า", "b", "หมวกนิรภัยป้องกันศีรษะ"),
            ("เมื่อเกิดเหตุฉุกเฉินควรทำอย่างไรก่อน?", "วิ่งหนี", "ประเมินสถานการณ์และแจ้งเหตุ", "ถ่ายรูป", "รอคนอื่นจัดการ", "b", "ประเมินสถานการณ์ก่อนเสมอ"),
            ("สัญลักษณ์สีแดงในป้ายความปลอดภัยหมายถึง?", "ข้อมูลทั่วไป", "ข้อห้ามหรืออันตราย", "ทางออก", "คำแนะนำ", "b", "สีแดง = ข้อห้าม/อันตราย"),
            ("5ส คืออะไร?", "ระบบบัญชี", "ระบบจัดการสถานที่ทำงาน", "ระบบคอมพิวเตอร์", "ระบบ HR", "b", "5ส = สะสาง สะดวก สะอาด สุขลักษณะ สร้างนิสัย"),
        ],
        "post_test": [
            ("JSA ย่อมาจากอะไร?", "Job Safety Analysis", "Joint System Application", "Japanese Standard Act", "Junior Safety Agent", "a", "JSA = การวิเคราะห์ความปลอดภัยในงาน"),
            ("ถังดับเพลิงชนิด ABC ใช้ดับไฟประเภทใด?", "เฉพาะไฟฟ้า", "ของแข็ง ของเหลว แก๊ส", "เฉพาะน้ำมัน", "เฉพาะโลหะ", "b", "ABC ดับได้ทั้งของแข็ง ของเหลว แก๊ส"),
            ("Near Miss คืออะไร?", "อุบัติเหตุร้ายแรง", "เหตุการณ์เกือบเกิดอุบัติเหตุ", "รายงานประจำเดือน", "การตรวจสอบ", "b", "Near Miss = เหตุการณ์เกือบเกิดอุบัติเหตุ"),
            ("MSDS/SDS คือเอกสารอะไร?", "ใบสมัครงาน", "เอกสารข้อมูลความปลอดภัยสารเคมี", "แบบฟอร์มภาษี", "ใบเสร็จ", "b", "SDS = เอกสารข้อมูลความปลอดภัยสารเคมี"),
            ("Lockout/Tagout (LOTO) ใช้ทำอะไร?", "ล็อคประตู", "ตัดพลังงานเครื่องจักรก่อนซ่อม", "ล็อคคอมพิวเตอร์", "ตั้งรหัสผ่าน", "b", "LOTO ป้องกันการเปิดเครื่องจักรระหว่างซ่อม"),
        ]
    },
    "การสื่อสาร": {
        "pre_test": [
            ("การสื่อสารที่มีประสิทธิภาพต้องมีอะไร?", "พูดเร็ว", "ผู้ส่ง ข้อความ ช่องทาง ผู้รับ", "เทคโนโลยีแพง", "พูดเสียงดัง", "b", "การสื่อสารต้องมีองค์ประกอบครบ"),
            ("Active Listening คืออะไร?", "ฟังเฉยๆ", "ฟังอย่างตั้งใจและตอบสนอง", "ฟังเพลง", "ไม่ฟัง", "b", "Active Listening = ฟังอย่างตั้งใจ"),
            ("Body Language มีผลต่อการสื่อสารกี่เปอร์เซ็นต์?", "7%", "38%", "55%", "10%", "c", "Body Language มีผล 55% ตาม Mehrabian"),
            ("การนำเสนอที่ดีควรเริ่มด้วยอะไร?", "ขอโทษ", "เปิดด้วยสิ่งที่ดึงดูดความสนใจ", "อ่านสไลด์", "แนะนำตัวยาว", "b", "เปิดด้วย hook ดึงดูดความสนใจ"),
            ("Feedback เชิงสร้างสรรค์ควรเป็นแบบใด?", "วิจารณ์รุนแรง", "เฉพาะเจาะจง มีตัวอย่าง แนะทางออก", "ไม่ให้เลย", "ชมอย่างเดียว", "b", "Feedback ดีต้องเฉพาะเจาะจงและมีทางออก"),
        ],
        "post_test": [
            ("Elevator Pitch คืออะไร?", "ขายของในลิฟต์", "นำเสนอสั้นกระชับใน 30-60 วินาที", "พูดในลิฟต์", "การขายตรง", "b", "Elevator Pitch = นำเสนอสั้นๆ กระชับ"),
            ("การประชุมที่มีประสิทธิภาพควรมีอะไร?", "คนเยอะๆ", "วาระ เวลาชัด สรุปผล", "ใช้เวลานาน", "ไม่ต้องเตรียม", "b", "ประชุมดีต้องมีวาระ เวลา สรุป"),
            ("Nonverbal Communication คืออะไร?", "การเขียน", "การสื่อสารไม่ใช้คำพูด", "การพูด", "Email", "b", "Nonverbal = สื่อสารผ่านท่าทาง สีหน้า"),
            ("อุปสรรคการสื่อสาร (Barrier) ข้อใดพบบ่อยที่สุด?", "ภาษาต่างกัน", "การตีความหมายต่างกัน", "เสียงดัง", "ไม่มี WiFi", "b", "การตีความต่างกันเป็นอุปสรรคหลัก"),
            ("Email ที่ดีควรมีลักษณะอย่างไร?", "ยาวมาก", "กระชับ ชัดเจน มี subject ที่ดี", "ไม่ต้องมี subject", "ใช้สีเยอะๆ", "b", "Email ดีต้องกระชับ ชัดเจน"),
        ]
    },
    "Time Management": {
        "pre_test": [
            ("Eisenhower Matrix แบ่งงานเป็นกี่ช่อง?", "2", "3", "4", "6", "c", "แบ่ง 4 ช่อง: สำคัญ-เร่งด่วน"),
            ("Pomodoro Technique ทำงานครั้งละกี่นาที?", "15", "25", "45", "60", "b", "Pomodoro ทำงาน 25 นาที พัก 5 นาที"),
            ("งาน Urgent แต่ Not Important ควรทำอย่างไร?", "ทำก่อน", "มอบหมายให้คนอื่น", "ไม่ทำ", "ทำทีหลัง", "b", "Delegate งาน Urgent but Not Important"),
            ("80/20 Rule (Pareto) หมายถึง?", "ทำงาน 80 ชม./สัปดาห์", "20% ของงานให้ผลลัพธ์ 80%", "ทำงาน 80% พัก 20%", "ใช้เงิน 80% เก็บ 20%", "b", "20% ของความพยายามสร้าง 80% ของผลลัพธ์"),
            ("Multitasking ดีหรือไม่?", "ดีมาก ทำได้เยอะ", "ไม่ดี ลดประสิทธิภาพ", "ดีสำหรับทุกคน", "ดีเฉพาะผู้หญิง", "b", "Multitasking ลดประสิทธิภาพจริงๆ"),
        ],
        "post_test": [
            ("Deep Work คืออะไร?", "ทำงานดึก", "ทำงานที่ต้องสมาธิสูงโดยไม่ถูกรบกวน", "ทำงานหนัก", "ทำงานใต้น้ำ", "b", "Deep Work = งานสมาธิสูงไม่ถูกรบกวน"),
            ("Time Blocking คืออะไร?", "บล็อกเวลาเล่นเกม", "จัดสรรช่วงเวลาสำหรับงานเฉพาะ", "ล็อคนาฬิกา", "หยุดเวลา", "b", "Time Blocking จัดช่วงเวลาให้แต่ละงาน"),
            ("Eat the Frog หมายถึง?", "กินกบจริงๆ", "ทำงานยากที่สุดก่อน", "ทำงานง่ายก่อน", "ไม่ทำงาน", "b", "ทำงานยาก/สำคัญที่สุดเป็นอย่างแรก"),
            ("Procrastination คืออะไร?", "ทำงานเร็ว", "การผัดวันประกันพรุ่ง", "การวางแผน", "การจัดลำดับ", "b", "Procrastination = ผัดวันประกันพรุ่ง"),
            ("เครื่องมือใดช่วยบริหารเวลาได้ดี?", "โทรศัพท์", "Calendar + To-do list + Priority", "หนังสือ", "เกม", "b", "ใช้เครื่องมือจัดระเบียบเวลา"),
        ]
    },
    "Data Analytics": {
        "pre_test": [
            ("Data Analytics คืออะไร?", "การเก็บข้อมูล", "การวิเคราะห์ข้อมูลเพื่อหา insight", "การลบข้อมูล", "การซื้อข้อมูล", "b", "Data Analytics วิเคราะห์เพื่อหา insight"),
            ("SQL ย่อมาจากอะไร?", "Simple Question Language", "Structured Query Language", "System Quality Level", "Standard Query Logic", "b", "SQL = Structured Query Language"),
            ("Mean คือค่าอะไร?", "ค่ามากที่สุด", "ค่าเฉลี่ย", "ค่ากลาง", "ค่าน้อยที่สุด", "b", "Mean = ค่าเฉลี่ย"),
            ("Dashboard คืออะไร?", "แผงควบคุมรถ", "หน้าจอแสดงผลข้อมูลสรุป", "โปรแกรมเกม", "ระบบ HR", "b", "Dashboard แสดงข้อมูลสรุปแบบ visual"),
            ("Big Data มีลักษณะ 3V คืออะไร?", "Volume Variety Velocity", "Vision Value Venture", "Video Voice Virtual", "Very Very Very", "a", "3V = Volume, Variety, Velocity"),
        ],
        "post_test": [
            ("Correlation หมายถึง?", "สาเหตุ", "ความสัมพันธ์ระหว่างตัวแปร", "ผลลัพธ์", "การคาดเดา", "b", "Correlation = ความสัมพันธ์"),
            ("ETL ย่อมาจากอะไร?", "Extract Transform Load", "Every Thing Loaded", "Easy To Learn", "Enter The Lab", "a", "ETL = Extract, Transform, Load"),
            ("KPI คืออะไร?", "ชื่อซอฟต์แวร์", "ตัวชี้วัดผลงานหลัก", "คีย์บอร์ด", "รหัสผ่าน", "b", "KPI = Key Performance Indicator"),
            ("A/B Testing ใช้ทำอะไร?", "เปรียบเทียบ 2 ตัวเลือก", "ทดสอบซอฟต์แวร์", "ตรวจสอบ bug", "สอบวิชา A และ B", "a", "A/B Testing เปรียบเทียบ 2 versions"),
            ("Data Visualization ที่ดีควรเป็นอย่างไร?", "ใส่ข้อมูลเยอะๆ", "เรียบง่าย ชัดเจน สื่อสาร insight", "ใช้สีเยอะ", "ซับซ้อน", "b", "Viz ดีต้องเรียบง่ายและสื่อ insight"),
        ]
    },
    "Power BI": {
        "pre_test": [
            ("Power BI เป็นเครื่องมือของบริษัทใด?", "Google", "Microsoft", "Apple", "Amazon", "b", "Power BI เป็นของ Microsoft"),
            ("Power BI Desktop ใช้ทำอะไร?", "เขียนโค้ด", "สร้าง report และ dashboard", "แก้ไขรูปภาพ", "ตัดต่อวิดีโอ", "b", "Power BI Desktop สร้าง report"),
            ("DAX ใน Power BI คืออะไร?", "ชนิดข้อมูล", "ภาษาสูตรคำนวณ", "ชื่อกราฟ", "ฐานข้อมูล", "b", "DAX = Data Analysis Expressions"),
            ("Power Query ใช้ทำอะไร?", "สร้างกราฟ", "แปลงและจัดเตรียมข้อมูล", "ส่ง email", "จัดสไลด์", "b", "Power Query จัดเตรียมข้อมูล"),
            ("Measure ใน Power BI คืออะไร?", "หน่วยวัด", "สูตรคำนวณแบบ dynamic", "ชื่อคอลัมน์", "ชนิดกราฟ", "b", "Measure คือสูตร dynamic calculation"),
        ],
        "post_test": [
            ("Relationship ใน Power BI ใช้ทำอะไร?", "สร้าง social media", "เชื่อมตารางข้อมูล", "สร้างกราฟ", "ส่ง email", "b", "Relationship เชื่อมตารางเข้าด้วยกัน"),
            ("Slicer คืออะไร?", "เครื่องหั่น", "ตัวกรองข้อมูลแบบ visual", "กราฟแท่ง", "ตาราง", "b", "Slicer = visual filter"),
            ("Power BI Service ใช้ทำอะไร?", "เขียนโค้ด", "แชร์และดู report ออนไลน์", "ติดตั้งซอฟต์แวร์", "สร้างเว็บไซต์", "b", "Power BI Service แชร์ report ออนไลน์"),
            ("Calculated Column ต่างจาก Measure อย่างไร?", "ไม่ต่าง", "Column คำนวณทีละแถว Measure คำนวณตาม context", "Column เร็วกว่า", "Measure ง่ายกว่า", "b", "Column ทีละแถว, Measure ตาม filter context"),
            ("R ใน Row-Level Security (RLS) หมายถึง?", "Report", "Row", "Relationship", "Refresh", "b", "RLS = Row-Level Security"),
        ]
    },
    "Cybersecurity": {
        "pre_test": [
            ("Phishing คืออะไร?", "การตกปลา", "การหลอกลวงทางอินเทอร์เน็ตเพื่อขโมยข้อมูล", "ไวรัส", "แฮกเว็บ", "b", "Phishing หลอกให้เปิดเผยข้อมูลส่วนตัว"),
            ("Password ที่แข็งแรงควรมีลักษณะอย่างไร?", "ชื่อตัวเอง", "ยาว 12+ ตัว มีตัวเลข ตัวอักษร สัญลักษณ์", "123456", "password", "b", "Password ดีต้องยาวและซับซ้อน"),
            ("2FA (Two-Factor Authentication) คืออะไร?", "มี password 2 ตัว", "ยืนยันตัวตน 2 ขั้นตอน", "ล็อคอิน 2 ครั้ง", "มีอีเมล 2 ตัว", "b", "2FA ยืนยันตัวตน 2 ปัจจัย"),
            ("Malware คืออะไร?", "ซอฟต์แวร์ดี", "ซอฟต์แวร์อันตราย", "ฮาร์ดแวร์", "เกม", "b", "Malware = ซอฟต์แวร์ที่เป็นอันตราย"),
            ("Social Engineering คืออะไร?", "สร้าง social media", "การหลอกลวงโดยใช้จิตวิทยา", "การเขียนโค้ด", "การสร้างเว็บ", "b", "Social Engineering ใช้จิตวิทยาหลอกลวง"),
        ],
        "post_test": [
            ("Ransomware ทำอะไร?", "เร่งเครื่อง", "เข้ารหัสไฟล์แล้วเรียกค่าไถ่", "ลบไวรัส", "สำรองข้อมูล", "b", "Ransomware เข้ารหัสไฟล์เรียกค่าไถ่"),
            ("VPN ใช้ทำอะไร?", "เพิ่มความเร็วเน็ต", "เข้ารหัสการเชื่อมต่อเพื่อความปลอดภัย", "สร้างเว็บ", "ส่งอีเมล", "b", "VPN เข้ารหัสข้อมูลบนเครือข่าย"),
            ("Zero-Day Attack คืออะไร?", "โจมตีวันแรกของปี", "โจมตีช่องโหว่ที่ยังไม่มี patch", "ไม่มีอยู่จริง", "โจมตีตอนเที่ยงคืน", "b", "Zero-Day = ช่องโหว่ที่ยังไม่มี patch"),
            ("Firewall ทำหน้าที่อะไร?", "ดับไฟ", "กรองและควบคุมการเข้าออกเครือข่าย", "เพิ่มความเร็ว", "สร้างเว็บ", "b", "Firewall กรอง traffic เครือข่าย"),
            ("การ Backup ข้อมูลควรทำอย่างไร?", "ไม่ต้องทำ", "ทำสม่ำเสมอ เก็บหลายที่ ทดสอบ restore", "ทำปีละครั้ง", "เก็บที่เดียว", "b", "Backup ต้องทำบ่อยและเก็บหลายที่"),
        ]
    },
    "Excel": {
        "pre_test": [
            ("Cell ใน Excel คืออะไร?", "มือถือ", "ช่องเก็บข้อมูล", "แท็บ", "แถว", "b", "Cell = ช่องสำหรับเก็บข้อมูล"),
            ("สูตร SUM ใช้ทำอะไร?", "นับจำนวน", "รวมค่าตัวเลข", "หาค่าเฉลี่ย", "หาค่าสูงสุด", "b", "SUM รวมค่าตัวเลข"),
            ("การอ้างอิง Cell แบบ Absolute ใช้เครื่องหมายอะไร?", "&", "$", "#", "@", "b", "$ ล็อค cell reference เช่น $A$1"),
            ("VLOOKUP ใช้ทำอะไร?", "ลบข้อมูล", "ค้นหาข้อมูลจากตาราง", "สร้างกราฟ", "จัดหน้า", "b", "VLOOKUP ค้นหาข้อมูลในแนวตั้ง"),
            ("Pivot Table ใช้ทำอะไร?", "หมุนตาราง", "สรุปและวิเคราะห์ข้อมูลขนาดใหญ่", "สร้างรูปภาพ", "พิมพ์เอกสาร", "b", "Pivot Table สรุปข้อมูลขนาดใหญ่"),
        ],
        "post_test": [
            ("INDEX-MATCH ดีกว่า VLOOKUP อย่างไร?", "เร็วกว่า", "ค้นหาได้ทุกทิศทาง ไม่จำกัดคอลัมน์", "ง่ายกว่า", "ไม่ต่างกัน", "b", "INDEX-MATCH ยืดหยุ่นกว่า VLOOKUP"),
            ("Conditional Formatting ใช้ทำอะไร?", "ลบข้อมูล", "จัดรูปแบบตามเงื่อนไข", "สร้างสูตร", "พิมพ์", "b", "เปลี่ยนรูปแบบเซลล์ตามเงื่อนไข"),
            ("COUNTIF ใช้ทำอะไร?", "นับทุก cell", "นับ cell ที่ตรงเงื่อนไข", "รวมค่า", "หาค่าเฉลี่ย", "b", "COUNTIF นับตามเงื่อนไขที่กำหนด"),
            ("Data Validation ใช้ทำอะไร?", "ลบข้อมูล", "จำกัดประเภทข้อมูลที่ป้อน", "สร้างกราฟ", "ส่งอีเมล", "b", "Data Validation ควบคุมการป้อนข้อมูล"),
            ("Macro ใน Excel คืออะไร?", "ขนาดใหญ่", "ชุดคำสั่งอัตโนมัติ", "กราฟแบบพิเศษ", "ฟอนต์ชนิดหนึ่ง", "b", "Macro = ชุดคำสั่งทำงานอัตโนมัติ"),
        ]
    },
}

# Keyword matching for courses
KEYWORD_MAP = {
    "Python": "Python Programming",
    "ผู้นำ": "ภาวะผู้นำ",
    "Project": "Project Management",
    "ปลอดภัย": "ความปลอดภัย",
    "สื่อสาร": "การสื่อสาร",
    "Time": "Time Management",
    "Data Analytics": "Data Analytics",
    "Power BI": "Power BI",
    "Cyber": "Cybersecurity",
    "Excel": "Excel",
}

app = create_app()
with app.app_context():
    courses = LMSCourse.query.all()
    print(f"Found {len(courses)} courses\n")
    
    created_quizzes = 0
    created_questions = 0
    
    for course in courses:
        # Find matching quiz data
        matched_key = None
        for keyword, data_key in KEYWORD_MAP.items():
            if keyword.lower() in course.title.lower():
                matched_key = data_key
                break
        
        if not matched_key or matched_key not in QUIZ_DATA:
            print(f"  SKIP: {course.title} (no quiz data)")
            continue
        
        data = QUIZ_DATA[matched_key]
        print(f"  Course: {course.title}")
        
        for quiz_type in ['pre_test', 'post_test']:
            existing = LMSQuiz.query.filter_by(course_id=course.id, quiz_type=quiz_type).first()
            if existing:
                print(f"    {quiz_type}: already exists (id={existing.id}, {len(existing.questions)} questions)")
                continue
            
            label = "Pre-Test" if quiz_type == "pre_test" else "Post-Test"
            quiz = LMSQuiz(
                course_id=course.id,
                quiz_type=quiz_type,
                title=f"{label}: {course.title}",
                description=f"แบบทดสอบ{('ก่อน' if quiz_type == 'pre_test' else 'หลัง')}เรียน {course.title}",
                time_limit_minutes=15,
                passing_score=60,
                max_attempts=0,
                is_active=True
            )
            db.session.add(quiz)
            db.session.flush()
            created_quizzes += 1
            
            questions = data.get(quiz_type, [])
            for i, (q_text, opt_a, opt_b, opt_c, opt_d, correct, explanation) in enumerate(questions, 1):
                q = LMSQuizQuestion(
                    quiz_id=quiz.id,
                    question_text=q_text,
                    option_a=opt_a,
                    option_b=opt_b,
                    option_c=opt_c,
                    option_d=opt_d,
                    correct_answer=correct,
                    explanation=explanation,
                    order_index=i
                )
                db.session.add(q)
                created_questions += 1
            
            print(f"    {quiz_type}: created with {len(questions)} questions")
    
    db.session.commit()
    print(f"\nDone! Created {created_quizzes} quizzes, {created_questions} questions")
