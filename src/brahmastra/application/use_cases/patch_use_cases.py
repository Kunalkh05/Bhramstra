"""
Application use cases for patch lifecycle management, diff review,
and shell command execution gating.
"""
from pathlib import Path
from typing import Dict, List, Optional

from brahmastra.domain.patch.command_policy import CommandPolicyEngine
from brahmastra.domain.patch.diff_engine import DiffEngine
from brahmastra.domain.patch.models import FilePatch, PatchStatus, ShellCommandAction


def get_default_project_root() -> Path:
    """Returns current working directory as default project root."""
    return Path.cwd().resolve()


def propose_patch(
    target_path: Path,
    new_content: str,
    root_dir: Optional[Path] = None,
) -> FilePatch:
    """
    Validates path boundaries and generates a FilePatch with unified diff.
    """
    root = (root_dir or get_default_project_root()).resolve()
    return DiffEngine.create_patch(target_path=target_path, new_content=new_content, root_dir=root)


def apply_approved_patch(patch: FilePatch, backup: bool = True) -> Path:
    """
    Applies an approved patch atomically with backup creation.
    """
    return DiffEngine.apply_patch(patch=patch, backup=backup)


def propose_change_set(
    files: Dict[Path, str],
    root_dir: Optional[Path] = None,
) -> List[FilePatch]:
    """Build a complete, validated multi-file proposal before any writes occur."""
    if not files:
        raise ValueError("A change set must contain at least one file.")
    root = (root_dir or get_default_project_root()).resolve()
    patches: List[FilePatch] = []
    seen = set()
    for target, content in files.items():
        patch = propose_patch(target, content, root_dir=root)
        key = patch.target_path
        if key in seen:
            raise ValueError(f"Change set contains the same resolved target more than once: {key}")
        seen.add(key)
        patches.append(patch)
    return patches


def apply_approved_changes(patches: List[FilePatch], backup: bool = True) -> List[Path]:
    """Apply a reviewed change set, rolling back prior writes if a later write fails."""
    if not patches:
        raise ValueError("No approved file changes were provided.")
    applied: List[FilePatch] = []
    try:
        for patch in patches:
            if patch.status != PatchStatus.APPROVED:
                raise PermissionError(f"Patch has not been explicitly approved: {patch.target_path}")
            applied.append(patch)
            DiffEngine.apply_patch(patch, backup=backup)
    except Exception as exc:
        rollback_errors = []
        for patch in reversed(applied):
            if patch.status.value == "APPLIED":
                try:
                    DiffEngine.rollback_patch(patch)
                except Exception as rollback_exc:
                    rollback_errors.append(f"{patch.target_path}: {rollback_exc}")
        if rollback_errors:
            raise RuntimeError(
                f"Change set failed ({exc}); rollback also failed for: {'; '.join(rollback_errors)}"
            ) from exc
        raise
    return [patch.target_path for patch in applied]


def rollback_patch_safely(patch: FilePatch) -> None:
    """
    Rolls back an applied patch.
    """
    DiffEngine.rollback_patch(patch)


def evaluate_command_for_approval(
    command: str,
    working_dir: Optional[Path] = None,
    explanation: str = "",
) -> ShellCommandAction:
    """
    Evaluates shell command risk and constructs an actionable proposal.
    """
    cwd = (working_dir or get_default_project_root()).resolve()
    return CommandPolicyEngine.evaluate(
        command=command,
        working_dir=cwd,
        explanation=explanation,
    )
