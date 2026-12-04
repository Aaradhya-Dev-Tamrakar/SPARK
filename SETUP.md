# SPARK — Maintainer & AI Agent Setup Guide

Welcome to **SPARK** (*Signal Pattern Analysis & Real-time Kinetics*).
This guide is written for **two audiences at once**:
1. **New human maintainers** (in plain, step-by-step terms — no prior setup experience assumed).
2. **AI coding assistants** (GitHub Copilot, Antigravity, Claude, Gemini) so they can verify and provision a working environment deterministically without guessing.

> **Rule of thumb:** Everyone installs the **Core Setup** (Section 1). After that, only install the **Role-Specific Tools** (Section 3) that match what you are working on.

---

## Quick Decision Table: What Do I Need to Install?

| If you are working on... | Who | Install these sections |
| :--- | :--- | :--- |
| **Everything / First-time setup** | Everyone | Section 1 (Core Setup) + Section 2 (Verify) |
| **ML, Gateway, SHAP, PDF Reports** | **Aaradhya** | Section 1 + Section 3A |
| **Layer 3 Web/Mobile UI & Cohort Forms** | **Sonia** | Section 1 + Section 3B |
| **ESP32-S3 Firmware & Simulation** | **Rupesh** | Section 1 + Section 3C |
| **3D Wrist Enclosure & Printing** | **Sankalpa** | Section 1 + Section 3D |
| **Documentation & Thesis Reports (PDF / Markdown)** | Everyone / **Aaradhya** | Section 1 + Section 3E |

---

## 1. Core Setup (Required for Everyone)

