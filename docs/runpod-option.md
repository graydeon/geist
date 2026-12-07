# RunPod option (research note, 2026-12-06)

Nothing here was run. No RunPod account, key or Pod was touched; the key `runpod/api-key` stays unread. Prices come from public pages found by web search on 2026-12-06 and were not re-checked on the live pricing page. Guesses are labelled GUESS.

## What the harness needs from a model server

`poltergeist/modal_app.py` starts vLLM inside the Modal GPU function (`serve_argv()`, host 127.0.0.1) and the worlds call it on localhost. Pinned: model `Qwen/Qwen4-35B-A3B-FP8` at revision `4d35041f...`, image `vllm/vllm-openai@sha256:5db74326...`, `--max-model-len 32768`, `--no-enable-prefix-caching`, `--trust-remote-code`. `VllmModel` in `agent.py` already takes `base_url` and `api_key`, so a remote server needs no change there.

## Serving the same model from a RunPod Pod

1. Create a Pod from the same image digest (RunPod's template takes a docker image reference; GUESS that a `@sha256:` reference is accepted, check at creation).
2. Start command: the same argv from `serve_argv()`, with only `--host` changed to the interface the access path below needs. Same revision, same flags, so the pinning holds. No secret goes into this argv, because `meta.json` records the argv. The weights (about 35 GB for FP8, GUESS) download onto the Pod disk, or onto a network volume (see the cost section: volumes need Secure Cloud).
3. Reach it by a private path, or through a gateway that authenticates over HTTPS. RunPod's HTTP proxy URL is `https://<pod-id>-8000.proxy.runpod.net` ([RunPod expose-ports docs](https://docs.runpod.io/pods/configuration/expose-ports)); it is public, with a 100-second timeout per request (same page), which a 1,200-token reply at 16 parallel worlds may approach (GUESS: unmeasured). Direct TCP avoids the timeout but gives no automatic TLS, so it must not carry a credential unencrypted.
4. The harness runs elsewhere and calls that URL.

## What changes in modal_app.py

Today everything runs in one Modal function. With RunPod the harness would run on gradientPC or a small Modal CPU function, and `run_worlds` would lose its GPU and its `subprocess.Popen(serve_argv())` / `wait_for_server`. Needed:

- a `--base-url` and key from `with-secret`, passed to `VllmModel`;
- a health check against the remote URL instead of 127.0.0.1;
- `meta.json` records the model tag, serve argv and a GPU name from the Pod, not from the Modal constants (`GPU`, `GPU_USD_PER_HOUR`), so cost per world is computed from RunPod's rate;
- agent sandboxes still need Modal (`ModalMachine`), so Modal credit is still spent on CPU sandboxes even if all GPU time moves.

About 40 lines, by estimate (GUESS). No RunPod code was written in this run.

## What an exposed endpoint costs the design

- **Auth.** RunPod does not authenticate Pod ports; its docs say proxy and TCP services are public and must carry their own auth. vLLM's `--api-key` is not enough on its own: vLLM's serving docs warn that it does not cover all routes (as raised in review; not re-checked here), and it would put a bearer secret in argv, which `meta.json` would then store. Required instead: private connectivity (a VPN-style tunnel between the Pod and gradientPC; GUESS that this is workable on a Pod), or a fully authenticated HTTPS gateway in front of vLLM. The inference credential is separate from the RunPod API key, lives in `pass`, reaches the Pod and the harness through `with-secret` environment variables, and never appears in argv, logs, `meta.json` or any artifact. A leaked credential lets anyone burn the $15.
- **Shared server.** Unchanged: one server for all worlds, same limit as on Modal. The one-at-a-time subset still has to run.
- **Pinning.** Same digest, revision and flags, but the GPU and host differ. Bitwise-identical output across providers is not claimed; record the GPU in `meta.json` and run no condition split across providers.
- **Isolation.** Agents have no network, so they cannot reach the endpoint; only the harness holds the key. Nothing the agent can see changes.
- **Privacy.** Prompts leave gradientPC to RunPod's host. The jobs are synthetic data, so low risk.

## What $15 buys

RunPod H100 prices found by search (per hour, billed per second): Community Cloud H100 PCIe $1.99 and SXM $2.69; Secure Cloud PCIe $2.89 and SXM $4.39 ([H100 page](https://www.runpod.io/gpu-models/h100); [H100 PCIe page](https://www.runpod.io/gpu-models/h100-pcie); [H100 SXM page](https://www.runpod.io/gpu-models/h100-sxm)). Third-party pages list other Secure Cloud figures ($2.39, $2.99; [Northflank comparison](https://northflank.com/blog/runpod-gpu-pricing)), so the live pages must be read before any spend. The table is GPU hours only.

| Rate per hour | Hours for $15 |
|---|---|
| $1.99 (PCIe, Community) | 7.5 |
| $2.69 (SXM, Community) | 5.6 |
| $2.89 (PCIe, Secure) | 5.2 |
| $4.39 (SXM, Secure) | 3.4 |

Network volumes are available only with Secure Cloud Pods ([RunPod storage docs](https://docs.runpod.io/storage/network-volumes)), so the Community rates above cannot be combined with one. A volume costs $0.07 per GB-month, so 50 GB (GUESS: enough) is $3.50 a month, on top of the Secure rate. On Community the weights are re-downloaded to each Pod's disk, which costs GPU minutes (unmeasured).

Measured on Modal (pilot, version 2 jobs, DESIGN.md): $0.011 to $0.015 per one-agent world, $0.047 per two-agent world, cold start about 180 s; `modal_app.py` prices an H100 at $4.29 an hour. GPU-only, if world throughput is the same, a Community SXM Pod at $2.69 is about 63% of Modal's $4.29, so about $0.007 to $0.009 and $0.03 per world (GUESS: the arithmetic is rate-only; the new jobs are not timed). The core estimate of about $15 on Modal would be about $9.5 at that rate, before storage, cold starts and the Secure Cloud premium if a volume is wanted. At the Secure SXM rate of $4.39 there is no saving at all (about 102% of Modal's rate). So $15 would roughly cover the core runs once on Community, and not the hosted breadth arm, which uses Nous.

## API key scopes

The intended scopes (Pods and Volumes read/write, Catalog, Billing and Account read, REST only) match RunPod's Restricted-key model, where each API gets None, Read or Write ([RunPod API keys docs](https://docs.runpod.io/get-started/api-keys)). Enough to create a Pod and a volume and read cost, if the REST API honours those scopes. Forum posts report 401 errors from `rest.runpod.io/v1` with broad keys, unresolved in what I found ([answeroverflow](https://www.answeroverflow.com/m/1440168023402217592)). Untested; not verifiable without using the key.

## Recommendation

Possible, a saving of about 37% of GPU cost only on Community Cloud and without a volume, with real new risk (an authenticated endpoint to build, proxy timeout, a second provider to pin). Not worth doing before the pilot gates pass on Modal. The credit is better kept as a fallback if Modal's $30 a month runs out in a month with a big run.

## Question for Gray

Keep RunPod as an unused fallback until the pilot has run on Modal, yes or no?
