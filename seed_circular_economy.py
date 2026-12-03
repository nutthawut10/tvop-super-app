"""
Seed Circular Economy course — lesson, Pre-Test & Post-Test (20 questions each)
"""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dotenv import load_dotenv

load_dotenv()

from app import create_app, db
from app.models import LMSCategory, LMSCourse, LMSLesson, LMSQuiz, LMSQuizQuestion

COURSE_TITLE = (
    'CIRCULAR ECONOMY เศรษฐกิจหมุนเวียนกับการขับเคลื่อนสู่การพัฒนาอย่างยั่งยืน'
)

COURSE_DESCRIPTION = (
    'หลักสูตรออนไลน์จากสัมมนาเศรษฐกิจหมุนเวียน (Circular Economy) '
    'ที่จัดโดยสภาอุตสาหกรรมแห่งประเทศไทย ร่วมกับสถาบันรับรองมาตรฐาน ISO '
    'ครอบคลุมแนวคิดเศรษฐกิจหมุนเวียน มาตรฐาน มตช. 2-2562 และ ISO/TC 323 '
    'การเปลี่ยนผ่านจาก Linear Economy สู่ Circular Economy '
    'เครื่องมือประเมินผลกระทบสิ่งแวดล้อม (LCA) Eco-design '
    'การจัดการขยะพลาสติก โมเดล BCG ของประเทศไทย '
    'และแนวทางปฏิบัติในองค์กรอุตสาหกรรมเพื่อความยั่งยืน'
)

COURSE_SHORT_DESCRIPTION = (
    'เรียนรู้เศรษฐกิจหมุนเวียน มาตรฐาน ISO/มตช. และแนวทางขับเคลื่อนความยั่งยืนในองค์กร'
)

LESSON_TITLE = 'สัมมนาเศรษฐกิจหมุนเวียนกับการพัฒนาอย่างยั่งยืน'

LESSON_DESCRIPTION = (
    'วิดีโอบันทึกสัมมนาเศรษฐกิจหมุนเวียน (Circular Economy) '
    'โดยวิทยากรจาก SCG Chemicals และผู้เชี่ยวชาญด้านมาตรฐาน '
    'อธิบายปัญหาโลกที่ต้องใช้ทรัพยากรเทียบเท่า 3 โลก ผลกระทบก๊าซเรือนกระจก '
    'วงจร Linear Economy (Take-Make-Dispose) เป้าหมาย Zero Waste '
    'เครื่องมือ LCA และ Eco-design การรีไซเคิลทางเคมี '
    'โมเดล BCG (Bio-Circular-Green Economy) '
    'ตัวอย่างโครงการชุมชนไร้ขยะของ SCG Chemicals '
    'และแนวทาง Green Procurement สำหรับองค์กรอุตสาหกรรม'
)

YOUTUBE_URL = 'https://www.youtube.com/watch?v=4ixnwcooBn0'

