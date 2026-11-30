"""Tests for the local semantic index and organization-scoped embedding access."""

import pytest
import respx
from sqlalchemy import create_engine, select

from brahmastra.application.use_cases.credential_use_cases import register_provider_account
from brahmastra.application.use_cases.embedding_use_cases import index_project, search_project
from brahmastra.application.use_cases.org_use_cases import create_organization
from brahmastra.domain.credentials.models import ProviderAccountCreate
from brahmastra.domain.organizations.models import OrganizationCreate
from brahmastra.infrastructure.database.models import Base, EmbeddingChunkModel
from brahmastra.infrastructure.database.session import get_session
from brahmastra.infrastructure.vault.memory_vault import InMemoryVault


@pytest.fixture
def embedding_setup(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'embeddings.db'}")
    Base.metadata.create_all(bind=engine)
    monkeypatch.setenv("BRAHMASTRA_HOME", str(tmp_path))
    monkeypatch.setenv("BRAHMASTRA_VAULT", "memory")
    create_organization(OrganizationCreate(name="embedding-team"), engine=engine)
    register_provider_account(
        ProviderAccountCreate(name="embedding-router", provider_type="openrouter"),
        assign_to_org_name="embedding-team", engine=engine,
    )
    project = tmp_path / "project"
    project.mkdir()
    (project / "auth.py").write_text("Authentication checks bearer tokens before requests.\n", encoding="utf-8")
    (project / ".env").write_text("OPENROUTER_API_KEY=should-not-be-indexed\n", encoding="utf-8")
    return engine, project, InMemoryVault()


def _mock_catalog():
    respx.get("https://openrouter.ai/api/v1/embeddings/models").respond(json={
        "data": [{"id": "openai/text-embedding-3-small", "architecture": {"output_modalities": ["embeddings"]}}]
    })


@respx.mock
def test_index_and_semantic_search_are_tenant_scoped(embedding_setup):
    engine, project, vault = embedding_setup
    _mock_catalog()
    respx.post("https://openrouter.ai/api/v1/embeddings").respond(json={
        "model": "openai/text-embedding-3-small",
        "data": [{"index": 0, "embedding": [1.0, 0.0]}],
    })

    indexed_files, chunks = index_project(
        project, "embedding-router", "openai/text-embedding-3-small", "embedding-team",
        engine=engine, vault=vault,
    )
    assert (indexed_files, chunks) == (1, 1)
    results = search_project(
        "where are bearer tokens checked?", project, "embedding-router",
        "openai/text-embedding-3-small", "embedding-team", engine=engine, vault=vault,
    )
    assert results[0][1] == "auth.py"
    assert "bearer tokens" in results[0][3]

    with get_session(engine) as session:
        stored = session.scalars(select(EmbeddingChunkModel.content)).all()
    assert len(stored) == 1
    assert "should-not-be-indexed" not in stored[0]

    create_organization(OrganizationCreate(name="other-team"), engine=engine)
    with pytest.raises(PermissionError, match="not available"):
        search_project(
            "auth", project, "embedding-router", "openai/text-embedding-3-small",
            "other-team", engine=engine, vault=vault,
        )
