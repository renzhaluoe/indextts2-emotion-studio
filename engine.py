"""Standalone background inference worker for IndexTTS-2 Emotion Studio.

Communicates with `studio.py` via newline-delimited JSON over stdin/stdout so
the desktop UI stays responsive and terminating this subprocess cleanly frees
100% of GPU VRAM.
"""

from __future__ import annotations

import contextlib
import inspect
import json
import os
import sys
import tempfile
import time
import traceback
import wave
from pathlib import Path

os.environ.setdefault("USE_TF", "0")
os.environ.setdefault("TRANSFORMERS_NO_TF", "1")

APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from config import (  # noqa: E402
    check_model_files,
    get_extra_sys_paths,
    get_model_dir,
    load_config,
)

OUTPUT_DIR = APP_DIR / "outputs"
CUSTOM_DIR = APP_DIR / "custom_refs"
CUSTOM_JSON = APP_DIR / "custom_refs.json"


def load_refs() -> dict[str, dict]:
    if not CUSTOM_JSON.exists():
        return {}
    try:
        items = json.loads(CUSTOM_JSON.read_text(encoding="utf-8"))
        return {it["id"]: it for it in items if it.get("id") and it.get("file")}
    except Exception:
        return {}


def _should_offload_low_vram(mode: str, torch_mod) -> bool:
    mode = str(mode or "auto").lower().strip()
    if mode == "on":
        return True
    if mode == "off":
        return False
    try:
        total_gb = torch_mod.cuda.get_device_properties(0).total_memory / (1024 ** 3)
        return total_gb <= 10.5
    except Exception:
        return True


def _write_wav_mono16(path: Path, sr: int, samples) -> int:
    import numpy as np

    arr = np.asarray(samples)
    if arr.ndim == 2:
        # Handle either (channels, samples) or (samples, channels)
        arr = arr[0] if arr.shape[0] <= 4 and arr.shape[1] > arr.shape[0] else arr[:, 0]
    if np.issubdtype(arr.dtype, np.floating):
        arr = np.clip(arr * 32767.0, -32768.0, 32767.0).astype(np.int16)
    else:
        arr = arr.astype(np.int16)

    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(sr))
        wf.writeframes(arr.tobytes())
    return len(arr)


