from app import create_app, db
from sqlalchemy import text

app = create_app()

def migrate():
    with app.app_context():
        # 1. Add email column
        try:
            with db.engine.connect() as conn:
                conn.execute(text("ALTER TABLE users ADD COLUMN email VARCHAR(120) UNIQUE;"))
                print("Added 'email' column successfully.")
        except Exception as e:
            print(f"Skipping 'email' column (might already exist or error): {e}")

        # 2. Add ad_oid column
        try:
            with db.engine.connect() as conn:
                conn.execute(text("ALTER TABLE users ADD COLUMN ad_oid VARCHAR(64) UNIQUE;"))
                print("Added 'ad_oid' column successfully.")
        except Exception as e:
            print(f"Skipping 'ad_oid' column (might already exist or error): {e}")

if __name__ == "__main__":
    migrate()
