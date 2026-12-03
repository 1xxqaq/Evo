# 香港备用线路（server/relay）

有的国内网络按域名拦 evotracker.cn。Evo 连不上时改连 `*.cnevo.cn`，由阿里云香港的这台服务器原样转给 evotracker.cn 上对应的服务器（Cloudflare）。为什么这样做、用户定了什么，见 `docs/底座.md`「香港备用线路」。

## 服务器

- 阿里云轻量应用服务器，中国香港，**通用型**（BGP 中国优化线路，不是国际型），2 vCPU / 2 GiB / 40 GiB，Ubuntu 24.04，56 元 / 月、自动续费（2026-12-04 用户买的）
- 公网 IP `47.242.57.106`；域名 `cnevo.cn`（阿里云注册、阿里云解析，一条 A 记录：主机记录 `*` → 这个 IP）
- **只做转发**（用户定的）：不在上面跑别的东西
- 登录：只能用钥匙（密码登录关着），钥匙只在开发电脑上（`%USERPROFILE%\.ssh\evo_hk`，阿里云控制台里绑的公钥叫 `evo-hk`）

```powershell
ssh -i $HOME\.ssh\evo_hk root@47.242.57.106
```

## 转发什么

| 子域名 | 转给 |
|---|---|
| `account.cnevo.cn` | `account.evotracker.cn`（登录、云备份） |
| `pool.cnevo.cn` | `pool.evotracker.cn`（素材池） |
| `community.cnevo.cn` | `community.evotracker.cn`（方案分享） |
| `stats.cnevo.cn` | `stats.evotracker.cn`（地图轮换、全体玩家、猎杀线、训练赛积分、反馈版、发送日志、匿名统计） |
| `dl.cnevo.cn` | `dl.evotracker.cn` 上的 `notice.json`、`latest.json`、`esports.json`、`esports_test.json`、`finance.json`、`esports/logos/*`；别的（安装包、补丁包）回 404 |

别的子域名、直接用 IP 访问：没有证书，握手就失败，不转发。**以后新加连 evotracker.cn 的功能，在 `Caddyfile` 里加上它的子域名（或 dl 上的文件）再部署**（AGENTS.md 的规矩）。DNS 是 `*`，不用另加记录；Caddy 重新加载以后会自己给新的子域名申请证书。

每个转出去的请求带两个头：`X-Evo-Client-IP`（玩家的真实 IP）、`X-Evo-Relay`（口令）。玩家自己带了这两个头也会被换掉；`X-Forwarded-*` 去掉。Worker 那边认不认这两个头见 `docs/底座.md`（第 2 步）。

## 服务器上的文件

| 服务器上 | 仓库里 |
|---|---|
| `/etc/caddy/Caddyfile` | `server/relay/Caddyfile` |
| `/etc/systemd/system/caddy.service.d/relay.conf` | `server/relay/relay.conf` |
| `/etc/caddy/relay.env`（口令 `EVO_RELAY_SECRET=…`，64 位十六进制，只有 root 能读） | 不进仓库 |
| `/etc/caddy/Caddyfile.default`（装 Caddy 时自带的，留着备查） | — |

Caddy 是从它官方的软件源装的（`dl.cloudsmith.io/public/caddy/stable`），2026-12-04 装的是 2.11.9；系统自动装安全更新（unattended-upgrades），Caddy 跟着 `apt upgrade` 更新。证书是 Let's Encrypt 的，Caddy 自己续。

## 改了 Caddyfile 以后部署

在 `E:\Evo-Apex\Evo` 里（不用开 `.venv`）：

```powershell
scp -i $HOME\.ssh\evo_hk server\relay\Caddyfile root@47.242.57.106:/etc/caddy/Caddyfile
```

```powershell
ssh -i $HOME\.ssh\evo_hk root@47.242.57.106 "caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile && systemctl reload caddy && systemctl is-active caddy"
```

最后一行是 `Valid configuration` 和 `active` 就对了。改了 `relay.conf` 或口令要 `systemctl daemon-reload && systemctl restart caddy`（`reload` 不会重新读环境变量）。

## 查看

- 在不在跑：`systemctl status caddy`
- 出错记录（只记出错，不记每个请求）：`journalctl -u caddy -n 50 --no-pager`
- 从外面试：`curl -s https://account.cnevo.cn/v1/me` 回 `{"ok":false,"error":"signed_out"}`；`curl -sI https://dl.cnevo.cn/notice.json` 回 200；`curl -sI https://dl.cnevo.cn/Evo-0.8.1-win64.zip` 回 404

## 换口令

服务器上 `echo "EVO_RELAY_SECRET=$(openssl rand -hex 32)" > /etc/caddy/relay.env && chmod 600 /etc/caddy/relay.env && systemctl restart caddy`，再把新口令存进认它的几个 Worker（第 2 步做了以后才有；先存 Worker、再换这里，中间那几秒经香港来的请求会被当成同一个 IP）。口令不要打印到屏幕、不要写进仓库。
