<#
.SYNOPSIS
    POLARIS one-command launcher: dependencies -> backend API -> dashboard UI.

.DESCRIPTION
    Automates everything from a fresh clone to a running demo:

      1. (optional) git pull              with -Pull
      2. Prerequisite checks              Python 3.11+, Node 20.19+/22.12+, npm
      3. Backend setup                    backend\venv + pip install -r requirements.txt
      4. Frontend setup                   npm ci (fresh) / npm install (refresh)
      5. Launches both servers in separate titled windows:
           - API       http://127.0.0.1:8001   (DEMO_MODE=true; seeds demo shipments)
           - Dashboard http://127.0.0.1:4173   (Vite dev; proxies /api and /ws to :8001)
      6. Opens the UI in the default browser (unless -NoBrowser)

    Re-running is safe: servers that are already up and healthy are reused
    instead of spawning duplicates. Stop the demo by closing the two POLARIS
    windows (or Ctrl+C inside each).

.PARAMETER Pull
    Run `git pull --ff-only` before starting.

.PARAMETER Force
    Kill whatever occupies ports 8001 / 4173 instead of refusing to start.

.PARAMETER NoBrowser
    Do not open the dashboard in a browser at the end.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File .\run.ps1

    The -ExecutionPolicy Bypass wrapper works from the repo root even on
    locked-down machines, so no policy change is needed.
#>
[CmdletBinding()]
param(
    [switch]$Pull,
    [switch]$Force,
    [switch]$NoBrowser
)

$ErrorActionPreference = 'Stop'

$BackendPort  = 8001
$FrontendPort = 4173
$Root         = $PSScriptRoot
$BackendDir   = Join-Path $Root 'backend'
$FrontendDir  = Join-Path $Root 'frontend'
$VenvDir      = Join-Path $BackendDir 'venv'
$VenvPython   = Join-Path $VenvDir 'Scripts\python.exe'

function Write-Step([string]$Message) { Write-Host "`n==> $Message" -ForegroundColor Cyan }
function Write-Ok([string]$Message)   { Write-Host "    $Message" -ForegroundColor Green }
function Write-Fail([string]$Message) { Write-Host "`nERROR: $Message" -ForegroundColor Red; exit 1 }

try { $Host.UI.RawUI.WindowTitle = 'POLARIS launcher' } catch { }

# --- sanity: script must sit at the repository root -------------------------
if (-not (Test-Path (Join-Path $BackendDir 'app\main.py')) -or
    -not (Test-Path (Join-Path $FrontendDir 'package.json'))) {
    Write-Fail 'run.ps1 must live at the repository root (backend\ and frontend\ were not found next to it).'
}
Set-Location $Root

