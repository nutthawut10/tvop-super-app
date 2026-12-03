import sqlite3
import os

# Path to the database
DB_PATH = os.path.join("instance", "site.db")

def run_migration():
    if not os.path.exists(DB_PATH):
        print(f"Database not found at {DB_PATH}")
        return

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # Add columns (Nullable, No Unique Constraint in ADD COLUMN)
    columns = [
        ("email", "TEXT"),
        ("ad_oid", "TEXT")
    ]
    
    for col_name, col_type in columns:
        try:
            cursor.execute(f"ALTER TABLE users ADD COLUMN {col_name} {col_type}")
            print(f"Added column: {col_name}")
        except sqlite3.OperationalError as e:
            if "duplicate column" in str(e).lower():
                print(f"Column already exists: {col_name}")
            else:
                print(f"Error adding column {col_name}: {e}")

    # Add Unique Indexes
    indexes = [
        ("idx_users_email", "users", "email"),
        ("idx_users_ad_oid", "users", "ad_oid")
    ]
    
    for idx_name, table, col in indexes:
        try:
            cursor.execute(f"CREATE UNIQUE INDEX IF NOT EXISTS {idx_name} ON {table}({col})")
            print(f"Created index: {idx_name}")
        except Exception as e:
            print(f"Error creating index {idx_name}: {e}")
            
    conn.commit()
    conn.close()
    print("Migration completed.")

if __name__ == "__main__":
    run_migration()
