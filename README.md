# Claude-Cage 中更稳定、更快速的网络传输（手机共享网络实践）

这是一次 DuskRain 网络问题排查后整理的**本地派生源码项目**：升级完整 Cage 运行组件，补齐 Windows 界面兼容，并在 Mihomo 中加入可选的独立 SSH 连接模式。它不是 DuskRain、Claude-Cage 或 Mihomo 作者的官方版本。

## 手机共享网络环境与用户反馈

本次实践使用 **Windows 电脑**，同一部手机的 **USB 网络共享与 Wi-Fi 热点同时存在**。已核对的 DuskRain/Cage 实际出站流量走 **USB 共享 → SSH 代理节点 → 目标服务**；手机 Wi-Fi 热点不是另一条独立运营商对照网络。

用户反馈，下载和看视频时的**界面读数从原来的几十 KB 至几百 KB 级，变为几十 MB 级**。用户还补充：

> 新的延迟一直控制在一百多毫秒以内

以上为使用者在本次手机共享网络环境下的日常体验反馈。项目尚未收录对应测速日志，也未将这组读数作为受控吞吐测试复测。延迟指用户观察到的网络指标；受控请求测试、实际 Claude 回复和已知限制见下文。

## 受控验证与项目内容

原验证环境已启用受控试用，Claude Desktop 与 Claude Code 均取得实际回复。两轮 HTTPS 探测合计 **57/58 成功**，第二轮仍有一次约 **4 秒的客机连接超时**，所以不能声称问题已经彻底解决，也没有长期稳定性保证。

**直接使用 Windows 程序：**进入 [Releases 下载页面](https://github.com/114514wanghongwen/duskrain-networkfix/releases/tag/v1.1.1-networkfix.1)，下载 `DuskRain-1.1.1-networkfix.1-windows-x64.zip`，完整解压后运行 `DuskRain.exe`。切换前先退出正在运行的 DuskRain，保留旧安装和用户数据。

**本仓库文件和 GitHub 的 “Source code” 下载项是源码。**自行构建请先读 [BUILDING.md](BUILDING.md)；源码 ZIP 不能直接当作客户端启动。

| 目录 | 内容 |
|---|---|
| `client/` | DuskRain Windows 外壳、运行组件校验及原有测试 |
| `components/mihomo/` | 基于 Mihomo 1.19.34 的完整修改源码和 SSH 生命周期测试 |
| `diagnostics/` | 有预算限制的诊断 harness，以及可离线运行的 20 项测试 |
| `docs/validation.md` | 测试结果、实际验收范围和已知限制 |
| `docs/upstream-workflows/` | 上游工作流的历史文本副本，不会作为 GitHub Actions 执行 |

本地版本使用 DuskRain `1.1.1-networkfix.1`、Cage `0.2.5` 和 Mihomo `v1.19.34-duskrain-isolated-ssh.1`。来源基线与许可见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。Dusk 更新地址仍保留原项目的固定公共仓库；将源码上传到新 GitHub 仓库不会自动改变客户端更新来源。

独立 SSH 模式让不同转发 TCP 流使用不同 SSH transport，减少某一条传输停顿对其他流的影响。默认共享模式仍保留，独立模式需要显式配置 `client-per-connection: true`。它会增加连接建立和认证开销；这组空闲对照中请求通常额外耗时约 1 秒，首轮独立路径的转场阶段也出现过一次超时。不要把它理解为可以消除无线链路、服务器或目标服务的全部故障。

先运行不需要代理配置的离线检查：

```powershell
Set-Location diagnostics
python -B -m unittest -v test_proxy_regression_harness test_shared_transport_probe
```

源码中没有用户的运行配置、真实凭据、实际出口 IP、用户邮箱或会话日志。诊断工具只有显式传入 `--run` 才会启动网络测量；测试使用合成 fixture。请把自己的配置、密钥、测试输出和运行包留在 Git 忽略的本地目录中，不要提交到公共仓库。

本项目没有启用 GitHub Actions。Mihomo 上游的三个工作流已移到 `docs/upstream-workflows/mihomo/` 并改为 `.txt`；如将来需要 CI 或自动发布，应先单独审查再配置。
