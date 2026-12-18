from __future__ import annotations

# Adapted from KingManiya/ComfyUI-LLM-text-processor (GPL-3.0).
# Modified for Elvax LLM Turbo on 2026-09-24.

import os
import re
from pathlib import Path

import folder_paths


NO_MODELS_FOUND = "No GGUF models found"
NO_MMPROJ = "none"
NO_MTP_MODEL = "none"


def _model_roots() -> list[tuple[str, Path]]:
    roots = []

    for path in folder_paths.folder_names_and_paths.get("LLM", ([], set()))[0]:
        roots.append(("LLM", Path(path)))

    for path in folder_paths.folder_names_and_paths.get("text_encoders", ([], set()))[0]:
        encoder_root = Path(path)
        roots.append(("LLM", encoder_root.parent / "LLM"))
        roots.append(("text_encoders", encoder_root))

    roots.append(("LLM", Path(folder_paths.models_dir) / "LLM"))

    seen = set()
    unique = []
    for source, root in roots:
        resolved = root.resolve()
        if resolved not in seen:
            seen.add(resolved)
            unique.append((source, root))
    return unique


def gguf_paths() -> dict[str, Path]:
    found: dict[str, Path] = {}
    seen_files = set()
    for source, root in _model_roots():
        if not root.is_dir():
            continue
        for directory, directories, filenames in os.walk(root):
            directories.sort()
            for filename in sorted(filenames):
                if not filename.lower().endswith(".gguf"):
                    continue
                path = Path(directory) / filename
                resolved = path.resolve()
                if resolved in seen_files or not resolved.is_file():
                    continue
                seen_files.add(resolved)
                name = f"{source}/{path.relative_to(root).as_posix()}"
                if name in found:
                    name = f"{name} [{root}]"
                found[name] = resolved
    return found


_SPLIT_GGUF = re.compile(r"^(.*)-(\d{5})-of-(\d{5})(\.gguf)$", re.IGNORECASE)


def model_file_signature(path: Path):
    """Track every part of a split GGUF, including missing parts."""
    path = Path(path)
    match = _SPLIT_GGUF.fullmatch(path.name)
    paths = [path]
    if match:
        prefix, _, total, suffix = match.groups()
        paths = [path.with_name(f"{prefix}-{index:05d}-of-{total}{suffix}")
                 for index in range(1, int(total) + 1)]
    signature = []
    for part in paths:
        try:
            stat = part.stat()
            signature.append((str(part), stat.st_mtime_ns, stat.st_size))
        except FileNotFoundError:
            signature.append((str(part), None, None))
    return tuple(signature)


def _main_model(name: str) -> bool:
    filename = Path(name).name.lower()
    split = _SPLIT_GGUF.fullmatch(filename)
    return (not any(marker in filename for marker in ("mmproj", "mtp", "assistant"))
            and (split is None or int(split.group(2)) == 1))


def model_options(models=None) -> list[str]:
    models = gguf_paths() if models is None else models
    models = [name for name, path in models.items() if _main_model(str(path))]
    return sorted(models, key=str.casefold) or [NO_MODELS_FOUND]


def mmproj_options(models=None) -> list[str]:
    models = gguf_paths() if models is None else models
    projects = [name for name in models if "mmproj" in Path(name).name.lower()]
    return [NO_MMPROJ] + sorted(projects, key=str.casefold)


def mtp_model_options(models=None) -> list[str]:
    models = gguf_paths() if models is None else models
    mtp_models = [
        name for name in models
        if any(marker in Path(name).name.lower() for marker in ("mtp", "assistant"))
    ]
    return [NO_MTP_MODEL] + sorted(mtp_models, key=str.casefold)


def full_model_path(name: str, models=None) -> Path:
    if name == NO_MODELS_FOUND:
        raise FileNotFoundError("No GGUF model found in the configured LLM or text_encoders folders.")
    path = (gguf_paths() if models is None else models).get(name)
    if path is None or "mmproj" in path.name.lower():
        raise FileNotFoundError(f"GGUF model not found: {name}")
    return path


def full_mmproj_path(name: str, models=None) -> Path | None:
    if name == NO_MMPROJ:
        return None
    path = (gguf_paths() if models is None else models).get(name)
    if path is None or "mmproj" not in path.name.lower():
        raise FileNotFoundError(f"mmproj GGUF not found: {name}")
    return path


def full_mtp_model_path(name: str | None, models=None) -> Path | None:
    if name is None or name.casefold() == NO_MTP_MODEL:
        return None
    path = (gguf_paths() if models is None else models).get(name)
    if path is None or not any(marker in path.name.lower() for marker in ("mtp", "assistant")):
        raise FileNotFoundError(f"MTP GGUF not found: {name}")
    return path
