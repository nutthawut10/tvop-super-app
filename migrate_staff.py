from dotenv import load_dotenv
load_dotenv()

from app import create_app, db
from sqlalchemy import text, inspect

app = create_app()
with app.app_context():
    print(f"DB: {app.config['SQLALCHEMY_DATABASE_URI'][:50]}")
    
    inspector = inspect(db.engine)
    cols = [c['name'] for c in inspector.get_columns('oil_sales_orders')]
    
    if 'received_confirmed_by_staff' not in cols:
        print("Adding column received_confirmed_by_staff...")
        db.session.execute(text("ALTER TABLE oil_sales_orders ADD COLUMN received_confirmed_by_staff VARCHAR(100) NULL"))
        db.session.commit()
        print("Column added!")
    else:
        print("Column already exists.")
    
    tables = inspector.get_table_names()
    if 'oil_sales_staff_scanners' not in tables:
        print("Creating oil_sales_staff_scanners table...")
        db.create_all()
        print("Table created!")
    else:
        print("Staff scanners table exists.")
    
    print("Done!")
