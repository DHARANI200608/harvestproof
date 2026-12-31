"""Multi-signal reused and manipulated photo detection for HarvestProof.

Checks combined against EARLIER claims only:
1. Perceptual dhash Hamming distance (existing baseline check).
2. Mirror-aware dhash Hamming distance (checks horizontal flip).
3. Crop/resize-tolerant ORB local feature matching with Lowe ratio test + RANSAC homography.
4. CLIP image-embedding cosine similarity (reuses the already-loaded CLIP model).

Every match includes a human-readable `reason` string naming which check(s) fired and exact values.
"""

from pathlib import Path
from typing import Optional

import numpy as np
from PIL import Image

from database import get_connection

DHASH_SIZE = 8
# Baseline threshold (unchanged for backward compatibility and before/after comparison).
DUPLICATE_HAMMING_THRESHOLD = 5
# Multi-signal thresholds (defaults updated from tuning-split-ONLY evaluation).
MIRROR_DHASH_THRESHOLD = 5
ORB_MAX_SIDE = 640
ORB_NFEATURES = 1000
ORB_RATIO_TEST = 0.75
ORB_RANSAC_REPROJ_PX = 5.0
ORB_INLIER_THRESHOLD = 50
CLIP_COSINE_THRESHOLD = 0.99

try:
    import cv2

    CV2_AVAILABLE = True
except Exception:
    cv2 = None  # type: ignore[assignment]
    CV2_AVAILABLE = False


def compute_dhash(image: Image.Image, hash_size: int = DHASH_SIZE) -> str:
    """Compute a 64-bit difference hash (dhash) and return it as a 16-char hex string."""
    gray = image.convert("L").resize((hash_size + 1, hash_size), Image.Resampling.LANCZOS)
    pixels = np.asarray(gray, dtype=np.int16)
    diff = pixels[:, 1:] > pixels[:, :-1]
    bits = "".join("1" if bit else "0" for bit in diff.flatten())
    return f"{int(bits, 2):016x}"


def compute_mirror_dhash(image: Image.Image, hash_size: int = DHASH_SIZE) -> str:
    """Compute the 64-bit dhash of the horizontally flipped image."""
    flipped = image.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    return compute_dhash(flipped, hash_size=hash_size)


def hamming_distance(hash_a: str, hash_b: str) -> int:
    """Compute bit-level Hamming distance between two 64-bit hex dhashes."""
    if not hash_a or not hash_b:
        return 64
    try:
        return (int(hash_a, 16) ^ int(hash_b, 16)).bit_count()
    except ValueError:
        return 64


def extract_orb_features(
    image: Image.Image,
    max_side: int = ORB_MAX_SIDE,
    nfeatures: int = ORB_NFEATURES,
) -> tuple[list, Optional[np.ndarray]]:
    """Extract ORB keypoints and binary descriptors from a grayscale-resized PIL image."""
    if not CV2_AVAILABLE or cv2 is None:
        return [], None
    gray = image.convert("L")
    if max(gray.size) > max_side:
        gray = gray.copy()
        gray.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    arr = np.asarray(gray, dtype=np.uint8)
    if arr.shape[0] < 32 or arr.shape[1] < 32:
        return [], None
    orb = cv2.ORB_create(nfeatures=nfeatures)
    keypoints, descriptors = orb.detectAndCompute(arr, None)
    if keypoints is None or descriptors is None or len(keypoints) < 4:
        return [], None
    return list(keypoints), descriptors


def _orb_ransac_inliers_single(
    kp_a: list,
    des_a: Optional[np.ndarray],
    kp_b: list,
    des_b: Optional[np.ndarray],
    ratio: float = ORB_RATIO_TEST,
    reproj_px: float = ORB_RANSAC_REPROJ_PX,
) -> tuple[int, int]:
    """Return (good_ratio_matches, ransac_inliers) between two ORB descriptor sets."""
    if not CV2_AVAILABLE or cv2 is None:
        return 0, 0
    if des_a is None or des_b is None or len(des_a) < 2 or len(des_b) < 2:
        return 0, 0

    matcher = cv2.BFMatcher(cv2.NORM_HAMMING)
    raw_matches = matcher.knnMatch(des_a, des_b, k=2)
    good = []
    for pair in raw_matches:
        if len(pair) == 2:
            m, n = pair
            if m.distance < ratio * n.distance:
                good.append(m)

    good_count = len(good)
    if good_count < 8:
        return good_count, 0

    pts_a = np.float32([kp_a[m.queryIdx].pt for m in good]).reshape(-1, 1, 2)
    pts_b = np.float32([kp_b[m.trainIdx].pt for m in good]).reshape(-1, 1, 2)
    _, mask = cv2.findHomography(pts_a, pts_b, cv2.RANSAC, reproj_px)
    if mask is None:
        return good_count, 0
    inliers = int(mask.ravel().sum())
    return good_count, inliers


