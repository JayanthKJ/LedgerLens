<#
.SYNOPSIS
    Starts the LedgerLens backend (FastAPI/Uvicorn) and frontend (Vite) servers together
    with separate log output.

.DESCRIPTION
    By default, opens a new Windows Terminal window with two side-by-side split panes
    showing backend logs on the left and frontend logs on the right.
    If Windows Terminal (`wt.exe`) is unavailable or `-Mode Separate` is specified,
    opens two separate PowerShell terminal windows instead.

.PARAMETER Mode
    Log layout mode: 'Split' (Windows Terminal split panes, default) or 'Separate'
    (two separate PowerShell console windows).

.PARAMETER BackendPort
    Port for the FastAPI/Uvicorn backend server. Defaults to 8000.

.PARAMETER FrontendPort
    Port for the Vite frontend dev server. Defaults to 5173.

.PARAMETER BindHost
    Host interface to bind both servers to. Defaults to '0.0.0.0' so devices on the
    local Wi-Fi/LAN network can connect.

.PARAMETER NoReload
    Disable Uvicorn auto-reload on backend file changes.

.PARAMETER DryRun
    Validate prerequisites and print the launch configuration without starting servers.

.EXAMPLE
    .\start-dev.ps1

.EXAMPLE
    .\start-dev.ps1 -Mode Separate

.EXAMPLE
    .\start-dev.ps1 -BackendPort 8001 -FrontendPort 5174
#>

[CmdletBinding()]
param(
    [ValidateSet('Split', 'Separate')]
    [string]$Mode = 'Split',

    [ValidateRange(1, 65535)]
    [int]$BackendPort = 8000,

    [ValidateRange(1, 65535)]
    [int]$FrontendPort = 5173,

    [ValidateNotNullOrEmpty()]
    [string]$BindHost = '0.0.0.0',

    [switch]$NoReload,

    [switch]$DryRun
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Escape-SingleQuoted {
    param([Parameter(Mandatory)][string]$Value)
    return $Value -replace "'", "''"
}

function ConvertTo-EncodedCommand {
    param([Parameter(Mandatory)][string]$ScriptText)
    $bytes = [System.Text.Encoding]::Unicode.GetBytes($ScriptText)
    return [Convert]::ToBase64String($bytes)
}

function New-ServerPaneScript {
    param(
        [Parameter(Mandatory)][string]$Title,
        [Parameter(Mandatory)][string]$WorkingDirectory,
        [Parameter(Mandatory)][string]$Url,
        [Parameter(Mandatory)][string]$CommandLine,
        [ValidateSet('Cyan', 'Green')][string]$AccentColor = 'Cyan'
    )

    $safeTitle = Escape-SingleQuoted $Title
    $safeDir = Escape-SingleQuoted $WorkingDirectory
    $safeUrl = Escape-SingleQuoted $Url

    return @"
`$Host.UI.RawUI.WindowTitle = '$safeTitle'
Set-Location -LiteralPath '$safeDir'
Write-Host '============================================================' -ForegroundColor $AccentColor
Write-Host '  $safeTitle' -ForegroundColor $AccentColor
Write-Host '  URL       : $safeUrl' -ForegroundColor Gray
Write-Host '  Directory : $safeDir' -ForegroundColor Gray
Write-Host '  Stop      : Press Ctrl+C in this pane/window' -ForegroundColor DarkGray
Write-Host '============================================================' -ForegroundColor $AccentColor
Write-Host ''
$CommandLine
`$exitCode = `$LASTEXITCODE
Write-Host ''
Write-Host "[$safeTitle] Process exited with code `$exitCode." -ForegroundColor Yellow
"@
}

function Get-LocalLanIPv4 {
    try {
        $routes = Get-NetRoute -AddressFamily IPv4 -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue |
            Sort-Object -Property RouteMetric, InterfaceMetric
        foreach ($route in $routes) {
            $ips = Get-NetIPAddress -InterfaceIndex $route.InterfaceIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue |
                Where-Object {
                    $_.IPAddress -notlike '127.*' -and
                    $_.IPAddress -notlike '169.254.*' -and
                    $_.PrefixOrigin -ne 'WellKnown'
                }
            if ($ips) {
                return ($ips | Select-Object -First 1 -ExpandProperty IPAddress)
            }
        }
    }
    catch {
        # Fall back to .NET host lookup below
    }

    try {
        $hostAddresses = [System.Net.Dns]::GetHostAddresses([System.Net.Dns]::GetHostName()) |
            Where-Object {
                $_.AddressFamily -eq [System.Net.Sockets.AddressFamily]::InterNetwork -and
                $_.IPAddressToString -notlike '127.*' -and
                $_.IPAddressToString -notlike '169.254.*'
            }
        if ($hostAddresses) {
            return ($hostAddresses | Select-Object -First 1).IPAddressToString
        }
    }
    catch {
        return $null
    }

    return $null
}

function Test-PortInUse {
    param([Parameter(Mandatory)][int]$Port)
    try {
        $listeners = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
        return ($null -ne $listeners)
    }
    catch {
        return $false
    }
}

$repoRoot = $PSScriptRoot
$backendDir = Join-Path $repoRoot 'backend'
$frontendDir = Join-Path $repoRoot 'frontend'
$pythonExe = Join-Path $backendDir '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonExe -PathType Leaf)) {
    $pythonExe = Join-Path $repoRoot '.venv\Scripts\python.exe'
}
if (-not (Test-Path -LiteralPath $pythonExe -PathType Leaf)) {
    $pythonCmd = Get-Command python -ErrorAction SilentlyContinue
    if ($pythonCmd) {
        $pythonExe = $pythonCmd.Source
    }
}

