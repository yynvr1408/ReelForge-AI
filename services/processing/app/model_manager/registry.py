"""Metadata, integrity checks, and verified offline import for local models."""

from __future__ import annotations

import hashlib
import json
import math
import os
import platform
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.analysis.semantic_model import list_semantic_models
from app.training.pacing_model import (
    FEATURE_SCHEMA_VERSION,
    FEATURES,
    MODEL_NAME,
    model_status,
    read_model,
)

MAX_PACING_IMPORT_BYTES = 10 * 1024 * 1024  # 10 MB
_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")


class ModelImportError(ValueError):
    """Raised when an offline model import fails validation or integrity checks."""


def import_pacing_model(
    source_path: Path,
    checkpoint_dir: Path,
    expected_sha256: str | None = None,
) -> dict[str, Any]:
    """Import and verify a local pacing model checkpoint as an evaluated candidate.

    Never downloads files and never bypasses the promotion gate. Imported
    models land at `pacing-candidate.json` so the user can review metrics
    and promote explicitly.
    """
    resolved = source_path.resolve()
    if not resolved.is_file() or resolved.is_symlink():
        raise ModelImportError(f"Model checkpoint file not found: {source_path}")
    if resolved.suffix.lower() != ".json":
        raise ModelImportError("Pacing model checkpoints must be .json files")
    raw = resolved.read_bytes()
    if not raw or len(raw) > MAX_PACING_IMPORT_BYTES:
        raise ModelImportError("Model checkpoint file is empty or exceeds 10 MB")

    actual_sha = hashlib.sha256(raw).hexdigest()
    expected = (expected_sha256 or "").strip().lower()
    if not expected:
        sidecar = resolved.with_suffix(resolved.suffix + ".sha256")
        if sidecar.is_file():
            expected = sidecar.read_text(encoding="ascii").strip().split()[0].lower()
    if expected:
        if not _SHA256_RE.match(expected):
            raise ModelImportError("Expected SHA-256 digest must be 64 hexadecimal characters")
        if actual_sha != expected:
            raise ModelImportError(
                f"SHA-256 verification failed (expected {expected[:12]}…, got {actual_sha[:12]}…)"
            )

    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ModelImportError(f"Invalid checkpoint JSON: {exc}") from exc

    if not isinstance(data, dict) or data.get("model_name") != MODEL_NAME:
        raise ModelImportError(f"Incompatible model; expected model_name '{MODEL_NAME}'")
    for key in ("weights", "means", "scales"):
        val = data.get(key)
        if not isinstance(val, list) or len(val) != len(FEATURES):
            raise ModelImportError(f"Checkpoint '{key}' must be a list of length {len(FEATURES)}")
    numeric = [*data["weights"], *data["means"], *data["scales"], data.get("bias")]
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)) for v in numeric):
        raise ModelImportError("Checkpoint parameters must be finite numbers")
    if any(float(s) <= 0 for s in data["scales"]):
        raise ModelImportError("Checkpoint feature scales must be positive")

    stored = {
        **data,
        "feature_names": list(FEATURES),
        "feature_schema_version": FEATURE_SCHEMA_VERSION,
        "source": "offline_import",
        "imported_at": datetime.now(timezone.utc).isoformat(),
        "imported_sha256": actual_sha,
        "sha256_verified": bool(expected),
    }
    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    candidate_path = checkpoint_dir / "pacing-candidate.json"
    candidate_path.write_text(json.dumps(stored, indent=2), encoding="utf-8")
    return {
        "imported": True,
        "sha256": actual_sha,
        "sha256_verified": bool(expected),
        "status": model_status(checkpoint_dir),
    }


def _total_memory_bytes() -> int | None:
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        class MemoryStatus(ctypes.Structure):
            _fields_ = [
                ("length", wintypes.DWORD),
                ("memory_load", wintypes.DWORD),
                ("total_physical", ctypes.c_ulonglong),
                ("available_physical", ctypes.c_ulonglong),
                ("total_page_file", ctypes.c_ulonglong),
                ("available_page_file", ctypes.c_ulonglong),
                ("total_virtual", ctypes.c_ulonglong),
                ("available_virtual", ctypes.c_ulonglong),
                ("available_extended_virtual", ctypes.c_ulonglong),
            ]

        status = MemoryStatus()
        status.length = ctypes.sizeof(status)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return int(status.total_physical)
        return None
    if hasattr(os, "sysconf"):
        try:
            return int(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES"))
        except (OSError, ValueError):
            return None
    return None


def get_model_manager_info(checkpoint_dir: Path, semantic_models_dir: Path | None = None) -> dict:
    active_path = checkpoint_dir / "pacing-active.json"
    active = read_model(active_path)
    status_snapshot = model_status(checkpoint_dir)
    active_summary = status_snapshot["active"]
    checksum_path = active_path.with_suffix(active_path.suffix + ".sha256")
    integrity = "not-installed"
    file_sha256 = None
    size_bytes = None
    if active_path.exists():
        raw = active_path.read_bytes()
        file_sha256 = hashlib.sha256(raw).hexdigest()
        size_bytes = len(raw)
        integrity = (
            "verified"
            if active is not None
            and checksum_path.is_file()
            and checksum_path.read_text(encoding="ascii").strip() == file_sha256
            else "unverified"
        )

    memory = _total_memory_bytes()
    model = {
        "id": MODEL_NAME,
        "name": "Pacing preference model",
        "status": "active" if active is not None else "not-installed",
        "integrity": integrity,
        "sha256": file_sha256,
        "size_bytes": size_bytes,
        "license": "MIT (ReelForge AI project license)",
        "runtime": "Python standard library; CPU",
        "compatibility": {
            "architectures": ["x86_64", "AMD64", "aarch64", "arm64"],
            "minimum_python": "3.12",
            "accelerator_required": False,
        },
        "metrics": active_summary,
        "resource_policy": "Loaded from a small JSON checkpoint per timeline request; no accelerator or persistent model cache.",
    }
    semantic_models = list_semantic_models(semantic_models_dir) if semantic_models_dir else []
    active_semantic = next((m for m in semantic_models if m.get("active")), None)
    return {
        "models": [model],
        "semantic_models": semantic_models,
        "active_semantic_model": active_semantic,
        "candidate": status_snapshot["candidate"],
        "rollback_available": status_snapshot["rollback_available"],
        "runtime_downloads_enabled": False,
        "hardware": {
            "architecture": platform.machine(),
            "processor": platform.processor() or platform.machine(),
            "logical_cpu_count": os.cpu_count(),
            "memory_bytes": memory,
            "accelerator": "not required; CPU inference is supported",
        },
    }
