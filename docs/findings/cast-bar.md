# The cast bars

The liquid in the game's cast bars (`CastBar.lua`): the player's, and the target's and focus's under their frames. Each
on or off (`castBar`, `targetCastBar`, `focusCastBar`), all three in a colour for each cast type (`castColor`,
`castChannelColor`, `castInterruptedColor`, `castCraftColor`; Game Colour is the game's gold, green, red and blue:
Spellfire, Emerald, Crimson and Artisan in `CastBar.THEMES`, themes of their own made after the game's art (asked for: Nature's leaves and Holy's orange
were not the cast bar's), in the Casting group any bar can pick from; Spellfire's gold sampled from the game's fill in
game), and the effects set on the Casts card (the player's cast bar's own, `spot.effects`). In the editor a
Cast Bar frame of its own (`FRAMES.cast`): the three on/offs as rows first (`rowsFirst`), then a card for each cast
type's colour (`noCheck`, on while any cast bar is: `anyOf`), the Casts card carrying the effects and the others only
their colour (`shared`); an example on the screen between the pet and the Personal Resource Display plays the open
card's kind of cast (`Preview.CreateCast`). A panel in Edit Mode's Cast Bar dialog (`EditModePanel.lua`) has the same
controls, the colours first and the on/offs after them, as every frame's panel lays out its rows (it does not follow
`rowsFirst`).

## Read from Forever's source

`Blizzard_UIPanels_Game` on the `forever` branch: `Shared/CastingBarFrame.lua` and `Mainline/CastingBarFrame.xml` (the
toc loads `[Family]\CastingBarFrame.xml`, Mainline on Forever).

- `PlayerCastingBarFrame` is a StatusBar (`PlayerCastingBarFrameTemplate`: 208x11, strata HIGH, toplevel, hidden until a
  cast, an Edit Mode system of its own). The game's own Lua fills it every frame (`CastingBarMixin:OnUpdate`: its value
  grows by the frame's time, a channel's shrinks) and places its spark from that value.
- The fill's art is swapped by atlas at a cast's start and end (`UpdateBarFillTexture`: `ui-castingbar-filling-standard`,
  `-channel`, `-uninterruptable`, `-interrupted`, `-applyingcrafting`, and the `full` art when done), with
  `SetStatusBarColor(1, 1, 1)`. Forever's player bar is the modern look (no `classicStyleCastBar`), with `playCastFX` on:
  flakes, a glow line, wisps for a channel.
- Its border (`ui-castingbar-frame`, ARTWORK 4), flakes (ARTWORK 5), flash and text (OVERLAY 1) and spark (OVERLAY 2) are
  textures of the bar itself, at its frame level; its background is BACKGROUND 2. Its `BorderMask`
  (`cast_standard_barmask`) shapes only its effects, not the fill.
- The cast type (`barType`) is passed through `WrapValueInSpellCastSecrecy`: secret for a unit whose casting is secret
  (`C_Secrets.ShouldUnitSpellCastingBeSecret`). So the liquid tells the type from the cast events, on a frame of ours.
- An interrupt does not empty the bar: the modern look holds it, plays a red spark, shake and glow, then fills it to full
  in red (`ApplyInterruptFilledState`, after `InterruptSparkAnim`) and fades it. A failure (`UNIT_SPELLCAST_FAILED`) is
  shown the same way, but only for the cast going (`castID == self.castID`).
- The player's bar is set up with no shield (`PlayerCastingBarMixin:OnLoad`, `showShield` false): an uninterruptible
  cast of the player's has not been seen on it.
- `SetLook`: "CLASSIC" (208x11, effects on) when free; "UNITFRAME" (150x10, `playCastFX` off) is the small look, which
  Cast Bar Underneath on the Player Frame may use.
- The target's and focus's (`Blizzard_UnitFrame/Mainline/TargetFrame.lua`, `TargetFrameMixin:CreateSpellbar`): the
  frame's `.spellbar`, named `<frame>SpellBar`, `TargetSpellBarTemplate` (150x10, on `SmallCastingBarFrameTemplate`: its
  background in BACKGROUND, icon ARTWORK 1, border, spark, flash and text OVERLAY), the same `CastingBarMixin`, set up
  with the shield (`SetUnit(unit, false, true)`). A new target or focus (`PLAYER_TARGET_CHANGED`,
  `PLAYER_FOCUS_CHANGED`): the game looks its cast up again (`UnitChannelInfo`, then `UnitCastingInfo`), and so does the
  liquid, a name there, secret or not, meaning a cast going (never truth-tested). Bar Height fades the frame's content
  pieces, not the spell bar (a child of the frame itself).
