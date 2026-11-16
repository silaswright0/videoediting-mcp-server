# How to combine the skills

Use one skill at a time. Preparation skills print JSON and do not write a new video, except `make-proxy`, `suggest-thumbnail`, and `extract-frame`, which write an analysis file.

1. `check-ffmpeg`, then `probe-media` on the source path.
2. Call only the measurements the goal needs: `detect-silence` for dialogue, `detect-scenes` for hard cuts, `analyze-motion` for movement, `detect-onsets` for music.
3. Show a keep-list as a table of start, end, speed, and why. Wait for the user to accept it.
4. Save that list as JSON and run `render-edl` on the original file. See [edit-plan.json](edit-plan.json).
5. Report the output path and duration from the script's JSON.

For a file longer than about 10 minutes, run `make-proxy` and measure the proxy. Pass the original path to `render-edl`. Times match.

Use `clip-section` when the user wants one short moment (`--start` plus `--duration` or `--end`). Use `fade-video` for a fade in or fade out on a single clip. Use `concat-media` to join finished clips, and pass `--transition fade` (or `dissolve`, `fadeblack`, `fadewhite`, `wipeleft`, `wiperight`, `slideleft`, `slideright`) when they should blend. Use `trim-clip`, `change-speed`, `normalize-loudness`, `burn-captions`, or `remove-silence` only when the user asked for that single change. `remove-silence` writes immediately and skips the review step.

`render-edl` can fade between kept ranges. Set `transition` and `transition_sec` on the plan. Leave `transition` as `none` for hard cuts. Each kept range must be longer than the transition.

Never pass the source path as the output. The scripts refuse that overwrite.
