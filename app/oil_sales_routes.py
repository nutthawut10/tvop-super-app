from flask import Blueprint, render_template, redirect, url_for, flash, request, jsonify, send_file
from app.i18n import flash_t
from flask_login import current_user, login_required
from flask_wtf.csrf import CSRFError
from app import db
from app.models import (
    User, OilProduct, OilProductVariant, OilSalesPeriod, OilSalesOrder, OilSalesOrderItem,
    OilSalesSetting, OilPickupRound, OilSalesStaffScanner, OilPackage, OilBoxProduct, log_action
)
from datetime import datetime
from calendar import monthrange
import io
import os
import uuid
import openpyxl
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
from werkzeug.utils import secure_filename

oil_sales_bp = Blueprint('oil_sales_bp', __name__)

# Handle CSRF errors gracefully — return JSON instead of HTML
@oil_sales_bp.errorhandler(CSRFError)
def handle_csrf_error(e):
    return jsonify({'success': False, 'message': 'CSRF token หมดอายุ กรุณารีเฟรชหน้าแล้วลองใหม่'}), 400

UPLOAD_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static', 'uploads', 'oil_sales')
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}
MAX_UPLOAD_BYTES = 12 * 1024 * 1024


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def save_upload(file, subfolder=''):
    """Save uploaded file and return relative path from /static/."""
    if not file or not allowed_file(file.filename):
        return None
    file.seek(0, os.SEEK_END)
    size = file.tell()
    file.seek(0)
    if size > MAX_UPLOAD_BYTES:
        return None
    ext = file.filename.rsplit('.', 1)[1].lower()
    unique_name = f"{uuid.uuid4().hex}.{ext}"
    folder = os.path.join(UPLOAD_FOLDER, subfolder) if subfolder else UPLOAD_FOLDER
    os.makedirs(folder, exist_ok=True)
    filepath = os.path.join(folder, unique_name)
    file.save(filepath)
    # Return path relative to /static/
    return f"uploads/oil_sales/{subfolder}/{unique_name}" if subfolder else f"uploads/oil_sales/{unique_name}"


# ============================================================
# Helper Functions
# ============================================================

def get_active_sales_period():
    """Get currently active oil sales period."""
    now = datetime.now()
    return OilSalesPeriod.query.filter(
        OilSalesPeriod.start_date <= now,
        OilSalesPeriod.end_date >= now,
        OilSalesPeriod.is_active == True
    ).first()


def generate_order_no():
    """Generate unique order number like OS-2026030001."""
    now = datetime.now()
    prefix = f"OS-{now.strftime('%Y%m')}"
    last_order = OilSalesOrder.query.filter(
        OilSalesOrder.order_no.like(f"{prefix}%")
    ).order_by(OilSalesOrder.id.desc()).first()
    
    if last_order:
        last_num = int(last_order.order_no.replace(prefix, ''))
        new_num = last_num + 1
    else:
        new_num = 1
    
    return f"{prefix}{new_num:04d}"


# ============================================================
# User Routes
# ============================================================

@oil_sales_bp.route('/oil-sales/')
@login_required
def shop():
    """User-facing oil shop page."""
    period = get_active_sales_period()
    products = OilProduct.query.filter_by(is_active=True).order_by(
        OilProduct.is_selling.desc(), OilProduct.order_index
    ).all()
    
    # Get user's orders
    my_orders = OilSalesOrder.query.filter_by(user_id=current_user.id)\
        .order_by(OilSalesOrder.created_at.desc()).all()
    
    # Purchase mode settings
    bottle_enabled = OilSalesSetting.get_value('oil_bottle_enabled', 'true') == 'true'
    bottle_limit = int(OilSalesSetting.get_value('oil_bottle_limit', '6'))
    # Auto-compute box_enabled from date range
    box_start = OilSalesSetting.get_value('oil_box_start_date', '')
    box_end = OilSalesSetting.get_value('oil_box_end_date', '')
    today_str = datetime.now().strftime('%Y-%m-%d')
    box_enabled = (box_start <= today_str <= box_end) if box_start and box_end else False
    
    # Calculate user's bottle usage this month
    now = datetime.now()
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    bottles_used = db.session.query(
        db.func.coalesce(db.func.sum(OilSalesOrderItem.quantity_bottles), 0)
    ).join(OilSalesOrder).filter(
        OilSalesOrder.user_id == current_user.id,
        OilSalesOrder.status.in_(['pending', 'paid', 'received']),
        OilSalesOrder.created_at >= month_start
    ).scalar()
    bottles_remaining = max(0, bottle_limit - int(bottles_used))
    
    # Calculate user's box usage this month
    box_limit = int(OilSalesSetting.get_value('oil_box_limit', '4'))
    boxes_used = db.session.query(
        db.func.coalesce(db.func.sum(OilSalesOrderItem.quantity_boxes), 0)
    ).join(OilSalesOrder).filter(
        OilSalesOrder.user_id == current_user.id,
        OilSalesOrder.status.in_(['pending', 'paid', 'received']),
        OilSalesOrder.created_at >= month_start
    ).scalar()
    boxes_used = int(boxes_used)
    boxes_remaining = max(0, box_limit - boxes_used)
    
    # Oil packages (fixed 6 types)
    packages = OilPackage.query.filter_by(is_active=True).order_by(OilPackage.order_index).all()
    
    # Sales mode: 'package' or 'product'
    sales_mode = OilSalesSetting.get_value('oil_sales_mode', 'package')
    # Box mode toggle
    box_mode_enabled = OilSalesSetting.get_value('box_mode_enabled', 'off') == 'on'
    
    # Box Products (OilBoxProduct — แยกจาก OilProduct)
    seed_box_products()
    box_products = OilBoxProduct.query.filter_by(is_active=True).order_by(OilBoxProduct.order_index).all()
    
    return render_template('oil_sales_shop.html',
                         period=period,
                         products=products,
                         packages=packages,
                         sales_mode=sales_mode,
                         box_mode_enabled=box_mode_enabled,
                         box_products=box_products,
                         my_orders=my_orders,
                         bottle_enabled=bottle_enabled,
                         box_enabled=box_enabled,
                         bottle_limit=bottle_limit,
                         bottles_used=int(bottles_used),
                         bottles_remaining=bottles_remaining,
                         box_limit=box_limit,
                         boxes_used=boxes_used,
                         boxes_remaining=boxes_remaining)


@oil_sales_bp.route('/oil-sales/api/place-order', methods=['POST'])
@login_required
def place_order():
    """Place a new oil purchase order — one bill per type (package OR box)."""
    import json as _json
    data = request.get_json(silent=True)
    package_id = data.get('package_id')
    box_items = data.get('items', [])
    
    now = datetime.now()
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    period = get_active_sales_period()
    
    # ═══ PATH A: Package order (ขวด) ═══
    if package_id:
        pkg = OilPackage.query.get(package_id)
        if not pkg or not pkg.is_active:
            return jsonify({'success': False, 'message': 'แพ็กเกจไม่ถูกต้องหรือถูกปิดแล้ว'}), 400
        existing_order = OilSalesOrder.query.filter(
            OilSalesOrder.user_id == current_user.id,
            OilSalesOrder.status.in_(['pending', 'paid', 'received']),
            OilSalesOrder.created_at >= month_start,
            OilSalesOrder.package_id.isnot(None)
        ).first()
        if existing_order:
            return jsonify({'success': False,
                'message': 'คุณมีคำสั่งซื้อน้ำมันแพ็กเกจในเดือนนี้แล้ว (จำกัด 1 แพ็กเกจ/เดือน)'}), 400
        try:
            order = OilSalesOrder(
                order_no=generate_order_no(), user_id=current_user.id,
                period_id=period.id if period else None,
                package_id=pkg.id, status='pending', total_amount=pkg.price
            )
            db.session.add(order)
            db.session.flush()
            pkg_items = _json.loads(pkg.items_json)
            total_qty = sum(p.get('qty', 0) for p in pkg_items)
            for pi in pkg_items:
                oil_type = pi.get('oil_type', '')
                qty = pi.get('qty', 0)
                product = OilProduct.query.filter(OilProduct.name.like(f'%{oil_type}%')).first()
                unit_price = pkg.price / total_qty if total_qty > 0 else 0
                db.session.add(OilSalesOrderItem(
                    order_id=order.id, product_id=product.id if product else None,
                    size_label=oil_type, quantity_bottles=qty, quantity_boxes=0,
                    unit_price=unit_price, subtotal=unit_price * qty
                ))
            db.session.commit()
            log_action('oil_sales.order_placed', 'OilSalesOrder', order.id, {
                'order_no': order.order_no, 'order_type': 'package',
                'package': pkg.name, 'total': pkg.price
            })
            return jsonify({'success': True,
                'message': f'สั่งซื้อแพ็กเกจสำเร็จ! เลขที่ {order.order_no}',
                'order': {'id': order.id, 'order_no': order.order_no,
                          'total_amount': order.total_amount, 'status': order.status}
            })
        except Exception as e:
            db.session.rollback()
            return jsonify({'success': False, 'message': f'เกิดข้อผิดพลาด: {str(e)}'}), 500
    
    # ═══ PATH B: Box order (หีบ) ═══
    if not box_items:
        return jsonify({'success': False, 'message': 'กรุณาเลือกแพ็กเกจหรือสินค้าหีบอย่างน้อย 1 รายการ'}), 400
    box_mode = OilSalesSetting.get_value('box_mode_enabled', 'off')
    if box_mode != 'on':
        return jsonify({'success': False, 'message': 'ยังไม่เปิดขายรายหีบในขณะนี้'}), 400
    
    # Check box purchase limit (configurable, default 4 boxes/month)
    box_limit = int(OilSalesSetting.get_value('oil_box_limit', '4'))
    now = datetime.now()
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    boxes_used = db.session.query(
        db.func.coalesce(db.func.sum(OilSalesOrderItem.quantity_boxes), 0)
    ).join(OilSalesOrder).filter(
        OilSalesOrder.user_id == current_user.id,
        OilSalesOrder.status.in_(['pending', 'paid', 'received']),
        OilSalesOrder.created_at >= month_start
    ).scalar()
    boxes_used = int(boxes_used)
    requested_boxes = sum(int(item.get('quantity_boxes', 0)) for item in box_items)
    boxes_remaining = max(0, box_limit - boxes_used)
    if requested_boxes > boxes_remaining:
        if boxes_remaining <= 0:
            return jsonify({'success': False, 'message': f'คุณใช้สิทธิ์ครบ {box_limit} หีบ/เดือนแล้ว ไม่สามารถสั่งซื้อเพิ่มได้'}), 400
        return jsonify({'success': False, 'message': f'สั่งซื้อเกินจำนวนที่กำหนด — เหลืออีก {boxes_remaining} หีบเท่านั้น (จำกัด {box_limit} หีบ/เดือน)'}), 400
    try:
        order = OilSalesOrder(
            order_no=generate_order_no(), user_id=current_user.id,
            period_id=period.id if period else None,
            status='pending', total_amount=0
        )
        db.session.add(order)
        db.session.flush()
        total = 0
        for item_data in box_items:
            bp_id = item_data.get('box_product_id')
            bp = OilBoxProduct.query.get(bp_id) if bp_id else None
            if not bp or not bp.is_active:
                continue
            qty_boxes = int(item_data.get('quantity_boxes', 0))
            if qty_boxes <= 0:
                continue
            subtotal = qty_boxes * bp.price_per_box
            db.session.add(OilSalesOrderItem(
                order_id=order.id, product_id=None,
                variant_id=None,
                size_label=bp.name, quantity_bottles=0, quantity_boxes=qty_boxes,
                unit_price=bp.price_per_box, subtotal=subtotal
            ))
            total += subtotal
        if total <= 0:
            db.session.rollback()
            return jsonify({'success': False, 'message': 'ไม่มีรายการสินค้าที่ถูกต้อง'}), 400
        order.total_amount = total
        db.session.commit()
        log_action('oil_sales.order_placed', 'OilSalesOrder', order.id, {
            'order_no': order.order_no, 'order_type': 'box', 'total': total
        })
        return jsonify({'success': True,
            'message': f'สั่งซื้อน้ำมันหีบสำเร็จ! เลขที่ {order.order_no}',
            'order': {'id': order.id, 'order_no': order.order_no,
                      'total_amount': order.total_amount, 'status': order.status}
        })
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': f'เกิดข้อผิดพลาด: {str(e)}'}), 500


@oil_sales_bp.route('/oil-sales/api/my-orders')
@login_required
def my_orders_api():
    """Get current user's orders as JSON."""
    from datetime import date as date_cls
    orders = OilSalesOrder.query.filter_by(user_id=current_user.id)\
        .order_by(OilSalesOrder.created_at.desc()).all()
    
    # Get active period QR
    period = get_active_sales_period()
    qr_url = None
    if period and period.qr_image_path:
        qr_url = url_for('static', filename=period.qr_image_path)
    
    today = date_cls.today()
    result = []
    for o in orders:
        # Auto-fix: ถ้ามีสลิปแล้วแต่ยังเป็น pending → เปลี่ยนเป็น reviewing
        if o.status == 'pending' and o.slip_image_path:
            o.status = 'reviewing'
            db.session.commit()
        # Auto-clear expired pickup rounds (end date passed) for non-received orders
        if o.pickup_round and o.status not in ('received', 'cancelled'):
            if o.pickup_round.pickup_end_date < today:
                o.pickup_round_id = None
                db.session.commit()

        items = []
        for item in o.items:
            items.append({
                'product_name': item.product.name if item.product else (item.size_label or '-'),
                'size_label': item.size_label or '',
                'quantity_bottles': item.quantity_bottles or 0,
                'quantity_boxes': item.quantity_boxes or 0,
                'subtotal': item.subtotal or 0
            })
        
        # Build pickup round data (only if round is still valid)
        pr_data = None
        if o.pickup_round:
            pr_data = {
                'id': o.pickup_round.id,
                'title': o.pickup_round.title,
                'date': o.pickup_round.pickup_start_date.strftime('%d/%m/%Y') + (' - ' + o.pickup_round.pickup_end_date.strftime('%d/%m/%Y') if o.pickup_round.pickup_end_date != o.pickup_round.pickup_start_date else ''),
                'start_time': o.pickup_round.start_time,
                'end_time': o.pickup_round.end_time,
                'location': o.pickup_round.location or ''
            }

        # Determine QR availability based on pickup round selection & date
        has_token = bool(o.pickup_token and o.status == 'paid')
        pickup_round_required = False   # True = must select a round first
        pickup_round_not_started = False  # True = selected but date not reached
        can_show_qr = False

        if has_token:
            if not o.pickup_round_id:
                # Paid but no pickup round selected
                pickup_round_required = True
            elif o.pickup_round and today < o.pickup_round.pickup_start_date:
                # Round selected but today is before start date
                pickup_round_not_started = True
            else:
                # Round selected and today is within the date range
                can_show_qr = True

        # Determine order type: package vs box vs mixed
        has_pkg = o.package_id is not None
        has_boxes = any((it.quantity_boxes or 0) > 0 for it in o.items)
        if has_pkg and has_boxes:
            order_type = 'mixed'
        elif has_boxes:
            order_type = 'box'
        else:
            order_type = 'package'

        result.append({
            'id': o.id,
            'order_no': o.order_no,
            'user_name': o.user.name if o.user else '',
            'status': o.status,
            'total_amount': o.total_amount,
            'order_type': order_type,
            'package_name': o.package.name if o.package else None,
            'slip_image_url': url_for('static', filename=o.slip_image_path) if o.slip_image_path else None,
            'created_at': o.created_at.strftime('%d/%m/%Y %H:%M'),
            'paid_at': o.paid_at.strftime('%d/%m/%Y %H:%M') if o.paid_at else None,
            'received_at': o.received_at.strftime('%d/%m/%Y %H:%M') if o.received_at else None,
            'has_pickup_qr': can_show_qr,
            'pickup_round_required': pickup_round_required,
            'pickup_round_not_started': pickup_round_not_started,
            'pickup_round': pr_data,
            'items': items
        })
    
    return jsonify({'success': True, 'orders': result, 'qr_url': qr_url})


