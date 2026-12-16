# Bparse 链接下载功能 — 技术方案（v1）

> 分支：`feat/url-downloader`　日期：2026-12-16　状态：v1 已实现（见 §8）
> 目标：在现有「B站缓存 m4s 转换工具」基础上新增**视频链接下载**能力：
> 输入 B 站视频链接 →（免登录）解析 → 下载 → 合成/转换成本地 MP4；
> 并覆盖 UP 主充电视频的可下载范围。

---

## 1. 需求范围界定

| 项目 | 范围 |
|---|---|
| 输入 | BV/av 号、b23.tv 短链、带 `?p=` 分P参数的链接（一期先支持单 P / 指定 P） |
| 登录 | **免登录**为主（公开视频）；可选粘贴个人 Cookie 用于 1080P 与充电专属内容 |
| 输出 | 本地 MP4（复用现有 `快速复制 / H.264 转码` 双模式与内置 ffmpeg） |
| 充电 | 见 §4 专题分析 |
| 暂不做 | 批量合集/番剧整季下载、弹幕/字幕导出（列为后续迭代） |

## 2. 接口现状（已于 2026-12-16 实测，均为免登录、纯 HTTP）

| 接口 | 用途 | 实测结论 |
|---|---|---|
| `GET api.bilibili.com/x/web-interface/view?bvid=` | 取标题、cid、分P、充电标记 | ✅ 免登录可用；含 `is_upower_exclusive` / `is_upower_preview` / `rights` 字段 |
| `GET api.bilibili.com/x/player/playurl?bvid=&cid=&fnval=16` | 取 DASH 音视频分离流 | ✅ 免登录返回成功，但**视频上限 480P**（accept 列表里的 1080P 是登录后档位） |
| `GET api.bilibili.com/x/player/playurl?...&platform=html5&high_quality=1` | 取单文件 MP4 | ✅ 免登录可直接拿到 **720P MP4**（`durl`，含音轨，无需合并） |
| CDN 下载 | 下载 m4s/mp4 | 需带 `Referer: https://www.bilibili.com` 与桌面 UA；返回主/备多 CDN 地址 |

> 结论：**免登录 720P 已经可满足主流程**；`html5` 通道拿到的是现成 MP4，是最稳的兜底路径。

## 3. 总体架构（沿用现有技术栈）

保持 Python 3 + Tkinter + PyInstaller + 内置 ffmpeg 的既有形态，**不推倒重来**：

```
bparse_gui.py            # 现有 GUI，新增「链接下载」页签
bilibili/
  ├─ __init__.py
  ├─ url_parser.py       # 链接解析: BV/av/ep/b23.tv/?p= → (bvid, page)
  ├─ client.py           # 会话封装: UA/Referer/Cookie、buvid 风控初始化、wbi 签名(备用)
  ├─ playurl.py          # playurl 双通道: html5单文件mp4(首选) / DASH 分离流(备用)
  └─ error.py            # -352 风控 / -404 / 付费 / 网络等错误分类
downloader.py            # 分段下载器: Range 断点续传、重试、限速、进度回调、主备 CDN 切换
merge.py                 # DASH 场景 ffmpeg -c copy 合并；html5 场景直接落盘(复用转码模式可选)
```

下载管线（单视频）：

```
链接 → 解析 bvid/cid → playurl(择通道)
  ├─ 命中 durl(mp4):   单流下载 → [可选转码] → 完成
  └─ 命中 dash:        video/audio 并发下载 → ffmpeg 合并 → 完成
```

GUI 交互：输入框 + 「解析」按钮展示标题/UP主/时长/分P列表 → 选清晰度 → 加入任务队列（并行 1~2 个任务，任务内音视频并发）→ 进度条/日志复用现有队列机制。

## 4. 充电视频专题分析（关键点）

B 站「充电」相关视频分三类，**能力边界完全不同**：

