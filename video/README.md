# "The Green That Lies": the explainer video

This folder holds the Remotion project that renders `docs/media/falsegreen.mp4` (1920x1080, 30 fps, 38 s).
It is kept apart from the Python package.

All numbers, ranks and test names come from `public/falsegreen.json`.
`uv run python -m falsegreen.explainer` (run from the repo root) writes that file from the committed runs.
It also writes `docs/img/hero.svg` from the same data, so the video and the hero image always agree.
Nothing in `src/` types a value by hand.

```console
npm ci            # install
npm run dev       # preview in Remotion Studio
npm run render    # write ../docs/media/falsegreen.mp4
npm run stills    # write the 7 storyboard frames to stills/ (gitignored)
```

From the repo root, `make explainer` (or `.\make.ps1 explainer`) regenerates the data and the hero, then renders the video.

Remotion is free for individuals and small teams; see https://remotion.dev/license.
