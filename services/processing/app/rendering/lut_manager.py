"""Management and validation for 3D LUT (.cube) color grading files."""

from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class LutInfo:
    id: str
    name: str
    filename: str
    path: str
    size_bytes: int
    is_builtin: bool


DEFAULT_LUTS = {
    "Teal_and_Orange.cube": (
        "Teal & Orange",
        """# ReelForge AI 3D LUT
TITLE "Teal and Orange"
LUT_3D_SIZE 2
0.000000 0.050000 0.100000
0.950000 0.600000 0.200000
0.000000 0.550000 0.400000
1.000000 0.700000 0.350000
0.000000 0.100000 0.500000
0.850000 0.650000 0.600000
0.000000 0.600000 0.800000
1.000000 0.850000 0.900000
""",
    ),
    "Warm_Golden.cube": (
        "Warm Golden Hour",
        """# ReelForge AI 3D LUT
TITLE "Warm Golden Hour"
LUT_3D_SIZE 2
0.050000 0.020000 0.000000
1.000000 0.750000 0.400000
0.200000 0.800000 0.300000
1.000000 0.900000 0.550000
0.100000 0.200000 0.600000
0.950000 0.700000 0.650000
0.250000 0.750000 0.750000
1.000000 0.950000 0.850000
""",
    ),
    "Moody_Film_Noir.cube": (
        "Moody Film Noir",
        """# ReelForge AI 3D LUT
TITLE "Moody Film Noir"
LUT_3D_SIZE 2
0.000000 0.000000 0.000000
0.650000 0.650000 0.650000
0.400000 0.400000 0.400000
0.750000 0.750000 0.750000
0.200000 0.200000 0.200000
0.700000 0.700000 0.700000
0.500000 0.500000 0.500000
0.900000 0.900000 0.900000
""",
    ),
    "Clean_Vivid.cube": (
        "Clean Vivid Commercial",
        """# ReelForge AI 3D LUT
TITLE "Clean Vivid Commercial"
LUT_3D_SIZE 2
0.000000 0.000000 0.000000
1.050000 0.000000 0.000000
0.000000 1.050000 0.000000
1.020000 1.020000 0.000000
0.000000 0.000000 1.050000
1.020000 0.000000 1.020000
0.000000 1.020000 1.020000
1.000000 1.000000 1.000000
""",
    ),
}


def seed_default_luts(luts_dir: Path) -> None:
    luts_dir.mkdir(parents=True, exist_ok=True)
    for filename, (_title, content) in DEFAULT_LUTS.items():
        lut_file = luts_dir / filename
        if not lut_file.exists():
            lut_file.write_text(content.strip() + "\n", encoding="utf-8")


MAX_LUT_FILE_BYTES = 25 * 1024 * 1024  # 25 MB


def validate_cube_file(path: Path) -> bool:
    if not path.is_file() or path.is_symlink() or path.suffix.lower() != ".cube":
        return False
    try:
        if path.stat().st_size == 0 or path.stat().st_size > MAX_LUT_FILE_BYTES:
            return False
        has_size_header = False
        has_numeric_row = False
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            for _ in range(200):
                raw_line = f.readline()
                if not raw_line:
                    break
                line = raw_line.strip()
                if not line or line.startswith("#"):
                    continue
                upper = line.upper()
                if upper.startswith("LUT_3D_SIZE"):
                    parts = line.split()
                    if len(parts) == 2 and parts[1].isdigit() and 2 <= int(parts[1]) <= 129:
                        has_size_header = True
                elif upper.startswith("LUT_1D_SIZE"):
                    parts = line.split()
                    if len(parts) == 2 and parts[1].isdigit() and 2 <= int(parts[1]) <= 65536:
                        has_size_header = True
                elif re.match(r"^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?\s+[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?\s+[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$", line):
                    has_numeric_row = True
                    if has_size_header:
                        break
        return has_size_header and has_numeric_row
    except OSError:
        return False


def _lut_info_for_file(file: Path) -> LutInfo:
    title = file.stem.replace("_", " ").title()
    try:
        with open(file, "r", encoding="utf-8", errors="ignore") as f:
            for _ in range(15):
                line = f.readline()
                if not line:
                    break
                if line.upper().startswith("TITLE"):
                    match = re.search(r'"([^"]+)"', line)
                    if match:
                        title = match.group(1)
                        break
    except OSError:
        pass
    return LutInfo(
        id=file.stem,
        name=title,
        filename=file.name,
        path=str(file.resolve()),
        size_bytes=file.stat().st_size,
        is_builtin=file.name in DEFAULT_LUTS,
    )


def list_luts(luts_dir: Path) -> list[LutInfo]:
    seed_default_luts(luts_dir)
    results = []
    for file in sorted(luts_dir.glob("*.cube")):
        if not file.is_file() or file.is_symlink():
            continue
        results.append(_lut_info_for_file(file))
    return results


def _safe_lut_filename(name: str) -> str:
    base = Path(name).name
    sanitized = re.sub(r"[^A-Za-z0-9._-]", "_", base)
    if not sanitized.lower().endswith(".cube"):
        raise ValueError("Only .cube format 3D LUT files are supported")
    if sanitized in {".cube", "._.cube"} or sanitized.startswith("."):
        raise ValueError("Invalid LUT filename")
    return sanitized


def import_lut(source_path: Path, luts_dir: Path) -> LutInfo:
    resolved_source = source_path.resolve()
    if not resolved_source.exists() or not resolved_source.is_file():
        raise FileNotFoundError(f"Source LUT file not found: {source_path}")
    if resolved_source.suffix.lower() != ".cube":
        raise ValueError("Only .cube format 3D LUT files are supported")
    if not validate_cube_file(resolved_source):
        raise ValueError("Invalid .cube LUT file structure (missing valid LUT size header or RGB entries, or exceeds 25 MB)")

    luts_dir.mkdir(parents=True, exist_ok=True)
    safe_name = _safe_lut_filename(resolved_source.name)
    destination = (luts_dir / safe_name).resolve()
    if destination.parent != luts_dir.resolve():
        raise ValueError("LUT destination path escapes LUT storage directory")
    if resolved_source != destination:
        shutil.copy2(resolved_source, destination)

    return _lut_info_for_file(destination)
