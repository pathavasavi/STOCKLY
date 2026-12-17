from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
from typing import Any, Dict, Iterable, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import and_, desc, or_, select
from sqlalchemy.orm import Session, joinedload

from app.core.rbac import Role
from app.models.entities import (
    Branch,
    BranchInventory,
    Notification,
    PosBill,
    Product,
    StockMovement,
    StockTransfer,
    User,
)
from app.schemas.notifications import (
    NotificationListResponse,
    NotificationOut,
    NotificationSyncResponse,
)
from app.services.analytics import query_branch_comparison, resolve_date_window
from app.services.forecasting import (
    generate_festival_alerts,
    generate_product_forecasts,
)
from app.services.inventory import compute_stock_state
from app.services.inventory_intelligence import (
    compute_expiry_alerts,
    detect_excess_inventory,
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _serialize_notification(n: Notification) -> NotificationOut:
    meta: Optional[Dict[str, Any]] = None
    if n.metadata_json:
        try:
            meta = json.loads(n.metadata_json)
        except Exception:
            meta = None
    return NotificationOut(
        id=n.id,
        branch_id=n.branch_id,
        branch_code=n.branch.code if n.branch else (meta or {}).get("branch_code"),
        branch_name=n.branch.name if n.branch else (meta or {}).get("branch_name"),
        target_role=n.target_role,
        category=n.category,
        severity=n.severity,  # type: ignore[arg-type]
        title=n.title,
        message=n.message,
        recommended_action=n.recommended_action,
        entity_type=n.entity_type,
        entity_id=n.entity_id,
        explanation_type=n.explanation_type,  # type: ignore[arg-type]
        explanation_summary=n.explanation_summary,
        metadata=meta,
        status=n.status,  # type: ignore[arg-type]
        is_read=n.is_read,
        read_at=n.read_at,
        created_at=n.created_at,
        updated_at=n.updated_at,
        resolved_at=n.resolved_at,
    )


def _upsert_notification(
    db: Session,
    *,
    business_id: Optional[int],
    branch_id: Optional[str],
    target_role: Optional[str],
    category: str,
    severity: str,
    title: str,
    message: str,
    recommended_action: Optional[str] = None,
    entity_type: Optional[str] = None,
    entity_id: Optional[str] = None,
    dedup_key: Optional[str] = None,
    explanation_type: str = "rule_based",
    explanation_summary: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> Tuple[Notification, str]:
    """
    Create or update an active notification deduplicated by `dedup_key`.
    Returns `(notification, action)` where `action` is `'created'` or `'updated'`.
    """
    now = _utc_now()
    meta_str = json.dumps(metadata, default=str) if metadata else None

    existing: Optional[Notification] = None
    if dedup_key:
        existing = db.scalar(
            select(Notification).where(
                Notification.dedup_key == dedup_key,
                Notification.status == "active",
            )
        )

    if existing is not None:
        changed = (
            existing.severity != severity
            or existing.title != title
            or existing.message != message
            or existing.recommended_action != recommended_action
            or existing.explanation_summary != explanation_summary
            or existing.metadata_json != meta_str
        )
        if changed:
            existing.severity = severity
            existing.title = title
            existing.message = message
            existing.recommended_action = recommended_action
            existing.explanation_type = explanation_type
            existing.explanation_summary = explanation_summary
            existing.metadata_json = meta_str
            existing.updated_at = now
        return existing, "updated" if changed else "unchanged"

    row = Notification(
        business_id=business_id,
        branch_id=branch_id,
        target_role=target_role,
        category=category,
        severity=severity,
        title=title,
        message=message,
        recommended_action=recommended_action,
        entity_type=entity_type,
        entity_id=entity_id,
        dedup_key=dedup_key,
        explanation_type=explanation_type,
        explanation_summary=explanation_summary,
        metadata_json=meta_str,
        status="active",
        is_read=False,
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    db.flush()
    return row, "created"


def emit_transfer_lifecycle_notification(
    db: Session,
    *,
    transfer: StockTransfer,
    event_stage: str,
    actor: User,
) -> None:
    """
    Emit role- and branch-scoped persistent notifications for all 8 transfer lifecycle events:
    created, submitted, approved, rejected, dispatched, partially_received, received, cancelled.
    """
    biz_id = transfer.business_id or actor.business_id
    stage_meta = {
        "created": ("medium", "Transfer Draft Created", "Review line items and submit for approval."),
        "submitted": ("high", "Transfer Request Submitted", "Approve or reject this stock transfer."),
        "approved": ("medium", "Transfer Approved", "Source branch should dispatch stock."),
        "rejected": ("high", "Transfer Rejected", "Review rejection reason and adjust request."),
        "dispatched": ("high", "Transfer Dispatched (In Transit)", "Destination branch should receive upon arrival."),
        "partially_received": ("high", "Transfer Partially Received", "Confirm remaining units in transit."),
        "received": ("info", "Transfer Completely Received", "Inventory updated at destination branch."),
        "cancelled": ("medium", "Transfer Cancelled", "No stock movement pending."),
    }
    severity, label, action_hint = stage_meta.get(
        event_stage, ("medium", f"Transfer {transfer.status}", "Inspect transfer details.")
    )
    cat = "transfer_approval" if event_stage == "submitted" else "transfer_status"
    ts_str = _utc_now().isoformat()

    common_meta = {
        "transfer_id": transfer.id,
        "transfer_number": transfer.transfer_number,
        "from_branch_id": transfer.from_branch_id,
        "from_branch_name": transfer.from_branch_name,
        "to_branch_id": transfer.to_branch_id,
        "to_branch_name": transfer.to_branch_name,
        "product_name": transfer.product_name,
        "sku": transfer.sku,
        "quantity": transfer.transfer_qty,
        "dispatched_qty": transfer.dispatched_qty,
        "received_qty": transfer.received_qty,
        "status": transfer.status,
        "event_stage": event_stage,
        "actor_name": actor.full_name,
        "event_at": ts_str,
    }
    msg = (
        f"{transfer.transfer_number}: {transfer.product_name} ({transfer.transfer_qty} units) "
        f"from {transfer.from_branch_name} to {transfer.to_branch_name} — status is now {transfer.status}."
    )
    expl = f"Rule-based workflow alert triggered by {actor.full_name} ({event_stage}) on {transfer.transfer_number}."

    # Notify Source Branch Manager, Destination Branch Manager, and Owner (company-wide visibility)
    targets = [
        (transfer.from_branch_id, "branch_manager", f"tr-{transfer.id}-{event_stage}-from"),
        (transfer.to_branch_id, "branch_manager", f"tr-{transfer.id}-{event_stage}-to"),
        (None, "owner_admin", f"tr-{transfer.id}-{event_stage}-owner"),
    ]
    for b_id, role_target, dkey in targets:
        _upsert_notification(
            db,
            business_id=biz_id,
            branch_id=b_id,
            target_role=role_target,
            category=cat,
            severity=severity,
            title=f"{label}: {transfer.transfer_number}",
            message=msg,
            recommended_action=action_hint,
            entity_type="stock_transfer",
            entity_id=transfer.id,
            dedup_key=dkey,
            explanation_type="rule_based",
            explanation_summary=expl,
            metadata=common_meta,
        )

    # Resolve any prior pending approval notification once approved/rejected/cancelled
    if event_stage in ("approved", "rejected", "cancelled"):
        pending_notifs = db.scalars(
            select(Notification).where(
                Notification.entity_type == "stock_transfer",
                Notification.entity_id == transfer.id,
                Notification.category == "transfer_approval",
                Notification.status == "active",
            )
        ).all()
        now = _utc_now()
        for pn in pending_notifs:
            pn.status = "resolved"
            pn.resolved_at = now
            pn.updated_at = now


def emit_stock_movement_notification(
    db: Session,
    *,
    branch: Branch,
    product: Product,
    movement: StockMovement,
    actor: User,
) -> None:
    """
    Emit Branch Manager (assigned branch) and Owner (company-wide with branch name)
    notifications when stock is added or updated via adjustments, receipts, returns, or wastage.
    """
    mv_val = movement.movement_type.value if hasattr(movement.movement_type, "value") else str(movement.movement_type)
    if mv_val not in ("opening_stock", "purchase_received", "stock_adjustment", "return", "wastage_expiry"):
        return

    sign = "+" if movement.quantity_change > 0 else ""
    severity = "high" if mv_val == "wastage_expiry" or movement.quantity_after <= 0 else "info"
    title_action = "Stock Added" if movement.quantity_change > 0 else "Stock Updated"
    msg = (
        f"{product.name} ({product.sku}) at {branch.name}: {sign}{movement.quantity_change} {product.unit_of_measurement} "
        f"({mv_val.replace('_', ' ')}). New balance: {movement.quantity_after}."
    )
    meta = {
        "branch_id": branch.id,
        "branch_code": branch.code,
        "branch_name": branch.name,
        "product_id": product.id,
        "sku": product.sku,
        "product_name": product.name,
        "quantity_change": movement.quantity_change,
        "quantity_after": movement.quantity_after,
        "movement_type": mv_val,
        "actor_name": actor.full_name,
    }
    action_hint = (
        "Inspect inventory ledger and review branch replenishment needs."
        if movement.quantity_after <= 10
        else "Review updated stock balance in Inventory."
    )
    expl = f"Rule-based inventory ledger event recorded by {actor.full_name}: {movement.reason or mv_val}."

    _upsert_notification(
        db,
        business_id=branch.business_id,
        branch_id=branch.id,
        target_role="branch_manager",
        category="stock_updated",
        severity=severity,
        title=f"{title_action}: {product.sku} ({branch.code})",
        message=msg,
        recommended_action=action_hint,
        entity_type="stock_movement",
        entity_id=str(movement.id),
        dedup_key=f"mv-{movement.id}-bm",
        explanation_type="rule_based",
        explanation_summary=expl,
        metadata=meta,
    )
    _upsert_notification(
        db,
        business_id=branch.business_id,
        branch_id=branch.id,
        target_role="owner_admin",
        category="stock_updated",
        severity=severity,
        title=f"{title_action} at {branch.name}: {product.sku}",
        message=msg,
        recommended_action=action_hint,
        entity_type="stock_movement",
        entity_id=str(movement.id),
        dedup_key=f"mv-{movement.id}-owner",
        explanation_type="rule_based",
        explanation_summary=expl,
        metadata=meta,
    )


def emit_pos_billing_notification(
    db: Session,
    *,
    bill: PosBill,
    event_type: str,
    low_stock_skus: Optional[List[str]] = None,
) -> None:
    """
    Emit POS & billing notifications strictly for Cashiers at the bill's branch.
    """
    branch = db.get(Branch, bill.branch_id)
    b_code = branch.code if branch else bill.branch_id
    b_name = branch.name if branch else bill.branch_id
    biz_id = bill.business_id or (branch.business_id if branch else None)

    if event_type == "bill_cancelled":
        title = f"POS Bill Cancelled: {bill.bill_number}"
        msg = (
            f"Bill {bill.bill_number} ({bill.customer_name}, ₹{float(bill.total_amount):,.2f}) "
            f"at {b_name} was cancelled and stock was restored."
        )
        sev = "medium"
        action = "Verify refund/void receipt in POS billing history."
    else:
        title = f"POS Bill Completed: {bill.bill_number}"
        msg = (
            f"Bill {bill.bill_number} paid via {bill.payment_method} for ₹{float(bill.total_amount):,.2f} "
            f"at {b_name}."
        )
        sev = "info"
        action = "Print or review receipt in POS Register."

    _upsert_notification(
        db,
        business_id=biz_id,
        branch_id=bill.branch_id,
        target_role="cashier",
        category=f"pos_{event_type}",
        severity=sev,
        title=title,
        message=msg,
        recommended_action=action,
        entity_type="pos_bill",
        entity_id=str(bill.id),
        dedup_key=f"pos-{bill.id}-{event_type}",
        explanation_type="rule_based",
        explanation_summary="POS billing transaction event.",
        metadata={
            "bill_id": bill.id,
            "bill_number": bill.bill_number,
            "branch_id": bill.branch_id,
            "branch_code": b_code,
            "branch_name": b_name,
            "total_amount": float(bill.total_amount),
            "payment_method": bill.payment_method,
        },
    )

    if low_stock_skus:
        sku_txt = ", ".join(low_stock_skus[:5])
        _upsert_notification(
            db,
            business_id=biz_id,
            branch_id=bill.branch_id,
            target_role="cashier",
            category="pos_checkout_alert",
            severity="high",
            title=f"POS Low/Zero Stock Alert ({b_code})",
            message=f"Checkout on {bill.bill_number} brought {sku_txt} to low/zero shelf stock at {b_name}.",
            recommended_action="Inform the Branch Manager if a customer requests additional units.",
            entity_type="pos_bill",
            entity_id=str(bill.id),
            dedup_key=f"pos-lowstock-{bill.id}",
            explanation_type="rule_based",
            explanation_summary="POS checkout triggered low-stock shelf warning.",
            metadata={"bill_number": bill.bill_number, "skus": low_stock_skus, "branch_name": b_name},
        )


def sync_inventory_and_insight_notifications(
    db: Session,
    *,
    business_id: Optional[int],
    branch_id: Optional[str] = None,
    include_owner_insights: bool = True,
) -> Tuple[int, int, int]:
    """
    Reconcile active condition-based notifications against live PostgreSQL records:
    - Low stock, predicted stock shortages, restocking/reorder recommendations
    - Excess inventory & transfer opportunities
    - Expiring soon & expired stock batches
    - Unusual demand surges & upcoming festival demand alerts
    - Pending transfer approvals
    - Owner-only top/underperforming branch performance insights
    Automatically resolves cleared conditions and prevents duplicate active rows.
    """
    created = 0
    updated = 0
    resolved = 0
    seen_active_keys: set[str] = set()
    managed_categories = {
        "low_stock",
        "stock_shortage",
        "restock_recommendation",
        "reorder_required",
        "excess_inventory",
        "expiring_soon",
        "expired_stock",
        "demand_surge",
        "festival_demand",
        "transfer_approval",
        *(["branch_performance"] if include_owner_insights else []),
    }

    def _track(res_tuple: Tuple[Notification, str], dkey: str) -> None:
        nonlocal created, updated
        seen_active_keys.add(dkey)
        if res_tuple[1] == "created":
            created += 1
        elif res_tuple[1] == "updated":
            updated += 1

    # 1. Forecasts -> low stock, shortages, restocking/reorder, demand surges, excess inventory
    all_forecasts, _ = generate_product_forecasts(
        db, branch_id=None, business_id=business_id
    )
    scoped_forecasts = (
        [f for f in all_forecasts if f.branch_id == branch_id]
        if branch_id
        else all_forecasts
    )

    for fc in scoped_forecasts:
        eff_supply = fc.current_stock + fc.incoming_po_qty + fc.in_transit_transfer_qty
        meta_base = {
            "branch_id": fc.branch_id,
            "branch_code": fc.branch_code,
            "branch_name": fc.branch_name,
            "product_id": fc.product_id,
            "sku": fc.sku,
            "product_name": fc.product_name,
            "current_stock": fc.current_stock,
            "incoming_po_qty": fc.incoming_po_qty,
            "in_transit_transfer_qty": fc.in_transit_transfer_qty,
            "safety_stock": fc.safety_stock,
            "expected_7d_demand": fc.expected_7d_demand,
            "recommended_order_qty": fc.recommended_order_qty,
        }

        # Low stock / out of stock
        threshold = max(fc.minimum_stock_level, fc.reorder_level)
        if fc.current_stock <= threshold:
            sev = "critical" if fc.current_stock <= fc.minimum_stock_level else "high"
            dkey = f"cond-lowstock-{fc.branch_id}-{fc.product_id}"
            _track(
                _upsert_notification(
                    db,
                    business_id=business_id,
                    branch_id=fc.branch_id,
                    target_role=None,
                    category="low_stock",
                    severity=sev,
                    title=f"{'Out of Stock' if fc.current_stock == 0 else 'Low Stock'}: {fc.product_name} ({fc.branch_code})",
                    message=(
                        f"{fc.product_name} ({fc.sku}) at {fc.branch_name} has {fc.current_stock} units on hand "
                        f"(min {fc.minimum_stock_level}, reorder {fc.reorder_level})."
                    ),
                    recommended_action=(
                        f"Review replenishment of +{fc.recommended_order_qty} units."
                        if fc.recommended_order_qty > 0
                        else "Monitor incoming PO/in-transit stock."
                    ),
                    entity_type="branch_inventory",
                    entity_id=f"{fc.branch_id}:{fc.product_id}",
                    dedup_key=dkey,
                    explanation_type="rule_based",
                    explanation_summary=f"On-hand ({fc.current_stock}) <= threshold ({threshold}).",
                    metadata=meta_base,
                ),
                dkey,
            )

        # Predicted 7d stock shortage
        if not fc.is_insufficient_history and fc.expected_7d_demand > eff_supply and fc.expected_7d_demand > 0:
            shortfall = round(fc.expected_7d_demand - eff_supply, 1)
            dkey = f"cond-shortage-{fc.branch_id}-{fc.product_id}"
            _track(
                _upsert_notification(
                    db,
                    business_id=business_id,
                    branch_id=fc.branch_id,
                    target_role=None,
                    category="stock_shortage",
                    severity="critical" if fc.current_stock < fc.expected_7d_demand * 0.5 else "high",
                    title=f"Predicted 7d Shortage: {fc.sku} at {fc.branch_code}",
                    message=(
                        f"7-day forecasted demand ({fc.expected_7d_demand}u) at {fc.branch_name} exceeds "
                        f"effective supply ({eff_supply}u = {fc.current_stock} on hand + {fc.incoming_po_qty} PO + "
                        f"{fc.in_transit_transfer_qty} in-transit) by {shortfall} units."
                    ),
                    recommended_action=f"Draft PO or inter-branch transfer for at least {max(1, int(round(shortfall)))} units.",
                    entity_type="demand_forecast",
                    entity_id=f"{fc.branch_id}:{fc.product_id}",
                    dedup_key=dkey,
                    explanation_type=fc.explanation_type,
                    explanation_summary=fc.recommendation_reason,
                    metadata=meta_base,
                ),
                dkey,
            )

        # Restocking & Reorder recommendation
        if fc.recommended_order_qty > 0:
            dkey = f"cond-restock-{fc.branch_id}-{fc.product_id}"
            _track(
                _upsert_notification(
                    db,
                    business_id=business_id,
                    branch_id=fc.branch_id,
                    target_role=None,
                    category="restock_recommendation",
                    severity="high" if eff_supply <= fc.reorder_point else "medium",
                    title=f"Restock Recommended: +{fc.recommended_order_qty} {fc.sku} ({fc.branch_code})",
                    message=(
                        f"{fc.product_name} at {fc.branch_name} needs +{fc.recommended_order_qty} units. "
                        f"Supplier: {fc.preferred_supplier_name or 'Unassigned'}."
                    ),
                    recommended_action="Open Demand Forecasting or Purchase Suggestions to review & draft a PO.",
                    entity_type="restock_recommendation",
                    entity_id=f"{fc.branch_id}:{fc.product_id}",
                    dedup_key=dkey,
                    explanation_type=fc.explanation_type,
                    explanation_summary=fc.recommendation_reason,
                    metadata=meta_base,
                ),
                dkey,
            )

        # Unusual demand surge (recent 7d daily rate >= 1.5x prior 21d daily rate)
        if fc.recent_30d_units >= 10 and fc.recent_7d_units >= 5:
            prior_23_units = max(0, fc.recent_30d_units - fc.recent_7d_units)
            prior_daily = prior_23_units / 23.0
            recent_daily = fc.recent_7d_units / 7.0
            if prior_daily > 0.2 and recent_daily >= prior_daily * 1.5:
                surge_pct = round(((recent_daily - prior_daily) / prior_daily) * 100.0, 1)
                dkey = f"cond-surge-{fc.branch_id}-{fc.product_id}"
                _track(
                    _upsert_notification(
                        db,
                        business_id=business_id,
                        branch_id=fc.branch_id,
                        target_role=None,
                        category="demand_surge",
                        severity="high",
                        title=f"Unusual Demand Surge (+{surge_pct}%): {fc.sku} ({fc.branch_code})",
                        message=(
                            f"{fc.product_name} at {fc.branch_name} accelerated to {recent_daily:.1f}/day over the last 7 days "
                            f"vs {prior_daily:.1f}/day prior baseline (+{surge_pct}%)."
                        ),
                        recommended_action="Verify shelf stock and expedite replenishment if safety stock is tight.",
                        entity_type="demand_forecast",
                        entity_id=f"{fc.branch_id}:{fc.product_id}",
                        dedup_key=dkey,
                        explanation_type=fc.explanation_type,
                        explanation_summary=(
                            f"Recent 7d daily rate ({recent_daily:.2f}) exceeded prior 23d daily rate ({prior_daily:.2f}) by {surge_pct}%."
                        ),
                        metadata={**meta_base, "surge_pct": surge_pct},
                    ),
                    dkey,
                )

    # 2. Excess Inventory & Transfer Opportunities
    excess_res = detect_excess_inventory(
        db,
        forecasts=all_forecasts,
        business_id=business_id,
        branch_id=branch_id,
        include_cost=True,
    )
    for ex in excess_res.items:
        dkey = f"cond-excess-{ex.branch_id}-{ex.product_id}"
        opp_txt = (
            f" Can transfer {ex.transfer_opportunities[0].suggested_transfer_qty}u to {ex.transfer_opportunities[0].to_branch_name}."
            if ex.transfer_opportunities
            else ""
        )
        _track(
            _upsert_notification(
                db,
                business_id=business_id,
                branch_id=ex.branch_id,
                target_role=None,
                category="excess_inventory",
                severity="high" if ex.holding_risk == "High" else "medium",
                title=f"Excess Stock ({ex.holding_risk} Risk): {ex.sku} at {ex.branch_code}",
                message=f"{ex.product_name} at {ex.branch_name} has {ex.excess_quantity} excess units ({ex.current_stock} on hand).{opp_txt}",
                recommended_action=(
                    f"Initiate stock transfer to {ex.transfer_opportunities[0].to_branch_code}."
                    if ex.transfer_opportunities
                    else "Pause purchasing and consider promotional clearance."
                ),
                entity_type="excess_inventory",
                entity_id=f"{ex.branch_id}:{ex.product_id}",
                dedup_key=dkey,
                explanation_type="rule_based",
                explanation_summary=ex.reason,
                metadata={
                    "branch_id": ex.branch_id,
                    "branch_code": ex.branch_code,
                    "branch_name": ex.branch_name,
                    "sku": ex.sku,
                    "excess_quantity": ex.excess_quantity,
                    "holding_risk": ex.holding_risk,
                },
            ),
            dkey,
        )

    # 3. Batch Expiry Alerts (from real InventoryBatch rows only)
    expiry_res = compute_expiry_alerts(
        db, business_id=business_id, branch_id=branch_id, only_alerts=True
    )
    for batch in expiry_res.items:
        is_expired = batch.expiry_status == "Expired"
        cat = "expired_stock" if is_expired else "expiring_soon"
        sev = "critical" if is_expired or batch.expiry_status == "Expiring Soon" else "medium"
        dkey = f"cond-expiry-{batch.id}"
        days_msg = (
            f"expired {abs(batch.days_until_expiry or 0)} day(s) ago"
            if is_expired
            else f"expires in {batch.days_until_expiry} day(s) ({batch.expiry_date})"
        )
        _track(
            _upsert_notification(
                db,
                business_id=business_id,
                branch_id=batch.branch_id,
                target_role=None,
                category=cat,
                severity=sev,
                title=f"{batch.expiry_status}: {batch.product_name} ({batch.batch_number})",
                message=(
                    f"Batch {batch.batch_number} ({batch.quantity_remaining} {batch.unit_of_measurement}) of "
                    f"{batch.product_name} at {batch.branch_name} {days_msg}."
                ),
                recommended_action=(
                    "Dispose expired batch immediately and record wastage."
                    if is_expired
                    else "Prioritize batch sell-through or markdown before expiry."
                ),
                entity_type="inventory_batch",
                entity_id=str(batch.id),
                dedup_key=dkey,
                explanation_type="rule_based",
                explanation_summary=f"Recorded batch expiry date {batch.expiry_date} vs warning period ({expiry_res.warning_days}d).",
                metadata={
                    "batch_id": batch.id,
                    "batch_number": batch.batch_number,
                    "branch_id": batch.branch_id,
                    "branch_code": batch.branch_code,
                    "branch_name": batch.branch_name,
                    "sku": batch.sku,
                    "expiry_date": batch.expiry_date,
                    "days_until_expiry": batch.days_until_expiry,
                },
            ),
            dkey,
        )

    # 4. Upcoming Festival Demand Alerts (within 30d & Action Required / Buffer Partial)
    fest_res = generate_festival_alerts(
        db, branch_id=branch_id, business_id=business_id, horizon_days=30
    )
    for fal in fest_res.items[:25]:
        if fal.readiness_status == "Stocked":
            continue
        dkey = f"cond-fest-{fal.alert_id}"
        _track(
            _upsert_notification(
                db,
                business_id=business_id,
                branch_id=fal.branch_id,
                target_role=None,
                category="festival_demand",
                severity="high" if fal.readiness_status == "Action Required" else "medium",
                title=f"Festival Demand ({fal.festival_name}): {fal.sku} at {fal.branch_code}",
                message=fal.reason,
                recommended_action=(
                    f"Review suggested festive buffer order of +{fal.suggested_order_qty} units."
                    if fal.suggested_order_qty > 0
                    else "Monitor festive inventory readiness."
                ),
                entity_type="festival_alert",
                entity_id=fal.alert_id,
                dedup_key=dkey,
                explanation_type="rule_based",
                explanation_summary=f"{fal.festival_name} in {fal.days_remaining}d ({fal.uplift_label}).",
                metadata={
                    "branch_id": fal.branch_id,
                    "branch_code": fal.branch_code,
                    "branch_name": fal.branch_name,
                    "festival_name": fal.festival_name,
                    "days_remaining": fal.days_remaining,
                    "uplift_pct": fal.uplift_pct,
                    "sku": fal.sku,
                },
            ),
            dkey,
        )

    # 5. Pending Transfer Approvals
    tr_stmt = select(StockTransfer).where(StockTransfer.status == "Submitted")
    if business_id is not None:
        tr_stmt = tr_stmt.where(StockTransfer.business_id == business_id)
    if branch_id:
        tr_stmt = tr_stmt.where(
            or_(StockTransfer.from_branch_id == branch_id, StockTransfer.to_branch_id == branch_id)
        )
    for tr in db.scalars(tr_stmt).all():
        dkey = f"cond-tr-pending-{tr.id}"
        _track(
            _upsert_notification(
                db,
                business_id=business_id,
                branch_id=tr.from_branch_id,
                target_role=None,
                category="transfer_approval",
                severity="high",
                title=f"Pending Transfer Approval: {tr.transfer_number}",
                message=(
                    f"{tr.transfer_number} ({tr.product_name}, {tr.transfer_qty}u) from "
                    f"{tr.from_branch_name} to {tr.to_branch_name} is awaiting approval."
                ),
                recommended_action="Approve or reject transfer in Stock Transfers.",
                entity_type="stock_transfer",
                entity_id=tr.id,
                dedup_key=dkey,
                explanation_type="rule_based",
                explanation_summary="Submitted inter-branch transfer pending manager/owner sign-off.",
                metadata={
                    "transfer_id": tr.id,
                    "transfer_number": tr.transfer_number,
                    "branch_name": tr.from_branch_name,
                    "from_branch_name": tr.from_branch_name,
                    "to_branch_name": tr.to_branch_name,
                },
            ),
            dkey,
        )

    # 6. Owner-Only Branch Performance Insights (Top & Underperforming Branches from live 30d sales)
    if include_owner_insights:
        window = resolve_date_window(date_range="30d")
        comp_rows, _ = query_branch_comparison(
            db, window=window, branch_id=None, business_id=business_id
        )
        if len(comp_rows) >= 2:
            ranked = sorted(comp_rows, key=lambda r: -r.net_sales)
            top_b = ranked[0]
            low_b = ranked[-1]
            if top_b.net_sales > 0:
                dkey_top = f"cond-perf-top-{top_b.branch_id}"
                _track(
                    _upsert_notification(
                        db,
                        business_id=business_id,
                        branch_id=top_b.branch_id,
                        target_role="owner_admin",
                        category="branch_performance",
                        severity="info",
                        title=f"Top-Performing Branch: {top_b.name}",
                        message=(
                            f"{top_b.name} ({top_b.code}) leads 30-day revenue at "
                            f"₹{top_b.net_sales:,.0f} across {top_b.orders_count} orders "
                            f"({top_b.attainment_pct:.1f}% of monthly target)."
                        ),
                        recommended_action="Ensure fast replenishment for high-velocity SKUs at this branch.",
                        entity_type="branch",
                        entity_id=top_b.branch_id,
                        dedup_key=dkey_top,
                        explanation_type="rule_based",
                        explanation_summary="Ranked #1 by trailing 30-day net POS revenue.",
                        metadata={
                            "branch_id": top_b.branch_id,
                            "branch_code": top_b.code,
                            "branch_name": top_b.name,
                            "net_sales": top_b.net_sales,
                        },
                    ),
                    dkey_top,
                )
            if low_b.branch_id != top_b.branch_id:
                dkey_low = f"cond-perf-low-{low_b.branch_id}"
                _track(
                    _upsert_notification(
                        db,
                        business_id=business_id,
                        branch_id=low_b.branch_id,
                        target_role="owner_admin",
                        category="branch_performance",
                        severity="medium" if low_b.attainment_pct < 60 else "info",
                        title=f"Underperforming Branch Insight: {low_b.name}",
                        message=(
                            f"{low_b.name} ({low_b.code}) recorded the lowest 30-day revenue at "
                            f"₹{low_b.net_sales:,.0f} ({low_b.attainment_pct:.1f}% of target)."
                        ),
                        recommended_action="Review stockouts, slow-moving excess inventory, and demand trends for this branch.",
                        entity_type="branch",
                        entity_id=low_b.branch_id,
                        dedup_key=dkey_low,
                        explanation_type="rule_based",
                        explanation_summary="Lowest 30-day net POS revenue among active workspace branches.",
                        metadata={
                            "branch_id": low_b.branch_id,
                            "branch_code": low_b.code,
                            "branch_name": low_b.name,
                            "net_sales": low_b.net_sales,
                        },
                    ),
                    dkey_low,
                )

    # Resolve previously active condition notifications that are no longer triggered
    active_cond_stmt = select(Notification).where(
        Notification.status == "active",
        Notification.category.in_(managed_categories),
        Notification.dedup_key.like("cond-%"),
    )
    if business_id is not None:
        active_cond_stmt = active_cond_stmt.where(Notification.business_id == business_id)
    if branch_id:
        active_cond_stmt = active_cond_stmt.where(Notification.branch_id == branch_id)

    now = _utc_now()
    for existing_n in db.scalars(active_cond_stmt).all():
        if existing_n.dedup_key and existing_n.dedup_key not in seen_active_keys:
            existing_n.status = "resolved"
            existing_n.resolved_at = now
            existing_n.updated_at = now
            resolved += 1

    db.commit()
    return created, updated, resolved


def _apply_role_scope_filters(stmt, current_user: User, branch_id: Optional[str]):
    role = Role(current_user.role)
    if current_user.business_id is not None:
        stmt = stmt.where(Notification.business_id == current_user.business_id)

    if role == Role.OWNER_ADMIN:
        stmt = stmt.where(
            or_(Notification.target_role.is_(None), Notification.target_role != "cashier")
        )
        if branch_id and branch_id != "all":
            stmt = stmt.where(
                or_(Notification.branch_id == branch_id, Notification.branch_id.is_(None))
            )
    elif role == Role.BRANCH_MANAGER:
        if not current_user.branch_id:
            raise HTTPException(status_code=403, detail="No branch assigned to your account")
        stmt = stmt.where(
            Notification.branch_id == current_user.branch_id,
            or_(Notification.target_role.is_(None), Notification.target_role == "branch_manager"),
        )
    elif role == Role.CASHIER:
        if not current_user.branch_id:
            raise HTTPException(status_code=403, detail="No branch assigned to your account")
        stmt = stmt.where(
            Notification.branch_id == current_user.branch_id,
            Notification.target_role == "cashier",
        )
    return stmt


def list_notifications_for_user(
    db: Session,
    *,
    current_user: User,
    branch_id: Optional[str] = None,
    category: Optional[str] = None,
    unread_only: bool = False,
    status_filter: str = "active",
    limit: int = 50,
) -> NotificationListResponse:
    stmt = (
        select(Notification)
        .options(joinedload(Notification.branch))
        .order_by(Notification.is_read.asc(), desc(Notification.created_at), desc(Notification.id))
    )
    stmt = _apply_role_scope_filters(stmt, current_user, branch_id)

    if status_filter and status_filter != "all":
        stmt = stmt.where(Notification.status == status_filter)
    if category and category != "all":
        stmt = stmt.where(Notification.category == category)
    if unread_only:
        stmt = stmt.where(Notification.is_read.is_(False))

    all_rows = list(db.scalars(stmt).all())

    # Compute unread & active counts across all categories for this role/scope
    count_stmt = select(Notification).where(Notification.status == "active")
    count_stmt = _apply_role_scope_filters(count_stmt, current_user, branch_id)
    active_rows = list(db.scalars(count_stmt).all())
    unread_cnt = sum(1 for r in active_rows if not r.is_read)

    scope_str = (
        current_user.branch_id
        if Role(current_user.role) != Role.OWNER_ADMIN
        else ("all" if not branch_id or branch_id == "all" else branch_id)
    ) or "all"

    return NotificationListResponse(
        scope=scope_str,
        unread_count=unread_cnt,
        active_count=len(active_rows),
        total=len(all_rows),
        items=[_serialize_notification(r) for r in all_rows[:limit]],
    )


def mark_notification_read(
    db: Session, *, notification_id: int, current_user: User, is_read: bool = True
) -> NotificationOut:
    stmt = (
        select(Notification)
        .options(joinedload(Notification.branch))
        .where(Notification.id == notification_id)
    )
    stmt = _apply_role_scope_filters(stmt, current_user, None)
    row = db.scalar(stmt)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification not found or outside your role/branch scope",
        )
    row.is_read = is_read
    row.read_at = _utc_now() if is_read else None
    db.commit()
    db.refresh(row)
    return _serialize_notification(row)


def mark_all_notifications_read(
    db: Session, *, current_user: User, branch_id: Optional[str] = None
) -> int:
    stmt = select(Notification).where(Notification.is_read.is_(False))
    stmt = _apply_role_scope_filters(stmt, current_user, branch_id)
    rows = list(db.scalars(stmt).all())
    now = _utc_now()
    for row in rows:
        row.is_read = True
        row.read_at = now
    db.commit()
    return len(rows)
