# descfly SSH 登录 Windows：域账户失败，改用本地账户成功

## 当前直接用 ssh windows-server

2026-12-02，descfly → Windows A（smartcore，`100.64.0.13`）已实测密钥登录成功：

```bash
ssh windows-server

# 不使用别名时
ssh -i ~/.ssh/id_ed25519_smartcore codex-remote@100.64.0.13
```

从 descfly 执行 `ssh windows-server whoami`，返回码为 `0`，输出：

```text
tangyu\codex-remote
```

这里 `tangyu` 是目标计算机的名称，不是本次登录的公司账户；SSH 用户是本地账户 `codex-remote`。
本次问题是 Windows SSH 登录：目标端运行 `sshd`，接收客户端命令或终端输入，并以登录账户身份执行，
不要求运行 Orca Server。Orca Server 则为多端 Agent 会话提供消息转发和状态共享。
服务前提、消息流和认证区别见 [Orca Server 与 SSH](Orca与work.md#服务前提与消息流)。

## 生效的身份、密钥和目录权限

- 本地账户：`codex-remote`，未加入管理员组。
- descfly 专用私钥：`~/.ssh/id_ed25519_smartcore`，只保留在发起连接的 descfly。
- 对应公钥已由 A 侧配置到该本地账户的授权密钥中；仓库不保存私钥、密码或配对凭据。
- A 侧交付记录：为该账户授予 `E:\文档分类` 及子目录、文件的完全控制权限，处理 **2279 项，无失败**；
  并用该账户验证项目内创建、读取、删除临时文件成功。
- descfly 侧独立验证：专用密钥登录及 `whoami` 成功，随后通过更新后的别名再次验证成功。

这个账户与原公司账户是不同的 Windows 身份。对项目目录的权限来自显式 ACL 授权，
不是继承公司账户身份，也不等于获得系统管理员权限或接管原桌面、现有 Agent 进程。

现役 `~/.ssh/config` 中的对应块：

```sshconfig
Host windows-server
    HostName 100.64.0.13
    Port 22
    User codex-remote
    IdentityFile ~/.ssh/id_ed25519_smartcore
    IdentitiesOnly yes
    PreferredAuthentications publickey
    PubkeyAuthentication yes
    PasswordAuthentication no
```

旧块使用 `smart-core0\tangyu`，且设置了 `PubkeyAuthentication no`；已替换为上述本地账户和专用密钥。
只给出 `-i` 不会自动取消配置文件中禁用公钥认证的设置，因此要核对最终生效配置：

```bash
ssh -G windows-server |
  grep -E '^(user|hostname|port|identityfile|identitiesonly|pubkeyauthentication|preferredauthentications) '
```

## A 的失败发生在 Windows 账户解析，不在网络或公钥核验

### 先排除了网络和主机公钥问题

- descfly 能连通 A 的 TCP `22`，收到 `OpenSSH_for_Windows_9.5` banner 并完成密钥交换。
- 首次测试停在严格主机校验，因为 descfly 尚未保存 A 的可信主机公钥。
- 通过已经认证的独立管理连接读取 A 本机的 SSH 主机公钥，核对与 SSH 握手指纹一致后，
  才将该公钥加入 descfly 的 `known_hosts`。没有关闭主机校验。

因此，早期的 `Host key verification failed` 不是账户或用户公钥认证失败。

### 原公司账户在提交公钥前就失败

核实 A 的实际状态：

```text
计算机名：TANGYU
PartOfDomain：True
域：smart-core.cn
whoami：smart-core0\tangyu
UPN：tangyu@smart-core.cn
```

原 SSH 用户名与 A 上的 `whoami` 完全一致。客户端连通后收到连接重置；
A 的 `C:\ProgramData\ssh\logs\sshd.log` 同时记录：

```text
lookup_principal_name: User principal name lookup failed ... 1355
get_user_token - unable to generate token
fatal: ga_init, unable to resolve user
```

A 本机执行：

```powershell
nltest /dsgetdc:smart-core.cn
```

也返回 `1355 ERROR_NO_SUCH_DOMAIN`。该错误表示指定域不存在或无法联系；
本次已确认机器加入该域，但检查时无法发现域控制器。
[微软错误码说明](https://learn.microsoft.com/en-us/windows/win32/debug/system-error-codes--1300-1699-)。

**这次 SSH 连接在客户端提交公钥前就中断，因此当时不能根据连接重置判断公钥配置是否正确。**
解决办法是另建普通本地账户并配置密钥和项目 ACL，没有修复或绕过原域账户认证。
原公司账户的域连接问题仍未解决；若必须用它登录，应单独恢复企业认可的域网络／DNS 条件。

Windows OpenSSH 支持本地和传统 AD 域账户的公钥认证，不能把本次故障概括为“域账户不支持 SSH 密钥”。
[微软密钥管理说明](https://learn.microsoft.com/en-us/windows-server/administration/openssh/openssh_keymanagement)。

## B 的 ping 问题是另一层：入站防火墙

Windows B 是 `100.64.0.12`，不要与 A 的 `.13` 混淆。
B 能主动访问 descfly `192.168.31.116`，但 descfly 主动 ping B 最初不通。
B 的 Beyond 网卡 `byc_tun` 被识别为 `Public`，Windows 防火墙启用。
`DefaultInboundAction = NotConfigured` 不代表允许所有入站；需要查看有效策略时使用：

```powershell
Get-NetFirewallProfile -PolicyStore ActiveStore |
    Select-Object Name, Enabled, DefaultInboundAction
```

默认查询返回持久存储区，`ActiveStore` 用于查看有效配置。
[微软查询说明](https://learn.microsoft.com/en-us/powershell/module/netsecurity/get-netfirewallprofile)。

B 在**管理员 PowerShell** 添加了以下限定规则；普通窗口第一次执行曾报“拒绝访问”：

```powershell
New-NetFirewallRule `
    -Name "Beyond-Ping-From-Descfly" `
    -DisplayName "Beyond ping from descfly" `
    -Direction Inbound -Action Allow `
    -Protocol ICMPv4 -IcmpType 8 `
    -InterfaceAlias "byc_tun" `
    -RemoteAddress 192.168.31.116 `
    -Profile Public
```

添加后 descfly → B 的 ping **4 次全部成功，平均约 22 ms**。
这确认该次 ping 故障由 Windows 入站防火墙规则解决，Beyond 的这条路径可达。
测试只允许指定来源的 ICMP，没有关闭防火墙，也没有把整张网卡改成 Private。

同轮测试 B 的 TCP `22`、`3389`、`6768` 仍超时；B 的服务查询没有返回 `sshd` 或 22 端口监听。
随后排查转向 A，**本记录没有 B 的 SSH 安装或登录成功证据**。
A 的域账户故障不能由 B 的 ping 结果解释，A 的修复也不能自动证明 B 已可登录。

需要撤销 B 的这条规则时：

```powershell
Remove-NetFirewallRule -Name "Beyond-Ping-From-Descfly"
```

## 以后按故障所在层处理

**内网穿透提供通信路径，协议放行、服务运行、身份认证和操作权限仍需分别成立。**
ping 用 ICMP 测试特定路径上的请求／应答，SSH 通常通过 TCP 建立远程登录会话。
测试结果同时反映两端的协议／服务配置和路径策略，而不只是隧道是否在线。
ping 没有系统账户认证；SSH 还需检查两端的握手与认证配置。
完整说明见 [内网穿透、协议通信和身份认证](Orca与work.md#内网穿透协议通信和身份认证分开判断)。

1. **ping 无应答或 TCP 连接超时**：查 Beyond 路由／访问策略、两端防火墙的出站和入站规则、
   目标端 ICMP 应答或服务监听状态。按具体协议和端口测试；ping 被拒绝不代表 TCP 22 一定不通，反之亦然。
2. **SSH 握手或主机公钥校验失败**：检查两端算法配置，从可信渠道核对主机身份；不要用关闭校验来跳过。
3. **账户解析或认证失败**：核对客户端实际生效的用户名、私钥和认证选项，同时查看服务端 `sshd`
   配置及日志，区分域发现、账户限制和用户公钥核验；不要把此阶段的失败当作网络路径不通。
4. **登录成功但文件操作失败**：查实际登录账户及项目目录 ACL，不要因此给账户管理员权限。

`private key is empty` 则先检查发起连接客户端的私钥配置，不是服务器域发现错误。
如果使用其他电脑连接 A，应使用该电脑自己的密钥并单独授权，不复制 descfly 的私钥。
