<#
.SYNOPSIS
    Starts T's lightweight HTTP Laptop Agent (zero-SSH companion for the T PWA)
    and optionally exposes it securely over Tailscale HTTPS (tailscale serve).
.PARAMETER Token
    Optional Bearer token required by the agent (set the same token in T PWA Settings).
.PARAMETER Port
    Local port to bind on 127.0.0.1 (default: 8765).
#>
param(
    [string]$Token = "",
    [int]$Port = 8765
)

$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

if ($Token -ne "") {
    $env:LAPTOP_AGENT_TOKEN = $Token
    Write-Host "Bearer token auth ENABLED." -ForegroundColor Green
} else {
    Write-Host "Tip: Pass -Token 'your-secret' to require Bearer auth from the T PWA." -ForegroundColor Yellow
}

if (Get-Command tailscale -ErrorAction SilentlyContinue) {
    Write-Host "`nTo expose over Tailscale HTTPS (no mixed-content blocks from GitHub Pages):" -ForegroundColor Cyan
    Write-Host "  tailscale serve --bg http://127.0.0.1:$Port" -ForegroundColor White
    Write-Host "  (Then paste the https://...ts.net URL into T PWA Settings -> Laptop Agent URL.)`n" -ForegroundColor Gray
} else {
    Write-Host "`nInstall/login to Tailscale first so your Tab A can reach this agent privately." -ForegroundColor Yellow
}

$Uvicorn = Join-Path $RepoRoot ".venv\Scripts\uvicorn.exe"
if (-not (Test-Path $Uvicorn)) {
    Write-Error "Virtual environment not found at $Uvicorn. Run python -m venv .venv and install requirements.txt first."
    exit 1
}

& $Uvicorn laptop_agent:app --host 127.0.0.1 --port $Port
