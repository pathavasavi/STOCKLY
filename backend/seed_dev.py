"""
Development database seed script for Vantage Retail.

Usage:
  cd backend
  DEV_ADMIN_PASSWORD='...' DEV_STAFF_PASSWORD='...' .venv/bin/python seed_dev.py
  # or pass --admin-password / --staff-password, or omit to generate random dev passwords
"""

import argparse
from datetime import date, datetime, timedelta, timezone
import os
import secrets
import sys
from decimal import Decimal
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

# Ensure backend directory is on sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.core.config import get_settings
from app.core.rbac import Role
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models.entities import (
    AppSettings,
    Branch,
    BranchInventory,
    Festival,
    FestivalCategoryMapping,
    FestivalOccurrence,
    InventoryBatch,
    MovementType,
    PosBill,
    PosBillItem,
    Product,
    PurchaseOrder,
    PurchaseOrderItem,
    StockTransfer,
    StockTransferItem,
    Supplier,
    SupplierProduct,
    User,
    WorkspaceBusiness,
)
from app.services.inventory import apply_stock_movement
from app.services.purchasing import ensure_po_items_for_legacy_po

SEED_BRANCHES = [
    {
        "id": "br-mum",
        "code": "HYD-01",
        "name": "Dilsukhnagar Flagship",
        "city": "Dilsukhnagar, Hyderabad",
        "region": "South",
        "manager_name": "Rohan Deshmukh",
        "sqft": 18500,
        "staff_count": 44,
        "status": "Peak Load",
        "inventory_value": 8640000,
        "sku_count": 1420,
        "monthly_target": 4600000,
        "sales_share": 0.28,
        "gross_margin_pct": 31.4,
        "growth_pct": 14.2,
        "avg_order_value": 4920,
    },
    {
        "id": "br-blr",
        "code": "HYD-02",
        "name": "Madhapur HITEC",
        "city": "Madhapur, Hyderabad",
        "region": "South",
        "manager_name": "Ananya Nair",
        "sqft": 15200,
        "staff_count": 38,
        "status": "Optimal",
        "inventory_value": 7420000,
        "sku_count": 1310,
        "monthly_target": 4100000,
        "sales_share": 0.24,
        "gross_margin_pct": 29.8,
        "growth_pct": 11.8,
        "avg_order_value": 4680,
    },
    {
        "id": "br-del",
        "code": "HYD-03",
        "name": "Miyapur Cross",
        "city": "Miyapur, Hyderabad",
        "region": "South",
        "manager_name": "Vikramaditya Mehta",
        "sqft": 16800,
        "staff_count": 41,
        "status": "Attention",
        "inventory_value": 6950000,
        "sku_count": 1280,
        "monthly_target": 3900000,
        "sales_share": 0.21,
        "gross_margin_pct": 27.6,
        "growth_pct": 6.4,
        "avg_order_value": 4410,
    },
    {
        "id": "br-hyd",
        "code": "HYD-04",
        "name": "Madinaguda Hub",
        "city": "Madinaguda, Hyderabad",
        "region": "South",
        "manager_name": "Karthik Reddy",
        "sqft": 12400,
        "staff_count": 29,
        "status": "Optimal",
        "inventory_value": 4880000,
        "sku_count": 1090,
        "monthly_target": 2800000,
        "sales_share": 0.15,
        "gross_margin_pct": 29.1,
        "growth_pct": 16.5,
        "avg_order_value": 4540,
    },
    {
        "id": "br-pun",
        "code": "HYD-05",
        "name": "Jubilee Hills Central",
        "city": "Jubilee Hills, Hyderabad",
        "region": "South",
        "manager_name": "Sneha Kulkarni",
        "sqft": 10600,
        "staff_count": 24,
        "status": "Optimal",
        "inventory_value": 3910000,
        "sku_count": 980,
        "monthly_target": 2200000,
        "sales_share": 0.12,
        "gross_margin_pct": 28.4,
        "growth_pct": 9.2,
        "avg_order_value": 4190,
    },
]

SEED_PURCHASE_ORDERS = [
    {
        "id": "po-1",
        "po_number": "PO-2026-4412",
        "sku": "VR-APP-104",
        "product_name": "Merino Wool Crewneck Knit",
        "branch_id": "br-mum",
        "branch_name": "Dilsukhnagar Flagship",
        "supplier": "Raymond Fine Knits",
        "quantity": 180,
        "total_cost": 378000,
        "status": "Submitted",
        "eta_date": "Nov 30, 2026",
        "source": "Low Stock",
    },
    {
        "id": "po-2",
        "po_number": "PO-2026-4415",
        "sku": "VR-ELC-218",
        "product_name": "Noise-Canceling Wireless Earbuds",
        "branch_id": "br-blr",
        "branch_name": "Madhapur HITEC",
        "supplier": "Harman Retail Distribution",
        "quantity": 140,
        "total_cost": 434000,
        "status": "In Transit",
        "eta_date": "Nov 29, 2026",
        "source": "Low Stock",
    },
    {
        "id": "po-3",
        "po_number": "PO-2026-4418",
        "sku": "VR-APP-309",
        "product_name": "Tailored Wool-Blend Overcoat",
        "branch_id": "br-del",
        "branch_name": "Miyapur Cross",
        "supplier": "Monte Carlo Apparel",
        "quantity": 95,
        "total_cost": 427500,
        "status": "Draft",
        "eta_date": "Dec 03, 2026",
        "source": "Festival Buffer",
    },
    {
        "id": "po-4",
        "po_number": "PO-2026-4419",
        "sku": "VR-HOM-402",
        "product_name": "Egyptian Cotton 400TC Sheet Set",
        "branch_id": "br-hyd",
        "branch_name": "Madinaguda Hub",
        "supplier": "Welspun Home Textiles",
        "quantity": 110,
        "total_cost": 214500,
        "status": "Draft",
        "eta_date": "Dec 05, 2026",
        "source": "Low Stock",
    },
]

SEED_STOCK_TRANSFERS = [
    {
        "id": "tr-1",
        "transfer_number": "TR-2026-0001",
        "sku": "VR-APP-309",
        "product_name": "Tailored Wool-Blend Overcoat (Archive)",
        "from_branch_id": "br-pun",
        "from_branch_name": "Jubilee Hills Central",
        "from_branch_surplus": 68,
        "to_branch_id": "br-del",
        "to_branch_name": "Miyapur Cross",
        "to_branch_deficit": 11,
        "transfer_qty": 30,
        "estimated_transit_days": 2,
        "impact_note": "Prevents Miyapur stockout while keeping 38 units in Jubilee Hills",
        "priority": "High",
        "status": "Suggested",
        "is_invalid": False,
        "validation_error": None,
    },
    {
        "id": "tr-2",
        "transfer_number": "TR-2026-0002",
        "sku": "VR-ELC-218",
        "product_name": "Noise-Canceling Wireless Earbuds",
        "from_branch_id": "br-hyd",
        "from_branch_name": "Madinaguda Hub",
        "from_branch_surplus": 94,
        "to_branch_id": "br-blr",
        "to_branch_name": "Madhapur HITEC",
        "to_branch_deficit": 55,
        "transfer_qty": 40,
        "estimated_transit_days": 1,
        "impact_note": "Same-day shuttle covers 7 days of Madhapur HITEC demand",
        "priority": "High",
        "status": "Suggested",
        "is_invalid": True,
        "validation_error": "Invalid test record: SKU 'VR-ELC-218' was not found in the workspace product catalog and requires manual review.",
    },
    {
        "id": "tr-3",
        "transfer_number": "TR-2026-0003",
        "sku": "VR-FTW-511",
        "product_name": "Leather Chelsea Boots",
        "from_branch_id": "br-blr",
        "from_branch_name": "Madhapur HITEC",
        "from_branch_surplus": 52,
        "to_branch_id": "br-mum",
        "to_branch_name": "Dilsukhnagar Flagship",
        "to_branch_deficit": 24,
        "transfer_qty": 20,
        "estimated_transit_days": 2,
        "impact_note": "Balances Dilsukhnagar size availability ahead of weekend rush",
        "priority": "Medium",
        "status": "Suggested",
        "is_invalid": True,
        "validation_error": "Invalid test record: SKU 'VR-FTW-511' was not found in the workspace product catalog and requires manual review.",
    },
]


