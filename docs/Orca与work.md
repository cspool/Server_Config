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

### 容器中已有会话暂时仍需要桥接

2026-12-02 核对当前安装的 Orca **1.4.286**：官方 CLI 可以创建终端并执行
`docker exec … tmux attach`，但没有找到自动发现、登记和恢复容器中已有 tmux 会话的原生入口。
官方的 [接入已有 tmux 会话需求 #25344](https://github.com/stablyai/orca/issues/25344)
仍开放；[Devcontainer GUI PR #6426](https://github.com/stablyai/orca/pull/6426) 和
[CLI PR #6419](https://github.com/stablyai/orca/pull/6419) 均未合并。

因此保留 `work → orca-sync → 官方终端接口`：自定义部分只负责容器映射、已有会话登记和幂等同步；
跨设备显示、配对和终端传输使用官方能力。即使将来支持在容器里新建 Agent，
也要确认能否接入已经运行的 tmux，才能替换这层桥接。

中文显示由 tmux `-u` 和 `C.UTF-8` 保证。新会话的初始 shell 也显式启用 UTF-8，
不会受到旧 tmux server 的 POSIX 环境影响；不修改已有 Agent 的环境。

## Share 多主机可见性：使用官方完整后端，无需打开 IDE

当前连接路径：

```text
手机 Orca → descfly-server → 已保存并授权的 windows-a（Windows Server）
                 └───────→ descfly 本机与容器共享终端
```

这是官方的多主机视图和手机请求转发，不是另写的聚合脚本。
在 descfly 中添加其他 Server 的 Share 链接后，手机连接 descfly 可查看这些已连接主机的工作区和 Agent。
授权仍有方向：这里只使用 descfly 已保存的远端连接，不会因为别人连接了 descfly 就自动获得对方访问权。
[官方手机多主机视图](https://orca.dev/docs/mobile#what-you-can-do-from-mobile)、
[官方桌面 Agent Dashboard](https://orca.dev/docs/model/agents-sessions#agent-dashboard)。

### 本次修复与验证

2026-12-02，Windows 桌面后端能通过 `mobileRelay.hosts.list` 提供其他主机列表，
而 descfly 原先的独立 Node `orcad` 1.4.286 返回空列表；单独访问 Windows 的工作区却成功。
故障在 Host 后端提供多主机列表的环节，不在 SSH 登录或 Windows Share 配对。

descfly 已改用官方完整安装包的 **Electron 无窗口服务后端**：

- 服务程序：`/opt/Orca/resources/bin/orca-ide`，安装版本 `1.4.286`。
- 强制后端：`ORCA_SERVE_RUNTIME=electron`；仍执行 `serve --supervise --no-pairing`，不打开 IDE。
- 显示依赖：官方 `xvfb`；Orca 自动创建虚拟显示，默认关闭 GPU 加速，不依赖 GNOME 或远程桌面。
- 入口保持 `ws://192.168.31.116:6768`，继续使用 Beyond 私网，不新增 tunnel。
- 沿用 `~/.config/orca`，保留已有设备授权和终端守护进程；不在运行中的同一 profile 上另开第二个服务。

已通过手机协议路径，经 descfly 读取 Windows 的「文档分类」工作区和两个 Agent；
随后用户确认手机显示正常。切换时原有 7 个终端句柄均保留。
验证用的本机自连接 `agentsys` 已移除，避免把 descfly 重复列为自己的远端主机；这与容器默认配置名无关。

### 现役服务配置与恢复

现役用户服务配置归档在 [`shell/systemd/orca-serve.service`](../shell/systemd/orca-serve.service)，
对应 `~/.config/systemd/user/orca-serve.service`。该配置针对本机地址和用户路径；复制到其他机器前修改这两项。
完整 Orca `.deb` 与 `xvfb` 用系统包管理器安装，安装需要管理员权限；
不要关闭 Chromium 沙箱来绕过安装要求。`work` 安装器不安装或切换 Orca 服务。

已有官方完整包、首次部署此服务时：

```bash
cd ~/server_config
install -Dm644 shell/systemd/orca-serve.service ~/.config/systemd/user/orca-serve.service
systemctl --user daemon-reload
systemctl --user enable --now orca-serve.service
```

若服务已经运行，应用变更需 `systemctl --user restart orca-serve.service`，客户端会短暂重连。
本机已启用用户 linger，服务可在未登录桌面时运行。检查运行配置和日志：

```bash
systemctl --user status orca-serve.service
systemctl --user cat orca-serve.service
journalctl --user -u orca-serve.service -n 50 --no-pager
orca-ide --environment windows-a worktree list --json
```

最后一条仅验证直连 Windows；判断手机的多主机视图还应检查手机连接 descfly 后的实际显示，
不能用单主机 `agent list` 的结果代替。暂时看不到时先重连 descfly，检查主机连接状态和工作区筛选，不必重复配对。

本次切换前的配置与持久状态备份在
`~/.config/orca-headless/before-full-backend-20261202/`。
恢复旧服务时只先恢复服务文件，不覆盖当前 profile；旧 Node 后端可恢复原本的本机会话入口，
但会重新失去本次修复的其他主机列表：

```bash
cp ~/.config/orca-headless/before-full-backend-20261202/orca-serve.service \
   ~/.config/systemd/user/orca-serve.service
systemctl --user daemon-reload
systemctl --user restart orca-serve.service
```

## 服务与认证：Orca Server 连接与 SSH 连接

### 内网穿透、协议通信和身份认证分开判断

**Beyond 等内网穿透／组网工具提供跨私网的通信路径，不会自动启动目标服务、开放所有协议和端口，
也不会替代 SSH 系统账户认证或 Orca 设备授权。** 隧道在线仍需结合路由和访问策略检查实际路径。
不同私网之间并非一定不能 ping；是否允许由两端及中间路径的策略决定。

- **ping 是使用 ICMP Echo 请求／应答的网络诊断工具，不是远程登录服务。** 它检查特定路径上的
  ICMP 往返，结果受发起端与目标端的 ICMP 处理、防火墙收发规则，以及中间路由／访问策略影响；
  ping 不进行系统账户认证。没有应答可能是路径故障，也可能只是 ICMP 被过滤，不能直接断定 SSH 不可达。
  [ICMP 协议说明（RFC 792）](https://www.rfc-editor.org/rfc/rfc792.html)。
- **SSH 是远程登录协议，通常运行在 TCP 上。** 除了路径、两端防火墙和目标监听端口，
  连接／认证结果还受客户端的目标地址、用户名、主机公钥信任、算法与密钥配置，以及服务端
  `sshd` 配置、账户状态、授权密钥和登录策略影响。ping 成功不保证 SSH 端口开放；
  已到达服务后的认证失败也不能解释成内网穿透不通。
  [SSH 协议架构（RFC 4251）](https://www.rfc-editor.org/rfc/rfc4251.html)。
- **Orca Server 连接也有自己的服务和授权条件。** 客户端保存的地址和配对信息、
  服务端的运行与监听配置、网络访问策略及设备授权都要分别满足。

本次 B 放行指定来源的 ICMP 后 ping 恢复，但 SSH 端口仍超时；A 则能完成 SSH 握手，
却因域账户解析失败而中断，换用已授权的本地账户后登录成功。
这些是不同阶段的故障，不能仅凭 ping 或一次 SSH 失败给整条网络下结论；
详细证据见 [Windows SSH 登录排障](WindowsSSH登录排障.md)。

### 服务前提与消息流

- **Orca Server 连接要求目标设备已经运行 Orca Server**，可以由桌面应用提供，
  也可以通过 `orca serve` 无窗口运行。它提供多端 Agent 会话的消息转发、状态共享和操作入口。
  目标设备收到 Orca 请求后，由本机 Orca、终端或 Agent 执行操作，再把结果传回客户端。
- **SSH 连接要求目标设备已经运行 `sshd`**。SSH 客户端把命令或交互终端输入发送给 `sshd`，
  `sshd` 在认证后的系统账户身份下启动 shell 或命令，并传回输出；目标端不需要运行 Orca Server。

```text
Orca 服务连接：客户端 Orca → 目标 Orca Server → 本地终端／Agent → 执行操作、传回会话消息和状态
SSH 连接：    SSH 客户端  → 目标 sshd        → 登录账户的 shell → 执行命令、传回输出
```

简记为：**Orca Server 提供多端 Agent 会话的消息转发；sshd 提供远程命令／终端输入的传递和执行。**
两者的实际操作都在目标设备上执行；Orca 的终端也能执行系统命令。
Orca Server 连接不要求先通过 SSH 登录；Orca 应用内的 SSH 功能则走 `sshd` 这条路径。
[官方 Orca 服务说明](https://orca.dev/docs/remote-servers)、
[微软 OpenSSH 服务说明](https://learn.microsoft.com/en-us/windows-server/administration/openssh/openssh_install_firstuse)。

### 应用授权与系统账户认证

两种入口都在 Orca 中，但授权的对象不同：

- **Orca Server 连接验证应用访问授权。** 目标 Orca 已经以某个系统用户身份运行，
  文件和进程访问权限来自这个用户。远端客户端通过配对授权发送操作请求、接收状态和结果，
  多端共享服务端的项目、工作区、终端和 Agent 会话，不必另行登录目标机器的 SSH 或域账户。
  本地执行的实际能力受 Orca 授权范围及运行进程所属系统用户的权限限制。
- **SSH 连接验证系统账户登录资格。** 客户端向目标 `sshd` 证明自己有权使用指定系统账户，
  认证通过后以该账户身份执行命令。Orca 的 SSH 功能利用这条连接管理远端工作区和 Agent。
  账户可以是本地账户或域账户，认证受该账户适用的系统及企业策略约束。
  [官方 SSH 连接说明](https://orca.dev/docs/ssh)。

### 应用服务、配对授权和 Relay 账号分开理解

这里的“Orca 服务端”是运行在 descfly 或 Windows 上、实际保存和运行会话的 Orca，
不必是厂商的云服务器。配对授权决定哪个客户端可以访问这个服务；
使用 Orca Relay 时还需要相应的 Orca 账号登录，中继负责连接转发。
直连不要求所有操作经过厂商云端，也不是只要应用账号相同就自动获得任意设备访问权。
[设备授权](https://orca.dev/docs/remote-servers#access-and-security)、[移动端配对与 Relay](https://orca.dev/docs/mobile#pairing)。

### 公司用户运行 Orca，本地用户通过 SSH 登录

2026-12-02 首轮检查时，descfly 通过已配对的 Orca 访问 `windows-server`（保存名 `windows-a`），
能读取工作区和 Codex 会话，但用公司账户 `smart-core0\tangyu` 的 SSH 登录失败。
后续已核实该账户属于 `smart-core.cn` 域，A 本机域控制器发现返回 `1355`；
SSH 服务在客户端提交公钥前，因无法解析该账户、生成登录令牌而中断。

现已改用非管理员本地账户 `codex-remote` 完成 SSH 密钥登录，descfly 执行
`ssh windows-server whoami` 返回 `tangyu\codex-remote`，退出码为 `0`。
可用配置、服务器日志证据、项目目录授权和 B 的独立防火墙案例见
[Windows SSH 登录排障](WindowsSSH登录排障.md)。

- Orca 服务仍以已登录的公司用户身份运行，操作受这个用户的权限和企业策略约束。
- 新 SSH 连接以本地账户 `codex-remote` 身份运行，项目访问来自另外授予的目录 ACL。
- 两种入口既有不同的接入授权，本次还使用了不同的系统执行身份；本地账户登录成功不代表原域账户已恢复。

排查时分别验证服务端口、SSH 主机指纹及账户认证、Orca 设备授权；使用 Relay 时再检查
目标 Server 的 Orca 账号登录。Orca 可直连，也可使用支持的 Relay 路径；经过中继不等于认证更弱，
也不能据此推断每条操作会被厂商审查。[隐私说明](https://orca.dev/privacy)

新建 Windows 本地账户是另一个身份，能否接管原公司账户的桌面和 Agent 需要另行验证。
配对链接、二维码、密码和私钥均不提交到经验文档或仓库。

## 部署与恢复

安装／更新 `work` 桥接脚本时，在 Docker Host 上运行，无需 sudo：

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
