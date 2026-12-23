---
description: 修改环喵探针、PI V2、Pipeline、MuMu 路由或宿主补丁时，复现问题并执行离线回归。
---

# 探针开发与离线回归

从[仓库根目录](../../AGENTS.md)开始。默认只做本地检查，此流程不连接设备。

## 1. 选定要改的资源包

| 用途 | 配方 | 入口与节点 |
| --- | --- | --- |
| 输入测试应用 | [probe.yaml](../../probe.yaml) | [任务](../../interface.json) · [Pipeline](../../resource/pipeline/probe.json) |
| 原生或云客户端 | [常规配方](../../probes/clients/profile.yaml) 或 [MuMu 配方](../../probes/clients/profile-mumu.yaml) | [任务](../../probes/clients/interface.json) · [Pipeline](../../probes/clients/resource/pipeline/launch.json) |

核对配方的 `assets`、`include`、显示规格和目标包名。记录失败入口、预期页面、实际现象及最小复现。若目标是识别误判，先固定一个应命中和一个应拒绝的样本，注明客户端、画面方向和有效区域。

## 2. 以最小改动修复

- 从 `task[].entry` 跟到对应资源包内的节点。检查页面条件、`next`、超时和循环上限。页面跳转需有独立于点击目标的完成特征。方向或可视区域变化后重新标定。
- 改[路由](../../probes/clients/experiments/mumu_route.py)时，在[离线测试](../../probes/clients/experiments/test_mumu_route.py)中模拟 ADB。覆盖目标消失、屏号改变、其他应用遮挡等反例，断言拒绝后没有发出触控命令。
- 改宿主时核实上游标签、已应用补丁和工作树。先在独立副本按本轮记录的顺序逐个检查和应用增量补丁，禁止在已打补丁的宿主上重复应用。历史实验分支不能按文件名全部叠加。

## 3. 运行与改动相关的检查

以下命令用 Python 标准库分别读取两个资源包，核对当前探针使用的字符串入口和 `next` 引用。若只具备一套资源，将 `roots` 限定到对应目录并说明覆盖范围。

```powershell
@'
import json
from pathlib import Path

roots = (Path("."), Path("probes/clients"))
for root in roots:
    pi = json.loads((root / "interface.json").read_text(encoding="utf-8"))
    assert pi["interface_version"] == 2 and pi["task"], root
    nodes = {}
    for base in pi["resource"]:
        for path in base["path"]:
            for file in (root / path / "pipeline").rglob("*.json"):
                data = json.loads(file.read_text(encoding="utf-8"))
                duplicates = nodes.keys() & data.keys()
                assert not duplicates, (file, duplicates)
                nodes.update(data)
    for task in pi["task"]:
        assert task["entry"] in nodes, (root, task)
    for name, node in nodes.items():
        for target in node.get("next", []):
            assert target in nodes, (root, name, target)
    print(root, len(pi["task"]), "tasks,", len(nodes), "nodes")
'@ | python -B -
if ($LASTEXITCODE) { throw 'Probe check failed' }
```

路由回归用以下命令。确认测试已发现并执行，核对失败用例及退出码。

```powershell
python -B -m unittest discover -s probes/clients/experiments -v
if ($LASTEXITCODE) { throw 'Route tests failed' }
```

## 4. 决定是否需要构建

引用检查无法验证识别效果、宿主加载或打包结果。按 [Phase 0B 构建记录](../../docs/phase-0b.md#复现构建)核对工具链，按目标选择 `PI_PROFILE`。MaaFwApp v0.3.0 下资源变化需重建 APK，核对包名、签名、SHA-256 和 `assets/pi.zip` 内实际资源。缺少构建环境时记录阻塞项。

报告改前和改后结果、样本命中情况及未测范围。需要操作设备时转到[设备验证](device-check.md)，否则按[交接流程](handoff.md)收尾。
