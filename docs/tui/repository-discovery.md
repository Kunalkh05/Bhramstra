# BRAHMASTRA AI — Interactive TUI Phase 0: Repository Discovery & Architectural Reconnaissance

**Date:** 2026-11-15  
**Branch:** `feat/interactive-tui`  
**Base Commit / Head SHA:** `c3e40e363f58a2e01194b009c828b7dc8fef1296`  
**Target Capability:** Keyboard-driven interactive Terminal UI (TUI) overlay over existing application services  
**Status:** **PHASE 0 COMPLETE (GATE 0: AWAITING HUMAN APPROVAL)**  

---

## 1. Executive Summary

This reconnaissance audit inspects the current BRAHMASTRA AI repository architecture, CLI registration, application use cases, security boundaries, dependency footprint, and test harness in accordance with the *BRAHMASTRA Interactive TUI Development Harness*.

**Core Principles Maintained:**
1. **Zero CLI Regressions:** Direct CLI commands (`bra doctor`, `bra route`, `bra run`, `bra analyze`, `bra key`, `bra provider`, etc.), `--help`, `--version`, and CI/automation pipelines remain 100% backward compatible.
2. **Layer Separation:** The TUI is purely a presentation layer. It invokes existing application services in `src/brahmastra/application/use_cases/` and never directly touches HTTP clients, OS vaults, raw database connections, or subprocess execution.
3. **No Phantom Capabilities:** The root menu and workflows correspond strictly to real, implemented commands and use cases.
4. **Security Integrity:** The TUI does not bypass tenant scoping, does not accept secrets via CLI arguments, never displays raw secrets, and enforces confirmation on destructive operations.

---

## 2. Git State & Working Tree Audit

- **Current Branch:** `feat/interactive-tui` (branched cleanly from `main`)
- **HEAD Commit SHA:** `c3e40e363f58a2e01194b009c828b7dc8fef1296`
- **Working Tree Status:** Clean (`git status --short` reported no modified or untracked source files).
- **Console Script Aliases:** Configured in `pyproject.toml` and verified in `.venv/bin`:
  - `brahmastra = "brahmastra.cli.app:main"`
  - `brahma = "brahmastra.cli.app:main"`
  - `bra = "brahmastra.cli.app:main"`

---

## 3. Existing CLI Command Inventory & Service Mapping

Every command registered in `src/brahmastra/cli/app.py` and `src/brahmastra/cli/commands/` was audited and traced to its application use case and domain service:

| CLI Command Group / Subcommand | CLI Module Path | Underlying Application Service | Domain / Infrastructure Component | TUI Menu Candidate |
|---|---|---|---|:---:|
| `bra route <prompt>` | `src/brahmastra/cli/commands/route.py` | `routing_use_cases.simulate_task_routing` | `RoutingEngine`, `ModelRegistry` | **Yes** (Simulate model routing) |
| `bra run <prompt>` | `src/brahmastra/cli/commands/route.py` | `routing_use_cases.execute_routed_task` | `ProviderFactory`, `OllamaAdapter`, `OpenRouterAdapter` | **Yes** (Run AI prompt) |
| `bra analyze <path>` | `src/brahmastra/cli/commands/analyze.py` | `analysis_use_cases.inspect_codebase` | `RepositoryInspector` (AST, secrets, tokens) | **Yes** (Analyze repository) |
| `bra test <path>` | `src/brahmastra/cli/commands/test_cmd.py` | `execution_use_cases.execute_isolated_test` | `ControlledTestRunner` (process group sandbox) | **Yes** (Run isolated tests) |
| `bra doctor` | `src/brahmastra/cli/commands/doctor.py` | `doctor.run_doctor` | Environment, OS Vault, Ollama daemon, SQLite | **Yes** (System diagnostics) |
| `bra org (list, create, switch, current)` | `src/brahmastra/cli/commands/org.py` | `org_use_cases.*` (`create_organization`, `list_organizations`, `set_active_organization`) | SQLite DB session, `Organization` model | **Yes** (Manage organizations) |
| `bra provider (register, list, delete)` | `src/brahmastra/cli/commands/provider.py` | `credential_use_cases.*` (`register_provider_account`, `list_provider_accounts`) | SQLite DB session, `ProviderAccount` model | **Yes** (Manage providers/accounts) |
| `bra key (set, list, rotate, revoke, test)` | `src/brahmastra/cli/commands/key.py` | `credential_use_cases.*` (`store_provider_credential`, `rotate_provider_credential`, `revoke_provider_credential`, `get_credential_secret`) | OS Vault (`VaultFactory`: Keychain / SecretService / WinCred) | **Yes** (Manage credentials) |
| `bra models (sync, list)` | `src/brahmastra/cli/commands/models.py` | `model_registry_use_cases.*` (`sync_provider_models`, `list_cached_models`) | `ModelRegistry`, SQLite DB | **Yes** (Browse/sync models) |
| `bra usage (summary, log)` | `src/brahmastra/cli/commands/usage.py` | `usage_use_cases.*` (`get_usage_summary`, `list_usage_records`) | `UsageRecord` model, micro-dollar tracking | **Yes** (Inspect usage & costs) |
| `bra patch (preview, apply, eval-cmd)` | `src/brahmastra/cli/commands/patch.py` | `patch_use_cases.*` (`preview_patch`, `apply_patch`), `command_policy.evaluate_command_safety` | `DiffEngine`, `CommandPolicyEvaluator` | **Yes** (Review patches & command policy) |
| `bra eval (run, list)` | `src/brahmastra/cli/commands/eval_cmd.py` | `evaluation_use_cases.*` (`run_benchmark_evaluation`, `list_available_benchmarks`) | `EvaluationEngine`, canonical benchmark suite | **Yes** (Run model evaluations) |

