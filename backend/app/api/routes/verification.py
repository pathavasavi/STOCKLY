from datetime import datetime, timezone
import logging
import secrets
from typing import List, Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import desc, func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import get_current_user, require_permission
from app.core.rbac import Role, has_permission
from app.core.security import hash_password
from app.db.session import get_db
from app.models.entities import (
    Branch,
    User,
    VerificationDocument,
    WorkspaceBusiness,
)
from app.schemas.verification import (
    BranchAdditionalSubmissionRequest,
    BranchVerificationOut,
    BusinessVerificationOut,
    ResubmitDocsRequest,
    VerificationDocOut,
    VerificationReviewRequest,
    WorkspaceRegisterRequest,
)
from app.services.storage import (
    StorageBackend,
    StorageError,
    get_storage_backend,
    safe_cleanup_uploaded_objects,
)
from app.services.verification import (
    analyze_and_store_document,
    build_document_streaming_response,
    parse_json_list,
)

router = APIRouter(tags=["Workspace & Branch Verification"])
logger = logging.getLogger(__name__)


def _resolve_upload_storage_backend(*, operation: str = "verification_upload") -> StorageBackend:
    try:
        return get_storage_backend()
    except StorageError as exc:
        logger.exception(
            "Storage backend resolution failed operation=%s error_type=%s",
            operation,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Document storage service temporarily unavailable",
        ) from exc


def _log_upload_transaction_abort(
    *,
    operation: str,
    exc: Exception,
    uploaded_keys: List[str],
    business_id: Optional[int] = None,
) -> None:
    if isinstance(exc, HTTPException) and exc.status_code < 500:
        return
    logger.exception(
        "Verification transaction aborted operation=%s business_id=%s uploaded_objects=%d error_type=%s",
        operation,
        business_id,
        len(uploaded_keys),
        type(exc).__name__,
    )


def _serialize_doc(doc: VerificationDocument) -> VerificationDocOut:
    return VerificationDocOut(
        id=doc.id,
        business_id=doc.business_id,
        branch_id=doc.branch_id,
        doc_type=doc.doc_type,
        file_name=doc.file_name,
        mime_type=doc.mime_type,
        file_size_bytes=doc.file_size_bytes,
        sha256_hash=doc.sha256_hash,
        phash_hex=doc.phash_hex,
        image_width=doc.image_width,
        image_height=doc.image_height,
        quality_status=doc.quality_status,
        duplicate_status=doc.duplicate_status,
        duplicate_matches=parse_json_list(doc.duplicate_match_info),
        challenge_code_expected=doc.challenge_code_expected,
        challenge_code_confirmed=doc.challenge_code_confirmed,
        ai_check_passed=doc.ai_check_passed,
        ai_check_summary=doc.ai_check_summary,
        is_suspicious=doc.is_suspicious,
        suspicious_flags=parse_json_list(doc.suspicious_flags),
        verification_status=doc.verification_status,
        created_at=doc.created_at,
    )


def _serialize_business(
    db: Session, biz: WorkspaceBusiness
) -> BusinessVerificationOut:
    docs = list(
        db.scalars(
            select(VerificationDocument)
            .where(VerificationDocument.business_id == biz.id)
            .order_by(desc(VerificationDocument.created_at), desc(VerificationDocument.id))
        ).all()
    )
    branches = list(
        db.scalars(
            select(Branch)
            .where(Branch.business_id == biz.id)
            .order_by(Branch.created_at.asc())
        ).all()
    )
    owner = db.get(User, biz.owner_user_id) if biz.owner_user_id else None

    biz_docs = [_serialize_doc(d) for d in docs if d.branch_id is None]
    branch_outs: List[BranchVerificationOut] = []
    for br in branches:
        b_docs = [_serialize_doc(d) for d in docs if d.branch_id == br.id]
        branch_outs.append(
            BranchVerificationOut(
                id=br.id,
                code=br.code,
                name=br.name,
                city=br.city,
                region=br.region,
                street_address=br.street_address,
                verification_status=br.verification_status,
                verification_notes=br.verification_notes,
                verified_storefront_doc_id=br.verified_storefront_doc_id,
                is_active=br.is_active,
                documents=b_docs,
            )
        )

    return BusinessVerificationOut(
        id=biz.id,
        owner_user_id=biz.owner_user_id,
        owner_name=owner.full_name if owner else None,
        owner_email=owner.email if owner else biz.contact_email,
        business_name=biz.business_name,
        trade_name=biz.trade_name,
        registration_number=biz.registration_number,
        business_category=biz.business_category,
        registered_address=biz.registered_address,
        contact_phone=biz.contact_phone,
        contact_email=biz.contact_email,
        challenge_code=biz.challenge_code,
        verification_status=biz.verification_status,
        reviewer_notes=biz.reviewer_notes,
        submitted_at=biz.submitted_at,
        reviewed_at=biz.reviewed_at,
        suspicious_count=sum(1 for d in docs if d.is_suspicious),
        business_documents=biz_docs,
        branches=branch_outs,
    )