SEED_PRODUCTS = [
    {
        "name": "AeroSound ANC Wireless Headphones",
        "sku": "ELC-4821",
        "barcode": "8901425004821",
        "category": "Electronics",
        "brand": "AeroSound",
        "unit_of_measurement": "pcs",
        "cost_price": Decimal("5700.00"),
        "selling_price": Decimal("8499.00"),
        "tax_percentage": Decimal("18.00"),
        "status": "active",
        "stocks": {"br-mum": 48, "br-blr": 62, "br-del": 31, "br-hyd": 26, "br-pun": 17},
        "min_level": 12,
        "reorder_level": 25,
    },
    {
        "name": "Merino Blend Structured Overcoat",
        "sku": "APP-1094",
        "barcode": "8901425001094",
        "category": "Apparel",
        "brand": "Raymond Studio",
        "unit_of_measurement": "pcs",
        "cost_price": Decimal("3920.00"),
        "selling_price": Decimal("6999.00"),
        "tax_percentage": Decimal("12.00"),
        "status": "active",
        "stocks": {"br-mum": 28, "br-blr": 18, "br-del": 8, "br-hyd": 14, "br-pun": 52},
        "min_level": 15,
        "reorder_level": 35,
    },
    {
        "name": "Strider Pro Knit Running Shoes",
        "sku": "FTW-2210",
        "barcode": "8901425002210",
        "category": "Footwear",
        "brand": "Strider",
        "unit_of_measurement": "pair",
        "cost_price": Decimal("3398.00"),
        "selling_price": Decimal("5499.00"),
        "tax_percentage": Decimal("12.00"),
        "status": "active",
        "stocks": {"br-mum": 64, "br-blr": 45, "br-del": 39, "br-hyd": 34, "br-pun": 33},
        "min_level": 15,
        "reorder_level": 30,
    },
    {
        "name": "Nordic Ceramic Espresso Set (6-Pc)",
        "sku": "HOM-7730",
        "barcode": "8901425007730",
        "category": "Home & Living",
        "brand": "Verve Home",
        "unit_of_measurement": "set",
        "cost_price": Decimal("1920.00"),
        "selling_price": Decimal("3299.00"),
        "tax_percentage": Decimal("12.00"),
        "status": "active",
        "stocks": {"br-mum": 72, "br-blr": 58, "br-del": 44, "br-hyd": 46, "br-pun": 40},
        "min_level": 15,
        "reorder_level": 30,
    },
    {
        "name": "PulseFit AMOLED Smartwatch Series 4",
        "sku": "ELC-5102",
        "barcode": "8901425005102",
        "category": "Electronics",
        "brand": "PulseFit",
        "unit_of_measurement": "pcs",
        "cost_price": Decimal("8830.00"),
        "selling_price": Decimal("11999.00"),
        "tax_percentage": Decimal("18.00"),
        "status": "active",
        "stocks": {"br-mum": 11, "br-blr": 29, "br-del": 0, "br-hyd": 41, "br-pun": 19},
        "min_level": 12,
        "reorder_level": 30,
    },
    {
        "name": "Full-Grain Leather Commuter Tote",
        "sku": "ACC-3391",
        "barcode": "8901425003391",
        "category": "Accessories",
        "brand": "HideCraft",
        "unit_of_measurement": "pcs",
        "cost_price": Decimal("2620.00"),
        "selling_price": Decimal("4899.00"),
        "tax_percentage": Decimal("12.00"),
        "status": "active",
        "stocks": {"br-mum": 34, "br-blr": 29, "br-del": 26, "br-hyd": 21, "br-pun": 32},
        "min_level": 10,
        "reorder_level": 22,
    },
    {
        "name": "Selvedge Slim Tapered Denim",
        "sku": "APP-1482",
        "barcode": "8901425001482",
        "category": "Apparel",
        "brand": "Vantage Studio",
        "unit_of_measurement": "pcs",
        "cost_price": Decimal("2200.00"),
        "selling_price": Decimal("3799.00"),
        "tax_percentage": Decimal("12.00"),
        "status": "active",
        "stocks": {"br-mum": 44, "br-blr": 52, "br-del": 36, "br-hyd": 29, "br-pun": 29},
        "min_level": 12,
        "reorder_level": 25,
    },
    {
        "name": "Artisan Scented Soy Candle Trio",
        "sku": "HOM-8812",
        "barcode": "8901425008812",
        "category": "Home & Living",
        "brand": "Verve Home",
        "unit_of_measurement": "box",
        "cost_price": Decimal("780.00"),
        "selling_price": Decimal("1499.00"),
        "tax_percentage": Decimal("12.00"),
        "status": "active",
        "stocks": {"br-mum": 42, "br-blr": 14, "br-del": 38, "br-hyd": 35, "br-pun": 28},
        "min_level": 15,
        "reorder_level": 35,
    },
    {
        "name": "Quilted Thermal Puffer Jacket",
        "sku": "APP-1520",
        "barcode": "8901425001520",
        "category": "Apparel",
        "brand": "Alpine Knitwear",
        "unit_of_measurement": "pcs",
        "cost_price": Decimal("3100.00"),
        "selling_price": Decimal("5299.00"),
        "tax_percentage": Decimal("12.00"),
        "status": "active",
        "stocks": {"br-mum": 9, "br-blr": 31, "br-del": 26, "br-hyd": 18, "br-pun": 24},
        "min_level": 12,
        "reorder_level": 30,
    },
    {
        "name": "Chelsea Suede Weatherproof Boots",
        "sku": "FTW-2295",
        "barcode": "8901425002295",
        "category": "Footwear",
        "brand": "Solitaire Footwear",
        "unit_of_measurement": "pair",
        "cost_price": Decimal("3450.00"),
        "selling_price": Decimal("6299.00"),
        "tax_percentage": Decimal("12.00"),
        "status": "active",
        "stocks": {"br-mum": 26, "br-blr": 46, "br-del": 19, "br-hyd": 22, "br-pun": 19},
        "min_level": 12,
        "reorder_level": 28,
    },
    {
        "name": "MagCharge 3-in-1 Travel Dock",
        "sku": "ELC-4890",
        "barcode": "8901425004890",
        "category": "Electronics",
        "brand": "NexTech",
        "unit_of_measurement": "pcs",
        "cost_price": Decimal("2100.00"),
        "selling_price": Decimal("3699.00"),
        "tax_percentage": Decimal("18.00"),
        "status": "active",
        "stocks": {"br-mum": 35, "br-blr": 32, "br-del": 29, "br-hyd": 16, "br-pun": 27},
        "min_level": 12,
        "reorder_level": 28,
    },
    {
        "name": "Cashmere Blend Winter Scarf",
        "sku": "ACC-3410",
        "barcode": "8901425003410",
        "category": "Accessories",
        "brand": "Alpine Knitwear",
        "unit_of_measurement": "pcs",
        "cost_price": Decimal("1150.00"),
        "selling_price": Decimal("2199.00"),
        "tax_percentage": Decimal("5.00"),
        "status": "active",
        "stocks": {"br-mum": 40, "br-blr": 34, "br-del": 31, "br-hyd": 25, "br-pun": 22},
        "min_level": 15,
        "reorder_level": 35,
    },
    {
        "name": "Tailored Wool-Blend Overcoat (Archive)",
        "sku": "VR-APP-309",
        "barcode": "8901425090309",
        "category": "Apparel",
        "brand": "Monte Carlo",
        "unit_of_measurement": "pcs",
        "cost_price": Decimal("4500.00"),
        "selling_price": Decimal("7490.00"),
        "tax_percentage": Decimal("12.00"),
        "status": "active",
        "stocks": {"br-mum": 25, "br-blr": 24, "br-del": 14, "br-hyd": 19, "br-pun": 68},
        "min_level": 10,
        "reorder_level": 25,
    },
    {
        "name": "Artisan Belgian Truffle Chocolates Box",
        "sku": "FST-CHC-901",
        "barcode": "8901425090901",
        "category": "Chocolates",
        "brand": "CocoaCraft",
        "unit_of_measurement": "box",
        "cost_price": Decimal("420.00"),
        "selling_price": Decimal("799.00"),
        "tax_percentage": Decimal("18.00"),
        "status": "active",
        "stocks": {"br-mum": 22, "br-blr": 28, "br-del": 16, "br-hyd": 18, "br-pun": 15},
        "min_level": 15,
        "reorder_level": 35,
    },
    {
        "name": "Classic Plum Fruit Cake 500g",
        "sku": "FST-BAK-902",
        "barcode": "8901425090902",
        "category": "Cakes and bakery products",
        "brand": "Hearth & Crumb",
        "unit_of_measurement": "pcs",
        "cost_price": Decimal("310.00"),
        "selling_price": Decimal("599.00"),
        "tax_percentage": Decimal("12.00"),
        "status": "active",
        "stocks": {"br-mum": 14, "br-blr": 19, "br-del": 10, "br-hyd": 12, "br-pun": 11},
        "min_level": 12,
        "reorder_level": 30,
    },
    {
        "name": "Warm LED Fairy String Lights 10m",
        "sku": "FST-DEC-903",
        "barcode": "8901425090903",
        "category": "Decorative lights",
        "brand": "Lumina Home",
        "unit_of_measurement": "pcs",
        "cost_price": Decimal("240.00"),
        "selling_price": Decimal("499.00"),
        "tax_percentage": Decimal("18.00"),
        "status": "active",
        "stocks": {"br-mum": 35, "br-blr": 26, "br-del": 18, "br-hyd": 24, "br-pun": 20},
        "min_level": 15,
        "reorder_level": 35,
    },
    {
        "name": "Tabletop Festive Pine Tree & Ornaments",
        "sku": "FST-TRE-904",
        "barcode": "8901425090904",
        "category": "Christmas trees and decorations",
        "brand": "WinterGlow",
        "unit_of_measurement": "set",
        "cost_price": Decimal("850.00"),
        "selling_price": Decimal("1599.00"),
        "tax_percentage": Decimal("12.00"),
        "status": "active",
        "stocks": {"br-mum": 12, "br-blr": 16, "br-del": 9, "br-hyd": 11, "br-pun": 8},
        "min_level": 10,
        "reorder_level": 24,
    },
    {
        "name": "Signature Holiday Luxury Gift Hamper",
        "sku": "FST-GFT-905",
        "barcode": "8901425090905",
        "category": "Gifts",
        "brand": "Verve Gift Studio",
        "unit_of_measurement": "box",
        "cost_price": Decimal("1120.00"),
        "selling_price": Decimal("2199.00"),
        "tax_percentage": Decimal("12.00"),
        "status": "active",
        "stocks": {"br-mum": 18, "br-blr": 20, "br-del": 15, "br-hyd": 14, "br-pun": 12},
        "min_level": 12,
        "reorder_level": 28,
    },
    {
        "name": "Heritage Kaju Katli Festive Pack 500g",
        "sku": "FST-SWT-906",
        "barcode": "8901425090906",
        "category": "Sweets",
        "brand": "Royal Mithai",
        "unit_of_measurement": "box",
        "cost_price": Decimal("380.00"),
        "selling_price": Decimal("699.00"),
        "tax_percentage": Decimal("5.00"),
        "status": "active",
        "stocks": {"br-mum": 32, "br-blr": 29, "br-del": 26, "br-hyd": 24, "br-pun": 20},
        "min_level": 15,
        "reorder_level": 32,
    },
    {
        "name": "Kashmiri Almond & Cashew Royale Tin 500g",
        "sku": "FST-DRF-907",
        "barcode": "8901425090907",
        "category": "Dry fruits",
        "brand": "Valley Harvest",
        "unit_of_measurement": "tin",
        "cost_price": Decimal("540.00"),
        "selling_price": Decimal("949.00"),
        "tax_percentage": Decimal("12.00"),
        "status": "active",
        "stocks": {"br-mum": 29, "br-blr": 25, "br-del": 21, "br-hyd": 22, "br-pun": 18},
        "min_level": 12,
        "reorder_level": 30,
    },
    {
        "name": "Aged Raw Harvest Sona Masoori Rice 5kg",
        "sku": "FST-RIC-908",
        "barcode": "8901425090908",
        "category": "Rice",
        "brand": "Deccan Farms",
        "unit_of_measurement": "bag",
        "cost_price": Decimal("340.00"),
        "selling_price": Decimal("549.00"),
        "tax_percentage": Decimal("5.00"),
        "status": "active",
        "stocks": {"br-mum": 24, "br-blr": 22, "br-del": 18, "br-hyd": 20, "br-pun": 16},
        "min_level": 15,
        "reorder_level": 35,
    },
    {
        "name": "Organic Golden Block Jaggery 1kg",
        "sku": "FST-JAG-909",
        "barcode": "8901425090909",
        "category": "Jaggery",
        "brand": "Deccan Farms",
        "unit_of_measurement": "pack",
        "cost_price": Decimal("95.00"),
        "selling_price": Decimal("179.00"),
        "tax_percentage": Decimal("5.00"),
        "status": "active",
        "stocks": {"br-mum": 16, "br-blr": 19, "br-del": 12, "br-hyd": 15, "br-pun": 14},
        "min_level": 12,
        "reorder_level": 30,
    },
    {
        "name": "Sesame Tilgul Winter Brittle Pack",
        "sku": "FST-SES-910",
        "barcode": "8901425090910",
        "category": "Sesame",
        "brand": "Deccan Farms",
        "unit_of_measurement": "pack",
        "cost_price": Decimal("110.00"),
        "selling_price": Decimal("199.00"),
        "tax_percentage": Decimal("5.00"),
        "status": "active",
        "stocks": {"br-mum": 14, "br-blr": 18, "br-del": 15, "br-hyd": 12, "br-pun": 11},
        "min_level": 12,
        "reorder_level": 28,
    },
    {
        "name": "Medjool Premium Dates Box 500g",
        "sku": "FST-DAT-911",
        "barcode": "8901425090911",
        "category": "Dates",
        "brand": "Oasis Select",
        "unit_of_measurement": "box",
        "cost_price": Decimal("460.00"),
        "selling_price": Decimal("849.00"),
        "tax_percentage": Decimal("12.00"),
        "status": "active",
        "stocks": {"br-mum": 28, "br-blr": 26, "br-del": 24, "br-hyd": 21, "br-pun": 19},
        "min_level": 10,
        "reorder_level": 25,
    },
    {
        "name": "Brass Diya & Incense Puja Kit",
        "sku": "FST-PUJ-912",
        "barcode": "8901425090912",
        "category": "Puja items",
        "brand": "Vedic Craft",
        "unit_of_measurement": "kit",
        "cost_price": Decimal("290.00"),
        "selling_price": Decimal("549.00"),
        "tax_percentage": Decimal("5.00"),
        "status": "active",
        "stocks": {"br-mum": 34, "br-blr": 30, "br-del": 28, "br-hyd": 26, "br-pun": 22},
        "min_level": 10,
        "reorder_level": 25,
    },
]


