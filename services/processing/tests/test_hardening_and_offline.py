"""Focused tests for offline reliability, theme explainability, data integrity, and hardening."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

import pytest
from fastapi import HTTPException

from app.analysis.semantic_model import (
    SemanticModelError,
    import_semantic_model_package,
    score_moments_with_active_model,
)
from app.api.app import _recover_interrupted_analysis_jobs
from app.api.routes.feedback import FeedbackCreateRequest, create_feedback
from app.api.routes.storage import _validate_storage_target
from app.core.config import _load_storage_overrides, _save_storage_overrides
from app.database.models import FeedbackEntry, RenderJob
from app.database.session import init_database
from app.editing_planner.brief_parser import parse_editing_brief
from app.editing_planner.llm_adapters import CloudOpenAIAdapter, LocalOllamaAdapter
from app.editing_planner.rule_based import generate_timeline
from app.jobs.manager import JobManager, JobQueueFullError
from app.model_manager.registry import ModelImportError, import_pacing_model
from app.rendering.ffmpeg_renderer import RenderError, build_filter_graph
from app.rendering.lut_manager import import_lut, validate_cube_file
from app.timeline.schema import (
    BackgroundMusic,
    Clip,
    ColorAdjustment,
    Timeline,
    Track,
)
from app.timeline.validator import is_valid, validate_timeline
from app.training.dataset import build_dataset_manifest
from app.training.pacing_model import FEATURES, MODEL_NAME, model_status, train_candidate


def _make_pacing_feedback(index: int, action: str) -> FeedbackEntry:
    return FeedbackEntry(
        id=f"fb-{index}",
        subject="timeline_pacing",
        action=action,
        payload_json={
            "_training_source": "user_feedback",
            "target_duration_seconds": 15.0 + index * 3.0,
            "clip_count": 3 + index,
        },
    )


def test_offline_pacing_model_import_verifies_sha256_and_stages_candidate(tmp_path: Path):
    entries = [_make_pacing_feedback(i, "too_fast" if i < 6 else "too_slow") for i in range(12)]
    train_candidate(entries, tmp_path / "source_ckpts")
    source_file = tmp_path / "source_ckpts" / "pacing-candidate.json"
    digest = hashlib.sha256(source_file.read_bytes()).hexdigest()

    dest_dir = tmp_path / "dest_ckpts"
    res = import_pacing_model(source_file, dest_dir, expected_sha256=digest)
    assert res["imported"] is True
    assert res["sha256_verified"] is True
    assert model_status(dest_dir)["active"] is None
    assert model_status(dest_dir)["candidate"]["source"] == "offline_import"

    # Mismatched digest must fail closed
    with pytest.raises(ModelImportError, match="SHA-256 verification failed"):
        import_pacing_model(source_file, dest_dir, expected_sha256="0" * 64)

    # Bad model schema must fail closed
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"model_name": "other", "weights": [1], "means": [0], "scales": [1], "bias": 0}))
    with pytest.raises(ModelImportError, match="Incompatible model"):
        import_pacing_model(bad, dest_dir)

    # Non-positive scale must fail closed
    bad_scale = tmp_path / "bad_scale.json"
    bad_scale.write_text(
        json.dumps({"model_name": MODEL_NAME, "weights": [1.0, 1.0], "means": [0.0, 0.0], "scales": [0.0, 1.0], "bias": 0.0})
    )
    with pytest.raises(ModelImportError, match="positive"):
        import_pacing_model(bad_scale, dest_dir)


def test_semantic_model_manifest_rejects_missing_digest_and_traversal(tmp_path: Path):
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    (pkg / "labels.json").write_text(json.dumps(["food", "travel"]))
    (pkg / "model.onnx").write_bytes(b"not-a-real-onnx")

    manifest_no_sha = pkg / "manifest.json"
    manifest_no_sha.write_text(
        json.dumps(
            {
                "id": "demo-vision",
                "name": "Demo Vision",
                "version": "1.0.0",
                "license": "MIT",
                "runtime": "opencv_dnn_cpu",
                "model_file": "model.onnx",
                "labels_file": "labels.json",
            }
        )
    )
    with pytest.raises(SemanticModelError, match="SHA-256"):
        import_semantic_model_package(manifest_no_sha, tmp_path / "models")

    manifest_escape = pkg / "manifest.json"
    manifest_escape.write_text(
        json.dumps(
            {
                "id": "demo-vision",
                "name": "Demo Vision",
                "version": "1.0.0",
                "license": "MIT",
                "runtime": "opencv_dnn_cpu",
                "model_file": "../escape.onnx",
                "labels_file": "labels.json",
                "model_sha256": "a" * 64,
            }
        )
    )
    with pytest.raises(SemanticModelError, match="outside package"):
        import_semantic_model_package(manifest_escape, tmp_path / "models")

    # Clean fallback when no model is active
    result = score_moments_with_active_model(
        tmp_path / "empty_models",
        tmp_path / "missing.mp4",
        [{"source_in_seconds": 0.0, "source_out_seconds": 2.0}],
        ["food"],
    )
    assert result["used"] is False
    assert result["reason"] == "no_active_semantic_model"


def test_brief_parser_versioned_plan_and_subject_intent():
    parsed = parse_editing_brief("food reel showing pasta and pizza with captions and crossfade transitions")
    assert parsed["plan_schema_version"] == 1
    assert parsed["selection_basis"] == "technical_heuristics"
    assert parsed["theme"] == "food"
    assert parsed["subject_query"] == ["pasta", "pizza"]
    assert parsed["caption_intent"] is True
    assert parsed["transition_intent"] is True
    assert any("semantic scene selection" in item for item in parsed["not_yet_supported"])


def test_planner_honestly_distinguishes_semantic_vs_heuristic_basis():
    source_heuristic = [
        {
            "id": "m1",
            "duration_seconds": 4.0,
            "moments": [{"source_in_seconds": 0.0, "source_out_seconds": 4.0, "quality_score": 0.7}],
        }
    ]
    tl_h = generate_timeline(source_heuristic, None, 2.0)
    assert tl_h.tracks[0].clips[0].selection_basis == "technical_heuristics"
    assert tl_h.tracks[0].clips[0].semantic_matches == []

    source_semantic = [
        {
            "id": "m1",
            "duration_seconds": 6.0,
            "moments": [
                {"source_in_seconds": 0.0, "source_out_seconds": 3.0, "quality_score": 0.8},
                {
                    "source_in_seconds": 3.0,
                    "source_out_seconds": 6.0,
                    "quality_score": 0.6,
                    "semantic_score": 0.91,
                    "semantic_matches": [
                        {"label": "pasta", "confidence": 0.91, "model_id": "food-v1", "model_version": "1.0"}
                    ],
                },
            ],
        }
    ]
    tl_s = generate_timeline(source_semantic, None, 2.0)
    top_clip = tl_s.tracks[0].clips[0]
    assert top_clip.source_in_seconds >= 3.0
    assert top_clip.selection_basis == "local_semantic_model+technical_heuristics"
    assert top_clip.semantic_matches[0].label == "pasta"
    assert "91% confidence" in (top_clip.selection_reason or "")


def test_dataset_manifest_feature_parity_and_exclusion_counts(route_session):
    route_session.add_all(
        [
            _make_pacing_feedback(0, "too_fast"),
            FeedbackEntry(subject="timeline_pacing", action="too_fast", payload_json={"target_duration_seconds": 12.0, "clip_count": 4}),  # unmarked legacy
            FeedbackEntry(
                subject="timeline_pacing",
                action="too_slow",
                payload_json={"_training_source": "synthetic_demo", "target_duration_seconds": 40.0, "clip_count": 3},
            ),
            FeedbackEntry(
                subject="timeline_pacing",
                action="too_fast",
                payload_json={"_training_source": "user_feedback", "target_duration_seconds": -5.0, "clip_count": 2},
            ),
        ]
    )
    route_session.commit()
    manifest = build_dataset_manifest(route_session)
    assert manifest.feature_names == list(FEATURES)
    assert manifest.total_samples == 1
    assert manifest.quarantined_legacy_count == 1
    assert manifest.excluded_synthetic_count == 1
    assert manifest.excluded_malformed_count == 1


def test_training_reports_uncertainty_and_evaluation_warnings(tmp_path: Path):
    entries = [_make_pacing_feedback(i, "too_fast" if i < 6 else "too_slow") for i in range(12)]
    candidate = train_candidate(entries, tmp_path)
    assert candidate["feature_names"] == list(FEATURES)
    assert len(candidate["evaluation_wilson_ci_95"]) == 2
    assert 0.0 <= candidate["evaluation_wilson_ci_95"][0] <= candidate["evaluation_wilson_ci_95"][1] <= 1.0
    assert candidate["recommended_sample_count"] == 30
    assert candidate["class_balance_ratio"] == 1.0
    assert candidate["repeated_holdout_balanced_accuracy"] is not None
    assert any("Small dataset" in w for w in candidate["evaluation_warnings"])


def test_feedback_route_assigns_server_provenance(route_session):
    entry = create_feedback(
        FeedbackCreateRequest(
            subject="timeline_pacing",
            action="too_fast",
            payload={"_training_source": "spoofed", "target_duration_seconds": 20, "clip_count": 5},
        ),
        route_session,
    )
    assert entry.payload_json["_training_source"] == "user_feedback"
    assert entry.payload_json["actor"] == "local_user"
    assert entry.payload_json["label_schema_version"] == 2

    non_pacing = create_feedback(
        FeedbackCreateRequest(
            subject="color",
            action="adjusted",
            payload={"_training_source": "user_feedback", "media_id": "m1"},
        ),
        route_session,
    )
    assert "_training_source" not in non_pacing.payload_json


def test_timeline_validator_validates_all_xfade_transitions():
    c1 = Clip(
        id="c1",
        source_media_id="m1",
        source_in_seconds=0.0,
        source_out_seconds=2.0,
        timeline_position_seconds=0.0,
        transition_in="wipeleft",
        transition_duration_seconds=0.5,
    )
    tl_first = Timeline(tracks=[Track(id="t1", kind="video", clips=[c1])])
    issues = validate_timeline(tl_first, {"m1"})
    assert not is_valid(issues)
    assert any("wipeleft" in issue.message for issue in issues)

    c_ok = Clip(id="c0", source_media_id="m1", source_in_seconds=0.0, source_out_seconds=1.0, timeline_position_seconds=0.0)
    c_bad = Clip(
        id="c1",
        source_media_id="m1",
        source_in_seconds=0.0,
        source_out_seconds=2.0,
        timeline_position_seconds=1.0,
        transition_in="dissolve",
        transition_duration_seconds=1.5,
    )
    issues2 = validate_timeline(Timeline(tracks=[Track(id="t1", kind="video", clips=[c_ok, c_bad])]), {"m1"})
    assert not is_valid(issues2)
    assert any("dissolve" in issue.message for issue in issues2)


def test_renderer_enforces_lut_containment_and_bgm_options(tmp_path: Path):
    luts_dir = tmp_path / "luts"
    luts_dir.mkdir()
    outside_lut = tmp_path / "outside.cube"
    outside_lut.write_text('TITLE "Out"\nLUT_3D_SIZE 2\n0 0 0\n1 1 1\n', encoding="utf-8")

    clip = Clip(
        id="c1",
        source_media_id="m1",
        source_in_seconds=0.0,
        source_out_seconds=3.0,
        timeline_position_seconds=0.0,
        color=ColorAdjustment(lut_path=str(outside_lut)),
    )
    tl = Timeline(tracks=[Track(id="t1", kind="video", clips=[clip])])
    with pytest.raises(RenderError, match="escapes managed LUT storage"):
        build_filter_graph(tl, {"m1": tmp_path / "v.mp4"}, {"m1": True}, allowed_lut_dir=luts_dir)

    bgm = tmp_path / "music.mp3"
    bgm.write_text("x", encoding="utf-8")
    tl_bgm = Timeline(
        tracks=[
            Track(
                id="t1",
                kind="video",
                clips=[Clip(id="c1", source_media_id="m1", source_in_seconds=0.0, source_out_seconds=4.0, timeline_position_seconds=0.0)],
            )
        ],
        background_music=BackgroundMusic(
            media_path=str(bgm),
            loop=False,
            ducking_enabled=True,
            ducking_attenuation_db=-24.0,
        ),
    )
    _, graph, _, _ = build_filter_graph(tl_bgm, {"m1": tmp_path / "v.mp4"}, {"m1": True})
    assert "aloop=" not in graph
    assert "ratio=9.00" in graph


def test_lut_validation_and_import_returns_imported_entry(tmp_path: Path):
    bad = tmp_path / "bad.cube"
    bad.write_text("just random text with no lut header\n", encoding="utf-8")
    assert validate_cube_file(bad) is False

    luts_dir = tmp_path / "luts"
    good = tmp_path / "Zebra Look.cube"
    good.write_text('TITLE "Zebra Custom"\nLUT_3D_SIZE 2\n0 0 0\n1 1 1\n', encoding="utf-8")
    imported = import_lut(good, luts_dir)
    assert imported.name == "Zebra Custom"
    assert imported.filename == "Zebra_Look.cube"


def test_storage_validation_and_corrupt_config_recovery(tmp_path: Path):
    with pytest.raises(HTTPException):
        _validate_storage_target("relative/path")
    with pytest.raises(HTTPException):
        _validate_storage_target("C:\\Windows\\System32")

    corrupt_file = tmp_path / "storage_settings.json"
    corrupt_file.write_text("{not valid json", encoding="utf-8")
    loaded = _load_storage_overrides(tmp_path)
    assert loaded == {}
    assert (tmp_path / "storage_settings.json.corrupt").is_file()

    _save_storage_overrides(tmp_path, {"exports": str(tmp_path / "exports")})
    assert _load_storage_overrides(tmp_path)["exports"] == str(tmp_path / "exports")


def test_corrupt_db_detected_and_interrupted_renders_recovered(tmp_path: Path, route_session):
    corrupt_db = tmp_path / "corrupt.db"
    corrupt_db.write_bytes(b"not a sqlite database" * 10)
    with pytest.raises(RuntimeError, match="integrity check"):
        init_database(corrupt_db)
    assert list((tmp_path / "backups").glob("reelforge-corrupt-*.sqlite3"))

    from app.database.models import Project

    proj = Project(name="P")
    route_session.add(proj)
    route_session.commit()
    rj = RenderJob(project_id=proj.id, job_type="render", status="running", stage="encoding")
    route_session.add(rj)
    route_session.commit()
    _recover_interrupted_analysis_jobs()
    route_session.expire_all()
    assert route_session.get(RenderJob, rj.id).status == "failed"


def test_job_manager_caps_pending_jobs_and_adapters_stay_offline(monkeypatch):
    jm = JobManager(max_workers=1, max_pending_jobs=1)
    import threading

    gate = threading.Event()
    jm.submit("j1", lambda _h: gate.wait(timeout=2.0))
    with pytest.raises(JobQueueFullError):
        jm.submit("j2", lambda _h: None)
    gate.set()
    jm.shutdown(wait=True)

    # Non-loopback Ollama must be rejected
    assert LocalOllamaAdapter(endpoint="http://example.com:11434").is_available() is False

    # Cloud OpenAI must stay disabled without explicit REELFORGE_ALLOW_CLOUD_LLM=1
    monkeypatch.delenv("REELFORGE_ALLOW_CLOUD_LLM", raising=False)
    assert CloudOpenAIAdapter(api_key="sk-test-key").is_available() is False
