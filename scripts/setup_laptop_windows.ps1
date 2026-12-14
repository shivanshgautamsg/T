<#
.SYNOPSIS
    Enables OpenSSH Server on Windows and installs the Galaxy Tab A SSH public key.
.PARAMETER TabPublicKey
    Optional SSH public key string copied from Termux (~/.ssh/id_ed25519.pub).
#>
param(
    [string]$TabPublicKey = ""
)

Write-Host "[1/4] Checking OpenSSH Server capability..." -ForegroundColor Cyan
$cap = Get-WindowsCapability -Online | Where-Object Name -like 'OpenSSH.Server*'
if ($cap.State -ne 'Installed') {
    Write-Host "Installing OpenSSH.Server..." -ForegroundColor Yellow
    Add-WindowsCapability -Online -Name $cap.Name
} else {
    Write-Host "OpenSSH.Server is already installed." -ForegroundColor Green
}

Write-Host "[2/4] Starting sshd service and setting Automatic startup..." -ForegroundColor Cyan
Start-Service sshd
Set-Service -Name sshd -StartupType Automatic

Write-Host "[3/4] Ensuring firewall allows SSH (port 22)..." -ForegroundColor Cyan
$rule = Get-NetFirewallRule -Name "OpenSSH-Server-In-TCP" -ErrorAction SilentlyContinue
if (-not $rule) {
    New-NetFirewallRule -Name "OpenSSH-Server-In-TCP" -DisplayName "OpenSSH Server (sshd)" -Enabled True -Direction Inbound -Protocol TCP -Action Allow -LocalPort 22 | Out-Null
}

Write-Host "[4/4] Configuring authorized_keys..." -ForegroundColor Cyan
if ($TabPublicKey -ne "") {
    $isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
    if ($isAdmin) {
        $authPath = "$env:ProgramData\ssh\administrators_authorized_keys"
    } else {
        $sshDir = "$env:USERPROFILE\.ssh"
        New-Item -ItemType Directory -Force -Path $sshDir | Out-Null
        $authPath = "$sshDir\authorized_keys"
    }
    Add-Content -Path $authPath -Value $TabPublicKey.Trim()
    Write-Host "Appended Tab A public key to $authPath" -ForegroundColor Green
} else {
    Write-Host "Pass -TabPublicKey 'ssh-ed25519 ...' to auto-append your Tab A key." -ForegroundColor Yellow
}

if (Get-Command tailscale -ErrorAction SilentlyContinue) {
    Write-Host "`nLaptop Tailscale IP:" -ForegroundColor Cyan
    tailscale ip -4
} else {
    Write-Host "`nInstall Tailscale on Windows so T can reach this laptop from anywhere." -ForegroundColor Yellow
}
