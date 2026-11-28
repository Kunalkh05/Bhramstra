"""Reviewed, structure-aware edits for a deliberately bounded XLSX subset."""

from dataclasses import dataclass
from hashlib import sha256
import io
import math
import os
from pathlib import Path
import re
import shutil
import tempfile
import zipfile
from xml.etree import ElementTree
from typing import Any, Dict, List, Optional

from brahmastra.application.use_cases.context_use_cases import AttachmentError, read_validated_file_bytes
from brahmastra.domain.patch.diff_engine import DiffEngine


MAX_WORKBOOK_BYTES = 20 * 1024 * 1024
MAX_WORKBOOK_EDITS = 200
MAX_WORKBOOK_CELL_TEXT = 32_767
MAX_WORKBOOK_REVIEW_CHARS = 18_000
PROTECTED_XLSX_PARTS = (
    "xl/vbaProject.bin",
    "xl/externalLinks/",
    "xl/pivotCache/",
    "xl/slicerCaches/",
    "xl/activeX/",
    "xl/ctrlProps/",
    "xl/queryTables/",
)
PRESERVED_DRAWING_PARTS = ("xl/charts/", "xl/drawings/", "xl/media/")
DANGEROUS_FORMULA_FUNCTIONS = re.compile(
    r"\b(?:WEBSERVICE|HYPERLINK|RTD|DDE|EXEC|CALL|REGISTER\.ID)\s*\(", re.IGNORECASE
)
CELL_REFERENCE = re.compile(r"^[A-Z]{1,3}[1-9][0-9]{0,6}$", re.IGNORECASE)


@dataclass
class WorkbookProposal:
    target_path: Path
    root_dir: Path
    original_sha256: Optional[str]
    output_bytes: bytes
    changes: List[str]
    warnings: List[str]
    created: bool
    backup_path: Optional[Path] = None


def _safe_xlsx_target(path: str, root_dir: Path) -> Path:
    candidate = Path(path)
    if candidate.suffix.lower() != ".xlsx":
        raise AttachmentError("Structured workbook editing currently accepts .xlsx files only; .xlsm macros are never rewritten.")
    return DiffEngine.validate_safe_path(candidate, root_dir)


def _validate_edits(edits: List[Dict[str, Any]]) -> None:
    if not isinstance(edits, list) or not edits or len(edits) > MAX_WORKBOOK_EDITS:
        raise ValueError(f"Provide between 1 and {MAX_WORKBOOK_EDITS} workbook cell edits.")
    seen = set()
    for index, edit in enumerate(edits, start=1):
        if not isinstance(edit, dict) or set(edit) - {"sheet", "cell", "value", "formula", "number_format"}:
            raise ValueError(f"Edit {index} has unsupported fields.")
        sheet = edit.get("sheet")
        cell = edit.get("cell")
        if not isinstance(sheet, str) or not sheet.strip() or len(sheet) > 31:
            raise ValueError(f"Edit {index} needs a valid Excel sheet name (1–31 characters).")
        if not isinstance(cell, str) or not CELL_REFERENCE.fullmatch(cell):
            raise ValueError(f"Edit {index} needs an A1-style cell address, such as B12.")
        key = (sheet.casefold(), cell.upper())
        if key in seen:
            raise ValueError(f"Workbook edits contain a duplicate target: {sheet}!{cell}.")
        seen.add(key)
        has_value = "value" in edit
        has_formula = "formula" in edit
        if has_value == has_formula:
            raise ValueError(f"Edit {index} must contain exactly one of 'value' or 'formula'.")
        if has_value:
            value = edit["value"]
            if value is not None and not isinstance(value, (str, bool, int, float)):
                raise ValueError(f"Edit {index} value must be text, a number, a boolean, or null.")
            if isinstance(value, float) and not math.isfinite(value):
                raise ValueError(f"Edit {index} cannot write NaN or infinity into a cell.")
            if isinstance(value, str) and (len(value) > MAX_WORKBOOK_CELL_TEXT or value.startswith("=")):
                raise ValueError(f"Edit {index} text exceeds Excel's cell limit or looks like a formula; use the formula field explicitly.")
        if has_formula:
            formula = edit["formula"]
            if not isinstance(formula, str) or not formula.startswith("=") or len(formula) > MAX_WORKBOOK_CELL_TEXT:
                raise ValueError(f"Edit {index} formula must start with '=' and fit within Excel's cell limit.")
            if DANGEROUS_FORMULA_FUNCTIONS.search(formula) or "[" in formula or "]" in formula or "|" in formula:
                raise PermissionError(f"Edit {index} formula contains a blocked external or execution-capable reference.")
        if "number_format" in edit:
            number_format = edit["number_format"]
            if not isinstance(number_format, str) or len(number_format) > 255:
                raise ValueError(f"Edit {index} number format must be text of at most 255 characters.")


