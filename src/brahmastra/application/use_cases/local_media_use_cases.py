"""Optional offline OCR and speech recognition for user-selected local-text mode."""

import io
import os
from pathlib import Path
import tempfile
from typing import Optional

from brahmastra.application.use_cases.context_use_cases import AttachmentError


MAX_OCR_PIXELS = 40_000_000
MAX_OCR_SECONDS = 20
MAX_OCR_PDF_PAGES = 30
MAX_TRANSCRIPTION_SECONDS = 30 * 60
MAX_TRANSCRIPTION_CHARS = 100_000
MAX_LOCAL_VIDEO_SECONDS = 10 * 60
MAX_LOCAL_VIDEO_FRAMES = 10
LOCAL_VIDEO_SAMPLE_INTERVAL_SECONDS = 60
MAX_VISUAL_PDF_PAGES = 10
MAX_VISUAL_PDF_BYTES = 8 * 1024 * 1024
MAX_VISUAL_PDF_PIXELS = 20_000_000


def _ocr_language() -> str:
    """Read Tesseract language codes without passing them through a shell."""
    return os.environ.get("BRAHMASTRA_OCR_LANG", "eng")


def render_pdf_visual_pages(data: bytes, source: str) -> list[tuple[str, bytes, int, int]]:
    """Render at most ten evenly sampled PDF pages for an explicit vision route."""
    try:
        import pymupdf
    except ImportError as exc:
        raise AttachmentError(
            "PDF visual mode requires `pip install -e '.[pdf-visual]'` (or `.[ocr]`). "
            "No pages were rendered; choose Native media or Local text instead."
        ) from exc
    try:
        document = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise AttachmentError(f"Could not open PDF for visual rendering: {source}.") from exc
    try:
        if document.is_encrypted:
            raise AttachmentError(f"Encrypted PDF cannot be rendered without a password: {source}.")
        if document.page_count > 500:
            raise AttachmentError(f"PDF has {document.page_count} pages; the rendering limit is 500: {source}.")
        if document.page_count == 0:
            raise AttachmentError(f"PDF has no pages to render: {source}.")
        count = min(document.page_count, MAX_VISUAL_PDF_PAGES)
        indices = sorted({round(i * (document.page_count - 1) / max(1, count - 1)) for i in range(count)})
        rendered: list[tuple[str, bytes, int, int]] = []
        total = 0
        for index in indices:
            page = document.load_page(index)
            bounds = page.rect
            width = int(bounds.width * 1.5)
            height = int(bounds.height * 1.5)
            if width <= 0 or height <= 0 or width * height > MAX_VISUAL_PDF_PIXELS:
                raise AttachmentError(
                    f"PDF page {index + 1} dimensions exceed the local visual-render limit: {source}."
                )
            pixmap = page.get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5), alpha=False)
            png = pixmap.tobytes("png")
            total += len(png)
            if total > MAX_VISUAL_PDF_BYTES:
                raise AttachmentError(
                    f"Rendered PDF pages exceed the {MAX_VISUAL_PDF_BYTES // (1024 * 1024)} MB visual-input limit: {source}."
                )
            rendered.append((f"{Path(source).name} · page {index + 1}", png, pixmap.width, pixmap.height))
        return rendered
    except AttachmentError:
        raise
    except Exception as exc:
        raise AttachmentError(f"Could not safely render PDF pages for visual analysis: {source}.") from exc
    finally:
        document.close()


def ocr_image_bytes(
    data: bytes,
    source: str,
    max_chars: int = 30_000,
    *,
    allow_empty: bool = False,
) -> str:
    """Recognize text locally with Pillow and the system Tesseract binary."""
    try:
        from PIL import Image, ImageOps
        import pytesseract
    except ImportError as exc:
        raise AttachmentError(
            "Local image OCR requires `pip install -e '.[ocr]'` and the Tesseract executable. "
            "No OCR was performed; switch /input back to Native media to use a vision model."
        ) from exc
    try:
        with Image.open(io.BytesIO(data)) as source_image:
            width, height = source_image.size
            if width <= 0 or height <= 0 or width * height > MAX_OCR_PIXELS:
                raise AttachmentError(f"Image dimensions exceed the local OCR limit: {source}.")
            image = ImageOps.exif_transpose(source_image).convert("RGB")
            text = pytesseract.image_to_string(
                image,
                lang=_ocr_language(),
                timeout=MAX_OCR_SECONDS,
            )
    except AttachmentError:
        raise
    except Exception as exc:
        raise AttachmentError(
            f"Local OCR failed for {source}; verify Tesseract and the selected image format, or switch /input to Native media."
        ) from exc
    text = text.strip()
    if not text:
        if allow_empty:
            return ""
        raise AttachmentError(
            f"Local OCR found no readable text in {source}; switch /input to Native media for visual analysis."
        )
    return f"[Local OCR: {source}]\n{text[:max_chars]}"