SEED_SUPPLIERS = [
    {
        "code": "SUP-RAY-01",
        "name": "Raymond Apparel Supply",
        "contact_person": "Devendra Singhania",
        "phone": "+91 22 4092 8810",
        "email": "orders@raymondapparel.in",
        "address": "Plot 14, MIDC Textile Park, Thane West, Maharashtra 400604",
        "default_lead_time_days": 4,
        "skus": [("APP-1094", Decimal("3920.00"), 4, True), ("APP-1482", Decimal("2200.00"), 4, True)],
    },
    {
        "code": "SUP-NEX-02",
        "name": "NexTech Distribution",
        "contact_person": "Raghavendra Rao",
        "phone": "+91 80 4120 5560",
        "email": "procurement@nextechdist.in",
        "address": "42 Electronic City Phase II, Bengaluru, Karnataka 560100",
        "default_lead_time_days": 3,
        "skus": [("ELC-4821", Decimal("5700.00"), 3, True), ("ELC-5102", Decimal("8830.00"), 3, True), ("ELC-4890", Decimal("2100.00"), 3, True)],
    },
    {
        "code": "SUP-VRV-03",
        "name": "Verve Homeware Co.",
        "contact_person": "Kavita Bhandari",
        "phone": "+91 20 6640 3120",
        "email": "supply@vervehome.in",
        "address": "Unit 8, Chakan Industrial Area, Pune, Maharashtra 410501",
        "default_lead_time_days": 5,
        "skus": [("HOM-7730", Decimal("1920.00"), 5, True), ("HOM-8812", Decimal("780.00"), 5, True)],
    },
    {
        "code": "SUP-ALP-04",
        "name": "Alpine Knitwear Ltd.",
        "contact_person": "Harpreet Gill",
        "phone": "+91 11 4509 7721",
        "email": "b2b@alpineknit.in",
        "address": "Sector 63, Noida, Delhi NCR, Uttar Pradesh 201301",
        "default_lead_time_days": 6,
        "skus": [("APP-1520", Decimal("3100.00"), 6, True), ("ACC-3410", Decimal("1150.00"), 5, True), ("VR-APP-309", Decimal("4500.00"), 6, True)],
    },
    {
        "code": "SUP-SOL-05",
        "name": "Solitaire Footwear Ind.",
        "contact_person": "Farhan Qureshi",
        "phone": "+91 40 2319 4480",
        "email": "dispatch@solitairefootwear.in",
        "address": "IDA Nacharam, Hyderabad, Telangana 500076",
        "default_lead_time_days": 4,
        "skus": [("FTW-2210", Decimal("3398.00"), 4, True), ("FTW-2295", Decimal("3450.00"), 4, True), ("ACC-3391", Decimal("2620.00"), 4, True)],
    },
    {
        "code": "SUP-FST-06",
        "name": "Verve Festive & Gourmet Foods",
        "contact_person": "Nandini Chatterjee",
        "phone": "+91 22 6188 9020",
        "email": "orders@vervegourmet.in",
        "address": "Plot C-19, Turbhe APMC Food Park, Navi Mumbai 400705",
        "default_lead_time_days": 3,
        "skus": [
            ("FST-CHC-901", Decimal("420.00"), 3, True),
            ("FST-BAK-902", Decimal("310.00"), 3, True),
            ("FST-DEC-903", Decimal("240.00"), 4, True),
            ("FST-TRE-904", Decimal("850.00"), 4, True),
            ("FST-GFT-905", Decimal("1120.00"), 3, True),
            ("FST-SWT-906", Decimal("380.00"), 3, True),
            ("FST-DRF-907", Decimal("540.00"), 3, True),
            ("FST-RIC-908", Decimal("340.00"), 4, True),
            ("FST-JAG-909", Decimal("95.00"), 4, True),
            ("FST-SES-910", Decimal("110.00"), 4, True),
            ("FST-DAT-911", Decimal("460.00"), 4, True),
            ("FST-PUJ-912", Decimal("290.00"), 4, True),
        ],
    },
]


