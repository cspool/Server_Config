# 用 work 把容器会话接入 Host Orca

在 Host 的本地终端、SSH，或远端 Orca 的 **Host 普通终端**中执行同一条命令：

```bash
work 12 AgentSys_gpu_dev
```

`work` 会先确认／创建容器中的 `work12` tmux 会话，再同步到 Host Orca，最后进入会话。
其他已配对到同一 Host、网络可达的 Orca 客户端可打开对应的“已有会话 · work12”终端。
不需要逐个客户端登记容器，也不需要另开 SSH 隧道。若客户端隐藏其他客户端创建的工作区，
关闭 **Hide other-client workspaces** 筛选。

## 日常只用 work

```bash
work                         # 默认容器中的 work
work 4                       # 默认容器中的 work4
work4                        # 保留的快捷写法
work 12 其他项目_dev          # 指定已有容器中的 work12
```

当前默认容器是 `AgentSys_gpu_dev`。默认选择沿用 Host 的
`~/.config/orca-headless/containers.json`，也可用 `WORK_CONTAINER` 显式指定。
`work 1` 对应 `work1`，与不带数字的 `work` 不同。

会话有则进入，无则创建。若同名会话已不在、但仍存在同名 session group，
沿用旧快捷入口的规则，连接该组最近活跃的会话，不另起一份。
进入后再运行 `codex`、`claude` 等；`work` 不会自动启动 Agent，也不会切换账号。
这些 Agent 继续使用容器原有的登录 shell、别名和配置。

离开时按 **Ctrl+b，再按 d**。这只断开当前客户端，不结束 tmux 或其中的 Agent。
不要用 `exit` 代替脱离。容器或 Host 整体重启仍会结束进程，对话记录另按原配置保存在磁盘。

`work` 不创建、启动或重建 Docker 容器。先按原项目启动方式准备容器；
`project-docker-runner` 的 skill、生成器和模板不需要为这条链路增加 Orca 逻辑。

## 新容器第一次使用不再手填注册文件

`work` 调用统一的 Host 同步入口 `orca-sync`。它读取 Docker 的工作目录、项目 bind mount、
用户和 HOME，建立容器映射，再调用官方 Orca CLI 登记项目和 tmux 终端。
现有手工配置和命令覆盖会保留。新会话在本地 attach **之前**同步，
不会等到你退出 tmux 才出现在远端。

只要容器沿用项目目录 bind mount 和明确的工作目录，通常不需要额外参数。
若容器使用没有 Host 项目路径的 volume，或元数据无法确定项目映射，
同步会明确提示；tmux 仍可使用。此时可手动补一次映射：

```bash
orca-sync 容器名 --project /Host/项目目录 --workdir /容器/项目目录
```

`orca-sync` 也可以单独使用：

```bash
orca-sync AgentSys_gpu_dev                    # 登记容器项目，同步全部已有 tmux 会话
orca-sync AgentSys_gpu_dev --session work12   # 只同步这个已有会话
orca-sync                                   # 同步已登记容器，不扫描业务容器
orca-sync AgentSys_gpu_dev --json             # 供脚本读取结果
```

没有 tmux 会话时也会登记项目；同步本身不创建 Agent 或 tmux。
重复执行不重复创建仍存在的 Orca 入口。旧的 `orca-import-tmux [配置名]` 继续可用，
但日常不需要手动调用它。

Orca 未安装、暂时断线或同步失败时，`work` 会警告并继续进入 tmux，
不会终止容器、重启 Agent，或假称同步成功。Host Orca 恢复后执行一次
`orca-sync`，即可补上已登记容器的入口。单独同步返回 `pending`／`error` 时退出码为非零。

没有交互终端时，`work` 只准备并同步会话，不执行 attach；
需要从 SSH 直接交互时使用 `ssh -t`，或在普通交互式 SSH 登录后运行 `work`。

## 官方接口与桥接的分工

```text
电脑 Orca → Beyond 私网 ──────────→ 官方 Host Orca
手机 Orca → 直连或 Orca Relay ───→ 官方 Host Orca
                                      ↑
Host 的 work → orca-sync ─────────→ 项目／终端登记
     └───────────────────────────→ Docker → 容器 tmux → Agent
```

本机官方服务端入口仍是 `ws://192.168.31.116:6768`；配对授权由 Orca 自己管理。
`work`／`orca-sync` 是本地 CLI，不是新的 HTTP API，也不新增网络端口或 tunnel。
Host 的 `orca-ide` 仍是官方 CLI。

桥接后的已有会话是共享终端，不会自动变成原生 Chat，Agent 状态列表也不一定显示它们。
不要仅以 `agent list` 判断是否接入；用终端标签或官方 `terminal list` 查看。
普通终端仍在 Host，进入 `work` 后才进入容器。

中文显示由 tmux `-u` 和 `C.UTF-8` 保证。新会话的初始 shell 也显式启用 UTF-8，
不会受到旧 tmux server 的 POSIX 环境影响；不修改已有 Agent 的环境。

## 认证经验：Orca 内的服务连接与 SSH 连接

**Orca Server 连接不需要先通过 SSH 远程登录再操作设备，而是让不同设备上的 Orca 应用传递消息：
Agent 所在设备的 Orca 收到请求后，由本机的 Orca、终端或 Agent 在本地执行操作，再把结果传回。**

```text
Orca 服务连接：客户端 Orca → 配对授权 → 目标设备 Orca → 本地终端／Agent → 操作目标设备
SSH 连接：    SSH 客户端  → 系统账户认证 → 以该账户身份在目标设备执行命令
```

