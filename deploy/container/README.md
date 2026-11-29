# 通用 Pterodactyl / Docker 部署

本方案不绑定 Nodaroo 或任何特定主机名、端口、面板变量名。Pterodactyl 类容器和普通 Docker 均可使用；容器必须允许长期运行 Python 前台进程并将 Web 流量转发到容器监听端口。

## Pterodactyl / Python runtime / User-upload files

将仓库文件上传到服务器根目录，选择 Python 3.12（或项目支持版本）。Startup 建议：

- App file：`container_entrypoint.py`
- Requirements file：`requirements.txt`
- Git repository / auto-update：若用手动上传，留空/关闭
- User-upload-files：按所选 Egg 定义设置；如果该开关会跳过依赖安装，则必须关闭，或在 Egg 的 package 配置中单独安装 `requirements.txt`

入口会按 `PORT` → `SERVER_PORT` → `BILIBOT_PORT` → `8765` 选择端口，默认绑定 `0.0.0.0`。可通过 `BILIBOT_HOST` 覆盖监听地址。平台分配端口时，应把真实的端口传入 `PORT`（优先）或 `SERVER_PORT`；若变量名不同，在平台启动命令中显式设置：

```sh
PORT=<平台分配的端口> python container_entrypoint.py
```

Console 若不是 shell，不要在里面输入 `pip install` 等命令；使用 Startup requirements-file 功能。`requirements.txt` 包含 `pure-protobuf`，它是随仓库的 `blivedm` 协议解码代码所需依赖。

首次启动会从 Hugging Face 检查/下载默认的 X-ASR zh-en 1920ms 模型到 `data/models/xasr/chunk-1920ms-model/`，总量约 587 MiB，逐个校验 SHA-256 / Git blob SHA-1 后才启动 Web 面板。下载会产生网络流量并占用存储，平台需允许 HTTPS 出站和足够的磁盘空间。容器重启后模型复用。设 `BILIBOT_AUTO_DOWNLOAD_XASR=0` 可关闭自动下载（但 ASR 将不能工作，直到手工放好该模型）。

首次启动还会创建私有 `.bilibot-panel/setup_token` 并打印一次性设密令牌。浏览器首次设密时同时输入令牌和至少 12 位的密码；成功后一次性令牌被删除。也可在平台的 Secret/Environment 设置 `BILIBOT_PANEL_SETUP_TOKEN` 为自行生成的高熵值；无需使用代理转发的来源 IP 来推断本机。若启动日志未能显示随机 token，可在平台管理的环境变量中设置该值。已初始化密码时不会再进入首次设密流程。

至少应持久化以下路径，避免重启/重新部署后配置、密码或模型消失：

- `/app/config.yaml`（可使用文件挂载或配置持久卷）
- `/app/.bilibot-panel/`
- `/app/data/`（包含扫码登录 Cookie 与 ASR 模型）
- `/app/logs/`

### HTTP / HTTPS 警告

应用自身是普通 HTTP 服务。只有平台确认入口会终止 TLS、提供 HTTPS 时，才适合在公网中输入密码。裸 HTTP 会明文传输登录密码和会话 Cookie；应用层密码不能替代 HTTPS。请使用 HTTPS、可信 VPN 或限制来源访问，不要将管理端口裸露在不可信网络。

## 普通 Docker

在仓库根目录构建：

```sh
docker build -f deploy/container/Dockerfile -t bilibot-live:container .
```

先准备好外部配置文件并 bind mount 到容器内；若不挂载配置文件，入口会在首次启动时从模板生成 `/app/config.yaml`：

```sh
cp config.example.yaml ./config.yaml
```

运行示例（持久化应用状态；把宿主机端口改成所需值，容器内端口由 `PORT` 决定）：

```sh
docker run -d --name bilibot-panel \
  -p 8765:8765 \
  -e PORT=8765 \
  -v "$(pwd)/config.yaml:/app/config.yaml" \
  -v bilibot-panel-auth:/app/.bilibot-panel \
  -v bilibot-data:/app/data \
  -v bilibot-logs:/app/logs \
  bilibot-live:container
```

第一次启动下载模型可能需要一些时间，查看 `docker logs -f bilibot-panel`，复制其中一次性令牌，然后经 HTTPS/受信访问方式打开面板。

> `config.yaml` 是文件，Docker named volume 的挂载更稳妥的做法是在宿主机先创建配置文件，然后用 `-v /path/to/config.yaml:/app/config.yaml` 挂载。

## 如何更新

普通容器：构建新镜像并重建容器，保留上述数据卷。Pterodactyl 手动上传：只覆盖需要更新的源码/依赖文件，然后重启；下载过的模型位于 `data/`，无须重新下载。不要清理 `.bilibot-panel` 或 `data/`，除非你确实要重置面板密码/删除模型。
