"""Measure the cast bar's liquid against the game's own fills, to match its themes to them (Spellfire, Emerald, Crimson,
Artisan).

Usage: python castmatch.py <addon dir> [out dir] [theme.field=r,g,b ...]
e.g.   python castmatch.py SmoothAnimatedBars preview emerald.fillB=0.6,0.9,0.1 "emerald.shade={dark=0.5}"

For each cast type, its Game Colour liquid is drawn full in the cast bar (its motes left out), averaged over two
seconds of its motion, beside the game's fill for that type as /sab capture cast captured it (branding/art,
capture_art.py --cast). Both are measured alike and printed side by side: the colour in 11 rows top to bottom (the
game's fills shade top to bottom), in 8 columns left to right (they are flat that way), and the brightness's mean and
spread, hue and saturation; with a score, the mean difference of the rows and columns (0 is a match). Writes
castmatch.png: each game fill above the liquid, enlarged, and castmatch_still.png: the same at one moment, its texture sharp.

A field set on the command line overrides the theme for this run only (a colour as r,g,b in 0..1, anything else as a
Lua value), so values can be tried before they are written into Themes.lua. The mock draws added light fainter than
the client, so judge the end result on a screenshot from the game (CLAUDE.md, visual changes).
"""
import os
import sys

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ADDON = sys.argv[1]
OUT = sys.argv[2] if len(sys.argv) > 2 and "=" not in sys.argv[2] else os.path.join(HERE, "preview")
SETS = [a for a in sys.argv[2:] if "=" in a]
# gallery.py reads its arguments when imported: its addon, an out dir, and no scenario to run.
sys.argv = [sys.argv[0], ADDON, OUT, "none"]
import gallery  # noqa: E402

KINDS = [("cast", "cast-fill"), ("channel", "cast-fill-channel"), ("interrupted", "cast-fill-interrupted"),
         ("craft", "cast-fill-craft")]
ROWS, COLS = 11, 8
EDGE = 0.03  # each end of the bar left out: the game's fill art rounds off there
FRAMES, DT = 10, 0.2
LUM = np.array([0.299, 0.587, 0.114])


def lua_value(v):
    if "," in v and "{" not in v:
        return "{ " + ", ".join(v.split(",")) + " }"
    return v


def profile(rgb, alpha=None):
    """Rows, columns and brightness of an image of the bar (float RGB, 0..255), its ends left out."""
    h, w, _ = rgb.shape
    inner = rgb[:, int(w * EDGE):int(w * (1 - EDGE))]
    ok = None if alpha is None else alpha[:, int(w * EDGE):int(w * (1 - EDGE))] > 0.8
    rows = []
    for i in range(ROWS):
        y0, y1 = int(i * h / ROWS), int((i + 1) * h / ROWS)
        band = inner[y0:y1]
        m = None if ok is None else ok[y0:y1]
        rows.append(band[m].mean(axis=0) if m is not None and m.any() else band.reshape(-1, 3).mean(axis=0))
    core = inner[int(h * 0.25):int(h * 0.75)]
    cols = [core[:, int(j * core.shape[1] / COLS):int((j + 1) * core.shape[1] / COLS)].reshape(-1, 3).mean(axis=0)
            for j in range(COLS)]
    px = core.reshape(-1, 3)
    lum = px @ LUM
    hsv = np.asarray(Image.fromarray(px.reshape(1, -1, 3).clip(0, 255).astype(np.uint8)).convert("HSV"))
    hsv = hsv.reshape(-1, 3).astype(float)
    # Hue averaged round the wheel, weighted by saturation: a plain mean breaks on red, which wraps at 0.
    angle = hsv[:, 0] * 2 * np.pi / 255
    hue = np.degrees(np.arctan2((np.sin(angle) * hsv[:, 1]).sum(), (np.cos(angle) * hsv[:, 1]).sum())) % 360
    return {"rows": np.array(rows), "cols": np.array(cols), "lum": lum.mean(), "spread": lum.std(),
            "hue": hue, "sat": hsv[:, 1].mean()}


