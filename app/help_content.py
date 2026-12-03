"""User-facing Super App manuals — employee view only (no admin/supervisor ops)."""

from __future__ import annotations

from app.portal_branding import PORTAL_APP_ORDER, PORTAL_APP_REGISTRY, get_all_portal_branding, get_portal_app_branding

MANUAL_VERSION = '2.1'


def _locale():
    try:
        from app.i18n import get_locale
        return get_locale()
    except Exception:
        return 'th'


def _tx(th, en):
    return en if _locale() == 'en' else th


def _p(text):
    return {'type': 'p', 'text': text}


def _ul(*entries):
    return {'type': 'ul', 'entries': list(entries)}


def _steps(*entries):
    return {'type': 'steps', 'entries': [
        e if isinstance(e, dict) else {'title': e[0], 'text': e[1]} for e in entries
    ]}


def _table(headers, rows):
    return {'type': 'table', 'headers': headers, 'rows': rows}


def _tip(title, text, tone='tip'):
    return {'type': 'callout', 'tone': tone, 'title': title, 'text': text}


def _fig(kind, caption):
    return {'type': 'figure', 'kind': kind, 'caption': caption}


def _faq(*pairs):
    return {'type': 'faq', 'entries': [{'q': q, 'a': a} for q, a in pairs]}


def _sec(sid, icon, title, summary, blocks):
    return {'id': sid, 'icon': icon, 'title': title, 'summary': summary, 'blocks': blocks}


def _oil(name):
    return {
        'minutes': 8,
        'tagline': _tx(
            'เบิกสวัสดิการน้ำมันพืชด้วย QR — สิทธิ์ 1 ครั้งต่อรอบ = 3 ขวด',
            'Claim cooking-oil welfare with a QR code — 1 claim per round = 3 bottles',
        ),
        'tips': [
            {'icon': 'fa-bottle-water', 'title': _tx('1 ครั้ง = 3 ขวด', '1 claim = 3 bottles'),
             'text': _tx('สแกนครั้งเดียวได้ครบ ไม่เบิกทีละขวด', 'One scan covers the full quota. Do not treat it as one bottle at a time.')},
            {'icon': 'fa-clock', 'title': _tx('ดูรอบก่อนไป', 'Check the round first'),
             'text': _tx('สแกนได้เฉพาะช่วงเปิดรับที่แอปแสดง หรือเมื่อมีสิทธิ์พิเศษ', 'You can scan only while the round is open, or with a special exemption.')},
            {'icon': 'fa-location-dot', 'title': _tx('สแกนที่จุดรับ', 'Scan at the pickup point'),
             'text': _tx('ต้องใช้คิวอาร์ของจุดรับที่ระบบออกให้ — คิวอาร์ที่ยกเลิกแล้วใช้ไม่ได้', 'Use the official point QR. A revoked code will not work.')},
        ],
        'sections': [
            _sec('start', 'fa-play', _tx('เปิดแอปและอ่านสถานะ', 'Open the app and read your status'),
                 _tx('เข้าจาก Portal แล้วดูว่าเบิกได้หรือยัง', 'Open it from the Portal and see whether you can claim.'), [
                _p(_tx(
                    f'แตะไทล์ “{name}” บนหน้า Portal (แอปแนะนำด้านบนหรือช่องสวัสดิการ) ระบบพาไปหน้าแดชบอร์ดของฉัน',
                    f'Tap the “{name}” tile on the Portal (featured card or Benefits). You land on My dashboard.',
                )),
                _fig('home', _tx(f'หน้าหลัก {name} — สถานะสิทธิ์ รอบเปิดรับ และปุ่มสแกน', f'{name} home — quota, open round, and Scan')),
                _p(_tx(
                    'ด้านบนของการ์ดโปรไฟล์บอกชื่อ รหัสพนักงาน ช่วงวันที่ของรอบที่เปิด และตัวนับโควตา 3 ขวด/รอบ รวมถึงเวลานับถอยหลังเมื่อใกล้ปิดรอบ',
                    'The profile card shows your name, employee ID, the open-round dates, the 3-bottle quota, and a countdown near the end of the round.',
                )),
                _ul(
                    _tx('สามารถเบิกได้ — ยังไม่ได้ใช้สิทธิ์รอบนี้ กดสแกนได้', 'You can claim — this round is still unused. Scan is available.'),
                    _tx('คุณได้ใช้สิทธิ์เบิกในรอบนี้ไปแล้ว — สแกนซ้ำไม่ได้ ดูวันเวลาและจุดที่เบิกในประวัติ', 'Already claimed this round — you cannot scan again. Check the time and point in History.'),
                    _tx('ไม่อยู่ในช่วงเวลาเบิก / ยังไม่เปิดรอบ — ไม่มีรอบที่เปิดวันนี้ ยกเว้นแอดมินให้สิทธิ์พิเศษ', 'Outside the pickup window / no open round — unless Admin granted a one-time exemption.'),
                ),
                _p(_tx(
                    'แถบล่างของแอปมี เบิก | ประวัติ | ซื้อพิเศษ (ร้านสั่งซื้อน้ำมัน) | Portal',
                    'The bottom bar is Claim | History | Staff shop | Portal.',
                )),
                _tip(_tx('กติกาสำคัญ', 'Key rule'),
                     _tx('สิทธิ์ 1 ครั้งต่อรอบปฏิทินน้ำมัน = 3 ขวด สแกนครั้งเดียวได้ครบ ห้ามนับเป็นรายขวด และห้ามให้ผู้อื่นสแกนแทนด้วยบัญชีของคุณ',
                         'One approved claim per oil period = 3 bottles. One scan completes it. Do not count bottles one-by-one, and do not let someone else scan with your account.'),
                     'warn'),
            ]),
            _sec('read', 'fa-circle-info', _tx('อ่านตัวเลขบนการ์ดให้ถูก', 'Read the numbers on the card'),
                 _tx('สิทธิ์นับเป็นครั้ง ไม่นับเป็นขวดที่เหลือ', 'The quota is one claim, not leftover bottles.'), [
                _p(_tx(
                    'การ์ดรอบบอกชื่อรอบ วันเปิด–วันปิด และตัวนับ 3 ขวด/รอบ ตัวเลข 3 คือจำนวนที่ได้รับเมื่อสแกนสำเร็จหนึ่งครั้ง ไม่ใช่จำนวนครั้งที่สแกนได้',
                    'The round card shows the round name, open and close dates, and a 3-bottle counter. The 3 is what you receive on one successful scan, not how many times you may scan.',
                )),
                _table(
                    [_tx('สิ่งที่เห็น', 'What you see'), _tx('แปลว่า', 'It means')],
                    [
                        [_tx('สามารถเบิกได้', 'You can claim'),
                         _tx('รอบนี้ยังไม่ใช้สิทธิ์ และอยู่ในช่วงเปิด หรือมีสิทธิ์พิเศษ — กดสแกนได้',
                             'This round is unused and the window is open, or you have an exemption — Scan is available.')],
                        [_tx('ใช้สิทธิ์แล้ว / เบิกในรอบนี้ไปแล้ว', 'Already claimed this round'),
                         _tx('สแกนครบ 1 ครั้งแล้ว เหลือ 0 ครั้ง แม้หน้าจอจะเขียน 3 ขวดก็ตาม',
                             'One scan is done. Zero claims remain, even if the card still says 3 bottles.')],
                        [_tx('นับถอยหลังใกล้ปิดรอบ', 'Countdown near the close'),
                         _tx('ยังเบิกได้จนกว่าจะถึงเวลาปิดที่แสดง หลังนั้นต้องรอรอบใหม่หรือสิทธิ์พิเศษ',
                             'You can still claim until the shown close time. After that, wait for the next round or an exemption.')],
                        [_tx('ยังไม่เปิดรอบ / นอกเวลา', 'No open round / outside the window'),
                         _tx('ปุ่มสแกนใช้ไม่ได้ ยกเว้นแอดมินอนุมัติสิทธิ์ตกหล่นให้รหัสของคุณ',
                             'Scan stays off unless Admin approved a missed-round exemption for your ID.')],
                    ],
                ),
                _ul(
                    _tx('ประวัติหนึ่งแถว = การสแกนหนึ่งครั้ง = น้ำมัน 3 ขวด ไม่ใช่สามแถวต่อหนึ่งรอบ',
                        'One history row = one scan = 3 bottles. It is not three rows per round.'),
                    _tx('สิทธิ์ผูกบัญชีที่ล็อกอินอยู่ คนอื่นสแกนด้วยโทรศัพท์คุณเท่ากับใช้สิทธิ์ของคุณ',
                        'The claim is tied to the logged-in account. Someone else scanning on your phone uses your quota.'),
                    _tx('ใบเสร็จเปิดจากแถวในประวัติ บันทึกภาพหรือแชร์ได้ แต่แก้วันเวลาหรือจุดรับเองไม่ได้',
                        'Open the receipt from a history row. You can save or share the image. You cannot edit the time or pickup point.'),
                ),
                _tip(_tx('ถ้าตัวเลขไม่ตรงที่จำได้', 'If the number does not match what you remember'),
                     _tx('เปิดประวัติดูวันเวลาและจุดที่ระบบบันทึก ถ้าสแกนไปแล้วแต่ไม่ได้ของ ให้แจ้งเจ้าหน้าที่จุดรับทันที ไม่ต้องสแกนซ้ำ',
                         'Open History and read the time and point the system stored. If you scanned but did not receive the oil, tell the attendant at once. Do not scan again.'),
                     'info'),
            ]),
            _sec('scan', 'fa-qrcode', _tx('วิธีสแกนรับที่จุดบริการ', 'How to scan at the pickup point'),
                 _tx('ไปจุดรับ เปิดกล้องในแอป แล้วสแกนคิวอาร์ของจุดนั้น', 'Go to the point, open the in-app camera, and scan that point’s QR.'), [
                _steps(
                    (_tx('ตรวจสถานะในแอป', 'Check the app first'),
                     _tx('ต้องเป็น “สามารถเบิกได้” และอยู่ในช่วงเปิดรอบ หรือมีสิทธิ์พิเศษ',
                         'Status must be “You can claim” and the round must be open — or you must have an exemption.')),
                    (_tx('ไปจุดรับที่เปิด', 'Go to an open pickup point'),
                     _tx('ใช้คิวอาร์ที่ติดที่จุดบริการของบริษัทเท่านั้น', 'Use only the official QR posted at the company pickup point.')),
                    (_tx('กดสแกน QR เพื่อเบิกสิทธิ์', 'Tap Scan QR to claim'),
                     _tx('อนุญาตกล้องเมื่อเบราว์เซอร์ถาม เปิดไฟฉายได้ถ้าแสงน้อย กดยกเลิกถ้ายังไม่พร้อม',
                         'Allow the camera if the browser asks. You can turn on the flashlight in low light. Cancel if you are not ready.')),
                    (_tx('เล็งกรอบไปที่คิวอาร์', 'Frame the QR code'),
                     _tx('เมื่ออ่านสำเร็จ ระบบบันทึกทันทีและตัดสิทธิ์รอบนี้',
                         'A successful read records the claim immediately and uses this round’s quota.')),
                    (_tx('รับน้ำมัน 3 ขวด', 'Collect 3 bottles'),
                     _tx('หน้าจอแจ้ง “บันทึกการเบิกสำเร็จ! กรุณารับของที่จุดบริการ” — เปิดใบเสร็จ บันทึกภาพ หรือแชร์ได้',
                         'The screen says the claim was saved and you should collect the goods. You can open the receipt, save an image, or share it.')),
                ),
                _fig('scan', _tx('จอสแกน QR — เล็งกรอบไปที่คิวอาร์ของจุดรับ', 'QR scanner — frame the pickup-point code')),
                _table(
                    [_tx('ข้อความ', 'Message'), _tx('ความหมาย / สิ่งที่ควรทำ', 'What it means / what to do')],
                    [
                        [_tx('QR Code ไม่ถูกต้องหรือหมดอายุ', 'Invalid or expired QR'),
                         _tx('ไม่ใช่คิวอาร์ของระบบ หรืออ่านไม่ครบ — ลองใหม่ให้กรอบครบทั้งชิ้น', 'Not an official code, or a partial scan — try again with the full code in frame.')],
                        [_tx('QR Code นี้ถูกยกเลิกแล้ว', 'This QR has been revoked'),
                         _tx('จุดนั้นปิดหรือออกคิวอาร์ใหม่ — ถามเจ้าหน้าที่จุดรับ', 'That point is closed or the code was replaced — ask the attendant.')],
                        [_tx('ไม่อยู่ในช่วงเวลาให้เบิก และไม่มีสิทธิ์พิเศษ', 'Outside the pickup window and no exemption'),
                         _tx('รอรอบถัดไป หรือติดต่อแอดมินหากตกหล่น', 'Wait for the next round, or ask Admin if you missed yours.')],
                        [_tx('คุณได้ใช้สิทธิ์เบิกในรอบนี้ไปแล้ว', 'You have already claimed in this period'),
                         _tx('เบิกซ้ำไม่ได้ในรอบเดียวกัน', 'A second claim in the same period is blocked.')],
                        [_tx('ไม่พบ Token / เซสชันหมดอายุ', 'Missing token / session expired'),
                         _tx('รีเฟรชหน้าแล้วสแกนใหม่', 'Refresh the page and scan again.')],
                    ],
                ),
                _tip(_tx('สิทธิ์พิเศษ', 'Special exemption'),
                     _tx('ถ้าแอดมินอนุมัติรอบที่ตกหล่น คุณจะสแกนได้นอกรอบปกติ แต่ยังได้เพียง 1 ครั้งต่อรอบ (3 ขวด)',
                         'If Admin approves a missed round, you can scan outside the normal window — still only once per period (3 bottles).'),
                     'info'),
            ]),
            _sec('history', 'fa-clock-rotate-left', _tx('ประวัติ สถิติ และใบเสร็จ', 'History, stats, and receipts'),
                 _tx('ดูรายการของตนเอง พิมพ์ และส่งออก PDF', 'Review only your claims, print them, or export a PDF.'), [
                _p(_tx(
                    'แท็บประวัติแสดงเฉพาะรายการเบิกของคุณ — วันเวลา จุดรับ และสถานะ เปิดใบเสร็จรายรายการได้ และมีปุ่ม PDF สำหรับพิมพ์ทั้งประวัติ',
                    'History lists only your claims — date, point, and status. Open a receipt per row, or export the full history as PDF.',
                )),
                _fig('history', _tx('หน้ารายการเบิกล่าสุดของฉัน', 'My latest claims')),
                _p(_tx(
                    'การ์ดสถิติของฉันแสดงจำนวนครั้งที่เบิกต่อเนื่อง (streak) อัตราการเข้าร่วม และกราฟย้อนหลังประมาณ 6 เดือน (นับจากรอบที่ระบบเปิดใช้จริง)',
                    'My stats show your claim streak, participation rate, and about six months of history (from the go-live period onward).',
                )),
                _faq(
                    (_tx('เบิกแทนคนอื่นได้ไหม?', 'Can I claim for a colleague?'),
                     _tx('ไม่ได้ — ต้องสแกนด้วยบัญชีของตนเองที่จุดรับ', 'No. Scan with your own account at the pickup point.')),
                    (_tx('สแกนแล้วของไม่ครบทำอย่างไร?', 'What if I scanned but did not receive all 3 bottles?'),
                     _tx('แจ้งเจ้าหน้าที่จุดรับทันที และให้แอดมินตรวจประวัติในระบบ — พนักงานแก้รายการเองไม่ได้',
                         'Tell the attendant immediately and ask Admin to check the log. You cannot edit a claim yourself.')),
                    (_tx('แอปขึ้นปิดปรับปรุง?', 'The app says it is unavailable?'),
                     _tx('ระบบเบิกน้ำมันพืชอยู่ระหว่างบำรุงรักษา — รอบนี้ยังไม่หายไป กลับมาเบิกเมื่อเปิดใช้',
                         'Oil pickup is in maintenance. Your round is not deleted — come back when it is online.')),
                ),
            ]),
        ],
    }


