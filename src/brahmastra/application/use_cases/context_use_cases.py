"""Safe, local-first ingestion of files referenced by a project task.

This module separates file reading from model transport. Extracted text can be
used by text-only adapters; binary media is returned as a typed payload and must
pass through a provider serializer and model route that support its modality.
"""

from dataclasses import dataclass, field
import base64
from pathlib import Path
import csv
import io
import json
import mimetypes
import re
import os
import stat
import zipfile
from typing import Callable, Dict, Iterable, List, Optional
import xml.etree.ElementTree as ET


DEFAULT_MAX_FILE_BYTES = 20 * 1024 * 1024
DEFAULT_MAX_EXTRACTED_CHARS = 100_000
TEXT_EXTENSIONS = {
    ".txt", ".md", ".rst", ".json", ".yaml", ".yml", ".toml", ".ini",
    ".py", ".pyi", ".js", ".jsx", ".ts", ".tsx", ".go", ".rs", ".java",
    ".mjs", ".cjs", ".vue", ".svelte", ".ipynb", ".proto", ".properties",
    ".conf", ".lock", ".kt", ".c", ".h", ".cpp", ".hpp", ".cs", ".sh", ".sql", ".html",
    ".css", ".scss", ".xml", ".svg", ".log", ".diff", ".patch",
}
BLOCKED_PARTS = {
    ".git", ".brahmastra", "__pycache__", "node_modules", ".venv", "venv",
    ".aws", ".ssh", ".secrets", "credentials", "secrets", ".next", "dist",
    "build", "target", ".cache", ".pytest_cache", ".mypy_cache", ".ruff_cache",
    "coverage", "vendor",
}
BLOCKED_SUFFIXES = {
    ".env", ".db", ".sqlite", ".sqlite3", ".key", ".pem", ".p12", ".pfx",
    ".crt", ".cer", ".der",
}
BLOCKED_SECRET_NAMES = {
    ".npmrc", ".pypirc", ".netrc", ".git-credentials", "id_rsa",
    "id_ed25519", "authorized_keys", "known_hosts",
}
MAX_DIRECTORY_ENTRIES = 500
MAX_DIRECTORY_DEPTH = 8
MAX_ARCHIVE_UNCOMPRESSED_BYTES = 100 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 10_000
MAX_PDF_PAGES = 500
MAX_EMBEDDED_IMAGES_PER_DOCUMENT = 12
MAX_EMBEDDED_IMAGE_BYTES_PER_DOCUMENT = 8 * 1024 * 1024
MAX_EMBEDDED_IMAGE_BYTES = 4 * 1024 * 1024
VIDEO_MIME_BY_SUFFIX = {
    ".mp4": "video/mp4",
    ".mpeg": "video/mpeg",
    ".mov": "video/mov",
    ".webm": "video/webm",
}


class AttachmentError(ValueError):
    """An attachment cannot safely or honestly be processed."""


def _validate_archive_limits(archive: zipfile.ZipFile, label: str) -> None:
    infos = archive.infolist()
    if len(infos) > MAX_ARCHIVE_ENTRIES:
        raise AttachmentError(f"{label} contains too many archive entries to inspect safely.")
    expanded_bytes = sum(info.file_size for info in infos)
    if expanded_bytes > MAX_ARCHIVE_UNCOMPRESSED_BYTES:
        raise AttachmentError(
            f"{label} expands to {expanded_bytes:,} bytes; the extraction limit is "
            f"{MAX_ARCHIVE_UNCOMPRESSED_BYTES:,} bytes."
        )


def is_sensitive_filename(name: str) -> bool:
    """Conservatively reject common credential file names and labels."""
    lowered = name.lower()
    if lowered.startswith(".env") or lowered in BLOCKED_SECRET_NAMES:
        return True
    sensitive_tokens = {"credential", "credentials", "secret", "secrets", "password", "token", "apikey"}
    tokens = set(re.split(r"[^a-z0-9]+", lowered))
    return bool(tokens & sensitive_tokens) or "api_key" in lowered or "private_key" in lowered


