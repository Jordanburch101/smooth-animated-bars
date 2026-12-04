# Threat

Threat Colours (asked for by a tank, to follow aggro on the health bars): what Forever lets an addon read of threat, and
how the colours are worked out.

## Reading threat

*Where:* `Bars.lua` (`Bars.threat`)

Forever's docs (the `forever` branch's `Blizzard_APIDocumentationGenerated/UnitDocumentation.lua`) mark
`UnitThreatSituation` and `UnitThreatLeadSituation` `SecretWhenUnitThreatStateRestricted`, and
`UnitDetailedThreatSituation` `SecretWhenUnitThreatValuesRestricted`. `SecretPredicatesDocumentation.lua` says queries
"where one unit token is the player ... while the other is a nameplate, boss, target, etc., are generally not secret",
and `C_Secrets.ShouldUnitThreatStateBeSecret(unit, mobUnit)` says when they are. So the addon asks only
`UnitThreatSituation("player", mob)` (0 to 3, nil off the mob's threat list) and takes a secret answer as no threat: the
bar keeps its usual colour. Other addons on Forever (Frames Forever, FlareUI, ClassicUI Forever) treat the same answers
as possibly secret.

The states, from the player's side:

| Status | Tank | Anyone else |
|---|---|---|
| 3 (securely tanking) | Safe | Danger |
| 2 (tanking, someone above) | Warning | Danger |
| 1 (not tanking, above the tank) | Danger | Warning |
| 0 (not tanking) | Danger | Safe |
| nil, the mob on a group member | Danger | (none) |

A tank's mob off its threat list altogether but attacking the group is Danger too (`Bars.threat.OnGroup`: in combat,
attackable, its target in the party or raid), never a player or a pet's (no tank to lose them in a battleground).

As the game's own frames (`CompactUnitFrame.lua`, `GetAggroHighlightThreatSituation`), nothing shows while the player is
alone; here a pet out counts as a group, so a hunter's or warlock's pet tanking shows. The game colours a tank's plates
from `UnitThreatLeadSituation` (how far above the second); the addon keeps to `UnitThreatSituation`, whose states read
the same for every role.

Auto's tank is the game's own answer, `PlayerUtil.IsPlayerEffectivelyTank` (`Blizzard_SharedXML/UnitUtil.lua`):
`UnitHasEffectivelyTankAura("player")`, else the tank role in a group. It is asked again at most once a second, and on
`UPDATE_SHAPESHIFT_FORM` and `PLAYER_ROLES_ASSIGNED`.

## When it changes

`UNIT_THREAT_LIST_UPDATE` (the mob's token) and `UNIT_THREAT_SITUATION_UPDATE` (the player's) colour the target's,
focus's and targets of target's health again at once, and a plate's on its next update; plates are looked at every half
second anyway (`PLATE_COLOR_EVERY`). The events are registered only while a threat setting is on
(`Bars.WatchThreat`). A colour change is a new theme (`Liquid:SetTheme`), which keeps the waves but drops the particles
in flight.

A plate's colour is taken as deep as its own (`PLATE_SHADE`, `Themes.FromColor` deep), so a pure red threat colour shows
as the game's red plate does. A tagged mob's grey wins over threat.

The editor's examples show the three colours (the enemy plates one each, the target Safe) only while the Combat tab's Threat sub-tab is
open (`Bars.threat.demo`), so a colour tried on the Target or Nameplates page still shows on them.

Not yet seen in game: whether `UnitThreatSituation` reads (not secret) against plates and the target inside a dungeon,
whether the threat events arrive for each nameplate token, which auras `UnitHasEffectivelyTankAura` counts on Forever
and whether `PlayerUtil.IsPlayerEffectivelyTank` runs cleanly from addon code, and how often the colours flip in a real
pull.
