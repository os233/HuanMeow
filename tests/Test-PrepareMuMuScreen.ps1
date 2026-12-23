# All commands go through a function adapter. Never resolves or starts adb.exe.
$ErrorActionPreference = 'Stop'
$prepareScript = Join-Path $PSScriptRoot '../probes/clients/experiments/Prepare-MuMuScreen.ps1'
$fixture = $PSCommandPath
$digest = (Get-FileHash -LiteralPath $fixture -Algorithm SHA256).Hash
$app = 'com.aliothmoon.maafw.huanmeowclients'
$address = '127.0.0.1:16416'
function Start-Sleep { param([int]$Milliseconds) }

function Invoke-FakeBridge {
    $global:LASTEXITCODE = 0
    $q = $args -join ' '
    $sim.calls.Add($q)
    if ($q -eq 'devices -l') {
        $row = "$address device product:fake"
        if ($fault -eq 'offline' -or ($sim.root -and $fault -eq 'disconnect')) { return "$address offline" }
        if ($fault -eq 'duplicate') { return $row, $row }
        return 'List of devices attached', 'other device', $row
    }
    if ($q -eq "connect $address") {
        if ($fault -eq 'disconnect' -or ($fault -eq 'retry' -and $sim.unroot -eq 0 -and !$sim.retried)) {
            $sim.retried = $true
            return 'failed to connect'
        }
        return "connected to $address"
    }
    if (!$q.StartsWith("-s $address ")) { throw "Wrong destination $q" }
    $q = $q.Substring(("-s $address ").Length)
    switch -Wildcard ($q) {
        'shell id -u' { return $sim.uid }
        'shell cat /proc/sys/kernel/random/boot_id' {
            if ($sim.root -and $fault -eq 'replacement') { return 'aaaaaaaa-1111-2222-3333-444444444444' }
            return 'bbbbbbbb-1111-2222-3333-444444444444'
        }
        'shell pidof system_server' {
            if ($fault -eq 'restart' -and $sim.root) {return '102'}
            return '101'
        }
        'shell getprop ro.build.version.sdk' { return '35' }
        'shell getprop ro.product.cpu.abi' { if ($fault -eq 'abi') {return 'arm64-v8a'}; return 'x86_64' }
        'shell am get-current-user' { return '0' }
        'shell pm path *' {
            $name = $q.Split(' ')[-1]
            return "package:/data/app/~~base==/$name-abc==/base.apk"
        }
        'shell sha256sum *' {
            if ($fault -eq 'hash' -or ($sim.root -and $fault -eq 'swap')) { return 'bad  file' }
            return "$digest  file"
        }
        'shell dumpsys package *' {
            if ($fault -eq 'permission') { return "versionCode=$version" }
            if ($fault -eq 'version') { return 'versionCode=23', 'moe.shizuku.manager.permission.API_V23: granted=true' }
            return "versionCode=$version minSdk=28", 'moe.shizuku.manager.permission.API_V23: granted=true'
        }
        'shell test -x *' { if ($fault -eq 'starter') {$global:LASTEXITCODE=1}; return }
        'shell dumpsys display' {
            'mBaseDisplayInfo=DisplayInfo{"mumuscreen021", displayId 12, displayGroupId 0,'
            if ($fault -eq 'existing' -or ($sim.created -and $fault -ne 'lost')) {
                'mBaseDisplayInfo=DisplayInfo{"MaaFwVirtualDisplay", displayId 26, displayGroupId 1,'
            }
            return
        }
        'shell dumpsys input' {
            $window = "displayId=12, name='aaa $app/com.aliothmoon.maafw.MainActivity'"
            'FocusedDisplayId: 12'
            'FocusedApplications:'
            'FocusedWindows:'
            if ($fault -eq 'history' -or ($sim.root -and $fault -eq 'focusChange')) {
                "displayId=12, name='bbb launcher/.Home'"
            } else { $window }
            if ($fault -eq 'conflict') { "displayId=12, name='ccc another/.Window'" }
            if ($fault -ne 'truncated') { 'FocusRequests:'; $window }
            return
        }
        'shell ps -A -o USER,PID,NAME' {
            'USER PID NAME'
            'system 101 system_server'
            if ($fault -eq 'busy') { 'u0_a1 203 com.pwrd.cloud.yh.laohu:player' }
            if ($sim.server -and $fault -ne 'noServer') {
                if ($fault -eq 'badUid' -or ($sim.started -and $fault -eq 'wrongRestore')) {
                    'root 303 shizuku_server'
                } else { 'shell 303 shizuku_server' }
                if (!$sim.started -or $fault -ne 'missingPeer') { 'shell 404 peer:shizuku_service' }
                if ($sim.root -and $fault -ne 'staleService') { "shell 505 $app" + ':shizuku_service' }
                else { "shell 405 $app" + ':shizuku_service' }
            }
            return
        }
        'root' {
            $sim.root++
            if ($fault -eq 'denied') { return 'adbd cannot run as root' }
            $sim.server = $fault -eq 'survive'
            $sim.uid = '0'
            if ($fault -eq 'rootReply') { $global:LASTEXITCODE = 1 }
            return
        }
        'unroot' {
            $sim.unroot++
            if ($fault -eq 'stuck') { return }
            if ($fault -eq 'retryUnroot' -and $sim.unroot -eq 1) { $global:LASTEXITCODE = 1; return }
            $sim.uid = '2000'
            return
        }
        'shell CLASSPATH=*' {
            if ($sim.uid -ne '0') { throw 'Wrong creator identity' }
            $sim.attempts++
            if ($fault -eq 'creation') { $global:LASTEXITCODE = 2; return }
            $sim.created = $true
            if ($fault -eq 'invalidId') { return 'TrustedScreen created id=0 uid=0' }
            return 'TrustedScreen created id=26 uid=0'
        }
        'shell */libshizuku.so' {
            if ($sim.uid -ne '2000') { throw 'Unsafe starter identity' }
            $sim.started++
            if ($fault -eq 'missingServer') { $global:LASTEXITCODE = 1; return }
            $sim.server = $true
            return
        }
        'shell logcat *' {
            if ($fault -eq 'expired') {
                return '01-01 00:00:00.000 505 505 I MaaFw : TrustedScreen handoff id=26 token=true',
                       '01-01 00:01:30.015 505 505 I MaaFw : TrustedScreen released uid=2000'
            }
            if ($fault -eq 'noToken') {return '505 505 I MaaFw : TrustedScreen handoff id=26 token=false'}
            if ($fault -eq 'staleLog') {return '01-01 00:00:00.000 405 405 I MaaFw : TrustedScreen handoff id=26 token=true'}
            return '01-01 00:00:00.000 505 505 I MaaFw : TrustedScreen handoff id=26 token=true'
        }
        default { throw "Unexpected argument $q" }
    }
}