@dataclass(frozen=True)
class EmbeddedImage:
    """A bounded raster image extracted from an office document archive."""

    source_name: str
    media_type: str
    size_bytes: int
    data_base64: str


@dataclass(frozen=True)
class IngestedFile:
    """A bounded file input and its source-labeled text or typed media view."""

    path: Path
    media_type: str
    size_bytes: int
    modality: str
    text: Optional[str]
    note: Optional[str] = None
    data_base64: Optional[str] = None
    embedded_images: List[EmbeddedImage] = field(default_factory=list)


FileProcessor = Callable[[bytes, Path, str, int], IngestedFile]
_CUSTOM_FILE_PROCESSORS: Dict[str, FileProcessor] = {}
_BUILTIN_PROCESSOR_SUFFIXES = TEXT_EXTENSIONS | {
    ".csv", ".pdf", ".docx", ".pptx", ".xlsx", ".xlsm",
    ".png", ".jpg", ".jpeg", ".webp", ".gif",
    ".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac", ".opus",
    ".mp4", ".mpeg", ".mov", ".webm", ".avi",
}


def register_file_processor(suffixes: Iterable[str], processor: FileProcessor) -> None:
    """Register an in-process reader for additional file extensions.

    Readers receive bounded bytes from a validated regular file, its source
    label, MIME type, and extraction character budget. Built-in formats cannot
    be shadowed. Returned content is checked so extensions cannot relabel
    another source or exceed the extraction budget.
    This is an explicit code-level extension point, not automatic plugin loading.
    """
    normalized = {suffix.lower() if suffix.startswith(".") else f".{suffix.lower()}" for suffix in suffixes}
    if not normalized:
        raise ValueError("A file processor must declare at least one suffix.")
    if any(not re.fullmatch(r"\.[a-z0-9][a-z0-9._+-]*", suffix) for suffix in normalized):
        raise ValueError("File processor suffixes must be simple extensions such as '.rtf'.")
    conflicts = normalized & _BUILTIN_PROCESSOR_SUFFIXES
    if conflicts:
        raise ValueError(f"Cannot replace built-in file processors: {', '.join(sorted(conflicts))}")
    duplicates = normalized & _CUSTOM_FILE_PROCESSORS.keys()
    if duplicates:
        raise ValueError(f"A file processor is already registered for: {', '.join(sorted(duplicates))}")
    if not callable(processor):
        raise TypeError("A file processor must be callable.")
    _CUSTOM_FILE_PROCESSORS.update({suffix: processor for suffix in normalized})


def _run_custom_processor(
    suffix: str,
    candidate: Path,
    relative: Path,
    media_type: str,
    size: int,
    max_extracted_chars: int,
    max_file_bytes: int,
) -> Optional[IngestedFile]:
    processor = _CUSTOM_FILE_PROCESSORS.get(suffix)
    if processor is None:
        return None
    try:
        result = processor(
            _read_bounded_file(candidate, max_file_bytes),
            relative,
            media_type,
            max_extracted_chars,
        )
    except AttachmentError:
        raise
    except Exception as exc:
        raise AttachmentError(f"A registered reader failed while processing {relative}.") from exc
    if not isinstance(result, IngestedFile):
        raise AttachmentError(f"A registered reader returned an invalid result for {relative}.")
    if result.path != relative or result.size_bytes != size or not result.media_type:
        raise AttachmentError(f"A registered reader returned inconsistent source metadata for {relative}.")
    if result.text is not None and len(result.text) > max_extracted_chars:
        raise AttachmentError(f"A registered reader exceeded the extraction limit for {relative}.")
    if result.data_base64 is not None:
        try:
            decoded_size = len(base64.b64decode(result.data_base64, validate=True))
        except (ValueError, TypeError) as exc:
            raise AttachmentError(f"A registered reader returned invalid encoded media for {relative}.") from exc
        if decoded_size > max_file_bytes:
            raise AttachmentError(f"A registered reader exceeded the media limit for {relative}.")
    for image in result.embedded_images:
        if image.media_type not in {"image/png", "image/jpeg", "image/webp", "image/gif"}:
            raise AttachmentError(f"A registered reader returned an unsupported embedded image for {relative}.")
        try:
            decoded_size = len(base64.b64decode(image.data_base64, validate=True))
        except (ValueError, TypeError) as exc:
            raise AttachmentError(f"A registered reader returned invalid embedded image data for {relative}.") from exc
        if decoded_size != image.size_bytes or decoded_size > MAX_EMBEDDED_IMAGE_BYTES:
            raise AttachmentError(f"A registered reader exceeded the embedded image limit for {relative}.")
    if (
        len(result.embedded_images) > MAX_EMBEDDED_IMAGES_PER_DOCUMENT
        or sum(image.size_bytes for image in result.embedded_images) > MAX_EMBEDDED_IMAGE_BYTES_PER_DOCUMENT
    ):
        raise AttachmentError(f"A registered reader exceeded the embedded image budget for {relative}.")
    if not result.modality:
        raise AttachmentError(f"A registered reader did not declare a modality for {relative}.")
    return result


