# 公网上线部署指南（推荐方案：宿主机 nginx + Docker 后端）

架构：

```
公网用户 ── HTTPS ──> 宿主机 nginx (80/443)
                          │ 反代
                          ▼
               后端容器 127.0.0.1:8000 (FastAPI + 托管前端 dist)
```

- 后端容器只监听本机 `127.0.0.1:8000`，公网进不来；真正的入口是宿主机 nginx（负责域名、HTTPS、缓存、SSE 等）。
- 前端构建产物已由后端直接托管（单端口模式），nginx 只需反向代理，无需静态目录和 SPA 回退。
- 限流按真实用户 IP 计算：nginx 透传 `X-Forwarded-For`，uvicorn 信任来自 127.0.0.1 的转发头（`FORWARDED_ALLOW_IPS` 已配置）。

## 零、快速部署（脚本，推荐）

> 项目已提供一键脚本（`deploy/*.sh`，目标服务器 Ubuntu 22.04/24.04）。
> 在项目根目录（如 `/opt/ai-literature-compare`）按序执行即可。

```bash
# 1. 服务器初始化：Docker + compose / nginx / certbot / git / 防火墙 / 自动安全更新 / Swap（内存 <4G 时自动创建 4G swapfile）
sudo bash deploy/server-init.sh

# 2. 一键部署：首次会从 .env.example 生成 .env，按提示填写后重新运行一次
sudo bash deploy/deploy.sh

# 3. 上线前环境校验：检查必填项缺失、MOCK=1、支付宝沙箱网关等风险
sudo bash deploy/check-env.sh

# 4. 域名 + HTTPS：自动完成「临时 HTTP 配置 -> certbot 签发证书 -> 安装正式 HTTPS 配置」
sudo bash deploy/setup-nginx.sh litlens.cn

# 5. 冒烟检查（无参数查本地后端；也可传公网域名查 nginx + HTTPS 链路）
sudo bash deploy/verify.sh
sudo bash deploy/verify.sh https://litlens.cn

# 5.1 百度主动推送（可选，SEO）：把 sitemap 里的公开页 URL 推给百度「普通收录」，加快收录
#     先在 .env 配置 BAIDU_PUSH_TOKEN（百度搜索资源平台 -> 普通收录 -> API 提交）；update.sh 部署成功后会自带这一步
sudo bash deploy/baidu-push.sh --dry-run   # 先看会推哪些 URL
sudo bash deploy/baidu-push.sh

# 6. 备份（SQLite + PDF + Chroma）与升级
sudo bash deploy/backup.sh /path/to/backups
sudo bash deploy/update.sh   # ★ 优雅升级（推荐）：备份+构建+切换+健康检查+自动回滚
sudo bash deploy/deploy.sh   # 简单升级（旧方式）：git pull + 重建容器
```

> 详细配置项与逐项核对见 `docs/配置核对表-2026-08-26.md`，整体上线流程见 `docs/上线准备文档-2026-08-26.md`。
> 若不想用脚本，可参考下方「一~六」手动步骤（与脚本等价，作排障参考）。
---

## 优雅更新（推荐，升级不影响体验）

> 详细运维命令见 **docs/服务器运维手册.md**。

架构保证「升级尽量不打扰用户」：

- `update.sh` 先构建新镜像（**构建期间老容器继续服务**），再切换容器；
- 容器切换只有几秒窗口，窗口期间 nginx 自动显示友好维护页（`deploy/maintenance.html`，已由 `setup-nginx.sh` 安装）而非 502；
- 切换后自动健康检查，**失败自动回滚**到上一个镜像（`ai-literature-compare-app:previous`）。
- 健康检查通过后会执行 `deploy/baidu-push.sh`，把公开页 URL 主动推送给百度（SEO）；未配置 `BAIDU_PUSH_TOKEN` 或加 `--no-baidu-push` 时自动跳过，**推送失败不影响部署结果**。

```bash
# 本地：提交并推送
git add -A && git commit -m "feat: ..." && git push origin main

# 服务器：一条命令优雅更新
cd /opt/ai-literature-compare
sudo bash deploy/update.sh

# 可选参数
sudo bash deploy/update.sh --no-backup   # 跳过备份（不推荐）
sudo bash deploy/update.sh --no-build    # 跳过构建，仅切换
sudo bash deploy/update.sh --no-pull     # 跳过 git pull
sudo bash deploy/update.sh --no-baidu-push  # 跳过部署成功后的百度主动推送
```

- 手动回滚：`APP_IMAGE_TAG=previous sudo docker compose up -d --no-deps --force-recreate app`
- 已上线服务器补装维护页（无需重新签证书）：见 `docs/服务器运维手册.md` 第十一节。

## 前置条件

- 一台云服务器（建议 Ubuntu 22.04/24.04），公网 IP
- 一个域名，DNS 的 A 记录指向服务器 IP
- 服务器内存建议 >= 2GB（Chroma 向量库 + LLM 调用）
- 收费功能需完成 ICP/公安备案（经营性），并准备微信/支付宝支付资质

## 一、服务器初始化（手动）

