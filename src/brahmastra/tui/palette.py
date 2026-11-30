"""
Searchable Slash-Command Palette for BRAHMASTRA TUI.
Allows instant typeahead discovery across canonical commands, aliases,
descriptions, and categories.
"""

from dataclasses import dataclass, field
from typing import List, Optional
import difflib
import shutil

from rich.box import ROUNDED, ASCII
from rich.console import Console
from rich.panel import Panel
from rich.text import Text
from prompt_toolkit.shortcuts import prompt
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.formatted_text import to_formatted_text, ANSI

console = Console()


@dataclass
class PaletteItem:
    """Representation of an actionable command in the palette."""
    name: str
    description: str
    category: str
    tag: str = ""
    aliases: List[str] = field(default_factory=list)


# Canonical Command Registry matching direct CLI capabilities and UX spec
COMMAND_REGISTRY: List[PaletteItem] = [
    # Run
    PaletteItem(
        name="/run",
        description="Execute prompt or coding task through optimal model route",
        category="RUN",
        tag="RUN",
        aliases=["run", "exec", "ask"],
    ),
    PaletteItem(
        name="/route",
        description="Simulate model selection and scoring without executing",
        category="RUN",
        tag="READ-ONLY",
        aliases=["route", "explain-route"],
    ),
    PaletteItem(
        name="/route mode",
        description="Choose automatic, local-only, cloud-first, or balanced routing",
        category="RUN",
        tag="SESSION",
        aliases=["route-mode", "routing-mode"],
    ),
    PaletteItem(
        name="/model",
        description="Pick a model for this conversation or return to automatic routing",
        category="RUN",
        tag="SELECT",
        aliases=["model", "model-picker"],
    ),
    PaletteItem(
        name="/mode",
        description="Choose read-only Plan mode or Ask mode with reviewed file proposals",
        category="RUN",
        tag="SAFETY",
        aliases=["mode", "permissions", "execution-mode", "plan-mode"],
    ),
    PaletteItem(
        name="/input",
        description="Choose native media transport or local OCR and transcription to text",
        category="RUN",
        tag="PRIVACY",
        aliases=["input-mode", "media-mode", "local-ocr", "local-asr"],
    ),
    PaletteItem(
        name="/attach",
        description="Choose project context or attach a quoted local file path",
        category="RUN",
        tag="SELECT",
        aliases=["attach", "file-picker", "add-context"],
    ),
    PaletteItem(
        name="/attachments",
        description="Review or remove file references from the current draft",
        category="RUN",
        tag="EDIT",
        aliases=["attachments", "files", "remove-attachment"],
    ),
    # Inspect
    PaletteItem(
        name="/doctor",
        description="Inspect local environment, OS, vault, Ollama, and SQLite health",
        category="INSPECT",
        tag="READ-ONLY",
        aliases=["doctor", "diagnostics", "health"],
    ),
    PaletteItem(
        name="/analyze",
        description="Perform AST taint tracking and detect exposed API credentials",
        category="INSPECT",
        tag="READ-ONLY",
        aliases=["analyze", "audit", "scan"],
    ),
    PaletteItem(
        name="/test",
        description="Run test suite under strict isolation and timeouts",
        category="INSPECT",
        tag="READ-ONLY",
        aliases=["test", "pytest"],
    ),
    # Workspace
    PaletteItem(
        name="/org",
        description="Manage organization workspace profiles",
        category="WORKSPACE",
        tag="WORKSPACE",
        aliases=["org", "organization"],
    ),
    PaletteItem(
        name="/org add",
        description="Create a new organization workspace profile",
        category="WORKSPACE",
        tag="CONFIRM",
        aliases=["org-add", "create-org"],
    ),
    PaletteItem(
        name="/org list",
        description="List all registered organization workspaces",
        category="WORKSPACE",
        tag="READ-ONLY",
        aliases=["org-list"],
    ),
    PaletteItem(
        name="/org current",
        description="Show currently active organization profile",
        category="WORKSPACE",
        tag="READ-ONLY",
        aliases=["org-current", "whoami"],
    ),
    PaletteItem(
        name="/org switch",
        description="Switch active organization workspace profile",
        category="WORKSPACE",
        tag="CONFIRM",
        aliases=["org-switch", "switch-org"],
    ),
    PaletteItem(
        name="/org show",
        description="Display details and provider accounts for current organization",
        category="WORKSPACE",
        tag="READ-ONLY",
        aliases=["org-show"],
    ),
    PaletteItem(
        name="/provider",
        description="Manage AI provider accounts and API endpoints",
        category="WORKSPACE",
        tag="WORKSPACE",
        aliases=["provider", "providers"],
    ),
    PaletteItem(
        name="/provider add",
        description="Register a new provider account (OpenAI, Anthropic, Ollama)",
        category="WORKSPACE",
        tag="CONFIRM",
        aliases=["provider-add"],
    ),
    PaletteItem(
        name="/provider list",
        description="List registered provider accounts and base URLs",
        category="WORKSPACE",
        tag="READ-ONLY",
        aliases=["provider-list"],
    ),
    PaletteItem(
        name="/provider test",
        description="Test endpoint connectivity and reachability for provider account",
        category="WORKSPACE",
        tag="READ-ONLY",
        aliases=["provider-test"],
    ),
    PaletteItem(
        name="/models",
        description="Model catalog and sync management",
        category="WORKSPACE",
        tag="WORKSPACE",
        aliases=["models"],
    ),
    PaletteItem(
        name="/models list",
        description="List cached model capabilities, context windows, and pricing",
        category="WORKSPACE",
        tag="READ-ONLY",
        aliases=["models-list"],
    ),
    PaletteItem(
        name="/models sync",
        description="Synchronize model catalog from active provider endpoints",
        category="WORKSPACE",
        tag="CONFIRM",
        aliases=["models-sync", "sync-models"],
    ),
    PaletteItem(
        name="/embeddings models",
        description="Discover models that explicitly support text embeddings",
        category="WORKSPACE",
        tag="READ-ONLY",
        aliases=["embedding-models"],
    ),
    PaletteItem(
        name="/embeddings index",
        description="Build a local semantic index of safe, readable project documents",
        category="WORKSPACE",
        tag="CONFIRM",
        aliases=["embedding-index", "index-project"],
    ),
    PaletteItem(
        name="/embeddings search",
        description="Search indexed project content by meaning",
        category="WORKSPACE",
        tag="READ-ONLY",
        aliases=["semantic-search"],
    ),
    # Security / Data
    PaletteItem(
        name="/key",
        description="Manage OS Vault credential storage",
        category="SECURITY / DATA",
        tag="SECURITY",
        aliases=["key", "keys", "vault"],
    ),
    PaletteItem(
        name="/key add",
        description="Store credential in native OS Vault (masked input)",
        category="SECURITY / DATA",
        tag="CONFIRM",
        aliases=["key-add", "add-key"],
    ),
    PaletteItem(
        name="/key list",
        description="List stored credential identifiers and health in OS Vault",
        category="SECURITY / DATA",
        tag="READ-ONLY",
        aliases=["key-list", "list-keys"],
    ),
    PaletteItem(
        name="/key test",
        description="Test credential accessibility in native OS Vault",
        category="SECURITY / DATA",
        tag="READ-ONLY",
        aliases=["key-test", "test-key"],
    ),
    PaletteItem(
        name="/key rotate",
        description="Rotate an existing credential secret in OS Vault",
        category="SECURITY / DATA",
        tag="CONFIRM",
        aliases=["key-rotate", "rotate-key"],
    ),
    PaletteItem(
        name="/key revoke",
        description="Revoke an account credential (marks inactive)",
        category="SECURITY / DATA",
        tag="CONFIRM",
        aliases=["key-revoke", "revoke-key"],
    ),
    PaletteItem(
        name="/key remove",
        description="Permanently remove credential metadata and secret from vault",
        category="SECURITY / DATA",
        tag="CONFIRM",
        aliases=["key-remove", "remove-key"],
    ),
    # Review & safety
    PaletteItem(
        name="/patch",
        description="Unified patch review and command safety gate",
        category="REVIEW & SAFETY",
        tag="SAFETY",
        aliases=["patch"],
    ),
    PaletteItem(
        name="/patch preview",
        description="Preview unified diff without modifying files (read-only)",
        category="REVIEW & SAFETY",
        tag="READ-ONLY",
        aliases=["patch-preview", "diff"],
    ),
    PaletteItem(
        name="/patch apply",
        description="Review unified diff and apply atomic patch to workspace file",
        category="REVIEW & SAFETY",
        tag="CONFIRM",
        aliases=["patch-apply", "apply-patch"],
    ),
    PaletteItem(
        name="/patch eval-cmd",
        description="Evaluate shell command risk & safety classification",
        category="REVIEW & SAFETY",
        tag="READ-ONLY",
        aliases=["patch-eval", "eval-cmd", "risk"],
    ),
    # Metrics
    PaletteItem(
        name="/usage",
        description="Inspect aggregate token consumption, latency, and request logs",
        category="METRICS",
        tag="READ-ONLY",
        aliases=["usage", "tokens", "cost"],
    ),
    PaletteItem(
        name="/eval",
        description="Benchmark evaluations and capability scorecards",
        category="METRICS",
        tag="METRICS",
        aliases=["eval", "benchmark"],
    ),
    PaletteItem(
        name="/eval list",
        description="List standardized benchmark suites and target tasks",
        category="METRICS",
        tag="READ-ONLY",
        aliases=["eval-list"],
    ),
    PaletteItem(
        name="/eval run",
        description="Execute benchmark evaluation suite and produce scorecard",
        category="METRICS",
        tag="CONFIRM",
        aliases=["eval-run"],
    ),
    # Help & Session Controls
    PaletteItem(
        name="/help",
        description="Show workspace help, keybindings, and command guide",
        category="HELP",
        tag="HELP",
        aliases=["help", "?"],
    ),
    PaletteItem(
        name="/new",
        description="Clear in-memory conversation context (confirmation required)",
        category="HELP",
        tag="CONFIRM",
        aliases=["new", "clear", "reset"],
    ),
    PaletteItem(
        name="/privacy reset",
        description="Forget remembered remote-send approvals and ask again next time",
        category="HELP",
        tag="PRIVACY",
        aliases=["reset-remote-consent", "forget-remote-approvals"],
    ),
    PaletteItem(
        name="/exit",
        description="Close interactive TUI and return to terminal",
        category="HELP",
        tag="EXIT",
        aliases=["exit", "quit", "q"],
    ),
]