def _tide(name):
    return {
        'minutes': 7,
        'tagline': _tx(
            'ดูระดับน้ำขึ้นน้ำลงและคาดการณ์ตามสถานี — ไม่มีข้อมูลส่วนบุคคล',
            'Live tide levels and forecasts by station — no personal data',
        ),
        'tips': [
            {'icon': 'fa-water', 'title': _tx('เลือกสถานี', 'Pick a station'),
             'text': _tx('สลับอ่าวไทย / อันดามันได้ทันที', 'Switch Gulf of Thailand / Andaman stations instantly.')},
            {'icon': 'fa-chart-area', 'title': _tx('อ่านกราฟ', 'Read the chart'),
             'text': _tx('ยอดสูง = น้ำขึ้น · ยอดต่ำ = น้ำลง', 'Peaks = high tide · troughs = low tide.')},
            {'icon': 'fa-bell', 'title': _tx('แจ้งเตือน', 'Alerts'),
             'text': _tx('กระดิ่ง Portal เตือนน้ำขึ้นสูงสุด / น้ำลงต่ำสุด ตามสถานีที่ตั้งค่า',
                         'The Portal bell can alert high / low tide for the configured station.')},
        ],
        'sections': [
            _sec('start', 'fa-play', _tx('เปิดแอป', 'Open the app'),
                 _tx(f'เข้า {name} จากไทล์ Portal หรือแบนเนอร์น้ำ', f'Open {name} from the Portal tile or the tide banner.'), [
                _p(_tx(
                    f'กดไทล์ “{name}” ในหมวดสภาพแวดล้อม หรือแตะแบนเนอร์ระดับน้ำบนหน้า Portal แอปเปิดสถานีเริ่มต้นที่แอดมินกำหนด (ค่าเริ่มต้นบริเวณสมุทรปราการ / พระสมุทรเจดีย์)',
                    f'Tap “{name}” under Environment, or the tide banner on the Portal. The default station is set by Admin (usually Samut Prakan / Phra Samut Chedi).',
                )),
                _fig('home', _tx(f'หน้า {name} — สถานีปัจจุบัน กราฟคาดการณ์ และข้อมูลทะเล', f'{name} — current station, forecast chart, and marine data')),
                _p(_tx(
                    'แถบล่างมี ตารางน้ำ | Portal ด้านบนมีตัวเลือกสถานี นาฬิกา และสถานะแจ้งเตือน (ปกติ / เฝ้าระวัง / อันตราย)',
                    'The bottom bar is Tide table | Portal. The header has the station picker, a clock, and alert pills (ok / watch / danger).',
                )),
                _tip(_tx('ไม่มีข้อมูลส่วนตัว', 'No personal data'),
                     _tx('แอปนี้เป็นข้อมูลสาธารณะ ไม่เกี่ยวกับโควตา คะแนน หรือสิทธิ์สวัสดิการของใคร',
                         'This is public environmental data. It is not tied to quotas, scores, or welfare rights.')),
            ]),
            _sec('use', 'fa-map', _tx('เลือกสถานีและอ่านกราฟ', 'Choose a station and read the chart'),
                 _tx('สลับสถานีแล้วดูระดับน้ำ แนวโน้ม และคลื่น', 'Switch stations, then read level, trend, and waves.'), [
                _steps(
                    (_tx('เลือกสถานี', 'Select a station'),
                     _tx('แตะชื่อสถานี แล้วเลือกตำแหน่งอ่าวไทยหรืออันดามันที่ต้องการ',
                         'Tap the station name and pick a Gulf of Thailand or Andaman location.')),
                    (_tx('อ่านเกจระดับน้ำ', 'Read the tide gauge'),
                     _tx('ตัวเลขหน่วยเมตร พร้อมแนวโน้ม น้ำขึ้น / น้ำลง / น้ำสูง / น้ำต่ำ',
                         'The value is in metres, with rising / falling / high / low trend.')),
                    (_tx('ดูกราฟคาดการณ์', 'Open the forecast chart'),
                     _tx('เส้นโค้งตามเวลา — จุดยอดคือน้ำขึ้นสูงสุด จุดก้นคือน้ำลงต่ำสุด',
                         'The curve is over time — peaks are high tide, troughs are low tide.')),
                    (_tx('ดูข้อมูลทะเล', 'Check marine data'),
                     _tx('บางสถานีมีคลื่น ลม หรือ swell ตามที่ระบบดึงได้ (แคชประมาณ 15 นาที)',
                         'Some stations include wave, wind, or swell when the feed is available (about 15 minutes cache).')),
                ),
                _fig('chart', _tx('กราฟน้ำขึ้นน้ำลงของสถานีที่เลือก', 'Tide chart for the selected station')),
                _faq(
                    (_tx('แบนเนอร์บน Portal ปิดแล้ว ข้อมูลหายไหม?', 'I dismissed the Portal banner — is the data gone?'),
                     _tx('ไม่หาย แค่ซ่อนการ์ดเตือนบนเครื่องคุณ เปิดแอปนี้ได้ตลอด',
                         'No. That only hides the local alert card. The app itself is unchanged.')),
                    (_tx('ขึ้นปิดปรับปรุง?', 'It says unavailable?'),
                     _tx('ระบบตรวจสอบน้ำขึ้นน้ำลงถูกปิดชั่วคราวจากแอดมิน — กลับมาดูเมื่อเปิดใช้ ไม่มีข้อมูลสวัสดิการค้าง',
                         'Admin turned Tide off for maintenance. Come back later. No welfare data is involved.')),
                    (_tx('กราฟว่างหรือโหลดไม่ขึ้น', 'The chart is empty or fails to load'),
                     _tx('ลองเปลี่ยนสถานีหรือรีเฟรช — แหล่งข้อมูลภายนอกอาจช้าเป็นช่วงๆ',
                         'Try another station or refresh. The external feed can be slow at times.')),
                ),
            ]),
            _sec('rain', 'fa-cloud-showers-heavy', _tx('อ่านคาดการณ์น้ำฝน', 'Read the rain outlook'),
                 _tx('ปริมาณและโอกาสฝนผูกกับพิกัดของสถานีที่เลือกอยู่', 'Rain amount and chance follow the station you have selected.'), [
                _p(_tx(
                    'การ์ด “คาดการณ์น้ำฝนในพื้นที่” อยู่บนหน้าเดียวกันกับกราฟน้ำ เปลี่ยนสถานีแล้วทั้งระดับน้ำและฝนจะย้ายตามพิกัดนั้น',
                    'The “rain outlook” card sits on the same page as the tide chart. Change the station and both the tide and the rain follow that location.',
                )),
                _table(
                    [_tx('ช่องบนการ์ด', 'Card field'), _tx('ใช้อ่านอย่างไร', 'How to read it')],
                    [
                        [_tx('ป้ายฝนเบา / เฝ้าระวัง / ฝนหนัก / ฝนหนักมาก', 'Light / watch / heavy / severe badge'),
                         _tx('ระดับรวมของช่วงที่กำลังดู ไม่ใช่ประกาศเตือนภัยทางการ',
                             'A summary of the period you are viewing. It is not an official warning.')],
                        [_tx('สะสมวันนี้', 'Rain so far today'),
                         _tx('มิลลิเมตรที่แบบจำลองบันทึกว่าตกไปแล้วในวันนี้',
                             'Millimetres the model has already recorded for today.')],
                        [_tx('24 ชม. ข้างหน้า', 'Next 24 hours'),
                         _tx('ปริมาณที่คาดว่าจะตกต่อจากตอนนี้',
                             'The amount expected from now onward.')],
                        [_tx('ชั่วโมงพีค / วันฝนมากสุด', 'Peak hour / wettest day'),
                         _tx('ช่วงที่ปริมาณสูงสุด พร้อมโอกาสเป็นเปอร์เซ็นต์',
                             'When the amount peaks, with the chance as a percent.')],
                        [_tx('กราฟ มม. และโอกาส %', 'mm and chance % chart'),
                         _tx('แท่งหรือเส้นปริมาณคือมิลลิเมตร อีกชุดคือโอกาสที่ฝนจะตก ไม่ใช่ปริมาณ',
                             'One series is millimetres. The other is the chance of rain, not the amount.')],
                    ],
                ),
                _steps(
                    (_tx('เลือกสถานีก่อน', 'Pick the station first'),
                     _tx('ฝนคำนวณที่พิกัดสถานีน้ำ ไม่ใช่ที่บ้านหรือที่ทำงานของคุณโดยอัตโนมัติ',
                         'Rain is calculated at the tide station, not automatically at your home or workplace.')),
                    (_tx('แตะวันในแถบด้านล่างกราฟ', 'Tap a day under the chart'),
                     _tx('แต่ละปุ่มคือหนึ่งวัน ตัวเลขบนปุ่มคือปริมาณของวันนั้น วันที่เลือกจะโชว์รายชั่วโมง',
                         'Each button is one day. The number on it is that day’s amount. The selected day shows an hourly strip.')),
                    (_tx('ดูช่วงฝนต่อเนื่อง', 'Read the rain windows'),
                     _tx('ถ้ามีช่วงฝนติดกัน ระบบสรุปไว้ใต้กราฟ ถ้าไม่มีจะบอกว่าไม่พบช่วงฝนต่อเนื่องใน 36 ชั่วโมงข้างหน้า',
                         'Continuous spells are summarised under the chart. If none, the card says no continuous rain was found in the next 36 hours.')),
                    (_tx('เปิดตารางรายเดือนเมื่อต้องการทั้งเดือน', 'Open the monthly table for the whole month'),
                     _tx('ปุ่ม “รายเดือน” เป็นตารางน้ำขึ้นน้ำลงของสถานี ไม่ใช่ตารางฝน',
                         'The Monthly button is the tide table for the station, not a rain table.')),
                ),
                _tip(_tx('ใช้เตรียมตัว ไม่ใช่ประกาศทางการ', 'For planning, not an official bulletin'),
                     _tx('ข้อความใต้การ์ดระบุว่าเป็นแบบจำลอง Open-Meteo ตัวเลขอาจคลาดจากฝนที่ตกจริง และไม่แทนประกาศของหน่วยงานอุตุนิยมวิทยา',
                         'The note under the card says this is an Open-Meteo model. Figures can differ from the rain that actually falls, and they do not replace a meteorological bureau bulletin.'),
                     'warn'),
            ]),
        ],
    }


