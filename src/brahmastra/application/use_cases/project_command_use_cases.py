"""Reviewable, bounded project command proposals and execution."""

from dataclasses import dataclass
import os
from pathlib import Path
import signal
import shlex
import subprocess
import threading
from typing import List

from brahmastra.application.use_cases.patch_use_cases import evaluate_command_for_approval
from brahmastra.domain.patch.models import CommandRiskLevel, ShellCommandAction


MAX_COMMAND_ARGUMENTS = 32
MAX_COMMAND_TEXT = 2_000
MAX_COMMAND_RUNTIME_SECONDS = 120
MAX_COMMAND_OUTPUT_CHARS = 20_000


@dataclass
class ProjectCommandProposal:
    argv: List[str]
    action: ShellCommandAction


def propose_project_command(argv: List[str], explanation: str, root_dir: Path) -> ProjectCommandProposal:
    """Validate and stage argv without executing it."""
    root = root_dir.resolve(strict=True)
    if not isinstance(argv, list) or not argv or len(argv) > MAX_COMMAND_ARGUMENTS:
        raise ValueError(f"Provide between 1 and {MAX_COMMAND_ARGUMENTS} command arguments.")
    if any(not isinstance(arg, str) or not arg or "\x00" in arg for arg in argv):
        raise ValueError("Command arguments must be non-empty strings without NUL bytes.")
    command = shlex.join(argv)
    if len(command) > MAX_COMMAND_TEXT:
        raise ValueError(f"Command exceeds the {MAX_COMMAND_TEXT}-character review limit.")
    if not isinstance(explanation, str) or len(explanation) > 1_000:
        raise ValueError("Command explanation exceeds the 1,000-character limit.")
    action = evaluate_command_for_approval(command, working_dir=root, explanation=explanation)
    executable_name = Path(argv[0]).name.lower()
    interpreter_names = {"python", "python3", "node", "ruby", "perl", "bash", "sh", "zsh", "pwsh", "powershell"}
    if executable_name in interpreter_names and any(
        arg in {"-c", "-e", "--eval", "--execute", "-command", "-encodedcommand"}
        for arg in argv[1:]
    ):
        action.risk_level = CommandRiskLevel.DANGEROUS
        action.requires_explicit_override = True
        action.explanation = "Inline interpreter code can perform arbitrary actions."
    elif executable_name in {"pytest", "py.test"} or argv[:3] in (["python", "-m", "pytest"], ["python3", "-m", "pytest"]):
        action.risk_level = CommandRiskLevel.MODERATE
        action.explanation = explanation or "Test runners execute code from this project."
    return ProjectCommandProposal(argv=list(argv), action=action)


def execute_project_command(proposal: ProjectCommandProposal) -> str:
    """Run only a previously approved command without invoking a shell."""
    action = proposal.action
    if action.status.value != "APPROVED":
        raise PermissionError("Project command was not explicitly approved.")
    root = action.working_dir.resolve(strict=True)
    if not root.is_dir():
        raise PermissionError("Project command working directory is no longer a directory.")
    executable = proposal.argv[0]
    if "/" in executable or "\\" in executable:
        candidate = Path(executable)
        candidate = (root / candidate).resolve() if not candidate.is_absolute() else candidate.resolve()
        try:
            candidate.relative_to(root)
        except ValueError as exc:
            raise PermissionError("Project-local executable resolves outside the project root.") from exc
        if not candidate.is_file():
            raise FileNotFoundError(f"Project command executable does not exist: {candidate.relative_to(root)}")
        argv = [str(candidate), *proposal.argv[1:]]
    else:
        argv = list(proposal.argv)

    # Keep essential process-locale and executable lookup settings while avoiding
    # forwarding provider/API credentials from BRAHMASTRA's parent environment.
    allowed_environment = {
        "PATH", "HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "LC_CTYPE",
        "TMPDIR", "TMP", "TEMP", "VIRTUAL_ENV", "CONDA_PREFIX",
        "SYSTEMROOT", "WINDIR", "PATHEXT", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
    }
    child_env = {key: value for key, value in os.environ.items() if key in allowed_environment or key.startswith("LC_")}
    output_chunks: List[bytes] = []
    output_length = 0
    truncated = False

    def drain_output(stream) -> None:
        nonlocal output_length, truncated
        while True:
            chunk = stream.read(4096)
            if not chunk:
                break
            remaining = MAX_COMMAND_OUTPUT_CHARS - output_length
            if remaining > 0:
                output_chunks.append(chunk[:remaining])
                output_length += min(len(chunk), remaining)
            if len(chunk) > remaining:
                truncated = True

    process_options = {
        "cwd": root,
        "env": child_env,
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.STDOUT,
        "shell": False,
    }
    if os.name == "nt":
        process_options["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        process_options["start_new_session"] = True
    try:
        process = subprocess.Popen(
            argv,
            **process_options,
        )
        reader = threading.Thread(target=drain_output, args=(process.stdout,), daemon=True)
        reader.start()
        try:
            return_code = process.wait(timeout=MAX_COMMAND_RUNTIME_SECONDS)
            status = f"exit code {return_code}"
        except subprocess.TimeoutExpired:
            if os.name == "nt":
                process.kill()
            else:
                os.killpg(process.pid, signal.SIGKILL)
            process.wait()
            status = f"timed out after {MAX_COMMAND_RUNTIME_SECONDS} seconds"
        reader.join(timeout=5)
        if reader.is_alive():
            process.stdout.close()
            reader.join(timeout=1)
        output = b"".join(output_chunks).decode("utf-8", "replace")
    except OSError:
        raise
    if truncated:
        output += "\n[Command output truncated]"
    return f"{status}\n{output}" if output else status
