"""Uniform catalog seed, size charts, packages, and Excel import."""
from __future__ import annotations

import io
import json
import os
import re
from datetime import datetime

from sqlalchemy import or_

from app import db
from app.models import (
    User, UniformCampaign, UniformProduct, UniformVariant, UniformPackage,
    UniformPackageItem, UniformSizeProfile, UniformSizeHistory, UniformOrder, UniformOrderItem,
)

POLO_MEN_SIZES = ['XS', 'S', 'M', 'L', 'XL', '2XL', '3XL', '4XL', '5XL']
POLO_WOMEN_SIZES = ['XS', 'S', 'M', 'L', 'XL', '2XL', '3XL', '4XL', '5XL', '6XL']
SET_SIZES = ['XS', 'S', 'M', 'L', 'XL', '2XL', '3XL', '4XL']
WAIST_SIZES = [str(n) for n in range(29, 50)]
FEMALE_PANT_SIZES = ['SS', 'S', 'M', 'L', 'XL', '2XL', 'SP']

POLO_CHART_MEN = [
    {'size': 'XS', 'chest': '88–92', 'length': '64'},
    {'size': 'S', 'chest': '92–96', 'length': '66'},
    {'size': 'M', 'chest': '96–100', 'length': '68'},
    {'size': 'L', 'chest': '100–104', 'length': '70'},
    {'size': 'XL', 'chest': '104–110', 'length': '72'},
    {'size': '2XL', 'chest': '110–116', 'length': '74'},
    {'size': '3XL', 'chest': '116–122', 'length': '76'},
    {'size': '4XL', 'chest': '122–128', 'length': '78'},
    {'size': '5XL', 'chest': '128–134', 'length': '80'},
]
POLO_CHART_WOMEN = [
    {'size': 'XS', 'chest': '80–84', 'length': '58'},
    {'size': 'S', 'chest': '84–88', 'length': '60'},
    {'size': 'M', 'chest': '88–92', 'length': '62'},
    {'size': 'L', 'chest': '92–96', 'length': '64'},
    {'size': 'XL', 'chest': '96–102', 'length': '66'},
    {'size': '2XL', 'chest': '102–108', 'length': '68'},
    {'size': '3XL', 'chest': '108–114', 'length': '70'},
    {'size': '4XL', 'chest': '114–120', 'length': '72'},
    {'size': '5XL', 'chest': '120–126', 'length': '74'},
    {'size': '6XL', 'chest': '126–132', 'length': '76'},
]