def _kaizen(name):
    return {
        'minutes': 12,
        'tagline': _tx(
            'ส่งไอเดีย SPARK บันทึกร่าง เลือกหัวหน้า แล้วติดตามสถานะจนได้คะแนน',
            'Submit a SPARK idea, save drafts, pick one supervisor, and track status through to a score',
        ),
        'tips': [
            {'icon': 'fa-file-pen', 'title': _tx('บันทึกร่าง', 'Save drafts'),
             'text': _tx('กรอกยาว ให้เซฟร่างเป็นระยะ ระบบมีบันทึกอัตโนมัติ', 'Long form? Save often. Auto-save is also on.')},
            {'icon': 'fa-user-check', 'title': _tx('หัวหน้า 1 คน', 'One supervisor'),
             'text': _tx('ไม่เลือก = ส่งตรงคิวแอดมิน', 'Skip this and the idea goes straight to the Admin queue.')},
            {'icon': 'fa-camera', 'title': _tx('รูป Before / After', 'Before / After photos'),
             'text': _tx('สูงสุด 10 รูปต่อชุด ไฟล์ละไม่เกิน 10 MB', 'Up to 10 photos each side, 10 MB per file.')},
        ],
        'sections': [
            _sec('start', 'fa-star', _tx('รู้จักแอปและเมนู', 'What the app is and where to tap'),
                 _tx(f'{name} ใช้บันทึกไอเดียปรับปรุงงาน (Kaizen) ของตนเอง', f'{name} is for your own workplace improvement ideas (Kaizen).'), [
                _p(_tx(
                    f'{name} ให้คุณส่งไอเดียตามแนว SPARK — Simplify · Productivity · Action · Result · Kaizen — แล้วติดตามจนอนุมัติ ได้คะแนน และอาจโชว์ในแกลเลอรี',
                    f'{name} follows SPARK — Simplify · Productivity · Action · Result · Kaizen. You submit, track approval, earn a score, and may appear in the gallery.',
                )),
                _fig('home', _tx('หน้าหลัก — ทางลัดส่งงาน แกลเลอรี และสถิติชุมชน', 'Home — submit shortcut, gallery, and community stats')),
                _p(_tx(
                    'แถบล่าง: หน้าหลัก | ส่งงาน (ปุ่มกลาง) | งานของฉัน | อันดับ — หัวหน้าหรือแอดมินอาจเห็นเมนูทีม/ตรวจงานเพิ่ม ซึ่งไม่ใช่คู่มือนี้',
                    'Bottom bar: Home | Submit (centre) | My work | Ranking. Supervisors may see Team/Review menus — those are not covered here.',
                )),
                _ul(
                    _tx('หน้าหลัก — แกลเลอรีผลงานที่อนุมัติ/นำไปใช้แล้ว และทางลัด', 'Home — gallery of approved/implemented ideas and shortcuts'),
                    _tx('ส่งงาน — ฟอร์ม 5 ขั้น หรือโหมดหน้าเดียว', 'Submit — 5-step wizard or single-page mode'),
                    _tx('งานของฉัน — ร่าง รอตรวจ ส่งกลับ อนุมัติ ปฏิเสธ ถอน', 'My work — draft, pending, returned, approved, rejected, withdrawn'),
                    _tx('อันดับ — คะแนนผู้ส่งยอดเยี่ยมของชุมชน', 'Ranking — top contributor scores'),
                ),
            ]),
            _sec('submit', 'fa-paper-plane', _tx('ส่งไอเดีย 5 ขั้น', 'Submit in 5 steps'),
                 _tx('กรอกให้ครบ แล้วส่งให้หัวหน้าหรือแอดมินตรวจ', 'Complete the form, then send it to your supervisor or Admin.'), [
                _fig('submit', _tx('ฟอร์มส่งงาน 5 ขั้นตอน — ข้อมูลทั่วไป → ปัญหา → แก้ไข → ประโยชน์ → ส่ง',
                                  '5-step form — basics → problem → fix → benefit → send')),
                _steps(
                    (_tx('ข้อมูลทั่วไป', 'Basics'),
                     _tx('หัวข้อ* (ไม่เกิน 200 ตัวอักษร) แผนก* สถานที่ หมวดหมู่/Waste และเลือกหัวหน้าผู้ตรวจได้ 1 คน',
                         'Title* (max 200 chars), department*, location, waste category, and at most one reviewing supervisor.')),
                    (_tx('ปัญหา', 'Problem'),
                     _tx('อธิบายปัญหา สาเหตุ ประเภทความสูญเสีย และแนบรูป Before สูงสุด 10 ไฟล์ (ไม่เกิน 10 MB/ไฟล์) เอกสารประกอบสูงสุด 5 ไฟล์ (15 MB)',
                         'Describe the problem, cause, and waste type. Attach up to 10 Before photos (10 MB each) and 5 documents (15 MB).')),
                    (_tx('การแก้ไข', 'The fix'),
                     _tx('วิธีปรับปรุง เอกสารมาตรฐาน และรูป After สูงสุด 10',
                         'The improvement, any standard document, and up to 10 After photos.')),
                    (_tx('ประโยชน์', 'Benefit'),
                     _tx('ผลที่คาดหวัง เช่น เวลา ต้นทุน ความปลอดภัย และคะแนนประเมินตนเองถ้ามี',
                         'Expected impact — time, cost, safety — plus any self-assessment scores.')),
                    (_tx('สรุปและส่ง', 'Review and send'),
                     _tx('สลับเป็นหน้าเดียวได้ถ้าถนัด มองสรุปแล้วกดส่งงาน หรือบันทึกร่าง — ข้อความยาวไม่เกิน 10,000 ตัวอักษรต่อช่อง',
                         'Switch to single-page if you prefer. Review, then Submit or Save draft. Long fields max 10,000 characters.')),
                ),
                _tip(_tx('เลือกหัวหน้า', 'Supervisor'),
                     _tx('เลือกได้ 1 คน งานจะเข้าสถานะ “รอหัวหน้าตรวจ” หากไม่เลือก จะเป็น “รอ Admin ตรวจ”',
                         'Pick one person and the status becomes “Awaiting supervisor”. Skip it and it goes to “Awaiting Admin”.'),
                     'warn'),
            ]),
            _sec('fields', 'fa-list-check', _tx('กรอกปัญหา ประโยชน์ และไฟล์ให้ครบ', 'Fill the problem, the benefit, and the files'),
                 _tx('เลือกเฉพาะข้อที่วัดได้จริง ช่องที่ไม่ได้วัดให้เว้นไว้', 'Tick only what you actually measured. Leave the rest blank.'), [
                _p(_tx(
                    'ขั้นปัญหาให้เลือกประเภทความสูญเสียได้มากกว่า 1 ข้อ ข้อความในช่องปัญหา สาเหตุ การปรับปรุง และผลที่คาดหวัง เว้นบรรทัดและใส่หัวข้อได้ ระบบแสดงตามที่พิมพ์',
                    'On the problem step you may pick more than one waste type. Problem, cause, improvement, and expected result keep the line breaks and headings you type.',
                )),
                _table(
                    [_tx('ประเภทความสูญเสีย', 'Waste type'), _tx('ใช้เมื่อ', 'Use it when')],
                    [
                        [_tx('รอคอย', 'Waiting'), _tx('งานหยุดเพราะรอคน รอของ หรือรอข้อมูล', 'Work stops while waiting for a person, material, or information.')],
                        [_tx('การเคลื่อนไหว', 'Motion'), _tx('เอื้อม เดิน หรือทำท่าซ้ำโดยไม่จำเป็น', 'Reaching, walking, or repeating a motion that is not needed.')],
                        [_tx('ของเสีย', 'Defect'), _tx('งานผิด ต้องแก้ หรือของใช้ไม่ได้', 'Work is wrong, must be reworked, or the item cannot be used.')],
                        [_tx('ทำเกินจำเป็น', 'Overprocessing'), _tx('ขั้นตอนหรือรายงานที่ไม่มีใครใช้ต่อ', 'A step or report that nobody uses next.')],
                        [_tx('สินค้าคงคลัง / การขนส่ง / ผลิตเกิน', 'Inventory / transport / overproduction'),
                         _tx('ของกองเกิน ขนย้ายซ้ำ หรือทำเผื่อเกินความต้องการ', 'Too much stock, repeated moves, or making more than needed.')],
                        [_tx('ศักยภาพไม่ได้ใช้ / อื่นๆ', 'Unused talent / other'),
                         _tx('คนทำได้มากกว่าที่กระบวนการเปิดให้ หรือไม่อยู่ในข้อด้านบน', 'People can do more than the process allows, or none of the above fits.')],
                    ],
                ),
                _p(_tx(
                    'ขั้นประโยชน์ให้ติ๊กเฉพาะหัวข้อที่เกี่ยวกับไอเดียนี้ แล้วกรอกตัวเลขหรือคำอธิบายของหัวข้อนั้น คะแนนเต็มเป็นของแอดมินหลังตรวจงาน ไม่ใช่ตัวเลขที่คุณพิมพ์',
                    'On the benefit step, tick only the topics this idea really has, then fill that topic’s number or note. The official score is set by Admin after review, not by the number you type.',
                )),
                _ul(
                    _tx('การประหยัดเวลา — จำนวนเป็นนาทีหรือชั่วโมง ต่อครั้ง ต่อวัน หรือต่อเดือน',
                        'Time saving — minutes or hours, per event, per day, or per month.'),
                    _tx('การประหยัดต้นทุน — จำนวนเงินบาทต่อเดือนหรือต่อปี ใส่เมื่อมีตัวเลขที่วัดได้',
                        'Cost saving — baht per month or per year, only when you have a measured figure.'),
                    _tx('จำนวนผู้ได้รับประโยชน์ — จำนวนคน และชื่อหน่วยงาน',
                        'People impact — a headcount and the unit name.'),
                    _tx('ความถี่ในการใช้งาน — กี่ครั้งต่อวัน ต่อสัปดาห์ หรือต่อเดือน',
                        'Frequency — how many times per day, week, or month.'),
                    _tx('ความปลอดภัย/คุณภาพ — อธิบายสิ่งที่ดีขึ้น เป็นข้อความ',
                        'Safety and quality — a written note of what gets better.'),
                    _tx('ผลกระทบด้านสิ่งแวดล้อม — ระบุว่าลดอะไร ปริมาณเท่าไร หน่วยอะไร เช่น kWh ลิตร หรือกิโลกรัม',
                        'Environment — what is reduced, the amount, and the unit, such as kWh, litres, or kilograms.'),
                    _tx('การขยายผล — หน่วยงานหรือกระบวนการที่เอาวิธีเดียวกันไปใช้ได้',
                        'Replicability — which unit or process can reuse the same method.'),
                ),
                _tip(_tx('ไม่มีตัวเลขก็ส่งได้', 'You can submit without a number'),
                     _tx('ไม่ต้องเดาเงินหรือหน่วยพลังงาน เว้นหัวข้อนั้นไว้ แล้วอธิบายผลที่เป็นข้อความในช่องผลที่คาดหวังแทน',
                         'Do not guess money or energy units. Leave that topic unticked and describe the result in words in the expected-result field.'),
                     'info'),
            ]),
            _sec('my', 'fa-folder-open', _tx('งานของฉัน สถานะ และการแก้ไข', 'My work, statuses, and edits'),
                 _tx('ดูรหัสงาน แก้ร่าง ถอนคิวตรวจ หรืออ่านหมายเหตุ', 'See the job code, edit a draft, withdraw a pending item, or read notes.'), [
                _fig('my', _tx('หน้ารายการงานของฉัน — สถานะ รหัสงาน และคะแนน', 'My work — status, job code, and score')),
                _table(
                    [_tx('สถานะ', 'Status'), _tx('คุณทำอะไรได้', 'What you can do')],
                    [
                        [_tx('ร่าง', 'Draft'), _tx('เปิดกรอกต่อ ลบร่าง หรือส่งเมื่อพร้อม', 'Resume, delete the draft, or submit when ready.')],
                        [_tx('รอหัวหน้าตรวจ / รอ Admin ตรวจ', 'Awaiting supervisor / Admin'),
                         _tx('ถอนการส่งได้ ยังแก้เนื้อหาทั้งฉบับไม่ได้', 'You may withdraw. You cannot fully rewrite it while it is in the queue.')],
                        [_tx('ส่งกลับแก้ไข', 'Returned for edit'),
                         _tx('อ่านหมายเหตุ แก้แล้วส่งใหม่ (แก้ได้เฉพาะช่วงรอตรวจสอบ)', 'Read the note, edit, and resubmit (only while it is pending review).')],
                        [_tx('อนุมัติ / นำไปใช้', 'Approved / Implemented'),
                         _tx('ดูคะแนน ส่งออก PDF และอาจโชว์ในแกลเลอรีให้เพื่อนร่วมงานเห็น', 'See the score, export PDF, and it may appear in the public gallery.')],
                        [_tx('ปฏิเสธ / ถอนการส่ง', 'Rejected / Withdrawn'),
                         _tx('ปิดรายการ — อ่านเหตุผลแล้วส่งไอเดียใหม่ได้', 'Closed — read the reason and start a new idea if needed.')],
                    ],
                ),
                _p(_tx(
                    'แกลเลอรีและปุ่มถูกใจ/คอมเมนต์ใช้ได้กับงานที่อนุมัติหรือนำไปใช้แล้วเท่านั้น งานของคนอื่นที่ยังไม่ผ่านคุณเปิดไม่ได้',
                    'The gallery and like/comment actions apply only to approved or implemented ideas. You cannot open someone else’s unpublished work.',
                )),
                _faq(
                    (_tx('ถอนงานแล้วร่างกลับมาไหม?', 'If I withdraw, do I get a draft back?'),
                     _tx('สถานะเป็นถอนการส่ง — ถ้าต้องการส่งใหม่ ให้เปิดร่างใหม่หรือคัดลอกเนื้อหาเอง',
                         'It becomes Withdrawn. Start a new draft if you want to send it again.')),
                    (_tx('ไฟล์ไม่ผ่านตอนส่ง', 'A file is skipped on submit'),
                     _tx('ชนิดหรือขนาดเกินเกณฑ์ ระบบข้ามไฟล์นั้นแล้วยังส่งข้อความได้ — ตรวจคำเตือนบนหน้าแล้วอัปโหลดใหม่ในรอบแก้',
                         'Wrong type or oversize files are skipped; the text can still go through. Check the warning and re-attach when you edit.')),
                    (_tx('แอปปิดปรับปรุง?', 'The app is unavailable?'),
                     _tx('ร่างของคุณยังอยู่ในระบบ กลับมาส่งเมื่อเปิดใช้ (ผู้ดูแล Kaizen อาจเข้าได้ระหว่างปิด)',
                         'Your drafts stay in the system. Come back when it is online (Kaizen admins may still get in).')),
                ),
            ]),
        ],
    }


