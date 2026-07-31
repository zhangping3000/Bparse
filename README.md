# Bparse - B站缓存视频转换工具

将B站APP缓存的 `.m4s` 视频转换为 MP4 格式，支持批量转换、快速复制和H.264转码两种模式。

## 功能

- 自动扫描B站缓存目录，解析 `entry.json` 提取视频信息
- 批量选择并转换视频
- 两种转换模式：
  - **快速复制**：直接复制音视频流，速度极快，文件小（需播放器支持AV1）
  - **转码H.264**：重新编码为H.264，兼容所有设备
- 实时进度条显示
- 转换设置自动持久化，下次打开无需重设

## 使用方法

1. 双击运行 `Bparse.exe`（或 `python bparse_gui.py`）
2. 设置缓存目录（B站缓存路径：`Android/data/tv.danmaku.bili/download`）
3. 设置导出目录
4. 选择转换模式
5. 点击「扫描缓存」列出视频
6. 勾选要转换的视频，点击「开始转换」

### B站缓存目录结构

```
download/
├─ 114115620115763/
│  └─ c_28725153677/
│     ├─ entry.json        # 视频信息
│     └─ 80/
│        ├─ video.m4s     # 视频流
│        ├─ audio.m4s     # 音频流
│        └─ index.json
└─ ...
```

## 从源码运行

### 环境要求

- Python 3.8+
- FFmpeg（`ffmpeg` 和 `ffprobe` 在 PATH 中，或使用项目自带的 FFmpeg）

### 运行

```bash
python bparse_gui.py
```

## 打包为EXE

使用 PyInstaller 打包为单个 EXE 文件（内置 FFmpeg）：

```bash
# 安装 PyInstaller
python -m pip install pyinstaller

# 打包（将 ffmpeg.exe 和 ffprobe.exe 内置到 EXE 中）
python -m PyInstaller --onefile --windowed --name Bparse ^
  --add-binary "ffmpeg-8.1.2-essentials_build/bin/ffmpeg.exe;." ^
  --add-binary "ffmpeg-8.1.2-essentials_build/bin/ffprobe.exe;." ^
  bparse_gui.py
```

打包完成后，EXE 文件位于 `dist/Bparse.exe`。

## 项目结构

```
Bparse/
├── bparse_gui.py              # 主程序（GUI + 转换逻辑）
├── demo/                      # 测试用B站缓存数据
├── ffmpeg-8.1.2-essentials_build/  # FFmpeg 工具
└── dist/
    └── Bparse.exe             # 打包后的可执行文件
```

## 技术栈

- **语言**：Python 3
- **GUI**：Tkinter
- **视频处理**：FFmpeg
- **打包**：PyInstaller

## License

MIT
