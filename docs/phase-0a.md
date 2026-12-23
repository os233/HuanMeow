# Phase 0A 技术调研记录

2026-12-23 · [开发方案](development-plan.md) · [Phase 0B 实测](phase-0b.md)

本阶段核对上游源码、资源接口与构建条件，未在设备上执行任务。下文区分当时的选型和后续验证结果。

## 选型结论

先用原版 MaaFwApp 源码和外置打包配方生成环喵调试 APK。独立维护任务资源，无需为更换资源修改宿主源码。轻量 Fork 能改变权限流程和更新机制，但会增加合并上游补丁的成本。后续在 MuMu 复现了任务迁屏和焦点干扰，项目采用[独立补丁链](../probes/clients/PATCHES.md)保留上游基线。

| 组件 | 候选基线 | 核对结果 |
|---|---|---|
| MaaFwApp | [v0.3.0 · 66ba63e](https://github.com/Aliothmoon/MaaFwApp/tree/66ba63ed6f7beb5bfaa712737f8a30715388c227) | [AGPL-3.0](https://github.com/Aliothmoon/MaaFwApp/blob/v0.3.0/LICENSE)，提供 Android 宿主、Shizuku 和虚拟屏 |
| MaaFramework | [v6.0.0 · eef3b7d](https://github.com/MaaXYZ/MaaFramework/tree/eef3b7d052259603924e8079a87985ef9e9efbec) | [LGPL-3.0](https://github.com/MaaXYZ/MaaFramework/blob/v6.0.0/LICENSE.md)，[发布页](https://github.com/MaaXYZ/MaaFramework/releases/tag/v6.0.0)提供 Android aarch64 和 x86_64 产物 |
| PetitMeow | [v0.3.10](https://github.com/huanxin886/PetitMeow/releases/tag/v0.3.10) | [AGPL-3.0](https://github.com/huanxin886/PetitMeow/blob/v0.3.10/LICENSE)，仅参考前台兼容设计，未引入代码 |

选用 v6.0.0 的依据是[安装脚本](https://github.com/Aliothmoon/MaaFwApp/blob/v0.3.0/scripts/setup_maa_framework.py)将它设为最低版本。接入文档的 v5.x.x 示例过时，默认下载最新版本也会导致复测条件变化。后续已完成该组合的离线构建，免 Root 真机仍待验证。

## 源码核对与验收依据

| 检查点 | 结论及对 Phase 0B 的影响 |
|---|---|
| [打包配方](https://github.com/Aliothmoon/MaaFwApp/blob/v0.3.0/pi-profile.sample.yaml) | 用外置 YAML 的 assets 指向 interface.json 所在目录，检查 include 覆盖资源与任务。未配置配方也可能构建成功，必须检查包内资源和任务列表 |
| [构建校验](https://github.com/Aliothmoon/MaaFwApp/blob/v0.3.0/build-logic/convention/src/main/kotlin/com/aliothmoon/maafw/gradle/PiAssetsValidator.kt)与[运行时加载](https://github.com/Aliothmoon/MaaFwApp/blob/v0.3.0/app/src/main/java/com/aliothmoon/maafw/project/ProjectLoader.kt) | 使用 PI V2，声明 Adb 类型控制器。设备端由原生控制器执行，开发电脑断开后仍需独立验证 |
| [资源接入约定](https://github.com/Aliothmoon/MaaFwApp/blob/v0.3.0/INTEGRATION.md) | 需要启动目标应用的入口使用 `StartApp`。对已打开的大厅单独执行识别任务。先核实实际安装的包名。调试时记录可见的资源版本标记，同版本覆盖安装可能沿用旧解包 |
| [虚拟屏管理](https://github.com/Aliothmoon/MaaFwApp/blob/v0.3.0/app/src/main/java/com/aliothmoon/maafw/remote/internal/VirtualDisplayManager.kt) | 已找到显示器 ID 跟踪和释放逻辑。仍需验证目标应用匹配、失效时取消输入、主屏隔离和异常退出后的资源释放 |

## 构建前提与复核方法

- [宿主编译配置](https://github.com/Aliothmoon/MaaFwApp/blob/v0.3.0/build-logic/convention/src/main/kotlin/com/aliothmoon/maafw/gradle/AndroidCommon.kt)指定 compileSdk 37、targetSdk 36、minSdk 28。[应用构建脚本](https://github.com/Aliothmoon/MaaFwApp/blob/v0.3.0/app/build.gradle.kts)指定 CMake 3.22.1。首测仍以 Android 11+ 真机为目标。
- 选用 JDK 17，单独准备 Android SDK、NDK、Gradle 缓存和对应 ABI 的 MaaFramework 库。具体版本、外置配方和命令见[离线构建与验证](../probes/clients/PATCHES.md#离线构建与验证)。
- 通过 [Shizuku](https://github.com/RikkaApps/Shizuku) 提供设备端服务。分别核对服务身份、授权、任务窗口归属和停止后的资源释放。仅凭开发电脑上的 ADB 命令成功无法判断设备能否独立运行。

## 交给 Phase 0B 的验证问题

| 问题 | 后续进展 |
| --- | --- |
| 打包的任务能否加载 | 已核对调试包内资源和实际任务入口。同版本覆盖安装可能沿用旧资源 |
| 虚拟屏触控是否影响主屏 | 在 MuMu 上复现焦点干扰，受控的可信屏环境有成功样本。任意应用隔离待验 |
| 任务结束是否释放资源 | 已观察到任务完成后目标进程或虚拟屏仍在，需要分别复核 |
| 能否在免 Root 真机脱离电脑运行 | 尚无验收记录。目标和测量方法见[开发方案第 12 节](development-plan.md#12-测试矩阵与验收) |

进入设备测试前需核对账号、客户端渠道、测试范围和停止条件。测试应用上的结果只说明宿主行为。
