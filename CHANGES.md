# Changes in this copy

This is a modified copy of [Miai Riichi Viewer](https://github.com/nanomena/miai-riichi-viewer) by nanomena, made from commit `daf1e06` and brought up to release 0.94. It is not run or endorsed by nanomena. The original site is [Miai Mahjong](https://riichi.miai.moe/). The licence is unchanged: see [LICENSE](LICENSE) and [LICENSES.md](LICENSES.md).

It runs at [miai.gmsin.dev](https://miai.gmsin.dev/). Changed by hanbat1mj between 2026-12-17 and 2026-12-23:

- **Reviews:** star rating, bad-move and very-bad-move rates, final place, and how much of the result was luck or skill, for the game and each hand, all in one table. How well the seat played and how lucky it was are told apart: the first by its stars, the second by its luck in pt. A review opens on its summary. A bar under the table for the hand or the whole game, with doubtful, bad and very bad moves marked, and buttons to go through them. A bad move is one that gives up 0.6/225 of the way from the first place's bonus to the last's (0.24 pt for Miai B, 0.2 pt for A and C) and a very bad one 1 pt, not one Miai gives under 1%.
- **Languages:** Korean. Text that is too long for its place is narrowed instead of wrapped. Names for the North dora (抜きドラ) and 八連荘 in every language.
- **Logs:** Riichi City logs by id, read through CityLogs. Mahjong Soul links in the web edition, opened by the game itself in a window of the server's owner (`miai/riichi/majsoul.py`, `majsoul_window.py`).
- **Web edition:** no tables to play at, only reviews. A public server (`miai/riichi/web`) and a static page (`npm run build:web`) that names the original, this source and what is kept. The server keeps no logs or reviews: it deletes them about 10 minutes after they are done, and the reader's own browser keeps the reviews. Each visitor has a day of reviews and editor analyses (`miai/riichi/web/allowances.py`). The page's design is changed accordingly, and its icon and preview picture are its own. A window under 600 px wide gets phone screens of its own (`miai/riichi/frontend/src/phone`): the first page, and a review as its summary, the table with the decision under it, and the hands.

## Running the web edition

1. Set the two addresses in `miai/riichi/frontend/.env.web` and the host in `miai/riichi/frontend/functions/index.js`.
2. `npm ci`, then `npm run build:web`. `miai/riichi/frontend/dist-web` is the page, for Cloudflare Pages.
3. Build the native libraries as [BUILDING.md](BUILDING.md) says and install the models with `miai.riichi.local.packages`.
4. Run `miai/riichi/web/run.sh` on macOS, or `python -m miai.riichi.web` elsewhere, and reach it through a tunnel. It signs the copies browsers keep with `seal.key` in its data folder: without that file the copies made before no longer work. It trusts `CF-Connecting-IP`, so nothing but the tunnel may reach its port.