@oil_sales_bp.route('/oil-sales/api/my-pickup-qr/<int:order_id>')
@login_required
def my_pickup_qr(order_id):
    """Get user's pickup QR data for a paid order."""
    from datetime import date as date_cls
    order = OilSalesOrder.query.get_or_404(order_id)
    if order.user_id != current_user.id:
        return jsonify({'success': False, 'message': 'ไม่มีสิทธิ์'}), 403
    if order.status != 'paid' or not order.pickup_token:
        return jsonify({'success': False, 'message': 'ไม่มี QR รับน้ำมันสำหรับคำสั่งซื้อนี้'}), 400

    # Validate: must have selected a pickup round
    if not order.pickup_round_id:
        return jsonify({'success': False, 'message': 'กรุณาเลือกรอบรับของก่อนแสดง QR Code'}), 400

    # Validate: today must be within the pickup round date range
    today = date_cls.today()
    if order.pickup_round and today < order.pickup_round.pickup_start_date:
        start_str = order.pickup_round.pickup_start_date.strftime('%d/%m/%Y')
        return jsonify({'success': False, 'message': f'ยังไม่ถึงรอบรับของ — เริ่มวันที่ {start_str}'}), 400

    # Build the pickup URL for QR code
    pickup_url = url_for('oil_sales_bp.verify_pickup_token', token=order.pickup_token, _external=True)
    return jsonify({
        'success': True,
        'token': order.pickup_token,
        'pickup_url': pickup_url,
        'expires': order.pickup_token_expires.strftime('%d/%m/%Y %H:%M') if order.pickup_token_expires else None
    })


@oil_sales_bp.route('/oil-sales/api/upload-slip/<int:order_id>', methods=['POST'])
@login_required
def upload_slip(order_id):
    """User uploads payment slip for their order."""
    order = OilSalesOrder.query.get_or_404(order_id)
    
    if order.user_id != current_user.id:
        return jsonify({'success': False, 'message': 'ไม่มีสิทธิ์'}), 403
    
    if order.status not in ('pending', 'reviewing'):
        return jsonify({'success': False, 'message': 'ไม่สามารถอัพโหลดสลิปได้ในสถานะนี้'}), 400
    
    if 'slip' not in request.files:
        return jsonify({'success': False, 'message': 'กรุณาเลือกไฟล์สลิป'}), 400
    
    file = request.files['slip']
    if file.filename == '':
        return jsonify({'success': False, 'message': 'ไม่ได้เลือกไฟล์'}), 400
    
    path = save_upload(file, 'slips')
    if not path:
        return jsonify({'success': False, 'message': 'ไฟล์ไม่ถูกต้อง (รับ png, jpg, jpeg, gif, webp ไม่เกิน 12 MB)'}), 400
    
    order.slip_image_path = path
    order.status = 'reviewing'  # เปลี่ยนสถานะเป็น "รอตรวจสอบ" หลัง upload slip
    db.session.commit()
    
    log_action('oil_sales.slip_uploaded', 'OilSalesOrder', order.id, {
        'order_no': order.order_no
    })
    
    return jsonify({
        'success': True,
        'message': 'อัพโหลดสลิปเรียบร้อย',
        'slip_url': url_for('static', filename=path)
    })


@oil_sales_bp.route('/oil-sales/api/cancel-order/<int:order_id>', methods=['POST'])
@login_required
def cancel_order(order_id):
    """Cancel a pending order."""
    order = OilSalesOrder.query.get_or_404(order_id)
    
    if order.user_id != current_user.id:
        return jsonify({'success': False, 'message': 'ไม่มีสิทธิ์ยกเลิกคำสั่งซื้อนี้'}), 403
    
    if order.status not in ('pending', 'reviewing'):
        return jsonify({'success': False, 'message': 'ไม่สามารถยกเลิกได้ — สถานะคำสั่งซื้อไม่ใช่ "รอชำระ"'}), 400
    
    order.status = 'cancelled'
    order.cancelled_at = datetime.now()
    order.cancel_reason = (request.get_json(silent=True) or {}).get('reason', 'ยกเลิกโดยผู้ใช้')
    db.session.commit()
    
    log_action('oil_sales.order_cancelled', 'OilSalesOrder', order.id, {
        'order_no': order.order_no
    })
    
    return jsonify({'success': True, 'message': 'ยกเลิกคำสั่งซื้อเรียบร้อยแล้ว'})


# ============================================================
# Admin Routes
# ============================================================

@oil_sales_bp.route('/oil-sales/admin')
@login_required
def admin_dashboard():
    """Admin dashboard for oil sales management."""
    if not current_user.has_oil_access:
        flash_t('flash.access_denied', 'danger')
        return redirect(url_for('main.index'))
    
    # Stats
    total_orders = OilSalesOrder.query.count()
    pending_orders = OilSalesOrder.query.filter_by(status='pending').count()
    paid_orders = OilSalesOrder.query.filter_by(status='paid').count()
    reviewing_orders = OilSalesOrder.query.filter_by(status='reviewing').count()
    received_orders = OilSalesOrder.query.filter_by(status='received').count()
    
    total_revenue = db.session.query(db.func.sum(OilSalesOrder.total_amount))\
        .filter(OilSalesOrder.status.in_(['paid', 'received'])).scalar() or 0
    
    # Products
    products = OilProduct.query.filter_by(is_active=True).order_by(OilProduct.order_index).all()
    
    # Box Products (แยกจาก OilProduct)
    seed_box_products()
    box_products = OilBoxProduct.query.filter_by(is_active=True).order_by(OilBoxProduct.order_index).all()
    
    # Periods
    periods = OilSalesPeriod.query.order_by(OilSalesPeriod.start_date.desc()).all()
    active_period = get_active_sales_period()
    
    # Pickup Rounds
    pickup_rounds = OilPickupRound.query.order_by(OilPickupRound.pickup_start_date.desc()).all()
    
    return render_template('oil_sales_admin.html',
                         total_orders=total_orders,
                         pending_orders=pending_orders,
                         paid_orders=paid_orders,
                         reviewing_orders=reviewing_orders,
                         received_orders=received_orders,
                         total_revenue=total_revenue,
                         products=products,
                         periods=periods,
                         active_period=active_period,
                         pickup_rounds=pickup_rounds)


@oil_sales_bp.route('/oil-sales/admin/api/get-modes')
@login_required
def get_purchase_modes():
    """Get current purchase mode settings."""
    if not current_user.has_oil_access:
        return jsonify({'success': False}), 403
    bottle_limit = int(OilSalesSetting.get_value('oil_bottle_limit', '6'))
    box_start = OilSalesSetting.get_value('oil_box_start_date', '')
    box_end = OilSalesSetting.get_value('oil_box_end_date', '')
    # Auto-compute box enabled from date range
    from datetime import date
    today_str = date.today().isoformat()
    box_enabled = bool(box_start and box_end and box_start <= today_str <= box_end)
    return jsonify({
        'success': True,
        'bottle_enabled': True,
        'box_enabled': box_enabled,
        'bottle_limit': bottle_limit,
        'box_limit': int(OilSalesSetting.get_value('oil_box_limit', '4')),
        'box_start_date': box_start,
        'box_end_date': box_end
    })


@oil_sales_bp.route('/oil-sales/admin/api/toggle-mode', methods=['POST'])
@login_required
def toggle_purchase_mode():
    """Toggle purchase mode or save box schedule."""
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    data = request.get_json(silent=True)
    mode = data.get('mode', '')
    if mode == 'box':
        box_start = data.get('box_start_date', '')
        box_end = data.get('box_end_date', '')
        if box_start:
            OilSalesSetting.set_value('oil_box_start_date', box_start)
        if box_end:
            OilSalesSetting.set_value('oil_box_end_date', box_end)
        db.session.commit()
        return jsonify({'success': True, 'message': 'บันทึกช่วงเวลาขายหีบเรียบร้อย'})
    elif mode == 'bottle':
        enabled = data.get('enabled', True)
        OilSalesSetting.set_value('oil_bottle_enabled', str(enabled).lower())
        db.session.commit()
        return jsonify({'success': True, 'message': 'อัพเดตโหมดซื้อรายขวดเรียบร้อย'})
    return jsonify({'success': False, 'message': 'Invalid mode'}), 400


@oil_sales_bp.route('/oil-sales/admin/api/toggle-sales-mode', methods=['POST'])
@login_required
def toggle_sales_mode():
    """Switch sales mode: 'package' or 'product'."""
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    data = request.get_json(silent=True) or {}
    new_mode = data.get('mode', '')
    if new_mode not in ('package', 'product', 'both'):
        return jsonify({'success': False, 'message': 'โหมดไม่ถูกต้อง'}), 400
    OilSalesSetting.set_value('oil_sales_mode', new_mode)
    db.session.commit()
    labels = {'package': 'แพ็กเกจราคาพิเศษ', 'product': 'สินค้ารายตัว', 'both': 'ทั้งสองโหมด'}
    label = labels.get(new_mode, new_mode)
    log_action('oil_sales.mode_changed', 'OilSalesSetting', 0, {'mode': new_mode})
    return jsonify({'success': True, 'message': f'เปลี่ยนโหมดขายเป็น "{label}" เรียบร้อย', 'mode': new_mode})


@oil_sales_bp.route('/oil-sales/admin/api/get-sales-mode')
@login_required
def get_sales_mode():
    """Get current sales mode."""
    if not current_user.has_oil_access:
        return jsonify({'success': False}), 403
    mode = OilSalesSetting.get_value('oil_sales_mode', 'package')
    return jsonify({'success': True, 'mode': mode})


@oil_sales_bp.route('/oil-sales/admin/api/toggle-box-mode', methods=['POST'])
@login_required
def toggle_box_mode():
    """Toggle box ordering mode on/off."""
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    data = request.get_json(silent=True) or {}
    enabled = data.get('enabled', False)
    new_val = 'on' if enabled else 'off'
    OilSalesSetting.set_value('box_mode_enabled', new_val)
    db.session.commit()
    label = 'เปิด' if enabled else 'ปิด'
    log_action('oil_sales.box_mode_changed', 'OilSalesSetting', 0, {'enabled': enabled})
    return jsonify({'success': True, 'message': f'{label}ระบบสั่งซื้อน้ำมันหีบเรียบร้อย', 'enabled': enabled})


@oil_sales_bp.route('/oil-sales/admin/api/get-box-mode')
@login_required
def get_box_mode():
    """Get current box mode status."""
    if not current_user.has_oil_access:
        return jsonify({'success': False}), 403
    val = OilSalesSetting.get_value('box_mode_enabled', 'off')
    return jsonify({'success': True, 'enabled': val == 'on'})


# ============================================================
#  OilBoxProduct CRUD — สินค้าน้ำมันหีบ (แยกจาก OilProduct)
# ============================================================

_box_setup_done = False

def seed_box_products():
    """Seed initial box products if table is empty."""
    global _box_setup_done
    if _box_setup_done:
        return
    _box_setup_done = True
    # Auto-create table if not exists
    from sqlalchemy import inspect
    inspector = inspect(db.engine)
    if 'oil_box_products' not in inspector.get_table_names():
        OilBoxProduct.__table__.create(db.engine)
        db.session.remove()  # Reset session after DDL change
        print('[DB] Created table oil_box_products')
    try:
        if OilBoxProduct.query.first():
            return  # Already has data
    except Exception:
        db.session.rollback()
        return
    items = [
        {'name': 'ขนาด 230 มิลลิลิตร ถั่วเหลือง', 'oil_type': 'ถั่วเหลือง', 'size_label': '230 มิลลิลิตร', 'unit': 'หีบ', 'price_per_box': 584, 'order_index': 1},
        {'name': 'ขนาด 470 มิลลิลิตร ถั่วเหลือง', 'oil_type': 'ถั่วเหลือง', 'size_label': '470 มิลลิลิตร', 'unit': 'หีบ', 'price_per_box': 584, 'order_index': 2},
        {'name': 'ขนาด 1 ลิตร ถั่วเหลือง', 'oil_type': 'ถั่วเหลือง', 'size_label': '1 ลิตร', 'unit': 'หีบ', 'price_per_box': 508, 'order_index': 3},
        {'name': 'ขนาด 1.9 ลิตร ถั่วเหลือง', 'oil_type': 'ถั่วเหลือง', 'size_label': '1.9 ลิตร', 'unit': 'หีบ', 'price_per_box': 504, 'order_index': 4},
        {'name': 'ขนาด 470 มิลลิลิตร ทานตะวัน', 'oil_type': 'ทานตะวัน', 'size_label': '470 มิลลิลิตร', 'unit': 'หีบ', 'price_per_box': 861, 'order_index': 5},
        {'name': 'ขนาด 1 ลิตร ทานตะวัน', 'oil_type': 'ทานตะวัน', 'size_label': '1 ลิตร', 'unit': 'หีบ', 'price_per_box': 784, 'order_index': 6},
        {'name': 'ขนาด 1.9 ลิตร ทานตะวัน', 'oil_type': 'ทานตะวัน', 'size_label': '1.9 ลิตร', 'unit': 'ชิ้น', 'price_per_box': 775, 'order_index': 7},
        {'name': 'ขนาด 1 ลิตร คาโนล่า', 'oil_type': 'คาโนล่า', 'size_label': '1 ลิตร', 'unit': 'หีบ', 'price_per_box': 804, 'order_index': 8},
    ]
    for it in items:
        db.session.add(OilBoxProduct(**it))
    db.session.commit()
    print('[SEED] Created 8 box products.')


