# 许可范围

本仓库包含采用不同许可证的组件。请按文件所属目录及其已有声明使用相应许可证；这里的原创内容 MIT 授权不替代上游代码、工作流、图像或其他第三方素材的许可。

| 范围 | 适用许可与说明 |
|---|---|
| `client/` | 保留上游 [MIT 许可证](client/LICENSE)、[NOTICE](client/NOTICE)、[第三方许可](client/THIRD_PARTY_LICENSES)及各文件已有声明。图像和依赖等第三方内容依其自身许可，不因目录内的 MIT 文本而改用 MIT。 |
| `components/mihomo/` | 保留 [GNU GPL v3](components/mihomo/LICENSE)。该组件的本次修改按此许可提供；子目录、依赖及文件中的已有许可和版权声明继续适用，包括 [kcptun](components/mihomo/transport/kcptun/LICENSE.md) 和 [faketcp](components/mihomo/transport/hysteria/conns/faketcp/LICENSE)。 |
| `diagnostics/**` | 本次原创诊断脚本、测试与合成 fixture 按 [MIT 许可证](LICENSES/MIT.txt)提供。 |
| 根目录 `README.md`、`BUILDING.md`、`THIRD_PARTY_NOTICES.md`、`.gitignore`、`LICENSE.md`，以及 `docs/validation.md` | 本次原创内容按 [MIT 许可证](LICENSES/MIT.txt)提供；文中引用的上游内容与第三方声明保留其原有权利和许可。 |
| `docs/upstream-workflows/` | 保留来源项目对这些上游文件的许可及已有声明，不属于本次原创内容的 MIT 授权范围。 |
| 上游图像、图标、测试证书、示例素材及其他第三方内容 | 保留各自许可与来源声明，不作重新授权。具体资料见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) 和组件内的许可文件；本说明不代表已对全部第三方素材完成权属核验。 |

本次原创内容的版权署名为 `Copyright (c) 2026 114514wanghongwen contributors`。完整 MIT 条款见 [LICENSES/MIT.txt](LICENSES/MIT.txt)。

运行组件或发行附件如包含本源码仓库之外的依赖，还须同时保留这些组件随附的许可证、声明及对应源码要求。本文件不改变已有上游许可，也不把整个仓库统一授权为 MIT。
