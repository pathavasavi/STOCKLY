from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import math
from typing import Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models.entities import (
    AppSettings,
    Branch,
    BranchInventory,
    InventoryBatch,
    MovementType,
    Product,
    PurchaseOrder,
    PurchaseReceipt,
    StockTransfer,
    StockTransferItem,
    Supplier,
    SupplierProduct,
    User,
)
from app.schemas import (
    ExpiryAlertsResponse,
    InventoryBatchCreateRequest,
    InventoryBatchOut,
)
from app.schemas.forecasting import (
    ExcessInventoryItemOut,
    ExcessInventoryResponse,
    TransferOpportunityOut,
)
from app.services.inventory import apply_stock_movement


def get_workspace_intelligence_settings(
    db: Session, business_id: Optional[int]
) -> dict:
    row = (
        db.scalar(select(AppSettings).where(AppSettings.business_id == business_id))
        if business_id is not None
        else db.get(AppSettings, 1)
    )
    return {
        "safety_cover_days": row.safety_cover_days if row is not None else 5,
        "safety_service_level_z": float(
            getattr(row, "safety_service_level_z", 1.65) if row is not None else 1.65
        ),
        "default_lead_time_days": int(
            getattr(row, "default_lead_time_days", 5) if row is not None else 5
        ),
        "default_lead_time_std_days": float(
            getattr(row, "default_lead_time_std_days", 1.0) if row is not None else 1.0
        ),
        "excess_stock_days_threshold": int(
            getattr(row, "excess_stock_days_threshold", 60) if row is not None else 60
        ),
        "expiry_warning_days": int(
            getattr(row, "expiry_warning_days", 30) if row is not None else 30
        ),
        "expiry_critical_days": int(
            getattr(row, "expiry_critical_days", 7) if row is not None else 7
        ),
    }


def load_in_transit_transfer_map(
    db: Session,
    *,
    branch_id: Optional[str] = None,
    business_id: Optional[int] = None,
) -> Dict[Tuple[str, str], int]:
    """
    Sum remaining in-transit transfer quantities (`dispatched_qty - received_qty`)
    heading TO each destination branch (`Dispatched` or `Partially Received`).
    Keyed by `(to_branch_id, sku.lower())`.
    """
    stmt = (
        select(StockTransfer)
        .options(joinedload(StockTransfer.items))
        .where(StockTransfer.status.in_(("Dispatched", "Partially Received")))
    )
    if branch_id:
        stmt = stmt.where(StockTransfer.to_branch_id == branch_id)
    if business_id is not None:
        stmt = stmt.where(
            StockTransfer.to_branch_id.in_(
                select(Branch.id).where(Branch.business_id == business_id)
            )
        )

    transfers = list(db.scalars(stmt).unique().all())
    in_transit: Dict[Tuple[str, str], int] = {}
    for tr in transfers:
        if tr.items:
            for it in tr.items:
                rem = max(0, int(it.dispatched_qty) - int(it.received_qty))
                if rem > 0:
                    key = (tr.to_branch_id, it.sku.strip().lower())
                    in_transit[key] = in_transit.get(key, 0) + rem
        else:
            rem = max(0, int(tr.dispatched_qty) - int(tr.received_qty))
            if rem > 0:
                key = (tr.to_branch_id, tr.sku.strip().lower())
                in_transit[key] = in_transit.get(key, 0) + rem
    return in_transit


