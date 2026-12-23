# MaaFwApp 宿主补丁

仅用于环喵客户端探针的 MuMu Android 15 x86_64 调试实验。补丁止于 **v22**。**v24** 是打包大厅 PI 的调试 APK 的 versionCode。两者共享下列宿主源码。v24 曾在第十轮大厅测试中意外进入串流，原因未查明。本文只覆盖离线构建和测试，不安装或启动应用。勿将模拟器结果作为免 Root 真机验收。

## 上游与修改来源

- Android 宿主来自 Aliothmoon 和 [MaaFwApp 贡献者](https://github.com/Aliothmoon/MaaFwApp/graphs/contributors)，基线为 [v0.3.0](https://github.com/Aliothmoon/MaaFwApp/tree/66ba63ed6f7beb5bfaa712737f8a30715388c227)，保留上游 [GNU AGPL v3 许可文本](https://github.com/Aliothmoon/MaaFwApp/blob/v0.3.0/LICENSE)及原有署名。原文件位于上游 [app/src](https://github.com/Aliothmoon/MaaFwApp/tree/v0.3.0/app/src)，各补丁的 `diff --git` 头列出具体路径。
- 补丁由 HuanMeow（环喵）项目维护，2026-12-23 整理，按本仓库 [AGPL-3.0-only](../../LICENSE) 提供。下表描述环喵的下游改动。
- 运行库使用 MaaXYZ 和贡献者的 [MaaFramework v6.0.0](https://github.com/MaaXYZ/MaaFramework/tree/v6.0.0)，见[上游许可](https://github.com/MaaXYZ/MaaFramework/blob/v6.0.0/LICENSE.md)。本补丁链只修改 MaaFwApp。Shizuku 提供 shell 服务，未修改 Shizuku 源码。

## 应用顺序

补丁链中的可信屏交接另见 [MuMu 准备脚本、离线测试与恢复说明](experiments/Prepare-MuMuScreen.md)。构建与单测不需要连接设备或运行准备脚本。

| 顺序 | 补丁 | 作用 |
| --- | --- | --- |
| 1 | [cloud-repin](maafwapp-v0.3.0-cloud-repin.patch) | 跟踪云客户端任务并处理窗口迁屏 |
| 2 | [v10](experiments/mumu-cloud-home-v10.patch) | 指定屏启动云客户端大厅，处理窗口尺寸 |
| 3 | [v15](experiments/mumu-trusted-v15.patch) | 引入受限调试环境的临时 Root 路径，仅作中间差异 |
| 4 | [v19](experiments/mumu-restricted-v19.patch) | 撤销保留 Root 身份的启动分支，改为一次性建屏与 shell 服务交接 |
| 5 | [v20](experiments/mumu-target-v20.patch) | 按包名、屏号和任务号登记目标，限制复用 |
| 6 | [v21](experiments/mumu-input-v21.patch) | 保护任务与预览触控，目标失效时取消手势 |
| 7 | [v22](experiments/mumu-focus-v22.patch) | 严格解析焦点快照，拒绝缺失、冲突和错序字段 |
| 8 | [分辨率预设测试](experiments/resolution-presets-test.patch) | 仅修改上游 ResolutionPresetsTest，分开验证内置档位和环喵配方 |

只构建完整链。v19 依赖 v15 的上下文，完成后 `app/src/main/native/launcher.c` 应与上游完全相同。不要混入 v8、v11、v12 或按文件名排序通配应用。失败时丢弃本次隔离副本，另建干净副本重试，保留原工作区。

## 离线重放

从环喵根目录运行 PowerShell。下例假定 `.build/MaaFwApp` 是已有 v0.3.0 标签的本地 Git 仓库。选择尚不存在的输出目录。命令只在副本中暂存补丁结果，最终用完整 Git 树校验路径、文件模式和内容。

```powershell
git clone --no-hardlinks --branch v0.3.0 .build/MaaFwApp .build/0B23/host
if ($LASTEXITCODE) { throw 'Clone failed' }
$ErrorActionPreference = 'Stop'
$source = (Resolve-Path .build/0B23/host).Path
$base = '66ba63ed6f7beb5bfaa712737f8a30715388c227'
if ((git -C $source rev-parse HEAD) -ne $base -or
    (git -C $source rev-parse 'v0.3.0^{commit}') -ne $base) { throw 'Wrong MaaFwApp revision' }
$dirty = git -C $source status --porcelain
if ($LASTEXITCODE -or $dirty) { throw 'Use a fresh checkout' }
$chain = @(
    'maafwapp-v0.3.0-cloud-repin.patch'
    'experiments/mumu-cloud-home-v10.patch'
    'experiments/mumu-trusted-v15.patch'
    'experiments/mumu-restricted-v19.patch'
    'experiments/mumu-target-v20.patch'
    'experiments/mumu-input-v21.patch'
    'experiments/mumu-focus-v22.patch'
    'experiments/resolution-presets-test.patch'
)
foreach ($name in $chain) {
    $patch = (Resolve-Path "probes/clients/$name").Path
    git -C $source apply --index --check --whitespace=error $patch
    if ($LASTEXITCODE) { throw "Check failed $name" }
    git -C $source apply --index --whitespace=error $patch
    if ($LASTEXITCODE) { throw "Apply failed $name" }
    Write-Output "OK $name"
}
git -C $source diff --cached --check
if ($LASTEXITCODE) { throw 'Invalid diff' }
git -C $source diff --cached --stat
$tree = git -C $source write-tree
if ($LASTEXITCODE -or $tree -ne 'd112b7ee681c4dc19fede4a263ca1ec081ff4668') {
    throw 'Unexpected patched tree'
}
```

预期共改动 16 个文件，新增 846 行，删除 23 行。第八个补丁只涉及 `app/src/test/`，运行时代码仍止于 v22。补丁以 LF 保存，空白上下文行的单个前导空格属于统一差异格式。检查新增代码空白使用上面的 `--whitespace=error` 和宿主副本的 `diff --cached --check`。

## 离线构建与验证

先在仓库根目录运行 `python -B -m unittest discover -s probes/clients/experiments -p test_lobby_probe.py`。v24 按原始字节打包，根目录 `.gitattributes` 将客户端 `lobby.json` 固定为 CRLF，其余 PI JSON 固定为 LF。已有工作区可能保留旧换行，摘要不符时请用干净的 Git 检出复核。更新资源版本时同步复核测试中的三份摘要和控制端绑定的 APK。

需已缓存上游 Gradle Wrapper、构建依赖、Android SDK、NDK 28.0.13004108，以及 MaaFramework v6.0.0 的 Android aarch64 和 x86_64 压缩包。将两份压缩包放入新副本根目录的 `.maa-cache/`。在环喵根目录继续使用上文的 `$source`。使用本机已有的调试签名，勿提交或分发密钥。

```powershell
python -B "$source/scripts/setup_maa_framework.py" --skip-download --tag v6.0.0
if ($LASTEXITCODE -or (Get-Content "$source/.maafwversion" -Raw).Trim() -ne 'v6.0.0') {
    throw 'Check MaaFramework cache'
}
$env:ANDROID_HOME = Join-Path $env:USERPROFILE 'AppData\Local\Android\Sdk'
& ./scripts/Build-HostProbe.ps1 -Source $source
```

[构建脚本](../../scripts/Build-HostProbe.ps1)检查补丁树，选择[客户端配方](profile-mumu.yaml)和[版本脚本](../../scripts/host-v24.gradle)，执行定向测试并输出 SHA-256。默认关闭 Gradle 构建缓存和配置缓存，传入 `-Pkotlin.incremental=false`，再用 `:app:packageDebug --rerun` 强制重新打包。只关闭 Gradle 构建缓存仍可使用本地增量编译结果。

### 两份干净副本对照

保留第一份副本及变量 `$source`。另选空目录，重复克隆、补丁重放和框架准备，将第二份宿主绝对路径记为 `$second`。在同一工具链、签名和资源下执行以下命令。要验证缓存命中，先用 `-UseBuildCache` 在额外副本预热，并确认第二份日志包含 `:app:compileDebugKotlin FROM-CACHE`。

```powershell
& ./scripts/Build-HostProbe.ps1 -Source $second -UseBuildCache
$apk = 'app/build/outputs/apk/debug/app-debug.apk'
python -B scripts/check_host_apk.py "$source/$apk" "$second/$apk"
if ($LASTEXITCODE) { throw 'APK comparison failed' }
python -B -m unittest discover -s tests -p test_host_apk.py
if ($LASTEXITCODE) { throw 'APK regression failed' }
```

[对比工具](../../scripts/check_host_apk.py)面向本地构建产物。退出码 0 要求两份整包摘要相同且内嵌 PI 与工作区逐字节一致。退出码 1 表示整包不同，即使只是 ZIP 顺序或元数据变化也会失败。退出码 2 表示输入或 PI 校验异常。另用 Android Build Tools 的 `apksigner verify --print-certs` 和 `aapt dump badging` 核实每份包的证书、包名和版本。两包相等无法证明来源可信。

### 宿主全量测试

在单独的 PowerShell 会话执行，按实际目录调整第一行。三次测试共用 `app/build/test-results/testDebugUnitTest`，请确保下方两个报告备份目录尚不存在。

```powershell
$source = (Resolve-Path .build/0B23/host).Path
$init = (Resolve-Path scripts/host-v24.gradle).Path
$env:ANDROID_HOME = Join-Path $env:USERPROFILE 'AppData\Local\Android\Sdk'
$env:BUILD_NDK_VERSION = '28.0.13004108'
$env:PI_PROFILE = (Resolve-Path probes/clients/profile-mumu.yaml).Path
Push-Location $source
try {
    Copy-Item app/build/test-results/testDebugUnitTest ../target-tests -Recurse -ErrorAction Stop
    $common = @('--offline','--max-workers=4','--console=plain','-Pkotlin.incremental=false','--no-configuration-cache')
    .\gradlew.bat @common -I $init :app:testDebugUnitTest --rerun
    $mumuExit = $LASTEXITCODE
    Copy-Item app/build/test-results/testDebugUnitTest ../mumu-tests -Recurse -ErrorAction Stop
    $env:PI_PROFILE = $null
    .\gradlew.bat @common :app:testDebugUnitTest --rerun
    $defaultExit = $LASTEXITCODE
    if ($mumuExit -or $defaultExit) { throw "MuMu exit $mumuExit, default exit $defaultExit" }
} finally { Pop-Location }
```

### 分辨率预设回归

上游 [ResolutionPresetsTest](https://github.com/Aliothmoon/MaaFwApp/blob/v0.3.0/app/src/test/java/com/aliothmoon/maafw/runner/ResolutionPresetsTest.kt) 第 19、25 行假定内置档位始终可选。只应用前七个补丁时，MuMu 定向测试可复现 4 项中 2 项失败。第八个补丁保留内置 ID 和解析异常测试，按请求的配方独立断言 BuildConfig 编码、完整可选列表、默认档位、按 ID 选择和失效回退。

| `PI_PROFILE` | 可选档位，首项为默认 | 请求 `1920x1080@280` |
| --- | --- | --- |
| 清空，且无 `local.properties` 的 `pi.profile` 覆盖 | 1280×720@240、1920×1080@280 | 命中第二档 |
| `probes/clients/profile-mumu.yaml` | 1920×1080@480 | 回退到 480 dpi |
| `probes/clients/profile.yaml` 或根目录 `probe.yaml` | 1280×720@240 | 回退到 240 dpi |

测试以 `PI_PROFILE` 文件名选择预期。保留表中的原名，其他文件名走内置档位断言。切换配方时用 `--rerun` 强制运行测试。下面沿用上节的工具链变量、`$source`、`$init` 和 `$common`，从环喵根目录执行，先保存全量测试报告。

```powershell
$previousProfile = $env:PI_PROFILE
$root = (Get-Location).Path
Push-Location $source
try {
    foreach ($name in @('probes/clients/profile-mumu.yaml','probes/clients/profile.yaml','probe.yaml',$null)) {
        $env:PI_PROFILE = if ($name) { (Resolve-Path (Join-Path $root $name)).Path } else { $null }
        $options = @()
        if ($name -eq 'probes/clients/profile-mumu.yaml') { $options = @('-I', $init) }
        .\gradlew.bat @common @options :app:testDebugUnitTest --rerun --tests '*ResolutionPresetsTest'
        if ($LASTEXITCODE) { throw "Preset regression failed for $name" }
    }
} finally {
    $env:PI_PROFILE = $previousProfile
    Pop-Location
}
```

反例只改临时副本。将 MuMu 配方复制到隔离目录，保留文件名 `profile-mumu.yaml`，把 `assets` 指向原 `probes/clients` 绝对路径，将 `dpi` 改为 320。用临时路径设置 `PI_PROFILE`，带 `-I $init` 重跑上述定向命令。检查 JUnit XML 中的预期 480 与实际 320，构建准备失败或未发现测试均不算通过。

### 两个 DEX 的复现与定位

本机使用 JDK 17、Gradle 9.4.1、Kotlin 2.3.21 和相同调试签名。非增量构建在禁用和命中 Gradle 构建缓存时均得到 `9de4c89b389b03be4bea20c99cc858c15858494e515f53615c8b7c6b38ddbb13`。这是本机离线对照值。[控制端](experiments/lobby_batch.py)仍只接受历史 v24 整包摘要，随后还要核对设备内的 PI。新摘要在模拟安装检查中被拒绝。

以下只用于解释历史产物，请在独立的临时宿主副本中执行。沿用 MuMu 配方、NDK 和版本脚本，保留所有中间 APK 到宿主目录外。每次构建都检查退出码。

1. 先执行 `.\gradlew.bat --offline --no-build-cache --max-workers=4 -I $init :app:assembleDebug --info`。此实验保留默认 Kotlin 增量选项，首次编译全部源码。
2. 按字节备份 `app/src/main/java/com/aliothmoon/maafw/ui/` 下的 `home/HomeScreen.kt` 和 `settings/SettingsScreen.kt`。各追加一行注释，再运行相同命令。在 `finally` 中恢复两份原件，确认 `git diff --exit-code` 通过。保持构建目录，再次执行同一命令。日志应显示两个页面的源文件变化。
3. 比较首次与恢复后的编译结果。用 `javap -p -c` 检查 `app/build/intermediates/built_in_kotlinc/debug/compileDebugKotlin/classes/` 中对应的类。两页首个参数都是 `SessionUiState`。全量编译生成 `Composer.changedInstance`，只重编译页面时生成 `Composer.changed` 并读取 `SessionUiState.$stable`。这两条路径对参数稳定性的处理不同。差异在 DEX 转换前已经存在，最终涉及 `classes12.dex` 的 SettingsScreenKt 和 `classes19.dex` 的 HomeScreenKt 及各自的 ComposableSingletons。
4. 恢复源码后的包与历史 v24 的 1183 个条目内容相同，ZIP 顺序不同。保持编译产物，执行 `.\gradlew.bat --offline --no-build-cache --max-workers=4 -I $init :app:packageDebug --rerun --info`。确认 Kotlin 编译为 `UP-TO-DATE`。本机重新打包后与历史 v24 逐字节一致。此对照说明一种可复现的成因，无法追溯历史缓存最初的生成步骤。

## 2026-12-23 离线结果

| 检查 | 通过 | 跳过 | 失败 |
| --- | ---: | ---: | ---: |
| MuMu 构建与定向单测 | 35 | 0 | 0 |
| MuMu 全量单测 | 1281 | 4 | 0 |
| 默认全量单测 | 1280 | 5 | 0 |

两次全量测试均退出 0，四个预设测试都实际执行。单独运行预设测试时，默认、MuMu、普通客户端和根目录输入探针各通过 4 项。临时 320 dpi 反例退出 1，两项断言捕获了错误密度。

本机产物包名为 `com.aliothmoon.maafw.huanmeowclients`，versionCode 为 24。验签通过，`assets/pi.zip` 中的入口和两份 Pipeline 与客户端源码逐字节一致。加入测试补丁前后的非增量构建整包摘要相同。历史设备包 SHA-256 仍为 `62443281f6e03bb3bc5221f27b1e2a3f7e3f8c12605c9708a60778bd5367c485`。未验证设备端行为。