# (question_text, option_a, option_b, option_c, option_d, correct, explanation)
QUESTIONS = [
    (
        'จากข้อมูลของวิทยากรในสัมมนา หากประชากรโลกเพิ่มขึ้นเป็นเกือบหมื่นล้านคน แต่ยังใช้ทรัพยากรในรูปแบบเดิม จะเกิดผลกระทบอย่างไร',
        'ชั้นบรรยากาศจะหนาขึ้นและช่วยกรองแสงแดดได้ดีกว่าเดิม',
        'เทคโนโลยีจะช่วยผลิตวัตถุดิบใหม่ขึ้นมาทดแทนได้ทั้งหมดโดยไม่ต้องกังวล',
        'ปริมาณขยะบนโลกจะลดลงไปเองเนื่องจากการเผาไหม้ที่สมบูรณ์',
        'ทรัพยากรบนโลกใบเดียวจะไม่เพียงพอ และอาจต้องใช้ทรัพยากรเทียบเท่ากับโลกถึง 3 ใบ',
        'd',
        'หากยังใช้ทรัพยากรแบบเดิม จะต้องใช้ทรัพยากรเทียบเท่าโลกถึง 3 ใบ',
    ),
    (
        'หน่วยงานใดร่วมกับสภาอุตสาหกรรมแห่งประเทศไทยในการจัดสัมมนาและผลักดันมาตรฐานนี้ตามที่ระบุในคลิป',
        'สถาบันรับรองมาตรฐาน ISO (สอช. หรือ MASCI)',
        'กรมการขนส่งทางบก',
        'การท่องเที่ยวแห่งประเทศไทย',
        'ตลาดหลักทรัพย์แห่งประเทศไทย',
        'a',
        'สอช./MASCI ร่วมกับสภาอุตสาหกรรมแห่งประเทศไทยจัดสัมมนาและผลักดันมาตรฐาน',
    ),
    (
        'มาตรฐานของประเทศไทยฉบับใดที่ถูกนำมาใช้อ้างอิงเกี่ยวกับคำศัพท์และนิยามของเศรษฐกิจหมุนเวียนในสัมมนา',
        'มตช. 45001',
        'มตช. 2-2562',
        'มอก. 18001',
        'มอก. 9001',
        'b',
        'มตช. 2-2562 กำหนดคำศัพท์และนิยามเศรษฐกิจหมุนเวียนของไทย',
    ),
    (
        'องค์กรมาตรฐานสากล (ISO) ได้ทำการตั้งคณะกรรมการทางเทคนิคชุดใดขึ้นมาเพื่อพัฒนามาตรฐานสากลด้าน Circular Economy โดยเฉพาะ',
        'ISO/TC 176',
        'ISO/TC 323',
        'ISO/TC 207',
        'ISO/TC 242',
        'b',
        'ISO/TC 323 เป็นคณะกรรมการเฉพาะด้าน Circular Economy',
    ),
    (
        'ตามสไลด์ของ SCG Chemicals ปัญหาเร่งด่วนในปัจจุบันที่เป็นตัวขับเคลื่อน (Drivers) ให้ต้องเปลี่ยนมาใช้เศรษฐกิจหมุนเวียนคือข้อใด',
        'การลดลงของราคาน้ำมันดิบในตลาดโลก',
        'การขาดแคลนแรงงานมีฝีมือในโรงงานอุตสาหกรรม',
        'การเปลี่ยนแปลงสภาพภูมิอากาศ (Climate Change) และวิกฤตขยะพลาสติกในทะเล',
        'การเพิ่มขึ้นของภาษีมูลค่าเพิ่มในประเทศ',
        'c',
        'Climate Change และวิกฤตขยะพลาสติกเป็นตัวขับเคลื่อนหลัก',
    ),
    (
        "วิทยากรเปรียบเปรย 'ก๊าซเรือนกระจก' (Greenhouse Gases) บนชั้นบรรยากาศของโลกว่าเสมือนกับสิ่งใดที่ทำให้เกิดความร้อนสะสม",
        'เครื่องปรับอากาศที่เปิดทิ้งไว้',
        'เตาแก๊สหรือหลังคากระจกของเรือนเพาะชำที่กักเก็บความร้อนไว้ไม่ให้ระบายออก',
        'พัดลมระบายอากาศอุตสาหกรรม',
        'ก้อนน้ำแข็งขนาดยักษ์ที่ลอยอยู่ในอวกาศ',
        'b',
        'ก๊าซเรือนกระจกทำหน้าที่เหมือนเรือนกระจกกักเก็บความร้อน',
    ),
    (
        "โมเดลเศรษฐกิจแบบดั้งเดิมที่เรียกว่า 'Linear Economy' มีวงจรการทำงานอย่างไรที่ก่อให้เกิดปัญหาสิ่งแวดล้อม",
        'การลดการผลิตสินค้าเพื่อรักษาสมดุลธรรมชาติ',
        'ดึงทรัพยากรมาใช้ ผลิตเป็นสินค้า ใช้งาน แล้วทิ้งเป็นของเสีย (Take - Make - Dispose)',
        'การแชร์ทรัพยากรร่วมกันระหว่างชุมชนและโรงงาน',
        'การนำขยะกลับมาหลอมใช้ใหม่ซ้ำๆ จนไม่เหลือทิ้ง',
        'b',
        'Linear Economy คือ Take-Make-Dispose ที่ก่อปัญหาสิ่งแวดล้อม',
    ),
    (
        "เป้าหมายหลักของการนำหลักการ 'Circular Economy' มาประยุกต์ใช้ในอุตสาหกรรมคือข้อใด",
        'การย้ายฐานการผลิตไปยังประเทศที่มีกฎหมายสิ่งแวดล้อมผ่อนปรน',
        'การเพิ่มการใช้วัตถุดิบซิงเกิลยูส (Single-use) เพื่อความสะอาดสูงสุด',
        'การเปลี่ยนมาใช้แรงงานคนแทนเครื่องจักรเพื่อประหยัดไฟฟ้า',
        'การรักษาคุณค่าของวัตถุดิบและผลิตภัณฑ์ให้อยู่ในระบบเศรษฐกิจยาวนานที่สุด และลดของเสียให้เป็นศูนย์ (Zero Waste)',
        'd',
        'เป้าหมายคือรักษาคุณค่าทรัพยากรและลดของเสียให้เป็นศูนย์',
    ),
    (
        'เครื่องมือใดที่ถูกกล่าวถึงว่ามีความสำคัญในการประเมินผลกระทบสิ่งแวดล้อมของผลิตภัณฑ์ตั้งแต่ขั้นตอนแรกจนถึงขั้นตอนสุดท้าย',
        'การตรวจสอบงบดุลทางบัญชี (Financial Auditing)',
        'การประเมินผลงานประจำปีของพนักงาน (KPI Assessment)',
        'การประเมินวัฏจักรชีวิตของผลิตภัณฑ์ (Life Cycle Assessment: LCA)',
        'การสำรวจความพึงพอใจของลูกค้าหลังการขาย',
        'c',
        'LCA ประเมินผลกระทบสิ่งแวดล้อมตลอดวงจรชีวิตผลิตภัณฑ์',
    ),
    (
        "คำว่า 'Eco-design' หรือการออกแบบเชิงนิเวศเศรษฐกิจ ควรเริ่มต้นปฏิบัติในขั้นตอนใดของธุรกิจ",
        'ตั้งแต่ช่วงเริ่มต้นวางแผนและออกแบบผลิตภัณฑ์ (Upstream / Design Stage)',
        'หลังจากที่สินค้าถูกส่งคืนจากลูกค้าเนื่องจากชำรุด',
        'ขั้นตอนการทำลายและฝังกลบซากสินค้า',
        'ขั้นตอนการตั้งราคาและทำการตลาดออนไลน์',
        'a',
        'Eco-design เริ่มตั้งแต่ขั้นตอนการออกแบบผลิตภัณฑ์',
    ),
    (
        'ตามแนวคิดการจัดการขยะพลาสติกที่ยั่งยืน การนำพลาสติกใช้แล้วมาผ่านกระบวนการทางเคมีเพื่อเปลี่ยนกลับเป็นวัตถุดิบตั้งต้น (เช่น น้ำมันดิบหรือแนฟทา) เรียกว่าอะไร',
        'Incineration (การเผาทำลาย)',
        'Chemical / Advanced Recycling (การรีไซเคิลทางเคมี)',
        'Composting (การทำปุ๋ยหมัก)',
        'Mechanical Recycling (การรีไซเคิลเชิงกล)',
        'b',
        'การรีไซเคิลทางเคมีเปลี่ยนพลาสติกกลับเป็นวัตถุดิบตั้งต้น',
    ),
    (
        "ข้อใดคือองค์ประกอบสำคัญในตัวย่อของโมเดลเศรษฐกิจใหม่ของประเทศไทย 'BCG Model'",
        'Business Group, Capital Growth, Global Market',
        'Blue Sky, Clean Air, Global Warming Reduction',
        'Bio Economy, Circular Economy, Green Economy',
        'Basic Commerce, Digital Government, Blockchain Technology',
        'c',
        'BCG = Bio Economy, Circular Economy, Green Economy',
    ),
    (
        'ในมุมมองของภาคธุรกิจและการพัฒนาอย่างยั่งยืน การทำเศรษฐกิจหมุนเวียนส่งผลดีต่อภาพลักษณ์และการแข่งขันขององค์กรอย่างไร',
        'ทำให้พนักงานในบริษัทไม่ต้องทำงานหนักเพราะกระบวนการสั้นลง',
        'ช่วยตอบสนองต่อความต้องการของคู่ค้าระดับสากล เพิ่มโอกาสการเข้าถึงเงินทุนสีเขียว (Green Finance) และลดความเสี่ยงทางธุรกิจ',
        'ช่วยลดขั้นตอนกฎหมายทำให้ไม่ต้องขอใบอนุญาตประกอบกิจการโรงงาน',
        'ทำให้องค์กรสามารถขึ้นราคาสินค้าได้ตามใจชอบโดยไม่มีคู่แข่ง',
        'b',
        'เศรษฐกิจหมุนเวียนช่วยเข้าถึง Green Finance และลดความเสี่ยงธุรกิจ',
    ),
    (
        "หลักการคิดแบบ 'Systems Thinking' หรือการคิดเชิงระบบ ที่วิทยากรสนับสนุนให้นำมาใช้ มีความหมายตรงกับข้อใด",
        'การมองภาพรวมและเข้าใจความเชื่อมโยงระหว่างทุกองค์ประกอบในห่วงโซ่คุณค่า ตั้งแต่ต้นน้ำถึงปลายน้ำ',
        'การจำกัดความคิดให้อยู่เฉพาะในแผนกของตนเองเพื่อป้องกันความขัดแย้ง',
        'การเปลี่ยนโครงสร้างองค์กรให้เหลือผู้บริหารเพียงคนเดียว',
        'การลงโปรแกรมคอมพิวเตอร์ระบบปฏิบัติการใหม่ล่าสุดในสำนักงาน',
        'a',
        'Systems Thinking คือการมองภาพรวมและความเชื่อมโยงในห่วงโซ่คุณค่า',
    ),
    (
        'เหตุใดโมเดลธุรกิจหมุนเวียนจึงให้ความสำคัญกับการซ่อมแซมและการปรับสภาพใหม่ (Repair & Remanufacture) มากกว่าการนำไปหลอมรีไซเคิลตั้งแต่แรก',
        'เพราะการรีไซเคิลเป็นสิ่งที่ผิดกฎหมายมาตรฐานอุตสาหกรรม',
        'เพราะการรีไซเคิลทำให้สินค้ามีราคาแพงขึ้นเสมอ',
        'เพราะการซ่อมแซมและการปรับสภาพช่วยรักษาคุณค่าเดิมและพลังงานที่สะสมในตัวผลิตภัณฑ์ไว้ได้ดีกว่า โดยไม่ต้องเสียพลังงานและทรัพยากรเพิ่มในการหลอมใหม่ทั้งหมด',
        'เพราะต้องการให้ผู้บริโภคเสียเวลาศึกษาวิธีซ่อมแซมด้วยตนเอง',
        'c',
        'การซ่อมแซมรักษาคุณค่าและพลังงานที่สะสมในผลิตภัณฑ์ได้ดีกว่าการหลอมใหม่',
    ),
    (
        'ความร่วมมือในรูปแบบใดที่ SCG Chemicals แสดงให้เห็นเป็นตัวอย่างในการขับเคลื่อนเศรษฐกิจหมุนเวียนในระดับชุมชน',
        'การบังคับให้ทุกครัวเรือนหยุดใช้สินค้าพลาสติกทุกประเภททันที',
        'โครงการคัดแยกของเสียร่วมกับชุมชน โรงเรียน และวัด เพื่อสร้างต้นแบบชุมชนไร้ขยะและนำพลาสติกกลับเข้าสู่กระบวนการรีไซเคิล',
        'การแจกเงินสดให้แก่ทุกคนที่ยอมถ่ายรูปคู่กับถังขยะ',
        'การเปิดโรงงานให้ชุมชนเข้ามาใช้เครื่องจักรฟรีโดยไม่มีคนดูแล',
        'b',
        'SCG Chemicals ร่วมมือชุมชน โรงเรียน วัด คัดแยกขยะสร้างชุมชนไร้ขยะ',
    ),
    (
        'ข้อใดเป็นแนวทางปฏิบัติที่ถูกต้องของพนักงานจัดซื้อ (Procurement) ในองค์กรที่ต้องการปฏิบัติตามหลักเศรษฐกิจหมุนเวียน',
        'ยกเลิกการซื้อวัตถุดิบทุกชนิดและใช้เฉพาะของเก่าในโรงงานเท่านั้น',
        'เลือกซื้อวัตถุดิบที่มีราคาถูกที่สุดโดยไม่ต้องสนใจแหล่งที่มาหรือมาตรฐานสิ่งแวดล้อม',
        'พิจารณาเลือกซื้อวัตถุดิบที่รีไซเคิลได้ มีส่วนผสมจากวัสดุหมุนเวียน หรือมาจากคู่ค้าที่มีนโยบายความยั่งยืนที่ชัดเจน (Green Procurement)',
        'สั่งซื้อวัตถุดิบในปริมาณที่มากเกินความจำเป็น 3 เท่าเพื่อความอุ่นใจ',
        'c',
        'Green Procurement เลือกวัตถุดิบรีไซเคิลและคู่ค้าที่มีนโยบายความยั่งยืน',
    ),
    (
        'เมื่อพิจารณาตามวงจรคุณภาพ PDCA การตรวจติดตามภายใน (Internal Audit) และการประเมินการปฏิบัติตามกฎหมายสิ่งแวดล้อมของระบบเศรษฐกิจหมุนเวียน จัดอยู่ในขั้นตอนใด',
        'C - Check (การตรวจสอบ)',
        'A - Act (การปรับปรุงแก้ไข)',
        'D - Do (การปฏิบัติ)',
        'P - Plan (การวางแผน)',
        'a',
        'Internal Audit อยู่ในขั้นตอน Check ของ PDCA',
    ),
    (
        'ข้อใดเป็นทัศนคติ (Mindset) ที่ไม่ถูกต้องและเป็นอุปสรรคต่อการเปลี่ยนผ่านสู่เศรษฐกิจหมุนเวียนในองค์กร',
        'เรื่องสิ่งแวดล้อมและขยะเป็นหน้าที่ของฝ่ายแม่บ้านและเทศบาลเท่านั้น ไม่เกี่ยวกับฝ่ายผลิตหรือผู้บริหาร',
        "การมองว่าขยะหรือของเสียจากกระบวนการผลิตคือ 'ทรัพยากรที่อยู่ผิดที่' และสามารถนำมาสร้างมูลค่าเพิ่มได้",
        'ความเชื่อมั่นว่านวัตกรรมและเทคโนโลยีใหม่ๆ สามารถช่วยปิดลูปวัสดุได้ดียิ่งขึ้น',
        'การเปิดใจเรียนรู้มาตรฐานใหม่ๆ เช่น มตช. 2-2562 หรือมาตรฐาน ISO เพื่อนำมาพัฒนาองค์กร',
        'a',
        'การมองว่าสิ่งแวดล้อมเป็นหน้าที่ฝ่ายแม่บ้านเท่านั้นเป็นอุปสรรคต่อการเปลี่ยนผ่าน',
    ),
    (
        'บทสรุปที่วิทยากรและผู้จัดงานสัมมนามุ่งหวังให้ผู้เข้าร่วมสัมมนานำกลับไปดำเนินการต่อคือข้อใด',
        'การเร่งระบายสินค้าเก่าทิ้งเพื่อเตรียมซื้อเครื่องจักรใหม่',
        'การเก็บเอกสารสไลด์สัมมนาไว้บนคอมพิวเตอร์โดยไม่ได้เปิดดูอีก',
        'การนำความรู้และหลักการเศรษฐกิจหมุนเวียนไปปรับใช้จริงในองค์กร เริ่มต้นจากจุดเล็กๆ และสร้างความร่วมมือข้ามเครือข่ายเพื่อความยั่งยืน',
        'การหยุดกระบวนการผลิตทั้งหมดชั่วคราวเพื่อรอมาตรฐาน ISO ฉบับสมบูรณ์',
        'c',
        'เป้าหมายคือนำความรู้ไปปรับใช้จริงในองค์กรและสร้างความร่วมมือเพื่อความยั่งยืน',
    ),
]

