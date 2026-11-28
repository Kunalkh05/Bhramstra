"""Create-only structured DOCX proposals with semantic review and safe apply."""

from dataclasses import dataclass
import io
import os
from pathlib import Path
import tempfile
from typing import Any, Dict, List, Optional

from brahmastra.application.use_cases.context_use_cases import AttachmentError, read_validated_file_bytes
from brahmastra.domain.patch.diff_engine import DiffEngine


MAX_DOCX_BYTES = 20 * 1024 * 1024
MAX_DOCX_BLOCKS = 100
MAX_DOCX_TEXT_CHARS = 30_000
MAX_DOCX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_DOCX_TOTAL_IMAGE_BYTES = 15 * 1024 * 1024
MAX_DOCX_IMAGE_PIXELS = 25_000_000
MAX_TABLE_ROWS = 100
MAX_TABLE_COLUMNS = 30
MAX_CELL_TEXT_CHARS = 8_000


@dataclass
class DocxProposal:
    target_path: Path
    root_dir: Path
    output_bytes: bytes
    changes: List[str]
    title: str
    created: bool = True


def _validate_docx_blocks(title: str, blocks: List[Dict[str, Any]]) -> None:
    if not isinstance(title, str) or len(title) > 500:
        raise ValueError("Document title must be text of at most 500 characters.")
    if not isinstance(blocks, list) or not blocks or len(blocks) > MAX_DOCX_BLOCKS:
        raise ValueError(f"Provide between 1 and {MAX_DOCX_BLOCKS} document blocks.")
    total_text = len(title)
    for index, block in enumerate(blocks, start=1):
        if not isinstance(block, dict) or set(block) - {"type", "text", "level", "rows", "path", "width_inches"}:
            raise ValueError(f"Document block {index} has unsupported fields.")
        kind = block.get("type")
        if kind in {"paragraph", "bullet", "numbered"}:
            if set(block) != {"type", "text"}:
                raise ValueError(f"Document block {index} requires only type and text fields.")
            text = block.get("text")
            if not isinstance(text, str) or len(text) > MAX_CELL_TEXT_CHARS:
                raise ValueError(f"Document block {index} needs text of at most {MAX_CELL_TEXT_CHARS} characters.")
            total_text += len(text)
        elif kind == "heading":
            if set(block) not in ({"type", "text"}, {"type", "text", "level"}):
                raise ValueError(f"Heading block {index} requires text and an optional level.")
            text = block.get("text")
            level = block.get("level", 1)
            if not isinstance(text, str) or len(text) > MAX_CELL_TEXT_CHARS or type(level) is not int or level not in (1, 2, 3):
                raise ValueError(f"Heading block {index} needs text and a level from 1 to 3.")
            total_text += len(text)
        elif kind == "table":
            if set(block) != {"type", "rows"}:
                raise ValueError(f"Table block {index} requires only type and rows fields.")
            rows = block.get("rows")
            if not isinstance(rows, list) or not rows or len(rows) > MAX_TABLE_ROWS:
                raise ValueError(f"Table block {index} must have 1–{MAX_TABLE_ROWS} rows.")
            if any(not isinstance(row, list) or not row or len(row) > MAX_TABLE_COLUMNS for row in rows):
                raise ValueError(f"Table block {index} rows must have 1–{MAX_TABLE_COLUMNS} cells.")
            for row in rows:
                for cell in row:
                    if not isinstance(cell, str) or len(cell) > MAX_CELL_TEXT_CHARS:
                        raise ValueError(f"Table block {index} cells must be text under {MAX_CELL_TEXT_CHARS} characters.")
                    total_text += len(cell)
        elif kind == "page_break":
            if set(block) != {"type"}:
                raise ValueError(f"Page-break block {index} accepts only the type field.")
        elif kind == "image":
            if set(block) not in ({"type", "path"}, {"type", "path", "width_inches"}):
                raise ValueError(f"Image block {index} requires a project path and optional width.")
            image_path = block.get("path")
            width_inches = block.get("width_inches", 6.0)
            if not isinstance(image_path, str) or not image_path.strip() or len(image_path) > 1_024:
                raise ValueError(f"Image block {index} needs a project-relative image path.")
            if isinstance(width_inches, bool) or not isinstance(width_inches, (int, float)) or not 0.5 <= width_inches <= 7.5:
                raise ValueError(f"Image block {index} width must be between 0.5 and 7.5 inches.")
        else:
            raise ValueError(f"Document block {index} has unsupported type: {kind!r}.")
    if total_text > MAX_DOCX_TEXT_CHARS:
        raise ValueError(f"Document text exceeds the {MAX_DOCX_TEXT_CHARS:,}-character limit.")


