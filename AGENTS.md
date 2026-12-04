# Magic Svet Lab — operational instructions

Read `BRAND_SPEC.md` first. It is the original client brief; preserve it. The local engine is independent of all AI providers. Use `.venv/Scripts/python.exe lab.py` on Windows. Never use the system `python` alias if it points to WindowsApps.

## Production workflow
1. `lab.py init projects/<name>` creates a new episode, never overwrites an existing episode. User supplies original footage in `input/`.
2. `lab.py analyze projects/<name>` creates `output/analysis.json`. Examine duration, resolution, FPS, loudness, and stream metadata. Ask for flame timing, altar placement, audio accents and missing brand metadata. Explain the plan and wait for user confirmation before rendering previews.
3. Update only the episode's `project.json` as agreed. `lab.py preview projects/<name>` creates three approximate composition frames. Present them to the user. Ask for revisions or explicit approval.
4. Only after explicit approval, run `lab.py approve projects/<name>` and `lab.py render projects/<name>`. Never infer approval from the existence of files. A configuration or source change invalidates approval. Do not run any full render automatically on startup.
5. Verify `output/render_report.json`. Do not present failed QC as success. Complete `description.txt` using verified brand information and conservative, sourced scientific statements. Do not assert that audio reliably induces specific brainwave states or treats health conditions.

Use the engine instead of inventing arbitrary FFmpeg commands for routine jobs. Keep all original media intact. Never upload media, disclose credentials, change Windows security settings, delete unrelated files, or commit episode inputs/outputs without explicit user instruction. Do not enable global permission bypass. Run commands without administrator privileges unless a specific installation genuinely requires elevation.

## Current scope
The legacy engine supports the three-phase protocol and optional 78→49 BPM heartbeat. Desktop Edition 0.4.2 uses the same engine. Claude Code is optional. Never read or transmit gateway credentials, send original media to the gateway without explicit user consent, or run a full render without explicit approval. Use synthetic demos for smoke tests only.

## Brand defaults and next work

- For newly created episodes, place the 9:16 candle layer above the 16:9 background, with the candle's horizontal anchor at 35%. Existing projects retain their saved placement.
- The advanced candle-video standard needs separate mattes for opaque wax and botanicals, moving flame and translucent light or smoke. Review dark details on a light background and stabilize the body contour over time without smoothing flame movement. `screen` suits emitted light. The legacy `screen` renderer still applies the mode to the entire source and needs real-footage checks before production.
- A separate short-project mode should accept a single background and track. The three-phase mode currently requires three of each. Long Windows GPU validation is still pending.

## Wildberries cards and covers

Wildberries is the first production priority. See [WB_CARDS.md](WB_CARDS.md) for the local photo and cover workflow. Review the real product silhouette, wax relief, runes and petals, and the transition to the botanical DNA spiral before approving. The spiral should continue the body with a 15–20% overlap, a soft join, warm reflected light and a contact shadow aligned to the selected background. Use the supplied brand crest, name and formula. Never generatively redraw the candle. Keep these assets and generated media out of Git.
