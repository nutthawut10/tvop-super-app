import os
from sqlalchemy import create_engine, text
from dotenv import load_dotenv

load_dotenv('.env')

db_uri = os.environ.get('SQLALCHEMY_DATABASE_URI')
if not db_uri:
    print("No DB URI found.")
    exit(1)

engine = create_engine(db_uri)

with engine.begin() as conn: # using begin for automatic commit
    # 1. Add columns
    try:
        conn.execute(text("ALTER TABLE users ADD COLUMN can_manage_oil BOOLEAN DEFAULT FALSE;"))
        print("Added can_manage_oil column.")
    except Exception as e:
        print(f"can_manage_oil column might already exist: {e}")

    try:
        conn.execute(text("ALTER TABLE users ADD COLUMN can_manage_car BOOLEAN DEFAULT FALSE;"))
        print("Added can_manage_car column.")
    except Exception as e:
        print(f"can_manage_car column might already exist: {e}")

    # 2. Update users
    try:
        conn.execute(text("UPDATE users SET role = 'superadmin' WHERE employee_id IN ('0949', 'admin', 'administrator');"))
        print("Updated 0949 and admin roles to superadmin.")
    except Exception as e:
        print(f"Error updating roles: {e}")

print("Migration completed.")