CATALOG = [
    {
        'sku': 'UF-POLO-M', 'slug': 'polo-men', 'name': 'เสื้อโปโลชาย',
        'category': 'shirt', 'gender': 'male', 'style': 'polo',
        'eligible_group': 'all', 'counts_as': 'shirt', 'shirt_units': 1, 'pants_units': 0,
        'size_mode': 'single', 'is_featured': True, 'sort_order': 10,
        'accent_color': '#1e3a5f', 'icon': 'fas fa-shirt',
        'fabric_info': 'ผ้าโปโลปักโลโก้บริษัท',
        'care_notes': 'ซักเครื่องได้ อุณหภูมิไม่เกิน 40°C · ห้ามฟอกขาว',
        'description': 'เสื้อโปโลเครื่องแบบพนักงานชาย ใส่สบาย ระบายอากาศดี ปักโลโก้บริษัทที่อกซ้าย',
        'sizes': POLO_MEN_SIZES, 'chart': POLO_CHART_MEN,
    },
    {
        'sku': 'UF-POLO-W', 'slug': 'polo-women', 'name': 'เสื้อโปโลหญิง',
        'category': 'shirt', 'gender': 'female', 'style': 'polo',
        'eligible_group': 'all', 'counts_as': 'shirt', 'shirt_units': 1, 'pants_units': 0,
        'size_mode': 'single', 'is_featured': True, 'sort_order': 20,
        'accent_color': '#9a3412', 'icon': 'fas fa-shirt',
        'fabric_info': 'ผ้าโปโลทรงหญิง ปักโลโก้บริษัท',
        'care_notes': 'ซักเครื่องได้ อุณหภูมิไม่เกิน 40°C · ห้ามฟอกขาว',
        'description': 'เสื้อโปโลเครื่องแบบพนักงานหญิง ทรงเข้ารูปพอดี ปักโลโก้บริษัทที่อกซ้าย',
        'sizes': POLO_WOMEN_SIZES, 'chart': POLO_CHART_WOMEN,
    },
    {
        'sku': 'UF-SAFARI', 'slug': 'safari-set', 'name': 'ชุดซาฟารี',
        'category': 'set', 'gender': 'unisex', 'style': 'safari',
        'eligible_group': 'office_jl5', 'counts_as': 'both', 'shirt_units': 1, 'pants_units': 1,
        'size_mode': 'set', 'is_featured': True, 'sort_order': 30,
        'accent_color': '#365314', 'icon': 'fas fa-user-tie',
        'fabric_info': 'ชุดซาฟารีเสื้อ+กางเกง สำหรับสายสำนักงาน และสายโรงงาน JL 5 ขึ้นไป',
        'care_notes': 'แนะนำซักแห้งหรือซักเครื่องโหมดอ่อนโยน',
        'description': 'ชุดซาฟารีเครื่องแบบสุภาพ ประกอบด้วยเสื้อและกางเกงในเซ็ตเดียวกัน สำหรับสายสำนักงานและสายโรงงาน JL 5 ขึ้นไป',
        'sizes': SET_SIZES, 'extra_sizes': WAIST_SIZES,
    },
    {
        'sku': 'UF-JUMP', 'slug': 'jump-set', 'name': 'ชุดเอวจั๊ม',
        'category': 'set', 'gender': 'unisex', 'style': 'jump',
        'eligible_group': 'factory_jl1_4', 'counts_as': 'both', 'shirt_units': 1, 'pants_units': 1,
        'size_mode': 'set', 'is_featured': True, 'sort_order': 40,
        'accent_color': '#0f766e', 'icon': 'fas fa-helmet-safety',
        'fabric_info': 'ชุดเอวจั๊มเสื้อ+กางเกง สำหรับสายโรงงาน JL 1–4',
        'care_notes': 'ซักเครื่องได้ · เหมาะกับงานโรงงาน',
        'description': 'ชุดเอวจั๊มสำหรับพนักงานสายโรงงาน JL 1–4 ใส่คล่อง ทนทาน เหมาะกับงานปฏิบัติการ',
        'sizes': SET_SIZES, 'extra_sizes': WAIST_SIZES,
    },
    {
        'sku': 'UF-VEST', 'slug': 'vestpoint-set', 'name': 'ชุดเวสปอยท์',
        'category': 'set', 'gender': 'unisex', 'style': 'vestpoint',
        'eligible_group': 'factory_jl1_4', 'counts_as': 'both', 'shirt_units': 1, 'pants_units': 1,
        'size_mode': 'set', 'is_featured': False, 'sort_order': 50,
        'accent_color': '#1d4ed8', 'icon': 'fas fa-vest',
        'fabric_info': 'ชุดเวสปอยท์เสื้อ+กางเกง สำหรับสายโรงงาน JL 1–4',
        'care_notes': 'ซักเครื่องได้',
        'description': 'ชุดเวสปอยท์ทางเลือกสำหรับสายโรงงาน JL 1–4 นับเป็นทั้งเสื้อและกางเกงในโควต้าชุดฟอร์ม',
        'sizes': SET_SIZES, 'extra_sizes': WAIST_SIZES,
    },
    {
        'sku': 'UF-COVER', 'slug': 'coverall', 'name': 'ชุดหมี',
        'category': 'set', 'gender': 'unisex', 'style': 'coverall',
        'eligible_group': 'factory_jl1_4', 'counts_as': 'both', 'shirt_units': 1, 'pants_units': 1,
        'size_mode': 'single', 'is_featured': False, 'sort_order': 60,
        'accent_color': '#334155', 'icon': 'fas fa-person-digging',
        'fabric_info': 'ชุดหมีชิ้นเดียว คลุมทั้งตัว',
        'care_notes': 'ซักเครื่องได้ · ห้ามใช้สารฟอกขาว',
        'description': 'ชุดหมีสำหรับงานโรงงาน ชิ้นเดียวคลุมทั้งตัว ทนทาน ง่ายต่อการสวมใส่',
        'sizes': SET_SIZES,
    },
    {
        'sku': 'UF-SLACK', 'slug': 'slack-pants', 'name': 'กางเกงสแล็ค',
        'category': 'pants', 'gender': 'unisex', 'style': 'slack',
        'eligible_group': 'all', 'counts_as': 'pants', 'shirt_units': 0, 'pants_units': 1,
        'size_mode': 'waist', 'is_featured': False, 'sort_order': 70,
        'accent_color': '#44403c', 'icon': 'fas fa-socks',
        'fabric_info': 'กางเกงสแล็คสุภาพ ใช้คู่กับเสื้อโปโลหรือชุดซาฟารี',
        'care_notes': 'แนะนำรีดไอน้ำ · ซักเครื่องโหมดอ่อนโยน',
        'description': 'กางเกงสแล็คเครื่องแบบ ตัดเย็บสุภาพ ใช้เติมโควต้ากางเกงตามรูปแบบที่เลือก',
        'sizes': WAIST_SIZES,
    },
    {
        'sku': 'UF-P-NP-TK', 'slug': 'pants-men-no-pleat-thick',
        'name': 'กางเกงสำนักงานชาย ไม่จีบ ผ้าหนา',
        'category': 'pants', 'gender': 'male', 'style': 'office_pants',
        'fabric': 'thick', 'pleat': 'none',
        'eligible_group': 'all', 'counts_as': 'pants', 'shirt_units': 0, 'pants_units': 1,
        'size_mode': 'waist', 'is_featured': True, 'sort_order': 80,
        'accent_color': '#1e293b', 'icon': 'fas fa-person',
        'needs_hemming': True,
        'fabric_info': 'ผ้าหนา ไม่จีบ — นิยมที่สุดจากการสำรวจปี 2026',
        'care_notes': 'ตัดขากางเกงได้ (คิดค่าตัด 30 บาท/ตัว)',
        'description': 'กางเกงสำนักงานชาย ไม่จีบ ผ้าหนา เลือกไซซ์ตามเอว รองรับค่าตัดขากางเกง',
        'sizes': WAIST_SIZES,
    },
    {
        'sku': 'UF-P-NP-TN', 'slug': 'pants-men-no-pleat-thin',
        'name': 'กางเกงสำนักงานชาย ไม่จีบ ผ้าบาง',
        'category': 'pants', 'gender': 'male', 'style': 'office_pants',
        'fabric': 'thin', 'pleat': 'none',
        'eligible_group': 'all', 'counts_as': 'pants', 'shirt_units': 0, 'pants_units': 1,
        'size_mode': 'waist', 'is_featured': False, 'sort_order': 90,
        'accent_color': '#475569', 'icon': 'fas fa-person',
        'needs_hemming': True,
        'fabric_info': 'ผ้าบาง ไม่จีบ ใส่สบายในอากาศร้อน',
        'care_notes': 'ตัดขากางเกงได้ (คิดค่าตัด 30 บาท/ตัว)',
        'description': 'กางเกงสำนักงานชาย ไม่จีบ ผ้าบาง เบา สบาย เลือกไซซ์ตามเอว',
        'sizes': WAIST_SIZES,
    },
    {
        'sku': 'UF-P-PL-TN', 'slug': 'pants-men-pleat-thin',
        'name': 'กางเกงสำนักงานชาย มีจีบ ผ้าบาง',
        'category': 'pants', 'gender': 'male', 'style': 'office_pants',
        'fabric': 'thin', 'pleat': 'pleated',
        'eligible_group': 'all', 'counts_as': 'pants', 'shirt_units': 0, 'pants_units': 1,
        'size_mode': 'waist', 'is_featured': False, 'sort_order': 100,
        'accent_color': '#57534e', 'icon': 'fas fa-person',
        'needs_hemming': True,
        'fabric_info': 'ผ้าบาง มีจีบ ให้พื้นที่สะโพกมากขึ้น',
        'care_notes': 'ตัดขากางเกงได้ (คิดค่าตัด 30 บาท/ตัว)',
        'description': 'กางเกงสำนักงานชาย มีจีบ ผ้าบาง เหมาะกับผู้ที่ต้องการความหลวมบริเวณสะโพก',
        'sizes': WAIST_SIZES,
    },
    {
        'sku': 'UF-P-PL-TK', 'slug': 'pants-men-pleat-thick',
        'name': 'กางเกงสำนักงานชาย มีจีบ ผ้าหนา',
        'category': 'pants', 'gender': 'male', 'style': 'office_pants',
        'fabric': 'thick', 'pleat': 'pleated',
        'eligible_group': 'all', 'counts_as': 'pants', 'shirt_units': 0, 'pants_units': 1,
        'size_mode': 'waist', 'is_featured': False, 'sort_order': 110,
        'accent_color': '#292524', 'icon': 'fas fa-person',
        'needs_hemming': True,
        'fabric_info': 'ผ้าหนา มีจีบ ทรงสุภาพคลาสสิก',
        'care_notes': 'ตัดขากางเกงได้ (คิดค่าตัด 30 บาท/ตัว)',
        'description': 'กางเกงสำนักงานชาย มีจีบ ผ้าหนา ทรงสุภาพ ทนทาน',
        'sizes': WAIST_SIZES,
    },
    {
        'sku': 'UF-P-W1', 'slug': 'pants-women-1btn',
        'name': 'กางเกงหญิง กระดุม 1 เม็ด',
        'category': 'pants', 'gender': 'female', 'style': 'female_pants',
        'button_count': 1,
        'eligible_group': 'all', 'counts_as': 'pants', 'shirt_units': 0, 'pants_units': 1,
        'size_mode': 'female', 'is_featured': True, 'sort_order': 120,
        'accent_color': '#9f1239', 'icon': 'fas fa-person-dress',
        'fabric_info': 'กางเกงสุภาพหญิง เอวกระดุม 1 เม็ด',
        'care_notes': 'ซักเครื่องโหมดอ่อนโยน · รีดไอน้ำ',
        'description': 'กางเกงเครื่องแบบพนักงานหญิง กระดุม 1 เม็ด ไซซ์ SS ถึง 2XL และ SP',
        'sizes': FEMALE_PANT_SIZES,
    },
    {
        'sku': 'UF-P-W2', 'slug': 'pants-women-2btn',
        'name': 'กางเกงหญิง กระดุม 2 เม็ด',
        'category': 'pants', 'gender': 'female', 'style': 'female_pants',
        'button_count': 2,
        'eligible_group': 'all', 'counts_as': 'pants', 'shirt_units': 0, 'pants_units': 1,
        'size_mode': 'female', 'is_featured': False, 'sort_order': 130,
        'accent_color': '#be185d', 'icon': 'fas fa-person-dress',
        'fabric_info': 'กางเกงสุภาพหญิง เอวกระดุม 2 เม็ด ทรงมั่นคงกว่า',
        'care_notes': 'ซักเครื่องโหมดอ่อนโยน · รีดไอน้ำ',
        'description': 'กางเกงเครื่องแบบพนักงานหญิง กระดุม 2 เม็ด ยึดเอวกระชับกว่าแบบ 1 เม็ด',
        'sizes': FEMALE_PANT_SIZES,
    },
    {
        'sku': 'UF-P-W-SLIM', 'slug': 'pants-women-slim',
        'name': 'กางเกงหญิง ทรงกระบอกเล็ก 2 กระดุม',
        'category': 'pants', 'gender': 'female', 'style': 'female_pants',
        'button_count': 2,
        'eligible_group': 'all', 'counts_as': 'pants', 'shirt_units': 0, 'pants_units': 1,
        'size_mode': 'female', 'is_featured': True, 'sort_order': 140,
        'accent_color': '#9f1239', 'icon': 'fas fa-person-dress',
        'fabric_info': 'ทรงกระบอกเล็ก เอวกระดุม 2 เม็ด',
        'care_notes': 'ซักเครื่องโหมดอ่อนโยน · รีดไอน้ำ',
        'description': 'กางเกงหญิงทรงกระบอกเล็ก กระดุม 2 เม็ด เลือกหลังไซซ์เสื้อในรูปแบบที่ไม่มีชุดเซ็ต',
        'sizes': FEMALE_PANT_SIZES,
    },
    {
        'sku': 'UF-P-W-WIDE', 'slug': 'pants-women-wide',
        'name': 'กางเกงหญิง ขาม้า',
        'category': 'pants', 'gender': 'female', 'style': 'female_pants',
        'button_count': 2,
        'eligible_group': 'all', 'counts_as': 'pants', 'shirt_units': 0, 'pants_units': 1,
        'size_mode': 'female', 'is_featured': False, 'sort_order': 150,
        'accent_color': '#be185d', 'icon': 'fas fa-person-dress',
        'fabric_info': 'ทรงขาม้า เอวกระดุม 2 เม็ด',
        'care_notes': 'ซักเครื่องโหมดอ่อนโยน · รีดไอน้ำ',
        'description': 'กางเกงหญิงทรงขาม้า กระดุม 2 เม็ด ทางเลือกของทรงกระบอกเล็ก',
        'sizes': FEMALE_PANT_SIZES,
    },
    {
        'sku': 'UF-FACT-NAVY', 'slug': 'pants-factory-navy',
        'name': 'กางเกงโรงงาน สีกรมท่า',
        'category': 'pants', 'gender': 'unisex', 'style': 'factory_pants',
        'eligible_group': 'plant', 'counts_as': 'pants', 'shirt_units': 0, 'pants_units': 1,
        'size_mode': 'waist', 'is_featured': True, 'sort_order': 160,
        'accent_color': '#1e3a5f', 'icon': 'fas fa-industry',
        'fabric_info': 'กางเกงฝ่ายผลิตและโรงงาน สีกรมท่า ใช้คู่เสื้อโปโล',
        'care_notes': 'ซักเครื่องได้ · เหมาะกับงานปฏิบัติการ',
        'description': 'กางเกงโรงงานสีกรมท่า สำหรับฝ่ายผลิตและโรงงานทุกระดับ JL เลือกคู่กับเสื้อโปโลได้',
        'sizes': WAIST_SIZES,
    },
    {
        'sku': 'UF-FACT-GRAY', 'slug': 'pants-factory-gray',
        'name': 'กางเกงโรงงาน สีเทาอ่อน สปอร์ต',
        'category': 'pants', 'gender': 'unisex', 'style': 'factory_pants',
        'eligible_group': 'plant', 'counts_as': 'pants', 'shirt_units': 0, 'pants_units': 1,
        'size_mode': 'waist', 'is_featured': False, 'sort_order': 170,
        'accent_color': '#64748b', 'icon': 'fas fa-industry',
        'fabric_info': 'กางเกงฝ่ายผลิตและโรงงาน สีเทาอ่อน ทรงสปอร์ต',
        'care_notes': 'ซักเครื่องได้ · เหมาะกับงานปฏิบัติการ',
        'description': 'กางเกงโรงงานสีเทาอ่อนทรงสปอร์ต สำหรับฝ่ายผลิตและโรงงานทุกระดับ JL',
        'sizes': WAIST_SIZES,
    },
]