def _oil_sales(name):
    return {
        'minutes': 9,
        'tagline': _tx(
            'สั่งซื้อน้ำมันราคาพนักงาน แนบสลิป เลือกรอบรับ แล้วแสดง QR ตอนไปรับ',
            'Order staff-price oil, upload a slip, pick a pickup round, then show the QR when you collect',
        ),
        'tips': [
            {'icon': 'fa-cart-plus', 'title': _tx('แพ็กเกจ 1 ครั้ง/เดือน', 'One package / month'),
             'text': _tx('สั่งแพ็กเกจได้หนึ่งคำสั่งต่อเดือนปฏิทิน (ยังไม่นับที่ยกเลิกแล้ว)',
                         'One package order per calendar month (cancelled orders do not count).')},
            {'icon': 'fa-receipt', 'title': _tx('สลิปต้องชัด', 'Clear slip'),
             'text': _tx('เห็นยอด วันที่ และบัญชีปลายทาง ไม่งั้นแอดมินตีกลับ',
                         'Amount, date, and destination account must be readable or Admin will reject it.')},
            {'icon': 'fa-qrcode', 'title': _tx('QR รับของ', 'Pickup QR'),
             'text': _tx('ใช้ได้เมื่อชำระแล้ว เลือกรอบแล้ว และถึงวันเริ่มรอบ',
                         'Only after paid + round selected + the round start date.')},
        ],
        'sections': [
            _sec('shop', 'fa-store', _tx('เลือกสินค้าและสั่งซื้อ', 'Browse and place an order'),
                 _tx(f'เปิด “{name}” แล้วเลือกแพ็กหรือหีบตามที่เปิดขาย', f'Open “{name}” and pick a package or box if box mode is on.'), [
                _fig('shop', _tx('หน้าร้าน — รายการแพ็กน้ำมันและราคาพนักงาน', 'Shop — staff-price packages')),
                _p(_tx(
                    'แถบล่าง: สั่งซื้อ | คำสั่งซื้อ | Portal (หรือทางลัดจากแถบน้ำมัน “ซื้อพิเศษ”)',
                    'Bottom bar: Shop | Orders | Portal (also the oil bar shortcut “Staff shop”).',
                )),
                _steps(
                    (_tx('ดูแพ็กเกจ', 'Review packages'),
                     _tx('อ่านจำนวนขวดและราคาให้ตรงความต้องการ แพ็กที่ปิดขายจะสั่งไม่ได้',
                         'Check bottle count and price. Closed packages cannot be ordered.')),
                    (_tx('โหมดหีบ (ถ้าเปิด)', 'Box mode (if enabled)'),
                     _tx('แอดมินต้องเปิดขายรายหีบ — มีเพดานต่อเดือน (ค่าเริ่มต้น 4 หีบ) ไม่ปนกับแพ็กเกจในบิลเดียวกัน',
                         'Admin must enable box sales. There is a monthly cap (default 4 boxes). Do not mix boxes and a package on one bill.')),
                    (_tx('สั่งซื้อ', 'Place the order'),
                     _tx('ตรวจยอด แล้วทำตามช่องทางโอนที่แอปแสดง (มักมี QR บัญชีของรอบขาย)',
                         'Confirm the total, then pay via the method shown (often a period payment QR).')),
                ),
                _tip(_tx('จำกัดแพ็กเกจ', 'Package limit'),
                     _tx('ถ้าขึ้นว่า “คุณมีคำสั่งซื้อน้ำมันแพ็กเกจในเดือนนี้แล้ว” แสดงว่ามีออเดอร์ pending/ชำระแล้ว/รับแล้วในเดือนนี้ — ยกเลิกของเดิมก่อนถ้ายังรอชำระ',
                         '“You already have a package order this month” means a pending/paid/received package exists. Cancel the unpaid one first if you need to change it.'),
                     'warn'),
            ]),
            _sec('pay', 'fa-money-bill', _tx('ชำระเงิน อัปโหลดสลิป ยกเลิก', 'Pay, upload a slip, or cancel'),
                 _tx('สถานะเดินจากรอชำระ → รอตรวจ → ชำระแล้ว', 'Status moves pending → reviewing → paid.'), [
                _fig('orders', _tx('แท็บคำสั่งซื้อของฉัน — สถานะรอตรวจ / ชำระแล้ว / พร้อมรับ',
                                  'My orders — reviewing / paid / ready for pickup')),
                _table(
                    [_tx('สถานะ', 'Status'), _tx('ความหมาย', 'Meaning')],
                    [
                        [_tx('รอชำระเงิน', 'Awaiting payment'), _tx('ยังไม่มีสลิป — อัปโหลดได้ หรือยกเลิกได้', 'No slip yet — upload or cancel.')],
                        [_tx('รอตรวจสอบ', 'Under review'), _tx('มีสลิปแล้ว รอแอดมิน — ยังยกเลิกได้', 'Slip uploaded. Admin is checking. You can still cancel.')],
                        [_tx('ชำระเงินแล้ว', 'Paid'), _tx('เลือก/ดูรอบรับ และรอวันเปิดรอบเพื่อแสดง QR', 'Pick a pickup round and wait until it starts to show the QR.')],
                        [_tx('รับน้ำมันแล้ว', 'Collected'), _tx('ปิดรายการ', 'The order is complete.')],
                        [_tx('ยกเลิก', 'Cancelled'), _tx('ไม่นับโควตาแพ็กเกจเดือนนั้น', 'Does not count toward this month’s package quota.')],
                    ],
                ),
                _p(_tx(
                    'อัปโหลดสลิปได้เฉพาะตอนรอชำระ ระบบจะขยับเป็นรอตรวจสอบให้อัตโนมัติ ถ้ายกเลิกได้เฉพาะรอชำระหรือรอตรวจสอบ',
                    'Upload a slip only while awaiting payment — that moves it to review. Cancel only from pending or reviewing.',
                )),
                _tip(_tx('สลิปไม่ผ่าน', 'Rejected slip'),
                     _tx('ถ่ายใหม่ให้เห็นยอด วันที่ เวลา และบัญชีปลายทาง แล้วอัปโหลดอีกครั้งตามหมายเหตุของแอดมิน',
                         'Retake the photo so amount, date/time, and destination account are clear, then upload again using Admin’s note.'),
                     'warn'),
            ]),
            _sec('slip', 'fa-receipt', _tx('แยก QR ชำระ กับ QR รับของ', 'Tell the payment QR from the pickup QR'),
                 _tx('คนละใบ ใช่คนละจังหวะ', 'They are different codes, used at different times.'), [
                _table(
                    [_tx('QR', 'QR'), _tx('ตอนไหน', 'When'), _tx('ใครใช้', 'Who uses it')],
                    [
                        [_tx('QR ชำระเงินของรอบขาย', 'Payment QR for the sales period'),
                         _tx('ก่อนอัปโหลดสลิป ตอนสถานะยังรอชำระ', 'Before you upload a slip, while the order is awaiting payment'),
                         _tx('คุณสแกนด้วยแอปธนาคารเพื่อโอน แล้วเก็บสลิปมาอัปโหลดในคำสั่งซื้อ',
                             'You scan it in your bank app, then upload that slip on the order.')],
                        [_tx('QR รับน้ำมัน', 'Pickup QR'),
                         _tx('หลังชำระแล้ว เลือกรอบแล้ว และถึงวันเริ่มรอบ', 'After paid, after a round is chosen, and on or after the round start date'),
                         _tx('คุณเปิดบนจอให้เจ้าหน้าที่จุดรับสแกน เพื่อปิดว่ารับของแล้ว',
                             'You show it on screen so the attendant can scan it and mark the oil collected.')],
                    ],
                ),
                _ul(
                    _tx('การ์ดคำสั่งซื้อบอกเลขที่ ยอด สถานะ ว่ามีสลิปหรือยัง และรอบรับที่เลือกไว้',
                        'The order card shows the number, total, status, whether a slip is attached, and the pickup round you chose.'),
                    _tx('สลิปที่อ่านยอด วันที่ หรือบัญชีปลายทางไม่ได้ จะถูกตีกลับให้อยู่ช่วงแก้ แล้วอัปโหลดใหม่',
                        'A slip where the amount, date, or destination account cannot be read is sent back for a new upload.'),
                    _tx('ยกเลิกได้เฉพาะรอชำระและรอตรวจสอบ หลังเป็นชำระแล้วให้ติดต่อแอดมินร้าน ไม่ยกเลิกเอง',
                        'Cancel only while awaiting payment or under review. After Paid, ask the shop admin. You cannot cancel it yourself.'),
                    _tx('แพ็กเกจนับ 1 คำสั่งต่อเดือนปฏิทิน คำสั่งที่ยกเลิกแล้วไม่นับ โหมดหีบเป็นเพดานคนละกติกาและไม่ปนในบิลเดียวกับแพ็ก',
                        'A package counts as one order per calendar month. Cancelled orders do not count. Box mode has its own cap and is not mixed with a package on the same bill.'),
                ),
            ]),
            _sec('pickup', 'fa-truck', _tx('เลือกรอบรับและแสดง QR', 'Pick a round and show the QR'),
                 _tx('ไปรับเมื่อถึงวันเริ่มรอบและออเดอร์เป็นชำระแล้ว', 'Collect only after the round start date while the order is paid.'), [
                _steps(
                    (_tx('เลือกรอบรับของ', 'Choose a pickup round'),
                     _tx('รอบเต็ม ปิด หรือผ่านไปแล้ว เลือกไม่ได้ — ระบบล้างรอบที่หมดอายุออกจากออเดอร์',
                         'Full, closed, or past rounds cannot be selected. Expired rounds are cleared from the order.')),
                    (_tx('รอถึงวันเริ่มรอบ', 'Wait until the start date'),
                     _tx('ก่อนถึงวันนั้น ปุ่ม QR จะบอกว่ายังไม่ถึงรอบรับ',
                         'Before that date the QR button says the round has not started.')),
                    (_tx('แสดง QR ที่จุดรับ', 'Show the QR at the point'),
                     _tx('เจ้าหน้าที่สแกนเพื่อปิดว่ารับน้ำมันแล้ว',
                         'Staff scan it to mark the oil as collected.')),
                ),
                _faq(
                    (_tx('ลืมเลือกรอบ', 'I forgot to pick a round'),
                     _tx('เปิดคำสั่งซื้อที่ชำระแล้ว แล้วกดเลือกรอบ — ไม่มี QR จนกว่าจะเลือก',
                         'Open the paid order and select a round. There is no QR until you do.')),
                    (_tx('เซสชันหมดตอนอัปโหลด', 'Session expired while uploading'),
                     _tx('รีเฟรชหน้าแล้วส่งสลิปใหม่', 'Refresh the page and upload the slip again.')),
                    (_tx('ร้านขึ้นปิดปรับปรุง', 'The shop is unavailable'),
                     _tx('ออเดอร์เดิมไม่หาย กลับมาอัปโหลดสลิปหรือรับของเมื่อเปิดใช้',
                         'Existing orders stay. Come back to upload a slip or collect when the shop is online.')),
                ),
            ]),
        ],
    }