def propose_docx_document(
    path: str,
    title: str,
    blocks: List[Dict[str, Any]],
    root_dir: Path,
) -> DocxProposal:
    """Build and verify a new DOCX in memory; never overwrite an existing file."""
    try:
        from docx import Document
        from docx.shared import Inches
    except ImportError as exc:
        raise AttachmentError("DOCX creation requires the optional 'documents' extra (python-docx).") from exc
    _validate_docx_blocks(title, blocks)
    root = root_dir.resolve(strict=True)
    target_path = Path(path)
    if target_path.suffix.lower() != ".docx":
        raise AttachmentError("Structured document creation currently supports .docx output only.")
    target = DiffEngine.validate_safe_path(target_path, root)
    if target.exists():
        raise FileExistsError(f"DOCX creation is create-only; target already exists: {target}")

    prepared_images = {}
    total_image_bytes = 0
    for block in blocks:
        if block["type"] != "image":
            continue
        image_path = Path(block["path"])
        if image_path.is_absolute() or ".." in image_path.parts:
            raise PermissionError("DOCX images must use a project-relative path without parent traversal.")
        image_target = DiffEngine.validate_safe_path(image_path, root)
        if image_target.suffix.lower() not in {".png", ".jpg", ".jpeg"} or not image_target.is_file():
            raise AttachmentError("DOCX image blocks accept existing PNG or JPEG files inside the project.")
        image_bytes = read_validated_file_bytes(
            image_target,
            root,
            max_file_bytes=MAX_DOCX_IMAGE_BYTES,
        )
        total_image_bytes += len(image_bytes)
        if total_image_bytes > MAX_DOCX_TOTAL_IMAGE_BYTES:
            raise ValueError(f"DOCX images exceed the {MAX_DOCX_TOTAL_IMAGE_BYTES:,}-byte total limit.")
        try:
            from PIL import Image
            with Image.open(io.BytesIO(image_bytes)) as image:
                if image.format not in {"PNG", "JPEG"} or image.width * image.height > MAX_DOCX_IMAGE_PIXELS:
                    raise ValueError("DOCX images must be PNG/JPEG and at most 25 megapixels.")
                image_dimensions = (image.width, image.height)
                image.verify()
        except ImportError as exc:
            raise AttachmentError("DOCX image support requires the optional 'documents' extra (Pillow).") from exc
        except Exception as exc:
            if isinstance(exc, ValueError) and str(exc).startswith("DOCX images"):
                raise
            raise AttachmentError(f"Could not validate DOCX image: {image_path.as_posix()}") from exc
        prepared_images[id(block)] = (image_target, image_bytes, image_dimensions)

    document = Document()
    if title.strip():
        document.add_heading(title.strip(), level=0)
    changes = [f"Title: {title.strip()}" if title.strip() else "Created a new Word document"]
    for block in blocks:
        kind = block["type"]
        if kind == "paragraph":
            document.add_paragraph(block["text"])
            changes.append(f"Paragraph: {block['text']}")
        elif kind == "heading":
            document.add_heading(block["text"], level=block.get("level", 1))
            changes.append(f"Heading {block.get('level', 1)}: {block['text']}")
        elif kind == "bullet":
            document.add_paragraph(block["text"], style="List Bullet")
            changes.append(f"Bullet: {block['text']}")
        elif kind == "numbered":
            document.add_paragraph(block["text"], style="List Number")
            changes.append(f"Numbered item: {block['text']}")
        elif kind == "table":
            rows = block["rows"]
            columns = max(len(row) for row in rows)
            table = document.add_table(rows=len(rows), cols=columns)
            table.style = "Table Grid"
            for row_index, row in enumerate(rows):
                for column_index, value in enumerate(row):
                    table.cell(row_index, column_index).text = value
            changes.append(f"Table: {len(rows)} row(s), {columns} column(s)")
            changes.extend("  |  ".join(row) for row in rows)
        elif kind == "page_break":
            document.add_page_break()
            changes.append("Page break")
        elif kind == "image":
            image_target, image_bytes, image_dimensions = prepared_images[id(block)]
            document.add_picture(
                io.BytesIO(image_bytes),
                width=Inches(block.get("width_inches", 6.0)),
            )
            changes.append(
                f"Image: {image_target.relative_to(root).as_posix()} "
                f"({image_dimensions[0]}×{image_dimensions[1]} px, {len(image_bytes):,} bytes)"
            )

    output = io.BytesIO()
    document.save(output)
    output_bytes = output.getvalue()
    if len(output_bytes) > MAX_DOCX_BYTES:
        raise ValueError(f"Generated DOCX exceeds the {MAX_DOCX_BYTES:,}-byte output limit.")

    try:
        verified = Document(io.BytesIO(output_bytes))
        visible_text = "\n".join(paragraph.text for paragraph in verified.paragraphs)
        expected_table_index = 0
        expected_image_count = sum(block["type"] == "image" for block in blocks)
        if len(verified.inline_shapes) != expected_image_count:
            raise AttachmentError("Generated DOCX verification failed for embedded images.")
        for block in blocks:
            if block["type"] in {"paragraph", "heading", "bullet", "numbered"} and block["text"] not in visible_text:
                raise AttachmentError("Generated DOCX verification failed for a text block.")
            if block["type"] == "table":
                if expected_table_index >= len(verified.tables):
                    raise AttachmentError("Generated DOCX verification failed for a table.")
                table = verified.tables[expected_table_index]
                for row_index, row in enumerate(block["rows"]):
                    for column_index, expected in enumerate(row):
                        if table.cell(row_index, column_index).text != expected:
                            raise AttachmentError("Generated DOCX verification failed for a table cell.")
                expected_table_index += 1
    except AttachmentError:
        raise
    except Exception as exc:
        raise AttachmentError("Generated DOCX could not be reopened and verified.") from exc
    return DocxProposal(target, root, output_bytes, changes, title.strip())


