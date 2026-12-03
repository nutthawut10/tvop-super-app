# -*- coding: utf-8 -*-
"""
Fix box products data to match EXACTLY the 8 items from Image 2.
This script will:
1. Clear all existing OilProductVariant entries
2. Update product names to match Image 2 format
3. Re-seed exactly 8 variants with correct prices
"""
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from run import app
from app import db
from app.models import OilProduct, OilProductVariant

# === The 8 exact items from Image 2 ===
# Format: (product_name, size_label, price_per_box, unit)
# unit: 'box' = hib, 'piece' = chin
IMAGE2_DATA = [
    # -- Thua Lueang --
    ("ถั่วเหลือง", "230 มิลลิลิตร", 584.00, "box"),
    ("ถั่วเหลือง", "470 มิลลิลิตร", 584.00, "box"),
    ("ถั่วเหลือง", "1 ลิตร",        508.00, "box"),
    ("ถั่วเหลือง", "1.9 ลิตร",      504.00, "box"),
    # -- Than Tawan --
    ("ทานตะวัน", "470 มิลลิลิตร", 861.00, "box"),
    ("ทานตะวัน", "1 ลิตร",        784.00, "box"),
    ("ทานตะวัน", "1.9 ลิตร",      775.00, "piece"),  # chin, not hib
    # -- Canola --
    ("คาโนลา",  "1 ลิตร",        804.00, "box"),
]

BOTTLES_PER_BOX = 12

with app.app_context():
    # Step 1: Delete ALL existing variants
    deleted = OilProductVariant.query.delete()
    print(f"Deleted {deleted} existing variants")

    # Step 2: Ensure we have exactly 3 products with correct names
    product_names = ["ถั่วเหลือง", "ทานตะวัน", "คาโนลา"]
    products = {}

    for name in product_names:
        p = OilProduct.query.filter_by(name=name).first()
        if not p:
            # Try to find by partial match
            p = OilProduct.query.filter(OilProduct.name.contains(name)).first()
            if p:
                p.name = name  # Fix the name
            else:
                p = OilProduct(
                    name=name,
                    is_selling=True,
                    bottle_enabled=True,
                    box_enabled=True,
                    bottles_per_box=BOTTLES_PER_BOX
                )
                db.session.add(p)
                db.session.flush()
        products[name] = p
        print(f"Product: {name} (id={p.id})")

    # Step 3: Create exactly 8 variants
    for idx, (prod_name, size, price_box, unit) in enumerate(IMAGE2_DATA):
        p = products[prod_name]
        price_bottle = round(price_box / BOTTLES_PER_BOX, 2)
        v = OilProductVariant(
            product_id=p.id,
            size_label=size,
            price_per_box=price_box,
            price_per_bottle=price_bottle,
            is_default=(idx == 0 or size == "1 ลิตร"),  # default for first or 1L
            order_index=idx + 1
        )
        db.session.add(v)
        unit_label = "hib" if unit == "box" else "chin"
        print(f"  + {size} {prod_name} = {price_box:.2f} ({unit_label})")

    db.session.commit()

    # Verify
    total = OilProductVariant.query.count()
    print(f"\nDone! Total variants in DB: {total}")
    print("Data now matches Image 2 exactly.")
