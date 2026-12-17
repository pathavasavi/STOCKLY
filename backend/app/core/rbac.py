from enum import Enum
from typing import Dict, FrozenSet, List


class Role(str, Enum):
    OWNER_ADMIN = "owner_admin"
    BRANCH_MANAGER = "branch_manager"
    CASHIER = "cashier"


ROLE_LABELS: Dict[Role, str] = {
    Role.OWNER_ADMIN: "Owner",
    Role.BRANCH_MANAGER: "Branch Manager",
    Role.CASHIER: "Cashier",
}


ROLE_PERMISSIONS: Dict[Role, FrozenSet[str]] = {
    Role.OWNER_ADMIN: frozenset(
        {
            "branches:read_all",
            "branches:read_rankings",
            "branches:manage",
            "sales:view_company_profit",
            "sales:view_branch",
            "products:read",
            "products:view_cost",
            "products:manage",
            "inventory:read",
            "inventory:view_cost",
            "inventory:manage",
            "inventory:view_consolidated",
            "alerts:view",
            "forecasts:read",
            "forecasts:retrain",
            "festivals:manage",
            "notifications:read",
            "notifications:manage",
            "batches:read",
            "batches:manage",
            "suppliers:read",
            "suppliers:manage",
            "purchase_orders:read",
            "purchase_orders:manage",
            "purchase_orders:approve",
            "purchase_orders:receive",
            "purchase_orders:over_receive",
            "suggestions:view",
            "stock_transfers:read",
            "stock_transfers:manage",
            "stock_transfers:approve",
            "pos:access",
            "pos:create_bill",
            "pos:view_bills",
            "reports:view_all",
            "reports:view_branch",
            "reports:view_inventory",
            "users:manage",
            "settings:manage",
            "verification:submit",
            "verification:review",
            "verification:view_proofs",
        }
    ),
    Role.BRANCH_MANAGER: frozenset(
        {
            "branches:read_rankings",
            "sales:view_branch",
            "products:read",
            "inventory:read",
            "inventory:manage",
            "alerts:view",
            "forecasts:read",
            "notifications:read",
            "batches:read",
            "batches:manage",
            "suppliers:read",
            "purchase_orders:read",
            "purchase_orders:manage",
            "purchase_orders:receive",
            "suggestions:view",
            "stock_transfers:read",
            "stock_transfers:manage",
            "stock_transfers:approve",
            "pos:access",
            "pos:create_bill",
            "pos:view_bills",
            "reports:view_branch",
        }
    ),
    Role.CASHIER: frozenset(
        {
            "products:read",
            "pos:access",
            "pos:create_bill",
            "pos:view_bills",
            "notifications:read",
        }
    ),
}


ROLE_ALLOWED_SECTIONS: Dict[Role, List[str]] = {
    Role.OWNER_ADMIN: [
        "overview",
        "sales-analytics",
        "branch-performance",
        "products-stock",
        "suppliers",
        "purchase-orders",
        "stock-transfers",
        "demand-forecasting",
        "festival-alerts",
        "branches",
        "verification",
        "notifications",
        "users",
        "reports",
        "settings",
    ],
    Role.BRANCH_MANAGER: [
        "overview",
        "sales-analytics",
        "branch-performance",
        "products-stock",
        "suppliers",
        "purchase-orders",
        "stock-transfers",
        "demand-forecasting",
        "festival-alerts",
        "pos-billing",
        "notifications",
        "reports",
    ],
    Role.CASHIER: [
        "pos-billing",
    ],
}


ROLE_DEFAULT_SECTION: Dict[Role, str] = {
    Role.OWNER_ADMIN: "overview",
    Role.BRANCH_MANAGER: "overview",
    Role.CASHIER: "pos-billing",
}


def get_permissions_for_role(role: Role) -> List[str]:
    return sorted(ROLE_PERMISSIONS.get(role, frozenset()))


def has_permission(role: Role, permission: str) -> bool:
    return permission in ROLE_PERMISSIONS.get(role, frozenset())
