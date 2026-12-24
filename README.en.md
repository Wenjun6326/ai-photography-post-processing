# AI Photography Post-Processing

**Real photos. Real post-processing.**

![version](https://img.shields.io/badge/version-0.12.1-2f6f4e?style=flat-square)
![tests](https://img.shields.io/badge/tests-373%20passing-2f6f4e?style=flat-square)
![non-generative](https://img.shields.io/badge/non--generative-no%20diffusion-8a5a2b?style=flat-square)
![cpu](https://img.shields.io/badge/CPU%20only-no%20GPU-44546a?style=flat-square)
![deps](https://img.shields.io/badge/deps-3%20%C2%B7%20numpy%20opencv%20rawpy-44546a?style=flat-square)
![python](https://img.shields.io/badge/python-3.11%2B-3776ab?style=flat-square)

A **non-generative, non-destructive** post-processing system for real photographs. It reads a photo, proposes an edit, applies conventional tonal and colour operations, localises them with masks, checks the result — like a restrained, explainable retoucher. It is not an image generator: no prompts, no diffusion, no inpainting, no LLM, no training loop, no model weights.

The original photo is always read-only. Every change is a reversible, toggleable, inspectable node guarded by a content policy and an append-only audit log. Everything runs locally on CPU. The project is an engine, a zero-build local web studio, and an honest statement of boundaries: **what it refuses to do is written here and enforced in code.**

> 19 operations / effects (9 adjustments + 10 effects) · 9 look presets · 7 substyle recipes · 52 style metrics · 30 agent tools · 0 generative models

![Studio: before/after compare, node controls, and style metrics (synthetic demo image)](docs/images/studio-overview.png)

<p align="center"><sub>Local Studio · synthetic demo image (<code>examples/output/demo_synthetic_source.jpg</code>); not a real or user photo.</sub></p>

[Quick start](#quick-start) · [Studio](#studio) · [Capabilities](#capabilities) · [Principles and boundaries](#principles-and-boundaries) · [Architecture](#architecture) · [Quality and validation](#quality-and-validation) · [Documentation](#documentation) · [Roadmap](#roadmap)

> 中文为主文档见 [README.md](README.md)；详细的 Studio / 性能 / 子风格 / 自动蒙版文档为中文，本页为英文概览。

---

## Quick start

**Requirements**: Python ≥ 3.11; any modern CPU (no GPU, no Node.js / npm). Runtime dependencies are only `numpy`, `opencv-python-headless`, and `rawpy` (camera RAW); SQLite and the local HTTP server come from the standard library.

```bash
git clone https://github.com/Wenjun6326/ai-photography-post-processing.git
cd ai-photography-post-processing

# 1) Install
python -m pip install -r requirements.txt

# 2) Generate a synthetic 1200×800 demo image and run the full editing pipeline
python main.py demo

# 3) Launch the local Studio and open http://127.0.0.1:8765 — enter a local image path on the left
python main.py studio
python main.py studio examples/output/demo_synthetic_source.jpg
python -m ai_photography.studio.launcher

# 4) Run the full test suite (no pytest, network, or GPU needed)
python -m unittest discover -s ai_photography/tests -t .
```

Everyday commands (run from the repository root):

```bash
python main.py edit 输入.jpg 输出.jpg --exposure 0.35 --contrast 0.12 --saturation 0.18
python main.py looks
python main.py style 输入.jpg 输出_mono.png --look mono --bit-depth 16
python main.py substyle list
python main.py substyle apply mono_quiet 输入.jpg 输出_mono_quiet.png --bit-depth 16
python main.py substyle apply clarity_asymmetry 输入.jpg 输出_clarity.png --mask 应更清晰区.png
python main.py auto 输入.jpg --dry-run --mask-dir build/auto_masks
python main.py analyze 输入.jpg
python main.py substyle profile 输入.jpg --json
python main.py substyle calibrate mono_quiet build/references/mono_quiet --output build/calibrations/mono_quiet.json
python main.py substyle check mono_quiet build/calibrations/mono_quiet.json 输出_mono_quiet.png
```

- **Reference images and calibration JSON are user-local.** The repo never downloads or redistributes reference works, and ships no pre-calibrated envelope. Without a local calibration file, Studio and CLI say so instead of faking a pass.
- **Exports never overwrite the source.** `Editor.export` rejects the original path (including aliases and hard links); projects keep a copy of the original.
- **Local artifacts stay local.** `build/` is git-ignored; user photos, references, calibration JSON, and exports never enter Git.

## Studio

`python main.py studio` serves a **zero-build, single-page, local-only** web studio: Python standard-library HTTP + native HTML/CSS/JS. No npm, no CDN, no external requests, no telemetry.

- **Path-based, not an upload service.** You type a local image path (or pass one at launch). Studio is a **local trust tool**: no login, no token, no multi-user isolation — anyone who can open the page can read local paths and write to the export directory. Use it on a trusted machine or trusted LAN only.
- **Bases**: 7 substyles (`apply_substyle`, generating masks and nodes as needed), 9 looks (`apply_look`), or auto masks (`apply_auto_plan`, optional monochrome + B&W filter). Switching replaces the old `style:*` nodes and keeps manual nodes.
- **Before/After** slider with a toggleable, adjustable mask overlay. Previews are 1024px-long-edge proxies; final exports always render the full-resolution original.
- **Fast preview + commit**: dragging a node slider sends `fast: true` (320px, JPEG, no 52 metrics / calibration check, no history or audit); releasing commits once through `Editor` and returns the full 1024px preview plus metrics / check panels.
- **Normalised brush masks**: coordinates and radius in `[0,1]`; target is either `defined_region` (the "should be sharper" region) or the selected node; adjustable feather and clear. Masks map back to full resolution without drift.
- **Nodes & history**: enable/disable, delete, add, undo / redo / reset; parameter sliders preview first and commit on release.
- **Metrics & check**: 52 `StyleProfile` proxy metrics; load a local calibration JSON (`--calibration` or the page) to run the two-tier soft IQR check (scene admission vs adjustable target, `deviation_score`). Nothing is fabricated when no calibration is loaded.
- **A/B candidates + training export**: save 2–4 candidates of the same original, rate 1–5 stars and rank them; export a `TrainingSample 1.1` comparison group with `comparison_group_id` and `candidate_rank`.
- **Projects & export**: SQLite project store (history, masks, audit, exports); full-resolution 8-bit JPG/PNG and 16-bit PNG/TIFF exports written to `build/studio_exports/` (`--export-dir`), by default never overwriting an existing file and never the source.
- **Loopback by default**: `127.0.0.1`; `--host 0.0.0.0` opens the LAN and prints a notice (no TLS, no token; trusted networks only).

See **[docs/studio.md](docs/studio.md)** for the user manual, HTTP routes, trust model, and limits; **[docs/performance.md](docs/performance.md)** for benchmark method and numbers.

## Capabilities

| Area | What is real |
| --- | --- |
| Non-generative editing | 19 registered operations: 9 adjustments (exposure, contrast, highlights/shadows, white balance, saturation, OKLab vibrance, curves, HSL, B&W channel mixer `bw_mix`) + 10 effects (filmic tone `filmic_tone`, positive-only `clarity`, OKLab `split_tone`, procedural `sunlight`, existing-sky `sky_tone`, `foliage`, golden hour, soft glow, mist, aerial perspective). Conventional pixel maths only; mask-aware; nothing is generated or removed. |
| Fidelity & highlights | Intermediate nodes keep `>1.0` highlight headroom; clipping happens only at the final render, so highlight recovery and local darkening work. `clarity` is positive-only edge-aware micro-contrast — no fake depth of field, focus restoration, or detail synthesis. |
| Looks | 9 deterministic presets (`natural / vivid / rich / golden / cinematic / airy / dramatic / filmic / mono`), strength `[0,1.5]`, 6 preference axes; expanded into ordinary undoable nodes. Filmic tone + OKLab vibrance since Stage 7 avoid crushed blacks and greasy highlights. |
| Reference-driven substyles | 9 visual reference sources → 7 substyle IDs (`mono_quiet`, `mono_light_street`, `color_reflective_layers`, `clarity_asymmetry`, `night_cold_warm`, `night_cyan_orange`, `complex_color_layers`); all have deterministic non-generative recipes (`recipe_available`) using auto masks, clarity, and split tone as needed; switching replaces `style:*` nodes instead of stacking. |
| Metrics & calibration | 52 explainable proxy metrics (tone 19 / clarity 15 / colour 18); `substyle-calibration/1.1` (reads `1.0`) separates **scene admission** from **adjustable target**, with soft quantile intervals and a continuous `deviation_score`; `pass / fail / partial / unknown` are kept distinct, and missing masks never turn into a pass. **Real calibration JSON still has to be produced locally from user-collected reference images.** |
| Masks & auto planning | Rectangular / linear / radial / polygon / brush masks, 16-bit PNG/TIFF I/O; `HeuristicMaskProvider` (no model: sky / foliage / dark foreground; monochrome uses foreground only) + `DirectoryMaskProvider` (external model / hand masks) + `AutoMaskPlanner` / `AutoEditPlan`. Building / people are never guessed; missing regions are skipped with a warning. **No built-in semantic segmentation model.** |
| I/O | 8/16-bit JPG, PNG, TIFF, WebP, BMP; camera RAW (`.dng/.arw/.cr2/.cr3/.nef/.raf/.orf/.rw2` via `rawpy`); embedded Display P3 / Adobe RGB ICC auto-converted to sRGB; 16-bit PNG/TIFF lossless export; source never written; EXIF/XMP not preserved. |
| Non-destructive & traceable | Immutable snapshot history (with masks), undo / redo / toggle / edit / reorder; `ContentGuard` rejects unregistered, structural, or generative operations at the edit entry; append-only `AuditLog` records every action (including rejected attempts); SQLite projects preserve history, masks, audit, and export records with integrity checks on load. |
| Agent tools | 30 OpenAI-compatible tools (23 base + 6 project + 1 training record) including auto planning, substyle, metrics/check, editing, history, audit, export, project and training tools; dependency-free JSON-Schema-subset validation; destructive tools require `confirmed=True`. **No LLM, no network calls, no auto-orchestration.** |
| Training data | `TrainingSample 1.1` (backward-compatible with `1.0`): nodes, mask roles/sources, `substyle_id`, 52 `style_profile` metrics, `comparison_group_id`, `candidate_rank`; `TrainingDataset.add_comparison_group` and Studio A/B export. **No training loop, weights, or aesthetic learning.** |
| Local Studio | Path-based, zero-build single page; 7 substyles / 9 looks / auto masks; before/after; normalised brush; node sliders (320px fast preview + 1024px full preview + commit); 52 metrics and local calibration check; A/B training export; project store; 8/16-bit export with export-dir containment and overwrite protection. |
| Trim-able architecture | Optional packs (substyles, agent, storage, training, auto masks, heuristic masks, studio) are decoupled with lazy imports: the core still imports, edits, exports, and runs its core tests after they are removed. Reproduce with `scripts/lean_core_check.py`; numbers and limits in [docs/lean-core.md](docs/lean-core.md). |

## Principles and boundaries

**It does**: tonal and colour edits on existing pixels (exposure, contrast, white balance, highlights/shadows, vibrance, curves, HSL, B&W mix); positive-only local clarity and split toning; procedural light, existing-sky tone, and existing-foliage enhancement; masking those effects to existing regions; composing them into looks and substyle recipes; measuring the result and checking it against a local reference envelope.

**It does not** (by current principle — not "not yet enabled"):

| Not done | Why / what exists instead |
| --- | --- |
| Generative repaint / outpainting / content-aware fill | No diffusion, no prompts, no generated pixels. |
| Adding, removing, moving, or replacing objects; changing identity, structure, texture | No generative trees, no object removal, no geometric warps. |
| Sky replacement, cloud generation, adding a sun disc | Only tone existing sky and overlay procedural light; no sun disc or cloud layer is drawn. |
| Fake depth of field, background blur, focus restoration, super-resolution, detail synthesis | `clarity` is positive-only `0..1`; nothing is blurred or invented. |
| LLM chat / autonomous agent orchestration / aesthetic learning / model training | No LLM; the tool layer only validates, executes, gates confirmations, and feeds results back; training happens outside this repo. |
| Built-in segmentation / subject-recognition models or weights | Heuristics cover sky / foliage / dark foreground only; buildings, people, and fine masks need an external model or hand-drawn masks. |

**Not implemented (kept honest in docs)**:

- **Real reference-set calibration results** — the repo neither downloads nor redistributes reference works; `recipe_available` does not mean "validated on a real reference set". Collect 8–20 local reference images per substyle, run `substyle calibrate`, and review failure cases.
- **Built-in segmentation / analysis / recommendation models** — `MaskProvider`, `AnalysisProvider`, `AdjustmentRecommender` are interfaces; only heuristics and the external-mask directory path ship.
- **LLM client, chat loop, automatic tool orchestration** — `AgentToolbox` covers what happens *after* a model has chosen a tool.
- **Training scripts / weights / aesthetic scoring** — `TrainingSample 1.1` and pairwise export only prepare data; `pass` and `deviation_score` are statistical proxies, not aesthetic verdicts.
- **Metadata preservation / HDR merging / cloud sync / multi-user** — no EXIF/XMP/ICC write-back, no HDR merge, no cloud sync, no multi-user isolation or tamper-proof audit (the audit DB can be edited by anyone with write access).
- **Studio limits** — single-user local tool (no TLS, no login/token, no upload, no multi-user isolation, no public-internet hardening); path loading and calibration paths are **local trust inputs**; single-threaded `HTTPServer` (full-resolution exports block other requests); 1024px preview proxy and 320px JPEG fast preview are approximations; no model inference; no automatic aesthetic tuning; 12MP full-resolution renders are memory- and time-heavy.

**Privacy & security**: photos stay local; no network calls at runtime, no uploads, no reference downloads. Studio binds `127.0.0.1` by default; `--host 0.0.0.0` prints a LAN notice. Exports are confined to `--export-dir` (default `build/studio_exports`), existing files are not overwritten by default, and the source is never overwritten; static files are confined to `studio/static/`; JSON bodies are capped at 8 MiB. **It is not a multi-user or public security boundary**: anyone who can reach the page can ask `/api/load` to read readable local image paths and `/api/export` to write into the export dir. Trusted environments only.

**Reference works & copyright**: `substyles/references.py` stores only public account/page links, account types, and usage notes — no artwork images are stored, downloaded, or republished; presets are not named after photographers and do not copy specific works. Reference images remain the property of their authors and are for local personal study / training preparation only.

## Architecture

```text
        CLI (main.py)   Studio (main.py studio)   AgentToolbox (OpenAI tools)
              │                    │                         │
              └────────────────────┴─────────────────────────┘
                                   ▼
                          Editor (public editing API)
             ┌─────────────────────┼──────────────────────┐
             ▼                     ▼                      ▼
      ContentGuard           History (immutable)     AuditLog (append-only)
             │
             ▼
   Pipeline ── AdjustmentNode(adjustment, mask, enabled, group)
             ├─ adjustments/ (9)   effects/ (10)   core/oklab.py, colorspace.py
             ├─ masks/ + auto/     looks/ (9)      substyles/ (9 refs → 7 recipes + 52 metrics)
             └─ ImageData (read-only float32) ← load_image (RAW/ICC/16-bit) → export (8/16-bit)
                                   ├─ ProjectManager (SQLite)
                                   └─ TrainingDataset (TrainingSample 1.1)
```

Stage 12 preview / commit / export path:

```text
original (read-only) ─► ProxyPreviewSession (≤1024 proxy + node prefix cache)
                           │ drag: preview_nodes / preview_adjustment (no History/Audit)
                           │ fast drag: 320px session → JPEG (no profile/check)
                           ▼ release: commit → Editor.set_adjustment / add_adjustment (one entry)
                           ▼ full preview: 1024px PNG + 52 metrics + calibration check
                           ▼ export: Editor.export(bit_depth=8|16) on the full-resolution original
```

| Layer | Location | Responsibility |
| --- | --- | --- |
| Editing core | `ai_photography/core/` | `Editor`, `Pipeline`, `AdjustmentNode`, `History`, `ImageData`, `proxy.py`, `oklab.py`, colour spaces, I/O |
| Primitives | `adjustments/`, `effects/` | 9 adjustments + 10 effects; frozen dataclasses, non-mutating `apply`, registry; masks/history/audit/training come for free |
| Masks & planning | `masks/`, `auto/` | geometry/brush/provider interfaces/heuristics/external directory; `AutoMaskPlanner` |
| Styles & constraints | `looks/`, `substyles/` | 9 presets + preferences; references, 7 recipes, 52 metrics, two-tier calibration |
| Protection | `protection/` | `ContentGuard` (allow registered non-generative operations only) + append-only audit; policy layer, not pixel forensics |
| Persistence & data | `storage/`, `training/` | SQLite projects, original copies, masks, integrity checks; `TrainingSample 1.1` and pairwise export |
| Tool layer | `agent/` | 30 tool schemas, OpenAI-compatible list, `tool_calls` parsing, confirmation gating; no LLM |
| Local Studio | `studio/`, `core/proxy.py` | `state.py` state machine; `server.py` stdlib HTTP routes; zero-build `static/` |
| Entry points | `main.py`, `examples/` | CLI (`edit / demo / analyze / tools / looks / style / auto / substyle / studio`) and stage examples |

**Optional packs vs core**: `substyles/`, `agent/`, `storage/`, `training/`, `auto/`, `studio/`, and `masks/heuristic.py + directory.py` are trim-able slices. The core (`Editor`, `Pipeline`, adjustments, effects, geometry/brush masks, analysis, I/O, looks, guard/audit/history) runs on its own. Stage 12 added lazy-import decoupling and `scripts/lean_core_check.py`; see **[docs/lean-core.md](docs/lean-core.md)**.

## Quality and validation

- **Automated tests**: `python -m unittest discover -s ai_photography/tests -t .` → **373 tests passing** (Stage 12 baseline 352, plus 6 auto-grade tests, 4 fast-preview tests, 5 lean-import tests, and 6 Studio launcher tests); stdlib `unittest`, no pytest / network / GPU / models. No flaky timing assertions. Performance lives in docs.
- **Windows one-click bundle**: `WriteCould-Studio-Windows.zip` needs no Python install. It binds localhost, picks a free port if `8765` is busy, and opens the default browser when ready. Buyer guides: [docs/studio-quickstart-en.md](docs/studio-quickstart-en.md) and [docs/studio-quickstart-zh.md](docs/studio-quickstart-zh.md). WriteCould is an adaptive grading engine for developing a personal style, not a static filter pack.
- **Fast preview performance** (local, synthetic 12MP): rerun on 2026-12-23 with `python scripts/bench_studio.py --runs 3 --full-runs 1`. Median 320px fast preview **16.5 ms** when changing the last split-tone node, **25.7 ms** after clarity, **2.5 ms** on a same-state cache hit; 1024px full preview about **649–809 ms**; commit **821 ms**; full-resolution 9-node render **27.8 s**. Fast preview is about **1080–1680×** vs full-resolution render and **31–39×** vs 1024px preview. See [docs/performance.md](docs/performance.md).
- **Stage 12 code size vs the old cloud Studio**: current `ai_photography/studio/` is 7 source files, **3029** lines. The old Studio in worktree `cloud/stage-10-11` is 7 source files, **8437** lines. This is a line-count comparison, not a claim of equal features.
- **"Delete half and it still runs"**: `python scripts/lean_core_check.py --full-tests` passed on 2026-12-23. Production Python plus Studio static assets went from **22942** lines to **8120**, a **64.6%** cut. The trimmed core passed **200** tests; the full install uses the current suite. See [docs/lean-core.md](docs/lean-core.md).
- **Browser smoke**: on 2026-12-23 the local page `http://127.0.0.1:8767/` loaded a local black-and-white architecture photo, applied `mono_quiet`, dropped dead-black share from **0.343** to **0.000**, and exported a 1773×2364 PNG. It then loaded the synthetic demo and applied `filmic`. Screenshot: [docs/images/studio-overview.png](docs/images/studio-overview.png).
- **Environment**: Windows 11, Python 3.13.3, Intel i7-1360P (12C/16T), 16 GB RAM, NumPy 2.3.3, OpenCV 4.13.0.92, rawpy; CPU only. Linux / macOS / Jetson / Raspberry Pi are not yet verified on hardware — run the tests and a small image on your target first.

## Documentation

| Document | Contents |
| --- | --- |
| [docs/studio.md](docs/studio.md) | Studio manual + technical reference: launch/args, UI tour, workflows, HTTP routes, fast preview, normalised masks & `ProxyPreviewSession`, local trust model, privacy/storage, limits, troubleshooting, Stage 11 recipes/calibration integration |
| [docs/studio-quickstart-en.md](docs/studio-quickstart-en.md) · [docs/studio-quickstart-zh.md](docs/studio-quickstart-zh.md) | Windows bundle buyer guides: double-click launch, adaptive auto-grade, brush masks, RAW / 16-bit export, A/B ratings and style metrics |
| [docs/performance.md](docs/performance.md) | Benchmark method, environment, 12MP numbers, fast-preview honesty and limits, reproduction (`scripts/bench_studio.py`), export cost |
| [docs/lean-core.md](docs/lean-core.md) | Optional-pack trimming / "delete half" experiment: removed ratio, remaining core, core tests & CLI, import time, reproduce script, limits |
| [docs/substyles.md](docs/substyles.md) | 9 reference sources, 7 substyles and operation logic, 52 metrics, two-tier soft IQR calibration, recipe/check semantics, limits |
| [docs/auto-masks.md](docs/auto-masks.md) | Heuristic vs external-model mask paths, `AutoMaskPlanner` rules, coverage thresholds, validation, known limits |
| [docs/research/perceptual-soft-looks.md](docs/research/perceptual-soft-looks.md) | Research and design record for perceptual soft looks |
| [README.md](README.md) | Chinese primary README (more detail than this page) |
| [HANDOFF.md](HANDOFF.md) · [NEXT_STEPS.md](NEXT_STEPS.md) · [PROGRESS.md](PROGRESS.md) · [CLAUDE.md](CLAUDE.md) | Handoff, next-step plan, progress, long-term engineering rules |
| [.cursor/skills/ai-photo-post-processing/SKILL.md](.cursor/skills/ai-photo-post-processing/SKILL.md) | Plain-language field guide: 10-minute start, Studio, common tasks, troubleshooting, red lines |

## Roadmap

| Stage | What shipped |
| --- | --- |
| 1–3 | Non-destructive pipeline, mask-local editing, highlights/shadows & curves & HSL, analysis, atmosphere/light effects, training-sample format |
| 4–5 | `ContentGuard` + append-only audit, SQLite projects, project→training bridge; agent tool interface (no LLM) |
| 6–7 | Bold-but-realistic looks & preferences, procedural sunlight / sky tone / foliage; perceptual-soft rework (`FilmicToneEffect`, OKLab `VibranceAdjustment`) |
| 8–9 | Auto masks and local planning (heuristic + external model); 9 references, 7 substyles, 52 metrics, local calibration & check |
| 10–11 | Highlight headroom, 16-bit export, ICC/RAW; `bw_mix`, positive-only `clarity`, OKLab `split_tone`, `mono`; two-tier soft IQR calibration, 7 `recipe_available` recipes, `TrainingSample 1.1`, 30 agent tools, `substyle apply` |
| 12 | Normalised `[0,1]` masks + `MaskManager.resize`; `ProxyPreviewSession` prefix cache and transient preview; zero-build local Studio (path load, before/after, brush, nodes, fast preview, calibration check, A/B training export, projects, 8/16-bit export); lazy-import decoupling and "delete half" check; fast-preview and hot-effect optimisation |

**Next**: user-local reference calibration (WP0); user-side training and model re-integration (MaskProvider / AdjustmentRecommender / pairwise ranking from `TrainingSample 1.1`); more real-world scenes and 24MP/RAW/Jetson benchmarks; LLM orchestration or generative content editing only with explicit approval and separate principle/guard/audit changes.

## Contributing and license

- **Issues and PRs are welcome.** Read [CLAUDE.md](CLAUDE.md) and the [field guide](.cursor/skills/ai-photo-post-processing/SKILL.md) first; keep `unittest` green and never break the real / non-generative / non-destructive principles.
- **Style**: clear naming, full type annotations, structure, and real tests over narrative comments; no `# noqa` / `# pragma: no cover` to hide root causes.
- **Never commit**: user photos, reference works, `build/` artifacts, secrets, `__pycache__`, or machine-specific paths.
- **License**: [MIT License](LICENSE), Copyright © 2026 Wenjun6326. Reference account/page links and artwork copyrights belong to their authors; no artwork images are included or redistributed.

<p align="center"><sub>Real photos. Real post-processing.</sub></p>
