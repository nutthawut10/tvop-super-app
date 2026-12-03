from app import create_app, db
from app.models import SpecialExemption, User

app = create_app()

with app.app_context():
    print("Checking SpecialExemption integrity...")
    exemptions = SpecialExemption.query.all()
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
            print(f"  Approver: {approver.name}")
            
        # Try accessing relationship property directly
        try:
            u_name = ex.user.name
        except AttributeError:
             print("  [CRITICAL] ex.user is None or invalid")
             
        try:
            a_name = ex.approver.name
        except AttributeError:
             print("  [CRITICAL] ex.approver is None or invalid")
             
    print("Check complete.")
