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
远端 Orca → Beyond → 官方 Host Orca
                        ↑
Host 的 work → orca-sync → 项目／终端登记
     └──────────────────→ Docker → 容器 tmux → Agent
```

本机官方服务端入口仍是 `ws://192.168.31.116:6768`；配对授权由 Orca 自己管理。
`work`／`orca-sync` 是本地 CLI，不是新的 HTTP API，也不新增网络端口或 tunnel。
Host 的 `orca-ide` 仍是官方 CLI。

桥接后的已有会话是共享终端，不会自动变成原生 Chat，Agent 状态列表也不一定显示它们。
不要仅以 `agent list` 判断是否接入；用终端标签或官方 `terminal list` 查看。
普通终端仍在 Host，进入 `work` 后才进入容器。

中文显示由 tmux `-u` 和 `C.UTF-8` 保证。新会话的初始 shell 也显式启用 UTF-8，
不会受到旧 tmux server 的 POSIX 环境影响；不修改已有 Agent 的环境。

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
