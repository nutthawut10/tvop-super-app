"""Seed script: Create company_drivers table and add initial drivers."""
import sys, os
sys.path.insert(0, os.path.dirname(__file__))
from dotenv import load_dotenv
load_dotenv()

from app import create_app, db
from app.models import CompanyDriver

app = create_app()

with app.app_context():
    db.create_all()
    print("[OK] Tables synced (company_drivers created if needed)")

    if CompanyDriver.query.count() == 0:
        drivers = [
            CompanyDriver(name='sombat', phone='0626981551', is_active=True),
            CompanyDriver(name='pornthep', phone='0923891655', is_active=True),
            CompanyDriver(name='panupong', phone='0638890435', is_active=True),
            CompanyDriver(name='natthawut', phone='0617178091', is_active=True),
        ]
        # Use Thai names
        drivers[0].name = '\u0e2a\u0e21\u0e1a\u0e31\u0e15\u0e34 \u0e01\u0e34\u0e08\u0e40\u0e08\u0e23\u0e34\u0e0d\u0e1c\u0e25'
        drivers[1].name = '\u0e1e\u0e23\u0e40\u0e17\u0e1e \u0e2a\u0e23\u0e30\u0e17\u0e2d\u0e07\u0e1e\u0e25\u0e2d\u0e22'
        drivers[2].name = '\u0e20\u0e32\u0e13\u0e38\u0e1e\u0e07\u0e28\u0e4c \u0e23\u0e2d\u0e07\u0e2b\u0e31\u0e2a\u0e2a\u0e38\u0e02'
        drivers[3].name = '\u0e13\u0e31\u0e10\u0e27\u0e38\u0e12\u0e34 \u0e01\u0e35\u0e23\u0e15\u0e34\u0e27\u0e31\u0e12\u0e19\u0e32\u0e01\u0e38\u0e25'
        db.session.add_all(drivers)
        db.session.commit()
        print("[OK] Seeded %d drivers" % len(drivers))
    else:
        print("[OK] Drivers already exist (%d records)" % CompanyDriver.query.count())
