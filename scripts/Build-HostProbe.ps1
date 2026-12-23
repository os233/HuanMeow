# Build only the prepared, isolated MaaFwApp v0.3.0 host described in PATCHES.md.
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Source,
    [switch]$UseBuildCache
)

$ErrorActionPreference = 'Stop'
$sourceDir = (Resolve-Path -LiteralPath $Source).Path
$profilePath = (Resolve-Path "$PSScriptRoot/../probes/clients/profile-mumu.yaml").Path
$init = (Resolve-Path "$PSScriptRoot/host-v24.gradle").Path
$cache = if ($UseBuildCache) { '--build-cache' } else { '--no-build-cache' }
$previousProfile = $env:PI_PROFILE
$previousNdk = $env:BUILD_NDK_VERSION
Push-Location -LiteralPath $sourceDir
try {
    if ((Get-Content .maafwversion -Raw).Trim() -ne 'v6.0.0') { throw 'Wrong MaaFramework version' }
    if (!(Test-Path -LiteralPath .git)) { throw 'Expected an isolated host checkout' }
    $tree = git write-tree
    if ($LASTEXITCODE -or $tree -ne 'd112b7ee681c4dc19fede4a263ca1ec081ff4668') {
        throw 'Expected the eight staged host patches from PATCHES.md'
    }
    $changes = git status --porcelain
    if ($LASTEXITCODE -or ($changes -match '^.[^ ]')) { throw 'Unexpected unstaged or untracked host files' }
    $env:PI_PROFILE = $profilePath
    $env:BUILD_NDK_VERSION = '28.0.13004108'
    # Kotlin incremental compilation and incremental APK packaging are independent.
    $options = @('--offline', '--no-configuration-cache', '--max-workers=4', '--console=plain',
                 $cache, '-Pkotlin.incremental=false', '-I', $init)
    .\gradlew.bat @options :app:packageDebug --rerun :app:assembleDebug :app:testDebugUnitTest --rerun `
        --tests '*Probe*Test' --tests '*VirtualDisplayManagerTest' --tests '*WatchdogStateTest' `
        --tests '*StaleFrameDetectorTest' --tests '*ResolutionPresetsTest'
    if ($LASTEXITCODE) { throw 'Host build or targeted tests failed' }
    Get-FileHash -Algorithm SHA256 -LiteralPath 'app/build/outputs/apk/debug/app-debug.apk'
} finally {
    $env:PI_PROFILE = $previousProfile
    $env:BUILD_NDK_VERSION = $previousNdk
    Pop-Location
}
