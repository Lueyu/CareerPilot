"""OS-specific verified installer scripts (`/install.ps1`, `/install.sh`) & pairing one-liners."""
from __future__ import annotations

DEFAULT_PUBLIC_ORIGIN = "http://127.0.0.1:8000"


def normalize_server_origin(raw_origin: str | None) -> str:
    cleaned = str(raw_origin or "").strip().rstrip("/")
    return cleaned or DEFAULT_PUBLIC_ORIGIN


def build_pairing_commands(*, pairing_code: str, server_origin: str | None = None) -> dict[str, str]:
    """Build verified Windows PowerShell 5.1 (`;`) and POSIX (`&&`) install + pair + daemon commands."""
    origin = normalize_server_origin(server_origin)
    code = str(pairing_code).strip()
    cli_pair = f"interviewbuddy pair {code} --server {origin}"
    cli_powershell = (
        f"irm {origin}/install.ps1 | iex; "
        f"if ($?) {{ interviewbuddy pair {code} --server {origin}; "
        f"if ($LASTEXITCODE -eq 0) {{ interviewbuddy daemon start }} }}"
    )
    cli_posix = (
        f"curl -fsSL {origin}/install.sh | sh && "
        f"interviewbuddy pair {code} --server {origin} && "
        f"interviewbuddy daemon start"
    )
    return {
        "server_url": origin,
        "cli_command": cli_pair,
        "cli_command_powershell": cli_powershell,
        "cli_command_posix": cli_posix,
    }


def render_install_ps1(*, server_origin: str | None = None) -> str:
    """Render pure Windows PowerShell 5.1 installer script (strictly zero `&&` or `||` tokens)."""
    origin = normalize_server_origin(server_origin)
    return f"""# InterviewBuddy v3 Host-Native Edge CLI Installer (Windows PowerShell 5.1+)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$DefaultServer = '{origin}'
$ServerUrl = if ($env:IB_SERVER_URL) {{ $env:IB_SERVER_URL.TrimEnd('/') }} else {{ $DefaultServer }}
$IbHome = if ($env:IB_HOME) {{ $env:IB_HOME }} else {{ Join-Path $HOME '.interviewbuddy' }}
$VenvDir = Join-Path $IbHome 'venv'
$BinDir = if ($env:IB_BIN_DIR) {{ $env:IB_BIN_DIR }} else {{ Join-Path $HOME '.local\\bin' }}

New-Item -ItemType Directory -Force -Path $IbHome | Out-Null
New-Item -ItemType Directory -Force -Path $BinDir | Out-Null

$PythonExe = $null
$PrevEap = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
if (Get-Command py -ErrorAction SilentlyContinue) {{
    & py -3.12 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)" *> $null
    if ($LASTEXITCODE -eq 0) {{
        $PythonExe = 'py'
        $PythonArgs = @('-3.12')
    }}
}}
if (-not $PythonExe -and (Get-Command python -ErrorAction SilentlyContinue)) {{
    & python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)" *> $null
    if ($LASTEXITCODE -eq 0) {{
        $PythonExe = 'python'
        $PythonArgs = @()
    }}
}}
$ErrorActionPreference = $PrevEap
if (-not $PythonExe) {{
    throw 'Python 3.12+ is required to install interviewbuddy-cli. Install Python 3.12 from https://www.python.org/downloads/'
}}

$BasePythonPath = (& $PythonExe @PythonArgs -c "import sys; print(sys.executable)").Trim()
$VenvPython = Join-Path $VenvDir 'Scripts\\python.exe'
$UsedSystemSiteFallback = $false
if (-not (Test-Path $VenvPython)) {{
    $PrevEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    & $PythonExe @PythonArgs -m venv $VenvDir *> $null
    $VenvExit = $LASTEXITCODE
    $ErrorActionPreference = $PrevEap
    if ($VenvExit -ne 0) {{
        if (Test-Path $VenvDir) {{ Remove-Item -Recurse -Force $VenvDir }}
        & $PythonExe @PythonArgs -m venv --without-pip --system-site-packages $VenvDir
        if ($LASTEXITCODE -ne 0) {{
            throw 'Failed to create isolated InterviewBuddy virtual environment.'
        }}
        $UsedSystemSiteFallback = $true
    }}
}}

$PackageSpec = if ($env:IB_CLI_PACKAGE_SPEC) {{ $env:IB_CLI_PACKAGE_SPEC }} else {{ 'interviewbuddy-cli' }}
$PipInstalled = $false
$PrevEap = $ErrorActionPreference
$ErrorActionPreference = 'Continue'
& $VenvPython -c "import ssl, ctypes" *> $null
$VenvDllOk = ($LASTEXITCODE -eq 0)
$ErrorActionPreference = $PrevEap

if ($VenvDllOk) {{
    $PipArgs = @('-m', 'pip', 'install', '--disable-pip-version-check', '--upgrade')
    if ($env:IB_PIP_FIND_LINKS) {{
        $PipArgs += @('--find-links', $env:IB_PIP_FIND_LINKS)
    }}
    if ($env:IB_CLI_CODEKIT_SPEC) {{
        $PipArgs += @($env:IB_CLI_CODEKIT_SPEC)
    }}
    $PipArgs += @($PackageSpec)
    & $VenvPython @PipArgs
    if ($LASTEXITCODE -eq 0) {{
        $PipInstalled = $true
    }}
}}

$TargetExe = Join-Path $VenvDir 'Scripts\\interviewbuddy.exe'
$ShimCmd = Join-Path $BinDir 'interviewbuddy.cmd'
if ($PipInstalled -and (Test-Path $TargetExe)) {{
    $ShimBody = "@echo off`r`n`"$TargetExe`" %*`r`n"
}} elseif (Test-Path $PackageSpec) {{
    $PyPaths = @((Resolve-Path $PackageSpec).Path)
    if ($env:IB_CLI_CODEKIT_SPEC -and (Test-Path $env:IB_CLI_CODEKIT_SPEC)) {{
        $PyPaths += @((Resolve-Path $env:IB_CLI_CODEKIT_SPEC).Path)
    }}
    $JoinedPyPath = ($PyPaths -join ';')
    $ShimBody = "@echo off`r`nset `"PYTHONPATH=$JoinedPyPath;%PYTHONPATH%`"`r`n`"$BasePythonPath`" -m interviewbuddy_cli.main %*`r`n"
}} else {{
    throw "Failed to install package: $PackageSpec"
}}
Set-Content -LiteralPath $ShimCmd -Value $ShimBody -Encoding Ascii

$PathEntries = ($env:PATH -split ';') | Where-Object {{ $_ -ne '' }}
if ($PathEntries -notcontains $BinDir) {{
    $env:PATH = "$BinDir;$env:PATH"
}}

Write-Host "[InterviewBuddy] Installed CLI shim -> $ShimCmd (server: $ServerUrl)" -ForegroundColor Green

if ($env:IB_PAIR_CODE) {{
    & $ShimCmd pair $env:IB_PAIR_CODE --server $ServerUrl
    if ($LASTEXITCODE -ne 0) {{
        throw 'Device pairing failed.'
    }}
    & $ShimCmd daemon start
    if ($LASTEXITCODE -ne 0) {{
        throw 'Failed to start InterviewBuddy Edge daemon.'
    }}
}}
"""


