"""Local HTTP API & WebUI server for IndexTTS-2 Emotion Studio.

Uses Python's standard library (`http.server.ThreadingHTTPServer`) so it starts
instantly with zero heavy web framework dependencies. Supports HTTP Range
requests for scrubbable HTML5 audio playback, isolated GPU inference worker
management, reference audio trimming, one-click model downloads, and native
desktop window hosting via `pywebview` (falling back to the default browser).
"""

from __future__ import annotations

import json
import mimetypes
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import wave
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from config import (  # noqa: E402
    auto_scan_environments,
    doctor_check,
    get_model_dir,
    get_python_exe,
    load_config,
    save_config,
)
from library import SampleLibrary  # noqa: E402

WEB_DIR = APP_DIR / "web"
CUSTOM_DIR = APP_DIR / "custom_refs"
CUSTOM_JSON = APP_DIR / "custom_refs.json"
EMO_AUDIO_DIR = APP_DIR / "emo_refs"
OUTPUT_DIR = APP_DIR / "outputs"
TMP_UPLOAD_DIR = APP_DIR / ".tmp_uploads"

EMO_NAMES = ["高兴", "愤怒", "悲伤", "恐惧", "厌恶", "低落", "惊讶", "平静"]
EMO_PRESETS = [
    {"id": "natural", "name": "自然跟随", "mode": "none", "vector": [0, 0, 0, 0, 0, 0, 0, 0], "alpha": 0.80},
    {"id": "nostalgia", "name": "日剧怀念独白", "mode": "vector", "vector": [0.20, 0.0, 0.0, 0.0, 0.0, 0.28, 0.05, 0.45], "alpha": 0.80},
    {"id": "hype", "name": "热血兴奋主角", "mode": "vector", "vector": [0.75, 0.0, 0.0, 0.0, 0.0, 0.0, 0.30, 0.05], "alpha": 0.85},
    {"id": "panic", "name": "惊慌失措大喊", "mode": "vector", "vector": [0.0, 0.20, 0.0, 0.80, 0.0, 0.0, 0.60, 0.0], "alpha": 0.90},
    {"id": "shock", "name": "震惊 / 惊叹", "mode": "vector", "vector": [0.0, 0.10, 0.0, 0.25, 0.0, 0.0, 0.85, 0.0], "alpha": 0.90},
    {"id": "angry", "name": "愤怒质问", "mode": "vector", "vector": [0.0, 0.85, 0.0, 0.0, 0.20, 0.0, 0.15, 0.0], "alpha": 0.90},
    {"id": "sad", "name": "悲伤低落", "mode": "vector", "vector": [0.0, 0.0, 0.75, 0.0, 0.0, 0.50, 0.0, 0.10], "alpha": 0.85},
]


def load_refs() -> list[dict]:
    if not CUSTOM_JSON.exists():
        return []
    try:
        return json.loads(CUSTOM_JSON.read_text(encoding="utf-8"))
    except Exception:
        return []


def save_refs(items: list[dict]) -> None:
    tmp = CUSTOM_JSON.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, CUSTOM_JSON)