def ocr_pdf_bytes(data: bytes, source: str, max_chars: int = 100_000) -> tuple[str, Optional[str]]:
    """Extract selectable PDF text and OCR blank pages locally, with page provenance."""
    try:
        import pymupdf
        from PIL import Image
        import pytesseract
    except ImportError as exc:
        raise AttachmentError(
            "Local PDF OCR requires `pip install -e '.[ocr]'` and the Tesseract executable. "
            "No OCR was performed; switch /input back to Native media to use a PDF-capable route."
        ) from exc
    try:
        document = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise AttachmentError(f"Could not open PDF for local OCR: {source}.") from exc
    if document.is_encrypted:
        document.close()
        raise AttachmentError(f"Encrypted PDF cannot be OCR-processed without a password: {source}.")
    pages = []
    used = 0
    ocr_count = 0
    omitted_pages = 0
    try:
        if document.page_count > 500:
            raise AttachmentError(f"PDF has {document.page_count} pages; the extraction limit is 500: {source}.")
        for number, page in enumerate(document, start=1):
            text = page.get_text("text").strip()
            if not text:
                if ocr_count >= MAX_OCR_PDF_PAGES:
                    omitted_pages += 1
                    continue
                try:
                    pixmap = page.get_pixmap(dpi=150, colorspace=pymupdf.csRGB, alpha=False)
                    if pixmap.width <= 0 or pixmap.height <= 0 or pixmap.width * pixmap.height > MAX_OCR_PIXELS:
                        raise AttachmentError(f"Page {number} exceeds the local OCR pixel limit: {source}.")
                    image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
                    text = pytesseract.image_to_string(
                        image,
                        lang=_ocr_language(),
                        timeout=MAX_OCR_SECONDS,
                    ).strip()
                except Exception as exc:
                    if isinstance(exc, AttachmentError):
                        raise
                    raise AttachmentError(
                        f"Tesseract OCR failed or timed out on page {number} of {source}; verify Tesseract and its English language data."
                    ) from exc
                ocr_count += 1
            block = f"[Page {number}{' · local OCR' if ocr_count and not page.get_text('text').strip() else ''}]\n{text}"
            if used + len(block) > max_chars:
                break
            if text:
                pages.append(block)
                used += len(block)
    finally:
        document.close()
    if not pages or not any(block.partition("\n")[2].strip() for block in pages):
        raise AttachmentError(
            f"Local OCR found no readable text in {source}; switch /input to Native media for provider-side PDF analysis."
        )
    note = None
    if omitted_pages:
        note = f"Local OCR was limited to {MAX_OCR_PDF_PAGES} scanned pages; {omitted_pages} additional page(s) were omitted."
    return "\n\n".join(pages), note


_WHISPER_MODELS = {}


def transcribe_audio_bytes(
    data: bytes,
    source: str,
    max_chars: int = MAX_TRANSCRIPTION_CHARS,
    *,
    allow_empty: bool = False,
) -> str:
    """Transcribe locally with a cached faster-whisper model; never download one implicitly."""
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise AttachmentError(
            "Local speech recognition requires `pip install -e '.[asr]'` and a cached Whisper model. "
            "No audio was uploaded or transcribed; switch /input back to Native media to use a compatible audio model."
        ) from exc
    model_path = os.environ.get("BRAHMASTRA_WHISPER_MODEL", "base")
    if model_path not in _WHISPER_MODELS:
        try:
            model = WhisperModel(
                model_path,
                device="cpu",
                compute_type="int8",
                local_files_only=True,
            )
        except Exception as exc:
            raise AttachmentError(
                f"Whisper model '{model_path}' is not available locally. Set BRAHMASTRA_WHISPER_MODEL to a local model path or cache it before using /input Local text."
            ) from exc
        _WHISPER_MODELS[model_path] = model
    model = _WHISPER_MODELS[model_path]
    temporary_path = None
    try:
        source_path = Path(source.split("::", 1)[0])
        with tempfile.NamedTemporaryFile(
            mode="wb", suffix=source_path.suffix or ".audio", prefix="brahmastra-audio-", delete=False
        ) as temporary:
            temporary_path = Path(temporary.name)
            temporary.write(data)
        import av
        with av.open(str(temporary_path), mode="r") as container:
            audio_stream = next(iter(container.streams.audio), None)
            duration = (
                float(audio_stream.duration * audio_stream.time_base)
                if audio_stream is not None and audio_stream.duration is not None
                else float(container.duration / 1_000_000) if container.duration is not None
                else None
            )
        if duration and duration > MAX_TRANSCRIPTION_SECONDS:
            raise AttachmentError(
                f"Audio is {duration / 60:.1f} minutes; local transcription is limited to 30 minutes: {source}."
            )
        segments, info = model.transcribe(str(temporary_path), beam_size=3, vad_filter=True)
        if info.duration and info.duration > MAX_TRANSCRIPTION_SECONDS:
            raise AttachmentError(
                f"Audio is {info.duration / 60:.1f} minutes; local transcription is limited to 30 minutes: {source}."
            )
        lines = []
        used = 0
        for segment in segments:
            line = f"[{segment.start:0.2f}s–{segment.end:0.2f}s] {segment.text.strip()}"
            if not line.strip():
                continue
            if used + len(line) > max_chars:
                lines.append("[Transcript truncated at the configured character limit]")
                break
            lines.append(line)
            used += len(line)
    except AttachmentError:
        raise
    except Exception as exc:
        raise AttachmentError(f"Local speech recognition failed for {source}.") from exc
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
    if not lines:
        if allow_empty:
            return ""
        raise AttachmentError(f"Local speech recognition found no speech in {source}.")
    return f"[Local audio transcript: {source}]\n" + "\n".join(lines)