---

## 4. TUI Library Evaluation & Dependency Recommendation

In accordance with Section 2 of the harness, candidate libraries were evaluated against strict criteria:
- Compatibility with Python 3.10, 3.11, 3.12, 3.13
- Operating system support (macOS Darwin, Linux x86/ARM, Windows x86 ConHost & Terminal)
- Non-TTY handling and pipe safety
- ANSI / No-Color mode handling
- License compatibility (Apache-2.0)
- Minimal dependency footprint

### Comparison Matrix

| Evaluation Dimension | `prompt_toolkit` (Direct) | `questionary` (Wrapper) | `Textual` (Full TUI Framework) | `curses` / `readchar` (Raw) |
|---|:---:|:---:|:---:|:---:|
| **Dependency Footprint** | Low (only `wcwidth`) | Low (`prompt_toolkit` + `wcwidth`) | High (large widget tree, async runtime) | Fragmented (`windows-curses` needed on Windows) |
| **Windows Support** | Native (Win32 Console & Windows Terminal) | Native (via `prompt_toolkit`) | Supported | Fragile / requires binary wheel on Windows |
| **Arrow Navigation (Up/Down)** | Native (`Menu`, `Buffer`, key bindings) | Native (`select`, `checkbox`) | Native | Manual escape code parsing |
| **Search Filtering (`/`)** | First-class incremental search support | Requires custom prompt chaining | Built-in | Manual implementation |
| **Esc / Ctrl+C Handling** | Native keybinding handler stack | Throws `KeyboardInterrupt` | Event loop modal | Terminal signal traps |
| **Secret Masking** | Native `is_password=True` | Native `questionary.password()` | Native | Complex raw mode handling |
| **Non-TTY Detection** | Built-in `isatty()` checks | Fails if non-interactive without fallback | Requires interactive terminal | Fragile |
| **License** | BSD 3-Clause (Apache-2.0 compatible) | MIT (Apache-2.0 compatible) | MIT | Python PSF / MIT |

### Recommendation
**Selected Stack: `prompt_toolkit` + existing `Rich`**
- **Why:** `prompt_toolkit` is already the industry standard foundation used across production Python CLIs (e.g., IPython, pgcli, AWS CLI v2 interactive prompts). It introduces zero heavy C-extensions, fully supports Windows ConHost/Terminal, macOS Terminal/iTerm, and Linux consoles, and provides native support for:
  - Up/Down arrow selection
  - Forward slash (`/`) live fuzzy/substring searching
  - `Esc` key to return to parent menu
  - `Ctrl+C` graceful cancellation
  - Secret masking for sensitive inputs
- **Rendering:** All cards, tables, diffs, diagnostics, and reports will continue to use the already-installed `Rich` library, ensuring 100% visual and structural consistency with existing CLI outputs.

---

## 5. Architectural Design & Entry Behavior

### 5.1 Invocation Flow

```
                      CLI Invocation (`bra`)
                                |
               Did user pass arguments or flags?
                              /   \
                            YES    NO
                            /        \
           Standard Typer Dispatch    Is stdout and stdin an interactive TTY?
             (`bra doctor`,                    /                   \
              `bra run "..."`,                YES                   NO
              `bra --help`, etc.)              |                     |
                                       Launch Interactive     Print Typer Help
                                          TUI Menu             (non-interactive fallback)
```

### 5.2 Proposed Directory & Module Structure

