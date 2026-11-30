[CmdletBinding()]
param(
    [string]$PythonLauncher = "py",
    [string]$PythonVersion = "-3.14",
    [string]$InnoCompiler = "",
    [string]$WebView2StandaloneUrl = "",
    [string]$WebView2BootstrapperUrl = "https://go.microsoft.com/fwlink/p/?LinkId=2124703",
    [switch]$BuildOnlineInstaller,
    [switch]$SkipTests
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$RuntimeName = "MicrosoftEdgeWebView2RuntimeInstallerX64.exe"
$BootstrapperName = "MicrosoftEdgeWebView2Setup.exe"
$PrereqDir = Join-Path $Root "installer\prerequisites"
$RuntimePath = Join-Path $PrereqDir $RuntimeName
$BootstrapperPath = Join-Path $PrereqDir $BootstrapperName

function Invoke-Checked([string]$Command, [string[]]$Arguments) {
    & $Command @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Command failed ($LASTEXITCODE): $Command $($Arguments -join ' ')" }
}

function Assert-MicrosoftSignature([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        throw "Required Microsoft WebView2 installer not found: $Path"
    }
    $signature = Get-AuthenticodeSignature -LiteralPath $Path
    if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'Microsoft Corporation') {
        throw "WebView2 prerequisite failed Microsoft's Authenticode signature check. Build stopped."
    }
    Write-Host "Verified Microsoft signature: $($signature.SignerCertificate.Subject)" -ForegroundColor Green
}

if (-not [Environment]::Is64BitOperatingSystem) { throw "LocalShare Windows installer currently targets 64-bit Windows (x64)." }
if (-not (Test-Path ".\localshare_assets\localshare.ico")) { throw "Missing Windows application icon." }

if (-not $InnoCompiler) {
    # Prefer an ISCC.exe already available on PATH, then probe common machine- and
    # per-user installation locations for both supported major versions.
    $pathCompiler = Get-Command "ISCC.exe" -ErrorAction SilentlyContinue
    if ($pathCompiler) { $InnoCompiler = $pathCompiler.Source }
}
if (-not $InnoCompiler) {
    $searchRoots = @(
        ${env:ProgramFiles(x86)},
        $env:ProgramFiles,
        (Join-Path $env:LOCALAPPDATA "Programs")
    ) | Where-Object { $_ -and (Test-Path $_) } | Select-Object -Unique

    $candidates = foreach ($base in $searchRoots) {
        foreach ($version in @("7", "6")) {
            Join-Path $base "Inno Setup $version\ISCC.exe"
        }
    }
    $InnoCompiler = $candidates | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1
}
if (-not $InnoCompiler -or -not (Test-Path -LiteralPath $InnoCompiler -PathType Leaf)) {
    throw "Inno Setup compiler (ISCC.exe) not found. Install Inno Setup 7 (recommended) or 6, or pass -InnoCompiler with the full ISCC.exe path."
}
Write-Host "Using Inno Setup compiler: $InnoCompiler" -ForegroundColor Green

New-Item -ItemType Directory -Force -Path $PrereqDir | Out-Null
if (-not (Test-Path -LiteralPath $RuntimePath) -and $WebView2StandaloneUrl) {
    Write-Host "Downloading the Microsoft WebView2 Evergreen x64 Standalone Installer..."
    Invoke-WebRequest -Uri $WebView2StandaloneUrl -OutFile $RuntimePath
}
if (-not (Test-Path -LiteralPath $RuntimePath)) {
    throw @"
The offline WebView2 runtime is required to build the self-contained installer.
Download the x64 'Evergreen Standalone Installer' from:
https://developer.microsoft.com/microsoft-edge/webview2/
Save it as:
$RuntimePath
Then rerun this script. The build verifies Microsoft's Authenticode signature before bundling it.
"@
}
Assert-MicrosoftSignature $RuntimePath
if ($BuildOnlineInstaller) {
    if (-not (Test-Path -LiteralPath $BootstrapperPath)) {
        Write-Host "Downloading Microsoft's WebView2 Evergreen Bootstrapper..."
        Invoke-WebRequest -Uri $WebView2BootstrapperUrl -OutFile $BootstrapperPath
    }
    Assert-MicrosoftSignature $BootstrapperPath
}

