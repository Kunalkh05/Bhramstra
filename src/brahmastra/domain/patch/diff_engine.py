"""
Unified diff generation, path boundary validation, atomic patch application,
and rollback mechanisms.
"""
import difflib
import os
from pathlib import Path
import re
import shutil
import tempfile
from typing import Optional, Set, Tuple

from brahmastra.domain.patch.models import FilePatch, PatchStatus


class DiffEngine:
    """Engine for generating and applying unified diffs safely."""

    RESTRICTED_DIRECTORIES: Set[str] = {
        ".git",
        ".brahmastra",
        "__pycache__",
        "node_modules",
        ".venv",
        "venv",
        ".aws",
        ".ssh",
        ".secrets",
        "credentials",
        "secrets",
        ".next",
        "dist",
        "build",
        "target",
        ".cache",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        "coverage",
        "vendor",
    }

    RESTRICTED_EXTENSIONS: Set[str] = {
        ".env",
        ".db",
        ".sqlite",
        ".sqlite3",
        ".key",
        ".pem",
        ".p12",
        ".pfx",
        ".crt",
        ".cer",
        ".der",
    }

    RESTRICTED_NAMES: Set[str] = {
        ".npmrc", ".pypirc", ".netrc", ".git-credentials", "id_rsa",
        "id_ed25519", "authorized_keys", "known_hosts",
    }
    RESTRICTED_NAME_TOKENS: Set[str] = {
        "credential", "credentials", "secret", "secrets", "password", "token", "apikey",
    }

    @staticmethod
    def generate_unified_diff(
        original_content: str,
        new_content: str,
        filepath: str = "file",
    ) -> Tuple[str, int, int]:
        """
        Generates standard unified diff with line counts.
        Returns: (diff_text, lines_added, lines_removed)
        """
        orig_lines = original_content.splitlines(keepends=True)
        new_lines = new_content.splitlines(keepends=True)

        diff = difflib.unified_diff(
            orig_lines,
            new_lines,
            fromfile=f"a/{filepath}",
            tofile=f"b/{filepath}",
            lineterm="",
        )

        diff_lines = list(diff)
        diff_text = "".join(diff_lines)

        lines_added = 0
        lines_removed = 0
        for line in diff_lines:
            if line.startswith("+") and not line.startswith("+++"):
                lines_added += 1
            elif line.startswith("-") and not line.startswith("---"):
                lines_removed += 1

        return diff_text, lines_added, lines_removed

    @classmethod
    def validate_safe_path(cls, target_path: Path, root_dir: Path) -> Path:
        """
        Validates target path is strictly within the allowed root directory
        and does not target restricted paths or perform path traversal.
        """
        resolved_root = root_dir.resolve()
        resolved_target = (resolved_root / target_path).resolve() if not target_path.is_absolute() else target_path.resolve()

        # 1. Path traversal boundary check
        try:
            rel_path = resolved_target.relative_to(resolved_root)
        except ValueError:
            raise PermissionError(
                f"Path traversal detected: {target_path} resolves outside project root {resolved_root}"
            )

        # 2. Restricted directory check (.git, .brahmastra, etc.)
        for part in rel_path.parts:
            if part.lower() in cls.RESTRICTED_DIRECTORIES:
                raise PermissionError(
                    f"Modification of protected directory '{part}' is strictly forbidden."
                )

        # 3. Restricted extension / secret file check
        name_lower = resolved_target.name.lower()
        name_tokens = set(re.split(r"[^a-z0-9]+", name_lower))
        if (
            name_lower.startswith(".env")
            or name_lower in cls.RESTRICTED_NAMES
            or bool(name_tokens & cls.RESTRICTED_NAME_TOKENS)
            or "api_key" in name_lower
            or "private_key" in name_lower
            or resolved_target.suffix.lower() in cls.RESTRICTED_EXTENSIONS
        ):
            raise PermissionError(
                f"Modification of protected configuration/secret file '{resolved_target.name}' is forbidden."
            )

        return resolved_target

    @classmethod
    def create_patch(
        cls,
        target_path: Path,
        new_content: str,
        root_dir: Path,
    ) -> FilePatch:
        """
        Validates path safety and creates a FilePatch object.
        """
        safe_path = cls.validate_safe_path(target_path, root_dir)
        original_exists = safe_path.exists()
        original_content = ""
        if original_exists:
            if not safe_path.is_file():
                raise PermissionError(f"Patch target is not a regular file: {safe_path}")
            with open(safe_path, "r", encoding="utf-8", errors="replace") as f:
                original_content = f.read()

        rel_path = safe_path.relative_to(root_dir.resolve()).as_posix()
        diff_text, added, removed = cls.generate_unified_diff(
            original_content, new_content, rel_path
        )

        return FilePatch(
            target_path=safe_path,
            original_content=original_content,
            new_content=new_content,
            unified_diff=diff_text,
            root_dir=root_dir.resolve(),
            original_exists=original_exists,
            lines_added=added,
            lines_removed=removed,
            status=PatchStatus.PENDING,
        )

    @classmethod
    def apply_patch(cls, patch: FilePatch, backup: bool = True) -> Path:
        """
        Revalidates the path and original contents, then atomically applies a patch.
        """
        if patch.root_dir is None:
            raise PermissionError("Patch has no validated project root; create it through propose_patch first.")
        target = cls.validate_safe_path(patch.target_path, patch.root_dir)
        if target != patch.target_path:
            raise RuntimeError(f"Patch target now resolves through a changed path: {patch.target_path}")
        if target.exists():
            if not target.is_file():
                raise PermissionError(f"Patch target is not a regular file: {target}")
            if not patch.original_exists:
                raise RuntimeError(f"File was created after review; refusing to overwrite it: {target}")
            with open(target, "r", encoding="utf-8", errors="replace") as current_file:
                current_content = current_file.read()
            if current_content != patch.original_content:
                raise RuntimeError(
                    f"File changed after review; refusing to overwrite newer contents: {target}"
                )
        elif patch.original_exists:
            raise RuntimeError(f"Reviewed file was removed before patch application: {target}")

        missing_directories = []
        parent = target.parent
        while parent != patch.root_dir and not parent.exists():
            missing_directories.append(parent)
            parent = parent.parent
        if not parent.is_dir():
            raise PermissionError(f"Patch parent is not a directory: {parent}")

        created_directories = []
        backup_path: Optional[Path] = None
        temp_target: Optional[Path] = None
        temp_fd: Optional[int] = None
        try:
            for directory in reversed(missing_directories):
                try:
                    directory.mkdir()
                except FileExistsError:
                    if not directory.is_dir():
                        raise PermissionError(f"Patch parent is not a directory: {directory}")
                else:
                    created_directories.append(directory)
            if backup and patch.original_exists:
                backup_fd, tmp_backup = tempfile.mkstemp(prefix="brahmastra_patch_bak_")
                os.close(backup_fd)
                backup_path = Path(tmp_backup)
                shutil.copy2(target, backup_path)

            temp_fd, temp_name = tempfile.mkstemp(
                prefix=f".{target.name}.", suffix=".tmp", dir=target.parent
            )
            temp_target = Path(temp_name)
            output = os.fdopen(temp_fd, "w", encoding="utf-8")
            temp_fd = None
            with output as f:
                f.write(patch.new_content)
                f.flush()
                os.fsync(f.fileno())
            if target.exists():
                shutil.copystat(target, temp_target)

            # Recheck after staging the temporary file so a concurrent edit or
            # path redirection during review cannot be silently overwritten.
            final_target = cls.validate_safe_path(patch.target_path, patch.root_dir)
            if final_target != target:
                raise RuntimeError(f"Patch target path changed while applying: {target}")
            if target.exists():
                if not patch.original_exists or not target.is_file():
                    raise RuntimeError(f"Patch target appeared or changed type while applying: {target}")
                with open(target, "r", encoding="utf-8", errors="replace") as current_file:
                    if current_file.read() != patch.original_content:
                        raise RuntimeError(f"File changed while applying the reviewed patch: {target}")
            elif patch.original_exists:
                raise RuntimeError(f"Reviewed file was removed while applying the patch: {target}")
            temp_target.replace(target)
        except Exception:
            if temp_fd is not None:
                os.close(temp_fd)
            if temp_target is not None:
                temp_target.unlink(missing_ok=True)
            if backup_path is not None:
                backup_path.unlink(missing_ok=True)
            for directory in reversed(created_directories):
                try:
                    directory.rmdir()
                except OSError:
                    pass
            raise
        patch.backup_path = backup_path
        patch.created_directories = created_directories
        patch.status = PatchStatus.APPLIED
        return target

    @classmethod
    def rollback_patch(cls, patch: FilePatch) -> None:
        """
        Reverts an applied patch using the backup file or original content.
        """
        if patch.status != PatchStatus.APPLIED:
            return

        if patch.root_dir is None:
            raise PermissionError("Patch has no validated project root; cannot safely roll it back.")
        target = cls.validate_safe_path(patch.target_path, patch.root_dir)
        if target != patch.target_path:
            raise RuntimeError(f"Applied file now resolves through a changed path: {patch.target_path}")
        if not target.is_file():
            raise RuntimeError(f"Applied file is missing or is no longer a regular file: {target}")
        with open(target, "r", encoding="utf-8", errors="replace") as current_file:
            if current_file.read() != patch.new_content:
                raise RuntimeError(f"File changed after this patch was applied; refusing rollback: {target}")

        temp_fd, temp_name = tempfile.mkstemp(
            prefix=f".{target.name}.rollback.", suffix=".tmp", dir=target.parent
        )
        temp_target = Path(temp_name)
        os.close(temp_fd)
        try:
            final_target = cls.validate_safe_path(patch.target_path, patch.root_dir)
            if final_target != target or not target.is_file():
                raise RuntimeError(f"Applied file path changed during rollback: {target}")
            with open(target, "r", encoding="utf-8", errors="replace") as current_file:
                if current_file.read() != patch.new_content:
                    raise RuntimeError(f"File changed during rollback; preserving newer contents: {target}")
            if patch.backup_path and patch.backup_path.exists():
                shutil.copy2(patch.backup_path, temp_target)
                temp_target.replace(target)
            elif not patch.original_exists:
                temp_target.unlink(missing_ok=True)
                target.unlink()
            else:
                with open(temp_target, "w", encoding="utf-8") as f:
                    f.write(patch.original_content)
                    f.flush()
                    os.fsync(f.fileno())
                shutil.copystat(target, temp_target)
                temp_target.replace(target)
        except Exception:
            temp_target.unlink(missing_ok=True)
            raise

        for directory in reversed(patch.created_directories):
            try:
                directory.rmdir()
            except OSError:
                # Preserve directories that now contain another user's files.
                pass

        patch.status = PatchStatus.ROLLED_BACK
        if patch.backup_path:
            patch.backup_path.unlink(missing_ok=True)
            patch.backup_path = None