def propose_workbook_edits(path: str, edits: List[Dict[str, Any]], root_dir: Path) -> WorkbookProposal:
    """Stage cell updates in memory and return a semantic diff; never writes the target."""
    try:
        from openpyxl import Workbook, load_workbook
        from openpyxl.utils.cell import coordinate_to_tuple
    except ImportError as exc:
        raise AttachmentError("XLSX editing requires the optional 'documents' extra (openpyxl).") from exc
    _validate_edits(edits)
    root = root_dir.resolve(strict=True)
    target = _safe_xlsx_target(path, root)
    created = not target.exists()
    original_bytes = b""
    original_digest = None
    original_parts = set()
    if not created:
        if not target.is_file():
            raise PermissionError(f"Workbook target is not a regular file: {path}")
        original_bytes = read_validated_file_bytes(
            target,
            root,
            max_file_bytes=MAX_WORKBOOK_BYTES,
        )
        original_digest = sha256(original_bytes).hexdigest()
        try:
            with zipfile.ZipFile(io.BytesIO(original_bytes)) as archive:
                infos = archive.infolist()
                if len(infos) > 10_000 or sum(item.file_size for item in infos) > 100 * 1024 * 1024:
                    raise ValueError("Workbook expands beyond the safe archive inspection limits.")
                original_parts = set(archive.namelist())
                external_relationships = []
                for info in infos:
                    if not info.filename.endswith(".rels"):
                        continue
                    if info.file_size > 1024 * 1024:
                        raise ValueError("Workbook relationship metadata exceeds the safe inspection limit.")
                    try:
                        relationship_xml = ElementTree.fromstring(archive.read(info))
                    except ElementTree.ParseError as exc:
                        raise AttachmentError("Workbook contains malformed relationship metadata.") from exc
                    for relationship in relationship_xml:
                        if relationship.attrib.get("TargetMode", "").casefold() == "external":
                            external_relationships.append(info.filename)
                if external_relationships:
                    raise PermissionError(
                        "This workbook contains external relationships (such as linked files or hyperlinks) that this writer "
                        "cannot safely preserve; the file was not staged."
                    )
        except zipfile.BadZipFile as exc:
            raise AttachmentError("The target is not a valid XLSX archive.") from exc
        protected_parts = [
            name for name in original_parts
            if any(name == part or name.startswith(part) for part in PROTECTED_XLSX_PARTS)
        ]
        if protected_parts:
            raise PermissionError(
                "This workbook contains macros, external data, pivots, or controls that this writer cannot safely preserve; "
                "the file was not staged."
            )
        try:
            workbook = load_workbook(io.BytesIO(original_bytes), data_only=False, read_only=False, keep_links=True)
        except Exception as exc:
            raise AttachmentError("Could not load this workbook for a structure-preserving edit.") from exc
    else:
        workbook = Workbook()
        workbook.remove(workbook.active)

    changes = []
    formula_edits = 0
    original_sheetnames = list(workbook.sheetnames)
    try:
        for edit in edits:
            sheet_name = edit["sheet"].strip()
            existing_sheet = next(
                (name for name in workbook.sheetnames if name.casefold() == sheet_name.casefold()),
                None,
            )
            sheet = workbook[existing_sheet] if existing_sheet else workbook.create_sheet(sheet_name)
            row, column = coordinate_to_tuple(edit["cell"].upper())
            if row > 1_048_576 or column > 16_384:
                raise ValueError(f"Cell address exceeds Excel worksheet bounds: {sheet.title}!{edit['cell']}.")
            cell = sheet.cell(row=row, column=column)
            before = cell.value
            old_format = cell.number_format
            value = edit["formula"] if "formula" in edit else edit["value"]
            cell.value = value
            if "number_format" in edit:
                cell.number_format = edit["number_format"]
            after_format = cell.number_format
            label = f"{sheet.title}!{cell.coordinate}: {_display_value(before)} → {_display_value(value)}"
            if after_format != old_format:
                label += f" · number format {old_format!r} → {after_format!r}"
            changes.append(label)
            formula_edits += int("formula" in edit)
        if formula_edits:
            calculation = getattr(workbook, "calculation", None)
            if calculation is not None:
                calculation.fullCalcOnLoad = True
                calculation.forceFullCalc = True
                calculation.calcMode = "auto"
        output = io.BytesIO()
        workbook.save(output)
        output_bytes = output.getvalue()
    finally:
        workbook.close()
    if len(output_bytes) > MAX_WORKBOOK_BYTES:
        raise ValueError(f"Edited workbook exceeds the {MAX_WORKBOOK_BYTES:,}-byte output limit.")
    if not created:
        with zipfile.ZipFile(io.BytesIO(output_bytes)) as archive:
            output_parts = set(archive.namelist())
        important = tuple(PROTECTED_XLSX_PARTS) + PRESERVED_DRAWING_PARTS
        lost = [
            name for name in original_parts
            if any(name == prefix or name.startswith(prefix) for prefix in important)
            and name not in output_parts
        ]
        if lost:
            raise PermissionError(
                "The workbook library could not preserve one or more charts, drawings, images, pivots, or external objects; "
                "the edit was not staged."
            )
    warnings = [
        "Only requested cell values, formulas, and number formats are edited; workbook logic is not recalculated here."
    ]
    if formula_edits:
        warnings.append("Formula values are not calculated here; Excel or another spreadsheet application must recalculate them when the file opens.")
    verification = None
    try:
        verification = load_workbook(io.BytesIO(output_bytes), data_only=False, read_only=False, keep_links=True)
        final_sheetnames = verification.sheetnames
        for edit in edits:
            sheet_name = next(name for name in final_sheetnames if name.casefold() == edit["sheet"].casefold())
            expected = edit["formula"] if "formula" in edit else edit["value"]
            if verification[sheet_name][edit["cell"].upper()].value != expected:
                raise AttachmentError(f"Workbook verification failed for {sheet_name}!{edit['cell']}.")
    except AttachmentError:
        raise
    except Exception as exc:
        raise AttachmentError("The staged workbook could not be reopened and verified.") from exc
    finally:
        if verification is not None:
            verification.close()
    if not set(original_sheetnames).issubset(set(final_sheetnames)):
        raise AttachmentError("The workbook writer did not preserve all original worksheet names.")
    return WorkbookProposal(
        target_path=target,
        root_dir=root,
        original_sha256=original_digest,
        output_bytes=output_bytes,
        changes=changes,
        warnings=warnings,
        created=created,
    )