$SelectedPythonText = & $PythonLauncher $PythonVersion -c "import sys; print('.'.join(map(str, sys.version_info[:2])))"
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($SelectedPythonText)) {
    throw "Could not run Python selector '$PythonVersion' using '$PythonLauncher'."
}
try {
    $SelectedPythonVersion = [version]$SelectedPythonText
} catch {
    throw "Could not parse Python version '$SelectedPythonText'."
}
if ($SelectedPythonVersion -lt [version]"3.10") {
    throw "Python 3.10 or newer is required; selected Python is $SelectedPythonVersion."
}

if (-not (Test-Path ".\.venv\Scripts\python.exe")) {
    Invoke-Checked $PythonLauncher @($PythonVersion,'-m','venv','.venv')
}
$VenvPython = Join-Path $Root ".venv\Scripts\python.exe"
$VenvPythonText = & $VenvPython -c "import sys; print('.'.join(map(str, sys.version_info[:2])))"
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($VenvPythonText)) {
    throw "Could not determine the Python version in .venv."
}
if ([version]$VenvPythonText -lt [version]"3.10") {
    throw "The existing .venv uses Python $VenvPythonText; Python 3.10 or newer is required. Remove .venv and rerun the build."
}
if ([version]$VenvPythonText -ne $SelectedPythonVersion) {
    throw "The existing .venv uses Python $VenvPythonText, but '$PythonVersion' selects Python $SelectedPythonVersion. Remove .venv and rerun the build."
}
Write-Host "Using Python $VenvPythonText" -ForegroundColor Green
Invoke-Checked $VenvPython @('-m','pip','install','--upgrade','pip')
Invoke-Checked $VenvPython @('-m','pip','install','-r','requirements.txt','pyinstaller')

if (-not $SkipTests) {
    Write-Host 'Running LocalShare integration and packaging checks...'
    Invoke-Checked $VenvPython @('test_localshare_release.py')
    Invoke-Checked $VenvPython @('test_packaging_config.py')
}

Invoke-Checked $VenvPython @('build_executable.py')
if (-not (Test-Path ".\dist\LocalShare.exe")) { throw "PyInstaller did not produce dist\LocalShare.exe." }

New-Item -ItemType Directory -Force -Path (Join-Path $Root 'dist\installer') | Out-Null
Invoke-Checked $InnoCompiler @('/Qp', (Join-Path $Root 'installer\LocalShare.iss'))

$Setup = Join-Path $Root "dist\installer\LocalShare-Setup.exe"
if (-not (Test-Path $Setup)) { throw "Inno Setup did not produce LocalShare-Setup.exe." }
$setupSizeMB = [math]::Round((Get-Item $Setup).Length / 1MB, 1)
Write-Host "SUCCESS: $Setup ($setupSizeMB MB)" -ForegroundColor Green
Write-Host "The installer contains the signed WebView2 x64 Evergreen Standalone Installer and can install LocalShare without internet."
Write-Host "After installation, Microsoft's Edge Update service manages Evergreen Runtime updates when internet is available."

if ($BuildOnlineInstaller) {
    Invoke-Checked $InnoCompiler @('/Qp','/DOnlineSetup=1', (Join-Path $Root 'installer\LocalShare.iss'))
    $OnlineSetup = Join-Path $Root "dist\installer\LocalShare-Setup-Online.exe"
    if (-not (Test-Path $OnlineSetup)) { throw "Inno Setup did not produce LocalShare-Setup-Online.exe." }
    $onlineSizeMB = [math]::Round((Get-Item $OnlineSetup).Length / 1MB, 1)
    Write-Host "SUCCESS: $OnlineSetup ($onlineSizeMB MB)" -ForegroundColor Green
    Write-Host "The online installer uses Microsoft's signed WebView2 Bootstrapper and requires internet only if the runtime is missing."
}
