from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, EmailStr, Field


VerificationStatus = Literal[
    "Pending",
    "Approved",
    "Rejected",
    "Resubmission required",
]

VerificationDocType = Literal[
    "business_proof",
    "branch_storefront",
    "branch_interior",
    "branch_address_proof",
]


class DocumentUploadPayload(BaseModel):
    doc_type: VerificationDocType
    file_name: str = Field(..., min_length=1, max_length=255)
    mime_type: str = Field(..., min_length=3, max_length=80)
    file_base64: str = Field(..., min_length=16)
    normalized_png_base64: Optional[str] = None
    challenge_code_confirmed: bool = False


class BranchSubmissionIn(BaseModel):
    code: str = Field(..., min_length=2, max_length=24)
    name: str = Field(..., min_length=2, max_length=120)
    city: str = Field(..., min_length=2, max_length=120)
    region: str = Field(default="West", min_length=2, max_length=64)
    street_address: str = Field(..., min_length=5, max_length=400)
    monthly_target: int = Field(default=2500000, ge=0)
    storefront_photo: Optional[DocumentUploadPayload] = None
    interior_photo: Optional[DocumentUploadPayload] = None
    address_proof: Optional[DocumentUploadPayload] = None


class WorkspaceRegisterRequest(BaseModel):
    # Owner account (public registration ALWAYS assigns OWNER_ADMIN on a new pending workspace)
    full_name: str = Field(..., min_length=2, max_length=120)
    username: str = Field(..., min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)
    # Business details
    business_name: str = Field(..., min_length=2, max_length=160)
    trade_name: str = Field(..., min_length=2, max_length=160)
    registration_number: str = Field(..., min_length=3, max_length=80)
    business_category: str = Field(default="Multi-Category Retail", min_length=2, max_length=80)
    registered_address: str = Field(..., min_length=5, max_length=500)
    contact_phone: str = Field(..., min_length=6, max_length=32)
    challenge_code: Optional[str] = Field(default=None, max_length=24)
    business_proof: DocumentUploadPayload
    branches: List[BranchSubmissionIn] = Field(..., min_length=1, max_length=10)


class BranchAdditionalSubmissionRequest(BaseModel):
    code: str = Field(..., min_length=2, max_length=24)
    name: str = Field(..., min_length=2, max_length=120)
    city: str = Field(..., min_length=2, max_length=120)
    region: str = Field(default="West", min_length=2, max_length=64)
    street_address: str = Field(..., min_length=5, max_length=400)
    monthly_target: int = Field(default=2500000, ge=0)
    challenge_code: Optional[str] = None
    storefront_photo: Optional[DocumentUploadPayload] = None
    interior_photo: Optional[DocumentUploadPayload] = None
    address_proof: Optional[DocumentUploadPayload] = None


class VerificationDocOut(BaseModel):
    id: int
    business_id: Optional[int] = None
    branch_id: Optional[str] = None
    doc_type: str
    file_name: str
    mime_type: str
    file_size_bytes: int
    sha256_hash: str
    phash_hex: Optional[str] = None
    image_width: Optional[int] = None
    image_height: Optional[int] = None
    quality_status: str
    duplicate_status: str
    duplicate_matches: List[str]
    challenge_code_expected: Optional[str] = None
    challenge_code_confirmed: bool
    ai_check_passed: Optional[bool] = None
    ai_check_summary: Optional[str] = None
    is_suspicious: bool
    suspicious_flags: List[str]
    verification_status: str
    created_at: datetime


class BranchVerificationOut(BaseModel):
    id: str
    code: str
    name: str
    city: str
    region: str
    street_address: Optional[str] = None
    verification_status: str
    verification_notes: Optional[str] = None
    verified_storefront_doc_id: Optional[int] = None
    is_active: bool
    documents: List[VerificationDocOut]


class BusinessVerificationOut(BaseModel):
    id: int
    owner_user_id: Optional[int] = None
    owner_name: Optional[str] = None
    owner_email: Optional[str] = None
    business_name: str
    trade_name: str
    registration_number: str
    business_category: str
    registered_address: str
    contact_phone: str
    contact_email: str
    challenge_code: str
    verification_status: str
    reviewer_notes: Optional[str] = None
    submitted_at: Optional[datetime] = None
    reviewed_at: Optional[datetime] = None
    suspicious_count: int
    business_documents: List[VerificationDocOut]
    branches: List[BranchVerificationOut]


class VerificationReviewRequest(BaseModel):
    decision: VerificationStatus
    notes: Optional[str] = Field(default=None, max_length=600)


class ResubmitDocsRequest(BaseModel):
    challenge_code: Optional[str] = None
    business_proof: Optional[DocumentUploadPayload] = None
    branch_id: Optional[str] = None
    storefront_photo: Optional[DocumentUploadPayload] = None
    interior_photo: Optional[DocumentUploadPayload] = None
    address_proof: Optional[DocumentUploadPayload] = None


class BranchRankingItemOut(BaseModel):
    rank: int
    branch_id: str
    code: str
    name: str
    city: str
    region: str
    photo_url: Optional[str] = None
    verification_status: str
    can_open_details: bool


class BranchRankingsResponse(BaseModel):
    period_label: str
    items: List[BranchRankingItemOut]