def load_supplier_lead_time_stats(
    db: Session,
    *,
    business_id: Optional[int] = None,
) -> Dict[int, Tuple[float, float, int]]:
    """
    Compute observed `(mean_lead_days, std_lead_days, sample_count)` per `supplier_id`
    from actual `PurchaseReceipt.received_at - PurchaseOrder.order_date` records.
    """
    stmt = (
        select(PurchaseOrder.supplier_id, PurchaseOrder.order_date, PurchaseReceipt.received_at)
        .select_from(PurchaseReceipt)
        .join(PurchaseOrder, PurchaseOrder.id == PurchaseReceipt.purchase_order_id)
        .where(PurchaseOrder.supplier_id.is_not(None))
    )
    if business_id is not None:
        stmt = stmt.where(
            PurchaseOrder.branch_id.in_(
                select(Branch.id).where(Branch.business_id == business_id)
            )
        )

    samples_by_sup: Dict[int, List[float]] = {}
    for row in db.execute(stmt).all():
        if row.supplier_id is None or row.order_date is None or row.received_at is None:
            continue
        o_dt = row.order_date
        r_dt = row.received_at
        if o_dt.tzinfo is None:
            o_dt = o_dt.replace(tzinfo=timezone.utc)
        if r_dt.tzinfo is None:
            r_dt = r_dt.replace(tzinfo=timezone.utc)
        lag_days = (r_dt - o_dt).total_seconds() / 86400.0
        if 0.0 <= lag_days <= 90.0:
            samples_by_sup.setdefault(int(row.supplier_id), []).append(max(1.0, lag_days))

    out: Dict[int, Tuple[float, float, int]] = {}
    for sup_id, vals in samples_by_sup.items():
        if len(vals) >= 2:
            mean_l = sum(vals) / len(vals)
            var_l = sum((v - mean_l) ** 2 for v in vals) / len(vals)
            out[sup_id] = (round(mean_l, 2), round(math.sqrt(var_l), 2), len(vals))
    return out


def compute_safety_stock_and_rop(
    *,
    expected_daily_demand: float,
    demand_sigma: float,
    minimum_stock_level: int,
    reorder_level: int,
    has_sufficient_demand_history: bool,
    supplier_product: Optional[SupplierProduct],
    supplier_lead_stats: Dict[int, Tuple[float, float, int]],
    settings_cfg: dict,
) -> dict:
    """
    Compute statistical Safety Stock & Reorder Point transparently:
      SS = z * sqrt(L * sigma_d^2 + d^2 * sigma_L^2)
    Never claims data-driven lead time if historical receipt variance is unavailable.
    """
    z = float(settings_cfg["safety_service_level_z"])
    fallback_lt = int(settings_cfg["default_lead_time_days"])
    fallback_lt_std = float(settings_cfg["default_lead_time_std_days"])

    if supplier_product is not None and supplier_product.supplier_id in supplier_lead_stats:
        obs_mean, obs_std, obs_n = supplier_lead_stats[supplier_product.supplier_id]
        lead_time_days = max(1, int(round(obs_mean)))
        lead_time_std_days = obs_std
        lead_time_source = f"historical_po_receipts (n={obs_n})"
        has_lt_variance = True
    elif supplier_product is not None:
        cfg_lt = supplier_product.lead_time_days or supplier_product.supplier.default_lead_time_days
        lead_time_days = max(1, int(cfg_lt or fallback_lt))
        lead_time_std_days = fallback_lt_std
        lead_time_source = "supplier_configured_fallback"
        has_lt_variance = False
    else:
        lead_time_days = fallback_lt
        lead_time_std_days = fallback_lt_std
        lead_time_source = "workspace_default_fallback"
        has_lt_variance = False

    if not has_sufficient_demand_history:
        safety_stock = int(minimum_stock_level)
        reorder_point = max(int(reorder_level), int(minimum_stock_level))
        return {
            "safety_stock": safety_stock,
            "safety_stock_method": "minimum_stock_fallback",
            "reorder_point": reorder_point,
            "lead_time_days": lead_time_days,
            "lead_time_std_days": round(lead_time_std_days, 2),
            "lead_time_source": lead_time_source,
            "service_level_z": z,
        }

    var_term = (
        lead_time_days * (demand_sigma ** 2)
        + (expected_daily_demand ** 2) * (lead_time_std_days ** 2)
    )
    stat_ss = math.ceil(z * math.sqrt(max(0.0, var_term)))
    cover_ss = math.ceil(expected_daily_demand * int(settings_cfg["safety_cover_days"]))
    safety_stock = max(int(minimum_stock_level), stat_ss, cover_ss)

    demand_during_lt = math.ceil(expected_daily_demand * lead_time_days)
    reorder_point = max(int(reorder_level), demand_during_lt + safety_stock)

    method = (
        "demand_and_lead_time_variance"
        if has_lt_variance
        else "demand_variance_with_fallback_lead_time"
    )
    return {
        "safety_stock": safety_stock,
        "safety_stock_method": method,
        "reorder_point": reorder_point,
        "lead_time_days": lead_time_days,
        "lead_time_std_days": round(lead_time_std_days, 2),
        "lead_time_source": lead_time_source,
        "service_level_z": z,
    }