| 类型 | view 接口特征 | 免登录可下载？ | 处理方式 |
|---|---|---|---|
| ① UP 主开通充电，但视频本身公开 | `is_upower_exclusive=false` | ✅ 可以 | 走普通免登录流程，**无需特殊处理**（这就是"普通充电视频"的主体） |
| ② 充电专属视频（付费可看） | `is_upower_exclusive=true` | ❌ 不可以 | 服务端强校验充电权益，匿名请求只能拿到试看片段或直接拒绝 |
| ③ 付费课程/大会员专享 | `rights.ugc_pay` 等 | ❌ 不可以 | 同上 |

**方案立场：不实现任何绕过付费墙的手段。** 对类型②③提供「合规通道」：
- 设置页可粘贴**用户自己已登录且已充电/已付费**账号的 Cookie（仅存本地 `~/.bparse_config.json`，不上传）；
- 带该 Cookie 请求 playurl，服务端验证权益通过后正常下发流地址，下载逻辑与普通视频一致；
- 未提供 Cookie 或权益不足时，UI 明确提示原因（检测到充电专属视频 → 需登录已充电账号），不静默失败。

> 备注：1080P 及以上清晰度同样依赖登录态（1080P 普通账号、1080P+/4K 大会员），与上面共用同一 Cookie 机制，属于"一次实现、两处受益"。

## 5. 技术难点评估与对策（按风险排序）

| # | 难点 | 现状/风险 | 对策 |
|---|---|---|---|
| 1 | **免登录清晰度上限** | 匿名 DASH 仅 480P；720P 靠 html5 单文件通道 | 首选 html5 通道；DASH 通道仅作备份/多音轨场景；清晰度上限如实展示，不虚标 |
| 2 | **风控（-352）** | 无 buvid3 的裸请求可能被风控（本次实测未触发，但策略会变） | 启动时调 `x/frontend/finger/spi` 申请 buvid3/buvid4 并随请求携带；遇 -352 自动重建指纹重试 |
| 3 | **WBI 签名** | 部分接口（如 `wbi/playurl`）要求 wts/w_rid 签名 | `client.py` 内置签名器：nav 接口取 img/sub key → mixin 重排 → 参数排序 MD5；key 缓存定期刷新。当前非 wbi 端点仍可用，签名器作为接口升级后的保险 |
| 4 | **CDN 下载 403/证书问题** | baseUrl 可能是 `*.mcdn.bilivideo.cn:8082` 等边缘节点，TLS/连通性不稳 | 强制 Referer+UA；主地址失败按序切 `backupUrl`；对 mcdn 域名可回退到官方 `upos-sz-*.bilivideo.com` 备源 |
| 5 | **DASH 音视频合并** | 两路 m4s 需合成 MP4 | 复用现有 ffmpeg：`-c copy -movflags +faststart`（秒级）；HEVC/AV1 源在「兼容模式」下走现有 H.264 转码逻辑 |
| 6 | **大文件可靠性** | 视频可达数 GB | HTTP Range 断点续传、分片重试（指数退避）、MD5 级完整性用 `timelength`/文件大小校验、磁盘空间预检 |
| 7 | **接口漂移** | B 站接口/风控策略频繁变化 | 所有端点集中配置 + 错误分类上报日志；html5 兜底通道与 DASH 通道互为备份 |
| 8 | **打包体积与合规** | PyInstaller + ffmpeg 约 100MB | 维持现状；README 与 UI 内加免责声明（仅个人学习/备份，尊重版权与付费机制） |

**总体判断**：无硬性技术障碍。最不确定的是 #1（清晰度上限）与 #2/#3（风控演进），两者都有已验证的兜底路径，属于"持续适配"型风险而非"做不出"型风险。

## 6. 里程碑

| 阶段 | 内容 | 预估 |
|---|---|---|
| M1 | `url_parser` + `client`(buvid/UA) + html5 通道下载落盘 | 0.5 天 |
| M2 | DASH 通道 + ffmpeg 合并 + 转码模式复用 | 0.5 天 |
| M3 | GUI 集成：新页签、任务队列、进度/日志、失败重试 | 1 天 |
| M4 | Cookie 支持（1080P / 充电专属合规通道）+ 充电视频识别提示 | 0.5 天 |
| M5 | PyInstaller 打包回归 + 真机实测（普通视频/多P/短链/充电提示） | 0.5 天 |