@oil_sales_bp.route('/oil-sales/admin/api/box-products')
@login_required
def list_box_products():
    """List all box products."""
    if not current_user.has_oil_access:
        return jsonify({'success': False}), 403
    items = OilBoxProduct.query.filter_by(is_active=True).order_by(OilBoxProduct.order_index).all()
    return jsonify({'success': True, 'items': [{
        'id': p.id, 'name': p.name, 'oil_type': p.oil_type,
        'size_label': p.size_label, 'unit': p.unit,
        'price_per_box': p.price_per_box, 'order_index': p.order_index
    } for p in items]})


@oil_sales_bp.route('/oil-sales/admin/api/box-products', methods=['POST'])
@login_required
def create_box_product():
    """Create a new box product."""
    if not current_user.has_oil_access:
        return jsonify({'success': False}), 403
    data = request.get_json(silent=True) or {}
    oil_type = data.get('oil_type', '').strip()
    size_label = data.get('size_label', '').strip()
    unit = data.get('unit', 'หีบ').strip()
    price = float(data.get('price_per_box', 0))
    if not oil_type or not size_label or price <= 0:
        return jsonify({'success': False, 'message': 'กรุณากรอกข้อมูลให้ครบ'}), 400
    name = f'ขนาด {size_label} {oil_type}'
    bp = OilBoxProduct(name=name, oil_type=oil_type, size_label=size_label,
                       unit=unit, price_per_box=price,
                       order_index=OilBoxProduct.query.count() + 1)
    db.session.add(bp)
    db.session.commit()
    return jsonify({'success': True, 'message': 'เพิ่มสินค้าหีบเรียบร้อย', 'id': bp.id})


@oil_sales_bp.route('/oil-sales/admin/api/box-products/<int:bp_id>', methods=['PUT'])
@login_required
def update_box_product(bp_id):
    """Update a box product."""
    if not current_user.has_oil_access:
        return jsonify({'success': False}), 403
    bp = OilBoxProduct.query.get_or_404(bp_id)
    data = request.get_json(silent=True) or {}
    if 'price_per_box' in data:
        bp.price_per_box = float(data['price_per_box'])
    if 'oil_type' in data:
        bp.oil_type = data['oil_type']
    if 'size_label' in data:
        bp.size_label = data['size_label']
        bp.name = f'ขนาด {bp.size_label} {bp.oil_type}'
    if 'unit' in data:
        bp.unit = data['unit']
    db.session.commit()
    return jsonify({'success': True, 'message': 'บันทึกเรียบร้อย'})


@oil_sales_bp.route('/oil-sales/admin/api/box-products/<int:bp_id>', methods=['DELETE'])
@login_required
def delete_box_product(bp_id):
    """Delete (deactivate) a box product."""
    if not current_user.has_oil_access:
        return jsonify({'success': False}), 403
    bp = OilBoxProduct.query.get_or_404(bp_id)
    bp.is_active = False
    db.session.commit()
    return jsonify({'success': True, 'message': 'ลบสินค้าหีบเรียบร้อย'})


@oil_sales_bp.route('/oil-sales/admin/api/update-bottle-limit', methods=['POST'])
@login_required
def update_bottle_limit():
    """Update bottle limit per person per month."""
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    data = request.get_json(silent=True)
    limit = int(data.get('limit', 6))
    OilSalesSetting.set_value('oil_bottle_limit', str(limit))
    db.session.commit()
    return jsonify({'success': True, 'message': f'บันทึกจำกัดขวด {limit} ขวด/คน/เดือน เรียบร้อย'})


@oil_sales_bp.route('/oil-sales/admin/api/update-box-limit', methods=['POST'])
@login_required
def update_box_limit():
    """Update box limit per person per month."""
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    data = request.get_json(silent=True)
    limit = int(data.get('limit', 4))
    if limit < 1:
        return jsonify({'success': False, 'message': 'จำนวนต้องมากกว่า 0'}), 400
    OilSalesSetting.set_value('oil_box_limit', str(limit))
    db.session.commit()
    log_action('oil_sales.box_limit_changed', 'OilSalesSetting', 0, {'limit': limit})
    return jsonify({'success': True, 'message': f'บันทึกจำกัดหีบ {limit} หีบ/คน/เดือน เรียบร้อย'})


# ── Bottle Size Master ──

DEFAULT_BOTTLE_SIZES = '["250 มล.", "500 มล.", "700 มล.", "1 ลิตร", "1.5 ลิตร", "2 ลิตร", "5 ลิตร"]'

@oil_sales_bp.route('/oil-sales/admin/api/bottle-sizes', methods=['GET'])
@login_required
def get_bottle_sizes():
    """Get master list of bottle sizes."""
    if not current_user.has_oil_access:
        return jsonify({'success': False}), 403
    import json
    raw = OilSalesSetting.get_value('oil_bottle_sizes', DEFAULT_BOTTLE_SIZES)
    try:
        sizes = json.loads(raw)
    except Exception:
        sizes = json.loads(DEFAULT_BOTTLE_SIZES)
    return jsonify({'success': True, 'sizes': sizes})

@oil_sales_bp.route('/oil-sales/admin/api/bottle-sizes', methods=['POST'])
@login_required
def add_bottle_size():
    """Add a new bottle size to master list."""
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    import json
    data = request.get_json(silent=True) or {}
    new_size = data.get('size', '').strip()
    if not new_size:
        return jsonify({'success': False, 'message': 'กรุณาระบุขนาดขวด'}), 400
    raw = OilSalesSetting.get_value('oil_bottle_sizes', DEFAULT_BOTTLE_SIZES)
    try:
        sizes = json.loads(raw)
    except Exception:
        sizes = json.loads(DEFAULT_BOTTLE_SIZES)
    if new_size in sizes:
        return jsonify({'success': False, 'message': f'"{new_size}" มีอยู่แล้ว'}), 400
    sizes.append(new_size)
    OilSalesSetting.set_value('oil_bottle_sizes', json.dumps(sizes, ensure_ascii=False))
    db.session.commit()
    return jsonify({'success': True, 'message': f'เพิ่ม "{new_size}" เรียบร้อย', 'sizes': sizes})

@oil_sales_bp.route('/oil-sales/admin/api/bottle-sizes', methods=['DELETE'])
@login_required
def delete_bottle_size():
    """Delete a bottle size from master list."""
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    import json
    data = request.get_json(silent=True) or {}
    del_size = data.get('size', '').strip()
    if not del_size:
        return jsonify({'success': False, 'message': 'กรุณาระบุขนาดขวด'}), 400
    raw = OilSalesSetting.get_value('oil_bottle_sizes', DEFAULT_BOTTLE_SIZES)
    try:
        sizes = json.loads(raw)
    except Exception:
        sizes = json.loads(DEFAULT_BOTTLE_SIZES)
    if del_size not in sizes:
        return jsonify({'success': False, 'message': f'ไม่พบ "{del_size}"'}), 404
    sizes.remove(del_size)
    OilSalesSetting.set_value('oil_bottle_sizes', json.dumps(sizes, ensure_ascii=False))
    db.session.commit()
    return jsonify({'success': True, 'message': f'ลบ "{del_size}" เรียบร้อย', 'sizes': sizes})


# ── Oil Packages Management ──

@oil_sales_bp.route('/oil-sales/admin/api/packages')
@login_required
def get_packages():
    """Get all oil packages."""
    if not current_user.has_oil_access:
        return jsonify({'success': False}), 403
    import json as _json
    packages = OilPackage.query.order_by(OilPackage.order_index).all()
    result = []
    for p in packages:
        try:
            items = _json.loads(p.items_json)
        except:
            items = []
        result.append({
            'id': p.id,
            'name': p.name,
            'description': p.description or '',
            'price': p.price,
            'items': items,
            'is_active': p.is_active,
            'order_index': p.order_index
        })
    return jsonify({'success': True, 'packages': result})


@oil_sales_bp.route('/oil-sales/admin/api/packages/<int:pkg_id>/update-price', methods=['POST'])
@login_required
def update_package_price(pkg_id):
    """Admin updates a package's price."""
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    pkg = OilPackage.query.get_or_404(pkg_id)
    data = request.get_json(silent=True) or {}
    new_price = data.get('price')
    if new_price is None:
        return jsonify({'success': False, 'message': 'กรุณาระบุราคา'}), 400
    try:
        new_price = float(new_price)
    except:
        return jsonify({'success': False, 'message': 'ราคาไม่ถูกต้อง'}), 400
    if new_price < 0:
        return jsonify({'success': False, 'message': 'ราคาต้องมากกว่า 0'}), 400
    old_price = pkg.price
    pkg.price = new_price
    db.session.commit()
    log_action('oil_sales.package_price_updated', 'OilPackage', pkg.id, {
        'name': pkg.name,
        'old_price': old_price,
        'new_price': new_price
    })
    return jsonify({'success': True, 'message': f'อัพเดตราคา "{pkg.name}" เป็น ฿{new_price:.0f} เรียบร้อย'})


@oil_sales_bp.route('/oil-sales/admin/api/packages/create', methods=['POST'])
@login_required
def create_package():
    """Admin creates a new oil package."""
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    import json as _json
    data = request.get_json(silent=True) or {}
    name = (data.get('name') or '').strip()
    if not name:
        return jsonify({'success': False, 'message': 'กรุณาระบุชื่อแพ็กเกจ'}), 400
    try:
        price = float(data.get('price', 0))
    except:
        price = 0
    description = (data.get('description') or '').strip()
    items_json = data.get('items_json', '[]')
    # Validate items_json
    try:
        _json.loads(items_json)
    except:
        items_json = '[]'
    # Get next order_index
    max_idx = db.session.query(db.func.max(OilPackage.order_index)).scalar() or 0
    pkg = OilPackage(
        name=name,
        description=description,
        price=price,
        items_json=items_json,
        is_active=True,
        order_index=max_idx + 1
    )
    db.session.add(pkg)
    db.session.commit()
    log_action('oil_sales.package_created', 'OilPackage', pkg.id, {'name': name, 'price': price})
    return jsonify({'success': True, 'message': f'เพิ่มแพ็กเกจ "{name}" เรียบร้อย'})


@oil_sales_bp.route('/oil-sales/admin/api/packages/<int:pkg_id>/update', methods=['POST'])
@login_required
def update_package(pkg_id):
    """Admin updates all fields of a package."""
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    import json as _json
    pkg = OilPackage.query.get_or_404(pkg_id)
    data = request.get_json(silent=True) or {}
    name = (data.get('name') or '').strip()
    if not name:
        return jsonify({'success': False, 'message': 'กรุณาระบุชื่อแพ็กเกจ'}), 400
    try:
        price = float(data.get('price', pkg.price))
    except:
        price = pkg.price
    description = (data.get('description') or '').strip()
    items_json = data.get('items_json', pkg.items_json)
    try:
        _json.loads(items_json)
    except:
        items_json = pkg.items_json
    pkg.name = name
    pkg.description = description
    pkg.price = price
    pkg.items_json = items_json
    db.session.commit()
    log_action('oil_sales.package_updated', 'OilPackage', pkg.id, {'name': name, 'price': price})
    return jsonify({'success': True, 'message': f'อัพเดตแพ็กเกจ "{name}" เรียบร้อย'})


@oil_sales_bp.route('/oil-sales/admin/api/packages/<int:pkg_id>/delete', methods=['POST'])
@login_required
def delete_package(pkg_id):
    """Admin deletes a package."""
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    pkg = OilPackage.query.get_or_404(pkg_id)
    name = pkg.name
    db.session.delete(pkg)
    db.session.commit()
    log_action('oil_sales.package_deleted', 'OilPackage', pkg_id, {'name': name})
    return jsonify({'success': True, 'message': f'ลบแพ็กเกจ "{name}" เรียบร้อย'})


@oil_sales_bp.route('/oil-sales/admin/api/orders')
@login_required
def admin_orders_api():
    """Get all orders with filters, date range, and summary stats."""
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    
    status_filter = request.args.get('status', '')
    search = request.args.get('search', '')
    date_from = request.args.get('date_from', '')
    date_to = request.args.get('date_to', '')
    
    query = OilSalesOrder.query
    
    # Date range filter (applied to both summary and results)
    date_query = OilSalesOrder.query
    if date_from:
        try:
            df = datetime.strptime(date_from, '%Y-%m-%d')
            query = query.filter(OilSalesOrder.created_at >= df)
            date_query = date_query.filter(OilSalesOrder.created_at >= df)
        except ValueError:
            pass
    if date_to:
        try:
            dt = datetime.strptime(date_to, '%Y-%m-%d')
            dt = dt.replace(hour=23, minute=59, second=59)
            query = query.filter(OilSalesOrder.created_at <= dt)
            date_query = date_query.filter(OilSalesOrder.created_at <= dt)
        except ValueError:
            pass
    
    if search:
        query = query.join(User, OilSalesOrder.user_id == User.id).filter(
            db.or_(
                User.employee_id.like(f'%{search}%'),
                User.name.like(f'%{search}%'),
                OilSalesOrder.order_no.like(f'%{search}%')
            )
        )
    
    # Build summary stats from ALL orders (date-filtered but NOT status-filtered)
    summary = {
        'pending': {'count': 0, 'total': 0},
        'paid': {'count': 0, 'total': 0},
        'reviewing': {'count': 0, 'total': 0},
        'received': {'count': 0, 'total': 0},
        'cancelled': {'count': 0, 'total': 0},
        'all': {'count': 0, 'total': 0},
        'today': {'count': 0, 'total': 0},
    }
    today = datetime.now().date()
    
    all_orders_for_summary = date_query.all()
    for o in all_orders_for_summary:
        # Auto-fix: ถ้ามีสลิปแล้วแต่ยังเป็น pending → เปลี่ยนเป็น reviewing
        if o.status == 'pending' and o.slip_image_path:
            o.status = 'reviewing'
            db.session.commit()
        summary['all']['count'] += 1
        summary['all']['total'] += o.total_amount or 0
        if o.status in summary:
            summary[o.status]['count'] += 1
            summary[o.status]['total'] += o.total_amount or 0
        if o.created_at and o.created_at.date() == today:
            summary['today']['count'] += 1
            summary['today']['total'] += o.total_amount or 0
    
    # Apply status filter for table results
    if status_filter and status_filter != 'all':
        query = query.filter_by(status=status_filter)
    
    orders = query.order_by(OilSalesOrder.created_at.desc()).all()
    
    result = []
    try:
        for o in orders:
            items = []
            for item in o.items:
                items.append({
                    'product_name': item.product.name if item.product else (item.size_label or '-'),
                    'size_label': item.size_label or '',
                    'quantity_bottles': item.quantity_bottles or 0,
                    'quantity_boxes': item.quantity_boxes or 0,
                    'unit_price': item.unit_price or 0,
                    'subtotal': item.subtotal or 0
                })
            
            # Determine order type
            has_pkg = o.package_id is not None
            has_boxes = any((it.quantity_boxes or 0) > 0 for it in o.items)
            if has_pkg and has_boxes:
                order_type = 'mixed'
            elif has_boxes:
                order_type = 'box'
            else:
                order_type = 'package'

            result.append({
                'id': o.id,
                'order_no': o.order_no,
                'user_name': o.user.name if o.user else 'N/A',
                'employee_id': o.user.employee_id if o.user else 'N/A',
                'department': o.user.department if o.user else 'N/A',
                'personal_class': o.user.job_title if o.user and o.user.job_title else '',
                'status': o.status,
                'total_amount': o.total_amount or 0,
                'order_type': order_type,
                'package_name': o.package.name if o.package else None,
                'slip_image_url': url_for('static', filename=o.slip_image_path) if o.slip_image_path else None,
                'created_at': o.created_at.strftime('%d/%m/%Y %H:%M'),
                'paid_at': o.paid_at.strftime('%d/%m/%Y %H:%M') if o.paid_at else None,
                'received_at': o.received_at.strftime('%d/%m/%Y %H:%M') if o.received_at else None,
                'items': items
            })
        
        return jsonify({'success': True, 'orders': result, 'summary': summary})
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'message': 'โหลดรายการคำสั่งซื้อไม่สำเร็จ', 'summary': summary}), 500