def filter_palette(items: List[PaletteItem], query: str) -> List[PaletteItem]:
    """
    Deterministically filters items by query across name, description,
    category, and aliases.
    """
    cleaned = (query or "").strip().lower()
    if not cleaned:
        return list(items)

    # Strip leading slash if user typed /something
    token_str = cleaned[1:] if cleaned.startswith("/") else cleaned
    tokens = token_str.split()

    matched: List[PaletteItem] = []
    prefix_matched: List[PaletteItem] = []
    exact_matched: List[PaletteItem] = []

    for item in items:
        # Full text for matching
        item_name_clean = item.name.lstrip("/").lower()
        search_blob = f"{item.name} {item.description} {item.category} {' '.join(item.aliases)}".lower()

        # Put an exact command at the top so `/route mode` doesn't select `/route`.
        if cleaned and (
            item.name.lower() == cleaned
            or item_name_clean == token_str
            or token_str in [alias.lower().lstrip("/") for alias in item.aliases]
        ):
            exact_matched.append(item)
        elif item.name.lower().startswith(cleaned) or item_name_clean.startswith(token_str):
            prefix_matched.append(item)
        elif all(token in search_blob for token in tokens):
            matched.append(item)

    return exact_matched + prefix_matched + matched


def render_palette_panel(
    items: List[PaletteItem],
    selected_index: int,
    query: str,
    width: int = 80,
    max_visible: int = 7,
) -> Panel:
    """
    Renders the palette overlay matching the UX specification wireframe:
    ╭─ COMMANDS ────────────────────────────────────────────────────────────────╮
    │ Filter: /key revo                                                        │
    │                                                                          │
    │  SECURITY / DATA                                                         │
    │  ❯ /key revoke     Revoke an account credential            CONFIRM       │
    │    /key remove     Permanently remove credential metadata  CONFIRM       │
    │                                                                          │
    │  ↑/↓ move · Tab insert · Enter choose · Esc close                        │
    ╰──────────────────────────────────────────────────────────────────────────╯
    """
    content = Text()
    content.append("Filter: ", style="bold")
    content.append(f"{query}\n\n", style="bold cyan")

    if not items:
        content.append(f"  No commands matching '{query}'.\n", style="yellow")
        content.append("  Type /help for command list or Esc to close.\n\n", style="dim")
    else:
        # Windowing: clamp selection and window range safely
        clamped_idx = max(0, min(selected_index, len(items) - 1))
        if len(items) <= max_visible:
            start_idx = 0
            visible_items = items
        else:
            half_window = max_visible // 2
            start_idx = max(0, min(clamped_idx - half_window, len(items) - max_visible))
            visible_items = items[start_idx : start_idx + max_visible]

        current_category = ""
        for rel_idx, item in enumerate(visible_items):
            abs_idx = start_idx + rel_idx
            is_selected = (abs_idx == clamped_idx)

            if item.category != current_category:
                current_category = item.category
                content.append(f"  {current_category}\n", style="bold magenta dim")

            marker = "❯ " if is_selected else "  "
            marker_style = "bold cyan" if is_selected else "dim"
            content.append(f"  {marker}", style=marker_style)

            # Command name
            cmd_style = "bold white" if is_selected else "white"
            content.append(f"{item.name:<16}", style=cmd_style)

            # Truncate description to fit terminal width
            desc_width = max(20, width - 42)
            desc = item.description
            if len(desc) > desc_width:
                desc = desc[:desc_width - 1] + "…"
            content.append(f"{desc:<{desc_width}}", style="dim")

            # Tag
            tag_style = "bold yellow" if item.tag == "CONFIRM" else "bold green" if item.tag == "READ-ONLY" else "cyan"
            content.append(f" {item.tag}\n", style=tag_style)

        if len(items) > max_visible:
            content.append(f"\n  [dim](Showing {start_idx + 1}-{start_idx + len(visible_items)} of {len(items)} matching commands)[/dim]\n")
        else:
            content.append("\n")

    content.append("  ↑/↓ move · Tab insert · Enter choose · Esc close", style="dim")

    box_style = ASCII if width < 60 else ROUNDED
    return Panel(
        content,
        title="COMMANDS",
        box=box_style,
        border_style="cyan",
        width=min(width, 90),
        expand=False,
    )