SET_CUTS = {
    'jump': [
        ('jbtn', 'แขนสั้นกระดุม'),
        ('jzip', 'แขนยาว (ซิป)'),
    ],
    'safari': [
        ('pant', 'เสื้อซาฟารี + กางเกง'),
        ('zip', 'เสื้อซาฟารี + กางเกงซิป (เฉพาะแผนก)'),
    ],
}
LEGACY_CUT_LABELS = {
    'ss': 'แขนสั้น + กางเกงขาสั้น',
    'sl': 'แขนสั้น + กางเกงขายาว',
    'sz': 'แขนสั้น + กางเกงซิป (เฉพาะแผนก)',
}
CUT_LABELS = dict(LEGACY_CUT_LABELS)
CUT_LABELS.update({code: label for cuts in SET_CUTS.values() for code, label in cuts})

POLO_PANTS = {
    'male': ('pants-men-no-pleat-thick', 'pants-men-pleat-thick'),
    'female': ('pants-women-slim', 'pants-women-wide'),
}

# (eligible_group, code, name, description, items as sku->qty)
PACKAGES = [
    ('office_jl5', 's1', 'รูปแบบ 1', 'ซาฟารี 4 ชุด · โปโล 2 ตัว · สแล็ค 1 ตัว',
     [('UF-SAFARI', 4), ('UF-POLO-M', 2), ('UF-SLACK', 1)]),
    ('office_jl5', 's2', 'รูปแบบ 2', 'ซาฟารี 3 ชุด · โปโล 3 ตัว · สแล็ค 2 ตัว',
     [('UF-SAFARI', 3), ('UF-POLO-M', 3), ('UF-SLACK', 2)]),
    ('office_jl5', 's3', 'รูปแบบ 3', 'ซาฟารี 2 ชุด · โปโล 4 ตัว · สแล็ค 3 ตัว',
     [('UF-SAFARI', 2), ('UF-POLO-M', 4), ('UF-SLACK', 3)]),
    ('office_jl5', 's4', 'รูปแบบ 4', 'ซาฟารี 1 ชุด · โปโล 5 ตัว · สแล็ค 4 ตัว',
     [('UF-SAFARI', 1), ('UF-POLO-M', 5), ('UF-SLACK', 4)]),
    ('office_jl5', 's5', 'รูปแบบ 5', 'ไม่เลือกซาฟารี · โปโล 6 ตัว · สแล็ค 5 ตัว',
     [('UF-POLO-M', 6), ('UF-SLACK', 5)]),
    ('factory_jl1_4', 'j1', 'เอวจั๊ม รูปแบบ 1', 'เอวจั๊ม 4 ชุด · โปโล 2 ตัว · สแล็ค 1 ตัว',
     [('UF-JUMP', 4), ('UF-POLO-M', 2), ('UF-SLACK', 1)]),
    ('factory_jl1_4', 'j2', 'เอวจั๊ม รูปแบบ 2', 'เอวจั๊ม 3 ชุด · โปโล 3 ตัว · สแล็ค 2 ตัว',
     [('UF-JUMP', 3), ('UF-POLO-M', 3), ('UF-SLACK', 2)]),
    ('factory_jl1_4', 'j3', 'เอวจั๊ม รูปแบบ 3', 'เอวจั๊ม 2 ชุด · โปโล 4 ตัว · สแล็ค 3 ตัว',
     [('UF-JUMP', 2), ('UF-POLO-M', 4), ('UF-SLACK', 3)]),
    ('factory_jl1_4', 'j4', 'เอวจั๊ม รูปแบบ 4', 'เอวจั๊ม 1 ชุด · โปโล 5 ตัว · สแล็ค 4 ตัว',
     [('UF-JUMP', 1), ('UF-POLO-M', 5), ('UF-SLACK', 4)]),
    ('factory_jl1_4', 'v1', 'เวสปอยท์ รูปแบบ 1', 'เวสปอยท์ 4 ชุด · โปโล 2 ตัว · สแล็ค 1 ตัว',
     [('UF-VEST', 4), ('UF-POLO-M', 2), ('UF-SLACK', 1)]),
    ('factory_jl1_4', 'v2', 'เวสปอยท์ รูปแบบ 2', 'เวสปอยท์ 3 ชุด · โปโล 3 ตัว · สแล็ค 2 ตัว',
     [('UF-VEST', 3), ('UF-POLO-M', 3), ('UF-SLACK', 2)]),
    ('factory_jl1_4', 'v3', 'เวสปอยท์ รูปแบบ 3', 'เวสปอยท์ 2 ชุด · โปโล 4 ตัว · สแล็ค 3 ตัว',
     [('UF-VEST', 2), ('UF-POLO-M', 4), ('UF-SLACK', 3)]),
    ('factory_jl1_4', 'v4', 'เวสปอยท์ รูปแบบ 4', 'เวสปอยท์ 1 ชุด · โปโล 5 ตัว · สแล็ค 4 ตัว',
     [('UF-VEST', 1), ('UF-POLO-M', 5), ('UF-SLACK', 4)]),
]


def normalize_emp_id(value):
    if value is None:
        return ''
    s = str(value).strip()
    s = re.sub(r'\s+', '', s)
    if s.endswith('.0') and s.replace('.0', '').isdigit():
        s = s[:-2]
    if s.isdigit():
        return str(int(s))
    return s.lstrip('0') or '0'


# ระเบียบชุดฟอร์มจาก Template-ชุดฟอร์ม.xlsx
# ทุกคนได้เสื้อ 6 กางเกง 5 ไม่ว่าจะเลือกรูปแบบไหน
ENTITLEMENT_QUOTA = {'shirts': 6, 'pants': 5}