def apply_docx_proposal(proposal: DocxProposal) -> Path:
    """Atomically create the reviewed DOCX only if the destination stays absent."""
    target = DiffEngine.validate_safe_path(proposal.target_path, proposal.root_dir)
    if target != proposal.target_path:
        raise RuntimeError("DOCX target path changed after review.")
    if target.exists():
        raise FileExistsError(f"DOCX target appeared after review; preserving existing file: {target}")

    missing_directories = []
    parent = target.parent
    while parent != proposal.root_dir and not parent.exists():
        missing_directories.append(parent)
        parent = parent.parent
    if not parent.is_dir():
        raise PermissionError(f"DOCX parent is not a directory: {parent}")
    created_directories = []
    temp_path: Optional[Path] = None
    try:
        for directory in reversed(missing_directories):
            try:
                directory.mkdir()
            except FileExistsError:
                if not directory.is_dir():
                    raise PermissionError(f"DOCX parent is not a directory: {directory}")
            else:
                created_directories.append(directory)
        fd, name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=target.parent)
        temp_path = Path(name)
        with os.fdopen(fd, "wb") as output:
            output.write(proposal.output_bytes)
            output.flush()
            os.fsync(output.fileno())
        if DiffEngine.validate_safe_path(proposal.target_path, proposal.root_dir) != target:
            raise RuntimeError("DOCX target path changed during application.")
        os.link(temp_path, target)
        temp_path.unlink()
    except Exception:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
        for directory in reversed(created_directories):
            try:
                directory.rmdir()
            except OSError:
                pass
        raise
    return target
