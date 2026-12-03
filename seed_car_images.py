"""
One-time script to seed existing cars with generated images.
Run from the project root: python seed_car_images.py
"""
from dotenv import load_dotenv
load_dotenv()

import os
import sys

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app import create_app, db
from app.models import Car

app = create_app()

# Mapping: brand substring -> image filename
BRAND_IMAGE_MAP = {
    'revo': 'toyota_revo.png',
    'commuter': 'toyota_commuter.png',
    'altis': 'toyota_altis.png',
    'cross': 'toyota_cross.png',
    'mux': 'isuzu_mux.png', 
    'mu-x': 'isuzu_mux.png',
    'mg4': 'mg4_ev.png',
    'ev-mg': 'mg4_ev.png',
    'byd': 'byd_atto3.png',
    'atto': 'byd_atto3.png',
    'majesty': 'toyota_majesty.png',
}

with app.app_context():
    cars = Car.query.all()
    updated = 0
    for car in cars:
        if car.image_path:
            print(f"  SKIP ID {car.id} — already has image")
            continue
        
        brand_lower = (car.brand or '').lower()
        matched_image = None
        for keyword, image_file in BRAND_IMAGE_MAP.items():
            if keyword in brand_lower:
                matched_image = image_file
                break
        
        if matched_image:
            rel_path = f"uploads/cars/{matched_image}"
            full_path = os.path.join(app.static_folder, rel_path)
            if os.path.exists(full_path):
                car.image_path = rel_path
                updated += 1
                print(f"  SET  ID {car.id} -> {rel_path}")
            else:
                print(f"  MISS ID {car.id} — file not found")
        else:
            print(f"  NONE ID {car.id} — no match")
    
    if updated > 0:
        db.session.commit()
        print(f"\nDone! Updated {updated} cars with images.")
    else:
        print("\nNo cars needed updating.")