def _uniform(name):
    return {
        'minutes': 9,
        'tagline': _tx(
            'เลือกชุดตามโควตาและหน่วยงานที่ 3 ของรอบที่เปิด ส่งคำขอครั้งเดียว แล้วติดตามจนรับชุด',
            'Pick uniforms within this round’s quota and your department group, submit once, then track until collection',
        ),
        'tips': [
            {'icon': 'fa-ruler', 'title': _tx('ดูไซซ์ก่อน', 'Check size first'),
             'text': _tx('เปิดตารางไซซ์ เทียบรอบอก/เอว แล้วค่อยใส่ตะกร้า', 'Open the size guide, match chest/waist, then add to cart.')},
            {'icon': 'fa-shirt', 'title': _tx('โควตารอบนี้', 'This round’s quota'),
             'text': _tx('ค่าเริ่มต้นเสื้อ 6 / กางเกง 5 ต่อรอบ (แอดมินปรับได้)',
                         'Default 6 shirts / 5 trousers per round (Admin can change it).')},
            {'icon': 'fa-clipboard-check', 'title': _tx('หนึ่งคำขอต่อรอบ', 'One request per round'),
             'text': _tx('ส่งแล้วแก้ตะกร้าไม่ได้ ต้องยกเลิกก่อนถ้ายังอนุญาต',
                         'After submit the cart is locked. Cancel first if cancellation is still allowed.')},
        ],
        'sections': [
            _sec('shop', 'fa-bag-shopping', _tx('เลือกชุดเมื่อรอบเปิด', 'Shop while the round is open'),
                 _tx(f'เปิด “{name}” ดูแบนเนอร์รอบ แล้วเลือกสินค้าที่ตรงหน่วยงานที่ 3 ของคุณ',
                     f'Open “{name}”, read the round banner, and pick items allowed for your department group.'), [
                _fig('shop', _tx('หน้าร้านยูนิฟอร์ม — สินค้าตามโควตาเสื้อ/กางเกง', 'Uniform shop — items against shirt/trouser quotas')),
                _p(_tx(
                    'แถบล่าง: ร้านค้า | ตะกร้า (มีตัวเลข) | ของฉัน | ไซซ์ | Portal',
                    'Bottom bar: Shop | Cart (count) | Mine | Size | Portal.',
                )),
                _table(
                    [_tx('สถานะรอบ', 'Round status'), _tx('ผลต่อคุณ', 'Effect')],
                    [
                        [_tx('เปิดรับคำขอ', 'Open'), _tx('เลือกของ ใส่ตะกร้า และส่งคำขอได้', 'Browse, add to cart, and submit.')],
                        [_tx('ยังไม่ถึงวันเริ่ม', 'Not started'), _tx('ดูของได้ แต่ส่งคำขอไม่ได้', 'You may browse; checkout is blocked.')],
                        [_tx('หมดรอบแล้ว / ปิดใช้งาน', 'Ended / off'), _tx('เลือกสินค้าไม่ได้', 'You cannot add items.')],
                    ],
                ),
                _steps(
                    (_tx('ดูโควตา', 'Read the quota'),
                     _tx('แถบสรุปมุมบนบอกเพดานเสื้อ/กางเกงของรอบ', 'The top summary shows shirt/trouser caps for the round.')),
                    (_tx('กรองสินค้า', 'Filter products'),
                     _tx('เสื้อ / กางเกง / ชุดเซ็ต และเพศ ชาย หญิง ทุกเพศ — สินค้าที่ไม่ตรงชุดของหน่วยงานจะสั่งไม่ได้',
                         'Shirts / trousers / sets and gender filters. Items outside your department set cannot be ordered.')),
                    (_tx('เปิดสินค้า เลือกไซซ์', 'Open a product and pick a size'),
                     _tx('ชุดเซ็ตต้องเลือกทั้งเสื้อและเอวกางเกง ติ๊กขอบขาได้ (ค่าขอบเริ่มต้นประมาณ 30 บาท/ชิ้น) จำนวนต่อรายการไม่เกิน 20',
                         'Sets need both shirt size and trouser waist. Hemming may add a fee (about ฿30/piece). Max 20 per line.')),
                    (_tx('ใส่ตะกร้าหรือใช้รูปแบบชุด', 'Add to cart or apply a preset'),
                     _tx('มีปุ่มถูกใจเก็บรายการ และรูปแบบชุดสำเร็จรูปถ้าแอดมินเปิดไว้',
                         'You can favourite items and apply Admin presets if they exist.')),
                    (_tx('ส่งคำขอที่ตะกร้า', 'Submit from the cart'),
                     _tx('นี่ไม่ใช่การซื้อเงินสด — เป็นคำขอเบิกชุดตามรอบ',
                         'This is a request, not a cash checkout.')),
                ),
                _tip(_tx('หน่วยงานที่ 3', 'Department group'),
                     _tx('ชุดเซ็ตขึ้นกับหน่วยงานที่ 3 ที่แอดมินกำหนด เช่น สำนักงานได้ซาฟารี และสำนักงาน/โรงงานได้เอวจั๊มหรือเวสปอยท์ หากขึ้นว่าไม่ตรงชุด ให้เลือกสินค้าในกลุ่มของคุณ หรือแจ้งแอดมินชุด',
                         'Set items follow the department level 3 your admin assigned. If an item is not in your set, pick from your group or ask the uniform admin.'),
                     'info'),
            ]),
            _sec('cart', 'fa-basket-shopping', _tx('ตะกร้าและโควตาก่อนกดส่ง', 'Cart and quota before you submit'),
                 _tx('ตรวจตัวเลขเสื้อกับกางเกงบนตะกร้า แล้วค่อยส่งคำขอครั้งเดียว', 'Check shirt and trouser counts on the cart, then submit once.'), [
                _steps(
                    (_tx('เปิดตะกร้า', 'Open the cart'),
                     _tx('ตัวเลขบนไอคอนตะกร้าคือจำนวนรายการ ไม่ใช่จำนวนชิ้นรวม',
                         'The badge on the cart icon is the number of lines, not the total pieces.')),
                    (_tx('เทียบโควตา', 'Compare with the quota'),
                     _tx('เสื้อและกางเกงคิดแยกกัน ชุดเซ็ตนับทั้งสองฝั่ง เกินเพดานรอบจะส่งไม่ได้',
                         'Shirts and trousers are counted separately. A set counts on both sides. Over the round cap, submit is blocked.')),
                    (_tx('ตรวจไซซ์และขอบขา', 'Check size and hemming'),
                     _tx('แต่ละแถวต้องมีไซซ์ ชุดเซ็ตต้องมีทั้งไซส์เสื้อและเอวกางเกง ถ้าติ๊กขอบขาจะมีค่าขอบต่อชิ้นตามที่รอบนั้นกำหนด',
                         'Every line needs a size. A set needs both a shirt size and a trouser waist. Hemming, if ticked, adds the fee that round specifies per piece.')),
                    (_tx('ส่งคำขอ', 'Submit the request'),
                     _tx('ได้หนึ่งคำขอที่ยังไม่ยกเลิกต่อรอบ ส่งแล้วแก้จำนวนในตะกร้าไม่ได้',
                         'One non-cancelled request per round. After submit you cannot change quantities in the cart.')),
                ),
                _ul(
                    _tx('ปุ่มถูกใจเก็บบนร้านไว้ดูทีหลัง ไม่ได้จองโควตา',
                        'Favourites only bookmark items in the shop. They do not hold quota.'),
                    _tx('รูปแบบชุดสำเร็จรูป ถ้าแอดมินเปิดไว้ จะเติมตะกร้าให้ตามแพ็กเกจนั้น แล้วยังตรวจไซซ์เองก่อนส่ง',
                        'An Admin preset, when enabled, fills the cart from that package. You still confirm sizes before submit.'),
                    _tx('สินค้าที่ไม่ตรงหน่วยงานที่ 3 ของคุณจะเพิ่มไม่ได้ แม้เห็นในรายการ',
                        'An item outside your department group cannot be added, even if you can see it.'),
                ),
                _tip(_tx('ส่งแล้วอยากเปลี่ยน', 'Submitted and need a change'),
                     _tx('ถ้ายกเลิกได้ ให้ยกเลิกคำขอนั้นก่อน แล้วจัดตะกร้าใหม่ ถ้าขึ้นว่ากำลังจัดชุด ให้ติดต่อผู้ดูแลชุด',
                         'If cancel is still allowed, cancel that request first, then rebuild the cart. If the app says it is being packed, contact the uniform admin.'),
                     'warn'),
            ]),
            _sec('size', 'fa-ruler-combined', _tx('ตารางไซซ์', 'Size guide'),
                 _tx('เทียบขนาดร่างกายก่อนใส่ตะกร้า', 'Match your measurements before you add items.'), [
                _fig('size', _tx('หน้าตารางไซซ์ — เทียบรอบอก เอว และความยาว', 'Size guide — chest, waist, and length')),
                _p(_tx(
                    'เปิดจากแถบล่าง “ไซซ์” หรือปุ่มในหน้าคู่มือนี้ เทียบรอบอก เอว และความยาว ถ้าไม่แน่ใจให้ลองขนาดที่ใกล้เคียงในตาราง ไม่ใส่ตะกร้าโดยเดา',
                    'Open Size in the bottom bar or from the extra link on this page. Compare chest, waist, and length. If unsure, pick the nearest chart size — do not guess in the cart.',
                )),
            ]),
            _sec('my', 'fa-box-open', _tx('ติดตาม ยกเลิก และรับชุด', 'Track, cancel, and collect'),
                 _tx('หนึ่งคำขอที่ยังไม่ยกเลิกต่อรอบ', 'One non-cancelled request per round.'), [
                _fig('my', _tx('หน้าคำขอของฉัน — เลขที่คำขอและสถานะ', 'My requests — request number and status')),
                _table(
                    [_tx('สถานะ', 'Status'), _tx('ความหมาย', 'Meaning')],
                    [
                        [_tx('ส่งคำขอแล้ว', 'Submitted'), _tx('รอคลังรับเรื่อง — ยกเลิกได้ถ้ายังไม่จัดชุดและรอบยังเปิด', 'Warehouse has not packed yet. Cancel if packing has not started and the round is open.')],
                        [_tx('ยืนยันแล้ว', 'Confirmed'), _tx('รับคำขอแล้ว', 'The request is accepted.')],
                        [_tx('กำลังจัดชุด / พร้อมรับ', 'Packing / Ready'),
                         _tx('ยกเลิกเองไม่ได้ — ติดต่อผู้ดูแล ข้อความจะบอกว่าอยู่ระหว่างจัดชุด',
                             'You cannot cancel yourself — contact Admin. The app says the request is being packed.')],
                        [_tx('รับแล้ว', 'Received'), _tx('ปิดรายการ', 'Closed.')],
                        [_tx('ยกเลิก', 'Cancelled'), _tx('ส่งคำขอใหม่ในรอบนี้ได้ถ้ายังเปิด', 'You may submit again if the round is still open.')],
                    ],
                ),
                _faq(
                    (_tx('ส่งแล้วอยากเปลี่ยนไซซ์', 'I submitted and need another size'),
                     _tx('ยกเลิกคำขอถ้ายังอนุญาต แล้วเลือกใหม่ในตะกร้า — หลังเข้าจัดชุดต้องให้แอดมินช่วย',
                         'Cancel if still allowed, then rebuild the cart. After packing starts, only Admin can help.')),
                    (_tx('เกินโควตา', 'Over quota'),
                     _tx('ลดจำนวนเสื้อหรือกางเกงให้ไม่เกินเพดานรอบ ชุดเซ็ตนับทั้งสองฝั่ง',
                         'Reduce shirts or trousers to the cap. Sets count against both.')),
                    (_tx('ยังไม่เปิดรอบ', 'Round not open'),
                     _tx('รอประกาศ — ตะกร้าจะส่งไม่ได้จนกว่าแบนเนอร์เป็นเปิดรับคำขอ',
                         'Wait for the announcement. Checkout stays blocked until the banner says Open.')),
                ),
            ]),
        ],
    }