## 7. 决策记录（2026-12-16 评审）

1. **充电专属视频**：不实现任何免登录/绕过付费墙手段（服务端强校验充电权益，匿名请求仅返回试看片段，技术上也不存在合法免登录通道）。提供 §4 的「用户自备 Cookie 合规通道」：已充电账号粘贴 Cookie 后可下载自己有权限观看的充电专属内容；无 Cookie 时 UI 明确提示原因。
2. **1080P/大会员清晰度**：与 #1 共用同一 Cookie 机制，一并实现。
3. **UI**：维持 Tkinter，新增「链接下载」页签；更现代的界面留作后续迭代。

## 8. 实现记录（v1.1，2026-12-16）

§1–§7 为方案设计，落地时根据实测做了以下收敛：

- **认证方式**：移除扫码登录，统一由用户自己的 Cookie 提供登录态（GUI 的「登录 Cookie」对话框保存到程序目录 `cookie.txt`，CLI 用 `--cookie-file`）。不保存 Cookie 内容到配置 JSON；下载 CDN 时不携带 Cookie。
- **文件组织**：没有单独拆 `playurl.py` / `error.py` / `merge.py`，而是集中到 `bilibili/client.py`、`bilibili/media.py`、`bilibili/download.py`；`downloader.py` 保留为顶层流下载器；GUI 页签在 `link_download_gui.py`，主程序 `bparse_gui.py` 用 Notebook 挂载两个页签。
- **通道策略**：免登录优先 HTML5 整段 MP4（实测最高 720P，DASH 匿名只有 480P）；带 Cookie 优先 DASH（`fnval=4048&fourk=1`），同一清晰度优先 AVC → HEVC → AV1，失败时按通道互为兜底；结果展示服务端实际下发的清晰度，不虚标。
- **登录校验**：存在 `SESSDATA` 时在下载前调用 `nav` 校验；过期则记录日志并按免登录通道处理。配置页按钮的「已配置」只表示本地检测到 `SESSDATA`，不代表已向服务端验证。
- **充电专属**：只走用户自备 Cookie 的合规通道，不含任何绕过/破解。未使用登录态下载时不会拦截，而是按官方下发的试看流保存；通过时长校验（实际时长 < 页面时长 × 95%）识别试看并命名「（试看）」，界面弹窗提示。已登录但账号未充电时同样识别为试看并提示。
- **下载可靠性**：`downloader.py` 支持 Range 续传（服务器忽略 Range 返回 200 时截断重写，避免拼接重复数据）、指数退避重试、主/备 CDN 切换、取消事件；下载与合并使用输出目录下的随机普通临时目录，结束或失败自动清理。
- **UI 队列**：顺序执行，同一时间一个活动任务；支持取消当前、重试失败/取消/试看任务（重试时重新读取最新 Cookie）、清除已结束；日志与进度在 Tk 主线程更新；窗口按屏幕尺寸自适应初始大小。
- **验证**：41 项离线单元测试（URL 解析、Cookie 规范化、通道参数、Range/重试/取消、本地 HTTP 下载、DASH 合并、试看识别、GUI 冒烟）；另实测了免登录 720P 公开视频、多 P 链接、b23 短链和充电专属免登录试看片段。登录后 1080P+ 与已充电账号的完整下载依赖真实账号 Cookie，当前环境没有可用账号，使用本地合成媒体 + 模拟接口覆盖 DASH 合并与通道选择，需用户用自己账号的 Cookie 做最终实测。
- **打包**：`build.ps1` 调用 PyInstaller（onefile + windowed）并内置 `ffmpeg.exe`/`ffprobe.exe`，输出 `dist/Bparse.exe`；`Bparse.exe --self-test` 校验模块、Tk 与内置 FFmpeg。
