# MuMu 可信虚拟屏准备与恢复

[准备脚本](Prepare-MuMuScreen.ps1)只为独占的 MuMu 1 实验实例创建一块待接管的虚拟屏。它不安装 APK、不登录、不启动任务或游戏，也不提供真机免 Root 支持。**v24 曾意外进入串流，[免费大厅实测仍暂停](../../../docs/phase-0b.md#第二十二轮事故复盘)。** 本次修订仅通过模拟 ADB 回归。

## 只做离线检查

在仓库根目录执行。测试使用 PowerShell 函数模拟命令、进程表、窗口和日志，不需要 SDK、APK、模拟器或管理员权限。

```powershell
powershell.exe -NoProfile -NonInteractive -File tests/Test-PrepareMuMuScreen.ps1
if ($LASTEXITCODE) { throw 'Offline checks failed' }
```

该测试覆盖默认预检、各受支持版本、创建失败、连接丢失、身份变化、恢复失败和无效交接。它不会验证真实设备的命令输出、进程启动时间或权限。

## 设备操作前提

以下步骤会访问设备。仅在明确授权临时提权、重启 Shizuku 和独占实例后使用。先核对 [设备验证与恢复流程](../../../.agents/workflows/device-check.md)。不要在其他设备、共享会话或有计时任务的环境运行。

1. 用 MuMu 管理器核对实例编号和 ADB 映射，确认脚本固定地址 `127.0.0.1:16416` 仍指向目标。端口可被重新分配。脚本不会启动模拟器或改选其他在线设备。
2. 准备 Android 15、x86_64、用户 0、shell 身份的 ADB 与 Shizuku。记录原始授权、进程、焦点、显示器、系统设置和恢复方法。备份原包、任务配置和 PI 后再进行任何独立的安装实验。重启 adbd 会影响同一实例的其他服务，不能保证恢复它们的任务状态。
3. 仅使用自己审计过的[完整补丁链](../PATCHES.md)生成的调试包。先核对签名、包名、版本及来源。脚本只比对本地与已安装包的 SHA-256，一致性无法证明来源可信。不要给 `-Adb` 传入不可信命令或包装脚本。
4. 退出原生与云客户端，确认没有残留探针虚拟屏。打开宿主任务页，确认实际任务和没有弹窗。脚本核验主 Activity 及全局焦点，无法识别宿主内部标签页和所有不抢焦的遮挡。

## 预检与建屏

示例使用本地已核验的 v22 调试包。将路径替换为本轮实际文件。参数 `-ProbeVersion` 对应安装包的 versionCode，可选 19、20、21、22、24，排除 v23。保留历史默认 v19，省略 `-Apk` 时只有 v19 会查找本地历史包。建议始终显式传入版本和路径。

```powershell
$prepareScript = '.\probes\clients\experiments\Prepare-MuMuScreen.ps1'
$options = @{
    Adb = Join-Path $env:LOCALAPPDATA 'Android\Sdk\platform-tools\adb.exe'
    Apk = (Resolve-Path '.\verified-v22.apk' -ErrorAction Stop).Path
    ProbeVersion = 22
}
& $prepareScript @options
```

默认只预检。预期输出 `Preflight OK`。若失败，先核对设备归属、启动标识可读性、宿主授权、Shizuku 启动文件、探针服务及窗口。不要去掉校验来继续。

满足上述前提且确需建屏时，再单独执行一次带 `-Prepare` 的命令。

```powershell
& $prepareScript @options -Prepare
```

脚本重新预检后临时请求 adbd Root，重连并核对启动标识、系统进程、包摘要和焦点，再调用一次 `TrustedScreen`。无论创建是否成功，都进入恢复流程。确认 ADB 回到 UID 2000 后，仅在 Shizuku 缺失时调用一次启动程序，轮询核对原先的 shell 服务。服务 PID 可变。

成功需同时确认唯一虚拟屏、宿主焦点、新探针服务和该服务最新的有效交接日志。输出中的剩余秒数从提权前保守估算。宿主待接管的令牌约 90 秒过期，脚本不会续期。交接成功不代表触控安全，也不代表获得了运行任务的授权。

## 失败与收尾

- 创建命令超时或回执异常时，设备可能已完成创建。禁止直接重试。先检查进程、屏幕和令牌是否释放。没有后续任务时，等待待接管令牌过期并复核虚拟屏消失。
- 出现 `RESTORE UNVERIFIED`、终端被强制关闭或设备断线时，停止后续动作。不能假定已降权。先从管理器重新确认原实例及端口归属。脚本在同一次 Android 启动内允许撤销临时 Root，系统服务重启后停止自动恢复 Shizuku。启动标识改变时拒绝向新目标发出恢复命令。
- 在确认仍是本轮目标、原先 ADB 为 shell 且当前 `adb -s <已核实地址> shell id -u` 返回 0 时，才使用同一目标的 `adb -s <已核实地址> unroot`。重连后复查 UID 2000，再通过 Shizuku 管理器恢复原有 ADB 模式。不得以 Root 启动 Shizuku。
- 对照基线核对 `ps -A -o USER,PID,NAME`、授权、虚拟屏、全局焦点和设置。单独确认其他服务已恢复，按本轮备份归还临时更换的包和配置。无法核实时保留未恢复状态记录，停止实验。
