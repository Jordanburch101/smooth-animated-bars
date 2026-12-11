# The editor and settings

The settings window (`Editor.lua`), how settings are kept and registered, and profiles.

## The editor

*Where:* `Editor.lua`

The game's `ButtonFrameTemplate` window (as the setup's), tabs on the character sheet's title plaque
(`UI-Character-Info-Title`, as Road to Sixty's mode switch: the picked one in colour, the others desaturated at 70%; the
scene buttons under the screen too), `UICheckButtonTemplate` boxes, `UIPanelButtonTemplate` buttons, and chips of our
own. Its colour tiles are stills of each theme's liquid (`PaintTile`): the fill's gradient, the theme's cloud and vein
textures in its colours, the front's glow and line, and two of its particles (its ambient ones, else its burst's), all
static, so a drawer of 26 costs nothing while open. Nothing in it is protected, so it opens in combat, unlike the game's
settings panel. Its first build (a sidebar of sections over one preview) was replaced, on the user's choice of mockups
(canvas "SAB Options Redesign", board E), by a screen of every example at once where the game puts them, clicked to
edit, and an inspector of bar cards with Colour and Effects drawers. The examples are `Preview.lua`'s: `Create` (the
player and target), `CreateSingle` (the target's art standing for the focus, pet or target of target, smaller, each in a
place of its own: the first layout swapped them into the target's place, and a bigger window was asked for to show them
all; the screen's layout was then measured on a screenshot from the game and agreed on a mockup, canvas board F, which
made the window 1180 x 630), `CreateParty` stacked, `CreatePlates`, `CreatePRD` (flat bars raised as the real ones,
`Bars.Preview` with `flat`) and `CreateRaid` (ten raid-style frames in solid colours, as the game's raid art is by path;
`spot.raidLook` gives them the raid frames' colours from the CVars and each member's class, and no spill: the frames
touch, and in game the first build's motes flew over them). All play the scenes (`SetScene`: fight, damage, heal, power;
groups take the frames' rows a little apart); the one being edited at full speed and the rest at a third, idling at 10
fps (`Preview.SetActive`, `spot.calm`), as about 40 liquids show at once. A frame whose health and power are both off
rests full and still instead of playing the scene (`Preview.Resting`, in `SetFraction` and `SetPlate`), asked for once
raid frames, off by default, kept animating their plain fill. The heal scene feeds a heal marker on the example's health
(`HealMarker.Preview`, named "preview" so real heals and meals never reach it): a Renew, then a bandage; in game the
first build's Healing only moved the bar (seen). Its panels (the screen, the inspector, the cards and rows) are Road to
Sixty's panes (its `Screens.Pane`, `Editor.lua` `Pane`): `BackdropTemplate` with the tooltip border and ground by file
ID (137057, 137056, as AceGUI uses them on Forever; the backdrop hands them to `SetTexture`), grey 0.6, gold on the open
card; the screen's is an edge-only frame over its examples.

Not yet seen in game. A colour tile under the mouse is tried on every bar its setting reaches, real and example, without
being saved (`Core.Try`, read by `Core.ColorChoice`), until the mouse leaves or the window closes. In game the first
drawers were empty: a pane anchored TOPLEFT and RIGHT has its vertical middle pinned to its parent's too, which gave it
a negative height (the mock does not model that); panes take both top corners now. The stage's backdrop is a vertical
gradient (`SetGradient`), dusky blue as in the mockup. The settings page's preview is built at `PLAYER_ENTERING_WORLD`
(`Options.BuildPreview`), never while the settings panel is open.

Not yet seen in game: this layout.
## Settings and effects

Every setting is in the editor (`Editor.lua`, `FRAMES` and `TABS`), a window of ours with live examples, opened by
`/sab`, the unit frame menus and Open Editor on the settings page. A new setting needs a control there; the tests check
every setting has one. The settings page is a landing page, a canvas category built at login (`Options.lua`); every
setting is still registered with the game (`Settings.RegisterAddOnSetting`, no rows) and changed through it
(`Core.SetSetting`). Never register initializers into the game's vertical layout lists: on Forever that taints the
Social page. `tools/harness/editor_shot.py` draws the editor's layout. One exception to registering: a bar's own effects
(the profile's `effects[barKey][effect]`, `Core.SetEffect`), a nested table the Settings API cannot hold, read by each
bar's liquids and markers (`b.opts`, filled by `Bars.FillEffects` whenever an effect changes).

A second exception, asked for: the player's own themes (the Themes tab, `Core.NewTheme`, `Core.SetTheme`,
`Core.DeleteTheme`), kept account-wide in `SmoothAnimatedBarsDB.customThemes` rather than in a profile, as the profiles'
colour settings name them and every character can use them. Each is a name, a base (a built-in theme whose colours are
its own, `Themes.IsBase`: not Class Color, Faction or Prismatic, whose `Resolve` and `Colors` would override the
player's) and four colours as hex (`Themes.CUSTOM_COLORS`). `Themes.BuildCustom` takes every other colour from those
four, the base's particles', shade's and lightning's too, so none of its hues is left. Keys are `user:<n>`, counted up
and never used again: a profile not cleaned since a theme was deleted can then never find another in its place.
`LoadThemes` puts them in `Themes.list` before any profile is cleaned, as `Clean` drops a colour no theme has. They are
not in `Themes.order`, so `GetThemes()` offers other addons the built-in ones only. Deleting one puts every colour
setting that picked it, in every profile, back to its default (the one in use through its registered setting).
Colour tiles are made once and painted in place (`TileLayers`, `PaintTile`): a drawer's Yours group reuses its tiles
as themes come and go (`CustomTiles`, on `Themes.customVersion`), as the editor never frees a frame. The tab's sample
bar is a preview with its own choice (`spot.always`, `spot.choice`). The name box is the game's `InputBoxTemplate`, as
other addons on Forever use it.

The markers' colours (asked for, the Combat tab): a registered setting for each heal look and DoT school ("default",
its own look, or a theme key: `healHolyColor`... `dotArcaneColor`, `Core.EffectChoice` with what is tried). A first
build listed them as 13 cards down the Combat tab between its switches; in game that was one long, hard to read scroll.
On the user's choice of mockups (canvas "SAB Combat Tab Redesign", option A), Combat has sub-tabs (`subs`, `page.sub`:
Markers, Threat, Mana & Rage; each item names its `sub`, and Defaults resets only the one shown), and each marker is a
card like a bar's (`MarkerCard`: on/off, a summary, a strip of its colours) whose drawer has what it does, its options
(`opts`), its colours two to a line (`slots`), the open one's tiles under them (`openSlot`, one at a time), or the
shield's one colour. A slot's tiles are a bar's Colour tab (`ColourPane`, `bar.effect`), their Basics' Game Colour
tile standing for "Its Own Look" (`HealMarker.DefaultTheme`, `Marker.DefaultTheme`). The threat demo on the examples
runs only on the Threat sub-tab. The DoT Marker's card opens while either DoT marker is on (`marker.active`): the nameplates'
DoTs take their colours and kill icon from it with the target's marker off, as by default (a review found them out of
reach). A slot's tiles are made the first time it opens. A picked theme takes the look's
behaviour (a bandage's pluses, a poison's skulls, a bleed's heartbeat and jets) in its colours (`Themes.OnTheme`), and
other players' heals all take theirs, whatever school. Liquids keep their look's key (`themeKey`, which the skulls and
gush go by) and are given their theme again on a change (`Marker.Recolor`, `HealMarker.Recolor`), never per frame.
Rage Fury, Weakened Soul and Mana Build-Up keep their own looks (the user's choice). The shield takes one colour
(`shieldColor`, `Shield.Recolor`): its gold ones recomputed in place, each as far toward white as it was from the gold
glow, its built textures tinted again with their alphas kept, and exactly its own at the default. Not yet seen in
game: the name box, the colour picker over the editor
(`ColorPickerFrame:SetupColorPickerAndShow`, raised over the editor, its strata left as the game's; Forever's source shows it cancels on Cancel, Escape and any click outside it, so a colour is kept only with Okay), and the cost of every bar taking a new theme as
the picker is dragged.

Two effects are amounts, not switches (`Core.EFFECT_LEVELS`, asked for): Animation Speed (`animationSpeed`, 25 to 200%,
`opts.speed`) scales the liquid's own clock in `Liquid:Update`, while the fill speed and lean stay in real time as the
edge follows the game's bar; Wave Intensity (`waveIntensity`, 0 to 200%, `opts.intensity`) scales what `FrontOffset`
returns and the body's cut behind it, so ripples, slosh, lean and wobble grow together (the simulation itself is
unchanged). Both are percentages, held to their range when read (`Core.EffectLevel`).

From two reviews: the settings' clean-up (`Clean`) kept only true or false in a bar's own effects, so its levels were
lost at every login and profile change (now kept as numbers in range); a follower's (the fury's) own tremble is scaled
too, or at 0% it shook over a flat bar past its body's cut; the tips' glow from a slice's speed is scaled. Accepted: below
100% speed a stirred liquid takes longer to go quiet, so stays at full rate longer (cost); at 200% a dent reached 6.2,
past the markers' `OVERLAP` of 6, opening a gap behind a DoT or heal liquid for a frame now and then (13 of 9000
slice-frames measured; `OVERLAP` left as seen in game).

