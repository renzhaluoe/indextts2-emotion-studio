"""Download IndexTTS-2 model checkpoints from HuggingFace or ModelScope.

Usage:
    python download_models.py --source modelscope
    python download_models.py --source huggingface --dir checkpoints
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from config import check_model_files, get_model_dir, load_config  # noqa: E402

REPO_ID = "IndexTeam/IndexTTS-2"


def download_from_modelscope(target_dir: Path) -> None:
    try:
        from modelscope import snapshot_download  # type: ignore
    except ImportError:
        print("请先安装 modelscope：`pip install modelscope`", file=sys.stderr)
        sys.exit(1)
    print(f"正在从 ModelScope 下载 {REPO_ID} 到 {target_dir} ...")
    snapshot_download(REPO_ID, local_dir=str(target_dir))


def download_from_huggingface(target_dir: Path) -> None:
    try:
        from huggingface_hub import snapshot_download  # type: ignore
    except ImportError:
        print("请先安装 huggingface_hub：`pip install huggingface-hub`", file=sys.stderr)
        sys.exit(1)
    print(f"正在从 HuggingFace 下载 {REPO_ID} 到 {target_dir} ...")
    snapshot_download(repo_id=REPO_ID, local_dir=str(target_dir))


def main() -> None:
    cfg = load_config()
    default_dir = get_model_dir(cfg)

    parser = argparse.ArgumentParser(description="Download IndexTTS-2 checkpoints")
    parser.add_argument(
        "--source",
        choices=["modelscope", "huggingface"],
        default="modelscope",
        help="Download mirror (default: modelscope, faster in China)",
    )
    parser.add_argument(
        "--dir",
        type=Path,
        default=default_dir,
        help=f"Target checkpoint directory (default: {default_dir})",
    )
    args = parser.parse_args()

    target_dir = args.dir.resolve()
    target_dir.mkdir(parents=True, exist_ok=True)

    if args.source == "modelscope":
        download_from_modelscope(target_dir)
    else:
        download_from_huggingface(target_dir)

    missing = check_model_files(target_dir)
    if missing:
        print(f"⚠ 下载完成，但仍缺少文件：{', '.join(missing)}", file=sys.stderr)
        sys.exit(1)
    print(f"✓ 所有 IndexTTS-2 模型文件已就绪：{target_dir}")


if __name__ == "__main__":
    main()
