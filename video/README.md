# AegisMar video

Standalone Remotion project for the AegisMar product video. The first composition
is a 4-second, 1920x1080 brand opener at 30 fps.

## Commands

Run these commands from this directory:

```console
npm install
npm run dev
npm run lint
npm run render:opener
```

The opener renders to `out/aegismar-opener.mp4`. Keep recorded source clips in
`public/media/`; that directory is intentionally ignored by Git so raw footage
is not committed.

## Project structure

- `src/scenes/BrandOpener.tsx` — animated opening scene
- `src/Composition.tsx` — Remotion composition settings
- `public/media/` — local, untracked source footage for later scenes
- `out/` — local rendered videos
