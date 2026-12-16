# Bparse - B站视频下载与缓存转换

Bparse 是一个 Windows 桌面工具，包含两个功能：

1. **链接下载**：粘贴 B 站视频链接、分享短链或 BV/av 号 → 解析标题、UP 主、分P、清晰度 → 下载并输出 MP4。
   - 免登录支持公开视频，最高 720P；
   - 导入登录 Cookie 后支持账号可用的更高清晰度（1080P、1080P+、4K 等取决于账号权益）；
   - 支持充电专属视频：使用**已为对应 UP 主充电的账号 Cookie** 下载完整内容；没有完整权益时只能拿到官方试看片段，程序会明确提示并在文件名中标注“（试看）”。
2. **缓存转换**：把 B 站手机 APP 缓存的 `.m4s` 视频转换为 MP4，支持快速复制与 H.264 转码。

### 界面预览

![Bparse 链接下载页](docs/screenshots/main-link.png)

> **合规声明**
> 本项目仅用于个人学习、备份和格式转换，请遵守 B 站用户协议与版权法律法规，不要分享、传播或商用下载的内容。
> 本工具**不包含**绕过充电、付费、会员、DRM 或地区限制的技术手段。充电专属/付费内容仅通过用户自己账号的登录 Cookie 向 B 站官方接口请求，是否可下载完全取决于该账号本身是否拥有观看权益。

---

## 一、快速开始

运行 `dist/Bparse.exe`（或从源码执行 `python bparse_gui.py`），启动后默认进入「**链接下载**」页签，也可以通过顶部页签切换到「**缓存转换**」。

界面采用统一的自定义主题：渐变下载图标同时用作 EXE 图标、窗口图标和标题栏 Logo，页面使用浅色卡片布局、玫红主按钮与可折叠的日志视图。

### 链接下载步骤

1. 打开软件（默认即「**链接下载**」页签）。
2. 粘贴视频链接、`b23.tv` 分享短链，或直接输入 `BV...` / `av...`。
   - 支持普通投稿视频以及带 `?p=2` 的分P链接；也支持从分享文案中自动提取短链。
3. 点击「**解析链接**」，查看标题、UP 主、时长、分P数量和充电专属提示。
4. 选择分P、目标清晰度和保存目录。
5. 点击「**加入下载队列**」，任务会自动按顺序下载。
   - 队列中可「取消当前任务」「重试所选任务」「清除已结束」。
   - 更换登录 Cookie 后，重试失败/已取消/仅试看的任务会使用新的 Cookie。
6. 下载完成后，在队列中可看到实际清晰度、文件大小；底部点击「**显示日志**」可查看输出路径与运行日志（队列区域会切换为日志视图，点击「**返回队列**」切回）。

### 清晰度与通道说明

| 场景 | 使用的通道 | 清晰度 |
|---|---|---|
| 免登录 | HTML5 单文件 MP4 | 最高 720P（已实测） |
| 已配置有效登录 Cookie | DASH 音视频分离流，FFmpeg 无损合并 | 自动请求账号最高可用清晰度；1080P/1080P+/4K/8K、HDR、杜比等以账号权益和 B 站实际下发为准 |
| 免登录访问充电专属 | 官方下发的试看片段 | 仅试看片段，名称带“（试看）” |
| 已登录但没有对应充电权益 | 官方下发的试看片段 | 仅试看片段，弹窗与日志提示 |
| 已为对应 UP 主充电的账号 | DASH（或接口返回的完整流） | 完整内容，以 B 站接口实际下发为准 |

- 「自动（最高可用）」会请求最高档位，B 站按账号权益自动下调到实际可用清晰度。
- 选择 DASH 时如果同一清晰度提供多种编码，优先选择 H.264/AVC，其次 HEVC、AV1。
- 当 DASH 接口不可用时会自动回退到 HTML5/整段 MP4；免登录时 HTML5 失败也会尝试 DASH 兜底。
- 免登录时 DASH 通道通常低于 720P，因此默认优先 HTML5。

### 登录 Cookie 与充电专属视频

没有登录态时，程序以游客身份请求官方接口，充电专属视频只能得到官方下发的试看片段。要下载完整版，需要一个**已经为对应 UP 主充电的 B 站账号**的登录 Cookie。

**获取 Cookie（Chrome / Edge）**

1. 在浏览器中登录自己的 B 站账号。
2. 按 `F12` 打开开发者工具，切换到「网络 / Network」。
3. 刷新页面或播放任意视频，在请求列表里点一个 `api.bilibili.com` 请求。
4. 在「请求标头 / Request Headers」中找到 `Cookie`，复制整行内容（关键是包含 `SESSDATA=...`，通常还有 `bili_jct`、`DedeUserID`、`buvid3` 等）。

**在软件中保存**

1. 点击「链接下载」页右上角的「**登录 Cookie**」按钮。
2. 粘贴 Cookie（或点「从文件导入...」选择已有 Cookie 文本），点击「**保存并校验**」。
   - 程序会在后台调用 B 站 `nav` 接口校验登录态；
   - 校验通过后才会保存，并提示当前登录的账号名；
   - 未包含 `SESSDATA`、Cookie 无效或已过期时，会弹窗提示且**不保存**，对话框保持打开便于修改；
   - 网络异常导致无法校验时也会提示，不会保存未经验证的 Cookie。
