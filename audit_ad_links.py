"""
audit_ad_links.py — ตรวจสอบและแก้ไข ad_oid ที่ถูก link ผิดในฐานข้อมูล

วิธีใช้:
  1. ตรวจสอบเฉย ๆ (ไม่แก้ไข):  python audit_ad_links.py
  2. แก้ไขอัตโนมัติ (unlink):      python audit_ad_links.py --fix

สิ่งที่ script นี้ทำ:
  - ดึง user ทั้งหมดที่มี ad_oid
  - ใช้ MS Graph API (Client Credentials) เพื่อตรวจสอบว่า ad_oid → employeeId ตรงกับ employee_id ในระบบหรือไม่
  - ถ้าไม่ตรง → แสดง warning (mode ปกติ) หรือ unlink ad_oid (mode --fix)
"""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app import create_app, db
from app.models import User

def main():
    fix_mode = '--fix' in sys.argv
    
    app = create_app()
    with app.app_context():
        # Build MSAL app for client credentials
        import msal
        msal_app = msal.ConfidentialClientApplication(
            app.config['MS_CLIENT_ID'],
            authority=app.config['MS_AUTHORITY'],
            client_credential=app.config['MS_CLIENT_SECRET']
        )
        
        # Get app-only token
        result = msal_app.acquire_token_for_client(
            scopes=["https://graph.microsoft.com/.default"]
        )
        
        if "access_token" not in result:
            print(f"❌ Failed to get app token: {result.get('error_description', 'unknown')}")
            return
        
        token = result["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        
        # Find all users with ad_oid
        users_with_ad = User.query.filter(User.ad_oid.isnot(None)).all()
        print(f"\n🔍 ตรวจสอบ {len(users_with_ad)} users ที่มี ad_oid\n")
        print(f"{'Employee ID':>12} | {'DB Name':30s} | {'AD Name':30s} | {'AD EmpID':>10} | {'Status'}")
        print("-" * 120)
        
        import requests
        
        mismatches = []
        errors = []
        ok_count = 0
        
        for user in users_with_ad:
            try:
                graph_url = f"https://graph.microsoft.com/v1.0/users/{user.ad_oid}?$select=displayName,employeeId"
                resp = requests.get(graph_url, headers=headers, timeout=10)
                
                if resp.status_code == 404:
                    print(f"{user.employee_id:>12} | {user.name:30s} | {'(AD user not found)':30s} | {'???':>10} | ⚠️  AD OID NOT FOUND")
                    errors.append(user)
                    continue
                    
                if resp.status_code != 200:
                    print(f"{user.employee_id:>12} | {user.name:30s} | {'(API error)':30s} | {'???':>10} | ❌ HTTP {resp.status_code}")
                    errors.append(user)
                    continue
                
                data = resp.json()
                ad_name = data.get('displayName', '???')
                ad_emp_id = data.get('employeeId', '???')
                
                if ad_emp_id and str(ad_emp_id) != str(user.employee_id):
                    status = "🚨 MISMATCH!"
                    mismatches.append({
                        'user': user,
                        'ad_name': ad_name,
                        'ad_emp_id': ad_emp_id
                    })
                else:
                    status = "✅ OK"
                    ok_count += 1
                
                print(f"{user.employee_id:>12} | {user.name:30s} | {ad_name:30s} | {str(ad_emp_id):>10} | {status}")
                
            except Exception as e:
                print(f"{user.employee_id:>12} | {user.name:30s} | {'(error)':30s} | {'???':>10} | ❌ {e}")
                errors.append(user)
        
        # Summary
        print(f"\n{'='*120}")
        print(f"📊 Summary:")
        print(f"   ✅ ถูกต้อง: {ok_count}")
        print(f"   🚨 ผิดพลาด (mismatch): {len(mismatches)}")
        print(f"   ❌ ตรวจไม่ได้: {len(errors)}")
        
        if mismatches:
            print(f"\n🚨 รายละเอียด Mismatch:")
            for m in mismatches:
                u = m['user']
                print(f"   - User {u.employee_id} ({u.name})")
                print(f"     → ad_oid ชี้ไปที่ AD employee: {m['ad_emp_id']} ({m['ad_name']})")
                
            if fix_mode:
                print(f"\n🔧 กำลัง unlink ad_oid ที่ผิด...")
                for m in mismatches:
                    u = m['user']
                    print(f"   Unlinking ad_oid for user {u.employee_id}...")
                    u.ad_oid = None
                db.session.commit()
                print(f"   ✅ แก้ไขเรียบร้อย {len(mismatches)} records")
            else:
                print(f"\n💡 ถ้าต้องการแก้ไขอัตโนมัติ ใช้: python audit_ad_links.py --fix")
        else:
            print(f"\n✅ ไม่พบปัญหา ad_oid link ผิด!")


if __name__ == '__main__':
    main()
"""
Description: Script to audit and fix mislinked ad_oid entries in the database
""" 
