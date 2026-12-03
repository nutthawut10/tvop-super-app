from app import create_app, db
from app.models import SpecialExemption, User, OilPeriod
import os

app = create_app()

with app.app_context():
    print(f"DB URI: {app.config['SQLALCHEMY_DATABASE_URI']}")
    print(f"CWD: {os.getcwd()}")
    
    user_count = User.query.count()
    print(f"User count: {user_count}")
    
    if user_count == 0:
        print("WARNING: No users found. Likely connected to empty/wrong DB.")
    
    print("Checking SpecialExemption integrity...")
    exemptions = SpecialExemption.query.all()
    print(f"Exemption count: {len(exemptions)}")
    
    for ex in exemptions:
        print(f"Checking Exemption ID {ex.id}...")
        
        # Check User
        user = User.query.get(ex.user_id)
        if not user:
            print(f"  [ERROR] Orphaned User ID: {ex.user_id}")
        else:
            print(f"  User: {user.name}")
            
        # Check Approver
        approver = User.query.get(ex.approved_by)
        if not approver:
            print(f"  [ERROR] Orphaned Approver ID: {ex.approved_by}")
        else:
            try:
                print(f"  Approver: {approver.name}")
            except Exception as e:
                print(f"  [ERROR] Approver object exists but name access failed: {e}")

        # Try accessing relationship property directly
        try:
            u_name = ex.user.name
        except AttributeError:
             print("  [CRITICAL] ex.user.name failed")
        except Exception as e:
             print(f"  [CRITICAL] ex.user access error: {e}")
             
        try:
            a_name = ex.approver.name
        except AttributeError:
             print("  [CRITICAL] ex.approver.name failed")
        except Exception as e:
             print(f"  [CRITICAL] ex.approver access error: {e}")
             
    print("Check complete.")
