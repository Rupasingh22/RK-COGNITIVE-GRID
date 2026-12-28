from dataclasses import dataclass
import hashlib
from pathlib import Path
import re

_SAFE_SEGMENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


@dataclass(frozen=True)
class StoredFile:
    """Metadata returned when a source file is saved to local D: storage."""

    relative_path: str
    absolute_path: str
    size_bytes: int
    checksum_sha256: str


class LocalFileStorage:
    """Owner- and workspace-isolated file storage with path traversal protection."""

    def __init__(self, root_dir: Path | str) -> None:
        self._root = Path(root_dir).resolve()

    @property
    def root(self) -> Path:
        return self._root

    def _validate_segment(self, value: str, label: str) -> str:
        if not _SAFE_SEGMENT.match(value):
            raise ValueError(f"Invalid {label}: contains disallowed characters.")
        return value

    def _resolve_target(self, owner_id: str, workspace_id: str, filename: str) -> tuple[Path, str]:
        safe_owner = self._validate_segment(owner_id, "owner_id")
        safe_workspace = self._validate_segment(workspace_id, "workspace_id")
        safe_name = self._validate_segment(Path(filename).name, "filename")

        relative = Path(safe_owner) / safe_workspace / safe_name
        candidate = (self._root / relative).resolve()
        if not candidate.is_relative_to(self._root):
            raise ValueError("Path traversal attempt detected.")
        return candidate, relative.as_posix()

    def save_bytes(
        self,
        *,
        owner_id: str,
        workspace_id: str,
        filename: str,
        content: bytes,
    ) -> StoredFile:
        target, rel_path = self._resolve_target(owner_id, workspace_id, filename)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        checksum = hashlib.sha256(content).hexdigest()
        return StoredFile(
            relative_path=rel_path,
            absolute_path=str(target),
            size_bytes=len(content),
            checksum_sha256=checksum,
        )

    def read_bytes(self, *, owner_id: str, workspace_id: str, filename: str) -> bytes:
        target, _ = self._resolve_target(owner_id, workspace_id, filename)
        return target.read_bytes()

    def delete_file(self, *, owner_id: str, workspace_id: str, filename: str) -> bool:
        target, _ = self._resolve_target(owner_id, workspace_id, filename)
        if target.exists():
            target.unlink()
            return True
        return False

    def is_ready(self) -> bool:
        try:
            self._root.mkdir(parents=True, exist_ok=True)
            return self._root.is_dir()
        except OSError:
            return False
