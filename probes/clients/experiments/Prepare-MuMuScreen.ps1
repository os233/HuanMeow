# Dedicated MuMu 1 only. Never installs an APK or starts a game.
[CmdletBinding()]
param(
    [string]$Adb = "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe",
    [string]$Apk,
    [ValidateSet(19,20,21,22,24)][int]$ProbeVersion = 19,
    [switch]$Prepare
)
$ErrorActionPreference = 'Stop'
if (!$Apk) {
    if ($ProbeVersion -ne 19) { throw 'Supply the verified probe APK with -Apk' }
    $Apk = Join-Path $PSScriptRoot '..\..\..\.build\0B17\v19.apk'
}
$serial = '127.0.0.1:16416'
$package = 'com.aliothmoon.maafw.huanmeowclients'
$service = $package + ':shizuku_service'
$manager = 'moe.shizuku.privileged.api'
$expected = (Get-FileHash -LiteralPath $Apk -Algorithm SHA256).Hash
$command = Get-Command -Name $Adb -CommandType Application,Function -ErrorAction Stop

function Invoke-ProbeCommand {
    # Function adapters are used by the offline harness.
    if ($command.CommandType -eq 'Function') {
        $output = & $command @args
        if ($LASTEXITCODE -ne 0) { throw "ADB failed ($LASTEXITCODE)" }
        return ($output -join "`n").Trim()
    }
    # Only fixed arguments and validated package paths reach this boundary.
    $process = New-Object System.Diagnostics.Process
    $process.StartInfo.FileName = $command.Source
    $process.StartInfo.Arguments = '"' + ($args -join '" "') + '"'
    $process.StartInfo.UseShellExecute = $false
    $process.StartInfo.CreateNoWindow = $true
    $process.StartInfo.RedirectStandardOutput = $true
    $process.StartInfo.RedirectStandardError = $true
    try {
        [void]$process.Start()
        $stdout = $process.StandardOutput.ReadToEndAsync()
        $stderr = $process.StandardError.ReadToEndAsync()
        if (!$process.WaitForExit(10000)) {
            $process.Kill()
            throw 'ADB timed out'
        }
        if ($process.ExitCode -ne 0) { throw "ADB failed ($($process.ExitCode))" }
        return $stdout.Result.Trim()
    } finally {
        $process.Dispose()
    }
}

function Invoke-ProbeAdb {
    Invoke-ProbeCommand -s $serial @args
}

function Assert-ProbeOnline {
    $devices = Invoke-ProbeCommand devices -l
    $rows = @($devices -split '\r?\n' | Where-Object { ($_ -split '\s+')[0] -ceq $serial })
    if ($rows.Count -ne 1 -or ($rows[0] -split '\s+')[1] -cne 'device') {
        throw 'Expected one matching online MuMu 1'
    }
}

function Get-ProbeBoot {
    $boot = Invoke-ProbeAdb shell 'cat /proc/sys/kernel/random/boot_id'
    if ($boot -notmatch '^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$') {
        throw 'Cannot identify Android boot'
    }
    return $boot
}

function Assert-ProbeBoot {
    Assert-ProbeOnline
    if ((Get-ProbeBoot) -cne $bootId) { throw 'Device boot changed' }
}

function Assert-ProbeSystem {
    if ((Invoke-ProbeAdb shell 'pidof system_server') -cne $systemId) { throw 'system_server changed' }
}

function Connect-ProbeAdb {
    Start-Sleep -Milliseconds 750
    $reply = Invoke-ProbeCommand connect $serial
    if ($reply -notmatch ('^(already )?connected to ' + [regex]::Escape($serial) + '$')) {
        throw 'Cannot reconnect to MuMu 1'
    }
    Assert-ProbeBoot
}

function Get-ProbePackagePath([string]$Name) {
    $path = (Invoke-ProbeAdb shell "pm path $Name") -creplace '^package:', ''
    if ($path -cnotmatch ('^/data/app/[A-Za-z0-9_~=+-]+/' + [regex]::Escape($Name) + '-[A-Za-z0-9_~=+-]+/base\.apk$')) {
        throw "Unexpected APK path for $Name"
    }
    return $path
}

function Assert-ProbePackage {
    if ((Get-ProbePackagePath $package) -cne $installed -or
        (Invoke-ProbeAdb shell "sha256sum $installed").Split(' ')[0] -ne $expected) {
        throw 'Installed probe differs from the trusted local APK'
    }
}