def _validated_path(
    path: Path,
    project_root: Path,
    max_file_bytes: int,
    *,
    allow_external: bool = False,
) -> tuple[Path, Path]:
    root = project_root.resolve(strict=True)
    candidate = (root / path).resolve(strict=True) if not path.is_absolute() else path.resolve(strict=True)
    try:
        relative = candidate.relative_to(root)
    except ValueError as exc:
        if not allow_external:
            raise AttachmentError(f"File is outside the active project: {path}") from exc
        relative = candidate
    if not candidate.is_file():
        raise AttachmentError(f"Expected a regular file: {relative}")
    if any(part.lower() in BLOCKED_PARTS or is_sensitive_filename(part) for part in relative.parts):
        raise AttachmentError(f"Files inside protected directories cannot be attached: {relative}")
    if is_sensitive_filename(candidate.name) or candidate.suffix.lower() in BLOCKED_SUFFIXES:
        raise AttachmentError(f"Protected credential/configuration files cannot be attached: {relative}")
    size = candidate.stat().st_size
    if size > max_file_bytes:
        raise AttachmentError(
            f"File is {size:,} bytes; attachment limit is {max_file_bytes:,} bytes: {relative}"
        )
    return candidate, relative


def _read_bounded_file(path: Path, max_bytes: int) -> bytes:
    """Read a regular file with a hard byte cap, including against growth races."""
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(path, flags)
        with os.fdopen(descriptor, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise AttachmentError(f"Expected a regular file: {path}")
            data = stream.read(max_bytes + 1)
    except AttachmentError:
        raise
    except OSError as exc:
        raise AttachmentError(f"Could not safely read attachment: {path}") from exc
    if len(data) > max_bytes:
        raise AttachmentError(
            f"File grew beyond the {max_bytes:,}-byte attachment limit while being read: {path}"
        )
    return data


def read_validated_file_bytes(
    path: Path,
    project_root: Path,
    *,
    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
    allow_external: bool = False,
) -> bytes:
    """Revalidate and safely read bounded bytes for a local media transform."""
    candidate, _relative = _validated_path(
        path, project_root, max_file_bytes, allow_external=allow_external
    )
    return _read_bounded_file(candidate, max_file_bytes)


def _extract_embedded_images(
    archive: zipfile.ZipFile,
    media_prefix: str,
    document_label: str,
) -> tuple[List[EmbeddedImage], Optional[str]]:
    """Extract a bounded number of raster images; report objects omitted by limits."""
    images: List[EmbeddedImage] = []
    used_bytes = 0
    omitted = 0
    image_suffixes = {
        ".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".tif", ".tiff",
        ".bmp", ".emf", ".wmf",
    }
    media_members = sorted(
        (
            info for info in archive.infolist()
            if info.filename.startswith(media_prefix)
            and Path(info.filename).suffix.lower() in image_suffixes
            and not info.is_dir()
        ),
        key=lambda info: info.filename,
    )
    for info in media_members:
        media_type = mimetypes.guess_type(info.filename)[0]
        if media_type not in {"image/png", "image/jpeg", "image/webp", "image/gif"}:
            omitted += 1
            continue
        if (
            len(images) >= MAX_EMBEDDED_IMAGES_PER_DOCUMENT
            or info.file_size > MAX_EMBEDDED_IMAGE_BYTES
            or used_bytes + info.file_size > MAX_EMBEDDED_IMAGE_BYTES_PER_DOCUMENT
        ):
            omitted += 1
            continue
        try:
            raw = archive.read(info)
        except (OSError, RuntimeError, zipfile.BadZipFile) as exc:
            raise AttachmentError(f"Could not read embedded image {info.filename} from {document_label}.") from exc
        if len(raw) != info.file_size:
            raise AttachmentError(f"Embedded image size changed while reading {document_label}.")
        signatures = {
            "image/png": raw.startswith(b"\x89PNG\r\n\x1a\n"),
            "image/jpeg": raw.startswith(b"\xff\xd8\xff"),
            "image/gif": raw.startswith((b"GIF87a", b"GIF89a")),
            "image/webp": len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP",
        }
        if not signatures.get(media_type, False):
            omitted += 1
            continue
        images.append(
            EmbeddedImage(
                source_name=Path(info.filename).name,
                media_type=media_type,
                size_bytes=len(raw),
                data_base64=base64.b64encode(raw).decode("ascii"),
            )
        )
        used_bytes += len(raw)
    note = (
        f"{omitted} embedded image or vector object(s) were not attached because their format or size exceeds the supported limit."
        if omitted else None
    )
    return images, note


def _extract_docx(data: bytes, max_chars: int) -> tuple[str, List[EmbeddedImage], Optional[str]]:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        _validate_archive_limits(archive, "DOCX document")
        embedded_images, media_note = _extract_embedded_images(archive, "word/media/", "DOCX document")
        names = archive.namelist()
        xml_names = [name for name in names if name == "word/document.xml" or name.startswith("word/header") or name.startswith("word/footer")]
        output = []
        total = 0
        for name in xml_names:
            if archive.getinfo(name).file_size > DEFAULT_MAX_EXTRACTED_CHARS * 20:
                raise AttachmentError("DOCX XML part exceeds the extraction safety limit.")
            root = ET.fromstring(archive.read(name))
            part_blocks = []
            body = root.find(".//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}body")
            if body is not None:
                for block in body:
                    if block.tag.endswith("}p"):
                        text = "".join(node.text or "" for node in block.iter() if node.tag.endswith("}t")).strip()
                        if not text:
                            continue
                        style = block.find("./{http://schemas.openxmlformats.org/wordprocessingml/2006/main}pPr/"
                                          "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}pStyle")
                        style_id = style.attrib.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}val", "") if style is not None else ""
                        label = f"[{style_id}] " if style_id.lower().startswith("heading") else ""
                        part_blocks.append(label + text)
                    elif block.tag.endswith("}tbl"):
                        rows = []
                        for row in block:
                            if not row.tag.endswith("}tr"):
                                continue
                            cells = []
                            for cell in row:
                                if cell.tag.endswith("}tc"):
                                    cells.append(" ".join(
                                        node.text or "" for node in cell.iter() if node.tag.endswith("}t")
                                    ).strip())
                            rows.append(" | ".join(cells))
                        if rows:
                            part_blocks.append("[Table]\n" + "\n".join(rows))
            else:
                part_blocks.extend(node.text or "" for node in root.iter() if node.tag.endswith("}t"))
            part = "\n".join(part_blocks).strip()
            if part:
                part_name = "main document" if name == "word/document.xml" else name
                output.append(f"[{part_name}]\n{part}")
                total += len(part)
            if total > DEFAULT_MAX_EXTRACTED_CHARS:
                break
    return "\n".join(output)[:max_chars], embedded_images, media_note