def render_install_sh(*, server_origin: str | None = None) -> str:
    """Render POSIX `sh`/`bash` installer script for macOS & Linux."""
    origin = normalize_server_origin(server_origin)
    return f"""#!/usr/bin/env sh
# InterviewBuddy v3 Host-Native Edge CLI Installer (POSIX sh / bash / zsh)
set -eu

DEFAULT_SERVER="{origin}"
SERVER_URL="${{IB_SERVER_URL:-$DEFAULT_SERVER}}"
IB_HOME_DIR="${{IB_HOME:-$HOME/.interviewbuddy}}"
VENV_DIR="$IB_HOME_DIR/venv"
BIN_DIR="$HOME/.local/bin"

mkdir -p "$IB_HOME_DIR" "$BIN_DIR"

PYTHON_BIN=""
for candidate in python3.12 python3 python; do
    if command -v "$candidate" >/dev/null 2>&1; then
        if "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)' >/dev/null 2>&1; then
            PYTHON_BIN="$candidate"
            break
        fi
    fi
done

if [ -z "$PYTHON_BIN" ]; then
    echo "Error: Python 3.12+ is required to install interviewbuddy-cli." >&2
    exit 1
fi

if [ ! -x "$VENV_DIR/bin/python" ]; then
    "$PYTHON_BIN" -m venv "$VENV_DIR"
fi

PACKAGE_SPEC="${{IB_CLI_PACKAGE_SPEC:-interviewbuddy-cli}}"
"$VENV_DIR/bin/python" -m pip install --disable-pip-version-check --upgrade "$PACKAGE_SPEC"

ln -sf "$VENV_DIR/bin/interviewbuddy" "$BIN_DIR/interviewbuddy"
case ":$PATH:" in
    *":$BIN_DIR:"*) ;;
    *) export PATH="$BIN_DIR:$PATH" ;;
esac

printf '[InterviewBuddy] Installed CLI -> %s/interviewbuddy (server: %s)\\n' "$BIN_DIR" "$SERVER_URL"

if [ -n "${{IB_PAIR_CODE:-}}" ]; then
    "$BIN_DIR/interviewbuddy" pair "$IB_PAIR_CODE" --server "$SERVER_URL" && "$BIN_DIR/interviewbuddy" daemon start
fi
"""


__all__ = [
    "DEFAULT_PUBLIC_ORIGIN",
    "build_pairing_commands",
    "normalize_server_origin",
    "render_install_ps1",
    "render_install_sh",
]
