# colab-comfyui-skill

A lightweight Agent Skill for running and managing **ComfyUI (+ ComfyUI-Manager)** on **Google Colab** using Google's official [`google-colab-cli`](https://pypi.org/project/google-colab-cli/) (`colab`) — no custom MCP server, no Node.js bridge, and no fragile private-API hacks.

Compatible with **Antigravity**, **Claude Code**, **Cursor**, **Codex**, and any agent supporting the `SKILL.md` convention.

> 基于官方 `google-colab-cli` 在 Google Colab 一键拉起 ComfyUI + ComfyUI-Manager + Cloudflared 公网画布的 Agent Skill：支持高速拉模、API 驱动生图与可视化工作流同步、成品下载及关机零计费校验。

## Features

- **Idempotent One-Command Launch (`scripts/setup_comfyui.py`)**: Detects GPU/disk, installs `aria2`, clones ComfyUI + ComfyUI-Manager, installs missing Python dependencies (reusing Colab's preinstalled PyTorch), and exposes a public `trycloudflare.com` URL.
- **High-Speed Model Pulling (`scripts/download_model.py`)**: Supports 16-connection `aria2c` downloads (HuggingFace / Civitai / direct mirrors) and `hf_transfer`-accelerated `hf_hub_download`.
- **Headless HTTP API + Visual Canvas Sync**: Run workflows via `POST /prompt`, download results via `/view`, or push LiteGraph `.json` files via `/api/userdata/workflows%2F...` so the node graph appears directly in the ComfyUI Web UI.
- **Idle Keep-Alive & Billing-Safe Lifecycle**: Reminds agents to never auto-stop an interactive ComfyUI session, exposes `colab url` for keep-alive tabs, prompts to back up `/content/ComfyUI/output` before stopping, and verifies `Usage rate: 0.00/hr` via `colab usage`.

## Prerequisites

1. Install Google's official CLI:
   ```bash
   uv tool install google-colab-cli
   ```
2. Complete one-time Google OAuth2 login in your terminal:
   ```bash
   colab whoami
   ```

## Installation

### Antigravity (Global)
```bash
git clone https://github.com/Dmxynts/colab-comfyui-skill.git ~/.gemini/config/skills/colab-comfyui
```

### Claude Code (Global)
```bash
git clone https://github.com/Dmxynts/colab-comfyui-skill.git ~/.claude/skills/colab-comfyui
```

### Project-Local (`.agents/skills`)
```bash
git clone https://github.com/Dmxynts/colab-comfyui-skill.git .agents/skills/colab-comfyui
```

## Quick Usage (CLI Reference)

```powershell
# 1. Start an L4 GPU runtime
colab new -s comfy --gpu L4

# 2. Launch ComfyUI + ComfyUI-Manager + Cloudflared tunnel
colab exec -s comfy --timeout 300 -f scripts/setup_comfyui.py

# 3. Pull a model from HuggingFace (fast hf_transfer)
colab exec -s comfy --timeout 300 --env "HF_REPO=black-forest-labs/FLUX.1-dev" --env "HF_FILE=flux1-dev.safetensors" --env "MODEL_SUBDIR=diffusion_models" -f scripts/download_model.py

# 4. Stop and confirm zero billing
colab stop -s comfy
colab sessions
colab usage
```

## Structure

```text
colab-comfyui-skill/
├── SKILL.md                    # Agent skill contract & lifecycle rules
├── scripts/
│   ├── setup_comfyui.py        # Idempotent ComfyUI + Manager + Cloudflared launcher
│   └── download_model.py       # High-speed HuggingFace / Civitai model downloader
├── LICENSE
└── README.md
```

## License

[MIT](./LICENSE)
