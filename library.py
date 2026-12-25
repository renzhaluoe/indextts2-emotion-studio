"""Sample library & safe Recycle Bin cleanup for IndexTTS-2 Emotion Studio."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path


def recycle_files(paths: list[Path]) -> None:
    """Move files to the OS Recycle Bin / Trash without permanent deletion."""
    str_paths = [str(p) for p in paths]
    try:
        from send2trash import send2trash  # type: ignore

        send2trash(str_paths)
        return
    except ImportError:
        pass

    if sys.platform != "win32":
        raise RuntimeError(
            "未安装 send2trash，为防止误删已停止清理。请运行 `pip install send2trash` 后重试。"
        )

    import ctypes
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [
            ("hwnd", wintypes.HWND),
            ("wFunc", wintypes.UINT),
            ("pFrom", wintypes.LPCWSTR),
            ("pTo", wintypes.LPCWSTR),
            ("fFlags", ctypes.c_uint16),
            ("fAnyOperationsAborted", wintypes.BOOL),
            ("hNameMappings", ctypes.c_void_p),
            ("lpszProgressTitle", wintypes.LPCWSTR),
        ]

    op = SHFILEOPSTRUCTW()
    op.wFunc = 3  # FO_DELETE
    op.pFrom = "\0".join(str_paths) + "\0\0"
    op.fFlags = 0x0040 | 0x0010 | 0x0004  # FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT
    res = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if res != 0 or op.fAnyOperationsAborted:
        raise RuntimeError(f"Windows 回收站移动失败（错误码 {res}）")


class SampleLibrary:
    """Manages generated audio outputs, metadata JSONs, and favorite locks."""

    def __init__(self, app_dir: str | Path):
        self.app = Path(app_dir).resolve()
        self.output = self.app / "outputs"
        self.favorites = self.app / "favorites.json"

    def keys(self) -> set[str]:
        if not self.favorites.exists():
            return set()
        data = json.loads(self.favorites.read_text(encoding="utf-8"))
        if not isinstance(data, list) or not all(isinstance(x, str) for x in data):
            raise ValueError("保留清单 favorites.json 已损坏，已停止清理。")
        return set(data)

    def paths(self, key: str) -> list[Path]:
        if not key or Path(key).name != key or key in (".", ".."):
            raise ValueError("无效的试听标识。")
        self.output.mkdir(exist_ok=True)
        root = self.output.resolve()
        result = [self.output / (key + ext) for ext in (".wav", ".json")]
        for p in result:
            if p.resolve().parent != root or p.is_symlink():
                raise ValueError("文件路径不在试听输出目录，拒绝操作。")
        return result

    def records(self) -> list[dict]:
        self.output.mkdir(exist_ok=True)
        keep = self.keys()
        rows: list[dict] = []
        for metadata in sorted(self.output.glob("*.json")):
            try:
                key = metadata.stem
                wav, meta = self.paths(key)
                if not wav.is_file():
                    continue
                row = json.loads(meta.read_text(encoding="utf-8"))
                assert all(x in row for x in ("seed", "reference", "speed", "seconds", "text"))
                row.update(file=str(wav.resolve()), key=key, favorite=key in keep)
                rows.append(row)
            except (ValueError, KeyError, AssertionError, OSError):
                continue
        return rows

    def set_favorite(self, keys: list[str], value: bool) -> None:
        keep = self.keys()
        for key in keys:
            self.paths(key)
            if value:
                keep.add(key)
            else:
                keep.discard(key)
        temp = self.favorites.with_suffix(".tmp")
        temp.write_text(json.dumps(sorted(keep), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(temp, self.favorites)

    def eligible(self, keys: list[str]) -> list[str]:
        keep = self.keys()
        result: list[str] = []
        for key in dict.fromkeys(keys):
            paths = self.paths(key)
            if key not in keep and any(p.is_file() for p in paths):
                result.append(key)
        return result

    def recycle(self, keys: list[str]) -> list[str]:
        candidates = self.eligible(keys)
        done: list[str] = []
        for key in candidates:
            paths = [p for p in self.paths(key) if p.is_file()]
            try:
                recycle_files(paths)
            except Exception as e:
                raise RuntimeError(
                    f"移入回收站失败，已停止（不会改为永久删除）。已完成 {len(done)} 条。{e}"
                ) from e
            if any(p.exists() for p in paths):
                raise RuntimeError("有文件未能移入回收站，已停止。")
            done.append(key)
        return done

    def size(self) -> int:
        if not self.output.exists():
            return 0
        return sum(
            p.stat().st_size
            for p in self.output.glob("*")
            if p.is_file() and p.suffix in (".wav", ".json")
        )
