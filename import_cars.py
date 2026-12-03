import os
from dotenv import load_dotenv
load_dotenv()

from app import create_app, db
from app.models import Car

app = create_app()

car_data = [
    {"brand": "Toyota Revo สูง", "registration": "7กณ 2746"},
    {"brand": "Toyota Revo เตี้ย", "registration": "9กณ 8131"},
    {"brand": "Toyota Commuter", "registration": "นง 2026 สป."},
    {"brand": "Toyota Altis", "registration": "9ก4410"},
    {"brand": "Toyota Cross", "registration": "1ขว5606"},
    {"brand": "Isuzu MuX", "registration": "3ขผ 6938"},
    {"brand": "EV-MG4", "registration": "5ขฆ1904"},
    {"brand": "EV-BYD ATTO 3 สีเทา", "registration": "5ขฆ417"},
    {"brand": "Toyota Majesty", "registration": "1นช1579"},
    {"brand": "Toyota Commuter", "registration": "1นช934"},
]

with app.app_context():
    print("Starting car data import...")
    added_count = 0
    skipped_count = 0
    
    for data in car_data:
        # Check if car already exists by registration
        existing_car = Car.query.filter_by(registration=data["registration"]).first()
        if not existing_car:
            new_car = Car(
                brand=data["brand"],
                registration=data["registration"],
                is_active=True
            )
            db.session.add(new_car)
            print(f"Adding: {data['brand']} ({data['registration']})")
            added_count += 1
        else:
            print(f"Skipping (exists): {data['brand']} ({data['registration']})")
            skipped_count += 1
            
    db.session.commit()
    print(f"\nImport complete: {added_count} added, {skipped_count} skipped.")
