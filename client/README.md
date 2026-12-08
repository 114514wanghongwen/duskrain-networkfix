# DuskRain · 恩情的claude

基于 **Claude-Cage v0.2.5** 的社区桌面工作台，在同一个 Windows 窗口中使用隔离环境、项目终端、浏览器和网站 SSH。

当前分支为 **1.1.1-networkfix.1 本地派生修复候选**，基于 DuskRain 提交 `a7a18fb9c0c82285899626362916f593530c9af4`，并非 DuskRain 作者发布的官方版本。候选升级完整 Cage 运行时并补齐窗口聚焦和代理迁移帮助桥接；更新仓库仍为 `ETO-ze/DuskRain`。实际网络性能与稳定性需另行记录负载测试结果。

支持 Windows 10 22H2 和 Windows 11 x64。启动时调用随附内核，已有配置的用户可继续使用本机配置目录。

[下载 Windows 版](https://github.com/ETO-ze/DuskRain/releases) · [首次使用](docs/使用指南.md) · [本地构建与手动发布](docs/发布更新.md)

![DuskRain 工作台首页](docs/images/workbench.webp)

## 开始使用

1. 打开 Releases，选择一个版本，在 **Assets** 中下载 **DuskRain-win-Setup.exe**。如果页面还没有版本，维护者尚未上传首个安装包。此时可以按构建指南从源码运行。
2. 安装并启动 **DuskRain**。首次使用请按向导创建本地账户、保存恢复密钥、选择数据盘，再配置你自己有权使用的网络连接。
3. 启动环境并点击 **新建终端**。要打开网站服务器，请从 **网站 SSH** 添加自己的主机和用户，在服务器授权设备公钥。
4. 以后在侧栏或 Windows 托盘菜单打开 **版本与更新**。选中目标版本，点击 **下载所选版本**。工作台会从本仓库下载、验证 SHA-256，并在你确认后安装和重新启动。用户电脑无需安装 Git。

## 版本和数据

运行中的工作台约每 24 小时检查一次已发布的正式版。版本列表可以随时刷新，默认显示正式版，勾选后可选预发布版。保留了完整更新包的历史版本也能选择。回退前请备份重要项目，较新内核生成的数据可能需要较新版本才能打开。

账户、虚拟机磁盘、SSH 私钥和代理订阅由使用者在自己设备上配置。Windows 网络面板控制宿主机的系统代理及已安装的 WireGuard 隧道，沙箱自己的出口在环境设置里管理。

## 源码与许可

本仓库包含 DuskRain 的 Windows 界面、版本管理、构建脚本和测试。运行组件取自固定的上游 Windows 正式版，构建时逐文件校验。界面主题为社区定制。本项目与 Anthropic、朝鲜政府均无隶属或代表关系。

- [DuskRain 源码](https://github.com/ETO-ze/DuskRain)
- [Claude-Cage v0.2.5 源码](https://github.com/Lee-xeo/Claude-Cage/tree/181d28f9d50aeb692653c4a4c67e42e30eb6b280)
- [MIT 许可](LICENSE) · [原作者与图像署名](NOTICE) · [第三方许可](THIRD_PARTY_LICENSES) · [Velopack 许可](licenses/Velopack-LICENSE.txt)
