export type VerificationStatus =
  | 'Pending'
  | 'Approved'
  | 'Rejected'
  | 'Resubmission required';

export type VerificationDocType =
  | 'business_proof'
  | 'branch_storefront'
  | 'branch_interior'
  | 'branch_address_proof';

export interface DocumentUploadPayload {
  doc_type: VerificationDocType;
  file_name: string;
  mime_type: string;
  file_base64: string;
  normalized_png_base64?: string | null;
  challenge_code_confirmed?: boolean;
}

export interface BranchSubmissionPayload {
  code: string;
  name: string;
  city: string;
  region: string;
  street_address: string;
  monthly_target: number;
  storefront_photo?: DocumentUploadPayload;
  interior_photo?: DocumentUploadPayload;
  address_proof?: DocumentUploadPayload;
}

export interface WorkspaceRegisterPayload {
  full_name: string;
  username: string;
  email: string;
  password: string;
  business_name: string;
  trade_name: string;
  registration_number: string;
  business_category: string;
  registered_address: string;
  contact_phone: string;
  challenge_code?: string;
  business_proof: DocumentUploadPayload;
  branches: BranchSubmissionPayload[];
}

export interface VerificationDocRecord {
  id: number;
  business_id: number | null;
  branch_id: string | null;
  doc_type: VerificationDocType | string;
  file_name: string;
  mime_type: string;
  file_size_bytes: number;
  sha256_hash: string;
  phash_hex: string | null;
  image_width: number | null;
  image_height: number | null;
  quality_status: string;
  duplicate_status: string;
  duplicate_matches: string[];
  challenge_code_expected: string | null;
  challenge_code_confirmed: boolean;
  ai_check_passed: boolean | null;
  ai_check_summary: string | null;
  is_suspicious: boolean;
  suspicious_flags: string[];
  verification_status: string;
  created_at: string;
}

export interface BranchVerificationRecord {
  id: string;
  code: string;
  name: string;
  city: string;
  region: string;
  street_address: string | null;
  verification_status: VerificationStatus | string;
  verification_notes: string | null;
  verified_storefront_doc_id: number | null;
  is_active: boolean;
  documents: VerificationDocRecord[];
}

export interface BusinessVerificationRecord {
  id: number;
  owner_user_id: number | null;
  owner_name: string | null;
  owner_email: string | null;
  business_name: string;
  trade_name: string;
  registration_number: string;
  business_category: string;
  registered_address: string;
  contact_phone: string;
  contact_email: string;
  challenge_code: string;
  verification_status: VerificationStatus | string;
  reviewer_notes: string | null;
  submitted_at: string | null;
  reviewed_at: string | null;
  suspicious_count: number;
  business_documents: VerificationDocRecord[];
  branches: BranchVerificationRecord[];
}

export interface BranchRankingItem {
  rank: number;
  branch_id: string;
  code: string;
  name: string;
  city: string;
  region: string;
  photo_url: string | null;
  verification_status: string;
  can_open_details: boolean;
}

export interface BranchRankingsResponse {
  period_label: string;
  items: BranchRankingItem[];
}
