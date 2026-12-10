#!/usr/bin/env python3
"""Fast model downloader for ComfyUI on Google Colab (supports env vars for `colab exec -f` and CLI args)."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

MODELS_ROOT = Path("/content/ComfyUI/models")
VALID_SUBDIRS = {
    "checkpoints",
    "diffusion_models",
    "unet",
    "vae",
    "loras",
    "text_encoders",
    "clip",
    "clip_vision",
    "controlnet",
    "upscale_models",
    "embeddings",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Download a ComfyUI model directly onto Colab.")
    parser.add_argument("--url", default=os.environ.get("MODEL_URL", ""), help="Direct download URL")
    parser.add_argument(
        "--subdir",
        default=os.environ.get("MODEL_SUBDIR", "checkpoints"),
        help=f"Target model subdirectory under {MODELS_ROOT}",
    )
    parser.add_argument("--filename", default=os.environ.get("MODEL_FILENAME", ""), help="Optional target filename")
    parser.add_argument("--hf-repo", default=os.environ.get("HF_REPO", ""), help="HuggingFace repo_id (e.g. org/repo)")
    parser.add_argument("--hf-file", default=os.environ.get("HF_FILE", ""), help="File path inside HuggingFace repo")
    args, _ = parser.parse_known_args()
    return args


def _attach_civitai_token(url: str, token: str) -> str:
    parsed = urlparse(url)
    if "civitai.com" not in parsed.netloc.lower() or not token:
        return url
    qs = parse_qs(parsed.query, keep_blank_values=True)
    if "token" in qs:
        return url
    new_query = f"{parsed.query}&{urlencode({'token': token})}" if parsed.query else urlencode({"token": token})
    return urlunparse(parsed._replace(query=new_query))


def _ensure_aria2() -> None:
    if shutil.which("aria2c"):
        return
    subprocess.run(["apt-get", "update", "-qq"], check=True)
    subprocess.run(["apt-get", "install", "-y", "-qq", "aria2"], check=True)


def _format_size(size_bytes: int) -> str:
    mb = size_bytes / (1024 * 1024)
    if mb >= 1024:
        return f"{mb / 1024:.2f} GB"
    return f"{mb:.1f} MB"


def download_via_aria2(url: str, target_dir: Path, filename: str, hf_token: str, civitai_token: str) -> Path:
    _ensure_aria2()
    final_url = _attach_civitai_token(url, civitai_token)
    cmd = [
        "aria2c",
        "-x",
        "16",
        "-s",
        "16",
        "-k",
        "1M",
        "--continue=true",
        "--auto-file-renaming=false",
        "--console-log-level=warn",
        "--summary-interval=10",
        "-d",
        str(target_dir),
    ]
    parsed = urlparse(final_url)
    if hf_token and "huggingface.co" in parsed.netloc.lower():
        cmd.extend(["--header", f"Authorization: Bearer {hf_token}"])
    if filename:
        cmd.extend(["-o", filename])
    cmd.append(final_url)

    print(f"[download] aria2c -> {target_dir}", flush=True)
    subprocess.run(cmd, check=True)

    if filename:
        out_path = target_dir / filename
    else:
        guessed = Path(parsed.path).name
        out_path = target_dir / guessed if guessed else target_dir
    return out_path


def download_via_hf(repo_id: str, hf_file: str, target_dir: Path, hf_token: str) -> Path:
    os.environ["HF_HUB_ENABLE_HF_TRANSFER"] = "1"
    from huggingface_hub import hf_hub_download

    print(f"[download] hf_hub_download {repo_id}/{hf_file} -> {target_dir}", flush=True)
    downloaded = hf_hub_download(
        repo_id=repo_id,
        filename=hf_file,
        local_dir=str(target_dir),
        token=hf_token or None,
    )
    return Path(downloaded)


def main() -> None:
    args = parse_args()
    subdir = args.subdir.strip().strip("/")
    if subdir not in VALID_SUBDIRS:
        print(f"Invalid MODEL_SUBDIR '{subdir}'. Allowed: {sorted(VALID_SUBDIRS)}", file=sys.stderr)
        sys.exit(2)

    target_dir = MODELS_ROOT / subdir
    target_dir.mkdir(parents=True, exist_ok=True)

    hf_token = os.environ.get("HF_TOKEN", "").strip()
    civitai_token = os.environ.get("CIVITAI_TOKEN", "").strip()

    if args.hf_repo and args.hf_file:
        out_path = download_via_hf(args.hf_repo.strip(), args.hf_file.strip(), target_dir, hf_token)
    elif args.url:
        out_path = download_via_aria2(args.url.strip(), target_dir, args.filename.strip(), hf_token, civitai_token)
    else:
        print("Provide either MODEL_URL (--url) or HF_REPO + HF_FILE (--hf-repo + --hf-file).", file=sys.stderr)
        sys.exit(2)

    if out_path.is_file():
        print(f"SAVED_PATH={out_path}", flush=True)
        print(f"SAVED_SIZE={_format_size(out_path.stat().st_size)}", flush=True)
    else:
        print(f"SAVED_DIR={out_path}", flush=True)


if __name__ == "__main__":
    main()
