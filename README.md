<p align="center">
  <img src="docs/assets/logo.jpg" width="720" alt="HuanMeow 环喵 · NTE 异环助手">
</p>

<h1 align="center">HuanMeow（环喵）</h1>

<p align="center">
  面向 Android 的《异环》（Neverness to Everness）自动化助手
</p>

<p align="center">
  <a href="#开发进度"><img src="https://img.shields.io/badge/Phase_0B-后台验证-087f73" alt="Phase 0B 后台验证"></a>
  <a href="https://www.gnu.org/licenses/agpl-3.0.html"><img src="https://img.shields.io/badge/License-AGPL--3.0--only-blue.svg" alt="AGPL-3.0-only"></a>
</p>

<p align="center">
  <a href="#开发进度">开发进度</a> ·
  <a href="#开发文档">开发文档</a> ·
  <a href="CONTRIBUTING.md">参与贡献</a> ·
  <a href="#项目声明">项目声明</a> ·
  <a href="#开源协议与致谢">开源协议与致谢</a>
</p>

<p align="center">QQ 交流群 · <strong>1106640222</strong></p>

环喵希望让手机通过屏幕识别和模拟触控完成《异环》的重复日常，无需长期连接电脑。第一步是让游戏在虚拟屏上运行，同时保留主屏供你使用。

> [!IMPORTANT]
> **项目处于 Phase 0B，暂未提供一键日常。** 仓库包含实验探针、宿主补丁和离线测试。原生《异环》和免 Root Android 真机后台能力尚未验证。

> [!WARNING]
> **暂停云异环大厅实测。** v24 探针在一次仅限免费大厅的测试中意外进入串流，实际扣时未知。新增保护仅通过离线验证，请勿用真实账号复测。
>
> 后台操作可能改变输入焦点，其他应用也可能覆盖游戏画面。测试时请避免输入敏感信息，发现窗口位置异常时立即停止操作。
> 《异环》[官方处罚公示](https://yh.wanmei.com/m/news/gamebroad/20260429/261978.html)警示了宏脚本等工具的使用风险。使用自动化工具可能导致账号冻结或永久封禁。

## 开发进度

截至 2026-12-23，宿主补丁更新到 v22，使用该补丁链构建的大厅调试包为 v24。

| 验证项 | 结果 |
| --- | --- |
| MuMu 后台运行 | v19 在临时提权建屏、复用已有应用任务的条件下，完成一次 4 分 16 秒的串流测试。新窗口仍可能遮挡游戏。 |
| 免费大厅自动触控 | v24 同一登录会话中 9/10 轮符合要求。第 10 轮出现额外交互并收到游戏首帧，整批验收失败。 |
| 独立监控 | 离线回放能识别该次额外交互。实际拦截和退出延迟仍待在无串流风险的环境验证。 |

## 开发文档

- [开发方案与真机验收指标](docs/development-plan.md)说明首版目标、功能边界和验收方法。
- [Phase 0A 技术调研](docs/phase-0a.md)记录框架选型和版本依据。[Phase 0B 实测记录](docs/phase-0b.md)汇总模拟器结果、事故时间线及未验证项。
- [MaaFwApp 宿主补丁](probes/clients/PATCHES.md)列出上游版本、应用顺序和离线构建方法。
- [贡献指南](CONTRIBUTING.md)提供离线检查命令、问题报告模板和素材脱敏要求。

## 项目声明

环喵是独立开源项目，与《异环》开发方、发行方及下列开源项目和作者均无隶属、授权或合作关系。项目仅通过截图和模拟触控与游戏交互，不读取或修改游戏内存，不修改游戏文件。

本项目仅供学习交流。如有侵权问题，请通过 Issue 联系维护者。

## 开源协议与致谢

HuanMeow 采用 [AGPL-3.0-only](https://www.gnu.org/licenses/agpl-3.0.html) 协议。修改或分发时请遵守协议，保留版权声明和上游署名。

Copyright (C) 2026 os233

| 项目 | 用途 |
| --- | --- |
| [MaaFramework v6.0.0](https://github.com/MaaXYZ/MaaFramework) | 自动化框架 · [LGPL-3.0](https://github.com/MaaXYZ/MaaFramework/blob/v6.0.0/LICENSE.md) |
| [MaaFwApp v0.3.0](https://github.com/Aliothmoon/MaaFwApp) | Android 宿主 · [AGPL-3.0](https://github.com/Aliothmoon/MaaFwApp/blob/v0.3.0/LICENSE) |
| [MaaNTE](https://github.com/Maa-NTE/MaaNTE) | 任务划分与流程设计参考 |
| [PetitMeow](https://github.com/huanxin886/PetitMeow) | 双显示模式与控制后端参考 |
