# ModelMM — YouTube video script & storyboard

Two cuts share one voice and look:
- **Full video** (~12–18 min target): the 11 narrated scenes below, interleaved
  with live screen capture. Slides are rendered; the live capture is recorded by
  the creator following the capture cues. Narrated slide time is ~3m40s; the
  remaining time is live demonstration.
- **Promo** (60s): the 5 scenes in `scenes.PROMO`, fully rendered to MP4.

All narration is in `launch-assets/src/scenes.py` so the slides, the captions
(`captions-*.srt`) and the voice track stay in sync.

## What is rendered vs. recorded
- **Rendered now:** every slide (PNG), the 60s promo as a real MP4 with
  synthetic narration and burned-in captions, and SRT caption files for both cuts.
- **Recorded by the creator:** the live terminal and workbench capture for the
  full video. The repo commands are listed per scene so the capture is
  reproducible. Re-record the voice if you'd prefer your own over the synthetic
  track; the script and SRT already match the timings.

## Storyboard (full video)

| # | Scene | On screen (slide) | Live capture cue |
| --- | --- | --- | --- |
| 1 | Why | "The gap I kept hitting" | — |
| 2 | Overview | Learn / Build / Adopt | `python -m modelmm_platform.workbench` home page |
| 3 | Architecture | engine + layers | scroll `PLATFORM.md` architecture; show module tree |
| 4 | Agent loop | reason→tool→observe | `python -m modelmm_platform.agent_eval`; run `agent` lab |
| 5 | Governance | approvals, redaction, sealed eval | show an approval gate + audit rows |
| 6 | Demo | lifecycle pipeline | run `finetune` + `screening` labs; show trace |
| 7 | Failures | stale approval, outage, budget | toggle `simulate_outage`; withdraw budget |
| 8 | Learn | concept→code→trace | click a lab's source link; `INTERVIEW.md` |
| 9 | Adopt | extend behind contracts | show `models.example.json`, `ADOPTION.md` |
| 10 | Honesty | reference vs hardened | scroll `ROADMAP.md` / `SECURITY.md` limits |
| 11 | Community | repo + Apache-2.0 | GitHub repo page |

## Capture settings
1080p (1920×1080), 30 fps. Terminal at ~18pt, dark theme close to the brand
Ink background. Keep each capture clip to the cue; trim dead time. Burn the SRT
captions or upload them alongside the MP4.
