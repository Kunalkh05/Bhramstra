# BRAHMASTRA AI — Interactive TUI Architecture Specification

**Document Type:** Technical Architecture & Design Document  
**Author / Role:** Architecture Analyst  
**Feature:** Interactive Terminal UI Architecture  
**Status:** **APPROVED SPECIFICATION**  

---

## 1. System Layering

```text
+--------------------------------------------------------------------------+
|                                USER                                      |
+--------------------------------------------------------------------------+
         |                                                  |
         | Direct CLI (`bra doctor`, etc.)                  | Bare CLI (`bra`)
         v                                                  v
+-------------------------------+                  +-----------------------+
|  src/brahmastra/cli/          |                  |  src/brahmastra/tui/  |
|  - app.py (Typer application) |<-----------------|  - app.py (Main loop) |
|  - commands/* (CLI handlers)  |                  |  - navigation.py      |
+-------------------------------+                  |  - menu.py            |
         |                                         |  - search.py          |
         |                                         |  - prompts.py         |
         |                                         |  - screens/*.py       |
         |                                         +-----------------------+
         |                                                  |
         +------------------------+-------------------------+
                                  |
                                  v
+--------------------------------------------------------------------------+
|  src/brahmastra/application/use_cases/                                   |
|  - routing_use_cases.py         - analysis_use_cases.py                  |
|  - credential_use_cases.py      - execution_use_cases.py                 |
|  - org_use_cases.py             - model_registry_use_cases.py            |
|  - usage_use_cases.py           - patch_use_cases.py                     |
|  - evaluation_use_cases.py      - doctor.py                              |
+--------------------------------------------------------------------------+
                                  |
                                  v
+--------------------------------------------------------------------------+
|  src/brahmastra/domain/ & src/brahmastra/infrastructure/                 |
|  - Domain: RoutingEngine, Inspector, Policy, EvaluationEngine            |
|  - Infrastructure: Native Vaults, Database Session, Providers            |
+--------------------------------------------------------------------------+
```

---

## 2. Dependency Selection: `prompt_toolkit`

- **Dependency Spec:** `prompt_toolkit>=3.0.40`
- **Sub-dependencies:** `wcwidth` (pure Python)
- **Zero Native Extensions:** No C/C++ build toolchains or system headers required.
- **Portability:**
  - **macOS / Linux:** POSIX VT100, termios, standard input stream handling.
  - **Windows:** Native `win32` console input API via `prompt_toolkit.input.win32`.
  - **Python Range:** Fully compatible across Python 3.10, 3.11, 3.12, and 3.13.
- **Licensing:** BSD 3-Clause (fully compliant with project Apache-2.0).

---

## 3. Module Breakdown & Contracts

### 3.1 `src/brahmastra/cli/app.py` (CLI Entrypoint & TTY Detection)
The top-level Typer application callback is enhanced with `invoke_without_command=True`.
```python
@app.callback(invoke_without_command=True)
def main_callback(ctx: typer.Context, version: Optional[bool] = ...):
    if ctx.invoked_subcommand is None:
        if sys.stdin.isatty() and sys.stdout.isatty():
            from brahmastra.tui.app import run_tui
            run_tui()
        else:
            # Fall back to printing Typer help cleanly in non-interactive / piped environments
            console.print(ctx.get_help())
            raise typer.Exit()
```

### 3.2 `src/brahmastra/tui/navigation.py`
A stack-based screen navigation manager:
- `NavigationStack`:
  - `push(screen_name, state)`
  - `pop()` $\rightarrow$ returns to previous screen
  - `current()` $\rightarrow$ active screen
  - `reset()` $\rightarrow$ return to root menu

### 3.3 `src/brahmastra/tui/menu.py`
Menu models and registry:
- `MenuItem(id, label, description, handler, category)`
- `Menu(title, items, is_searchable=True)`
- Methods to render menu choices and filter items matching a search query.

### 3.4 `src/brahmastra/tui/search.py`
Incremental fuzzy/substring search over menu titles and descriptions:
- Pressing `/` enters search mode.
- Typing dynamically narrows the menu.
- `Esc` or clearing the input exits search mode.

### 3.5 `src/brahmastra/tui/prompts.py`
Safe, reusable interaction helpers built with `prompt_toolkit`:
- `prompt_select(title, choices, default=None)`: Arrow-key single choice.
- `prompt_text(message, default="", validator=None)`: Text input.
- `prompt_secret(message)`: Masked input (`is_password=True`) for credentials.
- `prompt_confirm(message, default=False)`: Boolean confirmation (`[y/N]`).

### 3.6 `src/brahmastra/tui/screens/`
Each screen encapsulates UI presentation and input gathering for a domain feature, delegating all operations to existing use cases:
- `doctor_screen.py`: Displays system diagnostics.
- `route_screen.py`: Prompts task & preferences, runs simulation, explains decision.
- `run_screen.py`: Prompts task, confirms execution, calls `execute_routed_task`, renders streaming/result.
- `analyze_screen.py`: Scans directory, renders AST & secret findings.
- `org_screen.py`: List, create, and switch organization profiles.
- `provider_screen.py`: List, register, and manage providers.
- `key_screen.py`: List credentials, store masked secrets, rotate, revoke with confirmation.
- `models_screen.py`: Sync models from providers, browse cached models.
- `usage_screen.py`: Summary metrics and recent request log.
- `patch_screen.py`: Preview diffs, evaluate command safety, apply patches with confirmation.
- `test_screen.py`: Run isolated tests with timeouts.
- `eval_screen.py`: List and execute model benchmark evaluations.

---

## 4. Error Handling & Lifecycle Boundaries

1. **`KeyboardInterrupt` / `Ctrl+C` Handling:**
   - Any screen caught in a prompt catches `KeyboardInterrupt` gracefully, cancels the immediate prompt, and returns to the menu without crashing.
   - At the root menu, `Ctrl+C` or selecting `Exit` terminates the process cleanly with exit code 0.
2. **Exception Containment:**
   - Errors from application use cases (e.g., `ProviderError`, `VaultError`, `PermissionError`) are caught, displayed in formatted Rich error panels, and the user is prompted to press `Enter` to return to the menu. No raw stack traces leak to the console.
3. **No Piped Execution Interference:**
   - Non-TTY invocations (`bra | cat`, `echo "hello" | bra`) never execute TUI code and behave as standard CLI tools.
