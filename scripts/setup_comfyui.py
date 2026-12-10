#!/usr/bin/env python3
"""Idempotent ComfyUI + ComfyUI-Manager + Cloudflared setup script for Google Colab."""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

COMFY_DIR = Path("/content/ComfyUI")
MANAGER_DIR = COMFY_DIR / "custom_nodes" / "ComfyUI-Manager"
DEPS_MARKER = COMFY_DIR / ".deps_installed"
COMFY_LOG = Path("/content/comfyui.log")
TUNNEL_LOG = Path("/content/cloudflared.log")
CLOUDFLARED_BIN = Path("/usr/local/bin/cloudflared")
CLOUDFLARED_URL = (
    "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64"
)
TRYCLOUDFLARE_RE = re.compile(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com")


def log(msg: str) -> None:
    print(f"[comfy-setup] {msg}", flush=True)


def run_cmd(cmd: list[str], cwd: Path | None = None, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=str(cwd) if cwd else None, check=check)


def print_hardware_info() -> str:
    gpu_summary = "CPU (no NVIDIA GPU detected)"
    if shutil.which("nvidia-smi"):
        res = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.total,memory.used,memory.free",
                "--format=csv,noheader",
            ],
            capture_output=True,
            text=True,
        )
        if res.returncode == 0 and res.stdout.strip():
            gpu_summary = " | ".join(line.strip() for line in res.stdout.strip().splitlines())
    log(f"GPU: {gpu_summary}")

    df = subprocess.run(["df", "-h", "/content"], capture_output=True, text=True)
    if df.returncode == 0 and df.stdout.strip():
        for line in df.stdout.strip().splitlines():
            log(f"Disk: {line}")
    return gpu_summary


def ensure_aria2() -> None:
    if shutil.which("aria2c"):
        return
    log("Installing aria2...")
    run_cmd(["apt-get", "update", "-qq"])
    run_cmd(["apt-get", "install", "-y", "-qq", "aria2"])


def ensure_repos() -> None:
    if not (COMFY_DIR / "main.py").exists():
        log("Cloning ComfyUI...")
        run_cmd(["git", "clone", "--depth", "1", "https://github.com/comfyanonymous/ComfyUI.git", str(COMFY_DIR)])
    else:
        log("ComfyUI already present, skipping clone.")

    MANAGER_DIR.parent.mkdir(parents=True, exist_ok=True)
    if not MANAGER_DIR.exists():
        log("Cloning ComfyUI-Manager...")
        run_cmd(
            [
                "git",
                "clone",
                "--depth",
                "1",
                "https://github.com/ltdrdata/ComfyUI-Manager.git",
                str(MANAGER_DIR),
            ]
        )
    else:
        log("ComfyUI-Manager already present, skipping clone.")


def _filter_preinstalled_torch(req_path: Path) -> Path | None:
    if not req_path.exists():
        return None
    skip_pkgs = {
        pkg
        for pkg in ("torch", "torchvision", "torchaudio")
        if importlib.util.find_spec(pkg) is not None
    }
    lines: list[str] = []
    for raw in req_path.read_text(encoding="utf-8").splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        pkg_name = re.split(r"[<>=!~;\[\s]", stripped, maxsplit=1)[0].lower()
        if pkg_name in skip_pkgs:
            continue
        lines.append(raw)
    if not lines:
        return None
    tmp = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8")
    tmp.write("\n".join(lines) + "\n")
    tmp.close()
    return Path(tmp.name)


def _pip_install(args: list[str]) -> None:
    if shutil.which("uv"):
        cmd = ["uv", "pip", "install", "--system", "-q", *args]
    else:
        cmd = [sys.executable, "-m", "pip", "install", "-q", *args]
    run_cmd(cmd)


def ensure_dependencies() -> None:
    if DEPS_MARKER.exists():
        log("Python dependencies already installed, skipping.")
        return

    log("Installing ComfyUI & ComfyUI-Manager Python dependencies...")
    temp_files: list[Path] = []
    try:
        install_args: list[str] = []
        for req in (COMFY_DIR / "requirements.txt", MANAGER_DIR / "requirements.txt"):
            filtered = _filter_preinstalled_torch(req)
            if filtered is not None:
                temp_files.append(filtered)
                install_args.extend(["-r", str(filtered)])
        install_args.extend(["huggingface_hub", "hf_transfer"])
        _pip_install(install_args)
    finally:
        for tmp in temp_files:
            tmp.unlink(missing_ok=True)

    DEPS_MARKER.write_text("ok\n", encoding="utf-8")
    log("Dependencies installed.")


