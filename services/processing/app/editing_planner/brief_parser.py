"""Bounded, deterministic offline interpretation of editing briefs.

Theme recipes set a consistent starting point for pacing, color, and audio
ranking. They do not identify objects or actions in footage; clip selection
continues to use the app's explainable local measurements and user feedback.
"""

from __future__ import annotations

import re


THEME_PRESETS: tuple[dict, ...] = (
    {
        "id": "cinematic",
        "terms": ("cinematic", "film look", "storytelling", "dramatic"),
        "shot_duration_seconds": 4.0,
        "color_adjustments": {"contrast": 0.12, "saturation": -0.12, "temperature": 0.03},
        "avoid_shake_candidates": True,
    },
    {
        "id": "travel",
        "terms": ("travel", "adventure", "destination", "vacation", "holiday", "landscape", "nature"),
        "shot_duration_seconds": 2.8,
        "color_adjustments": {"saturation": 0.12, "temperature": 0.08},
        "avoid_shake_candidates": True,
    },
    {
        "id": "food",
        "terms": ("food", "cooking", "recipe", "restaurant", "cafe", "café"),
        "shot_duration_seconds": 2.0,
        "color_adjustments": {"contrast": 0.05, "saturation": 0.14, "temperature": 0.08},
    },
    {
        "id": "fitness",
        "terms": ("fitness", "workout", "gym", "sports", "sport", "training", "race"),
        "shot_duration_seconds": 1.5,
        "color_adjustments": {"contrast": 0.08, "saturation": 0.16},
        "audio_priority": "rhythmic_activity",
    },
    {
        "id": "product",
        "terms": ("product", "unboxing", "showcase", "launch", "review", "commercial", "advertisement"),
        "shot_duration_seconds": 2.2,
        "color_adjustments": {"contrast": 0.08, "saturation": 0.05},
        "avoid_shake_candidates": True,
    },
    {
        "id": "wedding",
        "terms": ("wedding", "ceremony", "anniversary"),
        "shot_duration_seconds": 3.0,
        "color_adjustments": {"saturation": 0.06, "temperature": 0.08},
        "avoid_shake_candidates": True,
    },
    {
        "id": "party",
        "terms": ("party", "concert", "birthday", "celebration", "nightlife"),
        "shot_duration_seconds": 1.7,
        "color_adjustments": {"contrast": 0.08, "saturation": 0.18},
        "audio_priority": "rhythmic_activity",
    },
    {
        "id": "vlog",
        "terms": ("vlog", "tutorial", "podcast", "interview", "storytime", "talking head"),
        "shot_duration_seconds": 3.5,
        "audio_priority": "speech_like_activity",
    },
    {
        "id": "luxury",
        "terms": ("luxury", "premium", "elegant", "fashion", "beauty"),
        "shot_duration_seconds": 3.2,
        "color_adjustments": {"contrast": 0.08, "saturation": -0.06, "temperature": 0.04},
        "avoid_shake_candidates": True,
    },
    {
        "id": "vintage",
        "terms": ("vintage", "retro", "nostalgia", "nostalgic"),
        "shot_duration_seconds": 3.0,
        "color_adjustments": {"contrast": -0.05, "saturation": -0.25, "temperature": 0.16},
    },
    {
        "id": "wellness",
        "terms": ("wellness", "meditation", "spa", "calm", "relaxing", "minimal"),
        "shot_duration_seconds": 4.0,
        "color_adjustments": {"saturation": -0.08, "temperature": 0.04},
        "avoid_shake_candidates": True,
    },
)


def _contains_term(text: str, term: str) -> bool:
    return bool(re.search(rf"(?<!\w){re.escape(term)}(?!\w)", text))


