from dotenv import load_dotenv
load_dotenv()

from app import create_app, db, bcrypt
from app.models import User

app = create_app()

with app.app_context():
    print("Creating database tables...")
    db.create_all()
    print("Tables created.")
    
    # Create Admin User if not exists
    if not User.query.filter_by(employee_id='admin').first():
        print("Creating Admin user...")
        hashed_password = bcrypt.generate_password_hash('admin123').decode('utf-8')
        admin = User(employee_id='admin', name='Administrator', password_hash=hashed_password, role='admin', department='IT')
        db.session.add(admin)
        db.session.commit()
        print("Admin user created (User: admin, Pass: admin123)")
    else:
        print("Admin user already exists.")

    # Create Standard User if not exists
    if not User.query.filter_by(employee_id='EMP001').first():
        print("Creating Standard user...")
        hashed_user = bcrypt.generate_password_hash('user123').decode('utf-8')
        user = User(employee_id='EMP001', name='Test Employee', password_hash=hashed_user, role='user', department='Production')
        db.session.add(user)
        db.session.commit()
        print("Standard user created (User: EMP001, Pass: user123)")
    else:
        print("Standard user already exists.")
        
    print("Initialization Complete.")
