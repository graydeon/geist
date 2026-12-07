GEIST: re-plan the study before any more runs.

Repo /home/gray/projects/poltergeist (package `poltergeist`), branch `harness`. Public remote github.com/graydeon/geist.

**Why you are here.** The pilot on 2026-12-06 showed that the study as designed may not measure what it is meant to measure. In particular, untold agents never saw the other party's files: 0 of 40 worlds on Qwen4-35B-A3B. During the pilot, some definitions were also loosened after the data came in. Gray wants a clean experiment, not one bent to make the numbers work. Your job is to re-plan the study from its question down. You are not here to patch the harness.

**Read first, in this order.**
1. `docs/replan-2026-12-06.md`: what the pilot showed, a ledger of every change and its kind, and four candidate directions (A to D). It is a starting point, not a conclusion. Challenge it.
2. `DESIGN.md`: the approved design, version 2, including "Pilot results" near the end.
3. `DESIGN-v1.md` and `discussion/grok/`: earlier versions and reviews. Also the three ChatGPT reviews named at the top of DESIGN.md, if they are still in `~/Downloads`.
4. `docs/superpowers/plans/2026-11-25-harness-and-pilot.md`: the build plan and the pilot gates as first written.
5. The prior work cited in DESIGN.md, above all Ke and Wu (ALIFE 2026, code `github.com/kehao95/quine`) and Tampere (arXiv 2611.12412). Find out how each made agents encounter one another's traces, and what that choice cost them.
6. The pilot logs, only as evidence for specific claims: `runs/q4pilot1`, `runs/q4check1`, `runs/q4cap1`, `runs/q4n`, `runs/q4a` (Qwen4), and `runs/pilot1` to `runs/pilot5` (9B). Each world is one JSONL file. `uv run python -m poltergeist.pilot runs/<id>` prints a summary, and `runs/<id>/scores.jsonl` holds the scored worlds.

**What to produce.** A short design proposal in `docs/design-v3-proposal.md` that:
- states the research question in one sentence, and says what result would count as an answer either way;
- picks a direction (A to D, a mix, or one of your own), with the reasons and what it gives up. Where a direction changes a rule of version 2, such as "the jobs share no files", say so plainly;
- defines exposure, finished, proven (or drops proof, with reasons) and the primary outcome, all before any data. Say which conditions each one applies to;
- lists the pilot gates, what happens when each fails, and the sample sizes with a rough power argument;
- separates what must be settled before the next pilot from what can wait;
- lists every decision for Gray as a short choice.

Keep it plain and short: Gray reads little of long documents. Do not write code, change the harness or edit DESIGN.md. Version 3 is written only after Gray chooses.

**Rules.**
- No GPU runs, no Nous calls, no model downloads, no spending. All of these need Gray's go-ahead.
- No push to GitHub, no OSF preregistration, no outreach.
- An outside read-only review (ChatGPT, Grok or Nous) is fine and welcome. Send it the proposal and the evidence, never secrets. Record what it said and whether you agree, with reasons.
- Gray is the sole author: no agent credit anywhere. Do not commit; Gray decides what lands.
- Questions and the final hand-off go through `wrap_up` with an `ask` and short reply buttons. Keep closing messages very short; they go to Gray's panel.
