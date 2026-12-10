---
name: colab-comfyui
description: Run and manage ComfyUI (+ ComfyUI-Manager) on Google Colab via google-colab-cli — provision GPU runtimes, expose Web UI via Cloudflared, fast-pull HuggingFace/Civitai models, operate ComfyUI via HTTP API or sync visual workflows, download outputs, and verify zero billing on stop.
---

# Colab ComfyUI Operator

Operate ComfyUI on Google Colab directly from Antigravity using Google's official `colab` CLI (`google-colab-cli`), with zero VS Code or custom MCP server required.

## Executable Path Fallback

`colab` is installed via `uv tool install google-colab-cli`. If `colab` is not yet on the current shell's `PATH`, invoke `$HOME\.local\bin\colab.exe` (Windows) or `~/.local/bin/colab` (macOS/Linux).

## Mandatory Safety & Lifecycle Rules

1. **Do NOT auto-stop after launching ComfyUI**: ComfyUI is a persistent interactive web service. Keep the Colab session running while the user uses the web UI, and **only** run `colab stop` when the user explicitly asks to shut down (or confirms they are done).
2. **Preserve outputs before stopping**: Stopping a Colab VM permanently destroys `/content`. Before running `colab stop`, list `/content/ComfyUI/output` and confirm whether generated images/videos should be downloaded locally first.
3. **Confirm zero burn rate after stopping**: After `colab stop -s <name>`, always run `colab sessions` and `colab usage` to verify no active runtime remains and `Usage rate: 0.00/hr`.
4. **Never run interactive TTY commands from the agent**: Do not invoke `colab repl`, bare `colab ssh` (without `-- <cmd>`), `colab auth`, or `colab drivemount` from an agent shell — they expect a human TTY and will hang.

---

## Workflow

### 1. Prerequisites & First-Time Login (Human)

Before the first run, the user must complete Google OAuth2 sign-in in their own terminal (opens browser consent flow and caches credentials in the OS keyring):

```powershell
colab whoami
```

If `colab whoami` or `colab usage` returns 401/403 or fails auth, ask the user to re-authenticate in their terminal with `colab --auth=oauth2 whoami`.

### 2. Provision a GPU Runtime

Default to `L4` (22.5 GB VRAM, best cost/performance for Flux/SDXL). Use `T4` for lighter SD1.5/SDXL tests, or `A100` for heavy video/full-precision models. Always pass `-s <name>` (e.g. `-s comfy`):

```powershell
colab new -s comfy --gpu L4
```

Check existing sessions first with `colab sessions` so you don't accidentally allocate a duplicate billable VM.

### 3. Start ComfyUI + ComfyUI-Manager + Public URL

Execute [setup_comfyui.py](./scripts/setup_comfyui.py) on the remote VM with an extended timeout (first-time clone + dependency install takes ~1–3 minutes):

```powershell
colab exec -s comfy --timeout 300 -f "<skill-dir>/scripts/setup_comfyui.py"
```

*(Where `<skill-dir>` is the folder containing this `SKILL.md`, e.g. `~/.gemini/config/skills/colab-comfyui`.)*

The script is **idempotent**: re-running it reuses an already-running ComfyUI/Cloudflared tunnel or restarts them cleanly if one died. Return the printed `COMFYUI_URL=https://...trycloudflare.com` link and GPU model to the user so they can open ComfyUI in their browser.

**Idle Keep-Alive Tip:** When using ComfyUI solely via the Cloudflared URL without notebook kernel activity, Google Colab may reclaim the VM after ~25–30 minutes of perceived inactivity. Run `colab url -s comfy` and optionally share the official Colab Web URL so the user can keep it open in a background browser tab.

### 4. Fast-Pull Models onto Colab (Optional)

Run [download_model.py](./scripts/download_model.py) on the remote VM using `--env` flags (because `colab exec -f` passes parameters via `--env`):