@router.get("/api/auth/registration-challenge")
def get_registration_challenge() -> dict[str, str]:
    """Generate a demo fresh-photo challenge code for storefront verification."""
    digits = secrets.randbelow(9000) + 1000
    return {
        "challenge_code": f"AP-{digits}",
        "note": "Demo verification code: display this code inside a freshly captured storefront photo.",
    }


@router.post(
    "/api/auth/register-workspace",
    response_model=BusinessVerificationOut,
    status_code=status.HTTP_201_CREATED,
)
def register_owner_workspace(
    payload: WorkspaceRegisterRequest,
    db: Session = Depends(get_db),
) -> BusinessVerificationOut:
    """
    First-time Owner Workspace registration with business proof and branch verification.
    Public registration never assigns Manager, Cashier, or Reviewer roles and starts as Pending.
    """
    username_clean = payload.username.strip().lower()
    email_clean = payload.email.strip().lower()

    existing_user = db.scalar(
        select(User).where(
            or_(
                func.lower(User.username) == username_clean,
                func.lower(User.email) == email_clean,
            )
        )
    )
    if existing_user is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this username or email already exists",
        )

    seen_codes: set[str] = set()
    for br_in in payload.branches:
        code_up = br_in.code.strip().upper()
        if code_up in seen_codes:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Duplicate branch code '{code_up}' in submission",
            )
        seen_codes.add(code_up)
        if db.scalar(select(Branch).where(func.upper(Branch.code) == code_up)) is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Branch code '{code_up}' is already registered",
            )

    now = datetime.now(timezone.utc)
    resolved_challenge_code = (
        (payload.challenge_code or "").strip().upper()
        or f"AP-{secrets.randbelow(9000) + 1000}"
    )
    storage_backend = _resolve_upload_storage_backend(operation="register_workspace")
    uploaded_keys: List[str] = []

    try:
        owner = User(
            username=username_clean,
            email=email_clean,
            full_name=payload.full_name.strip(),
            password_hash=hash_password(payload.password),
            role=Role.OWNER_ADMIN,
            branch_id=None,
            is_active=True,
        )
        db.add(owner)
        db.flush()

        biz = WorkspaceBusiness(
            owner_user_id=owner.id,
            business_name=payload.business_name.strip(),
            trade_name=payload.trade_name.strip(),
            registration_number=payload.registration_number.strip().upper(),
            business_category=payload.business_category.strip(),
            registered_address=payload.registered_address.strip(),
            contact_phone=payload.contact_phone.strip(),
            contact_email=email_clean,
            challenge_code=resolved_challenge_code,
            verification_status="Pending",
            submitted_at=now,
        )
        db.add(biz)
        db.flush()

        owner.business_id = biz.id
        db.flush()

        analyze_and_store_document(
            db,
            business=biz,
            branch=None,
            uploaded_by_user_id=owner.id,
            doc_type="business_proof",
            file_name=payload.business_proof.file_name,
            mime_type=payload.business_proof.mime_type,
            file_base64=payload.business_proof.file_base64,
            normalized_png_base64=payload.business_proof.normalized_png_base64,
            challenge_code_expected=None,
            challenge_code_confirmed=False,
            storage_backend=storage_backend,
            uploaded_keys_tracker=uploaded_keys,
        )

        for br_in in payload.branches:
            br_id = f"br-{uuid4().hex[:8]}"
            branch = Branch(
                id=br_id,
                code=br_in.code.strip().upper(),
                name=br_in.name.strip(),
                city=br_in.city.strip(),
                region=br_in.region.strip(),
                manager_name=owner.full_name,
                sqft=10000,
                staff_count=10,
                status="Optimal",
                monthly_target=br_in.monthly_target,
                is_active=False,  # Locked until verification approval
                business_id=biz.id,
                street_address=br_in.street_address.strip(),
                verification_status="Pending",
            )
            db.add(branch)
            db.flush()

            for doc_payload in (
                br_in.storefront_photo,
                br_in.interior_photo,
                br_in.address_proof,
            ):
                if doc_payload is None:
                    continue
                analyze_and_store_document(
                    db,
                    business=biz,
                    branch=branch,
                    uploaded_by_user_id=owner.id,
                    doc_type=doc_payload.doc_type,
                    file_name=doc_payload.file_name,
                    mime_type=doc_payload.mime_type,
                    file_base64=doc_payload.file_base64,
                    normalized_png_base64=doc_payload.normalized_png_base64,
                    challenge_code_expected=(
                        biz.challenge_code
                        if doc_payload.doc_type == "branch_storefront"
                        else None
                    ),
                    challenge_code_confirmed=doc_payload.challenge_code_confirmed,
                    storage_backend=storage_backend,
                    uploaded_keys_tracker=uploaded_keys,
                )

        db.commit()
    except Exception as exc:
        _log_upload_transaction_abort(
            operation="register_workspace",
            exc=exc,
            uploaded_keys=uploaded_keys,
        )
        db.rollback()
        safe_cleanup_uploaded_objects(storage_backend, uploaded_keys)
        raise

    return _serialize_business(db, biz)