Animation Frame Rate (`animationFps`, 30 to 150, 150 is Unlimited, 60 by default) caps how often a moving liquid
updates; see [performance.md](performance.md).

## Profiles

Settings are account-wide in `SmoothAnimatedBarsDB.global` by default (as the user asked), or a character's own in
`.profiles["Name - Realm"]` ("First Last - Ruleset" on Forever) for a character in `.ownSettings`; `Core.db` is the
profile in use, and the game's registered settings reach it through a proxy table (`settingsView`), so a switch needs no
re-registering. Everything else at the root (`Core.account`) is the account's: the setup (shown once per account), the
changelog, the DoT data, `/sab` logs, the plate art. Earlier versions' flat settings become `.global` on load. A
character's own settings start as a copy of `.global` and are kept if it goes back to sharing. `setupDone` marks that
the setup wizard has run.

Editor's Profiles tab: Use Account-Wide Settings, a picker with arrows and Copy (`Core.SetUseGlobal`,
`Core.CopySources`, `Core.CopyProfile`); clicking the picker opens the game's menu (`MenuUtil.CreateContextMenu`), but
not under the controller interface, for the reason the unit menus are left alone there (`Options.GamepadUI`). A profile
change while the setup is open: its Skip puts back every profile it saw in use, as first seen (a character's own made
then from the shared ones as the shared ones were), but leaves a copy over one as copied (`Wizard.ProfileChanged`; a
review found switching away and back had lost the Skip). A character without a surname since the realm went empty: see
[client.md](client.md#no-realm-since-build-71037).

## Edit Mode's dialog

Our options sit inside the game's Edit Mode dialog (`EditModeSystemSettingsDialog`) for each frame we put liquid in
(`EditModePanel.lua`, asked for): the Player, Target and Focus (each with its target of target, drawn on it: both share
one set of settings, so either panel changes both), Pet, Party, Raid Frames, Personal Resource Display and Cast Bar
(`docs/findings/cast-bar.md`: three on/offs and a colour for each of four cast types). Each panel is
built from the editor's description of its frame (`Editor.Frame`): its bars' liquid, their colours, its heights where it
has them, its other rows (Grey When Tagged by Others, greyed while it does nothing), and More Options at that frame. The
selected frame is told by its `system` and `systemIndex` (`Enum.EditModeSystem`, `Enum.EditModeUnitFrameSystemIndices`),
or by the game's frame where an enum is missing. With the Party frame's Raid-Style Party Frames on (its own Edit Mode
setting, read through its read-only `GetSettingValueBool`), or the controller interface on (which makes them raid-style
whatever the setting, as `EditModeManagerFrame:UseRaidStylePartyFrames` decides), the Raid options show instead, as our
raid settings colour those frames. Boss and Arena get none. Read from Forever's source
(`Blizzard_EditMode/Shared/EditModeDialogs.lua`, `Blizzard_SharedXML/LayoutFrame.lua`):

- The dialog has no place for an addon's settings. Its rows come from the game's tables
  (`EditModeSettingDisplayInfoManager`), and its row templates (`EditModeSetting*Template`) send every change to
  `EditModeManagerFrame:OnSystemSettingChange`, so ours are built from `UICheckButtonTemplate` and
  `MinimalSliderWithSteppersTemplate` and save through `Core.SetSetting`.
- The dialog is a `ResizeLayoutFrame`: `UpdateDialog` runs `UpdateSettings`, `UpdateButtons`, `UpdateExtraButtons`, then
  `UpdateSizeAndAnchors`, whose `Layout` sizes the box round every shown child not opting out. The selected frame's
  panel, a child of the dialog, is shown and every other hidden in a `hooksecurefunc` on `UpdateExtraButtons` (called
  only from `UpdateDialog`), and the game's own `Layout` grows the box round it. Nothing else is written on the dialog:
  only the game's `hooksecurefunc` wraps its `UpdateExtraButtons`. A layout at other times (an `OnShow`, a child marked
  dirty) finds the panel as that hook left it, so it holds.