function Get-ProbeServices {
    $rows = (Invoke-ProbeAdb shell 'ps -A -o USER,PID,NAME') -split '\r?\n'
    if ($rows[0] -notmatch '^\s*USER\s+PID\s+NAME\s*$') { throw 'Invalid process list' }
    $services = @{}
    $seenSystem = $false
    foreach ($line in $rows | Select-Object -Skip 1) {
        if (!$line.Trim()) { continue }
        if ($line -notmatch '^\s*(\S+)\s+([1-9]\d*)\s+(.+?)\s*$') { throw 'Malformed process row' }
        $user, $number, $name = $Matches[1], $Matches[2], $Matches[3]
        if ($name -eq 'system_server') { $seenSystem = $number -eq $systemId }
        if ($name -match '^(?:com\.pwrd\.cloud\.yh\.laohu|com\.hottagames\.yh\.laohu)(?:$|:)') {
            $services['game'] = $number
        }
        if ($name -eq 'shizuku_server' -or $name.EndsWith(':shizuku_service')) {
            if ($user -cne 'shell' -or $services.ContainsKey($name)) { throw "Unsafe service identity $name" }
            $services[$name] = $number
        }
    }
    if (!$seenSystem) { throw 'Missing original system_server' }
    return $services
}

function Assert-ProbeWindow([int]$Screen = 0) {
    $display = Invoke-ProbeAdb shell 'dumpsys display'
    $screens = @{}
    foreach ($row in [regex]::Matches($display, 'mBaseDisplayInfo=DisplayInfo\{"([^"]+)", displayId (\d+),')) {
        $screens.Add($row.Groups[2].Value, $row.Groups[1].Value)
    }
    $virtual = @($screens.Keys | Where-Object { $screens[$_] -eq 'MaaFwVirtualDisplay' })
    if ($Screen -eq 0) {
        if ($display -match 'MaaFwVirtualDisplay') { throw 'Existing virtual screen' }
    } elseif ($virtual.Count -ne 1 -or $virtual[0] -ne "$Screen") {
        throw 'Unexpected trusted display'
    }
    $dump = Invoke-ProbeAdb shell 'dumpsys input'
    $headers = [regex]::Matches($dump, '(?m)^[ \t]*(FocusedDisplayId|FocusedApplications|FocusedWindows|FocusRequests):[^\n]*')
    if ($headers.Count -ne 4 -or $headers[0].Value.Trim() -cnotmatch '^FocusedDisplayId: ([1-9]\d*)$' -or
        $headers[1].Value.Trim() -cne 'FocusedApplications:' -or
        $headers[2].Value.Trim() -cne 'FocusedWindows:' -or $headers[3].Value.Trim() -cne 'FocusRequests:') {
        throw 'Invalid focus sections'
    }
    $top = $Matches[1]
    $start = $headers[2].Index + $headers[2].Length
    $windows = @{}
    foreach ($line in $dump.Substring($start, $headers[3].Index - $start) -split '\r?\n') {
        if (!$line.Trim()) { continue }
        if ($line.Trim() -cnotmatch "^displayId=(0|[1-9]\d*), name='[0-9a-fA-F]+ ([^']+)'$" -or
            $windows.ContainsKey($Matches[1])) { throw 'Invalid or duplicate focused window' }
        $windows[$Matches[1]] = $Matches[2]
    }
    if ($screens[$top] -cnotmatch '^mumuscreen\d+$' -or
        $windows[$top] -cne "$package/com.aliothmoon.maafw.MainActivity") { throw 'Expected focused MuMu probe' }
    return $top
}

function Restore-ProbeShell {
    # root/unroot can disconnect before the local client receives a reply.
    for ($attempt = 1; $attempt -le 3; $attempt++) {
        try {
            if ($attempt -gt 1) { Connect-ProbeAdb } else { Assert-ProbeBoot }
            $uid = Invoke-ProbeAdb shell 'id -u'
            if ($uid -eq '0') {
                Invoke-ProbeAdb unroot | Out-Null
                Connect-ProbeAdb
                $uid = Invoke-ProbeAdb shell 'id -u'
            }
            if ($uid -ne '2000') { throw 'ADB is not shell' }
            return
        } catch {
            if ($attempt -eq 3) { throw }
        }
    }
}

function Restore-ProbeServices {
    $current = Get-ProbeServices
    $starterError = $null
    if (!$current['shizuku_server']) {
        if ((Get-ProbePackagePath $manager) -cne $managerPath -or (Invoke-ProbeAdb shell 'id -u') -ne '2000') {
            throw 'Refusing to start Shizuku with changed package or UID'
        }
        try { Invoke-ProbeAdb shell $starter | Out-Null } catch { $starterError = $_ }
    }
    for ($i = 0; $i -lt 12; $i++) {
        $current = Get-ProbeServices
        $missing = @($baseline.Keys | Where-Object { !$current.ContainsKey($_) })
        if (!$missing) {
            Assert-ProbeBoot
            Assert-ProbeSystem
            if ((Invoke-ProbeAdb shell 'id -u') -ne '2000') { throw 'Lost shell ADB' }
            if ($starterError) { Write-Warning "Starter reported an error, services verified: $starterError" }
            return
        }
        Start-Sleep -Milliseconds 500
    }
    throw "Missing shell services: $($missing -join ', ') $starterError"
}

