---
description: 修改环喵探针、PI V2、Pipeline、MuMu 路由或宿主补丁时，复现问题并执行离线回归。
---

# 探针开发与离线回归

从[仓库根目录](../../AGENTS.md)开始。默认只做本地检查，此流程不连接设备。

## 1. 选定要改的资源包

下表为本地开发路径。只检出协作文档和校验脚本时，先确认所选目录下存在 `interface.json` 和对应的 Pipeline，再运行检查。

| 用途 | 资源根目录 | 配方 | 相对根目录的节点文件 |
| --- | --- | --- | --- |
| 输入测试应用 | `.` | `probe.yaml` | `resource/pipeline/probe.json` |
| 原生或云客户端 | `probes/clients` | `profile.yaml` 或 `profile-mumu.yaml` | `resource/pipeline/launch.json` |

核对配方的 `assets`、`include`、显示规格和目标包名。记录失败入口、预期页面、实际现象及最小复现。若目标是识别误判，先固定一个应命中和一个应拒绝的样本，注明客户端、画面方向和有效区域。

## 2. 以最小改动修复

- 从 `task[].entry` 跟到对应资源包内的节点。检查页面条件、`next`、超时和循环上限。页面跳转需有独立于点击目标的完成特征。方向或可视区域变化后重新标定。
- 改 `probes/clients/experiments/mumu_route.py` 时，在同目录的 `test_mumu_route.py` 中模拟 ADB。覆盖目标消失、屏号改变、其他应用遮挡等反例，断言拒绝后没有发出触控命令。
- 改宿主时核实上游标签、已应用补丁和工作树。先在独立副本按本轮记录的顺序逐个检查和应用增量补丁，禁止在已打补丁的宿主上重复应用。历史实验分支不能按文件名全部叠加。

## 3. 运行与改动相关的检查

[校验脚本](../../scripts/check_probes.py)仅用 Python 标准库。默认分别检查两套资源，不能跨包引用。若本轮只检查一套，在命令末尾加 `.` 或 `probes/clients`，交付时写明另一套未测。

```powershell
python -B scripts/check_probes.py
if ($LASTEXITCODE) { throw 'Probe check failed' }
```

- 成功时每个资源包输出任务数和节点数。以整个命令退出码为准，首包成功后第二包仍可能失败。
- 检查 PI 版本、重复 JSON 键、跨文件重名节点、任务入口、字符串 `next` 和 `And.param.all_of` 中的节点引用，支持嵌套的 `And`。仅覆盖当前探针用法，其他识别类型的参数、YAML 配方与运行时语义需另验。
- 修改校验逻辑后，在临时副本将 `FocusNormal` 的 `all_of` 引用改为不存在的节点。用 `python -B -O scripts/check_probes.py <副本目录>` 验证退出码为 1，错误应指明源文件、引用位置和目标名称。原始资源应继续通过。

路由改动另跑模拟 ADB 测试。确认测试已发现并执行，核对失败用例及退出码。

```powershell
python -B -m unittest discover -s probes/clients/experiments -p test_mumu_route.py -v
if ($LASTEXITCODE) { throw 'Route tests failed' }
```

## 4. 决定是否需要构建

引用检查无法验证识别效果、宿主加载或打包结果。按本地 `docs/phase-0b.md` 的「复现构建」章节核对工具链，按目标选择 `PI_PROFILE`。MaaFwApp v0.3.0 下资源变化需重建 APK，核对包名、签名、SHA-256 和 `assets/pi.zip` 内实际资源。缺少构建环境时记录阻塞项。

分别记录默认配方和 MuMu 配方的 `PI_PROFILE`、Gradle 初始化脚本、测试过滤器与结果。配方覆盖分辨率档位时，用相同源码复跑默认配置作对照。定向测试通过不能覆盖全量测试的失败。

报告改前和改后结果、样本命中情况及未测范围。需要操作设备时转到[设备验证](device-check.md)，否则按[交接流程](handoff.md)收尾。
