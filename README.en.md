# IndexTTS-2 Emotion Studio

[简体中文](README.md)

A sleek, 100% offline desktop voiceover workbench for **IndexTTS-2** — crafted with an original dark acoustic-console UI (live 8-axis Emotion Radar, visual Voice Cast strip, built-in mastering player), a **one-click Setup Wizard with automatic ComfyUI discovery**, and **8 GB VRAM CPU-offload acceleration**.

> **8 GB VRAM Speedup:** Running IndexTTS-2 directly on an 8 GB GPU (e.g. RTX 3070 / 4060 / 5060) often triggers PCIe shared-memory paging, slowing generation to **150–170s** per clip. With `low_vram_mode: auto`, auxiliary models (`qwen_emo` & `w2v-bert`) are automatically offloaded to CPU so `GPT + S2Mel + BigVGAN` stay 100% in VRAM — cutting synthesis time down to **~8 seconds**.

![IndexTTS-2 Emotion Studio UI Preview](./docs/preview.jpg)

---

## ✨ Highlights

* **Zero-Friction Setup Wizard**:
  * Live 3-step diagnostics (CUDA GPU, Python & `indextts`, Model Checkpoints);
  * **One-Click Local Scanner**: Automatically finds existing ComfyUI portable installations and checkpoints — no duplicate downloads;
  * **In-App Checkpoint Downloader**: Pulls official `IndexTeam/IndexTTS-2` weights from HuggingFace or ModelScope with live logs.
* **Original Acoustic-Console UI**:
  * Runs as a native desktop window via `pywebview` (~2 MB, uses built-in WebView2) or falls back cleanly to your default browser — zero Node.js/Electron bloat;
  * **Live 8-Axis Emotion Radar** that morphs in real time with sliders & presets, plus **Reference Emotion Audio Transfer**;
  * Drag-and-drop **Media Trimmer** (`MP4 / MP3 / M4A / FLAC / WAV` → normalized 24 kHz mono WAV, no reference transcript required).
* **Creator-First Workflow**:
  * Isolated GPU subprocess with one-click **Free VRAM**;
  * Scrubbable mastering player, favorite locking (`★`), one-click **Parameter Recall (`↺`)**, and safe OS Recycle Bin cleanup;
  * Direct 16-bit PCM WAV output bypassing `torchaudio.save` clipping bugs.

---

## 🚀 Quick Start

1. Clone this repository:
   ```bash
   git clone https://github.com/renzhaluoe/indextts2-emotion-studio.git
   cd indextts2-emotion-studio
   ```
2. On Windows, double-click **`install.bat`** (sets up `.venv` + lightweight desktop deps), then double-click **`start.bat`** (or simply run `python studio.py`).
3. Open **Settings / Setup Wizard** in the top-right bar:
   * **Have ComfyUI installed?** Click **Auto-Scan Local Environments** → **Apply** → **Save**.
   * **Fresh setup?** Install PyTorch (CUDA) & `indextts` from [`index-tts/index-tts`](https://github.com/index-tts/index-tts), then click **HuggingFace** or **ModelScope** inside the wizard to download checkpoints.

---

## ⚖️ License & Responsible Use

* This desktop workbench is licensed under the **MIT License** (see [LICENSE](LICENSE)).
* No model weights or upstream inference code are redistributed here. IndexTTS-2 is developed by Bilibili ([`index-tts/index-tts`](https://github.com/index-tts/index-tts)) and governed by the **Bilibili Model Use License Agreement**.
* Do not use this tool for unauthorized voice cloning, impersonation, fraud, or any unlawful activity.
