# BRAHMASTRA AI — Interactive TUI UX Specification

**Document Type:** UX & Interaction Specification  
**Author / Role:** Product & UX Analyst  
**Feature:** Keyboard-Driven Interactive Terminal UI  
**Target:** Terminal applications across macOS, Linux, and Windows  
**Status:** **APPROVED SPECIFICATION**  

---

## 1. Product Goals & Design Philosophy

1. **Accessibility & Familiarity:** A terminal user should immediately understand how to navigate without reading a manual. Standard keys (`Up`, `Down`, `Enter`, `Esc`, `/`, `Ctrl+C`) behave intuitively.
2. **Restrained, Clean Aesthetics:** Leverage existing Rich styles (cyan, green, yellow, dim, bold) without garish flashing, excessive banners, or noisy animations.
3. **No Dead Ends:** Every menu screen supports `Esc` to step back to the parent menu, and `Ctrl+C` to cleanly exit to the shell.
4. **Safety by Default:** Destructive actions (revoking credentials, deleting organizations/accounts, applying patches) always display the target entity and require explicit keyboard confirmation (`[y/N]`).
5. **No Secret Display:** Passwords, API tokens, and secret keys are never echoed back in plaintext. Input prompts mask characters.

---

## 2. Keyboard Interaction Contract

| Key | Action | Scope / Context |
|---|---|---|
| `↑` / `k` | Move selection up | Menu list / options list |
| `↓` / `j` | Move selection down | Menu list / options list |
| `Enter` | Select / Execute / Advance | Menu list / Input submission |
| `Esc` | Go back to previous menu | Submenus, wizards, forms |
| `/` | Open live search / filter | Menu list |
| `Backspace` | Erase character / Clear filter | Search mode / text inputs |
| `Ctrl+C` | Cancel current prompt / Exit to shell | Any active screen |
| `Tab` | Next field / option | Multi-field forms |

---

## 3. Root Menu Taxonomy

The root menu contains exactly the implemented capabilities registered in the repository CLI:

```text
╭─────────────────────────────────────────────────────────────────────────────╮
│  BRAHMASTRA AI — Interactive Terminal Assistant (v0.1.1)                    │
│  Navigate: [↑/↓] Select: [Enter] Search: [/] Back: [Esc] Exit: [Ctrl+C]    │
╰─────────────────────────────────────────────────────────────────────────────╯

  ❯ 🚀 Run AI prompt                   Execute prompt with explainable model routing
    🧭 Simulate model routing          Simulate routing decision without execution
    🔍 Analyze repository              Read-only AST inspection, symbols & secret check
    🧪 Run isolated tests              Run tests in sandboxed process group
    🩺 System diagnostics              Environment, vault & local Ollama health check
    🏢 Manage organizations            Switch, create, and inspect tenant profiles
    🔌 Manage providers/accounts       Configure Ollama, OpenRouter, and endpoints
    🔑 Manage credentials              Secure OS Keychain / Secret Service vault
    📦 Browse/synchronize models       Discover available local & cloud models
    📊 Inspect usage & costs           Token metrics, request latency & financial spend
    🛡️ Review patches & policy         Unified diffs, patch review & command safety
    📈 Run model evaluations           Reproducible benchmarks & scorecard evaluations
    🚪 Exit                            Return to shell
```

---

## 4. Guided Workflow Specifications

### 4.1 System Diagnostics (`doctor`)
- **Action:** Runs environment diagnostics directly.
- **Display:** Renders the diagnostic results table (Python version, OS Darwin/Linux/Windows, Apple Silicon / ARM64, SQLite, Credential Vault, Config Dir, Ollama Daemon, Sandbox).
- **Navigation:** Press any key or `Enter` to return to root menu.

### 4.2 Route Simulation (`route`)
- **Step 1:** Prompt for task description: `Task / Prompt to simulate: `
- **Step 2:** Prompt for routing preference:
  - `auto` (Balanced optimal)
  - `local-first` (Prefer local Ollama models)
  - `cloud-first` (Prefer high-capacity cloud models)
- **Step 3:** Prompt for minimum context window (optional, default `4000`).
- **Step 4:** Execute `routing_use_cases.simulate_task_routing`.
- **Step 5:** Display `RoutingResolution` panel explaining candidate evaluations and why the winner was chosen.
- **Guarantee:** Never calls LLM generation endpoints; zero token consumption.

