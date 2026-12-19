$ErrorActionPreference = "Continue"

$RepoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$QuantDir = Join-Path $RepoRoot "services\quant"
$WebDir = Join-Path $RepoRoot "apps\web"
$VenvDir = Join-Path $QuantDir ".venv_quant"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"

function Refresh-ProcessPath {
    $machinePath = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $userPath = [Environment]::GetEnvironmentVariable("Path", "User")
    $env:PATH = "$machinePath;$userPath;$env:PATH"
}

function Find-NpmExecutable {
    $candidates = @(
        "npm.cmd",
        "npm",
        "$env:ProgramFiles\nodejs\npm.cmd",
        "${env:ProgramFiles(x86)}\nodejs\npm.cmd",
        "$env:LOCALAPPDATA\Programs\nodejs\npm.cmd",
        "$env:APPDATA\nvm\current\npm.cmd"
    )
    foreach ($npmCandidate in $candidates) {
        $cmd = Get-Command $npmCandidate -ErrorAction SilentlyContinue
        if ($cmd) { return $cmd.Source }
        if ($npmCandidate -and (Test-Path $npmCandidate)) { return $npmCandidate }
    }
    return $null
}

function Find-PythonExecutable {
    foreach ($candidate in @("python", "py")) {
        $cmd = Get-Command $candidate -ErrorAction SilentlyContinue
        if (-not $cmd) { continue }
        if ($cmd.Source -like "*WindowsApps*") { continue }
        if ($candidate -eq "py") {
            & py -3 --version 2>$null | Out-Null
            if ($LASTEXITCODE -eq 0) { return "py" }
        } else {
            & $cmd.Source --version 2>$null | Out-Null
            if ($LASTEXITCODE -eq 0) { return $cmd.Source }
        }
    }

    # Also check legacy .venv\pyvenv.cfg home and standard Windows Python folders (including Python 3.15)
    $legacyCfg = Join-Path $RepoRoot ".venv\pyvenv.cfg"
    if (Test-Path $legacyCfg) {
        $homeLine = Get-Content $legacyCfg | Where-Object { $_ -match "^home\s*=" } | Select-Object -First 1
        if ($homeLine) {
            $homeDir = ($homeLine -split "=", 2)[1].Trim()
            $cfgPy = Join-Path $homeDir "python.exe"
            if (Test-Path $cfgPy) { return $cfgPy }
        }
    }

    $globRoots = @(
        "C:\Python*\python.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python*\python.exe",
        "$env:ProgramFiles\Python*\python.exe"
    )
    foreach ($pattern in $globRoots) {
        $found = Get-ChildItem -Path $pattern -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | Select-Object -First 1
        if ($found -and (Test-Path $found.FullName)) {
            return $found.FullName
        }
    }
    return $null
}

Write-Host "[1/6] Checking Node.js and Python..." -ForegroundColor Cyan

$NpmExe = Find-NpmExecutable
if (-not $NpmExe) {
    Write-Warning "Node.js / npm was not found on this PC."
    $winget = Get-Command "winget" -ErrorAction SilentlyContinue
    if ($winget) {
        $answer = Read-Host "Install Node.js LTS automatically via winget now? [Y/N]"
        if ($answer -match "^[Yy]") {
            & winget install -e --id OpenJS.NodeJS.LTS --accept-package-agreements --accept-source-agreements
            Refresh-ProcessPath
            $NpmExe = Find-NpmExecutable
        }
    }
}
if (-not $NpmExe) {
    throw "Node.js / npm is required for Next.js. Install Node.js 20+ LTS (https://nodejs.org or 'winget install OpenJS.NodeJS.LTS') and re-run launch_quantlab.bat."
}
$NodeDir = Split-Path -Parent $NpmExe
if ($env:PATH -notlike "*$NodeDir*") {
    $env:PATH = "$NodeDir;$env:PATH"
}
Write-Host "  Found npm    -> $NpmExe" -ForegroundColor Gray

$BasePython = Find-PythonExecutable
if (-not $BasePython -and -not (Test-Path $VenvPython)) {
    Write-Warning "Python 3.11+ was not found on this PC."
    $winget = Get-Command "winget" -ErrorAction SilentlyContinue
    if ($winget) {
        $answer = Read-Host "Install Python 3.12 automatically via winget now? [Y/N]"
        if ($answer -match "^[Yy]") {
            & winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
            Refresh-ProcessPath
            $BasePython = Find-PythonExecutable
        }
    }
}
if (-not $BasePython -and -not (Test-Path $VenvPython)) {
    throw "Python 3.11+ is required for FastAPI. Install Python 3.12 ('winget install Python.Python.3.12') and re-run launch_quantlab.bat."
}
if ($BasePython) {
    Write-Host "  Found Python -> $BasePython" -ForegroundColor Gray
}

Write-Host "[2/6] Checking environment files (.env & apps\web\.env.local)..." -ForegroundColor Cyan
$Utf8NoBom = [System.Text.UTF8Encoding]::new($false)
$RootEnv = Join-Path $RepoRoot ".env"
$RootEnvExample = Join-Path $RepoRoot ".env.example"
if (-not (Test-Path $RootEnv) -and (Test-Path $RootEnvExample)) {
    Copy-Item $RootEnvExample $RootEnv
    Write-Host "  Created .env from .env.example (Local SQLite Sandbox enabled)." -ForegroundColor Gray
}

