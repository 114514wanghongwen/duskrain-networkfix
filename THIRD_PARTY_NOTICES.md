# 来源与第三方许可

本仓库将两个上游项目的源码按目录保留，附加本地修改、诊断工具和说明。原作者的版权声明、许可和署名文件保留；本仓库不是原作者官方发行版，也不代表原作者认可这些修改。

| 组件 | 来源与基线 | 许可位置 |
|---|---|---|
| DuskRain Windows 外壳 | [ETO-ze/DuskRain](https://github.com/ETO-ze/DuskRain)，`a7a18fb9c0c82285899626362916f593530c9af4` | `client/LICENSE`（MIT）、`client/NOTICE`、`client/THIRD_PARTY_LICENSES` |
| Cage 运行组件来源 | [Lee-xeo/Claude-Cage](https://github.com/Lee-xeo/Claude-Cage)，v0.2.5 / `181d28f9d50aeb692653c4a4c67e42e30eb6b280` | 由运行组件包携带自身完整许可；本源码仓库不包含该运行包 |
| Mihomo | [MetaCubeX/mihomo](https://github.com/MetaCubeX/mihomo)，v1.19.34 / `0455d0d28c4526937380505153e65a843d8612e8` | `components/mihomo/LICENSE`（GPL-3.0）；目录保留完整对应修改源码 |
| Dusk 图像、图标和其他依赖 | 沿用上游源码中的构建素材与依赖 | 详见 `client/NOTICE`、`client/THIRD_PARTY_LICENSES` 和 `client/licenses/` |

Mihomo 与 Dusk/Cage 作为不同进程运行；MIT 文本不替代 Mihomo 的 GPL 条款，也不替代其他素材或依赖的许可。发布含第三方组件的二进制时，应保留对应许可、声明和准确对应源码。此处列的是已保留的许可资料，不给整个混合仓库套用一份替代所有组件的单一许可。

本地 Mihomo 改动主要是 SSH outbound 的可选独立 transport 与生命周期管理，默认共享行为保留；新增测试验证关闭、取消、半关闭和握手并发。Dusk 修改主要是固定完整 Cage 0.2.5 清单、两个 UI 桥接兼容及校验测试。

`components/mihomo/test/config/example.org-key.pem` 与 `example.org.pem` 是上游 Git 提交内已经公开的测试证书素材，不是用户提供的代理密钥；上游示例配置及协议测试中的固定示例密钥也保留其公开来源。这里为保持上游测试和示例完整性而原样保留这些素材。新增 SSH fixture 在测试时生成临时密钥。诊断测试中的认证字符串是合成测试值，不是实际用户认证信息。

上游工作流按文本保存于 `docs/upstream-workflows/mihomo/`，不位于有效 `.github/workflows/` 目录，也不执行。源码归档自动生成的 `DELIVERY-STATUS.txt` 已排除，避免把制备阶段的待验收状态误作当前状态；实际有限验收摘要在 `docs/validation.md`。

本次原创的 `diagnostics/**`、根目录 `README.md`、`BUILDING.md`、`THIRD_PARTY_NOTICES.md`、`.gitignore`、`LICENSE.md` 及 `docs/validation.md` 按 MIT 许可提供，署名为 `114514wanghongwen contributors`。授权范围见 [LICENSE.md](LICENSE.md)，完整条款见 [LICENSES/MIT.txt](LICENSES/MIT.txt)。该授权不覆盖或替代上述上游组件、工作流、图像与其他第三方内容的原有许可。