def _car(name):
    return {
        'minutes': 9,
        'tagline': _tx(
            'จองรถส่วนกลางจากปฏิทิน กรอกเบอร์และคนขับ รออนุมัติ แล้วติดตามหรือยกเลิกของตนเอง',
            'Book a shared car from the calendar, add phone and driver details, wait for approval, then track or cancel your own booking',
        ),
        'tips': [
            {'icon': 'fa-calendar-days', 'title': _tx('ดูปฏิทินก่อนจอง', 'Read the calendar first'),
             'text': _tx('ช่วงที่คนอื่นจองอาจขึ้นว่า “ไม่ว่าง” โดยไม่โชว์รายละเอียด',
                         'Other people’s slots may show as “Busy” without details.')},
            {'icon': 'fa-phone', 'title': _tx('เบอร์โทรจำเป็น', 'Phone is required'),
             'text': _tx('รูปแบบเช่น 0812345678 ระบบจำเบอร์ล่าสุดให้รอบถัดไป',
                         'Use a number such as 0812345678. The last number is remembered.')},
            {'icon': 'fa-ban', 'title': _tx('ยกเลิกได้ก่อนรถออก', 'Cancel before departure'),
             'text': _tx('ถ้ารปภ. บันทึกว่ารถออกจากบริษัทแล้ว ยกเลิกเองไม่ได้',
                         'Once Security records the vehicle leaving, you cannot cancel yourself.')},
        ],
        'sections': [
            _sec('calendar', 'fa-calendar', _tx('ดูปฏิทินและความว่าง', 'Calendar and availability'),
                 _tx(f'เปิด “{name}” แล้วเลื่อนเดือน แตะวันที่ต้องการ', f'Open “{name}”, move months, and tap a day.'), [
                _fig('calendar', _tx('ปฏิทินจองรถ — รายการจองและช่องว่างตามวัน', 'Car calendar — bookings and free slots')),
                _p(_tx(
                    'แถบล่าง: ปฏิทิน | จอง (เลื่อนไปฟอร์ม) | ของฉัน แผงสถานะรถบอกว่าง / ไม่ว่าง / ซ่อมบำรุง',
                    'Bottom bar: Calendar | Book (jumps to the form) | Mine. The live panel shows available / busy / maintenance.',
                )),
                _p(_tx(
                    'การจองของผู้อื่นอาจแสดงเป็นไม่ว่างโดยไม่เปิดชื่อหรือจุดหมายของคุณให้คนอื่นเห็น',
                    'Other bookings may appear only as Busy so names and destinations stay private.',
                )),
            ]),
            _sec('book', 'fa-pen-to-square', _tx('ส่งคำขอจอง', 'Send a booking request'),
                 _tx('คำขอเริ่มที่รอตรวจสอบ จนกว่าแอดมินจะอนุมัติ', 'Requests start as Pending until Admin approves them.'), [
                _fig('form', _tx('ฟอร์มจองรถ — วันเวลา วัตถุประสงค์ คนขับ และเบอร์โทร',
                                'Booking form — times, purpose, driver, and phone')),
                _steps(
                    (_tx('เลือกวัน–เวลา', 'Set the time range'),
                     _tx('ห้ามจองย้อนหลัง เวลาสิ้นสุดต้องหลังเวลาเริ่ม',
                         'No past bookings. End time must be after start time.')),
                    (_tx('กรอกหัวข้อ วัตถุประสงค์ เบอร์โทร', 'Title, purpose, and phone'),
                     _tx('เบอร์ต้องครบถ้วน ระบบตรวจรูปแบบให้',
                         'A complete phone number is required; the format is checked.')),
                    (_tx('เลือกวิธีขับ', 'Choose how it is driven'),
                     _tx('ขับเอง — ต้องกรอกชื่อคนขับ · ต้องการพนักงานขับ (TVOP) — เลือกแนวทางจากเมนู และวางลิงก์ Google Maps ของจุดหมาย',
                         'Self-drive — enter the driver name. TVOP driver — pick a TVOP option and paste a Google Maps link for the destination.')),
                    (_tx('เลือกรถได้หรือปล่อยว่าง', 'Optional car'),
                     _tx('ไม่เลือกรถ แอดมินจัดให้ภายหลัง หากชนคันเดียวกับคนอื่น ระบบถามยืนยัน — ช่วงซ่อมบำรุงจองทับไม่ได้',
                         'Leave the car blank for Admin to assign. Overlap on the same car asks for confirm. A car in maintenance cannot be double-booked.')),
                    (_tx('ส่งคำขอ', 'Submit'),
                     _tx('รอการแจ้งเตือนในระบบเมื่อแอดมินตรวจ',
                         'Watch in-app notifications for the Admin decision.')),
                ),
                _tip(_tx('ยังไม่ใช่การจองสำเร็จ', 'Not confirmed yet'),
                     _tx('สถานะรอตรวจสอบ ยังไม่ยืนยันว่ารถพร้อม จนกว่าจะอนุมัติ',
                         'Pending does not reserve the car until it is approved.'),
                     'warn'),
            ]),
            _sec('day', 'fa-road', _tx('วันใช้รถ ใบเสร็จ และรถออกจากบริษัท', 'The trip day, the receipt, and departure'),
                 _tx('หลังอนุมัติ ให้เปิดของฉันก่อนออกเดินทาง', 'After approval, open Mine before you leave.'), [
                _ul(
                    _tx('สถานะอนุมัติแล้วถึงจะถือว่าจองได้ รอตรวจสอบยังไม่การันตีคันรถ',
                        'Only Approved means the booking stands. Pending does not guarantee the car.'),
                    _tx('ใบเสร็จเปิดจากการจองที่อนุมัติแล้ว ใช้แสดงต่อรปภ. หรือเก็บไว้เอง',
                        'The receipt opens from an approved booking. Show it to Security or keep it for yourself.'),
                    _tx('ถ้าไม่ได้เลือกรถตอนส่งคำขอ แอดมินเป็นคนกำหนดคันให้ ดูทะเบียนในของฉันหลังอนุมัติ',
                        'If you left the car blank, Admin assigns one. Read the plate under Mine after approval.'),
                    _tx('ชนช่วงเวลาคันเดียวกัน ระบบจะถามยืนยันก่อนรับคำขอ ช่วงที่ขึ้นซ่อมบำรุงจองทับไม่ได้',
                        'An overlap on the same car asks you to confirm before the request is accepted. A maintenance block cannot be booked over.'),
                    _tx('รปภ. บันทึกเวลาที่รถออกจากบริษัทแล้ว คุณยกเลิกเองไม่ได้ ต้องติดต่อผู้ดูแลรถ',
                        'Once Security records the car leaving the site, you cannot cancel it yourself. Contact the car admin.'),
                ),
                _table(
                    [_tx('ช่องในฟอร์ม', 'Form field'), _tx('ต้องกรอกเมื่อ', 'Required when')],
                    [
                        [_tx('เบอร์โทร', 'Phone'), _tx('ทุกคำขอ รูปแบบตัวเลขเช่น 0812345678 ระบบจำเลขล่าสุดให้ครั้งถัดไป',
                                                      'Every request. Digits such as 0812345678. The last number is remembered.')],
                        [_tx('ชื่อคนขับ', 'Driver name'), _tx('เลือกขับเอง', 'You chose self-drive.')],
                        [_tx('พนักงานขับ TVOP และลิงก์แผนที่', 'TVOP driver and map link'),
                         _tx('เลือกต้องการคนขับของบริษัท วางลิงก์ Google Maps ของจุดหมาย',
                             'You asked for a company driver. Paste a Google Maps link for the destination.')],
                        [_tx('เหตุผลยกเลิก', 'Cancel reason'), _tx('ทุกครั้งที่ยกเลิกเอง', 'Every time you cancel yourself.')],
                    ],
                ),
            ]),
            _sec('my', 'fa-list', _tx('การจองของฉัน แก้ไข ยกเลิก ใบเสร็จ', 'My bookings — edit, cancel, receipt'),
                 _tx('กรอง รอตรวจ / พร้อมใช้ / ปิดแล้ว', 'Filter waiting / ready / closed.'), [
                _fig('my', _tx('รายการจองของฉัน — รออนุมัติ / อนุมัติแล้ว / ยกเลิก',
                              'My bookings — pending / approved / cancelled')),
                _table(
                    [_tx('สถานะ', 'Status'), _tx('คุณทำอะไรได้', 'What you can do')],
                    [
                        [_tx('รอตรวจสอบ', 'Pending'), _tx('แก้ไขได้ ยกเลิกได้ (ต้องใส่เหตุผล)', 'Edit or cancel (reason required).')],
                        [_tx('อนุมัติ', 'Approved'), _tx('ดูรถ/คนขับ เปิดใบเสร็จ ยกเลิกได้จนกว่ารปภ. จะบันทึกรถออก',
                                                      'See car/driver, open the receipt, cancel until Security records departure.')],
                        [_tx('ปฏิเสธ', 'Rejected'), _tx('อ่านเหตุผลแล้วจองใหม่', 'Read the reason and book again.')],
                        [_tx('ยกเลิก', 'Cancelled'), _tx('ปิดรายการ', 'Closed.')],
                        [_tx('ซ่อมบำรุง', 'Maintenance'), _tx('บล็อกคันนั้นทั้งช่วง — จองทับไม่ได้', 'Blocks that car for the whole slot.')],
                    ],
                ),
                _faq(
                    (_tx('ทำไมเลื่อนวันไม่ได้หลังอนุมัติ?', 'Why can’t I move an approved booking?'),
                     _tx('แก้ได้เฉพาะตอนรอตรวจสอบ — หลังอนุมัติให้ยกเลิกแล้วจองใหม่ หรือให้แอดมินช่วย',
                         'Edits are only for pending requests. After approval, cancel and rebook, or ask Admin.')),
                    (_tx('ขึ้นว่ารถออกจากบริษัทแล้ว', 'It says the car already left'),
                     _tx('รปภ. บันทึกเวลาออกแล้ว ยกเลิกเองไม่ได้',
                         'Security captured actual departure. Self-cancel is blocked.')),
                    (_tx('ระบบจองรถปิดปรับปรุง', 'Car booking is unavailable'),
                     _tx('คำขอที่มีอยู่ยังอยู่ในรายการของฉัน กลับมาเมื่อเปิดใช้',
                         'Existing requests stay under Mine. Come back when the app is online.')),
                ),
            ]),
        ],
    }


def _lms(name):
    return {
        'minutes': 10,
        'tagline': _tx(
            'ลงทะเบียนหลักสูตร เรียนตามลำดับ ทำพรีเทสต์/ควิซ แล้วรับใบประกาศ',
            'Enrol, follow lesson order, complete pre-tests and quizzes, then collect your certificate',
        ),
        'tips': [
            {'icon': 'fa-book', 'title': _tx('เริ่มที่แคตตาล็อก', 'Start in the catalogue'),
             'text': _tx('ค้นหา คัดหมวด หรือเปิดเส้นทางเรียน', 'Search, filter by category, or open a learning path.')},
            {'icon': 'fa-circle-play', 'title': _tx('อย่าเลื่อนคลิปข้าม', 'Do not skip the video'),
             'text': _tx('บางบทนับเวลาดูจริง และมีบทก่อนหน้าที่ต้องจบ',
                         'Some lessons require real watch time and a finished previous lesson.')},
            {'icon': 'fa-certificate', 'title': _tx('ใบประกาศ', 'Certificate'),
             'text': _tx('ออกเมื่อเรียนจบและผ่านเกณฑ์ที่คอร์สตั้งไว้',
                         'Issued when you finish the course and meet its rules.')},
        ],
        'sections': [
            _sec('catalog', 'fa-graduation-cap', _tx('เลือกหลักสูตรและลงทะเบียน', 'Pick a course and enrol'),
                 _tx(f'เปิด “{name}” จากไทล์ Portal หรือแท็บเรียนรู้', f'Open “{name}” from the Portal tile or the Learn tab.'), [
                _fig('catalog', _tx('แคตตาล็อกหลักสูตร — ค้นหา กรอง และลงทะเบียน', 'Course catalogue — search, filter, enrol')),
                _p(_tx(
                    'แถบล่าง: แคตตาล็อก | แดชบอร์ด | หลักสูตร (ของฉัน) | เส้นทาง | อันดับ',
                    'Bottom bar: Catalogue | Dashboard | My courses | Paths | Ranking.',
                )),
                _steps(
                    (_tx('ค้นหาหรือเปิดหมวด', 'Search or open a category'),
                     _tx('ดูคอร์สแนะนำ และต่อบทเรียนที่ค้างจากแดชบอร์ด',
                         'See featured courses and continue unfinished lessons from the dashboard.')),
                    (_tx('อ่านรายละเอียด', 'Read the course page'),
                     _tx('จำนวนบท เวลาโดยประมาณ พรีเทสต์/โพสต์เทสต์ หลักสูตรบังคับก่อน และว่าเผยแพร่หรือยัง',
                         'Lesson count, estimated time, pre/post tests, prerequisites, and whether it is published.')),
                    (_tx('ลงทะเบียน', 'Enrol'),
                     _tx('คอร์สที่เผยแพร่และคุณมีสิทธิ์ — ถ้ามีหลักสูตรบังคับต้องจบก่อน เส้นทางเรียนอาจบังคับลำดับคอร์ส',
                         'Published courses you may join. Prerequisites must be completed. A learning path may lock course order.')),
                ),
                _p(_tx(
                    'แดชบอร์ดรวบรวมคอร์สบังคับ ใกล้ครบกำหนด เกินกำหนด และเหรียญ/แบดจ์ หน้าหลักสูตรแยกแท็บที่ได้รับมอบหมาย / ลงเอง / จบแล้ว / ใบประกาศ',
                    'The dashboard lists mandatory, due-soon, and overdue courses plus badges. My courses splits assigned / self-enrol / completed / certificates.',
                )),
            ]),
            _sec('learn', 'fa-play', _tx('เรียนบทเรียนและทำแบบทดสอบ', 'Lessons and quizzes'),
                 _tx('เปิดบทตามลำดับ ดูคลิปให้ครบเงื่อนไข แล้วทำควิซ', 'Open lessons in order, meet the watch rule, then take quizzes.'), [
                _fig('player', _tx('หน้าเครื่องเล่นบทเรียน — คลิป ความคืบหน้า และควิซ', 'Lesson player — video, progress, and quiz')),
                _ul(
                    _tx('บางบทเปิดดูตัวอย่างได้โดยยังไม่ลงทะเบียน', 'Preview lessons may open without enrolment.'),
                    _tx('ถ้าคอร์สบังคับพรีเทสต์ ต้องทำให้เสร็จก่อนเข้าบท (ไม่บังคับว่าต้องสอบผ่าน)',
                        'If a pre-test is required, finish it before lessons (a passing score is not always required).'),
                    _tx('บทแบบลำดับ: ต้องจบบทก่อนหน้า และควิซท้ายบทถ้ามี',
                        'Sequential courses: finish the previous lesson and its lesson quiz when required.'),
                    _tx('คลิปอาจนับ heartbeat / เวลาดู — เลื่อนข้ามแล้วระบบไม่ถือว่าจบ',
                        'Videos may use a heartbeat / watch-time rule. Scrubbing ahead may not complete the lesson.'),
                    _tx('โพสต์เทสต์ถ้ามี ต้องทำหลังจบทุกบทจึงจะจบคอร์ส',
                        'A post-test, when configured, is required after every lesson before the course can complete.'),
                    _tx('ผู้เรียนที่ลงทะเบียนแล้วถาม-ตอบในกระดานของคอร์สได้',
                        'Enrolled learners can use the course discussion board.'),
                ),
                _table(
                    [_tx('ข้อความ', 'Message'), _tx('สิ่งที่ควรทำ', 'What to do')],
                    [
                        [_tx('หลักสูตรนี้ยังไม่เปิดเผย', 'Course is not published'), _tx('ยังเข้าเรียนไม่ได้', 'You cannot study it yet.')],
                        [_tx('กรุณาเรียนจบหลักสูตรที่กำหนดไว้ก่อน', 'Complete the prerequisite first'), _tx('เปิดคอร์สบังคับจากหน้ารายละเอียด', 'Open the required course from the detail page.')],
                        [_tx('กรุณาลงทะเบียนก่อนเข้าเรียน', 'Enrol before studying'), _tx('กลับหน้ารายละเอียดแล้วกดลงทะเบียน', 'Go back to the course page and enrol.')],
                        [_tx('กรุณาทำ Pre-Test ให้เสร็จก่อนเข้าเรียน', 'Finish the pre-test first'), _tx('ทำให้ครบทุกข้อ แม้ยังไม่ผ่านเกณฑ์', 'Answer every question even if you do not pass.')],
                        [_tx('กรุณาเรียนบทเรียนก่อนหน้าให้เสร็จก่อน', 'Finish the previous lesson'), _tx('เปิดบทก่อนหน้าจนสถานะจบ', 'Open the earlier lesson until it is complete.')],
                    ],
                ),
            ]),
            _sec('path', 'fa-route', _tx('ลำดับบท เส้นทางเรียน และแดชบอร์ด', 'Lesson order, paths, and the dashboard'),
                 _tx('คอร์สบางตัวล็อกบทถัดไปจนกว่าบทก่อนจะจบ', 'Some courses lock the next lesson until the previous one is complete.'), [
                _steps(
                    (_tx('ดูแดชบอร์ดก่อนเปิดแคตตาล็อก', 'Check the dashboard before the catalogue'),
                     _tx('มีการ์ดคอร์สบังคับ ใกล้ครบกำหนด เกินกำหนด และปุ่มเรียนต่อจากบทที่ค้าง',
                         'Cards show mandatory, due-soon, and overdue courses, plus continue on the lesson you left.')),
                    (_tx('ทำพรีเทสต์ถ้าคอร์สบังคับ', 'Take the pre-test when the course requires it'),
                     _tx('ต้องตอบครบทุกข้อก่อนเข้าบท เกณฑ์ผ่านไม่ใช่เงื่อนไขของการเปิดบทเสมอไป',
                         'Answer every question before lessons open. A passing score is not always what unlocks them.')),
                    (_tx('เปิดบทตามลำดับ', 'Open lessons in order'),
                     _tx('ดูคลิปให้ครบเวลาที่ระบบนับ เลื่อนไปท้ายคลิปอย่างเดียวอาจไม่ขึ้นว่าจบ แล้วทำควิซท้ายบทถ้ามี',
                         'Watch until the timer counts it. Jumping to the end may not complete the lesson. Then take the lesson quiz if there is one.')),
                    (_tx('โพสต์เทสต์และใบประกาศ', 'Post-test and certificate'),
                     _tx('ถ้ามีโพสต์เทสต์ ต้องทำหลังจบทุกบท ใบประกาศถึงจะอยู่ในแท็บใบประกาศและโปรไฟล์ของคุณ',
                         'If a post-test exists, take it after every lesson. The certificate then appears under Certificates and your profile.')),
                    (_tx('เส้นทางเรียน', 'Learning path'),
                     _tx('บางเส้นทางล็อกคอร์สถัดไปจนกว่าคอร์สก่อนในเส้นทางจะจบ เปิดจากแท็บเส้นทาง ไม่ใช่จากแคตตาล็อกอย่างเดียว',
                         'Some paths lock the next course until the earlier one in the path is finished. Open them from the Paths tab, not only from the catalogue.')),
                ),
                _ul(
                    _tx('แท็บหลักสูตรของฉันแยก ที่ได้รับมอบหมาย / ลงเอง / จบแล้ว / ใบประกาศ',
                        'My courses splits assigned / self-enrol / completed / certificates.'),
                    _tx('กระดานถามตอบใช้ได้เมื่อลงทะเบียนคอร์สนั้นแล้ว',
                        'The discussion board is available after you enrol in that course.'),
                    _tx('อันดับและเหรียญเป็นของบัญชีคุณ ดาวน์โหลดใบประกาศได้เฉพาะใบของคุณ',
                        'Ranking and badges belong to your account. You can download only your own certificate.'),
                ),
            ]),
            _sec('cert', 'fa-award', _tx('ใบประกาศ คอร์สของฉัน อันดับ', 'Certificates, my courses, ranking'),
                 _tx('ดาวน์โหลดใบประกาศของตนเอง และตรวจรหัสได้', 'Download your own certificate and verify a code.'), [
                _fig('mine', _tx('หน้าคอร์สของฉัน — กำลังเรียน / จบแล้ว / ใบประกาศ', 'My courses — in progress / done / certificates')),
                _p(_tx(
                    'เมื่อเรียนจบและผ่านเกณฑ์ ใบประกาศอยู่ในแท็บใบประกาศและโปรไฟล์ LMS พิมพ์ได้ถ้าคุณเป็นเจ้าของ มีหน้าตรวจรหัสสำหรับหน่วยงานภายนอก',
                    'When you complete the rules, the certificate sits under Certificates and your LMS profile. Only the owner (or LMS staff) can print. Outsiders can verify a code on the public verify page.',
                )),
                _faq(
                    (_tx('ลงทะเบียนซ้ำได้ไหม?', 'Can I enrol twice?'),
                     _tx('ไม่ได้ ระบบบอกว่าคุณลงทะเบียนหลักสูตรนี้แล้ว — เปิดจากหลักสูตรของฉัน',
                         'No. The app says you are already enrolled — open it from My courses.')),
                    (_tx('คะแนนควิซไม่ผ่าน', 'I failed a quiz'),
                     _tx('ทำใหม่ตามจำนวนครั้งที่คอร์สอนุญาต หรือทบทวนบทแล้วสอบใหม่',
                         'Retry within the course limit, or review the lesson and try again.')),
                    (_tx('LMS ปิดปรับปรุง', 'LMS is unavailable'),
                     _tx('ความคืบหน้าไม่หาย กลับมาเรียนต่อเมื่อเปิดใช้',
                         'Progress is kept. Continue when the app is back.')),
                ),
            ]),
        ],
    }