def show_palette_interactive(
    initial_query: str = "",
    console_instance: Optional[Console] = None,
) -> Optional[str]:
    """
    Interactive slash command palette overlay.
    Allows user to filter with typeahead, browse with arrow keys,
    insert via Tab, or choose via Enter.
    Returns the chosen command string (e.g. '/patch apply') or None if cancelled.
    """
    c = console_instance or console
    kb = KeyBindings()
    selected_idx: int = 0
    previous_query = initial_query

    def matching_items(query: str) -> List[PaletteItem]:
        nonlocal selected_idx, previous_query
        if query != previous_query:
            previous_query = query
            selected_idx = 0
        return filter_palette(COMMAND_REGISTRY, query)

    @kb.add("escape")
    def _esc(event):
        event.app.exit(result=None)

    @kb.add("tab")
    def _tab(event):
        nonlocal selected_idx
        cur_filtered = matching_items(event.app.current_buffer.text)
        if cur_filtered:
            idx = selected_idx % len(cur_filtered)
            event.app.exit(result=cur_filtered[idx].name)
        else:
            event.app.exit(result=event.app.current_buffer.text)

    @kb.add("enter")
    def _enter(event):
        nonlocal selected_idx
        cur_filtered = matching_items(event.app.current_buffer.text)
        if cur_filtered:
            idx = selected_idx % len(cur_filtered)
            event.app.exit(result=cur_filtered[idx].name)
        else:
            event.app.exit(result=event.app.current_buffer.text)

    @kb.add("up")
    def _up(event):
        nonlocal selected_idx
        cur_filtered = matching_items(event.app.current_buffer.text)
        if cur_filtered:
            selected_idx = (selected_idx - 1) % len(cur_filtered)

    @kb.add("down")
    def _down(event):
        nonlocal selected_idx
        cur_filtered = matching_items(event.app.current_buffer.text)
        if cur_filtered:
            selected_idx = (selected_idx + 1) % len(cur_filtered)

    def get_toolbar():
        from prompt_toolkit.application.current import get_app
        try:
            buf_text = get_app().current_buffer.text
        except Exception:
            buf_text = initial_query
        cur = matching_items(buf_text)
        term_width = shutil.get_terminal_size((80, 24)).columns
        panel = render_palette_panel(cur, selected_idx, buf_text, width=min(term_width, 90))
        with c.capture() as capture:
            c.print(panel)
        return to_formatted_text(ANSI(capture.get()))

    try:
        chosen = prompt(
            "Filter command (Tab/Enter choose, Esc close): ",
            default=initial_query,
            key_bindings=kb,
            bottom_toolbar=get_toolbar,
        )
        if chosen is None:
            return None
        chosen = chosen.strip()
        if not chosen:
            all_items = filter_palette(COMMAND_REGISTRY, "")
            return all_items[selected_idx % len(all_items)].name if all_items else None

        cur_filtered = filter_palette(COMMAND_REGISTRY, chosen)
        if cur_filtered:
            return cur_filtered[selected_idx % len(cur_filtered)].name
        return chosen
    except (KeyboardInterrupt, EOFError):
        return None


def find_command_by_name(command_name: str) -> Optional[PaletteItem]:
    """Finds a palette item by its exact command name."""
    norm = command_name.strip().lower()
    for item in COMMAND_REGISTRY:
        if item.name.lower() == norm or norm in [a.lower() for a in item.aliases]:
            return item
    return None


def suggest_closest_command(command_name: str) -> Optional[str]:
    """Suggests the closest matching canonical command for a typo."""
    all_names = [item.name for item in COMMAND_REGISTRY]
    matches = difflib.get_close_matches(command_name.strip().lower(), all_names, n=1, cutoff=0.3)
    return matches[0] if matches else None