SEED_FESTIVALS = [
    {
        "code": "DIWALI",
        "name": "Diwali",
        "festival_category": "Cultural & Religious",
        "region": "All India",
        "alert_lead_days": 28,
        "default_uplift_pct": 65.0,
        "description": "Festival of Lights driving peak demand across sweets, chocolates, dry fruits, diyas, and gifting.",
        "occurrences": [
            (2025, date(2025, 10, 20), date(2025, 10, 18), date(2025, 10, 22), "Lunar Vikram Samvat Kartik Amavasya"),
            (2026, date(2026, 11, 8), date(2026, 11, 6), date(2026, 11, 10), "Lunar Kartik Amavasya 2026"),
            (2027, date(2027, 10, 29), date(2027, 10, 27), date(2027, 10, 31), "Lunar Kartik Amavasya 2027"),
        ],
        "mappings": [
            ("Sweets", 70.0, "High"),
            ("Chocolates", 60.0, "High"),
            ("Dry fruits", 75.0, "High"),
            ("Diyas and decorative lights", 85.0, "High"),
            ("Decorative lights", 70.0, "High"),
            ("Fruits", 40.0, "Medium"),
            ("Puja items", 65.0, "High"),
            ("Related groceries", 35.0, "Medium"),
            ("Home & Living", 40.0, "Medium"),
        ],
    },
    {
        "code": "DUSSEHRA",
        "name": "Dussehra",
        "festival_category": "Cultural & Religious",
        "region": "All India",
        "alert_lead_days": 21,
        "default_uplift_pct": 45.0,
        "description": "Vijayadashami celebrations lifting sweets, festive apparel, electronics gifting, and puja essentials.",
        "occurrences": [
            (2025, date(2025, 10, 2), date(2025, 9, 29), date(2025, 10, 2), None),
            (2026, date(2026, 10, 20), date(2026, 10, 17), date(2026, 10, 20), None),
            (2027, date(2027, 10, 10), date(2027, 10, 7), date(2027, 10, 10), None),
        ],
        "mappings": [
            ("Sweets", 50.0, "High"),
            ("Puja items", 45.0, "High"),
            ("Apparel", 35.0, "Medium"),
            ("Electronics", 30.0, "Medium"),
            ("Fruits", 30.0, "Medium"),
        ],
    },
    {
        "code": "SANKRANTI_PONGAL",
        "name": "Sankranti / Pongal",
        "festival_category": "Harvest Festival",
        "region": "All India",
        "alert_lead_days": 45,
        "default_uplift_pct": 55.0,
        "description": "Mid-January harvest celebration with strong staple demand in rice, jaggery, sesame, sugar, and seasonal sweets.",
        "occurrences": [
            (2025, date(2025, 1, 14), date(2025, 1, 13), date(2025, 1, 16), "Harvest window across Makar Sankranti & Pongal"),
            (2026, date(2026, 1, 14), date(2026, 1, 13), date(2026, 1, 16), None),
            (2027, date(2027, 1, 14), date(2027, 1, 13), date(2027, 1, 16), None),
        ],
        "mappings": [
            ("Rice", 60.0, "High"),
            ("Jaggery", 75.0, "High"),
            ("Sesame", 70.0, "High"),
            ("Sugar", 45.0, "High"),
            ("Seasonal festival products", 60.0, "Medium"),
            ("Sweets", 40.0, "Medium"),
        ],
    },
    {
        "code": "HOLI",
        "name": "Holi",
        "festival_category": "Cultural & Religious",
        "region": "All India",
        "alert_lead_days": 21,
        "default_uplift_pct": 50.0,
        "description": "Spring Festival of Colors boosting festive sweets, dry fruits, chocolates, and seasonal assortments.",
        "occurrences": [
            (2025, date(2025, 3, 14), date(2025, 3, 13), date(2025, 3, 14), None),
            (2026, date(2026, 3, 4), date(2026, 3, 3), date(2026, 3, 4), None),
            (2027, date(2027, 3, 22), date(2027, 3, 21), date(2027, 3, 22), None),
        ],
        "mappings": [
            ("Sweets", 55.0, "High"),
            ("Chocolates", 40.0, "Medium"),
            ("Dry fruits", 35.0, "Medium"),
            ("Seasonal festival products", 80.0, "High"),
        ],
    },
    {
        "code": "EID_UL_FITR",
        "name": "Eid",
        "festival_category": "Cultural & Religious",
        "region": "All India",
        "alert_lead_days": 21,
        "default_uplift_pct": 60.0,
        "description": "Eid celebrations (lunar Hijri calendar — dates shift ~11 days earlier each year) lifting dates, dry fruits, sweets, and groceries.",
        "occurrences": [
            (2025, date(2025, 3, 31), date(2025, 3, 29), date(2025, 4, 1), "Subject to crescent sighting"),
            (2026, date(2026, 3, 21), date(2026, 3, 19), date(2026, 3, 22), "Subject to crescent sighting"),
            (2027, date(2027, 3, 10), date(2027, 3, 8), date(2027, 3, 11), "Subject to crescent sighting"),
        ],
        "mappings": [
            ("Dates", 95.0, "High"),
            ("Dry fruits", 70.0, "High"),
            ("Sweets", 60.0, "High"),
            ("Fruits", 45.0, "Medium"),
            ("Related groceries", 40.0, "Medium"),
        ],
    },
    {
        "code": "CHRISTMAS",
        "name": "Christmas",
        "festival_category": "Year-End & Holiday",
        "region": "All India",
        "alert_lead_days": 30,
        "default_uplift_pct": 65.0,
        "description": "Year-end holiday and gifting season driving chocolates, plum cakes, decorative lights, trees, and gift hampers.",
        "occurrences": [
            (2025, date(2025, 12, 25), date(2025, 12, 20), date(2025, 12, 26), None),
            (2026, date(2026, 12, 25), date(2026, 12, 20), date(2026, 12, 26), "Peak holiday gifting & bakery week"),
            (2027, date(2027, 12, 25), date(2027, 12, 20), date(2027, 12, 26), None),
        ],
        "mappings": [
            ("Chocolates", 65.0, "High"),
            ("Cakes and bakery products", 80.0, "High"),
            ("Decorative lights", 75.0, "High"),
            ("Christmas trees and decorations", 90.0, "High"),
            ("Gifts", 60.0, "High"),
        ],
    },
    {
        "code": "GANESH_CHATURTHI",
        "name": "Ganesh Chaturthi",
        "festival_category": "Regional Cultural",
        "region": "West & Maharashtra",
        "alert_lead_days": 21,
        "default_uplift_pct": 55.0,
        "description": "10-day Western & Maharashtra festival driving modak sweets, puja kits, fruits, and decorative lighting.",
        "occurrences": [
            (2025, date(2025, 8, 27), date(2025, 8, 27), date(2025, 9, 6), None),
            (2026, date(2026, 9, 14), date(2026, 9, 14), date(2026, 9, 24), None),
            (2027, date(2027, 9, 4), date(2027, 9, 4), date(2027, 9, 14), None),
        ],
        "mappings": [
            ("Sweets", 65.0, "High"),
            ("Puja items", 75.0, "High"),
            ("Fruits", 45.0, "Medium"),
            ("Diyas and decorative lights", 40.0, "Medium"),
        ],
    },
    {
        "code": "RAKSHA_BANDHAN",
        "name": "Raksha Bandhan",
        "festival_category": "Cultural & Religious",
        "region": "All India",
        "alert_lead_days": 21,
        "default_uplift_pct": 55.0,
        "description": "Family gifting occasion uplifting chocolates, sweets, dry fruits, and gift packs.",
        "occurrences": [
            (2025, date(2025, 8, 9), date(2025, 8, 7), date(2025, 8, 9), None),
            (2026, date(2026, 8, 28), date(2026, 8, 26), date(2026, 8, 28), None),
            (2027, date(2027, 8, 17), date(2027, 8, 15), date(2027, 8, 17), None),
        ],
        "mappings": [
            ("Chocolates", 70.0, "High"),
            ("Sweets", 60.0, "High"),
            ("Dry fruits", 50.0, "High"),
            ("Gifts", 65.0, "High"),
        ],
    },
    {
        "code": "ONAM",
        "name": "Onam",
        "festival_category": "Harvest Festival",
        "region": "South & Kerala",
        "alert_lead_days": 21,
        "default_uplift_pct": 50.0,
        "description": "Southern harvest festival increasing rice, sweets, fruits, and traditional apparel demand.",
        "occurrences": [
            (2025, date(2025, 9, 5), date(2025, 9, 1), date(2025, 9, 7), None),
            (2026, date(2026, 8, 26), date(2026, 8, 22), date(2026, 8, 28), None),
            (2027, date(2027, 9, 12), date(2027, 9, 8), date(2027, 9, 14), None),
        ],
        "mappings": [
            ("Rice", 55.0, "High"),
            ("Sweets", 45.0, "High"),
            ("Fruits", 50.0, "Medium"),
            ("Apparel", 45.0, "High"),
        ],
    },
]