def _extract_pptx(data: bytes, max_chars: int) -> tuple[str, List[EmbeddedImage], Optional[str]]:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        _validate_archive_limits(archive, "PPTX presentation")
        embedded_images, media_note = _extract_embedded_images(archive, "ppt/media/", "PPTX presentation")
        slide_names = [
            name for name in archive.namelist()
            if re.fullmatch(r"ppt/slides/slide\d+\.xml", name)
        ]
        slide_names.sort(key=lambda name: int(re.search(r"slide(\d+)", name).group(1)))
        output = []
        used = 0
        for number, name in enumerate(slide_names, start=1):
            if archive.getinfo(name).file_size > max_chars * 20:
                raise AttachmentError(f"Slide {number} XML exceeds the extraction safety limit.")
            root = ET.fromstring(archive.read(name))
            texts = [node.text or "" for node in root.iter() if node.tag.endswith("}t")]
            block = f"[Slide {number}]\n" + " ".join(texts)
            if used + len(block) > max_chars:
                output.append("[Extraction truncated at configured character limit]")
                break
            output.append(block)
            used += len(block)
    return "\n\n".join(output), embedded_images, media_note


def _extract_xlsx(data: bytes, max_chars: int) -> tuple[str, List[EmbeddedImage], Optional[str]]:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise AttachmentError("Excel workbook reading requires the optional 'documents' extra (openpyxl).") from exc
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            _validate_archive_limits(archive, "Excel workbook")
            embedded_images, media_note = _extract_embedded_images(archive, "xl/media/", "Excel workbook")
    except zipfile.BadZipFile as exc:
            raise AttachmentError("Could not read Excel workbook: invalid archive.") from exc
    workbook = load_workbook(io.BytesIO(data), read_only=True, data_only=False)
    values_book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    rows_out = []
    used = 0
    try:
        for sheet in workbook.worksheets:
            value_sheet = values_book[sheet.title]
            sheet_heading = f"[Sheet: {sheet.title}]"
            if used + len(sheet_heading) > max_chars:
                rows_out.append("[Extraction truncated at configured character limit]")
                return "\n".join(rows_out), embedded_images, media_note
            rows_out.append(sheet_heading)
            used += len(sheet_heading)
            for row_index, row in enumerate(
                sheet.iter_rows(max_row=5_000, max_col=100), start=1
            ):
                cells = []
                nonempty = False
                for cell in row:
                    formula = cell.value
                    cached = value_sheet[cell.coordinate].value
                    if formula is None and cached is None:
                        continue
                    nonempty = True
                    if isinstance(formula, str) and formula.startswith("="):
                        rendered = f"{cell.coordinate}: formula={formula}; cached_value={cached!r}"
                        if cell.number_format and cell.number_format != "General":
                            rendered += f"; number_format={cell.number_format!r}"
                    else:
                        rendered = f"{cell.coordinate}: {formula!r}"
                        if cell.number_format and cell.number_format != "General":
                            rendered += f"; number_format={cell.number_format!r}"
                    cells.append(rendered)
                if nonempty:
                    line = f"row {row_index}: " + " | ".join(cells)
                    if used + len(line) > max_chars:
                        rows_out.append("[Extraction truncated at configured character limit]")
                        return "\n".join(rows_out), embedded_images, media_note
                    rows_out.append(line)
                    used += len(line)
    finally:
        workbook.close()
        values_book.close()
    return "\n".join(rows_out), embedded_images, media_note


