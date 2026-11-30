# BRAHMASTRA AI

> **A provider-independent AI orchestration platform and developer CLI assistant.**

BRAHMASTRA is built from first principles as a modular monolith designed to give developers total control over AI model routing, multi-account credential management, organization isolation, and repository-aware coding assistance.

---

## Key Pillars

1. **Provider Independence:** First-class support for cloud APIs (OpenRouter) and local runtimes (Ollama) behind a normalized provider contract.
2. **Credential Organization Management (COM):** Strict organization isolation. Secrets are kept in the OS credential vault (macOS Keychain), never in SQLite, configuration files, or logs.
3. **Cross-Architecture Mac Compatibility:** Fully tested and supported on macOS across both Apple Silicon (`arm64`) and Intel (`x86_64`) architectures.
4. **Explainable Routing:** Clear, constraint-based model selection without hidden black-box logic.
5. **Controlled Execution:** Untrusted model output; explicit approval required for file writes and shell execution.

---

## Quickstart

### Prerequisites
- macOS (Apple Silicon `arm64` or Intel `x86_64`) or Linux.
- Python 3.10 or higher (tested on Python 3.13).

### Installation (Development Mode)

```bash
# 1. Clone repository & navigate to directory
cd "/Users/kunalkhande/Project /Bhramstra"

# 2. Create and activate a virtual environment
python3 -m venv .venv
source .venv/bin/activate

# 3. Install in editable mode with development tools
pip install -e ".[dev]"

# 4. Verify installation
brahmastra --help
brahmastra --version
brahmastra doctor
```

### Usage Modes

BRAHMASTRA AI supports both an interactive keyboard-driven Terminal UI (TUI) and direct CLI subcommands:

#### 1. Interactive Terminal UI (TUI)
Simply run `bra`, `brahma`, or `brahmastra` without any arguments in your terminal:

```bash
bra
```

- **Conversation:** Type a request and press `Enter`; use `Ctrl+J` to add a line. `Ctrl+G` opens the draft in `$EDITOR`.
- **Command picker:** Type `/` to open the searchable action palette, then filter by command and press `Enter`. Use the arrow keys to move through matches and `Esc` to close it.
- **Choose a model:** Run `/model` to search cached models for the active organization, or select **Auto route** to let BRAHMASTRA choose each time. The current selection appears in the workspace status.
- **Choose a route policy:** Run `/route mode` for automatic, local-only, cloud-first, or balanced routing. The choice applies to the current workspace session.
- **Choose input processing:** Run `/input` to select **Native media**, **PDF visual**, or **Local text**. Native media sends supported original bytes only on a compatible provider/model route. PDF visual requires `pip install -e '.[pdf-visual]'`; it renders at most ten evenly sampled pages locally, sends the page images and extracted selectable text through a vision-capable route, and never sends the original PDF bytes. Sampling may omit pages. Local text runs OCR/transcription on this machine, sends derived text only, and requires `pip install -e '.[ocr,asr,video]'`; OCR also requires the system Tesseract executable, and ASR uses only a cached/local model selected by `BRAHMASTRA_WHISPER_MODEL` (default `base`). Local video mode samples up to ten frames for OCR and transcribes its audio track when present; it does not provide full visual video understanding. These settings are independent of route locality: a remote model always requires a send review.
- **Select context:** Run `/attach` or choose it from the `/` palette to search project files and directories and insert the selected `@path` into your draft. To attach a specific local file directly, use `/attach "~/Documents/brief.pdf"`; paths outside the project are read-only and receive the same type, size, and protected-file checks. The composer shows referenced files in its context strip; edit the `@path` text directly or use `/attachments` to remove a reference. You can also type `@` and use Tab completion. Selected paths stay editable in the draft until you send it.

### Semantic project search (embeddings)

Embedding models are discovered independently from chat models because many chat models do not produce vectors. OpenRouter uses its embedding-model catalog; Ollama lists installed models that declare embedding support. Use the embedding model consistently for indexing and searching:

```bash
brahmastra embeddings models
brahmastra embeddings index . --account openrouter-personal --model openai/text-embedding-3-small
brahmastra embeddings search "where is authentication configured?" --account openrouter-personal --model openai/text-embedding-3-small
```

BRAHMASTRA reads supported text, PDF, Office, and CSV content using its bounded file readers, sends eligible text to the selected provider for vectors, and stores chunk text and vectors in the local SQLite database. Secret/generated folders are skipped. Add `--local-media` to OCR images/PDFs and transcribe audio/video locally before embedding; this requires the optional `.[ocr,asr,video]` dependencies and their local runtime tools/models. Local Ollama models keep embedding requests on the configured Ollama runtime. Each organization, project path, account, and embedding model has a separate index. `brahmastra embeddings index` can omit `--account` or `--model` when exactly one compatible model is available. In the TUI, use `/embeddings models`, `/embeddings index`, and `/embeddings search <query>`.

