# IndexTTS-2 情绪配音工坊 (Emotion Studio)

[English](README.en.md)

一款面向创作者的 **IndexTTS-2 本地离线情绪配音桌面软件**：采用原创「暗夜母带控制台」视觉设计（实时 8 维情绪雷达图 + 卡片式音色库 + 内置试听播放器），内置**傻瓜式环境体检与一键 ComfyUI 接管向导**，并针对 **8 GB 显存消费级 NVIDIA 显卡（RTX 3070 / 4060 / 5060 等）** 做了显存卸载提速优化。

> **8 GB 显存实测提速**：在 8 GB 显卡上直接跑 IndexTTS-2，常因 `qwen_emo` 与 `w2v-bert` 挤占显存导致共享内存换页，单句耗时飙至 **150–170 秒**。本软件在 `low_vram_mode: auto` 下自动将这两部分辅助模块卸载到 CPU，让 `GPT + S2Mel + BigVGAN` 主干常驻显存，单句推理耗时可降至 **~8 秒**。

![IndexTTS-2 情绪配音工坊界面预览](./docs/preview.jpg)

---

## ✨ 为什么用它？

* **零门槛傻瓜式引导（内置环境向导）**：
  * 自动体检 GPU / CUDA、Python 与 `indextts`、模型权重完整性；
  * **一键自动扫描本机 ComfyUI**：已有 ComfyUI 环境直接点按钮一键接管，无需重复装 PyTorch 和下载几 GB 模型；
  * **界面内一键下载权重**：支持国内 **ModelScope** 与 **HuggingFace**，在软件内实时看下载日志。
* **高颜值现代桌面体验**：
  * 暗夜黑金声学工作台界面，支持独立桌面窗口（`pywebview` 仅 ~2 MB，调用系统自带 Edge WebView2），未安装时自动回退浏览器打开；
  * **实时 8 维情绪雷达图**：拖动 8 维情绪滑块（高兴 / 愤怒 / 悲伤 / 恐惧 / 厌恶 / 低落 / 惊讶 / 平静）或切换 7 套配音预设时，雷达图同步形变；
  * 支持 **拖拽导入 MP4 / MP3 / M4A / FLAC / WAV** 并在线试听裁剪为 24 kHz 单声道参考干声（免填参考原文）。
* **真正在用配音工作流打磨细节**：
  * 独立推理子进程架构，右上角一键 **「释放显存」** 立即清空 GPU 占用；
  * 内置可拖拽进度条的母带播放器 + 历史试听卡片（显示主情绪标签、耗时与种子）；
  * 支持 **标星保留（★）**、**一键复现历史抽卡参数（↺）** 与安全移入系统回收站；
  * 绕过部分环境 `torchaudio.save` 截幅/爆音坑，直写无损 16-bit WAV。

---

## 🚀 30 秒上手

### 1. 下载并安装轻量外壳
```bash
git clone https://github.com/renzhaluoe/indextts2-emotion-studio.git
cd indextts2-emotion-studio
```
Windows 用户直接双击 **`install.bat`**（自动创建 `.venv` 并安装轻量桌面依赖），然后双击 **`start.bat`** 启动！

> 也可以零安装直接跑：`python studio.py`（默认用浏览器打开，同样完整可用）。

### 2. 打开右上角「环境向导」完成一次性对接
* **如果你本机装过 ComfyUI（含 `ComfyUI-Easy-IndexTTS2`）**：点击 **「⚡ 自动扫描本机环境」** → **「一键填入」** → **「保存设置」**，立刻就能用！
* **如果你是全新独立环境**：
  1. 按官方仓库 [`index-tts/index-tts`](https://github.com/index-tts/index-tts) 在 `.venv` 中安装 PyTorch (CUDA) 与 `indextts`（或克隆到 `./index-tts/`）；
  2. 在软件「环境向导」中点击 **「↓ ModelScope 下载」**（国内推荐）或 **「↓ HuggingFace」** 自动拉取权重到 `checkpoints/`。

---

## 📁 目录结构

```text
indextts2-emotion-studio/
├── studio.py            # 桌面端入口（优先 pywebview 原生窗口，自动回退浏览器）
├── server.py            # 零依赖本地 API 与音频流服务（stdlib ThreadingHTTPServer）
├── engine.py            # 独立 GPU 推理子进程（8GB 低显存卸载加速 + 无损 WAV 直出）
├── config.py            # 配置读写、本机环境自动扫描与 3 步体检
├── library.py           # 试听历史、标星收藏与安全回收站管理
├── download_models.py   # ModelScope / HuggingFace 权重下载脚本
├── web/                 # 原创「暗夜母带控制台」零构建纯原生前端
│   ├── index.html
│   ├── styles.css
│   └── app.js
├── install.bat          # Windows 一键环境准备脚本
├── start.bat            # Windows 一键启动脚本
└── requirements.txt     # 轻量依赖清单
```

---

## ⚖️ 许可协议与合规声明

* 本仓库代码部分采用 **MIT License** 开源（见 [LICENSE](LICENSE)）。
* **模型权重声明**：本仓库不包含任何模型权重或上游推理代码。IndexTTS-2 模型由 Bilibili（[`index-tts/index-tts`](https://github.com/index-tts/index-tts)）开源，使用其权重及生成内容须遵守 **Bilibili Model Use License Agreement**。
* **负责任使用**：请勿将本工具用于未经授权的他人声音克隆、诈骗、虚假信息传播或其他违法违规用途。