OFFICE_FORMS = [
    {'code': 's1', 'name': 'รูปแบบ 1', 'safari': 4, 'polo': 2, 'slack': 1},
    {'code': 's2', 'name': 'รูปแบบ 2', 'safari': 3, 'polo': 3, 'slack': 2},
    {'code': 's3', 'name': 'รูปแบบ 3', 'safari': 2, 'polo': 4, 'slack': 3},
    {'code': 's4', 'name': 'รูปแบบ 4', 'safari': 1, 'polo': 5, 'slack': 4},
    {'code': 's5', 'name': 'รูปแบบ 5', 'safari': 0, 'polo': 6, 'slack': 5},
    {'code': 's6', 'name': 'รูปแบบ 6', 'custom': True},
]
FACTORY_FORMS = [
    {'n': 1, 'set': 4, 'polo': 2, 'slack': 1},
    {'n': 2, 'set': 3, 'polo': 3, 'slack': 2},
    {'n': 3, 'set': 2, 'polo': 4, 'slack': 3},
    {'n': 4, 'set': 1, 'polo': 5, 'slack': 4},
]
FACTORY_TRACKS = [
    {'key': 'jump', 'code_prefix': 'j', 'set_name': 'ชุดเอวจั๊ม', 'set_hint': 'เสื้อ+กางเกง'},
    {'key': 'vest', 'code_prefix': 'v', 'set_name': 'ชุดเวสปอยท์', 'set_hint': 'เสื้อ+กางเกง'},
]

GROUP_LABELS = {
    'office_jl5': 'ชุดสำนักงาน (ซาฟารี)',
    'factory_jl1_4': 'ชุดโรงงาน (เอวจั๊ม / เวสปอยท์)',
    'unknown': 'ยังไม่ระบุหน่วยงานที่ 3',
}


def _parse_cuts(raw):
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return []
    out = []
    seen = set()
    for row in data if isinstance(data, list) else []:
        if isinstance(row, dict):
            code, label = row.get('code'), row.get('label')
        elif isinstance(row, (list, tuple)) and len(row) >= 2:
            code, label = row[0], row[1]
        else:
            continue
        code = re.sub(r'[^a-z0-9_-]+', '', str(code or '').strip().lower())[:20]
        label = str(label or '').strip()[:80]
        if not code or not label or code in seen:
            continue
        seen.add(code)
        out.append((code, label))
    return out


def cuts_for_product(product):
    """แบบชุดที่ลูกค้าเลือกได้ ค่าว่างในฐานข้อมูลหมายถึงไม่มีแบบให้เลือก"""
    if not product:
        return []
    raw = getattr(product, 'cuts_json', None)
    if raw is not None:
        return _parse_cuts(raw)
    if getattr(product, 'category', None) == 'set' or getattr(product, 'size_mode', None) == 'set':
        return list(SET_CUTS.get(getattr(product, 'style', None)) or [])
    return []


def describe_extra(extra, product=None):
    raw = (extra or '').strip()
    if not raw:
        return ''
    if '|' in raw:
        cut, waist = raw.split('|', 1)
        label = ''
        if product:
            for code, text in cuts_for_product(product):
                if code == cut:
                    label = text
                    break
        label = label or CUT_LABELS.get(cut, cut)
        return f"{label} · เอว {waist}" if waist else label
    return f"เอว {raw}"


def job_level_for_user(user):
    level = 0
    try:
        level = int(getattr(user, 'kaizen_job_level', 0) or 0)
    except (TypeError, ValueError):
        level = 0
    title = getattr(user, 'job_title', None) or ''
    m = re.search(r'(?:jl|pc)\s*\.?\s*-?\s*(\d+)', title, re.I)
    if m:
        level = max(level, int(m.group(1)))
    return level


def job_group_for_user(user):
    """office_jl5 | factory_jl1_4 | unknown — จาก override รายคน แล้วกฎหน่วยงานที่ 3"""
    from app.uniform_org import VALID_UNIFORM_GROUPS, org_rule_map

    override = (getattr(user, 'uniform_group_override', None) or '').strip()
    if override in VALID_UNIFORM_GROUPS:
        return override
    org = (getattr(user, 'org_unit_l3', None) or '').strip()
    if not org:
        return 'unknown'
    return org_rule_map().get(org) or 'unknown'


def job_profile_for_user(user):
    from app.uniform_org import VALID_UNIFORM_GROUPS

    group = job_group_for_user(user)
    level = job_level_for_user(user)
    org = (getattr(user, 'org_unit_l3', None) or '').strip()
    override = (getattr(user, 'uniform_group_override', None) or '').strip()
    if group == 'office_jl5':
        track = 'ชุดสำนักงาน (ซาฟารี)'
    elif group == 'factory_jl1_4':
        track = 'ชุดโรงงาน (เอวจั๊ม / เวสปอยท์)'
    else:
        track = 'ยังไม่ระบุหน่วยงานที่ 3'
    if override in VALID_UNIFORM_GROUPS:
        badge = 'กำหนดรายคน'
    elif org:
        badge = org
    else:
        badge = 'ยังไม่จัดกลุ่ม'
    return {
        'group': group,
        'level': level,
        'label': GROUP_LABELS[group],
        'badge': badge,
        'track': track,
        'org_unit_l3': org,
        'override': override if override in VALID_UNIFORM_GROUPS else '',
        'department': getattr(user, 'department', None) or '',
        'job_title': getattr(user, 'job_title', None) or '',
        'known': group in ('office_jl5', 'factory_jl1_4'),
    }


PKG_SKU = {
    'safari': 'UF-SAFARI',
    'jump': 'UF-JUMP',
    'vest': 'UF-VEST',
    'polo': 'UF-POLO-M',
    'slack': 'UF-SLACK',
}


def _sku_qty_map(pkg):
    out = {}
    for it in pkg.items or []:
        if it.product and it.product.sku:
            out[it.product.sku] = int(it.qty or 0)
    return out


def _qty_cell(n, unit='ตัว'):
    n = int(n or 0)
    if n <= 0:
        return 'ไม่เลือก'
    return f'{n} {unit}'


def package_track(pkg, jump=0, vest=0):
    """Which admin/shop board a package belongs to.

    A factory form can be polo and slack only (set qty 0). The code and name
    still decide the board, otherwise that row disappears from its tab.
    """
    code = (getattr(pkg, 'code', None) or '').strip().lower()
    name = (getattr(pkg, 'name', None) or '')
    group = getattr(pkg, 'eligible_group', None) or ''
    if code.startswith('v') or 'เวสปอยท์' in name:
        return 'vest'
    if code.startswith('j') or 'เอวจั๊ม' in name:
        return 'jump'
    if group == 'office_jl5' or code.startswith('s'):
        return 'office'
    if vest and not jump:
        return 'vest'
    if jump:
        return 'jump'
    if group == 'factory_jl1_4':
        return 'jump'
    return 'office'


def package_qtys(pkg):
    m = _sku_qty_map(pkg)
    polo = m.get('UF-POLO-M', 0) + m.get('UF-POLO-W', 0)
    safari = m.get('UF-SAFARI', 0)
    jump = m.get('UF-JUMP', 0)
    vest = m.get('UF-VEST', 0)
    slack = m.get('UF-SLACK', 0)
    custom = not any(v > 0 for v in (safari, jump, vest, polo, slack))
    track = package_track(pkg, jump, vest)
    return {
        'safari': safari,
        'jump': jump,
        'vest': vest,
        'polo': polo,
        'slack': slack,
        'set': jump or vest or safari,
        'custom': custom,
        'track': track,
    }


def package_editor_dict(pkg):
    q = package_qtys(pkg)
    return {
        'id': pkg.id,
        'code': pkg.code,
        'name': pkg.name,
        'group': pkg.eligible_group,
        'is_active': bool(pkg.is_active),
        'sort_order': pkg.sort_order or 0,
        'description': pkg.description or '',
        **q,
    }


def packages_for_campaign(campaign, include_inactive=False):
    if not campaign:
        return []
    q = UniformPackage.query.filter_by(campaign_id=campaign.id)
    if not include_inactive:
        q = q.filter_by(is_active=True)
    return q.order_by(UniformPackage.sort_order, UniformPackage.id).all()


def _product_by_sku(sku):
    return UniformProduct.query.filter_by(sku=sku).first()


