"""Provider-neutral embedding discovery and a local, tenant-scoped project index."""

import json
import math
import os
from pathlib import Path
from typing import List, Optional, Tuple
from sqlalchemy import Engine

from sqlalchemy import delete, select
from sqlalchemy.orm import selectinload

from brahmastra.application.use_cases.context_use_cases import (
    BLOCKED_PARTS, BLOCKED_SUFFIXES, MAX_DIRECTORY_DEPTH, MAX_DIRECTORY_ENTRIES,
    TEXT_EXTENSIONS, VIDEO_MIME_BY_SUFFIX, is_sensitive_filename, ingest_file,
)
from brahmastra.application.use_cases.credential_use_cases import list_provider_accounts
from brahmastra.domain.providers.exceptions import InvalidRequestError
from brahmastra.domain.providers.interface import EmbeddingProviderInterface
from brahmastra.domain.providers.models import EmbeddingRequest, ModelInfo
from brahmastra.infrastructure.config import get_active_org_name
from brahmastra.infrastructure.database.models import (
    EmbeddingChunkModel, ProviderAccountModel,
)
from brahmastra.infrastructure.database.session import get_session
from brahmastra.infrastructure.providers.factory import get_provider_adapter
from brahmastra.infrastructure.vault.factory import get_vault


def _provider_context(account_name: str, org_name: Optional[str] = None, vault=None, engine: Optional[Engine] = None):
    org = org_name or get_active_org_name()
    accounts = list_provider_accounts(org_name=org, engine=engine)
    account = next((item for item in accounts if item.name == account_name), None)
    if account is None:
        raise PermissionError(f"Provider account '{account_name}' is not available in organization '{org or 'local'}'.")
    adapter = get_provider_adapter(account.provider_type, endpoint=account.endpoint)
    if not isinstance(adapter, EmbeddingProviderInterface):
        raise InvalidRequestError(f"Provider '{account.provider_type}' does not support embeddings.")

    secret = None
    with get_session(engine) as session:
        record = session.scalar(select(ProviderAccountModel).where(ProviderAccountModel.id == account.id)
                                .options(selectinload(ProviderAccountModel.credentials)))
        if record:
            credentials = [item for item in record.credentials if item.status == "ACTIVE"]
            if credentials:
                credential = credentials[0]
                secret = (vault or get_vault()).get_secret(
                    f"brahmastra:{record.provider_type}", f"{record.name}:{credential.label}"
                )
    return org or "__local__", account, adapter, secret


def list_embedding_models(account_name: str, org_name: Optional[str] = None, vault=None, engine: Optional[Engine] = None) -> List[ModelInfo]:
    _, _, adapter, secret = _provider_context(account_name, org_name, vault, engine)
    return adapter.list_embedding_models(secret=secret)


def _chunks(text: str, limit: int = 1200, overlap: int = 160) -> List[str]:
    normalized = "\n".join(line.rstrip() for line in text.splitlines()).strip()
    if not normalized:
        return []
    result, start = [], 0
    while start < len(normalized):
        end = min(start + limit, len(normalized))
        if end < len(normalized):
            boundary = max(normalized.rfind("\n", start, end), normalized.rfind(" ", start, end))
            if boundary > start + limit // 2:
                end = boundary
        piece = normalized[start:end].strip()
        if piece:
            result.append(piece)
        if end >= len(normalized):
            break
        start = max(start + 1, end - overlap)
    return result


def _project_text_files(root: Path, include_media: bool = False):
    media_suffixes = ({".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp3", ".wav", ".m4a",
                       ".aac", ".ogg", ".flac", ".opus"} | set(VIDEO_MIME_BY_SUFFIX)) if include_media else set()
    found = 0
    for current, dirs, names in os.walk(root, followlinks=False):
        here = Path(current)
        depth = len(here.relative_to(root).parts)
        dirs[:] = sorted(name for name in dirs
                         if name.lower() not in BLOCKED_PARTS
                         and not is_sensitive_filename(name)
                         and not (here / name).is_symlink()
                         and depth < MAX_DIRECTORY_DEPTH)
        for name in sorted(names):
            path = here / name
            if path.is_symlink() or is_sensitive_filename(name) or path.suffix.lower() in BLOCKED_SUFFIXES:
                continue
            if path.suffix.lower() not in TEXT_EXTENSIONS | {".csv", ".pdf", ".docx", ".pptx", ".xlsx", ".xlsm"} | media_suffixes:
                continue
            yield path
            found += 1
            if found >= MAX_DIRECTORY_ENTRIES:
                return