@oil_sales_bp.route('/oil-sales/admin/api/confirm-payment/<int:order_id>', methods=['POST'])
@login_required
def confirm_payment(order_id):
    """Admin confirms payment (pending → paid)."""
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    
    order = OilSalesOrder.query.get_or_404(order_id)
    
    if order.status not in ('pending', 'reviewing'):
        return jsonify({'success': False, 'message': 'คำสั่งซื้อนี้ไม่ได้อยู่ในสถานะรอชำระ/รอตรวจสอบ'}), 400
    
    data = request.get_json(silent=True) or {}
    order.status = 'paid'
    order.paid_at = datetime.now()
    order.paid_confirmed_by = current_user.id
    order.payment_ref = data.get('payment_ref', '')
    
    # Generate anti-fraud pickup token (valid 7 days)
    from datetime import timedelta
    order.pickup_token = uuid.uuid4().hex
    order.pickup_token_expires = datetime.now() + timedelta(days=7)
    
    db.session.commit()
    
    log_action('oil_sales.payment_confirmed', 'OilSalesOrder', order.id, {
        'order_no': order.order_no,
        'confirmed_by': current_user.name
    })
    
    return jsonify({'success': True, 'message': f'ยืนยันชำระเงินเรียบร้อย — {order.order_no}'})


@oil_sales_bp.route('/oil-sales/admin/api/reject-order/<int:order_id>', methods=['POST'])
@login_required
def admin_reject_order(order_id):
    """Admin rejects an order (pending → cancelled with reason)."""
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    
    order = OilSalesOrder.query.get_or_404(order_id)
    
    if order.status not in ('pending', 'reviewing'):
        return jsonify({'success': False, 'message': 'คำสั่งซื้อนี้ไม่ได้อยู่ในสถานะรอดำเนินการ'}), 400
    
    data = request.get_json(silent=True) or {}
    reason = data.get('reason', '').strip()
    if not reason:
        return jsonify({'success': False, 'message': 'กรุณาระบุเหตุผลในการปฏิเสธ'}), 400
    
    order.status = 'cancelled'
    order.cancelled_at = datetime.now()
    order.cancel_reason = f'[Admin ปฏิเสธ] {reason}'
    db.session.commit()
    
    log_action('oil_sales.order_rejected', 'OilSalesOrder', order.id, {
        'order_no': order.order_no,
        'rejected_by': current_user.name,
        'reason': reason
    })
    
    return jsonify({'success': True, 'message': f'ปฏิเสธคำสั่งซื้อเรียบร้อย — {order.order_no}'})



@oil_sales_bp.route('/oil-sales/admin/api/confirm-received/<int:order_id>', methods=['POST'])
@login_required
def confirm_received(order_id):
    """Admin confirms oil received (paid → received)."""
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    
    order = OilSalesOrder.query.get_or_404(order_id)
    
    if order.status != 'paid':
        return jsonify({'success': False, 'message': 'ต้องชำระเงินก่อนจึงจะยืนยันรับน้ำมันได้'}), 400
    
    order.status = 'received'
    order.received_at = datetime.now()
    order.received_confirmed_by = current_user.id
    db.session.commit()
    
    log_action('oil_sales.received_confirmed', 'OilSalesOrder', order.id, {
        'order_no': order.order_no,
        'confirmed_by': current_user.name
    })
    
    return jsonify({'success': True, 'message': f'ยืนยันรับน้ำมันเรียบร้อย — {order.order_no}'})


@oil_sales_bp.route('/oil-sales/api/verify-pickup/<token>')
@login_required
def verify_pickup_token(token):
    """Verify a pickup QR token (GET for display)."""
    order = OilSalesOrder.query.filter_by(pickup_token=token).first()
    if not order:
        return jsonify({'success': False, 'message': 'QR Code ไม่ถูกต้อง'}), 404
    if order.status == 'received':
        return jsonify({'success': False, 'message': 'คำสั่งซื้อนี้รับน้ำมันไปแล้ว'}), 400
    if order.status == 'cancelled':
        return jsonify({'success': False, 'message': 'คำสั่งซื้อถูกยกเลิกแล้ว'}), 400
    if order.pickup_token_expires and datetime.now() > order.pickup_token_expires:
        return jsonify({'success': False, 'message': 'QR Code หมดอายุแล้ว'}), 400
    
    items = [{'name': it.product.name, 'bottles': it.quantity_bottles, 'boxes': it.quantity_boxes, 'subtotal': it.subtotal} for it in order.items]
    return jsonify({
        'success': True,
        'order': {
            'id': order.id,
            'order_no': order.order_no,
            'user_name': order.user.name if order.user else 'N/A',
            'employee_id': order.user.employee_id if order.user else 'N/A',
            'department': order.user.department if order.user else 'N/A',
            'total_amount': order.total_amount,
            'paid_at': order.paid_at.strftime('%d/%m/%Y %H:%M') if order.paid_at else None,
            'items': items
        }
    })


@oil_sales_bp.route('/oil-sales/admin/api/verify-pickup', methods=['POST'])
@login_required
def verify_pickup_admin():
    """Admin verifies pickup QR token — returns rich order details WITHOUT marking as received."""
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403

    data = request.get_json(silent=True) or {}
    token = data.get('token', '').strip()
    if not token:
        return jsonify({'success': False, 'message': 'ไม่พบข้อมูล Token'}), 400

    # Extract token from URL if full URL was scanned
    import re
    url_match = re.search(r'verify-pickup/([a-f0-9]+)', token, re.IGNORECASE)
    if url_match:
        token = url_match.group(1)

    order = OilSalesOrder.query.filter_by(pickup_token=token).first()
    if not order:
        return jsonify({'success': False, 'message': '❌ QR Code ไม่ถูกต้อง หรือถูกใช้ไปแล้ว'}), 404

    if order.status == 'received':
        return jsonify({'success': False, 'message': '❌ คำสั่งซื้อนี้รับน้ำมันไปแล้ว (QR ใช้ไปแล้ว)'}), 400

    if order.status != 'paid':
        return jsonify({'success': False, 'message': f'❌ สถานะคำสั่งซื้อไม่ถูกต้อง (สถานะ: {order.status})'}), 400

    if order.pickup_token_expires and datetime.now() > order.pickup_token_expires:
        return jsonify({'success': False, 'message': '❌ QR Code หมดอายุแล้ว กรุณาติดต่อผู้ดูแลระบบ'}), 400

    # Build rich response
    items = []
    for it in order.items:
        items.append({
            'product_name': it.product.name if it.product else (it.size_label or '-'),
            'quantity_bottles': it.quantity_bottles,
            'quantity_boxes': it.quantity_boxes,
            'subtotal': it.subtotal
        })

    # Approver info
    approver_name = 'N/A'
    if order.payment_confirmer:
        approver_name = order.payment_confirmer.name

    return jsonify({
        'success': True,
        'order': {
            'id': order.id,
            'order_no': order.order_no,
            'token': token,
            'user_name': order.user.name if order.user else 'N/A',
            'employee_id': order.user.employee_id if order.user else 'N/A',
            'department': order.user.department if order.user else 'N/A',
            'total_amount': order.total_amount,
            'status': order.status,
            'created_at': order.created_at.strftime('%d/%m/%Y %H:%M') if order.created_at else None,
            'paid_at': order.paid_at.strftime('%d/%m/%Y %H:%M') if order.paid_at else None,
            'approved_by': approver_name,
            'slip_image_url': url_for('static', filename=order.slip_image_path) if order.slip_image_path else None,
            'items': items
        }
    })


@oil_sales_bp.route('/oil-sales/admin/api/scan-pickup', methods=['POST'])
@login_required
def scan_pickup():
    """Admin scans pickup QR to confirm oil handover (one-time use)."""
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    
    data = request.get_json(silent=True) or {}
    token = data.get('token', '').strip()
    if not token:
        return jsonify({'success': False, 'message': 'ไม่พบข้อมูล Token'}), 400

    # Extract token from URL if full URL was scanned
    import re
    url_match = re.search(r'verify-pickup/([a-f0-9]+)', token, re.IGNORECASE)
    if url_match:
        token = url_match.group(1)
    
    order = OilSalesOrder.query.filter_by(pickup_token=token).first()
    if not order:
        return jsonify({'success': False, 'message': '❌ QR Code ไม่ถูกต้อง หรือถูกใช้ไปแล้ว'}), 404
    
    if order.status == 'received':
        return jsonify({'success': False, 'message': '❌ คำสั่งซื้อนี้รับน้ำมันไปแล้ว (QR ใช้ไปแล้ว)'}), 400
    
    if order.status != 'paid':
        return jsonify({'success': False, 'message': f'❌ สถานะคำสั่งซื้อไม่ถูกต้อง (สถานะ: {order.status})'}), 400
    
    if order.pickup_token_expires and datetime.now() > order.pickup_token_expires:
        return jsonify({'success': False, 'message': '❌ QR Code หมดอายุแล้ว กรุณาติดต่อผู้ดูแลระบบ'}), 400
    
    # Mark as received and invalidate token
    order.status = 'received'
    order.received_at = datetime.now()
    order.received_confirmed_by = current_user.id
    order.pickup_token = None  # Invalidate - one-time use
    db.session.commit()
    
    log_action('oil_sales.pickup_scanned', 'OilSalesOrder', order.id, {
        'order_no': order.order_no,
        'scanned_by': current_user.name
    })
    
    # Build full order details for receipt
    items_list = []
    for it in order.items:
        items_list.append({
            'product_name': it.product.name if it.product else (it.size_label or '-'),
            'quantity_bottles': it.quantity_bottles,
            'quantity_boxes': it.quantity_boxes,
            'subtotal': it.subtotal
        })

    approver_name = 'N/A'
    if order.payment_confirmer:
        approver_name = order.payment_confirmer.name

    return jsonify({
        'success': True,
        'message': f'✅ ยืนยันรับน้ำมันเรียบร้อย — {order.order_no}',
        'order': {
            'order_no': order.order_no,
            'user_name': order.user.name if order.user else 'N/A',
            'employee_id': order.user.employee_id if order.user else 'N/A',
            'department': order.user.department if order.user else 'N/A',
            'total_amount': order.total_amount,
            'items': items_list,
            'created_at': order.created_at.strftime('%d/%m/%Y %H:%M') if order.created_at else '',
            'paid_at': order.paid_at.strftime('%d/%m/%Y %H:%M') if order.paid_at else '',
            'received_at': order.received_at.strftime('%d/%m/%Y %H:%M') if order.received_at else '',
            'approved_by': approver_name,
            'confirmed_by': current_user.name,
            'slip_image_url': url_for('static', filename=order.slip_image_path) if order.slip_image_path else None
        }
    })



# --- QR Code Upload ---

@oil_sales_bp.route('/oil-sales/admin/api/upload-qr/<int:period_id>', methods=['POST'])
@login_required
def upload_qr(period_id):
    """Admin uploads QR code image for a sales period."""
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    
    period = OilSalesPeriod.query.get_or_404(period_id)
    
    if 'qr' not in request.files:
        return jsonify({'success': False, 'message': 'กรุณาเลือกไฟล์ QR Code'}), 400
    
    file = request.files['qr']
    if file.filename == '':
        return jsonify({'success': False, 'message': 'ไม่ได้เลือกไฟล์'}), 400
    
    path = save_upload(file, 'qr')
    if not path:
        return jsonify({'success': False, 'message': 'ไฟล์ไม่ถูกต้อง (รับ png, jpg, jpeg, gif, webp ไม่เกิน 12 MB)'}), 400
    
    period.qr_image_path = path
    db.session.commit()
    
    log_action('oil_sales.qr_uploaded', 'OilSalesPeriod', period.id, {
        'period_title': period.title
    })
    
    return jsonify({
        'success': True,
        'message': f'อัพโหลด QR Code เรียบร้อย — {period.title}',
        'qr_url': url_for('static', filename=path)
    })


# --- Product Management ---

@oil_sales_bp.route('/oil-sales/admin/api/products', methods=['GET'])
@login_required
def get_products():
    if not current_user.has_oil_access:
        return jsonify({'success': False}), 403
    products = OilProduct.query.order_by(OilProduct.order_index).all()
    return jsonify({'success': True, 'products': [{
        'id': p.id,
        'name': p.name,
        'description': p.description,
        'price_per_bottle': p.price_per_bottle,
        'price_per_box': p.price_per_box,
        'bottles_per_box': p.bottles_per_box,
        'is_active': p.is_active,
        'order_index': p.order_index
    } for p in products]})


@oil_sales_bp.route('/oil-sales/admin/api/products', methods=['POST'])
@login_required
def create_product():
    if not current_user.has_oil_access:
        return jsonify({'success': False}), 403
    data = request.get_json(silent=True)
    product = OilProduct(
        name=data.get('name', ''),
        description=data.get('description', ''),
        price_per_bottle=float(data.get('price_per_bottle', 0)),
        price_per_box=float(data.get('price_per_box', 0)),
        bottles_per_box=int(data.get('bottles_per_box', 12)),
        bottle_size=data.get('bottle_size', '1 ลิตร'),
        order_index=int(data.get('order_index', 0))
    )
    db.session.add(product)
    db.session.commit()
    log_action('oil_sales.product_created', 'OilProduct', product.id, {'name': product.name})
    return jsonify({'success': True, 'message': f'เพิ่มสินค้า "{product.name}" เรียบร้อย', 'product': {'id': product.id}})


