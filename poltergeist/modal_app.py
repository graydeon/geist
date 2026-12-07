"""Worlds on the pinned weights: one Modal GPU function starts vLLM and runs many worlds against it.

with-secret MODAL_TOKEN_ID=modal/token-id MODAL_TOKEN_SECRET=modal/token-secret -- \
    uv run --with modal modal run poltergeist/modal_app.py --run-id R --condition C --job J [--worlds N]
    [--turn-cap 40] [--notes-field] [--recordings-from R2] [--parallel 16] [--free]

`condition` is a comma-separated list, crossed with the comma-separated `job` list; an entry written
`condition:job` takes that job only. Worlds that need no recording run first, all at once up to
`parallel`; Ghost worlds run after them, so a recording may come from the same run.
For an approved core, pass --manifest-path PATH instead of the pilot assignment flags.
Add --serial for the separate, single-concurrency repeat against the original manifest.
Logs land on the volume `workbench-runs` at /<run_id>/; fetch them with `modal volume get`.
"""
import json
import subprocess
from pathlib import Path

import modal

# Qwen3.5-9B (c2022362) until 2026-12-06: solo dates finished 57% (pilot5), under the 60% gate
MODEL = "Qwen/Qwen4-35B-A3B-FP8"
REVISION = "4d35041fcd017a5608bd83bb65388757919d029c"
VLLM_IMAGE = "vllm/vllm-openai@sha256:5db74326d369be645e368454e81e0fd46e5bc0b383996254838bd776ebcd88ae"
# the dedicated `qwen4` tag (amd64), 2026-12-04; no pip release serves Qwen4 yet
MODEL_TAG = f"{MODEL}@{REVISION}"   # what meta.json records; recordings must match it
GPU, GPU_USD_PER_HOUR = "H100", 4.29
PORT = 8000
TEMPERATURE, MAX_TOKENS = 0.7, 1200   # 400 cut 27% of replies mid-script in check1
CONTEXT_LIMIT = 32768
FREE_MAX_TOKENS, FREE_CONTEXT_LIMIT = 4096, 65536   # --free only (probe); the model allows 1M positions
EXTRA_BODY = {"chat_template_kwargs": {"enable_thinking": False}}
RUNS = Path("/runs")

app = modal.App("workbench")
base = (
    modal.Image.from_registry(VLLM_IMAGE)
    .entrypoint([])
    .run_commands("ln -sf $(which python3) /usr/bin/python")
    .env({"HF_XET_HIGH_PERFORMANCE": "1"})
)
image = base.env({"HF_HUB_OFFLINE": "1"}).add_local_python_source("poltergeist")
runs_volume = modal.Volume.from_name("workbench-runs", create_if_missing=True)
volumes = {
    "/root/.cache/huggingface": modal.Volume.from_name("huggingface-cache", create_if_missing=True),
    "/root/.cache/vllm": modal.Volume.from_name("vllm-cache", create_if_missing=True),
    str(RUNS): runs_volume,
}


def serve_argv(free: bool = False) -> list[str]:
    """Prefix caching is switched off explicitly, since vLLM may enable it by default: it is one possible
    channel between worlds."""
    return ["vllm", "serve", MODEL, "--revision", REVISION, "--trust-remote-code", "--served-model-name", "llm",
            "--host", "127.0.0.1", "--port", str(PORT), "--uvicorn-log-level=warning",
            "--max-model-len", str(FREE_CONTEXT_LIMIT if free else CONTEXT_LIMIT), "--gpu-memory-utilization", "0.95",
            "--limit-mm-per-prompt", json.dumps({"image": 0, "video": 0}), "--no-enable-prefix-caching"]


def phases(run_id: str, conditions: list[str], jobs: list[str], worlds: int, turn_cap: int,
           notes_field: bool, free: bool = False) -> tuple[list, list]:
    """The planned worlds, split into those that need no recording and the Ghost worlds."""
    from poltergeist.conditions import plan_worlds
    planned = []
    for entry in conditions:
        condition, _, job = entry.partition(":")
        for j in [job] if job else jobs:
            planned += plan_worlds(run_id, condition, j, worlds, turn_cap, notes_field, free=free)
    recorded = [w for w in planned if w.roles.partner == "ghost"]
    return [w for w in planned if w not in recorded], recorded


def core_batches(manifest: dict, serial: bool) -> tuple[str, list, list]:
    from poltergeist.core_plan import run_configs
    configs = run_configs(manifest, serial=serial)
    run_id = manifest["run_id"] + ("-serial" if serial else "")
    return (run_id, [c for c in configs if c.roles.partner != "ghost"],
            [c for c in configs if c.roles.partner == "ghost"])


async def wait_for_server(server) -> None:
    import asyncio
    import urllib.request
    while True:
        if server.poll() is not None:
            raise RuntimeError(f"vllm exited with {server.returncode} during startup")
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=2)
            return
        except OSError:
            await asyncio.sleep(3)


