import sqlite3
import random
import string

def generate_old_booking_id(date_str):
    chars = string.ascii_uppercase + string.digits
    random_str = ''.join(random.choice(chars) for _ in range(4))
    return f"CB-{date_str}-{random_str}"

try:
    conn = sqlite3.connect('instance/oil3_carbooking.db')
    cursor = conn.cursor()
    
    # 1. Add column
    try:
        cursor.execute('ALTER TABLE car_bookings ADD COLUMN booking_id VARCHAR(30) UNIQUE')
        print("Column booking_id added successfully.")
    except sqlite3.OperationalError as e:
        print("Error or maybe column already exists:", e)

    # 2. Backfill existing rows
    cursor.execute('SELECT id, created_at FROM car_bookings WHERE booking_id IS NULL')
    rows = cursor.fetchall()

    for row in rows:
        b_id, created_at = row
        # Parse created_at "2024-03-05 10:00:00.0000" to "240305"
        date_str = created_at[:10].replace('-', '')[2:]
        if not date_str:
            date_str = '000000'
        new_booking_id = generate_old_booking_id(date_str)
        cursor.execute('UPDATE car_bookings SET booking_id = ? WHERE id = ?', (new_booking_id, b_id))

    conn.commit()
    print(f"Backfilled {len(rows)} records.")
    
except Exception as e:
    print(f"An error occurred: {e}")
finally:
    if 'conn' in locals() and conn:
        conn.close()
