# 配置参考来源

查阅日期：2026-12-09。此文件记录本机配置的参考来源；官方文档正文不随仓库分发。

## Pokebot / RoboAPI

首次查阅先读取[完整页面索引](https://developers.pokebot.com/zh/llms.txt?version=latest)，当时对应 RoboAPI v0.5.0。运行依赖固定为 `roboapi==0.5.0`；下列 `latest` 链接的内容可能随官方发布更新。

- [安装](https://developers.pokebot.com/zh/docs/roboapi/latest/install.md)
- [账户与 API Key](https://developers.pokebot.com/zh/docs/roboapi/latest/cloud-console.md)
- [双臂硬件准备](https://developers.pokebot.com/zh/docs/roboapi/latest/dual-hardware.md)
- [双臂接入与标定](https://developers.pokebot.com/zh/docs/roboapi/latest/connect-robot.md)
- [Robot Client 和 Policy 接口](https://developers.pokebot.com/zh/docs/roboapi/latest/dual-robot-client.md)
- [硬件适配接口](https://developers.pokebot.com/zh/docs/roboapi/latest/hardware-adapters.md)
- [观测与动作](https://developers.pokebot.com/zh/docs/roboapi/latest/inputs.md)
- [列出模型](https://developers.pokebot.com/zh/docs/roboapi/latest/api-list-models.md)
- [查看开放本体](https://developers.pokebot.com/zh/docs/roboapi/latest/api-list-robots.md)
- [读取模型 schema](https://developers.pokebot.com/zh/docs/roboapi/latest/api-model-schema.md)
- [常见问题](https://developers.pokebot.com/zh/docs/roboapi/latest/troubleshooting.md)

RoboAPI 的 [PyPI 0.5.0 发布页](https://pypi.org/project/roboapi/0.5.0/)声明项目代码使用 Apache-2.0，随包第三方组件保留各自许可。这不用于推定上述网站正文的转载授权；本仓库仅保留来源链接。

## AgileX Piper SDK

- [官方仓库及使用说明](https://github.com/agilexrobotics/piper_sdk)
- [V2 接口说明](https://github.com/agilexrobotics/piper_sdk/blob/master/assets/V2/INTERFACE_V2.MD)
- [上游 MIT 许可](https://github.com/agilexrobotics/piper_sdk/blob/master/LICENSE)

运行依赖固定为 `piper-sdk==0.6.2`；本机两臂实测固件均为 `S-V1.5-8`。查阅的 SDK README 和接口说明来自当时的 `master` 分支，不是固定的 0.6.2 文档快照。

## 本地缓存

`docs/official/` 保存查阅时下载的原文，仅用于本机参考，已从 Git 历史移除并加入忽略规则。不应通过 `git add -f` 将这些副本重新纳入分发。需要重新查阅时先读取官方索引，再访问相应页面；SDK 文档直接从上述官方仓库查看。