- Crafting has a bar type of its own, `ApplyingCrafting` (`ui-castingbar-filling-applyingcrafting`, its own glow and
  finish animation), told by the cast info's sixth return, `isTradeSkill` (`UnitCastingInfo` and `UnitChannelInfo`).
  `GetEffectiveType` checks it first, before the secret-wrapped types, and returns it unwrapped. Only the player's bar
  shows a craft at all: the target's and focus's are set up with `showTradeSkills` false (`spellbar:SetUnit(self.unit,
  false, true)`), and the game's bar leaves a trade skill out there.

## How the liquid sits in it

One more bar of `Bars.lua`'s (`Bars.AddSpot`), with fields of its own:

- `exact`: fed every frame, unsmoothed. The health bars' feed (every 0.05 s, eased by the client) would trail the
  game's spark, and ease backwards from full to empty between back-to-back casts.
- `cast`: its liquid sorts among the bar's own textures, so it goes in the bar's BORDER layer (`Bars.raid.LAYERS`, as
  the raid frames'), over the background and under the border, spark, flash and text; a clipping frame is drawn outside
  the layer sorting, so the liquid is cut to the bar by a square mask of ours (`Square.tga`), its motes left free.
- Counted apart from the unit bars in `Bars.Apply`: it needs no unit events (a cast bar's liquid alone does not register
  the health and power events).
- Its look: Spellfire's gold for a cast, Emerald's green for a channel, Crimson's red once interrupted or failed,
  and Artisan's blue for a craft (asked for: a look of its own, as the game's). A craft is told at its start
  (`UNIT_SPELLCAST_START`) or when looked up by `isTradeSkill`, true and not secret (a secret answer shows as a cast,
  never compared); it is a cast all the same (`going` "cast": its completion, its build up), only its look (`kind`
  "craft") differs. A splash off the front on a cast's completion (`UNIT_SPELLCAST_SUCCEEDED` for the cast's own
  GUID: an instant cast during it succeeds too) or a channel's end, a smaller one on an interrupt. A stop, failure or
  interrupt counts only for the cast going, matched by its GUID as the game's bar matches `castID` (a review found
  another spell pressed mid-cast, failing with its own GUID, turning the bar red while the game's stayed gold); a
  cast met mid-way (a new target, the bar turned on, a `/reload`) takes its GUID from `UnitCastingInfo`'s seventh
  return. A secret GUID, or none known, counts as the cast's own. Not yet seen in game: whether a cast's
  `UNIT_SPELLCAST_STOP` comes before or after its `SUCCEEDED` (the game's bar never handles `SUCCEEDED`; `Dots.lua`
  and `Heals.lua` allow for the stop first). So both orders work: a success, failure or interrupt still counts for a
  cast stopped within `CastBar.STOP_GRACE` (half a second). Only a success: after its stop the game's bar is no longer
  casting and ignores a failure or interrupt (`HandleInterruptOrSpellFailed` needs `self.casting`), fading gold, and
  so does the liquid (a later review).