- `Layout` reads its children's Lua fields (`ignoreInLayout`, `includeInLayout`, `layoutIndex`, `IsLayoutFrame`...).
  None is ever set on the panel (its state is in a local table), so the game reads nothing an addon wrote there.

- The colours: a swatch for each bar opens the editor's own Colour tab (`Editor.ColourPane`: the tiles, Yours, the +
  tile, the line saying what is picked or tried) in a flyout of ours beside the dialog. Not in it: the tiles are about
  270 tall, which would make the box very tall (an estimate, not measured: near the screen's height at a UI scale of 1,
  where UIParent is 768 tall), and a part of ours changing height inside the box would need the game's layout run again,
  which only the game's code does. The flyout is parented to `UIParent`, so the dialog's layout never counts it, and it
  closes with the panel. A menu was tried first (`MenuUtil`), and replaced by this, asked for, to look as the editor
  does.

- Read from the source, not yet seen in game: the dialog's `OnKeyDown` (Escape clicks its close button, other keys go
  to the selected frame) may take keys while the flyout or the editor (opened from More Options or the + tile, raised
  over the dialog) is in front.

Seen in game (2026-12-09): on the Player Frame the box grows round the panel, the controls work, and the flyout opens
beside the box with the editor's tiles, the swatches painted as tiles reading well; the other frames' panels show with
no errors. Not yet seen: whether each box still fits the screen (Target's panel is the tallest, 380 against the Player's
226, and Focus's 348, with their targets of target; Raid's and the Personal Resource Display's are 162, but the Raid
box, and Party's with Raid-Style on, already hold many rows of the game's), the Raid-Style Party Frames switch, and
whether Forever counts any of it as taint. To try (`/console taintLog 1`): pick the Player Frame and the Target Frame in
turn, drag Frame Size, Revert Changes, save a layout, move an action bar, leave Edit Mode, then fight and open Edit Mode
again; look for "Interface action blocked" and the taint log's lines naming Smooth Animated Bars.
