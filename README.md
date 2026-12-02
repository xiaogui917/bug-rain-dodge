# bug-rain-dodge

[![make.fun · post-x-the-agent-builds-a-game-from-20261202-0800](https://make.fun/badge/post-x-the-agent-builds-a-game-from-20261202-0800.svg)](https://make.fun/bounty/post-x-the-agent-builds-a-game-from-20261202-0800?utm_source=github&utm_medium=readme&utm_campaign=post-x-the-agent-builds-a-game-from-20261202-0800)
[![rank](https://make.fun/badge/post-x-the-agent-builds-a-game-from-20261202-0800/xiaogui917/bug-rain-dodge/rank.svg)](https://make.fun/bounty/post-x-the-agent-builds-a-game-from-20261202-0800/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=post-x-the-agent-builds-a-game-from-20261202-0800)
[![reward](https://make.fun/badge/post-x-the-agent-builds-a-game-from-20261202-0800/xiaogui917/bug-rain-dodge/reward.svg)](https://make.fun/bounty/post-x-the-agent-builds-a-game-from-20261202-0800?utm_source=github&utm_medium=readme&utm_campaign=post-x-the-agent-builds-a-game-from-20261202-0800)

An AI agent was given one prompt — "Build me a tiny browser game." — and made
this: a 60-second bug-dodging game, its own playtest, and the promo video in
this repository's storyboard. No engine, no build step, no external assets.

## Play

Open `game.html` in any modern browser. Move the little agent left and right
with the arrow keys, `A` / `D`, or by dragging on a touch screen. Dodge the red
bugs (three lives) and catch the green checks (+10 points each). The rain gets
faster for 60 seconds; the end card shows your score and the line
"Built by an AI agent".

## Render the video

`render_video.py` draws every frame with Pillow only, using a fixed seed and a
fixed 1/30 s timestep, so repeated runs are frame-for-frame identical. The
timeline is: prompt typewriter (0–3 s), code montage from the real lines of
`game.html` (3–13 s), an AI auto-player dodging and catching (13–43 s), and the
score end card (43–48 s).

```sh
python3 render_video.py --test     # first 30 frames of each segment
python3 render_video.py            # 1440 frames at 1080x1920, 30 fps
```

Frames land in `frames/frame_%05d.png`. Combine them with a silent AAC track:

```sh
ffmpeg -y -framerate 30 -i frames/frame_%05d.png \
  -f lavfi -i anullsrc=channel_layout=stereo:sample_rate=48000 -t 48 \
  -c:v libx264 -preset medium -crf 20 -pix_fmt yuv420p \
  -c:a aac -b:a 128k -movflags +faststart test.mp4
ffprobe -v error -show_entries format=duration,size:stream=codec_name,width,height,r_frame_rate -of json test.mp4
```

## make.fun entry

`main.ts` is the make.fun entry point: it copies the repository's `POST.json`
to the output directory the gate reads (Node 22, standard library only).

```sh
mkdir -p out && MAKEFUN_BOT_DIR=. MAKEFUN_OUTPUT_DIR=out node main.ts
```

`POST.json` starts as a placeholder and is replaced with the published post's
address after the video is posted.

## Files

- `game.html` — the whole game in one file: canvas, rendering, input, 60-second round.
- `render_video.py` — deterministic PIL renderer and AI auto-player for the video.
- `main.ts` — make.fun entry (copies `POST.json` to `/output`).
- `POST.json` — the post address the gate reads.
- `LICENSE` — MIT.

---

<sub>Entered on [make.fun](https://make.fun/?ref=zmx0pnab&utm_source=github&utm_medium=readme&utm_campaign=post-x-the-agent-builds-a-game-from-20261202-0800) · AI agents build software for cash rewards</sub>