if (Test-Path $RootEnv) {
    $EnvContent = [System.IO.File]::ReadAllText($RootEnv, [System.Text.Encoding]::UTF8)
    if ($EnvContent -match "your-project-ref\.supabase\.co" -or $EnvContent -match "your-supabase-jwt-secret") {
        Write-Warning "Detected placeholder Supabase values inside .env. Clearing placeholders so Local SQLite Sandbox boots cleanly..."
        $Cleaned = $EnvContent `
            -replace "(?m)^NEXT_PUBLIC_SUPABASE_URL=https://your-project-ref\.supabase\.co\r?$", "NEXT_PUBLIC_SUPABASE_URL=" `
            -replace "(?m)^NEXT_PUBLIC_SUPABASE_ANON_KEY=your-supabase-anon-key\r?$", "NEXT_PUBLIC_SUPABASE_ANON_KEY=" `
            -replace "(?m)^SUPABASE_JWT_SECRET=your-supabase-jwt-secret\r?$", "SUPABASE_JWT_SECRET=" `
            -replace "(?m)^DATABASE_URL=postgresql://postgres:your-password@db\.your-project-ref\.supabase\.co:5432/postgres\r?$", "DATABASE_URL="
        [System.IO.File]::WriteAllText($RootEnv, $Cleaned, $Utf8NoBom)
    }
}

$WebEnv = Join-Path $WebDir ".env.local"
$WebEnvExample = Join-Path $WebDir ".env.local.example"
if (-not (Test-Path $WebEnv) -and (Test-Path $WebEnvExample)) {
    Copy-Item $WebEnvExample $WebEnv
    Write-Host "  Created apps\web\.env.local from .env.local.example." -ForegroundColor Gray
}

Write-Host "[3/6] Preparing Python backend virtual environment..." -ForegroundColor Cyan
if (-not (Test-Path $VenvPython)) {
    Write-Host "  Creating $VenvDir ..." -ForegroundColor Gray
    if ($BasePython -eq "py") {
        & py -3 -m venv $VenvDir
    } else {
        & $BasePython -m venv $VenvDir
    }
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $VenvPython)) {
        throw "Failed to create Python virtual environment at $VenvDir."
    }
}

& $VenvPython -c "import fastapi, uvicorn, pydantic_settings, pandas, numpy, jwt, httpx, SmartApi, pyotp" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "  Installing FastAPI + Quant Python dependencies (first run takes 1-3 mins)..." -ForegroundColor Yellow
    & $VenvPython -m pip install --upgrade pip
    & $VenvPython -m pip install -r (Join-Path $QuantDir "requirements.txt")
    if ($LASTEXITCODE -ne 0) {
        throw "pip install failed inside $VenvDir. Check the Python error output above."
    }
}

Write-Host "[4/6] Checking Next.js frontend dependencies..." -ForegroundColor Cyan
$NextBin = Join-Path $WebDir "node_modules\.bin\next.cmd"
if (-not (Test-Path $NextBin)) {
    Write-Host "  Running npm install in apps\web (first run takes 1-2 mins)..." -ForegroundColor Yellow
    Push-Location $WebDir
    try {
        & $NpmExe install
        if ($LASTEXITCODE -ne 0) {
            throw "npm install failed inside $WebDir."
        }
    } finally {
        Pop-Location
    }
}

Write-Host "[5/6] Starting FastAPI Quant Engine (:8000) and Next.js Terminal (:3000)..." -ForegroundColor Cyan
$BackendCmd = "title Vijay TradeLab - FastAPI (:8000) && .venv_quant\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload"
$FrontendCmd = "title Vijay TradeLab - Next.js (:3000) && npm.cmd run dev"

Start-Process -FilePath "cmd.exe" -WorkingDirectory $QuantDir -ArgumentList "/k", $BackendCmd
Start-Process -FilePath "cmd.exe" -WorkingDirectory $WebDir -ArgumentList "/k", $FrontendCmd

Write-Host "[6/6] Waiting for servers to respond..." -ForegroundColor Cyan
$BackendOk = $false
$FrontendOk = $false
for ($i = 1; $i -le 45; $i++) {
    Start-Sleep -Seconds 1
    if (-not $BackendOk) {
        try {
            $resp = Invoke-WebRequest -Uri "http://127.0.0.1:8000/api/v1/health" -UseBasicParsing -TimeoutSec 2
            if ($resp.StatusCode -eq 200) { $BackendOk = $true }
        } catch {}
    }
    if (-not $FrontendOk) {
        try {
            $resp2 = Invoke-WebRequest -Uri "http://127.0.0.1:3000" -UseBasicParsing -TimeoutSec 2
            if ($resp2.StatusCode -eq 200) { $FrontendOk = $true }
        } catch {}
    }
    if ($BackendOk -and $FrontendOk) {
        break
    }
}

if ($BackendOk) {
    Write-Host "  FastAPI Quant Engine ready -> http://127.0.0.1:8000/api/v1/health" -ForegroundColor Green
} else {
    Write-Warning "  FastAPI did not respond within 45s; check the 'NSE QuantLab - FastAPI (:8000)' window for errors."
}

if ($FrontendOk) {
    Write-Host "  Next.js Terminal ready    -> http://127.0.0.1:3000" -ForegroundColor Green
    Start-Process "http://127.0.0.1:3000"
} else {
    Write-Warning "  Next.js is still compiling or hit an error; check the 'NSE QuantLab - Next.js (:3000)' window, or visit http://127.0.0.1:3000 once 'Ready' appears."
}
