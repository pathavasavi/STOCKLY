from __future__ import annotations

import base64
import hashlib
import json
import logging
import math
from pathlib import Path
import re
import struct
from typing import Dict, Iterator, List, Optional, Tuple
import zlib

from fastapi import HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.models.entities import Branch, VerificationDocument, WorkspaceBusiness
from app.services.storage import (
    LocalStorageBackend,
    StorageBackend,
    StorageError,
    StorageObjectNotFoundError,
    build_verification_object_key,
    get_storage_backend,
)

UPLOAD_ROOT = Path(__file__).resolve().parents[2] / "uploads" / "verification"
ALLOWED_IMAGE_MIMES = {"image/png", "image/jpeg", "image/jpg", "image/webp"}
ALLOWED_PROOF_MIMES = ALLOWED_IMAGE_MIMES | {"application/pdf"}
MAX_FILE_BYTES = 8 * 1024 * 1024  # 8 MB limit
PERCEPTUAL_HAMMING_THRESHOLD = 10
logger = logging.getLogger(__name__)


def _decode_base64_payload(data: str) -> bytes:
    cleaned = data.strip()
    if cleaned.startswith("data:") and "," in cleaned:
        cleaned = cleaned.split(",", 1)[1]
    try:
        raw = base64.b64decode(cleaned, validate=True)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Invalid base64 encoded file payload",
        ) from exc
    if not raw:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Uploaded file is empty",
        )
    if len(raw) > MAX_FILE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Uploaded file exceeds 8 MB limit",
        )
    return raw


def _detect_magic_format(raw: bytes) -> Optional[str]:
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "webp"
    if raw.startswith(b"%PDF-"):
        return "pdf"
    return None


