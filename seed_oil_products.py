"""
Seed Oil Products & Variants
สร้างข้อมูลสินค้าน้ำมัน 3 ชนิด + variants ตามตาราง (Image 1)
"""
from dotenv import load_dotenv
load_dotenv()

from app import create_app, db
from app.models import OilProduct, OilProductVariant

app = create_app()

# ข้อมูลสินค้าจาก Image 1
# แต่ละ variant: (size_label, price_per_box, bottles_per_box)
PRODUCTS = [
    {
        'name': 'ถั่วเหลือง',
        'description': 'น้ำมันถั่วเหลือง คุณภาพดี',
        'bottles_per_box': 12,
        'variants': [
            {'size': '230 มล.', 'price_per_box': 584.00, 'unit': 'หีบ'},
            {'size': '470 มล.', 'price_per_box': 584.00, 'unit': 'หีบ'},
            {'size': '1 ลิตร',  'price_per_box': 508.00, 'unit': 'หีบ', 'is_default': True},
            {'size': '1.9 ลิตร','price_per_box': 504.00, 'unit': 'หีบ'},
        ]
    },
    {
        'name': 'ทานตะวัน',
        'description': 'น้ำมันทานตะวัน คุณภาพดี',
        'bottles_per_box': 12,
        'variants': [
            {'size': '470 มล.', 'price_per_box': 861.00, 'unit': 'หีบ'},
            {'size': '1 ลิตร',  'price_per_box': 784.00, 'unit': 'หีบ', 'is_default': True},
            {'size': '1.9 ลิตร','price_per_box': 775.00, 'unit': 'ชิ้น'},
        ]
    },
    {
        'name': 'คาโนลา',
        'description': 'น้ำมันคาโนลา คุณภาพดี',
        'bottles_per_box': 12,
        'variants': [
            {'size': '1 ลิตร', 'price_per_box': 804.00, 'unit': 'หีบ', 'is_default': True},
        ]
    },
]


def seed():
    with app.app_context():
        created_products = 0
        created_variants = 0

        for idx, pdata in enumerate(PRODUCTS):
            # Check if product already exists
            existing = OilProduct.query.filter_by(name=pdata['name']).first()
            if existing:
                print(f"  [SKIP] Product '{pdata['name']}' exists (id={existing.id})")
                product = existing
            else:
                product = OilProduct(
                    name=pdata['name'],
                    description=pdata['description'],
                    price_per_bottle=0,
                    price_per_box=0,
                    bottles_per_box=pdata['bottles_per_box'],
                    is_active=True,
                    bottle_enabled=True,
                    box_enabled=True,
                    auto_lock_qty=True,
                    is_selling=True,
                    bottle_size='1 ลิตร',
                    order_index=idx
                )
                db.session.add(product)
                db.session.flush()
                created_products += 1
                print(f"  [OK] Created product '{pdata['name']}' (id={product.id})")

            # Create variants
            for vidx, vdata in enumerate(pdata['variants']):
                existing_var = OilProductVariant.query.filter_by(
                    product_id=product.id,
                    size_label=vdata['size']
                ).first()
                if existing_var:
                    print(f"      [SKIP] Variant '{vdata['size']}' exists")
                    continue

                bpb = pdata['bottles_per_box']
                price_per_bottle = round(vdata['price_per_box'] / bpb, 2) if bpb > 0 else 0

                variant = OilProductVariant(
                    product_id=product.id,
                    size_label=vdata['size'],
                    price_per_bottle=price_per_bottle,
                    price_per_box=vdata['price_per_box'],
                    is_default=vdata.get('is_default', False),
                    order_index=vidx
                )
                db.session.add(variant)
                created_variants += 1
                print(f"      [OK] Variant '{vdata['size']}' - {vdata['price_per_box']:.0f}/box ({price_per_bottle:.2f}/bottle)")

        db.session.commit()
        print(f"\nSeed complete! Created {created_products} products, {created_variants} variants")


if __name__ == '__main__':
    print("Seeding Oil Products...")
    seed()