@oil_sales_bp.route('/oil-sales/admin/api/products/<int:pid>', methods=['PUT'])
@login_required
def update_product(pid):
    if not current_user.has_oil_access:
        return jsonify({'success': False}), 403
    product = OilProduct.query.get_or_404(pid)
    data = request.get_json(silent=True)
    product.name = data.get('name', product.name)
    product.description = data.get('description', product.description)
    product.price_per_bottle = float(data.get('price_per_bottle', product.price_per_bottle))
    product.price_per_box = float(data.get('price_per_box', product.price_per_box))
    product.bottles_per_box = int(data.get('bottles_per_box', product.bottles_per_box))
    product.is_active = data.get('is_active', product.is_active)
    product.order_index = int(data.get('order_index', product.order_index))
    if 'bottle_enabled' in data:
        product.bottle_enabled = bool(data['bottle_enabled'])
    if 'box_enabled' in data:
        product.box_enabled = bool(data['box_enabled'])
    if 'auto_lock_qty' in data:
        product.auto_lock_qty = bool(data['auto_lock_qty'])
    if 'is_selling' in data:
        product.is_selling = bool(data['is_selling'])
    if 'locked_variant_id' in data:
        val = data['locked_variant_id']
        product.locked_variant_id = int(val) if val else None
    if 'bottle_size' in data:
        product.bottle_size = data['bottle_size']
    db.session.commit()
    return jsonify({'success': True, 'message': f'แก้ไขสินค้า "{product.name}" เรียบร้อย'})


@oil_sales_bp.route('/oil-sales/admin/api/products/<int:pid>', methods=['DELETE'])
@login_required
def delete_product(pid):
    if not current_user.has_oil_access:
        return jsonify({'success': False}), 403
    product = OilProduct.query.get_or_404(pid)
    name = product.name
    try:
        # Try hard delete first
        for v in product.variants:
            db.session.delete(v)
        product.locked_variant_id = None
        db.session.flush()
        db.session.delete(product)
        db.session.commit()
        log_action('oil_sales.product_deleted', 'OilProduct', pid, {'name': name})
        return jsonify({'success': True, 'message': f'ลบสินค้า "{name}" เรียบร้อย'})
    except Exception:
        db.session.rollback()
        # Soft delete - deactivate instead
        product.is_active = False
        product.is_selling = False
        db.session.commit()
        log_action('oil_sales.product_deactivated', 'OilProduct', pid, {'name': name})
        return jsonify({'success': True, 'message': f'สินค้า "{name}" มีคำสั่งซื้อที่เกี่ยวข้อง จึงถูกปิดการใช้งานแทนการลบ'})


# ── Product Variant CRUD ──

@oil_sales_bp.route('/oil-sales/admin/api/products/<int:pid>/variants', methods=['GET'])
@login_required
def get_product_variants(pid):
    """Get all variants for a product."""
    if not current_user.has_oil_access:
        return jsonify({'success': False}), 403
    product = OilProduct.query.get_or_404(pid)
    variants = OilProductVariant.query.filter_by(product_id=pid).order_by(OilProductVariant.order_index).all()
    return jsonify({'success': True, 'variants': [{
        'id': v.id, 'size_label': v.size_label,
        'price_per_bottle': v.price_per_bottle, 'price_per_box': v.price_per_box,
        'is_default': v.is_default, 'order_index': v.order_index
    } for v in variants]})

@oil_sales_bp.route('/oil-sales/admin/api/products/<int:pid>/variants', methods=['POST'])
@login_required
def add_product_variant(pid):
    """Add a new variant to a product."""
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    product = OilProduct.query.get_or_404(pid)
    data = request.get_json(silent=True) or {}
    size_label = data.get('size_label', '').strip()
    if not size_label:
        return jsonify({'success': False, 'message': 'กรุณาระบุขนาด'}), 400
    # Check duplicate
    exists = OilProductVariant.query.filter_by(product_id=pid, size_label=size_label).first()
    if exists:
        return jsonify({'success': False, 'message': f'ขนาด "{size_label}" มีอยู่แล้ว'}), 400
    max_idx = db.session.query(db.func.max(OilProductVariant.order_index)).filter_by(product_id=pid).scalar() or 0
    variant = OilProductVariant(
        product_id=pid,
        size_label=size_label,
        price_per_bottle=float(data.get('price_per_bottle', 0)),
        price_per_box=float(data.get('price_per_box', 0)),
        is_default=bool(data.get('is_default', False)),
        order_index=max_idx + 1
    )
    # If this is default, unset others
    if variant.is_default:
        OilProductVariant.query.filter_by(product_id=pid).update({'is_default': False})
    db.session.add(variant)
    db.session.commit()
    return jsonify({'success': True, 'message': f'เพิ่มขนาด "{size_label}" เรียบร้อย', 'id': variant.id})

@oil_sales_bp.route('/oil-sales/admin/api/variants/<int:vid>', methods=['PUT'])
@login_required
def update_product_variant(vid):
    """Update a variant."""
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    variant = OilProductVariant.query.get_or_404(vid)
    data = request.get_json(silent=True) or {}
    if 'size_label' in data:
        variant.size_label = data['size_label'].strip()
    if 'price_per_bottle' in data:
        variant.price_per_bottle = float(data['price_per_bottle'])
    if 'price_per_box' in data:
        variant.price_per_box = float(data['price_per_box'])
    if 'is_default' in data:
        if data['is_default']:
            OilProductVariant.query.filter_by(product_id=variant.product_id).update({'is_default': False})
        variant.is_default = bool(data['is_default'])
    if 'order_index' in data:
        variant.order_index = int(data['order_index'])
    db.session.commit()
    return jsonify({'success': True, 'message': f'อัปเดตขนาด "{variant.size_label}" เรียบร้อย'})

@oil_sales_bp.route('/oil-sales/admin/api/variants/<int:vid>', methods=['DELETE'])
@login_required
def delete_product_variant(vid):
    """Delete a variant."""
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    variant = OilProductVariant.query.get_or_404(vid)
    label = variant.size_label
    db.session.delete(variant)
    db.session.commit()
    return jsonify({'success': True, 'message': f'ลบขนาด "{label}" เรียบร้อย'})


@oil_sales_bp.route('/oil-sales/admin/api/products/<int:pid>/image', methods=['POST'])
@login_required
def upload_product_image(pid):
    """Upload product image."""
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    product = OilProduct.query.get_or_404(pid)
    file = request.files.get('image')
    if not file or not file.filename:
        return jsonify({'success': False, 'message': 'กรุณาเลือกรูปภาพ'}), 400
    path = save_upload(file, 'products')
    if not path:
        return jsonify({'success': False, 'message': 'ไฟล์ไม่ถูกต้อง (รองรับ jpg, png, gif, webp ไม่เกิน 12 MB)'}), 400
    product.image_url = path  # Store relative path, not absolute URL
    db.session.commit()
    return jsonify({'success': True, 'message': f'อัพโหลดรูปสินค้า "{product.name}" เรียบร้อย', 'image_url': url_for('static', filename=path)})

# --- Period Management ---

@oil_sales_bp.route('/oil-sales/admin/api/periods', methods=['POST'])
@login_required
def create_period():
    if not current_user.has_oil_access:
        return jsonify({'success': False}), 403
    data = request.get_json(silent=True)
    try:
        period = OilSalesPeriod(
            title=data.get('title', ''),
            start_date=datetime.strptime(data['start_date'], '%Y-%m-%d'),
            end_date=datetime.strptime(data['end_date'], '%Y-%m-%d'),
            month_year=data.get('month_year', datetime.now().strftime('%Y-%m')),
            is_active=data.get('is_active', True)
        )
        db.session.add(period)
        db.session.commit()
        log_action('oil_sales.period_created', 'OilSalesPeriod', period.id, {'title': period.title})
        return jsonify({'success': True, 'message': f'สร้างรอบขาย "{period.title}" เรียบร้อย'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(e)}), 400


@oil_sales_bp.route('/oil-sales/admin/api/periods/<int:pid>', methods=['PUT'])
@login_required
def update_period(pid):
    """Edit an existing sales period."""
    if not current_user.has_oil_access:
        return jsonify({'success': False}), 403
    period = OilSalesPeriod.query.get_or_404(pid)
    data = request.get_json(silent=True)
    try:
        if 'title' in data:
            period.title = data['title']
        if 'start_date' in data:
            period.start_date = datetime.strptime(data['start_date'], '%Y-%m-%d')
        if 'end_date' in data:
            period.end_date = datetime.strptime(data['end_date'], '%Y-%m-%d')
        if 'month_year' in data:
            period.month_year = data['month_year']
        if 'is_active' in data:
            period.is_active = bool(data['is_active'])
        db.session.commit()
        return jsonify({'success': True, 'message': f'แก้ไขรอบ "{period.title}" เรียบร้อย'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'message': str(e)}), 400


@oil_sales_bp.route('/oil-sales/admin/api/periods/auto-gen', methods=['POST'])
@login_required
def auto_gen_periods():
    """Auto-generate 12 monthly periods for a given year."""
    if not current_user.has_oil_access:
        return jsonify({'success': False}), 403
    data = request.get_json(silent=True)
    year = int(data.get('year', datetime.now().year))
    qr_source_id = data.get('qr_source_id')  # Optional: copy QR from existing period

    # Get source QR if specified
    source_qr = None
    if qr_source_id:
        source_period = OilSalesPeriod.query.get(qr_source_id)
        if source_period and source_period.qr_image_path:
            source_qr = source_period.qr_image_path

    thai_months = ['มกราคม', 'กุมภาพันธ์', 'มีนาคม', 'เมษายน', 'พฤษภาคม', 'มิถุนายน',
                   'กรกฎาคม', 'สิงหาคม', 'กันยายน', 'ตุลาคม', 'พฤศจิกายน', 'ธันวาคม']
    thai_year = year + 543
    created = 0
    skipped = 0

    for month_num in range(1, 13):
        month_year_str = f'{year}-{month_num:02d}'
        # Check if period already exists
        existing = OilSalesPeriod.query.filter_by(month_year=month_year_str).first()
        if existing:
            skipped += 1
            continue

        from calendar import monthrange
        last_day = monthrange(year, month_num)[1]
        period = OilSalesPeriod(
            title=f'{thai_months[month_num - 1]} {thai_year}',
            start_date=datetime(year, month_num, 1),
            end_date=datetime(year, month_num, last_day, 23, 59, 59),
            month_year=month_year_str,
            qr_image_path=source_qr,
            is_active=True
        )
        db.session.add(period)
        created += 1

    db.session.commit()
    msg = f'สร้างรอบขายปี {thai_year} เรียบร้อย ({created} รอบใหม่'
    if skipped:
        msg += f', ข้าม {skipped} รอบที่มีอยู่แล้ว'
    msg += ')'
    return jsonify({'success': True, 'message': msg})


@oil_sales_bp.route('/oil-sales/admin/api/periods/qr-list')
@login_required
def list_period_qrs():
    """Get list of periods that have QR codes for reuse."""
    if not current_user.has_oil_access:
        return jsonify({'success': False}), 403
    periods = OilSalesPeriod.query.filter(
        OilSalesPeriod.qr_image_path.isnot(None),
        OilSalesPeriod.qr_image_path != ''
    ).order_by(OilSalesPeriod.start_date.desc()).all()
    return jsonify({
        'success': True,
        'qr_list': [{
            'id': p.id,
            'title': p.title,
            'qr_url': url_for('static', filename=p.qr_image_path),
            'qr_path': p.qr_image_path
        } for p in periods]
    })


@oil_sales_bp.route('/oil-sales/admin/api/periods/<int:pid>/copy-qr', methods=['POST'])
@login_required
def copy_qr_to_period(pid):
    """Copy QR from another period to this period."""
    if not current_user.has_oil_access:
        return jsonify({'success': False}), 403
    period = OilSalesPeriod.query.get_or_404(pid)
    data = request.get_json(silent=True)
    source_qr_path = data.get('qr_path', '')
    if not source_qr_path:
        return jsonify({'success': False, 'message': 'ไม่พบ QR ต้นทาง'}), 400
    period.qr_image_path = source_qr_path
    db.session.commit()
    return jsonify({'success': True, 'message': f'ใช้ QR เดิมกับรอบ "{period.title}" เรียบร้อย'})


@oil_sales_bp.route('/oil-sales/admin/api/periods/<int:pid>', methods=['DELETE'])
@login_required
def delete_period(pid):
    """Delete a single sales period."""
    if not current_user.has_oil_access:
        return jsonify({'success': False}), 403
    period = OilSalesPeriod.query.get_or_404(pid)
    # Check if period has orders
    order_count = OilSalesOrder.query.filter_by(period_id=pid).count()
    if order_count > 0:
        return jsonify({
            'success': False,
            'message': f'ไม่สามารถลบรอบ "{period.title}" ได้ เนื่องจากมีคำสั่งซื้อ {order_count} รายการ'
        }), 400
    title = period.title
    db.session.delete(period)
    db.session.commit()
    return jsonify({'success': True, 'message': f'ลบรอบ "{title}" เรียบร้อย'})


@oil_sales_bp.route('/oil-sales/admin/api/periods/delete-all', methods=['POST'])
@login_required
def delete_all_periods():
    """Delete all periods that have no orders."""
    if not current_user.has_oil_access:
        return jsonify({'success': False}), 403
    data = request.get_json(silent=True)
    if not data or not data.get('confirm'):
        return jsonify({'success': False, 'message': 'กรุณายืนยันการลบ'}), 400

    # Get periods with orders (to skip)
    periods_with_orders = db.session.query(OilSalesOrder.period_id).distinct().all()
    skip_ids = {r[0] for r in periods_with_orders if r[0]}

    all_periods = OilSalesPeriod.query.all()
    deleted = 0
    skipped = 0
    for p in all_periods:
        if p.id in skip_ids:
            skipped += 1
        else:
            db.session.delete(p)
            deleted += 1

    db.session.commit()
    msg = f'ลบรอบเปิดขาย {deleted} รอบเรียบร้อย'
    if skipped:
        msg += f' (ข้าม {skipped} รอบที่มีคำสั่งซื้อ)'
    return jsonify({'success': True, 'message': msg})


# ============================================================
# Reports
# ============================================================

