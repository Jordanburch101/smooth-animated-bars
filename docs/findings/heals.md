# Heals

The heal marker: the player's heals, other players' heals, heals on party members.

## Heal prediction

Forever's player frame has the game's own heal prediction (`healthBar.MyHealPredictionBar` and `OtherHealPredictionBar`,
Mainline `PlayerFrame.xml`), a flat teal bar seen in game on a priest's Lesser Heal. At the bar's level it draws over
the liquid, so `HealMarker.lua` keeps `MyHealPredictionBar.Fill` transparent while the heal marker shows. The other one
(heals from others) is taken over too, see Other players' heals.

## Other players' heals

*Where:* `HealMarker.lua`, `m.others`, asked for

Forever's heal prediction calculator, filled with `UnitGetDetailedHealPrediction(unit, "player", calc)`, gives
`GetIncomingHeals()` as amount, amountFromHealer, amountFromOthers, clamped, all secret (the calculator's own docs).
amountFromOthers lays out a hidden StatusBar after the player's own heals (`OTHERS_LINGER` after the game's bar goes,
the run eased to nothing). Being secret it cannot say whether anything is coming, so the liquid shows while the game
shows its own bar for others' heals (`OtherHealPredictionBar` on the player and party frames, the `otherHealPrediction`
texture on raid-style frames and the Personal Resource Display, hidden by the game at nothing:
`CompactUnitFrameUtil_UpdateFillBar`, Mainline `UnitFrameHealPredictionBars_Update`); a secret answer fades the liquid
by it (`SetAlphaFromBoolean`). That bar's fill is transparent meanwhile, so the game's predictions are all ours while
the marker shows. In Forever's code the prediction is `UnitGetIncomingHeals`, which in the modern client counts heals
being cast, not heals over time; not yet seen in game what Forever counts. Drawn under the player's heal liquids: BORDER
3..7 on unit frames (`OTHERS_LAYERS`; their ARTWORK sublevels are spent), with a seam of the nearest front before it;
BACKGROUND 1..5 on raid-style frames (`OTHERS_RAID_LAYERS`). A resting party or raid marker is woken by
`UNIT_HEAL_PREDICTION` for its member. The amount is one sum, and each healer's own share (the calculator filled with
that healer) is secret too, so neither says who heals. Their look comes from group members' heal casts (asked for:
always the water look before; `HealMarker.lua`, `casting`, `OthersSchool`): a cast from its start to its end, kept when
its text reads as a heal and its caster's class is a healer's (`Heals.CastSchool`, by class as the player's own), aimed
at whoever `UnitIsUnit(caster .. "target", token)` names, or at anyone where that says nothing (click or mouseover
casts, a secret answer). Holy or Nature where every healer casting at the unit is of that school, the shared look
(`OTHERS_THEME`, Tidal in silvery teal) where they differ or nobody is casting (heals over time); kept while the liquid
drains.

Seen in game on raid-style frames: a paladin's heals still in the shared look. The likely cause, not confirmed: a spell
the player does not know may have no description until the client loads it, so it never read as a heal; with no text,
`C_Spell.IsSpellHelpful` stands in and `C_Spell.RequestLoadSpellData` asks for the text. `/sab heals` lists the last
group casts and what was read of each (`castLog`: the spell ID or "a secret spell", heal / helpful / no heal / no text /
not a healer, and whose target).

From a review: a cast's end can be missed (a loading screen, the caster out of sight, a secret payload), so a cast is
over `CAST_MAX` after its start, and its look kept `CAST_GRACE` after its end while the heal lands; with nobody casting
the shared look comes back while the game still shows others' heals (no cast accounts for them), and stays only while
the liquid drains; the player's own raid token is known by GUID or raid index where `UnitIsUnit` is secret; in a raid
only raid tokens count (the events come for both); the class is asked before any spell text, and a spell's reading is
kept by ID.

Seen in game: a druid's heals on party and raid frames still in the shared look. Likely, not confirmed: Forever's
prediction counts heals over time, which no cast accounts for (Rejuvenation is instant, Regrowth heals on after its
cast). So a group member's heal over time is kept too (`HealMarker.lua`, `hots`, `HotLanded`): from
`UNIT_SPELLCAST_SUCCEEDED`, when its text reads as one (`Heals.HotSeconds`) and its caster is a healer, for as long as
its text says, on the caster's target (`TargetsOf`) or, where that says nothing, on anyone. They are kept by member, as
each awake marker asks at 20 fps. A heal known to be on the member now comes before those on someone we cannot tell;
before, the two mixed into the shared look. `/sab heals` lists them ("heal over time").

Seen in game (`/sab heals`, a party): every other member's cast came with its spell ID secret ("party3 cast a secret
spell: unreadable"), so no spell of theirs can be read, at its start or its success, and the casts never gave the look
in a group (the earlier "looks good" in a dungeon may have been the shared look). So, by what is readable of a member:
- A healer class's cast (`UNIT_SPELLCAST_START`) at a group member (`TargetsOf`) is taken as a heal of its class's
  school (a cast-time spell on a friend is a heal or a resurrection); at anyone else, or no one we can tell, not.
- A healer class's spell landing on a group member (`UNIT_SPELLCAST_SUCCEEDED`) is taken as a heal over time of
  `HOT_GUESS` (12 s, Rejuvenation's), its length being unreadable; a buff taken so only gives that member's others'
  heals the healer's look a while.
- Where nobody is known to be healing the member, the school the group's healers share (`GroupSchool`, every 2 s at
  most): those with the healer role (`UnitGroupRolesAssigned`) if any has it, else those of a healer's class, the player
  left out; the shared look where they differ.

`Heals.CastSchool` now asks the class before the spell ("not a healer" for a mage's cast, "a secret spell" for a
healer's). Seen in game since: a druid's cast heals in Nature. Not yet seen: which of the three gave it.

## Other players' heals over time

*Where:* `HealMarker.lua`, `HealMarker.Probe...`; asked for

Seen in game: other players' heals over time do not show at all. The game's prediction (amountFromOthers) seems to
leave them out, as the modern client's does. Asked for: both ways of showing them.
1. Out of combat, from the members' buffs: another player's heal over time read off them (spell, caster, time left,
   what its text says it heals), kept into combat until it runs out.
2. In combat, where buffs cannot be read, from heals landing on the member (`UNIT_COMBAT` "HEAL", the school readable
   on the player, the amount secret): a run of ticks shows the next tick coming, the secret amount handed to a bar.

Neither source has been seen for other members, so first a probe in `/sab heals` (lines "Others' HoTs"): each member's
buffs as the game gives them when it runs (how many; of those not the player's, the spell, caster, time left and heal
read, or what is secret, or the error), and the last 10 heals landing on the player or a member (action, flag, school,
whether the amount is secret, the time since the last on them, and since a group cast ended). Both were seen in game since, and the display is
built on them (below). Each `/sab heals [note]` is also kept in the saved
variables (`SmoothAnimatedBarsDB.healsProbe`, the last 20, with the note, time, zone and combat), read from Forever's
`WTF\Account\*\SavedVariables\SmoothAnimatedBars.lua` after `/reload`.

Seen in game (a warrior in a party with a healer, the probe's heal lines): heals on the player came as "HEAL" with the
amount secret and the school always 1 (Physical), heals over time too, so the school says nothing of the healer. A
run of them every 3.0 s (a heal over time ticking), with pairs landing together or 0.4 s apart (two heals at once).
Not yet seen: heals landing on party members, and the buff lines.

Seen in game (Maraudon, a party with a druid healer, out of combat, the saved report): every member's buffs readable,
the others' with spell ID, caster token (party3) and expiration; a druid's Regrowth (9856) on party3 and party4 read as
"heals 616 over 21 s" with 8.1 and 2.5 s left. Heals landing came for party1, party3 and party4 as for the player
("HEAL", school 1, amount secret), every 3.0 s per member, some in pairs at 0.0 and 0.4 s. Seen in game in combat: every
buff lookup threw ("Auras cannot be accessed when secret while tainted by 'SmoothAnimatedBars'"), and heals kept
landing on the player, party1 and party2 every 3.0 s, many 0.0 to 0.5 s after some group member's cast ended (any
cast: so only a healer's cast at that member may count a heal as its own).

Not yet seen in game: group heals (Prayer of Healing, Chain Heal) look right only on the caster's target, and bandages
take the caster's class look.

Not yet seen in game: whether other members' casts and their targets are readable there.

Not yet seen in game: any of it, whether the game's bar's shown state is readable on each frame, and the cost.

Seen in game in a dungeon: looks good.

From a review: the amount is never truth-tested (`x and secret or y` tests it), the calculator is asked only while the
game's bar shows, and when it gives nothing the game's bar is left showing (`m.othersBroken`); a woken marker that hides
rests again (`Hide` clears `othersWake`), and only `player`, `partyN` and `raidN` events wake any. On raid-style frames
the player's heal liquid's body, clouds and swirls tie with others' sublevels where others' pool reaches back under it
(no sublevels are free there); accepted.

## Heals on party members

*Where:* `Heals.lua`, `HealMarker.lua`, `BuildParty`; asked for on CurseForge

Who a heal goes to comes from `UNIT_SPELLCAST_SENT`'s target name matched against `UnitName("partyN")` (alone,
`Name-Realm`, or with UnitName's second value), or with no name from the target (`UnitIsUnit("target", "partyN")`). A
member's heals are kept by GUID (name where it is secret), so they stay with them when the party's tokens move; a party
bar whose member changes drops its marker at once (`Owner`). Out of combat a member's heal follows its aura
(`C_UnitAuras.GetAuraDataBySpellName(unit, name, "HELPFUL|PLAYER")`, `RequiresNonSecretAura` in Forever's docs, as the
player's). Markers update at the party liquids' 20 fps and show only while the bar's liquid is live; the game's
`MyHealPredictionBar` there is hidden while they show, as on the player frame.

Not yet seen in game: any of it, in particular the sent name for a member with a surname or from another realm, party
names in an instance, and the aura lookup. Raid-style frames (`raidHealth`) get one too, recipients matched over
raid1..40 as well, a raid unit that is the player counting as the player, and none in Edit Mode (its preview puts the
player on every frame). Laid out for those frames (`HealMarker.lua`, `RAID_LAYERS`): no clip frames (drawn outside the
layer sort there, see Raid frames), square masks to the bar and to past the health's edge, and one heal liquid in
BACKGROUND 3..7, between the button's background (BACKGROUND 0) and the health liquid (BORDER -4..0), so no seam; there
is no room for a second. The button's `myHealPrediction` (BORDER 5) is hidden while it shows.

Not yet seen in game either.

From a review: a member from another realm with the player's first name gets a heal sent at their Name-Realm (exact
readings for the whole group before the loose "Name-...", and the player's only for their own realm, `GetRealmName`);
the player's own raid unit is also known by GUID (`UnitIsUnit` is `SecretWhenUnitComparisonRestricted`); a hidden group
marker looks nothing up while no heal goes anywhere (`Heals.Busy`), raid markers follow `Bars.raid.Rate`, and the aura
check finds who's who once a pass (`unitMap`). Counted in the mock before those: 40 raid frames with ten Renews out went
from about 4600 widget calls a frame to 6400.

A second review: the loose "Name-..." match for a member had no realm guard, so in a raid a heal on an outsider with the
player's first name landed on the player's own raid unit (a member UnitName gives no realm for is now from the player's
realm, and loose matches only where `GetRealmName` cannot be read); a secret sent name is kept for nobody; a member out
of sight (`UnitIsVisible`) keeps a heal whose aura reads as gone; an idle group marker stops before any widget call, and
an owner change on a hidden marker no longer hides it again (that cleared a heal's splash just landed); `TryBuildGroup`
guards both callers. Forever's Chinese battleground bandages say 回复, not 恢复 (now in the cases, 1160).

Reported by a player: Holy Light rank 8 (1177 to 1309, the first rank over 999) showed nothing while the lower ranks
worked. Likely the client writes English amounts with thousands separators ("1,177"), which Wowhead's text (and so the
cases) leaves out; English readers now drop them (`Heals.lua` `plain`, `Dots.lua` `plainSpaces`; Korean and Chinese
write the comma too).

A review found the other languages' heal readers had the same gap (only their DoT readers joined separators): German "um
1.177 bis 1.309" read as 177, a heal over time after its duration as 1, and food as its last three digits.
`L.healReader` now joins "1.177" and "1 177" first (`Locale.lua`, `joinThousands`, a group of exactly three digits, as
Forever's decimals have one). Not yet confirmed in game.

## Heal liquid over the bar's

In game the heal marker's liquid hid the bar liquid's front and showed its own straight cut, though its sublevels are
lower, so sublevels do not seem to order liquids in separate clip frames (the mock does not model draw order).
`HealMarker.lua` lays a seam of the bar's colour over the edge, which looked right in game. `Marker.lua` uses the same
sublevels and has no seam.

Built on that (`HealMarker.lua`, `OthersHots`): another liquid after others' heals (`m.hots`, made with the marker as
others' is: made the first time one showed, it was made in combat, where frames on the game's bars are not made;
BORDER -2..2 on unit frames, under others' heals; with others' on raid-style frames, no sublevels being free there).
- Known: out of combat each member's buffs are read on `UNIT_AURA` (at most every 0.25 s a member), on
  `PLAYER_REGEN_ENABLED` and `GROUP_ROSTER_UPDATE`: another player's heal over time with what its text heals
  (`Heals.HotOf`), its caster's class's look, counted down by its ticks (`Heals.TICK_INTERVAL`) into combat. A lookup
  that throws in combat stops the reads till combat ends. In combat one is let go when its member takes no heal for a
  tick and 1.5 s more since it was read or last healed (dispelled, overwritten).
- Ticks: a heal landing on a member a tick (or two) after another, or a tick after a healer's spell landed on them
  (`HotLanded`), is a heal over time ticking: the next tick shown, the last tick's secret amount handed to the run,
  while ticks keep coming (0.6 s grace), in combat only (out of combat the buffs say exactly). The look from
  `OthersSchool`, the school always being 1. A heal within 0.5 s after a healer's cast at the member, or the player's
  own cast-time spell, ended is that cast's, and one that landed 0.5 s before such a cast's end is taken back
  (`CastEnded`: the events come in either order); while the player's own heals are on the member, ticks are left out
  (theirs cannot be told apart). Known amounts are shown before ticks. Not tried: telling a cast's heal from a tick by
  `UNIT_HEAL_PREDICTION` (a cast moves the prediction, a tick may not), which would also catch a healer's casts whose
  target cannot be told (never in `casting`).

From a review: `UNIT_SPELLCAST_SUCCEEDED` comes at a channel's start and for an instant used during a cast, so it ends
no cast (it had cut a druid's Tranquility's look short); a heal over time guessed from a secret spell (a shield, a
buff, a direct heal as well) gives its look only, never a first tick; others' pool reaches the bar's end as before with
the heals-over-time liquid after it (it had been cut square while a shield moves the health's front); no seam is drawn
from others' liquid while it is faded out or drained; the Others' Heals colour recolours the new liquid too; a raid's
roster changes are read once they settle (1 s), and a cast's end looks only at members heals were seen on.

A second review: a member's key is the same in combat as out of it (`MemberKey`: `Heals.KeyOf`, its GUID kept per token
as it may come back secret in combat, forgotten as the group changes); a buff's caster is the player by `IsMe` (GUIDs
too, `UnitIsUnit` may be secret); a secret buff leaves what is known as it was; a cast ends only by an event of its own
cast GUID (another spell pressed mid-cast fails with its own); Heal Marker turned on reads the group's buffs at once;
the probe leaves the player's raid token and casts' successes out.

Seen in game (a dungeon with a druid healer): working well. Not yet seen apart: the known amounts against the ticks,
raid-style frames in a raid.