def seed(
    *,
    admin_password: str,
    staff_password: str,
    reset_passwords: bool = False,
) -> None:
    settings = get_settings()
    if settings.app_env.lower() == "production":
        raise RuntimeError("Refusing to run dev seed script in production environment.")

    with SessionLocal() as db:
        # 0. Approved Default Workspace Business for seeded AislePilot branches
        default_biz = db.scalar(
            select(WorkspaceBusiness).where(WorkspaceBusiness.registration_number == "CIN-AP-2026-0001")
        )
        if default_biz is None:
            default_biz = WorkspaceBusiness(
                business_name="AislePilot Retail Enterprises Pvt. Ltd.",
                trade_name="AislePilot Retail",
                registration_number="CIN-AP-2026-0001",
                business_category="Multi-Category Retail",
                registered_address="Cyber Towers, Madhapur, Hyderabad 500081",
                contact_phone="+91 22 4090 1000",
                contact_email="admin@vantageretail.in",
                challenge_code="AP-SEED",
                verification_status="Approved",
                submitted_at=datetime.now(timezone.utc),
                reviewed_at=datetime.now(timezone.utc),
            )
            db.add(default_biz)
            db.flush()

        # 1. Branches
        for b_data in SEED_BRANCHES:
            existing = db.get(Branch, b_data["id"])
            if existing is None:
                db.add(
                    Branch(
                        **b_data,
                        business_id=default_biz.id,
                        street_address=b_data["city"],
                        verification_status="Approved",
                    )
                )
            elif existing.business_id is None:
                existing.business_id = default_biz.id
                if not existing.street_address:
                    existing.street_address = existing.city

        db.flush()

        # 2. App Settings (business-scoped)
        if db.scalar(select(AppSettings).where(AppSettings.business_id == default_biz.id)) is None:
            legacy_row = db.get(AppSettings, 1)
            if legacy_row is not None and legacy_row.business_id is None:
                legacy_row.business_id = default_biz.id
            elif legacy_row is None:
                db.add(
                    AppSettings(
                        business_id=default_biz.id,
                        safety_cover_days=5,
                        auto_draft_festival_pos=True,
                        default_tax_rate_pct=12.0,
                    )
                )

        # 3. Purchase Orders & Stock Transfers
        for po_data in SEED_PURCHASE_ORDERS:
            if db.get(PurchaseOrder, po_data["id"]) is None:
                db.add(PurchaseOrder(**po_data))

        for tr_data in SEED_STOCK_TRANSFERS:
            existing_tr = db.get(StockTransfer, tr_data["id"])
            if existing_tr is None:
                from_branch_row = db.get(Branch, tr_data["from_branch_id"])
                biz_id = from_branch_row.business_id if from_branch_row else default_biz.id
                matched_prod = db.scalar(
                    select(Product).where(
                        func.lower(Product.sku) == tr_data["sku"].lower(),
                        Product.business_id == biz_id,
                    )
                )
                tr_row = StockTransfer(
                    **tr_data,
                    business_id=biz_id,
                    product_id=matched_prod.id if matched_prod else None,
                )
                db.add(tr_row)
                db.flush()
                db.add(
                    StockTransferItem(
                        transfer_id=tr_row.id,
                        product_id=matched_prod.id if matched_prod else None,
                        sku=tr_row.sku,
                        product_name=tr_row.product_name,
                        unit_of_measurement=(
                            matched_prod.unit_of_measurement if matched_prod else "pcs"
                        ),
                        requested_qty=tr_row.transfer_qty,
                        dispatched_qty=0,
                        received_qty=0,
                    )
                )

        # 4. Development Users across the 3 active roles (Owner, Branch Manager, Cashier)
        dev_users = [
            {
                "username": "admin",
                "email": "admin@vantageretail.in",
                "full_name": "Rohan Mehta",
                "role": Role.OWNER_ADMIN,
                "branch_id": None,
                "password": admin_password,
            },
            {
                "username": "mgr.dilsukh",
                "email": "dilsukh.mgr@vantageretail.in",
                "full_name": "Rohan Deshmukh",
                "role": Role.BRANCH_MANAGER,
                "branch_id": "br-mum",
                "password": staff_password,
            },
            {
                "username": "mgr.miyapur",
                "email": "miyapur.mgr@vantageretail.in",
                "full_name": "Vikramaditya Mehta",
                "role": Role.BRANCH_MANAGER,
                "branch_id": "br-del",
                "password": staff_password,
            },
            {
                "username": "cashier.dilsukh",
                "email": "cashier.dilsukh@vantageretail.in",
                "full_name": "Meera Joshi",
                "role": Role.CASHIER,
                "branch_id": "br-mum",
                "password": staff_password,
            },
        ]

        created_users = []
        for u_data in dev_users:
            existing_user = db.scalar(
                select(User).where(User.username == u_data["username"])
            )
            target_biz_id = u_data.get("business_id", default_biz.id)
            if existing_user is None:
                user = User(
                    username=u_data["username"],
                    email=u_data["email"],
                    full_name=u_data["full_name"],
                    password_hash=hash_password(u_data["password"]),
                    role=u_data["role"],
                    branch_id=u_data["branch_id"],
                    business_id=target_biz_id,
                    is_active=True,
                )
                db.add(user)
                created_users.append((u_data["username"], u_data["email"], u_data["role"].value, u_data["branch_id"], u_data["password"]))
            else:
                if existing_user.business_id is None and target_biz_id is not None:
                    existing_user.business_id = target_biz_id
                if reset_passwords:
                    existing_user.password_hash = hash_password(u_data["password"])
                    created_users.append((u_data["username"], u_data["email"], u_data["role"].value, u_data["branch_id"], u_data["password"]))

        db.flush()
        admin_user = db.scalar(select(User).where(User.username == "admin"))
        if admin_user is not None and default_biz.owner_user_id is None:
            default_biz.owner_user_id = admin_user.id
        if admin_user is not None and default_biz.reviewed_by_user_id is None:
            default_biz.reviewed_by_user_id = admin_user.id

        # 5. Seed Catalog Products, Branch Inventories & Opening Stock Movements
        admin_user = db.scalar(select(User).where(User.username == "admin"))
        if admin_user is not None:
            for p_data in SEED_PRODUCTS:
                product = db.scalar(
                    select(Product).where(
                        Product.business_id == default_biz.id,
                        Product.sku == p_data["sku"],
                    )
                )
                if product is None:
                    product = Product(
                        business_id=default_biz.id,
                        name=p_data["name"],
                        sku=p_data["sku"],
                        barcode=p_data["barcode"],
                        category=p_data["category"],
                        brand=p_data["brand"],
                        unit_of_measurement=p_data["unit_of_measurement"],
                        cost_price=p_data["cost_price"],
                        selling_price=p_data["selling_price"],
                        tax_percentage=p_data["tax_percentage"],
                        status=p_data["status"],
                    )
                    db.add(product)
                    db.flush()

                for b_id, qty in p_data["stocks"].items():
                    existing_inv = db.scalar(
                        select(BranchInventory).where(
                            BranchInventory.branch_id == b_id,
                            BranchInventory.product_id == product.id,
                        )
                    )
                    if existing_inv is None:
                        if qty > 0:
                            apply_stock_movement(
                                db,
                                branch_id=b_id,
                                product_id=product.id,
                                quantity_change=qty,
                                movement_type=MovementType.OPENING_STOCK,
                                user_id=admin_user.id,
                                reason="Initial branch opening stock",
                                reference_id="SEED-OPENING",
                                minimum_stock_level=p_data["min_level"],
                                reorder_level=p_data["reorder_level"],
                            )
                        else:
                            db.add(
                                BranchInventory(
                                    branch_id=b_id,
                                    product_id=product.id,
                                    available_quantity=0,
                                    minimum_stock_level=p_data["min_level"],
                                    reorder_level=p_data["reorder_level"],
                                )
                            )

        # 5b. Seed Suppliers, Supplier-Product links & backfill PO items/supplier_id
        products_by_sku = {
            p.sku: p
            for p in db.scalars(
                select(Product).where(Product.business_id == default_biz.id)
            ).all()
        }
        suppliers_by_name: dict[str, Supplier] = {}
        for s_data in SEED_SUPPLIERS:
            sup = db.scalar(
                select(Supplier).where(
                    Supplier.business_id == default_biz.id,
                    Supplier.code == s_data["code"],
                )
            )
            if sup is None:
                sup = Supplier(
                    business_id=default_biz.id,
                    code=s_data["code"],
                    name=s_data["name"],
                    contact_person=s_data["contact_person"],
                    phone=s_data["phone"],
                    email=s_data["email"],
                    address=s_data["address"],
                    default_lead_time_days=s_data["default_lead_time_days"],
                    status="active",
                )
                db.add(sup)
                db.flush()
            suppliers_by_name[sup.name] = sup
            for sku_code, u_cost, lead_days, preferred in s_data["skus"]:
                prod = products_by_sku.get(sku_code)
                if prod is None:
                    continue
                existing_link = db.scalar(
                    select(SupplierProduct).where(
                        SupplierProduct.supplier_id == sup.id,
                        SupplierProduct.product_id == prod.id,
                    )
                )
                if existing_link is None:
                    db.add(
                        SupplierProduct(
                            supplier_id=sup.id,
                            product_id=prod.id,
                            unit_cost=u_cost,
                            lead_time_days=lead_days,
                            is_preferred=preferred,
                        )
                    )

        db.flush()

        # Link existing seeded POs to Suppliers & PurchaseOrderItem rows
        for po in db.scalars(select(PurchaseOrder).options(joinedload(PurchaseOrder.items))).unique().all():
            if po.supplier_id is None:
                matched_sup = suppliers_by_name.get(po.supplier)
                if matched_sup is None and "Raymond" in po.supplier:
                    matched_sup = suppliers_by_name.get("Raymond Apparel Supply")
                elif matched_sup is None and "Harman" in po.supplier:
                    matched_sup = suppliers_by_name.get("NexTech Distribution")
                elif matched_sup is None and "Monte Carlo" in po.supplier:
                    matched_sup = suppliers_by_name.get("Alpine Knitwear Ltd.")
                elif matched_sup is None and "Welspun" in po.supplier:
                    matched_sup = suppliers_by_name.get("Verve Homeware Co.")
                if matched_sup:
                    po.supplier_id = matched_sup.id
            ensure_po_items_for_legacy_po(db, po)
            if float(po.total_amount or 0) == 0 and po.total_cost:
                po.subtotal_amount = Decimal(str(po.total_cost))
                po.total_amount = Decimal(str(po.total_cost))

        # Ensure an Approved PO exists ready for receiving demo in UI
        if db.scalar(select(PurchaseOrder).where(PurchaseOrder.id == "po-5")) is None:
            nex = suppliers_by_name.get("NexTech Distribution")
            ewatch = products_by_sku.get("ELC-5102")
            if nex and ewatch and admin_user:
                po5_sub = Decimal("8830.00") * 20
                po5_tax = (po5_sub * Decimal("0.18")).quantize(Decimal("0.01"))
                po5_tot = po5_sub + po5_tax
                po5 = PurchaseOrder(
                    id="po-5",
                    po_number="PO-2026-4421",
                    sku=ewatch.sku,
                    product_name=ewatch.name,
                    branch_id="br-del",
                    branch_name="Miyapur Cross",
                    supplier_id=nex.id,
                    supplier=nex.name,
                    quantity=20,
                    total_cost=int(round(float(po5_tot))),
                    subtotal_amount=po5_sub,
                    tax_amount=po5_tax,
                    discount_amount=Decimal("0.00"),
                    total_amount=po5_tot,
                    status="Approved",
                    eta_date="Dec 02, 2026",
                    source="Low Stock",
                    created_by_user_id=admin_user.id,
                    approved_by_user_id=admin_user.id,
                    approved_at=datetime.now(timezone.utc),
                )
                po5.items.append(
                    PurchaseOrderItem(
                        product_id=ewatch.id,
                        sku=ewatch.sku,
                        product_name=ewatch.name,
                        ordered_quantity=20,
                        received_quantity=0,
                        unit_cost=Decimal("8830.00"),
                        tax_percentage=Decimal("18.00"),
                        discount_amount=Decimal("0.00"),
                        line_subtotal=po5_sub,
                        line_tax=po5_tax,
                        line_total=po5_tot,
                    )
                )
                db.add(po5)

        # 6. Seed Indian Festival Calendar (multi-year occurrences & category mappings)
        for f_data in SEED_FESTIVALS:
            fest = db.scalar(select(Festival).where(Festival.code == f_data["code"]))
            if fest is None:
                fest = Festival(
                    code=f_data["code"],
                    name=f_data["name"],
                    festival_category=f_data["festival_category"],
                    region=f_data["region"],
                    alert_lead_days=f_data["alert_lead_days"],
                    default_uplift_pct=f_data["default_uplift_pct"],
                    description=f_data["description"],
                    is_active=True,
                )
                db.add(fest)
                db.flush()

            for yr, f_date, s_date, e_date, notes in f_data["occurrences"]:
                existing_occ = db.scalar(
                    select(FestivalOccurrence).where(
                        FestivalOccurrence.festival_id == fest.id,
                        FestivalOccurrence.year == yr,
                    )
                )
                if existing_occ is None:
                    db.add(
                        FestivalOccurrence(
                            festival_id=fest.id,
                            year=yr,
                            festival_date=f_date,
                            start_date=s_date,
                            end_date=e_date,
                            notes=notes,
                            updated_by_user_id=admin_user.id if admin_user else None,
                        )
                    )

            for cat_name, uplift_pct, priority in f_data["mappings"]:
                existing_map = db.scalar(
                    select(FestivalCategoryMapping).where(
                        FestivalCategoryMapping.festival_id == fest.id,
                        func.lower(FestivalCategoryMapping.category_name) == cat_name.lower(),
                    )
                )
                if existing_map is None:
                    db.add(
                        FestivalCategoryMapping(
                            festival_id=fest.id,
                            category_name=cat_name,
                            expected_uplift_pct=uplift_pct,
                            priority=priority,
                            is_active=True,
                            updated_by_user_id=admin_user.id if admin_user else None,
                        )
                    )

        # Approved incoming PO for Chocolates at Mumbai so incoming PO deduction is observable live
        if db.scalar(select(PurchaseOrder).where(PurchaseOrder.id == "po-6")) is None:
            gourmet_sup = suppliers_by_name.get("Verve Festive & Gourmet Foods")
            choc_prod = products_by_sku.get("FST-CHC-901")
            if gourmet_sup and choc_prod and admin_user:
                po6_sub = Decimal("420.00") * 15
                po6_tax = (po6_sub * Decimal("0.18")).quantize(Decimal("0.01"))
                po6_tot = po6_sub + po6_tax
                po6 = PurchaseOrder(
                    id="po-6",
                    po_number="PO-2026-4426",
                    sku=choc_prod.sku,
                    product_name=choc_prod.name,
                    branch_id="br-mum",
                    branch_name="Dilsukhnagar Flagship",
                    supplier_id=gourmet_sup.id,
                    supplier=gourmet_sup.name,
                    quantity=15,
                    total_cost=int(round(float(po6_tot))),
                    subtotal_amount=po6_sub,
                    tax_amount=po6_tax,
                    discount_amount=Decimal("0.00"),
                    total_amount=po6_tot,
                    status="Approved",
                    eta_date="Dec 05, 2026",
                    source="Festival Buffer",
                    notes="Approved pre-Christmas chocolate replenishment",
                    created_by_user_id=admin_user.id,
                    approved_by_user_id=admin_user.id,
                    approved_at=datetime.now(timezone.utc),
                )
                po6.items.append(
                    PurchaseOrderItem(
                        product_id=choc_prod.id,
                        sku=choc_prod.sku,
                        product_name=choc_prod.name,
                        ordered_quantity=15,
                        received_quantity=0,
                        unit_cost=Decimal("420.00"),
                        tax_percentage=Decimal("18.00"),
                        discount_amount=Decimal("0.00"),
                        line_subtotal=po6_sub,
                        line_tax=po6_tax,
                        line_total=po6_tot,
                    )
                )
                db.add(po6)

        # 7. Seed historical multi-branch POS bills for live Sales Analytics & Demand Forecasting
        cashier_user = db.scalar(select(User).where(User.username == "cashier.mumbai"))
        actor = cashier_user or admin_user
        products_by_sku = {p.sku: p for p in db.scalars(select(Product)).all()}

        bill_count = db.scalar(select(func.count(PosBill.id))) or 0
        if bill_count < 6 and actor is not None:
            now = datetime.now(timezone.utc)
            sample_orders = [
                ("INV-MUM-01-2001", "br-mum", "Aarav Shah", "UPI", 0, 0.0, "Paid", [("ELC-4821", 2), ("FTW-2210", 1)]),
                ("INV-BLR-02-2002", "br-blr", "Priya Nair", "Card", 1, 250.0, "Paid", [("ELC-4821", 3), ("APP-1482", 2)]),
                ("INV-DEL-03-2003", "br-del", "Kabir Malhotra", "Card", 2, 0.0, "Paid", [("APP-1094", 2), ("FTW-2295", 1)]),
                ("INV-HYD-04-2004", "br-hyd", "Sneha Rao", "UPI", 3, 150.0, "Paid", [("ELC-5102", 1), ("ELC-4890", 2)]),
                ("INV-PUN-05-2005", "br-pun", "Rutuja Deshpande", "Cash", 4, 0.0, "Paid", [("ACC-3391", 2), ("ACC-3410", 3)]),
                ("INV-MUM-01-2006", "br-mum", "Rhea Kapoor", "Card", 6, 300.0, "Paid", [("HOM-7730", 3), ("APP-1520", 1)]),
                ("INV-BLR-02-2007", "br-blr", "Aditya Menon", "UPI", 9, 0.0, "Paid", [("ELC-5102", 2), ("HOM-8812", 4)]),
                ("INV-DEL-03-2008", "br-del", "Meenakshi Iyer", "UPI", 12, 200.0, "Paid", [("APP-1094", 3), ("APP-1482", 2)]),
                ("INV-MUM-01-2009", "br-mum", "Devansh Jain", "Card", 16, 0.0, "Paid", [("FTW-2210", 3), ("ACC-3391", 1)]),
                ("INV-HYD-04-2010", "br-hyd", "Anusha Reddy", "UPI", 21, 0.0, "Paid", [("ELC-4821", 2), ("HOM-7730", 2)]),
                ("INV-BLR-02-2011", "br-blr", "Siddharth Kulkarni", "Card", 35, 0.0, "Paid", [("ELC-4821", 2), ("FTW-2295", 2)]),
                ("INV-MUM-01-2012", "br-mum", "Cancelled Demo", "Cash", 2, 0.0, "Cancelled", [("ELC-4821", 1)]),
            ]
            for bnum, b_id, cust, pay, days_ago, disc, bstatus, lines in sample_orders:
                if db.scalar(select(PosBill).where(PosBill.bill_number == bnum)) is not None:
                    continue
                bill_ts = now - timedelta(days=days_ago, hours=3)
                subtotal = 0.0
                tax_total = 0.0
                bill = PosBill(
                    bill_number=bnum,
                    branch_id=b_id,
                    cashier_user_id=actor.id,
                    cashier_name=actor.full_name,
                    customer_name=cust,
                    payment_method=pay,
                    subtotal=0.0,
                    discount_amount=disc,
                    tax_amount=0.0,
                    total_amount=0.0,
                    status=bstatus,
                    created_at=bill_ts,
                )
                line_drafts = []
                raw_sub = 0.0
                for sku, qty in lines:
                    prod = products_by_sku.get(sku)
                    if prod is None:
                        continue
                    uprice = float(prod.selling_price)
                    ltot = round(uprice * qty, 2)
                    raw_sub += ltot
                    line_drafts.append((prod, qty, uprice, ltot))
                if not line_drafts:
                    continue
                for prod, qty, uprice, ltot in line_drafts:
                    item_disc = round(disc * (ltot / raw_sub), 2) if disc > 0 and raw_sub > 0 else 0.0
                    net_s = round(max(0.0, ltot - item_disc), 2)
                    itax = round(net_s * (float(prod.tax_percentage) / 100.0), 2)
                    tax_total += itax
                    subtotal += ltot
                    bill.items.append(
                        PosBillItem(
                            product_id=prod.id,
                            sku=prod.sku,
                            product_name=prod.name,
                            category=prod.category,
                            quantity=qty,
                            unit_price=uprice,
                            cost_price_at_sale=float(prod.cost_price),
                            discount_amount=item_disc,
                            tax_amount=itax,
                            net_sales_amount=net_s,
                            line_total=ltot,
                        )
                    )
                bill.subtotal = round(subtotal, 2)
                bill.tax_amount = round(tax_total, 2)
                bill.total_amount = round(subtotal - disc + tax_total, 2)
                db.add(bill)

        # Deterministic 50-day daily POS time-series for forecasting, backtesting, and festival uplift learning
        marker_bill = db.scalar(select(PosBill).where(PosBill.bill_number == "INV-HIST-MUM-D01"))
        if marker_bill is None and actor is not None:
            now_utc = datetime.now(timezone.utc)
            today_d = now_utc.date()
            branch_scales = {
                "br-mum": ("MUM", 1.3),
                "br-blr": ("BLR", 1.15),
                "br-del": ("DEL", 1.05),
                "br-hyd": ("HYD", 0.9),
                "br-pun": ("PUN", 0.8),
            }
            sku_base_rates = [
                ("FST-CHC-901", 3.0),
                ("FST-BAK-902", 2.0),
                ("FST-DEC-903", 2.0),
                ("FST-TRE-904", 1.0),
                ("FST-GFT-905", 2.0),
                ("FST-SWT-906", 3.0),
                ("FST-DRF-907", 2.0),
                ("FST-RIC-908", 2.0),
                ("FST-PUJ-912", 1.5),
                ("ELC-4821", 2.0),
                ("APP-1094", 1.5),
                ("FTW-2210", 1.5),
                ("HOM-7730", 1.5),
                ("HOM-8812", 2.0),
            ]
            # Diwali 2026 pre-window for realistic historical festival surge
            diwali_start = date(2026, 10, 29)
            diwali_end = date(2026, 11, 8)
            festival_boost_skus = {
                "FST-SWT-906",
                "FST-DRF-907",
                "FST-CHC-901",
                "FST-PUJ-912",
                "FST-DEC-903",
                "HOM-7730",
                "HOM-8812",
            }

            for day_offset in range(0, 50):
                target_d = today_d - timedelta(days=day_offset)
                bill_ts = datetime(
                    target_d.year, target_d.month, target_d.day, 14, 30, 0, tzinfo=timezone.utc
                )
                is_weekend = target_d.weekday() >= 5
                is_friday = target_d.weekday() == 4
                dow_mult = 1.45 if is_weekend else (1.2 if is_friday else 0.88)
                # Slight rising seasonal trend in late Nov for holiday SKUs
                recency_mult = 1.15 if day_offset <= 14 else 1.0
                in_diwali_window = diwali_start <= target_d <= diwali_end

                for b_id, (b_tag, b_scale) in branch_scales.items():
                    bnum = f"INV-HIST-{b_tag}-D{day_offset:02d}"
                    if db.scalar(select(PosBill).where(PosBill.bill_number == bnum)) is not None:
                        continue
                    lines_for_day = []
                    for idx, (sku, base_rate) in enumerate(sku_base_rates):
                        prod = products_by_sku.get(sku)
                        if prod is None:
                            continue
                        # Deterministic variation by day + branch + sku
                        phase = (day_offset + idx) % 3
                        noise_mult = 1.15 if phase == 0 else (0.95 if phase == 1 else 0.85)
                        fest_mult = (
                            1.8
                            if (in_diwali_window and sku in festival_boost_skus)
                            else 1.0
                        )
                        hol_ramp = (
                            recency_mult
                            if sku in {"FST-CHC-901", "FST-BAK-902", "FST-DEC-903", "FST-GFT-905"}
                            else 1.0
                        )
                        qty = int(round(base_rate * b_scale * dow_mult * noise_mult * fest_mult * hol_ramp))
                        # Ensure sparse items still have realistic 0/1 days
                        if base_rate <= 1.2 and not is_weekend and phase == 2:
                            qty = 0
                        if qty > 0:
                            lines_for_day.append((prod, qty))

                    # Deliberately leave FST-SES-910 sparse (only 2 recent sales total across history)
                    if b_id == "br-mum" and day_offset in (2, 5):
                        ses_prod = products_by_sku.get("FST-SES-910")
                        if ses_prod is not None:
                            lines_for_day.append((ses_prod, 2))

                    if not lines_for_day:
                        continue

                    subtotal = 0.0
                    tax_total = 0.0
                    bill = PosBill(
                        bill_number=bnum,
                        branch_id=b_id,
                        cashier_user_id=actor.id,
                        cashier_name=actor.full_name,
                        customer_name=f"POS Walk-in ({b_tag})",
                        payment_method="UPI" if day_offset % 2 == 0 else "Card",
                        subtotal=0.0,
                        discount_amount=0.0,
                        tax_amount=0.0,
                        total_amount=0.0,
                        status="Paid",
                        created_at=bill_ts,
                    )
                    for prod, qty in lines_for_day:
                        uprice = float(prod.selling_price)
                        ltot = round(uprice * qty, 2)
                        itax = round(ltot * (float(prod.tax_percentage) / 100.0), 2)
                        subtotal += ltot
                        tax_total += itax
                        bill.items.append(
                            PosBillItem(
                                product_id=prod.id,
                                sku=prod.sku,
                                product_name=prod.name,
                                category=prod.category,
                                quantity=qty,
                                unit_price=uprice,
                                cost_price_at_sale=float(prod.cost_price),
                                discount_amount=0.0,
                                tax_amount=itax,
                                net_sales_amount=ltot,
                                line_total=ltot,
                            )
                        )
                    bill.subtotal = round(subtotal, 2)
                    bill.tax_amount = round(tax_total, 2)
                    bill.total_amount = round(subtotal + tax_total, 2)
                    db.add(bill)

        # 8. Seed perishable food batches with explicit expiry dates (never invented for non-perishables)
        today_batch = datetime.now(timezone.utc).date()
        batch_seeds = [
            ("br-mum", "FST-BAK-902", "BATCH-BAK-MUM-01", 8, -2, "Past shelf life; inspect & dispose"),
            ("br-mum", "FST-SWT-906", "BATCH-SWT-MUM-01", 14, 4, "Festival mithai batch expiring soon"),
            ("br-del", "FST-CHC-901", "BATCH-CHC-DEL-01", 16, 18, "Approaching expiry window"),
            ("br-blr", "FST-DRF-907", "BATCH-DRF-BLR-01", 25, 75, "Fresh dry fruit batch"),
        ]
        for b_id, sku, b_num, qty, exp_offset, notes in batch_seeds:
            prod = products_by_sku.get(sku)
            if prod is None:
                continue
            exists_b = db.scalar(
                select(InventoryBatch).where(
                    InventoryBatch.branch_id == b_id,
                    InventoryBatch.product_id == prod.id,
                    InventoryBatch.batch_number == b_num,
                )
            )
            if exists_b is None:
                db.add(
                    InventoryBatch(
                        business_id=default_biz.id,
                        branch_id=b_id,
                        product_id=prod.id,
                        batch_number=b_num,
                        quantity_remaining=qty,
                        received_date=today_batch - timedelta(days=30),
                        expiry_date=today_batch + timedelta(days=exp_offset),
                        notes=notes,
                        status="active",
                    )
                )

        db.commit()

    print("Vantage Retail development database seeded successfully.")
    if created_users:
        print("\nSeeded / Updated Development Accounts:")
        for uname, email, role, branch_id, pwd in created_users:
            branch_info = branch_id or "ALL"
            print(f"  - [{role}] username={uname} | email={email} | branch={branch_info} | password={pwd}")
    else:
        print("All development users already exist (pass --reset-passwords to update passwords).")


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed Vantage Retail development database")
    parser.add_argument(
        "--admin-password",
        default=os.environ.get("DEV_ADMIN_PASSWORD"),
        help="Development admin password (or set DEV_ADMIN_PASSWORD)",
    )
    parser.add_argument(
        "--staff-password",
        default=os.environ.get("DEV_STAFF_PASSWORD"),
        help="Development staff password (or set DEV_STAFF_PASSWORD)",
    )
    parser.add_argument(
        "--reset-passwords",
        action="store_true",
        help="Update password hashes for existing seeded users",
    )
    args = parser.parse_args()

    admin_pwd = args.admin_password or secrets.token_urlsafe(12)
    staff_pwd = args.staff_password or secrets.token_urlsafe(12)

    seed(
        admin_password=admin_pwd,
        staff_password=staff_pwd,
        reset_passwords=args.reset_passwords,
    )


if __name__ == "__main__":
    main()