def rebuild_package_items(pkg, safari=0, polo=0, slack=0, jump=0, vest=0, custom=False):
    pkg.items.clear()
    if custom:
        pkg.description = 'เลือกสินค้าเองให้ครบโควต้า'
        return
    pairs = []
    if jump:
        pairs.append((PKG_SKU['jump'], jump))
    elif vest:
        pairs.append((PKG_SKU['vest'], vest))
    elif safari:
        pairs.append((PKG_SKU['safari'], safari))
    if polo:
        pairs.append((PKG_SKU['polo'], polo))
    if slack:
        pairs.append((PKG_SKU['slack'], slack))
    parts = []
    for sku, qty in pairs:
        prod = _product_by_sku(sku)
        if not prod:
            continue
        pkg.items.append(UniformPackageItem(product_id=prod.id, qty=int(qty)))
        label = prod.name
        unit = 'ชุด' if prod.category == 'set' else 'ตัว'
        parts.append(f'{label} {qty} {unit}')
    pkg.description = ' · '.join(parts) if parts else 'เลือกสินค้าเองให้ครบโควต้า'


def ensure_campaign_packages(campaign):
    """Copy default patterns onto a campaign when it has none."""
    if not campaign:
        return 0
    existing = UniformPackage.query.filter_by(campaign_id=campaign.id).count()
    if existing:
        return 0
    created = 0
    for i, (group, code, name, desc, items) in enumerate(PACKAGES):
        pkg = UniformPackage(
            campaign_id=campaign.id,
            eligible_group=group,
            code=code,
            name=name,
            description=desc,
            sort_order=i,
            is_active=True,
        )
        db.session.add(pkg)
        db.session.flush()
        for sku, qty in items:
            prod = _product_by_sku(sku)
            if not prod:
                continue
            db.session.add(UniformPackageItem(package_id=pkg.id, product_id=prod.id, qty=qty))
        created += 1
    custom = UniformPackage(
        campaign_id=campaign.id,
        eligible_group='office_jl5',
        code='s6',
        name='รูปแบบ 6',
        description='เลือกสินค้าเองให้ครบโควต้า',
        sort_order=len(PACKAGES),
        is_active=True,
    )
    db.session.add(custom)
    created += 1
    db.session.commit()
    return created


def entitlement_boards(package_by_code=None, campaign=None):
    """Shop view-model. Prefer packages saved on the campaign (admin-managed)."""
    quota_shirts = campaign.shirt_quota if campaign else ENTITLEMENT_QUOTA['shirts']
    quota_pants = campaign.pants_quota if campaign else ENTITLEMENT_QUOTA['pants']
    pkgs = packages_for_campaign(campaign, include_inactive=False) if campaign else []
    if not pkgs and package_by_code:
        pkgs = list(package_by_code.values())

    office_rows = []
    jump_rows = []
    vest_rows = []
    for pkg in pkgs:
        q = package_qtys(pkg)
        row = {
            'code': pkg.code,
            'name': pkg.name,
            'custom': q['custom'],
            'package_id': None if q['custom'] else pkg.id,
        }
        if q['track'] == 'vest':
            row['cells'] = [
                _qty_cell(q['vest'], 'ชุด'),
                _qty_cell(q['polo'], 'ตัว'),
                _qty_cell(q['slack'], 'ตัว'),
            ]
            vest_rows.append(row)
        elif q['track'] == 'jump':
            row['cells'] = [
                _qty_cell(q['jump'], 'ชุด'),
                _qty_cell(q['polo'], 'ตัว'),
                _qty_cell(q['slack'], 'ตัว'),
            ]
            jump_rows.append(row)
        else:
            if q['custom']:
                row['cells'] = ['อื่นๆ', 'เลือกเอง', 'เลือกเอง']
                row['package_id'] = None
            else:
                row['cells'] = [
                    _qty_cell(q['safari'], 'ชุด'),
                    _qty_cell(q['polo'], 'ตัว'),
                    _qty_cell(q['slack'], 'ตัว'),
                ]
            office_rows.append(row)

    if office_rows and not any(r.get('custom') for r in office_rows):
        office_rows.append({
            'code': 'custom',
            'name': 'เลือกเอง',
            'cells': ['อื่นๆ', 'เลือกเอง', 'เลือกเอง'],
            'custom': True,
            'package_id': None,
        })

    if not office_rows:
        package_by_code = package_by_code or {}
        for form in OFFICE_FORMS:
            if form.get('custom'):
                office_rows.append({
                    'code': form['code'], 'name': form['name'],
                    'cells': ['อื่นๆ', 'เลือกเอง', 'เลือกเอง'],
                    'custom': True, 'package_id': None,
                })
                continue
            office_rows.append({
                'code': form['code'], 'name': form['name'],
                'cells': [
                    _qty_cell(form['safari'], 'ชุด'),
                    _qty_cell(form['polo'], 'ตัว'),
                    _qty_cell(form['slack'], 'ตัว'),
                ],
                'custom': False,
                'package_id': getattr(package_by_code.get(form['code']), 'id', None),
            })
    if not jump_rows or not vest_rows:
        package_by_code = package_by_code or {}
        for track in FACTORY_TRACKS:
            dest = jump_rows if track['key'] == 'jump' else vest_rows
            if dest:
                continue
            for form in FACTORY_FORMS:
                code = f"{track['code_prefix']}{form['n']}"
                dest.append({
                    'code': code,
                    'name': f"รูปแบบ {form['n']}",
                    'cells': [
                        _qty_cell(form['set'], 'ชุด'),
                        _qty_cell(form['polo'], 'ตัว'),
                        _qty_cell(form['slack'], 'ตัว'),
                    ],
                    'custom': False,
                    'package_id': getattr(package_by_code.get(code), 'id', None),
                })

    tracks = []
    if jump_rows:
        tracks.append({
            'key': 'jump', 'set_name': 'ชุดเอวจั๊ม', 'set_hint': 'เสื้อ+กางเกง',
            'headers': ['ชุดเอวจั๊ม', 'เสื้อโปโล', 'กางเกงสแล็ค'],
            'rows': jump_rows,
        })
    if vest_rows:
        tracks.append({
            'key': 'vest', 'set_name': 'ชุดเวสปอยท์', 'set_hint': 'เสื้อ+กางเกง',
            'headers': ['ชุดเวสปอยท์', 'เสื้อโปโล', 'กางเกงสแล็ค'],
            'rows': vest_rows,
        })

    return {
        'quota_shirts': quota_shirts,
        'quota_pants': quota_pants,
        'office': {
            'group': 'office_jl5',
            'title': GROUP_LABELS['office_jl5'],
            'headers': ['ชุดซาฟารี (เสื้อ+กางเกง)', 'เสื้อโปโล', 'กางเกงสแล็ค'],
            'rows': office_rows,
            'note': 'เลือกได้ 1 รูปแบบ หรือแถวเลือกเองจากร้านให้ครบโควต้า',
        },
        'factory': {
            'group': 'factory_jl1_4',
            'title': GROUP_LABELS['factory_jl1_4'],
            'tracks': tracks,
            'coverall': 'ชุดหมี — เลือกแทนชุดเอวจั๊ม/เวสปอยท์ได้ นับเป็นทั้งเสื้อและกางเกงตามจำนวนที่เลือก',
            'note': 'เลือกได้ 1 สาย (เอวจั๊ม หรือ เวสปอยท์ หรือ ชุดหมี) แล้วเลือกจำนวนให้ครบโควต้า',
        },
    }


def option_group_for(category, style):
    """Which package/cart picker a product belongs to. Empty means it is not swappable."""
    if category == 'shirt' and style == 'polo':
        return 'shirt'
    if category == 'pants':
        return 'pants'
    return ''


def backfill_option_groups():
    """Fill option_group once for catalog rows that predate the column."""
    changed = 0
    rows = UniformProduct.query.filter(
        or_(UniformProduct.option_group.is_(None), UniformProduct.option_group == '')
    ).all()
    for product in rows:
        slot = option_group_for(product.category, product.style)
        if not slot:
            continue
        product.option_group = slot
        changed += 1
    if changed:
        db.session.commit()
    return changed


def _json_chart(chart):
    import json
    return json.dumps(chart, ensure_ascii=False) if chart else None


