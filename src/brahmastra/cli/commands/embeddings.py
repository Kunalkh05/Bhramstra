"""Discover embedding-capable models and build/search a local project index."""

from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from brahmastra.application.use_cases.credential_use_cases import list_provider_accounts
from brahmastra.application.use_cases.embedding_use_cases import (
    index_project, list_embedding_models, search_project,
)
from brahmastra.infrastructure.config import get_active_org_name

embeddings_app = typer.Typer(name="embeddings", help="Discover embedding models and index/search project documents.", no_args_is_help=True)
console = Console()


def _choose(account: Optional[str], model: Optional[str], org: Optional[str]):
    accounts = list_provider_accounts(org_name=org or get_active_org_name())
    if account:
        accounts = [entry for entry in accounts if entry.name == account]
    candidates = []
    for entry in accounts:
        try:
            candidates.extend((entry.name, item) for item in list_embedding_models(entry.name, org))
        except Exception as exc:
            console.print(f"[dim]Skipping {entry.name}: {exc}[/dim]")
    if model:
        candidates = [candidate for candidate in candidates if candidate[1].id == model]
    if account:
        candidates = [candidate for candidate in candidates if candidate[0] == account]
    if len(candidates) == 1:
        return candidates[0]
    if not candidates:
        raise ValueError("No compatible embedding models found. Add an OpenRouter or Ollama account, install/configure an embedding model, then run 'brahmastra embeddings models'.")
    if not __import__("sys").stdin.isatty():
        choices = ", ".join(f"{name}:{item.id}" for name, item in candidates[:12])
        raise ValueError(f"More than one embedding model is available. Choose with --account and --model. Options: {choices}")
    console.print("[bold cyan]Choose embedding model[/bold cyan]")
    for index, (name, item) in enumerate(candidates, 1):
        console.print(f"  {index}) {name} · {item.id}")
    selected = typer.prompt("Selection", default="1")
    try:
        return candidates[int(selected) - 1]
    except (ValueError, IndexError) as exc:
        raise ValueError("Choose one of the listed model numbers.") from exc


@embeddings_app.command("models")
def models(
    account: Optional[str] = typer.Option(None, "--account", "-a", help="Provider account to inspect"),
    org: Optional[str] = typer.Option(None, "--org", help="Organization (defaults to active organization)"),
):
    """List models explicitly advertised as embedding capable."""
    try:
        accounts = list_provider_accounts(org_name=org or get_active_org_name())
        if account:
            accounts = [entry for entry in accounts if entry.name == account]
        table = Table(title="Embedding models")
        table.add_column("Account", style="cyan")
        table.add_column("Provider")
        table.add_column("Model", style="green")
        count = 0
        for entry in accounts:
            try:
                for item in list_embedding_models(entry.name, org):
                    table.add_row(entry.name, entry.provider_type, item.id)
                    count += 1
            except Exception as exc:
                console.print(f"[yellow]{entry.name}: {exc}[/yellow]")
        if count:
            console.print(table)
        else:
            console.print("[yellow]No embedding models found. Ollama lists installed embedding models; OpenRouter lists its embedding catalog.[/yellow]")
    except (ValueError, PermissionError) as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(1)


@embeddings_app.command("index")
def index(
    path: Path = typer.Argument(Path.cwd(), help="Project directory to index"),
    account: Optional[str] = typer.Option(None, "--account", "-a", help="Provider account (auto-selected when unambiguous)"),
    model: Optional[str] = typer.Option(None, "--model", "-m", help="Embedding model (auto-selected when unambiguous)"),
    org: Optional[str] = typer.Option(None, "--org", help="Organization (defaults to active organization)"),
    dimensions: Optional[int] = typer.Option(None, min=1, help="Optional vector dimensions, if supported by the model"),
    local_media: bool = typer.Option(False, "--local-media", help="Include images/audio/video and OCR or transcribe them locally before embedding"),
    yes: bool = typer.Option(False, "--yes", "-y", help="Confirm sending eligible project text to a remote embedding provider"),
):
    """Create or refresh a local semantic index for supported project documents."""
    try:
        selected_account, selected_model = _choose(account, model, org)
        if selected_model.is_local:
            console.print(f"[dim]Indexing with local model {selected_model.id}; vectors remain in local SQLite.[/dim]")
        else:
            console.print(f"[yellow]This sends eligible project text to {selected_account} / {selected_model.id} for embedding. Vectors are stored locally.[/yellow]")
            if not yes and not typer.confirm("Continue?", default=False):
                raise typer.Exit(0)
        files, chunks = index_project(path, selected_account, selected_model.id, org, dimensions, local_media=local_media)
        console.print(f"[green]Indexed {files} files into {chunks} chunks.[/green]")
    except typer.Exit:
        raise
    except Exception as exc:
        console.print(f"[red]Embedding index failed: {exc}[/red]")
        raise typer.Exit(1)


@embeddings_app.command("search")
def search(
    query: str = typer.Argument(..., help="Natural-language search query"),
    path: Path = typer.Option(Path.cwd(), "--path", help="Project directory whose index to search"),
    account: Optional[str] = typer.Option(None, "--account", "-a", help="Provider account"),
    model: Optional[str] = typer.Option(None, "--model", "-m", help="Embedding model"),
    org: Optional[str] = typer.Option(None, "--org", help="Organization (defaults to active organization)"),
    limit: int = typer.Option(5, "--limit", "-n", min=1, max=50, help="Maximum results"),
):
    """Find semantically relevant chunks from the local project index."""
    try:
        selected_account, selected_model = _choose(account, model, org)
        results = search_project(query, path, selected_account, selected_model.id, org, limit)
        for score, source, chunk, content in results:
            console.print(f"\n[bold cyan]{source}[/bold cyan] [dim]chunk {chunk + 1} · {score:.3f}[/dim]")
            console.print(content)
    except Exception as exc:
        console.print(f"[red]Embedding search failed: {exc}[/red]")
        raise typer.Exit(1)
