# Mana and rage

The five-second rule's build-up, the mana a cast will cost and the Rage Fury.

## The five-second rule

*Where:* `ManaRule.lua`

Mana is secret, so the wait is timed from `UNIT_SPELLCAST_SUCCEEDED` and `C_Spell.GetSpellPowerCost`, read at
`UNIT_SPELLCAST_SENT`. In game the build-up ran on spells that cost mana, but what Forever answers for a free cast
(Clearcasting) and when a channel's wait should start are not confirmed; `/sab mana` lists what it saw. A ripple's kick
reaches the small bars' wave limit even at a quarter of its strength, so the build-up turns kicks off entirely
(`Liquid:SetSteady`) rather than scaling them down.

## The mana a cast will cost

*Where:* `ManaCost.lua`, laid out by `HealMarker.lua` (`Kit`)

From Forever's UI source: on `UNIT_SPELLCAST_START` the game takes the spell's cost off the
player's mana bar (`UnitFrameManaBar_Update`, `predictedPowerCost`; the Personal Resource Display's `UpdatePower`) and
lays a flat segment over the gap (`ManaCostPredictionBar`: a frame with a `Fill` on the player frame, a texture on the
display's power bar). It goes at the cast's end, the bar staying where it is if the spell landed, rising back if not.
Instants have no start event, so no segment.

Ours shows only while the game's segment does (a secret answer counts as shown), so it is never ahead of mana the game
has not taken off, and keeps that segment's texture transparent meanwhile. Its width is a hidden bar's, on the mana
bar's own range, given the cost (EllesmereUI draws its own the same way and notes the cost may be secret). It hangs on
the mana liquid's own hidden bar (`Bars.Edge`), not one of its own: the client eases both alike, so where the mana was
before the cast should stay put. Other addons' bars are left alone, as they do not take the cost off.

Its colour is any theme's (`manaCostColor`). The liquid reaches back under all of the mana and its particles are not cut
there (the burst must fly free), so a theme's particles are thrown off its front alone, and fewer (`FrontOnly`).

Casting from a druid's form sends a second `UNIT_SPELLCAST_START` with no GUID (EllesmereUI's note), which is ignored. A
cast's stop and its success come as two events, so a stop is only taken as a cancel on the next frame.

Seen in game (2026-12-31, reported by the user): it works well and looks right, and again with its colour and burst
settings and the reviews' fixes in. Which bars and colours it was seen in was not said. `/sab mana` lists the casts, whether their cost and time were readable, and the
game's segment.

## Rage fury

*Where:* `Bars.lua`, `Fury`

A liquid can react to how full a bar is without the addon learning it. `UnitPowerPercent(unit, nil, false, curve)`
evaluates a `C_CurveUtil.CreateCurve()` on the unit's share of its power (0 to 1) and returns a secret, which `SetAlpha`
takes (Forever's docs: `SecretArguments = "AllowedWhenTainted"`). GlowingBars fades its glows this way. The fury is a
second liquid over the rage bar's, its front the bar liquid's (`Liquid:Follow`), in a child frame of the mover whose
alpha is the curve's. A burst on a rage spend shows the alpha from 0.3 s before (secrets can be kept, only not
compared). Seen in game and liked: the fury fading in with the rage, drawn over the bar's liquid. The fury's burst
showed nothing below half rage (its frame is faded out there), so every spend also throws sparks off the bar's own
liquid. Not yet measured: the cost (`/sab perf`).
