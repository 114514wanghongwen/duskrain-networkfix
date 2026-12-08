# 构建说明

本项目把 Windows 外壳和代理核心源码放在同一仓库。源码构建不会自动获得完整 Cage 运行组件，也不会自动修改现有安装。请在独立输出目录中构建；这里没有本机专用的部署、备份或 profile 修改脚本。

## 工具

- Windows x64、PowerShell 7。
- .NET SDK **10.0.404**，由 `client/global.json` 固定。
- Go：本次修改使用 **go1.27.4 windows/amd64** 验证；模块依赖以 `components/mihomo/go.mod` 和 `go.sum` 为准。
- Python 3.12 或兼容版本，用于纯标准库的诊断离线测试。
- 7-Zip，用于静态提取官方 Cage 运行组件，不需要运行安装器。

首次还原 .NET/Go 依赖需要网络。下文的路径参数都由构建者自行选择，不依赖原验证电脑的用户名或目录。

## 1. 构建 DuskRain 外壳

下载 [Claude-Cage v0.2.5 Windows x64 安装器](https://github.com/Lee-xeo/Claude-Cage/releases/download/v0.2.5/Cage-0.2.5-windows-amd64-setup.exe)。核对以下 SHA-256，再用 7-Zip 提取到独立目录。

| 输入 | SHA-256 |
|---|---|
| `Cage-0.2.5-windows-amd64-setup.exe` | `4d4651fed41f7d5deff7c6a91457d35f2dcb06dc50b6cbfb95d0456bda9652e9` |
| 提取的 `Cage.install-files.json` | `0be98b012f5f4c7bbc25494d5bf94643373e737a1fdd75947e360f62b05da86e` |

```powershell
$Installer = Read-Host '官方 Cage 安装器路径'
$SevenZip = Read-Host '7z.exe 路径'
$Extracted = Read-Host '新的提取目录'
if ((Get-FileHash -LiteralPath $Installer).Hash -ne '4d4651fed41f7d5deff7c6a91457d35f2dcb06dc50b6cbfb95d0456bda9652e9') { throw '安装器摘要不符' }
& $SevenZip x $Installer "-o$Extracted"
```

在提取结果中找到同时包含 `Cage.install-files.json` 和 `resources/` 的目录，将其作为运行组件来源。然后从本仓库根目录运行：

```powershell
$RuntimeSource = Read-Host '包含官方 manifest 和 resources 的目录'
$OutputRoot = Read-Host '新的构建输出目录'
Set-Location client
$env:DOTNET_CLI_TELEMETRY_OPTOUT = '1'
$env:DOTNET_GENERATE_ASPNET_CERTIFICATE = 'false'
dotnet --version
dotnet run --project tests/UpdateChecks -c Release -- policy
dotnet run --project tests/UpdateChecks -c Release -- catalog
pwsh -File tests/RuntimeChecks/verify-runtime.ps1 -RuntimeSource $RuntimeSource
pwsh -File tests/UpdateChecks/round-trip.ps1
pwsh -File packaging/windows/build.ps1 -RuntimeSource $RuntimeSource -OutputRoot $OutputRoot
```

构建器核对固定清单后，逐项验证全部 **3,409** 个官方资源，包括 ConPTY。该阶段得到的原始 Cage 0.2.5 组件内仍是 Mihomo **1.19.33**。请勿绕过校验或用同名版本的任意文件代替固定输入。

## 2. 构建修改版 Mihomo

从本仓库根目录运行：

```powershell
Set-Location components/mihomo
$env:GOMAXPROCS = '2'
$env:GOMEMLIMIT = '1GiB'
go test -tags with_gvisor ./adapter/outbound -count=1
go test -tags with_gvisor ./adapter/outbound -run TestSSH -count=1
New-Item -ItemType Directory -Force -Path build | Out-Null
go build -tags with_gvisor -trimpath `
  -ldflags '-X github.com/metacubex/mihomo/constant.Version=v1.19.34-duskrain-isolated-ssh.1' `
  -o build/mihomo.exe .
```

`go test -race` 需要 cgo 和 C 工具链；原验证环境没有执行成功的 race detector 检查，不能把普通并发测试当作 race 通过。

独立模式仍是可选行为。可在自己管理的 SSH 节点原始配置中设置 `client-per-connection: true`；不要把真实节点配置提交到 Git。某些父进程会过滤环境变量，因此不能仅靠设置环境变量就断言运行时已启用，必须核对实际生成配置和运行核心。该配置变更涉及现有连接，本文不提供自动修改用户安装的步骤。

## 3. 组合与发布

把修改版代理用于完整客户端包属于独立的派生打包步骤。本仓库没有包含那次电脑专用的 overlay 脚本，避免在未知目录或运行中的应用上重放操作。维护者应在全新候选输出中记录替换后的代理二进制、依赖版本与许可证 NOTICE，并生成有效资源清单；保留原官方清单作为来源凭据。原验证包有三项有意覆盖，其余 3,406 个资源与原清单一致。

发布二进制时应同时提供准确对应的修改源码、版本、SHA-256、许可与适用说明。新构建的文件摘要可能不同，不应照抄旧二进制摘要作为新文件的校验结果。完整的实时稳定性还需在自己的环境中验证。

`client/packaging/windows/build.ps1 -Package` 是上游保留的维护者打包入口，不会自动向 GitHub 上传。原项目的更新目录、签名及发布规则仍应单独审查。本仓库没有自动发布工作流。

## 4. 诊断工具的离线检查

从本仓库根目录运行：

```powershell
Set-Location diagnostics
python -B -m unittest -v test_proxy_regression_harness test_shared_transport_probe
```

这合计为基础 harness 的 10 项与同步 harness 的 10 项。只运行 `shared_transport_probe.py --self-test` 时是同步部分的 10 项。测试不需要真实代理凭据，不会执行真实网络测量。实际测量的 `--run` 是另外的显式操作，输出应留在本地的 `diagnostics/results/`。