两种入口都在 Orca 中，但授权的对象不同：

- **Orca Server 连接验证应用访问授权。** 目标 Orca 已经以某个系统用户身份运行，
  文件和进程访问权限来自这个用户。远端客户端通过配对授权发送操作请求、接收状态和结果，
  多端共享服务端的项目、工作区、终端和 Agent 会话，不必另行登录目标机器的 SSH 或域账户。
  本地执行的实际能力受 Orca 授权范围及运行进程所属系统用户的权限限制。
- **SSH 连接验证系统账户登录资格。** 客户端向目标 `sshd` 证明自己有权使用指定系统账户，
  认证通过后以该账户身份执行命令。Orca 的 SSH 功能利用这条连接管理远端工作区和 Agent。
  账户可以是本地账户或域账户，认证受该账户适用的系统及企业策略约束。

简记为：**Orca 是应用间传消息、目标设备本地执行；SSH 是以系统账户远程登录执行。**
[官方服务连接说明](https://orca.dev/docs/remote-servers)、[官方 SSH 连接说明](https://orca.dev/docs/ssh)。

### 应用服务、配对授权和 Relay 账号分开理解

这里的“Orca 服务端”是运行在 descfly 或 Windows 上、实际保存和运行会话的 Orca，
不必是厂商的云服务器。配对授权决定哪个客户端可以访问这个服务；
使用 Orca Relay 时还需要相应的 Orca 账号登录，中继负责连接转发。
直连不要求所有操作经过厂商云端，也不是只要应用账号相同就自动获得任意设备访问权。
[设备授权](https://orca.dev/docs/remote-servers#access-and-security)、[移动端配对与 Relay](https://orca.dev/docs/mobile#pairing)。

### 本次公司用户场景

2026-12-02，descfly 通过已配对的 Orca 访问 `windows-server`（保存名 `windows-a`），
能读取工作区和 Codex 会话；同一阶段的 SSH 登录尚未完成。
按用户说明，Windows 上运行 Orca 的是已经登录系统的公司用户：

- Orca 服务连接沿用这个现有进程的系统身份，不要求远端客户端再做一次该公司账户的 SSH 登录。
- SSH 则需要通过所指定系统账户的登录认证；若指定域账户，就适用相应的域账户认证规则。
- Orca 中执行的操作仍受原公司用户的文件、程序、网络资源权限及企业策略限制，配对不会绕过这些限制。

因此，**Orca 服务连接成功和 SSH 登录未完成可以同时发生：两者使用不同的接入授权，
并非 Orca 已通过或绕过了那次 SSH 认证。**

### 本次实测与待查项

- Windows SSH `22` 端口早期曾超时，后续已收到 OpenSSH banner；Orca `6768` 同时可用。
- Host 的非交互 SSH 测试停在主机密钥校验：本机尚无目标地址的可信主机密钥记录。
  该次测试未进入账户认证。用户报告的公司账户登录问题，仍需核对账户类型、凭据和策略。
- `private key is empty` 应先检查客户端私钥配置；`Identity File` 要选择发起连接设备上的私钥，
  不是 `.pub` 公钥或账户密码。用户名的反斜杠前缀可能是本机名，也可能是域名。
- Windows OpenSSH 公钥认证支持本地和传统 AD 域账户，但不支持 Microsoft Entra ID 账户；
  应先确认账户类型。[微软说明](https://learn.microsoft.com/en-us/windows-server/administration/openssh/openssh_keymanagement)

排查时分别验证服务端口、SSH 主机指纹及账户认证、Orca 设备授权；使用 Relay 时再检查
目标 Server 的 Orca 账号登录。Orca 可直连，也可使用支持的 Relay 路径；经过中继不等于认证更弱，
也不能据此推断每条操作会被厂商审查。[隐私说明](https://orca.dev/privacy)

新建 Windows 本地账户是另一个身份，能否接管原公司账户的桌面和 Agent 需要另行验证。
配对链接、二维码、密码和私钥均不提交到经验文档或仓库。

## 部署与恢复

在 Docker Host 上运行，无需 sudo：

```bash
cd ~/server_config
python3 shell/install-orca-work.py
source ~/.bashrc
```

新开 Host 终端会自动生效，已有终端执行一次 `source ~/.bashrc`。
安装器只替换 `.bashrc` 中已有的开发容器快捷入口块，保留其他段落；
旧文件备份到 `~/.config/orca-headless/backups/work-sync-*`。
它部署以下源码，不安装 Orca 本体、不改 skill、不启动代理、不读写 Agent 凭据：

| 仓库文件 | Host 安装位置 |
|---|---|
| `shell/orca_bridge.py` | `~/.local/libexec/orca_bridge.py` |
| `shell/work`、`shell/orca-sync` | `~/.local/bin/` |
| `shell/orca-import-tmux` | 旧同步命令的兼容入口 |
| `shell/orca-agentsys` | 容器终端启动适配器 |
| `shell/bashrc-container.sh` | `~/.bashrc` 的开发容器快捷入口块 |

前提是当前 Host 用户已有 Docker 权限、容器已有 tmux，且 Host Orca 已安装并配对。
各 Agent 的安装、登录、TeamClaude 路由和 AGY 账号管理仍由原项目配置负责。

检查与补同步：

```bash
orca-ide status --json
orca-ide terminal list --json
orca-sync
python3 -m unittest discover -s shell/tests -v
```

回退时先查看安装器创建的备份，恢复对应的 `.bashrc` 和脚本，再新开终端。
不要删除共享 Agent 目录、配对目录或容器；回退 Host 快捷入口不要求结束现有 tmux 会话。