function Test-ProbeScenario([string]$fault, [string]$reason, [int]$version = 24) {
    $sim = @{uid='2000'; server=$true; calls=(New-Object 'System.Collections.Generic.List[string]')
             root=0; unroot=0; attempts=0; started=0; created=$false; retried=$false}
    $errorText = ''
    try {
        $output = & $prepareScript -Adb Invoke-FakeBridge -Apk $fixture -ProbeVersion $version -Prepare:($fault -ne 'read')
    } catch { $errorText = $_.Exception.Message }
    if (($reason -and $errorText -notlike "*$reason*") -or (!$reason -and $errorText)) {
        throw "$fault expected [$reason] got [$errorText]"
    }
    if (!$reason -and "$output" -notmatch 'Preflight OK|Display 26 handed') { throw "No confirmation $fault" }
    if ($sim.root -gt 1 -or $sim.attempts -gt 1 -or $sim.started -gt 1) { throw "Repeated mutation $fault" }
    if ($fault -in @('read','offline','duplicate','abi','hash','permission','starter','busy','existing','version','noServer',
                    'badUid','conflict','truncated','history')) {
        if ($sim.root -or $sim.attempts -or $sim.started -or $sim.unroot) { throw "Unsafe preflight $fault" }
    } elseif ($fault -eq 'restart') {
        if ($sim.uid -ne '2000' -or $sim.unroot -ne 1 -or $sim.started -or $sim.attempts) {
            throw 'Expected only unroot after system_server restart'
        }
    } elseif ($fault -eq 'denied') {
        if ($sim.unroot -or $sim.started -or $sim.attempts) { throw 'Unexpected mutation after denied root' }
    } elseif ($fault -in @('disconnect','replacement','stuck')) {
        if ($sim.started -or ($fault -ne 'stuck' -and $sim.unroot)) {throw "Unsafe recovery $fault"}
    } elseif ($fault -notin @('wrongRestore','missingPeer','missingServer')) {
        if ($sim.uid -ne '2000' -or !$sim.server) { throw "Not restored $fault" }
    }
    if ($fault -in @('rootReply','retry','focusChange','survive','swap','disconnect','replacement') -and $sim.attempts) {
        throw "Unexpected creation $fault"
    }
    if ($fault -eq 'ok' -and ($sim.root -ne 1 -or $sim.unroot -ne 1 -or
            $sim.attempts -ne 1 -or $sim.started -ne 1)) { throw 'Incomplete prepare sequence' }
    Write-Output "PASS $fault v$version"
}

Test-ProbeScenario read ''
foreach ($v in 19,20,21,22,24) { Test-ProbeScenario ok '' $v }
$cases = @{
    offline='online'; duplicate='online'; abi='Android 15'; hash='trusted local'; permission='grant'
    starter='ADB failed'; busy='Close game'; existing='Existing virtual'; badUid='Unsafe service'
    conflict='duplicate focused'; truncated='focus sections'; history='focused MuMu'
    rootReply='ADB failed'; retry='Cannot reconnect'; survive='surviving'; swap='trusted local'
    focusChange='focused MuMu'; creation='ADB failed (2)'; invalidId='Invalid creation'; retryUnroot=''
    wrongRestore='RESTORE UNVERIFIED'; missingPeer='RESTORE UNVERIFIED'; missingServer='RESTORE UNVERIFIED'
    replacement='RESTORE UNVERIFIED'; disconnect='RESTORE UNVERIFIED'; stuck='RESTORE UNVERIFIED'
    noToken='Missing trusted'; expired='Missing trusted'; lost='Unexpected trusted'
    staleLog='Missing trusted'; staleService='post-restore'; restart='RESTORE UNVERIFIED'
    version='version'; noServer='Close game'; denied='root unavailable'
}
foreach ($case in $cases.Keys) { Test-ProbeScenario $case $cases[$case] }