def _skill(name):
    return {
        'minutes': 8,
        'tagline': _tx(
            'ดูผลสมรรถนะ เรดาร์ IDP คลัง JD และความพร้อมเลื่อนตำแหน่งของตนเอง — ไม่แก้คะแนนในระบบ',
            'View your competencies, radar, IDP, JD library, and promotion readiness — you cannot edit scores',
        ),
        'tips': [
            {'icon': 'fa-eye', 'title': _tx('ดูอย่างเดียว', 'View only'),
             'text': _tx('คะแนนมาจากไฟล์ที่ HR นำเข้า', 'Scores come from the Excel file HR imported.')},
            {'icon': 'fa-chart-radar', 'title': _tx('อ่านเรดาร์', 'Read the radar'),
             'text': _tx('เทียบระดับที่ตำแหน่งต้องการกับที่ได้', 'Compare the required level with the level you achieved.')},
            {'icon': 'fa-briefcase', 'title': _tx('คลัง JD', 'JD library'),
             'text': _tx('ดูหน้าที่ตำแหน่งได้ โดยไม่เปิดคะแนนคนอื่น', 'Read role duties without opening other people’s scores.')},
        ],
        'sections': [
            _sec('home', 'fa-table-cells', _tx('ผลของฉันและตาราง Matrix', 'My results and the matrix'),
                 _tx(f'เปิด “{name}” เพื่อดูรอบประเมินล่าสุดที่ผูกกับรหัสพนักงาน',
                     f'Open “{name}” to see the latest cycle linked to your employee code.'), [
                _fig('home', _tx('แดชบอร์ดผลของฉัน — อัตราบรรลุ เรดาร์ และช่องว่าง', 'My dashboard — achievement rate, radar, and gaps')),
                _p(_tx(
                    'แถบล่าง: แดชบอร์ด | Matrix | IDP | JD | ความพร้อม — หัวหน้าอาจเห็นเมนูทีม ซึ่งอยู่นอกคู่มือพนักงานทั่วไป',
                    'Bottom bar: Dashboard | Matrix | IDP | JD | Readiness. Supervisors may see Team — that is outside this employee guide.',
                )),
                _ul(
                    _tx('อัตราบรรลุ (Achievement) และจำนวนข้อที่ผ่าน / ต้องพัฒนา (ช่องว่าง 1 ระดับ) / วิกฤต (ช่องว่าง ≥ 2)',
                        'Achievement rate plus items that pass / need development (gap of 1) / critical (gap ≥ 2)'),
                    _tx('กราฟเรดาร์เทียบระดับที่ตำแหน่งต้องการกับระดับที่ได้ ข้อที่เกินเป้าจะอยู่เหนือเส้นต้องการ',
                        'Radar compares required vs achieved. Items above the required line exceed the target.'),
                    _tx('หน้า Matrix แสดงตารางสมรรถนะรายข้อของรอบนั้น',
                        'Matrix is the per-competency grid for that cycle.'),
                    _tx('พิมพ์สรุปผลของตนเองได้จากเมนูพิมพ์',
                        'You can print your own summary from the print action.'),
                ),
                _tip(_tx('ยังไม่มีข้อมูล', 'No record yet'),
                     _tx('ถ้าขึ้นว่ายังไม่มีข้อมูล Skill Matrix ของคุณ แสดงว่า HR ยังไม่นำเข้ารหัสนี้ — แจ้ง HR ไม่ต้องสร้างคะแนนเอง',
                         'If you see “no Skill Matrix data”, HR has not imported your code yet. Ask HR. Do not invent scores.'),
                     'warn'),
            ]),
            _sec('gap', 'fa-chart-simple', _tx('อ่านช่องว่างทีละข้อ', 'Read one gap at a time'),
                 _tx('เทียบระดับที่ตำแหน่งต้องการ กับระดับที่คุณได้ ในรอบที่ HR นำเข้า', 'Compare the level the role requires with the level you achieved, in the cycle HR imported.'), [
                _table(
                    [_tx('คำบนจอ', 'Label'), _tx('ความหมาย', 'Meaning')],
                    [
                        [_tx('ระดับที่ต้องการ', 'Required level'), _tx('เกณฑ์ของตำแหน่งในรอบนั้น ไม่ใช่คะแนนเต็มที่คุณตั้งเอง', 'The bar for the role in that cycle, not a target you set.')],
                        [_tx('ระดับที่ได้', 'Achieved level'), _tx('ค่าจากไฟล์ที่ HR นำเข้า ผูกกับรหัสพนักงานของคุณ', 'The value from the file HR imported, tied to your employee code.')],
                        [_tx('ผ่าน', 'Pass'), _tx('ระดับที่ได้ถึงหรือเกินระดับที่ต้องการ', 'Achieved meets or exceeds required.')],
                        [_tx('ต้องพัฒนา', 'Needs development'), _tx('ช่องว่าง 1 ระดับ', 'A gap of 1 level.')],
                        [_tx('วิกฤต', 'Critical'), _tx('ช่องว่างตั้งแต่ 2 ระดับขึ้นไป', 'A gap of 2 levels or more.')],
                        [_tx('อัตราบรรลุ', 'Achievement'), _tx('สัดส่วนข้อที่ผ่านในรอบนั้น ใช้เทียบข้ามรอบในประวัติได้', 'The share of items you passed in that cycle. Compare it across cycles in history.')],
                    ],
                ),
                _ul(
                    _tx('หน้า Matrix คือตารางรายข้อของรอบที่เปิดอยู่ แดชบอร์ดคือสรุปและเรดาร์ของรอบเดียวกัน',
                        'Matrix is the item-by-item grid of the open cycle. The dashboard is the summary and radar of that same cycle.'),
                    _tx('มุมมองโฟกัสใน IDP แสดงช่องว่างที่ยังเปิด มุมมองทั้งหมดรวมรายการที่ปิดแล้ว',
                        'IDP Focus shows gaps that are still open. All includes items already closed.'),
                    _tx('หน้าความพร้อมสรุปจากช่องว่างของรอบนั้น เป็นข้อมูลประกอบ ไม่ใช่คำสั่งเลื่อนตำแหน่ง',
                        'Readiness summarises gaps in that cycle. It is information, not a promotion decision.'),
                    _tx('คลัง JD เปิดหน้าที่และ KRA ของตำแหน่งได้ โดยไม่แสดงผลประเมินของคนที่ดำรงตำแหน่ง',
                        'The JD library opens duties and KRAs. It does not show the assessment of the people who hold the role.'),
                    _tx('พิมพ์ได้เฉพาะสรุปของคุณ แก้ตัวเลขในแอปไม่ได้ ถ้าไม่ตรงความจริงให้แจ้ง HR นำเข้าไฟล์ใหม่',
                        'You can print only your summary. You cannot edit the numbers. If they are wrong, ask HR to import a new file.'),
                ),
            ]),
            _sec('idp', 'fa-list-check', _tx('แผนพัฒนา (IDP) และความพร้อม', 'IDP and promotion readiness'),
                 _tx('ดูช่องว่างที่ยังเปิด และหน้าความพร้อมเลื่อนตำแหน่ง', 'Open remaining gaps and the readiness page.'), [
                _fig('idp', _tx('หน้าแผนพัฒนา (IDP) และประวัติข้ามรอบ', 'IDP page and history across cycles')),
                _p(_tx(
                    'สลับมุมมองโฟกัส (ช่องว่างที่ยังเปิด) กับทั้งหมด รวมรายการที่ปิดแล้ว ใช้ประวัติรอบเทียบ Achievement',
                    'Switch Focus (open gaps) and All (including closed). Use cycle history to compare Achievement.',
                )),
                _p(_tx(
                    'หน้าความพร้อมสรุปว่าระบบประเมินความพร้อมเลื่อนตำแหน่งอย่างไร จากช่องว่างวิกฤต/พัฒนา และข้อมูลรอบนั้น — เป็นข้อมูลประกอบ ไม่ใช่คำสั่งเลื่อนตำแหน่ง',
                    'Readiness summarises promotion readiness from critical/development gaps in that cycle. It is information, not a promotion order.',
                )),
            ]),
            _sec('jd', 'fa-file-lines', _tx('คลัง Job Description', 'Job Description library'),
                 _tx('ค้นรหัส ตำแหน่ง หน่วยงาน แล้วเปิดหน้าที่ KRA', 'Search code, position, or unit, then open duties and KRAs.'), [
                _p(_tx(
                    'คลัง JD เป็นเอกสารตำแหน่ง ไม่ใช่ผลประเมินบุคคล เปิดใบ JD แล้วพิมพ์ / PDF / Excel ของใบนั้นได้ ผู้ถือตำแหน่งอาจแสดงเป็นรายชื่อแต่ไม่มีคะแนนคนอื่น',
                    'The JD library is role documentation, not personal scores. Open a JD and print / PDF / Excel it. Holders may be listed without their scores.',
                )),
                _fig('jd', _tx('คลัง JD จัดกลุ่มตามหน่วยงาน — เปิดใบกำหนดหน้าที่ได้', 'JDs grouped by unit — open a role sheet')),
                _faq(
                    (_tx('คะแนนในแอปไม่ตรงที่คุยกับหัวหน้า', 'The score does not match what my supervisor said'),
                     _tx('ระบบไม่ให้พนักงานแก้คะแนน — แจ้ง HR ให้นำเข้าไฟล์ใหม่',
                         'Employees cannot edit scores. Ask HR to import an updated file.')),
                    (_tx('อยากดูผลลูกทีม', 'I want my team’s scores'),
                     _tx('หน้าทีมเปิดเฉพาะหัวหน้าหรือผู้ดูแล Skill — พนักงานทั่วไปใช้ได้แค่ผลของตนเองและคลัง JD',
                         'Team view is for supervisors or Skill admins. Everyone else sees only their results and the JD library.')),
                    (_tx('Skill ปิดปรับปรุง', 'Skill is unavailable'),
                     _tx('ข้อมูลรอบเดิมไม่ถูกลบ กลับมาเมื่อเปิดใช้',
                         'Cycle data stays. Come back when the app is online.')),
                ),
            ]),
        ],
    }