def seed_catalog(force=False):
    """Create default campaign, products, variants, packages if missing."""
    created = {'products': 0, 'packages': 0, 'campaign': False}

    campaign = UniformCampaign.query.filter_by(is_active=True).order_by(UniformCampaign.id.desc()).first()
    if not campaign:
        campaign = UniformCampaign(
            title='เครื่องแบบพนักงาน 2026',
            year=2026,
            start_date=datetime(2026, 1, 1),
            end_date=datetime(2026, 12, 31),
            shirt_quota=6,
            pants_quota=5,
            hemming_fee=30,
            notes='พนักงานทุกคนได้รับชุดฟอร์ม เสื้อ 6 ตัว กางเกง 5 ตัว ไม่ว่าจะเลือกรูปแบบไหน',
            is_active=True,
        )
        db.session.add(campaign)
        db.session.flush()
        created['campaign'] = True

    sku_map = {}
    for spec in CATALOG:
        product = UniformProduct.query.filter_by(sku=spec['sku']).first()
        if not product:
            product = UniformProduct(
                sku=spec['sku'],
                slug=spec['slug'],
                name=spec['name'],
                category=spec['category'],
                gender=spec['gender'],
                style=spec['style'],
                fabric=spec.get('fabric'),
                pleat=spec.get('pleat'),
                button_count=spec.get('button_count'),
                eligible_group=spec['eligible_group'],
                description=spec.get('description'),
                care_notes=spec.get('care_notes'),
                fabric_info=spec.get('fabric_info'),
                accent_color=spec.get('accent_color'),
                icon=spec.get('icon'),
                counts_as=spec['counts_as'],
                shirt_units=spec['shirt_units'],
                pants_units=spec['pants_units'],
                size_mode=spec['size_mode'],
                size_chart_json=_json_chart(spec.get('chart')),
                is_active=True,
                is_featured=spec.get('is_featured', False),
                needs_hemming=spec.get('needs_hemming', False),
                option_group=option_group_for(spec.get('category'), spec.get('style')),
                sort_order=spec.get('sort_order', 0),
            )
            db.session.add(product)
            db.session.flush()
            created['products'] += 1
            for i, size in enumerate(spec.get('sizes') or []):
                db.session.add(UniformVariant(
                    product_id=product.id,
                    size_label=str(size),
                    gender_cut=spec['gender'],
                    sort_order=i,
                    is_available=True,
                ))
        elif force:
            product.is_active = True
        sku_map[spec['sku']] = product

    if UniformPackage.query.count() == 0:
        for i, (group, code, name, desc, items) in enumerate(PACKAGES):
            pkg = UniformPackage(
                campaign_id=campaign.id,
                eligible_group=group,
                code=code,
                name=name,
                description=desc,
                sort_order=i,
                is_active=True,
            )
            db.session.add(pkg)
            db.session.flush()
            created['packages'] += 1
            for sku, qty in items:
                prod = sku_map.get(sku)
                if not prod:
                    continue
                db.session.add(UniformPackageItem(
                    package_id=pkg.id,
                    product_id=prod.id,
                    qty=qty,
                ))

    db.session.commit()
    return created


def _cell(row, idx):
    if idx >= len(row):
        return None
    return row[idx]


def _qty(val):
    if val is None or val == '':
        return 0
    try:
        return int(float(val))
    except (TypeError, ValueError):
        m = re.search(r'(\d+)', str(val))
        return int(m.group(1)) if m else 0


def import_survey_excel(path):
    """Import size profiles from สรุปผลการสำรวจ uniform 2026.xlsx."""
    import openpyxl

    if not path or not os.path.isfile(path):
        return {'ok': False, 'message': 'ไม่พบไฟล์ Excel', 'imported': 0}

    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    rows_out = []

    if 'โปโล ForPrint' in wb.sheetnames:
        ws = wb['โปโล ForPrint']
        for i, row in enumerate(ws.iter_rows(min_row=2, values_only=True)):
            code = normalize_emp_id(_cell(row, 0))
            if not code:
                continue
            size = str(_cell(row, 4) or '').strip()
            qty = _qty(_cell(row, 5)) or 1
            if not size:
                continue
            gender = 'male' if size.startswith('ชาย') else 'female' if size.startswith('หญิง') else None
            rows_out.append({
                'employee_code': code,
                'employee_name': str(_cell(row, 1) or '').strip() or None,
                'department': str(_cell(row, 2) or '').strip() or None,
                'gender': gender or str(_cell(row, 3) or '').strip() or None,
                'category': 'shirt',
                'style': 'polo',
                'size_label': size,
                'qty': qty,
                'source_sheet': 'โปโล ForPrint',
            })

    if 'กางเกงชาย ForPrint' in wb.sheetnames:
        ws = wb['กางเกงชาย ForPrint']
        for i, row in enumerate(ws.iter_rows(min_row=2, values_only=True)):
            code = normalize_emp_id(_cell(row, 1))
            if not code:
                continue
            style = str(_cell(row, 4) or '').strip() or 'office_pants'
            size = str(_cell(row, 5) or '').strip()
            if not size:
                continue
            rows_out.append({
                'employee_code': code,
                'employee_name': str(_cell(row, 2) or '').strip() or None,
                'department': str(_cell(row, 3) or '').strip() or None,
                'gender': 'male',
                'category': 'pants',
                'style': style,
                'size_label': size,
                'qty': _qty(_cell(row, 6)) or 1,
                'source_sheet': 'กางเกงชาย ForPrint',
            })

    try:
        wb.close()
    except Exception:
        pass

    if not rows_out:
        return {'ok': False, 'message': 'ไม่พบข้อมูลในไฟล์', 'imported': 0}

    codes = {r['employee_code'] for r in rows_out}
    existing = UniformSizeProfile.query.filter(
        UniformSizeProfile.employee_code.in_(list(codes)),
        UniformSizeProfile.source_sheet.in_(['โปโล ForPrint', 'กางเกงชาย ForPrint']),
    ).all()
    for row in existing:
        db.session.delete(row)
    db.session.flush()

    for r in rows_out:
        db.session.add(UniformSizeProfile(**r))
    record_survey_history(rows_out)
    db.session.commit()
    return {'ok': True, 'message': f'นำเข้า {len(rows_out):,} รายการ', 'imported': len(rows_out)}


SIZE_SHEET = 'ไซซ์'
SIZE_HELP = 'วิธีใช้'
SIZE_HEADERS = ['รหัสพนักงาน', 'ชื่อ (ดูอย่างเดียว)', 'หน่วยงาน (ดูอย่างเดียว)', 'ประเภท', 'แบบ', 'ไซซ์', 'จำนวน']
SIZE_KINDS = {'เสื้อ': 'shirt', 'กางเกง': 'pants', 'shirt': 'shirt', 'pants': 'pants'}
SIZE_STYLE_OUT = {
    'polo': 'โปโล',
    'female_pants': 'กางเกงหญิง',
    'slack': 'กางเกงสแล็ค',
    'office_pants': 'กางเกงสำนักงาน',
}
SIZE_STYLE_IN = {label: code for code, label in SIZE_STYLE_OUT.items()}
SIZE_STYLE_CHOICES = [
    'โปโล', 'ชายไม่จีบหนา', 'ชายไม่จีบบาง', 'ชายมีจีบหนา', 'ชายมีจีบบาง',
    'กางเกงหญิง', 'กางเกงสแล็ค', 'กางเกงสำนักงาน',
]


def _size_style_out(style):
    return SIZE_STYLE_OUT.get(style or '', style or '')


def _size_style_in(category, style):
    text = (style or '').strip()
    if category == 'shirt' and text in ('', 'โปโล', 'polo'):
        return 'polo'
    return SIZE_STYLE_IN.get(text, text)


def _profile_gender(category, style, size_label):
    blob = f'{style or ""} {size_label or ""}'
    if 'หญิง' in blob or style == 'female_pants':
        return 'female'
    if 'ชาย' in blob or category == 'pants':
        return 'male'
    return None


def _user_label(user):
    if not user:
        return '', ''
    name = (user.thai_name or user.name or '').strip()
    dept = (user.department or '').strip()
    return name, dept


def size_workbook_rows():
    """ทุกคนที่มีรหัส และทุกแถวไซซ์ที่บันทึกไว้ รวมคนที่ยังไม่มีไซซ์เป็นแถวว่าง"""
    users = {}
    for user in User.query.all():
        code = normalize_emp_id(user.employee_id)
        if code and code not in users:
            users[code] = user
    grouped = {}
    for row in UniformSizeProfile.query.order_by(UniformSizeProfile.id).all():
        code = normalize_emp_id(row.employee_code)
        if code:
            grouped.setdefault(code, []).append(row)
    codes = sorted(set(users) | set(grouped), key=lambda code: (not code.isdigit(), int(code) if code.isdigit() else code))
    out = []
    for code in codes:
        user = users.get(code)
        items = grouped.get(code) or []
        name, dept = _user_label(user)
        if items and not name:
            name = (items[0].employee_name or '').strip()
        if items and items[0].department and not dept:
            dept = items[0].department
        if not items:
            out.append({
                'code': code, 'name': name, 'department': dept,
                'kind': '', 'style': '', 'size': '', 'qty': '',
            })
            continue
        for item in items:
            out.append({
                'code': code,
                'name': name or (item.employee_name or ''),
                'department': (item.department or dept or ''),
                'kind': 'เสื้อ' if item.category == 'shirt' else 'กางเกง',
                'style': _size_style_out(item.style),
                'size': item.size_label or '',
                'qty': item.qty or 1,
            })
    return out


