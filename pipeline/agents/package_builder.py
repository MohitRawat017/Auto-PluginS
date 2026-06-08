import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


_ZIP_FILES = ["manifest.json", "code.js", "ui.html", "README.md", "release_manifest.json"]


def build_zip(
    *,
    plugin_dir: Path,
    output_dir: Path,
    slug: str,
    version: str,
    has_ui: bool,
) -> Path:
    """
    Create ZIP archive of the plugin folder.
    Returns path to the created ZIP.
    Raises if a required file is missing.
    """
    required = ["manifest.json", "code.js", "README.md", "release_manifest.json"]
    if has_ui:
        required.append("ui.html")

    for fname in required:
        if not (plugin_dir / fname).exists():
            raise FileNotFoundError(f"Required file missing from plugin dir: {fname}")

    zip_path = output_dir / f"{slug}_v{version}.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for fname in _ZIP_FILES:
            fpath = plugin_dir / fname
            if fpath.exists():
                zf.write(fpath, arcname=fname)

    return zip_path


def write_release_manifest(
    *,
    plugin_dir: Path,
    run_id: str,
    phase4_run_id: str,
    plugin_name: str,
    slug: str,
    version: str,
    has_ui: bool,
    zip_path: Path,
    readme_generated: bool,
    metadata_generated: bool,
) -> dict[str, Any]:
    files_in_release = ["manifest.json", "code.js"]
    if has_ui:
        files_in_release.append("ui.html")
    files_in_release += ["README.md", "release_manifest.json"]

    data = {
        "run_id": run_id,
        "phase": 5,
        "plugin_name": plugin_name,
        "slug": slug,
        "version": version,
        "has_ui": has_ui,
        "files_in_release": files_in_release,
        "zip_path": str(zip_path),
        "zip_size_bytes": zip_path.stat().st_size if zip_path.exists() else 0,
        "phase4_run_id": phase4_run_id,
        "readme_generated": readme_generated,
        "metadata_generated": metadata_generated,
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    import json
    (plugin_dir / "release_manifest.json").write_text(
        json.dumps(data, indent=2), encoding="utf-8"
    )
    return data


def write_release_summary(
    *,
    meta_dir: Path,
    run_id: str,
    phase4_run_id: str,
    plugin_name: str,
    slug: str,
    version: str,
    has_ui: bool,
    generated_files: list[str],
    zip_path: Path,
    plugin_dir: Path,
    release_ready: bool,
) -> dict[str, Any]:
    data = {
        "plugin_name": plugin_name,
        "run_id": run_id,
        "phase4_run_id": phase4_run_id,
        "version": version,
        "slug": slug,
        "generated_files": generated_files,
        "has_ui": has_ui,
        "phase4_success": True,
        "release_ready": release_ready,
        "zip_path": str(zip_path),
        "output_dir": str(plugin_dir),
        "metadata_dir": str(meta_dir),
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    import json
    (meta_dir / "release_summary.json").write_text(
        json.dumps(data, indent=2), encoding="utf-8"
    )
    return data