- **Direct URL (Civitai / HuggingFace direct file / mirror):**
  ```powershell
  colab exec -s comfy --timeout 300 --env "MODEL_URL=<url>" --env "MODEL_SUBDIR=checkpoints" --env "MODEL_FILENAME=<optional.safetensors>" -f "<skill-dir>/scripts/download_model.py"
  ```
  *(Pass `--env "HF_TOKEN=..."` or `--env "CIVITAI_TOKEN=..."` at runtime when downloading gated/private models; never hardcode tokens into scripts or git-tracked files.)*

- **HuggingFace repo + file (`hf_transfer` accelerated):**
  ```powershell
  colab exec -s comfy --timeout 300 --env "HF_REPO=black-forest-labs/FLUX.1-dev" --env "HF_FILE=flux1-dev.safetensors" --env "MODEL_SUBDIR=diffusion_models" --env "HF_TOKEN=..." -f "<skill-dir>/scripts/download_model.py"
  ```

Valid `MODEL_SUBDIR` values: `checkpoints`, `diffusion_models`, `unet`, `vae`, `loras`, `text_encoders`, `clip`, `clip_vision`, `controlnet`, `upscale_models`, `embeddings`.

### 5. Direct ComfyUI HTTP API & Visual Workflow Sync (Optional)

Once `COMFYUI_URL` is live, the agent can also drive ComfyUI programmatically without manual browser clicking:

- **Headless API Control:**
  - Verify service & VRAM: `GET {COMFYUI_URL}/system_stats`
  - Upload reference images: `POST {COMFYUI_URL}/upload/image`
  - Queue generation jobs: `POST {COMFYUI_URL}/prompt`
  - Poll completion & download outputs locally: `GET {COMFYUI_URL}/history/{prompt_id}` and `GET {COMFYUI_URL}/view?filename=<name>&type=output`
- **Visual Canvas Sync:** Jobs submitted via `POST /prompt` run headless and do **not** appear in the ComfyUI Web UI "Workflows" sidebar. To let the user inspect or tweak the node graph visually in the browser, upload a LiteGraph `.json` via:
  ```text
  POST {COMFYUI_URL}/api/userdata/workflows%2F<name>.json?overwrite=true
  ```
  (or via `colab upload -s comfy ./workflow.json /content/ComfyUI/user/default/workflows/workflow.json`), and save a local backup copy for easy drag-and-drop reuse.

### 6. Upload Workflows & Download Outputs

- **Upload a local workflow or input asset:**
  ```powershell
  colab upload -s comfy ./workflow.json /content/ComfyUI/user/default/workflows/workflow.json
  ```
- **List generated outputs on Colab:**
  ```powershell
  colab ls -s comfy /content/ComfyUI/output
  ```
- **Download a generated file:**
  ```powershell
  colab download -s comfy /content/ComfyUI/output/ComfyUI_00001_.png ./outputs/ComfyUI_00001_.png
  ```
- **Batch-download all outputs as a zip archive** (when there are many files):
  ```powershell
  echo '!cd /content/ComfyUI && zip -rq /content/comfy_outputs.zip output' | colab exec -s comfy --timeout 120
  colab download -s comfy /content/comfy_outputs.zip ./comfy_outputs.zip
  ```

### 7. Inspect Status, Logs & Compute Units

- Check CU balance & burn rate:
  ```powershell
  colab usage
  ```
- Check active instances & runtime status:
  ```powershell
  colab sessions
  colab status -s comfy
  ```
- Tail ComfyUI / tunnel logs if something failed:
  ```powershell
  echo '!tail -n 60 /content/comfyui.log' | colab exec -s comfy
  ```
- Get the standard Google Colab Web UI URL (also useful as an idle keep-alive tab):
  ```powershell
  colab url -s comfy
  ```

### 8. Stop & Verify Zero Billing

Once the user confirms outputs are saved or no longer needed:

```powershell
colab stop -s comfy
colab sessions
colab usage
```

Confirm in your reply that the session was stopped and `Usage rate: 0.00/hr`.