def build_size_workbook():
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation

    rows = size_workbook_rows()
    wb = Workbook()
    sheet = wb.active
    sheet.title = SIZE_SHEET
    help_sheet = wb.create_sheet(SIZE_HELP)
    fill = PatternFill('solid', fgColor='152238')
    font = Font(color='FFFFFF', bold=True, name='Calibri')
    thin = Border(
        left=Side(style='thin', color='E7E5E4'),
        right=Side(style='thin', color='E7E5E4'),
        top=Side(style='thin', color='E7E5E4'),
        bottom=Side(style='thin', color='E7E5E4'),
    )
    for col, header in enumerate(SIZE_HEADERS, start=1):
        cell = sheet.cell(1, col, header)
        cell.fill = fill
        cell.font = font
        cell.alignment = Alignment(vertical='center')
        cell.border = thin
    sheet.row_dimensions[1].height = 22
    sheet.freeze_panes = 'A2'
    sheet.auto_filter.ref = f'A1:{get_column_letter(len(SIZE_HEADERS))}1'
    quiet = PatternFill('solid', fgColor='F7F3EC')
    for index, row in enumerate(rows, start=2):
        sheet.cell(index, 1, row['code'])
        name_cell = sheet.cell(index, 2, row['name'])
        dept_cell = sheet.cell(index, 3, row['department'])
        name_cell.fill = quiet
        dept_cell.fill = quiet
        sheet.cell(index, 4, row['kind'])
        sheet.cell(index, 5, row['style'])
        sheet.cell(index, 6, row['size'])
        sheet.cell(index, 7, row['qty'])
    widths = (16, 28, 28, 14, 22, 28, 12)
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    last = max(len(rows) + 20, 50)
    kind_check = DataValidation(type='list', formula1='"เสื้อ,กางเกง"', allow_blank=True)
    kind_check.error = 'เลือก เสื้อ หรือ กางเกง'
    kind_check.errorTitle = 'ประเภทไม่ถูกต้อง'
    sheet.add_data_validation(kind_check)
    kind_check.add(f'D2:D{last}')
    styles = list(SIZE_STYLE_CHOICES)
    for row in rows:
        if row['style'] and row['style'] not in styles:
            styles.append(row['style'])
    for index, style in enumerate(styles, start=1):
        help_sheet.cell(index, 2, style)
    help_sheet.column_dimensions['B'].hidden = True
    style_check = DataValidation(
        type='list',
        formula1=f"='{SIZE_HELP}'!$B$1:$B${len(styles)}",
        allow_blank=True,
    )
    sheet.add_data_validation(style_check)
    style_check.add(f'E2:E{last}')
    lines = [
        'วิธีใช้ไฟล์ไซซ์พนักงาน',
        '1. ชีตแรกคือไซซ์ของพนักงานทั้งหมด แก้ไซซ์หรือเพิ่มแถว แล้วอัปโหลดกลับทั้งไฟล์',
        '2. คนที่ยังไม่มีไซซ์จะมีแถวว่าง ใส่ประเภท แบบ ไซซ์ และจำนวนในแถวนั้น',
        '3. หนึ่งคนมีได้หลายแถว เช่น เสื้อหนึ่งแถวและกางเกงอีกหนึ่งแถว',
        '4. คอลัมน์ชื่อและหน่วยงานใช้ดูอย่างเดียว ระบบไม่นำค่าจากสองคอลัมน์นี้ไปแก้บัญชี',
        '5. เพิ่มแถวได้เฉพาะรหัสที่มีบัญชีแล้ว บัญชีใหม่สร้างที่ระบบผู้ใช้กลาง',
        '6. อัปโหลดจะทับไซซ์ทั้งก้อน คนที่ไม่มีในไฟล์จะถูกลบไซซ์ที่บันทึกไว้',
        '7. ประเภทเลือกได้สองค่า: เสื้อ หรือ กางเกง แบบเสื้อใช้ โปโล',
    ]
    for index, line in enumerate(lines, start=1):
        cell = help_sheet.cell(index, 1, line)
        if index == 1:
            cell.font = Font(bold=True, size=14, color='152238')
    help_sheet.column_dimensions['A'].width = 110
    wb.active = sheet
    bio = io.BytesIO()
    wb.save(bio)
    bio.seek(0)
    return bio


def import_size_workbook(path):
    """ทับไซซ์ทั้งก้อนจากไฟล์ที่ดาวน์โหลดไปแก้ ไม่สร้างบัญชีใหม่"""
    from openpyxl import load_workbook

    if not path or not os.path.isfile(path):
        return {'ok': False, 'message': 'ไม่พบไฟล์ Excel', 'imported': 0}
    wb = load_workbook(path, data_only=True, read_only=True)
    if SIZE_SHEET not in wb.sheetnames:
        try:
            wb.close()
        except Exception:
            pass
        return {'ok': False, 'message': 'ไม่พบชีตไซซ์ ให้ดาวน์โหลดไฟล์จากขั้นที่ 1 แล้วแก้ในไฟล์นั้น', 'imported': 0}
    ws = wb[SIZE_SHEET]
    parsed = []
    for index, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        code = normalize_emp_id(_cell(row, 0))
        if not code:
            continue
        kind = str(_cell(row, 3) or '').strip()
        style = str(_cell(row, 4) or '').strip()
        size = str(_cell(row, 5) or '').strip()
        qty = _qty(_cell(row, 6))
        if not kind and not style and not size:
            continue
        if kind not in SIZE_KINDS or not size:
            try:
                wb.close()
            except Exception:
                pass
            return {'ok': False, 'message': f'แถว {index} ต้องมีประเภทเป็นเสื้อหรือกางเกง และต้องมีไซซ์', 'imported': 0}
        category = SIZE_KINDS[kind]
        parsed.append({
            'line': index,
            'employee_code': code,
            'category': category,
            'style': (_size_style_in(category, style) or '')[:40],
            'size_label': size[:80],
            'qty': qty or 1,
        })
    try:
        wb.close()
    except Exception:
        pass
    if not parsed:
        return {'ok': False, 'message': 'ไม่พบแถวไซซ์ในไฟล์', 'imported': 0}

    users = {}
    for user in User.query.all():
        code = normalize_emp_id(user.employee_id)
        if code and code not in users:
            users[code] = user
    stored = UniformSizeProfile.query.all()
    known = set(users)
    meta = {}
    old = set()
    for row in stored:
        code = normalize_emp_id(row.employee_code)
        if not code:
            continue
        known.add(code)
        old.add((code, row.category, row.style, row.size_label, row.qty or 1))
        info = meta.setdefault(code, {'name': '', 'dept': ''})
        if row.employee_name and not info['name']:
            info['name'] = row.employee_name
        if row.department and not info['dept']:
            info['dept'] = row.department
    unknown = []
    for row in parsed:
        if row['employee_code'] not in known and row['employee_code'] not in unknown:
            unknown.append(row['employee_code'])
    if unknown:
        shown = ', '.join(unknown[:8])
        more = f' และอีก {len(unknown) - 8} รหัส' if len(unknown) > 8 else ''
        return {
            'ok': False,
            'message': f'มีรหัสที่ยังไม่มีบัญชีและยังไม่เคยมีไซซ์ {len(unknown)} รหัส ({shown}{more}) ไฟล์ไม่ถูกนำเข้า',
            'imported': 0,
        }

    merged = {}
    for row in parsed:
        key = (row['employee_code'], row['category'], row['style'], row['size_label'])
        if key in merged:
            merged[key]['qty'] += row['qty']
        else:
            merged[key] = dict(row)
    ready = []
    for row in merged.values():
        user = users.get(row['employee_code'])
        user_name, user_dept = _user_label(user)
        info = meta.get(row['employee_code']) or {}
        ready.append({
            'employee_code': row['employee_code'],
            'employee_name': (info.get('name') or user_name or None),
            'department': (info.get('dept') or user_dept or None),
            'gender': _profile_gender(row['category'], row['style'], row['size_label']),
            'category': row['category'],
            'style': row['style'] or ('polo' if row['category'] == 'shirt' else 'pants'),
            'size_label': row['size_label'],
            'qty': row['qty'],
            'source_sheet': SIZE_SHEET,
        })
    fresh = {
        (row['employee_code'], row['category'], row['style'], row['size_label'], row['qty'])
        for row in ready
    }
    try:
        UniformSizeProfile.query.delete()
        for row in ready:
            db.session.add(UniformSizeProfile(**row))
        record_survey_history([row for row in ready if (
            row['employee_code'], row['category'], row['style'], row['size_label'], row['qty']
        ) not in old])
        db.session.commit()
    except Exception:
        db.session.rollback()
        return {'ok': False, 'message': 'บันทึกไฟล์ไม่สำเร็จ', 'imported': 0}
    changed = len(fresh - old)
    return {
        'ok': True,
        'message': f'อัปเดตไซซ์ {len(ready):,} รายการ จาก {len({row["employee_code"] for row in ready}):,} คน' + (f' (เปลี่ยน {changed:,} รายการ)' if changed else ''),
        'imported': len(ready),
    }