@oil_sales_bp.route('/oil-sales/admin/report')
@login_required
def report_page():
    """Report page with monthly and yearly summaries."""
    if not current_user.has_oil_access:
        flash_t('flash.access_denied', 'danger')
        return redirect(url_for('main.index'))
    
    year = int(request.args.get('year', datetime.now().year))
    products = OilProduct.query.order_by(OilProduct.order_index).all()
    
    # ── สร้าง columns จากชนิดน้ำมันในแพ็กเกจ (ไม่ใช้ OilProduct) ──
    packages = OilPackage.query.filter_by(is_active=True).order_by(OilPackage.order_index).all()
    oil_types_set = []  # ordered unique oil types
    for pkg in packages:
        try:
            import json as _json_rpt
            items = _json_rpt.loads(pkg.items_json)
        except:
            items = []
        for it in items:
            ot = it.get('oil_type', '')
            if ot and ot not in oil_types_set:
                oil_types_set.append(ot)
    # oil_types_set = ['ถั่วเหลือง', 'ทานตะวัน', 'คาโนล่า'] (derived from packages)
    
    # bottle_products → simple dict list for template (replaces OilProduct-based)
    bottle_products = [{'key': ot, 'name': ot, 'bottle_size': '1 ลิตร'} for ot in oil_types_set]
    box_products = [p for p in products if p.box_enabled]
    
    # --- Monthly Summary ---
    months_th = ['มกราคม', 'กุมภาพันธ์', 'มีนาคม', 'เมษายน', 'พฤษภาคม', 'มิถุนายน',
                 'กรกฎาคม', 'สิงหาคม', 'กันยายน', 'ตุลาคม', 'พฤศจิกายน', 'ธันวาคม']
    
    monthly_data = []
    for month_idx in range(1, 13):
        start = datetime(year, month_idx, 1)
        _, last_day = monthrange(year, month_idx)
        end = datetime(year, month_idx, last_day, 23, 59, 59)
        
        # Orders in this month (paid or received)
        orders = OilSalesOrder.query.filter(
            OilSalesOrder.created_at >= start,
            OilSalesOrder.created_at <= end,
            OilSalesOrder.status.in_(['paid', 'received'])
        ).all()
        
        # Count unique buyers
        buyer_ids = set(o.user_id for o in orders)
        num_buyers = len(buyer_ids)
        
        # Total employees who didn't buy (approximate: total active users - buyers)
        total_employees = User.query.filter_by(is_active=True).count() if orders else 0
        num_not_buy = total_employees - num_buyers if orders else 0
        
        # Total bottles and revenue
        total_bottles_month = 0
        total_revenue = 0
        
        # Per oil-type breakdown (keyed by oil type name)
        product_breakdown = {}
        for ot in oil_types_set:
            product_breakdown[ot] = {'bottles': 0, 'boxes': 0}
        
        for o in orders:
            total_revenue += o.total_amount
            for item in o.items:
                # Match by size_label containing oil type name
                label = item.size_label or ''
                for ot in oil_types_set:
                    if ot in label:
                        bottles = item.quantity_bottles or 0
                        product_breakdown[ot]['bottles'] += bottles
                        total_bottles_month += bottles
                        break
        
        # Calculate boxes = bottles / 12 for each oil type
        for ot in oil_types_set:
            product_breakdown[ot]['boxes'] = product_breakdown[ot]['bottles'] / 12
        total_boxes = total_bottles_month / 12
        
        monthly_data.append({
            'month': months_th[month_idx - 1],
            'num_employees': total_employees if orders else None,
            'num_not_buy': num_not_buy if orders else None,
            'num_buyers': num_buyers if orders else None,
            'total_boxes': total_boxes,
            'total_revenue': total_revenue,
            'product_breakdown': product_breakdown,
            'has_data': len(orders) > 0
        })
    
    # --- Yearly Summary ---
    yearly_start = datetime(year, 1, 1)
    yearly_end = datetime(year, 12, 31, 23, 59, 59)
    
    yearly_orders = OilSalesOrder.query.filter(
        OilSalesOrder.created_at >= yearly_start,
        OilSalesOrder.created_at <= yearly_end,
        OilSalesOrder.status.in_(['paid', 'received'])
    ).all()
    
    yearly_product_data = []
    for p in products:
        total_bottles = 0
        total_boxes = 0
        total_amount = 0
        for o in yearly_orders:
            for item in o.items:
                if item.product_id == p.id:
                    total_bottles += item.quantity_bottles
                    total_boxes += item.quantity_boxes
                    total_amount += item.subtotal
        yearly_product_data.append({
            'name': p.name,
            'bottles_per_box': p.bottles_per_box,
            'price_per_box': p.price_per_box,
            'total_bottles': total_bottles,
            'total_boxes': total_boxes,
            'total_amount': total_amount
        })
    
    yearly_total_buyers = len(set(o.user_id for o in yearly_orders))
    yearly_total_amount = sum(o.total_amount for o in yearly_orders)
    
    # Available years for dropdown
    first_order = OilSalesOrder.query.order_by(OilSalesOrder.created_at.asc()).first()
    min_year = first_order.created_at.year if first_order else year
    available_years = list(range(min_year, datetime.now().year + 1))

    # --- Per-person Bottle Detail (date range or month) ---
    sel_month = int(request.args.get('month', datetime.now().month))
    bottle_start_str = request.args.get('bottle_start', '')
    bottle_end_str = request.args.get('bottle_end', '')
    
    if bottle_start_str and bottle_end_str:
        try:
            b_start = datetime.strptime(bottle_start_str, '%Y-%m-%d')
            b_end = datetime.strptime(bottle_end_str, '%Y-%m-%d').replace(hour=23, minute=59, second=59)
        except:
            b_start = datetime(year, sel_month, 1)
            _, m_last = monthrange(year, sel_month)
            b_end = datetime(year, sel_month, m_last, 23, 59, 59)
    else:
        b_start = datetime(year, sel_month, 1)
        _, m_last = monthrange(year, sel_month)
        b_end = datetime(year, sel_month, m_last, 23, 59, 59)
        bottle_start_str = b_start.strftime('%Y-%m-%d')
        bottle_end_str = b_end.strftime('%Y-%m-%d')

    bottle_orders = OilSalesOrder.query.filter(
        OilSalesOrder.created_at >= b_start,
        OilSalesOrder.created_at <= b_end,
        OilSalesOrder.status.in_(['pending', 'reviewing', 'paid', 'received'])
    ).order_by(OilSalesOrder.created_at).all()

    person_bottle_rows = []
    for o in bottle_orders:
        user = User.query.get(o.user_id)
        if not user:
            continue
        has_bottles = any((item.quantity_bottles or 0) > 0 for item in o.items)
        if not has_bottles:
            continue
        prod_map = {}  # keyed by oil type name
        for item in o.items:
            if (item.quantity_bottles or 0) > 0:
                label = item.size_label or ''
                for ot in oil_types_set:
                    if ot in label:
                        if ot not in prod_map:
                            prod_map[ot] = {'bottles': 0, 'subtotal': 0}
                        prod_map[ot]['bottles'] += item.quantity_bottles
                        prod_map[ot]['subtotal'] += item.subtotal or 0
                        break
        bottle_total = sum(v['subtotal'] for v in prod_map.values())
        person_bottle_rows.append({
            'date': o.created_at.strftime('%d/%m'),
            'employee_id': user.employee_id or '-',
            'name': user.name,
            'dept': user.department or '-',
            'products': prod_map,
            'total': bottle_total
        })

    # Bottle totals per oil type
    bottle_totals = {ot: 0 for ot in oil_types_set}
    bottle_grand = 0
    for row in person_bottle_rows:
        for ot, v in row['products'].items():
            if ot in bottle_totals:
                bottle_totals[ot] += v['bottles']
        bottle_grand += row['total']

    # --- Box date range ---
    box_start_str = request.args.get('box_start', f'{year}-01-01')
    box_end_str = request.args.get('box_end', f'{year}-12-31')
    try:
        box_start = datetime.strptime(box_start_str, '%Y-%m-%d')
        box_end = datetime.strptime(box_end_str, '%Y-%m-%d').replace(hour=23, minute=59, second=59)
    except:
        box_start = datetime(year, 1, 1)
        box_end = datetime(year, 12, 31, 23, 59, 59)
        box_start_str = box_start.strftime('%Y-%m-%d')
        box_end_str = box_end.strftime('%Y-%m-%d')

    # Re-query yearly with date range for boxes
    box_orders = OilSalesOrder.query.filter(
        OilSalesOrder.created_at >= box_start,
        OilSalesOrder.created_at <= box_end,
        OilSalesOrder.status.in_(['paid', 'received'])
    ).all()

    box_product_data = []
    # Aggregate box items by size_label (OilBoxProduct.name)
    box_agg = {}  # size_label -> {total_boxes, total_amount}
    for o in box_orders:
        for item in o.items:
            if item.quantity_boxes and item.quantity_boxes > 0:
                label = item.size_label or 'ไม่ระบุ'
                if label not in box_agg:
                    box_agg[label] = {'total_boxes': 0, 'total_amount': 0, 'unit_price': item.unit_price or 0}
                box_agg[label]['total_boxes'] += item.quantity_boxes
                box_agg[label]['total_amount'] += item.subtotal or (item.quantity_boxes * (item.unit_price or 0))

    # Match with OilBoxProduct for unit info
    all_box_prods = OilBoxProduct.query.filter_by(is_active=True).order_by(OilBoxProduct.order_index).all()
    bp_map = {bp.name: bp for bp in all_box_prods}

    for label, agg in box_agg.items():
        bp = bp_map.get(label)
        box_product_data.append({
            'name': label,
            'unit': bp.unit if bp else 'หีบ',
            'price_per_box': bp.price_per_box if bp else agg['unit_price'],
            'total_boxes': agg['total_boxes'],
            'total_amount': agg['total_amount']
        })

    box_total_buyers = len(set(o.user_id for o in box_orders if any(it.quantity_boxes and it.quantity_boxes > 0 for it in o.items)))
    box_total_amount = sum(pd['total_amount'] for pd in box_product_data)

    return render_template('oil_sales_report.html',
                         year=year,
                         year_thai=year + 543,
                         sel_month=sel_month,
                         products=products,
                         bottle_products=bottle_products,
                         box_products=box_products,
                         monthly_data=monthly_data,
                         yearly_product_data=yearly_product_data,
                         yearly_total_buyers=yearly_total_buyers,
                         yearly_total_amount=yearly_total_amount,
                         available_years=available_years,
                         person_bottle_rows=person_bottle_rows,
                         bottle_totals=bottle_totals,
                         bottle_grand=bottle_grand,
                         bottle_start=bottle_start_str,
                         bottle_end=bottle_end_str,
                         box_start=box_start_str,
                         box_end=box_end_str,
                         box_product_data=box_product_data,
                         box_total_buyers=box_total_buyers,
                         box_total_amount=box_total_amount)


