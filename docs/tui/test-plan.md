# BRAHMASTRA AI — Interactive TUI Test & Reliability Plan

**Document Type:** Test Strategy & Reliability Plan  
**Author / Role:** Test & Reliability Engineer  
**Feature:** Interactive Terminal UI  
**Status:** **APPROVED PLAN**  

---

## 1. Test Architecture

The TUI test suite is organized into three distinct verification layers:

1. **Unit & Navigation Tests (`tests/unit/test_tui_navigation.py`):**
   - Hermetic tests for `NavigationStack` push, pop, Esc handling, and root boundaries.
   - Menu generation, item registration, and `/` search filtering.
   - Custom keybinding handlers and prompt cancellation logic.

2. **Entrypoint & CLI Compatibility Tests (`tests/unit/test_tui_entry.py`):**
   - Bare `bra` execution on interactive TTY triggers `run_tui()`.
   - Bare `bra` execution in non-interactive environment (`stdin.isatty() == False` or `stdout.isatty() == False`) displays help and exits cleanly without launching TUI.
   - All direct CLI commands (`bra doctor`, `bra route`, `bra run`, `bra key`, `bra provider`, `bra --help`, `bra --version`) work 100% unchanged.
   - Console script aliases (`bra`, `brahma`, `brahmastra`) all resolve and preserve CLI behavior.

3. **Workflow Integration Tests (`tests/unit/test_tui_workflows.py`):**
   - Mocked user interactions through each of the 12 screens to verify that user input maps correctly to application use case parameters:
     - `doctor_screen` $\rightarrow$ calls `run_doctor`
     - `route_screen` $\rightarrow$ calls `simulate_task_routing`
     - `run_screen` $\rightarrow$ calls `execute_routed_task`
     - `analyze_screen` $\rightarrow$ calls `inspect_codebase`
     - `key_screen` $\rightarrow$ calls `store_provider_credential` with masked input
     - `patch_screen` $\rightarrow$ calls `evaluate_command_safety` and `apply_patch`
     - `test_screen` $\rightarrow$ calls `execute_isolated_test`
     - `eval_screen` $\rightarrow$ calls `run_benchmark_evaluation`

4. **Security & Destructive Action Tests (`tests/unit/test_tui_security.py`):**
   - Masked password input verification (no cleartext in strings or stdout).
   - Destructive action confirmation enforcement (rejecting on 'n', proceeding only on 'y').
   - Exception containment (zero raw tracebacks or secret leaks on backend failure).

---

## 2. Test Execution Commands & Pass Criteria

```bash
# 1. Static code analysis
ruff check src tests

# 2. Static type checking
mypy src

# 3. Complete pytest test suite (existing + new TUI tests)
pytest tests -v
```

- **Pass Criteria:**
  - 100% test pass rate across all 280 existing tests plus all new TUI tests.
  - Zero Ruff linting errors.
  - Zero Mypy type errors across all source files.