def _ai(name):
    return {
        'minutes': 7,
        'tagline': _tx(
            'ถามสถานะของตนเอง วิธีใช้แอป และเอกสารที่ได้รับอนุญาต — ระบบไม่เปิดข้อมูลคนอื่น',
            'Ask about your own status, how to use an app, and approved documents — never other people’s data',
        ),
        'tips': [
            {'icon': 'fa-user-shield', 'title': _tx('ข้อมูลของฉันเท่านั้น', 'Your data only'),
             'text': _tx('ถามเงินเดือน สุขภาพ รหัสผ่าน หรือข้อมูลพนักงานคนอื่น ระบบจะปฏิเสธ',
                         'Salary, health, passwords, or another employee’s records are refused.')},
            {'icon': 'fa-chart-column', 'title': _tx('ขอกราฟได้', 'Ask for a chart'),
             'text': _tx('พิมพ์ให้ชัดว่าต้องการกราฟจากตัวเลขของตนเอง',
                         'Say clearly that you want a chart from your own numbers.')},
            {'icon': 'fa-comments', 'title': _tx('วิดเจ็ตลอย', 'Floating widget'),
             'text': _tx('ถ้าแอดมินเปิดไว้ จะมีปุ่มผู้ช่วยมุมจอทุกหน้า',
                         'If Admin enabled it, a helper button stays on every page.')},
        ],
        'sections': [
            _sec('chat', 'fa-comments', _tx('ถามอย่างไร', 'How to ask'),
                 _tx(f'เปิด “{name}” เต็มจอ จากเมนูหรือไทล์ Portal', f'Open full-screen “{name}” from the menu or Portal tile.'), [
                _fig('chat', _tx('หน้าต่างแชท — พิมพ์คำถาม ชิปแนะนำ และประวัติบทสนทนา',
                                'Chat — type a question, suggestion chips, and history')),
                _ul(
                    _tx('ชิปแนะนำ เช่น สรุปสถานะทั้งหมด กราฟ Skill โควตาน้ำมัน การจองรถ คอร์สที่ยังไม่จบ',
                        'Suggestion chips such as full status, Skill chart, oil quota, car bookings, unfinished courses'),
                    _tx('ถามเป็นประโยคสมบูรณ์จะได้คำตอบแม่นขึ้น และระบบอ้างอิงเฉพาะข้อมูลของคุณกับเอกสารที่แอดมินปล่อย',
                        'Full sentences work better. Answers use only your records and documents Admin published.'),
                    _tx('คำตอบอาจมีตาราง กราฟ แหล่งที่มา และปุ่มมีประโยชน์ / ยังไม่ตรง',
                        'Answers may include a table, chart, sources, and Helpful / Not helpful.'),
                    _tx('Enter เพื่อส่ง · Shift+Enter ขึ้นบรรทัดใหม่ ประวัติค้างในรายการบทสนทนา แชทใหม่ได้ตลอด',
                        'Enter sends · Shift+Enter new line. History stays in the list. Start a new chat anytime.'),
                    _tx('ถ้าถามถี่เกินไป ระบบให้รอครู่หนึ่ง (จำกัดประมาณ 40 ข้อความ/นาที)',
                        'If you send too quickly you must wait (about 40 messages per minute).'),
                ),
                _fig('widget', _tx('ปุ่มผู้ช่วย AI มุมจอ — เปิดแชทได้จากทุกแอป', 'Floating AI button — open chat from any app')),
                _p(_tx(
                    'วิดเจ็ตลอยใช้ถามสั้นๆ ได้จากทุกหน้าเมื่อแอดมินเปิด — คำถามยาวหรือขอลบประวัติให้เปิดหน้าเต็มจอ',
                    'The widget is for short questions on any page when enabled. Use the full page to export or delete history.',
                )),
            ]),
            _sec('apps', 'fa-th-large', _tx('ถามให้ครอบคลุมทุกแอป', 'Ask across every app'),
                 _tx('ระบุชื่อแอปและว่าต้องการวิธีใช้หรือตัวเลขของตนเอง', 'Name the app, and say whether you want steps or your own numbers.'), [
                _table(
                    [_tx('อยากรู้', 'You want'), _tx('ตัวอย่างคำถาม', 'Example')],
                    [
                        [_tx('วิธีทำในแอปใดแอปหนึ่ง', 'How to do something in one app'),
                         _tx('“จองรถบริษัทยังไง” “ส่งไอเดีย Kaizen อย่างไร” “เบิกชุดยูนิฟอร์มยังไง”',
                             '“How do I book a company car?” “How do I submit a Kaizen idea?” “How do I request a uniform?”')],
                        [_tx('ตัวเลขของตนเอง', 'Your own numbers'),
                         _tx('“โควตาน้ำมันพืชของฉันเหลือไหม” “คอร์สที่ฉันยังไม่จบ” “สถานะคำสั่งซื้อน้ำมันของฉัน”',
                             '“Do I still have a cooking-oil claim?” “Courses I have not finished” “Status of my oil order”')],
                        [_tx('ภาพรวมทุกแอป', 'Every app at once'),
                         _tx('“ระบบนี้มีแอปอะไรบ้าง” หรือ “สรุปสถานะของฉันทั้งหมด”',
                             '“What apps are in this system?” or “Summarise all of my status”')],
                        [_tx('น้ำขึ้นน้ำลงและฝน', 'Tide and rain'),
                         _tx('“น้ำขึ้นน้ำลงใช้ยังไง” “อ่านคาดการณ์ฝนอย่างไร”',
                             '“How do I use the tide app?” “How do I read the rain outlook?”')],
                        [_tx('Skill และ JD', 'Skill and JD'),
                         _tx('“ผล Skill Matrix ของฉันช่องว่างข้อไหน” “JD ของแผนกฉันมีตำแหน่งอะไร”',
                             '“Which Skill Matrix gaps do I have?” “Which roles are in my department’s JD library?”')],
                    ],
                ),
                _ul(
                    _tx('คำถามวิธีใช้จะได้ขั้นตอนจากคู่มือของแอปนั้น ไม่ใช่สรุปสั้นของทุกแอปปนกัน',
                        'A how-to question gets the steps from that app’s manual, not a short blur of every app.'),
                    _tx('คำถามสถานะใช้ตัวเลขในบัญชีคุณ เช่น โควตาที่เหลือ การจอง คำสั่งซื้อ หรือผลเรียน',
                        'A status question uses figures on your account, such as remaining quota, bookings, orders, or course progress.'),
                    _tx('ถามสองแอปในประโยคเดียวได้ เช่น จองรถกับเบิกน้ำมัน แต่จะได้คำตอบทีละเรื่องตามที่ถาม',
                        'You can name two apps in one sentence, such as booking a car and claiming oil. The answer stays on what you asked.'),
                    _tx('กดยังไม่ตรง แล้วถามใหม่โดยใส่ชื่อแอปหรือเลขรายการ เช่น รหัส Kaizen หรือเลขจอง',
                        'Tap Not helpful, then ask again with the app name or a record id, such as a Kaizen code or a booking number.'),
                ),
            ]),
            _sec('pdpa', 'fa-shield-halved', _tx('ความเป็นส่วนตัวและการลบข้อมูล', 'Privacy and deleting your data'),
                 _tx('ประวัติแชทเป็นของคุณ ส่งออกหรือลบได้จากหน้าเต็มจอ', 'Chat history is yours. Export or delete it on the full page.'), [
                _tip(_tx('PDPA', 'PDPA'),
                     _tx('ห้ามถามเงินเดือน สุขภาพ รหัสผ่าน หรือข้อมูลพนักงานคนอื่น — ระบบจะปฏิเสธและแนะให้ติดต่อ HR ไม่เปิดเผยข้อมูลผู้อื่นแม้คุณพิมพ์รหัสพนักงานของเขา',
                         'Do not ask for salary, health, passwords, or another employee’s data — the assistant refuses and points you to HR. Another person’s employee ID still will not unlock their records.'),
                     'warn'),
                _ul(
                    _tx('ส่งออก — ดาวน์โหลดประวัติของคุณเป็น JSON', 'Export — download your history as JSON'),
                    _tx('ลบทั้งหมด — ลบประวัติแชทของคุณทั้งก้อน ย้อนกลับไม่ได้', 'Delete all — permanently wipes your chat history'),
                    _tx('ลบรายบทสนทนา — ลบห้องเดียวจากรายการด้านซ้าย', 'Delete one chat — remove a single thread from the list'),
                ),
                _faq(
                    (_tx('AI ยังไม่เปิดใช้งาน', 'AI is not enabled'),
                     _tx('แอดมินปิดบริการหรือเปิดเฉพาะผู้ดูแล — ใช้คู่มือแอปแทนระหว่างนี้',
                         'Admin disabled it or limited it to admins. Use the app manuals in the meantime.')),
                    (_tx('เซสชันหมดอายุ', 'Session expired'),
                     _tx('รีเฟรชหน้าแล้วพิมพ์คำถามซ้ำ', 'Refresh the page and send the question again.')),
                    (_tx('คำตอบไม่ตรง', 'The answer is wrong'),
                     _tx('กดยังไม่ตรง แล้วถามใหม่ให้ระบุแอปหรือรหัสรายการ เช่น เลขจองรถ',
                         'Tap Not helpful, then ask again with the app name or a record id such as a booking number.')),
                ),
            ]),
        ],
    }


_BUILDERS = {
    'oil': _oil,
    'tide': _tide,
    'kaizen': _kaizen,
    'oil_sales': _oil_sales,
    'uniform': _uniform,
    'car': _car,
    'lms': _lms,
    'skill': _skill,
    'ai': _ai,
}


def get_help_app_ids():
    return [app_id for app_id in PORTAL_APP_ORDER if app_id in _BUILDERS]


def get_help_manual(app_id, brand=None):
    if app_id not in _BUILDERS:
        return None
    if brand is None:
        try:
            brand = get_portal_app_branding(app_id)
        except Exception:
            cfg = PORTAL_APP_REGISTRY.get(app_id) or {}
            brand = {
                'name': cfg.get('default_name') or app_id,
                'icon': cfg.get('icon') or 'fas fa-book',
                'color': cfg.get('color') or '#4361ee',
                'portal_desc': cfg.get('default_desc') or '',
            }
    name = brand.get('name') or brand.get('admin_label') or app_id
    body = _BUILDERS[app_id](name)
    return {
        'id': app_id,
        'name': name,
        'icon': brand.get('icon') or 'fas fa-book',
        'color': brand.get('color') or '#4361ee',
        'desc': brand.get('portal_desc') or brand.get('desc') or '',
        'version': MANUAL_VERSION,
        **body,
    }


def get_all_help_manuals():
    try:
        brands = get_all_portal_branding()
    except Exception:
        brands = {}
    return [get_help_manual(app_id, brand=brands.get(app_id)) for app_id in get_help_app_ids()]


def get_help_nav_items():
    items = []
    for manual in get_all_help_manuals():
        items.append({
            'id': manual['id'],
            'name': manual['name'],
            'icon': manual['icon'],
            'color': manual['color'],
            'minutes': manual.get('minutes') or 3,
        })
    return items