### 4.3 Run AI Prompt (`run`)
- **Step 1:** Prompt for prompt text.
- **Step 2:** Routing preference (`auto`, `local-first`, `cloud-first`).
- **Step 3:** Execution preview panel: Target preference, active organization, estimated model.
- **Step 4:** Confirm execution (`[Y/n]`).
- **Step 5:** Call `routing_use_cases.execute_routed_task`.
- **Step 6:** Display generated output with usage metrics (tokens, latency, cost).

### 4.4 Repository Analysis (`analyze`)
- **Step 1:** Prompt for directory path (defaults to current working directory `.`).
- **Step 2:** Max depth (default `5`).
- **Step 3:** Scan for secrets toggle (`[Y/n]`).
- **Step 4:** Display scanning progress indicator.
- **Step 5:** Render `CodebaseAnalysisReport` (Total files, LOC, language breakdown, AST classes/functions, detected secrets).

### 4.5 Manage Credentials (`key`)
- **Submenu:**
  - `List credentials`: Displays stored credential references across accounts.
  - `Set / Store credential`:
    1. Select provider account.
    2. Input secret with **masked input** (zero plaintext display).
    3. Input optional label.
    4. Store in native OS vault.
  - `Rotate credential`:
    1. Select account.
    2. Input new secret with **masked input**.
    3. Call `rotate_provider_credential`.
  - `Revoke credential`:
    1. Select account.
    2. Explicit confirmation warning: `Revoke credential for '{account}'? [y/N]`.
    3. Mark credential revoked in DB.
  - `Test credential`: Retrieve and verify connectivity without logging the key.

### 4.6 Review Patches & Command Policy (`patch`)
- **Submenu:**
  - `Preview Patch`: Input original file path and replacement file path $\rightarrow$ displays formatted syntax-highlighted unified diff with line counts.
  - `Apply Patch`: Input paths $\rightarrow$ shows diff $\rightarrow$ requires explicit confirmation $\rightarrow$ applies patch safely.
  - `Evaluate Command Safety`: Input shell command $\rightarrow$ evaluates command against `CommandPolicyEvaluator` $\rightarrow$ displays risk level (`SAFE`, `MODERATE`, `BLOCKED`, `DANGEROUS`) and policy reasons.

### 4.7 Isolated Tests (`test`)
- **Step 1:** Input test path (defaults to `tests`).
- **Step 2:** Input timeout seconds (defaults to `30.0`).
- **Step 3:** Execute via `execution_use_cases.execute_isolated_test`.
- **Step 4:** Render pass/fail summary and execution duration.

### 4.8 Organization Profiles (`org`)
- **Submenu:**
  - `List organizations`: Table of orgs with active indicator (`*`).
  - `Switch active organization`: Select from list $\rightarrow$ switches active workspace profile.
  - `Create organization`: Input org name $\rightarrow$ creates tenant profile.

### 4.9 Model Management (`models`)
- **Submenu:**
  - `List cached models`: Filter by account or view all.
  - `Sync provider models`: Select account $\rightarrow$ calls provider discovery endpoint $\rightarrow$ updates local cache.

### 4.10 Usage & Costs (`usage`)
- **Submenu:**
  - `Usage Summary`: Aggregated tokens (prompt, completion, total), requests, and micro-dollar cost.
  - `Recent Request Log`: Table of recent calls with timestamp, model, latency, and cost.

### 4.11 Model Evaluations (`eval`)
- **Submenu:**
  - `List Benchmarks`: Available benchmark suites.
  - `Run Benchmark`: Select benchmark and model $\rightarrow$ executes evaluation engine and displays scorecard.

---

## 5. Accessibility, Terminal Resizing, & No-Color

1. **No-Color Mode:** Respects `NO_COLOR=1` or `TERM=dumb` by disabling ANSI color codes and falling back to clean text labels (`[OK]`, `[FAIL]`, `[WARN]`).
2. **Narrow Terminal Handling:** If terminal columns $< 60$, menus wrap gracefully and tables collapse or switch to simple key-value lists.
3. **Scrollback Safety:** Prompts do not corrupt terminal scrollback or leave cursor artifacts.