@router.get("/api/verification/my-workspace", response_model=BusinessVerificationOut)
def get_my_workspace_verification(
    current_user: User = Depends(require_permission("verification:submit")),
    db: Session = Depends(get_db),
) -> BusinessVerificationOut:
    if current_user.business_id is None:
        raise HTTPException(status_code=404, detail="No workspace business linked to user")
    biz = db.get(WorkspaceBusiness, current_user.business_id)
    if biz is None:
        raise HTTPException(status_code=404, detail="Workspace business not found")
    return _serialize_business(db, biz)


@router.post("/api/verification/my-workspace/resubmit", response_model=BusinessVerificationOut)
def resubmit_workspace_documents(
    payload: ResubmitDocsRequest,
    current_user: User = Depends(require_permission("verification:submit")),
    db: Session = Depends(get_db),
) -> BusinessVerificationOut:
    if current_user.business_id is None:
        raise HTTPException(status_code=404, detail="No workspace business linked")
    biz = db.get(WorkspaceBusiness, current_user.business_id)
    if biz is None:
        raise HTTPException(status_code=404, detail="Workspace business not found")

    storage_backend = _resolve_upload_storage_backend(operation="resubmit_workspace_documents")
    uploaded_keys: List[str] = []

    try:
        if payload.challenge_code:
            biz.challenge_code = payload.challenge_code.strip().upper()

        if payload.business_proof:
            analyze_and_store_document(
                db,
                business=biz,
                branch=None,
                uploaded_by_user_id=current_user.id,
                doc_type="business_proof",
                file_name=payload.business_proof.file_name,
                mime_type=payload.business_proof.mime_type,
                file_base64=payload.business_proof.file_base64,
                normalized_png_base64=payload.business_proof.normalized_png_base64,
                challenge_code_expected=None,
                challenge_code_confirmed=False,
                storage_backend=storage_backend,
                uploaded_keys_tracker=uploaded_keys,
            )

        if payload.branch_id:
            branch = db.get(Branch, payload.branch_id)
            if branch is None or branch.business_id != biz.id:
                raise HTTPException(status_code=404, detail="Branch not found in your workspace")
            for doc_payload in (
                payload.storefront_photo,
                payload.interior_photo,
                payload.address_proof,
            ):
                if doc_payload is None:
                    continue
                analyze_and_store_document(
                    db,
                    business=biz,
                    branch=branch,
                    uploaded_by_user_id=current_user.id,
                    doc_type=doc_payload.doc_type,
                    file_name=doc_payload.file_name,
                    mime_type=doc_payload.mime_type,
                    file_base64=doc_payload.file_base64,
                    normalized_png_base64=doc_payload.normalized_png_base64,
                    challenge_code_expected=(
                        biz.challenge_code
                        if doc_payload.doc_type == "branch_storefront"
                        else None
                    ),
                    challenge_code_confirmed=doc_payload.challenge_code_confirmed,
                    storage_backend=storage_backend,
                    uploaded_keys_tracker=uploaded_keys,
                )
            branch.verification_status = "Pending"

        biz.verification_status = "Pending"
        biz.submitted_at = datetime.now(timezone.utc)
        db.commit()
    except Exception as exc:
        _log_upload_transaction_abort(
            operation="resubmit_workspace_documents",
            exc=exc,
            uploaded_keys=uploaded_keys,
            business_id=biz.id,
        )
        db.rollback()
        safe_cleanup_uploaded_objects(storage_backend, uploaded_keys)
        raise

    return _serialize_business(db, biz)


