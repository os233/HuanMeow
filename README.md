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
  <a href="#项目声明">项目声明</a> ·
  <a href="#开源协议与致谢">开源协议与致谢</a>
</p>

<p align="center">QQ 交流群 · <strong>1106640222</strong></p>

环喵希望让手机通过屏幕识别和模拟触控完成《异环》的重复日常，无需长期连接电脑。第一步是让游戏在虚拟屏上运行，同时保留主屏供你使用。

> [!IMPORTANT]
> **项目仍在验证后台运行，暂未提供一键日常。** 目前仅公开项目介绍。原生《异环》和 Android 真机均待验证。

> [!WARNING]
> 后台操作可能改变输入焦点，其他应用也可能覆盖游戏画面。测试时请避免输入敏感信息，发现窗口位置异常时立即停止操作。
> 《异环》[官方处罚公示](https://yh.wanmei.com/m/news/gamebroad/20260429/261978.html)警示了宏脚本等工具的使用风险。使用自动化工具可能导致账号冻结或永久封禁。

## 开发进度

- **已测试** · MuMu 模拟器上，云异环已能在虚拟屏中串流。打开其他应用仍可能造成串流中断。
- **正在验证** · 最新实验补丁 v19 已通过大厅焦点和输入测试，完整串流待验证。
- **后续计划** · 在 Android 真机上验证 Shizuku 免 Root 后台运行，再逐步加入邮件和每日奖励等任务。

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