def detect_excess_inventory(
    db: Session,
    *,
    forecasts: list,
    business_id: Optional[int],
    branch_id: Optional[str] = None,
    include_cost: bool = True,
    as_of_date: Optional[date] = None,
) -> ExcessInventoryResponse:
    """
    Identify overstocked branch-SKU records where current on-hand stock significantly
    exceeds expected demand + safety stock, and match transfer opportunities to
    branches in the same workspace experiencing deficits for the same SKU.
    """
    ref_date = as_of_date or datetime.now(timezone.utc).date()
    cfg = get_workspace_intelligence_settings(db, business_id)
    threshold_days = int(cfg["excess_stock_days_threshold"])

    # Index all branch forecasts by product_id (across entire business for transfer matching!)
    by_product: Dict[int, list] = {}
    for fc in forecasts:
        by_product.setdefault(fc.product_id, []).append(fc)

    # If branch_id filter was applied when generating `forecasts`, load all workspace BranchInventory
    # for products that have excess in the target branch so transfer opportunities still work.
    excess_items: List[ExcessInventoryItemOut] = []
    total_excess_units = 0
    total_excess_val = 0.0

    for fc in forecasts:
        if branch_id and fc.branch_id != branch_id:
            continue
        daily = float(fc.expected_daily_demand)
        target_max = max(
            int(fc.reorder_level * 2),
            int(fc.safety_stock + math.ceil(daily * threshold_days)),
            20,
        )
        days_of_cover: Optional[float] = (
            round(fc.current_stock / daily, 1) if daily > 0.05 else None
        )

        is_excess = False
        if daily > 0.05:
            is_excess = (
                fc.current_stock > target_max
                and (days_of_cover or 0.0) > threshold_days
            )
        else:
            # Dead / ultra-slow stock check
            is_excess = fc.current_stock > max(fc.reorder_level * 2, 20)

        if not is_excess:
            continue

        excess_qty = max(0, int(fc.current_stock - target_max))
        if excess_qty <= 0:
            continue

        if days_of_cover is None or days_of_cover >= threshold_days * 2:
            risk = "High"
        elif days_of_cover >= threshold_days * 1.4:
            risk = "Medium"
        else:
            risk = "Low"

        unit_cost = float(fc.unit_cost) if (include_cost and fc.unit_cost is not None) else None
        excess_val = round(excess_qty * unit_cost, 2) if unit_cost is not None else None
        if excess_val is not None:
            total_excess_val += excess_val
        total_excess_units += excess_qty

        # Match transfer opportunities to deficit branches in the same workspace
        opportunities: List[TransferOpportunityOut] = []
        remaining_surplus = excess_qty
        peers = sorted(
            [p for p in by_product.get(fc.product_id, []) if p.branch_id != fc.branch_id],
            key=lambda p: (
                p.current_stock + p.incoming_po_qty + p.in_transit_transfer_qty
            )
            - max(p.reorder_point, p.reorder_level),
        )
        for peer in peers:
            if remaining_surplus <= 0:
                break
            peer_effective = (
                peer.current_stock + peer.incoming_po_qty + peer.in_transit_transfer_qty
            )
            peer_target = max(
                peer.reorder_point,
                peer.reorder_level,
                math.ceil(peer.expected_7d_demand + peer.safety_stock),
            )
            deficit = max(0, peer_target - peer_effective)
            if deficit > 0:
                sug_qty = min(remaining_surplus, deficit)
                if sug_qty > 0:
                    opportunities.append(
                        TransferOpportunityOut(
                            to_branch_id=peer.branch_id,
                            to_branch_code=peer.branch_code,
                            to_branch_name=peer.branch_name,
                            to_branch_current_stock=peer.current_stock,
                            to_branch_reorder_point=max(peer.reorder_point, peer.reorder_level),
                            to_branch_deficit=deficit,
                            suggested_transfer_qty=sug_qty,
                            reason=(
                                f"{peer.branch_code} has {peer.current_stock} on hand "
                                f"(effective {peer_effective} vs target {peer_target}; deficit {deficit}u)."
                            ),
                        )
                    )
                    remaining_surplus -= sug_qty

        cover_txt = (
            f"{days_of_cover:.1f} days of cover"
            if days_of_cover is not None
            else "minimal/zero recent sales velocity"
        )
        reason = (
            f"On-hand stock ({fc.current_stock}u) exceeds {threshold_days}-day holding target "
            f"({target_max}u) with {cover_txt}. Estimated excess: {excess_qty} units."
        )

        excess_items.append(
            ExcessInventoryItemOut(
                branch_id=fc.branch_id,
                branch_code=fc.branch_code,
                branch_name=fc.branch_name,
                product_id=fc.product_id,
                sku=fc.sku,
                product_name=fc.product_name,
                category=fc.category,
                unit_of_measurement=fc.unit_of_measurement,
                current_stock=fc.current_stock,
                in_transit_transfer_qty=fc.in_transit_transfer_qty,
                incoming_po_qty=fc.incoming_po_qty,
                expected_daily_demand=fc.expected_daily_demand,
                expected_30d_demand=fc.expected_30d_demand,
                days_of_cover=days_of_cover,
                target_max_stock=target_max,
                excess_quantity=excess_qty,
                unit_cost=unit_cost,
                excess_value=excess_val,
                holding_risk=risk,  # type: ignore[arg-type]
                reason=reason,
                transfer_opportunities=opportunities,
            )
        )

    excess_items.sort(
        key=lambda it: (
            0 if it.holding_risk == "High" else (1 if it.holding_risk == "Medium" else 2),
            -it.excess_quantity,
        )
    )

    return ExcessInventoryResponse(
        scope="all" if branch_id is None else branch_id,
        as_of_date=ref_date,
        excess_threshold_days=threshold_days,
        total_excess_items=len(excess_items),
        total_excess_units=total_excess_units,
        total_excess_value=round(total_excess_val, 2) if include_cost else None,
        items=excess_items,
    )