def default_excel_path():
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
    folder = os.path.join(root, 'information')
    if not os.path.isdir(folder):
        return None
    for name in os.listdir(folder):
        if name.endswith('.xlsx') and 'uniform' in name.lower():
            return os.path.join(folder, name)
        if 'สำรวจ' in name and name.endswith('.xlsx'):
            return os.path.join(folder, name)
    return None


def _suggest_key(category, style, size_label):
    """จับคู่ไซซ์ที่ทับกันได้: โปโลแยกชายหญิง กางเกงเอวรวมเป็นค่าล่าสุดค่าเดียว"""
    text = (size_label or '').strip()
    style = style or ''
    if style == 'polo':
        gender = 'm' if 'ชาย' in text else 'f' if 'หญิง' in text else 'u'
        return ('polo', gender)
    female = style == 'female_pants' or 'หญิง' in f'{style} {text}'
    if category == 'pants' or text.startswith('เอว'):
        return ('pants', 'f' if female else 'm')
    return (category or '', style)


class _SizeHint:
    """ไซซ์ที่ใช้แนะนำ มาจากประวัติคำขอล่าสุด"""

    def __init__(self, category, style, size_label, qty, source):
        self.category = category
        self.style = style
        self.size_label = size_label
        self.qty = qty or 1
        self.suggest_source = source


def _order_history(code):
    return (
        UniformSizeHistory.query
        .outerjoin(UniformOrder, UniformSizeHistory.order_id == UniformOrder.id)
        .filter(
            UniformSizeHistory.employee_code == code,
            UniformSizeHistory.source == 'order',
            or_(UniformSizeHistory.order_id.is_(None), UniformOrder.status != 'cancelled'),
        )
        .order_by(UniformSizeHistory.created_at.desc(), UniformSizeHistory.id.desc())
        .all()
    )


def profiles_for_employee(employee_id):
    from flask import g, has_request_context
    code = normalize_emp_id(employee_id)
    if not code:
        return []

    def load():
        rows = UniformSizeProfile.query.filter_by(employee_code=code).all()
        latest = {}
        for row in _order_history(code):
            key = _suggest_key(row.category, row.style, row.size_label)
            if key not in latest:
                latest[key] = row
        if not latest:
            for row in rows:
                row.suggest_source = 'survey'
            return rows
        kept = []
        used = set()
        for row in rows:
            key = _suggest_key(row.category, row.style, row.size_label)
            if key in latest:
                if key not in used:
                    hit = latest[key]
                    kept.append(_SizeHint(hit.category, hit.style, hit.size_label, hit.qty, 'order'))
                    used.add(key)
                continue
            row.suggest_source = 'survey'
            kept.append(row)
        for key, hit in latest.items():
            if key not in used:
                kept.append(_SizeHint(hit.category, hit.style, hit.size_label, hit.qty, 'order'))
        return kept

    if has_request_context():
        cache = getattr(g, '_uf_profiles', None)
        if cache is None:
            cache = {}
            g._uf_profiles = cache
        if code not in cache:
            cache[code] = load()
        return cache[code]
    return load()


def suggestion_label(profiles):
    if not profiles:
        return ''
    if any(getattr(row, 'suggest_source', '') == 'order' for row in profiles):
        return 'แนะนำจากไซซ์ที่คุณเลือกครั้งล่าสุด'
    return 'แนะนำจากผลสำรวจของคุณ'


def choice_events(product, size_label, extra_size=''):
    """แปลงไซซ์ที่เลือกในรอบนี้เป็นแถวประวัติ"""
    if not product:
        return []
    label = (size_label or '').strip()
    extra = (extra_size or '').strip()
    events = []
    if product.style == 'polo' or product.category == 'shirt':
        prefix = 'ชาย' if product.gender == 'male' else 'หญิง' if product.gender == 'female' else ''
        text = f'{prefix} {label}'.strip()
        if text:
            events.append(('shirt', product.style or 'polo', text))
    elif product.category == 'pants' or product.size_mode == 'waist':
        text = f'เอว {label}' if re.fullmatch(r'\d+', label) else label
        if text:
            events.append(('pants', product.style or 'pants', text))
    else:
        if label:
            events.append((product.category or 'set', product.style or 'set', label))
    if product.size_mode == 'set' and extra:
        events.append(('pants', product.style or 'set', f'เอว {extra}'))
    return events


def record_order_history(user, order, cart_items):
    code = normalize_emp_id(getattr(user, 'employee_id', None))
    if not code:
        return 0
    count = 0
    for item in cart_items:
        size = item.variant.size_label if item.variant else ''
        for category, style, text in choice_events(item.product, size, item.extra_size):
            db.session.add(UniformSizeHistory(
                employee_code=code,
                user_id=user.id,
                campaign_id=order.campaign_id,
                order_id=order.id,
                source='order',
                category=category,
                style=style[:40],
                size_label=text[:80],
                qty=item.qty or 1,
                created_at=order.submitted_at or datetime.now(),
            ))
            count += 1
    return count


def record_survey_history(rows):
    now = datetime.now()
    count = 0
    for row in rows:
        code = normalize_emp_id(row.get('employee_code'))
        if not code:
            continue
        db.session.add(UniformSizeHistory(
            employee_code=code,
            source='survey',
            category=(row.get('category') or '')[:20],
            style=(row.get('style') or '')[:40],
            size_label=(row.get('size_label') or '')[:80],
            qty=row.get('qty') or 1,
            created_at=now,
        ))
        count += 1
    return count


def backfill_size_history():
    """เติมประวัติครั้งแรกจากไซซ์สำรวจและคำขอที่ยังไม่ยกเลิก"""
    if UniformSizeHistory.query.limit(1).first():
        return 0
    count = 0
    for row in UniformSizeProfile.query.all():
        db.session.add(UniformSizeHistory(
            employee_code=row.employee_code,
            source='survey',
            category=row.category,
            style=row.style,
            size_label=row.size_label,
            qty=row.qty or 1,
        ))
        count += 1
    orders = (
        UniformOrderItem.query
        .join(UniformOrder, UniformOrderItem.order_id == UniformOrder.id)
        .filter(UniformOrder.status != 'cancelled')
        .all()
    )
    for item in orders:
        user = item.order.user if item.order else None
        code = normalize_emp_id(user.employee_id) if user else ''
        if not code or not item.product:
            continue
        size = item.size_label or ''
        extra = item.extra_size or ''
        if 'กางเกงเอว' in size and not extra:
            match = re.search(r'กางเกงเอว\s*(\d+)', size)
            extra = match.group(1) if match else ''
            size = size.split('·')[0].strip()
        for category, style, text in choice_events(item.product, size, extra):
            db.session.add(UniformSizeHistory(
                employee_code=code,
                user_id=user.id,
                campaign_id=item.order.campaign_id,
                order_id=item.order_id,
                source='order',
                category=category,
                style=style[:40],
                size_label=text[:80],
                qty=item.qty or 1,
                created_at=item.order.submitted_at or datetime.now(),
            ))
            count += 1
    if count:
        db.session.commit()
    return count