```bash
# 安装 Docker + compose 插件
curl -fsSL https://get.docker.com | sh
sudo systemctl enable --now docker

# 安装 git / nginx / certbot
sudo apt update
sudo apt install -y git nginx certbot

# 防火墙只开 SSH / 80 / 443
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable

# 建议：自动安全更新
sudo apt install -y unattended-upgrades
```

## 二、上传代码并配置

```bash
# 把项目代码放到服务器，例如 /opt/ai-literature-compare
cd /opt/ai-literature-compare

# 编辑 .env，填入真实配置（参考 docs/配置核对表-2026-08-26.md）
nano .env

# 首次启动后端容器（自动构建前端 + 后端）
docker compose up -d --build

# 检查后端是否正常（本机 8000）
curl http://127.0.0.1:8000/api/health
```

> 镜像构建时 Dockerfile 会自动执行 `npm run build` 生成 `frontend/dist`，后端启动后 `/` 直接返回页面。

**内网管理后台（方案2：独立内网入口，无需 admin 用户）**

管理后台已从公共端迁出：公共端不再有 admin 角色，也无需再设置 admin 用户。管理端由内网 nginx 入口提供，鉴权独立于用户表（HTTP Basic Auth + `X-Admin-Key` 请求头，密钥由 nginx 注入，浏览器不可见）。

```bash
# 1. 先完成一次公共部署（上面的步骤）
# 2. 安装内网管理后台（自动生成 ADMIN_API_KEY、创建 Basic Auth 口令、安装内网 nginx 配置）
sudo bash deploy/setup-admin.sh
```

- 内网访问：`http://<内网IP>:8081/admin.html`，输入 nginx 口令登录。
- 内网白名单按需调整：编辑 `/etc/nginx/conf.d/ai-literature-admin.conf` 中的 `allow` 行，然后 `sudo nginx -t && sudo systemctl reload nginx`。
- 公共端 `/admin.html` 已被 nginx 屏蔽（返回 404），`/api/admin/*` 在公共端一律返回 403。
- 若需重置管理口令：删除 `/etc/nginx/.admin_htpasswd` 后重跑 `setup-admin.sh`。

## 三、申请 HTTPS 证书

```bash
# 申请证书（webroot 方式，nginx 上的 ACME 目录已预留）
sudo mkdir -p /var/www/certbot
sudo certbot certonly --webroot -w /var/www/certbot -d your-domain.com --deploy-hook "systemctl reload nginx"

# 证书生成到 /etc/letsencrypt/live/your-domain.com/
```

> 若 certbot 提示找不到域名解析，先去 DNS 服务商确认 A 记录已生效再重试。

## 四、配置 nginx

```bash
# 复制本项目提供的 nginx 配置，替换成真实域名后启用
sudo cp deploy/nginx.conf /etc/nginx/conf.d/ai-literature.conf
sudo sed -i 's/your-domain.com/你的域名/g' /etc/nginx/conf.d/ai-literature.conf

# 校验并重载
sudo nginx -t
sudo systemctl reload nginx
```

> 注意：必须先完成第三步申请证书，否则 HTTPS server 块会因证书文件不存在导致 `nginx -t` 失败。

打开 `https://你的域名` 应看到登录页，注册/登录、上传、抽取、对比、对话、升级支付都走通即可。

## 五、证书自动续期

certbot 默认通过 systemd timer 自动续期；续期成功后通过 deploy-hook 自动 `systemctl reload nginx` 让新证书立即生效（`deploy/setup-nginx.sh` 已内置该 hook；手工申请证书时加上 `--deploy-hook "systemctl reload nginx"` 即可）。

```bash
# 测试续期是否正常
sudo certbot renew --dry-run
```

## 六、日常维护

```bash
# 查看容器状态 / 日志
docker compose ps
docker compose logs -f app

# 升级：拉代码后重建
git pull
docker compose up -d --build

# 数据都在 ./data（SQLite + PDF + Chroma），备份这个目录即可
tar czf backup-$(date +%F).tar.gz data
```

## 安全注意事项

- 容器只暴露 `127.0.0.1:8000`，公网只能通过 443 进入；不要再把 8000 开成公网端口。
- `.env` 包含真实密钥，别提交到 git；服务器上注意文件权限（`chmod 600 .env`）。
- `docker-compose.yml` 已配置 `FORWARDED_ALLOW_IPS=127.0.0.1`，确保限流按真实 IP 生效。
- 建议开启服务器自动安全更新：`sudo apt install unattended-upgrades`。
- 上线前运行 `sudo bash deploy/check-env.sh` 核对配置，避免模拟模式/沙箱网关误上线。

## 备选方案：全 Docker（nginx 也进容器）

如果需要“一键 Docker”，可以把 nginx 也做成 compose 服务（`deploy/nginx.conf` 的 `proxy_pass` 改成 `http://app:8000`，
并为 nginx 容器挂载证书目录）。但证书申请/续期需要额外处理（certbot 容器或宿主机挂载），通常比宿主机 nginx 方案复杂，
因此这里以宿主机 nginx 为主推荐方案。
