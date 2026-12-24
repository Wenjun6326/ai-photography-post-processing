# WriteCould Studio Quick Start (English)

WriteCould Studio is an **adaptive, photo-by-photo** local grading engine. It helps you develop a personal photographic style. For each picture it reads tone, colour, and local structure, then builds a reversible edit. It is not a pack of fixed filters, and it does not redraw the photograph.

This bundle is a Windows one-click standalone app. You do not need to install Python. Photos stay on your computer.

## 1. Double-click to launch the offline Studio

1. Unzip `WriteCould-Studio-Windows.zip`.
2. Double-click `Start-WriteCould-Studio.bat`, or double-click `WriteCould-Studio.exe`.
3. The app binds only to `127.0.0.1` on this computer. If port `8765` is already in use, it picks a free port automatically.
4. When the server is ready, your default browser opens. If it does not, use the address printed in the console window, for example `http://127.0.0.1:8765/`.
5. Enter the full local path of a photo in the left panel and load it. The original file stays read-only; exports are written as new files.
6. Close the console window, or press `Ctrl+C` in that window, to shut the studio down cleanly.

You do not need Python, Node.js, or extra plugins. It works offline.

Projects, training samples, and exports are stored by default in the `WriteCould-Studio-data` folder next to the program.

## 2. Adaptive auto-grading for each photo

Every photograph is different, so one frozen set of numbers will not fit all of them.

1. After loading a photo, look at the frame: crushed blacks, a grey cast, a colour shift, or harsh highlights.
2. Click **Auto detect and apply**. The engine finds sky, foliage, or dark foreground on *this* photo and grades only reliable regions. It does not guess buildings or people.
3. If the picture wants a clearer starting mood, apply one of the 9 looks or 7 substyles, then keep editing nodes. Do not stop at a one-click result.
4. Switching style replaces the previous style base and keeps your manual nodes, so grades do not stack into a grey wash.
5. Slider drags are preview-only. Release to commit. Undo or reset to the original whenever you need to.

Auto-grading is a starting point. Your style comes from the decisions you make on this photo, and on the next ones.

## 3. Local brush masks

When the automatic regions are not precise enough, paint the area yourself:

1. Turn on brush mode.
2. Choose the target: `defined_region` (the area you want clearer) or the selected node's local mask.
3. Set radius and feather, then paint on the preview. Coordinates are stored as image ratios, so they map back to the full-resolution original.
4. Clear the mask and paint again if needed.

A mask only limits where an existing adjustment applies. It does not add, remove, or redraw objects. Clarity can strengthen existing detail; it does not fake depth of field.

## 4. RAW and 16-bit lossless export

- Common camera RAW files can be loaded directly: `.dng` / `.arw` / `.cr2` / `.cr3` / `.nef` / `.raf` / `.orf` / `.rw2`.
- Photos tagged Display P3 or Adobe RGB are converted to standard sRGB to reduce grey or shifted colour.
- Export as 8-bit JPG / PNG, or **16-bit PNG / TIFF**. Night skies and large grey gradients should use 16-bit to avoid banding.
- Exports go to the local export folder, do not overwrite existing files by default, and never write back to the original path.

## 5. Use A/B ratings and style metrics to calibrate your own style

WriteCould is meant to help you build a personal style, not to lock you into one canned look.

1. For the same original, save 2–4 candidate grades. For example: the auto plan, a substyle, and your hand-tuned version.
2. Compare them side by side, give each candidate 1–5 stars, and rank them.
3. Read the **style metrics** on the right: brightness, shadows, highlights, chroma, warm/cool area, and similar checks. These are inspection numbers, not an aesthetic verdict.
4. If you have collected your own reference photos, run local calibration to measure the range of *your* references. If no calibration file is loaded, Studio says so honestly.
5. Export the pairwise comparison as training samples if you want to study your own preferences later. This app does not train a model for you.

Compare, rate, and keep notes. Over time those choices become a repeatable personal style. A fixed filter cannot do that.

## 6. License

This software is licensed under the **MIT License**. The full text is in the included `LICENSE` file. You may use, copy, modify, merge, publish, distribute, sublicense, and sell copies, provided the copyright notice and permission notice are kept. The software is provided “as is”, without warranty of any kind.