class IndexTTS2Worker:
    def __init__(self, cfg: dict):
        import torch

        self.torch = torch
        self.cfg = cfg

        if not torch.cuda.is_available():
            raise RuntimeError("未检测到可用 NVIDIA CUDA GPU，请检查 PyTorch CUDA 环境或显卡驱动。")

        self.gpu_name = torch.cuda.get_device_name(0)
        self.vram_gb = round(torch.cuda.get_device_properties(0).total_memory / (1024 ** 3), 1)

        model_dir = get_model_dir(cfg)
        missing = check_model_files(model_dir)
        if missing:
            raise FileNotFoundError(
                f"模型目录 {model_dir} 缺少必要文件：{', '.join(missing)}。\n"
                "请在「环境设置」检查模型路径，或运行 `python download_models.py` 下载 IndexTTS-2 权重。"
            )

        for extra in get_extra_sys_paths(cfg):
            s = str(extra)
            if s not in sys.path:
                sys.path.insert(0, s)

        try:
            from indextts.infer_v2 import IndexTTS2
        except ImportError as exc:
            raise ImportError(
                "未找到 `indextts` 模块。请在「环境设置」中指定包含 `indextts` 的 Python 环境，"
                "或将「IndexTTS-2 源码目录」指向官方 index-tts 仓库 / ComfyUI 节点目录。"
            ) from exc

        init_sig = inspect.signature(IndexTTS2.__init__).parameters
        init_kwargs: dict = {
            "cfg_path": str(model_dir / "config.yaml"),
            "model_dir": str(model_dir),
        }
        use_fp16 = bool(cfg.get("use_fp16", True))
        if "use_fp16" in init_sig:
            init_kwargs["use_fp16"] = use_fp16
        elif "is_fp16" in init_sig:
            init_kwargs["is_fp16"] = use_fp16
        if "use_cuda_kernel" in init_sig:
            init_kwargs["use_cuda_kernel"] = bool(cfg.get("use_cuda_kernel", False))

        self.tts = IndexTTS2(**init_kwargs)
        self.low_vram_active = False

        # 8 GB VRAM optimization: offload unused `qwen_emo` & one-shot `semantic_model`
        # (w2v-bert) to CPU so GPT + S2Mel + BigVGAN stay 100% resident in GPU VRAM
        # with zero shared-memory PCIe paging (e.g. ~170s -> ~8s on 8 GB GPUs).
        if _should_offload_low_vram(cfg.get("low_vram_mode", "auto"), torch):
            self._apply_low_vram_offload()

    def _apply_low_vram_offload(self) -> None:
        torch = self.torch
        try:
            if hasattr(self.tts, "qwen_emo") and hasattr(self.tts.qwen_emo, "model"):
                self.tts.qwen_emo.model.to("cpu")
            if hasattr(self.tts, "semantic_model") and self.tts.semantic_model is not None:
                self.tts.semantic_model.to("cpu")
                if hasattr(self.tts, "semantic_mean"):
                    self.tts.semantic_mean = self.tts.semantic_mean.to("cpu")
                if hasattr(self.tts, "semantic_std"):
                    self.tts.semantic_std = self.tts.semantic_std.to("cpu")
                _tts = self.tts

                @torch.no_grad()
                def _cpu_get_emb(input_features, attention_mask):
                    vq_emb = _tts.semantic_model(
                        input_features=input_features.to("cpu"),
                        attention_mask=attention_mask.to("cpu"),
                        output_hidden_states=True,
                    )
                    feat = (vq_emb.hidden_states[17] - _tts.semantic_mean) / _tts.semantic_std
                    return feat.to(_tts.device)

                self.tts.get_emb = _cpu_get_emb
            torch.cuda.empty_cache()
            self.low_vram_active = True
        except Exception:
            traceback.print_exc(file=sys.stderr)

    def generate(self, job: dict) -> dict:
        torch = self.torch
        text = str(job.get("text", "")).strip()
        if not 1 <= len(text) <= 500:
            raise ValueError("请输入 1–500 个字符的台词文本。")

        refs = load_refs()
        ref_id = str(job.get("reference", ""))
        if ref_id not in refs:
            raise ValueError(f"找不到音色参考：{ref_id}")
        spk_wav = CUSTOM_DIR / refs[ref_id]["file"]
        if not spk_wav.is_file():
            raise FileNotFoundError(f"找不到参考音频文件：{spk_wav}")

        emo_mode = job.get("emo_mode", "vector")
        emo_alpha = float(job.get("emo_alpha", 0.8))
        emo_vec = job.get("emo_vector", None)
        emo_audio = job.get("emo_audio", None)
        speed = float(job.get("speed", 1.0))
        seed = int(job.get("seed", 42))

        torch.manual_seed(seed)
        if torch.cuda.is_available():
            torch.cuda.manual_seed_all(seed)

        infer_params = inspect.signature(self.tts.infer).parameters
        kw: dict = {
            "spk_audio_prompt": str(spk_wav),
            "text": text,
            "output_path": None,  # Return raw PCM to bypass torchaudio.save int16 clipping bug
        }
        if "verbose" in infer_params:
            kw["verbose"] = False
        if "speech_speed" in infer_params:
            kw["speech_speed"] = speed
        elif "speed" in infer_params:
            kw["speed"] = speed

        if emo_mode == "vector" and emo_vec:
            vec_f = [float(x) for x in emo_vec]
            if sum(vec_f) > 0:
                if "emo_vector" in infer_params:
                    kw["emo_vector"] = vec_f
                if "emo_alpha" in infer_params:
                    kw["emo_alpha"] = emo_alpha
        elif emo_mode == "audio" and emo_audio and Path(emo_audio).is_file():
            if "emo_audio_prompt" in infer_params:
                kw["emo_audio_prompt"] = str(emo_audio)
            if "emo_alpha" in infer_params:
                kw["emo_alpha"] = emo_alpha

        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        stem = time.strftime("%Y%m%d-%H%M%S") + f"-seed{seed}"
        out_p = OUTPUT_DIR / (stem + ".wav")

        t0 = time.monotonic()
        ret = self.tts.infer(**kw)

        if isinstance(ret, tuple) and len(ret) == 2:
            sr, wav_data = ret
            n_samples = _write_wav_mono16(out_p, int(sr), wav_data)
            duration = round(n_samples / float(sr), 2)
        else:
            # Fallback if an upstream variant requires a real output_path
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                tmp_path = Path(tmp.name)
            try:
                kw["output_path"] = str(tmp_path)
                self.tts.infer(**kw)
                with wave.open(str(tmp_path), "rb") as wf:
                    sr = wf.getframerate()
                    n_samples = wf.getnframes()
                out_p.write_bytes(tmp_path.read_bytes())
                duration = round(n_samples / float(sr), 2)
            finally:
                tmp_path.unlink(missing_ok=True)

        res = {
            **job,
            "file": str(out_p),
            "ref_name": refs[ref_id]["name"],
            "seconds": duration,
            "sampleRate": int(sr),
            "elapsedSeconds": round(time.monotonic() - t0, 2),
        }
        out_p.with_suffix(".json").write_text(
            json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        return res


def main() -> None:
    proto = sys.stdout
    worker: IndexTTS2Worker | None = None

    def emit(obj: dict) -> None:
        proto.write(json.dumps(obj, ensure_ascii=False) + "\n")
        proto.flush()

    for line in sys.stdin:
        try:
            req = json.loads(line)
            if req.get("command") == "shutdown":
                break
            with contextlib.redirect_stdout(sys.stderr):
                if worker is None:
                    emit({"event": "loading"})
                    cfg = load_config()
                    worker = IndexTTS2Worker(cfg)
                    emit(
                        {
                            "event": "ready",
                            "gpu": worker.gpu_name,
                            "vram_gb": worker.vram_gb,
                            "low_vram": worker.low_vram_active,
                        }
                    )
                res = worker.generate(req)
            emit({"event": "result", "data": res})
        except Exception as e:
            traceback.print_exc(file=sys.stderr)
            emit({"event": "error", "message": str(e)[:500]})


if __name__ == "__main__":
    main()