@oil_sales_bp.route('/oil-sales/admin/export-monthly')
@login_required
def export_monthly():
    """Export monthly summary to Excel."""
    if not current_user.has_oil_access:
        return redirect(url_for('main.index'))
    
    year = int(request.args.get('year', datetime.now().year))
    products = OilProduct.query.filter_by(is_active=True).order_by(OilProduct.order_index).all()
    months_th = ['มกราคม', 'กุมภาพันธ์', 'มีนาคม', 'เมษายน', 'พฤษภาคม', 'มิถุนายน',
                 'กรกฎาคม', 'สิงหาคม', 'กันยายน', 'ตุลาคม', 'พฤศจิกายน', 'ธันวาคม']
    
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "รายงานรายเดือน"
    
    # Title
    ws.merge_cells('A1:' + chr(65 + 4 + len(products) * 2) + '1')
    ws['A1'] = f'ตย.รายงานสรุป รายงานการจำหน่ายน้ำมันพืชราคาพิเศษรายเดือน'
    ws['A1'].font = Font(bold=True, size=14, color='1F4E79')
    
    ws.merge_cells('A2:' + chr(65 + 4 + len(products) * 2) + '2')
    ws['A2'] = f'รายงานการจำหน่ายน้ำมันพืชราคาพิเศษรายเดือน'
    ws['A2'].font = Font(size=10, color='1F4E79')
    
    header_fill = PatternFill(start_color='B8CCE4', end_color='B8CCE4', fill_type='solid')
    thin_border = Border(
        left=Side(style='thin'), right=Side(style='thin'),
        top=Side(style='thin'), bottom=Side(style='thin')
    )
    
    # Row 3: Year header
    row = 4
    headers = [f'ปี {year + 543}', 'จำนวนพนักงาน', 'ไม่ซื้อ', 'ซื้อ', 'รวม\nจำนวนหีบ', 'รวม\nจำนวนเงิน']
    for p in products:
        headers.extend([f'{p.name}\nขวด', f'{p.name}\nหีบ'])
    
    for col_idx, h in enumerate(headers, 1):
        cell = ws.cell(row=row, column=col_idx, value=h)
        cell.fill = header_fill
        cell.font = Font(bold=True, size=9)
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        cell.border = thin_border
    
    # Monthly rows
    grand_totals = [0] * (6 + len(products) * 2)
    for month_idx in range(12):
        row += 1
        start = datetime(year, month_idx + 1, 1)
        _, last_day = monthrange(year, month_idx + 1)
        end = datetime(year, month_idx + 1, last_day, 23, 59, 59)
        
        orders = OilSalesOrder.query.filter(
            OilSalesOrder.created_at >= start,
            OilSalesOrder.created_at <= end,
            OilSalesOrder.status.in_(['paid', 'received'])
        ).all()
        
        buyer_ids = set(o.user_id for o in orders)
        total_emp = User.query.filter_by(is_active=True).count() if orders else 0
        
        total_boxes = sum(item.quantity_boxes for o in orders for item in o.items)
        total_rev = sum(o.total_amount for o in orders)
        
        row_data = [months_th[month_idx]]
        if orders:
            row_data.extend([total_emp, total_emp - len(buyer_ids), len(buyer_ids), total_boxes, total_rev])
        else:
            row_data.extend([None, None, None, None, '-'])
        
        for p in products:
            bottles = sum(item.quantity_bottles for o in orders for item in o.items if item.product_id == p.id)
            boxes = sum(item.quantity_boxes for o in orders for item in o.items if item.product_id == p.id)
            if orders:
                row_data.extend([bottles, boxes])
                grand_totals[6 + products.index(p) * 2] += bottles
                grand_totals[6 + products.index(p) * 2 + 1] += boxes
            else:
                row_data.extend([None, None])
        
        if orders:
            grand_totals[1] = total_emp
            grand_totals[4] += total_boxes
            grand_totals[5] += total_rev
        
        for col_idx, val in enumerate(row_data, 1):
            cell = ws.cell(row=row, column=col_idx, value=val)
            cell.border = thin_border
            if col_idx > 1 and val is not None:
                cell.alignment = Alignment(horizontal='center')
            if col_idx == 6 and isinstance(val, (int, float)):
                cell.number_format = '#,##0.00'
    
    # Grand total row
    row += 1
    ws.cell(row=row, column=1, value='รวม').font = Font(bold=True)
    ws.cell(row=row, column=1).border = thin_border
    for col_idx in range(2, len(headers) + 1):
        cell = ws.cell(row=row, column=col_idx, value=grand_totals[col_idx - 1] if grand_totals[col_idx - 1] else None)
        cell.font = Font(bold=True)
        cell.border = thin_border
        cell.alignment = Alignment(horizontal='center')
        if col_idx == 6:
            cell.number_format = '#,##0.00'
    
    # Auto-width
    for col in ws.columns:
        max_len = max((len(str(cell.value or '')) for cell in col), default=0)
        ws.column_dimensions[col[0].column_letter].width = min(max_len + 3, 20)
    
    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return send_file(buffer, as_attachment=True,
                     download_name=f'Oil_Sales_Monthly_{year}.xlsx',
                     mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


@oil_sales_bp.route('/oil-sales/admin/export-yearly')
@login_required
def export_yearly():
    """Export yearly summary to Excel."""
    if not current_user.has_oil_access:
        return redirect(url_for('main.index'))
    
    year = int(request.args.get('year', datetime.now().year))
    products = OilProduct.query.filter_by(is_active=True).order_by(OilProduct.order_index).all()
    
    yearly_start = datetime(year, 1, 1)
    yearly_end = datetime(year, 12, 31, 23, 59, 59)
    
    orders = OilSalesOrder.query.filter(
        OilSalesOrder.created_at >= yearly_start,
        OilSalesOrder.created_at <= yearly_end,
        OilSalesOrder.status.in_(['paid', 'received'])
    ).all()
    
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "รายงานรายปี"
    
    ws.merge_cells('A1:F1')
    ws['A1'] = 'ตย.รายงานสรุป ขายรายปี'
    ws['A1'].font = Font(bold=True, size=14, color='1F4E79')
    
    ws['A2'] = f'สรุปการขายน้ำมันพิเศษปีใหม่ให้พนักงานประจำปี {year + 543}'
    ws['A2'].font = Font(size=10, color='1F4E79')
    
    header_fill = PatternFill(start_color='B8CCE4', end_color='B8CCE4', fill_type='solid')
    thin_border = Border(
        left=Side(style='thin'), right=Side(style='thin'),
        top=Side(style='thin'), bottom=Side(style='thin')
    )
    
    row = 4
    headers = ['ลำดับ', 'รายละเอียด', 'จำนวน', 'หน่วย', '@', 'รวมเป็นเงิน']
    for col_idx, h in enumerate(headers, 1):
        cell = ws.cell(row=row, column=col_idx, value=h)
        cell.fill = header_fill
        cell.font = Font(bold=True, size=10)
        cell.alignment = Alignment(horizontal='center', vertical='center')
        cell.border = thin_border
    
    grand_total = 0
    for idx, p in enumerate(products, 1):
        row += 1
        total_boxes = sum(item.quantity_boxes for o in orders for item in o.items if item.product_id == p.id)
        total_bottles = sum(item.quantity_bottles for o in orders for item in o.items if item.product_id == p.id)
        total_amount = sum(item.subtotal for o in orders for item in o.items if item.product_id == p.id)
        
        desc = f'{p.name} ({p.bottles_per_box} ขวด/หีบ)'
        quantity = total_boxes if total_boxes > 0 else total_bottles
        
        ws.cell(row=row, column=1, value=idx).border = thin_border
        ws.cell(row=row, column=2, value=desc).border = thin_border
        ws.cell(row=row, column=3, value=quantity).border = thin_border
        ws.cell(row=row, column=4, value='หีบ' if total_boxes > 0 else 'ขวด').border = thin_border
        ws.cell(row=row, column=5, value=p.price_per_box if total_boxes > 0 else p.price_per_bottle).border = thin_border
        cell = ws.cell(row=row, column=6, value=total_amount)
        cell.border = thin_border
        cell.number_format = '#,##0.00'
        
        for c in range(1, 7):
            ws.cell(row=row, column=c).alignment = Alignment(horizontal='center' if c != 2 else 'left')
        
        grand_total += total_amount
    
    # Summary row
    row += 2
    total_buyers = len(set(o.user_id for o in orders))
    ws.cell(row=row, column=1, value=f'จำนวนผู้ซื้อทั้งสิ้น {total_buyers} คน').font = Font(bold=True)
    ws.cell(row=row, column=5, value='รวมเป็นเงิน').font = Font(bold=True)
    cell = ws.cell(row=row, column=6, value=grand_total)
    cell.font = Font(bold=True)
    cell.number_format = '#,##0.00'
    
    # Auto-width
    ws.column_dimensions['B'].width = 40
    ws.column_dimensions['F'].width = 15
    
    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return send_file(buffer, as_attachment=True,
                     download_name=f'Oil_Sales_Yearly_{year}.xlsx',
                     mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')


# --- Basic Export ---

@oil_sales_bp.route('/oil-sales/admin/export')
@login_required
def export_orders():
    """Export orders to Excel."""
    if not current_user.has_oil_access:
        return redirect(url_for('main.index'))
    
    status_filter = request.args.get('status', '')
    query = OilSalesOrder.query
    if status_filter and status_filter != 'all':
        query = query.filter_by(status=status_filter)
    orders = query.order_by(OilSalesOrder.created_at.desc()).all()
    
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Oil Orders"
    
    headers = ["No", "Order No", "Employee ID", "Name", "Department", "Status",
               "Total (฿)", "Created", "Paid At", "Received At", "Items"]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill(start_color="F59E0B", end_color="F59E0B", fill_type="solid")
        cell.alignment = Alignment(horizontal='center')
    
    status_map = {'pending': 'รอชำระ', 'paid': 'ชำระแล้ว', 'received': 'รับน้ำมันแล้ว', 'cancelled': 'ยกเลิก'}
    
    for idx, o in enumerate(orders, 1):
        items_str = '; '.join([
            f"{it.product.name if it.product else '?'} x{it.quantity_bottles}ขวด/{it.quantity_boxes}หีบ"
            for it in o.items
        ])
        ws.append([
            idx,
            o.order_no,
            o.user.employee_id if o.user else '',
            o.user.name if o.user else '',
            o.user.department if o.user else '',
            status_map.get(o.status, o.status),
            o.total_amount,
            o.created_at.strftime('%Y-%m-%d %H:%M'),
            o.paid_at.strftime('%Y-%m-%d %H:%M') if o.paid_at else '',
            o.received_at.strftime('%Y-%m-%d %H:%M') if o.received_at else '',
            items_str
        ])
    
    for col in ws.columns:
        max_len = max((len(str(cell.value or '')) for cell in col), default=0)
        ws.column_dimensions[col[0].column_letter].width = min(max_len + 2, 40)
    
    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    
    return send_file(buffer, as_attachment=True,
                     download_name=f'Oil_Sales_Report_{datetime.now().strftime("%Y%m%d")}.xlsx',
                     mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')



# ============================================================
# Pickup Round Routes
# ============================================================

@oil_sales_bp.route('/oil-sales/admin/api/pickup-rounds')
@login_required
def admin_pickup_rounds_api():
    """Get all pickup rounds."""
    if not current_user.has_oil_access:
        return jsonify({'success': False}), 403
    rounds = OilPickupRound.query.order_by(OilPickupRound.pickup_start_date.desc()).all()
    result = []
    for r in rounds:
        result.append({
            'id': r.id,
            'title': r.title,
            'pickup_start_date': r.pickup_start_date.strftime('%Y-%m-%d'),
            'pickup_end_date': r.pickup_end_date.strftime('%Y-%m-%d'),
            'pickup_date_display': r.pickup_start_date.strftime('%d/%m/%Y') + (' - ' + r.pickup_end_date.strftime('%d/%m/%Y') if r.pickup_end_date != r.pickup_start_date else ''),
            'start_time': r.start_time,
            'end_time': r.end_time,
            'location': r.location or '',
            'max_slots': r.max_slots,
            'booked_count': r.booked_count,
            'slots_left': r.slots_left,
            'is_active': r.is_active,
            'period_id': r.period_id,
            'period_title': r.period.title if r.period else ''
        })
    return jsonify({'success': True, 'rounds': result})


@oil_sales_bp.route('/oil-sales/admin/api/pickup-rounds', methods=['POST'])
@login_required
def create_pickup_round():
    """Create a new pickup round."""
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    data = request.get_json(silent=True) or {}
    title = data.get('title', '').strip()
    pickup_start_str = data.get('pickup_start_date', '')
    pickup_end_str = data.get('pickup_end_date', '')
    start_time = data.get('start_time', '08:00')
    end_time = data.get('end_time', '16:00')
    location = data.get('location', '').strip()
    max_slots = int(data.get('max_slots', 0))
    period_id = data.get('period_id') or None

    if not title:
        return jsonify({'success': False, 'message': 'Please specify round title'}), 400
    if not pickup_start_str:
        return jsonify({'success': False, 'message': 'Please specify start date'}), 400
    if not pickup_end_str:
        pickup_end_str = pickup_start_str

    try:
        pickup_start = datetime.strptime(pickup_start_str, '%Y-%m-%d').date()
        pickup_end = datetime.strptime(pickup_end_str, '%Y-%m-%d').date()
    except ValueError:
        return jsonify({'success': False, 'message': 'Invalid date format'}), 400

    r = OilPickupRound(
        title=title,
        pickup_start_date=pickup_start,
        pickup_end_date=pickup_end,
        start_time=start_time,
        end_time=end_time,
        location=location,
        max_slots=max_slots,
        period_id=int(period_id) if period_id else None,
        is_active=True
    )
    db.session.add(r)
    db.session.commit()

    log_action('oil_sales.pickup_round_created', 'OilPickupRound', r.id, {
        'title': r.title, 'start_date': str(r.pickup_start_date), 'end_date': str(r.pickup_end_date)
    })

    return jsonify({'success': True, 'message': f'Created round "{title}" successfully', 'id': r.id})


@oil_sales_bp.route('/oil-sales/admin/api/pickup-rounds/<int:round_id>', methods=['PUT'])
@login_required
def update_pickup_round(round_id):
    """Update a pickup round."""
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    r = OilPickupRound.query.get_or_404(round_id)
    data = request.get_json(silent=True) or {}

    if 'title' in data:
        r.title = data['title'].strip()
    if 'pickup_start_date' in data:
        try:
            r.pickup_start_date = datetime.strptime(data['pickup_start_date'], '%Y-%m-%d').date()
        except ValueError:
            return jsonify({'success': False, 'message': 'Invalid start date format'}), 400
    if 'pickup_end_date' in data:
        try:
            r.pickup_end_date = datetime.strptime(data['pickup_end_date'], '%Y-%m-%d').date()
        except ValueError:
            return jsonify({'success': False, 'message': 'Invalid end date format'}), 400
    if 'start_time' in data:
        r.start_time = data['start_time']
    if 'end_time' in data:
        r.end_time = data['end_time']
    if 'location' in data:
        r.location = data['location'].strip()
    if 'max_slots' in data:
        r.max_slots = int(data['max_slots'])
    if 'is_active' in data:
        r.is_active = bool(data['is_active'])
    if 'period_id' in data:
        r.period_id = int(data['period_id']) if data['period_id'] else None

    db.session.commit()

    log_action('oil_sales.pickup_round_updated', 'OilPickupRound', r.id, {
        'title': r.title
    })

    return jsonify({'success': True, 'message': f'Updated round "{r.title}" successfully'})


@oil_sales_bp.route('/oil-sales/admin/api/pickup-rounds/<int:round_id>', methods=['DELETE'])
@login_required
def delete_pickup_round(round_id):
    """Delete a pickup round."""
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    r = OilPickupRound.query.get_or_404(round_id)

    assigned_count = OilSalesOrder.query.filter_by(pickup_round_id=r.id).count()
    if assigned_count > 0:
        return jsonify({
            'success': False,
            'message': f'Cannot delete: {assigned_count} orders assigned to this round'
        }), 400

    title = r.title
    db.session.delete(r)
    db.session.commit()

    log_action('oil_sales.pickup_round_deleted', 'OilPickupRound', round_id, {
        'title': title
    })

    return jsonify({'success': True, 'message': f'Deleted round "{title}" successfully'})


# ---- User-facing pickup round routes ----

@oil_sales_bp.route('/oil-sales/api/pickup-rounds')
@login_required
def user_pickup_rounds_api():
    """List available pickup rounds for user selection."""
    from datetime import date
    today = date.today()
    rounds = OilPickupRound.query.filter(
        OilPickupRound.is_active == True,
        OilPickupRound.pickup_end_date >= today
    ).order_by(OilPickupRound.pickup_start_date, OilPickupRound.start_time).all()

    result = []
    for r in rounds:
        slots_left = r.slots_left
        result.append({
            'id': r.id,
            'title': r.title,
            'pickup_date': r.pickup_start_date.strftime('%d/%m/%Y') + (' - ' + r.pickup_end_date.strftime('%d/%m/%Y') if r.pickup_end_date != r.pickup_start_date else ''),
            'start_time': r.start_time,
            'end_time': r.end_time,
            'location': r.location or '',
            'max_slots': r.max_slots,
            'booked_count': r.booked_count,
            'slots_left': slots_left,
            'is_full': slots_left == 0
        })
    return jsonify({'success': True, 'rounds': result})


@oil_sales_bp.route('/oil-sales/api/select-pickup-round/<int:order_id>', methods=['POST'])
@login_required
def select_pickup_round(order_id):
    """User selects a pickup round for their order."""
    order = OilSalesOrder.query.get_or_404(order_id)

    if order.user_id != current_user.id:
        return jsonify({'success': False, 'message': 'Access denied'}), 403

    if order.status not in ('pending', 'paid'):
        return jsonify({'success': False, 'message': 'Cannot select round in this status'}), 400

    data = request.get_json(silent=True) or {}
    round_id = data.get('round_id')

    if not round_id:
        return jsonify({'success': False, 'message': 'Please select a round'}), 400

    pickup_round = OilPickupRound.query.get(round_id)
    if not pickup_round:
        return jsonify({'success': False, 'message': 'Round not found'}), 404

    if not pickup_round.is_active:
        return jsonify({'success': False, 'message': 'This round is closed'}), 400

    from datetime import date
    if pickup_round.pickup_end_date < date.today():
        return jsonify({'success': False, 'message': 'This round has passed'}), 400

    if pickup_round.max_slots > 0 and pickup_round.slots_left <= 0:
        return jsonify({'success': False, 'message': 'This round is full'}), 400

    order.pickup_round_id = pickup_round.id
    db.session.commit()

    log_action('oil_sales.pickup_round_selected', 'OilSalesOrder', order.id, {
        'order_no': order.order_no,
        'round_title': pickup_round.title,
        'round_start_date': str(pickup_round.pickup_start_date),
        'round_end_date': str(pickup_round.pickup_end_date)
    })

    date_display = pickup_round.pickup_start_date.strftime('%d/%m/%Y')
    if pickup_round.pickup_end_date != pickup_round.pickup_start_date:
        date_display += ' - ' + pickup_round.pickup_end_date.strftime('%d/%m/%Y')

    return jsonify({
        'success': True,
        'message': f'Selected pickup round "{pickup_round.title}" ({date_display})',
        'pickup_round': {
            'id': pickup_round.id,
            'title': pickup_round.title,
            'date': date_display,
            'start_time': pickup_round.start_time,
            'end_time': pickup_round.end_time,
            'location': pickup_round.location or ''
        }
    })


# ==============================================================
# Staff Scanner (No Login Required)
# ==============================================================

@oil_sales_bp.route('/oil-sales/staff-scan/<token>')
def staff_scan_page(token):
    scanner = OilSalesStaffScanner.query.filter_by(token=token).first()
    if not scanner:
        return render_template('oil_sales_staff_scan.html', error='link_not_found'), 404
    if not scanner.is_active:
        return render_template('oil_sales_staff_scan.html', error='link_disabled', scanner_name=scanner.name)
    if scanner.expires_at and datetime.now() > scanner.expires_at:
        return render_template('oil_sales_staff_scan.html', error='link_expired', scanner_name=scanner.name)
    return render_template('oil_sales_staff_scan.html', scanner=scanner, error=None)


@oil_sales_bp.route('/oil-sales/staff-scan/<token>/api/lookup', methods=['POST'])
def staff_scan_lookup(token):
    import re
    scanner = OilSalesStaffScanner.query.filter_by(token=token).first()
    if not scanner:
        return jsonify({'success': False, 'message': 'Link invalid'}), 404
    if not scanner.is_active:
        return jsonify({'success': False, 'message': 'Link disabled'}), 403
    if scanner.expires_at and datetime.now() > scanner.expires_at:
        return jsonify({'success': False, 'message': 'Link expired'}), 403

    data = request.get_json(silent=True) or {}
    qr_token = data.get('token', '').strip()
    if not qr_token:
        return jsonify({'success': False, 'message': 'No QR data'}), 400

    url_match = re.search(r'verify-pickup/([a-f0-9]+)', qr_token, re.IGNORECASE)
    if url_match:
        qr_token = url_match.group(1)

    order = OilSalesOrder.query.filter_by(pickup_token=qr_token).first()
    if not order:
        return jsonify({'success': False, 'message': 'QR Code invalid or already used'}), 404
    if order.status == 'received':
        return jsonify({'success': False, 'message': 'Order already received'}), 400
    if order.status != 'paid':
        return jsonify({'success': False, 'message': f'Invalid status: {order.status}'}), 400
    if order.pickup_token_expires and datetime.now() > order.pickup_token_expires:
        return jsonify({'success': False, 'message': 'QR Code expired'}), 400

    # Lookup only - don't confirm
    buyer = User.query.get(order.user_id)
    items_list = []
    for item in order.items:
        product = OilProduct.query.get(item.product_id)
        items_list.append({
            'product_name': product.name if product else 'Unknown',
            'quantity_bottles': item.quantity_bottles,
            'quantity_boxes': item.quantity_boxes,
            'subtotal': item.subtotal
        })

    return jsonify({
        'success': True,
        'order': {
            'id': order.id,
            'order_no': order.order_no,
            'buyer_name': buyer.name if buyer else 'Unknown',
            'buyer_department': getattr(buyer, 'department', '') or '',
            'items': items_list,
            'total': order.total_amount,
            'created_at': order.created_at.strftime('%d/%m/%Y %H:%M') if order.created_at else '',
            'paid_at': order.paid_at.strftime('%d/%m/%Y %H:%M') if order.paid_at else ''
        }
    })




@oil_sales_bp.route('/oil-sales/staff-scan/<token>/api/confirm', methods=['POST'])
def staff_scan_confirm(token):
    scanner = OilSalesStaffScanner.query.filter_by(token=token).first()
    if not scanner:
        return jsonify({'success': False, 'message': 'Link invalid'}), 404
    if not scanner.is_active:
        return jsonify({'success': False, 'message': 'Link disabled'}), 403

    data = request.get_json(silent=True) or {}
    order_id = data.get('order_id')
    if not order_id:
        return jsonify({'success': False, 'message': 'Missing order_id'}), 400

    order = OilSalesOrder.query.get(order_id)
    if not order:
        return jsonify({'success': False, 'message': 'Order not found'}), 404
    if order.status == 'received':
        return jsonify({'success': False, 'message': 'Already received'}), 400
    if order.status != 'paid':
        return jsonify({'success': False, 'message': f'Invalid status: {order.status}'}), 400

    order.status = 'received'
    order.received_at = datetime.now()
    order.received_confirmed_by_staff = scanner.name
    order.pickup_token = None

    scanner.last_used_at = datetime.now()
    scanner.scan_count = (scanner.scan_count or 0) + 1
    db.session.commit()

    buyer = User.query.get(order.user_id)
    items_list = []
    for item in order.items:
        product = OilProduct.query.get(item.product_id)
        items_list.append({
            'product_name': product.name if product else 'Unknown',
            'quantity_bottles': item.quantity_bottles,
            'quantity_boxes': item.quantity_boxes,
            'subtotal': item.subtotal
        })

    return jsonify({
        'success': True,
        'message': 'Confirmed!',
        'order': {
            'id': order.id,
            'order_no': order.order_no,
            'buyer_name': buyer.name if buyer else 'Unknown',
            'buyer_department': getattr(buyer, 'department', '') or '',
            'buyer_employee_id': getattr(buyer, 'employee_id', '') or '',
            'items': items_list,
            'total': order.total_amount,
            'created_at': order.created_at.strftime('%d/%m/%Y %H:%M') if order.created_at else '',
            'paid_at': order.paid_at.strftime('%d/%m/%Y %H:%M') if order.paid_at else '',
            'received_at': order.received_at.strftime('%d/%m/%Y %H:%M') if order.received_at else '',
            'scanned_by': scanner.name,
            'slip_image_url': url_for('static', filename=order.slip_image_path) if order.slip_image_path else None
        }
    })


# ==============================================================
# Admin: Staff Scanner CRUD
# ==============================================================

@oil_sales_bp.route('/oil-sales/admin/api/staff-scanners', methods=['GET'])
@login_required
def list_staff_scanners():
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    scanners = OilSalesStaffScanner.query.order_by(OilSalesStaffScanner.created_at.desc()).all()
    return jsonify({
        'success': True,
        'scanners': [{
            'id': s.id,
            'name': s.name,
            'token': s.token,
            'is_active': s.is_active,
            'expires_at': s.expires_at.strftime('%Y-%m-%d') if s.expires_at else None,
            'note': s.note or '',
            'created_at': s.created_at.strftime('%d/%m/%Y %H:%M') if s.created_at else '',
            'created_by_name': s.creator.name if s.creator else '',
            'last_used_at': s.last_used_at.strftime('%d/%m/%Y %H:%M') if s.last_used_at else 'N/A',
            'scan_count': s.scan_count or 0,
            'link': url_for('oil_sales_bp.staff_scan_page', token=s.token, _external=True)
        } for s in scanners]
    })


@oil_sales_bp.route('/oil-sales/admin/api/staff-scanners', methods=['POST'])
@login_required
def create_staff_scanner():
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    data = request.get_json(silent=True) or {}
    name = data.get('name', '').strip()
    if not name:
        return jsonify({'success': False, 'message': 'Name required'}), 400

    token = uuid.uuid4().hex[:16]
    expires_at = None
    if data.get('expires_at'):
        try:
            expires_at = datetime.strptime(data['expires_at'], '%Y-%m-%d')
        except ValueError:
            pass

    scanner = OilSalesStaffScanner(
        name=name, token=token, is_active=True,
        expires_at=expires_at,
        note=data.get('note', '').strip() or None,
        created_by=current_user.id
    )
    db.session.add(scanner)
    db.session.commit()

    return jsonify({
        'success': True,
        'message': f'Created scanner for "{name}"',
        'scanner': {
            'id': scanner.id, 'name': scanner.name, 'token': scanner.token,
            'link': url_for('oil_sales_bp.staff_scan_page', token=scanner.token, _external=True)
        }
    })


@oil_sales_bp.route('/oil-sales/admin/api/staff-scanners/<int:sid>', methods=['PUT'])
@login_required
def update_staff_scanner(sid):
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    scanner = OilSalesStaffScanner.query.get_or_404(sid)
    data = request.get_json(silent=True) or {}
    if 'name' in data:
        scanner.name = data['name'].strip()
    if 'is_active' in data:
        scanner.is_active = bool(data['is_active'])
    if 'note' in data:
        scanner.note = data['note'].strip() or None
    if 'expires_at' in data:
        if data['expires_at']:
            try:
                scanner.expires_at = datetime.strptime(data['expires_at'], '%Y-%m-%d')
            except ValueError:
                pass
        else:
            scanner.expires_at = None
    db.session.commit()
    return jsonify({'success': True, 'message': f'Updated "{scanner.name}"'})


@oil_sales_bp.route('/oil-sales/admin/api/staff-scanners/<int:sid>', methods=['DELETE'])
@login_required
def delete_staff_scanner(sid):
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403
    scanner = OilSalesStaffScanner.query.get_or_404(sid)
    name = scanner.name
    db.session.delete(scanner)
    db.session.commit()
    return jsonify({'success': True, 'message': f'Deleted "{name}"'})


# ============================================================
# Admin Manual Oil Receive — /oil-sales/admin/manual-receive
# ============================================================

@oil_sales_bp.route('/oil-sales/admin/manual-receive')
@login_required
def admin_manual_receive():
    """Admin page for manually confirming oil receipt for users."""
    if not current_user.has_oil_access:
        flash_t('flash.access_denied', 'danger')
        return redirect(url_for('main.index'))
    return render_template('admin_oil_manual_receive.html')


@oil_sales_bp.route('/oil-sales/admin/api/manual-receive/search-users')
@login_required
def manual_receive_search_users():
    """Search users by name or employee ID for manual receive."""
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403

    q = request.args.get('q', '').strip()
    if len(q) < 1:
        return jsonify({'success': True, 'users': []})

    users = User.query.filter(
        User.is_active == True,
        db.or_(
            User.name.ilike(f'%{q}%'),
            User.employee_id.ilike(f'%{q}%'),
            User.department.ilike(f'%{q}%'),
        )
    ).order_by(User.name).limit(20).all()

    result = []
    for u in users:
        pending_count = OilSalesOrder.query.filter(
            OilSalesOrder.user_id == u.id,
            OilSalesOrder.status.in_(['pending', 'reviewing', 'paid'])
        ).count()
        result.append({
            'id': u.id,
            'name': u.name,
            'employee_id': u.employee_id,
            'department': u.department or '',
            'job_title': u.job_title or '',
            'profile_picture': url_for('static', filename=u.profile_picture) if u.profile_picture else None,
            'pending_orders': pending_count,
        })
    return jsonify({'success': True, 'users': result})


@oil_sales_bp.route('/oil-sales/admin/api/manual-receive/user-orders/<int:user_id>')
@login_required
def manual_receive_user_orders(user_id):
    """Get all non-received orders for a specific user."""
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403

    user = User.query.get_or_404(user_id)
    orders = OilSalesOrder.query.filter(
        OilSalesOrder.user_id == user_id,
        OilSalesOrder.status.in_(['pending', 'reviewing', 'paid'])
    ).order_by(OilSalesOrder.created_at.desc()).all()

    THAI_MONTHS = {
        'January': 'มกราคม', 'February': 'กุมภาพันธ์', 'March': 'มีนาคม',
        'April': 'เมษายน', 'May': 'พฤษภาคม', 'June': 'มิถุนายน',
        'July': 'กรกฎาคม', 'August': 'สิงหาคม', 'September': 'กันยายน',
        'October': 'ตุลาคม', 'November': 'พฤศจิกายน', 'December': 'ธันวาคม',
    }

    result = []
    for o in orders:
        items = []
        for it in o.items:
            items.append({
                'product_name': it.product.name if it.product else (it.size_label or '-'),
                'size_label': it.size_label or '',
                'quantity_bottles': it.quantity_bottles or 0,
                'quantity_boxes': it.quantity_boxes or 0,
                'subtotal': it.subtotal or 0,
            })
        has_boxes = any((it.quantity_boxes or 0) > 0 for it in o.items)
        order_type = 'box' if has_boxes else 'package'
        period_title = o.period.title if o.period else '—'
        if o.created_at:
            eng_month = o.created_at.strftime('%B')
            thai_month = THAI_MONTHS.get(eng_month, eng_month)
            buddhist_year = o.created_at.year + 543
            month_label_thai = f'{thai_month} {buddhist_year}'
        else:
            month_label_thai = '—'

        result.append({
            'id': o.id,
            'order_no': o.order_no,
            'status': o.status,
            'total_amount': o.total_amount or 0,
            'order_type': order_type,
            'package_name': o.package.name if o.package else None,
            'period_title': period_title,
            'month_label': month_label_thai,
            'created_at': o.created_at.strftime('%d/%m/%Y %H:%M') if o.created_at else '—',
            'paid_at': o.paid_at.strftime('%d/%m/%Y %H:%M') if o.paid_at else None,
            'slip_image_url': url_for('static', filename=o.slip_image_path) if o.slip_image_path else None,
            'items': items,
        })

    user_data = {
        'id': user.id,
        'name': user.name,
        'employee_id': user.employee_id,
        'department': user.department or '',
        'job_title': user.job_title or '',
        'profile_picture': url_for('static', filename=user.profile_picture) if user.profile_picture else None,
    }
    return jsonify({'success': True, 'user': user_data, 'orders': result})


@oil_sales_bp.route('/oil-sales/admin/api/manual-receive/confirm/<int:order_id>', methods=['POST'])
@login_required
def admin_manual_confirm_receive(order_id):
    """Admin manually confirms oil receipt for any pending/paid order."""
    if not current_user.has_oil_access:
        return jsonify({'success': False, 'message': 'Access denied'}), 403

    order = OilSalesOrder.query.get_or_404(order_id)

    if order.status == 'received':
        return jsonify({'success': False, 'message': 'คำสั่งซื้อนี้ถูกยืนยันรับน้ำมันไปแล้ว'}), 400
    if order.status == 'cancelled':
        return jsonify({'success': False, 'message': 'ไม่สามารถยืนยันรับน้ำมันได้ — คำสั่งซื้อถูกยกเลิกแล้ว'}), 400

    data = request.get_json(silent=True) or {}
    note = data.get('note', '').strip()

    old_status = order.status
    order.status = 'received'
    order.received_at = datetime.now()
    order.received_confirmed_by = current_user.id
    order.received_confirmed_by_staff = f'[Manual:{current_user.name}] {note}' if note else f'[Manual:{current_user.name}]'

    db.session.commit()

    log_action('oil_sales.manual_received_confirmed', 'OilSalesOrder', order.id, {
        'order_no': order.order_no,
        'old_status': old_status,
        'confirmed_by': current_user.name,
        'user_name': order.user.name if order.user else 'N/A',
        'note': note,
    })

    return jsonify({
        'success': True,
        'message': f'ยืนยันรับน้ำมันสำเร็จ — {order.order_no}',
    })
