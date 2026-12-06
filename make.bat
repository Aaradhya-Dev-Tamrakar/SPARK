@echo off
setlocal

if "%~1"=="" goto help
if /i "%~1"=="help" goto help

set "TARGET=%~1"
shift

if /i "%TARGET%"=="install" goto do_install
if /i "%TARGET%"=="install-ml" goto do_install_ml
if /i "%TARGET%"=="install-dev" goto do_install_dev
if /i "%TARGET%"=="test" goto do_test
if /i "%TARGET%"=="lint" goto do_lint
if /i "%TARGET%"=="format" goto do_format
if /i "%TARGET%"=="verify" goto do_verify
if /i "%TARGET%"=="site" goto do_site
if /i "%TARGET%"=="ci" goto do_ci
if /i "%TARGET%"=="gateway" goto do_gateway
if /i "%TARGET%"=="server" goto do_server
if /i "%TARGET%"=="status" goto do_status
if /i "%TARGET%"=="sync" goto do_sync
if /i "%TARGET%"=="clean" goto do_clean

echo Unknown target: %TARGET%
echo Run 'make.bat help' for available targets.
exit /b 1

:do_install
uv sync %1 %2 %3 %4 %5 %6 %7 %8 %9
exit /b %ERRORLEVEL%

:do_install_ml
uv sync --extra ml %1 %2 %3 %4 %5 %6 %7 %8 %9
exit /b %ERRORLEVEL%

:do_install_dev
uv sync --extra dev %1 %2 %3 %4 %5 %6 %7 %8 %9
exit /b %ERRORLEVEL%

:do_test
uv run --extra dev pytest %1 %2 %3 %4 %5 %6 %7 %8 %9
exit /b %ERRORLEVEL%

:do_lint
uv run --extra dev ruff check gateway training tests tools scripts %1 %2 %3 %4 %5 %6 %7 %8 %9
exit /b %ERRORLEVEL%

:do_format
uv run --extra dev ruff format gateway training tests tools scripts %1 %2 %3 %4 %5 %6 %7 %8 %9
exit /b %ERRORLEVEL%

:do_verify
uv run --extra dev python scripts\verify.py %1 %2 %3 %4 %5 %6 %7 %8 %9
exit /b %ERRORLEVEL%

:do_site
uv run --extra dev python scripts\build_site.py --output dist/site %1 %2 %3 %4 %5 %6 %7 %8 %9
exit /b %ERRORLEVEL%

:do_ci
echo [1/5] Ruff format check
uv run --extra dev ruff format --check --diff gateway training tests tools scripts
if errorlevel 1 exit /b %ERRORLEVEL%
echo [2/5] Ruff lint check
uv run --extra dev ruff check gateway training tests tools scripts
if errorlevel 1 exit /b %ERRORLEVEL%
echo [3/5] Deterministic verification (scripts/verify.py)
uv run --extra dev python scripts\verify.py
if errorlevel 1 exit /b %ERRORLEVEL%
echo [4/5] Static GitHub Pages portal build
uv run --extra dev python scripts\build_site.py --output dist/site
if errorlevel 1 exit /b %ERRORLEVEL%
echo [5/5] Full pytest suite (-v)
uv run --extra dev pytest -v --tb=short %1 %2 %3 %4 %5 %6 %7 %8 %9
exit /b %ERRORLEVEL%

:do_gateway
uv run --no-sync spark gateway --mode replay %1 %2 %3 %4 %5 %6 %7 %8 %9
exit /b %ERRORLEVEL%

:do_server
uv run --no-sync spark server %1 %2 %3 %4 %5 %6 %7 %8 %9
exit /b %ERRORLEVEL%

:do_status
uv run --no-sync spark status %1 %2 %3 %4 %5 %6 %7 %8 %9
exit /b %ERRORLEVEL%

:do_sync
call "%~dp0sync.bat" %1 %2 %3 %4 %5 %6 %7 %8 %9
exit /b %ERRORLEVEL%

:do_clean
python -c "import shutil, pathlib; [shutil.rmtree(p, ignore_errors=True) for p in pathlib.Path('.').rglob('__pycache__')]; [shutil.rmtree(p, ignore_errors=True) for p in pathlib.Path('.').glob('.*_cache')]; shutil.rmtree(pathlib.Path('dist/site'), ignore_errors=True)"
exit /b 0

:help
echo SPARK — Engineering ^& Build Automation
echo.
echo Usage:
echo   make.bat install      Install core gateway/report environment via uv
echo   make.bat install-ml   Install core + TensorFlow, XGBoost, and SHAP extras
echo   make.bat install-dev  Install core + pytest, ruff, and dev tooling
echo   make.bat test         Run pytest test suite
echo   make.bat lint         Run ruff linter check
echo   make.bat format       Run ruff code formatter
echo   make.bat verify       Run deterministic repository verification (scripts/verify.py)
echo   make.bat site         Build static GitHub Pages bundle into dist/site
echo   make.bat ci           Run full local CI pipeline (format, lint, verify, site, pytest)
echo   make.bat gateway      Run gateway pipeline in replay mode
echo   make.bat server       Start local gateway REST API ^& dashboard server
echo   make.bat status       Print installed SPARK runtime and tier status
echo   make.bat sync         Synchronize across remotes via sync.bat
echo   make.bat clean        Remove Python bytecode, test/lint caches, and dist/site
exit /b 0