def compute_orb_ransac_score(
    feats_query: tuple[list, Optional[np.ndarray]],
    feats_query_mirror: tuple[list, Optional[np.ndarray]],
    feats_ref: tuple[list, Optional[np.ndarray]],
) -> dict:
    """Compare both normal and horizontally flipped ORB descriptors against a reference image."""
    good_n, inl_n = _orb_ransac_inliers_single(feats_query[0], feats_query[1], feats_ref[0], feats_ref[1])
    good_m, inl_m = _orb_ransac_inliers_single(feats_query_mirror[0], feats_query_mirror[1], feats_ref[0], feats_ref[1])
    if inl_m > inl_n or (inl_m == inl_n and good_m > good_n):
        return {"good_matches": good_m, "inliers": inl_m, "flipped": True}
    return {"good_matches": good_n, "inliers": inl_n, "flipped": False}


def compute_clip_cosine(
    emb_a: Optional[np.ndarray],
    emb_b: Optional[np.ndarray],
) -> Optional[float]:
    """Compute cosine similarity between two L2-normalized CLIP embeddings."""
    if emb_a is None or emb_b is None:
        return None
    norm_a = float(np.linalg.norm(emb_a))
    norm_b = float(np.linalg.norm(emb_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return None
    return float(np.dot(emb_a, emb_b) / (norm_a * norm_b))


def evaluate_pair_signals(
    dhash_dist: int,
    mirror_dist: int,
    orb_good: int = 0,
    orb_inliers: int = 0,
    orb_flipped: bool = False,
    clip_cosine: Optional[float] = None,
    dhash_threshold: int = DUPLICATE_HAMMING_THRESHOLD,
    mirror_threshold: int = MIRROR_DHASH_THRESHOLD,
    orb_inlier_threshold: Optional[int] = ORB_INLIER_THRESHOLD,
    clip_threshold: Optional[float] = CLIP_COSINE_THRESHOLD,
) -> dict:
    """Combine all photo-similarity checks into a single decision + human-readable reason string."""
    fired: list[str] = []
    reasons: list[str] = []

    if dhash_dist <= dhash_threshold:
        fired.append("dhash")
        reasons.append(f"dhash (dist={dhash_dist} <= {dhash_threshold})")

    if mirror_dist <= mirror_threshold and dhash_dist > dhash_threshold:
        fired.append("mirror_dhash")
        reasons.append(f"mirror_dhash (flip_dist={mirror_dist} <= {mirror_threshold})")

    if orb_inlier_threshold is not None and orb_inliers >= orb_inlier_threshold:
        orient = ", flipped" if orb_flipped else ""
        fired.append("orb_ransac")
        reasons.append(
            f"ORB+RANSAC (inliers={orb_inliers} >= {orb_inlier_threshold}, good={orb_good}{orient})"
        )

    if clip_threshold is not None and clip_cosine is not None and clip_cosine >= clip_threshold:
        fired.append("clip_cosine")
        reasons.append(f"CLIP cosine ({clip_cosine:.3f} >= {clip_threshold:.3f})")

    is_dup = len(fired) > 0
    reason_str = "; ".join(reasons) if reasons else "No similarity check triggered"
    return {
        "is_duplicate": is_dup,
        "checks_fired": fired,
        "reason": reason_str,
        "dhash_dist": int(dhash_dist),
        "mirror_dist": int(mirror_dist),
        "orb_good_matches": int(orb_good),
        "orb_inliers": int(orb_inliers),
        "orb_flipped": bool(orb_flipped),
        "clip_cosine": round(float(clip_cosine), 4) if clip_cosine is not None else None,
    }


def find_intra_claim_duplicates(
    slot_hashes: dict[str, str],
    threshold: int = DUPLICATE_HAMMING_THRESHOLD,
) -> list[dict]:
    """Detect when the same or near-identical photo is placed in multiple slots of one claim."""
    matches: list[dict] = []
    slots = list(slot_hashes.keys())
    for idx, slot_a in enumerate(slots):
        for slot_b in slots[idx + 1 :]:
            dist = hamming_distance(slot_hashes[slot_a], slot_hashes[slot_b])
            if dist <= threshold:
                matches.append(
                    {
                        "slot_a": slot_a,
                        "slot_b": slot_b,
                        "distance": dist,
                        "match_type": "Same claim slots",
                        "checks_fired": ["dhash"],
                        "reason": f"dhash (dist={dist} <= {threshold})",
                    }
                )
    return matches


def _safe_load_image(file_path: Optional[str]) -> Optional[Image.Image]:
    if not file_path:
        return None
    p = Path(file_path)
    if not p.is_file():
        return None
    try:
        with Image.open(p) as im:
            return im.convert("RGB")
    except Exception:
        return None


def find_earlier_claim_duplicates(
    slot_hashes: dict[str, str],
    current_claim_id: Optional[int] = None,
    current_created_at: Optional[str] = None,
    threshold: int = DUPLICATE_HAMMING_THRESHOLD,
    slot_images: Optional[dict[str, Image.Image]] = None,
    enable_deep_checks: bool = False,
    use_clip: bool = False,
) -> list[dict]:
    """Compare claim photos ONLY against EARLIER claims so first submissions are never penalized.

    When `slot_images` and `enable_deep_checks=True` are passed (or `file_path` is readable),
    also evaluates mirror-aware dhash, ORB+RANSAC crop-tolerant matching, and optional CLIP cosine.
    """
    with get_connection() as conn:
        if current_claim_id is not None and current_created_at:
            rows = conn.execute(
                """
                SELECT p.claim_id, p.label, p.photo_hash, p.file_path, c.created_at, u.name AS farmer_name
                FROM photos p
                JOIN claims c ON c.id = p.claim_id
                JOIN users u ON u.id = c.farmer_id
                WHERE p.photo_role = 'damage'
                  AND p.photo_hash IS NOT NULL
                  AND p.photo_hash != ''
                  AND (c.created_at < ? OR (c.created_at = ? AND c.id < ?));
                """,
                (current_created_at, current_created_at, current_claim_id),
            ).fetchall()
        elif current_claim_id is not None:
            rows = conn.execute(
                """
                SELECT p.claim_id, p.label, p.photo_hash, p.file_path, c.created_at, u.name AS farmer_name
                FROM photos p
                JOIN claims c ON c.id = p.claim_id
                JOIN users u ON u.id = c.farmer_id
                WHERE p.photo_role = 'damage'
                  AND p.photo_hash IS NOT NULL
                  AND p.photo_hash != ''
                  AND c.id < ?;
                """,
                (current_claim_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT p.claim_id, p.label, p.photo_hash, p.file_path, c.created_at, u.name AS farmer_name
                FROM photos p
                JOIN claims c ON c.id = p.claim_id
                JOIN users u ON u.id = c.farmer_id
                WHERE p.photo_role = 'damage'
                  AND p.photo_hash IS NOT NULL
                  AND p.photo_hash != '';
                """
            ).fetchall()

    # Optional precomputation for deep checks (mirror dhash, ORB+RANSAC, CLIP cosine)
    clip_extract = None
    if enable_deep_checks and use_clip:
        try:
            from ai_model import extract_image_embedding

            clip_extract = extract_image_embedding
        except Exception:
            clip_extract = None

    query_meta: dict[str, dict] = {}
    if enable_deep_checks and slot_images:
        for slot_label, img in slot_images.items():
            rgb = img.convert("RGB")
            flipped = rgb.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
            query_meta[slot_label] = {
                "mirror_hash": compute_dhash(flipped),
                "orb": extract_orb_features(rgb),
                "orb_mirror": extract_orb_features(flipped),
                "clip_emb": clip_extract(rgb) if clip_extract else None,
            }

    ref_meta_cache: dict[str, dict] = {}
    if enable_deep_checks:
        for row in rows:
            fp = row["file_path"]
            if not fp or fp in ref_meta_cache:
                continue
            ref_img = _safe_load_image(fp)
            if ref_img is None:
                ref_meta_cache[fp] = {"available": False}
            else:
                ref_meta_cache[fp] = {
                    "available": True,
                    "mirror_hash": compute_mirror_dhash(ref_img),
                    "orb": extract_orb_features(ref_img),
                    "clip_emb": clip_extract(ref_img) if clip_extract else None,
                }

    matches: list[dict] = []
    for slot_label, photo_hash in slot_hashes.items():
        q_info = query_meta.get(slot_label)
        for row in rows:
            dhash_dist = hamming_distance(photo_hash, row["photo_hash"])
            mirror_dist = 64
            orb_good = 0
            orb_inliers = 0
            orb_flipped = False
            clip_cos: Optional[float] = None

            if enable_deep_checks and q_info is not None:
                r_info = ref_meta_cache.get(row["file_path"], {"available": False})
                if r_info.get("available"):
                    mirror_dist = min(
                        hamming_distance(q_info["mirror_hash"], row["photo_hash"]),
                        hamming_distance(photo_hash, r_info["mirror_hash"]),
                    )
                    orb_res = compute_orb_ransac_score(q_info["orb"], q_info["orb_mirror"], r_info["orb"])
                    orb_good = orb_res["good_matches"]
                    orb_inliers = orb_res["inliers"]
                    orb_flipped = orb_res["flipped"]
                    if use_clip and q_info.get("clip_emb") is not None and r_info.get("clip_emb") is not None:
                        clip_cos = compute_clip_cosine(q_info["clip_emb"], r_info["clip_emb"])
            else:
                # dhash-only fast path
                pass

            ev = evaluate_pair_signals(
                dhash_dist=dhash_dist,
                mirror_dist=mirror_dist,
                orb_good=orb_good,
                orb_inliers=orb_inliers,
                orb_flipped=orb_flipped,
                clip_cosine=clip_cos,
                dhash_threshold=threshold,
                mirror_threshold=MIRROR_DHASH_THRESHOLD,
                orb_inlier_threshold=ORB_INLIER_THRESHOLD if (enable_deep_checks and CV2_AVAILABLE) else None,
                clip_threshold=CLIP_COSINE_THRESHOLD if (enable_deep_checks and use_clip) else None,
            )
            if ev["is_duplicate"]:
                matches.append(
                    {
                        "current_slot": slot_label,
                        "matched_claim_id": row["claim_id"],
                        "matched_slot": row["label"],
                        "matched_farmer": row["farmer_name"],
                        "matched_created_at": row["created_at"],
                        "distance": min(dhash_dist, mirror_dist),
                        "dhash_dist": dhash_dist,
                        "mirror_dist": mirror_dist if mirror_dist < 64 else None,
                        "orb_inliers": orb_inliers if enable_deep_checks else None,
                        "clip_cosine": ev["clip_cosine"],
                        "checks_fired": ev["checks_fired"],
                        "reason": ev["reason"],
                        "match_type": "Earlier claim photo",
                    }
                )
    return matches


def summarize_claim_duplicates(
    slot_hashes: dict[str, str],
    current_claim_id: Optional[int] = None,
    current_created_at: Optional[str] = None,
    slot_images: Optional[dict[str, Image.Image]] = None,
    enable_deep_checks: bool = True,
    use_clip: bool = True,
) -> dict:
    """Run intra-claim and earlier-claim multi-signal duplicate checks and count affected slots."""
    intra = find_intra_claim_duplicates(slot_hashes)
    earlier = find_earlier_claim_duplicates(
        slot_hashes=slot_hashes,
        current_claim_id=current_claim_id,
        current_created_at=current_created_at,
        slot_images=slot_images,
        enable_deep_checks=enable_deep_checks and bool(slot_images),
        use_clip=use_clip and bool(slot_images),
    )

    flagged_slots = {m["current_slot"] for m in earlier}
    for match in intra:
        flagged_slots.add(match["slot_b"])

    return {
        "intra_matches": intra,
        "earlier_matches": earlier,
        "flagged_slots": sorted(flagged_slots),
        "duplicate_photo_count": len(flagged_slots),
    }