def extract_video_local_text(data: bytes, source: str, max_chars: int = 100_000) -> str:
    """Sample video frames for local OCR and transcribe its audio without sending media bytes."""
    try:
        import av
    except ImportError as exc:
        raise AttachmentError(
            "Local video text extraction requires `pip install -e '.[video,ocr]'`. "
            "No video was uploaded; switch /input to Native media to use a compatible video model."
        ) from exc

    temporary_path = None
    try:
        source_path = Path(source.split("::", 1)[0])
        with tempfile.NamedTemporaryFile(
            mode="wb", suffix=source_path.suffix or ".mp4", prefix="brahmastra-video-", delete=False
        ) as temporary:
            temporary_path = Path(temporary.name)
            temporary.write(data)
        frame_text = []
        has_audio = False
        with av.open(str(temporary_path), mode="r") as container:
            video_stream = next(iter(container.streams.video), None)
            if video_stream is None:
                raise AttachmentError(f"No video stream was found in {source}.")
            has_audio = next(iter(container.streams.audio), None) is not None
            duration = float(container.duration / 1_000_000) if container.duration is not None else None
            if duration and duration > MAX_LOCAL_VIDEO_SECONDS:
                raise AttachmentError(
                    f"Local video text extraction is limited to 10 minutes; {source} is {duration / 60:.1f} minutes."
                )
            next_sample = 0.0
            for frame in container.decode(video=video_stream.index):
                timestamp = float(frame.time or 0.0)
                if timestamp > MAX_LOCAL_VIDEO_SECONDS:
                    break
                if timestamp < next_sample:
                    continue
                if frame.width * frame.height > MAX_OCR_PIXELS:
                    raise AttachmentError(f"Video frame at {timestamp:.1f}s exceeds the local OCR pixel limit: {source}.")
                frame_image = frame.to_image()
                image_buffer = io.BytesIO()
                frame_image.save(image_buffer, format="PNG")
                extracted = ocr_image_bytes(
                    image_buffer.getvalue(),
                    f"{source} @ {timestamp:.1f}s",
                    max_chars=max(1, max_chars // MAX_LOCAL_VIDEO_FRAMES),
                    allow_empty=True,
                )
                if extracted:
                    frame_text.append(extracted)
                next_sample = timestamp + LOCAL_VIDEO_SAMPLE_INTERVAL_SECONDS
                if len(frame_text) >= MAX_LOCAL_VIDEO_FRAMES:
                    break
        transcript = ""
        if has_audio:
            transcript = transcribe_audio_bytes(
                data,
                source,
                max_chars=max(1, max_chars - sum(len(block) for block in frame_text)),
                allow_empty=True,
            )
        if not frame_text and not transcript:
            raise AttachmentError(
                f"Local extraction found no readable captions or speech in {source}; switch /input to Native media for full video understanding."
            )
        sampled = (
            f"[Local video extraction: sampled up to {MAX_LOCAL_VIDEO_FRAMES} frames, "
            f"at intervals of about {LOCAL_VIDEO_SAMPLE_INTERVAL_SECONDS}s; this is not full visual analysis.]"
        )
        parts = [sampled, *frame_text]
        if transcript:
            parts.append(transcript)
        return "\n\n".join(parts)[:max_chars]
    except AttachmentError:
        raise
    except Exception as exc:
        raise AttachmentError(f"Local video text extraction failed for {source}; verify the video/audio codecs and optional runtimes.") from exc
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
