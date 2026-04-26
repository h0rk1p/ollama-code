# ollama-code install script (Windows / PowerShell)
#
# Usage (PowerShell, not as admin):
#   irm https://raw.githubusercontent.com/h0rk1p/ollama-code/main/install.ps1 | iex

$ErrorActionPreference = "Stop"

$RepoUrl    = if ($env:OLLAMA_CODE_REPO) { $env:OLLAMA_CODE_REPO } else { "https://github.com/h0rk1p/ollama-code.git" }
$InstallDir = if ($env:OLLAMA_CODE_DIR)  { $env:OLLAMA_CODE_DIR }  else { Join-Path $HOME ".ollama-code" }
$BinDir     = if ($env:OLLAMA_CODE_BIN)  { $env:OLLAMA_CODE_BIN }  else { Join-Path $HOME ".local\bin" }

function Write-Bold($msg) { Write-Host $msg -ForegroundColor Cyan }
function Write-Info($msg) { Write-Host "  $msg" }
function Write-Warn($msg) { Write-Host "!  $msg" -ForegroundColor Yellow }
function Fail($msg) { Write-Host "x  $msg" -ForegroundColor Red; exit 1 }

Write-Bold "ollama-code installer"

# Locate Python 3.9+
$pythonCmd = $null
foreach ($candidate in @("python", "python3", "py")) {
    $cmd = Get-Command $candidate -ErrorAction SilentlyContinue
    if ($cmd) {
        $verOutput = & $cmd.Source --version 2>&1
        if ($verOutput -match "Python (\d+)\.(\d+)") {
            $major = [int]$Matches[1]; $minor = [int]$Matches[2]
            if ($major -gt 3 -or ($major -eq 3 -and $minor -ge 9)) {
                $pythonCmd = $cmd.Source
                Write-Info "python: $verOutput"
                break
            }
        }
    }
}
if (-not $pythonCmd) {
    Fail "Python 3.9+ not found. Install from https://python.org and re-run."
}

if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    Fail "git not found. Install from https://git-scm.com and re-run."
}

# Clone or update
if (Test-Path (Join-Path $InstallDir ".git")) {
    Write-Info "updating $InstallDir"
    git -C $InstallDir pull --ff-only | Out-Null
} else {
    Write-Info "cloning into $InstallDir"
    git clone --depth 1 $RepoUrl $InstallDir | Out-Null
}

# Create venv and install
Write-Info "creating venv"
& $pythonCmd -m venv (Join-Path $InstallDir ".venv")
$venvPython = Join-Path $InstallDir ".venv\Scripts\python.exe"
& $venvPython -m pip install --quiet --upgrade pip
& $venvPython -m pip install --quiet $InstallDir

# Shim
New-Item -ItemType Directory -Force -Path $BinDir | Out-Null
$shim = Join-Path $BinDir "ollama-code.cmd"
$venvExe = Join-Path $InstallDir ".venv\Scripts\ollama-code.exe"
@"
@echo off
"$venvExe" %*
"@ | Set-Content -Encoding ASCII $shim

Write-Bold "installed!"
Write-Info "binary: $shim"

# PATH check
$pathParts = $env:PATH -split ";"
if (-not ($pathParts -contains $BinDir)) {
    Write-Warn "$BinDir is not on your PATH. Run this once to add it for your user:"
    Write-Host "    [Environment]::SetEnvironmentVariable('PATH', `"`$env:PATH;$BinDir`", 'User')"
}

if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
    Write-Warn "ollama not found. Install it from https://ollama.com/download/windows to use this tool."
}

Write-Bold "next: pull a tool-calling model and run"
Write-Host "    ollama pull qwen2.5-coder:7b"
Write-Host "    ollama-code"