def _ocr_embedded_images_locally(
    text: str,
    images: List[EmbeddedImage],
    source: str,
    max_chars: int,
) -> tuple[str, Optional[str]]:
    """OCR document images within the same text budget and keep failures explicit."""
    from brahmastra.application.use_cases.local_media_use_cases import ocr_image_bytes

    output = [text] if text else []
    used = len(text)
    unreadable = 0
    for image in images:
        if used >= max_chars:
            unreadable += 1
            continue
        recognized = ocr_image_bytes(
            base64.b64decode(image.data_base64),
            f"{source}::{image.source_name}",
            max_chars - used,
            allow_empty=True,
        )
        recognized = recognized[:max(0, max_chars - used)]
        if not recognized:
            unreadable += 1
            continue
        output.append(recognized)
        used += len(recognized)
    note = (
        f"{unreadable} embedded image(s) had no OCR text or were omitted by the text limit."
        if unreadable else None
    )
    return "\n\n".join(output), note


def ingest_file(
    path: Path,
    project_root: Path,
    *,
    max_file_bytes: int = DEFAULT_MAX_FILE_BYTES,
    max_extracted_chars: int = DEFAULT_MAX_EXTRACTED_CHARS,
    allow_external: bool = False,
    local_processing: bool = False,
) -> IngestedFile:
    """Inspect and extract one supported attachment without sending it externally.

    Relative references are constrained to the active project root. Explicit
    external paths are read-only. Binary media is returned as a typed payload;
    this function never pretends that it was understood by a text-only provider.
    """
    candidate, relative = _validated_path(
        path, project_root, max_file_bytes, allow_external=allow_external
    )
    suffix = candidate.suffix.lower()
    media_type = mimetypes.guess_type(candidate.name)[0] or "application/octet-stream"
    size = candidate.stat().st_size

    if suffix in TEXT_EXTENSIONS:
        raw = _read_bounded_file(candidate, max_file_bytes)
        text = raw.decode("utf-8-sig", errors="replace")[:max_extracted_chars]
        if suffix == ".json":
            try:
                text = json.dumps(json.loads(text), ensure_ascii=False, indent=2)
            except json.JSONDecodeError:
                pass
        return IngestedFile(relative, media_type, size, "text", text)

    if suffix == ".csv":
        raw = _read_bounded_file(candidate, max_file_bytes).decode("utf-8-sig", errors="replace")
        rows = csv.reader(io.StringIO(raw))
        lines = []
        used = 0
        for row in rows:
            line = " | ".join(row)
            if used + len(line) > max_extracted_chars:
                lines.append("[Extraction truncated at configured character limit]")
                break
            lines.append(line)
            used += len(line)
        return IngestedFile(relative, "text/csv", size, "table", "\n".join(lines))

    data = _read_bounded_file(candidate, max_file_bytes)
    if suffix == ".pdf":
        if local_processing:
            from brahmastra.application.use_cases.local_media_use_cases import ocr_pdf_bytes
            text, note = ocr_pdf_bytes(data, relative.as_posix(), max_extracted_chars)
            return IngestedFile(relative, media_type, size, "document", text, note or "PDF text extracted/OCR-processed locally; original PDF bytes will not be sent.")
        try:
            from pypdf import PdfReader
        except ImportError:
            return IngestedFile(
                relative,
                media_type,
                size,
                "pdf",
                None,
                "Local PDF text extraction is unavailable because the optional 'documents' extra is not installed. The original PDF can be sent to a PDF-capable model for provider-side parsing/OCR, which may incur charges.",
                base64.b64encode(data).decode("ascii"),
            )
        try:
            reader = PdfReader(io.BytesIO(data), strict=False)
            if reader.is_encrypted:
                raise AttachmentError(f"Encrypted PDF cannot be read without a password: {relative}")
        except AttachmentError:
            raise
        except Exception as exc:
            raise AttachmentError(f"Could not open PDF document: {relative}") from exc
        pages = []
        used = 0
        extractable_text = False
        pages_without_text = []
        for number, page in enumerate(reader.pages, start=1):
            if number > MAX_PDF_PAGES:
                pages.append(f"[Extraction stopped after {MAX_PDF_PAGES} pages]")
                break
            try:
                content = page.extract_text() or ""
            except Exception as exc:
                raise AttachmentError(f"Could not extract text from PDF page {number} of {relative}.") from exc
            extractable_text = extractable_text or bool(content.strip())
            if not content.strip():
                pages_without_text.append(number)
            page_block = f"[Page {number}]\n{content}"
            if used + len(page_block) > max_extracted_chars:
                pages.append("[Extraction truncated at configured character limit]")
                break
            pages.append(page_block)
            used += len(page_block)
        if not extractable_text:
            return IngestedFile(
                relative,
                media_type,
                size,
                "pdf",
                None,
                "No selectable text was found. Original PDF bytes require a PDF-capable model; remote OCR/parsing may incur provider charges and will be shown in the send preview.",
                base64.b64encode(data).decode("ascii"),
            )
        if pages_without_text:
            page_list = ", ".join(str(number) for number in pages_without_text[:20])
            return IngestedFile(
                relative,
                media_type,
                size,
                "pdf",
                "\n\n".join(pages),
                f"Pages {page_list}{'…' if len(pages_without_text) > 20 else ''} have no selectable text. The original PDF will also be sent to a PDF-capable model for provider-side OCR/parsing; this may incur charges and is included in the remote-send confirmation.",
                base64.b64encode(data).decode("ascii"),
            )
        note = "Scanned pages may require OCR; visual chart understanding requires a vision-capable provider."
        return IngestedFile(relative, media_type, size, "document", "\n\n".join(pages), note)

    if suffix == ".docx":
        try:
            text, embedded_images, media_note = _extract_docx(data, max_extracted_chars)
        except AttachmentError:
            raise
        except Exception as exc:
            raise AttachmentError(f"Could not read DOCX document: {relative}") from exc
        if local_processing and embedded_images:
            text, image_note = _ocr_embedded_images_locally(
                text, embedded_images, relative.as_posix(), max_extracted_chars
            )
            embedded_images = []
            media_note = " ".join(filter(None, [
                "Embedded images were OCR-processed locally; raw image bytes will not be sent.",
                image_note,
            ]))
        return IngestedFile(relative, media_type, size, "document", text, media_note, embedded_images=embedded_images)

    if suffix == ".pptx":
        try:
            text, embedded_images, media_note = _extract_pptx(data, max_extracted_chars)
        except AttachmentError:
            raise
        except Exception as exc:
            raise AttachmentError(f"Could not read PPTX presentation: {relative}") from exc
        if local_processing and embedded_images:
            text, image_note = _ocr_embedded_images_locally(
                text, embedded_images, relative.as_posix(), max_extracted_chars
            )
            embedded_images = []
            media_note = " ".join(filter(None, [
                "Embedded images were OCR-processed locally; raw image bytes will not be sent.",
                image_note,
            ]))
        return IngestedFile(relative, media_type, size, "presentation", text, media_note, embedded_images=embedded_images)

    if suffix in {".xlsx", ".xlsm"}:
        try:
            text, embedded_images, media_note = _extract_xlsx(data, max_extracted_chars)
        except AttachmentError:
            raise
        except Exception as exc:
            raise AttachmentError(f"Could not read Excel workbook: {relative}") from exc
        if local_processing and embedded_images:
            text, image_note = _ocr_embedded_images_locally(
                text, embedded_images, relative.as_posix(), max_extracted_chars
            )
            embedded_images = []
            media_note = " ".join(filter(None, [
                "Embedded images were OCR-processed locally; raw image bytes will not be sent.",
                image_note,
            ]))
        return IngestedFile(
            relative,
            media_type,
            size,
            "spreadsheet",
            text,
            " ".join(filter(None, [
                "Formulas and workbook number formats are reported with cached results; cached results may be missing or stale because this reader does not recalculate formulas.",
                media_note,
            ])),
            embedded_images=embedded_images,
        )

    if media_type.startswith("image/"):
        if media_type not in {"image/png", "image/jpeg", "image/webp", "image/gif"}:
            raise AttachmentError(
                f"Image type {media_type} is not supported for provider transport; use PNG, JPEG, WebP, or GIF."
            )
        if local_processing:
            from brahmastra.application.use_cases.local_media_use_cases import ocr_image_bytes
            text = ocr_image_bytes(data, relative.as_posix(), max_extracted_chars)
            return IngestedFile(relative, media_type, size, "text", text, "Image OCR ran locally; original image bytes will not be sent.")
        return IngestedFile(
            relative, media_type, size, "image", None,
            "Image will be sent as image content and requires a vision-capable model.",
            base64.b64encode(data).decode("ascii"),
        )
    if media_type.startswith("audio/") or suffix in {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac", ".opus"}:
        audio_format = suffix.lstrip(".")
        if local_processing:
            from brahmastra.application.use_cases.local_media_use_cases import transcribe_audio_bytes
            text = transcribe_audio_bytes(data, relative.as_posix(), max_extracted_chars)
            return IngestedFile(relative, media_type, size, "transcript", text, "Audio was transcribed locally with timestamps; original audio bytes will not be sent.")
        return IngestedFile(
            relative, media_type, size, "audio", None,
            f"Audio will be sent as {audio_format} audio content; the selected provider/model must support this exact format.",
            base64.b64encode(data).decode("ascii"),
        )
    if suffix in VIDEO_MIME_BY_SUFFIX:
        if local_processing:
            from brahmastra.application.use_cases.local_media_use_cases import extract_video_local_text
            text = extract_video_local_text(data, relative.as_posix(), max_extracted_chars)
            return IngestedFile(
                relative,
                media_type,
                size,
                "transcript",
                text,
                "Video frames were sparsely sampled for local OCR; audio, when present, was transcribed locally. Original video bytes will not be sent.",
            )
        return IngestedFile(
            relative,
            VIDEO_MIME_BY_SUFFIX[suffix],
            size,
            "video",
            None,
            "Original video bytes require a video-capable model; provider processing and token usage may depend on duration and resolution.",
            base64.b64encode(data).decode("ascii"),
        )
    if media_type.startswith("video/") or suffix == ".avi":
        if local_processing:
            from brahmastra.application.use_cases.local_media_use_cases import extract_video_local_text
            text = extract_video_local_text(data, relative.as_posix(), max_extracted_chars)
            return IngestedFile(
                relative,
                media_type,
                size,
                "transcript",
                text,
                "Video frames were sparsely sampled for local OCR; audio, when present, was transcribed locally. Original video bytes will not be sent.",
            )
        return IngestedFile(
            relative,
            media_type,
            size,
            "video",
            None,
            "This video container is not supported by the current provider adapter. Convert it to MP4, MPEG, MOV, or WebM.",
        )
    processed = _run_custom_processor(
        suffix,
        candidate,
        relative,
        media_type,
        size,
        max_extracted_chars,
        max_file_bytes,
    )
    if processed is not None:
        return processed
    return IngestedFile(relative, media_type, size, "binary", None, "No safe reader is registered for this file type.")


def ingest_directory(
    path: Path,
    project_root: Path,
    *,
    max_entries: int = MAX_DIRECTORY_ENTRIES,
    max_depth: int = MAX_DIRECTORY_DEPTH,
    allow_external: bool = False,
) -> IngestedFile:
    """Create a bounded, names-only manifest for a project directory.

    Directory mentions deliberately describe project structure without eagerly
    reading every file. The model can then request focused file references in a
    later turn. Symlinks and common generated/secret paths are excluded.
    """
    root = project_root.resolve(strict=True)
    candidate = (root / path).resolve(strict=True) if not path.is_absolute() else path.resolve(strict=True)
    try:
        relative = candidate.relative_to(root)
    except ValueError as exc:
        if not allow_external:
            raise AttachmentError(f"Directory is outside the active project: {path}") from exc
        relative = candidate
    if not candidate.is_dir():
        raise AttachmentError(f"Expected a project directory: {relative}")
    if any(part.lower() in BLOCKED_PARTS or is_sensitive_filename(part) for part in relative.parts):
        raise AttachmentError(f"Protected directories cannot be attached: {relative}")

    entries = []
    truncated = False
    for current, dirnames, filenames in os.walk(candidate, followlinks=False):
        current_path = Path(current)
        depth = len(current_path.relative_to(candidate).parts)
        dirnames[:] = sorted(
            name for name in dirnames
            if name.lower() not in BLOCKED_PARTS
            and not (current_path / name).is_symlink()
            and depth < max_depth
        )
        for name in sorted(filenames):
            item = current_path / name
            if (
                item.is_symlink()
                or is_sensitive_filename(name)
                or item.suffix.lower() in BLOCKED_SUFFIXES
            ):
                continue
            try:
                item.resolve(strict=True).relative_to(candidate)
            except (OSError, ValueError):
                continue
            entries.append(item.relative_to(candidate).as_posix())
            if len(entries) >= max_entries:
                truncated = True
                break
        if truncated:
            break

    manifest = f"[Directory: {relative.as_posix() or '.'}]\n" + "\n".join(entries)
    if truncated:
        manifest += f"\n[Listing limited to the first {max_entries} files]"
    if not entries:
        manifest += "[No visible files found]"
    return IngestedFile(relative, "inode/directory", len(entries), "directory", manifest)
