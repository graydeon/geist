"""Run the model judge on the pinned weights: starts the same vLLM server as the worlds, then judges one run.

modal volume put workbench-runs RUN_DIR/label_sheet.jsonl /RUN_ID/label_sheet.jsonl
with-secret MODAL_TOKEN_ID=modal/token-id MODAL_TOKEN_SECRET=modal/token-secret -- \
    uv run --with modal modal run poltergeist/modal_judge.py::judge_run --run-id RUN_ID
modal volume get workbench-runs /RUN_ID/judge_labels.jsonl RUN_DIR/

One GPU start (about 180 s) plus one request per packet. Added after the freeze tag; it changes no rule.
NOT YET RUN LIVE (2026-12-08): the first use needs Gray's go-ahead for the spend.
"""
import subprocess

from poltergeist.modal_app import GPU, PORT, RUNS, app, image, runs_volume, serve_argv, volumes, wait_for_server


@app.function(image=image, volumes=volumes, gpu=GPU, timeout=3600)
async def judge(run_id: str) -> int:
    from poltergeist.judge import endpoint, run

    server = subprocess.Popen(serve_argv())
    try:
        await wait_for_server(server)
        run(RUNS / run_id, endpoint(f"http://127.0.0.1:{PORT}/v1"))
        await runs_volume.commit.aio()
    finally:
        server.terminate()
    return sum(1 for _ in open(RUNS / run_id / "judge_labels.jsonl"))


@app.local_entrypoint()
def judge_run(run_id: str):
    print(f"{judge.remote(run_id)} packets judged")