def ensure_cloudflared() -> None:
    if CLOUDFLARED_BIN.exists() or shutil.which("cloudflared"):
        return
    log("Downloading cloudflared...")
    urllib.request.urlretrieve(CLOUDFLARED_URL, str(CLOUDFLARED_BIN))
    os.chmod(CLOUDFLARED_BIN, 0o755)


def is_comfy_healthy() -> bool:
    try:
        with urllib.request.urlopen("http://127.0.0.1:8188/system_stats", timeout=2) as resp:
            return resp.status == 200
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def tail_lines(path: Path, n: int = 60) -> str:
    if not path.exists():
        return ""
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    return "\n".join(lines[-n:])


def ensure_comfy_running() -> None:
    if is_comfy_healthy():
        log("ComfyUI is already running on port 8188.")
        return

    log("Starting ComfyUI server on 0.0.0.0:8188...")
    log_fh = COMFY_LOG.open("w", encoding="utf-8")
    proc = subprocess.Popen(
        [
            sys.executable,
            "main.py",
            "--listen",
            "0.0.0.0",
            "--port",
            "8188",
            "--enable-cors-header",
        ],
        cwd=str(COMFY_DIR),
        stdin=subprocess.DEVNULL,
        stdout=log_fh,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    log_fh.close()

    deadline = time.monotonic() + 150
    while time.monotonic() < deadline:
        if is_comfy_healthy():
            log("ComfyUI is ready.")
            return
        if proc.poll() is not None:
            log("ComfyUI process exited prematurely. Last 60 lines of log:")
            print(tail_lines(COMFY_LOG, 60), flush=True)
            sys.exit(1)
        time.sleep(2)

    log("Timed out waiting for ComfyUI on port 8188. Last 60 lines of log:")
    print(tail_lines(COMFY_LOG, 60), flush=True)
    sys.exit(1)


def _extract_tunnel_url() -> str | None:
    if not TUNNEL_LOG.exists():
        return None
    text = TUNNEL_LOG.read_text(encoding="utf-8", errors="replace")
    matches = TRYCLOUDFLARE_RE.findall(text)
    return matches[-1] if matches else None


def _is_cloudflared_running() -> bool:
    res = subprocess.run(["pgrep", "-f", "cloudflared tunnel"], capture_output=True)
    return res.returncode == 0


def ensure_tunnel_running() -> str:
    existing_url = _extract_tunnel_url()
    if _is_cloudflared_running() and existing_url:
        log("Reusing active Cloudflared tunnel.")
        return existing_url

    subprocess.run(["pkill", "-f", "cloudflared tunnel"], capture_output=True)
    time.sleep(0.5)

    cf_bin = str(CLOUDFLARED_BIN) if CLOUDFLARED_BIN.exists() else (shutil.which("cloudflared") or "cloudflared")
    log("Starting Cloudflared tunnel...")
    log_fh = TUNNEL_LOG.open("w", encoding="utf-8")
    proc = subprocess.Popen(
        [cf_bin, "tunnel", "--url", "http://127.0.0.1:8188", "--no-autoupdate"],
        stdin=subprocess.DEVNULL,
        stdout=log_fh,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    log_fh.close()

    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        url = _extract_tunnel_url()
        if url:
            return url
        if proc.poll() is not None:
            log("Cloudflared exited unexpectedly:")
            print(tail_lines(TUNNEL_LOG, 40), flush=True)
            sys.exit(1)
        time.sleep(1)

    log("Timed out waiting for trycloudflare.com URL:")
    print(tail_lines(TUNNEL_LOG, 40), flush=True)
    sys.exit(1)


def main() -> None:
    gpu_summary = print_hardware_info()
    ensure_aria2()
    ensure_repos()
    ensure_dependencies()
    ensure_cloudflared()
    ensure_comfy_running()
    tunnel_url = ensure_tunnel_running()

    print("\n=== COMFYUI READY ===", flush=True)
    print(f"COMFYUI_URL={tunnel_url}", flush=True)
    print(f"GPU={gpu_summary}", flush=True)
    print(f"COMFYUI_DIR={COMFY_DIR}", flush=True)
    print(f"MODELS_DIR={COMFY_DIR / 'models'}", flush=True)
    print(f"OUTPUT_DIR={COMFY_DIR / 'output'}", flush=True)
    print(f"LOGS={COMFY_LOG}, {TUNNEL_LOG}", flush=True)


if __name__ == "__main__":
    main()