def parse_editing_brief(text: str | None) -> dict:
    brief = (text or "").strip().lower()
    parsed: dict = {
        "plan_schema_version": 1,
        "selection_basis": "technical_heuristics",
        "recognized": [],
        "not_yet_supported": [],
    }

    matched_themes = [
        preset
        for preset in THEME_PRESETS
        if any(_contains_term(brief, term) for term in preset["terms"])
    ]
    # Prefer a subject recipe (travel, food, fitness, ...) when the brief also
    # describes its look as cinematic. A look can then refine that recipe.
    theme = next((preset for preset in matched_themes if preset["id"] != "cinematic"), None)
    if theme is None and matched_themes:
        theme = matched_themes[0]
    if theme:
        parsed["theme"] = theme["id"]
        parsed["shot_duration_seconds"] = theme["shot_duration_seconds"]
        parsed["color_adjustments"] = dict(theme.get("color_adjustments", {}))
        if theme.get("audio_priority"):
            parsed["audio_priority"] = theme["audio_priority"]
        if theme.get("avoid_shake_candidates"):
            parsed["avoid_shake_candidates"] = True
        parsed["recognized"].append(
            f"{theme['id']} theme preset: pacing and available local style cues"
        )
        parsed["not_yet_supported"].append(
            "semantic scene selection: the offline planner does not recognize objects or actions in footage"
        )
        cinematic_terms = ("cinematic", "film look", "storytelling", "dramatic")
        if theme["id"] != "cinematic" and any(_contains_term(brief, term) for term in cinematic_terms):
            cinematic = next(preset for preset in THEME_PRESETS if preset["id"] == "cinematic")
            parsed["theme_modifiers"] = ["cinematic"]
            parsed["shot_duration_seconds"] = cinematic["shot_duration_seconds"]
            parsed["color_adjustments"].update(cinematic["color_adjustments"])
            parsed["avoid_shake_candidates"] = True
            parsed["recognized"].append("cinematic look applied to the theme preset")

    shot = re.search(
        r"\b(\d+(?:\.\d+)?)\s*(?:-\s*)?(?:seconds?|secs?|s)\s+(?:long\s+)?(?:shots?|cuts?)\b|"
        r"\b(?:shots?|cuts?)\s*(?:of|lasting)?\s*(\d+(?:\.\d+)?)\s*(?:seconds?|secs?|s)\b",
        brief,
    )
    if shot:
        value = float(shot.group(1) or shot.group(2))
        if 0.6 <= value <= 12:
            parsed["shot_duration_seconds"] = value
            parsed["recognized"].append(f"shot length: {value:g} seconds")

    target_text = re.sub(
        r"\b\d+(?:\.\d+)?\s*(?:-\s*)?(?:seconds?|secs?|s)\s+(?:long\s+)?(?:shots?|cuts?)\b|"
        r"\b(?:shots?|cuts?)\s*(?:of|lasting)?\s*\d+(?:\.\d+)?\s*(?:seconds?|secs?|s)\b",
        " ",
        brief,
    )
    duration = re.search(
        r"\b(\d+(?:\.\d+)?)\s*(?:-\s*)?(seconds?|secs?|s|minutes?|mins?|m)\b",
        target_text,
    )
    if duration:
        value = float(duration.group(1))
        if duration.group(2).startswith(("minute", "min", "m")):
            value *= 60
        if 1 <= value <= 900:
            parsed["target_duration_seconds"] = value
            parsed["recognized"].append(f"target duration: {value:g} seconds")

    if any(_contains_term(brief, term) for term in ("vertical", "portrait", "9:16")):
        parsed["aspect_ratio"] = "vertical"
        parsed["recognized"].append("vertical 9:16 export")
    elif any(_contains_term(brief, term) for term in ("horizontal", "landscape", "16:9")):
        parsed["aspect_ratio"] = "horizontal"
        parsed["recognized"].append("horizontal 16:9 export")
    elif any(_contains_term(brief, term) for term in ("square", "1:1")):
        parsed["aspect_ratio"] = "square"
        parsed["recognized"].append("square 1:1 export")

    if not shot and not theme:
        if any(term in brief for term in ("fast cuts", "quick cuts", "punchy", "rapid", "dynamic", "upbeat")):
            parsed["shot_duration_seconds"] = 1.5
            parsed["recognized"].append("faster 1.5-second shot pacing")
        elif any(term in brief for term in ("slow cuts", "slower", "cinematic", "longer shots")):
            parsed["shot_duration_seconds"] = 4.0
            parsed["recognized"].append("slower 4-second shot pacing")
    elif not shot and theme:
        if any(term in brief for term in ("fast cuts", "quick cuts", "punchy", "rapid", "dynamic", "upbeat")):
            parsed["shot_duration_seconds"] = 1.5
            parsed["recognized"].append("explicit faster pacing overrides the theme preset")
        elif any(term in brief for term in ("slow cuts", "slower", "longer shots")):
            parsed["shot_duration_seconds"] = 4.0
            parsed["recognized"].append("explicit slower pacing overrides the theme preset")

    color_adjustments = dict(parsed.get("color_adjustments", {}))
    if any(term in brief for term in ("warm", "golden hour", "golden tones")):
        color_adjustments["temperature"] = 0.18
        parsed["recognized"].append("warm color tone")
    if any(term in brief for term in ("cool tones", "cool color", "blue tone")):
        color_adjustments["temperature"] = -0.15
        parsed["recognized"].append("cool color tone")
    if any(term in brief for term in ("moody", "dramatic contrast")):
        color_adjustments.update({"contrast": 0.15, "saturation": -0.08})
        parsed["recognized"].append("moody contrast and saturation")
    if any(term in brief for term in ("vibrant", "vivid", "high saturation")):
        color_adjustments["saturation"] = 0.2
        parsed["recognized"].append("vibrant color")
    if any(term in brief for term in ("black and white", "black-and-white", "monochrome")):
        color_adjustments["saturation"] = -1.0
        parsed["recognized"].append("black-and-white color")
    if color_adjustments:
        parsed["color_adjustments"] = color_adjustments

    if "keep original colors" in brief or "preserve original colors" in brief:
        parsed["preserve_original_colors"] = True
        parsed.pop("color_adjustments", None)
        parsed["recognized"].append("preserve source colors")
    if any(term in brief for term in ("prioritize music", "prioritise music", "music priority", "music-first")):
        parsed["audio_priority"] = "rhythmic_activity"
        parsed["recognized"].append("prefer source moments with more rhythmic audio activity (heuristic; not beat sync)")
    if any(term in brief for term in ("prioritize speech", "prioritise speech", "speech priority", "prioritize dialogue", "prioritise dialogue", "dialogue-first")):
        parsed["audio_priority"] = "speech_like_activity"
        parsed["recognized"].append("prefer source moments with speech-like audio activity (heuristic; not speech recognition)")
    if any(term in brief for term in ("avoid shaky", "avoid camera shake", "prefer stable footage", "stabilized footage", "stabilised footage")):
        parsed["avoid_shake_candidates"] = True
        parsed["recognized"].append("down-rank coarse motion-instability candidates (heuristic; review clips)")
    if any(term in brief for term in ("beat", "music sync", "sync to music")):
        parsed["not_yet_supported"].append("automatic exact music beat alignment; use Snap to Beats after generation")
    if any(term in brief for term in ("title", "caption", "subtitle", "text overlay")):
        parsed["caption_intent"] = True
        parsed["not_yet_supported"].append("automatic title/caption writing from the brief; add reviewed text overlays in the editor")
    if any(term in brief for term in ("transition", "wipe", "slide", "crossfade", "dissolve")):
        parsed["transition_intent"] = True
        parsed["not_yet_supported"].append("automatic transition assignment from the brief; choose transitions per clip in the editor")
    subject_match = re.search(
        r"\b(?:showing|shots?\s+(?:of|with)|clips?\s+(?:of|with)|focus\s+on|featuring)\s+([a-z][a-z0-9\s-]{1,40}?)(?=\s*(?:,|;|\.|with\b|for\b|in\b|keep\b|make\b|avoid\b|prioriti[sz]e\b|vertical\b|horizontal\b|square\b|fast\b|slow\b|\d|$))",
        brief,
    )
    if subject_match:
        raw_subject = subject_match.group(1).strip()
        stop_words = {"the", "a", "an", "my", "our", "some", "more", "best", "top", "good", "and", "or"}
        query_terms = [tok for tok in re.split(r"[\s-]+", raw_subject) if tok and tok not in stop_words][:6]
        if query_terms:
            parsed["subject_query"] = query_terms
            parsed["recognized"].append(
                f"requested subject filter: {', '.join(query_terms)} (requires active local semantic model; otherwise technical heuristics only)"
            )
    if any(term in brief for term in ("speech", "dialogue", "spoken words")) and parsed.get("audio_priority") != "speech_like_activity":
        parsed["not_yet_supported"].append("speech-aware pacing and reliable speech detection")
    if any(term in brief for term in ("shaky", "shake", "stabilize", "stabilise")) and not parsed.get("avoid_shake_candidates"):
        parsed["not_yet_supported"].append("reliable camera-shake detection and complete avoidance")
    if not theme and any(term in brief for term in ("theme", "about", "focus on", "showcase")):
        parsed["not_yet_supported"].append(
            "custom subject themes: choose a built-in theme preset for local pacing and color styling"
        )
    return parsed