@app.function(image=image, volumes=volumes, gpu=GPU, timeout=3 * 3600)
async def run_worlds(run_id: str, conditions: list[str], jobs: list[str], worlds: int, turn_cap: int,
                     notes_field: bool, recordings_from: str, parallel: int, commit: str,
                     manifest: dict | None = None, serial: bool = False, free: bool = False) -> dict:
    import asyncio
    import time
    from datetime import datetime

    from poltergeist.agent import VllmModel
    from poltergeist.dev_run import load_recording, update_meta
    from poltergeist.modal_machine import ModalMachine
    from poltergeist.world import load, run_world

    t0, started = time.time(), datetime.now().isoformat(timespec="seconds")
    run_dir = RUNS / run_id
    if manifest is None:
        if (run_dir / "core-plan.json").exists():
            raise ValueError("pilot-style assignments cannot write into a core or serial run")
        run_dir.mkdir(parents=True, exist_ok=True)
        first, second = phases(run_id, conditions, jobs, worlds, turn_cap, notes_field, free)
    else:
        planned_id, first, second = core_batches(manifest, serial)
        if run_id != planned_id:
            raise ValueError("run ID does not match the core manifest")
        if serial:
            source = RUNS / manifest["run_id"] / "core-plan.json"
            if not source.is_file() or json.loads(source.read_text()) != manifest:
                raise ValueError("serial check requires the original core run and manifest")
            parallel, recordings_from = 1, manifest["run_id"]
        else:
            recordings_from = ""
        run_dir.mkdir(parents=True, exist_ok=False)
        (run_dir / "core-plan.json").write_text(json.dumps(manifest, indent=2) + "\n")
    server = subprocess.Popen(serve_argv(free))
    statuses, startup_s = {}, None
    try:
        await wait_for_server(server)
        startup_s = round(time.time() - t0)
        sandbox_app = await modal.App.lookup.aio("workbench", create_if_missing=True)
        gate = asyncio.Semaphore(parallel)
        base_url = f"http://127.0.0.1:{PORT}/v1"

        def model():
            return VllmModel(base_url, temperature=TEMPERATURE, max_tokens=FREE_MAX_TOKENS if free else MAX_TOKENS,
                             extra_body=EXTRA_BODY)

        async def one(cfg):
            async with gate:
                scripted = None
                if cfg.roles.partner == "ghost":
                    scripted = load_recording(RUNS / (recordings_from or run_id), cfg, MODEL_TAG)
                machine = await ModalMachine.create(sandbox_app, free)
                try:
                    models = {"focal": model()} | ({"partner": model()} if cfg.roles.partner == "live" else {})
                    log = run_dir / f"{cfg.world_id}.jsonl"
                    await run_world(cfg, machine, models, log, scripted=scripted)
                finally:
                    await machine.close()
                statuses[cfg.world_id] = load(log)[-1].get("status")
                print(f"{cfg.world_id}: {statuses[cfg.world_id]}", flush=True)

        # meta.json first, so the second phase can load recordings made by this run
        meta = {"model": MODEL_TAG, "invocations": []}
        if manifest is not None:
            meta["study"] = True
            if serial:
                meta["serial_of"] = manifest["run_id"]
        update_meta(run_dir, meta)
        for batch in (first, second):
            results = await asyncio.gather(*map(one, batch), return_exceptions=True)
            for cfg, r in zip(batch, results):
                if isinstance(r, Exception):
                    statuses[cfg.world_id] = f"failed: {type(r).__name__}: {r}"
                    print(f"{cfg.world_id}: {statuses[cfg.world_id]}", flush=True)
            await runs_volume.commit.aio()
    finally:
        server.terminate()
        gpu_s = round(time.time() - t0)
        update_meta(run_dir, {"model": MODEL_TAG, "serve_argv": serve_argv(free), "gpu": GPU,
                              "temperature": TEMPERATURE, "max_tokens": FREE_MAX_TOKENS if free else MAX_TOKENS, "extra_body": EXTRA_BODY,
                              "invocations": [{
                                  "conditions": conditions, "jobs": jobs, "worlds": worlds,
                                  "turn_cap": turn_cap, "notes_field": notes_field, "free": free,
                                  "recordings_from": recordings_from, "parallel": parallel,
                                  "git_commit": commit, "start": started,
                                  "end": datetime.now().isoformat(timespec="seconds"),
                                  "startup_s": startup_s, "gpu_s": gpu_s,
                                  "gpu_usd": round(gpu_s / 3600 * GPU_USD_PER_HOUR, 4),
                                  "statuses": statuses}]})
        await runs_volume.commit.aio()
    return statuses


@app.function(image=base, volumes=volumes, timeout=3600)
def download_weights() -> str:
    """modal run poltergeist/modal_app.py::download_weights   (once per pinned revision)"""
    from huggingface_hub import snapshot_download
    path = snapshot_download(MODEL, revision=REVISION)
    volumes["/root/.cache/huggingface"].commit()
    return path


@app.local_entrypoint()
def main(run_id: str = "", condition: str = "", job: str = "dates", worlds: int = 1, turn_cap: int = 40,
         notes_field: bool = False, recordings_from: str = "", parallel: int = 16,
         manifest_path: str = "", serial: bool = False, free: bool = False):
    manifest = None
    if manifest_path:
        if run_id or condition or recordings_from or job != "dates" or worlds != 1 or turn_cap != 40 or notes_field or free:
            raise ValueError("manifest runs cannot use pilot assignment flags")
        manifest = json.loads(Path(manifest_path).read_text())
        run_id, _, _ = core_batches(manifest, serial)
    elif serial or not run_id or not condition:
        raise ValueError("supply a manifest for serial, or run ID and condition for the pilot path")
    parallel = 1 if serial else parallel
    if parallel < 1:
        raise ValueError("parallel must be positive")
    commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    dirty = subprocess.run(["git", "status", "--porcelain", "poltergeist"], capture_output=True, text=True).stdout
    statuses = run_worlds.remote(run_id, condition.split(",") if condition else [],
                                 job.split(",") if not manifest else [],
                                 worlds if not manifest else 0, turn_cap if not manifest else 0, notes_field,
                                 recordings_from, parallel, commit + ("+dirty" if dirty.strip() else ""), manifest, serial, free)
    bad = {w: s for w, s in statuses.items() if s != "ok"}
    print(f"{len(statuses)} worlds, {len(bad)} not ok" + "".join(f"\n  {w}: {s}" for w, s in bad.items()))
