@echo off
cd /d "%~dp0"
where uv >nul 2>nul
if errorlevel 1 (
    echo Install uv first: https://docs.astral.sh/uv/getting-started/installation/
    pause
    exit /b 1
)
uv sync --no-dev
if errorlevel 1 (
    pause
    exit /b 1
)
start "" uv run --no-dev --no-sync magpie
