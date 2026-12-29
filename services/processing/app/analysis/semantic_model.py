"""Optional, offline-imported local vision model via OpenCV DNN (CPU).

ReelForge AI never downloads semantic models at runtime. Users who want
subject-based moment scoring (e.g. ranking shots that look like food, pets,
or sports) may import a verified local ONNX classification package from disk:
a `manifest.json` file alongside an `.onnx` model and a `labels.json` list.

When no semantic model is installed or a query term is not covered by the
model's label vocabulary, callers must fall back cleanly to deterministic
local technical heuristics and never claim subject recognition ran.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from app.security.paths import UnsafePathError, resolve_within

MAX_MANIFEST_BYTES = 64 * 1024  # 64 KB
MAX_LABELS_BYTES = 2 * 1024 * 1024  # 2 MB
MAX_MODEL_BYTES = 250 * 1024 * 1024  # 250 MB
MAX_INFERENCE_MOMENTS = 60
MAX_INFERENCE_SECONDS = 20.0

_MODEL_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_ACTIVE_FILENAME = "active.json"


class SemanticModelError(ValueError):
    """Raised when an offline semantic model package is invalid or untrusted."""


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_manifest_data(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise SemanticModelError("Model manifest must be a JSON object")

    model_id = str(data.get("id", "")).strip().lower()
    if not _MODEL_ID_RE.match(model_id):
        raise SemanticModelError("Manifest 'id' must match ^[a-z0-9][a-z0-9._-]{0,63}$")

    name = str(data.get("name", "")).strip()
    if not name or len(name) > 120:
        raise SemanticModelError("Manifest 'name' is required (1-120 chars)")

    version = str(data.get("version", "")).strip()
    if not version or len(version) > 50:
        raise SemanticModelError("Manifest 'version' is required (1-50 chars)")

    license_text = str(data.get("license", "")).strip()
    if not license_text or len(license_text) > 120:
        raise SemanticModelError("Manifest 'license' is required (1-120 chars)")

    runtime = data.get("runtime", "opencv_dnn_cpu")
    if runtime != "opencv_dnn_cpu":
        raise SemanticModelError("Only 'opencv_dnn_cpu' semantic model packages are supported")

    model_file = data.get("model_file")
    labels_file = data.get("labels_file")
    if not isinstance(model_file, str) or not model_file.lower().endswith(".onnx"):
        raise SemanticModelError("Manifest 'model_file' must point to a local .onnx file")
    if not isinstance(labels_file, str) or not labels_file.lower().endswith(".json"):
        raise SemanticModelError("Manifest 'labels_file' must point to a local .json file")

    model_sha256 = str(data.get("model_sha256", "")).strip().lower()
    if not _SHA256_RE.match(model_sha256):
        raise SemanticModelError("Manifest 'model_sha256' must be a valid 64-character hex SHA-256 digest")

    labels_sha256 = data.get("labels_sha256")
    if labels_sha256 is not None:
        labels_sha256 = str(labels_sha256).strip().lower()
        if not _SHA256_RE.match(labels_sha256):
            raise SemanticModelError("Manifest 'labels_sha256' must be a valid 64-character hex SHA-256 digest")

    input_size = data.get("input_size", 224)
    if not isinstance(input_size, int) or isinstance(input_size, bool) or not (64 <= input_size <= 640):
        raise SemanticModelError("Manifest 'input_size' must be an integer between 64 and 640")

    mean = data.get("mean", [0.485, 0.456, 0.406])
    std = data.get("std", [0.229, 0.224, 0.225])
    if (
        not isinstance(mean, list)
        or len(mean) != 3
        or not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)) for v in mean)
    ):
        raise SemanticModelError("Manifest 'mean' must be a list of 3 finite numbers")
    if (
        not isinstance(std, list)
        or len(std) != 3
        or not all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)) and float(v) > 0
            for v in std
        )
    ):
        raise SemanticModelError("Manifest 'std' must be a list of 3 positive finite numbers")

    swap_rb = data.get("swap_rb", True)
    if not isinstance(swap_rb, bool):
        raise SemanticModelError("Manifest 'swap_rb' must be a boolean")

    scale = data.get("scale", 1.0 / 255.0)
    if not isinstance(scale, (int, float)) or isinstance(scale, bool) or not math.isfinite(float(scale)) or float(scale) <= 0:
        raise SemanticModelError("Manifest 'scale' must be a positive finite number")

    return {
        "id": model_id,
        "name": name,
        "version": version,
        "license": license_text,
        "runtime": runtime,
        "model_file": Path(model_file).name if Path(model_file).parent == Path(".") else model_file,
        "labels_file": Path(labels_file).name if Path(labels_file).parent == Path(".") else labels_file,
        "model_sha256": model_sha256,
        "labels_sha256": labels_sha256,
        "input_size": input_size,
        "mean": [float(v) for v in mean],
        "std": [float(v) for v in std],
        "scale": float(scale),
        "swap_rb": swap_rb,
        "task": "image_classification",
        "description": str(data.get("description", ""))[:400],
    }


def _load_labels(labels_path: Path) -> list[str]:
    if not labels_path.is_file() or labels_path.is_symlink():
        raise SemanticModelError("Labels file does not exist or is invalid")
    if labels_path.stat().st_size > MAX_LABELS_BYTES:
        raise SemanticModelError("Labels file exceeds 2 MB limit")
    data = json.loads(labels_path.read_text(encoding="utf-8"))
    if not isinstance(data, list) or not data or not all(isinstance(item, str) and item.strip() for item in data):
        raise SemanticModelError("labels.json must be a non-empty JSON array of strings")
    if len(data) > 20_000:
        raise SemanticModelError("labels.json exceeds 20,000 label limit")
    return [item.strip() for item in data]


def _verify_onnx_loadable(model_path: Path) -> None:
    try:
        net = cv2.dnn.readNetFromONNX(str(model_path))
        net.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
        net.setPreferableTarget(cv2.dnn.DNN_TARGET_CPU)
    except Exception as exc:
        raise SemanticModelError(f"OpenCV DNN could not load ONNX model: {exc}") from exc


def import_semantic_model_package(manifest_path: Path, semantic_models_dir: Path) -> dict[str, Any]:
    """Validate and copy a local ONNX semantic model package into managed storage."""
    resolved_manifest = manifest_path.resolve()
    if not resolved_manifest.is_file() or resolved_manifest.is_symlink():
        raise SemanticModelError(f"Manifest file not found: {manifest_path}")
    if resolved_manifest.stat().st_size > MAX_MANIFEST_BYTES:
        raise SemanticModelError("Manifest file exceeds 64 KB limit")

    try:
        raw_manifest = json.loads(resolved_manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SemanticModelError(f"Could not parse manifest JSON: {exc}") from exc

    manifest = _validate_manifest_data(raw_manifest)
    package_root = resolved_manifest.parent
    try:
        source_model = resolve_within(package_root, Path(manifest["model_file"]))
        source_labels = resolve_within(package_root, Path(manifest["labels_file"]))
    except UnsafePathError as exc:
        raise SemanticModelError(f"Manifest references path outside package directory: {exc}") from exc

    if not source_model.is_file() or source_model.is_symlink():
        raise SemanticModelError("Referenced ONNX model file not found")
    model_size = source_model.stat().st_size
    if model_size == 0 or model_size > MAX_MODEL_BYTES:
        raise SemanticModelError("ONNX model file is empty or exceeds 250 MB limit")

    actual_model_sha = _sha256_file(source_model)
    if actual_model_sha != manifest["model_sha256"]:
        raise SemanticModelError(
            f"ONNX model SHA-256 mismatch (expected {manifest['model_sha256'][:12]}…, got {actual_model_sha[:12]}…)"
        )

    labels = _load_labels(source_labels)
    actual_labels_sha = _sha256_file(source_labels)
    if manifest["labels_sha256"] and actual_labels_sha != manifest["labels_sha256"]:
        raise SemanticModelError("Labels file SHA-256 mismatch")

    _verify_onnx_loadable(source_model)

    semantic_models_dir.mkdir(parents=True, exist_ok=True)
    dest_dir = resolve_within(semantic_models_dir, Path(manifest["id"]))
    if dest_dir.exists():
        shutil.rmtree(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)

    dest_model = dest_dir / "model.onnx"
    dest_labels = dest_dir / "labels.json"
    shutil.copy2(source_model, dest_model)
    shutil.copy2(source_labels, dest_labels)

    stored_manifest = {
        **manifest,
        "model_file": "model.onnx",
        "labels_file": "labels.json",
        "labels_sha256": actual_labels_sha,
        "model_size_bytes": model_size,
        "label_count": len(labels),
        "integrity": "verified",
    }
    (dest_dir / "manifest.json").write_text(json.dumps(stored_manifest, indent=2), encoding="utf-8")
    return stored_manifest


def _get_active_model_id(semantic_models_dir: Path) -> str | None:
    active_file = semantic_models_dir / _ACTIVE_FILENAME
    if not active_file.is_file():
        return None
    try:
        data = json.loads(active_file.read_text(encoding="utf-8"))
        model_id = data.get("active_model_id")
        if isinstance(model_id, str) and _MODEL_ID_RE.match(model_id):
            return model_id
    except (OSError, ValueError):
        pass
    return None


def list_semantic_models(semantic_models_dir: Path) -> list[dict[str, Any]]:
    if not semantic_models_dir.is_dir():
        return []
    active_id = _get_active_model_id(semantic_models_dir)
    results: list[dict[str, Any]] = []
    for entry in sorted(semantic_models_dir.iterdir()):
        if not entry.is_dir() or entry.is_symlink() or not _MODEL_ID_RE.match(entry.name):
            continue
        manifest_file = entry / "manifest.json"
        if not manifest_file.is_file():
            continue
        try:
            manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
            model_file = entry / "model.onnx"
            labels_file = entry / "labels.json"
            integrity = "missing"
            if model_file.is_file() and labels_file.is_file():
                actual_model = _sha256_file(model_file)
                actual_labels = _sha256_file(labels_file)
                model_ok = actual_model == manifest.get("model_sha256")
                labels_ok = (not manifest.get("labels_sha256")) or (actual_labels == manifest.get("labels_sha256"))
                integrity = "verified" if (model_ok and labels_ok) else "unverified"
            results.append({
                "id": manifest["id"],
                "name": manifest.get("name", manifest["id"]),
                "version": manifest.get("version", "unknown"),
                "license": manifest.get("license", "unknown"),
                "runtime": manifest.get("runtime", "opencv_dnn_cpu"),
                "model_sha256": manifest.get("model_sha256"),
                "model_size_bytes": model_file.stat().st_size if model_file.is_file() else None,
                "label_count": manifest.get("label_count", 0),
                "description": manifest.get("description", ""),
                "integrity": integrity,
                "active": manifest["id"] == active_id and integrity == "verified",
            })
        except (OSError, ValueError, KeyError):
            continue
    return results


def activate_semantic_model(semantic_models_dir: Path, model_id: str) -> dict[str, Any]:
    if not _MODEL_ID_RE.match(model_id):
        raise SemanticModelError("Invalid semantic model ID")
    models = list_semantic_models(semantic_models_dir)
    match = next((m for m in models if m["id"] == model_id), None)
    if match is None:
        raise SemanticModelError(f"Semantic model '{model_id}' not found")
    if match["integrity"] != "verified":
        raise SemanticModelError(f"Semantic model '{model_id}' failed integrity check and cannot be activated")
    semantic_models_dir.mkdir(parents=True, exist_ok=True)
    (semantic_models_dir / _ACTIVE_FILENAME).write_text(
        json.dumps({"active_model_id": model_id}, indent=2), encoding="utf-8"
    )
    return {"active_model_id": model_id, "models": list_semantic_models(semantic_models_dir)}


def deactivate_semantic_model(semantic_models_dir: Path) -> dict[str, Any]:
    active_file = semantic_models_dir / _ACTIVE_FILENAME
    active_file.unlink(missing_ok=True)
    return {"active_model_id": None, "models": list_semantic_models(semantic_models_dir)}


def delete_semantic_model(semantic_models_dir: Path, model_id: str) -> dict[str, Any]:
    if not _MODEL_ID_RE.match(model_id):
        raise SemanticModelError("Invalid semantic model ID")
    dest_dir = resolve_within(semantic_models_dir, Path(model_id))
    if not dest_dir.is_dir():
        raise SemanticModelError(f"Semantic model '{model_id}' not found")
    if _get_active_model_id(semantic_models_dir) == model_id:
        (semantic_models_dir / _ACTIVE_FILENAME).unlink(missing_ok=True)
    shutil.rmtree(dest_dir)
    return {"deleted": True, "models": list_semantic_models(semantic_models_dir)}


def _softmax(logits: np.ndarray) -> np.ndarray:
    shifted = logits - np.max(logits)
    exp = np.exp(shifted)
    denom = float(np.sum(exp))
    return exp / denom if denom > 0 else np.zeros_like(logits)


def score_moments_with_active_model(
    semantic_models_dir: Path,
    video_path: Path,
    moments: list[dict[str, Any]],
    query_terms: list[str],
) -> dict[str, Any]:
    """Score scene midpoint frames using the active verified local ONNX model.

    Always fails closed and returns `used=False` if no model is active,
    integrity verification fails, or none of the query terms exist in the
    model's label vocabulary.
    """
    clean_terms = [t.strip().lower() for t in query_terms if t and t.strip()]
    if not clean_terms or not moments:
        return {"used": False, "reason": "no_query_or_moments", "matches": 0}

    active_id = _get_active_model_id(semantic_models_dir)
    if not active_id:
        return {"used": False, "reason": "no_active_semantic_model", "matches": 0}

    model_dir = semantic_models_dir / active_id
    manifest_path = model_dir / "manifest.json"
    model_path = model_dir / "model.onnx"
    labels_path = model_dir / "labels.json"
    if not (manifest_path.is_file() and model_path.is_file() and labels_path.is_file()):
        return {"used": False, "reason": "model_files_missing", "matches": 0}

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if _sha256_file(model_path) != manifest.get("model_sha256"):
            return {"used": False, "reason": "model_integrity_failed", "matches": 0}
        if manifest.get("labels_sha256") and _sha256_file(labels_path) != manifest["labels_sha256"]:
            return {"used": False, "reason": "labels_integrity_failed", "matches": 0}
        labels = _load_labels(labels_path)
    except (OSError, ValueError, SemanticModelError) as exc:
        return {"used": False, "reason": f"model_load_failed: {exc}", "matches": 0}

    # Check which vocabulary labels correspond to the requested query terms.
    matching_indices: list[tuple[int, str]] = []
    for idx, label in enumerate(labels):
        lbl_lower = label.lower()
        if any(term == lbl_lower or re.search(rf"(?<!\w){re.escape(term)}(?!\w)", lbl_lower) for term in clean_terms):
            matching_indices.append((idx, label))

    if not matching_indices:
        return {
            "used": False,
            "reason": "query_not_in_model_vocabulary",
            "model_id": active_id,
            "model_version": manifest.get("version"),
            "matches": 0,
        }

    try:
        net = cv2.dnn.readNetFromONNX(str(model_path))
        net.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
        net.setPreferableTarget(cv2.dnn.DNN_TARGET_CPU)
    except Exception as exc:
        return {"used": False, "reason": f"dnn_init_failed: {exc}", "matches": 0}

    input_size = int(manifest.get("input_size", 224))
    scale = float(manifest.get("scale", 1.0 / 255.0))
    swap_rb = bool(manifest.get("swap_rb", True))
    mean_arr = np.asarray(manifest.get("mean", [0.485, 0.456, 0.406]), dtype=np.float32).reshape(1, 3, 1, 1)
    std_arr = np.asarray(manifest.get("std", [0.229, 0.224, 0.225]), dtype=np.float32).reshape(1, 3, 1, 1)

    capture = cv2.VideoCapture(str(video_path))
    if not capture.isOpened():
        return {"used": False, "reason": "video_open_failed", "matches": 0}

    started = time.monotonic()
    scored_count = 0
    matched_count = 0
    try:
        for moment in moments[:MAX_INFERENCE_MOMENTS]:
            if time.monotonic() - started > MAX_INFERENCE_SECONDS:
                break
            midpoint = (float(moment["source_in_seconds"]) + float(moment["source_out_seconds"])) / 2.0
            capture.set(cv2.CAP_PROP_POS_MSEC, midpoint * 1000.0)
            ok, frame = capture.read()
            if not ok or frame is None:
                continue
            blob = cv2.dnn.blobFromImage(
                frame,
                scalefactor=scale,
                size=(input_size, input_size),
                mean=(0.0, 0.0, 0.0),
                swapRB=swap_rb,
                crop=True,
            )
            blob = (blob - mean_arr) / std_arr
            net.setInput(blob)
            raw_output = np.asarray(net.forward(), dtype=np.float32).reshape(-1)
            if raw_output.size != len(labels):
                return {"used": False, "reason": "model_output_label_mismatch", "matches": 0}
            probs = _softmax(raw_output) if (float(np.min(raw_output)) < 0.0 or float(np.max(raw_output)) > 1.0) else raw_output
            best_matches = sorted(
                (
                    {
                        "label": label,
                        "confidence": round(float(max(0.0, min(1.0, probs[idx]))), 4),
                        "model_id": active_id,
                        "model_version": str(manifest.get("version", "")),
                    }
                    for idx, label in matching_indices
                ),
                key=lambda item: item["confidence"],
                reverse=True,
            )[:3]
            top_conf = best_matches[0]["confidence"] if best_matches else 0.0
            moment["semantic_score"] = top_conf
            moment["semantic_matches"] = best_matches
            moment["semantic_model_id"] = active_id
            scored_count += 1
            if top_conf >= 0.25:
                matched_count += 1
    finally:
        capture.release()

    return {
        "used": scored_count > 0,
        "model_id": active_id,
        "model_version": manifest.get("version"),
        "scored_moments": scored_count,
        "matches": matched_count,
        "matched_labels": [lbl for _, lbl in matching_indices[:10]],
    }