```
src/brahmastra/
  cli/
    app.py                     # Entrypoint with TTY bare-command detector
    commands/                  # Existing direct Typer commands (unchanged)
  tui/
    __init__.py
    app.py                     # Interactive TUI main loop and state manager
    navigation.py              # Menu state stack (Push/Pop/Esc back navigation)
    menu.py                    # Root and submenu definitions matching real commands
    search.py                  # Live `/` search filter over menu items
    prompts.py                 # Safe keyboard prompts (text, select, masked secret, confirm)
    screens/                   # Guided workflow presenters (calling use cases directly)
      doctor_screen.py         # Diagnostic check presenter
      route_screen.py          # Route simulation wizard
      run_screen.py            # AI Prompt execution wizard
      analyze_screen.py        # Codebase AST & secret scanner
      org_screen.py            # Organization manager
      provider_screen.py       # Provider account manager
      key_screen.py            # Vault credential manager
      models_screen.py         # Model sync & browser
      usage_screen.py          # Token usage and cost explorer
      patch_screen.py          # Unified diff & command safety reviewer
      test_screen.py           # Isolated test runner wizard
      eval_screen.py           # Benchmark evaluator
```

---

## 6. Security & Safe Execution Boundary Analysis

1. **Credential Vault Guard:**
   - Raw secrets are NEVER displayed in menus or summary panels.
   - Secrets are collected exclusively via masked prompts (`is_password=True`) directly into in-memory variables.
   - Operations delegate immediately to `credential_use_cases.store_provider_credential` which delegates to the native OS Vault (`Security.framework`, `SecretService`, `win32cred`).
2. **Destructive Action Confirmations:**
   - Operations that revoke keys, delete organizations, delete accounts, or apply patches require an explicit confirmation prompt displaying the target name/account.
3. **Execution Sandbox:**
   - Test execution wizard delegates exclusively to `ControlledTestRunner` with strict timeout controls and process group isolation.
   - Command policy evaluation is displayed before any command is approved.
4. **Read-Only Guarantees:**
   - Repository analysis (`analyze`) remains strictly read-only AST inspection with no file modifications.

---

## 7. Phased Implementation Plan & Approval Gates

- **Phase 0:** Repository Reconnaissance & Architectural Plan (*Current — Complete*)
  - **Gate 0:** Human review and approval of `docs/tui/repository-discovery.md` and `prompt_toolkit` dependency addition.
- **Phase 1:** Detailed UX & Architecture Specifications (`docs/tui/ux-spec.md`, `docs/tui/architecture.md`, `docs/tui/test-plan.md`)
  - **Gate 1:** Human review and approval of UX contracts and test plan.
- **Phase 2:** TUI Foundation (TTY detection, Root Menu, Up/Down/Enter/Esc/Ctrl+C, `/` search, resize, no-color mode, hermetic navigation tests)
  - **Gate 2:** Verification of navigation tests and non-TTY fallback.
- **Phase 3:** Guided Workflows (System diagnostics, Route/Run prompt, Analysis, Models/Providers, Organizations, Credentials, Usage, Patches, Tests, Evaluations)
  - **Gate 3:** Verification of service delegation and workflow integration tests.
- **Phase 4:** Security, Reliability, & Accessibility Audit (`docs/tui/security-review.md`)
  - **Gate 4:** Verification of secret masking, destructive confirmations, and cancellation cleanup.
- **Phase 5:** Cross-Platform GitHub Actions Matrix Verification (macOS, Linux x86_64, Linux ARM64, Windows x86_64 across Python 3.10–3.13)
  - **Gate 5:** 100% green remote CI run.
- **Phase 6:** Documentation & Release Readiness (`docs/tui/final-implementation-report.md`)
  - **Gate 6:** Human approval for merge and version tag.

---

## 8. Expected File Changes in Phase 1 & 2

### Dependency File:
- `pyproject.toml`: Add `"prompt_toolkit>=3.0.40"` to `dependencies`.

### Source Files to Add:
- `src/brahmastra/tui/__init__.py`
- `src/brahmastra/tui/app.py`
- `src/brahmastra/tui/navigation.py`
- `src/brahmastra/tui/menu.py`
- `src/brahmastra/tui/search.py`
- `src/brahmastra/tui/prompts.py`
- `src/brahmastra/tui/screens/*.py`

### Source Files to Modify:
- `src/brahmastra/cli/app.py`: Update `main_callback(ctx: typer.Context)` to check `ctx.invoked_subcommand is None` and conditionally launch the interactive TUI if stdin/stdout are interactive TTYs.

### Tests to Add:
- `tests/unit/test_tui_navigation.py`: Hermetic tests verifying Up/Down, Enter, Esc, search, and Ctrl+C.
- `tests/unit/test_tui_entry.py`: Tests verifying bare `bra` launches TUI only on TTY, while pipes/scripts fall back safely and direct CLI commands (`bra doctor`, `bra run`, `bra --help`) remain unchanged.
- `tests/unit/test_tui_workflows.py`: Mocked service integration tests proving TUI delegates to use cases.

---

## 9. Gate 0 Status & Recommendation

- **Reconnaissance Status:** **SUCCESSFUL**
- **Existing Tests:** 280 / 280 passing locally and in CI.
- **Direct CLI Impact:** Zero breaking changes.
- **Recommendation:** **PROCEED TO GATE 1 (UX & Architecture Specification)** upon human approval.