def _classify_batch_expiry(
    expiry_d: Optional[date],
    *,
    as_of: date,
    critical_days: int,
    warning_days: int,
) -> Tuple[Optional[int], str]:
    if expiry_d is None:
        return None, "No Expiry Recorded"
    days_left = (expiry_d - as_of).days
    if days_left < 0:
        return days_left, "Expired"
    if days_left <= critical_days:
        return days_left, "Expiring Soon"
    if days_left <= warning_days:
        return days_left, "Approaching Expiry"
    return days_left, "Healthy"


def _serialize_batch(
    batch: InventoryBatch,
    *,
    as_of: date,
    critical_days: int,
    warning_days: int,
) -> InventoryBatchOut:
    days_left, exp_status = _classify_batch_expiry(
        batch.expiry_date,
        as_of=as_of,
        critical_days=critical_days,
        warning_days=warning_days,
    )
    return InventoryBatchOut(
        id=batch.id,
        branch_id=batch.branch_id,
        branch_code=batch.branch.code,
        branch_name=batch.branch.name,
        product_id=batch.product_id,
        sku=batch.product.sku,
        product_name=batch.product.name,
        category=batch.product.category,
        unit_of_measurement=batch.product.unit_of_measurement,
        batch_number=batch.batch_number,
        quantity_remaining=batch.quantity_remaining,
        received_date=batch.received_date.isoformat(),
        expiry_date=batch.expiry_date.isoformat() if batch.expiry_date else None,
        days_until_expiry=days_left,
        expiry_status=exp_status,
        source_po_id=batch.source_po_id,
        notes=batch.notes,
        status=batch.status,
        created_at=batch.created_at,
    )


