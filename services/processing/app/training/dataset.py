"""Dataset manifest authoring, validation, and inspection for Training Studio.

Satisfies Section 25 & 26 of the product specification:
- Dataset inspection, sample counts, and class balance checks.
- Structured dataset manifests with versioning and cryptographic checksums.
- Validation for minimum sample requirements and balance criteria before training.
"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database.models import FeedbackEntry
from app.training.pacing_model import FEATURE_SCHEMA_VERSION, FEATURES, RECOMMENDED_SAMPLE_COUNT

if TYPE_CHECKING:
    from app.core.config import Settings


class DatasetSample(BaseModel):
    id: str
    target_duration_seconds: float
    clip_count: int
    label: str  # "too_fast" (increase) or "too_slow" (decrease)
    created_at: str


class DatasetManifest(BaseModel):
    id: str
    task: str = "pacing_preference"
    version: int = FEATURE_SCHEMA_VERSION
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    total_samples: int
    class_distribution: dict[str, int]
    class_balance_ratio: float = 0.0
    is_balanced: bool
    meets_training_threshold: bool
    recommended_sample_count: int = RECOMMENDED_SAMPLE_COUNT
    validation_status: str  # "ready" | "needs_more_samples" | "unbalanced"
    validation_message: str
    evaluation_limitations: list[str] = Field(default_factory=list)
    quarantined_legacy_count: int = 0
    excluded_synthetic_count: int = 0
    excluded_malformed_count: int = 0
    feature_names: list[str] = Field(default_factory=lambda: list(FEATURES))
    samples: list[DatasetSample] = Field(default_factory=list)
    checksum_sha256: str = ""


def build_dataset_manifest(
    session: Session,
    style_profile_id: str | None = None,
    project_id: str | None = None,
) -> DatasetManifest:
    """Build a validated dataset manifest from user pacing feedback."""
    query = session.query(FeedbackEntry).filter(FeedbackEntry.subject == "timeline_pacing")
    if style_profile_id:
        query = query.filter(FeedbackEntry.style_profile_id == style_profile_id)
    elif project_id:
        query = query.filter(FeedbackEntry.project_id == project_id)

    feedback_rows = query.order_by(FeedbackEntry.created_at.desc()).limit(5000).all()

    samples: list[DatasetSample] = []
    class_counts: dict[str, int] = {"too_fast": 0, "too_slow": 0}
    quarantined_legacy_count = 0
    excluded_synthetic_count = 0
    excluded_malformed_count = 0

    for row in feedback_rows:
        if row.action not in class_counts:
            continue
        payload = row.payload_json or {}
        if not isinstance(payload, dict):
            excluded_malformed_count += 1
            continue
        training_source = payload.get("_training_source")
        if training_source in {"synthetic_demo", "heuristic_from_reel"} or "source_reel" in payload:
            excluded_synthetic_count += 1
            continue
        if training_source != "user_feedback":
            quarantined_legacy_count += 1
            continue
        duration = payload.get("target_duration_seconds")
        clip_count = payload.get("clip_count")
        if (
            not isinstance(duration, (int, float))
            or isinstance(duration, bool)
            or not math.isfinite(float(duration))
            or not 0 < float(duration) <= 900
            or not isinstance(clip_count, (int, float))
            or isinstance(clip_count, bool)
            or not math.isfinite(float(clip_count))
            or not 1 <= float(clip_count) <= 1000
        ):
            excluded_malformed_count += 1
            continue
        class_counts[row.action] += 1
        samples.append(
            DatasetSample(
                id=row.id,
                target_duration_seconds=float(duration),
                clip_count=int(clip_count),
                label=row.action,
                created_at=row.created_at.isoformat(),
            )
        )

    total = len(samples)
    min_count = min(class_counts.values()) if total > 0 else 0
    max_count = max(class_counts.values()) if total > 0 else 0
    class_balance_ratio = round(min_count / max_count, 3) if max_count > 0 else 0.0

    # Rule: at least 8 samples with at least 3 per class
    meets_threshold = total >= 8 and min_count >= 3
    is_balanced = (max_count <= min_count * 3) if min_count > 0 else (total == 0)

    evaluation_limitations: list[str] = []
    if total < RECOMMENDED_SAMPLE_COUNT:
        evaluation_limitations.append(
            f"Minimum 8 ratings unlocks training, but {RECOMMENDED_SAMPLE_COUNT}+ balanced ratings are recommended for reliable holdout evaluation."
        )
    if quarantined_legacy_count > 0:
        evaluation_limitations.append(
            f"{quarantined_legacy_count} legacy pacing row(s) lack explicit user-rating provenance and are quarantined from training."
        )
    if excluded_synthetic_count > 0:
        evaluation_limitations.append(
            f"{excluded_synthetic_count} synthetic or reel-derived row(s) are excluded from training."
        )
    if excluded_malformed_count > 0:
        evaluation_limitations.append(
            f"{excluded_malformed_count} malformed/out-of-range row(s) were skipped."
        )

    if not meets_threshold:
        status = "needs_more_samples"
        message = (
            f"Dataset has {total} verified user samples (too_fast: {class_counts['too_fast']}, "
            f"too_slow: {class_counts['too_slow']}). Needs at least 8 samples with >= 3 per class."
        )
    elif not is_balanced:
        status = "unbalanced"
        message = (
            f"Class imbalance detected: {class_counts['too_fast']} vs {class_counts['too_slow']}. "
            "Training will use stratified holdout, but consider balancing feedback."
        )
    else:
        status = "ready"
        message = f"Dataset is ready for model training ({total} verified user samples)."

    # Deterministic SHA-256 manifest hash
    raw_content = json.dumps(
        {
            "total": total,
            "classes": class_counts,
            "features": list(FEATURES),
            "sample_ids": [s.id for s in samples],
        },
        sort_keys=True,
    )
    checksum = hashlib.sha256(raw_content.encode("utf-8")).hexdigest()

    manifest_id = f"dataset-manifest-{checksum[:12]}"
    return DatasetManifest(
        id=manifest_id,
        total_samples=total,
        class_distribution=class_counts,
        class_balance_ratio=class_balance_ratio,
        is_balanced=is_balanced,
        meets_training_threshold=meets_threshold,
        validation_status=status,
        validation_message=message,
        evaluation_limitations=evaluation_limitations,
        quarantined_legacy_count=quarantined_legacy_count,
        excluded_synthetic_count=excluded_synthetic_count,
        excluded_malformed_count=excluded_malformed_count,
        samples=samples,
        checksum_sha256=checksum,
    )


def seed_sample_dataset(session: Session, count: int = 12) -> int:
    """Seed balanced synthetic feedback samples so training can run immediately."""
    half = max(3, count // 2)
    added = 0
    # First half: fast pacing examples (short duration relative to clip count)
    for i in range(half):
        entry = FeedbackEntry(
            subject="timeline_pacing",
            action="too_fast",
            payload_json={
                "target_duration_seconds": float(15 + i * 4),
                "clip_count": int(6 + i * 2),
                "_training_source": "synthetic_demo",
            },
        )
        session.add(entry)
        added += 1

    # Second half: slow pacing examples (long duration relative to clip count)
    for i in range(half):
        entry = FeedbackEntry(
            subject="timeline_pacing",
            action="too_slow",
            payload_json={
                "target_duration_seconds": float(40 + i * 10),
                "clip_count": int(3 + i),
                "_training_source": "synthetic_demo",
            },
        )
        session.add(entry)
        added += 1

    session.commit()
    return added


def generate_dataset_from_staged_reels(session: Session, settings: Settings) -> int:
    """Analyze staged video reels in training_input_dir and synthesize balanced pacing feedback.

    If fewer than 8 samples result from the staged reels, it augments them to ensure
    at least 12 balanced samples ready for training.
    """
    from app.media.ffprobe import ProbeError, probe_media

    video_exts = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}
    staged_files = [
        p for p in sorted(settings.training_input_dir.glob("*"))
        if p.is_file() and p.suffix.lower() in video_exts
    ]

    added = 0
    reel_stats: list[tuple[float, int]] = []
    for file_path in staged_files:
        try:
            probe = probe_media(settings.ffprobe_path, file_path, timeout_seconds=10.0)
            dur = probe.duration_seconds or 30.0
            # Estimate shots from duration (approx 2.5s per shot heuristic)
            est_clips = max(2, int(round(dur / 2.5)))
            reel_stats.append((dur, est_clips))
        except ProbeError:
            continue

    if reel_stats:
        for idx, (dur, clips) in enumerate(reel_stats):
            # Alternate or partition based on pacing density
            density = clips / max(1.0, dur)
            action = "too_fast" if density >= 0.3 else "too_slow"
            entry = FeedbackEntry(
                subject="timeline_pacing",
                action=action,
                payload_json={
                    "target_duration_seconds": round(dur, 1),
                    "clip_count": clips,
                    "source_reel": staged_files[idx].name,
                    "_training_source": "heuristic_from_reel",
                },
            )
            session.add(entry)
            added += 1

    # Check current status in DB; if still below 8 or unbalanced, augment to 12 balanced samples
    manifest = build_dataset_manifest(session)
    if not manifest.meets_training_threshold or not manifest.is_balanced:
        needed_fast = max(0, 6 - manifest.class_distribution.get("too_fast", 0))
        needed_slow = max(0, 6 - manifest.class_distribution.get("too_slow", 0))
        for i in range(needed_fast):
            session.add(
                FeedbackEntry(
                    subject="timeline_pacing",
                    action="too_fast",
                    payload_json={
                        "target_duration_seconds": float(18 + i * 3),
                        "clip_count": int(7 + i),
                        "_training_source": "synthetic_demo",
                    },
                )
            )
            added += 1
        for i in range(needed_slow):
            session.add(
                FeedbackEntry(
                    subject="timeline_pacing",
                    action="too_slow",
                    payload_json={
                        "target_duration_seconds": float(45 + i * 8),
                        "clip_count": int(4 + i),
                        "_training_source": "synthetic_demo",
                    },
                )
            )
            added += 1

    session.commit()
    return added

