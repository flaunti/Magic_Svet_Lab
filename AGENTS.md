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
Version 0.3.0 supports the main three-phase protocol, optional synthesized 78→49 BPM heartbeat and a local desktop app. Claude Code is an optional remote agent configured through an authorized compatible gateway. Never read or transmit gateway credentials, never send original media to the gateway without explicit user consent, and never run a full render without explicit approval. Audio Code DNA visualization and Windows full-duration GPU validation remain to be implemented. Default timeline is a proposal, not a confirmed creative decision. Review screen blend with real footage; dark candle bodies can become transparent. Use the short synthetic demo for smoke tests only.