def _paeth_predictor(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def decode_png_luminance(raw: bytes) -> Optional[Tuple[int, int, List[List[float]]]]:
    """
    Pure-Python PNG pixel decoder returning (width, height, luminance_2d) for 8-bit PNGs.
    Supports Grayscale (0), RGB (2), Gray+Alpha (4), and RGBA (6).
    """
    if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return None
    pos = 8
    width = height = bit_depth = color_type = 0
    idat_chunks: List[bytes] = []

    while pos + 8 <= len(raw):
        length = struct.unpack(">I", raw[pos : pos + 4])[0]
        ctype = raw[pos + 4 : pos + 8]
        data = raw[pos + 8 : pos + 8 + length]
        pos += 12 + length
        if ctype == b"IHDR" and len(data) >= 13:
            width, height, bit_depth, color_type, _, _, interlace = struct.unpack(
                ">IIBBBBB", data[:13]
            )
            if interlace != 0 or bit_depth != 8:
                return (width, height, [])
        elif ctype == b"IDAT":
            idat_chunks.append(data)
        elif ctype == b"IEND":
            break

    if width <= 0 or height <= 0 or not idat_chunks:
        return None

    channels_map = {0: 1, 2: 3, 4: 2, 6: 4}
    bpp = channels_map.get(color_type)
    if bpp is None:
        return (width, height, [])

    # Safety cap for decompression size (avoid huge decompression bombs in pure Python)
    if width * height > 2_500_000:
        return (width, height, [])

    try:
        decompressed = zlib.decompress(b"".join(idat_chunks))
    except Exception:
        return None

    stride = width * bpp
    expected_len = height * (1 + stride)
    if len(decompressed) < expected_len:
        return (width, height, [])

    prev_row = bytearray(stride)
    lum: List[List[float]] = []

    idx = 0
    for _y in range(height):
        ftype = decompressed[idx]
        idx += 1
        row = bytearray(decompressed[idx : idx + stride])
        idx += stride

        if ftype == 1:  # Sub
            for x in range(bpp, stride):
                row[x] = (row[x] + row[x - bpp]) & 0xFF
        elif ftype == 2:  # Up
            for x in range(stride):
                row[x] = (row[x] + prev_row[x]) & 0xFF
        elif ftype == 3:  # Average
            for x in range(stride):
                left = row[x - bpp] if x >= bpp else 0
                up = prev_row[x]
                row[x] = (row[x] + ((left + up) >> 1)) & 0xFF
        elif ftype == 4:  # Paeth
            for x in range(stride):
                a = row[x - bpp] if x >= bpp else 0
                b = prev_row[x]
                c = prev_row[x - bpp] if x >= bpp else 0
                row[x] = (row[x] + _paeth_predictor(a, b, c)) & 0xFF

        row_lum: List[float] = []
        if bpp in (1, 2):
            for px in range(0, stride, bpp):
                row_lum.append(float(row[px]))
        else:
            for px in range(0, stride, bpp):
                r, g, b_val = row[px], row[px + 1], row[px + 2]
                row_lum.append(0.299 * r + 0.587 * g + 0.114 * b_val)
        lum.append(row_lum)
        prev_row = row

    return (width, height, lum)


def _extract_jpeg_dimensions(raw: bytes) -> Optional[Tuple[int, int]]:
    pos = 2
    while pos + 4 < len(raw):
        if raw[pos] != 0xFF:
            break
        marker = raw[pos + 1]
        pos += 2
        if marker in (0xD8, 0xD9, 0x01) or (0xD0 <= marker <= 0xD7):
            continue
        if pos + 2 > len(raw):
            break
        seg_len = struct.unpack(">H", raw[pos : pos + 2])[0]
        if marker in (0xC0, 0xC1, 0xC2, 0xC3) and pos + 7 <= len(raw):
            h, w = struct.unpack(">HH", raw[pos + 3 : pos + 7])
            return (w, h)
        pos += seg_len
    return None


def _downsample_box(
    lum: List[List[float]],
    out_w: int,
    out_h: int,
    x0: int = 0,
    y0: int = 0,
    x1: Optional[int] = None,
    y1: Optional[int] = None,
) -> List[List[float]]:
    src_h = len(lum)
    src_w = len(lum[0]) if src_h else 0
    rx1 = x1 if x1 is not None else src_w
    ry1 = y1 if y1 is not None else src_h
    rw = max(1, rx1 - x0)
    rh = max(1, ry1 - y0)

    grid: List[List[float]] = []
    for oy in range(out_h):
        sy0 = y0 + int(oy * rh / out_h)
        sy1 = max(sy0 + 1, y0 + int((oy + 1) * rh / out_h))
        row: List[float] = []
        for ox in range(out_w):
            sx0 = x0 + int(ox * rw / out_w)
            sx1 = max(sx0 + 1, x0 + int((ox + 1) * rw / out_w))
            total = 0.0
            cnt = 0
            for sy in range(sy0, min(src_h, sy1)):
                srow = lum[sy]
                for sx in range(sx0, min(src_w, sx1)):
                    total += srow[sx]
                    cnt += 1
            row.append(total / max(1, cnt))
        grid.append(row)
    return grid


def _compute_hashes_from_lum(
    lum: List[List[float]],
) -> Tuple[str, str, str, float, float]:
    """
    Compute (dhash_hex, ahash_hex, crop_dhash_hex, contrast_std, upper_edge_density).
    """
    # 1. 9x8 dHash (horizontal differences)
    g98 = _downsample_box(lum, 9, 8)
    bits_d = 0
    bit_idx = 0
    for r in range(8):
        for c in range(8):
            if g98[r][c] > g98[r][c + 1]:
                bits_d |= 1 << bit_idx
            bit_idx += 1
    dhash_hex = f"{bits_d:016x}"

    # 2. 8x8 aHash (average threshold)
    g88 = _downsample_box(lum, 8, 8)
    flat = [px for row in g88 for px in row]
    mean_lum = sum(flat) / max(1, len(flat))
    bits_a = 0
    for idx, px in enumerate(flat):
        if px >= mean_lum:
            bits_a |= 1 << idx
    ahash_hex = f"{bits_a:016x}"

    # 3. Center 72% cropped 9x8 dHash (detects cropped versions)
    h = len(lum)
    w = len(lum[0]) if h else 0
    margin_x = max(1, int(w * 0.14))
    margin_y = max(1, int(h * 0.14))
    if w > margin_x * 2 + 4 and h > margin_y * 2 + 4:
        g_crop = _downsample_box(
            lum, 9, 8, margin_x, margin_y, w - margin_x, h - margin_y
        )
    else:
        g_crop = g98
    bits_c = 0
    c_idx = 0
    for r in range(8):
        for c in range(8):
            if g_crop[r][c] > g_crop[r][c + 1]:
                bits_c |= 1 << c_idx
            c_idx += 1
    crop_hex = f"{bits_c:016x}"

    # 4. Contrast & signboard-zone edge density
    var = sum((px - mean_lum) ** 2 for px in flat) / max(1, len(flat))
    contrast_std = math.sqrt(var)

    # Sample upper 45% horizontal/vertical gradient score as heuristic proxy
    g16 = _downsample_box(lum, 16, 16)
    edge_sum = 0.0
    edge_cnt = 0
    for r in range(7):
        for c in range(15):
            edge_sum += abs(g16[r][c] - g16[r][c + 1]) + abs(g16[r][c] - g16[r + 1][c])
            edge_cnt += 1
    edge_score = (edge_sum / max(1, edge_cnt)) / 255.0

    return dhash_hex, ahash_hex, crop_hex, round(contrast_std, 2), round(edge_score, 3)


def hamming_hex(h1: Optional[str], h2: Optional[str]) -> Optional[int]:
    if not h1 or not h2 or len(h1) != len(h2):
        return None
    try:
        return (int(h1, 16) ^ int(h2, 16)).bit_count()
    except ValueError:
        return None


def analyze_and_store_document(
    db: Session,
    *,
    business: WorkspaceBusiness,
    branch: Optional[Branch],
    uploaded_by_user_id: Optional[int],
    doc_type: str,
    file_name: str,
    mime_type: str,
    file_base64: str,
    normalized_png_base64: Optional[str],
    challenge_code_expected: Optional[str],
    challenge_code_confirmed: bool,
    storage_backend: Optional[StorageBackend] = None,
    uploaded_keys_tracker: Optional[List[str]] = None,
) -> VerificationDocument:
    raw = _decode_base64_payload(file_base64)
    magic = _detect_magic_format(raw)
    is_photo = doc_type in ("branch_storefront", "branch_interior")

    if is_photo:
        if mime_type.lower() not in ALLOWED_IMAGE_MIMES or magic not in ("png", "jpeg", "webp"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"{doc_type} must be a valid PNG, JPEG, or WebP image file",
            )
    else:
        if mime_type.lower() not in ALLOWED_PROOF_MIMES or magic is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"{doc_type} must be a valid PNG, JPEG, WebP, or PDF proof file",
            )

    sha256_hash = hashlib.sha256(raw).hexdigest()

    width: Optional[int] = None
    height: Optional[int] = None
    phash_hex: Optional[str] = None
    ahash_hex: Optional[str] = None
    crop_phash_hex: Optional[str] = None
    contrast_std: Optional[float] = None
    edge_score: Optional[float] = None

    # Extract dimensions & luminance buffer (from original PNG, or browser-normalized PNG for JPG/WebP)
    lum_data: Optional[Tuple[int, int, List[List[float]]]] = None
    if magic == "png":
        lum_data = decode_png_luminance(raw)
        if lum_data:
            width, height, _ = lum_data
    elif magic == "jpeg":
        dims = _extract_jpeg_dimensions(raw)
        if dims:
            width, height = dims

    if (not lum_data or not lum_data[2]) and normalized_png_base64:
        try:
            norm_raw = _decode_base64_payload(normalized_png_base64)
            norm_lum = decode_png_luminance(norm_raw)
            if norm_lum and norm_lum[2]:
                if width is None or height is None:
                    width, height = norm_lum[0], norm_lum[1]
                lum_data = norm_lum
        except HTTPException:
            pass

    if lum_data and lum_data[2]:
        phash_hex, ahash_hex, crop_phash_hex, contrast_std, edge_score = _compute_hashes_from_lum(
            lum_data[2]
        )

    # Quality validation
    flags: List[str] = []
    quality_status = "Valid"

    if is_photo:
        if len(raw) < 1000:
            quality_status = "Low Quality"
            flags.append("Image file size is unusually small (< 1 KB); may be placeholder or corrupt.")
        if width is not None and height is not None:
            if width < 100 or height < 100:
                quality_status = "Low Quality"
                flags.append(f"Image resolution too low ({width}x{height}px; minimum recommended 320x240px).")
            elif width < 320 or height < 240:
                flags.append(f"Sub-optimal resolution ({width}x{height}px); reviewer should inspect clarity.")
        if contrast_std is not None and contrast_std < 6.0:
            quality_status = "Low Quality"
            flags.append(f"Blank or flat low-contrast image detected (contrast={contrast_std}).")

    # Duplicate & perceptual similarity search against existing docs
    existing_docs = list(
        db.scalars(
            select(VerificationDocument).options(joinedload(VerificationDocument.branch))
        ).all()
    )

    dup_status = "Unique"
    dup_matches: List[str] = []
    cross_branch_reuse = False

    for ex in existing_docs:
        target_label = (
            f"{ex.branch.name} ({ex.doc_type})"
            if ex.branch is not None
            else f"Business #{ex.business_id} ({ex.doc_type})"
        )
        is_other_branch = branch is not None and ex.branch_id is not None and ex.branch_id != branch.id
        is_other_role = ex.doc_type != doc_type

        if ex.sha256_hash == sha256_hash:
            dup_status = "Exact Duplicate"
            dup_matches.append(f"Exact SHA-256 match with doc #{ex.id} on {target_label}")
            if is_other_branch or is_other_role:
                cross_branch_reuse = True
            continue

        if phash_hex and ex.phash_hex:
            d_dist = hamming_hex(phash_hex, ex.phash_hex)
            a_dist = hamming_hex(ahash_hex, ex.ahash_hex)
            c_dist = hamming_hex(crop_phash_hex, ex.phash_hex)
            c2_dist = hamming_hex(phash_hex, ex.crop_phash_hex)
            dists = [d for d in (d_dist, a_dist, c_dist, c2_dist) if d is not None]
            best_dist = min(dists) if dists else None
            if best_dist is not None and best_dist <= PERCEPTUAL_HAMMING_THRESHOLD:
                if dup_status == "Unique":
                    dup_status = "Perceptual Match"
                dup_matches.append(
                    f"Perceptually similar (Hamming distance {best_dist}/64 — resized, cropped, or edited match) "
                    f"to doc #{ex.id} on {target_label}"
                )
                if is_other_branch or is_other_role:
                    cross_branch_reuse = True

    if cross_branch_reuse:
        dup_status = "Cross-Branch Reuse"
        flags.append(
            "Photo appears to be reused across multiple branches or document roles."
        )
    elif dup_matches:
        flags.append(f"{dup_status} detected against existing repository upload(s).")

    # Demo AI storefront / signboard heuristic check (explicitly labeled Demo)
    ai_passed: Optional[bool] = None
    ai_summary: Optional[str] = None
    if is_photo:
        if doc_type == "branch_storefront":
            if challenge_code_expected and not challenge_code_confirmed:
                flags.append(
                    f"Fresh-photo verification code ({challenge_code_expected}) not confirmed in storefront capture."
                )
        if contrast_std is not None and edge_score is not None:
            ai_passed = (
                quality_status == "Valid"
                and contrast_std >= 10.0
                and edge_score >= 0.025
                and dup_status == "Unique"
            )
            res_str = f"{width}x{height}px" if width and height else "unknown dimensions"
            ai_summary = (
                f"Demo verification check (heuristic): {res_str}, luminance contrast={contrast_std}, "
                f"signboard-zone structure score={edge_score:.3f}. "
                "Assisted pre-screen only — does not prove a real store exists; human review required."
            )
        else:
            ai_passed = False
            ai_summary = (
                "Demo verification check (heuristic): Pixel matrix unavailable for deep inspection; "
                "requires manual reviewer verification."
            )

    is_suspicious = bool(flags) or (ai_passed is False)

    # Save file safely via configured storage backend (local, Supabase S3, or Cloudflare R2)
    settings = get_settings()
    try:
        backend = storage_backend or get_storage_backend(settings_override=settings)
        key_prefix = settings.resolve_object_key_prefix(backend.backend_name)
        object_key = build_verification_object_key(
            business_id=business.id,
            branch_id=branch.id if branch else None,
            doc_type=doc_type,
            extension=magic,
            key_prefix=key_prefix,
        )
        mime_clean = mime_type.lower()[:80]
        stored = backend.put_bytes(
            object_key,
            raw,
            content_type=mime_clean,
            metadata={"doc_type": doc_type, "business_id": str(business.id)},
        )
    except StorageError as exc:
        logger.exception(
            "Verification document upload failed business_id=%s branch_id=%s doc_type=%s error_type=%s",
            business.id,
            branch.id if branch else None,
            doc_type,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Document storage service temporarily unavailable",
        ) from exc

    if uploaded_keys_tracker is not None:
        uploaded_keys_tracker.append(stored.key)

    compat_storage_path = (
        str((backend.root_dir / stored.key).resolve())
        if isinstance(backend, LocalStorageBackend)
        else stored.key
    )

    doc = VerificationDocument(
        business_id=business.id,
        branch_id=branch.id if branch else None,
        uploaded_by_user_id=uploaded_by_user_id,
        doc_type=doc_type,
        file_name=file_name[:250],
        mime_type=mime_clean,
        file_size_bytes=len(raw),
        storage_backend=stored.backend,
        storage_key=stored.key,
        storage_path=compat_storage_path,
        sha256_hash=sha256_hash,
        phash_hex=phash_hex,
        ahash_hex=ahash_hex,
        crop_phash_hex=crop_phash_hex,
        image_width=width,
        image_height=height,
        quality_status=quality_status,
        duplicate_status=dup_status,
        duplicate_match_info=json.dumps(dup_matches),
        challenge_code_expected=challenge_code_expected,
        challenge_code_confirmed=challenge_code_confirmed,
        ai_check_passed=ai_passed,
        ai_check_summary=ai_summary,
        is_suspicious=is_suspicious,
        suspicious_flags=json.dumps(flags),
        verification_status="Pending",
    )
    db.add(doc)
    db.flush()
    return doc