if (-not (Test-Path -LiteralPath $backendDir -PathType Container)) {
    throw "Backend directory not found: $backendDir"
}
if (-not (Test-Path -LiteralPath $frontendDir -PathType Container)) {
    throw "Frontend directory not found: $frontendDir"
}
if (-not (Test-Path -LiteralPath $pythonExe -PathType Leaf)) {
    throw "Python not found at '.venv\Scripts\python.exe' or on PATH. Create .venv and run: pip install -r backend\requirements.txt"
}

$npmCmd = Get-Command npm -ErrorAction SilentlyContinue
if (-not $npmCmd) {
    throw "'npm' was not found on PATH. Ensure Node.js is installed and available."
}
if (-not (Test-Path -LiteralPath (Join-Path $frontendDir 'node_modules') -PathType Container)) {
    throw "Frontend dependencies are missing (`frontend\node_modules`). Run 'npm install' inside '$frontendDir' first."
}

if (Test-PortInUse -Port $BackendPort) {
    Write-Warning "Port $BackendPort is already in use. The backend server may fail to bind."
}
if (Test-PortInUse -Port $FrontendPort) {
    Write-Warning "Port $FrontendPort is already in use. Vite may fail or choose another port."
}

$uvicornArgs = @('-m', 'uvicorn', 'app.main:app')
if (-not $NoReload) {
    $uvicornArgs += '--reload'
}
$uvicornArgs += @('--host', $BindHost, '--port', $BackendPort.ToString())

$safePythonExe = Escape-SingleQuoted $pythonExe
$backendCommand = "& '$safePythonExe' $($uvicornArgs -join ' ')"
$frontendCommand = "npm run dev -- --host $BindHost --port $FrontendPort"

$lanIp = if ($BindHost -eq '0.0.0.0' -or $BindHost -eq '::') { Get-LocalLanIPv4 } else { $null }
$localBackendHost = if ($BindHost -eq '0.0.0.0' -or $BindHost -eq '::') { '127.0.0.1' } else { $BindHost }
$localFrontendHost = if ($BindHost -eq '0.0.0.0' -or $BindHost -eq '::') { 'localhost' } else { $BindHost }

