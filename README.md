# TVOP Super App — Enterprise Internal Portal
### ระบบพอร์ทัลกลางองค์กรแบบครบวงจร (สวัสดิการ, จองรถ, การเรียนรู้, ไคเซ็น, สรรหาบุคลากร และผู้ช่วย AI)

> **Bilingual Documentation:** ภาษาไทยด้านล่าง | [English Version](#english-version)

---

## ภาพรวมระบบ (ภาษาไทย)

**TVOP Super App** เป็นเว็บแอปพลิเคชันพอร์ทัลกลางสำหรับองค์กร พัฒนาด้วย **Python (Flask)** เพื่อรวมระบบงานภายในและสวัสดิการพนักงานไว้ในที่เดียว รองรับการใช้งานทั้งบน Desktop และ Mobile พร้อมระบบสลับภาษา **ไทย / อังกฤษ (TH/EN)** และระบบยืนยันตัวตนหลายรูปแบบ (Local Account, Microsoft Entra ID / AD, และ OneID)

### โมดูลหลักภายในระบบ (10+ Modules)

| โมดูล | คำอธิบาย |
| :--- | :--- |
| **1. สแกนรับน้ำมันพืช (Oil 3-Unit Welfare)** | ระบบเบิกสวัสดิการน้ำมันพืช 3 ขวด/เดือน ผ่านการสแกน QR Code พร้อมหน้าจอติดตาม (Monitor), สรุปยอดสะสมรายปี และประวัติการเบิก |
| **2. สั่งซื้อน้ำมันสวัสดิการ (Welfare Oil Sales)** | ร้านค้าสวัสดิการออนไลน์สำหรับสั่งซื้อน้ำมันราคาพนักงาน พร้อมระบบตะกร้าสินค้า, อัปโหลดสลิปโอนเงิน และติดตามสถานะคำสั่งซื้อ |
| **3. จองรถบริษัท (Car Booking & Fleet)** | ระบบจองรถส่วนกลางพร้อมปฏิทินแสดงคิวรถ, จัดการคนขับ, อนุมัติคำขอ และหน้าจอ รปภ. สำหรับบันทึกเลขไมล์เข้า-ออก |
| **4. ระบบการเรียนรู้ (LMS & Micro-Learning)** | คลังคอร์สเรียนออนไลน์, เส้นทางการเรียนรู้ (Learning Path), วิดีโอ/เอกสาร, แบบทดสอบ (Quiz), และออกใบประกาศนียบัตร (Certificate) |
| **5. TVOP SPARK Idea (Kaizen)** | ระบบส่งข้อเสนอแนะและผลงานไคเซ็น (*Simplify • Productivity • Action • Result • Kaizen*) พร้อม Workflow การตรวจประเมิน, คะแนน, Leaderboard และส่งออก PDF |
| **6. สั่งจองชุดยูนิฟอร์ม (Uniform Ordering)** | ระบบเลือกแบบและขนาดชุดยูนิฟอร์มประจำปีสำหรับพนักงาน พร้อมสรุปรายงานแยกตามหน่วยงาน (Excel/Report) |
| **7. ทักษะและ JD (Skill Matrix & IDP)** | ระบบจัดการ Job Description, ประเมินสมรรถนะ (Skill Matrix) และแผนพัฒนารายบุคคล (IDP) |
| **8. สรรหาบุคลากร (Recruitment & AI Screening)** | ระบบจัดการผู้สมัครงาน ติดตามสถานะการสัมภาษณ์ พร้อมระบบช่วยคัดกรองเรซูเม่ด้วย AI และส่งออกเอกสาร PDF |
| **9. ติดตามระดับน้ำ (Tide Monitoring)** | กราฟติดตามและคาดการณ์ระดับน้ำขึ้น-น้ำลงแบบเรียลไทม์สำหรับงานปฏิบัติการ |
| **10. ผู้ช่วย AI (AI Assistant & RAG)** | แชทบอทผู้ช่วยอัจฉริยะที่เชื่อมต่อกับฐานความรู้องค์กร (RAG), สร้างกราฟวิเคราะห์ข้อมูล และรองรับคำสั่งช่วยงานภายในพอร์ทัล |
| **11. คู่มือการใช้งาน (Interactive Help Center)** | ศูนย์รวมคู่มือการใช้งานแต่ละโมดูลในเว็บ พร้อมดาวน์โหลดเป็นไฟล์ PDF |

---

### ตัวอย่างหน้าจอระบบ (Screenshots)

#### สวัสดิการเบิกน้ำมันพืช (Oil Welfare) & ร้านค้าสวัสดิการ (Oil Sales)
| หน้าหลักเบิกสิทธิ์น้ำมันพืช | ร้านค้าสั่งซื้อน้ำมันสวัสดิการ |
| :---: | :---: |
| ![Oil Welfare Home](app/static/help/oil/home.png) | ![Oil Sales Shop](app/static/help/oil_sales/shop.png) |

#### TVOP SPARK Idea (Kaizen) & จองรถบริษัท (Car Booking)
| TVOP SPARK Idea (Kaizen) | ปฏิทินจองรถบริษัท |
| :---: | :---: |
| ![Kaizen Home](app/static/help/kaizen/home.png) | ![Car Booking Calendar](app/static/help/car/calendar.png) |

#### ระบบการเรียนรู้ (LMS) & ผู้ช่วย AI (AI Assistant)
| คลังคอร์สเรียน LMS | ผู้ช่วย AI องค์กร |
| :---: | :---: |
| ![LMS Catalog](app/static/help/lms/catalog.png) | ![AI Assistant Chat](app/static/help/ai/chat.png) |

#### Skill Matrix, ชุดยูนิฟอร์ม และติดตามระดับน้ำ
| Skill Matrix & IDP | สั่งจองชุดยูนิฟอร์ม | คาดการณ์ระดับน้ำ |
| :---: | :---: | :---: |
| ![Skill Matrix](app/static/help/skill/home.png) | ![Uniform Shop](app/static/help/uniform/shop.png) | ![Tide Chart](app/static/help/tide/chart.png) |

---

### เทคโนโลยีที่ใช้ (Tech Stack)

- **Backend:** Python 3, Flask, Flask-SQLAlchemy, Flask-Login, Flask-Migrate, Flask-Bcrypt
- **Security & Performance:** Flask-WTF (CSRF), Flask-Talisman (CSP/Security Headers), Flask-Limiter, Flask-Compress, Waitress (Production WSGI)
- **Database:** MySQL (`PyMySQL` / `mysql-connector-python`) หรือ SQLite สำหรับพัฒนา
- **Authentication:** Local Auth, Microsoft Entra ID (`MSAL`), OnePlatform (`OneID`)
- **Document & Media:** `openpyxl`, `reportlab`, `pypdf`, `PyMuPDF`, `python-docx`, `python-pptx`, `qrcode[pil]`

### วิธีติดตั้งและรันใช้งาน (Quick Start)

1. **โคลนโปรเจกต์และติดตั้ง Dependencies:**
   ```bash
   git clone <your-repo-url>
   cd Oil3Unit_carbooking_learning_Orderoil
   pip install -r requirements.txt
   ```

2. **ตั้งค่าไฟล์สภาพแวดล้อม (`.env`):**
   คัดลอกไฟล์ `.env.example` เป็น `.env` แล้วปรับค่าตามต้องการ (หากไม่ระบุ `SQLALCHEMY_DATABASE_URI` ระบบจะใช้ SQLite ในโฟลเดอร์ `instance/site.db` ให้อัตโนมัติ)
   ```bash
   cp .env.example .env
   ```

3. **เริ่มต้นฐานข้อมูล (กรณีรันครั้งแรก):**
   ```bash
   python init_db.py
   ```

4. **รันเว็บแอปพลิเคชัน:**
   ```bash
   python run.py
   ```
   เปิดเบราว์เซอร์ไปที่ `http://localhost:2000`

---

<a id="english-version"></a>

## English Version

**TVOP Super App** is an all-in-one enterprise internal portal built with **Python (Flask)**. It unifies employee welfare, fleet booking, corporate learning, Kaizen innovation, recruitment, skill management, and an AI assistant into a single responsive web application with built-in **Thai / English (TH/EN)** i18n support.

### Key Modules

- **Oil Welfare (3-Unit Quota & QR Claim):** Monthly 3-bottle cooking oil allowance claim via QR code scanning, live monitor display, annual quota tracking, and claim history.
- **Welfare Oil Sales:** Internal e-commerce portal for employees to purchase welfare oil products with cart management, payment slip upload, and order tracking.
- **Car Booking & Fleet Management:** Company vehicle reservation calendar, driver assignment, multi-step approval workflow, and security guard (gatekeeper) mileage check-in/check-out view.
- **LMS & Micro-Learning:** Course catalog, learning paths, video/document lessons, interactive quizzes, progress heartbeats, and automated certificate generation.
- **TVOP SPARK Idea (Kaizen):** Continuous improvement portal (*Simplify • Productivity • Action • Result • Kaizen*) featuring guided submission wizards, review workflows, scoring, team leaderboards, and PDF exports.
- **Uniform Ordering:** Annual employee uniform catalog, size guide, order management, and department-level Excel reporting.
- **Skill Matrix & IDP:** Job description management, competency assessments, and Individual Development Plans (IDP).
- **Recruitment & AI Screening:** Candidate pipeline tracking, interview workflow, AI-assisted resume evaluation, and PDF reporting.
- **Tide Monitoring:** Real-time tide level tracking and forecasting charts for operational planning.
- **Enterprise AI Assistant:** Conversational AI with RAG knowledge base integration, dynamic chart generation, and in-portal action tools.
- **Interactive Help Center:** Built-in module guides with downloadable PDF manuals.

### Tech Stack

- **Web Framework:** Flask with modular Blueprints (`app/routes.py`, `car_routes.py`, `lms_routes.py`, `kaizen_routes.py`, `oil_sales_routes.py`, `uniform_routes.py`, `skill_routes.py`, `recruit_routes.py`, `ai_chat_routes.py`, `help_routes.py`)
- **WSGI Server:** Waitress (multi-threaded production server)
- **Database:** SQLAlchemy ORM supporting MySQL (`PyMySQL`) and SQLite
- **Auth & SSO:** Local accounts (Bcrypt), Microsoft Entra ID (`msal`), and OneID
- **Security:** `Flask-WTF` (CSRF), `Flask-Talisman` (CSP), `Flask-Limiter`, `Flask-Compress`

### Running Locally

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Configure environment variables
cp .env.example .env

# 3. Initialize database (first run)
python init_db.py

# 4. Start the application (default port: 2000)
python run.py
```

Then visit `http://localhost:2000` in your browser.