def _sanitize_download_filename(file_name: str) -> str:
    cleaned = re.sub(r'[^a-zA-Z0-9._-]+', "_", file_name or "document").strip("._")
    return (cleaned or "document")[:120]


def open_verification_document_stream(
    doc: VerificationDocument,
    *,
    storage_backend: Optional[StorageBackend] = None,
) -> Iterator[bytes]:
    """Open a byte stream for a VerificationDocument from its authoritative backend."""
    backend_name = (doc.storage_backend or "local").strip().lower()
    try:
        backend = storage_backend or get_storage_backend(backend_name=backend_name)
    except StorageError as exc:
        logger.exception(
            "Storage backend resolution failed during document stream doc_id=%s business_id=%s backend=%s error_type=%s",
            doc.id,
            doc.business_id,
            backend_name,
            type(exc).__name__,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Document storage service temporarily unavailable",
        ) from exc

    key = doc.storage_key
    if key:
        try:
            return backend.open_stream(key)
        except StorageObjectNotFoundError as exc:
            # Backward-compatibility fallback for pre-migration local rows when storage_path still exists
            if backend_name == "local" and doc.storage_path:
                legacy_path = Path(doc.storage_path)
                if legacy_path.is_file():
                    def _legacy_iter() -> Iterator[bytes]:
                        with legacy_path.open("rb") as fh:
                            while chunk := fh.read(64 * 1024):
                                yield chunk

                    return _legacy_iter()
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Document file unavailable",
            ) from exc
        except StorageError as exc:
            logger.exception(
                "Document stream failed doc_id=%s business_id=%s backend=%s error_type=%s",
                doc.id,
                doc.business_id,
                backend_name,
                type(exc).__name__,
            )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Document storage service temporarily unavailable",
            ) from exc

    if backend_name == "local" and doc.storage_path:
        legacy_path = Path(doc.storage_path)
        if legacy_path.is_file():
            def _legacy_only_iter() -> Iterator[bytes]:
                with legacy_path.open("rb") as fh:
                    while chunk := fh.read(64 * 1024):
                        yield chunk

            return _legacy_only_iter()

    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Document file unavailable",
    )


def build_document_streaming_response(
    doc: VerificationDocument,
    *,
    cache_control: str = "private, no-store",
    storage_backend: Optional[StorageBackend] = None,
) -> StreamingResponse:
    stream = open_verification_document_stream(doc, storage_backend=storage_backend)
    safe_name = _sanitize_download_filename(doc.file_name)
    headers = {
        "Content-Disposition": f'inline; filename="{safe_name}"',
        "Cache-Control": cache_control,
        "X-Content-Type-Options": "nosniff",
    }
    return StreamingResponse(stream, media_type=doc.mime_type, headers=headers)


def parse_json_list(raw: Optional[str]) -> List[str]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
        return [str(x) for x in parsed] if isinstance(parsed, list) else []
    except Exception:
        return []
