# Licenses and credits

Copyright © 2026 nanomena

## Viewer

The original source code of Miai Riichi Viewer, including its frontend, local server, native code, tests and build scripts, is licensed under the [Common Public Attribution License 1.0](LICENSE). This includes the implementation of the interface in TypeScript and CSS.

Exhibit B specifies the attribution for Viewer and its modifications. At the start of a session, display [Miai Mahjong](https://riichi.miai.moe/) prominently in the interface. This display requirement does not apply to Larger Works as defined in the license. No logo is required.

The original visual design is licensed under [Creative Commons Attribution 4.0 International](LICENSES/CC-BY-4.0.txt). Credit [Miai Mahjong](https://riichi.miai.moe/) by nanomena, link to [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) and indicate any changes.

## Engine and models

[Mikiri](https://github.com/nanomena/mikiri) is a separate project under the [MIT License](https://github.com/nanomena/mikiri/blob/main/LICENSE). Model weights are distributed separately under their own terms. Neither repository contains the weights.

## Third-party material

The following components retain their own notices and licenses.

- **Mahjax** © 2025 The Mahjax Authors. See the [Apache License 2.0](riichi_runtime/mahjax/LICENSE), [notice](riichi_runtime/mahjax/NOTICE) and [source manifest](riichi_runtime/mahjax/source_manifest.json). These cover the bundled action definitions and lookup tables, as well as the Mahjax code adapted in [the host rules](riichi_runtime/game/host/) in `constants.py`, `hand.py`, `legal.py`, `meld.py`, `meld_counts.py`, `state.py`, `tile.py` and `yaku.py`.
- **Mahjong Soul records** (public web edition only) are converted in [miai/riichi/majsoul.py](miai/riichi/majsoul.py) after [tensoul](https://github.com/Equim-chan/tensoul) and [tensoul-py-ng](https://github.com/unStatiK/tensoul-py-ng), both under the [MIT License](LICENSES/tensoul-MIT.txt).
- **Tile glyphs** come from [FluffyStuff’s Riichi Mahjong Tiles](https://github.com/FluffyStuff/riichi-mahjong-tiles) under [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/). Viewer draws the tile faces and borders. See the [tile credits](miai/riichi/frontend/src/board/tiles/README.md).
- **Golos Text** and **Noto Sans** are distributed under the SIL Open Font License 1.1. See the notices for [Golos Text](miai/ui/fonts/OFL.txt) and [Noto Sans](miai/ui/fonts/noto-LICENSE.txt).
- **DejaVu Sans** supplies the rank digits and the suit symbols used in Miai Pips. See the [DejaVu license](miai/ui/fonts/dejavu-LICENSE.txt).
