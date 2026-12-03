import os
import random
import string
from dotenv import load_dotenv
load_dotenv()

from app import create_app, db
from app.models import CarBooking

app = create_app()

def generate_old_booking_id(booking):
    # Prefix
    chars = string.ascii_uppercase + string.digits
    random_str = ''.join(random.choice(chars) for _ in range(4))
    date_str = booking.created_at.strftime('%y%m%d')
    return f"CB-{date_str}-{random_str}"

with app.app_context():
    print("Assigning booking_ids to existing bookings...")
    bookings = CarBooking.query.filter(CarBooking.booking_id == None).all()
    count = 0
    for b in bookings:
        b.booking_id = generate_old_booking_id(b)
        count += 1
    
    db.session.commit()
    print(f"Successfully generated booking_ids for {count} bookings.")