def create_inventory_batch(
    db: Session,
    *,
    current_user: User,
    payload: InventoryBatchCreateRequest,
    scoped_branch_id: str,
) -> InventoryBatchOut:
    branch = db.get(Branch, scoped_branch_id)
    if branch is None:
        raise HTTPException(status_code=404, detail="Branch not found")
    product = db.get(Product, payload.product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    if current_user.business_id is not None and (
        branch.business_id != current_user.business_id
        or product.business_id != current_user.business_id
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: batch belongs to another workspace",
        )

    rec_date = (
        date.fromisoformat(payload.received_date)
        if payload.received_date
        else datetime.now(timezone.utc).date()
    )
    exp_date = date.fromisoformat(payload.expiry_date) if payload.expiry_date else None
    batch_num = payload.batch_number.strip()

    existing = db.scalar(
        select(InventoryBatch).where(
            InventoryBatch.branch_id == branch.id,
            InventoryBatch.product_id == product.id,
            func.lower(InventoryBatch.batch_number) == batch_num.lower(),
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Batch '{batch_num}' already exists for {product.sku} at {branch.code}",
        )

    batch = InventoryBatch(
        business_id=branch.business_id or current_user.business_id,
        branch_id=branch.id,
        product_id=product.id,
        batch_number=batch_num,
        quantity_remaining=payload.quantity_remaining,
        received_date=rec_date,
        expiry_date=exp_date,
        source_po_id=payload.source_po_id,
        notes=payload.notes.strip() if payload.notes else None,
        status="active" if payload.quantity_remaining > 0 else "depleted",
    )
    db.add(batch)
    db.commit()

    loaded = db.scalar(
        select(InventoryBatch)
        .options(joinedload(InventoryBatch.branch), joinedload(InventoryBatch.product))
        .where(InventoryBatch.id == batch.id)
    )
    cfg = get_workspace_intelligence_settings(db, current_user.business_id)
    return _serialize_batch(
        loaded,  # type: ignore[arg-type]
        as_of=datetime.now(timezone.utc).date(),
        critical_days=cfg["expiry_critical_days"],
        warning_days=cfg["expiry_warning_days"],
    )


def compute_expiry_alerts(
    db: Session,
    *,
    business_id: Optional[int],
    branch_id: Optional[str] = None,
    only_alerts: bool = False,
    as_of_date: Optional[date] = None,
) -> ExpiryAlertsResponse:
    ref_date = as_of_date or datetime.now(timezone.utc).date()
    cfg = get_workspace_intelligence_settings(db, business_id)
    warning_days = int(cfg["expiry_warning_days"])
    critical_days = int(cfg["expiry_critical_days"])

    stmt = (
        select(InventoryBatch)
        .join(InventoryBatch.branch)
        .join(InventoryBatch.product)
        .options(joinedload(InventoryBatch.branch), joinedload(InventoryBatch.product))
        .where(
            InventoryBatch.status == "active",
            InventoryBatch.quantity_remaining > 0,
            Branch.is_active.is_(True),
        )
    )
    if business_id is not None:
        stmt = stmt.where(
            Branch.business_id == business_id,
            Product.business_id == business_id,
        )
    if branch_id:
        stmt = stmt.where(InventoryBatch.branch_id == branch_id)

    rows = list(db.scalars(stmt).all())
    serialized = [
        _serialize_batch(
            b, as_of=ref_date, critical_days=critical_days, warning_days=warning_days
        )
        for b in rows
    ]

    expired_cnt = sum(1 for x in serialized if x.expiry_status == "Expired")
    expiring_soon_cnt = sum(1 for x in serialized if x.expiry_status == "Expiring Soon")
    approaching_cnt = sum(1 for x in serialized if x.expiry_status == "Approaching Expiry")
    no_expiry_cnt = sum(1 for x in serialized if x.expiry_status == "No Expiry Recorded")

    if only_alerts:
        serialized = [
            x
            for x in serialized
            if x.expiry_status in ("Expired", "Expiring Soon", "Approaching Expiry")
        ]

    rank = {"Expired": 0, "Expiring Soon": 1, "Approaching Expiry": 2, "Healthy": 3, "No Expiry Recorded": 4}
    serialized.sort(
        key=lambda x: (
            rank.get(x.expiry_status, 5),
            x.days_until_expiry if x.days_until_expiry is not None else 99999,
        )
    )

    return ExpiryAlertsResponse(
        scope="all" if branch_id is None else branch_id,
        as_of_date=ref_date.isoformat(),
        warning_days=warning_days,
        critical_days=critical_days,
        expired_count=expired_cnt,
        expiring_soon_count=expiring_soon_cnt,
        approaching_expiry_count=approaching_cnt,
        total_tracked_batches=len(rows),
        batches_without_expiry=no_expiry_cnt,
        items=serialized,
    )


def dispose_expired_batch(
    db: Session,
    *,
    batch_id: int,
    current_user: User,
    reason: Optional[str] = None,
) -> InventoryBatchOut:
    batch = db.scalar(
        select(InventoryBatch)
        .options(joinedload(InventoryBatch.branch), joinedload(InventoryBatch.product))
        .where(InventoryBatch.id == batch_id)
        .with_for_update()
    )
    if batch is None:
        raise HTTPException(status_code=404, detail="Inventory batch not found")
    if current_user.business_id is not None and batch.branch.business_id != current_user.business_id:
        raise HTTPException(status_code=403, detail="Access denied")
    if current_user.role != "owner_admin" and current_user.branch_id is not None:
        if batch.branch_id != current_user.branch_id:
            raise HTTPException(status_code=403, detail="Access denied: batch belongs to another branch")
    if batch.status != "active" or batch.quantity_remaining <= 0:
        raise HTTPException(status_code=400, detail="Batch is already depleted or disposed")

    qty_to_remove = batch.quantity_remaining
    inv = db.scalar(
        select(BranchInventory).where(
            BranchInventory.branch_id == batch.branch_id,
            BranchInventory.product_id == batch.product_id,
        )
    )
    if inv is not None and inv.available_quantity >= qty_to_remove:
        apply_stock_movement(
            db,
            branch_id=batch.branch_id,
            product_id=batch.product_id,
            quantity_change=-qty_to_remove,
            movement_type=MovementType.WASTAGE_EXPIRY,
            user_id=current_user.id,
            reason=reason or f"Disposed batch {batch.batch_number} (expiry write-off)",
            reference_id=f"batch-{batch.id}",
        )

    batch.quantity_remaining = 0
    batch.status = "disposed"
    batch.notes = (
        f"{batch.notes} | Disposed: {reason}" if batch.notes and reason else (reason or batch.notes)
    )
    db.commit()
    db.refresh(batch)

    cfg = get_workspace_intelligence_settings(db, current_user.business_id)
    return _serialize_batch(
        batch,
        as_of=datetime.now(timezone.utc).date(),
        critical_days=cfg["expiry_critical_days"],
        warning_days=cfg["expiry_warning_days"],
    )