- Empowered casts (`UNIT_SPELLCAST_EMPOWER_START`/`STOP`, the game's bar handles them) are not followed: Forever's
  classes have none that has been seen. One would show as a cast's look, or none.
- Edit Mode shows the bar with no cast going (`UpdateShownState`, `isInEditMode`), at whatever look the last cast left;
  so the red after an interrupt goes back to gold once the bar has had time to fade (`CastBar.REDO_AFTER`).
- Its motes and particles: seen in game (2026-12-09), Spellfire's sparks showed far left of a part-full bar, and all at
  once from the cast's start. The liquid's frame is a bar-width wide, ending at the fill's edge, so part full it reaches
  left of the bar, and the surface particles spawn along all of it; a clip frame cuts that on the health bars, but the
  cast bar has none (it would break the layer sorting). So its motes take a mask of their own (`b.moteMask`: from the
  bar's left edge, `SPILL` above, below and past its end), and its theme's particles build up with the cast's progress
  squared (`CastBar.Update`, `Liquid.ambientGain`, read from the bar's value; all of them where that is secret).

## Captured

2026-12-09, `/sab capture cast` (7 px a unit): the game's fills measured darkest, mean and brightest, a cast's gold
(198, 149, 5; 226, 196, 50; 255, 247, 142), a channel's lime (56, 126, 10; 103, 179, 21; 153, 222, 32) and an
interrupt's rosy red, cracked (130, 10, 9; 194, 58, 62; 234, 134, 136); Spellfire, Emerald and Crimson are matched to
them (`branding/gallery/cast_compare.png` sets them side by side).

Matched more closely with `tools/harness/castmatch.py` (the liquid drawn full, averaged over two seconds, measured as the
game's fill): the game's fills are flat along the bar and shade top to bottom (gold 163, 101, 0 at its top to 244, 238,
122 near its bottom; its columns within 20 of each other), where the liquid's own look is a gradient along it to the
front and a light band through the middle. So the three themes are nearly flat along the bar (fillA close to fillB),
shaded by height (`shade`: a dark top, a bright base) and keep a fifth of the middle band (`core`). Scores (the mean
difference of the rows and columns, 0 a match) went from 30.7, 27.4 and 25.1 to 14.0, 12.0 and 14.9.

Then the texture, asked for ("are we able to animate/mimic the texture as well?"). The game's gold has sharp white
flame streaks leaning up and to the right, its green wide arcs swooping over in families, its red a zig-zag of thick dark
cracks lit along their edges. Textures drawn after each in the bar's proportions and fitted to its height matched it
still (castmatch on one moment: 15.6, 14.8 and 16.4), but in motion every try at the gold's and the green's looked
wrong, and each step taught something:

- Drifting at the liquid's usual few px a second while the bar filled at 115, the texture read as a still pattern
  uncovered by the fill ("just looks like the texture is being spread out, and not swirling and changing").
- Flowing five times as fast, quickening with the cast's progress, a second set against the first, swaying and surging
  out of step: "looks like worms swirling inside a tank".
- Both sets one way, surging together: "still kinda looks like worms plus too fast, it should look like the water is
  flowing". Thin sharp strands read as creatures once they move, whichever way they go.
- The liquid's own water veins at its usual strength: "too much texture, when going fast it looks really bad". The
  liquid's flow is hurried by how fast its bar fills (`speed / 2000`, made for health changes), and a 1.5 second cast
  fills the cast bar at some 140 px a second, five times the flow of a slow one.

Four mocked up side by side (no moving texture; soft clouds only; the water veins at half strength; the game's strokes
held still): chosen, the water veins at half strength (`swirl.alpha` 0.8) at one calm pace, the cast bar's liquid not
hurried by its filling (`Liquid.ownPace`, set by `CastBar.Update`). Crimson keeps its still cracks (Shards, its
`clouds` with `fit` and `still`), toned down with the rest (asked for): the cracks' dark 0.5 and their lit copy 0.15,
its glowing cracks 0.5, its crackle rarer and dimmer. The particles still build up with the cast.
Not yet seen in game.

Crafting's look (Artisan): a first pass in bronze was wrong. A screenshot of the game's crafting bar (a Runecloth
Bandage, 2026-12-11) shows a blue, shaded as the others: dark navy at the top (about 14, 33, 65) to sky blue near
the bottom (90, 191, 240), a pale line along its base, mean 65, 138, 198. Artisan is matched to it in the calm
shape the other three settled on. Then captured (`/sab capture cast`, `cast-fill-craft`, 2026-12-11) and measured
with castmatch: 9.7, the closest of the four (rows within about 15 of the game's but for its pale base line, which
the liquid's bright base spreads wider; brightness 127.9 against 121.8, spread 26.1 against 27.4).

A blue streak at the bar's bottom edge as a cast completes (seen in game, 2026-12-11, "a blue tint on every cast"):
most likely the game's own finish, not the liquid. `StandardFinish` sweeps `EnergyGlow` (`Cast_Standard_GlowLine`,
ADD, masked to the bar) from 100 below the bar's centre to 120 above in half a second; where it crosses the bottom
edge, under the fill, it shows its own pale cyan, and over the fill it reads white-gold. Not yet checked with the
liquid off. It is the game's texture, which the liquid may not fade (CLAUDE.md).

An interrupt fills the liquid to full red at once (seen in game, 2026-12-11): as the game's own bar does. Its
`InterruptSparkAnim` holds for only 0.1 s, then `ApplyInterruptFilledState` sets the bar to its maximum, and the liquid
follows the bar's value. Asked whether to hold the liquid where the cast was cut, or pour it to the end instead: kept
as the game does.

## Seen in game

2026-12-09, the first trial (one look per cast type, no settings): the liquid fills the bar under the game's spark,
border and text, and looked right ("looks awesome").

Not yet seen: the target's and focus's (a target's casts may be secret: whether the bar's value comes through to our
hidden bar), the editor's example and the Edit Mode panel, a colour other than the game's per cast type (whether the
game's gold flakes and glow clash with it), whether the fill comes back for a frame when the game swaps its art, the
splash inside the game's flash and fade, back-to-back casts, and the small look (Cast Bar Underneath).
