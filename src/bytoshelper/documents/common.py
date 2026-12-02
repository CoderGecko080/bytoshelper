"""Path checks shared by the document tools."""

from __future__ import annotations

from pathlib import Path

from bytoshelper.errors import ToolError

MAX_FILE_BYTES = 25 * 1024 * 1024
_BLOCKED_NAMES = {".env", "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519"}
_BLOCKED_SUFFIXES = {".pem", ".key", ".pfx", ".p12"}


def resolve_document(path: str, *, must_exist: bool) -> Path:
    if not path or not str(path).strip():
        raise ToolError("A file path is required.")
    candidate = Path(path).expanduser()
    if not candidate.is_absolute():
        candidate = Path.cwd() / candidate
    try:
        resolved = candidate.resolve()
    except OSError as exc:
        raise ToolError(f"Could not resolve the path ({exc.__class__.__name__}).") from exc
    name = resolved.name.lower()
    if name in _BLOCKED_NAMES or resolved.suffix.lower() in _BLOCKED_SUFFIXES:
        raise ToolError("That file looks like a secret. Bytos Helper will not send it to the language service.")
    if "secrets" in resolved.parts and resolved.parent.name == "secrets":
        raise ToolError("That folder holds connector secrets.")
    if must_exist:
        if not resolved.is_file():
            raise ToolError(f"File not found: {resolved}")
        size = resolved.stat().st_size
        if size > MAX_FILE_BYTES:
            raise ToolError("The file is larger than 25 MB.")
    else:
        if resolved.exists() and resolved.is_dir():
            raise ToolError("The path is a folder, not a file.")
        resolved.parent.mkdir(parents=True, exist_ok=True)
    return resolved


def refuse_overwrite(path: Path) -> None:
    if path.exists():
        raise ToolError(f"{path.name} already exists. Choose a new file name so nothing is overwritten.")