Assert-ProbeOnline
if ((Invoke-ProbeAdb shell 'id -u') -ne '2000') { throw 'Expected shell ADB' }
$bootId = Get-ProbeBoot
$systemId = Invoke-ProbeAdb shell 'pidof system_server'
if ($systemId -notmatch '^[1-9]\d*$') { throw 'Cannot identify system_server' }
if ((Invoke-ProbeAdb shell 'getprop ro.build.version.sdk') -ne '35' -or
    (Invoke-ProbeAdb shell 'getprop ro.product.cpu.abi') -cne 'x86_64' -or
    (Invoke-ProbeAdb shell 'am get-current-user') -ne '0') { throw 'Expected Android 15 x86_64 user 0' }
$installed = Get-ProbePackagePath $package
Assert-ProbePackage
$info = Invoke-ProbeAdb shell "dumpsys package $package"
if ($info -notmatch "\bversionCode=$ProbeVersion\b" -or
    $info -notmatch 'moe\.shizuku\.manager\.permission\.API_V23: granted=true\b') {
    throw 'Check probe version and Shizuku grant'
}
$managerPath = Get-ProbePackagePath $manager
$starter = $managerPath.Replace('/base.apk','/lib/x86_64/libshizuku.so')
Invoke-ProbeAdb shell "test -x $starter" | Out-Null
$hostScreen = Assert-ProbeWindow
$baseline = Get-ProbeServices
if ($baseline['game'] -or !$baseline['shizuku_server'] -or !$baseline[$service]) {
    throw 'Close game clients and verify shell Shizuku and probe services'
}
if (!$Prepare) { Write-Output 'Preflight OK. No changes made.'; return }

Assert-ProbeBoot
Assert-ProbeSystem
$timer = [System.Diagnostics.Stopwatch]::StartNew()
$failure = $null
$screen = $null
try {
    Invoke-ProbeAdb root | Out-Null
    Connect-ProbeAdb
    Assert-ProbeSystem
    if ((Invoke-ProbeAdb shell 'id -u') -ne '0') { throw 'MuMu ADB root unavailable' }
    $during = Get-ProbeServices
    if ($during['game'] -or $during['shizuku_server'] -or $during[$service]) {
        throw 'Game or surviving services during temporary root'
    }
    Assert-ProbePackage
    if ((Assert-ProbeWindow) -ne $hostScreen) { throw 'Host screen changed' }
    $created = Invoke-ProbeAdb shell "CLASSPATH=$installed app_process /system/bin com.aliothmoon.maafw.root.TrustedScreen"
    if ($created -cnotmatch '^TrustedScreen created id=([1-9]\d*) uid=0$') { throw 'Invalid creation receipt' }
    $screen = [int]$Matches[1]
} catch {
    $failure = $_
} finally {
    try {
        Restore-ProbeShell
        Assert-ProbeSystem
        Restore-ProbeServices
    } catch {
        throw "RESTORE UNVERIFIED. Check ADB and Shizuku before continuing. Recovery: $_ Preparation: $failure"
    }
}
if ($failure) { throw $failure }

$restored = Get-ProbeServices
if ($restored['game'] -or !$restored[$service] -or !$restored['shizuku_server'] -or
    $restored[$service] -eq $baseline[$service]) { throw 'Unexpected post-restore session' }
$serviceId = $restored[$service]
if ((Assert-ProbeWindow $screen) -ne $hostScreen) { throw 'Host screen changed after handoff' }
$log = Invoke-ProbeAdb shell "logcat -d -v threadtime -t 1500 --pid=$serviceId -s MaaFw:I"
$receipts = @($log -split '\r?\n' | Where-Object {
    $_ -cmatch "^\S+\s+\S+\s+$serviceId\s+\d+\s+I\s+MaaFw\s*:\s+TrustedScreen "
})
if (!$receipts -or $receipts[-1] -cnotmatch "TrustedScreen handoff id=$screen token=true\s*$") {
    throw 'Missing trusted screen handoff. Do not start a task.'
}
$remaining = 90 - [math]::Ceiling($timer.Elapsed.TotalSeconds)
if ($remaining -le 0) { throw 'Handoff verification too slow. Do not start a task.' }
Write-Output "Display $screen handed to shell service $serviceId. Conservative lease window: $remaining seconds."