For chat, the first remote send asks for approval. Approving remembers that exact organization/project/provider-account/model route, so later prompts send on Enter without another confirmation. Local model runs send immediately. Use `/privacy reset` to forget saved remote-route approvals and be asked again.
- **Reference project or external context:** Include a file or directory with `@path`, for example `Summarize @docs/brief.pdf`, `Compare @data/sales.xlsx with the project`, or `Explain @src/`. Use an explicit absolute path (or `~/...`) to attach a local document outside the project. Directory mentions provide a bounded, names-only manifest; attach specific files when you want their contents included. Text, CSV, and supported document formats are extracted locally and labeled by source. Install `pip install -e '.[documents]'` for PDF, XLSX, and create-only DOCX support.
- **Agent execution mode:** `/mode` opens Plan (read-only project inspection; no file proposal tools are exposed, and the response stays in a Plan review card) and Ask (stage edits, then review each proposed diff). This mode is independent from `/model`, `/route`, and `/input`.
- **Project agent:** For natural-language tasks, BRAHMASTRA can list, search, and read supported project files, then stage proposed file contents. It shows tool-level progress without printing file contents and presents each diff for approval before writing. In Ask mode, it can also request build, formatter, or test commands; each exact command gets a separate risk and approval card before running without a shell, with a timeout and bounded output. Approved command output stays in this session as untrusted context and is listed in the next remote-consent preview. Commands run with your OS account's access and are not sandboxed to the project directory. This requires a cached model/provider route that advertises function calling.
- **Media and project-editing support:** PNG, JPEG, WebP, and GIF inputs can be sent to a cached vision-capable model. Bounded raster images embedded in DOCX, PPTX, and XLSX files are extracted and routed as images; the pre-send preview shows each one. Audio and MP4/MPEG/MOV/WebM inputs can be sent through OpenRouter only when the selected model advertises the corresponding capability; format support remains provider-specific. Ollama currently supports image input but not audio, native PDF, or video transport. Selectable PDF text is extracted locally; scanned/mixed PDFs can use OpenRouter's PDF parser/OCR, or `/input pdf-visual` can render up to ten sampled pages locally and send the images through a vision-capable route. The PDF visual preview states that the original file is not sent. The project agent can stage simple `.xlsx` cell values, formulas, and number formats for explicit semantic review before applying; it does not calculate formulas and refuses workbooks with unsupported macro, external-data, pivot, or control parts. It can create new `.docx` reports from reviewed headings, paragraphs, lists, tables, page breaks, and project PNG/JPEG images; existing DOCX files and PPTX files cannot yet be edited or rewritten. Broader workbook editing is also unsupported. Unsupported inputs stop with a clear message instead of being silently omitted.
- **Approvals:** Review the displayed diff or action details, then use the highlighted keyboard choices to approve or deny. Cancellation keeps the safe default.
- **Exit:** Press `Ctrl+C` twice or run `/exit`.

#### 2. Direct CLI Subcommands (Scriptable & Non-Interactive)
All commands can also be executed directly for terminal automation, scripting, and CI pipelines:

```bash
bra doctor                     # Run local environment diagnostics
bra route "Refactor auth" --model qwen2.5-coder:14b  # Simulate a pinned model route
bra run "Generate test suite" --model claude-sonnet   # Execute using a pinned model
bra analyze .                  # Perform AST inspection & secret scan
bra key list                   # View stored credentials in OS Vault
bra models list                # Inspect cached model catalog
bra usage                      # Review token consumption & costs
bra patch preview src/app.py repl.py  # Review unified syntax diff
bra test                       # Run sandboxed test execution
bra eval list                  # View benchmark suites
```

---

## Project Status

- **Current focus:** Making BRAHMASTRA a provider-independent coding workspace with multimodal context, organization-scoped model routing, and explicit review before project changes.
- **Implemented foundation:** Interactive TUI, organization-scoped model picker, routing policies, native and local media paths, safe document readers, bounded project tools, Plan and Ask modes, staged text/workbook/document changes, and separately approved commands.
- **Known limits:** Clipboard image/video paste, transcript streaming, session resume/compaction, broad Office-format editing, a true OS command sandbox, and post-change verification automation are not implemented. Media support depends on optional readers, adapter serialization, and the selected model's declared capability; unsupported formats are reported rather than guessed.
- **Detailed status and design:** See [Multimodal Project Agent: Research and Architecture](docs/architecture/multimodal-agent-architecture.md).

---

## Documentation

- [Architecture Overview](docs/architecture.md)
- [Concepts for Beginners](docs/concepts-for-beginners.md)
- [Security Model & Safeguards](docs/security.md)
- [Development Log](docs/development-log.md)
