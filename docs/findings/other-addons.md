# Other addons' bars

Bars handed over with AddBar, and the adaptors for addons that do not.

## Other addons' bars

*Where:* `SmoothAnimatedBars.AddBar`, the global table in `SmoothAnimatedBars.lua`; `Bars.lua`, `External`; README "For addon authors"

Asked for by Frames Forever (Halfdays), which hides the game's frames. Their bars are spots with `external` (the
options) in `bars`, built by `NewBar`, set live by `Bars.Apply` under one setting (`externalBars`) and not by our
per-frame ones. The rule on game frames does not apply: the addon hands us the bar and agrees to its fill going
transparent. Frames Forever's code (in `_forever_\Interface\AddOns\Frames_Forever`): its default health colour is a
gradient from `UnitHealthPercent` curves, so secret, followed by the white liquid and a `MOD` tint as on battleground
plates; its "lost health" mode is `SetReverseFill(true)` with the bar showing missing health, so the liquid is mirrored
(`Liquid:SetMirror`); its text is three levels up. At the bar's own level the liquid showed dim in game: the bar's
background, a texture on the bar (dark at 80%), drew over it, as a plate's did. So it is one level up by default
(`level`); seen in game and right. Their heal prediction is a child frame one level up too, past the fill's edge, so
only the front's waves can meet it (not yet seen).