@router.post(
    "/api/verification/my-workspace/branches",
    response_model=BusinessVerificationOut,
    status_code=status.HTTP_201_CREATED,
)
def submit_additional_branch_for_verification(
    payload: BranchAdditionalSubmissionRequest,
    current_user: User = Depends(require_permission("verification:submit")),
    db: Session = Depends(get_db),
) -> BusinessVerificationOut:
    if current_user.business_id is None:
        raise HTTPException(status_code=404, detail="No workspace business linked")
    biz = db.get(WorkspaceBusiness, current_user.business_id)
    if biz is None or biz.verification_status != "Approved":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Business must be approved before adding additional branches",
        )

    code_up = payload.code.strip().upper()
    if db.scalar(select(Branch).where(func.upper(Branch.code) == code_up)) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Branch code '{code_up}' already exists",
        )

    challenge = (payload.challenge_code or biz.challenge_code).strip().upper()
    storage_backend = _resolve_upload_storage_backend(operation="submit_additional_branch")
    uploaded_keys: List[str] = []

    try:
        branch = Branch(
            id=f"br-{uuid4().hex[:8]}",
            code=code_up,
            name=payload.name.strip(),
            city=payload.city.strip(),
            region=payload.region.strip(),
            manager_name=current_user.full_name,
            sqft=10000,
            staff_count=10,
            status="Optimal",
            monthly_target=payload.monthly_target,
            is_active=False,
            business_id=biz.id,
            street_address=payload.street_address.strip(),
            verification_status="Pending",
        )
        db.add(branch)
        db.flush()

        for doc_payload in (
            payload.storefront_photo,
            payload.interior_photo,
            payload.address_proof,
        ):
            if doc_payload is None:
                continue
            analyze_and_store_document(
                db,
                business=biz,
                branch=branch,
                uploaded_by_user_id=current_user.id,
                doc_type=doc_payload.doc_type,
                file_name=doc_payload.file_name,
                mime_type=doc_payload.mime_type,
                file_base64=doc_payload.file_base64,
                normalized_png_base64=doc_payload.normalized_png_base64,
                challenge_code_expected=(
                    challenge if doc_payload.doc_type == "branch_storefront" else None
                ),
                challenge_code_confirmed=doc_payload.challenge_code_confirmed,
                storage_backend=storage_backend,
                uploaded_keys_tracker=uploaded_keys,
            )

        db.commit()
    except Exception as exc:
        _log_upload_transaction_abort(
            operation="submit_additional_branch",
            exc=exc,
            uploaded_keys=uploaded_keys,
            business_id=biz.id,
        )
        db.rollback()
        safe_cleanup_uploaded_objects(storage_backend, uploaded_keys)
        raise

    return _serialize_business(db, biz)


@router.get("/api/verification/queue", response_model=List[BusinessVerificationOut])
def list_verification_queue(
    status_filter: str = Query(default="All", alias="status"),
    reviewer: User = Depends(require_permission("verification:review")),
    db: Session = Depends(get_db),
) -> List[BusinessVerificationOut]:
    stmt = select(WorkspaceBusiness).order_by(
        desc(WorkspaceBusiness.submitted_at), desc(WorkspaceBusiness.id)
    )
    if reviewer.business_id is not None:
        stmt = stmt.where(WorkspaceBusiness.id == reviewer.business_id)
    if status_filter and status_filter != "All":
        stmt = stmt.where(WorkspaceBusiness.verification_status == status_filter)
    rows = list(db.scalars(stmt).all())
    return [_serialize_business(db, b) for b in rows]