def index_project(
    root: Path, account_name: str, model: str, org_name: Optional[str] = None,
    dimensions: Optional[int] = None, vault=None, engine: Optional[Engine] = None,
    local_media: bool = False,
) -> Tuple[int, int]:
    """Index safe, readable project files locally; vectors never leave SQLite."""
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError(f"Project path is not a directory: {root}")
    organization, account, adapter, secret = _provider_context(account_name, org_name, vault, engine)
    known = {item.id for item in adapter.list_embedding_models(secret=secret)}
    if model not in known:
        raise ValueError(f"'{model}' is not advertised as an embedding model by '{account_name}'. Run 'brahmastra embeddings models --account {account_name}'.")

    entries = []
    for path in _project_text_files(root, include_media=local_media):
        try:
            ingested = ingest_file(
                path, root, max_file_bytes=2 * 1024 * 1024,
                max_extracted_chars=100_000, local_processing=local_media,
            )
        except ImportError as exc:
            raise ValueError(
                "Local OCR/transcription dependencies are missing. Install BRAHMASTRA with "
                "the optional [ocr,asr,video] extras to use --local-media."
            ) from exc
        except (OSError, ValueError):
            continue
        if not ingested.text:
            continue
        for number, content in enumerate(_chunks(ingested.text)):
            entries.append((path.relative_to(root).as_posix(), number, content))

    if not entries:
        raise ValueError("No readable text or documents found to index in this project.")
    new_rows = []
    for offset in range(0, len(entries), 32):
        batch = entries[offset:offset + 32]
        response = adapter.embed(EmbeddingRequest(
            model=model, inputs=[entry[2] for entry in batch], dimensions=dimensions
        ), secret=secret)
        if len(response.embeddings) != len(batch):
            raise ValueError("Embedding provider returned a mismatched vector count.")
        for (relative, chunk_number, content), vector in zip(batch, response.embeddings):
            if not vector or not all(math.isfinite(float(value)) for value in vector):
                raise ValueError("Embedding provider returned an invalid vector.")
            new_rows.append(EmbeddingChunkModel(
                organization=organization,
                workspace=str(root),
                account_id=account.id,
                # The requested catalog ID is the stable key used by later search requests.
                model_id=model,
                source_path=relative,
                chunk_index=chunk_number,
                content=content,
                vector_json=json.dumps(vector, separators=(",", ":")),
            ))

    indexed_file_count = len({relative for relative, _, _ in entries})
    chunk_count = len(new_rows)
    with get_session(engine) as session:
        session.execute(delete(EmbeddingChunkModel).where(
            EmbeddingChunkModel.organization == organization,
            EmbeddingChunkModel.workspace == str(root),
            EmbeddingChunkModel.account_id == account.id,
            EmbeddingChunkModel.model_id == model,
        ))
        session.add_all(new_rows)
    return indexed_file_count, chunk_count


def search_project(
    query: str, root: Path, account_name: str, model: str, org_name: Optional[str] = None,
    limit: int = 5, dimensions: Optional[int] = None, vault=None, engine: Optional[Engine] = None,
):
    """Semantic nearest-neighbor search using cosine similarity over local vectors."""
    if not query.strip():
        raise ValueError("Search text cannot be empty.")
    organization, account, adapter, secret = _provider_context(account_name, org_name, vault, engine)
    known = {item.id for item in adapter.list_embedding_models(secret=secret)}
    if model not in known:
        raise ValueError(f"'{model}' is not advertised as an embedding model by '{account_name}'.")
    vector = adapter.embed(EmbeddingRequest(model=model, inputs=[query], dimensions=dimensions), secret=secret).embeddings[0]
    root = root.resolve(strict=True)
    with get_session(engine) as session:
        rows = session.execute(select(
            EmbeddingChunkModel.source_path,
            EmbeddingChunkModel.chunk_index,
            EmbeddingChunkModel.content,
            EmbeddingChunkModel.vector_json,
        ).where(
            EmbeddingChunkModel.organization == organization,
            EmbeddingChunkModel.workspace == str(root),
            EmbeddingChunkModel.account_id == account.id,
            EmbeddingChunkModel.model_id == model,
        )).all()
    if not rows:
        raise ValueError("This project has no index for the selected model. Run 'brahmastra embeddings index' first.")
    qnorm = math.sqrt(sum(float(v) ** 2 for v in vector))
    scored = []
    for source_path, chunk_index, content, vector_json in rows:
        candidate = json.loads(vector_json)
        if len(candidate) != len(vector):
            continue
        norm = math.sqrt(sum(float(v) ** 2 for v in candidate))
        score = sum(float(a) * float(b) for a, b in zip(vector, candidate)) / (qnorm * norm) if qnorm and norm else 0.0
        scored.append((score, source_path, chunk_index, content))
    return sorted(scored, reverse=True)[:max(1, min(limit, 50))]