def _display_value(value: Any) -> str:
    if value is None:
        return "<blank>"
    rendered = repr(value)
    return rendered if len(rendered) <= 160 else rendered[:157] + "..."


def apply_workbook_proposal(proposal: WorkbookProposal) -> Path:
    """Apply one approved workbook proposal atomically after rechecking its snapshot."""
    target = DiffEngine.validate_safe_path(proposal.target_path, proposal.root_dir)
    if target != proposal.target_path:
        raise RuntimeError("Workbook target path changed after review.")
    if target.exists():
        if proposal.created or not target.is_file():
            raise RuntimeError(f"Workbook appeared or changed type after review: {target}")
        current = read_validated_file_bytes(
            target,
            proposal.root_dir,
            max_file_bytes=MAX_WORKBOOK_BYTES,
        )
        if sha256(current).hexdigest() != proposal.original_sha256:
            raise RuntimeError(f"Workbook changed after review; preserving newer contents: {target}")
    elif not proposal.created:
        raise RuntimeError(f"Reviewed workbook was removed before application: {target}")

    missing_directories = []
    parent = target.parent
    while parent != proposal.root_dir and not parent.exists():
        missing_directories.append(parent)
        parent = parent.parent
    if not parent.is_dir():
        raise PermissionError(f"Workbook parent is not a directory: {parent}")
    created_directories = []
    backup_path: Optional[Path] = None
    temp_path: Optional[Path] = None
    try:
        for directory in reversed(missing_directories):
            try:
                directory.mkdir()
            except FileExistsError:
                if not directory.is_dir():
                    raise PermissionError(f"Workbook parent is not a directory: {directory}")
            else:
                created_directories.append(directory)
        if target.exists():
            backup_fd, backup_name = tempfile.mkstemp(prefix="brahmastra_xlsx_backup_")
            with os.fdopen(backup_fd, "wb") as backup:
                backup.write(current)
                backup.flush()
                os.fsync(backup.fileno())
            backup_path = Path(backup_name)
        fd, name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=target.parent)
        temp_path = Path(name)
        with os.fdopen(fd, "wb") as output:
            output.write(proposal.output_bytes)
            output.flush()
            os.fsync(output.fileno())
        if target.exists():
            shutil.copystat(target, temp_path)
        if DiffEngine.validate_safe_path(proposal.target_path, proposal.root_dir) != target:
            raise RuntimeError("Workbook target path changed during application.")
        if target.exists():
            latest = read_validated_file_bytes(
                target,
                proposal.root_dir,
                max_file_bytes=MAX_WORKBOOK_BYTES,
            )
            if proposal.created or sha256(latest).hexdigest() != proposal.original_sha256:
                raise RuntimeError(f"Workbook changed while the approved output was staged: {target}")
        elif not proposal.created:
            raise RuntimeError(f"Workbook was removed while the approved output was staged: {target}")
        temp_path.replace(target)
    except Exception:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
        if backup_path is not None:
            backup_path.unlink(missing_ok=True)
        for directory in reversed(created_directories):
            try:
                directory.rmdir()
            except OSError:
                pass
        raise
    proposal.backup_path = backup_path
    return target


def summarize_workbook_proposal(proposal: WorkbookProposal) -> str:
    body = "\n".join(proposal.changes)
    if proposal.warnings:
        body += "\n\n" + "\n".join(f"Warning: {warning}" for warning in proposal.warnings)
    if len(body) > MAX_WORKBOOK_REVIEW_CHARS:
        body = body[:MAX_WORKBOOK_REVIEW_CHARS] + "\n[Review summary truncated]"
    return body
