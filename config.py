"""Configuration, environment auto-discovery, and health checks for IndexTTS-2 Emotion Studio."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

APP_DIR = Path(__file__).resolve().parent
CONFIG_PATH = APP_DIR / "config.json"

REQUIRED_MODEL_FILES = [
    "gpt.pth",
    "s2mel.pth",
    "config.yaml",
    "bpe.model",
    "campplus_cn_common.bin",
]

DEFAULT_CONFIG: dict[str, Any] = {
    "python_exe": "",
    "model_dir": "checkpoints",
    "indextts_repo": "",
    "low_vram_mode": "auto",  # "auto" (<=10.5 GB VRAM), "on", "off"
    "use_fp16": True,
    "use_cuda_kernel": False,
    "theme": "dark",
}

ENV_MAP = {
    "python_exe": "INDEXTTS2_PYTHON",
    "model_dir": "INDEXTTS2_MODEL_DIR",
    "indextts_repo": "INDEXTTS2_REPO",
    "low_vram_mode": "INDEXTTS2_LOW_VRAM",
    "theme": "INDEXTTS2_THEME",
}


def resolve_path(raw: str | Path, base: Path = APP_DIR) -> Path:
    text = str(raw or "").strip()
    if not text:
        return base
    p = Path(os.path.expandvars(text)).expanduser()
    if not p.is_absolute():
        p = base / p
    return p.resolve()


def load_config(path: Path = CONFIG_PATH) -> dict[str, Any]:
    cfg = dict(DEFAULT_CONFIG)
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                for k in DEFAULT_CONFIG:
                    if k in loaded and loaded[k] is not None:
                        cfg[k] = loaded[k]
        except Exception:
            pass

    for key, env_name in ENV_MAP.items():
        val = os.environ.get(env_name, "").strip()
        if val:
            cfg[key] = val

    return cfg


def save_config(cfg: dict[str, Any], path: Path = CONFIG_PATH) -> dict[str, Any]:
    clean = {k: cfg.get(k, DEFAULT_CONFIG[k]) for k in DEFAULT_CONFIG}
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(clean, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return clean


def get_python_exe(cfg: dict[str, Any]) -> Path:
    raw = str(cfg.get("python_exe", "")).strip()
    if raw:
        p = resolve_path(raw)
        if p.is_file():
            return p
    local_venv = APP_DIR / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    if local_venv.is_file():
        return local_venv.resolve()
    return Path(sys.executable).resolve()


def get_model_dir(cfg: dict[str, Any]) -> Path:
    raw = str(cfg.get("model_dir", "")).strip() or "checkpoints"
    return resolve_path(raw)


def get_extra_sys_paths(cfg: dict[str, Any]) -> list[Path]:
    paths: list[Path] = []
    raw = str(cfg.get("indextts_repo", "")).strip()
    if raw:
        p = resolve_path(raw)
        if p.is_dir():
            paths.append(p)
            for sub in (
                p / "indextts2" / "vendor",
                p / "custom_nodes" / "ComfyUI-Easy-IndexTTS2" / "indextts2" / "vendor",
            ):
                if sub.is_dir() and sub not in paths:
                    paths.append(sub)
    local_repo = APP_DIR / "index-tts"
    if local_repo.is_dir() and local_repo not in paths:
        paths.append(local_repo)
    return paths


def check_model_files(model_dir: Path) -> list[str]:
    return [name for name in REQUIRED_MODEL_FILES if not (model_dir / name).is_file()]


def auto_scan_environments() -> list[dict[str, str]]:
    """Scan common local locations for IndexTTS-2 checkpoints, repos, or ComfyUI bundles."""
    candidates: list[dict[str, str]] = []
    seen: set[str] = set()

    def _add(label: str, python_exe: str, model_dir: str, indextts_repo: str) -> None:
        key = f"{python_exe}|{model_dir}|{indextts_repo}".lower()
        if key in seen:
            return
        seen.add(key)
        candidates.append(
            {
                "label": label,
                "python_exe": python_exe,
                "model_dir": model_dir,
                "indextts_repo": indextts_repo,
            }
        )

    # 1. Local standalone setup inside APP_DIR
    local_ckpt = APP_DIR / "checkpoints"
    local_repo = APP_DIR / "index-tts"
    local_venv = APP_DIR / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    if not check_model_files(local_ckpt) or local_repo.is_dir():
        _add(
            "本地独立目录 (checkpoints / index-tts)",
            str(local_venv) if local_venv.is_file() else "",
            str(local_ckpt),
            str(local_repo) if local_repo.is_dir() else "",
        )

    # 2. Scan common ComfyUI roots on Windows drives & user home
    roots: list[Path] = [Path.home() / "ComfyUI"]
    if sys.platform == "win32":
        for drv in ("C", "D", "E", "F"):
            base = Path(f"{drv}:/")
            if not base.exists():
                continue
            try:
                for entry in base.iterdir():
                    if not entry.is_dir():
                        continue
                    lname = entry.name.lower()
                    if "comfy" in lname:
                        roots.append(entry)
                    if lname in ("comfyui", "comfyui_windows_portable", "ai", "tools"):
                        try:
                            for child in entry.iterdir():
                                if child.is_dir() and "comfy" in child.name.lower():
                                    roots.append(child)
                        except OSError:
                            pass
            except OSError:
                pass

    for root in roots:
        # Handle both portable parent (has python_embeded + ComfyUI/) and direct ComfyUI/ dir
        comfy_dir = root / "ComfyUI" if (root / "ComfyUI").is_dir() else root
        py_embed = root / "python_embeded" / "python.exe"
        if not py_embed.is_file():
            py_embed = root.parent / "python_embeded" / "python.exe"
        py_str = str(py_embed) if py_embed.is_file() else ""

        model_candidates = [
            comfy_dir / "models" / "IndexTTS-2",
            comfy_dir / "models" / "TTS" / "IndexTTS-2",
            comfy_dir / "models" / "indextts2",
        ]
        found_model = next((m for m in model_candidates if m.is_dir() and not check_model_files(m)), None)
        if found_model is None:
            found_model = next((m for m in model_candidates if m.is_dir()), None)

        node_candidates = [
            comfy_dir / "custom_nodes" / "ComfyUI-Easy-IndexTTS2",
            comfy_dir / "custom_nodes" / "ComfyUI-IndexTTS",
            comfy_dir / "custom_nodes" / "ComfyUI-Index-TTS",
        ]
        found_node = next((n for n in node_candidates if n.is_dir()), None)

        if found_model or found_node:
            status = "模型完整" if (found_model and not check_model_files(found_model)) else "需补权重"
            _add(
                f"ComfyUI ({root.name}) · {status}",
                py_str,
                str(found_model) if found_model else str(comfy_dir / "models" / "IndexTTS-2"),
                str(found_node) if found_node else "",
            )

    return candidates


def doctor_check(cfg: dict[str, Any]) -> dict[str, Any]:
    """Run a fast non-blocking environment health check for the Setup Wizard."""
    py_exe = get_python_exe(cfg)
    model_dir = get_model_dir(cfg)
    missing_models = check_model_files(model_dir)
    extra_paths = [str(p) for p in get_extra_sys_paths(cfg)]

    probe_code = (
        "import json, sys\n"
        "for p in sys.argv[1:]:\n"
        "  if p and p not in sys.path: sys.path.insert(0, p)\n"
        "out = {'cuda': False, 'gpu': '', 'vram_gb': 0.0, 'torch': '', 'indextts': False, 'pyav': False}\n"
        "try:\n"
        "  import torch\n"
        "  out['torch'] = getattr(torch, '__version__', '')\n"
        "  out['cuda'] = bool(torch.cuda.is_available())\n"
        "  if out['cuda']:\n"
        "    out['gpu'] = torch.cuda.get_device_name(0)\n"
        "    out['vram_gb'] = round(torch.cuda.get_device_properties(0).total_memory / (1024**3), 1)\n"
        "except Exception as e:\n"
        "  out['torch_err'] = str(e)[:120]\n"
        "try:\n"
        "  import importlib.util\n"
        "  out['indextts'] = importlib.util.find_spec('indextts') is not None\n"
        "except Exception:\n"
        "  pass\n"
        "try:\n"
        "  import importlib.util\n"
        "  out['pyav'] = importlib.util.find_spec('av') is not None\n"
        "except Exception:\n"
        "  pass\n"
        "print(json.dumps(out))\n"
    )

    probe: dict[str, Any] = {
        "cuda": False,
        "gpu": "",
        "vram_gb": 0.0,
        "torch": "",
        "indextts": False,
        "pyav": False,
    }
    python_ok = py_exe.is_file()
    if python_ok:
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        try:
            cp = subprocess.run(
                [str(py_exe), "-c", probe_code, *extra_paths],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=12,
                creationflags=flags,
            )
            if cp.returncode == 0 and cp.stdout.strip():
                probe.update(json.loads(cp.stdout.strip().splitlines()[-1]))
        except Exception as exc:
            probe["probe_err"] = str(exc)[:160]

    ffmpeg_ok = bool(shutil.which("ffmpeg"))
    models_ok = len(missing_models) == 0
    ready = python_ok and probe["cuda"] and probe["indextts"] and models_ok

    return {
        "ready": ready,
        "python_exe": str(py_exe),
        "python_ok": python_ok,
        "model_dir": str(model_dir),
        "models_ok": models_ok,
        "missing_models": missing_models,
        "present_models_count": len(REQUIRED_MODEL_FILES) - len(missing_models),
        "total_models_count": len(REQUIRED_MODEL_FILES),
        "cuda": probe["cuda"],
        "gpu": probe["gpu"],
        "vram_gb": probe["vram_gb"],
        "torch": probe["torch"],
        "indextts_ok": probe["indextts"],
        "media_ok": probe["pyav"] or ffmpeg_ok,
        "pyav": probe["pyav"],
        "ffmpeg": ffmpeg_ok,
    }
