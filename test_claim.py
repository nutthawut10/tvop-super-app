import unittest
from app import create_app, db, bcrypt
from app.models import User, OilPeriod, TransactionLog
from app.utils import generate_qr_token
from datetime import datetime, timedelta
from config import Config

class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    WTF_CSRF_ENABLED = False

class TestFuelSystem(unittest.TestCase):
    def setUp(self):
        self.app = create_app(TestConfig)
        self.client = self.app.test_client()
        
        with self.app.app_context():
            db.create_all()
            # Create Admin
            hashed = bcrypt.generate_password_hash('admin').decode('utf-8')
            admin = User(employee_id='admin', name='Admin', password_hash=hashed, role='admin')
            # Create User
            hashed_user = bcrypt.generate_password_hash('user').decode('utf-8')
            user = User(employee_id='EMP001', name='Test User', password_hash=hashed_user, role='user')
            
            db.session.add(admin)
            db.session.add(user)
            db.session.commit()

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()

    def login(self, username, password):
        return self.client.post('/login', data=dict(
            employee_id=username,
            password=password
        ), follow_redirects=True)

    def test_full_claim_flow(self):
        # 1. Admin Login
        print("\n[Step 1] Admin Logging in...")
        resp = self.login('admin', 'admin')
        self.assertIn(b'Admin Dashboard', resp.data)

        # 2. Create Period
        print("[Step 2] Creating Active Period...")
        start = datetime.now().strftime('%Y-%m-%d')
        end = (datetime.now() + timedelta(days=5)).strftime('%Y-%m-%d')
        resp = self.client.post('/admin/create_period', data=dict(
            title='Test Period',
            start_date=start,
            end_date=end
        ), follow_redirects=True)
        self.assertIn(b'New Period Created', resp.data)
        
        # 3. Generate QR Token (Using util directly as it is an internal util)
        print("[Step 3] Generating QR Token for 'Canteen A'...")
        with self.app.app_context():
            token = generate_qr_token('Canteen A')
            
        # 4. User Login
        print("[Step 4] User Logging in...")
        self.client.get('/logout', follow_redirects=True)
        resp = self.login('EMP001', 'user')
        self.assertIn(b'My Dashboard', resp.data)
        self.assertIn(b'Eligible to Claim', resp.data) # Should be Eligible now

        # 5. Build Claim Request
        print("[Step 5] User Scanning QR (Claiming)...")
        resp = self.client.post('/api/claim', json={'token': token}, follow_redirects=True)
        self.assertIn(b'Claim Successful', resp.data)
        
        # 6. Verify Dashboard Update
        print("[Step 6] Verifying User Dashboard Status...")
        resp = self.client.get('/dashboard')
        self.assertIn(b'3 / 3', resp.data) # Claimed = 3 bottles used
        
        # Check quota again (Expect Fail)
        print("[Step 7] User Trying to Claim Again (Should Fail)...")
        resp = self.client.post('/api/claim', json={'token': token}, follow_redirects=True)
        self.assertIn(b'Already claimed', resp.data)
        
        print("\nSUCCESS: All steps passed!")

if __name__ == '__main__':
    unittest.main()