3. 也可以手动把浏览器 Cookie 头或 Netscape 格式的 `cookie.txt` 放到 `Bparse.exe` 同目录；源码运行时放在项目根目录。
4. 已保存的 Cookie 会在对话框中**回显**，可以直接修改后重新「保存并校验」。Cookie 对话框会显示当前保存位置；点击「清除已保存 Cookie」可移除本机保存的 Cookie。

**说明与安全**

- Cookie 保存前会调用 `nav` 接口校验，保存成功后日志会记录登录账号名；重启程序后按钮显示「已配置」只表示本地检测到了 `SESSDATA`，真正解析/下载前仍会校验登录态，失效时在日志中提示并按免登录方式继续。
- Cookie 只保存在本机，不会上传；配置项（`~/.bparse_config.json`）只记录保存目录、清晰度、`cookie_file` 路径等，不保存 Cookie 内容。
- Cookie 相当于登录凭证，且会在 Cookie 设置窗口中明文回显，请勿发给他人，也不要在公用电脑或录屏/共享屏幕时暴露。Cookie 过期后重新复制即可。
- 下载 CDN 流时请求只带 UA 与 Referer，**不会**携带 Cookie；Cookie 仅用于向 `api.bilibili.com` 请求视频信息和播放地址。
- 没有充电权益时，程序不会也不应该伪造权益；识别的试看片段会保留为带“（试看）”后缀的文件，并弹窗说明。配置有效 Cookie 后，在队列中选中该任务点「重试所选任务」即可重新下载完整版。

### 链接支持范围

- 支持：`bilibili.com/video/BV...`、`bilibili.com/video/av...`、`m.bilibili.com` 视频链接、`b23.tv` / `bili2233.cn` 分享短链、分享文案中的短链、`?p=N` 指定分P。
- 暂不支持：番剧、影视、课程等 PGC/付费内容链接（`/bangumi/`、`/cheese/`）；合集/列表整季批量、弹幕与字幕导出。
- 队列一次添加一个分P；解析多个链接后可依次加入队列。目前任务顺序执行，单个任务内的视频流和音频流也按顺序下载（不并发）。

### 常见问题

- **下载失败**：程序会对每个流做重试，并支持主/备 CDN 地址切换；错误会显示在队列状态和日志里。常见原因包括网络不稳定、区域限制、接口风控、Cookie 失效等。
- **提示“仅获取到试看片段”**：说明当前账号没有完整观看权益或未提供登录 Cookie，文件已保存但带“（试看）”后缀。配置已充电账号的 Cookie 后重试。
- **找不到 FFmpeg**：源码运行优先使用项目里的 FFmpeg 目录，其次使用 PATH；打包版本已内置 `ffmpeg.exe` / `ffprobe.exe`。
- **窗口较小**：窗口会按当前屏幕自动调整初始大小，可手动最大化或拖动调整。
- **界面图标**：应用图标与标题栏 Logo 由 `assets/` 提供；源码运行时自动加载项目内图标，打包版本会一并内置。

---

## 二、命令行使用（链接下载）

源码目录下提供了命令行入口，适合脚本调用或调试。

```powershell
# 查看帮助
python url_dl.py --help

# 只列出分P，不下载
python url_dl.py BV1xxxxxxxxxx --list-pages

# 下载指定分P，目标清晰度 720P
python url_dl.py "https://www.bilibili.com/video/BV1xxxxxxxxxx?p=2" --qn 64 --out-dir downloads

# 使用登录 Cookie（下载 1080P 或充电专属完整内容）
python url_dl.py "https://www.bilibili.com/video/BV1xxxxxxxxxx" --qn 80 --cookie-file cookie.txt

# 分享短链 + 指定分P + 自动最高清晰度（默认 qn=127）
python url_dl.py "https://b23.tv/xxxxxx" --page 2
```

| 参数 | 说明 |
|---|---|
| `url` | 视频链接、分享短链、BV 号或 av 号 |
| `--cookie-file PATH` | Cookie 文件；不指定时读取程序/项目目录下的 `cookie.txt`（存在时） |
| `--qn N` | 目标清晰度，默认 `127`（自动最高）；常用 `80`=1080P、`64`=720P、`32`=480P、`16`=360P |
| `--page N` | 分P序号；默认使用链接中的 `?p=`，没有则为 P1 |
| `--out-dir DIR` | 输出目录，默认 `downloads` |
| `--list-pages` | 只列出分P |

- 免登录时 `--qn 80` 实际最高仍为 720P，程序会显示实际清晰度。
- 试看片段会以警告形式输出到 stderr，文件名带“（试看）”；普通完成返回 0，错误返回 1，显式指定的 Cookie 文件不存在返回 2，Ctrl+C 中断返回 130。

---

## 三、缓存转换功能

将 B 站 APP 缓存的 `.m4s` 视频转换为 MP4：