$backendUrl = "http://${localBackendHost}:$BackendPort"
$frontendUrl = "http://${localFrontendHost}:$FrontendPort"
$backendNetworkUrl = if ($lanIp) { "http://${lanIp}:$BackendPort" } else { $null }
$frontendNetworkUrl = if ($lanIp) { "http://${lanIp}:$FrontendPort" } else { $null }

$backendPaneUrl = if ($backendNetworkUrl) { "$backendUrl | LAN: $backendNetworkUrl (Docs: $backendNetworkUrl/docs)" } else { "$backendUrl (Docs: $backendUrl/docs)" }
$frontendPaneUrl = if ($frontendNetworkUrl) { "$frontendUrl | LAN: $frontendNetworkUrl" } else { $frontendUrl }

$backendScript = New-ServerPaneScript `
    -Title 'LedgerLens Backend (FastAPI)' `
    -WorkingDirectory $backendDir `
    -Url $backendPaneUrl `
    -CommandLine $backendCommand `
    -AccentColor 'Cyan'

$frontendScript = New-ServerPaneScript `
    -Title 'LedgerLens Frontend (Vite)' `
    -WorkingDirectory $frontendDir `
    -Url $frontendPaneUrl `
    -CommandLine $frontendCommand `
    -AccentColor 'Green'

$wtCmd = Get-Command wt.exe -ErrorAction SilentlyContinue
$effectiveMode = $Mode
if ($effectiveMode -eq 'Split' -and -not $wtCmd) {
    Write-Warning "Windows Terminal (wt.exe) not found; falling back to Separate terminal windows."
    $effectiveMode = 'Separate'
}

if ($DryRun) {
    Write-Host "DryRun Mode: $effectiveMode" -ForegroundColor Cyan
    Write-Host "Backend  : $backendCommand (cwd: $backendDir)"
    Write-Host "Frontend : $frontendCommand (cwd: $frontendDir)"
    if ($frontendNetworkUrl) {
        Write-Host "Wi-Fi/LAN Frontend : $frontendNetworkUrl" -ForegroundColor Green
        Write-Host "Wi-Fi/LAN Backend  : $backendNetworkUrl" -ForegroundColor Cyan
    }
    return
}

$backendEncoded = ConvertTo-EncodedCommand -ScriptText $backendScript
$frontendEncoded = ConvertTo-EncodedCommand -ScriptText $frontendScript

if ($effectiveMode -eq 'Split') {
    $wtArgs = @(
        '-w', 'new',
        'new-tab', '--title', '"LedgerLens Backend"', '--suppressApplicationTitle', '-d', "`"$backendDir`"",
        'powershell.exe', '-NoExit', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-EncodedCommand', $backendEncoded,
        ';',
        'split-pane', '-V', '--title', '"LedgerLens Frontend"', '--suppressApplicationTitle', '-d', "`"$frontendDir`"",
        'powershell.exe', '-NoExit', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-EncodedCommand', $frontendEncoded
    ) -join ' '

    Start-Process -FilePath $wtCmd.Source -ArgumentList $wtArgs
    Write-Host "Started LedgerLens backend & frontend in Windows Terminal split panes." -ForegroundColor Green
}
else {
    Start-Process -FilePath 'powershell.exe' -WorkingDirectory $backendDir -ArgumentList @(
        '-NoExit', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-EncodedCommand', $backendEncoded
    )
    Start-Process -FilePath 'powershell.exe' -WorkingDirectory $frontendDir -ArgumentList @(
        '-NoExit', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-EncodedCommand', $frontendEncoded
    )
    Write-Host "Started LedgerLens backend & frontend in two separate PowerShell windows." -ForegroundColor Green
}

Write-Host "  Backend  : $backendUrl (Swagger docs: $backendUrl/docs)" -ForegroundColor Cyan
Write-Host "  Frontend : $frontendUrl" -ForegroundColor Green
if ($frontendNetworkUrl) {
    Write-Host "  Wi-Fi/LAN Frontend : $frontendNetworkUrl" -ForegroundColor Green
    Write-Host "  Wi-Fi/LAN Backend  : $backendNetworkUrl" -ForegroundColor Cyan
}