def decode_to_wav24k(
    src_path: Path,
    dst_wav: Path,
    python_exe: Path,
    start_sec: float = 0.0,
    end_sec: float | None = None,
) -> float:
    """Decode & trim media to normalized 24 kHz mono 16-bit WAV."""
    dst_wav.parent.mkdir(parents=True, exist_ok=True)
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0

    helper = (
        "import sys, wave, numpy as np\n"
        "src, dst, s = sys.argv[1], sys.argv[2], float(sys.argv[3])\n"
        "e = None if sys.argv[4]=='None' else float(sys.argv[4])\n"
        "sr = 24000\n"
        "pcm = None\n"
        "try:\n"
        "  import av\n"
        "  c = av.open(src)\n"
        "  res = av.audio.resampler.AudioResampler(format='s16', layout='mono', rate=sr)\n"
        "  chunks = [rf.to_ndarray() for f in c.decode(audio=0) for rf in res.resample(f)]\n"
        "  c.close()\n"
        "  pcm = np.concatenate(chunks, axis=1)[0].astype(np.float32) / 32768.0\n"
        "except ImportError:\n"
        "  if src.lower().endswith('.wav'):\n"
        "    with wave.open(src, 'rb') as wf:\n"
        "      orig_sr, nch, sw = wf.getframerate(), wf.getnchannels(), wf.getsampwidth()\n"
        "      assert sw == 2, '仅内置支持 16-bit WAV，请安装 PyAV (`pip install av`) 或 ffmpeg。'\n"
        "      raw = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0\n"
        "      if nch > 1: raw = raw.reshape(-1, nch).mean(axis=1)\n"
        "      if orig_sr != sr:\n"
        "        x_old = np.linspace(0, 1, len(raw), endpoint=False)\n"
        "        x_new = np.linspace(0, 1, int(round(len(raw) * sr / orig_sr)), endpoint=False)\n"
        "        pcm = np.interp(x_new, x_old, raw).astype(np.float32)\n"
        "      else:\n"
        "        pcm = raw\n"
        "  else:\n"
        "    raise RuntimeError('NO_PYAV')\n"
        "i0 = max(0, int(round(max(0.0, s) * sr)))\n"
        "i1 = min(len(pcm), int(round(e * sr))) if (e is not None and e > s) else min(len(pcm), i0 + int(15.0 * sr))\n"
        "clip = pcm[i0:i1]\n"
        "assert len(clip) >= sr, '截取后的参考音频短于 1 秒！'\n"
        "pk = float(np.max(np.abs(clip)))\n"
        "clip = clip * (0.90 / pk) if pk > 1e-6 else clip\n"
        "arr16 = np.clip(clip * 32767.0, -32768, 32767).astype(np.int16)\n"
        "with wave.open(dst, 'wb') as wf:\n"
        "  wf.setnchannels(1); wf.setsampwidth(2); wf.setframerate(sr); wf.writeframes(arr16.tobytes())\n"
        "print(round(len(arr16)/float(sr), 2))\n"
    )
    cp = subprocess.run(
        [str(python_exe), "-c", helper, str(src_path), str(dst_wav), str(start_sec), str(end_sec)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        creationflags=flags,
    )
    if cp.returncode == 0:
        return float(cp.stdout.strip().splitlines()[-1])

    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg and "NO_PYAV" in (cp.stderr or ""):
        dur = (end_sec - start_sec) if (end_sec is not None and end_sec > start_sec) else 15.0
        cmd = [
            ffmpeg, "-y",
            "-ss", str(max(0.0, start_sec)),
            "-t", str(dur),
            "-i", str(src_path),
            "-ac", "1", "-ar", "24000", "-sample_fmt", "s16",
            str(dst_wav),
        ]
        fp = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", creationflags=flags)
        if fp.returncode == 0 and dst_wav.is_file():
            with wave.open(str(dst_wav), "rb") as wf:
                sec = round(wf.getnframes() / float(wf.getframerate()), 2)
            if sec < 1.0:
                raise RuntimeError("截取后的参考音频短于 1 秒！")
            return sec
        raise RuntimeError((fp.stderr or "ffmpeg 解码失败").strip()[-300:])

    err = (cp.stderr or cp.stdout or "解码音频失败").strip()
    if "NO_PYAV" in err:
        raise RuntimeError("解码非 WAV 音视频需要 PyAV（pip install av）或系统 ffmpeg。")
    raise RuntimeError(err[-300:])


class StudioState:
    """Thread-safe runtime state shared across HTTP handler threads."""

    def __init__(self) -> None:
        self.cfg = load_config()
        self.library = SampleLibrary(APP_DIR)
        self.proc_lock = threading.Lock()
        self.process: subprocess.Popen | None = None
        self.gpu_info: dict[str, Any] = {}

        self.job_lock = threading.Lock()
        self.job_state: dict[str, Any] = {
            "busy": False,
            "stage": "idle",  # idle | loading | generating | done | error
            "message": "就绪",
            "last_result": None,
            "error": "",
            "started_at": 0.0,
        }

        self.dl_lock = threading.Lock()
        self.dl_state: dict[str, Any] = {
            "running": False,
            "source": "",
            "done": False,
            "error": "",
            "logs": [],
        }

    def reload_config(self, new_cfg: dict[str, Any]) -> dict[str, Any]:
        self.cfg = save_config(new_cfg)
        self.stop_worker()
        return self.cfg

    def stop_worker(self) -> None:
        with self.proc_lock:
            p = self.process
            if p and p.poll() is None:
                p.terminate()
                try:
                    p.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    p.kill()
            self.process = None
            self.gpu_info = {}
        with self.job_lock:
            if self.job_state["busy"]:
                self.job_state.update(busy=False, stage="idle", message="已停止并释放显存", error="")

    def worker_alive(self) -> bool:
        with self.proc_lock:
            return self.process is not None and self.process.poll() is None

    def start_generation(self, job: dict[str, Any]) -> None:
        with self.job_lock:
            if self.job_state["busy"]:
                raise RuntimeError("当前正在生成中，请等待完成或先点击停止。")
            self.job_state.update(
                busy=True,
                stage="loading",
                message="正在唤醒本地推理引擎…",
                last_result=None,
                error="",
                started_at=time.time(),
            )
        threading.Thread(target=self._run_generation, args=(job,), daemon=True).start()

    def _run_generation(self, job: dict[str, Any]) -> None:
        try:
            py_exe = get_python_exe(self.cfg)
            flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
            with self.proc_lock:
                if self.process is None or self.process.poll() is not None:
                    env = dict(os.environ, PYTHONIOENCODING="utf-8", USE_TF="0", TRANSFORMERS_NO_TF="1")
                    log = (APP_DIR / "worker.log").open("a", encoding="utf-8")
                    self.process = subprocess.Popen(
                        [str(py_exe), "-u", str(APP_DIR / "engine.py")],
                        stdin=subprocess.PIPE,
                        stdout=subprocess.PIPE,
                        stderr=log,
                        text=True,
                        encoding="utf-8",
                        env=env,
                        creationflags=flags,
                    )
                    log.close()
                proc = self.process

            assert proc.stdin is not None and proc.stdout is not None
            proc.stdin.write(json.dumps(job, ensure_ascii=False) + "\n")
            proc.stdin.flush()

            while True:
                line = proc.stdout.readline()
                if not line:
                    raise RuntimeError("后台推理进程已退出，请查看 worker.log 或在「环境向导」检查配置。")
                ev = json.loads(line)
                kind = ev.get("event")
                if kind == "loading":
                    with self.job_lock:
                        self.job_state.update(stage="loading", message="首次加载 IndexTTS-2 模型到显存（约 10–20 秒）…")
                elif kind == "ready":
                    self.gpu_info = {
                        "gpu": ev.get("gpu", "CUDA GPU"),
                        "vram_gb": ev.get("vram_gb", 0),
                        "low_vram": bool(ev.get("low_vram", False)),
                    }
                    with self.job_lock:
                        self.job_state.update(stage="generating", message="模型已就绪，正在合成情感语音…")
                elif kind == "result":
                    data = ev["data"]
                    with self.job_lock:
                        self.job_state.update(
                            busy=False,
                            stage="done",
                            message=f"生成完成（耗时 {data.get('elapsedSeconds', '?')}s）",
                            last_result=data,
                            error="",
                        )
                    return
                elif kind == "error":
                    raise RuntimeError(ev.get("message", "未知推理错误"))
        except Exception as exc:
            with self.job_lock:
                self.job_state.update(
                    busy=False,
                    stage="error",
                    message=f"生成失败：{exc}",
                    error=str(exc),
                )

    def start_model_download(self, source: str, model_dir_override: str = "") -> None:
        with self.dl_lock:
            if self.dl_state["running"]:
                raise RuntimeError("模型下载任务已在运行中。")
            self.dl_state = {
                "running": True,
                "source": source,
                "done": False,
                "error": "",
                "logs": [f"开始从 {source} 下载 IndexTTS-2 模型权重…"],
            }
        threading.Thread(
            target=self._run_download,
            args=(source, model_dir_override),
            daemon=True,
        ).start()

    def _run_download(self, source: str, model_dir_override: str = "") -> None:
        # Prefer the studio's own Python (where install.bat installs modelscope / huggingface-hub),
        # falling back to the configured inference Python if needed.
        mod_name = "modelscope" if source == "modelscope" else "huggingface_hub"
        try:
            import importlib.util

            dl_py = Path(sys.executable) if importlib.util.find_spec(mod_name) is not None else get_python_exe(self.cfg)
        except Exception:
            dl_py = Path(sys.executable)

        cfg_for_dir = dict(self.cfg)
        if model_dir_override.strip():
            cfg_for_dir["model_dir"] = model_dir_override.strip()
        target_dir = get_model_dir(cfg_for_dir)
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        try:
            proc = subprocess.Popen(
                [str(dl_py), "-u", str(APP_DIR / "download_models.py"), "--source", source, "--dir", str(target_dir)],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=flags,
            )
            assert proc.stdout is not None
            for raw_line in proc.stdout:
                line = raw_line.strip()
                if not line:
                    continue
                with self.dl_lock:
                    self.dl_state["logs"].append(line)
                    if len(self.dl_state["logs"]) > 80:
                        self.dl_state["logs"] = self.dl_state["logs"][-80:]
            rc = proc.wait()
            with self.dl_lock:
                self.dl_state["running"] = False
                if rc == 0:
                    self.dl_state["done"] = True
                    self.dl_state["logs"].append("✓ 模型权重下载并校验完成！")
                else:
                    self.dl_state["error"] = f"下载脚本退出码 {rc}，请查看上方日志。"
        except Exception as exc:
            with self.dl_lock:
                self.dl_state["running"] = False
                self.dl_state["error"] = str(exc)
                self.dl_state["logs"].append(f"✗ 错误：{exc}")


STATE = StudioState()


def _safe_filename(name: str, fallback: str = "upload.wav") -> str:
    clean = re.sub(r"[^a-zA-Z0-9._\-\u4e00-\u9fff]+", "_", Path(name).name).strip("._")
    return clean or fallback


def _open_folder(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


class StudioHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:
        # Keep console quiet unless debugging
        if os.environ.get("STUDIO_DEBUG"):
            super().log_message(fmt, *args)

    def _send_json(self, obj: Any, status: int = 200) -> None:
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        body = self.rfile.read(length)
        return json.loads(body.decode("utf-8"))

    def _serve_file(self, path: Path, content_type: str | None = None) -> None:
        if not path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "File not found")
            return
        size = path.stat().st_size
        ctype = content_type or mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype == "application/javascript":
            ctype += "; charset=utf-8"

        range_hdr = self.headers.get("Range")
        if range_hdr and range_hdr.startswith("bytes="):
            try:
                spec = range_hdr.replace("bytes=", "").split(",")[0]
                s_str, e_str = spec.split("-", 1)
                start = int(s_str) if s_str else 0
                end = int(e_str) if e_str else size - 1
                start = max(0, min(start, size - 1))
                end = max(start, min(end, size - 1))
                chunk_len = end - start + 1
                self.send_response(HTTPStatus.PARTIAL_CONTENT)
                self.send_header("Content-Type", ctype)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                self.send_header("Content-Length", str(chunk_len))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                with path.open("rb") as f:
                    f.seek(start)
                    rem = chunk_len
                    while rem > 0:
                        buf = f.read(min(65536, rem))
                        if not buf:
                            break
                        try:
                            self.wfile.write(buf)
                        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                            return
                        rem -= len(buf)
                return
            except Exception:
                pass

        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(size))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        with path.open("rb") as f:
            while True:
                buf = f.read(65536)
                if not buf:
                    break
                try:
                    self.wfile.write(buf)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    return

    def do_GET(self) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path

        # Static web assets
        if path == "/" or path == "/index.html":
            return self._serve_file(WEB_DIR / "index.html", "text/html")
        if path in ("/styles.css", "/app.js"):
            return self._serve_file(WEB_DIR / path.lstrip("/"))

        # API endpoints
        if path == "/api/bootstrap":
            rows = STATE.library.records()
            return self._send_json(
                {
                    "emo_names": EMO_NAMES,
                    "presets": EMO_PRESETS,
                    "config": STATE.cfg,
                    "refs": load_refs(),
                    "history": list(reversed(rows)),
                    "storage_bytes": STATE.library.size(),
                    "worker_alive": STATE.worker_alive(),
                    "gpu_info": STATE.gpu_info,
                }
            )
        if path == "/api/doctor":
            return self._send_json(doctor_check(STATE.cfg))
        if path == "/api/scan":
            return self._send_json({"candidates": auto_scan_environments()})
        if path == "/api/status":
            with STATE.job_lock:
                job = dict(STATE.job_state)
            return self._send_json(
                {
                    "job": job,
                    "worker_alive": STATE.worker_alive(),
                    "gpu_info": STATE.gpu_info,
                }
            )
        if path == "/api/download/status":
            with STATE.dl_lock:
                return self._send_json(dict(STATE.dl_state))
        if path == "/api/history":
            rows = STATE.library.records()
            return self._send_json(
                {
                    "history": list(reversed(rows)),
                    "storage_bytes": STATE.library.size(),
                }
            )
        if path == "/api/refs":
            return self._send_json({"refs": load_refs()})

        # Safe audio streaming routes
        if path.startswith("/media/output/"):
            key = urllib.parse.unquote(path[len("/media/output/"):])
            if key.endswith(".wav"):
                key = key[:-4]
            try:
                wav_path = STATE.library.paths(key)[0]
                return self._serve_file(wav_path, "audio/wav")
            except ValueError:
                return self.send_error(HTTPStatus.BAD_REQUEST, "Invalid key")
        if path.startswith("/media/ref/"):
            fname = Path(urllib.parse.unquote(path[len("/media/ref/"):])).name
            return self._serve_file(CUSTOM_DIR / fname, "audio/wav")
        if path.startswith("/media/preview/"):
            fname = Path(urllib.parse.unquote(path[len("/media/preview/"):])).name
            return self._serve_file(TMP_UPLOAD_DIR / fname, "audio/wav")

        self.send_error(HTTPStatus.NOT_FOUND, "Not found")

    def do_POST(self) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path

        try:
            if path == "/api/config":
                body = self._read_json()
                saved = STATE.reload_config(body)
                return self._send_json({"config": saved, "doctor": doctor_check(saved)})

            if path == "/api/generate":
                body = self._read_json()
                text = str(body.get("text", "")).strip()
                ref_id = str(body.get("reference", "")).strip()
                if not text or not ref_id:
                    return self._send_json({"error": "请先选择角色音色并输入台词文本。"}, status=400)
                random_seed = bool(body.get("random_seed", True))
                seed = secrets.randbelow(2147483647) if random_seed else int(body.get("seed", 42))
                job = {
                    "text": text,
                    "reference": ref_id,
                    "emo_mode": str(body.get("emo_mode", "vector")),
                    "emo_vector": [round(float(x), 2) for x in body.get("emo_vector", [0] * 8)][:8],
                    "emo_alpha": round(float(body.get("emo_alpha", 0.80)), 2),
                    "emo_audio": str(body.get("emo_audio", "")).strip(),
                    "speed": float(body.get("speed", 1.0)),
                    "seed": seed,
                }
                STATE.start_generation(job)
                return self._send_json({"ok": True, "seed": seed})

            if path == "/api/stop":
                STATE.stop_worker()
                return self._send_json({"ok": True})

            if path == "/api/download":
                body = self._read_json()
                source = str(body.get("source", "modelscope"))
                if source not in ("modelscope", "huggingface"):
                    source = "modelscope"
                model_dir_override = str(body.get("model_dir", ""))
                STATE.start_model_download(source, model_dir_override=model_dir_override)
                return self._send_json({"ok": True})

            if path == "/api/open-outputs":
                _open_folder(OUTPUT_DIR)
                return self._send_json({"ok": True})

            if path == "/api/upload/raw":
                # Raw binary upload with filename in X-Filename header (avoids multipart parsing complexity)
                TMP_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
                raw_name = urllib.parse.unquote(self.headers.get("X-Filename", "audio.wav"))
                safe = _safe_filename(raw_name, "audio.wav")
                kind = urllib.parse.parse_qs(parsed.query).get("kind", ["ref"])[0]
                length = int(self.headers.get("Content-Length", "0") or "0")
                if length <= 0 or length > 200 * 1024 * 1024:
                    return self._send_json({"error": "文件为空或超过 200 MB 上限。"}, status=400)

                uid = f"{int(time.time())}_{secrets.token_hex(4)}"
                if kind == "emo":
                    EMO_AUDIO_DIR.mkdir(parents=True, exist_ok=True)
                    dst = EMO_AUDIO_DIR / f"{uid}_{safe}"
                else:
                    dst = TMP_UPLOAD_DIR / f"{uid}_{safe}"

                with dst.open("wb") as f:
                    rem = length
                    while rem > 0:
                        chunk = self.rfile.read(min(65536, rem))
                        if not chunk:
                            break
                        f.write(chunk)
                        rem -= len(chunk)
                return self._send_json({"ok": True, "path": str(dst), "name": safe})

            if path == "/api/refs/preview":
                body = self._read_json()
                src = Path(str(body.get("src_path", "")))
                if not src.is_file():
                    return self._send_json({"error": "请先选择或拖入参考音视频文件。"}, status=400)
                start_sec = float(body.get("start_sec") or 0.0)
                end_raw = body.get("end_sec")
                end_sec = float(end_raw) if (end_raw not in (None, "")) else None
                if start_sec < 0:
                    return self._send_json({"error": "起点秒数不能为负数。"}, status=400)
                if end_sec is not None and end_sec <= start_sec:
                    return self._send_json({"error": "终点秒数必须大于起点秒数。"}, status=400)
                TMP_UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
                prev_name = f"preview_{secrets.token_hex(4)}.wav"
                sec = decode_to_wav24k(src, TMP_UPLOAD_DIR / prev_name, get_python_exe(STATE.cfg), start_sec, end_sec)
                return self._send_json({"ok": True, "seconds": sec, "preview_url": f"/media/preview/{prev_name}"})

            if path == "/api/refs/save":
                body = self._read_json()
                src = Path(str(body.get("src_path", "")))
                name = str(body.get("name", "")).strip()
                if not src.is_file() or not name:
                    return self._send_json({"error": "请提供参考文件并填写角色名称。"}, status=400)
                start_sec = float(body.get("start_sec") or 0.0)
                end_raw = body.get("end_sec")
                end_sec = float(end_raw) if (end_raw not in (None, "")) else None
                if start_sec < 0:
                    return self._send_json({"error": "起点秒数不能为负数。"}, status=400)
                if end_sec is not None and end_sec <= start_sec:
                    return self._send_json({"error": "终点秒数必须大于起点秒数。"}, status=400)
                slug = re.sub(r"[^a-zA-Z0-9_]+", "_", name)[:18].strip("_") or "voice"
                uid = f"{slug}_{int(time.time()) % 100000}"
                fn = f"{uid}.wav"
                sec = decode_to_wav24k(src, CUSTOM_DIR / fn, get_python_exe(STATE.cfg), start_sec, end_sec)
                items = load_refs()
                item = {"id": uid, "name": name, "file": fn, "seconds": sec}
                items.append(item)
                save_refs(items)
                # Clean up temporary upload/preview files
                shutil.rmtree(TMP_UPLOAD_DIR, ignore_errors=True)
                return self._send_json({"ok": True, "item": item, "refs": items})

            if path == "/api/refs/delete":
                body = self._read_json()
                rid = str(body.get("id", "")).strip()
                items = load_refs()
                target = next((it for it in items if it["id"] == rid), None)
                if not target:
                    return self._send_json({"error": "未找到该角色音色。"}, status=404)
                (CUSTOM_DIR / target["file"]).unlink(missing_ok=True)
                new_items = [it for it in items if it["id"] != rid]
                save_refs(new_items)
                return self._send_json({"ok": True, "refs": new_items})

            if path == "/api/history/favorite":
                body = self._read_json()
                keys = [str(k) for k in body.get("keys", [])]
                keep = bool(body.get("favorite", True))
                STATE.library.set_favorite(keys, keep)
                rows = STATE.library.records()
                return self._send_json({"ok": True, "history": list(reversed(rows)), "storage_bytes": STATE.library.size()})

            if path == "/api/history/delete":
                body = self._read_json()
                keys = [str(k) for k in body.get("keys", [])]
                deleted = STATE.library.recycle(keys)
                rows = STATE.library.records()
                return self._send_json(
                    {
                        "ok": True,
                        "deleted": len(deleted),
                        "history": list(reversed(rows)),
                        "storage_bytes": STATE.library.size(),
                    }
                )

            if path == "/api/history/clean-unkept":
                unkept = [r["key"] for r in STATE.library.records() if not r.get("favorite")]
                deleted = STATE.library.recycle(unkept) if unkept else []
                rows = STATE.library.records()
                return self._send_json(
                    {
                        "ok": True,
                        "deleted": len(deleted),
                        "history": list(reversed(rows)),
                        "storage_bytes": STATE.library.size(),
                    }
                )

            self.send_error(HTTPStatus.NOT_FOUND, "Unknown API endpoint")
        except Exception as exc:
            self._send_json({"error": str(exc)}, status=500)