1. 在「缓存转换」页选择缓存目录（手机路径通常为 `Android/data/tv.danmaku.bili/download`）。
2. 选择导出目录和转换模式：
   - **快速复制**：直接复制音视频流，速度快、文件小，需要播放器支持 AV1 等源编码；
   - **转码 H.264**：重新编码为 H.264，兼容性更好，速度较慢。
3. 点击「扫描缓存」，勾选视频，再点击「开始转换」。
   - 底部「显示日志」可切换到转换日志视图，点击「返回列表」回到视频列表。

B 站缓存目录结构示例：

```
download/
├─ 114115620115763/
│  └─ c_28725153677/
│     ├─ entry.json        # 视频信息
│     └─ 80/
│        ├─ video.m4s      # 视频流
│        ├─ audio.m4s      # 音频流
│        └─ index.json
└─ ...
```

---

## 四、从源码运行

环境要求：Windows 10/11、Python 3.8+（含 Tkinter）、FFmpeg/ffprobe。项目已自带 Windows 版 FFmpeg（`ffmpeg-8.1.2-essentials_build/bin`），源码运行时优先使用它。

```powershell
# 运行 GUI
python bparse_gui.py

# 运行链接下载 CLI
python url_dl.py "https://www.bilibili.com/video/BVxxxxxxxxxx"

# 运行测试（离线，使用本地 HTTP 服务与模拟的 B 站响应，不访问真实账号）
python -m unittest discover -s tests -v
```

运行本身不需要安装第三方 Python 包；`requirements.txt` 仅作说明。打包/开发依赖见 `requirements-dev.txt`。

- GUI 自检（打包后也可用，校验 Tk、模块和内置 FFmpeg）：`python bparse_gui.py --self-test`，退出码 0 表示通过。

---

## 五、打包为 EXE

```powershell
python -m pip install -r requirements-dev.txt
.\build.ps1
```

`build.ps1` 会调用 PyInstaller，以 `--onefile --windowed` 方式打包 `bparse_gui.py`，并把项目内 FFmpeg 的 `ffmpeg.exe`、`ffprobe.exe` 以及 `assets/` 下的图标资源一起内置，同时通过 `--icon` 写入 EXE 图标。生成文件位于 `dist\Bparse.exe`。

打包后自检：

```powershell
.\dist\Bparse.exe --self-test
echo $LASTEXITCODE
```

`dist/` 与 `build/`、`*.spec` 属于构建产物，已在 `.gitignore` 中忽略；如需分发，复制 `dist\Bparse.exe` 即可。首次运行无需安装 Python 或 FFmpeg。

如需重新生成图标（已提交的 `assets/` 可直接使用，无需执行）：

```powershell
python tools/generate_icon.py
```

该脚本需要 Pillow 与 numpy（均已列入 `requirements-dev.txt`）。

---

## 六、项目结构

```
Bparse/
├─ bparse_gui.py              # 主窗口：缓存转换 + 链接下载页签
├─ link_download_gui.py       # 链接下载页签：解析、Cookie 对话框、任务队列
├─ ui_theme.py                # 统一配色、字体与 ttk 样式
├─ url_dl.py                  # 链接下载命令行入口
├─ downloader.py              # 流下载：Range 续传、重试、主备 CDN、取消
├─ bilibili/
│  ├─ client.py               # B 站请求、Cookie 规范化/登录校验、view/playurl
│  ├─ url_parser.py           # BV/av/短链/分P 链接解析
│  ├─ download.py             # 下载共享核心：通道选择、合并、试看识别
│  ├─ media.py                # FFmpeg 合并/拼接/时长探测
│  └─ paths.py                # 程序目录、内置 FFmpeg、默认路径
├─ tests/                     # unittest 离线测试
├─ assets/                    # 应用图标（.ico 与多尺寸 PNG）
├─ tools/generate_icon.py     # 图标生成脚本（Pillow + numpy）
├─ docs/PLAN-链接下载.md      # 功能方案与实现记录
├─ build.ps1                  # PyInstaller 打包脚本
├─ requirements.txt           # 运行无第三方依赖
├─ requirements-dev.txt       # 打包依赖
├─ ffmpeg-8.1.2-essentials_build/
└─ dist/Bparse.exe            # 构建产物（不纳入 git）
```

## 七、技术栈

- 语言：Python 3.8+
- 界面：Tkinter / ttk（clam 主题 + 自定义配色、字体与控件样式）
- 网络：标准库 `urllib`（B 站 API、CDN 下载）
- 视频处理：FFmpeg（无损复制合并/拼接、ffprobe 时长校验）
- 打包：PyInstaller
- 测试：unittest

## 八、已知限制

- B 站接口和风控策略可能变化；若 `playurl` 失败，请更新到新版本或检查日志。
- 清晰度、4K/8K/HDR/杜比、充电专属完整内容最终由 B 站服务端决定，程序只展示实际获取到的结果。
- Cookie 登录态可能过期，需要重新导入。
- 不实现任何绕过权益、破解、DRM 或区域限制的手段。
- 主要针对 Windows 10/11；其他平台需自行准备 FFmpeg 并调整打包配置。

## License

MIT
