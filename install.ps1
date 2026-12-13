# Installs the statement-analyser skill for Claude Code (Windows PowerShell).
# Usage: powershell -ExecutionPolicy Bypass -File install.ps1           (all projects)
#        powershell -ExecutionPolicy Bypass -File install.ps1 -Project  (this project only)
param([switch]$Project)
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
if ($Project) { $dest = Join-Path (Get-Location) ".claude\skills" } else { $dest = Join-Path $env:USERPROFILE ".claude\skills" }
$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) { $py = Get-Command py -ErrorAction SilentlyContinue }
if (-not $py) { Write-Error "Python not found. Install Python 3.8+ first."; exit 1 }
New-Item -ItemType Directory -Force -Path $dest | Out-Null
$target = Join-Path $dest "statement-analyser"
if (Test-Path $target) { Remove-Item -Recurse -Force $target }
Copy-Item -Recurse (Join-Path $here "skills\statement-analyser") $target
Get-ChildItem -Path $target -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force
Write-Host "Installed to $target"
& $py.Source -B (Join-Path $target "scripts\finance.py") check (Join-Path $target "assets\sample_bank_statement.json") | Out-Null
if ($LASTEXITCODE -eq 0) { Write-Host "Self-check passed. Restart Claude Code to pick up the skill." }