def find_free_port(preferred: int = 17862) -> int:
    for port in (preferred, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return int(s.getsockname()[1])
            except OSError:
                continue
    raise RuntimeError("无法分配本地端口")


def start_server(port: int | None = None) -> tuple[ThreadingHTTPServer, str]:
    chosen = port or find_free_port()
    server = ThreadingHTTPServer(("127.0.0.1", chosen), StudioHandler)
    server.daemon_threads = True
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    return server, f"http://127.0.0.1:{chosen}"


def run_app(browser_only: bool = False, port: int | None = None) -> None:
    server, url = start_server(port=port)
    print(f"[IndexTTS-2 Emotion Studio] Running at {url}")

    if not browser_only:
        try:
            import webview  # type: ignore

            window = webview.create_window(
                "IndexTTS-2 情绪配音工坊 · Emotion Studio",
                url,
                width=1260,
                height=840,
                min_size=(980, 680),
                background_color="#0c0d11",
            )
            webview.start()
            STATE.stop_worker()
            shutil.rmtree(TMP_UPLOAD_DIR, ignore_errors=True)
            server.shutdown()
            return
        except ImportError:
            pass
        except Exception as exc:
            print(f"[Studio] pywebview unavailable ({exc}), falling back to browser.")

    import webbrowser

    webbrowser.open(url)
    print("[IndexTTS-2 Emotion Studio] Press Ctrl+C to quit.")
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        STATE.stop_worker()
        shutil.rmtree(TMP_UPLOAD_DIR, ignore_errors=True)
        server.shutdown()


if __name__ == "__main__":
    browser_flag = "--browser" in sys.argv
    run_app(browser_only=browser_flag)