@router.post(
    "/api/verification/businesses/{business_id}/review",
    response_model=BusinessVerificationOut,
)
def review_business_verification(
    business_id: int,
    payload: VerificationReviewRequest,
    reviewer: User = Depends(require_permission("verification:review")),
    db: Session = Depends(get_db),
) -> BusinessVerificationOut:
    biz = db.get(WorkspaceBusiness, business_id)
    if biz is None:
        raise HTTPException(status_code=404, detail="Business workspace not found")
    if reviewer.business_id is not None and biz.id != reviewer.business_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: cannot review another business workspace",
        )
    if payload.decision in ("Rejected", "Resubmission required") and not (
        payload.notes and payload.notes.strip()
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Reviewer notes are required when rejecting or requesting resubmission",
        )

    now = datetime.now(timezone.utc)
    biz.verification_status = payload.decision
    biz.reviewer_notes = payload.notes.strip() if payload.notes else None
    biz.reviewed_by_user_id = reviewer.id
    biz.reviewed_at = now

    branches = list(
        db.scalars(select(Branch).where(Branch.business_id == biz.id)).all()
    )
    docs = list(
        db.scalars(
            select(VerificationDocument)
            .where(VerificationDocument.business_id == biz.id)
            .order_by(desc(VerificationDocument.id))
        ).all()
    )

    for doc in docs:
        doc.verification_status = payload.decision

    for br in branches:
        br.verification_status = payload.decision
        br.verification_notes = biz.reviewer_notes
        if payload.decision == "Approved":
            br.is_active = True
            br.verified_at = now
            sf_doc = next(
                (
                    d
                    for d in docs
                    if d.branch_id == br.id and d.doc_type == "branch_storefront"
                ),
                None,
            )
            if sf_doc:
                br.verified_storefront_doc_id = sf_doc.id
        else:
            br.is_active = False

    db.commit()
    return _serialize_business(db, biz)


@router.post(
    "/api/verification/branches/{branch_id}/review",
    response_model=BusinessVerificationOut,
)
def review_branch_verification(
    branch_id: str,
    payload: VerificationReviewRequest,
    reviewer: User = Depends(require_permission("verification:review")),
    db: Session = Depends(get_db),
) -> BusinessVerificationOut:
    branch = db.get(Branch, branch_id)
    if branch is None or branch.business_id is None:
        raise HTTPException(status_code=404, detail="Branch verification record not found")
    biz = db.get(WorkspaceBusiness, branch.business_id)
    if biz is None:
        raise HTTPException(status_code=404, detail="Parent business not found")
    if reviewer.business_id is not None and biz.id != reviewer.business_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: cannot review branches of another business workspace",
        )

    if payload.decision in ("Rejected", "Resubmission required") and not (
        payload.notes and payload.notes.strip()
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Reviewer notes are required when rejecting or requesting resubmission",
        )

    now = datetime.now(timezone.utc)
    branch.verification_status = payload.decision
    branch.verification_notes = payload.notes.strip() if payload.notes else None

    docs = list(
        db.scalars(
            select(VerificationDocument)
            .where(VerificationDocument.branch_id == branch.id)
            .order_by(desc(VerificationDocument.id))
        ).all()
    )
    for d in docs:
        d.verification_status = payload.decision

    if payload.decision == "Approved":
        branch.is_active = True
        branch.verified_at = now
        sf_doc = next((d for d in docs if d.doc_type == "branch_storefront"), None)
        if sf_doc:
            branch.verified_storefront_doc_id = sf_doc.id
    else:
        branch.is_active = False

    db.commit()
    return _serialize_business(db, biz)


@router.get("/api/verification/documents/{doc_id}/file")
def download_verification_document(
    doc_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.get(VerificationDocument, doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="Verification document not found")

    role = Role(current_user.role)
    has_proof_perm = has_permission(role, "verification:view_proofs")
    same_business = (
        current_user.business_id is None
        or doc.business_id == current_user.business_id
    )
    if not (has_proof_perm and same_business):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: proof documents are restricted to authorized workspace owners",
        )

    return build_document_streaming_response(doc, cache_control="private, no-store")