def main():
    art = gallery.cast_art()
    session = gallery.cast_session()
    for s in SETS:
        key, value = s.split("=", 1)
        theme, field = key.split(".", 1)
        session.lua.execute(f"__ns.Themes.list[{theme!r}].{field} = {lua_value(value)}")
    session.lua.execute("__ns.Bars.ApplyColors()")
    K = gallery.K
    pad = 4
    w, h = round((gallery.CAST_W + 2 * pad) * K), round((gallery.CAST_H + 2 * pad) * K)
    bg = Image.new("RGB", (w, h), (0, 0, 0))
    box = (round(pad * K), round(pad * K), round((pad + gallery.CAST_W) * K), round((pad + gallery.CAST_H) * K))
    sheet_rows, stills = [], []
    total = 0.0
    for kind, fill in KINDS:
        session.lua.execute(f"__ns.CastBar.BY_UNIT.player.kind = '{kind}'; __ns.Bars.Recolor(PlayerCastingBarFrame)"
                            "; PlayerCastingBarFrame:SetMinMaxValues(0, 1); PlayerCastingBarFrame:SetValue(1)"
                            "; PlayerCastingBarFrame.fadeIn = nil; PlayerCastingBarFrame:Show()")
        session.run_until(session.t + 1.0)
        acc, spreads = None, []
        for _ in range(FRAMES):
            session.run_until(session.t + DT)
            session.lua.execute("__unmask()")
            session.frame = "__castMover"
            full = session.render(bg, box[0], box[1], K, only=lambda r: not gallery.cast_mote(r))
            crop = np.asarray(full.crop(box)).astype(float)
            acc = crop if acc is None else acc + crop
            # The spread of each moment: averaged, a moving texture blurs flat, while the game's art is still.
            spreads.append(profile(crop)["spread"])
        ours = acc / FRAMES
        game_im = art[fill]
        game = np.asarray(game_im.resize((box[2] - box[0], box[3] - box[1]), Image.LANCZOS)).astype(float)
        g, o = profile(game[..., :3], game[..., 3] / 255), profile(ours)
        o["spread"] = float(np.mean(spreads))
        score = (np.abs(g["rows"] - o["rows"]).mean() + np.abs(g["cols"] - o["cols"]).mean()) / 2
        total += score
        print(f"== {kind}: score {score:.1f}")
        print(f"   {'':6} {'game':>16} {'ours':>16}   diff")
        for i in range(ROWS):
            d = o["rows"][i] - g["rows"][i]
            print(f"   row{i:<3d} {str(g['rows'][i].round().astype(int)):>16} {str(o['rows'][i].round().astype(int)):>16}"
                  f"   {d.round().astype(int)}")
        print("   cols game", g["cols"].mean(axis=1).round().astype(int), "ours", o["cols"].mean(axis=1).round().astype(int))
        for name in ("lum", "spread", "hue", "sat"):
            print(f"   {name:<6} game {g[name]:6.1f}  ours {o[name]:6.1f}")
        pair = Image.new("RGB", (box[2] - box[0], 2 * (box[3] - box[1]) + 6), (40, 40, 48))
        pair.paste(Image.fromarray(game[..., :3].clip(0, 255).astype(np.uint8)), (0, 0))
        pair.paste(Image.fromarray(ours.clip(0, 255).astype(np.uint8)), (0, box[3] - box[1] + 6))
        sheet_rows.append(pair)
        # And one moment of it, its texture sharp (the average blurs a moving texture).
        still = Image.new("RGB", pair.size, (40, 40, 48))
        still.paste(Image.fromarray(game[..., :3].clip(0, 255).astype(np.uint8)), (0, 0))
        still.paste(Image.fromarray(crop.clip(0, 255).astype(np.uint8)), (0, box[3] - box[1] + 6))
        stills.append(still)
    print(f"total score {total:.1f}")
    os.makedirs(OUT, exist_ok=True)
    for rows, name in ((sheet_rows, "castmatch.png"), (stills, "castmatch_still.png")):
        sheet = Image.new("RGB", (rows[0].width, sum(r.height + 12 for r in rows)), (24, 24, 30))
        y = 0
        for r in rows:
            sheet.paste(r, (0, y))
            y += r.height + 12
        sheet.save(os.path.join(OUT, name))
        print("wrote", os.path.join(OUT, name))


if __name__ == "__main__":
    main()