CATEGORY_NAME = 'ความยั่งยืน & สิ่งแวดล้อม'


def _add_questions(quiz):
    for i, (q_text, opt_a, opt_b, opt_c, opt_d, correct, explanation) in enumerate(QUESTIONS, 1):
        db.session.add(LMSQuizQuestion(
            quiz_id=quiz.id,
            question_text=q_text,
            option_a=opt_a,
            option_b=opt_b,
            option_c=opt_c,
            option_d=opt_d,
            correct_answer=correct,
            explanation=explanation,
            order_index=i,
        ))


def seed():
    app = create_app()
    with app.app_context():
        existing = LMSCourse.query.filter_by(title=COURSE_TITLE).first()
        if existing:
            print(f'Course already exists (id={existing.id}). Updating...')
            course = existing
            course.description = COURSE_DESCRIPTION
            course.short_description = COURSE_SHORT_DESCRIPTION
            course.is_published = True
            course.is_featured = True
            course.difficulty = 'beginner'
            course.estimated_hours = 2.0
        else:
            category = LMSCategory.query.filter_by(name=CATEGORY_NAME).first()
            if not category:
                category = LMSCategory(
                    name=CATEGORY_NAME,
                    description='หลักสูตรด้านความยั่งยืน เศรษฐกิจหมุนเวียน และสิ่งแวดล้อม',
                    icon='fas fa-leaf',
                    color='#22c55e',
                    order_index=6,
                )
                db.session.add(category)
                db.session.flush()
                print(f'Created category: {category.name} (id={category.id})')

            course = LMSCourse(
                title=COURSE_TITLE,
                description=COURSE_DESCRIPTION,
                short_description=COURSE_SHORT_DESCRIPTION,
                category_id=category.id,
                difficulty='beginner',
                estimated_hours=2.0,
                is_published=True,
                is_featured=True,
            )
            db.session.add(course)
            db.session.flush()
            print(f'Created course: {course.title} (id={course.id})')

        lesson = LMSLesson.query.filter_by(course_id=course.id, order_index=0).first()
        if lesson:
            lesson.title = LESSON_TITLE
            lesson.description = LESSON_DESCRIPTION
            lesson.video_url = YOUTUBE_URL
            lesson.video_type = 'youtube'
            lesson.duration_minutes = 116
            lesson.video_duration_seconds = 6936
            lesson.is_preview = True
            lesson.content_type = 'video'
            print(f'Updated lesson (id={lesson.id})')
        else:
            lesson = LMSLesson(
                course_id=course.id,
                title=LESSON_TITLE,
                description=LESSON_DESCRIPTION,
                video_url=YOUTUBE_URL,
                video_type='youtube',
                duration_minutes=116,
                video_duration_seconds=6936,
                order_index=0,
                is_preview=True,
                content_type='video',
            )
            db.session.add(lesson)
            db.session.flush()
            print(f'Created lesson (id={lesson.id})')

        for quiz_type, label in [('pre_test', 'Pre-Test'), ('post_test', 'Post-Test')]:
            quiz = LMSQuiz.query.filter_by(course_id=course.id, quiz_type=quiz_type).first()
            if quiz:
                LMSQuizQuestion.query.filter_by(quiz_id=quiz.id).delete()
                quiz.title = f'{label}: {COURSE_TITLE}'
                quiz.description = (
                    f'แบบทดสอบ{("ก่อน" if quiz_type == "pre_test" else "หลัง")}เรียน '
                    f'เศรษฐกิจหมุนเวียน — 20 ข้อ'
                )
                quiz.time_limit_minutes = 30
                quiz.passing_score = 60
                quiz.is_required = True
                quiz.is_active = True
                print(f'Updated {quiz_type} (id={quiz.id}), re-seeding questions...')
            else:
                quiz = LMSQuiz(
                    course_id=course.id,
                    quiz_type=quiz_type,
                    title=f'{label}: {COURSE_TITLE}',
                    description=(
                        f'แบบทดสอบ{("ก่อน" if quiz_type == "pre_test" else "หลัง")}เรียน '
                        f'เศรษฐกิจหมุนเวียน — 20 ข้อ'
                    ),
                    time_limit_minutes=30,
                    passing_score=60,
                    max_attempts=0,
                    is_required=True,
                    is_active=True,
                )
                db.session.add(quiz)
                db.session.flush()
                print(f'Created {quiz_type} (id={quiz.id})')

            _add_questions(quiz)
            print(f'  Added {len(QUESTIONS)} questions to {quiz_type}')

        db.session.commit()
        print('\nDone! Circular Economy course seeded successfully.')


if __name__ == '__main__':
    seed()