### What you are installing (in plain English)
* **Git** — Tracks code changes and lets the team share work via GitHub.
* **GitHub CLI (`gh`)** — Lets you create issues and pull requests from the terminal.
* **Python 3.11+** — The programming language used for the gateway server, tests, and AI models.
* **`uv`** — A fast Python manager that automatically creates an isolated `.venv` folder and installs the exact libraries SPARK needs (so you never break your computer's system Python).

### Step 1.1 — Install Core Tools (Windows 11 PowerShell)

Open **PowerShell** and run these commands (skip any tool you already have):

```powershell
# 1. Install Git
winget install Git.Git --accept-source-agreements --accept-package-agreements --silent

# 2. Install GitHub CLI
winget install GitHub.cli --accept-source-agreements --accept-package-agreements --silent

# 3. Install Python 3.12 (project requires Python >= 3.11)
winget install Python.Python.3.12 --accept-source-agreements --accept-package-agreements --silent

# 4. Install uv (Python environment & package manager)
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```

> **Important:** After installing new tools, **close and reopen PowerShell** (or your editor) so Windows refreshes your `PATH`.

### Step 1.2 — Clone the Repository & Install Python Packages

```powershell
# Download the project
git clone https://github.com/AaradhyaDT/SPARK.git
cd SPARK

# Install core dependencies + dev tools (pytest, ruff, pre-commit)
uv sync --extra dev
```

*(Optional)* Log in to GitHub CLI if you plan to open issues or pull requests:

```powershell
gh auth login
```

---

## 2. Verify Your Setup (Sanity Check)

Run these commands inside the `SPARK/` folder to confirm everything works:

```powershell
# Check tool versions
git --version
python --version
uv --version

# Run the Python test suite (no hardware required)
uv run pytest

# Check code formatting and linting
uv run ruff check .
```

**Expected result:** `uv run pytest` passes without errors, and `uv run ruff check .` exits cleanly.
If both pass, **your core environment is ready**.

---

## 3. Role-Specific Setup (Install Only What You Need)

### 3A. Aaradhya's Part — ML Training, TinyML Quantization, Gateway & SHAP (`training/`, `gateway/`)

By default, `uv sync --extra dev` installs the gateway, report generator, and test tools. If you are **training models, quantizing to INT8 TFLite, or running SHAP**, also install the `ml` extras (TensorFlow, XGBoost, SHAP):

```powershell
uv sync --extra dev --extra ml
```

1. **Dataset setup (SisFall):**
   * Follow [`data/README.md`](data/README.md) to place `SisFall_dataset` under `data/`.
   * Preprocess windows:
     ```powershell
     uv run python training/data_prep/prepare_sisfall.py --input data/SisFall_dataset --output data/processed_sisfall/
     ```

2. **Quick Sanity Check (ML + Gateway):**
   ```powershell
   # Run full Python test suite (ML, gateway, PDF, wire format)
   uv run pytest

   # Run gateway in replay mode + local REST server
   uv run python -m gateway.main --mode replay
   uv run python -m gateway.server --host 0.0.0.0 --port 8000
   ```

3. **Aaradhya's Onboarding Docs:**
   * Start here: [`docs/team_briefings/AARADHYA_START_HERE.md`](docs/team_briefings/AARADHYA_START_HERE.md)
   * ML & SHAP guide: [`docs/team_briefings/AARADHYA_ML_EXPLAINABILITY_GUIDE.md`](docs/team_briefings/AARADHYA_ML_EXPLAINABILITY_GUIDE.md)
   * System contracts: [`docs/WIRE_FORMAT_v1.md`](docs/WIRE_FORMAT_v1.md) & [`AGENT.md`](AGENT.md)

---

### 3B. Sonia's Part — Layer 3 Display Client & Cohort Forms

> **Note on Streamlit:** SPARK does **not** currently use Streamlit. The live dashboard and REST API are served by [`gateway/server.py`](gateway/server.py) (port `8000`), and Sonia's Layer 3 caregiver UI is built as a **React/Vite/Tailwind web app (PWA)** or **Flutter mobile app** that reads from that API. *(If you ever want to prototype a separate Streamlit dashboard, you can run `uv run --with streamlit streamlit run <your_app>.py` without changing repo dependencies.)*

1. **Test the Gateway Backend in 2 Minutes (Zero extra installs needed):**
   ```powershell
   # Generate simulated fall events & sample PDFs
   uv run python tools/seed_gateway_events.py

   # Start the local REST API & web dashboard
   uv run python -m gateway.server --host 0.0.0.0 --port 8000
   ```
   Open `http://localhost:8000` in Edge or Chrome to see the live event feed and API.

2. **Install UI Tooling (pick one stack):**
   * **Option A — React / Vite / Tailwind Web App / PWA (recommended for fastest setup):**
     ```powershell
     winget install OpenJS.NodeJS.LTS --accept-source-agreements --accept-package-agreements --silent
     ```
     Verify after reopening PowerShell: `node -v` and `npm -v`.
   * **Option B — Flutter Mobile App:** Install the [Flutter SDK](https://docs.flutter.dev/get-started/install/windows) (and Android Studio if targeting Android APKs).

3. **Clinical Cohort Forms (No code install needed):**
   * Printable consent forms and 34-activity trial logs are based on [`docs/DATA_COLLECTION_PROTOCOL.md`](docs/DATA_COLLECTION_PROTOCOL.md) (editable in Word, Google Docs, or LaTeX).

4. **Sonia's Onboarding Docs:**
   * Start here: [`docs/team_briefings/SONIA_START_HERE.md`](docs/team_briefings/SONIA_START_HERE.md) & [`docs/team_briefings/SONIA_HIGH_LEVEL_OVERVIEW.md`](docs/team_briefings/SONIA_HIGH_LEVEL_OVERVIEW.md)
   * API & UI spec: [`docs/team_briefings/SONIA_MOBILE_CLIENT_GUIDE.md`](docs/team_briefings/SONIA_MOBILE_CLIENT_GUIDE.md)
   * AI agent prompt: [`docs/team_briefings/SONIA_AI_AGENT_PROMPT.md`](docs/team_briefings/SONIA_AI_AGENT_PROMPT.md)

---

### 3C. Rupesh's Part — Embedded Firmware (`firmware/`)

You do **not** need a physical ESP32-S3 board to run the C/C++ logic tests.

1. **Host Unit Tests (No hardware needed):**
   Requires **CMake** (`winget install Kitware.CMake`) and a C/C++ compiler (e.g., Visual Studio Build Tools on Windows, or `gcc`/`clang` on Linux/macOS):
   ```powershell
   cd firmware/test
   mkdir build -Force
   cd build
   cmake ..
   cmake --build .
   ctest --output-on-failure
   ```
   **Expected result:** 21/21 host tests pass.

2. **Full ESP32-S3 Build & Flash:**
   Install **ESP-IDF v5.x** from Espressif's official installer:
   * Guide: [ESP-IDF Get Started (ESP32-S3)](https://docs.espressif.com/projects/esp-idf/en/latest/esp32s3/get-started/)
   * Verify build (works without a physical board):
     ```powershell
     cd firmware
     idf.py set-target esp32s3
     idf.py build
     ```
   * Flash when board is connected (replace `COM_PORT` with your port, e.g. `COM3`):
     ```powershell
     idf.py -p COM_PORT flash monitor
     ```

3. **Virtual Hardware Simulation (Optional):**
   Install the **Wokwi Simulator** extension in VS Code to simulate ESP32-S3 + MPU6050 before hardware arrives.

4. **Rupesh's Onboarding Docs:**
   * Start here: [`docs/team_briefings/RUPESH_START_HERE.md`](docs/team_briefings/RUPESH_START_HERE.md)
   * Pre-hardware 12-task checklist: [`docs/team_briefings/RUPESH_FIRMWARE_PRE_HARDWARE_GUIDE.md`](docs/team_briefings/RUPESH_FIRMWARE_PRE_HARDWARE_GUIDE.md)
   * Starter review & wire contract: [`docs/team_briefings/RUPESH_FIRMWARE_STARTER_REVIEW.md`](docs/team_briefings/RUPESH_FIRMWARE_STARTER_REVIEW.md) & [`docs/WIRE_FORMAT_v1.md`](docs/WIRE_FORMAT_v1.md)

---

### 3D. Sankalpa's Part — 3D Enclosure CAD & 3D Printing (`bracer_design/`, `dev_logs/design-assets/`)

1. **Autodesk Fusion (Fusion 360):**
   * Sign up for a free **Education** (with KEC email) or **Personal Use** license at [autodesk.com](https://www.autodesk.com/) and install Autodesk Fusion.
   * Full decision notes and setup steps: [`dev_logs/design-assets/CAD_SOFTWARE_GUIDE.md`](dev_logs/design-assets/CAD_SOFTWARE_GUIDE.md).

2. **Bambu Studio (for TPU 95A / PLA slicing):**
   * Download [Bambu Studio](https://bambulab.com/en/download/studio).
   * Follow [`docs/BAMBU_A1_TPU_WORKFLOW.md`](docs/BAMBU_A1_TPU_WORKFLOW.md) for Bambu Lab A1 printer profiles and TPU 95A settings.

3. **Sanity Check (Verify CAD & Print Specs):**
   * Confirm locked enclosure dimensions in [`dev_logs/design-assets/SPARK_270deg_C_Shell_Design_DI03.md`](dev_logs/design-assets/SPARK_270deg_C_Shell_Design_DI03.md) and component dimensions in [`docs/SPARK_Component_Order_Form.xlsx`](docs/SPARK_Component_Order_Form.xlsx).

4. **Sankalpa's Onboarding Docs:**
   * Start here: [`docs/team_briefings/SANKALPA_START_HERE.md`](docs/team_briefings/SANKALPA_START_HERE.md)
   * CAD & fabrication guide: [`docs/team_briefings/SANKALPA_CAD_ENCLOSURE_GUIDE.md`](docs/team_briefings/SANKALPA_CAD_ENCLOSURE_GUIDE.md)
   * TPU print handoffs: [`dev_logs/design-assets/di03-fit-coupon-v02/TPU_PRINT_HANDOFF.md`](dev_logs/design-assets/di03-fit-coupon-v02/TPU_PRINT_HANDOFF.md)

---

### 3E. Documentation & Academic Thesis Reports (`docs/`)

* **Markdown Specs & Trackers (No install needed):**
  * Project tracker & changelog: [`dev_logs/SPARK_TRACKER.md`](dev_logs/SPARK_TRACKER.md), [`docs/CHANGELOG.md`](docs/CHANGELOG.md)
  * Protocols & contracts: [`docs/WIRE_FORMAT_v1.md`](docs/WIRE_FORMAT_v1.md), [`docs/DATA_COLLECTION_PROTOCOL.md`](docs/DATA_COLLECTION_PROTOCOL.md)
  * Any Markdown viewer (VS Code, Typora, or GitHub) works out of the box.

* **LaTeX Thesis & Defense Reports (PDF compilation):**
  1. Install **TeX Live** (recommended) or **MiKTeX**, making sure `latexmk` and `pdflatex` are on your `PATH`.
     ```powershell
     # Quick check
     latexmk --version
     ```
  2. Build whichever report you are editing (see [`docs/THESIS_REPORTS.md`](docs/THESIS_REPORTS.md) for what each folder contains):
     ```powershell
     # Mid-defense progress report
     cd docs/SPARK_Mid_Defense
     .\build.bat

     # Final-defense thesis draft
     cd docs/SPARK_Final_Defense
     .\build.bat

     # Original proposal
     cd docs/SPARK_Proposal/ThesisReports
     latexmk -pdf thesis_report.tex
     ```
     *(Or run `.\sync.ps1 -Build` from the repo root to compile and sync.)*

---

## 4. Everyday Commands Cheat Sheet

| Task | Command |
| :--- | :--- |
| **Run all Python tests** | `uv run pytest` |
| **Auto-fix lint issues** | `uv run ruff check --fix` |
| **Format Python code** | `uv run ruff format` |
| **Start gateway server (replay mode)** | `uv run python -m gateway.server` |
| **Commit & push changes (required)** | `.\sync.ps1 -m "feat(scope): short summary"` |

> [!IMPORTANT]
> **Always use `.\sync.ps1` instead of raw `git add` / `git commit` / `git push`.**
> `sync.ps1` runs secret screening, conventional commit formatting, and tracker checks automatically.

---

## 5. Notes for AI Coding Agents (Copilot, Antigravity, Claude, Gemini)

If you are an AI agent operating in this repository:
1. **Read [`AGENT.md`](AGENT.md) and [`AGENTS.md`](AGENTS.md) first** for architecture constraints, hardware pinouts, and evidence-labeling rules.
2. **Always prefix Python commands with `uv run`** (e.g., `uv run pytest`, `uv run ruff check .`). Do not use global `pip install`.
3. **Environment verification sequence:**
   ```powershell
   uv sync --extra dev
   uv run pytest
   uv run ruff check .
   ```
4. **VCS rule:** Use `.\sync.ps1` for commits/pushes rather than raw `git commit` / `git push`.
5. **Role-specific onboarding docs** live in [`docs/team_briefings/README.md`](docs/team_briefings/README.md).