Seen in game: the liquid on their player bars, and their default health colour (secret) through the tint.
`GetReverseFill` (the client's getter), the colour and the level are looked at every 0.1 s. The player's bars get the
heal marker (`HealMarker.lua`, `BuildExternal`: at the liquid's level, under it by sublevels with seams, as on the
player frame; hidden on a bar filling from the right) and the mana build-up (`ManaRule.lua`, `Bars.ExternalBars`); seen
missing in game before that (eating, a bandage), and working after. Frames Forever's bars hold a percentage
(`BarValue.lua`: range 0..100 when health is secret), so the marker takes `UnitHealthMax`/`UnitPowerMax` for its range,
not the bar's. Four review agents went over the first version; from them: `AddBar` again with the same arguments does
nothing (an addon may call it from its updates; it had snapped the liquid and cleared its motes), options are checked
and an unknown theme falls back, our own bars and nameplate units are declined (nameplates taken since, below), at most `External.MAX_GROUP` (10) party
and raid bars and no fury on them, a bar's errors are reported once (`Bars.Reported`), bars added before
`PLAYER_ENTERING_WORLD` wait for it (`Core.ready`) so the login order of `Bars.Apply` and `HealMarker.Apply` holds, the
heal seam takes a secret colour directly, and the table is read-only. A target's health bar gets the DoT marker
(`Marker.lua`, `BuildExternal`, `RaiseExternal`): seen missing in game (a Rend on Frames Forever's target), and working
after. Measured against `UnitHealthMax("target")`, at the liquid's level. On a bar filling from the
right (FlareUI's Mirror Bars; hidden there until PR #16) it mirrors with it (`Marker.lua`, `SetMirror`), `Bars.Front`
putting the health's front on the end's right edge.

The kill icon goes on the frame's portrait (`ExternalPortrait`): FlareUI's by its own `FlareUI_UnitFramesAPI` (its
`API.md`; the icon must stay under 21 levels above the portrait, where its level disc and crest go), another's by the
usual field names on the bar's parents (EllesmereUI's `Portrait`). With no portrait shown (FlareUI's Portrait set to
None) the only place left is the middle of the health bar, over the target's name, so it stays away unless the player
picked a place for it (`Marker.HasIconPlace`). Our own taller target frame, handed over as another addon's is, had no
kill icon until then either. Seen in Road to Sixty's test bed with the real FlareUI 7.4.11 and EllesmereUI, and by PR
#16's author in game with FlareUI. Another addon's nameplates still get none.

Frames Forever hides the game's player and
pet frames with `SetAlpha(0)` (target, focus and party it reparents to a hidden frame), and "immersion" addons fade idle
frames out the same way. `IsVisible` does not see alpha, so in Halfdays' `/sab perf` the hidden player frame's liquids
still ran (0.12 ms a frame each). So a bar is `shown`, `hidden` (`IsVisible` false) or `faded` (effective alpha under
0.01; `Bars.lua`, `Sight`: `GetEffectiveAlpha`, frames only, `SecretReturnsForAspect` Alpha and
`RequiresScriptObjectAlphaAccess`, so under `pcall`, a secret taken as shown). It is found once a frame in `UpdateBar`
(`b.sight`) and reused by events, `/sab perf` and the markers (`Bars.Sight`): each check is three widget calls. A faded
liquid pauses like a hidden one. A faded marker pauses rather than hides: hidden, it forgot what it had shown, so each
fade-in replayed a meal's release and grew the DoTs in from nothing (a review caught it). While faded it drops landings
and ticks (`calm`), and a buff reached meanwhile sates the bar quietly (`Bars.Sate`).

A secret colour's `MOD` tint takes no alpha (PR #14, reported with FlareUI 7.2.6): on a frame faded out it stayed over
the world as a coloured box, while the liquid under it faded. Faded to a readable 0 the bar is `faded`, and `UpdateBar`
hides the tint as the bar leaves sight (`ApplyColor` does not show it while `b.sight` says faded or hidden, and gives it
back when the bar is seen again). FlareUI fades its frames by its Show conditions, an alpha from a `UnitHealthPercent`
curve (`Modules/Visibility.lua`, `UnitApplier`), so secret: `Sight` takes it as shown. On another addon's unit frame bar
(`spot.external`, not `spot.nameplate`) whose effective alpha is secret, a secret colour gets no tint and the liquid a
readable stand-in (`External.AlphaSecret`, `External.StandIn`): a player's class colour, a mob's reaction colour, a power
bar its power type's (`GameColor`). A secret alpha is not always a faded bar (FlareUI's range check can make it secret
at full strength in combat), so the stand-in is the colour such a bar mostly has.

A refused `GetEffectiveAlpha` counts as a secret one: the client refuses it on a frame whose own alpha is secret (seen in
`/sab raid` reports), and whether it does on a bar inside a faded frame is not known. The tint is looked at on every
update out of sight, as a bar added again while faded had it shown.

Seen in game (FlareUI 7.2.6, the player frame faded by its Show conditions): the box gone with the first version of
the fix, which took the class colour on every bar with a secret alpha. This version was run with the real FlareUI
(7.2.5, Tint Health and Missing Health) in the simulated client of Road to Sixty's test bed, with the client's secrecy
added by hand: no box with the alpha refused or secret, at a readable 0, or with Other Addons' Bars turned off and on
while faded. The cost there: with both settings on, the health shows the class colour, not FlareUI's tint, while the
frame is visible too. Not yet seen in game: this version, the power bar's and a mob's stand-in, and a frame buffer
(`SetIsFrameBuffer`), which might fade the tint with the bar and keep the exact colour.

Not yet seen in game. Aura timers (issue #13, found in game by a DoT timer addon's author): addons show a target's
debuffs only through the game's `CustomAuraContainerTemplate`, whose buttons drive the bar handed to `SetDurationBar`,
and once an aura is assigned the button and everything in it are forbidden (our liquid's frames too: "calling
'SetVertexColor' on bad self"), its bar's getters included, and `C_UnitAuras` throws in combat. So `AddBar` declines a
bar under a frame with `SetDurationBar` or a forbidden one (`Bars.AuraBound`), and `RunBar` drops one that turns
forbidden without a word in chat. The mock's `__forbid` makes a region and its children reject every method but
`IsForbidden`.

Not yet seen in game: whether the button's `SetDurationBar` and `IsForbidden` answer as expected.

## Adaptors

*Where:* `SmoothAnimatedBars/Adaptors/`, `agent.md` there says when to write one and how

For a unit frame addon that does not call `AddBar`, a file of ours finds its bars and hands them over (`Bars.AddBar`'s
internal `key`: our frame's settings, not `externalBars`). The first is ClassicUI Forever's. Read the other addon's
code, never copy it, and ask its author to call `AddBar` too. An adaptor steps aside for a bar that addon hands over
itself, removed or not, and for one whose liquid failed (`Bars.HandedBy`, `Adaptors.Hand`): a review found the two would
otherwise swap the bar's options every second and undo its `RemoveBar`. A game bar it unmasks (`Bars.Unmask`) is cut by
its clip frame at the bar's edges instead (no spill), or the front's glow showed past a smaller bar onto its art.

Seen in game: ClassicUI Forever's player health, inside its art. FlareUI (6.10 on, `Modules/UnitFrames.lua` `ns.SAB`)
calls `AddBar` itself, with no theme, so its bars kept its colours (a warrior's player bar in class tan whatever the
editor said). Your Colours on Their Bars (`externalColors`, off by default; `Bars.lua`, `ChoiceFor`, `GameColor`) gives
every handed-over bar the colour picked for the frame it stands for, Game Colour being the game's (green health), not
the bar's. A bar's `spot.frame` is set before `NewBar` colours it: set after, a bar handed over with the setting on
(after a `/reload`) failed to set up and kept its own fill (seen in game).

Seen in game and right on FlareUI's bars after that.

EllesmereUI's (`Adaptors/EllesmereUI.lua`, read from 10.2.5; its fields are in `agent.md`) covers three of its modules:
unit frames, party and enemy nameplates. Its plates go in with our key `plate`, so they follow our own nameplate
settings. A new bar whose setting is off is not handed over at all (`Adaptors.Hand`), so nothing is built for it.

It paints on its bars: at the bar's own level its background, and over the fill a dispel's colour (unit frames), tracked
buffs' health colours and a plate's mouseover highlight; one level up the shields, heal absorbs and the party's dispel
colour (on by default). The first version, a level up as `AddBar`'s default, covered the first and tied with the
second (found by reading, in a review). So its bars are `layered` (`External.Square`, an adaptor's option): the liquid
at the bar's level in BORDER, cut by a square mask with no clipping frame, as on the raid frames, where that order was
seen in game (`group-frames.md`). The markers on such a bar are there too, by layer and not by level (`Bars.layers`):
the health liquid BORDER 3..7, the player's heals and the first DoT liquid BACKGROUND 3..7, a second DoT's BORDER -2..2,
every liquid's motes ARTWORK -8 and -7, all under the addon's fill (ARTWORK 0) and what it paints over it. With one DoT
or heals the health's front is over them by layer; a second DoT, and the first over the addon's background
(BACKGROUND 0 and 2), go by sublevels between frames. Those held in game with blocks on the raid frames, where nothing
clips, and did not on the target frame, whose frames clip (`dots.md`).

Seen in Road to Sixty's test bed with the real EllesmereUI (the simulated client, health readable, nameplates made up
by the test, as the simulator has none): its player, target, focus and pet, five party frames and three enemy plates,
each with the liquid to the right level over its own dark background, under its borders, names and percentages, and its
own fill hidden.

The simulator draws frame by frame, gives a frame with `SetUsingParentLevel` one level more than its parent, never moves
a status bar's fill and cannot draw masks. A copy of it taught the order we believe the client has (what a bar holds sorted by level, then
layer, then sublevel) showed a colour laid as the party's dispel colour, one as the unit frames' and a plate's mouseover
highlight all over the liquid, and a made-up DoT on the target under them. It shows our levels and layers are as meant,
not that the client sorts so. The clipping frames were kept there for want of masks.

Seen in game and right (EllesmereUI 10.2.5, by the addon's author): health and power with the liquid at the bar's own level,
over the dark background and under the name, percentage and border; one and two DoTs on its target, the health's front
over them; in a party a dispel's colour, a shield and a heal absorb over the liquid; its nameplates with and without a
DoT, moused over, coming and going; food and heals under the health.

Not yet seen in game: the target of target, the stock styles' rounded masks, a vehicle, and what a crowd of its plates
costs.

The game's plate stays under another addon's, out of sight (EllesmereUI: alpha 0, its children parked on a hidden frame;
FlareUI: alpha 0), and `PlateBar` still found its health bar: each enemy had a second liquid nobody saw. Such a plate is
now left alone (`Bars.crowd.Covered`: another addon's bar on its token, or, until that is handed over, the game's bar out
of sight), and tried again when the addon takes its bar back. Tested in the mock only.

## Other addons' nameplates

*Where:* `Bars.lua`, `Bars.AddBar` (`External.BadPlate`, `CountPlates`, `plateBy`), `Bars.ExternalPlates`;
`Marker.lua`, `NewPlateMarker`, `SyncPlates`

Reported by a player on FlareUI 7.x: DoTs showed only on the target's plate. FlareUI 7 draws plates of its own
(`Modules/Nameplates.lua`, on the game's plates, whose unit frame it fades to alpha 0) and hands their health bars over
(`NameplateExtras.lua`, section 3), but `AddBar` declined nameplate tokens (from the first review, no reason kept), so it
passed `"none"`, and `"target"` on the target's plate, which then got the target's marker. `apiVersion` 2 takes a
plate's token, health only: the plates' DoT marker goes on an enemy's (`Dots.Unit(token)`, against `UnitHealthMax`, at
the addon's level with its liquid one up, `Over`/`External.Raise`; no kill icon), and the bar idles as our plates do
(`spot.nameplate`, `PLATE_IDLE_FPS`), not as a group bar: `slow` would also hold it to 20 fps while moving, stir it
less and reset it on every roster change (a review caught it). FlareUI keeps a plate it lets go on its game plate, hidden, still handed over, and takes it back with the same
`AddBar` when the game puts a new mob there: so the cap (`MAX_PLATES`, 25, our 15 enemies and 10 friends) counts only
plates not hidden, a kept plate is taken back whatever the count, and `NAME_PLATE_UNIT_ADDED` on a token snaps that
token's bar (`plateBy`, the bar last handed over with it). `FrameOf` names a friend's plate `friend` for its colour, and
Game Colour on one is the plate's own colour, not green health. FlareUI reads our saved settings (`plateHealth`,
`plateFriendly`, `plateDots`, `externalColors`, the plate colour keys, `ownSettings`/`profiles`) to decide which plates to
hand over: renaming those breaks it.

Seen in game with FlareUI 7.2.5 and its pull request (malkkav/FlareUI#279): the liquid and the DoT marker on its
plates (a Cursed Ooze with a DoT).

Not yet seen in game: the marker on many plates at once with no target, plates going and coming back, a crowd's cost,
and Your Colours on Their Bars there. The snap on `NAME_PLATE_UNIT_ADDED` may come before the addon has set its bar to
the new mob, and then snaps to the old one's value, as before.