# --- helpers -----------------------------------------------------------------
function Test-PortInUse([int]$Port) {
    return [bool](Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
}

function Get-PortOwner([int]$Port) {
    return ((Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
             Select-Object -ExpandProperty OwningProcess -Unique) -join ', ')
}

function Test-HttpOk([string]$Url) {
    try {
        $null = Invoke-RestMethod -Uri $Url -TimeoutSec 3 -ErrorAction Stop
        return $true
    } catch {
        return $false
    }
}

function Stop-PortOwner([int]$Port) {
    Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty OwningProcess -Unique |
        ForEach-Object { Stop-Process -Id $_ -Force -ErrorAction SilentlyContinue }
    Start-Sleep -Milliseconds 500
}

function Wait-ForHttp([string]$Url, [int]$TimeoutSec) {
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    while ((Get-Date) -lt $deadline) {
        if (Test-HttpOk $Url) { return $true }
        Start-Sleep -Milliseconds 750
    }
    return $false
}

function Find-PythonCandidates {
    # Prefer stable versions with prebuilt wheels for pinned requirements first;
    # newer interpreters (3.14/3.15) are still included as fallbacks.
    $specs = @(
        @{ Exe = 'py';      Arg = '-3.12' },
        @{ Exe = 'py';      Arg = '-3.13' },
        @{ Exe = 'py';      Arg = '-3.11' },
        @{ Exe = 'py';      Arg = '-3.14' },
        @{ Exe = 'py';      Arg = '-3.15' },
        @{ Exe = 'python';  Arg = '' },
        @{ Exe = 'python3'; Arg = '' }
    )
    $found = @()
    $seenExe = @{}
    foreach ($spec in $specs) {
        try {
            $cmdArgs = @()
            if ($spec.Arg) { $cmdArgs += $spec.Arg }
            $probe = & $spec.Exe @cmdArgs -c "import sys; print(sys.executable); print(f'{sys.version_info[0]}.{sys.version_info[1]}')" 2> $null
            if ($LASTEXITCODE -ne 0 -or -not $probe) { continue }
            $lines = @($probe | ForEach-Object { "$_".Trim() } | Where-Object { $_ })
            if ($lines.Count -lt 2) { continue }
            $exePath = $lines[0]
            $version = [version] $lines[1]
            if ($version -lt [version] '3.11') { continue }
            $key = $exePath.ToLowerInvariant()
            if ($seenExe.ContainsKey($key)) { continue }
            $seenExe[$key] = $true
            $found += @{
                Exe     = $spec.Exe
                Arg     = $spec.Arg
                ExePath = $exePath
                Version = $version
                Label   = ("$($spec.Exe) $($spec.Arg)").Trim()
            }
        } catch { continue }
    }
    return ,$found
}

function Test-VenvHealthy([string]$PythonExe) {
    if (-not (Test-Path $PythonExe)) { return $false }
    try {
        & $PythonExe -c "import fastapi, uvicorn, pydantic, httpx" 2> $null
        return ($LASTEXITCODE -eq 0)
    } catch {
        return $false
    }
}

# --- optional git pull -------------------------------------------------------
if ($Pull) {
    Write-Step 'Updating repository (git pull --ff-only)'
    git pull --ff-only
    if ($LASTEXITCODE -ne 0) {
        Write-Fail 'git pull failed (diverged history or conflicting local changes). Resolve it, then re-run.'
    }
    Write-Ok 'Repository is up to date.'
}

# --- port probes: reuse healthy servers, complain about stale occupants ------
Write-Step 'Checking for already-running POLARIS servers'
$backendAlive  = (Test-PortInUse $BackendPort)  -and (Test-HttpOk "http://127.0.0.1:$BackendPort/health")
$frontendAlive = (Test-PortInUse $FrontendPort) -and (Test-HttpOk "http://127.0.0.1:$FrontendPort/")

foreach ($probe in @(
        @{ Port = $BackendPort;  Alive = $backendAlive;  Name = 'backend API' },
        @{ Port = $FrontendPort; Alive = $frontendAlive; Name = 'dashboard' }
    )) {
    if ($probe.Alive -and $Force) {
        Write-Ok "Restarting $($probe.Name) on :$($probe.Port) (-Force)."
        Stop-PortOwner $probe.Port
        if ($probe.Port -eq $BackendPort)  { $backendAlive  = $false }
        if ($probe.Port -eq $FrontendPort) { $frontendAlive = $false }
    } elseif ($probe.Alive) {
        Write-Ok "$($probe.Name) already healthy on :$($probe.Port) - will reuse it. (Tip: use -Force after git pull to restart with new code.)"
    } elseif (Test-PortInUse $probe.Port) {
        if ($Force) {
            Write-Ok "Port $($probe.Port) ($($probe.Name)) is held by a stale process (PID $(Get-PortOwner $probe.Port)) - killing it (-Force)."
            Stop-PortOwner $probe.Port
        } else {
            Write-Fail ("Port $($probe.Port) ($($probe.Name)) is occupied (PID $(Get-PortOwner $probe.Port)) " +
                        'but not responding as POLARIS. Close that process, or re-run with -Force.')
        }
    }
}

$needBackend  = -not $backendAlive
$needFrontend = -not $frontendAlive

if (-not $needBackend -and -not $needFrontend) {
    Write-Ok 'Nothing to install or start - both servers are already running.'
} else {
    # --- backend: venv + dependencies + server window ------------------------
    if ($needBackend) {
        Write-Step 'Checking Python environment'
        $venvReady = $false

        if (Test-VenvHealthy $VenvPython) {
            Write-Ok 'Reusing healthy backend\venv.'
            $venvReady = $true
        } else {
            $candidates = Find-PythonCandidates
            if (-not $candidates -or $candidates.Count -eq 0) {
                Write-Fail 'Python 3.11+ was not found. Install Python 3.12 (e.g., winget install Python.Python.3.12), then re-run.'
            }
            $listLabel = ($candidates | ForEach-Object { "$($_.Version) ($($_.Label))" }) -join ', '
            Write-Ok "Found Python candidates (tried in order): $listLabel"

            # Reuse existing venv install attempt first if present; otherwise try each candidate cleanly.
            foreach ($python in $candidates) {
                Write-Step "Setting up backend\venv with Python $($python.Version) ($($python.Label))"
                if (Test-Path $VenvDir) {
                    Write-Ok 'Removing incompatible/incomplete backend\venv...'
                    Remove-Item -Recurse -Force $VenvDir -ErrorAction SilentlyContinue
                }

                $pyArgs = @()
                if ($python.Arg) { $pyArgs += $python.Arg }
                $pyArgs += @('-m', 'venv', $VenvDir)
                & $python.Exe @pyArgs
                if ($LASTEXITCODE -ne 0 -or -not (Test-Path $VenvPython)) {
                    Write-Host "    WARN: venv creation failed with Python $($python.Version) — trying next candidate..." -ForegroundColor Yellow
                    continue
                }

                Write-Ok "Installing backend dependencies with Python $($python.Version) (first run can take a minute)..."
                Push-Location $BackendDir
                & $VenvPython -m pip install --disable-pip-version-check -r requirements.txt
                $pipExit = $LASTEXITCODE
                Pop-Location

                if ($pipExit -eq 0 -and (Test-VenvHealthy $VenvPython)) {
                    Write-Ok "Backend dependencies ready using Python $($python.Version)."
                    $venvReady = $true
                    break
                }

                Write-Host ("    WARN: pip install / import check failed with Python $($python.Version) " +
                            "(common on brand-new Python 3.14/3.15 without prebuilt wheels) — trying next candidate...") -ForegroundColor Yellow
            }
        }

        if (-not $venvReady) {
            Write-Fail ('Failed to build backend\venv with every available Python version. ' +
                        'Install Python 3.12 (winget install Python.Python.3.12) and re-run run.cmd.')
        }

        Write-Step "Starting backend API on http://127.0.0.1:$BackendPort"
        $backendCmd = @'
$Host.UI.RawUI.WindowTitle = 'POLARIS - backend API (:8001)'
Set-Location '__BACKEND_DIR__'
$env:DEMO_MODE = 'true'
Write-Host 'POLARIS backend starting on http://127.0.0.1:8001 (first boot seeds the demo shipments)...' -ForegroundColor Cyan
& '__VENV_PYTHON__' -m uvicorn app.main:app --host 127.0.0.1 --port 8001
Write-Host 'Backend stopped.' -ForegroundColor Yellow
'@
        $backendCmd = $backendCmd.Replace('__BACKEND_DIR__', $BackendDir).Replace('__VENV_PYTHON__', $VenvPython)
        $backendCmd = $backendCmd -replace "`r?`n", '; '
        Start-Process -FilePath 'powershell.exe' -ArgumentList '-NoExit', '-Command', $backendCmd -WindowStyle Normal
        if (-not (Wait-ForHttp "http://127.0.0.1:$BackendPort/health" 60)) {
            Write-Fail "Backend did not respond within 60s. Check the 'POLARIS - backend API' window for the error."
        }
        Write-Ok "Backend is healthy: http://127.0.0.1:$BackendPort/health"
    }

    # --- frontend: dependencies + Vite window --------------------------------
    if ($needFrontend) {
        Write-Step 'Checking Node.js / npm'
        $nodeOut = $null
        try { $nodeOut = & node --version 2> $null } catch { }
        if (-not $nodeOut -or $LASTEXITCODE -ne 0) {
            Write-Fail 'Node.js was not found. Install the LTS (e.g., winget install OpenJS.NodeJS.LTS), then re-run.'
        }
        $nodeVersion = [version] (($nodeOut | Select-Object -First 1) -replace '^v', '')
        $nodeOk = ($nodeVersion.Major -eq 20 -and $nodeVersion.Minor -ge 19) -or
                  ($nodeVersion.Major -ge 22 -and ($nodeVersion.Major -gt 22 -or $nodeVersion.Minor -ge 12))
        if (-not $nodeOk) {
            Write-Fail "Node $nodeVersion is too old - Vite 8 requires Node 20.19+ or 22.12+. Install the LTS, then re-run."
        }
        Write-Ok "Node $nodeVersion."
        try {
            $npmOut = & npm --version 2> $null
            if ($LASTEXITCODE -ne 0) { throw }
        } catch {
            Write-Fail 'npm was not found (it ships with Node.js). Reinstall Node, then re-run.'
        }
        Write-Ok "npm $npmOut."

        $nodeModules = Join-Path $FrontendDir 'node_modules'
        Push-Location $FrontendDir
        if (-not (Test-Path $nodeModules)) {
            Write-Step 'Installing frontend dependencies (npm ci)'
            npm ci --no-audit --no-fund
            $npmExit = $LASTEXITCODE
        } else {
            Write-Step 'Refreshing frontend dependencies (npm install)'
            npm install --no-audit --no-fund
            $npmExit = $LASTEXITCODE
        }
        Pop-Location
        if ($npmExit -ne 0) {
            Write-Fail 'npm install failed - check network/proxy access to the npm registry, then re-run (safe: it resumes).'
        }
        Write-Ok 'Frontend dependencies are ready.'

        Write-Step "Starting dashboard on http://127.0.0.1:$FrontendPort"
        $frontendCmd = @'
$Host.UI.RawUI.WindowTitle = 'POLARIS - dashboard (:4173)'
Set-Location '__FRONTEND_DIR__'
Write-Host 'POLARIS dashboard (Vite) starting on http://127.0.0.1:4173 ...' -ForegroundColor Cyan
npm run dev -- --host 127.0.0.1 --port 4173 --strictPort
Write-Host 'Dashboard stopped.' -ForegroundColor Yellow
'@
        $frontendCmd = $frontendCmd.Replace('__FRONTEND_DIR__', $FrontendDir)
        $frontendCmd = $frontendCmd -replace "`r?`n", '; '
        Start-Process -FilePath 'powershell.exe' -ArgumentList '-NoExit', '-Command', $frontendCmd -WindowStyle Normal
        if (-not (Wait-ForHttp "http://127.0.0.1:$FrontendPort/" 90)) {
            Write-Fail "Dashboard did not respond within 90s. Check the 'POLARIS - dashboard' window for the error."
        }
        Write-Ok "Dashboard is serving: http://localhost:$FrontendPort"
    }
}

# --- summary ------------------------------------------------------------------
Write-Step 'POLARIS is up'
Write-Host ''
Write-Host "    Dashboard   http://127.0.0.1:$FrontendPort"  -ForegroundColor Green
Write-Host "    API docs    http://127.0.0.1:$BackendPort/docs"
Write-Host "    Health      http://127.0.0.1:$BackendPort/health"
try {
    $payload = Invoke-RestMethod -Uri "http://127.0.0.1:$BackendPort/api/shipments" -TimeoutSec 5
    # The endpoint returns a top-level array; tolerate a {shipments: [...]}
    # wrapper too. (Beware: `$payload.shipments` on an array does member
    # enumeration per element and yields a truthy array of nulls - hence
    # the explicit shape checks instead of a plain if.)
    if ($payload -is [System.Array]) {
        $list = $payload
    } elseif ($payload.PSObject.Properties['shipments']) {
        $list = @($payload.shipments)
    } else {
        $list = @($payload)
    }
    $ids = (@($list | ForEach-Object { $_.shipment_id }) -join ', ')
    if ($ids) { Write-Host "    Shipments $ids" }
} catch { }
Write-Host ''
Write-Host '    Stop the demo: close the two POLARIS windows (or Ctrl+C inside each).'

if (-not $NoBrowser) {
    Start-Process "http://127.0.0.1:$FrontendPort"
}
exit 0
