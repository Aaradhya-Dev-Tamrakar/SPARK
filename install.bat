@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"

set "MODE=core"
:parse_args
if "%~1"=="" goto done_args
if /i "%~1"=="--core" (set "MODE=core" & shift & goto parse_args)
if /i "%~1"=="--ml" (set "MODE=ml" & shift & goto parse_args)
if /i "%~1"=="--dev" (set "MODE=dev" & shift & goto parse_args)
if /i "%~1"=="--all" (set "MODE=all" & shift & goto parse_args)
if /i "%~1"=="--help" goto show_help
if /i "%~1"=="-h" goto show_help
echo [ERROR] Unknown option: %~1 >&2
exit /b 2

:show_help
echo SPARK Windows Installer
echo.
echo Usage: install.bat [--core ^| --ml ^| --dev ^| --all]
echo   --core   Gateway, wire-format parser, ReportLab PDF/HTML reports, REST server
echo   --ml     Core + TensorFlow, XGBoost, and SHAP stack
echo   --dev    Core + pytest, ruff, pre-commit, and nbformat
echo   --all    Full environment (dev + ml)
exit /b 0

:done_args
echo ==================================================================
echo  SPARK Installer ^(Windows^) - Mode: %MODE%
echo ==================================================================

where uv >nul 2>&1
if %ERRORLEVEL%==0 (
    echo [*] Found uv package manager.
    if "%MODE%"=="all" (
        uv sync --extra dev --extra ml
    ) else if "%MODE%"=="dev" (
        uv sync --extra dev
    ) else if "%MODE%"=="ml" (
        uv sync --extra ml
    ) else (
        uv sync
    )
    if errorlevel 1 exit /b 1
    echo [*] Verifying CLI entrypoint...
    uv run --no-sync spark --help >nul
    if errorlevel 1 exit /b 1
    echo [OK] Installed via uv. Run 'uv run spark status' or 'make.bat help'.
    exit /b 0
)

echo [*] uv not found; falling back to Python .venv + pip...
set "PY_CMD="
where py >nul 2>&1 && (
    py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1 && set "PY_CMD=py -3"
)
if not defined PY_CMD (
    where python >nul 2>&1 && (
        python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1 && set "PY_CMD=python"
    )
)
if not defined PY_CMD (
    echo [ERROR] Python 3.11+ or uv is required. Install Python from https://www.python.org/ or uv from https://docs.astral.sh/uv/
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [*] Creating virtual environment in .venv...
    %PY_CMD% -m venv .venv
    if errorlevel 1 exit /b 1
)

call ".venv\Scripts\activate.bat"
python -m pip install --upgrade pip
if "%MODE%"=="all" (
    pip install -e ".[dev,ml]"
) else if "%MODE%"=="dev" (
    pip install -e ".[dev]"
) else if "%MODE%"=="ml" (
    pip install -e ".[ml]"
) else (
    pip install -e .
)
if errorlevel 1 exit /b 1

spark --help >nul
if errorlevel 1 exit /b 1

echo [OK] Installed into .venv. Run 'spark status' or 'make.bat help'.
exit /b 0
