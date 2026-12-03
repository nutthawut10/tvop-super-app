"""
LMS Sample Data Seeder
สร้างข้อมูลตัวอย่าง LMS: หมวดหมู่ 5 กลุ่ม, หลักสูตร 10 รายการ, 
บทเรียน 3-4 บทต่อหลักสูตร, เหรียญตรา, เส้นทางการเรียนรู้, และแจ้งเตือน
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dotenv import load_dotenv
load_dotenv()

from app import create_app, db
from app.models import (
    LMSCategory, LMSCourse, LMSLesson, LMSBadge,
    LMSLearningPath, LMSPathCourse, LMSNotification
)

app = create_app()

# ============================================================
# Thumbnail mapping
# ============================================================
THUMB_BASE = '/static/lms/thumbnails/'
THUMBS = {
    'excel':         'lms_thumb_excel_1772890446731.png',
    'python':        'lms_thumb_python_1772890464952.png',
    'leadership':    'lms_thumb_leadership_1772890482418.png',
    'safety':        'lms_thumb_safety_1772890503247.png',
    'communication': 'lms_thumb_communication_1772890519568.png',
    'project':       'lms_thumb_project_1772890536687.png',
    'data':          'lms_thumb_data_1772890565014.png',
    'powerbi':       'lms_thumb_powerbi_1772890580851.png',
    'time':          'lms_thumb_time_1772890596717.png',
    'cyber':         'lms_thumb_cyber_1772890610710.png',
}

def thumb(key):
    return THUMB_BASE + THUMBS[key]

# ============================================================
# YouTube videos (real educational videos)
# ============================================================
YOUTUBE = {
    'excel': [
        'https://www.youtube.com/watch?v=Vl0H9BgMBcQ',  # Excel basics
        'https://www.youtube.com/watch?v=K2m0KVUH2Ls',  # Pivot tables
        'https://www.youtube.com/watch?v=0nbkaYsR94c',  # VLOOKUP
    ],
    'python': [
        'https://www.youtube.com/watch?v=kqtD5dpn9C8',  # Python basics
        'https://www.youtube.com/watch?v=rfscVS0vtbw',  # Full course
        'https://www.youtube.com/watch?v=HGOBQPFzWKo',  # Intermediate
    ],
    'leadership': [
        'https://www.youtube.com/watch?v=pYKH2uSax8U',  # Leadership
        'https://www.youtube.com/watch?v=18UVXW-x2_8',  # Great leaders
        'https://www.youtube.com/watch?v=KI9bGiU6nnM',  # Start with why
    ],
    'safety': [
        'https://www.youtube.com/watch?v=fJL2Y4Ilcro',  # Workplace safety
        'https://www.youtube.com/watch?v=dN8W-VscpRU',  # Safety training
        'https://www.youtube.com/watch?v=gGY2XObhDr0',  # Fire safety
        'https://www.youtube.com/watch?v=bMjtkVbKaiM',  # PPE
    ],
    'communication': [
        'https://www.youtube.com/watch?v=HAnw168huqA',  # Communication
        'https://www.youtube.com/watch?v=R1vskiVDwl4',  # Effective speaking
        'https://www.youtube.com/watch?v=eIho2S0ZahI',  # Body language
    ],
    'project': [
        'https://www.youtube.com/watch?v=rBSCvPYGnTc',  # PM fundamentals
        'https://www.youtube.com/watch?v=uJvz5ZmLat0',  # Agile
        'https://www.youtube.com/watch?v=GhKqb5nzhKQ',  # Scrum
    ],
    'data': [
        'https://www.youtube.com/watch?v=yZvFH7B6gKI',  # Data analytics
        'https://www.youtube.com/watch?v=r-uOLxNrNk8',  # Stats basics
        'https://www.youtube.com/watch?v=_vdN84rp9ao',  # SQL intro
    ],
    'powerbi': [
        'https://www.youtube.com/watch?v=AGrl-H87pRU',  # Power BI intro
        'https://www.youtube.com/watch?v=3u7MQz1EyPY',  # Dashboards
        'https://www.youtube.com/watch?v=TmhQCQr_DCA',  # DAX
    ],
    'time': [
        'https://www.youtube.com/watch?v=iONDebHX9qk',  # Time MGMT
        'https://www.youtube.com/watch?v=oTugjssqOT0',  # Eisenhower
        'https://www.youtube.com/watch?v=2paoNvG5Nmo',  # Pomodoro
    ],
    'cyber': [
        'https://www.youtube.com/watch?v=inWWhr5tnEA',  # Cybersecurity 101
        'https://www.youtube.com/watch?v=sdpxddDzXfE',  # Phishing
        'https://www.youtube.com/watch?v=NFR5IXTvMts',  # Password security
        'https://www.youtube.com/watch?v=_GzE99AmAQU',  # Social engineering
    ],
}

# ============================================================
# SEED DATA
# ============================================================

CATEGORIES = [
    {
        'name': 'เทคโนโลยีสารสนเทศ',
        'description': 'หลักสูตรด้านไอที โปรแกรม และเทคโนโลยีดิจิทัล',
        'icon': 'fas fa-laptop-code',
        'color': '#6366f1',
    },
    {
        'name': 'ทักษะผู้นำ & การบริหาร',
        'description': 'พัฒนาภาวะผู้นำ การบริหารงาน และทีมงาน',
        'icon': 'fas fa-users-cog',
        'color': '#8b5cf6',
    },
    {
        'name': 'ความปลอดภัย & อาชีวอนามัย',
        'description': 'ความปลอดภัยในสถานที่ทำงาน มาตรฐานอุตสาหกรรม',
        'icon': 'fas fa-shield-alt',
        'color': '#f59e0b',
    },
    {
        'name': 'Soft Skills',
        'description': 'ทักษะการสื่อสาร การทำงานเป็นทีม บริหารเวลา',
        'icon': 'fas fa-comments',
        'color': '#10b981',
    },
    {
        'name': 'Data & Analytics',
        'description': 'วิเคราะห์ข้อมูล สร้าง Dashboard และ Business Intelligence',
        'icon': 'fas fa-chart-bar',
        'color': '#ec4899',
    },
]

COURSES = [
    # IT Courses
    {
        'title': 'Excel Mastery สำหรับองค์กร',
        'description': 'เรียนรู้ Excel ตั้งแต่พื้นฐานจนถึง Pivot Table, VLOOKUP, สูตรขั้นสูง สำหรับการใช้งานจริงในองค์กร ทำรายงาน วิเคราะห์ข้อมูล และนำเสนอผลลัพธ์อย่างมืออาชีพ',
        'short_description': 'เรียนรู้ Excel ตั้งแต่พื้นฐานจนถึงขั้นสูง — Pivot, VLOOKUP, สูตรสำคัญ',
        'thumb_key': 'excel',
        'category_idx': 0,  # IT
        'difficulty': 'beginner',
        'estimated_hours': 4.5,
        'is_featured': True,
        'lessons': [
            {'title': 'พื้นฐาน Excel: Interface, Cell, Formatting', 'duration': 25, 'preview': True},
            {'title': 'สูตรที่ใช้บ่อย: SUM, IF, COUNTIF', 'duration': 35},
            {'title': 'Pivot Table & Charts ขั้นเทพ', 'duration': 40},
        ],
    },
    {
        'title': 'Python Programming เบื้องต้น',
        'description': 'เขียน Python ตั้งแต่ศูนย์ ครอบคลุม Variables, Loops, Functions, Libraries ยอดนิยม เหมาะสำหรับคนที่ไม่เคยเขียนโค้ดมาก่อน พร้อมตัวอย่างประยุกต์ใช้ในงานจริง',
        'short_description': 'เริ่มเขียน Python จากศูนย์ — Variables, Loops, Functions',
        'thumb_key': 'python',
        'category_idx': 0,  # IT
        'difficulty': 'intermediate',
        'estimated_hours': 8.0,
        'is_featured': True,
        'lessons': [
            {'title': 'แนะนำ Python & ติดตั้ง', 'duration': 20, 'preview': True},
            {'title': 'ตัวแปร, ชนิดข้อมูล & Operators', 'duration': 30},
            {'title': 'Loops, Conditions & Functions', 'duration': 45},
        ],
    },
    # Leadership
    {
        'title': 'ภาวะผู้นำในองค์กรยุคใหม่',
        'description': 'พัฒนาทักษะการเป็นผู้นำ ตั้งแต่ Mindset, การสร้างแรงบันดาลใจ การตัดสินใจ ไปจนถึง Coaching & Feedback เพื่อพัฒนาทีมงานอย่างยั่งยืน',
        'short_description': 'พัฒนาภาวะผู้นำ — Mindset, Coaching, การตัดสินใจ',
        'thumb_key': 'leadership',
        'category_idx': 1,  # Leadership
        'difficulty': 'intermediate',
        'estimated_hours': 5.0,
        'is_featured': True,
        'lessons': [
            {'title': 'ผู้นำ vs ผู้จัดการ: Mindset ที่ต่างกัน', 'duration': 20, 'preview': True},
            {'title': 'สร้างแรงบันดาลใจให้ทีม', 'duration': 25},
            {'title': 'ทักษะ Coaching & Feedback', 'duration': 30},
        ],
    },
    {
        'title': 'Project Management พื้นฐาน',
        'description': 'เรียนรู้การบริหารโปรเจกต์แบบมืออาชีพ ตั้งแต่ Planning, Execution, Monitoring ไปจนถึง Agile/Scrum Framework ที่นิยมใช้ในองค์กรชั้นนำ',
        'short_description': 'บริหารโปรเจกต์มืออาชีพ — Planning, Agile, Scrum',
        'thumb_key': 'project',
        'category_idx': 1,  # Leadership
        'difficulty': 'intermediate',
        'estimated_hours': 6.0,
        'is_featured': False,
        'lessons': [
            {'title': 'พื้นฐาน PM: Triple Constraint & WBS', 'duration': 30, 'preview': True},
            {'title': 'Agile Methodology & Sprint Planning', 'duration': 35},
            {'title': 'Scrum: Roles, Events & Artifacts', 'duration': 30},
        ],
    },
    # Safety
    {
        'title': 'ความปลอดภัยในสถานที่ทำงาน',
        'description': 'มาตรฐานความปลอดภัย อาชีวอนามัย การใช้อุปกรณ์ PPE อย่างถูกต้อง การป้องกันอัคคีภัย และแนวปฏิบัติฉุกเฉินในโรงงาน',
        'short_description': 'มาตรฐานความปลอดภัย — PPE, อัคคีภัย, แผนฉุกเฉิน',
        'thumb_key': 'safety',
        'category_idx': 2,  # Safety
        'difficulty': 'beginner',
        'estimated_hours': 3.0,
        'is_featured': False,
        'lessons': [
            {'title': 'มาตรฐานความปลอดภัยพื้นฐาน', 'duration': 20, 'preview': True},
            {'title': 'การใช้ PPE อย่างถูกต้อง', 'duration': 25},
            {'title': 'การป้องกันอัคคีภัย & ซ้อมอพยพ', 'duration': 20},
            {'title': 'แผนตอบโต้ภาวะฉุกเฉิน', 'duration': 15},
        ],
    },
    # Soft Skills
    {
        'title': 'เทคนิคการสื่อสารอย่างมีประสิทธิภาพ',
        'description': 'พัฒนาการสื่อสาร ทั้งการพูด การฟัง การนำเสนอ และ Body Language เพื่อสร้างความสัมพันธ์ที่ดีในทีมงานและลูกค้า',
        'short_description': 'สื่อสารอย่างมืออาชีพ — พูด, ฟัง, นำเสนอ, Body Language',
        'thumb_key': 'communication',
        'category_idx': 3,  # Soft Skills
        'difficulty': 'beginner',
        'estimated_hours': 3.5,
        'is_featured': True,
        'lessons': [
            {'title': 'หลักการสื่อสารในองค์กร', 'duration': 20, 'preview': True},
            {'title': 'Effective Speaking & Presentation', 'duration': 30},
            {'title': 'Body Language ที่สร้างความน่าเชื่อถือ', 'duration': 25},
        ],
    },
    {
        'title': 'Time Management บริหารเวลาอย่างชาญฉลาด',
        'description': 'เรียนรู้เทคนิคการบริหารเวลา ตั้งแต่ Eisenhower Matrix, Pomodoro Technique ไปจนถึง Deep Work เพื่อเพิ่มผลิตภาพและลดความเครียด',
        'short_description': 'บริหารเวลา — Eisenhower Matrix, Pomodoro, Deep Work',
        'thumb_key': 'time',
        'category_idx': 3,  # Soft Skills
        'difficulty': 'beginner',
        'estimated_hours': 2.5,
        'is_featured': False,
        'lessons': [
            {'title': 'ทำไมต้องบริหารเวลา? ปัญหาที่พบบ่อย', 'duration': 15, 'preview': True},
            {'title': 'Eisenhower Matrix: จัดลำดับความสำคัญ', 'duration': 25},
            {'title': 'Pomodoro & Deep Work ทำงานอย่างโฟกัส', 'duration': 20},
        ],
    },
    # Data & Analytics
    {
        'title': 'Data Analytics สำหรับธุรกิจ',
        'description': 'วิเคราะห์ข้อมูลเพื่อตัดสินใจธุรกิจ ครอบคลุม Descriptive Analytics, สถิติพื้นฐาน, SQL สำหรับดึงข้อมูล และการสร้าง Insights จากข้อมูล',
        'short_description': 'วิเคราะห์ข้อมูลธุรกิจ — Stats, SQL, Data Insights',
        'thumb_key': 'data',
        'category_idx': 4,  # Data
        'difficulty': 'intermediate',
        'estimated_hours': 7.0,
        'is_featured': True,
        'lessons': [
            {'title': 'Data Analytics คืออะไร? Framework', 'duration': 20, 'preview': True},
            {'title': 'สถิติพื้นฐานที่ต้องรู้', 'duration': 35},
            {'title': 'SQL เบื้องต้นสำหรับดึงข้อมูล', 'duration': 40},
        ],
    },
    {
        'title': 'Power BI Dashboard ตั้งแต่ 0 ถึง Pro',
        'description': 'สร้าง Dashboard สวยงามด้วย Power BI Desktop ตั้งแต่เชื่อมต่อข้อมูล, สร้าง Visual, เขียน DAX Measure ไปจนถึง Publish ขึ้น Service',
        'short_description': 'สร้าง Dashboard ด้วย Power BI — จาก 0 ถึง Publish',
        'thumb_key': 'powerbi',
        'category_idx': 4,  # Data
        'difficulty': 'advanced',
        'estimated_hours': 9.0,
        'is_featured': False,
        'lessons': [
            {'title': 'แนะนำ Power BI & ติดตั้ง Desktop', 'duration': 20, 'preview': True},
            {'title': 'Import Data & สร้าง Dashboard แรก', 'duration': 40},
            {'title': 'DAX Measure & Calculated Columns', 'duration': 45},
        ],
    },
    {
        'title': 'Cybersecurity Awareness',
        'description': 'รู้เท่าทันภัยไซเบอร์ ตั้งแต่ Phishing, Social Engineering, Password Security ไปจนถึงแนวปฏิบัติรักษาความปลอดภัยข้อมูลองค์กร',
        'short_description': 'รู้เท่าทันภัยไซเบอร์ — Phishing, Password, Social Engineering',
        'thumb_key': 'cyber',
        'category_idx': 0,  # IT
        'difficulty': 'beginner',
        'estimated_hours': 2.0,
        'is_featured': False,
        'lessons': [
            {'title': 'ภัยไซเบอร์คืออะไร? ภัยรอบตัวคุณ', 'duration': 15, 'preview': True},
            {'title': 'Phishing & วิธีป้องกัน', 'duration': 20},
            {'title': 'Password Security ที่ปลอดภัย', 'duration': 15},
            {'title': 'Social Engineering & แนวปฏิบัติ', 'duration': 20},
        ],
    },
]

BADGES = [
    {
        'name': 'นักเรียนตัวยง',
        'description': 'จบหลักสูตรครบ 1 วิชา',
        'icon': 'fas fa-award',
        'color': '#f59e0b',
        'criteria_type': 'courses_count',
        'criteria_value': '1',
    },
    {
        'name': 'นักสะสมความรู้',
        'description': 'จบหลักสูตรครบ 3 วิชา',
        'icon': 'fas fa-medal',
        'color': '#8b5cf6',
        'criteria_type': 'courses_count',
        'criteria_value': '3',
    },
    {
        'name': 'Master Learner',
        'description': 'จบหลักสูตรครบ 5 วิชา',
        'icon': 'fas fa-trophy',
        'color': '#ec4899',
        'criteria_type': 'courses_count',
        'criteria_value': '5',
    },
    {
        'name': 'Learning Champion',
        'description': 'จบหลักสูตรครบ 10 วิชา',
        'icon': 'fas fa-crown',
        'color': '#ef4444',
        'criteria_type': 'courses_count',
        'criteria_value': '10',
    },
]

LEARNING_PATHS = [
    {
        'title': 'เส้นทาง Data Professional',
        'description': 'พัฒนาจาก Excel สู่ Data Analytics และ Power BI — เหมาะสำหรับคนที่ต้องการเปลี่ยนสายงานสู่ Data',
        'course_keys': ['excel', 'data', 'powerbi'],
    },
    {
        'title': 'เส้นทางผู้นำองค์กรยุคใหม่',
        'description': 'ผู้นำยุคใหม่ต้องมีทักษะครบ — Leadership + Communication + Project Management',
        'course_keys': ['leadership', 'communication', 'project'],
    },
    {
        'title': 'IT Essentials สำหรับพนักงานใหม่',
        'description': 'ปูพื้นฐาน IT ที่ทุกคนต้องรู้ — Excel + Cybersecurity + Python พื้นฐาน',
        'course_keys': ['excel', 'cyber', 'python'],
    },
]

NOTIFICATIONS = [
    {
        'title': '🎉 เปิดระบบ LMS แล้ว!',
        'message': 'ยินดีต้อนรับสู่ศูนย์การเรียนรู้องค์กร ลงทะเบียนเรียนหลักสูตรที่คุณสนใจได้เลย',
        'type': 'system',
        'icon': 'fas fa-rocket',
        'color': '#6366f1',
        'target': 'all',
    },
    {
        'title': '📚 หลักสูตรใหม่: Python Programming',
        'message': 'เปิดหลักสูตรเขียน Python สำหรับผู้เริ่มต้น ฟรีสำหรับพนักงานทุกคน!',
        'type': 'course',
        'icon': 'fas fa-code',
        'color': '#3b82f6',
        'target': 'all',
    },
    {
        'title': '🏆 ท้าทาย: จบ 3 หลักสูตรภายในเดือนนี้!',
        'message': 'ผู้ที่เรียนจบ 3 หลักสูตรภายในเดือนนี้จะได้รับเหรียญตรา "นักสะสมความรู้" พิเศษ',
        'type': 'badge',
        'icon': 'fas fa-fire',
        'color': '#ef4444',
        'target': 'all',
    },
    {
        'title': '⚙️ กำหนดการ Maintenance ระบบ',
        'message': 'ระบบ LMS จะปิดปรับปรุงชั่วคราว วันเสาร์ 12 มี.ค. เวลา 22:00-23:00 น.',
        'type': 'warning',
        'icon': 'fas fa-tools',
        'color': '#f59e0b',
        'target': 'all',
    },
    {
        'title': '📊 รายงานประจำสัปดาห์พร้อมแล้ว',
        'message': 'สรุปยอดลงทะเบียนและความก้าวหน้าประจำสัปดาห์ ดูได้ที่ Dashboard',
        'type': 'info',
        'icon': 'fas fa-chart-line',
        'color': '#8b5cf6',
        'target': 'admin',
        'action_url': '/lms/admin/',
    },
]


def seed():
    with app.app_context():
        # ---- Check if data already exists ----
        existing = LMSCourse.query.first()
        if existing:
            print("⚠️  LMS data already exists! Skipping seed.")
            print("   If you want to re-seed, delete existing data first.")
            return

        print("🌱 Seeding LMS data...")

        # ---- Categories ----
        cat_objects = []
        for cat_data in CATEGORIES:
            cat = LMSCategory(**cat_data)
            db.session.add(cat)
            cat_objects.append(cat)
        db.session.flush()  # Get IDs
        print(f"   ✅ Created {len(cat_objects)} categories")

        # ---- Courses & Lessons ----
        course_map = {}  # key -> course object
        for c_data in COURSES:
            # Map YouTube videos for lessons
            key = c_data['thumb_key']
            videos = YOUTUBE.get(key, [])

            course = LMSCourse(
                title=c_data['title'],
                description=c_data['description'],
                short_description=c_data['short_description'],
                thumbnail_url=thumb(key),
                category_id=cat_objects[c_data['category_idx']].id,
                difficulty=c_data['difficulty'],
                estimated_hours=c_data['estimated_hours'],
                is_published=True,
                is_featured=c_data['is_featured'],
            )
            db.session.add(course)
            db.session.flush()

            # Create lessons
            for i, lesson_data in enumerate(c_data['lessons']):
                video_url = videos[i] if i < len(videos) else (videos[0] if videos else '')
                lesson = LMSLesson(
                    course_id=course.id,
                    title=lesson_data['title'],
                    video_url=video_url,
                    video_type='youtube',
                    duration_minutes=lesson_data['duration'],
                    order_index=i,
                    is_preview=lesson_data.get('preview', False),
                )
                db.session.add(lesson)

            course_map[key] = course
            print(f"   📘 {course.title} ({len(c_data['lessons'])} lessons)")

        print(f"   ✅ Created {len(COURSES)} courses with lessons")

        # ---- Badges ----
        for badge_data in BADGES:
            badge = LMSBadge(**badge_data)
            db.session.add(badge)
        db.session.flush()
        print(f"   ✅ Created {len(BADGES)} badges")

        # ---- Learning Paths ----
        for lp_data in LEARNING_PATHS:
            lp = LMSLearningPath(
                title=lp_data['title'],
                description=lp_data['description'],
            )
            db.session.add(lp)
            db.session.flush()

            for idx, key in enumerate(lp_data['course_keys']):
                if key in course_map:
                    pc = LMSPathCourse(
                        path_id=lp.id,
                        course_id=course_map[key].id,
                        order_index=idx,
                    )
                    db.session.add(pc)
            print(f"   🛤️  {lp.title} ({len(lp_data['course_keys'])} courses)")

        print(f"   ✅ Created {len(LEARNING_PATHS)} learning paths")

        # ---- Notifications ----
        for n_data in NOTIFICATIONS:
            notif = LMSNotification(**n_data)
            db.session.add(notif)
        print(f"   ✅ Created {len(NOTIFICATIONS)} notifications")

        # ---- Commit All ----
        db.session.commit()
        print("\n🎉 Seeding completed successfully!")
        print(f"   📂 {len(CATEGORIES)} categories")
        print(f"   📘 {len(COURSES)} courses")
        print(f"   🎬 {sum(len(c['lessons']) for c in COURSES)} lessons")
        print(f"   🏅 {len(BADGES)} badges")
        print(f"   🛤️  {len(LEARNING_PATHS)} learning paths")
        print(f"   🔔 {len(NOTIFICATIONS)} notifications")


if __name__ == '__main__':
    seed()
