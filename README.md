# Gamedev Benchmark

What AI coding agents pay, in tokens and seconds, to work on a game: [Agent-Unity Bridge](https://github.com/Wiserax/agent-unity-bridge) vs unity-mcp in the Unity Editor, and Device Bridge vs screenshots + taps on a running Android build.

Live page: https://wiserax.dev/gamedev-benchmark/

- `data/editor/`: raw editor runs, copied unchanged from [agent-unity-bridge/bench/results](https://github.com/Wiserax/agent-unity-bridge/tree/main/bench/results). Method: [METHOD.md](https://github.com/Wiserax/agent-unity-bridge/blob/main/bench/METHOD.md).
- `data/device.json`: device QA numbers. A field left `null` shows as "being measured".
- `build.py`: computes every number from the data and writes `index.html` and `og.html` (Python 3, standard library only). Charts are inline SVG; the page loads nothing from other sites.

Update: edit the data, run `python3 build.py`, and re-render `assets/og.png` from `og.html` at 1200x630 if the headline table changed.
