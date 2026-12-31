"""Tests: the liquid on the unit frame bars, the settings page, slash commands and every theme,
against the WoW mock of the Forever client, where health and power are secret.

Usage: python test.py <addon dir>
Prints each check and exits 1 if any fails (a Lua error also fails with a traceback).
"""
import json
import os
import sys

try:
    from lupa.luajit21 import LuaRuntime
except ImportError:  # some builds of lupa ship without LuaJIT; WoW's Lua is 5.1 either way
    from lupa.lua51 import LuaRuntime

ADDON = sys.argv[1].replace("\\", "/")
HERE = os.path.dirname(os.path.abspath(__file__))
failures = []


def check(ok, what):
    print(f"  {'ok  ' if ok else 'FAIL'} {what}")
    if not ok:
        failures.append(what)


# Helpers in Lua: our frames on a game bar, and what the liquid on it is showing.
HELPERS = """
    -- The liquid's frames on a bar: the first StatusBar and clipping frame of ours on it (the game's own heal
    -- prediction segments there do not clip). It builds them before the markers build their own there.
    function __ours(bar)
        local proxy, clip, mover
        for _, f in ipairs(__frames) do
            if f.parent == bar then
                if f.SetValue then proxy = proxy or f elseif f.clipsChildren then clip = clip or f end
            end
        end
        -- A raid bar's does not clip (its liquid is cut by a mask): the first frame of ours on the bar with a frame in it.
        if not clip and proxy then
            for _, f in ipairs(__frames) do
                if f.parent == bar and not f.SetValue and not clip then
                    for _, c in ipairs(__frames) do
                        if c.parent == f then clip = f; break end
                    end
                end
            end
        end
        for _, f in ipairs(__frames) do
            if clip and f.parent == clip then mover = f end
        end
        return proxy, clip, mover
    end
    function __liquid(bar)
        local _, clip, mover = __ours(bar)
        local n, shown, masked, free = 0, 0, 0, 0
        for _, r in ipairs(__regions) do
            if mover and r.parent == mover and r.kind == "Texture" then
                n = n + 1
                if r.shown and clip.shown then shown = shown + 1 end
                if r.masks and #r.masks > 0 then masked = masked + 1 else free = free + 1 end
            end
        end
        return n, shown, bar.fill.alpha, masked, free
    end
    -- The colour at the liquid's front, from the first slice of the front that shows.
    function __tint(bar)
        local _, _, mover = __ours(bar)
        for _, r in ipairs(__regions) do
            if r.parent == mover and r.shown and r.grad then return r.grad[2][1], r.grad[2][2], r.grad[2][3] end
        end
    end
    function __motes(bar)
        local _, _, mover = __ours(bar)
        local n = 0
        for _, r in ipairs(__regions) do
            if r.parent == mover and r.shown and r.layer == "OVERLAY" and r.sub == 4 then n = n + 1 end
        end
        return n
    end
    function __bars() return { PlayerFrame.healthbar, PlayerFrame.manabar, TargetFrame.healthbar, TargetFrame.manabar } end
"""


def session(saved="{ setupDone = true }", setup=""):
    lua = LuaRuntime(unpack_returned_tuples=True)
    lua.execute(open(os.path.join(HERE, "wowmock.lua"), encoding="utf-8").read())
    lua.execute(HELPERS)
    # As on Forever: every bar's value and range is secret.
    lua.execute("""
        for _, b in ipairs(__bars()) do b:SetMinMaxValues(0, __secret()); b:SetValue(__secret()) end
        __player.power = 1
        SmoothAnimatedBarsDB = """ + saved)
    lua.execute(setup)
    lua.globals().__ns = lua.globals().__loadAddon(ADDON, "SmoothAnimatedBars")
    lua.execute("__fire('ADDON_LOADED', 'SmoothAnimatedBars'); __fire('PLAYER_ENTERING_WORLD', true, false)")
    return lua


def run(lua, seconds):
    step = lua.globals().__step
    for _ in range(int(seconds * 60)):
        step(1 / 60)


def chat(lua):
    return list(lua.globals().__chat.values())


print("== liquid on the bars")
lua = session()
run(lua, 1)
n, shown, alpha, masked, free = lua.eval("__liquid(PlayerFrame.healthbar)")
check(n > 0 and shown > 0 and alpha == 0,
      f"on by default: liquid on the player's health bar with its values secret, game fill hidden ({shown}/{n}, alpha {alpha})")
check(masked > 0 and free == 64, f"liquid cut to the bar's mask, motes left free ({masked} masked, {free} free)")
check(lua.eval("""(function()
    local _, _, mover = __ours(PlayerFrame.healthbar)
    local mask = PlayerFrame.PlayerFrameContent.PlayerFrameContentMain.HealthBarsContainer.HealthBarMask
    for _, r in ipairs(__regions) do
        if r.parent == mover and r.masks and r.masks[1] == mask then return true end
    end
end)()"""), "player health takes the mask on the bar's container")
check(lua.eval("""(function()
    local _, _, mover = __ours(PlayerFrame.manabar)
    for _, r in ipairs(__regions) do
        if r.parent == mover and r.masks and r.masks[1] == PlayerFrame.manabar.ManaBarMask then return true end
    end
end)()"""), "power takes the mana bar's own mask")
check(lua.eval("""(function()
    local proxy, clip, mover = __ours(PlayerFrame.healthbar)
    local a = mover.points.TOPRIGHT
    return a and a.rel == proxy.fill and a.relPoint == "TOPRIGHT" and mover.w == 124
        and mover.useParentLevel and clip.useParentLevel
end)()"""), "liquid frame ends on the hidden bar's fill edge, a bar wide, at the bar's level")
check(lua.eval("""(function()
    local _, clip = __ours(PlayerFrame.healthbar)
    local tl, br = clip.points.TOPLEFT, clip.points.BOTTOMRIGHT
    return clip.clipsChildren and tl.rel == PlayerFrame.healthbar and tl.x == 0 and tl.y > 0 and br.x > 0 and br.y < 0
end)()"""), "clip frame starts at the bar's left edge, with room above, below and past the end")
check(lua.eval("__ns.Bars.Liquid(PlayerFrame.healthbar).n") == 15 and lua.eval("__ns.Bars.Liquid(PlayerFrame.manabar).n") == 8
      and lua.eval("__ns.Bars.FuryLiquid(PlayerFrame.manabar) == nil or __ns.Bars.FuryLiquid(PlayerFrame.manabar).n == 8"),
      "a front's slices by the bar's height: fifteen on the 20 px health, eight on the 10 px power, as many on its fury")
check(lua.eval("""(function()
    local L, theme = __ns.Liquid, __ns.Themes.Get(__ns.Themes.default)
    local short, tall = L.New(UIParent, 100, 10, theme, __ns.Core.db), L.New(UIParent, 100, 20, theme, __ns.Core.db)
    tall:Follow(short, 0.5)
    short.pos[8] = 3
    local ok = pcall(function()
        for i = 1, tall.n do tall:FrontOffset(i) end
        for i = 1, tall.n do short:FrontOffset(i, tall.n) end
        tall:Update(1 / 30, 50)
    end)
    return ok and short.n == 8 and tall.n == 15 and short:SliceAt(15, 15) == 8 and short:SliceAt(1, 15) == 1
        and short:SliceAt(8, 15) == 5 and tall:SliceAt(8, 8) == 15
end)()"""), "fronts of different slice counts are matched by where the slice sits, without an error (a seam or a fury "
      "along a liquid of another count)")
# The layers' caps and the tips are anchored once (Liquid.lua, AnchorCaps, LayoutTips) rather than placed each update:
# laid out by the client, each shown cap must still run from the layer's body to its slice's end, and each tip sit on it.
caps, tips, bad = lua.eval("""(function()
    local L, theme = __ns.Liquid, __ns.Themes.Get("fire")
    local caps, tips, bad = 0, 0, {}
    for _, mirror in ipairs({ false, true }) do
        local liq = L.New(UIParent, 100, 20, theme, __ns.Core.db)
        liq:SetMirror(mirror)
        liq:Splash(1, 50, 60)
        local W = UIParent.w
        for frame = 1, 40 do
            if frame == 20 then liq:SetSize(100, 24) end
            liq:Update(1 / 60, 60)
            local rowH = liq.rowH
            for _, layer in ipairs(liq.layers) do
                for i, cap in ipairs(layer.caps) do
                    if cap.shown then
                        caps = caps + 1
                        local l, t, w, h = cap:Rect()
                        local lo, hi = liq.back, liq.ends[i]
                        if mirror then lo, hi = W - liq.ends[i], W - liq.back end
                        if math.abs(l - lo) > 1e-6 or math.abs(l + w - hi) > 1e-6 or math.abs(t - (i - 1) * rowH) > 1e-6
                            or math.abs(h - rowH) > 1e-6 then
                            bad[#bad + 1] = string.format("cap %d %s: %.3f..%.3f, want %.3f..%.3f", i, tostring(mirror), l, l + w, lo, hi)
                        end
                    end
                end
            end
            for i, tip in ipairs(liq.tips) do
                if tip.shown then
                    tips = tips + 1
                    local l, _, w = tip:Rect()
                    local core = liq.ends[i] - 0.5 - 0.7 * 6 -- edgeCore across the 6 px line, half a pixel inside the end
                    local want = mirror and (W - core - w) or core
                    if math.abs(l - want) > 1e-6 then
                        bad[#bad + 1] = string.format("tip %d %s at %.3f, want %.3f", i, tostring(mirror), l, want)
                    end
                end
            end
        end
    end
    return caps, tips, table.concat(bad, "; ", 1, math.min(#bad, 4))
end)()""")
check(caps > 500 and tips > 200 and not bad,
      f"each cap runs from its layer's body to its slice's end and each tip sits on it, either way round and after a "
      f"resize ({caps} caps, {tips} tips) {bad or ''}")
loss = "PlayerFrame.healthbar.AnimatedLossBar"
check(lua.eval(f"{loss}.fill.alpha") == 0, "the game's red health-loss bar is hidden with the fill")
lua.execute(f"{loss}:Show(); {loss}:SetValue(__secret()); {loss}.fill:SetAlpha(1)")
run(lua, 0.05)
check(lua.eval(f"{loss}.fill.alpha") == 0, "and stays hidden when the game shows it after damage (it would cover the liquid)")
lua.execute(f"{loss}:Hide()")
lua.execute("PlayerFrame.healthbar:SetValue(__secret())")
run(lua, 0.2)
check(lua.eval("""(function()
    local proxy = __ours(PlayerFrame.healthbar)
    return proxy.value == PlayerFrame.healthbar.value and proxy.max == PlayerFrame.healthbar.max
        and proxy.interpolation == Enum.StatusBarInterpolation.ExponentialEaseOut
end)()"""), "the hidden bar takes the game bar's secret value, smoothed")
check(all(lua.eval(f"(select(2, __liquid(__bars()[{i}])))") > 0 for i in range(1, 5)),
      "all four bars: player health and power, target health and power")
run(lua, 3)
before = lua.eval("__motes(PlayerFrame.healthbar)")
lua.execute("__fire('UNIT_HEALTH', 'player')")
run(lua, 0.1)
after = lua.eval("__motes(PlayerFrame.healthbar)")
check(after > before, f"a health change stirs the liquid ({before} then {after} motes)")
r, g, b = lua.eval("__tint(PlayerFrame.manabar)")
check(r > 0.5 and b < 0.3, f"game colour: rage liquid is red ({r:.2f}, {g:.2f}, {b:.2f})")
r, g, b = lua.eval("__tint(PlayerFrame.healthbar)")
check(g > 0.5 and r < 0.4, f"game colour: health liquid is green ({r:.2f}, {g:.2f}, {b:.2f})")
lua.execute("__player.power = 0; __fire('UNIT_DISPLAYPOWER', 'player')")
run(lua, 0.2)
r, g, b = lua.eval("__tint(PlayerFrame.manabar)")
check(r < 0.3 and b > 0.5, f"shifting to mana turns the liquid blue ({r:.2f}, {g:.2f}, {b:.2f})")
bad = lua.eval("""(function()
    local bad = {}
    for _, r in ipairs(__regions) do
        local f = r.file
        -- Icons by file ID are fine (the previews' portraits); game files by path are not.
        if r.kind == "Texture" and type(f) == "string" and f ~= "SOLID" and not f:find("^Interface\\\\AddOns\\\\SmoothAnimatedBars\\\\Media\\\\") then
            bad[#bad + 1] = f
        end
    end
    return table.concat(bad, ", ")
end)()""")
check(not bad, f"no textures loaded from game paths (Forever often fails to load them) {bad or ''}")
media = os.path.join(ADDON, "Media")
missing = lua.eval("""(function()
    local seen = {}
    for _, r in ipairs(__regions) do
        if type(r.file) == "string" and r.file ~= "SOLID" then seen[r.file:match("([^\\\\]+)$")] = true end
    end
    local out = {}
    for name in pairs(seen) do out[#out + 1] = name end
    return table.concat(out, ",")
end)()""")
gone = [m for m in missing.split(",") if m and not os.path.exists(os.path.join(media, m + ".tga"))]
check(not gone, f"every texture the liquid uses is in Media/ {gone}")
lua.execute("SlashCmdList.SMOOTHANIMATEDBARS('debug')")
dbg = [m for m in chat(lua) if "value secret" in m and ("|r player " in m or "|r target " in m)
       and "cast bar" not in m]
cast_dbg = [m for m in chat(lua) if "|r player cast bar (PlayerCastingBarFrame" in m]
check(len(cast_dbg) == 1 and "live yes" in cast_dbg[0] and "mask yes" in cast_dbg[0],
      f"/sab debug reports the cast bar too ({cast_dbg})")
check(len(dbg) == 4 and all("live yes" in m and "mask yes" in m and "error" not in m for m in dbg),
      f"/sab debug reports each bar ({len(dbg)} lines)")
# /sab party: what the party frames show, without touching them. One member in a group, its unit kept secret.
lua.execute("""local f = PartyFrame.MemberFrame1
    f:Show(); f.unit = __secret()
    f.HealthBarContainer.HealthBar:SetMinMaxValues(0, __secret()); f.HealthBarContainer.HealthBar:SetValue(__secret())
    __fire('UNIT_HEALTH', 'party1')
    SlashCmdList.SMOOTHANIMATEDBARS('party in a dungeon')""")
party = chat(lua)
member = [m for m in party if "MemberFrame1: shown true" in m and "unit secret" in m]
health = [m for m in party if "health (PartyFrame.MemberFrame1.HealthBarContainer.HealthBar): " in m]
check(len(member) == 1 and len(health) == 1 and "value secret" in health[0] and "mask yes" in health[0]
      and any("PartyFrame.MemberFrame4.ManaBar" in m and "mask yes" in m for m in party)
      and any("events for party units since /reload: UNIT_HEALTH 1" in m for m in party),
      "/sab party reports each member frame, its bars, masks and secrets, and the party units' events")
check(lua.eval("#SmoothAnimatedBarsDB.partyProbe") == 1 and lua.eval("SmoothAnimatedBarsDB.partyProbe[1].note") == "in a dungeon"
      and lua.eval("#SmoothAnimatedBarsDB.partyProbe[1].lines") > 10, "and saves the report for /reload, with its note")
check("liquid yes" in health[0], "and whether each has the liquid")
lua.execute("SlashCmdList.SMOOTHANIMATEDBARS('party clear'); PartyFrame.MemberFrame1:Hide()")
check(lua.eval("SmoothAnimatedBarsDB.partyProbe") is None, "/sab party clear forgets them")
# /sab raid: the raid-style frames (CompactUnitFrameTemplate), two raid frames on one unit as a main tank's would be,
# their colour and fill alpha secret as Forever's are even out of combat.
lua.execute("""
    for i = 1, 2 do
        local f = CreateFrame("Button", "CompactRaidFrame" .. i, UIParent)
        f.w, f.h, f.unit, f.displayedUnit = 96, 42, "raid1", "raid1"
        f.healthBar = CreateFrame("StatusBar", "CompactRaidFrame" .. i .. "HealthBar", f)
        f.healthBar.w, f.healthBar.h = 94, 32
        f.healthBar:SetMinMaxValues(0, __secret()); f.healthBar:SetValue(__secret())
        f.healthBar:GetStatusBarTexture():SetAlpha(__secret())
        f.powerBar = CreateFrame("StatusBar", "CompactRaidFrame" .. i .. "PowerBar", f)
        f.name = f:CreateFontString(nil, "ARTWORK")
        f:Show()
    end
    __fire('UNIT_HEALTH', 'raid1')
    SlashCmdList.SMOOTHANIMATEDBARS('raid')
    __fire('UNIT_HEALTH', 'raid1'); __fire('UNIT_HEALTH', 'target')
    SlashCmdList.SMOOTHANIMATEDBARS('raid edit mode')""")
raid = chat(lua)
check(any("raid combined 2 2" in m for m in raid) and any("raid1 (CompactRaidFrame1, CompactRaidFrame2)" in m for m in raid)
      and any("CompactRaidFrame1: shown true" in m and "unit raid1" in m for m in raid)
      and any("health (" in m and "value secret" in m and "fill alpha secret" in m for m in raid)
      and any("region " in m and "layer ARTWORK 0" in m for m in raid)
      and any("raidFramesDisplayClassColor" in m for m in raid)
      and any("events for raid and party units since the first /sab raid: UNIT_HEALTH 1" in m for m in raid),
      "/sab raid reports the raid-style frames, their parts' layers, units on two frames, settings and raid units' events")
check(lua.eval("#SmoothAnimatedBarsDB.raidProbe") == 2 and lua.eval("SmoothAnimatedBarsDB.raidProbe[2].note") == "edit mode",
      "and saves the full report for /reload, with its note")
lua.execute("SlashCmdList.SMOOTHANIMATEDBARS('raid test')")
check(lua.eval("""(function()
    local bar = CompactRaidFrame2.healthBar
    for _, f in ipairs(__frames) do
        if f.parent == bar and f.shown and f.useParentLevel then
            for _, r in ipairs(__regions) do
                if r.parent == f and r.layer == "ARTWORK" and r.sub == 3 and r.file == "SOLID" then return true end
            end
        end
    end
end)()"""), "/sab raid test lays a solid block in the liquid's layer at each raid health bar's level")
check(lua.eval("issecretvalue(CompactRaidFrame1.healthBar:GetStatusBarTexture():GetAlpha())"),
      "without touching the game's bar (its fill keeps the game's secret alpha)")
lua.execute("""local f = CreateFrame("Button", "CompactRaidFrame3", UIParent)
    f.healthBar = CreateFrame("StatusBar", nil, f); f:Show()""")
run(lua, 1.1)
check(lua.eval("""(function()
    for _, f in ipairs(__frames) do if f.parent == CompactRaidFrame3.healthBar and f.shown then return true end end
end)()"""), "and on frames the game makes later")
lua.execute("SlashCmdList.SMOOTHANIMATEDBARS('raid test up')")
up = lua.eval("""(function()
    for _, f in ipairs(__frames) do
        if f.parent == CompactRaidFrame1.healthBar and f.shown then
            return not f.useParentLevel and f:GetFrameLevel() == CompactRaidFrame1.healthBar:GetFrameLevel() + 1
        end
    end
end)()""")
lua.execute("SlashCmdList.SMOOTHANIMATEDBARS('raid test off')")
gone = lua.eval("""(function()
    for _, f in ipairs(__frames) do if f.parent == CompactRaidFrame1.healthBar and f.shown then return false end end
    return true
end)()""")
check(up and gone, "raid test up raises the blocks a level, raid test off hides them")
lua.execute("""SlashCmdList.SMOOTHANIMATEDBARS('raid clear')
    for i = 1, 3 do _G["CompactRaidFrame" .. i]:Hide() end""")
check(lua.eval("SmoothAnimatedBarsDB.raidProbe") is None, "/sab raid clear forgets them")
check(not any("Error in" in m for m in chat(lua)), "no errors")

# What the liquid costs: widget calls a frame for the player's and target's four bars in a fight, every change stirring
# them so they never rest (tools/harness/bench.py measures it fully). In this session about 1860 before the calls were
# cut (1.14.1), 860 after.
cost = session("{ setupDone = true, heals = false, manaBuild = false, rageFury = false, prdHealth = false, "
               "prdPower = false, partyHealth = false, partyPower = false }")
cost.execute("__target = { guid = 'Creature-0-1-2-3-299-0001', name = 'Defias Pillager' }; __fire('PLAYER_TARGET_CHANGED')")
run(cost, 1)
cost.execute("""
    __calls = 0
    local R = getmetatable(UIParent)
    for k, fn in pairs(R) do
        if type(fn) == 'function' and k ~= '__index' then
            R[k] = function(...) __calls = __calls + 1; return fn(...) end
        end
    end""")
for _ in range(20):
    cost.execute("__fire('UNIT_HEALTH', 'player'); __fire('UNIT_POWER_UPDATE', 'player', 'RAGE'); "
                 "__fire('UNIT_HEALTH', 'target'); __fire('UNIT_POWER_UPDATE', 'target', 'MANA')")
    run(cost, 0.1)
per_frame = cost.eval("__calls") / 120
check(per_frame < 1100, f"player and target in a fight make few widget calls a frame ({per_frame:.0f}, under 1100)")
# A hidden frame's bars sleep, not asked every frame whether they show, and wake the moment the game shows the frame
# (the OnShow of our hidden bar on it, Bars.Sleep).
cost.execute("TargetFrame:Hide()")
run(cost, 0.1)
asleep = cost.eval("__ns.Bars.stateOf[TargetFrame.healthbar].asleep == true")
cost.execute("TargetFrame:Show()")
woken = cost.eval("__ns.Bars.stateOf[TargetFrame.healthbar].asleep == nil")
run(cost, 0.05)
check(asleep and woken and cost.eval("__ns.Bars.stateOf[TargetFrame.healthbar].sight") == "shown",
      "a hidden frame's bar sleeps, and wakes when the game shows the frame again")
# Animation Frame Rate: a moving liquid updated every frame at Unlimited, every other frame at 60 when the game runs at
# 120 (Liquid:Due), the bar's place still the client's every frame.
def updates(fps_setting):
    cost.execute(f"__settings.animationFps:SetValue({fps_setting})")
    cost.execute("""__updates = 0
        local liquid = __ns.Bars.Liquid(PlayerFrame.healthbar)
        local update = __ns.Liquid.Update
        liquid.Update = function(self, ...) __updates = __updates + 1; return update(self, ...) end""")
    step = cost.globals().__step
    for i in range(120):
        if i % 6 == 0:
            cost.execute("__fire('UNIT_HEALTH', 'player')")
        step(1 / 120)
    cost.execute("__ns.Bars.Liquid(PlayerFrame.healthbar).Update = nil")
    return cost.eval("__updates")
unlimited, capped, low = updates(150), updates(60), updates(30)
check(unlimited == 120 and 55 <= capped <= 62 and 27 <= low <= 32,
      f"Animation Frame Rate: a moving liquid every frame at Unlimited ({unlimited} of 120), about 60 a second at 60 "
      f"({capped}), 30 at 30 ({low})")
cost.execute("__settings.animationFps:SetValue(150)")

print("== settings")
OPTION_KEYS = ["playerHealth", "healthColor", "playerPower", "powerColor", "targetHealth", "targetHealthColor",
               "targetPower", "targetPowerColor", "mobClassColor", "petHealth", "petHealthColor", "petPower",
               "petPowerColor", "focusHealth", "focusHealthColor", "focusPower", "focusPowerColor", "totHealth",
               "totHealthColor", "totPower", "totPowerColor", "partyHealth", "partyHealthColor", "partyPower",
               "partyPowerColor", "raidHealth", "raidHealthColor", "raidPower", "raidPowerColor", "raidMaxSize", "prdHealth",
               "prdHealthColor", "prdPower", "prdPowerColor", "plateHealth", "plateHealthColor", "plateFriendly",
               "plateFriendlyColor", "plateTapped", "targetTapped", "plateThreat", "targetThreat", "threatRole",
               "threatSafeColor", "threatWarnColor", "threatDangerColor", "shieldColor", "healHolyColor",
               "healNatureColor", "healBandageColor", "healFoodColor", "healDrinkColor", "healOthersColor",
               "dotPhysicalColor", "dotHolyColor", "dotFireColor", "dotNatureColor", "dotFrostColor", "dotShadowColor",
               "dotArcaneColor", "dotKillIconAnchor", "dotKillIconX", "dotKillIconY", "plateKillIconAnchor",
               "plateKillIconX", "plateKillIconY", "plateDots", "plateKillIcon", "plateMaxCount", "waves", "swirl", "bubbles", "sparkles", "ambient",
               "lightning", "animationSpeed", "waveIntensity", "animationFps", "dots", "dotKillIcon", "heals", "shield", "weakenedSoul", "manaBuild", "manaCost", "manaCostColor", "manaCostBurst", "rageFury", "externalBars", "externalColors",
               "playerHealthHeight", "playerPowerHeight", "targetHealthHeight", "targetPowerHeight",
               "focusHealthHeight", "focusPowerHeight", "petHealthHeight", "petPowerHeight", "totHealthHeight",
               "totPowerHeight", "partyHealthHeight", "partyPowerHeight",
               "castBar", "targetCastBar", "focusCastBar", "castColor", "castChannelColor", "castInterruptedColor",
               "castCraftColor", "castBarHeight"]
keys = list(lua.eval("__ns.Editor.Keys()").values())
check(sorted(keys) == sorted(OPTION_KEYS), f"the editor has a control for every setting ({sorted(set(keys) ^ set(OPTION_KEYS))})")
check(all(lua.eval(f"__settings.{k} ~= nil") for k in OPTION_KEYS),
      "every setting is still registered with the game's settings, which the editor sets them through")
check(len(lua.eval("__settingsRows()")) == 0, "the settings page lays out no rows: it is a landing page")
check(not lua.eval("__sharedListTainted"), "nothing added to the game's shared settings list (Forever: Social blocked)")
page = "__ns.Options.Page()"
check(lua.eval(page + ".open.text") == "Open Editor" and lua.eval(page + ".setup.text") == "Run Setup"
      and lua.eval(page + ".preview ~= nil") and lua.eval(page + ".preview.player ~= nil"),
      "the page: Open Editor, Run Setup and a preview of the frames, built once in the world")
lua.execute(page + ".open.scripts.OnClick(" + page + ".open)")
check(lua.eval("SmoothAnimatedBarsEditor.shown") and lua.eval("__ns.Editor.State().section") == "player",
      "Open Editor opens the editor, at Player")
ED = "__ns.Editor.State().ui"
lua.execute(f"""function __click(b) b.scripts.OnClick(b) end
    function __page(id) return {ED}.pages[id or __ns.Editor.State().section] end
    function __card(i) return __page().cards[i] end""")
check(lua.eval(ED + ".tabs.frames.picked") and lua.eval(ED + ".hots.player.edges[1].shown")
      and not lua.eval(ED + ".hots.target.edges[1].shown"),
      "it opens on the Frames tab, the player frame outlined in gold on the screen and only it")
check(lua.eval(ED + ".tabs.frames.bg.atlas") == "UI-Character-Info-Title" and not lua.eval(ED + ".tabs.frames.bg.desaturated")
      and lua.eval(ED + ".tabs.effects.bg.desaturated") and lua.eval(ED + ".tabs.effects.bg.alpha") == 0.7,
      "the tabs are the character sheet's title plaque, as Road to Sixty's: the picked one in colour, the others faded grey")
check(lua.eval(ED + ".hots.target.dashes[1].shown") and not lua.eval(ED + ".hots.player.dashes[1].shown")
      and lua.eval("#" + ED + ".hots.raid.dashes") > 50,
      "the others have a dashed outline, as in the mockup, all the way round")
check(all(lua.eval(f"{ED}.examples.{k}.shown") for k in ("frames", "party", "plates", "prd", "raid")),
      "the screen shows every example at once: the frames, the party, nameplates, the display and raid frames")
check(lua.eval(ED + ".examples.frames.speed") == 1 and lua.eval(ED + ".examples.party.speed") < 1
      and lua.eval(ED + ".examples.party.members[1].health.state.spot.calm"),
      "only the example being edited plays at full speed; the others slowly, idling at a lower rate")
check(lua.eval(ED + ".hots.raid.off") and not lua.eval(ED + ".hots.party.off"),
      "frames whose liquid is off (raid frames, to begin with) are dimmed")
labels = lua.eval("""(function()
    local out = {}
    for key, t in pairs(__card(1).colour.tiles) do out[#out + 1] = t.name end
    return table.concat(out, '|')
end)()""").split("|")
check("Game Colour" in labels and "Class Color" in labels and "Item Quality" not in labels and len(labels) == 30
      and not lua.eval("__card(1).colour.follow"),
      f"Player's Health: a tile for the game colour and every theme, and nothing to follow ({len(labels)})")
check(lua.eval("__card(1).drawer.shown and __card(1).colour.shown") and not lua.eval("__card(2).drawer.shown"),
      "Health's card is open on its Colour tab to begin with, Power's closed")
check(lua.eval("__card(1).backdropInfo.edgeFile") == 137057 and lua.eval(ED + ".side.backdropInfo.bgFile") == 137056
      and lua.eval(ED + ".stageEdge.backdropInfo.edgeFile") == 137057 and lua.eval(ED + ".stageEdge.backdropInfo.bgFile") is None
      and lua.eval("__card(1).backdropBorderColor[2]") == 0.82 and lua.eval("__card(2).backdropBorderColor[2]") == 0.6,
      "the screen, the inspector and the cards have Road to Sixty's panes: the tooltip border by file ID, gold while open")
lua.execute("__card(1).colour.tiles.frost.scripts.OnEnter()")
run(lua, 0.2)
r, g, b = lua.eval("__tint(PlayerFrame.healthbar)")
check(b > 0.7 and lua.eval("__ns.Core.db.healthColor") == "game"
      and "Trying Frost" in lua.eval("__card(1).colour.trying.text"),
      f"hovering Frost tries it on your real health bar, without saving it ({r:.2f}, {g:.2f}, {b:.2f})")
lua.execute("__card(1).colour.tiles.frost.scripts.OnLeave()")
run(lua, 0.2)
r, g, b = lua.eval("__tint(PlayerFrame.healthbar)")
check(g > 0.5 and b < 0.5, f"and leaving it puts the green back ({r:.2f}, {g:.2f}, {b:.2f})")
lua.execute("__click(__card(1).colour.tiles.fire)")
check(lua.eval("__ns.Core.db.healthColor") == "fire" and lua.eval("__card(1).colour.tiles.fire.picked")
      and lua.eval("__card(1).summary.text").startswith("Fire"),
      "clicking Fire keeps it: the tile picked, the card's summary says so")
lua.execute("__click(__card(2).header)")
check(lua.eval("__card(2).drawer.shown") and not lua.eval("__card(1).drawer.shown"),
      "opening Power's card closes Health's: one drawer at a time")
lua.execute("__click(__card(2).header)")
check(not lua.eval("__card(2).drawer.shown"), "and clicking it again closes it")
lua.execute("__click(__card(1).check)")
check(lua.eval("__ns.Core.db.playerHealth") is False and not lua.eval("__card(1).check.checked")
      and lua.eval("__card(1).summary.text").startswith("Off") and not lua.eval(ED + ".hots.player.off"),
      "Health's box turns it off, the card says so, the player frame not dimmed while Power is on")
lua.execute("__click(__card(2).check)")
check(lua.eval(ED + ".hots.player.off"), "with both off the player frame is dimmed")
lua.execute("__click(__card(1).check); __click(__card(2).check); __settings.healthColor:SetValue('game')")
check(lua.eval("__ns.Core.db.playerHealth") and not lua.eval(ED + ".hots.player.off")
      and lua.eval("__card(1).summary.text").startswith("Game Colour"),
      "on again; a change made elsewhere shows in the editor too")
sections = list(lua.eval("__ns.Editor.Sections()").values())
for sid in sections:
    lua.execute(f"__ns.Editor.Show('{sid}')")
check(lua.eval("__ns.Editor.State().section") == sections[-1] and not any("Error" in m for m in chat(lua)),
      f"every frame and tab opens: {', '.join(sections)}")
lua.execute(f"__click({ED}.hots.target)")
check(lua.eval("__ns.Editor.State().section") == "target" and lua.eval("__card(1).colour.follow.checked"),
      "clicking the target on the screen edits it; its colour follows yours to begin with")
check(lua.eval("__card(1).colour.tileFrame.alpha") < 1, "the tiles faded while it follows")
lua.execute("__settings.healthColor:SetValue('arcane'); __click(__card(1).colour.follow)")
check(lua.eval("__ns.Core.db.targetHealthColor") == "arcane" and lua.eval("__card(1).colour.tileFrame.alpha") == 1,
      "unticking Follow keeps what it showed (your Arcane), now its own, and the tiles come back")
lua.execute("__click(__card(1).colour.follow); __settings.healthColor:SetValue('game')")
check(lua.eval("__ns.Core.db.targetHealthColor") == "same", "ticking it follows you again")
lua.execute(f"__click({ED}.scenes.damage)")
check(all(lua.eval(f"{ED}.examples.{k}.scene") == "damage" for k in ("frames", "party", "plates", "prd", "raid"))
      and lua.eval(ED + ".scenes.damage.picked"), "Damage plays on every example at once")
check(lua.eval(ED + ".scenes.damage.bg.atlas") == "UI-Character-Info-Title" and not lua.eval(ED + ".scenes.damage.bg.desaturated")
      and lua.eval(ED + ".scenes.fight.bg.desaturated"), "the scene buttons are the tabs' plaque too, the playing one in colour")
lua.execute(f"__click({ED}.scenes.heal)")
run(lua, 1.5)
HEALER = ED + ".examples.frames.healer"
check(lua.eval(HEALER + ".clip.shown") and lua.eval(HEALER + ".liquids[1].pool.shown")
      and lua.eval(HEALER + ".liquids[1].themeKey") == "holy",
      "Healing shows the heal marker: a Renew's Holy liquid ahead of the example's health")
run(lua, 2.5)
check(lua.eval(HEALER + ".liquids[2].pool.shown") and lua.eval(HEALER + ".liquids[2].themeKey") == "bandage",
      "then a bandage's green joins it")
PARTY_HEALER = ED + ".examples.party.members[1].healer"
check(lua.eval(PARTY_HEALER + ".clip.shown") and lua.eval(PARTY_HEALER + ".liquids[1].themeKey") == "holy",
      "and on the party's examples too, a little behind (they play slower while the frames are edited)")
RAID_HEALER = ED + ".examples.raid.members[1].healer"
check(not lua.eval(RAID_HEALER + ".clip.shown"), "but not on the raid's, whose health is off to start with")
lua.execute("__settings.raidHealth:SetValue(true)")
run(lua, 2.5)
check(lua.eval(RAID_HEALER + ".clip.shown"), "and on theirs once Raid Frames Health is on")
check(lua.eval(f"{RAID_HEALER}.clip.points.TOPLEFT.y == 0 and {RAID_HEALER}.clip.points.BOTTOMRIGHT.y == 0")
      and lua.eval(f"{PARTY_HEALER}.clip.points.TOPLEFT.y > 0"),
      "cut at the raid example's bar edges, as its liquid is (the frames touch); the party's has room for its motes")
lua.execute("__settings.raidHealth:SetValue(false)")
lua.execute("__settings.heals:SetValue(false)")
run(lua, 0.3)
check(not lua.eval(HEALER + ".clip.shown"), "and none with the heal marker off")
lua.execute(f"__settings.heals:SetValue(true); __click({ED}.scenes.fight)")
run(lua, 1.5)
check(not lua.eval(HEALER + ".clip.shown"), "nor in the fight")
lua.execute(f"__click({ED}.hots.party)")
check(lua.eval(ED + ".examples.party.speed") == 1 and lua.eval(ED + ".examples.frames.speed") < 1,
      "clicking the party edits it, now the one at full speed")
lua.execute(f"__click({ED}.hots.raid)")
RM = ED + ".examples.raid.members"
check(lua.eval("#" + RM) == 10 and not lua.eval(f"__ns.Bars.IsLive({RM}[1].health)"),
      "Raid: ten example raid frames, the game's own fill while raid frames are off")
RESTING = f"""(function()
    for _, m in ipairs({RM}) do
        for _, bar in ipairs({{ m.health, m.power }}) do
            if bar.shownValue ~= bar.max then return false end
        end
    end
    return true
end)()"""
run(lua, 2.0)
check(lua.eval(RESTING), "and with them off, every example rests full and still rather than playing the scene")
lua.execute("__click(__card(1).check); __click(__card(2).check)")
run(lua, 2.0)
check(not lua.eval(RESTING), "turned on, they play the scene again")
check(lua.eval(f"__ns.Bars.IsLive({RM}[1].health)") and lua.eval(f"__ns.Bars.IsLive({RM}[1].power)")
      and not lua.eval(ED + ".hots.raid.off"), "turned on, they take the liquid, health and power, and light up")
check(lua.eval(f"""(function()
    local clip = {RM}[1].health.state.clip
    local tl, br = clip.points.TOPLEFT, clip.points.BOTTOMRIGHT
    return clip.clipsChildren and tl.y == 0 and br.x == 0 and br.y == 0
end)()"""), "cut to their bars, motes too, as the raid frames touch (seen in game: the liquid spilling over them)")
lua.execute("__cvars.raidFramesDisplayClassColor = '1'; __ns.Bars.ApplyColors()")
run(lua, 0.3)
r, g, b = lua.eval(f"unpack(__ns.Bars.Liquid({RM}[3].health).theme.fillB)")
check(b > 0.6 and r < 0.6, f"in the raid frames' class colours: the mage blue ({r:.2f}, {g:.2f}, {b:.2f})")
lua.execute("__click(__card(1).check); __click(__card(2).check)")
check(all(lua.eval(f"{ED}.examples.{k}.shown") and lua.eval(f"{ED}.hots.{k}.shown") for k in ("focus", "pet", "tot")),
      "the focus, pet and target of target have places of their own on the screen")
lua.execute(f"__click({ED}.hots.focus)")
check(lua.eval("__ns.Editor.State().section") == "focus" and lua.eval(ED + ".examples.focus.speed") == 1
      and lua.eval(ED + ".examples.focus.target.health.state.spot.key") == "focusHealth"
      and lua.eval(ED + ".hots.focus.name.text") == "Focus",
      "clicking the focus edits it, its example following the focus's settings")
check(lua.eval(ED + ".examples.pet.target.health.state.spot.key") == "petHealth"
      and lua.eval(ED + ".examples.tot.target.health.state.spot.key") == "totHealth",
      "and the pet's and target of target's theirs")
check(lua.eval("""(function()
    local c = __ns.Editor.State().ui.pages.focus.cards[1]
    local p = c.colour.points
    return p.TOPLEFT and p.TOPRIGHT and not p.RIGHT and c.drawer.h > 0
end)()"""), "a drawer's panes are anchored by their top corners and the drawer has a height (seen in game: an empty "
            "drawer, its pane's RIGHT anchor pinning its middle)")
lua.execute(f"__click({ED}.hots.prd)")
check(lua.eval(ED + ".examples.prd.health.state.spot.flat")
      and lua.eval(ED + ".examples.prd.health.state.spot.key") == "prdHealth",
      "the Personal Resource Display's example: flat bars on its settings")
lua.execute(f"__click({ED}.tabs.effects); __click(__page().rows.bubbles.check)")
check(lua.eval("__ns.Editor.State().tab") == "effects" and lua.eval("__ns.Core.db.bubbles") is False,
      "the Effects tab: the global effects, a box turns one off")
check(lua.eval("__page().sliders.animationSpeed.value.text") == "100%"
      and lua.eval("__page().sliders.waveIntensity.value.text") == "100%",
      "and Animation Speed and Wave Intensity sliders, at 100%")
# Through the slider itself, as a drag would: a value between steps lands on one.
lua.execute("__page().sliders.animationSpeed.slider:SetValue(148.7)")
check(lua.eval("__ns.Core.db.animationSpeed") == 150
      and lua.eval("__ns.Bars.Liquid(PlayerFrame.healthbar).opts.speed") == 1.5
      and lua.eval("__page().sliders.animationSpeed.value.text") == "150%",
      "dragging a slider sets every bar's speed, in steps of 5%")
lua.execute(f"__click({ED}.defaults)")
check(lua.eval("__ns.Core.db.bubbles") is True and lua.eval("__ns.Core.db.animationSpeed") == 100,
      "Defaults puts the tab back")
lua.execute(f"__click({ED}.tabs.frames)")
check(lua.eval("__ns.Editor.State().section") == "prd", "Frames goes back to the frame last edited")
lua.execute(f"__click({ED}.hots.player); __click(__card(1).header); __click(__card(1).tabs.effects)")
FX = "__card({}).effects"
check(lua.eval(FX.format(1) + ".shown") and lua.eval(FX.format(1) + ".global.checked")
      and not lua.eval(FX.format(1) + ".fx.bubbles:IsEnabled()"),
      "Health's Effects tab: Use the global effects, the six greyed out")
check(not lua.eval(f"{FX.format(1)}.levels[1].slider:IsSliderEnabled()"), "and its sliders too")
lua.execute("__settings.waveIntensity:SetValue(120)")
lua.execute(f"__click({FX.format(1)}.global)")
lua.execute("__settings.waveIntensity:SetValue(100)")
check(not lua.eval(FX.format(1) + ".global.checked") and lua.eval(FX.format(1) + ".fx.bubbles:IsEnabled()")
      and lua.eval("__ns.Core.db.effects.playerHealth.bubbles") is True,
      "unticked, the bar has its own, starting from the global ones")
check(lua.eval(f"#{FX.format(1)}.levels") == 2 and lua.eval(f"{FX.format(1)}.levels[1].slider:IsSliderEnabled()")
      and lua.eval("__ns.Core.db.effects.playerHealth.waveIntensity") == 120
      and lua.eval("__ns.Bars.Liquid(PlayerFrame.healthbar).opts.intensity") == 1.2,
      "its own Animation Speed and Wave Intensity sliders, usable, starting from the global ones (120% kept)")
lua.execute(f"{FX.format(1)}.levels[2].slider:SetValue(150)")
check(lua.eval("__ns.Bars.Liquid(PlayerFrame.healthbar).opts.intensity") == 1.5
      and lua.eval("__ns.Bars.Liquid(PlayerFrame.manabar).opts.intensity") == 1
      and "wave intensity 150%" in lua.eval("__card(1).summary.text"),
      "Wave Intensity 150% on your health bar alone, and its card says so")
lua.execute(f"{FX.format(1)}.levels[2].Set(100)")
lua.execute(f"__click({FX.format(1)}.fx.bubbles)")
check(lua.eval("__ns.Core.db.effects.playerHealth.bubbles") is False
      and lua.eval("__ns.Bars.Liquid(PlayerFrame.healthbar).opts.bubbles") is False
      and lua.eval("__ns.Bars.Liquid(PlayerFrame.manabar).opts.bubbles") is True
      and "no bubbles" in lua.eval("__card(1).summary.text"),
      "Bubbles off on your health bar alone, and its card says so")
check(lua.eval(f"{ED}.examples.frames.player.health.state.opts.bubbles") is False,
      "and on the example's health bar too")
lua.execute("__settings.bubbles:SetValue(false); __settings.lightning:SetValue(false)")
check(lua.eval("__ns.Bars.Liquid(PlayerFrame.healthbar).opts.lightning") is True
      and lua.eval("__ns.Bars.Liquid(PlayerFrame.manabar).opts.bubbles") is False,
      "the global effects no longer reach a bar with its own; they still reach the others")
lua.execute("__settings.bubbles:SetValue(true); __settings.lightning:SetValue(true)")
lua.execute(f"__click({FX.format(1)}.global)")
check(lua.eval("__ns.Core.db.effects.playerHealth") is None
      and lua.eval("__ns.Bars.Liquid(PlayerFrame.healthbar).opts.bubbles") is True,
      "ticking Use the global effects gives the bar back to them")
lua.execute(f"__click({FX.format(1)}.global); __click({ED}.defaults)")
check(lua.eval("__ns.Core.db.effects.playerHealth") is None, "and so does the frame's Defaults")
lua.execute(f"__click({ED}.hots.plates)")
check(not lua.eval("__page().rows.plateDots.shown") and not lua.eval("__page().rows.plateTapped.shown"),
      "Nameplates: Your DoTs on Nameplates and Grey When Tagged by Others hidden while they are off")
lua.execute("__click(__card(1).check)")
check(lua.eval("__ns.Core.db.plateHealth") and lua.eval("__page().rows.plateDots.shown")
      and lua.eval("__page().rows.plateTapped.shown")
      and not lua.eval("__page().rows.plateKillIcon.shown"), "and shown once on, its kill icon once the DoTs are")
lua.execute("__click(__card(1).check); __card(1).colour.tiles.frost.scripts.OnEnter(); __click(" + ED + ".close)")
check(not lua.eval("SmoothAnimatedBarsEditor.shown") and lua.eval("__ns.Core.db.plateHealthColor") == "same",
      "Close closes it, and a colour being tried goes with it")
run(lua, 0.3)
st = ED + ".examples.frames.bars[1].state"
check(lua.eval(st + ".wait") > 0,
      f"its examples, hidden, are looked at a few times a second, not every frame "
      f"({lua.eval(st + '.wait')}, {lua.eval(st + '.sight')}, {lua.eval(st + '.live')})")
lua.execute("__ns.Editor.Open()")
check(lua.eval(st + ".wait") == 0, "opened again, they are looked at on the very next frame")
lua.execute("__ns.Editor.Close()")
check(not any("Error" in m for m in chat(lua)), "no errors")
lua.execute("__settings.playerHealth:SetValue(false)")
run(lua, 0.2)
check(lua.eval("(select(2, __liquid(PlayerFrame.healthbar)))") == 0 and lua.eval("PlayerFrame.healthbar.fill.alpha") == 1
      and lua.eval("PlayerFrame.healthbar.AnimatedLossBar.fill.alpha") == 1
      and lua.eval("(select(2, __liquid(PlayerFrame.manabar)))") > 0,
      "turning one bar off gives it back its own fill and loss animation, and leaves the others")
lua.execute("__settings.playerHealth:SetValue(true)")
run(lua, 0.2)
check(lua.eval("(select(2, __liquid(PlayerFrame.healthbar)))") > 0, "and on again")
lua.execute("__settings.playerHealth:SetValue(false); __step(1 / 144); __settings.playerHealth:SetValue(true); __step(1 / 144)")
check(lua.eval("(select(2, __liquid(PlayerFrame.healthbar)))") > 0 and lua.eval("PlayerFrame.healthbar.fill.alpha") == 0,
      "switched on, it draws on its very first update: new, it counts as quiet, and waiting for the idle rate left an "
      "empty bar, the game's fill already hidden")
lua.execute("__settings.healthColor:SetValue('class')")
run(lua, 0.2)
r, g, b = lua.eval("__tint(PlayerFrame.healthbar)")
check(r > 0.8 and b > 0.5, f"class colour: a paladin's health is pink ({r:.2f}, {g:.2f}, {b:.2f})")
r, g, b = lua.eval("__tint(PlayerFrame.manabar)")
check(r < 0.3 and b > 0.5, "power keeps its own choice")
lua.execute("__settings.waves:SetValue(false); __settings.bubbles:SetValue(false); __settings.lightning:SetValue(false)")
run(lua, 1)
check(lua.eval("""(function()
    local _, _, mover = __ours(PlayerFrame.healthbar)
    for _, r in ipairs(__regions) do
        if r.parent == mover and r.shown and r.layer == "OVERLAY" and r.sub == 3 then return false end
    end
    return true
end)()"""), "effects switched off: no bubbles")
lua.execute("__settings.raidHealth:SetValue(true); __settings.plateHealth:SetValue(true)")
lua.execute("SlashCmdList.SMOOTHANIMATEDBARS('off')")
run(lua, 0.2)
check(all(lua.eval(f"__bars()[{i}].fill.alpha") == 1 for i in range(1, 5))
      and lua.eval("__ns.Core.db.targetPower") is False, "/sab off: all four bars back to the game's, saved")
check(lua.eval("__ns.Core.db.raidHealth") is False and lua.eval("__ns.Core.db.plateHealth") is False,
      "and the raid frames and nameplates too: off is every bar")
lua.execute("SlashCmdList.SMOOTHANIMATEDBARS('on')")
run(lua, 0.2)
check(lua.eval("__ns.Core.db.raidHealth") is False and lua.eval("__ns.Core.db.plateHealth") is False,
      "/sab on leaves the bars that start off (raid frames, nameplates) as they were")
check(all(lua.eval(f"(select(2, __liquid(__bars()[{i}])))") > 0 for i in range(1, 5)), "/sab on: liquid again")
lua.execute("SlashCmdList.SMOOTHANIMATEDBARS('')")
check(lua.eval("SmoothAnimatedBarsEditor.shown") and lua.eval("__ns.Editor.State().section") == "plates"
      and lua.eval("__openedCategory") is None, "/sab opens the editor where it was left, not the game's settings")
lua.execute("SmoothAnimatedBarsEditor:Hide(); __combat = true; SlashCmdList.SMOOTHANIMATEDBARS('')")
check(lua.eval("SmoothAnimatedBarsEditor.shown"), "in combat too: it is a window of ours")
lua.execute("__combat = false; SmoothAnimatedBarsEditor:Hide()")

print("== target colours")
tc = session()
tc.execute("""
    __player.class = 'PALADIN'
    __settings.healthColor:SetValue('class')
    function __aim(t) __target = t; __fire('PLAYER_TARGET_CHANGED') end
""")
run(tc, 0.2)
check(tc.eval("__ns.Core.db.targetHealthColor") == "same" and tc.eval("__ns.Core.db.mobClassColor") == "reaction",
      "the target follows the player's choice by default, and mobs show their reaction")


def mob_shown(lua, section):
    lua.execute(f"__ns.Editor.Open('{section}')")
    return lua.eval(f"__ns.Editor.State().ui.pages.{section}.mob.shown")


check(mob_shown(tc, "target"), "the editor's Class Color on Mobs shows under Target while the target follows Class Color")
tc.execute("__ns.Editor.State().ui.pages.target.mob.chips.own.scripts.OnClick()")
check(tc.eval("__ns.Core.db.mobClassColor") == "own", "and sets what mobs show")
tc.execute("__settings.mobClassColor:SetValue('reaction'); __ns.Editor.Close()")
tc.execute("__aim({ guid = 'Player-1', name = 'Friend', isOtherPlayer = true, class = 'MAGE' })")
run(tc, 0.2)
r, g, b = tc.eval("__tint(TargetFrame.healthbar)")
check(b > 0.8 and r < 0.5, f"Class Color: a targeted mage's health is a mage's blue ({r:.2f}, {g:.2f}, {b:.2f})")
r, g, b = tc.eval("__tint(PlayerFrame.healthbar)")
check(r > 0.8 and b > 0.5, f"and the player's own stays the player's ({r:.2f}, {g:.2f}, {b:.2f})")
tc.execute("__aim({ guid = 'Player-2', name = 'Other', isOtherPlayer = true, class = 'DRUID' })")
run(tc, 0.2)
r, g, b = tc.eval("__tint(TargetFrame.healthbar)")
check(r > 0.8 and b < 0.3, f"a new target recolours the bar ({r:.2f}, {g:.2f}, {b:.2f})")
tc.execute("__aim({ guid = 'Creature-1', name = 'Boar', class = 'MAGE', reaction = 2 })")
run(tc, 0.2)
r, g, b = tc.eval("__tint(TargetFrame.healthbar)")
check(r > 0.7 and g < 0.4, f"a hostile mob by reaction: red ({r:.2f}, {g:.2f}, {b:.2f})")
tc.execute("__aim({ guid = 'Creature-2', name = 'Guard', reaction = 5 })")
run(tc, 0.2)
r, g, b = tc.eval("__tint(TargetFrame.healthbar)")
check(g > 0.7 and r < 0.5, f"a friendly one: green ({r:.2f}, {g:.2f}, {b:.2f})")
tc.execute("__aim({ guid = 'Creature-1', name = 'Boar', class = 'MAGE', reaction = 2 }); __settings.mobClassColor:SetValue('class')")
run(tc, 0.2)
r, g, b = tc.eval("__tint(TargetFrame.healthbar)")
check(b > 0.8 and r < 0.5, f"Mob's Class: the class the game gives it ({r:.2f}, {g:.2f}, {b:.2f})")
tc.execute("__settings.mobClassColor:SetValue('game')")
run(tc, 0.2)
r, g, b = tc.eval("__tint(TargetFrame.healthbar)")
check(g > 0.7 and r < 0.4, f"Game Colour: a mob keeps the game's green ({r:.2f}, {g:.2f}, {b:.2f})")
tc.execute("__aim({ guid = 'Player-1', name = 'Friend', isOtherPlayer = true, class = 'MAGE' })")
run(tc, 0.2)
r, g, b = tc.eval("__tint(TargetFrame.healthbar)")
check(b > 0.8 and r < 0.5, f"while a player still shows their class ({r:.2f}, {g:.2f}, {b:.2f})")
tc.execute("__aim({ guid = 'Creature-1', name = 'Boar', class = 'MAGE', reaction = 2 })")
tc.execute("__settings.mobClassColor:SetValue('own')")
run(tc, 0.2)
r, g, b = tc.eval("__tint(TargetFrame.healthbar)")
check(r > 0.8 and b > 0.5, f"Your Class: the player's own ({r:.2f}, {g:.2f}, {b:.2f})")
tc.execute("__settings.targetHealthColor:SetValue('fire')")
run(tc, 0.2)
r, g, b = tc.eval("__tint(TargetFrame.healthbar)")
pr, pg, pb = tc.eval("__tint(PlayerFrame.healthbar)")
check(r > 0.8 and b < 0.3 and pb > 0.5, f"the target's health has its own choice, without touching the player's ({r:.2f}, {g:.2f}, {b:.2f})")
check(not mob_shown(tc, "target"), "with no Class Color on the target, Class Color on Mobs is hidden")
tc.execute("__ns.Editor.Close()")
tc.execute("__player.power = 0; __fire('UNIT_DISPLAYPOWER', 'target')")
run(tc, 0.2)
mr_, mg_, mb_ = tc.eval("__tint(TargetFrame.manabar)")
check(mb_ > 0.5, "and its power keeps its own")
tc.execute("__settings.targetHealthColor:SetValue('class'); __settings.mobClassColor:SetValue('reaction')")
check(mob_shown(tc, "target"), "and back with it")
tc.execute("__ns.Editor.Close()")
tc.execute("__aim({ guid = 'Player-3', name = 'Hidden', isOtherPlayer = true, class = __secret() })")
run(tc, 0.2)
r, g, b = tc.eval("__tint(TargetFrame.healthbar)")
check(g > 0.7 and r < 0.4 and not any("Error" in m for m in chat(tc)),
      f"a class kept secret: the game's colour, no error ({r:.2f}, {g:.2f}, {b:.2f})")
lua6 = session("{ setupDone = true, effects = { playerHealth = { bubbles = false, gone = true, waves = 'no' }, "
               "targetPower = 'bad', focusHealth = {} } }")
check(lua6.eval("__ns.Core.db.effects.playerHealth.bubbles") is False
      and lua6.eval("__ns.Core.db.effects.playerHealth.gone") is None
      and lua6.eval("__ns.Core.db.effects.playerHealth.waves") is None
      and lua6.eval("__ns.Core.db.effects.targetPower") is None
      and lua6.eval("__ns.Core.db.effects.focusHealth") is None,
      "saved effects for a bar: only known effects, true or false, kept")
lua5 = session("{ setupDone = true, targetHealthColor = 'gone', mobClassColor = 'gone', raidHealthColor = 'gone' }")
check(lua5.eval("__ns.Core.db.targetHealthColor") == "same" and lua5.eval("__ns.Core.db.mobClassColor") == "reaction",
      "unknown saved choices fall back")
check(lua5.eval("__ns.Core.db.raidHealthColor") == "game" and lua5.eval("__ns.Core.db.raidPowerColor") == "game",
      "each to its own default: the raid frames' to the game's raid colours, not to following the party")

print("== pet, focus and target of target")
sf = session()
run(sf, 0.3)
small = {"PetFrameHealthBar": "pet health", "PetFrameManaBar": "pet power", "TargetFrameToT.HealthBar": "target of target health",
         "TargetFrameToT.ManaBar": "target of target power", "FocusFrame.healthbar": "focus health",
         "FocusFrame.manabar": "focus power", "FocusFrameToT.HealthBar": "focus's target health",
         "FocusFrameToT.ManaBar": "focus's target power"}
for path in small:
    sf.execute(f"local b = {path}; b:SetMinMaxValues(0, __secret()); b:SetValue(__secret())")
run(sf, 0.3)
live = [name for path, name in small.items() if sf.eval(f"(select(2, __liquid({path})))") > 0]
check(len(live) == 8, f"liquid in all eight small bars, on their secret values ({live})")
check(all(sf.eval(f"(select(4, __liquid({path})))") > 0 for path in small),
      "each cut by its own mask: the pet's named after its bar, the others on the bar")
check(sf.eval("PetFrameHealthBar.fill.alpha") == 0 and sf.eval("TargetFrameToT.HealthBar.fill.alpha") == 0,
      "the game's fill hidden under it")
check(sf.eval("__ns.Bars.Find('playerHealth') == PlayerFrame.healthbar")
      and sf.eval("__ns.Bars.Find('targetPower') == TargetFrame.manabar"), "the player's and target's bars are still the ones found")


def colour_on(lua, section, i):
    lua.execute(f"__ns.Editor.Open('{section}')")
    return lua.eval(f"__ns.Editor.State().ui.pages.{section}.cards[{i}].swatch.alpha") == 1


check(colour_on(sf, "pet", 1) and colour_on(sf, "pet", 2), "editor: each bar's colour can be picked while the bar is on")
sf.execute("__settings.petHealth:SetValue(false)")
run(sf, 0.2)
check(sf.eval("(select(2, __liquid(PetFrameHealthBar)))") == 0 and sf.eval("PetFrameHealthBar.fill.alpha") == 1
      and sf.eval("(select(2, __liquid(PetFrameManaBar)))") > 0 and sf.eval("(select(2, __liquid(PlayerFrame.healthbar)))") > 0,
      "Pet Health off: the pet's health bar is the game's again, its power and yours stay")
check(not colour_on(sf, "pet", 1) and colour_on(sf, "pet", 2), "and its colour greys out")
sf.execute("__settings.petHealth:SetValue(true); __settings.totPower:SetValue(false)")
run(sf, 0.2)
check(sf.eval("(select(2, __liquid(TargetFrameToT.ManaBar)))") == 0 and sf.eval("(select(2, __liquid(FocusFrameToT.ManaBar)))") == 0
      and sf.eval("(select(2, __liquid(TargetFrameToT.HealthBar)))") > 0 and sf.eval("(select(2, __liquid(FocusFrame.manabar)))") > 0,
      "Target of Target Power off: both targets of target's power, not their health or the focus's")
sf.execute("__settings.totPower:SetValue(true)")
sf.execute("""
    __player.class = 'PALADIN'
    __settings.healthColor:SetValue('class')
    __units.targettarget = { isOtherPlayer = true, class = 'MAGE' }
    __units.focus = { class = 'MAGE', reaction = 2 }
    __fire('UNIT_TARGET', 'target'); __fire('PLAYER_FOCUS_CHANGED')
""")
run(sf, 0.3)
r, g, b = sf.eval("__tint(TargetFrameToT.HealthBar)")
check(b > 0.8 and r < 0.5, f"Same as Target, the target following yours, Class Color: the target's target shows its class ({r:.2f}, {g:.2f}, {b:.2f})")
r, g, b = sf.eval("__tint(FocusFrame.healthbar)")
check(r > 0.7 and g < 0.4, f"a hostile mob as focus, by reaction ({r:.2f}, {g:.2f}, {b:.2f})")
r, g, b = sf.eval("__tint(PetFrameHealthBar)")
check(r > 0.8 and b > 0.5, f"the pet, Same as Yours, takes your class colour ({r:.2f}, {g:.2f}, {b:.2f})")
sf.execute("__units.targettarget = { reaction = 5 }; __fire('UNIT_TARGET', 'target')")
run(sf, 0.3)
r, g, b = sf.eval("__tint(TargetFrameToT.HealthBar)")
check(g > 0.7 and r < 0.5, f"the target changing its target recolours it: a friendly mob ({r:.2f}, {g:.2f}, {b:.2f})")


def focus_grey():
    r, g, b = sf.eval("__tint(FocusFrame.healthbar)")
    return abs(r - g) < 0.1 and abs(g - b) < 0.1, (round(r, 2), round(g, 2), round(b, 2))


# Grey When Tagged by Others on the unit frames (targetTapped, asked for): the game's target frame greys only its name
# strip and portrait, on UNIT_FACTION, so the liquid greys then too.
sf.execute("__units.focus.tapDenied = true; __fire('UNIT_FACTION', 'focus')")
run(sf, 0.2)
grey, seen = focus_grey()
check(grey and sf.eval("__ns.Core.Get('targetTapped')") is True,
      f"on by default: a mob another player tagged turns the focus's health grey over Class Color {seen}")
sf.execute("__settings.targetTapped:SetValue(false)")
run(sf, 0.2)
grey, seen = focus_grey()
check(not grey, f"Grey When Tagged by Others off on the Target page: the colour picked stays {seen}")
sf.execute("__settings.targetTapped:SetValue(true); __units.focus.tapDenied = nil; __fire('UNIT_FACTION', 'focus')")
run(sf, 0.2)
grey, seen = focus_grey()
check(not grey, f"and the mob's own colour comes back once the tag is gone {seen}")
sf.execute("__target = { reaction = 2, tapDenied = true }; __fire('UNIT_FACTION', 'target')")
run(sf, 0.2)
r, g, b = sf.eval("__tint(TargetFrame.healthbar)")
check(abs(r - g) < 0.1 and abs(g - b) < 0.1,
      f"the target's own health greys the same way (its spot names no frame) ({r:.2f}, {g:.2f}, {b:.2f})")
# A target of target has no events of its own: the tag shows on the mob's nameplate's UNIT_FACTION.
sf.execute("__units.targettarget = { reaction = 2, tapDenied = true }; __fire('UNIT_FACTION', 'nameplate1')")
run(sf, 0.2)
r, g, b = sf.eval("__tint(TargetFrameToT.HealthBar)")
check(abs(r - g) < 0.1 and abs(g - b) < 0.1,
      f"a target of target another player tags greys when its nameplate says so ({r:.2f}, {g:.2f}, {b:.2f})")
sf.execute("__units.targettarget = { reaction = 5 }; __fire('UNIT_TARGET', 'target')")
sf.execute("__target = nil; __fire('UNIT_FACTION', 'target')")
sf.execute("__settings.targetHealthColor:SetValue('fire')")
run(sf, 0.2)
r, g, b = sf.eval("__tint(FocusFrame.healthbar)")
pr, pg, pb = sf.eval("__tint(PetFrameHealthBar)")
check(r > 0.6 and r > g + 0.3 and b < 0.3 and pb > 0.5, "the focus follows the target's Fire; the pet keeps yours")
sf.execute("__settings.focusHealthColor:SetValue('frost'); __settings.petHealthColor:SetValue('fire')")
run(sf, 0.2)
r, g, b = sf.eval("__tint(FocusFrame.healthbar)")
tr, tg, tb = sf.eval("__tint(TargetFrameToT.HealthBar)")
pr, pg, pb = sf.eval("__tint(PetFrameHealthBar)")
hr, hg, hb = sf.eval("__tint(PlayerFrame.healthbar)")
# Fire flickers (its red was seen from 0.82 to 1 here, run to run), so it is told apart by its hue.
check(b > 0.8 and tr > 0.6 and tr > tg + 0.3 and tb < 0.3 and pr > 0.6 and pr > pg + 0.3 and pb < 0.3 and hb > 0.5,
      "each frame's own colour: the focus Frost, the target of target still the target's Fire, the pet Fire, you yours")
before = sf.eval("__motes(PetFrameHealthBar)")
sf.execute("__fire('UNIT_HEALTH', 'pet')")
run(sf, 0.05)
check(sf.eval("__motes(PetFrameHealthBar)") > before, "a change to the pet's health stirs its liquid")
check(not any("Error" in m for m in chat(sf)), "no errors")

print("== party frames")
PARTY_HEALTH = "PartyFrame.MemberFrame{}.HealthBarContainer.HealthBar"
PARTY_POWER = "PartyFrame.MemberFrame{}.ManaBar"
pf = session()
# Two members join (Forever: their health and power secret, their class readable, seen with /sab party in game).
pf.execute("""
    __units.party1 = { isOtherPlayer = true, class = 'MAGE', power = 0 }
    __units.party2 = { isOtherPlayer = true, class = 'PRIEST', power = 1 }
    for i = 1, 2 do
        local f = PartyFrame['MemberFrame' .. i]
        for _, b in ipairs({ f.HealthBarContainer.HealthBar, f.ManaBar }) do b:SetMinMaxValues(0, __secret()); b:SetValue(__secret()) end
        f:Show()
    end
    __fire('GROUP_ROSTER_UPDATE')
""")
run(pf, 0.5)
bars = [PARTY_HEALTH.format(1), PARTY_POWER.format(1), PARTY_HEALTH.format(2), PARTY_POWER.format(2)]
check(all(pf.eval(f"(select(2, __liquid({b})))") > 0 and pf.eval(f"{b}.fill.alpha") == 0 for b in bars),
      "liquid in the shown members' health and power bars, on their secret values, the game's fill hidden")
check(pf.eval(f"""(function()
    local _, _, mover = __ours({PARTY_HEALTH.format(1)})
    for _, r in ipairs(__regions) do
        if r.parent == mover and r.masks and r.masks[1] == PartyFrame.MemberFrame1.HealthBarContainer.HealthBarMask then return true end
    end
end)()""") and pf.eval(f"(select(4, __liquid({PARTY_POWER.format(1)})))") > 0,
      "health cut by the mask on its container, power by the one on its bar")
r, g, b = pf.eval(f"__tint({PARTY_HEALTH.format(1)})")
check(g > 0.5 and r < 0.4, f"Same as Yours, Game Colour: health green ({r:.2f}, {g:.2f}, {b:.2f})")
r, g, b = pf.eval(f"__tint({PARTY_POWER.format(2)})")
check(r > 0.5 and b < 0.3, f"and power by each member's own power type: the second member's rage red ({r:.2f}, {g:.2f}, {b:.2f})")
pf.execute("__settings.partyHealthColor:SetValue('class')")
run(pf, 0.2)
r, g, b = pf.eval(f"__tint({PARTY_HEALTH.format(1)})")
pr, pg, pb = pf.eval(f"__tint({PARTY_HEALTH.format(2)})")
check(b > 0.8 and r < 0.5 and pr > 0.6 and abs(pr - pb) < 0.15,
      f"Class Color: each member's class, a mage blue, a priest silver ({r:.2f}, {g:.2f}, {b:.2f} / {pr:.2f}, {pg:.2f}, {pb:.2f})")
before = pf.eval(f"__motes({PARTY_HEALTH.format(1)})")
pf.execute("__fire('UNIT_HEALTH', 'party1')")
run(pf, 0.05)
check(pf.eval(f"__motes({PARTY_HEALTH.format(1)})") > before, "a change to a member's health stirs their liquid")
# The game moves another member onto a bar: in a vehicle, or when the pool hands the frames out again.
pf.execute(f"{PARTY_HEALTH.format(1)}.unit = 'party2'")
run(pf, 0.2)
r, g, b = pf.eval(f"__tint({PARTY_HEALTH.format(1)})")
check(abs(r - b) < 0.15 and r > 0.6, f"the liquid follows the unit the game puts on the bar ({r:.2f}, {g:.2f}, {b:.2f})")
pf.execute(f"{PARTY_HEALTH.format(1)}.unit = 'party1'")
pf.execute("__units.party1.offline = true")
run(pf, 0.7)
check(pf.eval(f"{PARTY_HEALTH.format(1)}.fill.alpha") == 1 and pf.eval(f"(select(2, __liquid({PARTY_HEALTH.format(1)})))") == 0
      and pf.eval(f"(select(2, __liquid({PARTY_HEALTH.format(2)})))") > 0,
      "a member offline: the game's grey bar back for them, the others keep the liquid")
pf.execute("__units.party1.offline = nil")
run(pf, 0.7)
check(pf.eval(f"{PARTY_HEALTH.format(1)}.fill.alpha") == 0 and pf.eval(f"(select(2, __liquid({PARTY_HEALTH.format(1)})))") > 0,
      "and the liquid again once they are back")
pf.execute("__settings.partyPower:SetValue(false)")
run(pf, 0.2)
check(pf.eval(f"(select(2, __liquid({PARTY_POWER.format(1)})))") == 0 and pf.eval(f"{PARTY_POWER.format(1)}.fill.alpha") == 1
      and pf.eval(f"(select(2, __liquid({PARTY_HEALTH.format(1)})))") > 0, "Party Power off: the game's power bars, health stays")
check(colour_on(pf, "party", 1) and not colour_on(pf, "party", 2), "and its colour greys out")
pf.execute("__ns.Editor.Close()")
pf.execute("SlashCmdList.SMOOTHANIMATEDBARS('debug')")
check(any("party1 health" in m and "live yes" in m for m in chat(pf)), "/sab debug lists the party bars by their unit")
check(not any("Error" in m for m in chat(pf)), "no errors")
# The heal marker on the party's health: the player's own heals on each member, kept by the member's GUID.
hp = session()
hp.execute("""
    __units.party1 = { isOtherPlayer = true, class = 'MAGE', power = 0, name = 'Alys', guid = 'Player-1-00000002' }
    __units.party2 = { isOtherPlayer = true, class = 'WARRIOR', power = 1, name = 'Borin', realm = 'Otherrealm',
                       guid = 'Player-2-00000003' }
    for i = 1, 2 do
        local f = PartyFrame['MemberFrame' .. i]
        for _, b in ipairs({ f.HealthBarContainer.HealthBar, f.ManaBar }) do b:SetMinMaxValues(0, __secret()); b:SetValue(__secret()) end
        f:Show()
    end
    __fire('GROUP_ROSTER_UPDATE')
    __spells[139] = { 'Renew', 'Heals the target of 830 damage over 15 sec.' }
    __spells[2061] = { 'Flash Heal', 'Heals a friendly target for 193 to 237.' }
    __spells[746] = { 'First Aid', 'Heals 66 damage over 6 sec.' }
    function __pbar(i) return PartyFrame['MemberFrame' .. i].HealthBarContainer.HealthBar end
    function __pm(i) return select(4, __ns.HealMarker.State())[__pbar(i)] end
    function __for(unit) return (__ns.Heals.For(unit)) end
    function __instant(id, guid, name)
        __fire('UNIT_SPELLCAST_SENT', 'player', name, guid, id)
        __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', guid, id)
    end
""")
run(hp, 1.2)
check(hp.eval("__pm(1) ~= nil and __pm(2) ~= nil") and not hp.eval("__pm(1).clip.shown or __pm(2).clip.shown")
      and hp.eval("__pm(1).spec.mask == PartyFrame.MemberFrame1.HealthBarContainer.HealthBarMask"),
      "a heal marker on each party member's health once it has the liquid, cut by its mask, nothing shown without heals")
hp.execute("__instant(139, 'Cast-1', 'Alys'); __renewAt = __now")
run(hp, 0.3)
check(hp.eval("__for('party1')") == 830 and hp.eval("__for('party2')") == 0 and hp.eval("(__ns.Heals.Player())") == 0,
      "Renew sent at a member by name: on the way to them, not to the player or anyone else")
check(hp.eval("__pm(1).clip.shown and __pm(1).liquids[1].pool.shown") and hp.eval("__pm(1).liquids[1].themeKey") == "holy"
      and not hp.eval("__pm(2).clip.shown") and not hp.eval("__ns.HealMarker.State().clip.shown"),
      "and shows on their bar alone, in the healer's colour (a paladin's Holy)")
check(hp.eval("__pbar(1).MyHealPredictionBar.Fill:GetAlpha()") == 0 and hp.eval("__pbar(2).MyHealPredictionBar.Fill:GetAlpha()") == 1,
      "the game's prediction of your heals hidden on that bar while the marker shows, left on the others")
hp.execute("""__fire('UNIT_SPELLCAST_SENT', 'player', 'Borin-Otherrealm', 'Cast-2', 2061)
    __fire('UNIT_SPELLCAST_START', 'player', 'Cast-2', 2061)""")
run(hp, 0.3)
casting = hp.eval("__for('party2')")
check(casting == 193 and hp.eval("__pm(2).clip.shown"),
      f"a heal being cast on a member from another realm, by Name-Realm: shown on their bar while cast ({casting})")
hp.execute("__fire('UNIT_SPELLCAST_STOP', 'player', 'Cast-2', 2061); __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', 'Cast-2', 2061)")
run(hp, 0.3)
check(hp.eval("__for('party2')") == 0 and hp.eval("__for('party1')") == 830, "and gone once it lands, Renew still on the first")
hp.execute("""__target = { name = 'Borin', guid = 'Player-2-00000003', friendly = true, unit = 'party2' }
    __fire('UNIT_SPELLCAST_SENT', 'player', '', 'Cast-3', 746)
    __fire('UNIT_SPELLCAST_CHANNEL_START', 'player', 'Cast-3', 746)""")
run(hp, 0.3)
check(hp.eval("__for('party2')") == 66 and hp.eval("__pm(2).liquids[1].themeKey") == "bandage",
      "a bandage on a member sent with no name goes to the targeted member, in the bandage's look")
hp.execute("__fire('UNIT_SPELLCAST_CHANNEL_STOP', 'player', 'Cast-3', 746); __target = nil")
hp.execute("__instant(139, 'Cast-4', 'Stranger')")
run(hp, 0.3)
check(hp.eval("__for('party2')") == 0 and hp.eval("(__ns.Heals.Player())") == 0 and hp.eval("__for('party1')") == 830,
      "a heal on someone outside the party is not kept, and does not land on a member or you")
# The party's tokens move round (someone leaves, the game renumbers): the heal stays with its member.
hp.execute("""__units.party1, __units.party2 = __units.party2, __units.party1
    __fire('GROUP_ROSTER_UPDATE')""")
run(hp, 0.3)
check(hp.eval("__for('party2')") == 830 and hp.eval("__for('party1')") == 0
      and hp.eval("__pm(2).clip.shown") and not hp.eval("__pm(1).clip.shown"),
      "the members change places: the Renew follows Alys onto her new bar")
hp.execute("__aurasReadable = true; __units.party2.auras = { Renew = { expirationTime = __now + 4, fromPlayer = true } }")
run(hp, 0.7)
left = hp.eval("__for('party2')")
check(0 < left <= 332, f"out of combat, the member's Renew seen on them: its aura ends sooner, so fewer ticks to come ({left})")
hp.execute("__units.party2.auras = {}")
run(hp, 0.7)
check(hp.eval("__for('party2')") == 0 and any("GONE Renew: its aura is not on party2" in m for m in hp.eval("__ns.Heals.Debug(30)").values()),
      "and dropped once it is gone from them (dispelled), as on you")
hp.execute("""__instant(139, 'Cast-S1', 'Alys')
    __units.party2.auras = { Renew = { expirationTime = __now + 14, fromPlayer = true } }""")
run(hp, 0.7)
hp.execute("__units.party2.auras = {}; __units.party2.farAway = true")
run(hp, 0.7)
check(hp.eval("__for('party2')") > 0, "a member out of sight, whose auras cannot be read: their Renew is kept")
hp.execute("__units.party2.farAway = nil; __units.party2.auras = nil")
run(hp, 0.7)
hp.execute("__fire('UNIT_SPELLCAST_SENT', 'player', __secret(), 'Cast-S2', 2061); __fire('UNIT_SPELLCAST_START', 'player', 'Cast-S2', 2061)")
run(hp, 0.2)
check(hp.eval("(__ns.Heals.Player())") == 0 and hp.eval("__for('party1')") == 0,
      "a heal sent at a name the client keeps secret: kept for nobody, not taken for you")
hp.execute("__fire('UNIT_SPELLCAST_STOP', 'player', 'Cast-S2', 2061); __fire('UNIT_SPELLCAST_FAILED', 'player', 'Cast-S2', 2061)")
hp.execute("__aurasReadable = false; __instant(139, 'Cast-5', 'Borin'); __fire('PLAYER_DEAD')")
run(hp, 0.3)
check(hp.eval("__for('party1')") == 830, "your death does not take the Renew off a member: it keeps ticking")
hp.execute("""__units.party3 = { isOtherPlayer = true, name = 'Testchar', realm = 'Otherrealm', guid = 'Player-2-00000009' }
    __instant(139, 'Cast-6', 'Testchar-Otherrealm')""")
check(hp.eval("__for('party3')") == 830 and hp.eval("(__ns.Heals.Player())") == 0,
      "a member from another realm with your first name: a heal sent at Name-Realm is theirs, not yours")
hp.execute("__instant(139, 'Cast-7', 'Testchar-Mockrealm')")
check(hp.eval("(__ns.Heals.Player())") == 830, "and Name-YourRealm is yours")
before_alys = hp.eval("__for('party2')")
hp.execute("__instant(139, 'Cast-8', 'Alys-Otherrealm')")
check(hp.eval("__for('party2')") == before_alys,
      "a heal on someone outside the group from another realm is not taken for the member of that first name")
# Since client build 71037 GetRealmName gives "": the loose "Name-..." readings take over, after the exact ones.
hp.execute("__player.realm = ''; __fire('PLAYER_DEAD')")
check(hp.eval("(__ns.Heals.Player())") == 0, "(your death takes your own Renew off)")
hp.execute("__instant(139, 'Cast-9', 'Testchar-Otherrealm')")
check(hp.eval("(__ns.Heals.Player())") == 0 and hp.eval("__for('party3')") == 830,
      "no realm: a member from another realm with your first name still gets a heal sent at their Name-Realm")
hp.execute("__instant(139, 'Cast-10', 'Testchar-Mockrealm')")
check(hp.eval("(__ns.Heals.Player())") == 830, "no realm: a heal sent at Name-YourRealm is still yours")
hp.execute("__player.realm = '   '; __fire('PLAYER_DEAD'); __instant(139, 'Cast-11', 'Testchar-Mockrealm')")
check(hp.eval("(__ns.Heals.Player())") == 830, "a realm of only spaces counts as none too")
hp.execute("__player.realm = 'Mockrealm'; __units.party3 = nil")
check(any("party1: health on the way 830 (Renew 830)" in m for m in hp.eval("__ns.Heals.Debug(5)").values())
      and any("Heal marker (party health on party1)" in m for m in hp.eval("__ns.HealMarker.Debug()").values()),
      "/sab heals lists each member's heals and their markers")
# Others' heals over time from ticks (OthersHots): the player's own heals land on members too, and are no other
# player's ticks: a heal over time of theirs ticking, and their own 3 s casts landing, the events in either order.
RUNS = "__ns.HealMarker.OthersHots.runs[UnitGUID('{}')]"
hp.execute("__combat = true; __fire('UNIT_COMBAT', 'party1', 'HEAL', '', __secret(55), 1)")
run(hp, 3)
hp.execute("__fire('UNIT_COMBAT', 'party1', 'HEAL', '', __secret(55), 1)")
run(hp, 0.3)
check(hp.eval("__for('party1')") > 0 and hp.eval(RUNS.format("party1")) is None and not hp.eval("__pm(1).hots.pool.shown"),
      "the player's own Renew ticking on a member is not taken for another player's heal over time")
for order, label in (("cast", "the cast's end first"), ("heal", "the heal first")):
    for n in range(2):
        if order == "cast":
            hp.execute(f"__fire('UNIT_SPELLCAST_START', 'player', 'Cast-G{n}', 2061); "
                       f"__fire('UNIT_SPELLCAST_STOP', 'player', 'Cast-G{n}', 2061); "
                       "__fire('UNIT_COMBAT', 'party2', 'HEAL', '', __secret(220), 1)")
        else:
            hp.execute(f"__fire('UNIT_SPELLCAST_START', 'player', 'Cast-H{n}', 2061); "
                       "__fire('UNIT_COMBAT', 'party2', 'HEAL', '', __secret(220), 1); "
                       f"__fire('UNIT_SPELLCAST_STOP', 'player', 'Cast-H{n}', 2061)")
        run(hp, 3)
    check(hp.eval(RUNS.format("party2")) is None and not hp.eval("__pm(2).hots.pool.shown"),
          f"the player's own heals cast a tick apart, landing on a member ({label}): no other player's heal over time")
hp.execute("__combat = false")
run(hp, 1)
hp.execute("__settings.heals:SetValue(false)")
run(hp, 0.3)
check(not hp.eval("__pm(1).clip.shown") and hp.eval("__pbar(1).MyHealPredictionBar.Fill:GetAlpha()") == 1,
      "Heal Marker off: the party's markers go and the game's prediction comes back")
check(not any("Error" in m for m in chat(hp)), "no errors")
# A member frame only there after login, and the pool handing the frames out in other places by then (it does each time
# the party frame is shown): the new frame gets the liquid when the group changes, and no bar gets two.
late = session(setup="__hidden = PartyFrame.MemberFrame1; PartyFrame.MemberFrame1 = nil")
late.execute("""
    PartyFrame.MemberFrame1, PartyFrame.MemberFrame2 = PartyFrame.MemberFrame2, __hidden
    __units.party2 = { isOtherPlayer = true, class = 'MAGE' }
    local b = PartyFrame.MemberFrame2.HealthBarContainer.HealthBar
    b.unit = 'party2' -- UnitFrame_SetUnit, as the frame takes its new place: on the frame and its bars
    PartyFrame.MemberFrame2.unit = 'party2'
    b:SetMinMaxValues(0, __secret()); b:SetValue(__secret())
    PartyFrame.MemberFrame2:Show()
    __fire('GROUP_ROSTER_UPDATE')
""")
run(late, 0.3)
check(late.eval(f"(select(2, __liquid({PARTY_HEALTH.format(2)})))") > 0 and not any("Could not find" in m for m in chat(late)),
      "a member frame missing at login: nothing reported, built when the group changes, wherever the pool puts it")
check(all(late.eval(f"""(function()
    local n = 0
    local heal = select(4, __ns.HealMarker.State())[{b}] -- the heal marker's own hidden bar is on the health bar too
    for _, f in ipairs(__frames) do
        if f.parent == {b} and f.SetValue and not (heal and f == heal.proxy) then n = n + 1 end
    end
    return n
end)()""") == 1 for b in [PARTY_HEALTH.format(i) for i in range(1, 5)] + [PARTY_POWER.format(i) for i in range(1, 5)]),
      "one liquid on each of the eight bars")
check(not any("Error" in m for m in chat(late)), "no errors")
# The game makes its member frames when the party frame first shows, which can come after the group change, or with no
# group change at all (Edit Mode). They are looked for while some are missing, out of combat.
lf = session(setup="__hidden = PartyFrame.MemberFrame1; PartyFrame.MemberFrame1 = nil")
lf.execute("__fire('GROUP_ROSTER_UPDATE')")
run(lf, 0.3)
lf.execute("""
    __units.party1 = { isOtherPlayer = true, class = 'MAGE' }
    PartyFrame.MemberFrame1 = __hidden
    local b = PartyFrame.MemberFrame1.HealthBarContainer.HealthBar
    b:SetMinMaxValues(0, __secret()); b:SetValue(__secret())
    PartyFrame.MemberFrame1:Show()
""")
run(lf, 1.5)
check(lf.eval(f"(select(2, __liquid({PARTY_HEALTH.format(1)})))") > 0,
      "a member frame the game makes after the group change, with no event after it: found within a second or so")
lc = session(setup="__hidden = PartyFrame.MemberFrame1; PartyFrame.MemberFrame1 = nil")
lc.execute("""
    __combat = true
    __units.party1 = { isOtherPlayer = true, class = 'MAGE' }
    PartyFrame.MemberFrame1 = __hidden
    local b = PartyFrame.MemberFrame1.HealthBarContainer.HealthBar
    b:SetMinMaxValues(0, __secret()); b:SetValue(__secret())
    PartyFrame.MemberFrame1:Show()
    __fire('GROUP_ROSTER_UPDATE')
""")
run(lc, 2)
in_combat = lc.eval(f"__ours({PARTY_HEALTH.format(1)}) == nil")
lc.execute("__combat = false; __fire('PLAYER_REGEN_ENABLED')")
run(lc, 1.5)
check(in_combat and lc.eval(f"(select(2, __liquid({PARTY_HEALTH.format(1)})))") > 0,
      "one made in combat: left alone until combat ends, then built")
check(not any("Error" in m for m in chat(lf) + chat(lc)), "no errors")
# A member whose class the client does not know yet as they join: their colour comes once it does.
pf.execute("""__settings.partyHealthColor:SetValue('class')
    __units.party3 = { isOtherPlayer = true }
    local f = PartyFrame.MemberFrame3
    local b = f.HealthBarContainer.HealthBar
    b:SetMinMaxValues(0, __secret()); b:SetValue(__secret()); f:Show()
    __fire('GROUP_ROSTER_UPDATE')""")
run(pf, 0.7)
before = pf.eval(f"__tint({PARTY_HEALTH.format(3)})")
pf.execute("__units.party3.class = 'MAGE'")
run(pf, 0.7)
r, g, b = pf.eval(f"__tint({PARTY_HEALTH.format(3)})")
check(b > 0.8 and r < 0.5 and before[1] != r,
      f"a member's class learned after they joined: their colour follows within a moment ({r:.2f}, {g:.2f}, {b:.2f})")
# Out of a group the game hides its member frames, but Edit Mode's preview may have left the player on a bar: the
# player's own changes do not stir it.
pf.execute(f"{PARTY_HEALTH.format(3)}.unit = 'player'")
run(pf, 1)  # shown, so the liquid takes the player on, as in Edit Mode's preview
pf.execute("PartyFrame.MemberFrame3:Hide()")
run(pf, 2)
pf.execute("for _ = 1, 20 do __fire('UNIT_HEALTH', 'player') end")
check(pf.eval(f"__ns.Bars.Liquid({PARTY_HEALTH.format(3)}).energy") < 0.05,
      "a hidden party bar left with the player on it (Edit Mode's preview) is not stirred by the player's changes")
pf.execute(f"{PARTY_HEALTH.format(3)}.unit = 'party3'")
# A member in a vehicle: the game puts the vehicle on their health bar but asks whether the member is online.
pf.execute(f"PartyFrame.MemberFrame2.unit = 'party2'; {PARTY_HEALTH.format(2)}.unit = 'partypet2'")
run(pf, 1)
check(pf.eval(f"(select(2, __liquid({PARTY_HEALTH.format(2)})))") > 0 and pf.eval(f"{PARTY_HEALTH.format(2)}.fill.alpha") == 0,
      "a member in a vehicle (the vehicle on their bar) keeps the liquid: it is the member who is online")
pf.execute(f"{PARTY_HEALTH.format(2)}.unit = 'party2'")
pf.execute("__units.party1.offline = true")
run(pf, 0.7)
check(pf.eval(f"__ns.Bars.IsLive({PARTY_HEALTH.format(1)})") is False, "an offline member's bar does not count as live")
pf.execute("__settings.partyHealth:SetValue(false)")
run(pf, 0.2)
pf.execute("__settings.partyHealth:SetValue(true)")
run(pf, 0.3)
check(pf.eval(f"{PARTY_HEALTH.format(1)}.fill.alpha") == 1 and pf.eval(f"(select(2, __liquid({PARTY_HEALTH.format(1)})))") == 0,
      "Party Health off and on while a member is offline: their bar stays the game's grey one, not an empty bar")
pf.execute("__units.party1.offline = nil")

print("== raid frames")
# Raid-style frames (CompactUnitFrameTemplate) as /sab raid saw them in Edit Mode: a 96x42 health bar at its button's
# level, no mask, its value and colour secret. Two members of a raid, one whose class the client keeps secret.
rf = session()
rf.execute("""
    __cvars.raidFramesDisplayClassColor = '1'
    __cvars.raidFramesHealthBarColor = 'FF2B9305'
    __units.raid1 = { isOtherPlayer = true, class = 'MAGE', power = 0 }
    __units.raid2 = { isOtherPlayer = true, class = __secret(), power = 1 }
    -- The power bar 8 px under the health (shown for everyone here), on a frame of its own at level 5.
    function __raidFrame(name, unit)
        local f = CreateFrame("Button", name, UIParent)
        f.w, f.h, f.unit, f.displayedUnit = 98, 44, unit, unit
        f.healthBar = CreateFrame("StatusBar", name .. "HealthBar", f)
        f.healthBar.w, f.healthBar.h = 96, 34
        f.healthBar:SetMinMaxValues(0, __secret()); f.healthBar:SetValue(__secret())
        f.healthBar:SetStatusBarColor(__secret(), __secret(), __secret())
        f.powerBar = CreateFrame("StatusBar", name .. "PowerBar", f)
        f.powerBar.w, f.powerBar.h = 96, 8
        f.powerBar:SetFrameLevel(5)
        f.powerBar:SetMinMaxValues(0, __secret()); f.powerBar:SetValue(__secret())
        f:Show()
        return f
    end
    __raidFrame("CompactRaidFrame1", "raid1")
    __raidFrame("CompactRaidFrame2", "raid2")
""")
run(rf, 0.3)
check(rf.eval("(select(2, __liquid(CompactRaidFrame1.healthBar)))") == 0
      and rf.eval("CompactRaidFrame1.healthBar.fill.alpha") == 1, "off to start with: the raid frames keep the game's bars")
rf.execute("__settings.raidHealth:SetValue(true)")
run(rf, 0.3)
RAID = ["CompactRaidFrame1.healthBar", "CompactRaidFrame2.healthBar"]
check(all(rf.eval(f"(select(2, __liquid({b})))") > 0 and rf.eval(f"{b}.fill.alpha") == 0 for b in RAID),
      "Raid Frames Health on: liquid in each raid frame's health bar on its secret value, the game's fill hidden")
check(rf.eval("""(function()
    local _, clip, mover = __ours(CompactRaidFrame1.healthBar)
    local n = 0
    for _, r in ipairs(__regions) do
        if r.parent == mover and r.kind == "Texture" then
            if r.layer ~= "BORDER" or r.sub > 4 then return false end
            n = n + 1
        end
    end
    return n > 0 and clip.useParentLevel and mover.useParentLevel
end)()"""), "drawn in BORDER at the bar's level, under the game's heal prediction (BORDER 5) and everything over it")
check(rf.eval("""(function()
    local _, clip, mover = __ours(CompactRaidFrame1.healthBar)
    local tl, br = clip.points.TOPLEFT, clip.points.BOTTOMRIGHT
    if not (tl.x == 0 and tl.y == 0 and br.x == 0 and br.y == 0) or clip.clipsChildren then return false end
    local mask
    for _, r in ipairs(__regions) do
        if r.parent == mover and r.kind == "Texture" then
            if not (r.masks and r.masks[1]) then return false end
            mask = mask or r.masks[1]
            if r.masks[1] ~= mask then return false end
        end
    end
    return mask ~= nil and mask.file:find("Square$") and mask.points.TOPLEFT.rel == CompactRaidFrame1.healthBar
end)()"""), "cut to the bar by a square mask, motes and all (the frames touch), not by a clip frame: in game the "
      "frame's background drew over a liquid in one")
r, g, b = rf.eval("__tint(CompactRaidFrame1.healthBar)")
check(b > 0.8 and r < 0.5, f"Game Colour with the game's class colours on: a mage blue ({r:.2f}, {g:.2f}, {b:.2f})")
TINTED = """(function(bar)
    local _, _, mover = __ours(bar)
    for _, r in ipairs(__regions) do
        if r.parent == mover and r.blend == "MOD" then return r.shown and issecretvalue(r.vc[1]) end
    end
    return false
end)"""
check(rf.eval(f"{TINTED}(CompactRaidFrame2.healthBar)") and not rf.eval(f"{TINTED}(CompactRaidFrame1.healthBar)"),
      "a class kept secret: the bar's secret colour tints the liquid, which the readable class does not need")
rf.execute("__cvars.raidFramesDisplayClassColor = '0'")
run(rf, 0.6)
r, g, b = rf.eval("__tint(CompactRaidFrame1.healthBar)")
check(g > r and g > b and not rf.eval(f"{TINTED}(CompactRaidFrame2.healthBar)"),
      f"class colours off in the game: the colour set in its Raid Frames options, green ({r:.2f}, {g:.2f}, {b:.2f})")
rf.execute("__settings.raidHealthColor:SetValue('class')")
run(rf, 0.1)
r, g, b = rf.eval("__tint(CompactRaidFrame1.healthBar)")
check(b > 0.8 and r < 0.5, f"Class Color: the member's class ({r:.2f}, {g:.2f}, {b:.2f})")
rf.execute("__settings.raidHealthColor:SetValue('game')")
# Motes there are in BORDER 3 (OVERLAY 4 moved down), not where __motes looks.
RAID_MOTES = """(function(bar)
    local _, _, mover = __ours(bar)
    local n = 0
    for _, r in ipairs(__regions) do
        if r.parent == mover and r.shown and r.layer == "BORDER" and r.sub == 3 then n = n + 1 end
    end
    return n
end)"""
before = rf.eval(f"{RAID_MOTES}(CompactRaidFrame1.healthBar)")
rf.execute("CompactRaidFrame1.displayedUnit = 'raid2'; CompactRaidFrame1.unit = 'raid2'")
run(rf, 0.1)
rf.execute("__fire('UNIT_HEALTH', 'raid2')")
run(rf, 0.05)
check(rf.eval(f"{RAID_MOTES}(CompactRaidFrame1.healthBar)") > before,
      "a frame handed to another member follows them: their health change stirs it")
rf.execute("CompactRaidFrame1.displayedUnit = 'raid1'; CompactRaidFrame1.unit = 'raid1'; __units.raid1.offline = true")
run(rf, 0.7)
check(rf.eval("CompactRaidFrame1.healthBar.fill.alpha") == 1 and rf.eval("(select(2, __liquid(CompactRaidFrame1.healthBar)))") == 0
      and rf.eval("(select(2, __liquid(CompactRaidFrame2.healthBar)))") > 0,
      "a member offline: the game's grey bar back for them, the others keep the liquid")
rf.execute("__units.raid1.offline = nil")
run(rf, 0.7)
check(rf.eval("(select(2, __liquid(CompactRaidFrame1.healthBar)))") > 0, "and the liquid again once they are back")
rf.execute("__units.raid3 = { isOtherPlayer = true, class = 'WARRIOR' }; __raidFrame('CompactRaidGroup1Member1', 'raid3')")
run(rf, 1.2)
check(rf.eval("(select(2, __liquid(CompactRaidGroup1Member1.healthBar)))") > 0,
      "a frame the game makes later (someone joining, groups kept apart) gets the liquid within a second")
rf.execute("CompactRaidFrame2:Hide()")
run(rf, 0.1)
check(rf.eval("(select(2, __liquid(CompactRaidFrame1.healthBar)))") > 0, "a hidden frame leaves the others alone")
rf.execute("CompactRaidFrame2:Show()")
check(colour_on(rf, "raid", 1), "its colour can be picked while it is on")
rf.execute("__ns.Editor.Close()")
POWER = ["CompactRaidFrame1.powerBar", "CompactRaidFrame2.powerBar"]
check(all(rf.eval(f"(select(2, __liquid({b})))") == 0 and rf.eval(f"{b}.fill.alpha") == 1 for b in POWER)
      and not colour_on(rf, "raid", 2), "power is a setting of its own, off to start with")
rf.execute("__ns.Editor.Close()")
rf.execute("__settings.raidPower:SetValue(true)")
run(rf, 0.3)
check(all(rf.eval(f"(select(2, __liquid({b})))") > 0 and rf.eval(f"{b}.fill.alpha") == 0 for b in POWER),
      "Raid Frames Power on: liquid in each member's power bar, the game's fill hidden")
check(rf.eval("""(function()
    local _, clip, mover = __ours(CompactRaidFrame1.powerBar)
    for _, r in ipairs(__regions) do
        if r.parent == mover and r.kind == "Texture" then
            if r.layer ~= "BORDER" or r.sub > 4 or not (r.masks and r.masks[1]) then return false end
        end
    end
    return clip.useParentLevel and not clip.clipsChildren and clip:GetFrameLevel() == 5
end)()"""), "drawn as the health's: BORDER, cut by a mask, at the power bar's own level")
r, g, b = rf.eval("__tint(CompactRaidFrame1.powerBar)")
pr, pg, pb = rf.eval("__tint(CompactRaidFrame2.powerBar)")
check(b > 0.6 and r < 0.4 and pr > 0.6 and pb < 0.3,
      f"Same as Party: each member's power type, mana blue and rage red, the class kept secret or not "
      f"({r:.2f}, {g:.2f}, {b:.2f} / {pr:.2f}, {pg:.2f}, {pb:.2f})")
rf.execute("CompactRaidFrame1.powerBar:Hide()")  # healers only: the game hides the others' power bars
run(rf, 0.2)
check(rf.eval("(select(2, __liquid(CompactRaidFrame1.healthBar)))") > 0 and not any("Error" in m for m in chat(rf)),
      "a power bar the game hides (healers only) leaves the health alone")
rf.execute("CompactRaidFrame1.powerBar:Show()")
# How often a raid liquid updates: the player's idle rate for a party's worth, slower for a raid's dozens.
rf.execute("""(function()
    local l = __ns.Bars.Liquid(CompactRaidFrame1.healthBar)
    local update = l.Update
    l.Update = function(self, ...) __updates = __updates + 1; return update(self, ...) end
end)()""")
COUNT_UPDATES = "__updates = 0"
rf.execute(COUNT_UPDATES)
run(rf, 1)
few = rf.eval("__updates")
rf.execute("""for i = 1, 12 do
        __units['raid' .. (10 + i)] = { isOtherPlayer = true, class = 'PRIEST', power = 0 }
        __raidFrame('CompactRaidGroup' .. (2 + math.floor((i - 1) / 5)) .. 'Member' .. ((i - 1) % 5 + 1), 'raid' .. (10 + i))
    end""")
run(rf, 1.2)
rf.execute(COUNT_UPDATES)
run(rf, 1)
many = rf.eval("__updates")
check(27 <= few <= 31 and 13 <= many <= 16,
      f"a raid liquid updates 30 times a second with a party's worth showing, 15 with a raid's ({few}, {many})")
rf.execute("""for i = 1, 12 do
        _G['CompactRaidGroup' .. (2 + math.floor((i - 1) / 5)) .. 'Member' .. ((i - 1) % 5 + 1)]:Hide()
    end""")
rf.execute("SlashCmdList.SMOOTHANIMATEDBARS('raid')")
check(any("CompactRaidFrame1HealthBar): liquid yes" in m for m in chat(rf)), "/sab raid says which bars have the liquid")
rf.execute("__settings.raidHealth:SetValue(false)")
run(rf, 0.2)
check(all(rf.eval(f"(select(2, __liquid({b})))") == 0 and rf.eval(f"{b}.fill.alpha") == 1
          for b in RAID + ["CompactRaidGroup1Member1.healthBar"]), "off again: every raid frame has the game's bar back")
check(rf.eval("(select(2, __liquid(CompactRaidFrame2.powerBar)))") > 0
      and rf.eval("(select(2, __liquid(CompactRaidGroup1Member1.powerBar)))") > 0,
      "and power keeps its liquid with health off, on frames made later too")
# Largest Group (raidMaxSize): in a group with more players the raid frames are the game's, looked at each second.
rf.execute("__settings.raidHealth:SetValue(true); __groupSize = 25")
run(rf, 1.2)
LIQUID = "(select(2, __liquid({})))"
def raid_on(bars): return all(rf.eval(LIQUID.format(b)) > 0 and rf.eval(f"{b}.fill.alpha") == 0 for b in bars)
def raid_off(bars): return all(rf.eval(LIQUID.format(b)) == 0 and rf.eval(f"{b}.fill.alpha") == 1 for b in bars)
check(raid_on(RAID + POWER), "Largest Group at Any size to start with: a raid of 25 keeps the liquid")
rf.execute("__settings.raidMaxSize:SetValue(15)")
run(rf, 0.2)
check(raid_off(RAID + POWER), "set to 15 in a raid of 25: the game's health and power bars back at once")
rf.execute("__units.raid4 = { isOtherPlayer = true, class = 'PRIEST' }; __raidFrame('CompactRaidGroup8Member1', 'raid4')")
run(rf, 1.2)
check(rf.eval("__ns.Bars.Liquid(CompactRaidGroup8Member1.healthBar)") is None,
      "and no liquid built on a frame the game makes meanwhile")
rf.execute("__groupSize = 15")
run(rf, 1.2)
check(raid_on(RAID + POWER + ["CompactRaidGroup8Member1.healthBar"]),
      "down to 15: the liquid again within a second, on the new frame too")
rf.execute("""__combat = true; __groupSize = 16
    __apply, __applied = __ns.Bars.Apply, 0
    __ns.Bars.Apply = function(...) __applied = __applied + 1; return __apply(...) end""")
run(rf, 1.2)
rf.execute("__ns.Bars.Apply = __apply")
check(raid_off(RAID + POWER) and rf.eval("__applied") == 0,
      "a sixteenth joins in combat: the game's bars, and nothing is built in the fight (Bars.Apply)")
rf.execute("__groupSize = 15")
run(rf, 1.2)
still = raid_off(RAID + POWER)
rf.execute("__combat = false")
run(rf, 1.2)
check(still and raid_on(RAID + POWER), "one leaves in combat: the liquid comes back once it is over")
rf.execute("__groupSize = __secret()")
run(rf, 1.2)
check(raid_on(RAID + POWER) and not any("Error" in m for m in chat(rf)), "a size kept secret is not too big, and no error")
# The raid frames the only liquids there are: the driver keeps looking while they are off.
rf.execute("""for _, k in ipairs({ 'player', 'target', 'pet', 'focus', 'tot', 'party', 'prd' }) do
        __settings[k .. 'Health']:SetValue(false); __settings[k .. 'Power']:SetValue(false)
    end
    for _, k in ipairs({ 'castBar', 'targetCastBar', 'focusCastBar' }) do __settings[k]:SetValue(false) end
    __groupSize = 40""")
run(rf, 1.2)
alone = raid_off(RAID + POWER)
rf.execute("__groupSize = 10")
run(rf, 1.2)
check(alone and raid_on(RAID + POWER), "with every other bar off too: off in a raid of 40, and back in one of 10")
rf.execute("__groupSize = 40; __ns.Editor.Open('raid')")
run(rf, 1.2)
RP = "__ns.Editor.State().ui.pages.raid.sliders.raidMaxSize"
check(rf.eval(RP + ".value.text") == "15 players"
      and rf.eval("__ns.Editor.State().ui.examples.raid.members[1].health.state.live"),
      "the Raid page's slider says 15 players, and its example keeps the liquid in a raid of 40")
rf.execute(RP + ".slider:SetValue(40)")
run(rf, 0.2)
check(rf.eval(RP + ".value.text") == "Any size" and raid_on(RAID + POWER), "slid to the end: Any size, the liquid back")
rf.execute("__ns.Editor.Close()")
# The heal marker on raid-style frames: a raid-style party, the player's own frame first, then two members.
rh = session()
rh.execute("""
    __units.party1 = { isOtherPlayer = true, class = 'MAGE', power = 0, name = 'Alys', guid = 'Player-1-00000002' }
    __units.party2 = { isOtherPlayer = true, class = 'WARRIOR', power = 1, name = 'Borin', guid = 'Player-1-00000003' }
    function __raidFrame(name, unit)
        local f = CreateFrame("Button", name, UIParent)
        f.w, f.h, f.unit, f.displayedUnit = 98, 44, unit, unit
        f.healthBar = CreateFrame("StatusBar", name .. "HealthBar", f)
        f.healthBar.w, f.healthBar.h = 96, 42
        f.healthBar:SetMinMaxValues(0, __secret()); f.healthBar:SetValue(__secret())
        -- The game's prediction of your heals: a texture on the button (CompactUnitFrame.xml, BORDER 5).
        f.myHealPrediction = f:CreateTexture(nil, "BORDER", nil, 5)
        f:Show()
        return f
    end
    __raidFrame("CompactPartyFrameMember1", "player")
    __raidFrame("CompactPartyFrameMember2", "party1")
    __raidFrame("CompactPartyFrameMember3", "party2")
    __spells[139] = { 'Renew', 'Heals the target of 830 damage over 15 sec.' }
    __spells[746] = { 'First Aid', 'Heals 66 damage over 6 sec.' }
    function __rbar(i) return _G['CompactPartyFrameMember' .. i].healthBar end
    function __rm(i) return select(4, __ns.HealMarker.State())[__rbar(i)] end
    function __instant(id, guid, name)
        __fire('UNIT_SPELLCAST_SENT', 'player', name, guid, id)
        __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', guid, id)
    end
""")
rh.execute("__settings.raidHealth:SetValue(true)")
run(rh, 1.3)
check(all(rh.eval(f"__rm({i}) ~= nil and __rm({i}).raid == true") for i in (1, 2, 3))
      and not rh.eval("__rm(1).clip.shown or __rm(2).clip.shown"),
      "with raid health on, a heal marker on each raid-style frame's health, nothing shown without heals")
rh.execute("""__lookups = 0
    local keyOf = __ns.Heals.KeyOf
    __ns.Heals.KeyOf = function(...) __lookups = __lookups + 1; return keyOf(...) end""")
run(rh, 0.6)
check(rh.eval("__lookups") == 0, "with no heal going anywhere, the markers look nothing up (a raid's dozens wait idle)")
# /sab raid reports our liquid's state on each bar and the player's own frame in chat (a player's own raid frame showed
# black until a /reload; cause not found).
rh.execute("SlashCmdList.SMOOTHANIMATEDBARS('raid')")
said = chat(rh)
own_at = next((i for i, m in enumerate(said) if "your own frame:" in m), None)
check(own_at is not None and any("live yes" in m and "ours:" in m and "unit player" in m and "textures shown" in m
                                  for m in said[own_at:])
      and any("Heal marker (" in m and "on player" in m for m in said[own_at:])
      and any("your own frames: 1" in m for m in said)
      and not any("report failed" in m or "Error" in m for m in said),
      "/sab raid shows your own frame with our liquid's state and its heal marker's")
rh.execute("__instant(139, 'Cast-1', 'Alys')")
run(rh, 0.4)
check(rh.eval("(__ns.Heals.For('party1'))") == 830 and rh.eval("__rm(2).clip.shown and __rm(2).liquids[1].pool.shown")
      and not rh.eval("__rm(3).clip.shown") and not rh.eval("__rm(1).clip.shown"),
      "a Renew on a member shows on their raid-style frame alone")
check(rh.eval("CompactPartyFrameMember2.myHealPrediction:GetAlpha()") == 0
      and rh.eval("CompactPartyFrameMember3.myHealPrediction:GetAlpha()") == 1,
      "the button's own prediction of your heals hidden on that frame while it shows")
check(rh.eval("""(function()
    local m = __rm(2)
    if #m.liquids ~= 1 or m.liquids[1].seam ~= nil then return false end
    if m.clip.clipsChildren or m.liquids[1].pool.clipsChildren then return false end
    local d, n = m.liquids[1], 0
    local motes = {}
    for _, mote in ipairs(d.liquid.motes) do motes[mote.tex] = true end
    for _, t in ipairs(d.liquid.textures) do
        local square = t.masks and t.masks[1] and t.masks[1].file:find("Square$")
        if not square then return false end
        if d.liquid.drawLayers[t][1] == "OVERLAY" then -- bubbles and motes
            if t.layer ~= "BORDER" or t.sub > 3 then return false end
            if motes[t] and t.masks[2] then return false end -- motes may fly back over the health
        else
            if t.layer ~= "BACKGROUND" or t.sub < 1 or t.masks[2] ~= d.poolMask then return false end
            n = n + 1
        end
    end
    return n > 0 and d.poolMask.points.TOPLEFT.rel == d.from
end)()"""), "laid out for raid frames: one heal liquid in BACKGROUND, over the button's background and under the "
      "health liquid, its motes in BORDER under the game's prediction; cut by square masks to the bar and to past the "
      "health's edge, no clip frame and no seam")
rh.execute("""__fire('UNIT_SPELLCAST_SENT', 'player', '', 'Cast-2', 746)
    __fire('UNIT_SPELLCAST_CHANNEL_START', 'player', 'Cast-2', 746)""")  # a bandage on yourself, no target
run(rh, 0.4)
check(rh.eval("__rm(1).clip.shown") and rh.eval("__rm(1).liquids[1].themeKey") == "bandage"
      and rh.eval("__ns.HealMarker.State().clip.shown"),
      "your own raid-style frame shows your heals, as your player frame does")
rh.execute("__instant(139, 'Cast-3', 'Borin')")
run(rh, 0.4)
check(rh.eval("__rm(3).liquids[1].themeKey") == "holy", "a heal on the other member on theirs")
# In a raid: raid units, the player's own among them, and the raid frames handed from member to member.
rh.execute("""
    __units.raid1 = { isOtherPlayer = true, class = 'PRIEST', name = 'Cael', guid = 'Player-1-00000004' }
    __units.raid2 = { isMe = true }
    __units.raid3 = { isOtherPlayer = true, class = 'MAGE', name = 'Alys', guid = 'Player-1-00000002' }
    __raidFrame("CompactRaidFrame1", "raid1")
    __raidFrame("CompactRaidFrame2", "raid2")
    function __rr(i) return select(4, __ns.HealMarker.State())[_G['CompactRaidFrame' .. i].healthBar] end
""")
run(rh, 1.3)
rh.execute("__instant(139, 'Cast-4', 'Cael')")
run(rh, 0.4)
check(rh.eval("__rr(1) ~= nil and __rr(1).clip.shown") and rh.eval("(__ns.Heals.For('raid1'))") == 830
      and rh.eval("(__ns.Heals.For('raid3'))") == rh.eval("(__ns.Heals.For('party1'))") > 0,
      "a Renew on a raid member by name shows on their raid frame; one on a member in your party is theirs by raid unit too")
check(rh.eval("__rr(2).clip.shown") and rh.eval("(__ns.Heals.For('raid2'))") == rh.eval("(__ns.Heals.Player())"),
      "your own raid unit is you: your heals on your raid frame")
rh.execute("__units.raid4 = { guid = 'Player-1-00000001' }")  # UnitIsUnit no help (secret in game): the GUID is yours
check(rh.eval("(__ns.Heals.KeyOf('raid4'))") == "player", "and known by its GUID where UnitIsUnit gives no answer")
mine = rh.eval("(__ns.Heals.Player())")
rh.execute("__instant(139, 'Cast-9', 'Testchar-Otherrealm')")
check(rh.eval("(__ns.Heals.Player())") == mine,
      "in a raid, a heal on someone outside it with your first name, from another realm, is not taken for yours")
rh.execute("CompactRaidFrame1.displayedUnit = 'raid3'; CompactRaidFrame1.unit = 'raid3'")
run(rh, 0.3)
check(rh.eval("__rr(1).clip.shown") and rh.eval("__rr(1).owner") == "Player-1-00000002",
      "a raid frame handed to another member shows theirs")
rh.execute("EditModeManagerFrame = { IsEditModeActive = function() return true end }")
run(rh, 0.3)
check(not rh.eval("__rr(1).clip.shown or __rr(2).clip.shown"),
      "none in Edit Mode, whose preview puts you on every frame")
rh.execute("EditModeManagerFrame = nil; __settings.raidHealth:SetValue(false)")
run(rh, 0.3)
check(not rh.eval("__rr(1).clip.shown") and rh.eval("CompactRaidFrame1.myHealPrediction:GetAlpha()") == 1,
      "Raid Frames Health off: no marker, the game's prediction back")
check(not any("Error" in m for m in chat(rh)), "no errors")
# A raid-style frame handed to another member while no heal is out: the first heal on them still splashes.
rq = session()
rq.execute("""
    __units.party1 = { isOtherPlayer = true, class = 'MAGE', name = 'Alys', guid = 'Player-1-00000002' }
    __units.party2 = { isOtherPlayer = true, class = 'PRIEST', name = 'Cael', guid = 'Player-1-00000004' }
    local f = CreateFrame("Button", "CompactPartyFrameMember2", UIParent)
    f.w, f.h, f.unit, f.displayedUnit = 98, 44, 'party1', 'party1'
    f.healthBar = CreateFrame("StatusBar", "CompactPartyFrameMember2HealthBar", f)
    f.healthBar.w, f.healthBar.h = 96, 42
    f.healthBar:SetMinMaxValues(0, __secret()); f.healthBar:SetValue(__secret())
    f.myHealPrediction = f:CreateTexture(nil, "BORDER", nil, 5)
    f:Show()
    __spells[139] = { 'Renew', 'Heals the target of 830 damage over 15 sec.' }
""")
rq.execute("__settings.raidHealth:SetValue(true)")
run(rq, 1.3)
rq.execute("""CompactPartyFrameMember2.displayedUnit = 'party2'; CompactPartyFrameMember2.unit = 'party2'""")
run(rq, 0.5)
rq.execute("""local m = select(4, __ns.HealMarker.State())[CompactPartyFrameMember2.healthBar]
    __splashes = 0
    local liquid = m.liquids[1].liquid
    local splash = liquid.Splash
    liquid.Splash = function(...) __splashes = __splashes + 1; return splash(...) end
    __fire('UNIT_SPELLCAST_SENT', 'player', 'Cael', 'Cast-Q1', 139)
    __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', 'Cast-Q1', 139)""")
run(rq, 0.3)
check(rq.eval("(__ns.Heals.For('party2'))") == 830 and rq.eval("__splashes") > 0,
      "a frame handed to another member while no heal was out: the first heal on them still splashes")
rf.execute("__settings.raidPower:SetValue(false)")
run(rf, 0.2)
check(all(rf.eval(f"(select(2, __liquid({b})))") == 0 and rf.eval(f"{b}.fill.alpha") == 1 for b in POWER),
      "Power off: the game's power bars back")
check(not any("Error" in m for m in chat(rf)), "no errors")

print("== a raid frame with no size of its own")
# Seen in game: the player's own frame black until a /reload. The likely way: built on while alone (its bars 0 x 0), its
# size then not readable.
for said, size in (("secret", "__secret()"), ("nothing", "0")):
    rs = session("{ setupDone = true, raidHealth = true, raidPower = true }", """
        local f = CreateFrame("Button", "CompactPartyFrameMember1", UIParent)
        f.w, f.h, f.unit, f.displayedUnit = 98, 44, 'player', 'player'
        for _, key in ipairs({ "healthBar", "powerBar" }) do
            local b = CreateFrame("StatusBar", "CompactPartyFrameMember1" .. key, f)
            b.w, b.h = 0, key == "healthBar" and 0 or 16
            b:SetMinMaxValues(0, __secret()); b:SetValue(__secret())
            f[key] = b
        end
        f.powerBarUsedHeight = 0
        f:Hide()""")
    run(rs, 1.3)
    rs.execute(f"""__combat = true
        CompactPartyFrameMember1.powerBarUsedHeight = 8
        for _, key in ipairs({{ "healthBar", "powerBar" }}) do
            CompactPartyFrameMember1[key].w, CompactPartyFrameMember1[key].h = {size}, {size}
        end
        CompactPartyFrameMember1:Show()""")
    run(rs, 1.0)
    H, P = "CompactPartyFrameMember1.healthBar", "CompactPartyFrameMember1.powerBar"
    check(rs.eval(f"(select(2, __liquid({H})))") > 0 and rs.eval(f"(select(2, __liquid({P})))") > 0
          and rs.eval(f"__ns.Bars.stateOf[{H}].width") == 96 and rs.eval(f"__ns.Bars.stateOf[{H}].height") == 34
          and rs.eval(f"__ns.Bars.stateOf[{P}].width") == 96 and rs.eval(f"__ns.Bars.stateOf[{P}].height") == 8,
          f"its size {said} once shown: drawn at its button's, less the power bar")
    rs.execute(f"CompactPartyFrameMember1.w, CompactPartyFrameMember1.h = __secret(), __secret();"
               f" CompactPartyFrameMember1.powerBarUsedHeight = 0")
    run(rs, 0.5)
    check(rs.eval(f"__ns.Bars.stateOf[{H}].width") == 96 and rs.eval(f"__ns.Bars.stateOf[{H}].height") == 34,
          "its button's kept too: the size last known")
    check(not any("rror" in m for m in chat(rs)), "no errors")
for said, first, want in (("a wide frame that had a size", "142, 70", (142, 70)),
                          ("a frame that never had one", "__secret(), __secret()", (96, 42))):
    rs = session("{ setupDone = true, raidHealth = true }", f"""
        local f = CreateFrame("Button", "CompactPartyFrameMember1", UIParent)
        f.w, f.h, f.unit, f.displayedUnit, f.powerBarUsedHeight = 144, 72, 'player', 'player', 0
        if {"true" if "never" in said else "false"} then f.w, f.h = __secret(), __secret() end
        local b = CreateFrame("StatusBar", nil, f)
        b.w, b.h = {first}
        b:SetMinMaxValues(0, __secret()); b:SetValue(__secret())
        f.healthBar = b""")
    run(rs, 1.3)
    rs.execute("""local f = CompactPartyFrameMember1
        f.w, f.h, f.healthBar.w, f.healthBar.h = __secret(), __secret(), __secret(), __secret()""")
    run(rs, 0.5)
    H = "CompactPartyFrameMember1.healthBar"
    check((rs.eval(f"__ns.Bars.stateOf[{H}].width"), rs.eval(f"__ns.Bars.stateOf[{H}].height")) == want
          and rs.eval(f"(select(2, __liquid({H})))") > 0, f"{said}, both its sizes then secret: drawn at {want[0]} x {want[1]}")
    check(not any("rror" in m for m in chat(rs)), "no errors")
ns = session("{ setupDone = true }")
ns.execute("PlayerFrame.healthbar.w, PlayerFrame.healthbar.h = 0, 0")
run(ns, 0.5)
check(ns.eval("PlayerFrame.healthbar.fill.alpha") == 1, "any other bar with no size at all shows the game's own fill, not nothing")
ns.execute("PlayerFrame.healthbar.w, PlayerFrame.healthbar.h = 124, 20")
run(ns, 0.5)
check(ns.eval("PlayerFrame.healthbar.fill.alpha") == 0 and ns.eval("(select(2, __liquid(PlayerFrame.healthbar)))") > 0,
      "and the liquid once it has one")

print("== a bar whose size is kept secret")
ss = session("{ setupDone = true, dots = true }")
ss.execute("__target = { guid = 'Creature-0-1-2-3-299-0001', name = 'Mottled Boar' }; __fire('PLAYER_TARGET_CHANGED')")
run(ss, 0.5)
ss.execute("""
    for _, b in ipairs({ TargetFrame.healthbar, PlayerFrame.healthbar }) do b.w, b.h = __secret(), __secret() end
""")
run(ss, 1)
check(not any("Error" in m for m in chat(ss)), "the client keeping the bars' size secret (seen in game): no error")
check(ss.eval("(select(2, __liquid(TargetFrame.healthbar)))") > 0 and ss.eval("(select(2, __liquid(PlayerFrame.healthbar)))") > 0,
      "the liquid carries on at the size it last knew")
ss.execute("TargetFrame.healthbar.w, TargetFrame.healthbar.h = 140, 20")
run(ss, 0.5)
check(ss.eval("__ns.Bars.Liquid(TargetFrame.healthbar).width") == 150, "and follows the size again once it can read it")

print("== unit frame menus")
um = session()
check(um.eval("__menuCallbacks['MENU_UNIT_SELF'] ~= nil and __menuCallbacks['MENU_UNIT_TARGET'] ~= nil "
              "and __menuCallbacks['MENU_UNIT_PET'] ~= nil and __menuCallbacks['MENU_UNIT_FOCUS'] ~= nil"),
      "added to the player, target, pet and focus frames' menus through Menu.ModifyMenu")
items = um.eval("__openUnitMenu('SELF', { ownerFrame = PlayerFrame, unit = 'player', fromPlayerFrame = true })")
kinds = [(items[i].kind, items[i].text) for i in range(1, len(items) + 1)]
check(kinds == [("divider", None), ("title", "Smooth Animated Bars"), ("button", "Open Editor")],
      f"right-clicking your frame: a divider, the addon's name and Open Editor ({kinds})")
items[3].onClick()
check(um.eval("SmoothAnimatedBarsEditor.shown") and um.eval("__ns.Editor.State().section") == "player",
      "which opens the editor at Player")
um.execute("SmoothAnimatedBarsEditor:Hide(); __combat = true")
items[3].onClick()
check(um.eval("SmoothAnimatedBarsEditor.shown"), "in combat too")
um.execute("__combat = false; SmoothAnimatedBarsEditor:Hide()")
for which, frame in (("TARGET", "TargetFrame"), ("ENEMY_PLAYER", "TargetFrame"), ("PET", "PetFrame"), ("FOCUS", "FocusFrame")):
    got = um.eval(f"#__openUnitMenu('{which}', {{ ownerFrame = {frame}, unit = 'target' }})")
    check(got == 3, f"{which} menu from {frame}: added")
um.execute("__identitySecret.target = true")
check(um.eval("#__openUnitMenu('TARGET', { ownerFrame = TargetFrame, unit = 'target', name = 'Target Marker Icon' })") == 0
      and um.eval("#__openUnitMenu('ENEMY_PLAYER', { ownerFrame = TargetFrame, unit = 'target' })") == 0,
      "the target's menu in an instance (its name secret): left alone, so the game can lay it out")
um.execute("__identitySecret.target = nil; __gamepadUI = true")
check(um.eval("#__openUnitMenu('TARGET', { ownerFrame = TargetFrame, unit = 'target' })") == 0
      and um.eval("#__openUnitMenu('SELF', { ownerFrame = PlayerFrame, unit = 'player' })") == 0,
      "with the controller interface on: left alone, so the gamepad bar's protected call is not blocked")
um.execute("__gamepadUI = false")
check(um.eval("#__openUnitMenu('TARGET', { ownerFrame = TargetFrame, unit = 'target' })") == 3,
      "and added again once it is off")
check(um.eval("#__openUnitMenu('PLAYER', { name = 'Somebody' })") == 0
      and um.eval("#__openUnitMenu('PARTY', { ownerFrame = UIParent, unit = 'party1' })") == 0,
      "a player's menu from a chat name or a party frame: left alone")
check(um.eval("#__openUnitMenu('PARTY', { ownerFrame = PartyFrame.MemberFrame2, unit = 'party2' })") == 3,
      "PARTY menu from a party member's frame (pooled, without a name): added")
for which, frame, section in (("PET", "PetFrame", "pet"), ("FOCUS", "FocusFrame", "focus"), ("SELF", "PlayerFrame", "player"),
                              ("PARTY", "PartyFrame.MemberFrame1", "party"), ("TARGET", "TargetFrame", "target")):
    um.execute(f"local items = __openUnitMenu('{which}', {{ ownerFrame = {frame} }}); items[3].onClick(items[3])")
    got = um.eval("__ns.Editor.State().section")
    check(got == section, f"from the {frame} menu the editor opens at {section} ({got})")
check(not any("Error" in m for m in chat(um)), "no errors")

print("== threat colours")
# Asked for by a tank: health in a colour of their own for how a mob's threat stands with them.
th = session()
th.execute("""__target = { reaction = 2, threat = 3 }; __inGroup = true
    __settings.targetHealthColor:SetValue('frost')
    __fire('PLAYER_TARGET_CHANGED')""")
run(th, 0.3)


def threat_kind(lua, bar):
    """What the front of the liquid on bar shows: one of the three default threat colours, frost, or other."""
    r, g, b = lua.eval(f"__tint({bar})")
    seen = (round(r, 2), round(g, 2), round(b, 2))
    if b > 0.8 and g > 0.6:
        return "frost", seen
    if g > r + 0.2 and g > b + 0.2:
        return "safe", seen
    if r > g + 0.2 and g > b + 0.15:
        return "warn", seen
    if r > g + 0.3 and abs(g - b) < 0.1:
        return "danger", seen
    return "other", seen


def threat_events(lua):
    return lua.eval("""(function()
        for _, f in ipairs(__frames) do if f.events.UNIT_THREAT_LIST_UPDATE then return true end end
        return false
    end)()""")


TB = "TargetFrame.healthbar"
kind, seen = threat_kind(th, TB)
check(kind == "frost" and th.eval("__ns.Core.Get('targetThreat')") is False and not threat_events(th),
      f"off by default: the target keeps the colour picked, and no threat events are listened to {seen}")
th.execute("__settings.targetThreat:SetValue(true)")
run(th, 0.2)
kind, seen = threat_kind(th, TB)
check(kind == "danger" and threat_events(th), f"Threat Colours on Your Target: a mob on you (3) is Danger to a damage "
      f"dealer, over the colour picked, and the threat events are listened to {seen}")
for status, want in ((0, "safe"), (1, "warn"), (2, "danger")):
    th.execute(f"__target.threat = {status}; __fire('UNIT_THREAT_LIST_UPDATE', 'target')")
    run(th, 0.1)
    kind, seen = threat_kind(th, TB)
    check(kind == want, f"not a tank, threat {status}: {want} at once on the mob's event {seen}")
th.execute("__tankAura = true; __fire('UPDATE_SHAPESHIFT_FORM')")
run(th, 0.1)
for status, want in ((3, "safe"), (2, "warn"), (1, "danger"), (0, "danger")):
    th.execute(f"__target.threat = {status}; __fire('UNIT_THREAT_SITUATION_UPDATE', 'player')")
    run(th, 0.1)
    kind, seen = threat_kind(th, TB)
    check(kind == want, f"Auto in a tank's stance or form takes the tank's view, threat {status}: {want} {seen}")
th.execute("__target.threat = nil; __target.fighting = true; __target.onMember = true; "
           "__fire('UNIT_THREAT_LIST_UPDATE', 'target')")
run(th, 0.1)
kind, seen = threat_kind(th, TB)
check(kind == "danger", f"a tank: a mob attacking the group without the tank on its threat list at all is Danger {seen}")
th.execute("__target.controlled = true; __fire('UNIT_THREAT_LIST_UPDATE', 'target')")
run(th, 0.1)
kind, seen = threat_kind(th, TB)
check(kind == "frost", f"but never an enemy player or pet on the group: there is no tank to lose it {seen}")
th.execute("__target.controlled = nil; __target.onMember = nil; __fire('UNIT_THREAT_LIST_UPDATE', 'target')")
run(th, 0.1)
kind, seen = threat_kind(th, TB)
check(kind == "frost", f"one not fighting the group, off the player's threat list: the colour picked {seen}")
th.execute("__target.threat = 3; __settings.threatRole:SetValue('dps')")
run(th, 0.1)
kind, seen = threat_kind(th, TB)
check(kind == "danger", f"DPS & Healer picked: a damage dealer's view in a tank's form too {seen}")
th.execute("__settings.threatRole:SetValue('auto'); __tankAura = false; __role = 'TANK'; __fire('PLAYER_ROLES_ASSIGNED')")
run(th, 0.1)
kind, seen = threat_kind(th, TB)
check(kind == "safe", f"Auto with the tank role in the group: a tank {seen}")
th.execute("__inGroup = false; __fire('UNIT_THREAT_LIST_UPDATE', 'target')")
run(th, 0.1)
kind, seen = threat_kind(th, TB)
check(kind == "frost", f"alone, as on the game's frames: no threat colours {seen}")
th.execute("__inGroup = true; __threatSecret = true; __fire('UNIT_THREAT_LIST_UPDATE', 'target')")
run(th, 0.1)
kind, seen = threat_kind(th, TB)
check(kind == "frost" and not any("Error in" in m for m in chat(th)),
      f"a secret threat answer: the colour picked, without an error {seen}")
th.execute("__threatSecret = false; __target.tapDenied = true; __fire('UNIT_FACTION', 'target')")
run(th, 0.1)
r, g, b = th.eval(f"__tint({TB})")
check(abs(r - g) < 0.1 and abs(g - b) < 0.1, f"a mob another player tagged stays grey ({r:.2f}, {g:.2f}, {b:.2f})")
th.execute("__target.tapDenied = nil; __fire('UNIT_FACTION', 'target'); __settings.threatSafeColor:SetValue('2040FF')")
run(th, 0.1)
r, g, b = th.eval(f"__tint({TB})")
check(b > 0.8 and r < 0.5 and g < 0.6, f"a colour of the player's own: Safe in blue ({r:.2f}, {g:.2f}, {b:.2f})")
th.execute("""__units.focus = { reaction = 2, threat = 0 }; __units.targettarget = { reaction = 2, threat = 0 }
    __fire('PLAYER_FOCUS_CHANGED'); __fire('UNIT_TARGET', 'target')""")
run(th, 0.1)
check(threat_kind(th, "FocusFrame.healthbar")[0] == "danger" and threat_kind(th, "TargetFrameToT.HealthBar")[0] == "danger",
      "the focus and the target of target too")
th.execute("__target.threat = 2; __fire('UNIT_THREAT_SITUATION_UPDATE', 'player')")
run(th, 0.1)
check(threat_kind(th, "PlayerFrame.healthbar")[0] != "warn" and threat_kind(th, "TargetFrame.manabar")[0] != "warn"
      and threat_kind(th, TB)[0] == "warn", "never the player's own bars or a mob's power")

# Nameplates.
th.execute("""__settings.plateHealth:SetValue(true); __settings.plateHealthColor:SetValue('frost')
    __showPlate('nameplate1', { reaction = 2 }); __units.nameplate1.threat = 3""")
run(th, 0.7)
PB = "__plates['nameplate1'].UnitFrame.HealthBarsContainer.healthBar"
check(threat_kind(th, PB)[0] == "frost", "Threat Colours on Nameplates is apart from the target's: off, the plate keeps frost")
th.execute("__settings.plateThreat:SetValue(true)")
run(th, 0.7)
r, g, b = th.eval(f"__tint({PB})")
check(b > r + 0.3 and b > g + 0.3 and b < 0.75, f"on: a tank's safe mob in the Safe blue, as deep as the plate's own colours "
      f"({r:.2f}, {g:.2f}, {b:.2f})")
th.execute("__units.nameplate1.threat = 1; __fire('UNIT_THREAT_LIST_UPDATE', 'nameplate1')")
run(th, 0.05)
r, g, b = th.eval(f"__tint({PB})")
check(r > g + 0.2 and abs(g - b) < 0.1, f"lost: Danger on the mob's next update, not half a second on "
      f"({r:.2f}, {g:.2f}, {b:.2f})")
th.execute("__settings.plateThreat:SetValue(false); __settings.targetThreat:SetValue(false)")
run(th, 0.7)
check(threat_kind(th, PB)[0] == "frost" and threat_kind(th, TB)[0] == "frost" and not threat_events(th),
      "both off: the colours picked come back, and the threat events are no longer listened to")
check(not any("Error in" in m for m in chat(th)), "no errors")

print("== threat colours in the editor")
te = session()
te.execute("function __click(b) b.scripts.OnClick(b) end; __ns.Editor.Open('combat')")
CP = "__ns.Editor.State().ui.pages.combat"
check(te.eval(f"{CP}.sub") == "markers" and not te.eval(f"{CP}.rows.plateThreat.shown")
      and te.eval(f"{CP}.subBar.chips.markers.picked") is True and not te.eval("__ns.Bars.threat.demo"),
      "Combat opens at its Markers sub-tab, threat out of sight")
te.execute(f"__click({CP}.subBar.chips.threat)")
check(te.eval(f"{CP}.sub") == "threat" and te.eval(f"{CP}.subBar.chips.threat.picked") is True
      and not te.eval(f"{CP}.rows.manaBuild.shown") and not te.eval(f"{CP}.markers[1].shown"),
      "the Threat sub-tab shows only threat")
check(te.eval(f"{CP}.rows.plateThreat.shown") and te.eval(f"{CP}.rows.targetThreat.shown")
      and not te.eval(f"{CP}.choices.threatRole.shown") and not te.eval(f"{CP}.colors.threatSafeColor.shown"),
      "both switches, the role and colours hidden while both are off")
te.execute(f"__click({CP}.rows.plateThreat.check)")
check(te.eval("__ns.Core.Get('plateThreat')") is True and te.eval(f"{CP}.choices.threatRole.shown")
      and all(te.eval(f"{CP}.colors.{k}.shown") for k in ("threatSafeColor", "threatWarnColor", "threatDangerColor")),
      "one on: the role and the three colours show")
check(te.eval(f"{CP}.choices.threatRole.chips.auto.picked") is True, "Auto picked by default")
te.execute(f"__click({CP}.choices.threatRole.chips.tank)")
check(te.eval("__ns.Core.Get('threatRole')") == "tank" and te.eval(f"{CP}.choices.threatRole.chips.tank.picked") is True,
      "a chip picks the role")
te.execute(f"__click({CP}.colors.threatDangerColor.swatch)")
check(te.eval("ColorPickerFrame.shown") and te.eval("ColorPickerFrame.raised") == 1
      and te.eval("ColorPickerFrame.strata") is None,
      "a swatch opens the game's colour picker, raised over the editor, its strata left as the game's")
te.execute("__pickColor(0.5, 0, 1)")
check(te.eval("__ns.Core.Get('threatDangerColor')") == "8000FF", "the colour is set as it is dragged")
r, g, b, _ = te.eval(f"unpack({CP}.colors.threatDangerColor.swatch.fill.color)")
check(abs(r - 0.5) < 0.01 and g == 0 and b == 1, "and the swatch shows it")
te.execute("__cancelColor()")
check(te.eval("__ns.Core.Get('threatDangerColor')") == "F21A1A", "Cancel puts back the colour it opened with")
te.execute(f"__click({CP}.colors.threatDangerColor.swatch); __pickColor(0, 0, 1); __clickOutsidePicker()")
check(te.eval("__ns.Core.Get('threatDangerColor')") == "F21A1A" and not te.eval("ColorPickerFrame.shown"),
      "so does a click outside it, as in the client")
te.execute("__settings.plateHealth:SetValue(true); __settings.targetThreat:SetValue(true)")
run(te, 0.3)
EP = "__ns.Editor.State().ui.examples.plates.plates"
ET = "__ns.Editor.State().ui.examples.frames.target.health"
kinds = [threat_kind(te, f"{EP}[{i}]")[0] for i in (1, 2, 3)]
check(kinds == ["safe", "warn", "danger"] and threat_kind(te, ET)[0] == "safe",
      f"on the Threat sub-tab the example nameplates show the three colours, the example target Safe ({kinds})")
te.execute(f"__click({CP}.subBar.chips.mana)")
check(not te.eval("__ns.Bars.threat.demo") and te.eval(f"{CP}.rows.manaBuild.shown") and te.eval(f"{CP}.rows.rageFury.shown"),
      "the Mana & Rage sub-tab: its switches, and the threat demo ends")
te.execute("__ns.Editor.Show('threat')")
check(te.eval(f"{CP}.sub") == "threat" and te.eval("__ns.Bars.threat.demo"), "the editor can open at the Threat sub-tab")
te.execute("""__settings.plateHealthColor:SetValue('frost'); __settings.targetHealthColor:SetValue('void')
    __ns.Editor.Open('target')""")
run(te, 0.1)
kinds = [threat_kind(te, f"{EP}[{i}]")[0] for i in (1, 2, 3)]
check(kinds == ["frost"] * 3 and threat_kind(te, ET)[0] == "other",
      f"elsewhere the examples show the colours picked ({kinds})")
te.execute("__ns.Editor.State().ui.pages.target.cards[1].colour.tiles.frost.scripts.OnEnter()")
run(te, 0.1)
check(threat_kind(te, ET)[0] == "frost", "a tile tried on the target's health still reaches its example with threat on")
te.execute("__ns.Editor.State().ui.pages.target.cards[1].colour.tiles.frost.scripts.OnLeave(); SmoothAnimatedBarsEditor:Hide()")
check(te.eval("__ns.Bars.threat.demo") is False, "closing the editor ends the demo")
check(not any("Error in" in m for m in chat(te)), "no errors")

bad = session("{ setupDone = true, global = { threatRole = 'healer', threatSafeColor = 'green', threatWarnColor = 7 } }")
check(bad.eval("__ns.Core.Get('threatRole')") == "auto" and bad.eval("__ns.Core.Get('threatSafeColor')") == "33D946"
      and bad.eval("__ns.Core.Get('threatWarnColor')") == "FF9A1A",
      "a saved role or colour this version does not know goes back to the default")

print("== your own themes")
# Asked for: themes of the player's own, saved and usable on every bar. Account-wide, as the profiles' colour settings
# name them.
SAVED_THEMES = """{ setupDone = true,
    customThemes = { next = 3, list = {
        { key = 'user:2', name = '  Tank|cffff0000 Blue ', base = 'fire',
          colors = { fillA = '000044', fillB = '2040FF', glow = '80C0FF', swirlA = '4080FF' } },
        { key = 'nonsense', name = 'Dropped', base = 'fire', colors = {} },
        { key = 'user:1', name = 'Mended', base = 'class', colors = { fillA = 'zz', fillB = '00FF00', glow = '00FF00',
          swirlA = '00FF00' } },
    } },
    global = { healthColor = 'user:2', targetHealthColor = 'user:9', partyHealthColor = 'user:2' },
    profiles = { ['Alt - Mockrealm'] = { healthColor = 'user:2', powerColor = 'user:1' } },
    ownSettings = { ['Alt - Mockrealm'] = true },
}"""
ct = session(SAVED_THEMES)
ct.execute("function __click(b) b.scripts.OnClick(b) end")
run(ct, 0.5)
check(ct.eval("__ns.Core.Get('healthColor')") == "user:2" and ct.eval("__ns.Core.Get('partyHealthColor')") == "user:2",
      "a theme of the player's picked is still picked after login: the themes are known before the settings are cleaned")
check(ct.eval("__ns.Core.Get('targetHealthColor')") == "same", "a picked theme that is gone goes back to the default")
names = [t["name"] for t in ct.eval("__ns.Core.Themes()").values()]
check(names == ["Tankcffff0000 Blue", "Mended"],
      f"saved themes checked: one without a proper key dropped, names without escape codes and trimmed ({names})")
mended = ct.eval("__ns.Core.Theme('user:1')")
check(mended.base == "luxthos" and len(mended.colors.fillA) == 6,
      "a base that works its own colours out (Class Color) or a broken colour is mended")
r, g, b = ct.eval("__tint(PlayerFrame.healthbar)")
# By hue: Fire's look flickers the whole liquid's brightness (a review found this failing at a dim moment).
check(b > 2 * g and b > 4 * r, f"the player's health in it: blue ({r:.2f}, {g:.2f}, {b:.2f})")
TH = "__ns.Themes.list['user:2']"
check(ct.eval(f"{TH}.swirl.texture") == "Flames" and ct.eval(f"{TH}.physics.stiffness") == 150,
      "it moves like its base, Fire: its swirl and physics")
amb = [ct.eval(f"{TH}.ambient[{i}].to[3]") for i in (1, 2)]
hot = ct.eval(f"{TH}.shade.hotColor")
check(all(v > 0.9 for v in amb) and hot[3] > hot[1],
      f"but none of Fire's own hues is left: its sparks and hot light are in the theme's colours ({amb})")
bases = list(ct.eval("__ns.Themes.Bases()").values())
check("class" not in bases and "faction" not in bases and "prismatic" not in bases and "fire" in bases,
      "a theme can take its look from any theme whose colours are its own, not Class Color, Faction or Prismatic")
check("user:2" not in ct.eval("SmoothAnimatedBars.GetThemes()").values(),
      "other addons are offered the built-in themes (their bars can follow the settings for the player's)")

# The editor.
ct.execute("__ns.Editor.Open('player')")
PC = "__ns.Editor.State().ui.pages.player.cards[1].colour"
check(ct.eval(f"{PC}.tiles['user:2'] ~= nil") and ct.eval(f"{PC}.tiles['user:1'] ~= nil")
      and ct.eval(f"{PC}.tiles['user:2'].name") == "Tankcffff0000 Blue" and ct.eval(f"{PC}.add.shown"),
      "a bar's colours list the player's themes under Yours, with a tile to make one")
check(ct.eval(f"{PC}.tiles['user:2'].edges[1].color[1]") == 1, "the one picked is outlined")
ct.execute(f"__click({PC}.add)")
key = ct.eval("__ns.Editor.State().ui.pages.themes.themes.picked")
check(ct.eval("__ns.Editor.State().section") == "themes" and key == "user:3"
      and ct.eval(f"__ns.Core.Theme('{key}').name") == "Tankcffff0000 Blue Copy"[:24]
      and ct.eval(f"__ns.Core.Theme('{key}').base") == "fire",
      f"+ copies what the bar shows (one of the player's) into a new theme, its name a copy's within the limit, and "
      f"opens it on the Themes tab ({key})")
check(not ct.eval("__ns.Editor.State().ui.defaults.shown"), "the Themes tab has no Defaults")
check("patreon.com/Hotdoghands" in ct.eval("__ns.Editor.State().ui.credit.label.text")
      and ct.eval("__ns.Editor.State().ui.credit.shown") is not False
      and ct.eval("__ns.Editor.State().ui.credit.points.RIGHT.rel == __ns.Editor.State().ui.defaults"),
      "the credit and the Patreon in the bottom bar, beside the buttons, on every tab")
TP = "__ns.Editor.State().ui.pages.themes.themes"
check(ct.eval(f"{TP}.chips[3].picked") is True and ct.eval(f"{TP}.chips[3].text.text") == "Tankcffff0000 Blue Copy"[:24],
      "a chip for each theme, the new one picked")
ct.execute(f"__settings.healthColor:SetValue('{key}')")
ct.execute(f"__click({TP}.edit.colors.fillB.swatch); __pickColor(1, 0, 0)")
check(ct.eval(f"__ns.Core.Theme('{key}').colors.fillB") == "FF0000", "a colour picked for it is kept")
run(ct, 0.2)
r, g, b = ct.eval("__tint(PlayerFrame.healthbar)")
# Red, whatever the swirl (it moved red between 0.77 and 0.99 from run to run).
check(r > 0.6 and r > 4 * max(g, b), f"and every bar showing it follows at once ({r:.2f}, {g:.2f}, {b:.2f})")
r, g, b = ct.eval(f"__tint({TP}.edit.bar)")
check(r > 0.8 and g < 0.5 and b < 0.5, f"so does the bar of its liquid on the tab ({r:.2f}, {g:.2f}, {b:.2f})")
# Only the bars showing it take it again: the others keep their particles in flight (a review found every bar's
# dropped with each drag).
ct.execute("""__themed = {}
    for _, bar in ipairs({ PlayerFrame.healthbar, PlayerFrame.manabar }) do
        local liquid = __ns.Bars.Liquid(bar)
        local set = liquid.SetTheme
        liquid.SetTheme = function(self, t) __themed[bar] = (__themed[bar] or 0) + 1; return set(self, t) end
    end""")
ct.execute("__pickColor(1, 0.2, 0)")
check(ct.eval("__themed[PlayerFrame.healthbar]") == 1 and ct.eval("__themed[PlayerFrame.manabar]") is None,
      "a drag re-themes the health showing the theme, not the power on another")
ct.execute("__pickColor(1, 0, 0)")
ct.execute("__ns.Editor.Show('player')")
grad = ct.eval(f"{PC}.tiles['{key}'].swatch.grad[2]")
check(grad[1] > 0.9 and grad[2] < 0.1 and ct.eval(f"{PC}.tiles['{key}'].edges[1].color[1]") == 1,
      "a drawer built before the theme was made has its tile, painted as it is now")
before = ct.eval("#__regions")
ct.execute(f"__ns.Editor.Show('themes'); __click({TP}.edit.colors.glow.swatch); __pickColor(0, 1, 0); "
           "__pickColor(0, 0, 1); __ns.Editor.Show('player')")
check(ct.eval("#__regions") - before == 0, "repainting a tile makes no new textures (the editor keeps every frame it makes)")
ct.execute("__ns.Editor.Show('themes')")
NB = f"{TP}.edit.name"
ct.execute(f"__type({NB}, 'Main |cffTank'); __key({NB}, 'ENTER')")
check(ct.eval(f"__ns.Core.Theme('{key}').name") == "Main cffTank" and not ct.eval(f"{NB}:HasFocus()"),
      "Enter keeps a new name, without escape codes")
LONG_NAME = "Écarlate éclaté à l’été bleu nuit"
ct.globals().__longName = LONG_NAME
ct.execute(f"__ns.Core.SetTheme('{key}', 'name', __longName)")
kept = ct.eval(f"__ns.Core.Theme('{key}').name")
check(kept == LONG_NAME[:24].rstrip(), f"a name of accented letters is cut after 24 letters, never inside one ({kept!r})")
ct.execute(f"__type({NB}, __longName)")
check(ct.eval(f"{NB}:GetText()") == LONG_NAME[:24], "as the name box keeps it")
ct.execute(f"__key({NB}, 'ESCAPE')")
ct.execute(f"__type({NB}, 'Main |cffTank'); __key({NB}, 'ENTER')")
ct.execute(f"__type({NB}, '   '); __key({NB}, 'ENTER')")
check(ct.eval(f"__ns.Core.Theme('{key}').name") == "Main cffTank" and ct.eval(f"{NB}:GetText()") == "Main cffTank",
      "an empty name is not kept: the box shows the name again")
ct.execute(f"__type({NB}, 'Not this'); __key({NB}, 'ESCAPE')")
check(ct.eval(f"__ns.Core.Theme('{key}').name") == "Main cffTank" and ct.eval("SmoothAnimatedBarsEditor.shown"),
      "Escape leaves the box as it was, and the editor open")
check(ct.eval(f"{NB}.highlight[1]") == 0 and ct.eval(f"{NB}.highlight[2]") == 0,
      "leaving the box clears its highlight, as the template's own handler would")
ct.execute(f"__renamed = 0; local set = __ns.Themes.SetCustom; __ns.Themes.SetCustom = function(...) __renamed = __renamed + 1 "
           f"return set(...) end; __type({NB}, 'Main cffTank'); __key({NB}, 'ENTER'); __ns.Themes.SetCustom = set")
check(ct.eval("__renamed") == 0, "an unchanged name is not saved again")
ct.execute(f"__click({TP}.edit.colors.fillA.swatch)")
check(ct.eval(f"__ns.Core.Theme('{key}').colors.fillB") == "FF0000" and ct.eval("ColorPickerFrame.shown"),
      "opening the picker (which hands back its colour at once, as the client's does) changes nothing")
ct.execute("__cancelColor()")
check(ct.eval(f"{TP}.edit.base.text.text") == "Fire", "Looks Like shows its base")
ct.execute(f"__click({TP}.edit.next)")
check(ct.eval(f"__ns.Core.Theme('{key}').base") == "frost" and ct.eval(f"{TP}.edit.base.text.text") == "Frost"
      and ct.eval(f"__ns.Core.Theme('{key}').colors.fillB") == "FF0000",
      "> takes the next theme's look, keeping the colours")
# The name box and the colour picker act on the theme picked when they fire: picking another first keeps what was typed
# for the one it was typed for, and closes the picker.
ct.execute(f"__type({NB}, 'Typed For Three'); __click({TP}.edit.colors.fillA.swatch); __click({TP}.chips[1])")
check(ct.eval(f"__ns.Core.Theme('{key}').name") == "Typed For Three"
      and ct.eval("__ns.Core.Theme('user:2').name") == "Tankcffff0000 Blue" and not ct.eval(f"{NB}:HasFocus()")
      and ct.eval(f"{NB}:GetText()") == "Tankcffff0000 Blue",
      "a name being typed when another theme is picked goes to the theme it was typed for")
check(not ct.eval("ColorPickerFrame.shown") and ct.eval("__ns.Core.Theme('user:2').colors.fillA") == "000044",
      "and a colour picker open for it closes, so it never recolours the one picked after")
# Delete: the setting in use and another character's go back to their defaults.
check(ct.eval(f"{TP}.picked") == "user:2", "a chip picks the theme to change")
ct.execute(f"__click({TP}.edit.delete)")
check(ct.eval("__ns.Core.Theme('user:2')") is not None and ct.eval(f"{TP}.edit.delete.text") == "Click Again",
      "Delete asks for a second click")
ct.execute("__ns.Editor.Show('player'); __ns.Editor.Show('themes')")
check(ct.eval(f"{TP}.edit.delete.text") == "Delete", "going elsewhere and back asks for both clicks again")
ct.execute(f"__click({TP}.edit.delete)")
ct.execute(f"__click({TP}.edit.delete)")
check(ct.eval("__ns.Core.Theme('user:2')") is None and ct.eval("__ns.Themes.list['user:2']") is None,
      "and then deletes it")
check(ct.eval("__ns.Core.Get('partyHealthColor')") == "same"
      and ct.eval("SmoothAnimatedBarsDB.profiles['Alt - Mockrealm'].healthColor") == "game"
      and ct.eval("SmoothAnimatedBarsDB.profiles['Alt - Mockrealm'].powerColor") == "user:1"
      and ct.eval("__settings.partyHealthColor:GetValue()") == "same",
      "every setting that picked it, in every profile, goes back to its default, through the registered settings")
ct.execute("__ns.Editor.Show('player')")
check(ct.eval(f"{PC}.tiles['user:2']") is None and ct.eval(f"{PC}.pool[2].shown") is True
      and ct.eval(f"{PC}.pool[3].shown") is False, "its tile goes from the drawers")
ct.globals().__longName = LONG_NAME
ct.execute("local k = __ns.Core.NewTheme('void'); __ns.Core.SetTheme(k, 'name', __longName); __copyOf = k")
copy = ct.eval("__ns.Core.Theme(__ns.Core.NewTheme(__copyOf)).name")
check(copy.endswith(" Copy") and len(copy) <= 24, f"a long name's copy keeps ' Copy' ({copy!r})")
ct.execute("__ns.Core.DeleteTheme(__copyOf)")
names = [t["name"] for t in ct.eval("__ns.Core.Themes()").values()]
fresh = ct.eval("__ns.Core.Theme(__ns.Core.NewTheme('fire')).name")
check(fresh not in names, f"a new theme's number is one no theme has ({fresh!r}, {names})")
newer = ct.eval("__ns.Core.NewTheme('void')")
check(newer == "user:7", f"a key is never used twice, so no profile not yet cleaned finds another theme in its place ({newer})")
check(ct.eval("SmoothAnimatedBarsDB.customThemes.next") == 8 and ct.eval("#SmoothAnimatedBarsDB.customThemes.list") == 5,
      "kept in the saved settings account-wide")
ct.execute("__ns.Core.SetUseGlobal(false)")
check(ct.eval("__ns.Core.Theme('user:7')") is not None, "a character with its own settings has the same themes")
check(not any("Error in" in m for m in chat(ct)), "no errors")

print("== marker colours")
# Asked for: the markers' liquids (heals, bandages, food and drink, other players' heals, DoTs by school) in a theme
# of the player's choosing, their own included, and the shield in a colour of theirs.
mc = session("""{ setupDone = true, dots = true,
    customThemes = { next = 2, list = { { key = 'user:1', name = 'Mine', base = 'luxthos',
        colors = { fillA = '400000', fillB = 'FF2020', glow = 'FF8080', swirlA = 'FF4040' } } } } }""")
mc.execute("function __click(b) b.scripts.OnClick(b) end; __ns.Editor.Open('combat')")
CMB = "__ns.Editor.State().ui.pages.combat"
MK = f"{CMB}.markers"
check(mc.eval(f"#{MK}") == 4 and [mc.eval(f"{MK}[{i}].marker.label") for i in (1, 2, 3, 4)]
      == ["DoT Marker", "Heal Marker", "Shield", "Mana Cost While Casting"] and not mc.eval(f"{MK}[4].shown") and mc.eval(f"{MK}[1].drawer.shown")
      and not mc.eval(f"{MK}[2].drawer.shown") and mc.eval(f"{CMB}.rows.weakenedSoul.shown"),
      "Markers: a card each for the DoT Marker, Heal Marker and Shield, the first open, Weakened Soul under them (the "
      "mana cost's is on another sub-tab)")
check(mc.eval(f"{MK}[1].slots[1].pane") is None and mc.eval(f"{MK}[4].slots[1].pane") is None, "a colour's tiles are made the first time it opens, not before")
check(mc.eval(f"{MK}[2].summary.text") == "Their own colours" and mc.eval(f"{MK}[3].summary.text") == "Its own gold"
      and mc.eval(f"#{MK}[1].slots") == 7 and mc.eval(f"#{MK}[2].slots") == 6 and mc.eval(f"{MK}[1].opts.dotKillIcon.shown"),
      "each says what it shows; the DoTs' card lists seven schools and the Kill Icon, the heals' six kinds")
c = mc.eval(f"{MK}[2].strip[4].color")
food = mc.eval("__ns.HealMarker.DefaultTheme('honey').fillB")
check(abs(c[1] - food[1]) < 1e-6 and abs(c[2] - food[2]) < 1e-6, "its strip shows each colour, Food's honey fourth")
# The kill icon's place (asked for): on the portrait, or a point of the target frame, and how far off it.
KW = "(__ns.Marker.State()).window"
EW = "__ns.Editor.State().ui.examples.frames.marker.window"
TB = f"{MK}[1].places[1]"
pt = mc.eval(f"{KW}.points.CENTER")
check(pt is not None and mc.eval(f"{KW}.points.CENTER.rel == TargetFrame.TargetFrameContainer.Portrait")
      and pt.relPoint == "CENTER" and pt.x == 0 and pt.y == 0 and mc.eval(f"{TB}.anchors[10].anchor") == "PORTRAIT"
      and mc.eval(f"{TB}.anchors[10].edges[1].color[1]") == 1 and mc.eval(f"{TB}.anchorName.text") == "On the Portrait",
      "the kill icon on the target's portrait to start with, as before: On Portrait picked on the DoT card")
check(not mc.eval(f"{MK}[1].places[2].shown") and not mc.eval(f"{MK}[1].stack[2].shown"),
      "the nameplate icon's box and its Kill Icon switch hidden while nameplate DoTs are off")
mc.execute(f"__click({TB}.anchors[3])")
pt = mc.eval(f"{KW}.points.TOPRIGHT")
check(mc.eval("__ns.Core.Get('dotKillIconAnchor')") == "TOPRIGHT" and pt is not None and pt.relPoint == "TOPRIGHT"
      and mc.eval(f"{KW}.points.TOPRIGHT.rel == TargetFrame") and mc.eval(f"{KW}.points.CENTER") is None
      and mc.eval(f"{TB}.anchorName.text") == "Frame's Top Right",
      "Top Right in the grid: the icon's top right corner on the target frame's, moved at once")
mc.execute(f"{TB}.offsets[1].Set(12); {TB}.offsets[2].Set(-250)")
pt = mc.eval(f"{KW}.points.TOPRIGHT")
check(pt.x == 12 and pt.y == -100 and mc.eval("__ns.Core.Get('dotKillIconY')") == -100,
      "the sliders move it across and up or down, held to 100 px each way")
ept = mc.eval(f"{EW}.points.TOPRIGHT")
check(ept is not None and ept.x == 12 and ept.y == -100
      and mc.eval(f"{EW}.points.TOPRIGHT.rel == __ns.Editor.State().ui.examples.frames.target"),
      "the editor's example target shows it there too")
# Moving it shows it whole on the examples for 10 s after the last change (asked for), whatever their DoTs are doing.
ES = "__ns.Editor.State().ui.examples.frames.marker"
check(mc.eval(f"{ES}.showcase.shown") and mc.eval(f"{ES}.showing") and not mc.eval(f"{EW}.shown")
      and mc.eval(f"{ES}.showcase.points.TOPRIGHT.y") == -100 and mc.eval(f"{ES}.showcase:GetFrameLevel() > {EW}:GetFrameLevel()"),
      "a change shows the icon whole on the example target, where it now goes, in place of its own")
run(mc, 6)
mc.execute(f"{TB}.offsets[1].Set(14)")
run(mc, 6)
check(mc.eval(f"{ES}.showcase.shown") and mc.eval(f"{ES}.showcase.points.TOPRIGHT.x") == 14,
      "another change within the 10 s keeps it showing 10 s from then")
run(mc, 4.5)
check(not mc.eval(f"{ES}.showcase.shown") and not mc.eval(f"{ES}.showing"), "and then it goes")
check(mc.eval("(__ns.Marker.State()).showcase") is None, "never on the real target frame")
mc.execute(f"{TB}.offsets[1].Set(13)")
check(mc.eval(f"{ES}.showcase.shown"), "(shown again by a change)")
mc.execute(f"__click({MK}[1].opts.dotKillIcon)")
check(not mc.eval(f"{ES}.showcase.shown") and not mc.eval(f"{ES}.showing"),
      "the Kill Icon turned off takes it away at once, not after 10 s")
mc.execute(f"__click({MK}[1].opts.dotKillIcon)")
check(mc.eval(f"{ES}.showcase.shown"), "turned on, it shows again")
mc.execute("__settings.dots:SetValue(false)")
check(not mc.eval(f"{ES}.showcase.shown"), "and the DoT Marker turned off takes it away too")
mc.execute("__settings.dots:SetValue(true); __ns.Editor.Show('combat'); __ns.Editor.State().ui.pages.combat.openMarker = "
           f"{MK}[1].marker; __ns.Editor.Refresh()")
mc.execute(f"{TB}.offsets[1].Set(12)")
on_h = mc.eval(f"{MK}[1].Height()")
on_top = mc.eval(f"{MK}[1].rest.points.TOPLEFT.y")
mc.execute(f"__click({MK}[1].opts.dotKillIcon)")
check(mc.eval("__ns.Core.Get('dotKillIcon')") is False and not mc.eval(f"{TB}.shown")
      and mc.eval(f"{MK}[1].rest.points.TOPLEFT.y") == on_top + mc.eval(f"{TB}.height")
      and mc.eval(f"{MK}[1].Height()") == on_h - mc.eval(f"{TB}.height"),
      "hidden while the Kill Icon is off, the colours moving up into its room")
mc.execute(f"__click({MK}[1].opts.dotKillIcon)")
check(mc.eval(f"{TB}.shown") and mc.eval(f"{MK}[1].rest.points.TOPLEFT.y") == on_top,
      "and back when it is on")
# The nameplates' kill icon: beside the plate's bar, outside it.
PW = "__ns.Editor.State().ui.examples.plates.marker.window"
mc.execute("__settings.plateHealth:SetValue(true); __settings.plateDots:SetValue(true); __ns.Editor.Refresh()")
PB = f"{MK}[1].places[2]"
pt = mc.eval(f"{PW}.points.RIGHT")
check(mc.eval(f"{PB}.shown") and mc.eval(f"{MK}[1].stack[2].shown") and pt is not None and pt.relPoint == "LEFT"
      and pt.x == -7 and pt.y == 0 and mc.eval(f"{PB}.anchorName.text") == "Left of the Bar",
      "with nameplate DoTs on: its switch and box show; the icon left of the bar, 7 px clear, as before")
mc.execute(f"__click({PB}.anchors[2]); {PB}.offsets[1].Set(5)")
PS = "__ns.Editor.State().ui.examples.plates.marker.showcase"
check(mc.eval(f"{PS}.shown") and mc.eval(f"{PS}.points.BOTTOM.y") == 7,
      "moving the nameplates' icon shows it on the example plate")
pt = mc.eval(f"{PW}.points.BOTTOM")
check(mc.eval("__ns.Core.Get('plateKillIconAnchor')") == "TOP" and pt is not None and pt.relPoint == "TOP"
      and pt.x == 5 and pt.y == 7 and mc.eval(f"{PW}.points.RIGHT") is None
      and mc.eval(f"{PB}.anchorName.text") == "Above",
      "Above: the icon on top of the bar, 7 px clear, moved 5 across; the target's stays where it was")
mc.execute(f"__click({MK}[1].opts.plateKillIcon)")
check(not mc.eval(f"{PB}.shown") and mc.eval(f"{MK}[1].stack[2].shown"), "its box hides with its Kill Icon off")
mc.execute(f"__click({MK}[1].opts.plateKillIcon); __settings.plateDots:SetValue(false); __ns.Editor.Refresh()")
mc.execute(f"__click({MK}[2].header)")
check(mc.eval(f"{MK}[2].drawer.shown") and not mc.eval(f"{MK}[1].drawer.shown"), "one card open at a time")
mc.execute(f"__click({MK}[2].check)")
check(mc.eval("__ns.Core.Get('heals')") is False and mc.eval(f"{MK}[2].summary.text") == "Off"
      and not mc.eval(f"{MK}[2].drawer.shown"), "its box switches the marker, and an off one does not open")
mc.execute(f"__click({MK}[2].check)")
HB = f"{MK}[2].slots[1]"
check(mc.eval(f"{HB}.pane") is None, "no colour's tiles show (or exist) until one is picked")
mc.execute(f"__click({HB})")
HC = f"{HB}.pane"
check(mc.eval(f"{HC}.shown") and mc.eval(f"{MK}[2].pickTitle.text") == "Holy Heals"
      and mc.eval(f"{HB}.edges[1].color[1]") == 1, "clicking Holy opens its tiles under the list, titled, outlined")
check(mc.eval(f"{HC}.tiles.default ~= nil") and mc.eval(f"{HC}.tiles.game") is None
      and mc.eval(f"{HC}.tiles['user:1'] ~= nil") and mc.eval(f"{HC}.tiles.default.edges[1].color[1]") == 1,
      "its tiles: its own look where a bar has Game Colour, every theme and the player's, its own look picked")
holy = mc.eval(f"{HC}.tiles.default.swatch.grad[2]")
check(abs(holy[1] - mc.eval("__ns.HealMarker.DefaultTheme('holy').fillB[1]")) < 0.01,
      "the own-look tile is painted as the look")
mc.execute(f"__click({MK}[2].slots[4])")
check(not mc.eval(f"{HC}.shown") and mc.eval(f"{MK}[2].slots[4].pane.shown") and mc.eval(f"{MK}[2].pickTitle.text") == "Food",
      "another colour's tiles replace them")
# + on a colour on its own look starts from that look (a review found Amethyst's).
mc.execute(f"__click({MK}[2].slots[4].pane.add)")
made = mc.eval("__ns.Editor.State().ui.pages.themes.themes.picked")
food = mc.eval("__ns.Core.Theme('" + made + "')")
own_food = mc.eval("__ns.HealMarker.DefaultTheme('honey')")
check(food.base == "honey" and food.colors.fillB == "%02X%02X%02X" % tuple(round(v * 255) for v in
      (own_food.fillB[1], own_food.fillB[2], own_food.fillB[3])),
      f"+ on Food's own look: a theme in Food's colours on Honey's look ({food.base}, {food.colors.fillB})")
mc.execute(f"__ns.Core.DeleteTheme('{made}'); __ns.Editor.Show('combat')")
mc.execute(f"__click({MK}[2].slots[4]); __click({HB})")
# A trial straight from a bar's colour to a marker's: the bar's is let go (a review found it left showing).
mc.execute("__ns.Core.Try('healthColor', 'fire'); __ns.Core.Try('dotFireColor', 'frost')")
r, g, b = mc.eval("__tint(PlayerFrame.healthbar)")
check(not (r > 0.6 and r > g + 0.3 and b < 0.3), f"a bar's trial goes when a marker's follows it ({r:.2f}, {g:.2f}, {b:.2f})")
mc.execute("__ns.Core.Try(nil)")

# The heal scene's Renew on the player's example.
mc.execute("__click(__ns.Editor.State().ui.scenes.heal)")
run(mc, 1.5)
HL = "__ns.Editor.State().ui.examples.frames.healer.liquids[1]"
FROST_B = mc.eval("__ns.Bars.Theme('frost').fillB")
HOLY_B = mc.eval("__ns.Bars.Theme('holy').fillB")


def same(a, b):
    return all(abs(a[i] - b[i]) < 1e-6 for i in (1, 2, 3))


check(mc.eval(f"{HL}.themeKey") == "holy" and same(mc.eval(f"{HL}.liquid.theme.fillB"), HOLY_B),
      "the example's Renew in Holy's look")
mc.execute(f"{HC}.tiles.frost.scripts.OnEnter()")
check(same(mc.eval(f"{HL}.liquid.theme.fillB"), FROST_B) and mc.eval(f"{HL}.themeKey") == "holy",
      "hovering a tile tries it on the heal liquids at once")
mc.execute(f"{HC}.tiles.frost.scripts.OnLeave()")
check(same(mc.eval(f"{HL}.liquid.theme.fillB"), HOLY_B), "and leaving it puts the look back")
mc.execute(f"__click({HC}.tiles.frost)")
check(mc.eval("__ns.Core.Get('healHolyColor')") == "frost" and same(mc.eval(f"{HL}.liquid.theme.fillB"), FROST_B)
      and mc.eval(f"{MK}[2].summary.text") == "1 of 6 colours changed", "clicked, it is kept, and the card says so")
check(same(mc.eval("__ns.HealMarker.DefaultTheme('holy').fillB"), HOLY_B), "the own-look tile stays Holy's")
# A marker colour tried re-themes only the liquids it reaches (a review found every DoT and heal liquid re-themed).
mc.execute(f"""__heals = 0
    local liquid = __ns.Editor.State().ui.examples.frames.healer.liquids[1].liquid
    local set = liquid.SetTheme
    liquid.SetTheme = function(self, t) __heals = __heals + 1; return set(self, t) end
    __ns.Core.Try('dotFireColor', 'frost'); __ns.Core.Try(nil)
    __ns.Core.Try('healHolyColor', 'arcane'); __ns.Core.Try(nil)
    liquid.SetTheme = set""")
check(mc.eval("__heals") == 2, "a DoT colour tried leaves the heal liquids alone; a heal colour tried and left re-themes them")
# A bandage keeps its pluses, in the theme's colours.
mc.execute("__settings.healBandageColor:SetValue('fire')")
run(mc, 2.5)
BL = "__ns.Editor.State().ui.examples.frames.healer.liquids[2]"
fire_amb = mc.eval("#__ns.Bars.Theme('fire').ambient")
check(mc.eval(f"#{BL}.liquid.theme.ambient") == fire_amb + 1
      and mc.eval(f"{BL}.liquid.theme.ambient[1].texture") == mc.eval("__ns.Bars.Theme('fire').ambient[1].texture"),
      "a bandage on Fire keeps Fire's own sparks beside its pluses")
check(mc.eval(f"{BL}.themeKey") == "bandage" and mc.eval(f"{BL}.liquid.theme.burst.texture") == "Plus"
      and mc.eval(f"{BL}.liquid.theme.ambient[{fire_amb + 1}].texture") == "Plus"
      and same(mc.eval(f"{BL}.liquid.theme.ambient[{fire_amb + 1}].to"), mc.eval("__ns.Bars.Theme('fire').swirlA"))
      and mc.eval(f"{BL}.liquid.theme.swirl.texture") == "Flames",
      "a bandage on Fire: its pluses rise as before, in Fire's colours, in Fire's liquid")
# DoTs: the bleed keeps its heartbeat and jets, in the theme's colours.
mc.execute("__settings.dotPhysicalColor:SetValue('frost'); __settings.dotShadowColor:SetValue('user:1')")
mc.execute("__click(__ns.Editor.State().ui.scenes.fight)")
for _ in range(400):
    run(mc, 1 / 30)
    if mc.eval("__ns.Editor.State().ui.examples.frames.marker.liquids[1].themeKey") == "shadow":
        break
DL = "__ns.Editor.State().ui.examples.frames.marker.liquids[1]"
check(mc.eval(f"{DL}.themeKey") == "shadow" and same(mc.eval(f"{DL}.liquid.theme.fillB"),
                                                     mc.eval("__ns.Bars.Theme('user:1').fillB")),
      "a DoT school in a theme of the player's: the example's Corruption")
check(mc.eval("__ns.Marker.DefaultTheme('blood').jetFrom") is None, "a bleed's own look keeps its own jets")
# Deleting the player's theme puts the DoT colour back.
mc.execute("__ns.Core.DeleteTheme('user:1')")
check(mc.eval("__ns.Core.Get('dotShadowColor')") == "default"
      and same(mc.eval(f"{DL}.liquid.theme.fillB"), mc.eval("__ns.Marker.DefaultTheme('shadow').fillB")),
      "deleting a theme a marker took puts the marker's own look back")
# The shield.
SH = "(__ns.Shield.State())"
check(mc.eval(f"{SH} ~= nil"), "the player's shield is built")
own_rim = mc.eval(f"{{ {SH}.rim:GetVertexColor() }}")
mc.execute(f"{SH}.rimFlare:SetAlpha(0.4); __settings.shieldColor:SetValue('2060FF')")
r, g, b, a = mc.eval(f"{SH}.halo:GetVertexColor()")
check(b > 0.9 and r < 0.3 and mc.eval(f"select(4, {SH}.rimFlare:GetVertexColor())") == 0.4,
      f"a shield colour tints the shield built, keeping what each part's alpha is ({r:.2f}, {g:.2f}, {b:.2f})")
r, g, b, a = mc.eval(f"{SH}.rim:GetVertexColor()")
check(b > 0.95 and r < b, f"its core near white, toward the colour ({r:.2f}, {g:.2f}, {b:.2f})")
mc.execute(f"__click({MK}[3].header); __click({MK}[3].colorRow.swatch); __pickColor(0, 1, 0)")
check(mc.eval("__ns.Core.Get('shieldColor')") == "00FF00" and mc.eval(f"{MK}[3].summary.text") == "Your colour",
      "the shield's card: its swatch opens the colour picker")
mc.execute("__cancelColor(); __settings.plateThreat:SetValue(true); __settings.rageFury:SetValue(false)")
mc.execute("__click(__ns.Editor.State().ui.defaults)")
check(mc.eval("__ns.Core.Get('plateThreat')") is True and mc.eval("__ns.Core.Get('rageFury')") is False,
      "Defaults on Markers leaves the other sub-tabs' settings alone")
pt = mc.eval(f"{KW}.points.CENTER")
check(mc.eval("__ns.Core.Get('dotKillIconAnchor')") == "PORTRAIT" and pt is not None and pt.x == 0 and pt.y == 0
      and mc.eval(f"{KW}.points.TOPRIGHT") is None and mc.eval("__ns.Core.Get('plateKillIconAnchor')") == "LEFT"
      and mc.eval("__ns.Core.Get('plateKillIconX')") == 0,
      "and puts both kill icons back where they were")
check(mc.eval("__ns.Core.Get('shieldColor')") == "FFDB85" and mc.eval("__ns.Core.Get('healHolyColor')") == "default"
      and mc.eval("__ns.Core.Get('healBandageColor')") == "default",
      "Defaults puts the Markers' colours and the shield's back")
r, g, b, a = mc.eval(f"{SH}.rim:GetVertexColor()")
check((r, g, b) == (own_rim[1], own_rim[2], own_rim[3]), "the shield exactly as it was")
# Another profile put in use: the kill icon's place and the markers' colours follow at once (a review found them kept).
mc.execute("__settings.dotKillIconAnchor:SetValue('TOPLEFT'); __settings.dotShadowColor:SetValue('frost')")
mc.execute("__ns.Core.SetUseGlobal(false); __settings.dotKillIconAnchor:SetValue('BOTTOM'); "
           "__settings.dotShadowColor:SetValue('fire'); __ns.Core.SetUseGlobal(true)")
check(mc.eval(f"{KW}.points.TOPLEFT ~= nil") and mc.eval(f"{KW}.points.BOTTOM") is None
      and same(mc.eval(f"{DL}.liquid.theme.fillB"), mc.eval("__ns.Bars.Theme('frost').fillB")),
      "back on the account-wide settings, the kill icon and a DoT's colour are theirs again at once")
check(not any("Error in" in m for m in chat(mc)), "no errors")
# Nameplate DoTs alone (the target's marker off, as by default): the DoT card still opens for their colours and kill
# icon (a review found them out of reach).
np2 = session("{ setupDone = true, dots = false, plateHealth = true, plateDots = true }")
np2.execute("function __click(b) b.scripts.OnClick(b) end; __ns.Editor.Open('combat')")
C2 = "__ns.Editor.State().ui.pages.combat.markers[1]"
check(np2.eval(f"{C2}.drawer.shown") and np2.eval(f"{C2}.summary.text").startswith("Nameplates only")
      and np2.eval(f"{C2}.places[2].shown") and not np2.eval(f"{C2}.places[1].shown")
      and not np2.eval(f"{C2}.stack[1].shown") and np2.eval(f"{C2}.stack[2].shown"),
      "with only nameplate DoTs on, the DoT card opens first, with the nameplates' kill icon and not the target's")
np2.execute("__settings.plateKillIconX:SetValue(30); __ns.Editor.Show('plates')")
# Reported by a player: the Nameplates page had only the kill icon's switch, its place only on the Combat tab.
NPP = "__ns.Editor.State().ui.pages.plates.places[1]"
check(np2.eval(f"{NPP} ~= nil and {NPP}.shown")
      and np2.eval(f"{NPP}.points.TOPLEFT.y") < np2.eval("__ns.Editor.State().ui.pages.plates.rows.plateKillIcon.points.TOPLEFT.y")
      and np2.eval(f"{NPP}.box.anchorName.text") == "Left of the Bar"
      and np2.eval(f"{NPP}.box.offsets[1].value.text") == "30",
      "the Nameplates page has the kill icon's place too, under Kill Icon on Nameplates, showing what is set")
np2.execute(f"local b = {NPP}.box.anchors[3]; b.scripts.OnClick(b)")
check(np2.eval("__ns.Core.Get('plateKillIconAnchor')") == "TOPRIGHT"
      and np2.eval(f"{NPP}.box.anchorName.text") == "Above, Right", "and moves it there")
np2.execute(f"local b = {NPP}.box.anchors[4]; b.scripts.OnClick(b)")
np2.execute("__settings.plateKillIcon:SetValue(false); __ns.Editor.Refresh()")
check(not np2.eval(f"{NPP}.shown"), "hidden while the icon is off, as on the Combat tab")
np2.execute("__settings.plateKillIcon:SetValue(true); __ns.Editor.Refresh()")
np2.execute("__click(__ns.Editor.State().ui.defaults)")
check(np2.eval("__ns.Core.Get('plateKillIconX')") == 0, "Defaults on the Nameplates page puts its kill icon's place back too")
check(not any("Error in" in m for m in chat(np2)), "no errors")
odd = session("{ setupDone = true, global = { healFoodColor = 'user:7', dotFireColor = 'nonsense', shieldColor = 'gold', "
              "dotKillIconAnchor = 'MIDDLE', dotKillIconX = 900, dotKillIconY = 0/0, plateKillIconAnchor = 'PORTRAIT', "
              "threatSafeColor = '33d946' } }")
check(odd.eval("__ns.Core.Get('threatSafeColor')") == "33D946", "a colour saved in lower case is kept in upper case")
check(odd.eval("__ns.Core.Get('healFoodColor')") == "default" and odd.eval("__ns.Core.Get('dotFireColor')") == "default"
      and odd.eval("__ns.Core.Get('shieldColor')") == "FFDB85", "a saved marker colour this version does not know: its own")
check(odd.eval("__ns.Core.Get('dotKillIconAnchor')") == "PORTRAIT" and odd.eval("__ns.Core.Get('dotKillIconX')") == 100
      and odd.eval("__ns.Core.Get('plateKillIconAnchor')") == "LEFT"
      and odd.eval("__ns.Core.Get('dotKillIconY')") == 0,
      "a saved kill icon place out of range is brought back into it")

print("== every theme")
lua2 = session()
lua2.execute("__ns.Editor.Open('player')")
tiles = lua2.eval("__ns.Editor.State().ui.pages.player.cards[1].colour.tiles")
keys = list(tiles.keys())
check(len(keys) == 30, f"the editor has a tile for the game colour and every theme ({len(keys)})")
broken = []
for key in keys:
    lua2.execute(f"__settings.healthColor:SetValue('{key}'); __settings.powerColor:SetValue('{key}')")
    lua2.execute("__fire('UNIT_HEALTH', 'player'); __fire('UNIT_POWER_UPDATE', 'player')")
    run(lua2, 0.5)
    if lua2.eval("(select(2, __liquid(PlayerFrame.healthbar)))") == 0:
        broken.append(key)
check(not broken and not any("Error in" in m for m in chat(lua2)), f"all {len(keys)} colour choices draw ({broken})")

print("== bar height sliders (a test: the editor's examples only)")
hs = session()
hs.execute("__ns.Editor.Open('player')")
EX = "__ns.Editor.State().ui.examples.frames"
PAGE = "__ns.Editor.State().ui.pages"
check(hs.eval(PAGE + ".player.sliders.playerHealthHeight.slider ~= nil")
      and hs.eval(PAGE + ".player.sliders.playerPowerHeight.slider:GetValue()") == 10,
      "the Player page has the game's sliders for both bar heights, at the game's 20 and 10")
check(hs.eval(EX + ".player.health.h") == 20 and hs.eval(EX + ".player.art.shown") and hs.eval(EX + ".h") == 100,
      "at the game's heights the example is the game's frame, its own art")
hs.execute(PAGE + ".player.sliders.playerHealthHeight.slider:SetValue(32)")
run(hs, 0.3)
check(hs.eval("__ns.Core.db.playerHealthHeight") == 32 and hs.eval(EX + ".player.health.h") == 32
      and hs.eval(EX + ".player.h") == 112 and not hs.eval(EX + ".player.art.shown") and hs.eval(EX + ".h") == 112,
      "sliding it saves the setting and lays the player's example out again: bar 32 tall, art in slices, frame taller")
check(hs.eval(EX + ".target.health.h") == 20, "the target's example keeps its own height")
# The health mask's slot (3.75 to 16.88 below the bar's top in its 32, which starts 6 above the bar) is 12 taller and
# starts where it did, as the art's slot.
my, mh = hs.eval(EX + ".player.health.HealthBarMask.points.TOPLEFT.y"), hs.eval(EX + ".player.health.HealthBarMask.h")
share0, share1 = (3.75 + 6) / 32, (16.88 + 6) / 32
start, end = -my + share0 * mh, -my + share1 * mh
check(abs(start - 3.75) < 0.01 and abs(end - (16.88 + 12)) < 0.01,
      f"its mask lets the liquid through the whole taller slot, not just the middle ({start:.2f} to {end:.2f})")
check(hs.eval("(select(2, __liquid(" + EX + ".player.health)))") > 0, "with the liquid in the taller bar")
check(hs.eval("PlayerFrame.healthbar.h") == 20, "the real player frame is left alone")
hot = "__ns.Editor.State().ui.hots.player"
check(hs.eval(hot + ".dashH") == 120, f"the player's outline is drawn round the taller frame ({hs.eval(hot + '.dashH')})")
used = hs.eval("#" + EX + ".player.slices")
for v in (40, 25, 38):
    hs.execute(PAGE + f".player.sliders.playerHealthHeight.slider:SetValue({v})")
check(hs.eval("#" + EX + ".player.slices") <= used + 4 and hs.eval(EX + ".player.health.h") == 38,
      "sliding back and forth reuses the art's textures")
hs.execute("__ns.Editor.Show('target')")
hs.execute(PAGE + ".target.sliders.targetPowerHeight.slider:SetValue(16)")
run(hs, 0.2)
check(hs.eval(EX + ".target.power.h") == 16 and hs.eval(EX + ".target.health.h") == 20
      and hs.eval(EX + ".target.h") == 106, "the Target page's sliders lay out the target's example")
hs.execute("__settings.targetPowerHeight:SetValue(12)")
check(hs.eval(PAGE + ".target.sliders.targetPowerHeight.slider:GetValue()") == 12
      and hs.eval(EX + ".target.power.h") == 12, "a change made elsewhere moves the slider and the example")
hs.execute("__ns.Editor.Show('player'); local b = __ns.Editor.State().ui.defaults; b.scripts.OnClick(b)")
check(hs.eval("__ns.Core.db.playerHealthHeight") == 20 and hs.eval(EX + ".player.art.shown")
      and hs.eval(EX + ".player.health.h") == 20, "Defaults puts the player's heights back, and the game's art")
check(not any("rror" in m for m in chat(hs)), "no errors")

print("== taller bars on the real frames (TallFrames.lua)")
plain = session()
run(plain, 0.5)
check(plain.eval("__ns.TallFrames.State().player.f") is None and plain.eval("PlayerFrame.PlayerFrameContent.PlayerFrameContentMain.alpha") != 0,
      "at the game's heights nothing is built and the game's frames are left alone")
tf = session("{ setupDone = true, playerHealthHeight = 30, playerPowerHeight = 14 }")
run(tf, 0.5)
ST = "__ns.TallFrames.State()"
OURS = ST + ".player.f"
check(tf.eval(ST + ".player.shown") and tf.eval(OURS + ".shown")
      and tf.eval(OURS + ".points.BOTTOMLEFT.rel == PlayerFrame"),
      "with the player's bars taller, a frame of ours shows on the player frame, from its bottom edge")
check(tf.eval(OURS + ".health.h") == 30 and tf.eval(OURS + ".power.h") == 14 and tf.eval(OURS + ".h") == 114,
      "its bars as tall as asked, the frame grown upward by both")
check(tf.eval("SmoothAnimatedBars.HasBar(" + OURS + ".health)") and tf.eval("SmoothAnimatedBars.HasBar(" + OURS + ".power)")
      and tf.eval("(select(2, __liquid(" + OURS + ".health)))") > 0,
      "its bars are handed to the liquid")
check(tf.eval("issecretvalue(" + OURS + ".health.value)") and tf.eval("issecretvalue(" + OURS + ".power.value)"),
      "with the game's values, secret, handed on")
check(tf.eval("PlayerFrame.PlayerFrameContainer.alpha") == 0 and tf.eval("PlayerFrame.PlayerFrameContent.PlayerFrameContentMain.alpha") == 0,
      "the game's art and main content (bars, name, level, glows) are faded while ours shows, by their frames")
check(tf.eval("__ns.Bars.Sight(PlayerFrame.healthbar)") == "faded", "so the liquid on the game's own bar pauses")
check(tf.eval("__ns.Bars.stateOf[PlayerFrame.healthbar].rested == true")
      and tf.eval("__ns.Bars.stateOf[PlayerFrame.manabar].rested == true"),
      "and rests, not looked at every frame while ours shows (Bars.Rest)")
tf.execute("""local flash = PlayerFrame.PlayerFrameContainer.FrameFlash
    flash:SetVertexColor(1, 0.5, 0); flash:Show()
    local status = PlayerFrame.PlayerFrameContent.PlayerFrameContentMain.StatusTexture
    status:Show(); status:SetAlpha(0.4)""")
run(tf, 0.3)
GLOW = OURS + ".glows[1]"
check(tf.eval(GLOW + " ~= nil") and tf.eval(GLOW + ".shown") and tf.eval(GLOW + ".slices[1].vc[2]") == 0.5
      and tf.eval(GLOW + ".slices[1].tc ~= nil") and tf.eval(GLOW + ".slices[1].file") is not None,
      "the aggro flash is drawn by ours, in its colour, laid out from the game's atlas as the art is")
check(tf.eval(OURS + ".glows[2].shown") and tf.eval(OURS + ".glows[2].alpha") == 0.4,
      "and the status glow, its alpha copied as the game pulses it")
tf.execute("PlayerFrame.PlayerFrameContainer.FrameFlash:Hide()")
run(tf, 0.1)
check(not tf.eval(GLOW + ".shown"), "the flash hidden by the game: ours too")
tf.execute("PlayerFrame.PlayerFrameContainer.AlternatePowerFrameTexture:Show()")
run(tf, 0.3)
check(not tf.eval(ST + ".player.shown") and tf.eval("PlayerFrame.PlayerFrameContainer.alpha") == 1,
      "a druid's extra mana bar, with its own frame art: the game's frame given back")
check(tf.eval("__ns.Bars.stateOf[PlayerFrame.healthbar].rested == nil")
      and tf.eval("__ns.Bars.Sight(PlayerFrame.healthbar)") == "shown",
      "its bars woken and drawn again as it is given back")
tf.execute("PlayerFrame.PlayerFrameContainer.AlternatePowerFrameTexture:Hide()")
run(tf, 0.3)
check(tf.eval(OURS + ".nameText.text") == tf.eval("PlayerName.text") and tf.eval(OURS + ".levelText.text") == "38",
      "the name and level are the game's")
check(tf.eval("(select(4, " + OURS + ".nameText:GetTextColor()))") == 1
      and tf.eval("(select(4, " + OURS + ".levelText:GetTextColor()))") == 1,
      "and show, though the game's are faded (a text's colour carries its alpha: copied whole, they drew invisible)")
# The PvP badge has a scale of its own (0.8), so it answers its place in its own units: 200 right of the frame's left
# and 10 below its top on the screen, 20 of its units (16 of the frame's) across.
tf.execute("""local icon = PlayerFrame.PlayerFrameContent.PlayerFrameContentMain.PvpBackgroundIcon
    icon.sx, icon.sy, icon.w, icon.h = 660 + 200, 1040 - 10, 20, 20
    icon:Show()
    PlayerPVPTimerText.text = '5 m'; PlayerPVPTimerText:Show()""")
run(tf, 0.3)
BADGE = "(function() for _, p in ipairs(" + ST + ".player.carried) do if p[1] == PlayerFrame.PlayerFrameContent.PlayerFrameContentMain.PvpBackgroundIcon then return p[2] end end end)()"
bx, by, bw = tf.eval(BADGE + ".points.CENTER.x"), tf.eval(BADGE + ".points.CENTER.y"), tf.eval(BADGE + ".w")
check(abs(bx - 208) < 0.01 and abs(by + 18) < 0.01 and abs(bw - 16) < 0.01,
      f"the PvP badge, drawn at 80% by the game, is carried to its own place and size, not off up and right "
      f"(seen in game) ({bx:.1f}, {by:.1f}, {bw:.1f} across)")
TIMER = "(function() for _, p in ipairs(" + ST + ".player.texts) do if p[1] == PlayerPVPTimerText then return p[2] end end end)()"
check(tf.eval(TIMER + ".text") == "5 m" and tf.eval(TIMER + ".points.RIGHT.rel == " + BADGE)
      and tf.eval("PlayerPVPTimerText.alpha") == 0,
      "and the PvP timer beside it, the game's faded (left at the game's place, it stood apart from the badge)")
# The hit numbers over the portrait, in what is faded with the main content: ours shows them as the game fades them.
HIT = "PlayerFrame.PlayerFrameContent.PlayerFrameContentMain.HitIndicator.HitText"
OURHIT = ST + ".player.hit[2]"
check(not tf.eval(OURHIT + ".shown"), "no hit number, none of ours")
tf.execute(f"__fire('UNIT_COMBAT', 'player', 'WOUND', 'CRITICAL', __secret(), 1); __hitText = __secret(); {HIT}:SetText(__hitText); {HIT}:SetTextColor(0, 1, 0);"
           f" {HIT}:SetAlpha(0.4); {HIT}:Show()")
run(tf, 0.05)
check(tf.eval(OURHIT + ".shown") and tf.eval(f"rawequal({OURHIT}.text, __hitText)")
      and abs(tf.eval(OURHIT + ":GetAlpha()") - 0.4) < 1e-9 and tf.eval(OURHIT + ".textHeight") == 45
      and tf.eval(f"(select(2, {OURHIT}:GetTextColor()))") == 1
      and tf.eval(f"{OURHIT}.points.CENTER.rel == {OURS}.portrait"),
      "a hit number (secret) shows over our portrait, in the game's colour and alpha, a crit's bigger, not grown with the ring")
tf.execute("__fire('UNIT_COMBAT', 'player', 'WOUND', '', __secret(), 1)")
run(tf, 0.05)
check(tf.eval(OURHIT + ".textHeight") == 30, "a plain hit's at the usual size")
tf.execute("__fire('UNIT_COMBAT', 'player', __secret(), __secret(), __secret(), 1)")
run(tf, 0.05)
check(tf.eval(OURHIT + ".textHeight") == 30
      and not any("rror" in m for m in chat(tf)), "a hit kept secret is at the usual size, without an error")
SIZE = lambda: tf.eval(OURHIT + ".textHeight")
sizes = {}
for action, flag, text in (("WOUND", "CRUSHING", None), ("WOUND", "GLANCING", None), ("WOUND", "ABSORB", "Absorb"),
                           ("WOUND", "ABSORB", None), ("WOUND", "BLOCK_REDUCED", None), ("BLOCK", "", "Block"),
                           ("IMMUNE", "", "Immune"), ("HEAL", "CRITICAL", None), ("DODGE", "", "Dodge")):
    tf.execute(f"__fire('UNIT_COMBAT', 'player', '{action}', '{flag}', __secret(), 1);"
               f" {HIT}:SetText({'__secret()' if text is None else repr(text)})")
    run(tf, 0.05)
    sizes[action, flag, text] = round(SIZE(), 2)
check(list(sizes.values()) == [45, 22.5, 22.5, 30, 30, 22.5, 15, 45, 30],
      f"every kind of hit at the game's size, a partly absorbed one's number at the usual ({list(sizes.values())})")
check(abs(tf.eval(OURHIT + ".points.CENTER.y") + tf.eval(OURS + ".tall.scale")) < 1e-6 and tf.eval(OURHIT + ".sub") == 7,
      "centred as the game's, over the icons round the portrait")
tf.execute(f"{HIT}:SetText(__secret())")
tf.execute(f"{HIT}:SetAlpha(1)")
run(tf, 0.05)
check(tf.eval(OURHIT + ":GetAlpha()") == 1, "and follows the game's fade each frame")
tf.execute(f"{HIT}:GetParent():Hide()")
run(tf, 0.05)
check(not tf.eval(OURHIT + ".shown"), "hidden with the game's (an addon hiding the numbers' frame)")
tf.execute(f"{HIT}:GetParent():Show(); {HIT}:Hide()")
check(not tf.eval(ST + ".target.shown") and tf.eval("TargetFrame.TargetFrameContainer.alpha") != 0,
      "the target's frame, at the game's heights, is left alone")
tf.execute("__settings.targetHealthHeight:SetValue(26)")
run(tf, 0.3)
check(tf.eval(ST + ".target.shown") and tf.eval(ST + ".target.f.health.h") == 26
      and tf.eval("TargetFrame.TargetFrameContainer.alpha") == 0 and tf.eval("TargetFrame.TargetFrameContent.TargetFrameContentMain.alpha") == 0,
      "the target's taller too: ours shows and the game's art and name are faded")
check(tf.eval(ST + ".target.f.points.BOTTOMLEFT.rel == TargetFrame"), "the target's grows upward too")
# Health Bar Text Forever: the game's bar text faded to alpha 0, its own on the bar, a side one on the game's LeftText,
# one hidden till the mouse is over the bar (alpha 0). Seen in game: the game's text back on ours, that addon's gone.
tf.execute("""local bar = TargetFrame.healthbar
    bar.TextString:SetText('3,040 / 3,040'); bar.TextString:Show(); bar.TextString:SetAlpha(0)
    __hbtf = bar:CreateFontString(nil, 'OVERLAY', 'TextStatusBarText')
    __hbtf:SetPoint('CENTER', bar, 'CENTER', 0, 0); __hbtf:SetFont('Fonts\\\\FRIZQT__.TTF', 8, ''); __hbtf:SetText('3,040 / 3,040')
    __hbtfPct = bar:CreateFontString(nil, 'OVERLAY', 'TextStatusBarText')
    __hbtfPct:SetPoint('LEFT', bar.TextString, 'LEFT', 0, 0); __hbtfPct:SetText('100%'); __hbtfPct:SetAlpha(0)""")
run(tf, 1.1)  # new texts are looked for once a second (TallFrames.OtherTexts)
OTHERS = ST + ".target.others"
check(tf.eval(ST + ".target.f.health.text.alpha") == 0, "the game's bar text faded by another addon: our copy of it too")
check(tf.eval(OTHERS + "[__hbtf].text") == "3,040 / 3,040" and tf.eval(OTHERS + "[__hbtf].shown")
      and tf.eval(OTHERS + "[__hbtf].alpha") == 1 and tf.eval(OTHERS + "[__hbtf].fontSize") == 8
      and tf.eval(OTHERS + "[__hbtf].points.CENTER.rel == " + ST + ".target.f.health"),
      "another addon's text on the game's bar (Health Bar Text Forever's) is copied onto ours, in its own size")
check(tf.eval(OTHERS + "[__hbtfPct].points.LEFT.rel == " + ST + ".target.f.health.text")
      and tf.eval(OTHERS + "[__hbtfPct].alpha") == 0,
      "one hung on the game's text hangs on our copy of it, and one it hides (till the mouse is over) stays hidden")
tf.execute("__hbtfPct:SetAlpha(1)")
run(tf, 0.3)
check(tf.eval(OTHERS + "[__hbtfPct].alpha") == 1, "shown again with theirs")
# Status Text "Both": the game's percentage on the left of the bar and its value on the right, its centre text hidden.
tf.execute("""local bar = PlayerFrame.healthbar
    bar.TextString:Hide(); bar.LeftText:SetText('100%'); bar.LeftText:Show()
    bar.RightText:SetText('2,199'); bar.RightText:Show()""")
run(tf, 0.3)
OURH = ST + ".player.f.health"
check(tf.eval(f"{OURH}.left.text") == "100%" and tf.eval(f"{OURH}.left.points.LEFT ~= nil")
      and tf.eval(f"{OURH}.right.text") == "2,199" and tf.eval(f"{OURH}.right.points.RIGHT ~= nil")
      and not tf.eval(f"{OURH}.text.shown"),
      "Status Text Both on a taller bar: the percentage on the left, the value on the right, no centre text")
# Seen in game: both side texts over each other in the middle, as if their places could not be read. Unreadable, each
# goes to its own side.
tf.execute("""__placeSrc = UIParent:CreateFontString(nil, 'OVERLAY')
    function __placeSrc:GetPoint() return __secret('LEFT'), nil, __secret('LEFT'), __secret(2), __secret(0) end
    __placeL = UIParent:CreateFontString(nil, 'OVERLAY'); __placeR = UIParent:CreateFontString(nil, 'OVERLAY')
    __ns.TallFrames.PlaceText(__placeSrc, __placeL, UIParent, 'left')
    __ns.TallFrames.PlaceText(__placeSrc, __placeR, UIParent, 'right')""")
check(tf.eval("__placeL.points.LEFT ~= nil and __placeL.points.LEFT.x == 2")
      and tf.eval("__placeR.points.RIGHT ~= nil and __placeR.points.RIGHT.x == -2"),
      "a side text whose place is secret goes to its own side of our bar, not the middle")
# Reported by players: grey bars after setting a Bar Height. Game Colour (the default) took our bar's own untinted white.
FILL = "string.format('%.2f %.2f %.2f', unpack(__ns.Bars.stateOf[{}].liquid.theme.fillB))"
check(tf.eval(FILL.format(ST + ".player.f.health")) == tf.eval(FILL.format("PlayerFrame.healthbar"))
      and tf.eval(FILL.format(ST + ".player.f.power")) != "1.00 1.00 1.00",
      "with Game Colour a taller frame's liquid takes the game's colours, as at the game's heights, not a white one")
# Asked for: Edit Mode's box round the taller frame, not the game's smaller one. Still anchored to the game's frame by
# TOPLEFT then BOTTOMRIGHT (Edit Mode reads GetPoint(1) and (2) as offsets from it to snap and clamp), widened to ours.
BOX = "(function(f) local t = {{}} for i = 1, f.Selection:GetNumPoints() do local p, rel, rp, x, y = f.Selection:GetPoint(i) " \
      "t[#t + 1] = string.format('%s %s %s %.2f %.2f', p, tostring(rel == f), rp, x, y) end return table.concat(t, ', ') end)({})"
check(tf.eval(BOX.format("TargetFrame")) == "TOPLEFT true TOPLEFT 20.00 -10.00, BOTTOMRIGHT true BOTTOMRIGHT -20.00 18.00",
      "the target's Edit Mode box grows up with it (6 taller), still anchored to the game's frame")
check(tf.eval(BOX.format("FocusFrame")) == "TOPLEFT true TOPLEFT 20.00 -16.00, BOTTOMRIGHT true BOTTOMRIGHT -20.00 18.00",
      "a frame at the game's heights keeps the game's box")
tf.execute("TargetFrame.buffsOnTop = true")
run(tf, 0.3)
check(tf.eval(ST + ".target.f.points.TOPLEFT.rel == TargetFrame") and tf.eval(ST + ".target.f.points.BOTTOMLEFT") is None,
      "with Buffs on Top (the game puts the target's auras above its art) it grows down instead, clear of them")
check(tf.eval(BOX.format("TargetFrame")) == "TOPLEFT true TOPLEFT 20.00 -16.00, BOTTOMRIGHT true BOTTOMRIGHT -20.00 12.00",
      "and its Edit Mode box grows down with it")
tf.execute("TargetFrame.buffsOnTop = false")
run(tf, 0.3)
check(tf.eval(ST + ".target.f.points.BOTTOMLEFT.rel == TargetFrame"), "and up again without")
# The box given back: at the game's heights, left for after combat, and the game's own read again when it anchors anew.
eb = session("{ setupDone = true, petHealthHeight = 21, petPowerHeight = 7 }")
run(eb, 0.5)
check(eb.eval(BOX.format("PetFrame")) == "TOPLEFT true TOPLEFT -8.10 -1.60, BOTTOMRIGHT true BOTTOMRIGHT -4.00 -5.40",
      "the pet's Edit Mode box grows down with it (10 taller) and takes in its grown ring")
eb.execute("__combat = true; __settings.petHealthHeight:SetValue(11)")
run(eb, 0.5)
check(eb.eval(BOX.format("PetFrame")) == "TOPLEFT true TOPLEFT -8.10 -1.60, BOTTOMRIGHT true BOTTOMRIGHT -4.00 -5.40",
      "back at the game's heights in combat, the box is left as it is")
eb.execute("__combat = false; __fire('PLAYER_REGEN_ENABLED')")
check(eb.eval(BOX.format("PetFrame")) == "TOPLEFT true TOPLEFT 4.00 -3.00, BOTTOMRIGHT true BOTTOMRIGHT -4.00 6.00",
      "and given back exactly as the game had it once combat ends")
eb.execute("PetFrame.Selection:ClearAllPoints(); PetFrame.Selection:SetPoint('TOPLEFT', PetFrame, 'TOPLEFT', 2, -1);"
           " PetFrame.Selection:SetPoint('BOTTOMRIGHT', PetFrame, 'BOTTOMRIGHT', -2, 4); __settings.petHealthHeight:SetValue(21)")
run(eb, 1.5)
check(eb.eval(BOX.format("PetFrame")) == "TOPLEFT true TOPLEFT -8.10 -1.00, BOTTOMRIGHT true BOTTOMRIGHT -2.00 -6.00",
      "taller again, the box is widened from the game's own insets as they are now")
eb.execute("PetFrame.Selection:ClearAllPoints(); PetFrame.Selection:SetPoint('TOPLEFT', PetFrame, 'TOPLEFT', 4, -3);"
           " PetFrame.Selection:SetPoint('BOTTOMRIGHT', PetFrame, 'BOTTOMRIGHT', -4, 6)")
run(eb, 1.5)
check(eb.eval(BOX.format("PetFrame")) == "TOPLEFT true TOPLEFT -8.10 -1.60, BOTTOMRIGHT true BOTTOMRIGHT -4.00 -5.40",
      "the game anchoring its box anew while ours shows (as at login): widened again within a second")
eb.execute("__settings.petHealthHeight:SetValue(11)")
run(eb, 0.5)
check(eb.eval(BOX.format("PetFrame")) == "TOPLEFT true TOPLEFT 4.00 -3.00, BOTTOMRIGHT true BOTTOMRIGHT -4.00 6.00",
      "and that one given back")
check(not any("rror" in m for m in chat(eb)), "no errors")
check(tf.eval("#" + ST + ".target.carried") >= 2
      and tf.eval("TargetFrame.TargetFrameContent.TargetFrameContentContextual.HighLevelTexture.alpha") == 0,
      "the icons round the portrait (the high level skull, the elite dragon) are carried to ours")
# Seen in game: on a companion pet the game hides the target's level circle (CheckBattlePet), ours was left showing.
CIRCLE = "TargetFrame.TargetFrameContent.TargetFrameContentMain.LevelBackgroundCircle"
tf.execute(CIRCLE + ":Hide()")
run(tf, 0.3)
hidden = tf.eval(ST + ".target.f.circle.shown")
tf.execute(CIRCLE + ":Show()")
run(tf, 0.3)
check(hidden is False and tf.eval(ST + ".target.f.circle.shown") is True,
      "the target's level circle on ours hides and shows as the game's does (hidden on a battle pet)")
# The combo points round the target's portrait (ComboFrame.lua): seen in game left round the game's smaller ring.
cp = session("{ setupDone = true, targetHealthHeight = 40, targetPowerHeight = 20 }", """
    ComboFrame = CreateFrame("Frame", "ComboFrame", TargetFrame)
    ComboFrame:SetFrameLevel(500)
    ComboFrame:SetPoint("CENTER", TargetFrame.TargetFrameContainer.Portrait, "CENTER", 2, 2)
    ComboFrame.ComboPoints = {}
    for i = 1, 5 do
        local p = CreateFrame("Frame", nil, ComboFrame, "RogueComboPointTemplate")
        local a = math.rad(-10 + (i - 1) * 21)
        p:Setup()
        p:SetScale(0.6)
        p:SetPoint("CENTER", ComboFrame, "CENTER", math.cos(a) * 66, math.sin(a) * 66)
        p:SetActiveNoAnimation(false)
        ComboFrame.ComboPoints[i] = p
    end
    ComboFrame:Hide()
    function __cp(i) return __ns.TallFrames.State().target.combo.points[i].ours end""")
run(cp, 0.5)
CB = ST + ".target.combo"
check(cp.eval(CB + " ~= nil") and not cp.eval(CB + ".host.shown"), "no combo points, none of ours")
cp.execute("""ComboFrame:SetAlpha(0.5); ComboFrame:Show()
    ComboFrame.ComboPoints[5].unchargedEmptyToUnchargedFull.playing = true; ComboFrame.ComboPoints[5]:SetActive(true)""")
run(cp, 0.3)
scale = cp.eval(ST + ".target.f.tall.scale")
check(scale > 1.05 and cp.eval(CB + ".host.points.CENTER.rel == " + ST + ".target.f.portrait")
      and abs(cp.eval(CB + ".host.points.CENTER.x") - 2 * scale) < 1e-6
      and all(abs(cp.eval(f"__cp({i}).scale") - 0.6 * scale) < 1e-6
              and cp.eval(f"__cp({i}).points.CENTER.x == ComboFrame.ComboPoints[{i}].points.CENTER.x")
              for i in range(1, 6)),
      f"a taller target's combo points go round our ring, grown with it ({scale:.2f})")
check(all(cp.eval(f"ComboFrame.ComboPoints[{i}].alpha") == 0 for i in range(1, 6)) and cp.eval("ComboFrame.alpha") == 0.5,
      "the game's dots faded, not their frame, which fades itself in")
check(cp.eval("__cp(5).isFull") is True and cp.eval("__cp(5).how") == "animated" and cp.eval("__cp(4).isFull") is False
      and cp.eval(CB + ".host.alpha") == 0.5, "lit as the game's are, with its animation, and fading in with them")
cp.execute("ComboFrame.ComboPoints[4]:SetActiveNoAnimation(true)")
run(cp, 0.1)
check(cp.eval("__cp(4).isFull") is True and cp.eval("__cp(4).how") == "at once", "a new target's points change at once")
cp.execute("ComboFrame.ComboPoints[3].isFull = __secret(true)")
run(cp, 0.1)
check(cp.eval("issecretvalue(__cp(3).IconUncharged.alpha)") and cp.eval(CB + ".err") is None,
      "a secret one is handed on, never compared")
cp.execute("ComboFrame.ComboPoints[3].isFull = false; ComboFrame:ClearAllPoints();"
           " ComboFrame:SetPoint('CENTER', UIParent, 'CENTER', 0, 0)")
run(cp, 0.3)
check(not cp.eval(CB + ".host.shown") and cp.eval("ComboFrame.ComboPoints[1].alpha") == 1,
      "points another addon has moved off the portrait are left alone")
cp.execute("ComboFrame:ClearAllPoints();"
           " ComboFrame:SetPoint('CENTER', TargetFrame.TargetFrameContainer.Portrait, 'CENTER', 2, 2)")
run(cp, 0.3)
check(cp.eval(CB + ".host.shown") and cp.eval("ComboFrame.ComboPoints[1].alpha") == 0, "and taken again back on it")
cp.execute("__settings.targetHealthHeight:SetValue(20); __settings.targetPowerHeight:SetValue(10)")
run(cp, 0.5)
check(all(cp.eval(f"ComboFrame.ComboPoints[{i}].alpha") == 1 for i in range(1, 6)),
      "back at the game's heights, the game's dots are given back")
check(not any("rror" in m for m in chat(cp)), "no errors")
# The editor's target shows a rogue's, through its scenes and on a taller frame.
ce = session("{ setupDone = true }", "__player.class = 'ROGUE'")
ce.execute("SlashCmdList.SMOOTHANIMATEDBARS('')")
EC = "__ns.Editor.State().ui.examples.frames.target.combo"
lit = lambda: [bool(ce.eval(f"{EC}.points[{i}].isFull")) for i in range(1, 6)]
check(ce.eval(EC + " ~= nil") and not ce.eval(EC + ".host.shown"), "a rogue's editor: combo points on the target, none lit to start with")
ce.execute("__ns.Editor.State().ui.examples.frames.speed = 1")
run(ce, 1.4)
check(ce.eval(EC + ".host.shown") and lit() == [False] * 4 + [True], "the fight builds them up, the top dot lit first")
run(ce, 2.0)
check(lit() == [True] * 5, "to five")
run(ce, 1.0)
check(not ce.eval(EC + ".host.shown"), "and the finisher spends them")
ce.execute("__ns.Editor.State().ui.examples.frames:SetScene('damage')")
check(lit() == [False, False, True, True, True] and ce.eval(EC + ".host.shown"), "shown in the other scenes too")
before = ce.eval(EC + ".points[1].scale")
ce.execute("__settings.targetHealthHeight:SetValue(40); __settings.targetPowerHeight:SetValue(20)")
run(ce, 0.2)
grown = ce.eval("__ns.Editor.State().ui.examples.frames.target.tall.scale")
check(abs(before - 0.6) < 1e-6 and grown > 1.05 and abs(ce.eval(EC + ".points[1].scale") - 0.6 * grown) < 1e-6
      and abs(ce.eval(EC + ".host.points.CENTER.x") - 2 * grown) < 1e-6, "round the ring of a taller target, grown with it")
ce.execute("__settings.targetHealth:SetValue(false); __settings.targetPower:SetValue(false);"
           " __ns.Editor.State().ui.examples.frames:SetScene('damage')")
check(not ce.eval(EC + ".host.shown"), "a target that is off rests without them")
check(not any("rror" in m for m in chat(ce)), "no errors")
co = session("{ setupDone = true }")
co.execute("SlashCmdList.SMOOTHANIMATEDBARS('')")
check(co.eval(EC + " == nil"), "other classes have none there")
tf.execute("PlayerFrame.unit = 'vehicle'")
run(tf, 0.3)
check(not tf.eval(ST + ".player.shown") and tf.eval("PlayerFrame.PlayerFrameContent.PlayerFrameContentMain.alpha") == 1
      and tf.eval("PlayerFrame.PlayerFrameContainer.alpha") == 1
      and not tf.eval("SmoothAnimatedBars.HasBar(" + OURS + ".health)"),
      "in a vehicle the game's frame is given back whole")
tf.execute("PlayerFrame.unit = 'player'")
run(tf, 0.3)
check(tf.eval(ST + ".player.shown") and tf.eval("SmoothAnimatedBars.HasBar(" + OURS + ".health)"), "and taken again after")
tf.execute("__settings.playerHealthHeight:SetValue(20); __settings.playerPowerHeight:SetValue(10)")
run(tf, 0.5)
check(not tf.eval(ST + ".player.shown") and not tf.eval(OURS + ".shown") and tf.eval("PlayerFrame.PlayerFrameContent.PlayerFrameContentMain.alpha") == 1
      and tf.eval("PlayerFrame.PlayerFrameContainer.alpha") == 1
      and tf.eval("(select(2, __liquid(PlayerFrame.healthbar)))") > 0,
      "back at the game's heights: ours hidden, the game's frame whole again, its own liquid back")
check(not any("rror" in m for m in chat(tf)), "no errors")

# The focus (the target's template and measurements), the pet and the targets of target (the small frames' art).
sf = session("{ setupDone = true, focusHealthHeight = 28, petHealthHeight = 17, petPowerHeight = 9, "
             "totHealthHeight = 15 }")
run(sf, 0.5)
check(sf.eval(ST + ".focus.shown") and sf.eval(ST + ".focus.f.points.BOTTOMLEFT.rel == FocusFrame")
      and sf.eval(ST + ".focus.f.health.h") == 28 and sf.eval("FocusFrame.TargetFrameContainer.alpha") == 0
      and sf.eval("SmoothAnimatedBars.HasBar(" + ST + ".focus.f.health)"),
      "the focus takes the target's frame of ours, on FocusFrame, its bars handed over")
check(not sf.eval(ST + ".target.shown") and not sf.eval(ST + ".player.shown"), "and only the frames asked for")
check(sf.eval(ST + ".pet.shown") and sf.eval(ST + ".pet.f.points.TOPLEFT.rel == PetFrame")
      and sf.eval(ST + ".pet.f.health.h") == 17 and sf.eval(ST + ".pet.f.power.h") == 9
      and sf.eval(ST + ".pet.f.h") == 49 + 6 + 2 and sf.eval(ST + ".pet.f.tall ~= nil"),
      "the pet's in the small frames' art, from the game's 11 and 7, growing down from under the player frame")
check(sf.eval("PetFrameTexture.alpha") == 0 and sf.eval("PetFrameHealthBar.alpha") == 0 and sf.eval("PetName.alpha") == 0
      and sf.eval(ST + ".pet.f.nameText.text") == "Wolf"
      and sf.eval("(select(2, __liquid(" + ST + ".pet.f.health)))") > 0,
      "the pet's art, bars and name faded, its name copied, the liquid in its taller bar")
PETHIT = ST + ".pet.hit[2]"
sf.execute("__fire('UNIT_COMBAT', 'pet', 'WOUND', 'CRITICAL', __secret(), 1); PetHitIndicator:SetText(__secret());"
           " PetHitIndicator:SetAlpha(0.7); PetHitIndicator:Show()")
run(sf, 0.2)
check(sf.eval(PETHIT + ".shown") and abs(sf.eval(PETHIT + ":GetAlpha()") - 0.7) < 1e-9
      and sf.eval(PETHIT + ".textHeight") == 45
      and sf.eval(PETHIT + ".points.TOPLEFT.rel == " + ST + ".pet.f.portrait"),
      "the pet's hit numbers from its portrait's corner, as the game's")
check(sf.eval("PetHitIndicator:GetParent().alpha") == 0 and sf.eval("PetHitIndicator:GetAlpha()") == 0.7
      and sf.eval("PetFrame.alpha") != 0,
      "the game's hidden with the frame they share with the name, their own alpha the game's")
sf.execute("PetHitIndicator:Hide()")
check(sf.eval(ST + ".tot.shown") and sf.eval(ST + ".focustot.shown") and sf.eval(ST + ".tot.f.health.h") == 15
      and sf.eval(ST + ".focustot.f.points.TOPLEFT.rel == FocusFrameToT")
      and sf.eval("TargetFrameToT.FrameTexture.alpha") == 0,
      "both targets of target follow the one setting")
# The target of target's portrait follows its unit: no portrait event comes when the target picks a new target.
sf.execute("""__portraits = {}
    local set = SetPortraitTexture
    SetPortraitTexture = function(tex, unit) __portraits[#__portraits + 1] = unit; return set(tex, unit) end""")
sf.execute("__fire('UNIT_TARGET', 'target')")
check("targettarget" in list(sf.eval("__portraits").values()),
      "the target picking a new target redraws the target of target's portrait (seen in game: the one before's face)")
sf.execute("__portraits = {}; __fire('PLAYER_FOCUS_CHANGED')")
check("focustarget" in list(sf.eval("__portraits").values()), "and a new focus the focus's target of target's")
sf.execute("__portraits = {}; TargetFrameToT.Name.text = 'Someone Else'")
run(sf, 0.2)
check("targettarget" in list(sf.eval("__portraits").values()), "and a new name on the game's frame, whatever was missed")
sf.execute("__settings.petHealthHeight:SetValue(11); __settings.petPowerHeight:SetValue(7)")
run(sf, 0.3)
check(not sf.eval(ST + ".pet.shown") and sf.eval("PetFrameTexture.alpha") == 1 and sf.eval("PetFrameHealthBar.alpha") == 1,
      "the pet back at the game's 11 and 7: the game's frame whole again")
sf.execute("__ns.Editor.Open('pet')")
PET = "__ns.Editor.State().ui"
check(sf.eval(PET + ".pages.pet.sliders.petHealthHeight.slider:GetValue()") == 11
      and sf.eval(PET + ".examples.pet.h") == 49,
      "the Pet page's sliders start at the game's 11 and 7, its example in the small frames' own art")
sf.execute(PET + ".pages.pet.sliders.petHealthHeight.slider:SetValue(19)")
run(sf, 0.2)
check(sf.eval(PET + ".examples.pet.h") == 57 and sf.eval(ST + ".pet.shown"),
      "sliding it lays out the example and the real pet frame alike")
check(not any("rror" in m for m in chat(sf)), "no errors")

# The party: its members' pooled buttons, each with a frame of ours while it is in use.
pf = session("{ setupDone = true, partyHealthHeight = 16, partyPowerHeight = 9 }")
pf.execute("""
    for i = 1, 2 do PartyFrame['MemberFrame' .. i]:Show() end
    PartyFrame.MemberFrame3.unit, PartyFrame.MemberFrame4.unit = nil, nil
    function __partyState(gf) return __ns.TallFrames.State().party[gf] end
""")
run(pf, 0.5)
M1, M2 = "PartyFrame.MemberFrame1", "PartyFrame.MemberFrame2"
check(pf.eval(f"__partyState({M1}).shown") and pf.eval(f"__partyState({M2}).shown")
      and not pf.eval(f"__partyState(PartyFrame.MemberFrame3).shown"),
      "each party member in the game's frames gets a frame of ours; an empty slot does not")
S1 = f"__partyState({M1}).f"
check(pf.eval(S1 + ".points.TOPLEFT.rel == " + M1) and pf.eval(S1 + ".health.h") == 16 and pf.eval(S1 + ".power.h") == 9
      and pf.eval(S1 + ".h") == 53 + 6 + 2,
      "growing down from the member's top, its bars as tall as asked from the game's 10 and 7")
check(pf.eval("SmoothAnimatedBars.HasBar(" + S1 + ".health)") and pf.eval("(select(2, __liquid(" + S1 + ".health)))") > 0
      and pf.eval(M1 + ".Texture.alpha") == 0 and pf.eval(M1 + ".HealthBarContainer.alpha") == 0
      and pf.eval(M1 + ".Name.alpha") == 0 and pf.eval(S1 + ".nameText.text") == "Member1",
      "its bars handed to the liquid, the game's art, bars and name faded, the name copied")
check(pf.eval(f"__partyState({M1}).unit") == "party1", "for the member's own unit")
# The game hands its buttons between places: the second button now shows party3.
pf.execute(M2 + ".unit = 'party3'")
run(pf, 0.3)
check(pf.eval(f"__partyState({M2}).unit") == "party3" and pf.eval(f"__partyState({M2}).shown"),
      "a button handed to another member follows its new unit")
pf.execute(M1 + ".VehicleTexture:Show()")
run(pf, 0.3)
check(not pf.eval(f"__partyState({M1}).shown") and pf.eval(M1 + ".Texture.alpha") == 1
      and pf.eval(M1 + ".HealthBarContainer.alpha") == 1, "a member in a vehicle gets the game's frame back")
pf.execute(M1 + ".VehicleTexture:Hide(); " + M2 + ".unit = nil")
run(pf, 0.3)
check(pf.eval(f"__partyState({M1}).shown") and not pf.eval(f"__partyState({M2}).shown")
      and pf.eval(M2 + ".Texture.alpha") == 1, "and a button left empty gives its frame back")
pf.execute("__ns.Editor.Open('party')")
ED = "__ns.Editor.State().ui"
check(pf.eval(ED + ".pages.party.sliders.partyHealthHeight.slider.max") == 18
      and pf.eval(ED + ".pages.party.sliders.partyPowerHeight.slider.max") == 11,
      "the Party page's sliders keep within the game's 10 between members (+8 and +4)")
check(pf.eval(ED + ".examples.party.members[1].health.h") == 16 and pf.eval(ED + ".examples.party.h") == 4 * 61 + 3 * 4,
      "the stacked example's members are as tall, the stack laid out again round them")
check(pf.eval(ED + ".examples.party:GetScale()") < 1, "and drawn smaller to stay on the screen")
check(pf.eval("__ns.HealMarker.State() ~= nil and select(4, __ns.HealMarker.State())[" + S1 + ".health] ~= nil")
      and pf.eval("select(4, __ns.HealMarker.State())[" + S1 + ".health].party")
      and pf.eval(S1 + ".health.unit") == "party1",
      "a taller member's health bar gets the party heal marker, for the member on it")
check(not any("rror" in m for m in chat(pf)), "no errors")

# What the game draws on its bars, faded with them: heal predictions, absorbs, the shield and Weakened Soul.
ab = session("{ setupDone = true, playerHealthHeight = 30, playerPowerHeight = 14, petHealthHeight = 15 }",
             "__player.class = 'PRIEST'")
ab.execute("__spells[17] = { 'Power Word: Shield', 'Draws on the soul of the party member to shield them.' }")
run(ab, 0.5)
OH, GH = ST + ".player.f.health", "PlayerFrame.healthbar"
for key in ("MyHealPredictionBar", "OtherHealPredictionBar", "HealAbsorbBar", "TotalAbsorbBar"):
    check(ab.eval(f"{OH}.{key} ~= nil and {OH}.{key}.Fill ~= nil and not {OH}.{key}.shown"),
          f"our taller health bar has a copy of the game's {key}, hidden while the game's is")
check(ab.eval(ST + ".player.f.power.ManaCostPredictionBar ~= nil") and ab.eval(OH + ".OverAbsorbGlow ~= nil")
      and ab.eval(OH + ".OverHealAbsorbGlow ~= nil"),
      "and of the mana cost prediction on its power bar and the glows at the health bar's ends")
check(ab.eval(ST + ".pet.f.health.MyHealPredictionBar ~= nil"),
      "the pet's, which the game keeps on the frame only (global names), are found there")
ab.execute(GH + ".TotalAbsorbBar:Show(); " + GH + ".OverAbsorbGlow:Show()")
run(ab, 0.2)
SEG = OH + ".TotalAbsorbBar"
check(ab.eval(SEG + ".shown") and ab.eval(SEG + ".Fill.atlas") == "UI-HUD-UnitFrame-Player-PortraitOn-Bar-Health-Status",
      "the game showing its absorb: ours shows, with the game's fill")
check(ab.eval(SEG + ".box.points.TOPLEFT.rel == " + GH + ".TotalAbsorbBar.FillMask")
      and ab.eval(SEG + ".box.points.BOTTOMRIGHT.rel == " + GH + ".TotalAbsorbBar.FillMask")
      and ab.eval(SEG + ".box.points.TOPLEFT.y - " + SEG + ".box.points.BOTTOMRIGHT.y") == 30,
      "laid on the game's own mask (as wide and as far along as the game makes it from the secret amount), "
      "our bar's height")
check(ab.eval(SEG + ".Fill.masks ~= nil and #" + SEG + ".Fill.masks") == 2
      and ab.eval(SEG + ".TiledFillOverlay.file") == 5003 and ab.eval(SEG + ".TiledFillOverlay.horizTile"),
      "its fill cut to that stretch and to the bar's slot, its lines tiled by their own size")
check(ab.eval(OH + ".OverAbsorbGlow:GetParent().shown") and ab.eval(OH + ".OverAbsorbGlow.blend") == "ADD"
      and ab.eval(OH + ".OverAbsorbGlow.points.TOPLEFT.rel == " + OH),
      "the over-absorb glow shows at our bar's end, added light as the game's")
ab.execute(GH + ".TotalAbsorbBar:Hide(); " + GH + ".OverAbsorbGlow:Hide(); "
           + GH + ".MyHealPredictionBar.shown = __secret(true)")
run(ab, 0.2)
check(not ab.eval(SEG + ".shown") and not ab.eval(OH + ".OverAbsorbGlow:GetParent().shown"), "hidden again with the game's")
check(ab.eval(OH + ".MyHealPredictionBar.shown") and ab.eval("issecretvalue(" + OH + ".MyHealPredictionBar.alpha)"),
      "a segment whose shown state is secret: ours shows, faded by it")
check(ab.eval("select(3, __ns.HealMarker.State())[" + OH + "] ~= nil")
      and ab.eval("select(3, __ns.HealMarker.State())[" + OH + "].others")
      and not ab.eval("select(3, __ns.HealMarker.State())[" + OH + "].spec.external"),
      "our health bar gets the player's heal marker as the game frame's has it, others' heals too, not as another "
      "addon's bar")
check(ab.eval(OH + ".OverAbsorbGlow.masks ~= nil and " + OH + ".OverAbsorbGlow.masks[1] == " + OH + ".HealthBarMask"),
      "the glows are cut by the bar's slot, as the game's are (most of one lies past the bar's end, over the art)")
# Others' heals on the taller bar: the marker takes them over from our copy of the game's bar for them.
ab.execute(GH + ".MyHealPredictionBar.shown = false; __incoming.player = { others = 90 }; "
           + GH + ".OtherHealPredictionBar:Show(); __fire('UNIT_HEAL_PREDICTION', 'player')")
run(ab, 0.3)
TM = "select(3, __ns.HealMarker.State())[" + OH + "]"
check(ab.eval(TM + ".others.pool.shown") and ab.eval(OH + ".OtherHealPredictionBar.Fill.alpha") == 0,
      "others' heals on the taller bar: the marker's liquid shows, our copy of the game's bar for them hidden")
ab.execute(GH + ".OtherHealPredictionBar.shown = __secret(true); __fire('UNIT_HEAL_PREDICTION', 'player')")
run(ab, 0.3)
check(ab.eval("issecretvalue(" + TM + ".others.pool.alpha)"),
      "the game's answer secret: the marker fades by it, asked of the game's bar (our copy can only fade by it)")
ab.execute(GH + ".OtherHealPredictionBar.shown = false; __incoming.player = nil; __fire('UNIT_HEAL_PREDICTION', 'player')")
run(ab, 1)
check(not ab.eval(TM + ".others.pool.shown"), "and goes when the game's bar does")
# The shield and Weakened Soul follow the frame drawn in the game's place.
ab.execute("__absorb.whole = 60; " + GH + ".TotalAbsorbBar:Show()")
run(ab, 0.3)
SHL = "__ns.Shield.State()"
check(ab.eval(SHL + ".bar == " + OH) and ab.eval(SHL + ".clip.shown") and ab.eval(SHL + ".source == " + GH),
      "a shield going up, as the game's absorb display says: drawn on our taller bar")
check(ab.eval(SEG + ".Fill.alpha") == 0 and ab.eval(SEG + ".TiledFillOverlay.alpha") == 0,
      "and the copy of the game's absorb hidden under it, as the game's is on its own bar")
check(not ab.eval("__ns.Shield.State() == nil") and ab.eval("__ns.Soul.State().bar == " + OH), "Weakened Soul too")
ab.execute("__settings.playerHealthHeight:SetValue(20); __settings.playerPowerHeight:SetValue(10)")
run(ab, 0.5)
check(ab.eval(SHL + ".bar == " + GH) and ab.eval(SHL + ".clip.shown") and ab.eval("__ns.Soul.State().bar == " + GH),
      "back at the game's heights, the shield and Weakened Soul go back to the game's bar, still up")
check(not any("rror" in m for m in chat(ab)), "no errors")

print("== saved settings")
lua3 = session("{ setupDone = true, playerPower = false, healthColor = 'gone', waves = false }")
run(lua3, 0.5)
check(lua3.eval("(select(2, __liquid(PlayerFrame.manabar)))") == 0 and lua3.eval("PlayerFrame.manabar.fill.alpha") == 1,
      "a bar switched off stays off after a reload")
check(lua3.eval("__ns.Core.db.healthColor") == "game" and lua3.eval("__ns.Core.db.waves") is False
      and lua3.eval("__ns.Core.db.sparkles") is True, "an unknown theme falls back to the game colour; defaults fill gaps")
lua4 = session(setup="PlayerFrame = nil; TargetFrame = nil")
check(any("Could not find 4" in m for m in chat(lua4)), "missing unit frames are reported, not an error")

print("== profiles: account-wide, or a character's own")
# Saved by an earlier version: every setting flat in the saved table, shared by the whole account.
pf = session("{ setupDone = true, whatsNewSeen = '1.0.0', healthColor = 'fire', waves = false, "
             "effects = { playerHealth = { bubbles = false } } }")
DB, MINE = "SmoothAnimatedBarsDB", "SmoothAnimatedBarsDB.profiles['Testchar - Mockrealm']"
check(pf.eval("__ns.Core.ProfileKey()") == "Testchar - Mockrealm", "a character is keyed 'Name - Realm'")
check(pf.eval(DB + ".global.healthColor") == "fire" and pf.eval(DB + ".global.waves") is False
      and pf.eval(DB + ".global.effects.playerHealth.bubbles") is False
      and pf.eval(DB + ".healthColor") is None and pf.eval(DB + ".effects") is None,
      "an earlier version's settings become the account-wide settings")
check(pf.eval(DB + ".setupDone") is True and pf.eval(DB + ".whatsNewSeen") == "1.0.0",
      "the account's own state (setup done, changelog seen) stays where it was")
check(pf.eval("__ns.Core.UsesGlobal()") and pf.eval("__ns.Core.db == " + DB + ".global") and pf.eval(MINE) is None,
      "every character uses the account-wide settings by default, as before: nothing of its own is made")
run(pf, 0.3)
r, g, b = pf.eval("__tint(PlayerFrame.healthbar)")
check(r > g and r > b and pf.eval("__settings.healthColor:GetValue()") == "fire",
      f"the bars and the game's registered settings show them (Fire: {r:.2f}, {g:.2f}, {b:.2f})")
pf.execute("__ns.Core.SetUseGlobal(false)")
check(not pf.eval("__ns.Core.UsesGlobal()") and pf.eval(DB + ".ownSettings['Testchar - Mockrealm']") is True
      and pf.eval("__ns.Core.db == " + MINE) and pf.eval(MINE + ".healthColor") == "fire"
      and pf.eval(MINE + ".effects.playerHealth.bubbles") is False
      and pf.eval(MINE + ".effects ~= " + DB + ".global.effects"),
      "unticking gives the character its own settings, starting as a copy of the account-wide ones")
pf.execute("__ns.Core.SetSetting('healthColor', 'frost'); __ns.Core.SetSetting('externalBars', false)")
check(pf.eval(MINE + ".healthColor") == "frost" and pf.eval(DB + ".global.healthColor") == "fire"
      and pf.eval("__settings.healthColor:GetValue()") == "frost",
      "a change is then this character's alone; the game's registered setting reads this character's")
fired = []
pf.globals()["__onExternal"] = lambda event, on: fired.append((event, on))
pf.execute("SmoothAnimatedBars.RegisterCallback(function(e, on) __onExternal(e, on) end)")
pf.execute("__ns.Core.SetUseGlobal(true)")
run(pf, 0.3)
r, g, b = pf.eval("__tint(PlayerFrame.healthbar)")
check(pf.eval("__ns.Core.UsesGlobal()") and pf.eval("__ns.Core.db == " + DB + ".global")
      and pf.eval(DB + ".ownSettings['Testchar - Mockrealm']") is None
      and pf.eval("__settings.healthColor:GetValue()") == "fire" and r > b,
      f"ticking it again: the account-wide settings in use at once, on the bars too ({r:.2f}, {g:.2f}, {b:.2f})")
check(fired == [("enabled", True)], f"other addons hear their bars came back with the switch ({fired})")
pf.execute("__ns.Core.SetSetting('waves', true)")
check(pf.eval(DB + ".global.waves") is True and pf.eval(MINE + ".waves") is False,
      "a change then goes to the account-wide settings, the character's own kept")
pf.execute("__ns.Core.SetUseGlobal(false)")
check(pf.eval("__ns.Core.db.healthColor") == "frost" and pf.eval("__ns.Core.db.waves") is False
      and pf.eval("__ns.Core.db == " + MINE), "unticking once more gives its own back, as they were")

# An account with two others: one with settings of its own, one sharing (its old own settings not offered).
pc = session("{ setupDone = true, global = { healthColor = 'arcane', bubbles = false }, profiles = { "
             "['Alt - Mockrealm'] = { healthColor = 'holy', swirl = false, targetPower = false, "
             "effects = { playerPower = { waves = false } } }, "
             "['Main - Mockrealm'] = { healthColor = 'fel' } }, ownSettings = { ['Alt - Mockrealm'] = true } }")
run(pc, 3)
check(pc.eval("__ns.Core.UsesGlobal()") and pc.eval("__ns.Core.db.healthColor") == "arcane"
      and pc.eval("__ns.Core.db.waves") is True
      and not pc.eval("SmoothAnimatedBarsSetup ~= nil and SmoothAnimatedBarsSetup.shown"),
      "a new character shares the account-wide settings, defaults filling gaps, and the setup (done once) stays shut")
sources = [s["label"] for s in pc.eval("__ns.Core.CopySources()").values()]
check(sources == ["Alt - Mockrealm"], f"it can copy a character's own settings, not one sharing ({sources})")
pc.execute("__ns.Editor.Open('profiles')")
PED = "__ns.Editor.State().ui"
PP = PED + ".pages.profiles.profiles"
pc.execute("function __click(b) b.scripts.OnClick(b) end")
check(pc.eval(PED + ".tabs.profiles.picked") and pc.eval(PP + ".global.checked") and not pc.eval(PED + ".defaults.shown")
      and pc.eval(PP + ".box.text.text") == "Alt - Mockrealm" and pc.eval(PP + ".copy.enabled")
      and not pc.eval(PP + ".next.enabled") and not pc.eval(PP + ".prev.enabled")
      and pc.eval(PP + ".replaces.text") == "Replaces the account-wide settings, for every character sharing them.",
      "the Profiles tab: the box ticked, the picker on the one to copy, arrows off with nothing else, no Defaults")
pc.execute(f"__click({PP}.global)")
check(not pc.eval(PP + ".global.checked") and not pc.eval("__ns.Core.UsesGlobal()")
      and pc.eval("__ns.Core.db.healthColor") == "arcane" and pc.eval(PP + ".box.text.text") == "Alt - Mockrealm"
      and pc.eval(PP + ".next.enabled") and pc.eval(PP + ".prev.enabled")
      and pc.eval(PP + ".replaces.text") == "Replaces this character's settings.",
      "unticking the box gives this character its own settings; the pick stays, the account-wide ones now offered too")
pc.execute(f"__click({PP}.next)")
check(pc.eval(PP + ".box.text.text") == "Account-Wide Settings", "the arrow steps to the next, round to the first")
pc.execute(f"__click({PP}.prev)")
check(pc.eval(PP + ".box.text.text") == "Alt - Mockrealm", "and the other arrow back")
pc.execute(f"__click({PP}.box)")
labels = [e["text"] for e in pc.eval("__contextMenu.elements").values()]
check(labels == ["Account-Wide Settings", "Alt - Mockrealm"] and pc.eval("__contextMenu.elements[2].selected()")
      and not pc.eval("__contextMenu.elements[1].selected()"),
      f"clicking the picker lists them all in the game's menu, the picked one marked ({labels})")
pc.execute("__contextMenu.elements[1].onClick()")
check(pc.eval(PP + ".box.text.text") == "Account-Wide Settings", "and picking there shows in the picker")
pc.execute(f"__gamepadUI = true; __contextMenu = nil; __click({PP}.box); __gamepadUI = false")
check(pc.eval("__contextMenu") is None and pc.eval(PP + ".box.text.text") == "Alt - Mockrealm",
      "under the controller interface a click steps to the next instead: no menu opened from our code there")
pc.execute(f"__click({PP}.prev)")
pc.execute(f"__click({PP}.next)")
pc.execute(f"__click({PP}.copy)")
check(pc.eval("__ns.Core.db.healthColor") == "holy" and pc.eval("__ns.Core.db.swirl") is False
      and pc.eval("__ns.Core.db.bubbles") is True and pc.eval("__ns.Core.db.effects.playerPower.waves") is False
      and pc.eval("__settings.healthColor:GetValue()") == "holy"
      and any("Copied the settings from Alt - Mockrealm" in m for m in chat(pc)),
      "Copy replaces this character's settings with the other's, its own effects too, defaults where it had none")
run(pc, 0.5)
check(pc.eval("(select(2, __liquid(TargetFrame.manabar)))") == 0 and pc.eval("TargetFrame.manabar.fill.alpha") == 1,
      "and the bars follow: a bar the other character had off goes back to the game's")
pc.execute("__ns.Core.db.effects.playerPower.waves = true")
check(pc.eval(DB + ".profiles['Alt - Mockrealm'].effects.playerPower.waves") is False
      and pc.eval(DB + ".profiles['Alt - Mockrealm'].bubbles") is None,
      "a copy: the other character's settings are left as they were")
pc.execute(f"__click({PP}.global)")
pc.execute(f"__click({PP}.box)")
labels = [e["text"] for e in pc.eval("__contextMenu.elements").values()]
check(pc.eval(PP + ".global.checked") and pc.eval("__ns.Core.db.healthColor") == "arcane"
      and labels == ["Alt - Mockrealm"],
      f"ticking it again shares the account-wide settings; this character's own (kept) are not offered ({labels})")
pc.execute(DB + ".profiles['Alt - Mockrealm'].healthColor = 'fel'")
pc.execute(f"__contextMenu.elements[1].onClick(); __click({PP}.copy)")
check(pc.eval(DB + ".global.healthColor") == "fel" and pc.eval("__ns.Core.UsesGlobal()")
      and pc.eval(MINE + ".healthColor") == "holy",
      "copying while sharing changes the account-wide settings, for every character sharing them")
pc.execute(f"__click({PP}.global)")
check(pc.eval("__ns.Core.db.healthColor") == "holy", "and unticking brings this character's own back")
pc.execute("__ns.Editor.Show('player')")
check(pc.eval(PED + ".defaults.shown"), "the Defaults button comes back on the other tabs")
pe = session("{ setupDone = true }")
pe.execute("__ns.Editor.Open('profiles')")
check(pe.eval(PP + ".box.text.text") == "No other characters' settings yet" and not pe.eval(PP + ".copy.enabled")
      and not pe.eval(PP + ".box.enabled") and pe.eval(PP + ".global.checked") and not pe.eval(PP + ".replaces.shown"),
      "with nothing to copy, the picker says so and Copy is off")
# The setup open while the editor puts other settings in use: Skip must not write the old values over them.
pw = session("{ setupDone = true, global = { healthColor = 'arcane' }, "
             "profiles = { ['Testchar - Mockrealm'] = { healthColor = 'holy' } }, "
             "ownSettings = { ['Testchar - Mockrealm'] = true } }")
pw.execute("__ns.Wizard.Open(); __ns.Core.SetSetting('waves', false); __ns.Core.SetUseGlobal(true); "
           "__ns.Wizard.Close('skip')")
check(pw.eval(DB + ".global.healthColor") == "arcane" and pw.eval(DB + ".global.waves") is True
      and pw.eval(MINE + ".healthColor") == "holy" and pw.eval(MINE + ".waves") is True,
      "Skip after the settings in use changed leaves the account-wide ones alone, and puts back the profile it opened on")
pw.execute("__ns.Core.SetUseGlobal(false); __ns.Wizard.Open(); __ns.Core.CopyProfile(__ns.Core.GLOBAL); "
           "__ns.Wizard.Close('skip')")
check(pw.eval("__ns.Core.db.healthColor") == "arcane", "and keeps a copy made while the setup was open")
pw.execute("__ns.Core.SetSetting('healthColor', 'holy'); __ns.Wizard.Open(); __ns.Core.SetSetting('healthColor', 'fire'); "
           "__ns.Core.SetUseGlobal(true); __ns.Core.SetUseGlobal(false); __ns.Wizard.Close('skip')")
check(pw.eval("__ns.Core.db.healthColor") == "holy" and pw.eval("__ns.Core.db == " + MINE),
      "switching away and back while the setup is open: Skip still puts this character's settings back")
# Sharing, the setup picks a colour, then the character takes its own settings (made from the shared ones) and skips.
pn = session("{ setupDone = true, global = { healthColor = 'arcane' } }")
pn.execute("__ns.Wizard.Open(); __ns.Core.SetSetting('healthColor', 'fire'); __ns.Core.SetUseGlobal(false); "
           "__ns.Wizard.Close('skip')")
check(pn.eval("__ns.Core.db.healthColor") == "arcane" and pn.eval(DB + ".global.healthColor") == "arcane"
      and not pn.eval("__ns.Core.UsesGlobal()"),
      "own settings made from the shared ones while the setup is open: Skip puts both back as before the setup")
# A saved table an earlier version wrote to again after this one, and one edited by hand.
po = session("{ setupDone = true, healthColor = 'fel', waves = false, global = { healthColor = 'arcane' }, "
             "profiles = { [5] = {}, ['Bad - Mockrealm'] = 'oops', ['Alt - Mockrealm'] = {} }, "
             "ownSettings = { ['Testchar - Mockrealm'] = 'yes', ['Bad - Mockrealm'] = true, "
             "['Alt - Mockrealm'] = true } }")
check(po.eval(DB + ".healthColor") is None and po.eval(DB + ".waves") is None
      and po.eval(DB + ".global.healthColor") == "arcane",
      "flat settings beside the profiles are dropped, the profiles kept")
sources = [s["label"] for s in po.eval("__ns.Core.CopySources()").values()]
check(sources == ["Alt - Mockrealm"] and po.eval("__ns.Core.UsesGlobal()"),
      f"profiles that are not tables, or not keyed by name, are not offered; a stray flag is not taken ({sources})")
# Forever: characters have a surname and play under a ruleset, not a realm (as in Smooth Experience Bar).
pr = session("{ setupDone = true }", "__player.surname = 'Hootsman'; "
             "Enum.GameRule = { HardcoreRuleset = 1, RPRuleset = 2, PvPRuleset = 3 }; "
             "C_GameRules = { IsGameRuleActive = function(rule) return rule == 2 end }")
check(pr.eval("__ns.Core.ProfileKey()") == "Testchar Hootsman - RP", "Forever: keyed 'First Last - Ruleset'")
pr = session("{ setupDone = true }", "__player.surname = 'Hootsman'; "
             "Enum.GameRule = { HardcoreRuleset = 1, RPRuleset = 2, PvPRuleset = 3 }; "
             "C_GameRules = { IsGameRuleActive = function(rule) return rule ~= 1 end }")
check(pr.eval("__ns.Core.ProfileKey()") == "Testchar Hootsman - RP-PVP", "an RP-PvP ruleset too")
# Since client build 71037 GetRealmName gives "": a character without a surname keeps its one saved profile, or
# else takes the ruleset, never "Name - ".
NO_REALM = ("__player.realm = ''; Enum.GameRule = { HardcoreRuleset = 1, RPRuleset = 2, PvPRuleset = 3 }; "
            "C_GameRules = { IsGameRuleActive = function() return false end }")
pr = session("{ setupDone = true, global = { healthColor = 'arcane' }, "
             "profiles = { ['Testchar - Mockrealm'] = { healthColor = 'fel' }, ['Testchar - '] = {} }, "
             "ownSettings = { ['Testchar - Mockrealm'] = true } }", NO_REALM)
check(pr.eval("__ns.Core.ProfileKey()") == "Testchar - Mockrealm" and pr.eval(DB + ".healthColor") is None
      and pr.eval("__ns.Core.db.healthColor") == "fel",
      f"no realm: a character keeps its saved 'Name - Realm' profile ({pr.eval('__ns.Core.ProfileKey()')})")
pr = session("{ setupDone = true }", NO_REALM)
check(pr.eval("__ns.Core.ProfileKey()") == "Testchar - Normal", "no realm and no saved profile: keyed by the ruleset")
pr = session("{ setupDone = true, profiles = { ['Testchar - A'] = {}, ['Testchar - B'] = {} } }", NO_REALM)
check(pr.eval("__ns.Core.ProfileKey()") == "Testchar - Normal", "no realm and two saved profiles: neither is guessed")
pr = session("{ setupDone = true, global = { healthColor = 'arcane' }, profiles = { ['Testchar - '] = { healthColor = 'fel' } }, "
             "ownSettings = { ['Testchar - '] = true } }", NO_REALM)
check(pr.eval("__ns.Core.ProfileKey()") == "Testchar - Normal" and pr.eval("__ns.Core.db.healthColor") == "fel"
      and pr.eval(DB + ".ownSettings['Testchar - Normal']") is True and pr.eval(DB + ".profiles['Testchar - ']") is None
      and pr.eval(DB + ".ownSettings['Testchar - ']") is None,
      "settings made under 'Name - ' before this fix move to the ruleset's key, kept")
pr = session("{ setupDone = true, global = { healthColor = 'arcane' }, profiles = { ['Testchar - Normal'] = { healthColor = 'fel' } }, "
             "ownSettings = { ['Testchar - Normal'] = true } }")
check(pr.eval("__ns.Core.ProfileKey()") == "Testchar - Normal" and pr.eval("__ns.Core.db.healthColor") == "fel",
      "the realm readable again: a character keeps the settings it made while it was not")

print("== setup wizard")
wz = session("nil", "__combat = true")
run(wz, 3)
check(not wz.eval("SmoothAnimatedBarsSetup and SmoothAnimatedBarsSetup.shown"), "first login: not opened in combat")
wz.execute("__combat = false")
run(wz, 6)
check(wz.eval("SmoothAnimatedBarsSetup.shown") and wz.eval("__ns.Wizard.State().page") == "bars",
      "first login: opens once out of combat, on the bars step")
wz.execute("""
    function __card(field, key) return __ns.Wizard.State().ui.cards[field][key] end
    function __pick(field, key) local c = __card(field, key); c.scripts.OnClick(c) end
    function __press(name) local b = __ns.Wizard.State().ui[name]; b.scripts.OnClick(b) end
""")
check(wz.eval("__card('bars', 'all').radio.checked") and not wz.eval("__card('bars', 'mine').radio.checked")
      and wz.eval("__ns.Wizard.State().ui.step.text") == "Step 1 of 8"
      and not wz.eval("__ns.Wizard.State().ui.back:IsEnabled()"),
      "starts from the current settings: all four bars picked, step 1 of 8, no Back")
wz.execute("__pick('bars', 'mine')")
run(wz, 0.2)
check(wz.eval("__ns.Core.db.targetHealth") is False
      and wz.eval("(select(2, __liquid(TargetFrame.healthbar)))") == 0
      and wz.eval("(select(2, __liquid(PlayerFrame.healthbar)))") > 0 and wz.eval("__card('bars', 'mine').radio.checked"),
      "Just mine: applied at once, target bars back to the game's")
check(wz.eval("__settings.targetHealth:GetValue()") is False, "picks go through the settings controls")
wz.execute("__press('next'); __pick('healthColor', 'fire')")
run(wz, 0.2)
r, g, b = wz.eval("__tint(PlayerFrame.healthbar)")
check(wz.eval("__ns.Wizard.State().page") == "colors" and wz.eval("__ns.Core.db.healthColor") == "fire"
      and r > 0.8 and b < 0.3, f"colours: Fire on health shows at once ({r:.2f}, {g:.2f}, {b:.2f})")
check(wz.eval("__card('powerColor', 'game').radio.checked") and not wz.eval("__card('healthColor', 'game').radio.checked"),
      "each row shows its own pick")
wz.execute("__press('next')")
check(wz.eval("__ns.Wizard.State().page") == "targetColors" and not wz.eval("__card('mobClassColor', 'reaction').shown"),
      "the target's colours: its own step, the Mobs row hidden with no Class Color on the target")
wz.execute("__pick('targetHealthColor', 'class')")
check(not wz.eval("__card('mobClassColor', 'own').shown"),
      "Class Color on the target's health, but its bars off (Just mine): still no Mobs row")
wz.execute("__ns.Core.SetSetting('targetHealth', true); __pick('mobClassColor', 'own')")
run(wz, 0.2)
check(wz.eval("__ns.Core.db.targetHealthColor") == "class" and wz.eval("__card('mobClassColor', 'own').shown")
      and wz.eval("__ns.Core.db.mobClassColor") == "own" and wz.eval("__card('targetPowerColor', 'same').radio.checked")
      and wz.eval("__card('mobClassColor', 'own').radio.checked") and wz.eval("__ns.Core.db.healthColor") == "fire",
      "Class Color brings the Mobs row; each row its own pick, the player's untouched")
wz.execute("__press('next')")
run(wz, 0.3)
PS = "__ns.Wizard.State().ui.strips.party"
check(wz.eval("__ns.Wizard.State().page") == "party" and wz.eval("__card('party', 'both').radio.checked")
      and wz.eval("__card('partyHealthColor', 'same').radio.checked") and wz.eval(PS + ".shown")
      and not wz.eval("__ns.Wizard.State().ui.preview.shown") and wz.eval("#" + PS + ".members") == 4,
      "the party: its own step after the target's colours, four example members in the strip, picks as the settings are")
check("may affect performance" in wz.eval("__ns.Wizard.State().ui.partyWarning.text"), "with a note that it may affect performance")
check(all(wz.eval(f"(select(2, __liquid({PS}.members[{i}].{k})))") > 0 for i in (1, 2, 3, 4) for k in ("health", "power")),
      "the liquid in every example member's health and power bar")
r, g, b = wz.eval("__tint(" + PS + ".members[1].power)")
check(r > 0.5 and b < 0.3, f"Same as Yours, Game Colour: the warrior's rage red ({r:.2f}, {g:.2f}, {b:.2f})")
wz.execute("__pick('partyHealthColor', 'class')")
run(wz, 0.2)
r, g, b = wz.eval("__tint(" + PS + ".members[1].health)")
pr, pg, pb = wz.eval("__tint(" + PS + ".members[2].health)")
check(wz.eval("__ns.Core.db.partyHealthColor") == "class" and r > g > b and abs(pr - pb) < 0.15 and pr > 0.6,
      f"Class Color: each example member shows their class, the warrior tan, the priest silver ({r:.2f}, {g:.2f}, {b:.2f})")
wz.execute("__pick('party', 'health')")
run(wz, 0.2)
check(wz.eval("__ns.Core.db.partyPower") is False and wz.eval("__ns.Core.db.partyHealth") is True
      and wz.eval("(select(2, __liquid(" + PS + ".members[1].power)))") == 0
      and wz.eval("(select(2, __liquid(" + PS + ".members[1].health)))") > 0
      and wz.eval("__card('party', 'health').radio.checked"), "Just health: the party's power bars the game's again")
wz.execute("__press('back')")
check(wz.eval("__ns.Wizard.State().page") == "targetColors" and wz.eval("__ns.Wizard.State().ui.preview.shown")
      and not wz.eval(PS + ".shown"), "Back: the unit frames again")
wz.execute("__press('next')")
wz.execute("__press('next')")
run(wz, 0.3)
RS = "__ns.Wizard.State().ui.strips.raid"
check(wz.eval("__ns.Wizard.State().page") == "raid" and wz.eval("__card('raid', 'off').radio.checked")
      and wz.eval("__card('raidHealthColor', 'game').radio.checked") and wz.eval("__card('raidHealthColor', 'same')") is None
      and wz.eval(RS + ".shown") and not wz.eval("__ns.Wizard.State().ui.preview.shown")
      and wz.eval("#" + RS + ".members") == 10 and wz.eval("__ns.Wizard.State().ui.step.text") == "Step 5 of 8",
      "raid frames: their own step after the party's, off as the settings start, ten example members in the strip")
check("may affect performance" in wz.eval("__ns.Wizard.State().ui.raidWarning.text"),
      "with a note that it may affect performance")
wz.execute("__pick('raid', 'both')")
run(wz, 0.3)
check(wz.eval("__ns.Core.db.raidHealth") is True and wz.eval("__ns.Core.db.raidPower") is True
      and all(wz.eval(f"(select(2, __liquid({RS}.members[{i}].health)))") > 0 for i in range(1, 11))
      and wz.eval("__card('raid', 'both').radio.checked"),
      "Health and power: the raid frames' liquid on, in every example member")
wz.execute("__pick('raid', 'health')")
run(wz, 0.3)
check(wz.eval("__ns.Core.db.raidPower") is False
      and all(wz.eval(f"(select(2, __liquid({RS}.members[{i}].power)))") == 0 for i in range(1, 11))
      and all(wz.eval(f"(select(2, __liquid({RS}.members[{i}].health)))") > 0 for i in range(1, 11)),
      "Just health: the example members' power bars plain again")
wz.execute("__pick('raidHealthColor', 'fire'); __pick('raid', 'off')")
check(wz.eval("__ns.Core.db.raidHealthColor") == "fire" and wz.eval("__ns.Core.db.raidHealth") is False
      and wz.eval("__ns.Core.db.raidPower") is False, "a colour, and Off again")
wz.execute("__press('next'); __pick('effects', 'still')")
check(wz.eval("__ns.Core.db.waves") is False and wz.eval("__ns.Core.db.sparkles") is False
      and wz.eval("__ns.Wizard.State().ui.next.text") == "Next", "effects: Still turns them off")
wz.execute("__press('next')")
check(wz.eval("__ns.Wizard.State().page") == "dots" and wz.eval("__card('dots', 'off').radio.checked")
      and wz.eval("__ns.Wizard.State().ui.next.text") == "Next",
      "DoTs: Off picked as the setting starts")
wz.execute("__pick('dots', 'marker')")
check(wz.eval("__ns.Core.db.dots") is True and wz.eval("__ns.Core.db.dotKillIcon") is False
      and wz.eval("__ns.Dots.IsEnabled()") and wz.eval("__card('dots', 'marker').radio.checked"),
      "Just the marker: tracking on at once, no skull")
wz.execute("__press('next')")
check(wz.eval("__ns.Wizard.State().page") == "plates" and wz.eval("__card('plates', 'off').radio.checked")
      and wz.eval("__card('friends', 'off').radio.checked") and wz.eval("__ns.Wizard.State().ui.next.text") == "Finish"
      and wz.eval("__ns.Wizard.State().ui.step.text") == "Step 8 of 8",
      "Nameplates: the last step, both rows Off as the settings start, says Finish")
PP = "__ns.Wizard.State().ui.strips.plates"
check(wz.eval(PP + ".shown") and not wz.eval("__ns.Wizard.State().ui.preview.shown") and wz.eval("#" + PP + ".plates") == 4,
      "the preview strip shows four example nameplates instead of the unit frames")
check("may affect performance" in wz.eval("__ns.Wizard.State().ui.plateWarning.text"), "and the nameplates' note that they may affect performance")
check(wz.eval("(select(2, __liquid(" + PP + ".plates[1])))") == 0 and wz.eval(PP + ".plates[1].fill.alpha") == 1,
      "with nameplates off they show the game's own bar")
wz.execute("__showPlate('nameplate1', { reaction = 2 }); __pick('plates', 'dots'); __pick('friends', 'on')")
run(wz, 0.3)
check(wz.eval("__ns.Core.db.plateHealth") is True and wz.eval("__ns.Core.db.plateDots") is True
      and wz.eval("__ns.Core.db.plateFriendly") is True
      and wz.eval("(select(2, __liquid(__plates.nameplate1.UnitFrame.HealthBarsContainer.healthBar)))") > 0
      and wz.eval("__card('plates', 'dots').radio.checked") and wz.eval("__card('friends', 'on').radio.checked"),
      "With your DoTs and friends on: applied at once, the mob's nameplate takes the liquid")
check(all(wz.eval("(select(2, __liquid(" + PP + ".plates[%d])))" % i) > 0 for i in (1, 2, 3, 4))
      and wz.eval(PP + ".marker.live") and wz.eval(PP + ".plates[1].state.mask ~= nil")
      and wz.eval("(select(2, __ours(" + PP + ".plates[1]))).useParentLevel") is False,
      "and the example plates follow: the liquid in all four, the plate mask, a level above the bar, the DoTs live")
run(wz, 2.5)
check(wz.eval(PP + ".marker.clip.shown"), "the target's DoTs show on its example plate as the loop plays")
wz.execute("__press('back')")
check(wz.eval("__ns.Wizard.State().ui.preview.shown") and not wz.eval(PP + ".shown"),
      "Back to the DoT step: the unit frames again")
wz.execute("__press('next')")
wz.execute("__pick('plates', 'liquid')")
check(wz.eval("__ns.Core.db.plateDots") is False and wz.eval("__card('plates', 'liquid').radio.checked"),
      "Liquid alone: the DoTs on nameplates off")
wz.execute("__pick('plates', 'off')")
check(wz.eval("__ns.Core.db.plateHealth") is False and wz.eval("__card('plates', 'off').radio.checked")
      and wz.eval("(select(2, __liquid(__plates.nameplate1.UnitFrame.HealthBarsContainer.healthBar)))") == 0,
      "Off: the nameplate back to the game's bar")
wz.execute("__press('skip')")
check(not wz.eval("SmoothAnimatedBarsSetup.shown") and wz.eval("__ns.Core.db.targetHealth") is True
      and wz.eval("__ns.Core.db.healthColor") == "game" and wz.eval("__ns.Core.db.waves") is True
      and wz.eval("__ns.Core.db.targetHealthColor") == "same" and wz.eval("__ns.Core.db.mobClassColor") == "reaction"
      and wz.eval("__ns.Core.db.dots") is False and not wz.eval("__ns.Dots.IsEnabled()")
      and wz.eval("__ns.Core.db.plateFriendly") is False and wz.eval("__ns.Core.db.plateDots") is False
      and wz.eval("__ns.Core.db.partyPower") is True and wz.eval("__ns.Core.db.partyHealthColor") == "same"
      and wz.eval("__ns.Core.db.raidHealth") is False and wz.eval("__ns.Core.db.raidPower") is False
      and wz.eval("__ns.Core.db.raidHealthColor") == "game"
      and wz.eval("SmoothAnimatedBarsDB.setupDone") is True, "Skip puts every setting back and does not ask again")
run(wz, 0.2)
check(wz.eval("(select(2, __liquid(TargetFrame.healthbar)))") > 0, "and the bars follow")
wz.execute("__fire('PLAYER_ENTERING_WORLD', false, true)")
run(wz, 3)
check(not wz.eval("SmoothAnimatedBarsSetup.shown"), "not opened again on the next login")
wz.execute("SlashCmdList.SMOOTHANIMATEDBARS('setup')")
wz.execute("__pick('bars', 'health'); __press('next'); __pick('powerColor', 'class'); __press('next'); __press('next');"
           " __pick('party', 'health'); __press('next'); __pick('raid', 'health'); __press('next');"
           " __pick('effects', 'gentle'); __press('next'); __pick('dots', 'both'); __press('next');"
           " __pick('plates', 'liquid'); __press('next')")
check(not wz.eval("SmoothAnimatedBarsSetup.shown") and wz.eval("__ns.Core.db.playerPower") is False
      and wz.eval("__ns.Core.db.powerColor") == "class" and wz.eval("__ns.Core.db.swirl") is True
      and wz.eval("__ns.Core.db.bubbles") is False and wz.eval("__ns.Core.db.dots") is True
      and wz.eval("__ns.Core.db.dotKillIcon") is True and wz.eval("__ns.Core.db.plateHealth") is True
      and wz.eval("__ns.Core.db.partyPower") is False and wz.eval("__ns.Core.db.raidHealth") is True
      and wz.eval("__ns.Core.db.raidPower") is False and any("All set" in m for m in chat(wz)),
      "/sab setup, then Finish keeps the choices")
wz.execute("SlashCmdList.SMOOTHANIMATEDBARS('setup'); __pick('effects', 'full'); SmoothAnimatedBarsSetup:Hide()")
check(wz.eval("__ns.Core.db.bubbles") is False, "closing the window (Escape) is Skip")
check(wz.eval("__ns.Options.Page().setup.text") == "Run Setup", "Run Setup button on the settings page")
wz.execute("local b = __ns.Options.Page().setup; b.scripts.OnClick(b)")
check(wz.eval("SmoothAnimatedBarsSetup.shown"), "which opens it")
wz.execute("SmoothAnimatedBarsSetup:Hide(); __ns.Editor.Open(); local b = __ns.Editor.State().ui.setup; b.scripts.OnClick(b)")
check(wz.eval("SmoothAnimatedBarsSetup.shown") and not wz.eval("SmoothAnimatedBarsEditor.shown"),
      "and the editor's Run Setup, closing the editor")
check(not any("Error in" in m for m in chat(wz)), "no errors")

print("== wizard previews")
pv = session("nil")
run(pv, 3)
pv.execute("""
    function __pv(which, kind) return __ns.Wizard.State().ui.preview[which][kind] end
    function __pick(field, key) local c = __ns.Wizard.State().ui.cards[field][key]; c.scripts.OnClick(c) end
""")
check(pv.eval("SmoothAnimatedBarsSetup.shown"), "wizard open with its previews")
check(all(pv.eval(f"(select(2, __liquid(__pv('{w}', '{k}'))))") > 0
          for w in ("player", "target") for k in ("health", "power")),
      "liquid on all four preview bars")
check(pv.eval("__pv('player', 'health').HealthBarMask.atlas") == "UI-HUD-UnitFrame-Player-PortraitOn-Bar-Health-Mask"
      and pv.eval("__pv('target', 'power').ManaBarMask.atlas") == "UI-HUD-UnitFrame-Target-PortraitOn-Bar-Mana-Mask",
      "preview bars take Forever's bar masks by atlas name")
check(pv.eval("(select(4, __liquid(__pv('player', 'health'))))") > 0, "the preview liquid is cut by them")
check(pv.eval("__pv('player', 'health').text.text") == "271 / 271", "bar text as on the game's frame")
check(pv.eval("""(function()
    for _, r in ipairs(__regions) do
        if r.kind == "FontString" and r.text == "Hotdog Hootsman" and r ~= PlayerName then return true end
    end
end)()"""), "the player preview shows the name as the game's frame does, surname included")
r, g, b = pv.eval("__tint(__pv('player', 'power'))")
check(r > 0.5 and b < 0.3, f"player preview power takes your power type (rage: {r:.2f}, {g:.2f}, {b:.2f})")
before = pv.eval("__pv('player', 'health').shownValue")
run(pv, 0.35)  # the loop's first hit lands 1.2 s after the wizard opens
after = pv.eval("__pv('player', 'health').shownValue")
check(after < before and pv.eval("__motes(__pv('player', 'health'))") > 0,
      f"the loop plays a hit: {before} then {after}, and the liquid stirs")
pv.execute("__pick('bars', 'mine')")
run(pv, 0.2)
check(pv.eval("(select(2, __liquid(__pv('target', 'health'))))") == 0 and pv.eval("__pv('target', 'health').fill.alpha") == 1
      and pv.eval("(select(2, __liquid(__pv('player', 'health'))))") > 0,
      "Just mine: the target preview shows the game's plain bars")
pv.execute("__pick('bars', 'all'); __ns.Wizard.State().ui.next.scripts.OnClick(__ns.Wizard.State().ui.next); __pick('healthColor', 'frost')")
run(pv, 0.2)
r, g, b = pv.eval("__tint(__pv('target', 'health'))")
check(b > 0.8 and r < 0.8, f"Frost on health shows on the target preview too ({r:.2f}, {g:.2f}, {b:.2f})")
pv.execute("__settings.dots:SetValue(true); function __pm() return __ns.Wizard.State().ui.preview.marker end")
for _ in range(600):
    run(pv, 1 / 60)
    if pv.eval("__pm().value") == 58:
        break
run(pv, 0.2)
check(pv.eval("__pm().clip.shown") and pv.eval("__pm().value") == 58 and pv.eval("__pm().killBar.max") == 53
      and pv.eval("__pm().killBar.value") == 58 and pv.eval("__pm().window.shown"),
      "DoTs on: the target preview plays two DoTs that will kill it, marker and skull showing")
check(pv.eval("__pm().liquids[1].themeKey") == "shadow" and pv.eval("__pm().liquids[2].themeKey") == "fire"
      and pv.eval("__pm().liquids[2].pool.shown"), "the preview shows Corruption as Shadow and Immolate as Fire")
check(pv.eval("__pm().window.points.CENTER.rel == __ns.Wizard.State().ui.preview.target.portrait"),
      "the skull sits on the preview's portrait")
for _ in range(300):
    run(pv, 1 / 60)
    if not pv.eval("__pm().clip.shown"):
        break
check(not pv.eval("__pm().clip.shown") and not pv.eval("__pm().window.shown"), "and both go when the target dies")
pv.execute("SmoothAnimatedBarsSetup:Hide()")
run(pv, 0.5)
check(not pv.eval("SmoothAnimatedBarsSetup.shown") and pv.eval("__ns.Core.db.healthColor") == "game"
      and pv.eval("__ns.Core.db.dots") is False,
      "closing the wizard: previews hidden with it, settings back")
check(not any("Error in" in m for m in chat(pv)), "no errors")

# A client without one of the atlases: that piece is left out, the liquid still shows.
pm = session("nil", "__missingAtlases['UI-HUD-UnitFrame-Player-PortraitOn-Bar-Health-Mask'] = true;"
                    " __missingAtlases['UI-HUD-UnitFrame-Player-PortraitOn'] = true")
run(pm, 3)
pm.execute("function __pv(which, kind) return __ns.Wizard.State().ui.preview[which][kind] end")
check(pm.eval("SmoothAnimatedBarsSetup.shown") and pm.eval("(select(2, __liquid(__pv('player', 'health'))))") > 0
      and pm.eval("__pv('player', 'health').HealthBarMask") is None and not any("Error in" in m for m in chat(pm)),
      "a missing atlas leaves that piece out: no mask, liquid uncut, no error")

print("== DoT marker")
dm = session("{ setupDone = true, heals = false, shield = false, weakenedSoul = false, manaBuild = false, manaCost = false, rageFury = false }")
run(dm, 0.5)
check(dm.eval("__ns.Core.db.dots") is False and not dm.eval("__ns.Dots.IsEnabled()")
      and dm.eval("(__ns.Marker.State())") is None, "off by default: no tracking, no marker built")
# The cast bar's own events (CastBar.lua) are the cast bar's, not the DoT tracking's.
LISTENING = """(function()
    for _, f in ipairs(__frames) do
        for e in pairs(not __ns.CastBar.ours[f] and f.events or {}) do
            if e:find('^UNIT_SPELLCAST') or e == 'UNIT_COMBAT' then return true end
        end
    end
    return false
end)()"""
check(not dm.eval(LISTENING), "and no combat or cast events listened to")
dm.execute("__settings.dots:SetValue(true)")
check(dm.eval("__ns.Dots.IsEnabled()") and dm.eval("__ns.Marker.State() ~= nil") and dm.eval(LISTENING),
      "on: tracking, and a marker on the target's health bar")
dm.execute("""
    __spells[172] = { 'Corruption', 'Corrupts the target, causing 90 Shadow damage over 18 sec.' }
    __spells[348] = { 'Immolate', 'Burns the enemy for 11 Fire damage and then an additional 20 Fire damage over 15 sec.' }
    __spells[1752] = { 'Sinister Strike', 'An instant strike that causes 3 damage in addition to your normal weapon damage. Awards 1 combo point.' }
    function __m() return (__ns.Marker.State()) end
    function __total() return (__ns.Dots.Target()) end
    function __cast(id, guid)
        __fire('UNIT_SPELLCAST_SENT', 'player', __target and __target.name or '', guid, id)
        __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', guid, id)
    end
    __target = { guid = 'Creature-0-1-2-3-299-0001', name = 'Mottled Boar' }
    __fire('PLAYER_TARGET_CHANGED')
""")
run(dm, 0.3)
check(not dm.eval("__m().clip.shown") and not dm.eval("__m().window.shown"), "a target without DoTs: nothing shown")
dm.execute("__cast(1752, 'Cast-0')")
run(dm, 0.3)
check(dm.eval("__total()") == 0 and not dm.eval("__m().clip.shown"), "a strike that is not a DoT: nothing shown")
dm.execute("function __d(i) return __m().liquids[i] end")
dm.execute("__cast(172, 'Cast-1')")
run(dm, 0.15)
check(dm.eval("__d(1).liquid.energy") > 0.3, "a DoT landing splashes the DoT liquid")
run(dm, 1)
check(dm.eval("__total()") == 90 and dm.eval("__m().clip.shown") and dm.eval("__d(1).themeKey") == "shadow"
      and dm.eval("__d(1).pool.shown") and not dm.eval("__d(2).pool.shown"),
      "Corruption: 90 damage to come, shown as one Shadow liquid")
check(dm.eval("__d(1).run.max == TargetFrame.healthbar.max") and dm.eval("__d(1).run.value") == 90
      and dm.eval("__d(2).run.value") == 90 and dm.eval("__d(1).run.reverse"),
      "its running total takes the health bar's secret range, its value the DoT's damage, filling back from the front")
check(dm.eval("__d(1).run.points.TOPRIGHT.rel == __m().proxy.fill")
      and dm.eval("__m().proxy.value == TargetFrame.healthbar.value")
      and dm.eval("__m().clip.clipsChildren") and dm.eval("__m().clip.parent == TargetFrame.healthbar"),
      "on the front of a hidden bar fed the health bar's secret value, clipped from the bar's left edge")
check(dm.eval("__d(1).mover.points.TOPRIGHT.rel == __m().proxy.fill") and dm.eval("__d(1).mover.w") == 124
      and dm.eval("__d(1).pool.clipsChildren") and dm.eval("__d(1).pool.points.TOPLEFT.rel == __d(1).fill")
      and dm.eval("__d(1).pool.points.TOPLEFT.x") == -6,
      "the DoT liquid hangs on the health's edge, cut a little under where it ends")
check(dm.eval("""(function()
    local _, _, green = __ours(TargetFrame.healthbar)
    local a = green.points.TOPRIGHT
    return a.rel == __m().endFill and a.relPoint == 'TOPLEFT'
end)()"""), "the health liquid's front moves back to where the health will end")
LAYERS = """(function(i)
    local m, mask = __m(), TargetFrame.TargetFrameContent.TargetFrameContentMain.HealthBarsContainer.HealthBarMask
    local masked, free, top = 0, 0, -99
    for _, t in ipairs(m.liquids[i].liquid.textures) do
        if t.masks and t.masks[1] == mask then masked = masked + 1 else free = free + 1 end
        if t.layer == 'ARTWORK' and t.sub > top then top = t.sub end
    end
    local d = m.liquids[i]
    return masked > 0 and free == 64 and m.clip.useParentLevel and d.pool.useParentLevel and d.mover.useParentLevel
        and top
end)"""
check(dm.eval(LAYERS + "(1)") == -3 and dm.eval(LAYERS + "(2)") == 2,
      "cut by the bar's mask, motes free, at the bar's level; under the health liquid (sublevels 3 to 7), "
      "the second DoT liquid over the first")
check(dm.eval("""(function()
    local bar = TargetFrame.healthbar
    local _, clip = __ours(bar)
    return not clip.useParentLevel and clip.level == bar:GetFrameLevel() + 1
        and (select(2, __ours(TargetFrame.manabar))).useParentLevel
end)()"""), "the health liquid a level above the marker, so its front always lies over the DoT liquids; "
      "the power bar's stays at its bar's level")
dm.execute("TargetFrame.healthbar.TextString:SetText(__secret('90 / 100')); TargetFrame.healthbar.TextString:Show()")
run(dm, 0.2)
TARGET_COPY = """(function()
    local bar = TargetFrame.healthbar
    for _, r in ipairs(__regions) do
        if r.kind == "FontString" and r.over == bar.TextString then
            return r.shown and r.parent.shown and issecretvalue(r.text) and r.parent.level == bar:GetFrameLevel() + 2
        end
    end
    return false
end)()"""
check(dm.eval(TARGET_COPY), "its health text copied a level above it (the game's is under the raised liquid)")
# Health Bar Text Forever: its own texts on the bar (CreateFontString on it), the game's faded to alpha 0. Reported: its
# text under the raised liquid on the target frame alone.
dm.execute("""local bar = TargetFrame.healthbar
    __hbtf = bar:CreateFontString(nil, 'OVERLAY', 'TextStatusBarText')
    __hbtf:SetPoint('CENTER', bar, 'CENTER'); __hbtf:SetText('87%'); __hbtf:Show()
    bar.TextString:SetAlpha(0)""")
run(dm, 0.2)
OTHER_COPY = """(function()
    local bar, found, extra = TargetFrame.healthbar, nil, 0
    for _, r in ipairs(__regions) do
        if r.kind == "FontString" and r.over == __hbtf then found = r end
        if r.kind == "FontString" and r.over and r.over ~= __hbtf and r.over ~= bar.TextString
            and r.parent == __ns.Bars.stateOf[bar].texts.frame and r.shown then extra = extra + 1 end
    end
    return found and found.shown and found.text == '87%' and found.parent.level == bar:GetFrameLevel() + 2
        and extra == 0 and true or false
end)()"""
check(dm.eval(OTHER_COPY), "another addon's text on the bar (Health Bar Text Forever's) is copied over the raised liquid too, "
      "and nothing else of the bar's")
check(dm.eval("issecretvalue(__m().killBar.max)") and dm.eval("__m().killBar.value") == 90 and dm.eval("__m().window.shown")
      and dm.eval("__m().window.points.CENTER.rel == TargetFrame.TargetFrameContainer.Portrait")
      and dm.eval("__m().window.clipsChildren"),
      "the kill icon's bar takes the target's secret health against the damage, clipped on the portrait")
check(dm.eval("__m().icon.atlas") == "UI-HUD-UnitFrame-Target-HighLevelTarget_Icon" and dm.eval("__m().icon.h") == 30,
      "the kill icon is the game's own skull, by atlas")
check(dm.eval("__m().window.level") == dm.eval("TargetFrame:GetFrameLevel()") + 20, "the kill icon just above the target frame")
run(dm, 1.85)  # Corruption's first tick, 3 s after the cast
before = dm.eval("__d(1).liquid.energy")
dm.execute("__fire('UNIT_COMBAT', 'target', 'WOUND', '', 16, 32)")
run(dm, 0.3)
check(dm.eval("__total()") == 80 and dm.eval("SmoothAnimatedBarsDB.dotTicks[172]") == 16,
      f"a tick of 16 is learned: 5 ticks left, 80 to come ({dm.eval('__total()')})")
check(dm.eval("__d(1).liquid.energy") > before, "and the tick ripples the DoT liquid")
dm.execute("__fire('UNIT_COMBAT', 'target', 'WOUND', '', 120, 1)")
run(dm, 0.3)
check(dm.eval("__total()") == 80, "a melee hit is not taken for a tick")
dm.execute("__cast(348, 'Cast-2')")
run(dm, 1)
check(dm.eval("__total()") == 100 and dm.eval("__d(1).run.value") == 80 and dm.eval("__d(2).run.value") == 100
      and dm.eval("__d(1).themeKey") == "shadow" and dm.eval("__d(2).themeKey") == "fire" and dm.eval("__d(2).pool.shown"),
      "Immolate's 20 more: Corruption stays Shadow at the front, Immolate a Fire liquid of its own behind it")
check(dm.eval("__d(2).mover.points.TOPRIGHT.rel == __d(1).fill") and dm.eval("__d(2).mover.points.TOPRIGHT.relPoint") == "TOPLEFT"
      and dm.eval("__d(2).pool.points.TOPLEFT.rel == __d(2).fill") and dm.eval("__d(2).pool.points.TOPLEFT.x") == -6
      and dm.eval("__d(2).pool.points.BOTTOMRIGHT.rel == __d(1).fill") and dm.eval("__d(2).pool.points.BOTTOMRIGHT.x") == 10,
      "the Fire liquid hangs on the end of the Shadow one, its waves reaching over it")
dm.execute("__settings.targetHealth:SetValue(false)")
run(dm, 0.3)
check(dm.eval("__d(1).liquid.body.sub") == 3 and dm.eval("__d(2).liquid.body.sub") == 3
      and dm.eval("__d(1).pool.points.TOPLEFT.x") == 0 and dm.eval("__d(2).pool.points.BOTTOMRIGHT.x") == 0
      and dm.eval("__m().clip.shown"),
      "health liquid off: the DoT liquids lie over the game's fill instead, side by side, cut at their ends")
dm.execute("__settings.targetHealth:SetValue(true)")
run(dm, 0.3)
check(dm.eval("__d(1).liquid.body.sub") == -7 and dm.eval("__d(2).liquid.body.sub") == -2,
      "and go back under the liquid when it is on again")
dm.execute("__settings.dotKillIcon:SetValue(false)")
run(dm, 0.3)
check(not dm.eval("__m().window.shown") and dm.eval("__m().clip.shown"), "Kill Icon off: the marker without the skull")
dm.execute("__target = nil; __fire('PLAYER_TARGET_CHANGED')")
run(dm, 0.3)
check(not dm.eval("__m().clip.shown"), "no target: marker hidden")
dm.execute("__target = { guid = 'Creature-0-1-2-3-299-0001', name = 'Mottled Boar' }; __fire('PLAYER_TARGET_CHANGED')")
run(dm, 0.15)
grow = dm.eval("__d(2).run.value")
run(dm, 1)
check(dm.eval("__m().clip.shown") and grow < dm.eval("__d(2).run.value") and abs(dm.eval("__d(2).run.value") - dm.eval("__total()")) < 1,
      f"back on the boar: its DoTs again, the DoT liquid growing in ({grow:.0f} then {dm.eval('__total()')})")
dm.execute("__target.dead = true")
run(dm, 0.3)
check(not dm.eval("__m().clip.shown"), "a dead target: marker hidden")
# Rend, as seen in game: Forever keeps hit amounts secret, but not their school. Its ticks are matched on school and
# timing (DoesItDie 0.9.1), and white swings land and are parried around it, one just ahead of its first tick.
dm.execute("""
    __spells[6546] = { 'Rend', 'Wounds the target causing them to bleed for 28 damage over 12 sec.' }
    __target = { guid = 'Creature-0-1-2-3-524-0002', name = 'Rockhide Boar' }
    __fire('PLAYER_TARGET_CHANGED')
    __cast(6546, 'Cast-3')
    function __physical() __fire('UNIT_COMBAT', 'target', 'WOUND', '', __secret(), 1) end
""")
run(dm, 0.3)
dm.execute("__fire('UNIT_COMBAT', 'target', 'PARRY', '', 0, 1)")
for wait in (2.4, 0.3, 1.7, 1.3):  # a white swing at 2.7 s, Rend's tick at 3, a swing at 4.7, its tick at 6
    run(dm, wait)
    dm.execute("__physical()")
check(dm.eval("__ns.Dots.Target() and #__ns.Dots.Debug(0) > 0") and any(
      "TICK Rend (amount hidden)" in m for m in dm.eval("__ns.Dots.Debug(40)").values()),
      "Rend's ticks are matched with their amounts hidden, by school and timing")
run(dm, 1.4)  # 7.4 s after the cast: two ticks left
check(dm.eval("__total()") == 14 and dm.eval("__m().clip.shown"),
      f"a swing just ahead of a tick doesn't pull Rend's schedule early: it runs down on time ({dm.eval('__total()')})")
check(any("Hit amounts are secret" in m for m in dm.eval("__ns.Dots.Debug(40)").values()),
      "and the tracking says why it reads them that way")
# The hit flags (crits): readable on Forever, unlike the amounts. /sab dots counts what the target's hits show,
# readable or secret, and only under the target's token (the same hit comes again under its nameplate's).
dm.execute("""
    __fire('UNIT_COMBAT', 'target', 'WOUND', 'CRITICAL', __secret(), 1)
    __fire('UNIT_COMBAT', 'nameplate1', 'WOUND', 'CRITICAL', __secret(), 1)
    __fire('UNIT_COMBAT', 'target', 'WOUND', __secret(), __secret(), 1)
""")
run(dm, 0.05)
jet = dm.eval("__m().liquids[1].liquid.jet")
check(dm.eval("__m().liquids[1].themeKey") == "blood" and jet is not None and jet.density > 1,
      "a crit on the bleeding target makes its bleed gush")
flags = [m for m in dm.eval("__ns.Dots.Debug(0)").values() if m.startswith("Hit flags")]
check(len(flags) == 1 and flags[0].startswith("Hit flags on the target: readable (CRITICAL 1, none ")
      and flags[0].endswith("), secret 1"),
      f"/sab dots counts the target's hit flags, readable and secret ({flags})")
run(dm, 5.5)  # its last tick, due 12 s after the cast, has a moment to land
check(dm.eval("__total()") == 0 and not dm.eval("__m().clip.shown"), "gone once its 12 seconds are up")
dm.execute("__cast(6546, 'Cast-4'); __fire('UNIT_COMBAT', 'target', 'DODGE', '', 0, 1)")
run(dm, 0.3)
check(dm.eval("__total()") == 0, "a Rend dodged as it is cast is dropped")
dm.execute("""
    __target = { guid = 'Creature-0-1-2-3-524-0003', name = 'Rockhide Boar' }
    __fire('PLAYER_TARGET_CHANGED')
    __cast(172, 'Cast-5')
""")
for _ in range(4):
    run(dm, 1.6)
    dm.execute("__fire('UNIT_COMBAT', 'target', 'WOUND', '', 40, 1)")
run(dm, 0.5)
check(dm.eval("__total()") == 0,
      "with hit amounts readable, a DoT whose ticks never come is still dropped (resisted or immune)")
# A rogue's poisons: a weapon coating, never cast on the mob. Its ticks are known by their school alone, the
# amounts secret as on Forever.
dm.execute("""
    __spells[2823] = { 'Deadly Poison', 'Coats a weapon with poison that lasts for 30 min. Each strike has a 30% '
        .. 'chance of poisoning the enemy for 36 Nature damage over 12 sec. Stacks up to 5 times on a single target.' }
    __spells[8679] = { 'Instant Poison', 'Coats a weapon with poison that lasts for 30 min. Each strike has a 20% '
        .. 'chance of poisoning the enemy which instantly inflicts 19 to 25 Nature damage.' }
    function __nature() __fire('UNIT_COMBAT', 'target', 'WOUND', '', __secret(), 8) end
    __target = { guid = 'Creature-0-1-2-3-524-0004', name = 'Rockhide Boar' }
    __fire('PLAYER_TARGET_CHANGED')
    __fire('UNIT_COMBAT', 'target', 'WOUND', '', __secret(), 1)
""")
run(dm, 0.3)
dm.execute("__nature()")
run(dm, 0.3)
check(dm.eval("__total()") == 0, "a Nature hit with no poison on the weapons is not a poison")
dm.execute("__cast(2823, 'Cast-6'); __weapons.mainHand = true")
run(dm, 0.3)
check(dm.eval("__total()") == 0 and dm.eval("SmoothAnimatedBarsDB.dotPoisons.dots['Deadly Poison'].total") == 36,
      "coating a weapon with Deadly Poison puts nothing on the target, and is remembered across reloads")
dm.execute("__nature()")
run(dm, 0.3)
check(dm.eval("__total()") == 27 and dm.eval("__m().clip.shown") and dm.eval("__d(1).themeKey") == "plague",
      f"its first Nature tick on the boar: three ticks of 9 to come, one Plague liquid ({dm.eval('__total()')})")
SKULLS = """(function()
    local out = {}
    for _, f in ipairs(__frames) do
        if f.kind == 'PlayerModel' and f.shown then out[#out + 1] = f end
    end
    return out
end)()"""
check(dm.eval("""(function()
    local skulls = """ + SKULLS + """
    if #skulls < 6 then return false end
    for _, f in ipairs(skulls) do
        local at = f.points.CENTER
        if f.model ~= 166881 or not at or at.rel ~= __d(1).clampFill or f.modelAlpha < 0 or f.modelAlpha > 1
            or f.level <= TargetFrame:GetFrameLevel() then return false end
    end
    return true
end)()"""), "the poison landing sends up a burst of the game's own skull (Skull.m2), on the end of its liquid, over the frame")
check(dm.eval("__d(1).clamp.points.TOPLEFT.rel == TargetFrame.healthbar and __d(1).clamp.points.BOTTOMRIGHT.rel == __m().proxy.fill")
      and dm.eval("issecretvalue(__d(1).clamp.max)") and dm.eval("__d(1).clamp.reverse"),
      "the skulls' place is held inside the bar: from its left edge to the health's, over the target's secret health")
check(dm.eval("""(function()
    local l, motes, fumes = __d(1).liquid, false, false
    for _, em in ipairs(l.ambient or {}) do
        if em.texture == 'Mote' then motes = true end
        if em.texture == 'Wisp' then fumes = true end
    end
    return l.burst.texture == 'Glow' and motes and fumes
end)()"""), "and the liquid glows with green motes among Plague's fumes")
check(dm.eval("__d(1).liquid.theme.fillB[1] < __ns.Themes.Get('plague').fillB[1]")
      and dm.eval("__ns.Themes.Get('plague').fillB[1]") == 0.75,
      "in a darker green than Plague's, which the bars' own Plague theme keeps")
run(dm, 1.2)
dm.execute("__nature()")
run(dm, 1.5)
dm.execute("__nature()")
run(dm, 0.3)
check(dm.eval("__total()") == 18, f"a Nature hit off its rhythm is not taken; the next tick is ({dm.eval('__total()')})")
dm.execute("__cast(6546, 'Cast-7')")
run(dm, 0.3)
check(dm.eval("__total()") == 46 and dm.eval("__d(1).themeKey") == "plague" and dm.eval("__d(2).themeKey") == "blood",
      "Rend joins it as Blood behind the poison")
run(dm, 2.4)
dm.execute("__nature()")
run(dm, 0.3)
dm.execute("__physical()")  # Rend's own ticks, their amounts hidden too
run(dm, 2.7)
dm.execute("__nature()")  # the last of its four ticks
run(dm, 0.3)
dm.execute("__physical()")
run(dm, 2.7)
dm.execute("__nature()")  # and one more: it was put on again meanwhile
run(dm, 0.3)
check(dm.eval("__total()") == 27 + 14,
      f"ticking on past its end, the poison starts again from that tick, next to Rend's last two ({dm.eval('__total()')})")
dm.execute("""
    __cast(8679, 'Cast-8')
    __target = { guid = 'Creature-0-1-2-3-524-0005', name = 'Rockhide Boar' }
    __fire('PLAYER_TARGET_CHANGED')
""")
run(dm, 0.3)
dm.execute("__nature()")
run(dm, 0.3)
check(dm.eval("__total()") == 0, "with Instant Poison on as well, one Nature hit could be either: nothing yet")
run(dm, 2.7)
dm.execute("__nature()")
run(dm, 0.3)
check(dm.eval("__total()") == 18, f"a second a tick later is Deadly Poison's: two ticks seen, 18 to come ({dm.eval('__total()')})")
run(dm, 12)
dm.execute("""
    __weapons.mainHand = false
    __target = { guid = 'Creature-0-1-2-3-524-0006', name = 'Rockhide Boar' }
    __fire('PLAYER_TARGET_CHANGED')
""")
run(dm, 0.3)
dm.execute("__nature()")
run(dm, 3)
dm.execute("__nature()")
run(dm, 0.3)
check(dm.eval("__total()") == 0 and dm.eval("SmoothAnimatedBarsDB.dotPoisons.dots['Deadly Poison']") is None,
      "weapons the game says are bare: the poisons are forgotten")
check(dm.eval("(__ns.Dots.parseCoating(__spells[8679][2]))") == "direct"
      and dm.eval("(__ns.Dots.parseCoating('Coats a weapon with poison that lasts for 30 min. Each strike has a 30% "
                  "chance of poisoning the enemy, slowing their movement speed by 50% for 12 sec.'))") is None
      and dm.eval("(__ns.Dots.parseDot(__spells[2823][2]))") is None,
      "coating text: a poison that strikes at once, one that only slows, and a coating is never a cast DoT")
dm.execute("__target.dead = true")
run(dm, 0.2)
dm.execute("SlashCmdList.SMOOTHANIMATEDBARS('dots')")
check(any(m.startswith("|cff40d060Smooth Animated Bars|r DoT marker: on") for m in chat(dm))
      and any("POISON Deadly Poison worn off" in m for m in chat(dm))
      and any("Poison on the weapons: none" in m for m in chat(dm)), "/sab dots reports the marker and the tracking")
check(not any("Error in" in m or "Error " in m for m in chat(dm)), "no errors (the target's health stayed secret)")
dm.execute("__settings.dots:SetValue(false)")
run(dm, 0.2)
check(not dm.eval("__ns.Dots.IsEnabled()") and not dm.eval(LISTENING) and not dm.eval("__m().clip.shown"),
      "off again: tracking stops and listens to nothing")
check(dm.eval("(select(2, __ours(TargetFrame.healthbar))).useParentLevel") and not dm.eval(TARGET_COPY),
      "and the health liquid is back at its bar's level, with no copies of its text")
check(dm.eval("(__ns.Dots.parseDot('Transfers 15 health from the target to the caster every 3 sec. Lasts 30 sec.'))") == 150
      and dm.eval("(__ns.Dots.parseDot('Heals the target of 830 damage over 15 sec.'))") is None
      and dm.eval("(__ns.Dots.parseDot('Finishing move. 1 point : 24 damage over 12 sec. 5 points: 120 damage over 12 sec.', 5))") == 120,
      "spell text: drains, heals over time and finishers")

dd = session("{ setupDone = true, dots = true }", "__addons.DoesItDie = true")
run(dd, 0.3)
check(not dd.eval("__ns.Dots.IsEnabled()") and any("DoesItDie is loaded" in m for m in chat(dd)),
      "with DoesItDie loaded the marker stays off and says why")

# The poison tracking is untried in game, so nothing in it may raise an error: bad saved data is dropped, and an
# error inside it turns only it off.
dp = session("{ setupDone = true, dots = true, dotPoisons = { dots = { Bad = { name = 'Bad', total = 'lots' }, "
             "['Deadly Poison'] = 'x' }, directUntil = 'soon' } }")
dp.execute("""
    __spells[172] = { 'Corruption', 'Corrupts the target, causing 90 Shadow damage over 18 sec.' }
    __spells[2823] = { 'Deadly Poison', 'Coats a weapon with poison that lasts for 30 min. Each strike has a 30% '
        .. 'chance of poisoning the enemy for 36 Nature damage over 12 sec.' }
    __weapons.mainHand = true
    function __cast(id, guid)
        __fire('UNIT_SPELLCAST_SENT', 'player', __target.name, guid, id)
        __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', guid, id)
    end
    function __nature() __fire('UNIT_COMBAT', 'target', 'WOUND', '', __secret(), 8) end
    __target = { guid = 'Creature-0-1-2-3-524-0001', name = 'Rockhide Boar' }
    __fire('PLAYER_TARGET_CHANGED')
""")
run(dp, 0.3)
dp.execute("__nature(); __fire('UNIT_COMBAT', 'target', 'WOUND', '', __secret(), __secret())")
run(dp, 0.3)
check(dp.eval("(__ns.Dots.Target())") == 0 and dp.eval("next(SmoothAnimatedBarsDB.dotPoisons.dots)") is None
      and not any("Error in" in m for m in chat(dp)),
      "saved poisons that make no sense are dropped, and a secret school is left alone, without an error")
dp.execute("__cast(2823, 'Cast-1'); SmoothAnimatedBarsDB.dotPoisons.dots = 5")
run(dp, 0.3)
dp.execute("__nature(); __cast(172, 'Cast-2')")
run(dp, 0.3)
dp.execute("SlashCmdList.SMOOTHANIMATEDBARS('dots')")
check(not any("Error in" in m for m in chat(dp)) and dp.eval("(__ns.Dots.Target())") == 90
      and any("tracking off after an error" in m for m in chat(dp))
      and any("ERROR in the poison tracking" in m for m in chat(dp)),
      "an error in the poison tracking prints nothing in chat, turns only it off (Corruption still shows), "
      "and /sab dots says so")
dp.execute("__nature()")
run(dp, 0.3)
check(dp.eval("(__ns.Dots.Target())") == 90 and not any("Error in" in m for m in chat(dp)),
      "and it stays off quietly")

# Other client languages (Locale*.lua, from DoesItDie): their spell text reads as the English does.
dl = session("{ setupDone = true, dots = true }")
dl.execute("""
    function __read(desc, points)
        local total, school, duration = __ns.Dots.parseDot(desc, points)
        return tostring(total) .. '/' .. tostring(school) .. '/' .. tostring(duration)
    end
""")
LANGUAGE_DOTS = [
    ("French", "Corrompt la cible et lui inflige 40 points de dégâts d'Ombre en 12 sec.", None, "40/32/12"),
    ("French, a non-breaking space", "Immole la cible et lui inflige 11 points de dégâts de Feu, puis 20 points "
     "de dégâts de Feu supplémentaires en 15 sec.", None, "20/4/15"),
    ("French finisher", "Coup de grâce qui fait saigner la cible. 1 point : 44 points de dégâts en 12 sec. "
     "5 points : 120 points de dégâts en 12 sec.", 5, "120/1/12"),
    ("German", "Verdirbt das Ziel und verursacht 12 Sek. lang 40 Punkt(e) Schattenschaden.", None, "40/32/12"),
    ("Spanish", "Corrompe al objetivo y le inflige 40 p. de daño de las Sombras durante 12 s.", None, "40/32/12"),
    ("Portuguese", "Corrompe o alvo, causando 40 de dano de Sombra ao longo de 12 s.", None, "40/32/12"),
    ("Russian", "Поражает цель порчей, нанося 40 ед. урона от темной магии за 12 сек.", None, "40/32/12"),
    ("Korean", "대상을 타락시켜 12초에 걸쳐 총 40의 암흑 피해를 입힙니다.", None, "40/32/12"),
    ("Chinese", "腐蚀目标，在12秒内造成总计40点暗影伤害。", None, "40/32/12"),
]
for label, desc, points, want in LANGUAGE_DOTS:
    dl.globals()["__desc"] = desc
    got = dl.eval(f"__read(__desc, {points or 'nil'})")
    check(got == want, f"{label} spell text reads as a DoT ({got}, wanted {want})")
# Forever's own tooltip text in every language (Wowhead's Forever data), each case a fix or a spell that matters:
# "dot" is total/school/duration (null: must read as no DoT), "combo" the points a builder awards, "finisher"
# whether it is a combo point finisher.
with open(os.path.join(HERE, "language_cases.json"), encoding="utf-8") as f:
    LANGUAGE_CASES = json.load(f)
wrong = []
for case in LANGUAGE_CASES:
    dl.globals()["__desc"] = case["desc"]
    if "dot" in case:
        got = dl.eval(f"__read(__desc, {case['points'] or 'nil'})")
        want = case["dot"] or "nil/nil/nil"
    elif "combo" in case:
        got, want = dl.eval("__ns.Dots.comboPointsAwarded(__desc)"), case["combo"]
    else:
        got, want = bool(dl.eval("__ns.Dots.isFinisher(__desc)")), case["finisher"]
    if got != want:
        wrong.append(f"{case['label']}: {got}, wanted {want}")
check(not wrong, f"Forever's spell text in every language: {len(LANGUAGE_CASES)} cases"
      + "".join("\n         " + w for w in wrong))
dl.execute("""
    __spells[172] = { 'Corruption', "Corrompt la cible et lui inflige 90 points de dégâts d'Ombre en 18 sec." }
    __spells[1079] = { 'Déchirure', 'Coup de grâce qui fait saigner la cible. 1 point : 44 points de dégâts en 12 sec.' }
    __spells[6603] = { 'Attaque', 'Attaque la cible.' }
    function __cast(id, guid)
        __fire('UNIT_SPELLCAST_SENT', 'player', __target.name, guid, id)
        __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', guid, id)
    end
    __target = { guid = 'Creature-0-1-2-3-524-0001', name = 'Sanglier rochecuir' }
    __fire('PLAYER_TARGET_CHANGED')
""")
run(dl, 0.3)
dl.execute("__cast(172, 'Cast-1'); __cast(6603, 'Cast-2')")
run(dl, 0.3)
dl.execute("SlashCmdList.SMOOTHANIMATEDBARS('dots')")
check(dl.eval("(__ns.Dots.Target())") == 90 and dl.eval("__ns.Dots.parseDot('Attaque la cible.')") is None
      and not any("Error in" in m for m in chat(dl)),
      "a French Corruption cast shows on the marker; text that is not a DoT in any language reads as none")
check(any("NOT READ Attaque (id 6603)" in m for m in chat(dl))
      and not any("NOT READ Corruption" in m for m in chat(dl)),
      "/sab dots lists a description no language read, so a player can send its wording")

POISON_SETUP = """
    __spells[2823] = { 'Deadly Poison', 'Coats a weapon with poison that lasts for 30 min. Each strike has a 30% '
        .. 'chance of poisoning the enemy for 36 Nature damage over 12 sec.' }
    __weapons.mainHand = true
    function __cast(id, guid)
        __fire('UNIT_SPELLCAST_SENT', 'player', __target.name, guid, id)
        __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', guid, id)
    end
    function __nature() __fire('UNIT_COMBAT', 'target', 'WOUND', '', __secret(), 8) end
    function __d(i) return (__ns.Marker.State()).liquids[i] end
    __target = { guid = 'Creature-0-1-2-3-524-0001', name = 'Rockhide Boar' }
    __fire('PLAYER_TARGET_CHANGED')
"""
sk = session("{ setupDone = true, dots = true }")
sk.execute(POISON_SETUP)
run(sk, 0.3)
sk.execute("__cast(2823, 'Cast-1')")
run(sk, 0.3)
sk.execute("__nature()")
run(sk, 1.2)
moved = sk.eval("(function() local n = 0 for _, f in ipairs(" + SKULLS + ") do if f.points.CENTER.y > 4 then n = n + 1 end end return n end)()")
check(moved > 0 and sk.eval("#" + SKULLS) <= 16, f"the skulls rise off the liquid ({moved} risen), at most 16 at once")
sk.execute("__settings.sparkles:SetValue(false); __settings.ambient:SetValue(false)")
run(sk, 3)
check(sk.eval("#" + SKULLS) == 0, "with Sparkles and Ambient off, no more skulls")
sk.execute("__settings.sparkles:SetValue(true); __settings.ambient:SetValue(true)")
run(sk, 1.5)
check(sk.eval("#" + SKULLS) > 0, "on again: they drift up while the poison runs")
sk.execute("__target = nil; __fire('PLAYER_TARGET_CHANGED')")
run(sk, 0.3)
check(sk.eval("#" + SKULLS) == 0 and not any("Error in" in m for m in chat(sk)), "no target: the skulls go with the marker")

# Where no model frame can be made, the liquid throws up the addon's drawn skull instead.
sf = session("{ setupDone = true, dots = true }", """
    local create = CreateFrame
    CreateFrame = function(kind, ...)
        if kind == 'PlayerModel' then error('no model frames here') end
        return create(kind, ...)
    end
""")
sf.execute(POISON_SETUP)
run(sf, 0.3)
sf.execute("__cast(2823, 'Cast-1')")
run(sf, 0.3)
sf.execute("__nature()")
run(sf, 0.3)
check(sf.eval("""(function()
    local l, flying = __d(1).liquid, false
    for _, mote in ipairs(l.motes) do
        if mote.active and mote.file == 'Skull' then flying = true end
    end
    return l.burst.texture == 'Skull' and flying
end)()""") and not any("Error in" in m for m in chat(sf)),
      "with no model frames, the liquid throws up the drawn skull instead, without an error")

print("== heal marker")
hm = session("{ setupDone = true }", "__player.class = 'PRIEST'")
run(hm, 0.5)
HEAL_EVENTS = """(function()
    for _, f in ipairs(__frames) do
        if not __ns.CastBar.ours[f] and f.events.UNIT_SPELLCAST_CHANNEL_START then return true end
    end
    return false
end)()"""
check(hm.eval("__ns.Core.db.heals") is True and hm.eval("__ns.Heals.IsEnabled()") and hm.eval(HEAL_EVENTS)
      and hm.eval("__ns.HealMarker.State() ~= nil") and not hm.eval("__ns.HealMarker.State().clip.shown"),
      "on by default: tracking, a marker on the player's health bar, nothing shown without heals")
hm.execute("""
    __spells[139] = { 'Renew', 'Heals the target of 830 damage over 15 sec.' }
    __spells[746] = { 'First Aid', 'Heals 66 damage over 6 sec.' }
    __spells[2061] = { 'Flash Heal', 'Heals a friendly target for 193 to 237.' }
    __spells[585] = { 'Smite', 'Smite an enemy for 15 to 20 Holy damage.' }
    function __h() return __ns.HealMarker.State() end
    function __hd(i) return __h().liquids[i] end
    function __heal() return (__ns.Heals.Player()) end
    function __send(id, guid, name) __fire('UNIT_SPELLCAST_SENT', 'player', name or 'Testchar', guid, id) end
    function __instant(id, guid, name)
        __send(id, guid, name)
        __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', guid, id)
    end
""")
hm.execute("__instant(585, 'Cast-0', 'Mottled Boar'); __send(585, 'Cast-00', 'Mottled Boar')"
           "; __fire('UNIT_SPELLCAST_START', 'player', 'Cast-00', 585); __fire('UNIT_SPELLCAST_STOP', 'player', 'Cast-00', 585)")
run(hm, 0.3)
check(hm.eval("__heal()") == 0 and not hm.eval("__h().clip.shown") and not any("Error in" in m for m in chat(hm)),
      "a spell that is not a heal, instant or cast: nothing shown, no error")
hm.execute("__spells[9999] = { 'Odd Heal', 'Restores a little health to a friendly target.' }; __instant(9999, 'Cast-01')")
check(any("UNREAD Odd Heal" in m for m in hm.eval("__ns.Heals.Debug(20)").values()),
      "a heal whose text cannot be read: its text goes to /sab heals")
hm.execute("__instant(139, 'Cast-1'); __renewAt = __now")


def renew():
    """What Renew (830 over 15 s, a tick every 3) still has to heal."""
    done = int((hm.eval("__now - __renewAt")) / 3 + 0.05)
    return max(0, 166 * (5 - done))


run(hm, 0.15)
check(hm.eval("__hd(1).liquid.energy") > 0.3, "a heal starting splashes the heal liquid")
run(hm, 1)
check(hm.eval("__heal()") == 830 and hm.eval("__h().clip.shown") and hm.eval("__hd(1).themeKey") == "holy"
      and hm.eval("__hd(1).pool.shown") and not hm.eval("__hd(2).pool.shown"),
      "Renew on yourself: 830 to come, one Holy liquid (a priest's heal)")
check(hm.eval("__hd(1).run.max == PlayerFrame.healthbar.max") and hm.eval("issecretvalue(__hd(1).run.max)")
      and hm.eval("__hd(1).run.value") == 830 and not hm.eval("__hd(1).run.reverse")
      and hm.eval("__hd(1).run.points.TOPLEFT.rel == __h().proxy.fill")
      and hm.eval("__hd(1).run.points.TOPLEFT.relPoint") == "TOPRIGHT"
      and hm.eval("__h().proxy.value == PlayerFrame.healthbar.value"),
      "its running total takes the health bar's secret range, filling on from the health's edge")
check(hm.eval("__hd(1).mover.points.TOPRIGHT.rel == __hd(1).fill") and hm.eval("__hd(1).mover.w") == 124
      and hm.eval("__hd(1).pool.points.TOPLEFT.rel == __h().proxy.fill") and hm.eval("__hd(1).pool.points.TOPLEFT.x") == -6
      and hm.eval("__hd(1).pool.points.BOTTOMRIGHT.rel == __h().clip")
      and hm.eval("__h().clip.points.BOTTOMRIGHT.rel == PlayerFrame.healthbar")
      and hm.eval("__h().clip.points.BOTTOMRIGHT.x") == 0 and hm.eval("__h().clip.clipsChildren"),
      "the heal liquid ends where the health will be, starts a little under the health's edge, cut at the bar's end")
check(hm.eval("__hd(1).seam.mover.shown") and hm.eval("__hd(1).pool.points.TOPLEFT.x") < 0,
      "under the health liquid, reaching back under its front, a seam of the health's colour on the meeting")
hm.execute("__absorb.whole = 40; PlayerFrame.healthbar.TotalAbsorbBar:Show()")
run(hm, 0.3)
check(hm.eval("__ns.Shield.State().clip.shown") and not hm.eval("__hd(1).seam.mover.shown")
      and hm.eval("__hd(1).pool.points.TOPLEFT.x") == 0,
      "with a shield up (the health liquid's front moved back to it): the heal from the health's edge past the shield, "
      "no seam (its health colour on the health's edge painted green over the shield, seen in game)")
hm.execute("PlayerFrame.healthbar.TotalAbsorbBar:Hide()")
run(hm, 2.0)
check(not hm.eval("__ns.Shield.State().clip.shown") and hm.eval("__hd(1).seam.mover.shown")
      and hm.eval("__hd(1).pool.points.TOPLEFT.x") < 0, "the shield gone, the heal is under the health liquid again")
HEAL_LAYERS = """(function(i)
    local m = __h()
    local mask = PlayerFrame.PlayerFrameContent.PlayerFrameContentMain.HealthBarsContainer.HealthBarMask
    local masked, free, top = 0, 0, -99
    for _, t in ipairs(m.liquids[i].liquid.textures) do
        if t.masks and t.masks[1] == mask then masked = masked + 1 else free = free + 1 end
        if t.layer == 'ARTWORK' and t.sub > top then top = t.sub end
    end
    local d = m.liquids[i]
    return masked > 0 and free == 64 and m.clip.useParentLevel and d.pool.useParentLevel and d.mover.useParentLevel
        and top
end)"""
check(hm.eval(HEAL_LAYERS + "(1)") == 2 and hm.eval(HEAL_LAYERS + "(2)") == -3,
      "cut by the bar's mask, motes free, at the bar's level, under the health liquid; the second under the first")
run(hm, 2)  # Renew's first tick, 3 s after the cast
check(hm.eval("__heal()") == 664, f"a tick lands every 3 seconds: 4 of 5 left, 664 to come ({hm.eval('__heal()')})")
hm.execute("__target = { guid = 'Player-1-00000002', name = 'Friend', friendly = true }; __fire('PLAYER_TARGET_CHANGED')")
hm.execute("__instant(139, 'Cast-2', 'Friend')")
run(hm, 0.3)
check(hm.eval("__heal()") == 664, "Renew on a friend: not yours to show")
hm.execute("__send(746, 'Cast-3'); __fire('UNIT_SPELLCAST_CHANNEL_START', 'player', 'Cast-3', 746)"
           "; __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', 'Cast-3', 746)")
run(hm, 0.3)
check(hm.eval("__heal()") == renew() + 66 and hm.eval("__hd(1).themeKey") == "holy" and hm.eval("__hd(2).themeKey") == "bandage"
      and hm.eval("__hd(2).pool.shown") and hm.eval("__hd(2).value") == renew() + 66,
      "a bandage on yourself: 66 more, a liquid of its own past the Holy one, its own success event not counted twice")
check(hm.eval("__hd(2).pool.points.TOPLEFT.rel == __hd(1).fill") and hm.eval("__hd(2).pool.points.TOPLEFT.x") == -6
      and hm.eval("__hd(2).mover.points.TOPRIGHT.rel == __hd(2).fill"),
      "the bandage's liquid starts on the Holy one's end")
check(hm.eval("__hd(2).liquid.burst.texture") == "Plus" and hm.eval("__hd(2).liquid.ambient[1].texture") == "Plus"
      and hm.eval("__hd(2).liquid.theme.fillB[1]") > 0.8 and hm.eval("__hd(1).liquid.burst.texture") != "Plus",
      "a bandage throws green pluses, as the game shows over a healed character, in the heals' spring green")
run(hm, 0.8)
check(hm.eval("__heal()") == renew() + 55, f"bandages tick every second ({hm.eval('__heal()')})")
hm.execute("__fire('UNIT_SPELLCAST_CHANNEL_STOP', 'player', 'Cast-3', 746)")
run(hm, 0.3)
check(hm.eval("__heal()") == renew(), "the bandage broken (or done): what it had left is gone")
for _ in range(120):
    run(hm, 1 / 60)
    if not hm.eval("__hd(2).pool.shown"):
        break
check(not hm.eval("__hd(2).pool.shown") and hm.eval("__hd(1).pool.shown"), "its liquid glides away, Renew's stays")
hm.execute("__target = nil; __fire('PLAYER_TARGET_CHANGED')")
hm.execute("__player.surname = 'Hootsman'; __send(2061, 'Cast-s1', 'Testchar Hootsman')"
           "; __fire('UNIT_SPELLCAST_START', 'player', 'Cast-s1', 2061)")
run(hm, 0.3)
full = hm.eval("__heal()") == renew() + 193
hm.execute("__fire('UNIT_SPELLCAST_STOP', 'player', 'Cast-s1', 2061)"
           "; __send(2061, 'Cast-s2', 'Testchar-Mockrealm'); __fire('UNIT_SPELLCAST_START', 'player', 'Cast-s2', 2061)")
run(hm, 0.3)
check(full and hm.eval("__heal()") == renew() + 193,
      "a cast sent at your name with Forever's surname, or with the realm, is on you")
hm.execute("__fire('UNIT_SPELLCAST_STOP', 'player', 'Cast-s2', 2061); __player.surname = nil")
run(hm, 0.3)
hm.execute("__send(2061, 'Cast-4', ''); __fire('UNIT_SPELLCAST_START', 'player', 'Cast-4', 2061)")
run(hm, 0.3)
check(hm.eval("__heal()") == renew() + 193, f"Flash Heal being cast on yourself: its lowest roll shows ({hm.eval('__heal()')})")
OWN, OTHERS = "PlayerFrame.healthbar.MyHealPredictionBar.Fill.alpha", "PlayerFrame.healthbar.OtherHealPredictionBar.Fill.alpha"
check(hm.eval(OWN) == 0 and hm.eval(OTHERS) == 0,
      "the game's predictions are hidden while the marker shows, yours and others' alike (the marker takes both over)")
hm.execute("__fire('UNIT_SPELLCAST_INTERRUPTED', 'player', 'Cast-4', 2061)")
run(hm, 0.3)
check(hm.eval("__heal()") == renew(), "interrupted: gone")
hm.execute("__settings.playerHealth:SetValue(false)")
run(hm, 0.3)
check(hm.eval("__hd(1).liquid.body.sub") == 3 and hm.eval("__hd(1).pool.points.TOPLEFT.x") == 0
      and hm.eval("__h().clip.shown"), "health liquid off: the heal liquid lies over the game's fill, from its edge")
hm.execute("__settings.playerHealth:SetValue(true)")
run(hm, 0.3)
check(hm.eval("__hd(1).liquid.body.sub") == -2, "and goes back under the liquid when it is on again")
# Seen in game: in combat the aura lookup said "none" for a Rejuvenation that was on the player.
hm.execute("__aurasReadable = true; __combat = true; __instant(139, 'Cast-A'); __renewAt = __now")
run(hm, 1)
check(hm.eval("__heal()") == renew() == 830, "in combat, a lookup that never found Renew's aura does not drop it")
hm.execute("__playerAuras[139] = { expirationTime = __now + 30 }")
run(hm, 0.6)
hm.execute("__playerAuras[139] = nil; __fire('UNIT_AURA', 'player')")
run(hm, 0.6)
check(hm.eval("__heal()") == renew(), "nor does its aura going missing in combat")
hm.execute("__combat = false; __fire('UNIT_AURA', 'player')")
run(hm, 0.3)
check(hm.eval("__heal()") == 0 and any("GONE Renew" in m for m in hm.eval("__ns.Heals.Debug(20)").values()),
      "out of combat, an aura seen and then gone (dispelled, cancelled): dropped")
hm.execute("__playerAuras[139] = { expirationTime = __now + 4.5 }; __instant(139, 'Cast-5')")
run(hm, 1)
check(hm.eval("__heal()") == 332, f"with its aura there, Renew follows the aura's time left ({hm.eval('__heal()')})")
hm.execute("__player.dead = true")
run(hm, 0.3)
check(not hm.eval("__h().clip.shown") and hm.eval(OWN) == 1, "dead: marker hidden, the game's prediction back")
hm.execute("__player.dead = false; __fire('PLAYER_DEAD')")
run(hm, 0.3)
check(hm.eval("__heal()") == 0, "and dying drops every heal")
hm.execute("SlashCmdList.SMOOTHANIMATEDBARS('heals')")
check(any("Heal marker (health): on" in m for m in chat(hm)) and any("HOT Renew" in m for m in chat(hm)),
      "/sab heals reports the marker and the tracking")
hm.execute("SlashCmdList.SMOOTHANIMATEDBARS('heals Druid HoT On Me')")
saved = "SmoothAnimatedBarsDB.healsProbe"
check(hm.eval(f"#{saved}") == 2 and hm.eval(f"{saved}[2].note") == "Druid HoT On Me"
      and any("HOT Renew" in m for m in hm.eval(f"{saved}[2].lines").values()),
      "and keeps the report in the saved variables, with a note, to read after /reload")
check(not any("Error in" in m for m in chat(hm)), "no errors (the player's health stayed secret)")
hm.execute("__settings.heals:SetValue(false)")
run(hm, 0.2)
check(not hm.eval("__ns.Heals.IsEnabled()") and not hm.eval(HEAL_EVENTS) and not hm.eval("__h().clip.shown"),
      "off: tracking stops and listens to nothing")
over, dur, direct = hm.eval("__ns.Heals.parseHeal('Heals a friendly target for 93 to 107 and another 98 over 21 sec.')")
check((over, dur, direct) == (98, 21, 93)
      and hm.eval("(__ns.Heals.parseHeal('Heals the target for 32 over 12 sec.'))") == 32
      and hm.eval("(__ns.Heals.parseHeal('Corrupts the target, causing 90 Shadow damage over 18 sec.'))") is None,
      "spell text: direct and over time, over time only, and a DoT is no heal")
dr = session("{ setupDone = true }", "__player.class = 'DRUID'")
dr.execute("""
    __spells[774] = { 'Rejuvenation', 'Heals the target for 32 over 12 sec.' }
    __fire('UNIT_SPELLCAST_SENT', 'player', 'Testchar', 'Cast-1', 774)
    __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', 'Cast-1', 774)
""")
run(dr, 0.5)
check(dr.eval("(__ns.Heals.Player())") == 32 and dr.eval("__ns.HealMarker.State().liquids[1].themeKey") == "nature",
      "a druid's Rejuvenation is Nature")
print("== food and drink")
fd = session("{ setupDone = true }", "__player.class = 'MAGE'; __player.power = 0")
fd.execute("""
    __spells[433] = { 'Food', 'Restores 61 health over 18 sec. Must remain seated while eating.' }
    __spells[430] = { 'Drink', 'Restores 151 mana over 18 sec. Must remain seated while drinking.' }
    __spells[18234] = { 'Refreshment', 'Restores 294 health and 294 mana over 18 sec. Must remain seated.' }
    __spells[133] = { 'Fireball', 'Hurls a fiery ball that causes 14 to 22 Fire damage.' }
    function __hp() return (__ns.HealMarker.State()) end
    function __mp() return select(2, __ns.HealMarker.State()) end
    function __use(id, guid)
        __fire('UNIT_SPELLCAST_SENT', 'player', '', guid, id)
        __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', guid, id)
    end
""")
fd.execute("__use(433, 'Cast-1'); __use(430, 'Cast-2')")
run(fd, 1)
check(fd.eval("(__ns.Heals.Player())") == 61 and fd.eval("(__ns.Heals.Mana())") == 151,
      "eating and drinking: 61 health and 151 mana on the way, the drink not standing you up from the food")
check(fd.eval("__hp().liquids[1].themeKey") == "honey" and fd.eval("__hp().clip.shown")
      and fd.eval("__mp().liquids[1].themeKey") == "nagrand" and fd.eval("__mp().clip.shown")
      and fd.eval("__mp().bar == PlayerFrame.manabar") and fd.eval("__mp().liquids[1].run.max == PlayerFrame.manabar.max")
      and fd.eval("__mp().spec.mask == PlayerFrame.manabar.ManaBarMask"),
      "food as Honey ahead of the health, drink as Nagrand ahead of the mana, on the mana bar's secret range and mask")
SEAM = """(function()
    local s = __mp().liquids[1].seam
    local before = __ns.Bars.Liquid(PlayerFrame.manabar)
    local r = before.gradC:GetRGBA()
    local width, differ = nil, false
    for _, t in ipairs(s.rows) do
        if width and t.w ~= width then differ = true end
        width = t.w
    end
    local a = s.mover.points.TOPRIGHT
    return s.mover.shown and a.rel == __mp().proxy.fill and a.relPoint == 'TOPRIGHT' and differ
        and s.rows[1].vc[1] == r and s.rows[1].layer == 'ARTWORK' and s.rows[1].sub == 7
        and s.rows[1].masks[1] == PlayerFrame.manabar.ManaBarMask
end)()"""
check(fd.eval(SEAM), "a seam of the mana's colour lies above the drink on the mana's edge, following its waves slice by slice")
fd.execute("__settings.playerPower:SetValue(false)")
run(fd, 0.3)
check(not fd.eval("__mp().liquids[1].seam.mover.shown") and fd.eval("__mp().clip.shown"),
      "with the mana liquid off there is no front to follow: no seam")
fd.execute("__settings.playerPower:SetValue(true)")
run(fd, 0.5)
INFLOW = """(function(bar, source)
    -- Motes in the bar's own liquid moving back from its front, in the incoming liquid's colours.
    local n = 0
    for _, m in ipairs(__ns.Bars.Liquid(bar).motes) do
        if m.active and m.vx < 0 and m.r1 == source.theme.splashFrom[1] and m.g1 == source.theme.splashFrom[2] then
            n = n + 1
        end
    end
    return n
end)"""
check(fd.eval(INFLOW + "(PlayerFrame.manabar, __mp().liquids[1].liquid)") > 0
      and fd.eval(INFLOW + "(PlayerFrame.healthbar, __hp().liquids[1].liquid)") > 0,
      "they pour in: the drink's motes drift back into the mana liquid, the food's into the health")
run(fd, 2.2)
check(fd.eval("(__ns.Heals.Player())") < 61 and fd.eval("(__ns.Heals.Mana())") < 151, "both tick down")
fd.execute("__fire('PLAYER_STARTED_MOVING')")
run(fd, 1.8)
check(fd.eval("(__ns.Heals.Player())") == 0 and fd.eval("(__ns.Heals.Mana())") == 0
      and fd.eval(INFLOW + "(PlayerFrame.manabar, __mp().liquids[1].liquid)") == 0,
      "moving stands you up: food and drink end, and stop pouring in")
fd.execute("__use(18234, 'Cast-3')")
run(fd, 0.5)
both = fd.eval("(__ns.Heals.Player())") == 294 and fd.eval("(__ns.Heals.Mana())") == 294
fd.execute("__use(133, 'Cast-4')")
run(fd, 0.3)
check(both and fd.eval("(__ns.Heals.Player())") == 0 and fd.eval("(__ns.Heals.Mana())") == 0,
      "food and drink in one feeds both bars; casting anything else stands you up")
fd.execute("__player.power = 1; __use(430, 'Cast-5')")
run(fd, 0.5)
check(not fd.eval("__mp().clip.shown"), "with rage on the power bar (a druid's bear form), no drink marker")
fd.execute("SlashCmdList.SMOOTHANIMATEDBARS('heals')")
check(any("Heal marker (mana)" in m for m in chat(fd)) and any("REST Drink" in m for m in chat(fd))
      and not any("Error in" in m for m in chat(fd)), "/sab heals reports both markers; no errors")
check(fd.eval("(__ns.Heals.parseRest('Restores 2148 health and 4410 mana over 30 sec.'))") == 2148
      and fd.eval("(__ns.Heals.parseRest('Heals the target for 32 over 12 sec.'))") is None,
      "food text read; a heal is not food")
print("== other players' heals")
# What the game predicts others will heal you for (the heal prediction calculator's amountFromOthers, secret), shown as a
# liquid of its own after yours while the game shows its own bar for them, which the marker takes over.
oh = session()
oh.execute("""
    function __m() return (__ns.HealMarker.State()) end
    function __o() return __m().others end
    __OTHERS = PlayerFrame.healthbar.OtherHealPredictionBar
    function __heal_other(unit, amount, region)
        __incoming[unit] = { others = amount }
        if amount > 0 then region:Show() else region:Hide() end -- as the game does (UpdateFillBar)
        __fire('UNIT_HEAL_PREDICTION', unit)
    end
""")
run(oh, 0.3)
check(oh.eval("__o() ~= nil") and not oh.eval("__m().clip.shown") and oh.eval("__o().themeKey") == "others",
      "the player frame's marker has a liquid for others' heals, nothing shown while nobody heals you")
oh.execute("__heal_other('player', 150, __OTHERS)")
run(oh, 0.3)
check(oh.eval("__m().clip.shown and __o().pool.shown") and oh.eval("issecretvalue(__o().run.value)")
      and oh.eval("__o().run.max") is not None,
      "a heal another player is casting on you: their liquid shows, laid out by the game's secret amount")
check(oh.eval("__OTHERS.Fill.alpha") == 0 and oh.eval("PlayerFrame.healthbar.MyHealPredictionBar.Fill.alpha") == 0,
      "and the game's bar for others' heals is taken over (transparent) while it shows")
check(oh.eval("""(function()
    local d = __o()
    local motes = {}
    for _, mote in ipairs(d.liquid.motes) do motes[mote.tex] = true end
    for _, t in ipairs(d.liquid.textures) do
        if not motes[t] and d.liquid.drawLayers[t][1] == "ARTWORK" and t.layer ~= "BORDER" then return false end
    end
    return d.seam ~= nil and d.seam.mover.shown
end)()"""), "drawn in BORDER, under your heal liquids' ARTWORK, with a seam of the health's front over its start")
oh.execute("__heal_other('player', 0, __OTHERS)")
run(oh, 0.2)
lingered = oh.eval("__o().pool.shown")
run(oh, 0.6)
check(lingered and not oh.eval("__o().pool.shown") and not oh.eval("__m().clip.shown")
      and oh.eval("__OTHERS.Fill.alpha") == 1,
      "the heal landed: their liquid drains into the health for a moment, then the game's bar is given back")
oh.execute("""__OTHERS.IsShown = function() return __secret(true) end
    __incoming.player = { others = 90 }
    __fire('UNIT_HEAL_PREDICTION', 'player')""")
run(oh, 0.3)
check(oh.eval("__o().pool.shown") and oh.eval("issecretvalue(__o().pool.alpha)"),
      "where the game's answer is secret, their liquid shows faded by it (SetAlphaFromBoolean), never compared")
oh.execute("__OTHERS.IsShown = nil; __OTHERS:Hide(); __incoming.player = nil")
run(oh, 0.8)
check(not oh.eval("__o().pool.shown"), "and goes with it")
# The calculator giving nothing while your own Renew shows: the game's bar for others' heals is left to show them.
oh.execute("""__udhp = UnitGetDetailedHealPrediction
    UnitGetDetailedHealPrediction = function() error("no prediction") end
    __spells[139] = { 'Renew', 'Heals the target of 830 damage over 15 sec.' }
    __fire('UNIT_SPELLCAST_SENT', 'player', 'Testchar', 'Cast-O1', 139)
    __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', 'Cast-O1', 139)
    __OTHERS:Show()""")
run(oh, 0.3)
check(oh.eval("__m().clip.shown") and not oh.eval("__o().pool.shown") and oh.eval("__OTHERS.Fill.alpha") == 1,
      "the calculator giving no answer: with your own heal showing, the game's bar for others' heals is left showing")
oh.execute("UnitGetDetailedHealPrediction = __udhp; __OTHERS:Hide(); __fire('PLAYER_DEAD')")
run(oh, 2)
check(oh.eval("(__ns.Heals.Player())") == 0 and not oh.eval("__m().clip.shown"), "(your Renew gone)")
# A party member, their marker resting until the game says heals on them changed.
oh.execute("""
    __units.party1 = { isOtherPlayer = true, class = 'MAGE', name = 'Alys', guid = 'Player-1-00000002' }
    local f = PartyFrame.MemberFrame1
    for _, b in ipairs({ f.HealthBarContainer.HealthBar, f.ManaBar }) do b:SetMinMaxValues(0, __secret()); b:SetValue(__secret()) end
    f:Show()
    __fire('GROUP_ROSTER_UPDATE')
    __PBAR = f.HealthBarContainer.HealthBar
    function __pm() return select(4, __ns.HealMarker.State())[__PBAR] end
""")
run(oh, 1.3)
oh.execute("__heal_other('party1', 120, __PBAR.OtherHealPredictionBar)")
run(oh, 0.3)
check(oh.eval("__pm().clip.shown and __pm().others.pool.shown") and oh.eval("__PBAR.OtherHealPredictionBar.Fill.alpha") == 0,
      "another player healing a party member: their marker wakes and shows it, the game's bar taken over")
oh.execute("__heal_other('party1', 0, __PBAR.OtherHealPredictionBar)")
run(oh, 0.8)
check(not oh.eval("__pm().clip.shown") and oh.eval("__PBAR.OtherHealPredictionBar.Fill.alpha") == 1
      and oh.eval("__pm().othersWake") is None, "and rests again after, no longer woken")
# Their look by who is casting: the amounts are secret, so group members' heal casts say whose heals they are.
oh.execute("""
    __units.party2 = { isOtherPlayer = true, class = 'PRIEST', name = 'Pria', guid = 'Player-1-00000003' }
    __units.party3 = { isOtherPlayer = true, class = 'DRUID', name = 'Drue', guid = 'Player-1-00000004' }
    __spells[2061] = { 'Flash Heal', 'Heals a friendly target for 193 to 237.' }
    __spells[585] = { 'Smite', 'Smite an enemy for 15 to 20 Holy damage.' }
    __spells[8936] = { 'Regrowth', 'Heals a friendly target for 93 to 107 and another 98 over 21 sec.' }
""")
oh.execute("__fire('UNIT_SPELLCAST_START', 'party2', 'Cast-P1', 585)")
oh.execute("__heal_other('party1', 120, __PBAR.OtherHealPredictionBar)")
run(oh, 0.3)
check(oh.eval("__pm().others.pool.shown") and oh.eval("__pm().others.themeKey") == "others",
      "others' heals with no heal being cast (a priest's Smite is no heal): the shared silvery teal")
oh.execute("__fire('UNIT_SPELLCAST_START', 'party2', 'Cast-P2', 2061)")
run(oh, 0.2)
check(oh.eval("__pm().others.themeKey") == "holy", "a priest casting a heal: others' heals take the Holy look")
oh.execute("__fire('UNIT_SPELLCAST_START', 'party3', 'Cast-D1', 8936)")
run(oh, 0.2)
check(oh.eval("__pm().others.themeKey") == "others", "a druid healing too: mixed, so the shared look again")
oh.execute("__fire('UNIT_SPELLCAST_STOP', 'party2', 'Cast-P2', 2061)")
run(oh, 0.2)
check(oh.eval("__pm().others.themeKey") == "others", "the priest's cast just ended: kept a moment, while its heal lands")
run(oh, 0.6)
check(oh.eval("__pm().others.themeKey") == "nature", "then the druid's, still coming: Nature")
oh.execute("__fire('UNIT_SPELLCAST_STOP', 'party3', 'Cast-D1', 8936); __heal_other('party1', 0, __PBAR.OtherHealPredictionBar)")
run(oh, 0.2)
check(oh.eval("__pm().others.themeKey") == "nature", "the heal landed: the liquid keeps its look as it drains")
run(oh, 0.8)
# A paladin's Holy Light on another class's client: no text until the client loads it (seen in game: the shared look).
oh.execute("""
    __units.party2 = { isOtherPlayer = true, class = 'PALADIN', name = 'Pala', guid = 'Player-1-00000003' }
    __spells[635] = { 'Holy Light', '', helpful = true }
    __spells[1022] = { 'Blessing', '' }
    __fire('UNIT_SPELLCAST_START', 'party2', 'Cast-L1', 635)
""")
oh.execute("__heal_other('party1', 120, __PBAR.OtherHealPredictionBar)")
run(oh, 0.3)
check(oh.eval("__pm().others.themeKey") == "holy" and oh.eval("__spellLoads[635]") == 1,
      "a heal whose text the client has not loaded yet: taken as a heal as the game calls it helpful, Holy for a "
      "paladin, and its text asked for")
oh.execute("__fire('UNIT_SPELLCAST_STOP', 'party2', 'Cast-L1', 635); __fire('UNIT_SPELLCAST_START', 'party2', 'Cast-L2', 1022)")
oh.execute("__heal_other('party1', 0, __PBAR.OtherHealPredictionBar)")
run(oh, 1)
casts = [m for m in oh.eval("__ns.HealMarker.Debug()").values() if m.startswith("Group cast:")]
check(any("party2 cast 635: helpful, holy at anyone" in m for m in casts) and any("party2 cast 1022: no text" in m for m in casts),
      "/sab heals lists the group's casts and what was read of each")
# Whose heal it is, by the caster's target where the game says.
oh.execute("""__units.party3 = { isOtherPlayer = true, class = 'DRUID', name = 'Drue', guid = 'Player-1-00000004' }
    __unitTargets.party3 = 'party2'
    __fire('UNIT_SPELLCAST_START', 'party3', 'Cast-D2', 8936)""")
oh.execute("__heal_other('party1', 120, __PBAR.OtherHealPredictionBar)")
run(oh, 0.3)
check(oh.eval("__pm().others.themeKey") == "others",
      "a druid healing another member: not this one's (heals still coming here that no cast accounts for: shared look)")
oh.execute("__fire('UNIT_SPELLCAST_STOP', 'party3', 'Cast-D2', 8936); __unitTargets.party3 = 'party1'; "
           "__fire('UNIT_SPELLCAST_START', 'party3', 'Cast-D3', 8936)")
run(oh, 0.3)
check(oh.eval("__pm().others.themeKey") == "nature", "the druid healing this member: Nature")
# A cast whose end never comes (a loading screen, the caster out of sight) is over after CAST_MAX.
run(oh, 10.5)
check(oh.eval("__pm().others.themeKey") == "others", "a cast whose end was never seen is let go after a while")
oh.execute("__heal_other('party1', 0, __PBAR.OtherHealPredictionBar); __unitTargets.party3 = nil")
run(oh, 1)
# Seen in game: a druid's heals on party and raid frames in the shared look. Rejuvenation is instant (no cast start)
# and Regrowth heals on after its cast, so a heal over time is kept from its cast's success for its length.
oh.execute("""__spells[774] = { 'Rejuvenation', 'Heals the target for 32 damage over 12 sec.' }
    __unitTargets.party3 = 'party1'
    __fire('UNIT_SPELLCAST_SUCCEEDED', 'party3', 'Cast-R1', 774)
    __heal_other('party1', 120, __PBAR.OtherHealPredictionBar)""")
run(oh, 0.3)
check(oh.eval("__pm().others.themeKey") == "nature", "a druid's instant Rejuvenation on this member: others' heals in Nature")
run(oh, 8)
check(oh.eval("__pm().others.themeKey") == "nature", "for as long as it heals, with nobody casting")
oh.execute("__fire('UNIT_SPELLCAST_SUCCEEDED', 'party3', 'Cast-R2', 8936)")
run(oh, 5)
check(oh.eval("__pm().others.themeKey") == "nature", "Regrowth's heal over time after its cast: still Nature past the Rejuvenation")
run(oh, 17)
check(oh.eval("__pm().others.themeKey") == "others", "once both are over, heals still coming are the shared look again")
oh.execute("__unitTargets.party3 = nil; __fire('UNIT_SPELLCAST_SUCCEEDED', 'party3', 'Cast-R3', 774)")
run(oh, 0.3)
check(oh.eval("__pm().others.themeKey") == "nature", "one on a member we cannot tell (a mouseover cast): taken as anyone's")
oh.execute("__unitTargets.party2 = 'party1'; __units.party2 = { isOtherPlayer = true, class = 'PRIEST', name = 'Pria', "
           "guid = 'Player-1-00000003' }; __fire('UNIT_SPELLCAST_START', 'party2', 'Cast-P3', 2061)")
run(oh, 0.3)
check(oh.eval("__pm().others.themeKey") == "holy", "a priest's heal known to be on this member comes before it")
oh.execute("__fire('UNIT_SPELLCAST_STOP', 'party2', 'Cast-P3', 2061); __unitTargets.party2 = nil")
casts = [m for m in oh.eval("__ns.HealMarker.Debug()").values() if m.startswith("Group cast:")]
check(any("party3 heal over time 774: nature for 12 sec at party1" in m for m in casts),
      "/sab heals lists the heals over time too")
oh.execute("__heal_other('party1', 0, __PBAR.OtherHealPredictionBar)")
run(oh, 13)
# Seen in game: every other member's spell ID secret ("party3 cast a secret spell: unreadable"). A healer's cast at a
# group member is taken as a heal; at anyone else, not. (A priest in the group too, so the group says nothing.)
oh.execute("""__unitTargets.party3 = nil
    __fire('UNIT_SPELLCAST_START', 'party3', 'Cast-X0', __secret(5176))
    __heal_other('party1', 120, __PBAR.OtherHealPredictionBar)""")
run(oh, 0.3)
check(oh.eval("__pm().others.themeKey") == "others", "a druid's secret spell at an enemy is no heal: the shared look")
oh.execute("__fire('UNIT_SPELLCAST_STOP', 'party3', 'Cast-X0', __secret(5176)); __unitTargets.party3 = 'party1'; "
           "__fire('UNIT_SPELLCAST_START', 'party3', 'Cast-X1', __secret(5185))")
run(oh, 0.3)
check(oh.eval("__pm().others.themeKey") == "nature", "a druid's secret spell cast at this member: a heal, Nature")
oh.execute("__fire('UNIT_SPELLCAST_STOP', 'party3', 'Cast-X1', __secret(5185)); __unitTargets.party3 = nil")
run(oh, 1)
check(oh.eval("__pm().others.themeKey") == "others", "(its cast over: the shared look again)")
oh.execute("__unitTargets.party3 = 'party1'; __fire('UNIT_SPELLCAST_SUCCEEDED', 'party3', 'Cast-X2', __secret(774)); "
           "__unitTargets.party3 = nil")
run(oh, 6)
check(oh.eval("__pm().others.themeKey") == "nature",
      "a druid's secret instant on this member: taken as a heal over time, Nature for a while")
run(oh, 7)
check(oh.eval("__pm().others.themeKey") == "others", "and let go after the usual length")
casts = [m for m in oh.eval("__ns.HealMarker.Debug()").values() if m.startswith("Group cast:")]
check(any("party3 cast a secret spell: a secret spell on a group member, nature at party1" in m for m in casts)
      and any("party3 heal over time a secret spell: nature for 12 sec at party1" in m for m in casts),
      "/sab heals says what was taken of the secret spells")
# Nobody known to heal: the school the group's healers share, by role where one has it, else by class.
oh.execute("__units.party2.class = 'WARRIOR'")
run(oh, 2.2)
check(oh.eval("__pm().others.themeKey") == "nature", "the only healer in the group a druid: others' heals in Nature")
oh.execute("__units.party2.class = 'PRIEST'")
run(oh, 2.2)
check(oh.eval("__pm().others.themeKey") == "others", "a priest and a druid: the shared look")
oh.execute("__units.party2.role = 'HEALER'; __units.party3.role = 'DAMAGER'")
run(oh, 2.2)
check(oh.eval("__pm().others.themeKey") == "holy", "the priest the group's healer by role: Holy")
oh.execute("__units.party2.role = nil; __units.party3.role = nil; __heal_other('party1', 0, __PBAR.OtherHealPredictionBar)")
run(oh, 2.2)
# Others' heals over time are not in the game's prediction (asked for: they did not show). First, what the game gives
# of them, in /sab heals: the members' buffs (out of combat only) and heals landing on them (UNIT_COMBAT).
probe = lambda: [m for m in oh.eval("__ns.HealMarker.Debug()").values() if m.startswith("Others' HoTs")]
oh.execute("__units.party1.buffs = { { spellId = 774, sourceUnit = 'party3', expirationTime = GetTime() + 8 },"
           " { spellId = 1126, sourceUnit = 'player', expirationTime = 0 } }")
check(any(m == "Others' HoTs, buffs on party1: 2 buffs; others': 774 from party3, 8.0 s left, heals 32 over 12 s"
          for m in probe()), "/sab heals reads another player's heal over time off a member's buffs, the player's own left out")
oh.execute("__combat = true")
check(any(m.startswith("Others' HoTs, buffs on party1: buffs not readable (") for m in probe()),
      "in combat it says the buffs cannot be read, as the game throws")
oh.execute("__fire('UNIT_COMBAT', 'party1', 'WOUND', '', __secret(40), 1); "
           "__fire('UNIT_COMBAT', 'party1', 'HEAL', '', __secret(30), 8)")
run(oh, 3)
oh.execute("__fire('UNIT_COMBAT', 'party1', 'HEAL', 'CRITICAL', __secret(45), __secret(8))")
lines = probe()
check(any(m.endswith("heal on party1: HEAL, school 8, amount secret") for m in lines)
      and any(m.endswith("heal on party1: HEAL CRITICAL, school secret, amount secret, 3.0 s after the last") for m in lines)
      and not any("WOUND" in m for m in lines),
      "and lists the heals landing on members, with the time since the last, hits left out")
oh.execute("__combat = false; __units.party1.buffs = nil; __fire('UNIT_AURA', 'party1')")
run(oh, 5) # (those two heals a tick apart were a run of ticks: over)
# Others' heals over time shown (asked for). Out of combat, read off the member's buffs: a druid's Regrowth, 616 over
# 21 s (7 ticks), 12 s left (4 ticks): 352 still to come, in Nature, under others' heals.
HOT = "__pm().hots"
oh.execute("""__spells[9856] = { 'Regrowth', 'Heals a friendly target for 1003 to 1119 and another 616 over 21 sec.' }
    __units.party1.buffs = { { spellId = 9856, sourceUnit = 'party3', expirationTime = GetTime() + 12 } }
    __fire('UNIT_AURA', 'party1')""")
run(oh, 0.3)
check(oh.eval(HOT + " ~= nil") and oh.eval(HOT + ".pool.shown") and oh.eval(HOT + ".themeKey") == "nature"
      and abs(oh.eval(HOT + ".run.value") - 352) < 0.01,
      "another player's heal over time read off a member's buffs: the amount still to come, in its healer's look")
check(oh.eval("__pm().clip.shown") and oh.eval(HOT + ".liquid.layerMap.ARTWORK[1]") == "BORDER"
      and oh.eval(HOT + ".liquid.layerMap.ARTWORK[2]") == -5, "drawn under others' heals")
oh.execute("__combat = true")
run(oh, 3)
oh.execute("__fire('UNIT_COMBAT', 'party1', 'HEAL', '', __secret(88), 1)")
run(oh, 0.3)
check(abs(oh.eval(HOT + ".run.value") - 264) < 0.01 and oh.eval(HOT + ".pool.shown"),
      "into combat, where buffs cannot be read, it counts down by its ticks (264 after one)")
run(oh, 5)
check(not oh.eval(HOT + ".pool.shown"),
      "and is let go once its member takes no heal for a tick and more (dispelled, overwritten)")
# In combat, with no buffs read: heals landing a tick apart are a heal over time ticking, the next tick shown.
oh.execute("__units.party1.buffs = nil; __fire('UNIT_COMBAT', 'party1', 'HEAL', '', __secret(80), 1)")
run(oh, 3)
oh.execute("__fire('UNIT_COMBAT', 'party1', 'HEAL', '', __secret(80), 1)")
run(oh, 0.3)
check(oh.eval(HOT + ".pool.shown") and oh.eval("issecretvalue(" + HOT + ".run.value)")
      and oh.eval(HOT + ".themeKey") == "others",
      "in combat, heals landing a tick apart: the next tick shown, its secret amount handed on (the group's healers "
      "differ: the shared look)")
run(oh, 4.5)
check(not oh.eval(HOT + ".pool.shown"), "once the ticks stop, it goes")
# A heal just after a healer's cast at the member ended is that cast's, not a tick.
oh.execute("""__unitTargets.party3 = 'party1'
    __fire('UNIT_SPELLCAST_START', 'party3', 'Cast-T1', __secret(5185))
    __fire('UNIT_SPELLCAST_STOP', 'party3', 'Cast-T1', __secret(5185))
    __fire('UNIT_COMBAT', 'party1', 'HEAL', '', __secret(400), 1)
    __unitTargets.party3 = nil""")
run(oh, 3)
oh.execute("__fire('UNIT_COMBAT', 'party1', 'HEAL', '', __secret(80), 1)")
run(oh, 0.3)
check(not oh.eval(HOT + ".pool.shown"), "a heal landing as a healer's cast at the member ends is not taken for a tick")
run(oh, 4)
for n in range(2):
    oh.execute(f"""__unitTargets.party3 = 'party1'
        __fire('UNIT_SPELLCAST_START', 'party3', 'Cast-U{n}', __secret(5185))
        __fire('UNIT_COMBAT', 'party1', 'HEAL', '', __secret(400), 1)
        __fire('UNIT_SPELLCAST_STOP', 'party3', 'Cast-U{n}', __secret(5185))
        __unitTargets.party3 = nil""")
    run(oh, 3)
check(oh.eval(RUNS.format("party1")) is None and not oh.eval(HOT + ".pool.shown"),
      "nor one landing just before the cast's end comes (taken back): two such casts a tick apart are no heal over time")
# From a review: UNIT_SPELLCAST_SUCCEEDED comes at a channel's start, so it ends no cast.
run(oh, 4)
oh.execute("""__unitTargets.party3 = 'party1'
    __fire('UNIT_SPELLCAST_CHANNEL_START', 'party3', 'Cast-Q1', __secret(740))
    __fire('UNIT_SPELLCAST_SUCCEEDED', 'party3', 'Cast-Q1', __secret(740))""")
run(oh, 1.5)
check(oh.eval("__ns.HealMarker.OthersSchool('party1')") == "nature",
      "a druid's channelled heal keeps its look past the success that comes at its start")
oh.execute("__fire('UNIT_SPELLCAST_CHANNEL_STOP', 'party3', 'Cast-Q1', __secret(740)); __unitTargets.party3 = nil")
run(oh, 13)
# A healer's secret spell on a member may be a shield or a buff: it gives a look, never a first tick.
oh.execute("""__combat = true; __unitTargets.party2 = 'party1'
    __fire('UNIT_SPELLCAST_SUCCEEDED', 'party2', 'Cast-S1', __secret(17))
    __unitTargets.party2 = nil""")
run(oh, 3.1)
oh.execute("__fire('UNIT_COMBAT', 'party1', 'HEAL', '', __secret(300), 1)")
run(oh, 0.3)
check(oh.eval(RUNS.format("party1")) is None and not oh.eval(HOT + ".pool.shown"),
      "a heal a tick after a priest's secret spell on the member (a shield?) is not taken for a heal over time's tick")
oh.execute("__combat = false")
run(oh, 4)
# From a second review. A heal over time read out of combat stays known when the member's GUID turns secret in combat.
oh.execute("""__units.party1.buffs = { { spellId = 9856, sourceUnit = 'party3', expirationTime = GetTime() + 12 } }
    __fire('UNIT_AURA', 'party1')
    __combat = true
    __guidRaw = UnitGUID
    UnitGUID = function(u) if u == 'party1' then return __secret('Player-1-00000002') end return __guidRaw(u) end""")
run(oh, 0.3)
check(oh.eval(HOT + ".pool.shown") and abs(oh.eval(HOT + ".run.value") - 352) < 0.01,
      "a heal over time read out of combat stays when the member's GUID turns secret in combat")
oh.execute("UnitGUID = __guidRaw; __combat = false; __units.party1.buffs = nil; __fire('UNIT_AURA', 'party1')")
run(oh, 1)
# A secret buff leaves what was known as it was.
oh.execute("""__units.party1.buffs = { { spellId = 9856, sourceUnit = 'party3', expirationTime = GetTime() + 12 } }
    __fire('UNIT_AURA', 'party1')""")
run(oh, 0.5)
oh.execute("__units.party1.buffs = { __secret() }; __fire('UNIT_AURA', 'party1')")
run(oh, 0.5)
check(oh.eval(HOT + ".pool.shown"), "a buff the game answers with a secret leaves the known heal over time as it was")
oh.execute("__units.party1.buffs = nil; __fire('UNIT_AURA', 'party1')")
run(oh, 1)
# The player's own heal over time, its caster's comparison secret: not taken for another player's.
oh.execute("""__units.party1.buffs = { { spellId = 9856, sourceUnit = 'raid4', expirationTime = GetTime() + 12 } }
    __units.raid4 = { isMe = true, class = 'PRIEST' }
    local isUnit = UnitIsUnit
    __isUnitRaw = isUnit
    UnitIsUnit = function(a, b) if a == 'raid4' then return __secret(true) end return isUnit(a, b) end
    __fire('UNIT_AURA', 'party1')""")
run(oh, 0.5)
check(not oh.eval(HOT + ".pool.shown"),
      "a heal over time of the player's own, UnitIsUnit secret: known for theirs by GUID, not shown as another's")
oh.execute("UnitIsUnit = __isUnitRaw; __units.raid4 = nil; __units.party1.buffs = nil; __fire('UNIT_AURA', 'party1')")
run(oh, 1)
# A spell pressed during a heal's cast fails with its own cast GUID: the cast is not over until its own end.
oh.execute("""__units.party2.class = 'PRIEST'; __unitTargets.party2 = 'party1'
    __fire('UNIT_SPELLCAST_START', 'party2', 'Cast-V1', __secret(2061))
    __fire('UNIT_SPELLCAST_FAILED', 'party2', 'Cast-V9', __secret(139))""")
run(oh, 1.2)
check(oh.eval("__ns.HealMarker.OthersSchool('party1')") == "holy",
      "another spell failing during a healer's cast (its own cast GUID) does not end that cast")
oh.execute("__fire('UNIT_SPELLCAST_STOP', 'party2', 'Cast-V1', __secret(2061)); __unitTargets.party2 = nil")
run(oh, 13)
# Heal Marker turned on: the group's heals over time are read at once, not only as their buffs change.
oh.execute("""__units.party1.buffs = { { spellId = 9856, sourceUnit = 'party3', expirationTime = GetTime() + 12 } }
    __settings.heals:SetValue(false)""")
run(oh, 0.3)
oh.execute("__settings.heals:SetValue(true)")
run(oh, 0.5)
check(oh.eval(HOT + ".pool.shown"), "Heal Marker turned on: a heal over time already on a member shows at once")
oh.execute("__units.party1.buffs = nil; __fire('UNIT_AURA', 'party1')")
run(oh, 1)
oh.execute("__combat = false; __fire('PLAYER_REGEN_ENABLED')")
run(oh, 5)
# The player's own raid token: their heals are their own, whatever UnitIsUnit answers.
oh.execute("""__units.raid4 = { isMe = true, class = 'PRIEST' }
    __spells[2050] = { 'Lesser Heal', 'Heals a friendly target for 47 to 58.' }
    local isUnit = UnitIsUnit
    UnitIsUnit = function(a, b) if a == 'raid4' then return __secret(true) end return isUnit(a, b) end
    __fire('UNIT_SPELLCAST_START', 'raid4', 'Cast-M1', 2050)
    UnitIsUnit = isUnit""")
check(not any("raid4" in m for m in oh.eval("__ns.HealMarker.Debug()").values()),
      "the player's own raid token (UnitIsUnit secret, known by GUID) is not taken for another healer")
oh.execute("__fire('UNIT_HEAL_PREDICTION', 'nameplate1'); __fire('UNIT_HEAL_PREDICTION', 'target')")
check(oh.eval("__pm().othersWake") is None, "heals changing on a nameplate or the target wake no group marker")
oh.execute("__PBAR:Hide(); __fire('UNIT_HEAL_PREDICTION', 'party1')")
woken = oh.eval("__pm().othersWake")
run(oh, 0.3)
check(woken and oh.eval("__pm().othersWake") is None and not oh.eval("__pm().clip.shown"),
      "a hidden party bar woken by others' heals rests again at once")
oh.execute("__PBAR:Show()")
run(oh, 0.3)
debug = [m for m in oh.eval("__ns.HealMarker.Debug()").values() if "(health)" in m]
check(debug and "others' heals: game bar hidden, calculator secret" in debug[0],
      "/sab heals says what the game shows of others' heals")
# A raid-style frame: their liquid under the player's in BACKGROUND, over the button's background.
oh.execute("""
    local f = CreateFrame("Button", "CompactPartyFrameMember2", UIParent)
    f.w, f.h, f.unit, f.displayedUnit = 98, 44, 'party1', 'party1'
    f.healthBar = CreateFrame("StatusBar", "CompactPartyFrameMember2HealthBar", f)
    f.healthBar.w, f.healthBar.h = 96, 42
    f.healthBar:SetMinMaxValues(0, __secret()); f.healthBar:SetValue(__secret())
    f.myHealPrediction = f:CreateTexture(nil, "BORDER", nil, 5)
    f.otherHealPrediction = f:CreateTexture(nil, "BORDER", nil, 5)
    f.otherHealPrediction:Hide()
    f:Show()
    function __rm() return select(4, __ns.HealMarker.State())[f.healthBar] end
""")
oh.execute("__settings.raidHealth:SetValue(true)")
run(oh, 1.3)
oh.execute("__heal_other('party1', 120, CompactPartyFrameMember2.otherHealPrediction)")
run(oh, 0.3)
check(oh.eval("""(function()
    local d = __rm().others
    if not (d and d.pool.shown) or CompactPartyFrameMember2.otherHealPrediction.alpha ~= 0 then return false end
    for _, t in ipairs(d.liquid.textures) do
        local layer = d.liquid.drawLayers[t][1]
        if layer == "ARTWORK" and (t.layer ~= "BACKGROUND" or t.sub < 1 or t.sub > 5) then return false end
        if not (t.masks and t.masks[1]) then return false end
    end
    return d.seam == nil
end)()"""), "on a raid-style frame: BACKGROUND 1..5 under your heal's front and over the button's background, cut by "
      "masks, no seam, the button's own bar taken over")
# Others' heals over time on a raid-style frame and on the player frame: a druid's Regrowth read off the buffs.
oh.execute("""__heal_other('party1', 0, CompactPartyFrameMember2.otherHealPrediction)
    __units.party1.buffs = { { spellId = 9856, sourceUnit = 'party3', expirationTime = GetTime() + 12 } }
    __playerBuffs = { { spellId = 9856, sourceUnit = 'party3', expirationTime = GetTime() + 12 } }
    __fire('UNIT_AURA', 'party1'); __fire('UNIT_AURA', 'player')""")
run(oh, 0.5)
check(oh.eval("__rm().hots.pool.shown") and oh.eval("__rm().hots.themeKey") == "nature"
      and oh.eval("__rm().hots.seam") is None and oh.eval("__m().hots.pool.shown")
      and abs(oh.eval("__m().hots.run.value") - 352) < 0.01,
      "others' heals over time on a raid-style frame (no seam) and on the player frame too")
oh.execute("__units.party1.buffs = nil; __playerBuffs = {}; __fire('UNIT_AURA', 'party1'); __fire('UNIT_AURA', 'player')")
run(oh, 1)
check(not oh.eval("__rm().hots.pool.shown") and not oh.eval("__m().hots.pool.shown"), "and gone with the buff")
check(not any("Error" in m for m in chat(oh)), "no errors")
print("== heals in other languages")
# Forever's own text for its heals, bandages, food and drink in every language (Wowhead's tooltip API, dataEnv=16), each
# read as the English text of the same spell is (heal_language_cases.json).
with open(os.path.join(HERE, "heal_language_cases.json"), encoding="utf-8") as f:
    HEAL_CASES = json.load(f)
wrong = []
for case in HEAL_CASES:
    fd.globals()["__desc"] = case["desc"]
    heal = fd.eval("{ __ns.Heals.readHeal(__desc) }")
    rest = fd.eval("{ __ns.Heals.readRest(__desc) }")
    got_heal = [heal[i] for i in range(1, 4)]
    got_rest = [rest[i] for i in range(1, 5)]
    got_heal = got_heal if any(v is not None for v in got_heal) else None
    got_rest = got_rest if any(v is not None for v in got_rest) else None
    if got_heal != case["heal"] or got_rest != case["rest"]:
        wrong.append(f"{case['label']}: {got_heal} / {got_rest}, wanted {case['heal']} / {case['rest']}")
check(not wrong, f"Forever's heal, food and drink text in every language, and spells that are none (damage over time,"
      f" health drains and costs, Lightwell, potions): {len(HEAL_CASES)} cases"
      + "".join("\n         " + w for w in wrong[:20]))
check(fd.eval("(__ns.Heals.readHeal('Heals 66 damage over 6 sec.'))") == 66
      and fd.eval("(__ns.Heals.readHeal('Rend 830\\194\\160points de vie à la cible en 15\\194\\160sec.'))") == 830,
      "non-breaking spaces read as spaces")
# The client writes thousands separators Wowhead leaves out (reported: Holy Light rank 8, 1,177 to 1,309, showed nothing).
fd.execute("""
    __hl = { __ns.Heals.readHeal('Heals a friendly target for 1,177 to 1,309.') }
    __hot = { __ns.Heals.readHeal('Heals 1,104 damage over 8 sec.') }
    __rest = { __ns.Heals.readRest('Restores 2,148 health and 4,200 mana over 30 sec. Must remain seated while eating.') }
""")
check(fd.eval("__hl[3]") == 1177 and fd.eval("__hl[1]") is None, "a direct heal over 999 written with a comma reads")
check(fd.eval("__hot[1]") == 1104 and fd.eval("__hot[2]") == 8, "a heal over time over 999 written with a comma reads")
check(fd.eval("__rest[1]") == 2148 and fd.eval("__rest[2]") == 4200 and fd.eval("__rest[3]") == 30,
      "food and drink over 999 written with commas read")
# Other languages' separators (a review found German "1.177" read as 177), every group of a long number, and the DoTs.
fd.execute("""
    __de = { __ns.Heals.readHeal('Heilt ein befreundetes Ziel um 1.177 bis 1.309.') }
    __dehot = { __ns.Heals.readHeal('Heilt das Ziel 15 Sek. lang um 1.830 Schadenspunkt(e).') }
    __derest = { __ns.Heals.readRest('Stellt im Verlauf von 30 Sek. 2.148 Punkt(e) Gesundheit wieder her. Ihr müsst beim Essen sitzen bleiben.') }
    __fr = { __ns.Heals.readHeal('Rend 1\\194\\160177 à 1\\194\\160309\\194\\160points de vie à une cible alliée.') }
    __big = { __ns.Heals.readHeal('Heals a friendly target for 1,234,567 to 1,300,000.') }
    __dot = { __ns.Dots.parseDot('Corrupts the target, causing 1,234 Shadow damage over 18 sec.') }
""")
check(fd.eval("__de[3]") == 1177, "a German direct heal over 999 (1.177) reads")
check(fd.eval("__dehot[1]") == 1830 and fd.eval("__dehot[2]") == 15, "a German heal over time over 999 reads")
check(fd.eval("__derest[1]") == 2148, "German food over 999 reads")
check(fd.eval("__fr[3]") == 1177, "a French direct heal over 999 (1 177, non-breaking) reads")
check(fd.eval("__big[3]") == 1234567, "every thousands group of a long number is joined")
check(fd.eval("__dot[1]") == 1234, "a DoT over 999 written with a comma reads")
fd.execute("""
    __units.party1 = { isOtherPlayer = true, class = 'MAGE', power = 0, name = 'Alys', guid = 'Player-1-00000002' }
    __spells[139] = { 'Rénovation', 'Rend 830 points de vie à la cible en 15 sec.' }
    __spells[2061] = { 'Soins rapides', 'Rend 184 à 223 points de vie à une cible alliée.' }
    __spells[9998] = { 'Chose étrange', 'Fait 12 choses étranges.' }
    __fire('UNIT_SPELLCAST_SENT', 'player', 'Alys', 'Cast-F1', 139)
    __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', 'Cast-F1', 139)
    __fire('UNIT_SPELLCAST_SENT', 'player', '', 'Cast-F2', 2061)
    __fire('UNIT_SPELLCAST_START', 'player', 'Cast-F2', 2061)
    __fire('UNIT_SPELLCAST_SENT', 'player', '', 'Cast-F3', 9998)
    __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', 'Cast-F3', 9998)
""")
check(fd.eval("(__ns.Heals.For('party1'))") == 830 and fd.eval("(__ns.Heals.Player())") == 184,
      "on a French client: a Renew on a party member and a Flash Heal cast on yourself, read and shown")
check(any("UNREAD Chose étrange" in m for m in fd.eval("__ns.Heals.Debug(40)").values()),
      "French text nothing reads goes to /sab heals, to teach the readers")
fd.execute("__fire('UNIT_SPELLCAST_STOP', 'player', 'Cast-F2', 2061); __fire('UNIT_SPELLCAST_FAILED', 'player', 'Cast-F2', 2061)")
print("== a meal's buff")
FED_FOOD = "Restores 61 health over 18 sec. Must remain seated while eating. If you spend at least 10 seconds eating you will become well fed and gain 4 Stamina for 15 min."
mb = session("{ setupDone = true }", "__player.class = 'DRUID'; __player.power = 0")
mb.execute(f"""
    __spells[433] = {{ 'Food', '{FED_FOOD}' }}
    __spells[434] = {{ 'Bread', 'Restores 61 health over 18 sec. Must remain seated while eating.' }}
    function __eat(id, guid)
        __fire('UNIT_SPELLCAST_SENT', 'player', '', guid, id)
        __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', guid, id)
    end
    function __stars()
        local n = 0
        for _, m in ipairs(__ns.Bars.Liquid(PlayerFrame.healthbar).motes) do
            if m.active and m.style and m.style.texture == 'Star' then n = n + 1 end
        end
        return n
    end
    function __tint() return __ns.Bars.Liquid(PlayerFrame.healthbar).inflowMix end
""")
mb.execute("__eat(434, 'Cast-0')")
run(mb, 11)
check(mb.eval("(__ns.Heals.Charge('health'))") is None and mb.eval("__stars()") == 0,
      "food without a buff: no build-up, no burst")
check(any("Bread has no buff" in m for m in mb.eval("__ns.Heals.Debug(30)").values()),
      "and /sab heals shows its text, in case Forever words the buff differently")
mb.execute("__fire('PLAYER_STARTED_MOVING')")
run(mb, 2)
mb.execute("__eat(433, 'Cast-1')")
run(mb, 1)
early = mb.eval("__tint()")
run(mb, 8)
late = mb.eval("__tint()")
progress = mb.eval("(__ns.Heals.Charge('health'))")
check(0.85 < progress < 1 and late > early and mb.eval("__stars()") == 0,
      f"food with a buff: it builds up in the health liquid, the tint growing ({early:.2f} then {late:.2f}), no stars yet")
run(mb, 1.2)
check(mb.eval("__stars()") > 25 and mb.eval("__tint()") > 0.9,
      f"at 10 seconds it lets go: {mb.eval('__stars()')} stars along the bar and a flash of the honey's colour")
run(mb, 3)
check(0 < mb.eval("__stars()") < 25 and mb.eval("__tint()") < 0.9,
      "then slow stars keep rising while you stay sitting: you can get up")
mb.execute("__fire('PLAYER_STARTED_MOVING')")
run(mb, 3)
check(mb.eval("__stars()") == 0 and mb.eval("__ns.Bars.Liquid(PlayerFrame.healthbar).inflowTheme == nil") and not mb.eval("(__ns.HealMarker.State()).clip.shown"),
      "standing up ends it")
mb.execute("__eat(433, 'Cast-2')")
run(mb, 5)
mb.execute("__fire('PLAYER_STARTED_MOVING')")
run(mb, 8)
check(mb.eval("__stars()") == 0, "standing up before 10 seconds: no burst")
mb.execute("__eat(433, 'Cast-3')")
run(mb, 10.5)
check(mb.eval("__stars()") > 25, "and the next meal builds up and lets go again")
check(not any("Error in" in m for m in chat(mb)), "no errors")
fl = session("{ setupDone = true }", "__player.class = 'PRIEST'")
fl.execute("""
    __spells[2061] = { 'Flash Heal', 'Heals a friendly target for 193 to 237.' }
    function __d1() return __ns.HealMarker.State().liquids[1] end
    __fire('UNIT_SPELLCAST_SENT', 'player', '', 'Cast-L', 2061)
    __fire('UNIT_SPELLCAST_START', 'player', 'Cast-L', 2061)
""")
run(fl, 1.5)
before = fl.eval("__d1().liquid.energy")
fl.execute("__fire('UNIT_SPELLCAST_STOP', 'player', 'Cast-L', 2061); __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', 'Cast-L', 2061)")
run(fl, 0.15)
check(fl.eval("(__ns.Heals.Player())") == 0 and fl.eval("__ns.HealMarker.State().clip.shown") and fl.eval("__d1().pool.shown")
      and fl.eval("__d1().liquid.energy") > max(before, 1.0),
      "a lone cast heal landing: its liquid bursts, and glides into the health instead of vanishing")
for _ in range(180):
    run(fl, 1 / 60)
    if not fl.eval("__ns.HealMarker.State().clip.shown"):
        break
check(not fl.eval("__ns.HealMarker.State().clip.shown") and not any("Error in" in m for m in chat(fl)),
      "then the marker hides")
fl.execute("""
    __fire('UNIT_SPELLCAST_SENT', 'player', '', 'Cast-M', 2061)
    __fire('UNIT_SPELLCAST_START', 'player', 'Cast-M', 2061)
""")
run(fl, 0.5)
fl.execute("__fire('UNIT_SPELLCAST_STOP', 'player', 'Cast-M', 2061)")
run(fl, 0.2)
held = fl.eval("(__ns.Heals.Player())")
run(fl, 0.5)
check(held == 193 and fl.eval("(__ns.Heals.Player())") == 0,
      "a cast that stops without landing (moved, cancelled) holds a moment for its success, then goes")

print("== the wait before mana regenerates")
check(lua.eval("__ns.Core.db.manaBuild") is True, "on by default")
mr = session()
mr.execute("""
    __player.power = 0
    __fire('UNIT_DISPLAYPOWER', 'player')
    __spells[133] = { 'Fireball', 'Hurls a fiery ball.' }
    __spellCosts[133] = { { type = 0, name = 'MANA', cost = 42 } }
    __spells[5019] = { 'Shoot', 'Shoots a wand.' }
    function __cast(id, guid)
        __fire('UNIT_SPELLCAST_SENT', 'player', 'Kobold', guid, id)
        __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', guid, id)
    end
    function __mana() return __ns.Bars.Liquid(PlayerFrame.manabar) end
""")
check(mr.eval("__ns.ManaRule.Left()") is None, "no wait to begin with")
mr.execute("__cast(5019, 'Cast-1')")
check(mr.eval("__ns.ManaRule.Left()") is None, "a spell with no cost starts no wait")
run(mr, 0.2)
mr.execute("__cast(133, 'Cast-2')")
check(abs(mr.eval("__ns.ManaRule.Left()") - 5) < 0.01, "a spell that costs mana starts the five seconds")
run(mr, 1)
mr.execute("__cast(133, 'Cast-3')")
check(abs(mr.eval("__ns.ManaRule.Left()") - 5) < 0.01, "another spend starts the wait again")
energy = mr.eval("__mana().energy")
run(mr, 0.1)
mr.execute("""
    __spellCosts[133] = nil
    __fire('UNIT_SPELLCAST_SENT', 'player', 'Kobold', 'Cast-4', 133)
    __spellCosts[133] = { { type = 0, name = 'MANA', cost = 42 } }
    __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', 'Cast-4', 133)
""")
check(any("FREE Fireball" in m for m in mr.eval("__ns.ManaRule.Debug(40)").values()),
      "a cast free when sent (Clearcasting) is free, whatever the spell costs when it succeeds")
run(mr, 2)
# Mana can still trickle in during the wait (Meditation, mp5), and each change stirs the bar.
for _ in range(6):
    mr.execute("__fire('UNIT_POWER_UPDATE', 'player')")
    run(mr, 0.4)
moved = mr.eval("""(function()
    local most, m = 0, __mana()
    for i = 1, #m.pos do most = math.max(most, math.abs(m:FrontOffset(i))) end
    return most
end)()""")
check(moved < 0.6, f"the front holds still through the build-up, even stirred ({moved:.2f} px)")
energy = mr.eval("__mana().energy")
check(energy > 0.8, f"the liquid builds up ({energy:.2f})")
check(mr.eval("__mana().charge") > 1, "lightning starting up")
run(mr, 0.6)
check(mr.eval("__ns.ManaRule.Left()") is None and mr.eval("__motes(PlayerFrame.manabar)") >= 30, "and lets go in stars")
check(mr.eval("__mana().inflowTheme ~= nil"), "with a flash of its front")
run(mr, 2)
check(mr.eval("__mana().inflowTheme") is None, "which fades, leaving the front its own colours")
run(mr, 1)
check(mr.eval("__mana().steady") == 0, "and the front moves freely again")
check(not any("Error in" in m for m in chat(mr)), "no errors")

mr.execute("""
    __spellCosts[133] = { { type = __secret(), name = __secret(), cost = __secret() } }
    __cast(133, 'Cast-5')
""")
check(mr.eval("__ns.ManaRule.Left()") is not None, "a secret cost counts as a spend")
mr.execute("__spellCosts[133] = { { type = 0, name = 'MANA', cost = __secret() } }; __cast(133, 'Cast-5b')")
check(mr.eval("__ns.ManaRule.Left()") is not None and not any("Error" in m for m in chat(mr)),
      "a secret amount of mana too, without an error")

mr.execute("__player.power = 1; __spellCosts[133] = { { type = 0, name = 'MANA', cost = 42 } }; __cast(133, 'Cast-6')")
run(mr, 3)
check(mr.eval("__mana().steady") == 0 and mr.eval("__mana().inflowTheme") is None,
      "nothing shows while the bar is on another power (a druid's forms)")
mr.execute("__player.power = 0")
run(mr, 0.5)
check(mr.eval("__mana().steady") == 1, "it shows again back on mana")
mr.execute("SlashCmdList.SMOOTHANIMATEDBARS('mana')")
check(any("mana build-up: on" in m for m in chat(mr)) and any("SPEND Fireball" in m for m in chat(mr)),
      "/sab mana reports the wait and what it saw")

mr.execute("__settings.manaBuild:SetValue(false)")
check(mr.eval("__ns.ManaRule.Left()") is None, "off: the wait is called off")
mr.execute("__cast(133, 'Cast-7')")
check(mr.eval("__ns.ManaRule.Left()") is None, "and casts start none")
run(mr, 3)
check(mr.eval("__mana().steady") == 0, "the front moves freely again")
mr.execute("__settings.manaBuild:SetValue(true); __cast(133, 'Cast-8')")
check(mr.eval("__ns.ManaRule.Left()") is not None, "on again")
mr.execute("__fire('PLAYER_DEAD')")
check(mr.eval("__ns.ManaRule.Left()") is None, "dying ends the wait")
check(not any("Error" in m for m in chat(mr)), "no errors")

print("== the mana a cast will cost")
check(lua.eval("__ns.Core.db.manaCost") is True, "on by default")
mc = session("{ setupDone = true, heals = false, manaBuild = false }")
mc.execute("""
    __player.power = 0
    __fire('UNIT_DISPLAYPOWER', 'player')
    __spells[133] = { 'Fireball', 'Hurls a fiery ball.' }
    __spellCosts[133] = { { type = 0, name = 'MANA', cost = __secret() } }
    __spells[5019] = { 'Shoot', 'Shoots a wand.' }
    __seg = PlayerFrame.manabar.ManaCostPredictionBar
    -- A cast as the game sends it, and its segment as UnitFrame.lua shows and hides it.
    function __begin(guid, id, dur, costs)
        local now = GetTime() * 1000
        __casting.player = { kind = 'cast', name = 'Spell', trade = false, guid = guid, from = now, to = now + dur * 1000 }
        __seg:SetShown(costs ~= false)
        __fire('UNIT_SPELLCAST_START', 'player', guid, id)
    end
    function __finish(guid, id, event)
        __casting.player = nil
        __seg:Hide()
        if event then __fire(event, 'player', guid, id) end
        __fire('UNIT_SPELLCAST_STOP', 'player', guid, id)
        if not event then __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', guid, id) end
    end
    function __mc() return (__ns.ManaCost.State())[PlayerFrame.manabar] end
    function __mcLiquid() return __mc().liquids[1].liquid end
    function __sparks()
        local n = 0
        for _, m in ipairs(__mcLiquid().motes) do if m.active and m.tex.shown then n = n + 1 end end
        return n
    end
""")
run(mc, 0.2)
MC = "__mc()"
check(mc.eval(MC + " ~= nil and not " + MC + ".clip.shown"), "a liquid is ready on the player's mana bar, hidden with no cast")
check(mc.eval("""(function()
    local out = {}
    for _, m in pairs((__ns.ManaCost.State())) do out[#out + 1] = m.label end
    table.sort(out)
    return table.concat(out, ', ')
end)()""") == "Personal Resource Display, player frame", "and on the Personal Resource Display's, and no other bar")
mc.execute("__begin('Cast-1', 133, 2)")
run(mc, 0.1)
check(mc.eval(MC + ".clip.shown and " + MC + ".liquids[1].pool.shown"), "a cast with a cost shows it")
check(mc.eval("issecretvalue(" + MC + ".liquids[1].run.value)"), "its secret cost goes to the client's bar as it is")
check(mc.eval(MC + ".liquids[1].run.points.TOPLEFT.rel == __ns.Bars.Edge(PlayerFrame.manabar)"),
      "from the edge of the mana's own liquid")
check(mc.eval("__seg.Fill.alpha") == 0, "the game's flat segment is transparent meanwhile")
early, calm = mc.eval("__mcLiquid().energy"), mc.eval("__mcLiquid().charge")
run(mc, 1.7)
late = mc.eval("__mcLiquid().energy")
check(late > 0.6 and mc.eval("__mcLiquid().charge") > 1.4 and mc.eval("__mcLiquid().inflowMix") > 0.3,
      f"it charges up as the cast goes on ({early:.2f} to {late:.2f})")
before = mc.eval("__sparks()")
mc.execute("__finish('Cast-1', 133)")
run(mc, 0.1)
burst = mc.eval("__sparks()")
check(burst > before + 25, f"and bursts into sparks as the spell lands ({before} to {burst})")
check(mc.eval("__mcLiquid().motes[1].tex.parent == " + MC + ".sparks"), "the sparks in a frame that does not cut them")
run(mc, 0.4)
check(mc.eval(MC + ".clip.shown and not " + MC + ".liquids[1].pool.shown"), "the liquid goes, its sparks flying on")
run(mc, 1.6)
check(not mc.eval(MC + ".clip.shown") and mc.eval("__seg.Fill.alpha") == 1 and mc.eval("select(2, __ns.ManaCost.State()) == nil"),
      "then everything is hidden and the game's segment has its alpha back")

mc.execute("__begin('Cast-2', 133, 2)")
run(mc, 1)
mc.execute("__fire('UNIT_SPELLCAST_FAILED', 'player', 'Cast-3', 133); "
           "__fire('UNIT_SPELLCAST_SUCCEEDED', 'player', 'Cast-4', 20572)")
run(mc, 0.1)
check(mc.eval("select(2, __ns.ManaCost.State()).phase") == "casting", "another spell pressed during the cast changes nothing")
mc.execute("__fire('UNIT_SPELLCAST_START', 'player', nil, 133)")
run(mc, 0.1)
check(mc.eval("select(2, __ns.ManaCost.State()).guid") == "Cast-2",
      "nor does the second start, with no GUID, that casting out of a form sends")
for guid in ("__secret()", "nil"):
    mc.execute(f"__fire('UNIT_SPELLCAST_FAILED', 'player', {guid}, 133)")
    run(mc, 0.1)
    check(mc.eval("select(2, __ns.ManaCost.State()).phase") == "casting",
          f"nor the same spell pressed again, its failure's GUID {'secret' if guid != 'nil' else 'missing'}")
before = mc.eval("__sparks()")
mc.execute("__finish('Cast-2', 133, 'UNIT_SPELLCAST_INTERRUPTED')")
run(mc, 0.1)
check(mc.eval("select(2, __ns.ManaCost.State()).phase") == "cancelled" and mc.eval("__sparks()") <= before + 5
      and mc.eval(MC + ".liquids[1].run.value") == 0, "cut short, it draws back into the mana with no burst")
run(mc, 2)
check(not mc.eval(MC + ".clip.shown"), "and is gone")

mc.execute("__begin('Cast-5', 133, 1)")
run(mc, 0.9)
before = mc.eval("__sparks()")
mc.execute("__finish('Cast-5', 133); __begin('Cast-6', 133, 1)")
run(mc, 0.1)
check(mc.eval("__sparks()") > before + 25 and mc.eval("select(2, __ns.ManaCost.State()).guid") == "Cast-6"
      and mc.eval(MC + ".liquids[1].pool.shown and " + MC + ".liquids[1].pool.alpha == 1"),
      "a cast queued right behind another: the first bursts, the next begins")
check(mc.eval("__mcLiquid().energy") < 1.6 and mc.eval("select(2, __ns.ManaCost.State()).phase") == "casting",
      "and goes on casting")
mc.execute("__finish('Cast-6', 133)")
run(mc, 2)

# The game's segment taken away with the cast still going, as the Personal Resource Display's is when any other spell is
# pressed (its own UNIT_SPELLCAST_FAILED), and given back.
mc.execute("__begin('Cast-P', 133, 3)")
run(mc, 1)
mc.execute("__seg:Hide(); __fire('UNIT_SPELLCAST_FAILED', 'player', 'Cast-Q', 116)")
run(mc, 0.1)
check(mc.eval(MC + ".liquids[1].pool.shown and " + MC + ".liquids[1].pool.alpha < 1 and " + MC + ".liquids[1].run.value == 0"),
      "the segment gone in mid-cast: ours drains and fades, not gone at once")
run(mc, 0.8)
gone = not mc.eval(MC + ".clip.shown")
mc.execute("__seg:Show()")
run(mc, 0.1)
check(gone and mc.eval(MC + ".liquids[1].pool.shown and " + MC + ".liquids[1].pool.alpha == 1"), "and it comes again with it")
mc.execute("__seg:Hide()")
run(mc, 1)
before = mc.eval("__sparks()")
mc.execute("__finish('Cast-P', 133)")
run(mc, 0.1)
check(mc.eval("__sparks()") <= before, "gone long before the spell lands: no burst out of nothing")
run(mc, 2)
# Neither the cast nor its spell readable: an instant used meanwhile is not its landing, its own success is.
mc.execute("__begin('Cast-U', 133, 2); local c = select(2, __ns.ManaCost.State()); c.guid, c.spellID = __secret(), __secret()")
run(mc, 0.5)
mc.execute("__fire('UNIT_SPELLCAST_SUCCEEDED', 'player', __secret(), __secret())")
run(mc, 0.5)
check(mc.eval("select(2, __ns.ManaCost.State()).phase") == "casting", "a success nobody can place does not land a running cast")
mc.execute("""
    __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', __secret(), __secret())
    __casting.player = nil; __seg:Hide()
    __fire('UNIT_SPELLCAST_STOP', 'player', __secret(), __secret())
""")
run(mc, 0.05)
check(mc.eval("select(2, __ns.ManaCost.State()).phase") == "landed", "until its end is heard with one")
run(mc, 2)

mc.execute("__begin('Cast-V', 133, 1); local c = select(2, __ns.ManaCost.State()); c.guid, c.spellID = __secret(), __secret()")
run(mc, 0.9)
before = mc.eval("__sparks()")
mc.execute("""
    __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', __secret(), __secret())
    __fire('UNIT_SPELLCAST_STOP', 'player', __secret(), __secret())
    __begin('Cast-W', 133, 1)
""")
run(mc, 0.05)
check(mc.eval("__sparks()") > before + 25 and mc.eval("select(2, __ns.ManaCost.State()).guid") == "Cast-W",
      "nor is its burst lost with a spell queued right behind it")
# The segment gone just before the landing.
mc.execute("__seg:Hide(); __fire('UNIT_SPELLCAST_FAILED', 'player', 'Cast-X', 116)")
run(mc, 0.15)
faded = mc.eval(MC + ".liquids[1].pool.alpha")
mc.execute("__finish('Cast-W', 133)")
run(mc, 0.02)
check(mc.eval("issecretvalue(" + MC + ".liquids[1].run.value)") and mc.eval(MC + ".liquids[1].pool.alpha") <= faded < 1,
      "landing just after it began to go: it bursts from its full length, never brighter again")
run(mc, 0.4)
check(mc.eval(MC + ".clip.shown") and not mc.eval(MC + ".liquids[1].pool.shown"), "and goes, its sparks flying on")
was = mc.eval("__mcLiquid().motes[1] and __mcLiquid().t")
run(mc, 0.1)
check(mc.eval("__mcLiquid().t") > was, "which are moved without it")
run(mc, 2)
mc.execute("__begin('Cast-Y', 133, 2)")
run(mc, 0.3)
mc.execute("PlayerFrame.manabar:SetMinMaxValues(0, 3500)")
run(mc, 0.2)
check(mc.eval("select(2, " + MC + ".liquids[1].run:GetMinMaxValues())") == 3500, "the most mana changing in mid-cast is followed")
mc.execute("__finish('Cast-Y', 133); __player.power = 1; __fire('UNIT_DISPLAYPOWER', 'player')")
run(mc, 0.05)
check(not mc.eval(MC + ".clip.shown"), "a shift out of mana takes it away at once")
mc.execute("__player.power = 0; __fire('UNIT_DISPLAYPOWER', 'player')")
run(mc, 0.3)

mc.execute("__begin('Cast-L', 133, 1)")
run(mc, 0.5)
mc.execute("__casting.player = nil; __seg:Hide()")
run(mc, 3.5)
check(mc.eval("select(2, __ns.ManaCost.State()) == nil") and not mc.eval(MC + ".clip.shown"),
      "a cast whose end is never heard (a loading screen) is let go once overdue")
mc.execute("__begin('Cast-7', 133, 1, false)")
run(mc, 0.2)
check(not mc.eval(MC + ".clip.shown"), "nothing while the game shows no segment")
mc.execute("__finish('Cast-7', 133)")
run(mc, 0.2)
mc.execute("__begin('Cast-8', 5019, 1, false)")
run(mc, 0.2)
check(mc.eval("select(2, __ns.ManaCost.State()) == nil"), "a spell with no cost starts nothing")
mc.execute("__finish('Cast-8', 5019); __player.power = 3; __fire('UNIT_DISPLAYPOWER', 'player'); __begin('Cast-9', 133, 1)")
run(mc, 0.2)
check(not mc.eval(MC + ".clip.shown"), "nothing while the bar shows another power")
mc.execute("__finish('Cast-9', 133); __player.power = 0; __fire('UNIT_DISPLAYPOWER', 'player')")
run(mc, 0.2)
mc.execute("""
    __realShown = __seg.IsShown
    function __seg:IsShown() return __secret(true) end
    __spellCosts[133] = { { type = __secret(), name = __secret(), cost = __secret() } }
    __begin('Cast-10', 133, 1)
""")
run(mc, 0.2)
check(mc.eval(MC + ".clip.shown"), "a secret answer from the game's segment, and a secret kind of cost, count as shown")
mc.execute("SlashCmdList.SMOOTHANIMATEDBARS('mana')")
check(any("mana cost (player frame): showing, game's segment secret" in m for m in chat(mc))
      and any("CASTING, cost secret, time 1.0 s" in m for m in chat(mc)), "/sab mana reports it")
mc.execute("__settings.manaCost:SetValue(false)")
check(not mc.eval(MC + ".clip.shown") and mc.eval("__seg.Fill.alpha") == 1, "off: gone at once, the game's segment back")
mc.execute("__seg.IsShown = nil; __finish('Cast-10', 133); __begin('Cast-11', 133, 1)")
run(mc, 0.2)
check(not mc.eval(MC + ".clip.shown") and mc.eval("__seg.Fill.alpha") == 1, "and casts show none")
check(not any("Error" in m for m in chat(mc)), "no errors")

# Its colour and its burst.
mc = session("{ setupDone = true, heals = false, manaBuild = false, manaCostColor = 'fire' }", """
    __player.power = 0
    __spells[133] = { 'Fireball', 'Hurls a fiery ball.' }
    __spellCosts[133] = { { type = 0, name = 'MANA', cost = 42 } }""")
mc.execute("""
    function __click(b) b.scripts.OnClick(b) end
    function __mcLiquid() return (__ns.ManaCost.State())[PlayerFrame.manabar].liquids[1].liquid end
    function __front(l) return table.concat(l.theme.fillB, ',') end
    function __of(key) return table.concat(__ns.Themes.list[key].fillB, ',') end
    function __sparks()
        local n = 0
        for _, m in ipairs(__mcLiquid().motes) do if m.active and m.tex.shown then n = n + 1 end end
        return n
    end
    function __castOne(id, dur)
        local seg, now = PlayerFrame.manabar.ManaCostPredictionBar, GetTime() * 1000
        __casting.player = { kind = 'cast', name = 'Spell', trade = false, guid = id, from = now, to = now + dur * 1000 }
        seg:Show()
        __fire('UNIT_SPELLCAST_START', 'player', id, 133)
    end
    function __land(id)
        __casting.player = nil
        PlayerFrame.manabar.ManaCostPredictionBar:Hide()
        __fire('UNIT_SPELLCAST_STOP', 'player', id, 133)
        __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', id, 133)
    end
""")
run(mc, 0.2)
check(mc.eval("__front(__mcLiquid()) == __of('fire')"), "a theme picked for it is its liquid's")
check(mc.eval("""(function()
    local l = __mcLiquid()
    if #l.ambient < 2 then return false end
    for _, em in ipairs(l.ambient) do
        if (em.area ~= 'front' and em.area ~= 'vapour') or em.texture ~= 'Spark' or not em.life then return false end
    end
    return true
end)()"""), "with that theme's particles, off its front alone (its body lies under all the mana)")
mc.execute("__castOne('Cast-1', 1)")
run(mc, 0.9)
hot = mc.eval("__mcLiquid().inflowTheme.fillB")
check(hot[1] == 1 and abs(hot[2] - (0.44 + 0.56 / 2)) < 0.01, "it charges up toward a paler shade of the theme's own")
mc.execute("__settings.manaCostBurst:SetValue(false); __land('Cast-1')")
run(mc, 0.05)
quiet = mc.eval("__sparks()")
run(mc, 2)
mc.execute("__settings.manaCostBurst:SetValue(true); __castOne('Cast-2', 1)")
run(mc, 0.9)
mc.execute("__land('Cast-2')")
run(mc, 0.05)
check(mc.eval("__sparks()") > quiet + 25, f"the burst off: it lands with no sparks of it ({quiet}), on again: with them")
run(mc, 2)
for how in ("landed", "cancelled"):
    mc.execute("__settings.manaCostColor:SetValue('frost'); __castOne('Cast-F', 1)")
    run(mc, 0.9)
    mc.execute("__land('Cast-F')" if how == "landed" else """__casting.player = nil
        PlayerFrame.manabar.ManaCostPredictionBar:Hide()
        __fire('UNIT_SPELLCAST_STOP', 'player', 'Cast-F', 133)""")
    run(mc, 0.1)
    young = """(function()
        local n = 0
        for _, m in ipairs(__mcLiquid().motes) do if m.active and m.ambient and m.age < 0.3 then n = n + 1 end end
        return n
    end)()"""
    run(mc, 0.7)
    late = mc.eval(young)
    run(mc, 3.8)
    check(late == 0 and not mc.eval("(__ns.ManaCost.State())[PlayerFrame.manabar].clip.shown"),
          f"{how}: a theme's own particles stop with the cast, and the last go by themselves")
mc.execute("__castOne('Cast-G', 2)")
run(mc, 1.5)
check(mc.eval("__mcLiquid().ambientGain") == 1 and mc.eval("#__mcLiquid().liveMotes") > 0, "and come again with the next")
mc.execute("__land('Cast-G'); __settings.manaCostColor:SetValue('fire')")
run(mc, 1)
mc.execute("__ns.Core.Try('manaCostColor', 'frost')")
tried = mc.eval("__front(__mcLiquid()) == __of('frost')")
mc.execute("__ns.Core.Try(nil)")
check(tried and mc.eval("__front(__mcLiquid()) == __of('fire')"), "a tile tried shows on it, and goes with the mouse")
mc.execute("__ns.Core.Try('healHolyColor', 'frost'); __ns.Core.Try(nil); __settings.manaCostColor:SetValue('default')")
check(abs(mc.eval("__mcLiquid().theme.fillB[3]") - 0.95) < 0.001, "Default is its own violet again")
mc.execute("__settings.manaCostColor:SetValue('prismatic'); __castOne('Cast-R', 1)")
run(mc, 0.95)
paler = mc.eval("""(function()
    local l = __mcLiquid()
    local _, own = __ns.Themes.list.prismatic:Colors(l.t, 1)
    local _, b = l.theme:Colors(l.t, 1)
    return b[1] + b[2] + b[3] - own[1] - own[2] - own[3]
end)()""")
check(paler > 0.1, f"Prismatic, whose colours change by themselves, turns paler as it charges too ({paler:.2f})")
mc.execute("__land('Cast-R')")
run(mc, 2)
for theme in mc.eval("__ns.Themes.order").values():
    mc.execute(f"__settings.manaCostColor:SetValue({theme!r}); __castOne('T', 0.3)")
    run(mc, 0.3)
    mc.execute("__land('T')")
    run(mc, 0.1)
check(not any("Error" in m for m in chat(mc)), "every theme works on it")
mc.execute("__settings.manaCostColor:SetValue('default'); __ns.Editor.Open('mana')")
MP = "__ns.Editor.State().ui.pages.combat"
MCARD = MP + ".markers[4]"
check(mc.eval(MCARD + ".marker.key") == "manaCost" and mc.eval(MCARD + ".shown") and not mc.eval(MP + ".markers[1].shown"),
      "it has a card on the Mana & Rage sub-tab")
mc.execute(f"__click({MCARD}.header)")
check(mc.eval(MCARD + ".drawer.shown and " + MCARD + ".slots[1].pane.shown and not " + MCARD + ".slots[1].shown")
      and mc.eval(MCARD + ".summary.text") == "Its own violet", "opened, its colour tiles show at once")
mc.execute(f"__click({MCARD}.slots[1].pane.tiles.fire)")
check(mc.eval("__ns.Core.Get('manaCostColor')") == "fire" and mc.eval(MCARD + ".summary.text") == "Your colour",
      "a tile picks it")
mc.execute(f"__click({MCARD}.opts.manaCostBurst)")
check(mc.eval("__ns.Core.Get('manaCostBurst')") is False, "and the burst has its box")
# The editor's examples cast.
mc.execute("""
    for _, e in pairs(__ns.Editor.State().ui.examples) do if e.SetScene then e:SetScene('power') end end
    function __demos(what)
        local n = 0
        for _, m in pairs((select(3, __ns.ManaCost.State()))) do
            if m[what] and not m.err then n = n + 1 end
        end
        return n
    end""")
seen = 0
for _ in range(30):
    run(mc, 0.1)
    seen = max(seen, mc.eval("__demos('on')"))
check(seen >= 1 and mc.eval("__demos('bar')") >= 1, f"the examples cast in the Power scene, showing it ({seen})")
check(mc.eval("""(function()
    for _, m in pairs((select(3, __ns.ManaCost.State()))) do
        if m.err or __front(m.liquids[1].liquid) ~= __of('fire') then return false end
    end
    return true
end)()"""), "in the colour picked")
mc.execute("__settings.manaCost:SetValue(false)")
run(mc, 3)
check(mc.eval("__demos('on')") == 0, "and not with it off")
check(not any("Error" in m for m in chat(mc)), "no errors")
odd = session("{ setupDone = true, global = { manaCostColor = 'user:9' } }")
check(odd.eval("__ns.Core.Get('manaCostColor')") == "default", "a saved theme that is gone goes back to its own")

# The Personal Resource Display, whose segment is a texture on the bar, and our taller player frame.
mc = session("{ setupDone = true, heals = false, manaBuild = false, playerPowerHeight = 16 }", """
    __player.power = 0
    PersonalResourceDisplayFrame:Show()
    __spells[133] = { 'Fireball', 'Hurls a fiery ball.' }
    __spellCosts[133] = { { type = 0, name = 'MANA', cost = 42 } }""")
run(mc, 1.5)
# The first cast after login in a fight: our taller frame, which comes after login, is ready as the fight starts.
mc.execute("__fire('PLAYER_REGEN_DISABLED'); __combat = true")
mc.execute("""
    __casting.player = { kind = 'cast', name = 'Spell', trade = false, guid = 'Cast-1', from = GetTime() * 1000,
                         to = GetTime() * 1000 + 2000 }
    PlayerFrame.manabar.ManaCostPredictionBar:Show()
    PersonalResourceDisplayFrame.PowerBar.ManaCostPredictionBar:Show()
    __fire('UNIT_SPELLCAST_START', 'player', 'Cast-1', 133)
    function __where()
        local out = {}
        for _, m in pairs((__ns.ManaCost.State())) do if m.clip.shown then out[#out + 1] = m.label end end
        table.sort(out)
        return table.concat(out, ', ')
    end
""")
run(mc, 0.5)
check(mc.eval("__where()") == "Personal Resource Display, taller player frame",
      f"it shows on the Personal Resource Display and our taller frame, not on the game's under it ({mc.eval('__where()')})")
check(mc.eval("""(function()
    for bar, m in pairs((__ns.ManaCost.State())) do
        local p = m.liquids[1].pool.points.BOTTOMRIGHT -- laid out as it first shows
        if not m.spec.mask or (m.clip.shown and m.clip.points.BOTTOMRIGHT.x + p.x ~= 0) then return false end
        if m.label == 'Personal Resource Display' and not m.spec.raised then return false end
    end
    return true
end)()"""), "each is cut by its bar's mask and at the bar's end, only its sparks flying past")
check(mc.eval("PersonalResourceDisplayFrame.PowerBar.ManaCostPredictionBar.alpha") == 0
      and mc.eval("__ns.TallFrames.Bars()[2] ~= nil"), "the display's own segment transparent meanwhile")
check(not any("Error" in m for m in chat(mc)), "no errors")

print("== rage fury")
check(lua.eval("__ns.Core.db.rageFury") is True, "on by default")
rf = session("{ setupDone = true, heals = false, shield = false, weakenedSoul = false, dots = false, manaBuild = false, manaCost = false }")
rf.execute("""
    __spellCosts[78] = { { type = 1, name = 'RAGE', cost = 15 } }
    __spellCosts[6673] = {}
    function __fury() return __ns.Bars.Liquid(PlayerFrame.manabar) and __furyOf(PlayerFrame.manabar) end
    -- The fury's frames: under the bar liquid's frame, the first holding the fury's alpha.
    function __furyOf(bar)
        local _, _, mover = __ours(bar)
        for _, f in ipairs(__frames) do
            if f.parent == mover then return f end
        end
    end
    function __listens(e) -- but the cast bar's own frame (CastBar.lua)
        for _, f in ipairs(__frames) do if not __ns.CastBar.ours[f] and f.events[e] then return true end end
        return false
    end
""")
rf.execute("__powerPercent.player = 0.3")
run(rf, 0.5)
check(rf.eval("__fury() ~= nil and __fury().shown"), "a fury over the rage bar")
check(rf.eval("issecretvalue(__fury().alpha)"), "its alpha is the client's secret, from a curve on the rage")
check(rf.eval("__reveal(__fury().alpha)") == 0, "at 30% rage it does not show")
rf.execute("__powerPercent.player = 0.75")
run(rf, 0.2)
mid = rf.eval("__reveal(__fury().alpha)")
check(0.1 < mid < 0.6, f"at 75% it shows in part ({mid:.2f})")
rf.execute("__powerPercent.player = 1")
run(rf, 0.2)
check(rf.eval("__reveal(__fury().alpha)") == 1, "at full it is all there is")
check(rf.eval("""(function()
    local base = __ns.Bars.Liquid(PlayerFrame.manabar)
    local fl = __ns.Bars.FuryLiquid(PlayerFrame.manabar)
    if not fl or fl.leader ~= base then return false end
    for i = 1, #base.pos do
        if math.abs(fl:FrontOffset(i) - base:FrontOffset(i)) > 2 then return false end
    end
    return true
end)()"""), "its front lies on the bar liquid's, but for a tremble")
check(rf.eval("__listens('UNIT_SPELLCAST_SUCCEEDED')"), "listens for the player's casts while it shows")

rf.execute("__fire('UNIT_SPELLCAST_SUCCEEDED', 'player', 'Cast-1', 6673)")
run(rf, 0.5)
quiet = rf.eval("__motes(PlayerFrame.manabar)")
rf.execute("__powerPercent.player = 0.5; __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', 'Cast-2', 78)")
run(rf, 0.15)
burst = rf.eval("""(function()
    local n = 0
    for _, r in ipairs(__regions) do
        if r.parent and r.parent.parent == __fury() and r.shown and r.layer == 'OVERLAY' and r.sub == 4 then n = n + 1 end
    end
    return n
end)()""")
check(burst >= 30, f"spending rage bursts in sparks ({burst})")
check(rf.eval("__reveal(__fury().alpha)") == 1, "at the rage there was, though it has dropped")
run(rf, 1.2)
check(rf.eval("__reveal(__fury().alpha)") == 0, "then the fury comes back in at the rage that is left")
rf.execute("__fire('UNIT_SPELLCAST_SUCCEEDED', 'player', 'Cast-3', 6673)")
check(rf.eval("__ns.Bars.FuryLiquid(PlayerFrame.manabar).energy") < 1.0, "a cast that costs no rage does not burst")
run(rf, 1.5)
rf.execute("__powerPercent.player = 0.2; __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', 'Cast-4', 78)")
run(rf, 0.1)
low = rf.eval("__motes(PlayerFrame.manabar)")
check(rf.eval("__reveal(__fury().alpha)") == 0 and low >= 15,
      f"a spend at low rage, the fury out of sight, still throws sparks off the bar's own liquid ({low})")
check(not any("Error" in m for m in chat(rf)), "no errors (the rage stayed secret)")

rf.execute("__player.power = 0; __fire('UNIT_DISPLAYPOWER', 'player')")
run(rf, 0.2)
check(not rf.eval("__fury().shown") and not rf.eval("__listens('UNIT_SPELLCAST_SUCCEEDED')"),
      "not on mana, and no casts listened to")
rf.execute("__player.power = 1")
run(rf, 0.2)
check(rf.eval("__fury().shown"), "back on rage (a druid leaving Bear Form and back)")
rf.execute("__settings.rageFury:SetValue(false)")
run(rf, 0.2)
check(not rf.eval("__fury().shown") and not rf.eval("__listens('UNIT_SPELLCAST_SUCCEEDED')"), "off: gone")
dbg = rf.eval("__ns.Bars.Debug()")
check(any("rage fury: off, curves yes" in dbg[i] for i in range(1, len(dbg) + 1)), "/sab debug reports it")

nc = session(setup="C_CurveUtil = nil")
run(nc, 0.5)
check(not any("Error" in m for m in chat(nc))
      and nc.eval("(select(2, __liquid(PlayerFrame.manabar)))") > 0,
      "a client without curves keeps the plain liquid, without an error")

print("== DoT tracking: DoesItDie 0.9.1 to 0.9.4")
dd = session("{ setupDone = true, dots = true, heals = false, shield = false, manaBuild = false, rageFury = false }")
dd.execute("""
    __spells[172] = { 'Corruption', 'Corrupts the target, causing 36 Shadow damage over 12 sec.' }
    __spells[1079] = { 'Rip', 'Finishing move that causes damage over time.  Damage increases per combo point and by '
        .. 'your Attack Power:\\n   1 point  : 57 damage over 12 sec.\\n   2 points: 90 damage over 12 sec.\\n   3 points: '
        .. '123 damage over 12 sec.\\n   4 points: 156 damage over 12 sec.\\n   5 points: 189 damage over 12 sec.' }
    function __total() return (__ns.Dots.Target()) end
    function __on(unit) return (__ns.Dots.Unit(unit)) end
    function __send(id, guid, name) __fire('UNIT_SPELLCAST_SENT', 'player', name, guid, id) end
    function __done(id, guid) __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', guid, id) end
    function __cast(id, guid) __send(id, guid, __target and __target.name or ''); __done(id, guid) end
    function __shadow() __fire('UNIT_COMBAT', 'target', 'WOUND', '', __secret(), 32) end
    function __log()
        local t = {}
        for _, l in ipairs(__ns.Dots.Debug(80)) do t[#t + 1] = l end
        return table.concat(t, '\\n')
    end
    function __mob(n) __target = { guid = 'Creature-0-1-2-3-100-000' .. n, name = 'Kobold Miner' }; __fire('PLAYER_TARGET_CHANGED') end
    __mob(1)
""")
run(dd, 0.2)
dd.execute("__combat = true; __cast(172, 'Cast-1')")
for _ in range(4):
    run(dd, 3)
    dd.execute("__shadow()")
check("TICK Corruption (amount hidden)" in dd.eval("__log()") and dd.eval("__total()") == 0,
      "Corruption's four ticks matched with their amounts hidden, and it ends with its last")
dd.execute("""__meter.spells = { { spellID = 172, totalAmount = 60 } }
    __combat = false; __fire('PLAYER_REGEN_ENABLED')""")
run(dd, 0.7)
check(dd.eval("SmoothAnimatedBarsDB.dotTicks[172]") == 15 and dd.eval("SmoothAnimatedBarsDB.dotTickWeights[172]") == 4
      and "LEARN Corruption: meter 60 over 4 tick(s) = 15.0 per tick (description 9.0)" in dd.eval("__log()"),
      "after combat the damage meter's total teaches its real tick (15, with spell power), not the tooltip's 9")
dd.execute("__mob(2); __combat = true; __cast(172, 'Cast-2')")
run(dd, 0.1)
check(dd.eval("__total()") == 60, f"the next Corruption starts from it: 4 ticks of 15 ({dd.eval('__total()')})")
dd.execute("SmoothAnimatedBarsDB.dotTicks[172] = 30")
run(dd, 0.1)
check(dd.eval("__total()") == 60, "a size learned meanwhile doesn't move a DoT that hasn't ticked yet")
dd.execute("SmoothAnimatedBarsDB.dotTicks[172] = 15")
# Never ticks, on a mob whose hits show their school: resisted, dropped.
dd.execute("__fire('UNIT_COMBAT', 'target', 'WOUND', '', __secret(), 1)")
run(dd, 7)
check(dd.eval("__total()") == 0 and "DROP Corruption never ticked" in dd.eval("__log()"),
      "a Corruption that never ticks on a mob whose hits show their school is dropped (resisted)")
dd.execute("__mob(3); __cast(172, 'Cast-3'); __fire('UNIT_COMBAT', 'target', 'WOUND', '', __secret(), __secret())")
run(dd, 7)
check(dd.eval("__total()") == 30, f"where the school is hidden too, no tick could be matched: it runs on ({dd.eval('__total()')})")
dd.execute("""__combat = false; __meter.spells = { { spellID = 172, totalAmount = 900 } }
    __fire('PLAYER_REGEN_ENABLED')""")
run(dd, 0.7)
check(dd.eval("SmoothAnimatedBarsDB.dotTicks[172]") == 15 and dd.eval("__log()").count("LEARN Corruption:") == 1,
      "a fight where no tick was counted teaches nothing, whatever the meter says")
dd.execute("__mob(4); __combat = true; __cast(172, 'Cast-4')")
for _ in range(2):
    run(dd, 3)
    dd.execute("__shadow()")
dd.execute("__mob(5)")
run(dd, 7)
dd.execute("""__combat = false; __meter.spells = { { spellID = 172, totalAmount = 60 } }
    __fire('PLAYER_REGEN_ENABLED')""")
run(dd, 0.7)
check(dd.eval("SmoothAnimatedBarsDB.dotTicks[172]") == 15 and "ticked out of sight" in dd.eval("__log()"),
      "a DoT seen ticking, then left ticking out of sight (tabbed away): the meter has ticks the tally doesn't, so "
      "nothing is learned (it saved 1.7 times the real tick before, a review caught it)")
check(dd.eval("__ns.Dots.parseDirectPart('Burns the enemy for 11 Fire damage and then an additional 20 Fire damage over 15 sec.')") == 11
      and dd.eval("__ns.Dots.parseDirectPart('Rakes the target for 19 damage and an additional 39 damage over 9 sec.')") == 19
      and dd.eval("__ns.Dots.parseDirectPart('Corrupts the target, causing 36 Shadow damage over 12 sec.')") == 0
      and dd.eval("__ns.Dots.parseDirectPart('Verbrennt den Feind und fügt ihm 11 Feuerschaden sowie 20 Feuerschaden über 15 Sek. zu.')") == 11
      and dd.eval("__ns.Dots.parseDirectPart('Brûle l’ennemi et lui inflige 11 points de dégâts de Feu')") is None,
      "an upfront hit (Immolate, Rake) is split off the meter's total; in a language it can't be read in, nothing is learned")

# Where the cast goes.
dd.execute("""
    __target = { guid = 'Creature-0-1-2-3-100-0010', name = 'Kobold Miner', dead = true }
    __units.softenemy = { guid = 'Creature-0-1-2-3-100-0011', name = 'Kobold Miner' }
    __fire('PLAYER_TARGET_CHANGED')
    __cast(172, 'Cast-4')
""")
run(dd, 0.1)
check(dd.eval("__on('softenemy')") > 0 and dd.eval("__total()") == 0,
      "with action targeting, a cast over the last kill's corpse goes on the soft enemy, not the corpse")
dd.execute("""
    __units.softenemy = nil
    __target = { guid = 'Creature-0-1-2-3-100-0012', name = 'Kobold Miner' }
    __units.mouseover = { guid = 'Creature-0-1-2-3-100-0013', name = 'Kobold Geomancer' }
    __fire('PLAYER_TARGET_CHANGED')
    __send(172, 'Cast-5', 'Kobold Geomancer'); __done(172, 'Cast-5')
""")
run(dd, 0.1)
check(dd.eval("__on('mouseover')") > 0 and dd.eval("__total()") == 0,
      "a /cast [@mouseover] macro's DoT goes on the mob under the mouse")
dd.execute("""
    __units.mouseover = { guid = 'Creature-0-1-2-3-100-0014', name = 'Kobold Miner' }
    GetCVarBool = function(name) return name == 'enableMouseoverCast' end
    GetModifiedClick = function(action) return action == 'MOUSEOVERCAST' and 'NONE' or nil end
    __cast(172, 'Cast-6')
""")
run(dd, 0.1)
check(dd.eval("__on('mouseover')") > 0 and dd.eval("__total()") == 0,
      "with the game's own Mouseover Cast on, a cast goes on the mob under the mouse, even one named like the target")
dd.execute("GetCVarBool, GetModifiedClick, __units.mouseover = nil, nil, nil")

# A finisher and a white swing missing in the same instant.
dd.execute("__mob(5); __comboPoints = 5; __cast(1079, 'Cast-7'); __fire('UNIT_COMBAT', 'target', 'MISS', '', 0, 1)")
run(dd, 0.05)
check(dd.eval("__total()") == 0, "a Rip with a miss right after it is dropped at first")
dd.execute("__comboPoints = 0")
run(dd, 0.6)
check(dd.eval("__total()") == 189 and "spent: it landed, restored" in dd.eval("__log()"),
      f"its five combo points were spent, so it landed: it's put back ({dd.eval('__total()')})")
dd.execute("__mob(6); __comboPoints = 5; __cast(1079, 'Cast-8'); __fire('UNIT_COMBAT', 'target', 'MISS', '', 0, 1)")
run(dd, 0.6)
check(dd.eval("__total()") == 0 and "it missed" in dd.eval("__log()"),
      "a Rip that kept its combo points missed: it stays dropped")
# Garrote opens from stealth and starts the white swings with it: a swing's miss in that instant dropped Garrotes that
# had landed (reported by a player: Garrote never showed). A builder that landed gained its point.
dd.execute("""__spells[703] = { 'Garrote', 'Garrote the enemy, causing 144 damage over 18 sec, increased by your Attack '
        .. 'Power.  Must be stealthed and behind the target.  Awards 1 combo point.' }
    __mob(7); __comboPoints = 0; __cast(703, 'Cast-9'); __fire('UNIT_COMBAT', 'target', 'MISS', '', 0, 1)""")
run(dd, 0.05)
check(dd.eval("__total()") == 0, "a Garrote with a white swing's miss right after it is dropped at first")
dd.execute("__comboPoints = 1")
run(dd, 0.6)
check(dd.eval("__total()") == 144 and "awarded: it landed, restored" in dd.eval("__log()"),
      f"its combo point came, so it landed: it's put back ({dd.eval('__total()')})")
dd.execute("__mob(8); __comboPoints = 0; __cast(703, 'Cast-10'); __fire('UNIT_COMBAT', 'target', 'MISS', '', 0, 1)")
run(dd, 0.6)
check(dd.eval("__total()") == 0 and dd.eval("__log()").count("it missed") == 2,
      "a Garrote that gained no point missed: it stays dropped")
dd.execute("__mob(9); __comboPoints = 0; __cast(703, 'Cast-11')")
run(dd, 0.6)
check(dd.eval("__total()") == 144, "a Garrote with no miss after it shows as before")
dd.execute("__mob(0); __comboPoints = 5; __cast(703, 'Cast-12'); __fire('UNIT_COMBAT', 'target', 'MISS', '', 0, 1)")
run(dd, 0.6)
check(dd.eval("__total()") == 0 and "already 5 points, can't tell, stays dropped" in dd.eval("__log()"),
      "a Garrote cast at five combo points can't be told by them: it stays dropped, and /sab dots says why")

# Ported from DoesItDie 0.10.x.
# Immolation Trap in combat: its first tick's amount is hidden there, and only a readable amount sprang it.
dd.execute("""__spells[13795] = { 'Immolation Trap', 'Place a fire trap that will burn the first enemy to approach for '
        .. '105 Fire damage over 15 sec.  Trap will exist for 1 min.' }
    __mob(11); __combat = true; __cast(13795, 'Cast-20')""")
run(dd, 4)  # a mob walks in, and the first tick comes an interval later
# Before it, a mob's Fire spell lands on the hunter (UNIT_COMBAT comes for the player too): not the trap.
dd.execute("__fire('UNIT_COMBAT', 'player', 'WOUND', '', __secret(), 4)")
run(dd, 0.1)
check("sprung on player" not in dd.eval("__log()"),
      "a Fire hit on the player while Immolation Trap is armed does not spring it there")
dd.execute("__fire('UNIT_COMBAT', 'target', 'WOUND', '', __secret(), 4)")
run(dd, 0.1)
check(dd.eval("__total()") == 84 and "TRAP Immolation Trap sprung on target (amount hidden)" in dd.eval("__log()"),
      f"Immolation Trap springs on a Fire hit with its amount hidden, as in combat: four ticks of 21 left "
      f"({dd.eval('__total()')})")

# Lacerate stacks for a druid: a recast is one more application on the running beat, not a new schedule.
dd.execute("""__player.class = 'DRUID'
    __spells[1328617] = { 'Lacerate', 'Lacerates the enemy for 20 damage and an additional 75 damage over 15 sec.  '
        .. 'Stacks up to 5 times.' }
    __mob(12); __cast(1328617, 'Cast-21')""")
run(dd, 0.1)
one = dd.eval("__total()")
run(dd, 1.4)
dd.execute("__cast(1328617, 'Cast-22')")
run(dd, 0.1)
check(dd.eval("__total()") == 150 and "stack 2 (ticks kept on the beat, next at +1.5s)" in dd.eval("__log()"),
      f"a druid's second Lacerate is a second stack on the first's beat: twice the damage to come ({one} then "
      f"{dd.eval('__total()')})")
# A recast just after a tick was due, with that tick landing a moment later: it is the new stack's first, not nobody's.
dd.execute("__mob(18); __cast(1328617, 'Cast-29')")
run(dd, 3.02)
dd.execute("__cast(1328617, 'Cast-30')")
run(dd, 0.04)
dd.execute("__fire('UNIT_COMBAT', 'target', 'WOUND', '', __secret(), 1)")
run(dd, 0.05)
check("TICK Lacerate (amount hidden) on target (tick 1/5)" in dd.eval("__log()"),
      "a Lacerate tick landing just after a recast is the new stack's first tick, not lost between the two")
dd.execute("__mob(19); __cast(1328617, 'Cast-31')")
run(dd, 15.2)  # ran out at 15, still on the books until housekeep drops it at 15.45 (found in review)
dd.execute("__cast(1328617, 'Cast-32')")
run(dd, 0.1)
check(dd.eval("__total()") == 75,
      f"a Lacerate that ran out isn't stacked onto: the recast starts again at one stack, not two ({dd.eval('__total()')})")
dd.execute("__player.class = 'PALADIN'")

# The pet's Scorpid Poison: its casts never reached the tracking.
dd.execute("""__spells[24583] = { 'Scorpid Poison', 'Stings the target, causing 10 Nature damage over 10 sec.  Stacks '
        .. 'up to 5 times.' }
    __mob(13)
    __fire('UNIT_SPELLCAST_SUCCEEDED', 'pet', 'Cast-23', 24583); __fire('UNIT_SPELLCAST_SUCCEEDED', 'pet', 'Cast-24', 24583)""")
run(dd, 0.1)
check(dd.eval("__total()") == 20 and "PETDOT Scorpid Poison (id 24583): stacks 2/5" in dd.eval("__log()"),
      f"the pet's Scorpid Poison is tracked on its target, two casts two stacks ({dd.eval('__total()')})")

# Sizes learned under the old reading of "1,140" (read as 140) are forgotten once, on that spell's first cast.
dd.execute("""__spells[10894] = { "Shadow Word: Pain", 'A word of darkness that causes 1,140 Shadow damage over 24 sec.' }
    SmoothAnimatedBarsDB.dotTicks[10894] = 23; SmoothAnimatedBarsDB.dotTickWeights[10894] = 6
    __mob(14); __cast(10894, 'Cast-25')""")
run(dd, 0.1)
check(dd.eval("SmoothAnimatedBarsDB.dotTicks[10894]") is None and dd.eval("__total()") == 1140
      and "forgot sizes learned under the old reading" in dd.eval("__log()"),
      f"a spell whose tooltip now reads over 999 forgets the size learned when it was misread ({dd.eval('__total()')})")
dd.execute("SmoothAnimatedBarsDB.dotTicks[10894] = 200; __mob(15); __cast(10894, 'Cast-26')")
run(dd, 0.1)
check(dd.eval("SmoothAnimatedBarsDB.dotTicks[10894]") == 200, "and only once: what it learns after stays")
dd.execute("SmoothAnimatedBarsDB.dotTicks[10894] = nil; __combat = false; __fire('PLAYER_REGEN_ENABLED')")
run(dd, 0.7)

# An avoided cast dealt nothing: it no longer stops the fight teaching its spell, and its upfront hit isn't taken off.
dd.execute("""__spells[1822] = { 'Rake', 'Rakes the target for 20 damage and an additional 30 damage over 9 sec.  Awards 1 '
        .. 'combo point.' }
    __meter.spells = nil
    __mob(16); __combat = true; __comboPoints = 0; __cast(1822, 'Cast-27'); __fire('UNIT_COMBAT', 'target', 'DODGE', '', 0, 1)""")
run(dd, 0.6)
dd.execute("__mob(17); __cast(1822, 'Cast-28')")
for _ in range(3):
    run(dd, 3)
    dd.execute("__fire('UNIT_COMBAT', 'target', 'WOUND', '', __secret(), 1)")
dd.execute("""__meter.spells = { { spellID = 1822, totalAmount = 50 } }
    __combat = false; __fire('PLAYER_REGEN_ENABLED')""")
run(dd, 0.7)
check(dd.eval("SmoothAnimatedBarsDB.dotTicks[1822]") == 10
      and "LEARN Rake: meter 50 over 3 tick(s) minus upfront hit = 10.0 per tick" in dd.eval("__log()"),
      f"a dodged Rake doesn't stop the fight teaching Rake, and only the Rake that landed has its upfront hit taken off: "
      f"(50 - 20) / 3 = 10 ({dd.eval('SmoothAnimatedBarsDB.dotTicks[1822]')})")
# A bleed dropped for a miss that may have been a white swing's (no combo points to say) may have landed and ticked
# unseen: the meter would hold damage the tally doesn't, so that fight still teaches it nothing.
dd.execute("""__spells[772] = { 'Rend', 'Wounds the target causing them to bleed for 15 damage over 9 sec.' }
    __meter.spells = nil
    __mob(20); __combat = true; __cast(772, 'Cast-33'); __fire('UNIT_COMBAT', 'target', 'PARRY', '', 0, 1)""")
run(dd, 0.3)
dd.execute("__mob(21); __cast(772, 'Cast-34')")
for _ in range(3):
    run(dd, 3)
    dd.execute("__fire('UNIT_COMBAT', 'target', 'WOUND', '', __secret(), 1)")
dd.execute("""__meter.spells = { { spellID = 772, totalAmount = 30 } }
    __combat = false; __fire('PLAYER_REGEN_ENABLED')""")
run(dd, 0.7)
check(dd.eval("SmoothAnimatedBarsDB.dotTicks[772]") is None and "LEARN Rend skipped: a cast was dropped for an avoid"
      in dd.eval("__log()"), "a Rend dropped for a parry that may have been a white swing's still keeps that fight from "
      "teaching Rend (it may have ticked unseen)")
# The same for a Lacerate stack: dropped, it carries the earlier stacks' ticks, so "never ticked" didn't catch it and a
# fight where it landed after all taught twice the real tick (found in review).
dd.execute("""__player.class = 'DRUID'; __meter.spells = nil
    __mob(22); __combat = true; __cast(1328617, 'Cast-35')""")
for _ in range(2):
    run(dd, 3)
    dd.execute("__fire('UNIT_COMBAT', 'target', 'WOUND', '', __secret(), 1)")
run(dd, 0.5)
dd.execute("__cast(1328617, 'Cast-36'); __fire('UNIT_COMBAT', 'target', 'MISS', '', 0, 1)")
for _ in range(3):
    run(dd, 3)
    dd.execute("__fire('UNIT_COMBAT', 'target', 'WOUND', '', __secret(), 1)")
dd.execute("""__meter.spells = { { spellID = 1328617, totalAmount = 190 } }
    __combat = false; __fire('PLAYER_REGEN_ENABLED')""")
run(dd, 0.7)
check(dd.eval("SmoothAnimatedBarsDB.dotTicks[1328617]") is None
      and "LEARN Lacerate skipped: a cast was dropped for an avoid" in dd.eval("__log()"),
      "a Lacerate stack dropped for a miss that may have been a white swing's keeps that fight from teaching Lacerate")
dd.execute("__player.class = 'PALADIN'")
check(not any("Error" in m for m in chat(dd)), "no errors")

print("== shield")
sh = session("{ setupDone = true, heals = false, manaBuild = false }", "__player.class = 'PRIEST'")
sh.execute("""
    __spells[17] = { 'Power Word: Shield', 'Draws on the soul of the party member to shield them.' }
    function __sh() return __ns.Shield.State() end
    function __gameAbsorb() return PlayerFrame.healthbar.TotalAbsorbBar, PlayerFrame.healthbar.OverAbsorbGlow end
    function __healthFront() local _, _, mover = __ours(PlayerFrame.healthbar); return mover.points.TOPRIGHT.rel end
    function __healthClip() local _, clip = __ours(PlayerFrame.healthbar); return clip end
""")
run(sh, 0.3)
SH = "__sh()"
check(sh.eval("__ns.Core.db.shield") is True and sh.eval(SH + " ~= nil") and sh.eval(SH + ".bar == PlayerFrame.healthbar"),
      "on by default, built on the player frame's health bar")
check(sh.eval(f"{SH}.glass.masks ~= nil and {SH}.glass.masks[1] == PlayerFrame.healthbar.parent.HealthBarMask")
      and sh.eval(f"{SH}.rim.masks[1] == PlayerFrame.healthbar.parent.HealthBarMask")
      and sh.eval(SH + ".glass.blend") == "BLEND" and sh.eval(SH + ".glass.alpha") == 1,
      "its glass is opaque and its own colour, and it is cut by the bar's own mask, as the health liquid is")
check(not sh.eval(SH + ".clip.shown") and sh.eval("__healthFront() ~= " + SH + ".start"), "no shield: nothing shown")
sh.execute("__absorb.whole = 60; (__gameAbsorb()):Show()")
run(sh, 0.3)
check(sh.eval(SH + ".clip.shown") and sh.eval(SH + ".flash") > 0,
      "a shield going up, as the game's own absorb bar says: it shows, with a flash")
check(sh.eval(SH + ".sheen.alpha") == 0.16 and sh.eval(SH + ".strandsB.alpha") == 0.45
      and sh.eval(SH + ".mover.alpha") == 1,
      "its layers keep their own strengths while it shows, the whole faded by its frame (a texture has one alpha: "
      "fading the layers in with SetAlpha made the faint sheen opaque in game, a flat cream block)")
check(sh.eval(f"{SH}.glass.masks[2] == {SH}.edge and {SH}.strandsA.masks[2] == {SH}.edge")
      and sh.eval(f"{SH}.edge.file:sub(-10)") == "ShieldEdge" and sh.eval(f"{SH}.rim.masks[2] == nil"),
      "its body ends on the rim's crescent (in game it ran on past the rim), the rim itself left whole")
check(sh.eval(f"{SH}.contact.shown and {SH}.spill.points.TOPRIGHT.rel == {SH}.start")
      and sh.eval(f"{SH}.seam == nil and {SH}.veil == nil and {SH}.glassFade == nil"),
      "where the health liquid meets it: its light spills back over the health, with no crescent (a stray C in game) "
      "and no band of a colour of its own (a strip with a step in game)")
check(sh.eval(f"{SH}.shed.shown and {SH}.shed.parent == PlayerFrame.healthbar and #{SH}.beams") == 6
      and sh.eval(f"{SH}.beams[1].tex.file:sub(-4)") == "Beam"
      and sh.eval(f"(function() for _, b in ipairs({SH}.beams) do if b.tex.alpha > 0 then return true end end end)()"),
      "it sheds god rays past the bar from its rim, in a frame of their own that does not clip them")
check(sh.eval(f"(function() for _, q in ipairs({SH}.sparks) do if q.tex.shown then return true end end end)()"),
      "and lets off embers of light while it holds, with no hit")
check(sh.eval(f"{SH}.run.value ~= nil and issecretvalue({SH}.run.value)") and sh.eval(f"{SH}.run.interpolation") == 1
      and sh.eval(f"{SH}.run.reverse") and sh.eval(f"{SH}.run.points.TOPRIGHT.rel == {SH}.proxy.fill"),
      "its size comes from the game's calculator as a secret, back from the health's front, with the client's smoothing")
check(sh.eval("__healthFront() == " + SH + ".start") and sh.eval(f"{SH}.run.points.TOPRIGHT.x") == -3
      and sh.eval(f"{SH}.ghost.points.TOPRIGHT.x") == -3
      and sh.eval(f"{SH}.fadeIn.points.TOPLEFT.rel == {SH}.hold and {SH}.pool.points.TOPLEFT.rel == {SH}.hold")
      and sh.eval(f"{SH}.ghost.reverse and {SH}.ghost.points.TOPRIGHT.rel == {SH}.proxy.fill")
      and sh.eval(f"{SH}.ghost.value == {SH}.run.value")
      and sh.eval(f"{SH}.fadeIn.points.TOPLEFT.x") < 0
      and sh.eval(f"{SH}.pool.points.TOPLEFT.x") == sh.eval(f"{SH}.fadeIn.points.TOPLEFT.x")
      and sh.eval(f"{SH}.fadeIn.file:sub(-10)") == "ShieldFade"
      and sh.eval(f"(function() for _, t in ipairs({{ {SH}.glass, {SH}.sheen, {SH}.strandsA, {SH}.rays[1].tex, "
                  f"{SH}.motes[1].tex }}) do if t.masks[3] ~= {SH}.fadeIn then return false end end return true end)()"),
      "the health liquid ends where the shield starts, measured from the rim so it never passes the rim (from the "
      "health's front, a shield smaller than the rim's inset let the health run past it in game), never past the health "
      "(set past the start, it slid right as the "
      "shield drained, a gap at the bar's left end in game); the whole body fades in from just behind it, so its waves "
      "show lapping into the barrier")
sh.execute("""__laps, __lapMoved = 0, false
    local lap = __ns.Bars.Lap
    __ns.Bars.Lap = function(...)
        __laps = __laps + 1
        local vel = __ns.Bars.stateOf[PlayerFrame.healthbar].liquid.vel
        local before = {}
        for i, v in ipairs(vel) do before[i] = v end
        lap(...)
        for i, v in ipairs(vel) do if v ~= before[i] then __lapMoved = true end end
    end""")
run(sh, 5.2)  # laps come 1.1 to 2.5 s apart: two are sure in 5.2 s
check(sh.eval("__laps") >= 2 and sh.eval("__lapMoved"),
      "while it holds it laps at the health's front now and then, which ripples")
check(sh.eval("__healthClip().useParentLevel") and sh.eval(SH + ".clip.useParentLevel"),
      "both at the bar's level, under the game's text (raised over the shield, the health liquid hid the text in game)")
check(sh.eval("PlayerFrame.healthbar.TotalAbsorbBar.Fill.alpha") == 0
      and sh.eval("PlayerFrame.healthbar.TotalAbsorbBar.TiledFillOverlay.alpha") == 0
      and sh.eval("PlayerFrame.healthbar.OverAbsorbGlow.alpha") == 0,
      "the game's own absorb fill and glow are transparent while it shows")
sh.execute("""function __sparks()
        local n = 0
        for _, q in ipairs(__sh().sparks) do if q.tex.shown then n = n + 1 end end
        return n
    end""")
run(sh, 2)
sh.execute("__fire('UNIT_COMBAT', 'player', 'ABSORB', '', __secret(), 1)")
run(sh, 0.05)
check(sh.eval(SH + ".flare") > 0.5 and sh.eval("__sparks()") >= 5, "a hit it soaks: the rim flares and throws sparks")
run(sh, 0.15)
check(sh.eval(SH + ".push") > 0.5, "and a moment later the push reaches the health: the meeting lights up")
sh.execute("""function __shown(pool)
        local n = 0
        for _, q in ipairs(__sh()[pool]) do if q.tex.shown then n = n + 1 end end
        return n
    end""")
sh.execute("(__gameAbsorb()):Hide()")
run(sh, 0.1)
check(sh.eval(SH + ".ending") == "shatter" and sh.eval(SH + ".clip.shown") and sh.eval(f"{SH}.run.value") == 0
      and sh.eval(f"issecretvalue({SH}.ghost.value)") and sh.eval("__healthFront() == " + SH + ".start")
      and sh.eval(f"{SH}.run.points.TOPRIGHT.x") == -3
      and sh.eval(SH + ".body") == 1 and sh.eval(SH + ".cracks.shown") and sh.eval(SH + ".cracks.alpha") > 0,
      "broken by a hit: it strains, cracks glowing through the glass, the glass held in its place (the ghost) while "
      "the health flows up beneath it, held to the rim (faded at once, the empty bar showed between them in game; let "
      "through to the health's front, its last units showed past the rim)")
run(sh, 0.25)
check(sh.eval(SH + ".burstDone") and sh.eval(SH + ".body") < 1 and sh.eval(f"{SH}.run.points.TOPRIGHT.x") > -3 and sh.eval("__shown('shards')") >= 20
      and sh.eval(SH + ".blast.shown") and sh.eval(SH + ".wave.alpha") > 0 and sh.eval(SH + ".whiten.alpha") == 1,
      "then it shatters: the glass gone in a flash, shards flying, a shockwave off the rim")
run(sh, 1.1)
check(not sh.eval(SH + ".clip.shown") and sh.eval("__healthFront() ~= " + SH + ".start")
      and sh.eval("PlayerFrame.healthbar.TotalAbsorbBar.Fill.alpha") == 1 and sh.eval("__shown('shards')") == 0,
      "then it is gone, the health liquid back to its own front, the game's absorb display back")
sh.execute("__absorb.whole = 50; (__gameAbsorb()):Show()")
run(sh, 1.0)
sh.execute("(__gameAbsorb()):Hide()")
run(sh, 0.45)
check(sh.eval(SH + ".ending") == "shatter" and sh.eval(SH + ".burstDone") and sh.eval("__shown('shards')") >= 20,
      "run out or taken off, with no hit: it shatters all the same (a dissolve was tried and not liked)")
check(sh.eval("__shown('rimShards')") >= 20, "and shards burst from the rim too, whatever is left of the shield")
run(sh, 1.5)
check(not sh.eval(SH + ".clip.shown"), "and is gone")
sh.execute("SlashCmdList.SMOOTHANIMATEDBARS('shield')")
check(any("Calculator: yes" in m for m in chat(sh)) and any("Hits on you since login: ABSORB 1" in m for m in chat(sh))
      and any("Layout: bar 124.0 wide" in m for m in chat(sh)),
      "/sab shield reports what the game lets the addon read, and how the shield is laid out")
sh.execute("SlashCmdList.SMOOTHANIMATEDBARS('shield test')")
check(sh.eval(SH + ".testBlock.shown") and sh.eval(SH + ".testBlock.masks ~= nil"), "/sab shield test shows a block")
sh.execute("SlashCmdList.SMOOTHANIMATEDBARS('shield test off')")
check(not sh.eval(SH + ".testBlock.shown"), "and /sab shield test off hides it")
sh.execute("__absorb.whole = 40; (__gameAbsorb()):Show()")
run(sh, 0.3)
sh.execute("__settings.shield:SetValue(false)")
run(sh, 0.2)
check(not sh.eval(SH + ".clip.shown") and sh.eval("PlayerFrame.healthbar.TotalAbsorbBar.Fill.alpha") == 1
      and sh.eval("__healthFront() ~= " + SH + ".start"),
      "off: gone, the health liquid's front and the game's own absorb display back")
check(not any(f for f in sh.eval("(function() local t = {} for _, f in ipairs(__frames) do if f.events.UNIT_COMBAT then t[#t + 1] = f end end return t end)()").values()),
      "and no hits listened to")
sh.execute("__settings.shield:SetValue(true)")
run(sh, 0.2)
check(sh.eval(SH + ".clip.shown"), "on again, with the shield still up: it shows")
check(not any("Error" in m for m in chat(sh)), "no errors (health and the shield stayed secret)")

nc = session("{ setupDone = true }", "CreateUnitHealPredictionCalculator = nil")
run(nc, 0.3)
check(not nc.eval("__ns.Shield.State().clip.shown") and nc.eval("PlayerFrame.healthbar.TotalAbsorbBar.Fill.alpha") != 0
      and not any("Error" in m for m in chat(nc)),
      "without the game's calculator: no shield and no errors, the game's own absorb bar left showing")

print("== Weakened Soul")
ws = session("{ setupDone = true, heals = false, manaBuild = false }", "__player.class = 'PRIEST'")
ws.execute("""
    __spells[17] = { 'Power Word: Shield', 'Draws on the soul of the party member to shield them.' }
    __spells[11426] = { 'Ice Barrier', 'Instantly shields you, absorbing 438 damage.' }
    function __ws() return __ns.Soul.State() end
    function __sh() return __ns.Shield.State() end
    function __gameAbsorb() return PlayerFrame.healthbar.TotalAbsorbBar end
    function __on(list) local n = 0 for _, q in ipairs(list) do if q.tex.shown then n = n + 1 end end return n end
    function __mover() local _, _, mover = __ours(PlayerFrame.healthbar); return mover end
""")
run(ws, 0.3)
WS = "__ws()"
check(ws.eval("__ns.Core.db.weakenedSoul") is True and ws.eval(WS + ".bar == PlayerFrame.healthbar")
      and not ws.eval(WS + ".frame.shown") and ws.eval(WS + ".endAt") is None,
      "on by default, built on the player frame's health bar, nothing shown with no shield")
ws.execute("__absorb.whole = 60; __gameAbsorb():Show()")
run(ws, 0.3)
check(ws.eval(f"{WS}.endAt - GetTime()") > 14 and ws.eval(f"{WS}.endAt - GetTime()") <= 15,
      "a shield going up, as the game's own absorb bar says: 15 seconds of Weakened Soul")
check(ws.eval(f"{WS}.glass.ashen.shown") and ws.eval(f"{WS}.glass.ashen.alpha") > 0.5
      and ws.eval(f"{WS}.glass.ashen.parent == __sh().mover") and not ws.eval(WS + ".ash.shown"),
      "while the shield holds, its rim is ashen, in the glass itself; no ash on the health's front under it")
run(ws, 2)
check(ws.eval(f"__on({WS}.glass.embers)") > 0 and ws.eval(f"{WS}.glass.embers[1].tex.masks[3] == __sh().fadeIn"),
      "embers rise in the glass, cut to it as its body is")
ws.execute("__gameAbsorb():Show()")
before = ws.eval(f"{WS}.endAt")
ws.execute("__gameAbsorb():Hide()")
run(ws, 0.1)
check(not ws.eval(WS + ".ash.shown") and not ws.eval(f"{WS}.glass.ashen.shown"),
      "the shield breaking: no ash over the breaking glass (a grey block in the mockup)")
run(ws, 0.4)
check(ws.eval(f"__on({WS}.falling)") >= 10, "it bursts and leaves ash, drifting down off it")
run(ws, 0.8)
check(ws.eval(WS + ".ash.shown") and ws.eval(WS + ".ash.alpha") > 0.5
      and ws.eval(f"{WS}.grey.points.TOPRIGHT.rel == __mover()")
      and ws.eval(f"{WS}.grey.masks[1] == PlayerFrame.healthbar.parent.HealthBarMask"),
      "the glass gone, the health's front is ashen: on the liquid's own front, which the client moves, cut by the "
      "bar's mask")
check(ws.eval(f"(function() local n = 0 for _, q in ipairs({WS}.specks) do if q.tex.shown and "
              f"q.tex.points.CENTER.rel == __mover() then n = n + 1 end end return n end)()") >= 10,
      "with ash lodged in it as specks, on the front")
ash_early = ws.eval(WS + ".ash.alpha")
ws.execute("__gameAbsorb():Show()")
run(ws, 0.2)
ws.execute("__gameAbsorb():Hide()")
check(ws.eval(f"{WS}.endAt") == before, "another shield during Weakened Soul does not start it again")
run(ws, 9.0)
check(ws.eval(WS + ".crescent.shown") and ws.eval(WS + ".crescent.alpha") > 0.2
      and ws.eval(WS + ".ash.alpha") < ash_early,
      "as it wears off the ash fades and a crescent forms on the front")
check(ws.eval("(function() for _, q in ipairs(__ws().specks) do if q.glow.shown then return true end end end)()"),
      "the specks heat up, glowing")
run(ws, max(0.1, ws.eval(f"{WS}.endAt - GetTime()") + 0.1))
check(ws.eval(WS + ".rel") is not None and ws.eval(WS + ".flash.shown") and ws.eval(WS + ".flash.alpha") > 0.5
      and ws.eval(f"__on({WS}.beams)") == 6 and not ws.eval(WS + ".ash.shown"),
      "over: the crescent flashes white-hot with short rays, the ash gone")
run(ws, 2)
check(ws.eval(WS + ".endAt") is None and not ws.eval(WS + ".frame.shown"), "then nothing is left")

ws.execute("__fire('UNIT_SPELLCAST_SUCCEEDED', 'player', 'Cast-9', 11426); __gameAbsorb():Show()")
run(ws, 0.3)
check(ws.eval(WS + ".endAt") is None, "a shield right after your own Ice Barrier is the Ice Barrier: no Weakened Soul")
ws.execute("__gameAbsorb():Hide()")
run(ws, 1.6)
ws.execute("__fire('UNIT_SPELLCAST_SUCCEEDED', 'player', 'Cast-10', 17); __gameAbsorb():Show()")
run(ws, 0.3)
check(ws.eval(WS + ".endAt") is not None, "after your own Power Word: Shield it is")
ws.execute("__aurasReadable = true; __playerAuras[6788] = nil")
run(ws, 1.1)
check(ws.eval(WS + ".endAt") is not None,
      "out of combat, the debuff not read for a wait it was never seen in: the wait goes on (the client has answered "
      "none for an aura that was on the player, Heals.lua)")
ws.execute("__playerAuras[6788] = { expirationTime = GetTime() + 7, duration = 15 }")
run(ws, 1.1)
check(5 < ws.eval(f"{WS}.endAt - GetTime()") <= 7, "the debuff read: the wait takes the time it has left")
ws.execute("SlashCmdList.SMOOTHANIMATEDBARS('soul')")
check(any("Weakened Soul:" in m and "s left" in m for m in chat(ws)) and any("Started by:" in m for m in chat(ws)),
      "/sab soul reports what it saw and is doing")
ws.execute("__playerAuras[6788] = nil")
run(ws, 1.1)
check(ws.eval(WS + ".endAt") is None, "once seen, the debuff gone well before the end: taken off, so it stops")
ws.execute("__aurasReadable = false; __gameAbsorb():Hide()")
LISTENS_SENT = ("(function() local n = 0 for _, f in ipairs(__frames) do if f.events.UNIT_SPELLCAST_SENT then "
                "n = n + 1 end end return n end)()")
sent_on = ws.eval(LISTENS_SENT)
ws.execute("__settings.weakenedSoul:SetValue(false)")
run(ws, 0.2)
check(not ws.eval(WS + ".frame.shown") and ws.eval(WS + ".endAt") is None and ws.eval(LISTENS_SENT) == sent_on - 1,
      "off: gone, and its casts no longer listened to (the shield listens to its own)")
ws.execute("__settings.weakenedSoul:SetValue(true); SlashCmdList.SMOOTHANIMATEDBARS('soul test')")
run(ws, 2)
check(ws.eval(WS + ".endAt") is not None and ws.eval(WS + ".ash.shown"), "/sab soul test shows it with no shield")
check(ws.eval("""(function()
        local s = __ws()
        for _, r in ipairs(__regions) do
            if r.kind == 'Texture' then
                local f = r.parent
                while f do
                    if f == s.frame then
                        if r.layer ~= 'OVERLAY' or r.sub >= 0 then return false end
                        break
                    end
                    f = f.parent
                end
            end
        end
        return true
    end)()"""), "every texture under the bar's texts, which are OVERLAY 1 at the same level (as the shield's)")
ws.execute("local s = __ws(); s.test = nil; s.auraSeen = true; s.endAt = GetTime() + 1; s.auraIn = 0; "
           "__aurasReadable = true; __playerAuras[6788] = nil")
run(ws, 0.1)
check(ws.eval(WS + ".rel") is not None and ws.eval(WS + ".flash.shown"),
      "out of combat, the debuff gone just before the timer: it lets go, not a silent stop (a review caught it)")
ws.execute("__aurasReadable = false")
run(ws, 2)
ws.execute("""local secret = function() return __secret() end
    PlayerFrame.healthbar.TotalAbsorbBar.IsShown = secret
    PlayerFrame.healthbar.OverAbsorbGlow.IsShown = secret""")
run(ws, 0.2)
ws.execute("__fire('UNIT_SPELLCAST_SENT', 'player', 'Someone Else', 'Cast-20', 17); "
           "__fire('UNIT_SPELLCAST_SUCCEEDED', 'player', 'Cast-20', 17)")
run(ws, 0.2)
check(ws.eval(WS + ".exists") is None and ws.eval(WS + ".endAt") is None,
      "where the game's absorb display is secret, your shield on someone else starts nothing")
ws.execute("__fire('UNIT_SPELLCAST_SENT', 'player', UnitName('player'), 'Cast-21', 17); "
           "__fire('UNIT_SPELLCAST_SUCCEEDED', 'player', 'Cast-21', 17)")
run(ws, 0.2)
check(ws.eval(WS + ".endAt") is not None, "and your shield on yourself starts it")
check(not any("Error" in m for m in chat(ws)), "no errors (health and the shield stayed secret)")

print("== /sab tall (taller bars test)")
tall = session()
run(tall, 0.5)
tall.execute("SlashCmdList.SMOOTHANIMATEDBARS('tall 34 14')")
tall.execute("""
    function __tallHolder()
        local found
        for _, f in ipairs(__frames) do if f.player and f.target and f.bars then found = f end end
        return found
    end
    -- The frame art's slices: textures showing the art atlas's file (its slices are cut from the file by coordinates).
    function __slices(f)
        local file = C_Texture.GetAtlasInfo('UI-HUD-UnitFrame-' .. (f == __tallHolder().target and 'Target' or 'Player')
            .. '-PortraitOn').file
        local n, tc = 0, 0
        for _, r in ipairs(__regions) do
            if r.parent == f and r.kind == 'Texture' and r.file == file and r.shown then
                n = n + 1
                if r.tc then tc = tc + 1 end
            end
        end
        return n, tc
    end
""")
run(tall, 0.5)
check(tall.eval("__tallHolder().player.health.h") == 34 and tall.eval("__tallHolder().player.power.h") == 14
      and tall.eval("__tallHolder().target.health.h") == 34 and tall.eval("__tallHolder().player.h") == 118,
      "the frames' bars are as tall as asked, the frame grown by both")
n, tc = tall.eval("__slices(__tallHolder().player)")
check(n > 10 and tc == n, f"the art is slices of the game's atlas, each its file cut with texture coordinates ({tc} of {n})")
check(tall.eval("(select(2, __liquid(__tallHolder().player.health)))") > 0, "with the liquid in the taller bars")
check(tall.eval("__tallHolder().player.tall.scale") > 1 and any("grown to cover" in m for m in chat(tall)),
      "the portrait grows once the ring no longer covers the panel's end, and chat says so")
tall.execute("SlashCmdList.SMOOTHANIMATEDBARS('tall 22 10')")
check(tall.eval("__tallHolder().player.tall.scale") == 1, "and keeps its size while it does")
tall.execute("__missingAtlases['UI-HUD-UnitFrame-Player-PortraitOn'] = true; SlashCmdList.SMOOTHANIMATEDBARS('tall 34 14')")
check(not tall.eval("__tallHolder().player.tall") and tall.eval("__tallHolder().player.health.h") == 20
      and any("no atlas info" in m for m in chat(tall)), "with no atlas info, the frame is the game's size, and chat says why")
tall.execute("__missingAtlases['UI-HUD-UnitFrame-Player-PortraitOn'] = nil; SlashCmdList.SMOOTHANIMATEDBARS('tall off')")
check(not tall.eval("__tallHolder():GetParent().shown"), "/sab tall off hides it")
check(not any("rror" in m for m in chat(tall)), "no errors")

print("== /sab capture (gallery art)")
cap = session()
run(cap, 0.5)
cap.execute("__combat = true; SlashCmdList.SMOOTHANIMATEDBARS('capture')")
check(not cap.eval("SmoothAnimatedBarsCapture") and any("out of combat" in m for m in chat(cap)), "not in combat")
cap.execute("__combat = false; SlashCmdList.SMOOTHANIMATEDBARS('capture')")
grid = "SmoothAnimatedBarsCapture"
cap.execute(f"""
    function __gridBg()
        for _, r in ipairs(__regions) do
            if r.parent == {grid} and r.layer == "BACKGROUND" then return r.color[1] end
        end
    end
    function __cells()
        local n = 0
        for _, f in ipairs(__frames) do if f.parent == {grid} then n = n + 1 end end
        return n
    end
    function __marks()
        local n = 0
        for _, r in ipairs(__regions) do
            if r.parent == {grid} and r.color and r.color[1] == 1 and r.color[2] == 0 and r.w == 6 then n = n + 1 end
        end
        return n
    end
""")
check(cap.eval(f"{grid}.shown") and cap.eval("__gridBg()") == 0 and cap.eval("__cvars.screenshotFormat") == "tga",
      "the grid shows on black, screenshots switched to TGA")
check(cap.eval("__cells()") == 12 and cap.eval("__marks()") == 2, "twelve pieces in cells, two red markers")
check(cap.eval(f"""(function()
    local scale = {grid}.scale
    return scale > 0 and 1030 * scale <= UIParent.w and 420 * scale <= UIParent.h
end)()"""), "the grid is scaled to fit the screen")
check(cap.eval(f"""(function()
    local masked = 0
    for _, f in ipairs(__frames) do
        if f.parent == {grid} then
            for _, r in ipairs(__regions) do
                if r.parent == f and r.color and r.masks and #r.masks > 0 then masked = masked + 1 end
            end
        end
    end
    return masked
end)()""") == 4, "four bar masks, each a white fill cut by its mask")
run(cap, 0.6)
check(cap.eval("__screenshots") == 1, "first screenshot, on black")
cap.execute("__fire('SCREENSHOT_SUCCEEDED')")
check(cap.eval("__gridBg()") == 1, "then the background turns white")
run(cap, 4.1)
check(cap.eval("__screenshots") == 2, "second screenshot once the game's notice has faded")
cap.execute("__fire('SCREENSHOT_SUCCEEDED')")
check(not cap.eval(f"{grid}.shown") and cap.eval("__cvars.screenshotFormat") == "jpg"
      and any("capture_art.py" in m for m in chat(cap)), "then it hides, puts the screenshot format back and says what next")
cap.execute("__fire('SCREENSHOT_SUCCEEDED')")
check(cap.eval("__screenshots") == 2, "a later screenshot of the player's own is left alone")

print("== /sab capture plates (nameplate art)")
cp = session()
cp.execute("SlashCmdList.SMOOTHANIMATEDBARS('capture plates')")
grid = "SmoothAnimatedBarsCapturePlates"
check(cp.eval(f"{grid}.shown") and cp.eval("__cvars.screenshotFormat") == "tga"
      and any("No nameplate on your target to measure" in m for m in chat(cp)),
      "with no target nameplate: says so, and captures the art anyway, as TGA")
pieces = cp.eval(f"""(function()
    local out = {{}}
    for _, r in ipairs(__regions) do
        if r.parent == {grid} and r.kind == "Texture" and (r.atlas or (r.file and r.file ~= "SOLID")) then
            out[#out + 1] = (r.atlas or r.file) .. " " .. r.tc[3] .. " " .. r.w .. "x" .. r.h
        end
    end
    table.sort(out)
    return table.concat(out, "; ")
end)()""")
check(pieces == r"Interface\TargetingFrame\UI-TargetingFrame-BarFill 0 128x10; Interface\Tooltips\Nameplate-Border 0.5 128x16; "
      r"UI-HUD-CoolDownManager-Bar 0 128x10; UI-HUD-CoolDownManager-Bar-BG 0 136x19; "
      r"UI-HUD-CoolDownManager-Selected-yellow 0 139x19; ui-hud-nameplates-deselected-overlay 0 128x10; "
      r"ui-hud-nameplates-levelindicator 0 28x25; ui-hud-nameplates-levelindicator-rectangle-selected 0 34x32; "
      r"ui-hud-nameplates-levelindicator-skull 0 18x18",
      f"draws the Classic plate's border (the texture's bottom half) and bar fill, and the other styles' pieces: {pieces}")
run(cp, 0.6)
check(cp.eval("__screenshots") == 1, "first screenshot, on black")
cp.execute("__fire('SCREENSHOT_SUCCEEDED')")
run(cp, 4.1)
check(cp.eval("__screenshots") == 2, "then on white")
cp.execute("__fire('SCREENSHOT_SUCCEEDED')")
check(not cp.eval(f"{grid}.shown") and cp.eval("__cvars.screenshotFormat") == "jpg"
      and any("capture_art.py --plates" in m for m in chat(cp)), "then it hides, puts the format back and says what next")
cp.execute("SlashCmdList.SMOOTHANIMATEDBARS('capture')")
check(cp.eval("SmoothAnimatedBarsCapture.shown") and not cp.eval(f"{grid}.shown"),
      "the frames' capture still works after it, on its own grid")
check(not any("Error in" in m for m in chat(cp)), "no errors")

print("== /sab capture party (party frame art)")
cq = session()
cq.execute("SlashCmdList.SMOOTHANIMATEDBARS('capture party')")
grid = "SmoothAnimatedBarsCaptureParty"
check(cq.eval(f"{grid}.shown") and cq.eval("__cvars.screenshotFormat") == "tga", "a grid of its own, captured as TGA")
cells = cq.eval(f"""(function()
    local out = {{}}
    for _, cell in ipairs(__frames) do
        if cell.parent == {grid} then
            local parts = {{}}
            for _, r in ipairs(__regions) do
                if r.parent == cell and r.kind == "Texture" and r.shown then
                    parts[#parts + 1] = (r.atlas or r.file or "?") .. (r.masks and #r.masks > 0 and ("/" .. r.masks[1].atlas) or "")
                end
            end
            local p = cell.points.TOPLEFT
            out[#out + 1] = p.x .. "," .. p.y .. " " .. cell.w .. "x" .. cell.h .. " " .. table.concat(parts, " ")
        end
    end
    return table.concat(out, "; ")
end)()""")
check(cells == "20,-40 120x53 UI-HUD-UnitFrame-Party-PortraitOn; "
      "160,-40 120x53 SOLID/UI-HUD-UnitFrame-Party-PortraitOn-Bar-Health-Mask; "
      "300,-40 120x53 SOLID/UI-HUD-UnitFrame-Party-PortraitOn-Bar-Mana-Mask; "
      "440,-40 120x53 classicon-warrior/CircleMask; 20,-110 120x53 classicon-priest/CircleMask; "
      "160,-110 120x53 classicon-mage/CircleMask; 300,-110 120x53 classicon-rogue/CircleMask",
      f"cells a member frame's size, four to a row: its art, its two bar masks (a white fill cut by each) and four class "
      f"portraits in their circle, as capture_art.py --party cuts them: {cells}")
run(cq, 0.6)
cq.execute("__fire('SCREENSHOT_SUCCEEDED')")
run(cq, 4.1)
cq.execute("__fire('SCREENSHOT_SUCCEEDED')")
check(cq.eval("__screenshots") == 2 and not cq.eval(f"{grid}.shown") and cq.eval("__cvars.screenshotFormat") == "jpg"
      and any("capture_art.py --party" in m for m in chat(cq)),
      "two screenshots, on black and white, then it hides, puts the format back and says what next")
check(not any("Error in" in m for m in chat(cq)), "no errors")

print("== /sab capture raid (raid frame art)")
cr = session(setup="COMPACT_UNIT_FRAME_FRIENDLY_HEALTH_COLOR_BG = { GetRGB = function() return 0.1, 0.1, 0.1 end }")
cr.execute("SlashCmdList.SMOOTHANIMATEDBARS('capture raid')")
grid = "SmoothAnimatedBarsCaptureRaid"
pieces = cr.eval(f"""(function()
    local out = {{}}
    for _, r in ipairs(__regions) do
        if r.parent == {grid} and r.kind == "Texture" and r.atlas then
            local p = r.points.TOPLEFT
            out[#out + 1] = r.atlas .. " " .. p.x .. "," .. p.y .. " " .. r.w .. "x" .. r.h
                .. (r.vc and r.vc[1] ~= 1 and (" " .. r.vc[1]) or "")
        end
    end
    return table.concat(out, "; ")
end)()""")
check(pieces == "raidframe-hp-bg-white 20,-40 98x44 0.1; RaidFrame-TargetFrame 130,-40 98x44; "
      "_RaidFrame-Resource-Background 240,-40 96x8; options_frame_child 350,-40 102x225",
      f"a grid of its own: the frame's background tinted as the game tints it, the target's highlight, the power bar's "
      f"background and a group's border, at a 98 x 44 frame's sizes: {pieces}")
run(cr, 0.6)
cr.execute("__fire('SCREENSHOT_SUCCEEDED')")
run(cr, 4.1)
cr.execute("__fire('SCREENSHOT_SUCCEEDED')")
check(cr.eval("__screenshots") == 2 and not cr.eval(f"{grid}.shown") and cr.eval("__cvars.screenshotFormat") == "jpg"
      and any("capture_art.py --raid" in m for m in chat(cr)),
      "two screenshots, on black and white, then it hides, puts the format back and says what next")
check(not any("Error in" in m for m in chat(cr)), "no errors")

print("== personal resource display")
# Forever's Personal Resource Display: the player's bars in a frame of their own, drawn with the plates' art and no
# mask, so they take the plates' look; shown only with the game's option on.
PRD = "PersonalResourceDisplayFrame"
PH, PP, PA = PRD + ".HealthBarsContainer.healthBar", PRD + ".PowerBar", PRD + ".AlternatePowerBar"
check(lua.eval(f"__ours({PA}) == nil") and lua.eval(f"__ours({PH}) ~= nil"),
      "only a druid's display gets a liquid for the mana under a form (only theirs is ever shown on Forever)")
pr = session(setup="__player.class = 'DRUID'")  # in Bear Form: rage, with the form's mana under it
pr.execute(f"for _, b in ipairs({{ {PH}, {PP}, {PA} }}) do b:SetMinMaxValues(0, __secret()); b:SetValue(__secret()) end")
run(pr, 0.3)
check(not any("Error in" in m for m in chat(pr)) and not any("Could not find" in m for m in chat(pr)),
      "with the game's option off (the frame hidden), no error and nothing reported missing")
pr.execute(f"{PH}.level = 5; {PP}.level = 5; {PA}.level = 5; {PRD}:Show()")
run(pr, 0.3)
for label, bar in (("health", PH), ("power", PP)):
    n, shown, alpha, masked, free = pr.eval(f"__liquid({bar})")
    check(shown > 0 and alpha == 0 and masked > 0 and free == 64 and pr.eval(f"""(function()
        local mask = __ns.Bars.Liquid({bar}) and select(3, __ours({bar}))
        for _, r in ipairs(__regions) do
            if r.parent == mask and r.masks and r.masks[1] then return r.masks[1].file:sub(-9) == "PlateMask" end
        end
    end)()"""), f"the option on: liquid in the display's {label} bar, the game's fill hidden, cut to the plates' fill "
          f"shape (no mask of the game's), motes free ({shown}/{n}, {masked} masked, {free} free)")
check(pr.eval(f"(select(2, __ours({PH}))).useParentLevel") is False and pr.eval(f"(select(2, __ours({PH}))).level") == 7
      and pr.eval(f"""(function()
    local bar = {PH}
    local _, clip = __ours(bar)
    for _, f in ipairs(__frames) do
        if f.parent == bar and f ~= clip and f.level == clip.level + 1 then
            for _, r in ipairs(__regions) do
                if r.parent == f and r.file and r.file:sub(-10) == "PlateShade" then return true end
            end
        end
    end
end)()"""), "above the bar, over its dark background, with the plates' shading over it, as on a plate")
check(pr.eval(f"""(function()
    local _, clip = __ours({PH})
    local tl, br = clip.points.TOPLEFT, clip.points.BOTTOMRIGHT
    return tl.rel == {PH} and tl.x == 0 and tl.y > 0 and br.x > 0 and br.y < 0
end)()"""), "its clip frame has room around the bar, so motes fly off it as on the unit frames")
r, g, b = pr.eval(f"__tint({PH})")
check(g > 0.8 and r < 0.4 and b < 0.4, f"Same as Yours, with your Game Colour: its own green at full strength, lively "
      f"as the player frame's, not the plates' deep shade "
      f"({r:.2f}, {g:.2f}, {b:.2f})")
r, g, b = pr.eval(f"__tint({PP})")
check(b > 0.8 and r < 0.4, f"and its power its own blue ({r:.2f}, {g:.2f}, {b:.2f})")
pr.execute(f"{PH}:SetStatusBarColor(0.96, 0.55, 0.73)")
run(pr, 0.7)
r, g, b = pr.eval(f"__tint({PH})")
check(r > 0.35 and b > 0.2 and g < r, f"the game's class colour setting turns it: a paladin's pink ({r:.2f}, {g:.2f}, {b:.2f})")
pr.execute("__settings.healthColor:SetValue('fire')")
run(pr, 0.2)
check(pr.eval(f"__ns.Bars.Liquid({PH}).theme.fillA == __ns.Bars.Liquid(PlayerFrame.healthbar).theme.fillA"),
      "a theme for your own health shows on the display's too (Same as Yours)")
pr.execute("__settings.prdHealthColor:SetValue('frost')")
run(pr, 0.2)
check(pr.eval(f"__ns.Bars.Liquid({PH}).theme.fillA ~= __ns.Bars.Liquid(PlayerFrame.healthbar).theme.fillA"),
      "and one of its own")
pr.execute(f"{PH}.TextString:SetText(__secret()); {PH}.TextString:Show()")
run(pr, 0.2)
check(pr.eval(f"""(function()
    local theirs = {PH}.TextString
    for _, r in ipairs(__regions) do
        if r.kind == "FontString" and r ~= theirs and r.parent and r.parent.parent == {PH} and r.over == theirs then
            local p = r.points.CENTER
            return r.shown and issecretvalue(r.text) and r:GetFontObject() == TextStatusBarText and r.textHeight == nil
                and p and p.rel == theirs and r.parent.level == {PH}:GetFrameLevel() + 4
        end
    end
    return false
end)()"""), "its health text (shown on mouseover or by Edit Mode) is copied over the liquid, secret, in the game's font "
      "and at its size (not the plates' text height)")
check(pr.eval("__ns.Bars.FuryLiquid(" + PP + ") ~= nil"), "rage on the display grows furious too")
# Whether the game shows its text can come back secret (IsShown, SecretReturnsForAspect Shown): never truth-tested.
pr.execute(f"{PH}.TextString.IsShown = function() return __secret(true) end")
run(pr, 0.3)
check(pr.eval(f"""(function()
    for _, r in ipairs(__regions) do
        if r.kind == "FontString" and r.over == {PH}.TextString then return r.shown and issecretvalue(r.alpha) end
    end
end)()""") and not any("Error in" in m for m in chat(pr)),
      "a secret answer whether its text shows: the copy is faded by it, without an error")
pr.execute(f"{PH}.TextString.IsShown = nil")
run(pr, 2)
pr.execute(f"{PA}:Show()")
run(pr, 0.3)
check(pr.eval(f"(select(2, __liquid({PA})))") > 0 and pr.eval(f"{PA}.fill.alpha") == 0
      and pr.eval("__ns.Bars.FuryLiquid(" + PA + ")") is None,
      "a druid's mana under the power bar in a form gets the liquid, never the rage's fury")
run(pr, 2)
pr.execute("__fire('UNIT_POWER_UPDATE', 'player', 'RAGE')")
run(pr, 0.05)
rage_motes = pr.eval(f"__motes({PA})")
run(pr, 2)
pr.execute("__fire('UNIT_POWER_UPDATE', 'player', 'MANA')")
run(pr, 0.05)
mana_motes = pr.eval(f"__motes({PA})")
check(rage_motes == 0 and mana_motes > 0, f"and only mana stirs it ({rage_motes} motes on rage, {mana_motes} on mana)")
pr.execute("SlashCmdList.SMOOTHANIMATEDBARS('debug')")
check(any(m.startswith("|cff40d060Smooth Animated Bars|r personal resource display health (") for m in chat(pr))
      and any("personal resource display mana (" in m for m in chat(pr)), "/sab debug lists the display's bars")
pr.execute("__settings.prdHealth:SetValue(false)")
run(pr, 0.2)
check(pr.eval(f"(select(2, __liquid({PH})))") == 0 and pr.eval(f"{PH}.fill.alpha") == 1
      and pr.eval(f"(select(2, __liquid({PP})))") > 0,
      "turned off: the display's health is the game's again, its power keeps the liquid")
check(pr.eval(f"""(function()
    for _, r in ipairs(__regions) do
        if r.kind == "FontString" and r.over == {PH}.TextString then return not r:IsVisible() end
    end
end)()"""), "and the copy of its text goes with it, the game's own showing")
pr.execute("SlashCmdList.SMOOTHANIMATEDBARS('off')")
run(pr, 0.2)
check(pr.eval(f"{PP}.fill.alpha") == 1 and pr.eval("__ns.Core.db.prdPower") is False, "/sab off includes it")
check(not any("Error in" in m for m in chat(pr)), "no errors")

# Heals, food and drink, and the wait before mana regenerates, on the display as on the player frame.
ph = session("{ setupDone = true }", f"""__player.class = 'DRUID'; __player.power = 0
    for _, b in ipairs({{ {PH}, {PP}, {PA} }}) do b.level = 5 end
    {PRD}:Show()""")
ph.execute(f"""
    for _, b in ipairs({{ {PH}, {PP}, {PA} }}) do b:SetMinMaxValues(0, __secret()); b:SetValue(__secret()) end
    __spells[746] = {{ 'First Aid', 'Heals 66 damage over 6 sec.' }}
    __spells[433] = {{ 'Food', 'Restores 61 health over 18 sec. Must remain seated while eating.' }}
    __spells[430] = {{ 'Drink', 'Restores 151 mana over 18 sec. Must remain seated while drinking.' }}
    __spells[133] = {{ 'Fireball', 'Hurls a fiery ball.' }}
    __spellCosts[133] = {{ {{ type = 0, name = 'MANA', cost = 42 }} }}
    function __mk(bar) return select(3, __ns.HealMarker.State())[bar] end
    function __use(id, guid)
        __fire('UNIT_SPELLCAST_SENT', 'player', '', guid, id)
        __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', guid, id)
    end
""")
run(ph, 0.3)
check(ph.eval(f"__mk({PH}) ~= nil and __mk({PP}) ~= nil and __mk({PA}) ~= nil")
      and not ph.eval(f"__mk({PH}).clip.shown"),
      "the heal marker on the display's health, power and form mana, nothing shown without heals")
ph.execute(f"{PH}.myHealPrediction:SetAlpha(1)")
ph.execute("__fire('UNIT_SPELLCAST_SENT', 'player', 'Testchar', 'Cast-1', 746)"
           "; __fire('UNIT_SPELLCAST_CHANNEL_START', 'player', 'Cast-1', 746)"
           "; __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', 'Cast-1', 746)")
run(ph, 0.5)
check(ph.eval(f"__mk({PH}).clip.shown") and ph.eval(f"__mk({PH}).liquids[1].themeKey") == "bandage"
      and ph.eval("__ns.HealMarker.State().clip.shown"),
      "a bandage on yourself shows on the display's health as on the player frame's")
check(ph.eval(f"""(function()
    local m = __mk({PH})
    local _, clip = __ours({PH})
    local masked = 0
    for _, t in ipairs(m.liquids[1].liquid.textures) do
        if t.masks and t.masks[1] == __ns.Bars.PlateMask({PH}) then masked = masked + 1 end
    end
    return m.clip.useParentLevel == false and m.clip.level == 6 and clip.level == 7 and masked > 0
        and not m.liquids[1].seam.mover.shown
end)()"""), "one level above the bar and under the display's health liquid, in its plate shape; the levels order "
      "them, so no seam")
check(ph.eval(f"{PH}.myHealPrediction.alpha") == 0, "the display's own prediction of your heals is hidden under it")
ph.execute("__settings.prdHealth:SetValue(false)")
run(ph, 0.3)
check(not ph.eval(f"__mk({PH}).clip.shown") and ph.eval(f"{PH}.myHealPrediction.alpha") == 1
      and ph.eval("__ns.HealMarker.State().clip.shown"),
      "the display's health off: its marker goes and the game's prediction is back; the player frame's stays")
ph.execute("__settings.prdHealth:SetValue(true)")
run(ph, 0.5)
check(ph.eval(f"__mk({PH}).clip.shown") and ph.eval(f"{PH}.myHealPrediction.alpha") == 0,
      "and comes back with it, the game's prediction hidden again")
run(ph, 6)
ph.execute("__use(433, 'Cast-2'); __use(430, 'Cast-3')")
run(ph, 1)
check(ph.eval(f"__mk({PH}).liquids[1].themeKey") == "honey" and ph.eval(f"__mk({PP}).clip.shown")
      and ph.eval(f"__mk({PP}).liquids[1].themeKey") == "nagrand" and not ph.eval(f"__mk({PA}).clip.shown"),
      "eating and drinking: Honey on the display's health, Nagrand on its mana")
check(ph.eval(INFLOW + f"({PP}, __mk({PP}).liquids[1].liquid)") > 0
      and ph.eval(INFLOW + f"({PH}, __mk({PH}).liquids[1].liquid)") > 0,
      "pouring into the display's liquids too")
ph.execute(f"__player.power = 3; __fire('UNIT_DISPLAYPOWER', 'player'); {PA}:Show()")
run(ph, 0.5)
check(not ph.eval(f"__mk({PP}).clip.shown") and ph.eval(f"__mk({PA}).clip.shown")
      and ph.eval(f"__mk({PA}).liquids[1].themeKey") == "nagrand",
      "in Cat Form the drink moves to the mana under the energy bar")
ph.execute("__fire('PLAYER_STARTED_MOVING')")
run(ph, 2)
ph.execute("__use(133, 'Cast-4')")
run(ph, 4.5)
energy_main, energy_alt = ph.eval(f"__ns.Bars.Liquid({PP}).energy"), ph.eval(f"__ns.Bars.Liquid({PA}).energy")
check(energy_alt > 0.8 and energy_main < 0.5,
      f"a spell that costs mana: the mana under the form builds up to regenerating, the energy bar does not "
      f"({energy_alt:.2f}, {energy_main:.2f})")
run(ph, 0.6)
check(ph.eval(f"__motes({PA})") >= 30, "and lets go in stars")
ph.execute(f"__player.power = 0; __fire('UNIT_DISPLAYPOWER', 'player'); {PA}:Hide()")
run(ph, 3)
ph.execute("__use(133, 'Cast-5')")
run(ph, 4.5)
check(ph.eval(f"__ns.Bars.Liquid({PP}).energy") > 0.8 and ph.eval("__ns.Bars.Liquid(PlayerFrame.manabar).energy") > 0.8,
      "out of the form, the display's power bar builds up with the player frame's")
# What happens while a bar is hidden is not saved up for when it shows: the mana under the form is hidden in caster
# form, the display out of combat with its in-combat setting.
run(ph, 5)
ph.execute("__use(133, 'Cast-6')")
run(ph, 5.5)
ph.execute(f"__player.power = 3; __fire('UNIT_DISPLAYPOWER', 'player'); {PA}:Show()")
run(ph, 0.1)
check(ph.eval(f"__motes({PA})") == 0 and ph.eval(f"__ns.Bars.Liquid({PA}).energy") < 0.5,
      f"mana regenerating while the mana under the form was hidden (caster form): no stars saved up for the next shift "
      f"({ph.eval(f'__motes({PA})')} motes)")
ph.execute(f"__player.power = 0; __fire('UNIT_DISPLAYPOWER', 'player'); {PA}:Hide(); {PRD}:Hide()")
run(ph, 2)
ph.execute("__fire('UNIT_SPELLCAST_SENT', 'player', 'Testchar', 'Cast-7', 746)"
           "; __fire('UNIT_SPELLCAST_CHANNEL_START', 'player', 'Cast-7', 746)"
           "; __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', 'Cast-7', 746)")
run(ph, 1)
check(not ph.eval(f"__mk({PH}).landed"), "a bandage started while the display is hidden leaves no splash waiting for it")
ph.execute(f"{PRD}:Show()")
run(ph, 0.5)
check(ph.eval(f"__mk({PH}).clip.shown") and ph.eval(f"__mk({PH}).liquids[1].themeKey") == "bandage",
      "and shows when the display does")
# Shown again, a bar settles (nothing left in flight from before) and must draw at once: settled, it counts as quiet and
# would wait for its next idle update, the game's fill hidden meanwhile, an empty bar for a few frames at 144 fps.
ph.execute(f"{PRD}:Hide()")
run(ph, 1)
ph.execute(f"{PRD}:Show(); __step(1 / 144)")
check(ph.eval(f"(select(2, __liquid({PH})))") > 0 and ph.eval(f"{PH}.fill.alpha") == 0,
      "a bar shown again draws its liquid on the first frame, not an empty bar until its next idle update")
ph.execute(f"{PRD}:Hide()")
run(ph, 3)
ph.execute("for _ = 1, 20 do __fire('UNIT_HEALTH', 'player') end")
check(ph.eval(f"__ns.Bars.Liquid({PH}).energy") < 0.05,
      "the display hidden (in-combat only, out of combat): the player's changes do not stir it")
ph.execute(f"{PRD}:Show()")
check(not any("Error in" in m for m in chat(ph)), "no errors")

print("== faded out")
# Frames Forever hides the player frame with SetAlpha(0), and "immersion" addons fade idle frames out the same way:
# IsVisible still says yes, but a liquid there would run for nothing.
fo = session()
run(fo, 1)
fo.execute("""
    __updates = 0
    local liq = __ns.Bars.Liquid(PlayerFrame.healthbar)
    local update = liq.Update
    liq.Update = function(self, ...) __updates = __updates + 1; return update(self, ...) end
""")
run(fo, 1)
check(fo.eval("__updates") > 0, f"a shown bar's liquid updates ({fo.eval('__updates')} updates)")
fo.execute("PlayerFrame.PlayerFrameContent:SetAlpha(0); __updates = 0")
run(fo, 2)
fo.execute("for _ = 1, 20 do __fire('UNIT_HEALTH', 'player') end")
check(fo.eval("__updates") == 0 and fo.eval("__ns.Bars.Liquid(PlayerFrame.healthbar).energy") < 0.05,
      f"the player frame faded out (alpha 0): its liquid is neither updated nor stirred ({fo.eval('__updates')} updates)")
fo.execute("PlayerFrame.PlayerFrameContent:SetAlpha(0.3); __step(1 / 144)")
check(fo.eval("__updates") > 0 and fo.eval("(select(2, __liquid(PlayerFrame.healthbar)))") > 0,
      "faded half in again, it is drawn on the first frame")
fo.execute("PlayerFrame.PlayerFrameContent:SetAlpha(__secret(0)); __updates = 0")
run(fo, 0.5)
check(fo.eval("__updates") > 0, "an alpha the client keeps secret is taken as visible")
fo.execute("""
    PlayerFrame.PlayerFrameContent:SetAlpha(0)
    PlayerFrame.PlayerFrameContent.PlayerFrameContentMain.HealthBarsContainer:SetIgnoreParentAlpha(true)
    __updates = 0
""")
run(fo, 0.5)
check(fo.eval("__updates") > 0, "a bar in a frame that ignores its parent's alpha still shows, and still updates")
fo.execute("PlayerFrame.PlayerFrameContent.PlayerFrameContentMain.HealthBarsContainer:SetIgnoreParentAlpha(false)")
run(fo, 0.1)
fo.execute("SlashCmdList.SMOOTHANIMATEDBARS('debug')")
check(any("visible no (faded out)" in m for m in chat(fo)), "/sab debug tells a faded-out bar from a hidden one")
fo.execute("PlayerFrame.PlayerFrameContent:SetAlpha(1)")
check(not any("Error in" in m for m in chat(fo)), "no errors")

# The markers pause while faded out, not hide: hidden, they forgot what they had shown and played it again on every
# fade-in (a meal's release, the DoTs growing in from nothing).
fm = session("{ setupDone = true }", "__player.class = 'DRUID'; __player.power = 0")
fm.execute(f"""
    __spells[433] = {{ 'Food', '{FED_FOOD}' }}
    function __eat(id, guid)
        __fire('UNIT_SPELLCAST_SENT', 'player', '', guid, id)
        __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', guid, id)
    end
    function __stars()
        local n = 0
        for _, m in ipairs(__ns.Bars.Liquid(PlayerFrame.healthbar).motes) do
            if m.active and m.style and m.style.texture == 'Star' then n = n + 1 end
        end
        return n
    end
    function __fade(a) PlayerFrame.PlayerFrameContent:SetAlpha(a) end
""")
fm.execute("__eat(433, 'Cast-1')")
run(fm, 13)
fm.execute("__fade(0)")
run(fm, 1)
fm.execute("__fade(1)")
run(fm, 0.3)
most = fm.eval("__stars()")
run(fm, 2)
check(most < 25 and 0 < fm.eval("__stars()") < 25,
      f"faded out and back after a meal's buff: its release is not played again ({most} stars), slow stars go on")
fm.execute("__fire('PLAYER_STARTED_MOVING')")
run(fm, 3)
fm.execute("__eat(433, 'Cast-2')")
run(fm, 5)
fm.execute("__fade(0)")
run(fm, 6.5)
fm.execute("__fade(1)")
run(fm, 0.3)
most = fm.eval("__stars()")
run(fm, 2)
check(most < 25 and 0 < fm.eval("__stars()") < 25,
      f"the buff reached while faded out: no release saved up for the fade-in ({most} stars), the slow stars after it")
check(not any("Error in" in m for m in chat(fm)), "no errors")

fd = session("{ setupDone = true, dots = true }")
fd.execute("""
    __spells[172] = { 'Corruption', 'Corrupts the target, causing 90 Shadow damage over 18 sec.' }
    __spells[348] = { 'Immolate', 'Burns the enemy for 11 Fire damage and then an additional 20 Fire damage over 15 sec.' }
    function __cast(id, guid)
        __fire('UNIT_SPELLCAST_SENT', 'player', __target and __target.name or '', guid, id)
        __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', guid, id)
    end
    function __d(i) return (__ns.Marker.State()).liquids[i] end
    __target = { guid = 'Creature-0-1-2-3-299-0001', name = 'Mottled Boar' }
    __fire('PLAYER_TARGET_CHANGED')
""")
run(fd, 0.3)
fd.execute("__cast(172, 'Cast-1')")
run(fd, 3)
before = fd.eval("__d(1).shown")
fd.execute("TargetFrame:SetAlpha(0)")
run(fd, 0.5)
fd.execute("__cast(348, 'Cast-2')")
run(fd, 0.5)
fd.execute("TargetFrame:SetAlpha(1)")
run(fd, 0.15)
after = fd.eval("__d(1).shown")
check(after > 0.8 * before and fd.eval("(__ns.Marker.State()).clip.shown"),
      f"the target frame faded out and back: its DoT liquids stay as they were, not grown in again ({before:.1f}, {after:.1f})")
check(fd.eval("__d(1).liquid.energy") < 0.3 and fd.eval("__d(2).liquid.energy") < 0.3,
      "and a DoT that landed while it was faded out does not splash late")
check(not any("Error in" in m for m in chat(fd)), "no errors")

print("== enemy nameplates")


def plate_bar(token):
    return f"__plates['{token}'].UnitFrame.HealthBarsContainer.healthBar"


np = session()
np.execute("__showPlate('nameplate1', { reaction = 2 })")
run(np, 0.3)
check(np.eval("(select(2, __liquid(" + plate_bar("nameplate1") + ")))") == 0
      and np.eval(plate_bar("nameplate1") + ".fill.alpha") == 1, "off by default: a plate keeps the game's own fill")
np.execute(plate_bar("nameplate1") + ".level = 7; __settings.plateHealth:SetValue(true)")
run(np, 0.3)
check(np.eval("(select(2, __ours(" + plate_bar("nameplate1") + "))).useParentLevel") is False
      and np.eval("(select(2, __ours(" + plate_bar("nameplate1") + "))).level") == 9,
      "a plate's liquid sits above its bar, over the plate's dark background, and a level over its DoT liquids")
check(np.eval(f"""(function()
    local bar = {plate_bar("nameplate1")}
    local _, clip = __ours(bar)
    for _, f in ipairs(__frames) do
        if f.parent == bar and f ~= clip and f.level == clip.level + 1 and f.shown then
            for _, r in ipairs(__regions) do
                if r.parent == f and r.kind == "Texture" and r.file and r.file:sub(-10) == "PlateShade"
                    and r.points.TOPLEFT.rel == bar then return true end
            end
        end
    end
    return false
end)()"""), "the fill's shading lies over the plate's liquids, a level above the health, so a DoT liquid under the health "
      "never shows through its faded edges")
n, shown, alpha, masked, free = np.eval("__liquid(" + plate_bar("nameplate1") + ")")
check(shown > 0 and alpha == 0, f"turned on: a plate already showing gets the liquid, game fill hidden ({shown}/{n})")
check(masked > 0 and free == 64 and np.eval("""(function()
    local bar = """ + plate_bar("nameplate1") + """
    local mask = __ns.Bars.PlateMask(bar)
    local a, b = mask.points.TOPLEFT, mask.points.BOTTOMRIGHT
    return mask.kind == "MaskTexture" and mask.file:sub(-15) =="Media\\\\PlateMask" and a.rel == bar and b.rel == bar
end)()"""), f"a plate's bar has no mask, so the liquid takes the addon's own in the fill's shape, laid over the bar; "
      f"motes free ({masked} masked, {free} free)")
check(np.eval("""(function()
    local bar = """ + plate_bar("nameplate1") + """
    local _, clip = __ours(bar)
    local tl, br = clip.points.TOPLEFT, clip.points.BOTTOMRIGHT
    return clip.clipsChildren and tl.rel == bar and tl.x == 0 and tl.y == 0 and br.x == 0 and br.y == 0
end)()"""), "its clip frame is the bar itself, so the waves stop at the bar's end")
r, g, b = np.eval("__tint(" + plate_bar("nameplate1") + ")")
check(r > 0.4 and g < 0.2, f"follows the target's colour, which follows the player's game colour: the plate's own red "
      f"({r:.2f}, {g:.2f}, {b:.2f})")
np.execute(plate_bar("nameplate1") + ":SetStatusBarColor(0.5, 0.5, 0.5)")
run(np, 0.7)
r, g, b = np.eval("__tint(" + plate_bar("nameplate1") + ")")
check(abs(r - g) < 0.1 and abs(g - b) < 0.1, f"a tapped mob's grey plate turns the liquid grey ({r:.2f}, {g:.2f}, {b:.2f})")


def plate_grey():
    r, g, b = np.eval("__tint(" + plate_bar("nameplate1") + ")")
    return abs(r - g) < 0.1 and abs(g - b) < 0.1, (round(r, 2), round(g, 2), round(b, 2))


# Asked for by a player: with a theme picked the liquid hid the game's grey on a mob someone else tagged.
np.execute("__settings.plateHealthColor:SetValue('arcane')")
run(np, 0.7)
grey, seen = plate_grey()
check(not grey, f"with a theme picked, an untagged mob's plate keeps the theme though the bar is grey {seen}")
np.execute("__units.nameplate1.tapDenied = true")
run(np, 0.7)
grey, seen = plate_grey()
check(grey and np.eval("__ns.Core.Get('plateTapped')") is True,
      f"on by default: once another player tags the mob, its plate takes the game's grey over the theme {seen}")
np.execute("__settings.plateTapped:SetValue(false)")
run(np, 0.1)
grey, seen = plate_grey()
check(not grey, f"Grey When Tagged by Others off: the theme stays on a tagged mob {seen}")
np.execute("__settings.plateTapped:SetValue(true); __units.nameplate1.controlled = true")
run(np, 0.7)
grey, seen = plate_grey()
check(not grey, f"a player-controlled unit is never greyed, as the game's plates go {seen}")
np.execute("""__units.nameplate1.controlled = nil
    __tapDenied = UnitIsTapDenied; UnitIsTapDenied = function() return __secret(true) end""")
run(np, 0.7)
grey, seen = plate_grey()
check(not grey, f"a secret answer is taken as not tagged, never truth-tested {seen}")
np.execute("""UnitIsTapDenied = __tapDenied
    __units.nameplate1.tapDenied = nil; __settings.plateHealthColor:SetValue('same')""")
run(np, 0.7)
grey, seen = plate_grey()
check(grey, f"and back on Game Colour the plate follows its own grey again {seen}")
run(np, 3)
np.execute("__fire('UNIT_HEALTH', 'nameplate1')")
run(np, 0.1)
check(np.eval("(select(2, __liquid(" + plate_bar("nameplate1") + ")))") > 0, "a health change on the plate keeps it going")
TEXTS = "__ns.Bars.PlateTexts(" + plate_bar("nameplate1") + ")"
check(not np.eval(TEXTS + "[1].shown") and not np.eval(TEXTS + ".name.shown"),
      "with the game's health text off, nothing is copied; the name above the bar (Normal) is left to the game")
np.execute(f"""local bar = {plate_bar("nameplate1")}
bar.Text:SetTextColor(1, 0.9, 0.2); bar.Text:SetText(__secret()); bar.Text:Show()""")
run(np, 0.2)
check(np.eval(f"""(function()
    local mine, theirs = {TEXTS}[1], {plate_bar("nameplate1")}.Text
    local frame = {TEXTS}.frame
    local r, g = mine:GetTextColor()
    local p = mine.points.CENTER
    return mine.shown and issecretvalue(mine.text) and mine:GetFontObject() == SystemFont_NamePlate
        and mine.textHeight == NamePlateSetupOptions.healthBarFontHeight
        and r == 1 and g == 0.9 and p and p.rel == theirs and mine.points.TOPLEFT == nil
        and frame.level == {plate_bar("nameplate1")}:GetFrameLevel() + 4
end)()"""), "health text the game's settings turn on is copied over the liquid, secret, in the plates' font at the "
      "plates' text height (which GetFont does not tell), colour, pinned on it rather than squeezed into its box")
np.execute(plate_bar("nameplate1") + ".Text:Hide()")
run(np, 0.2)
check(not np.eval(TEXTS + "[1].shown"), "and goes when the game hides it")
# Block and Modern: the game puts the name inside the bar and says so. The client may keep the plate's position from
# addons (the mock gives none), which hid the name for players while the copy went by where the name sat.
np.execute(f"""NamePlateSetupOptions.unitNameAnchorStyle = NamePlateConstants.NAME_ANCHOR_STYLES.InsideHealthBar
local uf = {plate_bar("nameplate1")}:GetParent():GetParent()
uf.name:SetText(__secret()); uf.name:SetWordWrap(true); uf.name:Show()""")
run(np, 0.2)
check(np.eval(f"""(function()
    local mine, theirs = {TEXTS}.name, {plate_bar("nameplate1")}:GetParent():GetParent().name
    local l, r = mine.points.LEFT, mine.points.RIGHT
    return mine.shown and issecretvalue(mine.text) and l and l.rel == theirs and r and r.rel == theirs
        and mine.points.TOPLEFT == nil and mine.fontHeight == mine:GetLineHeight()
        and mine.wordWrap == false and mine.maxLines == 1
end)()"""), "a style with the name inside the bar (Block, Modern): the name is copied over the liquid, wherever the "
      "plate sits, between the game's name's ends with its height left to the text and its font height set to its line "
      "height, as the game does its own, on one line whatever the game's name says of wrapping (a long name wrapped or "
      "came out cut short)")
# Whether the game shows its name can be a secret (IsVisible, SecretReturnsForAspect Shown): in an instance the game
# may decide it from whether the mob is the target.
np.execute(plate_bar("nameplate1") + ":GetParent():GetParent().name.IsVisible = function() return __secret(false) end")
run(np, 0.2)
check(np.eval(TEXTS + ".name.shown") and np.eval("issecretvalue(" + TEXTS + ".name.alpha)")
      and np.eval("__reveal(" + TEXTS + ".name.alpha)") == 0 and not any("Error" in m for m in chat(np)),
      "a secret answer whether the game shows its name: the copy is faded by it (here hidden), without an error")
np.execute(plate_bar("nameplate1") + ":GetParent():GetParent().name.IsVisible = nil")
run(np, 0.2)
check(np.eval(TEXTS + ".name.shown") and np.eval(TEXTS + ".name.alpha") == 1, "and a plain answer again: fully shown")
# Better Blizzard Plates (reported by a player: a second name behind the game's): it colours the name with
# SetVertexColor, scales it apart from the plate, hides it with SetAlpha(0) and may move it to a frame of its own.
np.execute(f"""local name = {plate_bar("nameplate1")}:GetParent():GetParent().name
name:SetVertexColor(0.2, 0.6, 1); name:SetIgnoreParentScale(true); name:SetScale(1.3)""")
run(np, 0.2)
check(np.eval(f"""(function()
    local mine = {TEXTS}.name
    return mine.shown and mine.vc[1] == 0.2 and mine.vc[3] == 1 and mine:GetScale() == 1.3
        and mine:IsIgnoringParentScale() and mine.alpha == 1
end)()"""), "a plate addon's name colour (vertex colour) and scale, ignoring the plate's, are copied too")
np.execute(plate_bar("nameplate1") + ":GetParent():GetParent().name:SetAlpha(0)")
run(np, 0.2)
check(np.eval(TEXTS + ".name.alpha") == 0, "a name a plate addon hides with its alpha is hidden in the copy as well")
np.execute(plate_bar("nameplate1") + ":GetParent():GetParent().name:SetAlpha(__secret(0))")
run(np, 0.2)
check(np.eval("issecretvalue(" + TEXTS + ".name.alpha)") and not any("Error" in m for m in chat(np)),
      "a secret alpha is handed on as it is, without an error")
np.execute(f"""local uf = {plate_bar("nameplate1")}:GetParent():GetParent()
uf.name:SetAlpha(1); uf.raised = CreateFrame("Frame", nil, uf)
uf.raised:SetFrameLevel({plate_bar("nameplate1")}:GetFrameLevel() + 2); uf.name:SetParent(uf.raised)""")
run(np, 0.2)
check(np.eval(TEXTS + ".name.shown"), "a name a plate addon moves two levels over the bar (Better Blizzard Plates "
      "always does), level with the liquid and under its shading, is still copied")
np.execute(plate_bar("nameplate1") + ":GetParent():GetParent().raised:SetFrameStrata('HIGH')")
run(np, 0.2)
check(not np.eval(TEXTS + ".name.shown"), "one it raises to a strata over the plate's (its Raise Strata option) is left "
      "to it, not copied under it")
np.execute(f"""local uf = {plate_bar("nameplate1")}:GetParent():GetParent()
uf.raised:SetFrameStrata({plate_bar("nameplate1")}:GetFrameStrata())
uf.raised:SetFrameLevel({TEXTS}.frame:GetFrameLevel() + 1)""")
run(np, 0.2)
check(not np.eval(TEXTS + ".name.shown"), "and one on a frame above the copies' own level")
np.execute(f"""local uf = {plate_bar("nameplate1")}:GetParent():GetParent()
uf.name:SetIgnoreParentScale(false); uf.name:SetScale(1); uf.name:SetVertexColor(1, 1, 1)
uf.name.IsVisible = function() return __secret(true) end; uf.name:SetAlpha(__secret(0)); uf.name:SetParent(uf)""")
run(np, 0.2)
check(np.eval("issecretvalue(" + TEXTS + ".name.alpha)") and np.eval("__reveal(" + TEXTS + ".name.alpha)") == 0,
      "with a secret answer whether the name shows, a name hidden by its alpha (secret too) stays hidden in the copy")
np.execute(plate_bar("nameplate1") + ":GetParent():GetParent().name.IsVisible = nil")
np.execute(f"""local uf = {plate_bar("nameplate1")}:GetParent():GetParent()
uf.name:SetParent(uf); uf.name:SetVertexColor(1, 1, 1); uf.name:SetIgnoreParentScale(false); uf.name:SetScale(1)""")
run(np, 0.2)
check(np.eval(TEXTS + ".name.shown") and np.eval(TEXTS + ".name:GetScale()") == 1
      and not np.eval(TEXTS + ".name:IsIgnoringParentScale()"), "and copied again once it is back on the plate")
np.execute(plate_bar("nameplate1") + ":GetParent():GetParent().name:Hide()")
run(np, 0.2)
check(not np.eval(TEXTS + ".name.shown"), "and goes when the game hides it (a simplified mob not targeted)")
np.execute("NamePlateSetupOptions.unitNameAnchorStyle = NamePlateConstants.NAME_ANCHOR_STYLES.AboveHealthBar")
# In a battleground the game set a plate fill's alpha from a secret, and GetAlpha answered with one: comparing it raised
# "attempt to compare a secret number value" and every plate went back to the game's bar. (Lua 5.1 cannot make the mock
# fail on == or ~= with a secret; this checks the plate carries on.)
np.execute(f"""local bar = {plate_bar("nameplate1")}
bar.fill:SetAlpha(__secret(1))
bar.IsVisible = function() return __secret(true) end""")
run(np, 0.3)
check(np.eval(plate_bar("nameplate1") + ".fill.alpha") == 0
      and np.eval("(select(2, __liquid(" + plate_bar("nameplate1") + ")))") > 0
      and not any("Error in" in m for m in chat(np)),
      "the game's fill alpha and the bar's visibility answered as secrets (a battleground): the fill is hidden again "
      "without comparing them, and the liquid carries on")
np.execute(plate_bar("nameplate1") + ".IsVisible = nil")
# In a battleground the game colours enemy players' plates by a class it keeps secret, so the bar's colour comes back
# secret: the liquid is drawn grey and a tint in the game's own (secret) colour multiplies it.
np.execute(plate_bar("nameplate1") + ":SetStatusBarColor(__secret(0.78), __secret(0.61), __secret(0.43))")
run(np, 0.7)
check(np.eval(f"""(function()
    local bar = {plate_bar("nameplate1")}
    local fb = __ns.Bars.Liquid(bar).theme.fillB
    for _, r in ipairs(__regions) do
        if r.blend == "MOD" and r.parent and r.parent.parent == bar then
            return r.shown and issecretvalue(r.vc[1]) and __reveal(r.vc[1]) == 0.78 and fb[1] == fb[2] and fb[2] == fb[3]
                and r.masks and #r.masks == 1
        end
    end
    return false
end)()"""), "a plate colour the game keeps secret (a class in a battleground): a grey liquid, multiplied by a tint in the "
      "game's own colour, cut to the plate's shape")
np.execute(plate_bar("nameplate1") + ":SetStatusBarColor(0.9, 0.1, 0.1)")
run(np, 0.7)
check(np.eval(f"""(function()
    local bar = {plate_bar("nameplate1")}
    for _, r in ipairs(__regions) do
        if r.blend == "MOD" and r.parent and r.parent.parent == bar then return not r.shown end
    end
end)()"""), "and a colour that can be read again takes the liquid's own colour, with no tint")
np.execute("__showPlate('nameplate2', { friendly = true, reaction = 5 })")
run(np, 0.2)
check(np.eval("(select(2, __liquid(" + plate_bar("nameplate2") + ")))") == 0
      and np.eval(plate_bar("nameplate2") + ".fill.alpha") == 1, "a friendly plate is left alone")
np.execute("__showPlate('nameplate3', { reaction = 2 }, { forbidden = true })")
run(np, 1.5)
check(not any("Error in" in m for m in chat(np)), "a forbidden plate (friendly, in an instance) is passed over without an error")
np.execute("__showPlate('nameplate4', { reaction = 2 }, { late = true })")
run(np, 0.1)
check(np.eval("(select(2, __liquid(" + plate_bar("nameplate4") + ")))") > 0,
      "a plate that gets its unit frame after the event still gets the liquid")
np.execute("__bar1 = " + plate_bar("nameplate1") + "; __hidePlate('nameplate1')")
bar1 = np.eval("__bar1")
run(np, 0.1)
check(bar1.fill.alpha == 1 and not np.eval("(function(b) local _, clip = __ours(b); return clip.shown end)")(bar1),
      "a plate that goes gives its bar back the game's fill before the game reuses it")
np.execute("__showPlate('nameplate5', { friendly = true, reaction = 5 })")
run(np, 0.2)
check(np.eval(plate_bar("nameplate5") + " == __bar1") and bar1.fill.alpha == 1,
      "the game hands that bar to a friendly unit: it keeps the game's fill")
np.execute("__hidePlate('nameplate5'); __showPlate('nameplate6', { reaction = 2 })")
run(np, 0.2)
check(np.eval(plate_bar("nameplate6") + " == __bar1") and np.eval("(select(2, __liquid(" + plate_bar("nameplate6") + ")))") > 0,
      "and to an enemy again: the same liquid comes back on it")
np.execute("for i = 7, 30 do __showPlate('nameplate' .. i, { reaction = 2 }) end")
run(np, 0.3)
live = np.eval("""(function()
    local n = 0
    for token, base in pairs(__plates) do
        local bar = base.UnitFrame and base.UnitFrame.HealthBarsContainer.healthBar
        if bar and select(2, __liquid(bar)) > 0 then n = n + 1 end
    end
    return n
end)()""")
check(live == 15, f"a crowd of 26 enemies: the liquid on 15 of them, the rest keep the game's fill ({live})")
# The target always has a place among the 15, taken from a mob without the player's DoTs.
np.execute("""
    function __has(token) return select(2, __liquid(__plates[token].UnitFrame.HealthBarsContainer.healthBar)) > 0 end
    function __having()
        local n = 0
        for token, base in pairs(__plates) do if base.UnitFrame and __has(token) then n = n + 1 end end
        return n
    end
    __dotsUnit, __spared = __ns.Dots.Unit, nil
    __ns.Dots.Unit = function(token) return token ~= __spared and 5 or 0 end
    __without = {}
    for i = 7, 30 do
        local token = 'nameplate' .. i
        if __has(token) then __spared = __spared or token else __without[#__without + 1] = token end
    end
    __target = __units[__without[1]]; __fire('PLAYER_TARGET_CHANGED')""")
run(np, 0.1)
check(np.eval("__has(__without[1])") and np.eval("__having()") == 15 and not np.eval("__has(__spared)"),
      "a target past the first 15: its nameplate takes the place of one without your DoTs, still 15")
np.execute("__ns.Dots.Unit = function() return 5 end; __target = __units[__without[2]]; __fire('PLAYER_TARGET_CHANGED')")
run(np, 0.1)
check(np.eval("__has(__without[2])") and np.eval("__having()") == 15, "the next target too, with your DoTs on every other")
np.execute("""__ns.Dots.Unit = __dotsUnit
    __target = { reaction = 2 }; __fire('PLAYER_TARGET_CHANGED'); __showPlate('nameplate31', __target, { late = true })""")
run(np, 0.1)
check(np.eval("__has('nameplate31')") and np.eval("__having()") == 15, "and a target whose nameplate shows only then")
np.execute("__target = nil; __fire('PLAYER_TARGET_CHANGED'); __hidePlate('nameplate31')")
run(np, 0.1)
if not np.eval("__has('nameplate6')"):  # the checks below hide a plate that has it
    np.execute("__target = __units.nameplate6; __fire('PLAYER_TARGET_CHANGED')")
    run(np, 0.1)
    np.execute("__target = nil; __fire('PLAYER_TARGET_CHANGED')")
np.execute("__hidePlate('nameplate6')")
run(np, 0.1)
live2 = np.eval("""(function()
    local n = 0
    for token, base in pairs(__plates) do
        local bar = base.UnitFrame and base.UnitFrame.HealthBarsContainer.healthBar
        if bar and select(2, __liquid(bar)) > 0 then n = n + 1 end
    end
    return n
end)()""")
check(live2 == 15, f"one of them goes: a waiting plate takes its place ({live2})")
np.execute("__units.nameplate7.friendly = true; __fire('UNIT_FACTION', 'nameplate7')")
run(np, 0.1)
check(np.eval(plate_bar("nameplate7") + ".fill.alpha") == 1, "a mob turning friendly gets the game's fill back")
np.execute("SlashCmdList.SMOOTHANIMATEDBARS('debug')")
check(any("enemy nameplates: on, 15 with the liquid" in m for m in chat(np)), "/sab debug counts the plates")
run(np, 11)
np.execute("__chat = {}; SlashCmdList.SMOOTHANIMATEDBARS('perf')")
perf = chat(np)
check(any("unit frames: 12 liquids" in m for m in perf) and any("nameplates: 15 liquids" in m for m in perf)
      and any("per nameplate" in m for m in perf) and any("addon memory" in m for m in perf),
      "/sab perf times the unit frames and the plates apart: " + " | ".join(perf))
np.execute("__combat = true; SlashCmdList.SMOOTHANIMATEDBARS('perf 26 Mobs Pulled'); __combat = false")
check(np.eval("#SmoothAnimatedBarsDB.perfLog") == 2 and np.eval("SmoothAnimatedBarsDB.perfLog[2].note") == "26 Mobs Pulled"
      and np.eval("#SmoothAnimatedBarsDB.perfLog[2].seconds") == 10 and np.eval("SmoothAnimatedBarsDB.perfLog[2].combat")
      and np.eval("SmoothAnimatedBarsDB.perfLog[2].zone") == "Elwynn Forest"
      and any("/reload writes it" in m for m in chat(np)),
      "/sab perf saves each report in the saved variables, with a note as typed, the zone and combat")
# Every part of the addon timed over the next 10 seconds (ns.Timed), printed and kept on the first report: the second
# came while the first was still timing.
np.execute("__chat = {}")
run(np, 10.5)
partsChat = chat(np)
check(any("Every part over 10 s" in m for m in partsChat) and any("   bars: " in m for m in partsChat)
      and any("   heal marker: " in m for m in partsChat)
      and np.eval("SmoothAnimatedBarsDB.perfLog[1].parts ~= nil and #SmoothAnimatedBarsDB.perfLog[1].parts > 2")
      and np.eval("SmoothAnimatedBarsDB.perfLog[2].parts") is None and not np.eval("__ns.Timing.on"),
      "/sab perf then times every part for 10 s, prints each and keeps them with the report: " + " | ".join(partsChat[:6]))
# Each bar is timed only meanwhile (two clock reads a bar every frame otherwise): the costliest come at its end, and the
# report keeps those seconds.
check(any("The unit frames' bars over the" in m for m in partsChat)
      and np.eval("SmoothAnimatedBarsDB.perfLog[1].seconds[1].detailed") is True
      and np.eval("SmoothAnimatedBarsDB.perfLog[1].seconds[1].bars ~= nil"),
      "with the costliest bars over the seconds timed, kept on the report")
check(any("Slowest frame:" in m for m in partsChat)
      and np.eval("SmoothAnimatedBarsDB.perfLog[1].slowest.ms") > 0
      and np.eval("#SmoothAnimatedBarsDB.perfLog[1].slowest.parts") > 0,
      "and the slowest frame's parts, to tell a spike in our parts from one outside them")
# The client writes the saved variables as plain Lua; perf_report.py reads that back into a text report.
saved = np.eval("""(function()
    local function ser(v, ind)
        if type(v) == "table" then
            local parts = {}
            for k, x in pairs(v) do
                local key = type(k) == "number" and ("[" .. k .. "]") or ("[" .. string.format("%q", k) .. "]")
                parts[#parts + 1] = ind .. "  " .. key .. " = " .. ser(x, ind .. "  ") .. ","
            end
            return "{\\n" .. table.concat(parts, "\\n") .. "\\n" .. ind .. "}"
        elseif type(v) == "string" then return string.format("%q", v)
        else return tostring(v) end
    end
    return "SmoothAnimatedBarsDB = " .. ser({ perfLog = SmoothAnimatedBarsDB.perfLog }, "") .. "\\n"
end)()""")
sys.path.insert(0, os.path.join(HERE, ".."))
import tempfile  # noqa: E402
import perf_report  # noqa: E402
with tempfile.TemporaryDirectory() as tmp:
    sv = os.path.join(tmp, "SmoothAnimatedBars.lua")
    with open(sv, "w", encoding="utf-8") as f:
        f.write(saved)
    text = "\n".join(perf_report.report(perf_report.load_log(sv), sv))
check("26 Mobs Pulled" in text and "Elwynn Forest *" in text and text.count("--- ") == 2
      and "every part over the next 10 s" in text and "slowest frame:" in text,
      "perf_report.py turns the saved reports into a text file: a line each, then each second and every part")
np.execute("SlashCmdList.SMOOTHANIMATEDBARS('perf clear')")
check(np.eval("SmoothAnimatedBarsDB.perfLog") is None, "/sab perf clear forgets them")
# /sab perf calib: each kind of widget call and a piece of Lua timed in the client, saved for rig.py, on a texture that
# never shows.
np.execute("__chat = {}; SlashCmdList.SMOOTHANIMATEDBARS('perf calib')")
calibChat = chat(np)
check(any("SetTexCoord:" in m for m in calibChat) and any("Lua:" in m for m in calibChat)
      and np.eval("#SmoothAnimatedBarsDB.perfCalib") == 1
      and np.eval("SmoothAnimatedBarsDB.perfCalib[1].us.SetAlpha ~= nil and SmoothAnimatedBarsDB.perfCalib[1].us.loop ~= nil")
      and np.eval("SmoothAnimatedBarsDB.perfCalib[1].luaReps") == np.eval("__ns.Core.CALIB_LUA_REPS")
      and np.eval("type(SmoothAnimatedBarsDB.perfCalib[1].luaMs)") == "number"
      and not np.eval("__ns.Core.calibFrame:IsShown()") and np.eval("__ns.Core.calibFrame.tex:GetAlpha()") <= 0.002,
      "/sab perf calib times each kind of call and the Lua, saves it, and leaves nothing showing: " + " | ".join(calibChat[:3]))
check(np.eval("SmoothAnimatedBarsDB.perfLog") is None, "and it is not a /sab perf report")
np.execute("__chat = {}; SlashCmdList.SMOOTHANIMATEDBARS('perf reset'); SlashCmdList.SMOOTHANIMATEDBARS('perf')")
check(any("Nothing measured yet" in m for m in chat(np)) and np.eval("SmoothAnimatedBarsDB.perfLog") is None,
      "/sab perf reset starts over, and nothing is saved until something is measured")
np.execute("__settings.plateHealth:SetValue(false)")
run(np, 0.2)
check(np.eval("""(function()
    for token, base in pairs(__plates) do
        local bar = base.UnitFrame and base.UnitFrame.HealthBarsContainer.healthBar
        if bar and (select(2, __liquid(bar)) > 0 or bar.fill.alpha ~= 1) then return false end
    end
    return true
end)()"""), "turned off: every plate has the game's fill again")
check(np.eval("(select(2, __liquid(PlayerFrame.healthbar)))") > 0, "and the unit frames keep theirs")
# Most on Screen (plateMaxCount): more nameplates than that, friends' and enemies' together, and all are the game's.
ng = session("{ setupDone = true, plateHealth = true, plateFriendly = true, plateDots = true }")
ng.execute("""
    __spells[172] = { 'Corruption', 'Corrupts the target, causing 90 Shadow damage over 18 sec.' }
    BOAR = { guid = 'Creature-0-1-2-3-299-0001', name = 'Mottled Boar', reaction = 2 }
    __target = BOAR
    __showPlate('nameplate1', BOAR)
    __showPlate('nameplate2', { friendly = true, reaction = 5 })
    for i = 3, 8 do __showPlate('nameplate' .. i, { reaction = 2 }) end
    __showPlate('nameplate30', { friendly = true, reaction = 5 }, { forbidden = true })
    function __pbar(token) return __plates[token].UnitFrame.HealthBarsContainer.healthBar end
    -- How many of the plates have the liquid, and how many the game's fill.
    function __count()
        local on, off = 0, 0
        for token, base in pairs(__plates) do
            if not base.forbidden then
                local bar = __pbar(token)
                local shown = select(2, __liquid(bar)) > 0
                if shown and bar.fill.alpha == 0 then on = on + 1 end
                if not shown and bar.fill.alpha == 1 then off = off + 1 end
            end
        end
        return on .. ' ' .. off
    end
    function __pm() return (select(3, __ns.Marker.State()))[__pbar('nameplate1')] end
    __fire('PLAYER_TARGET_CHANGED')""")
run(ng, 0.3)
ng.execute("""__fire('UNIT_SPELLCAST_SENT', 'player', 'Mottled Boar', 'c1', 172)
    __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', 'c1', 172)""")
run(ng, 1.2)
dotted = ng.eval("__pm() ~= nil and __pm().clip.shown")
ng.execute("__target = nil; __fire('PLAYER_TARGET_CHANGED')")  # no target: the crowd by itself first
check(ng.eval("__count()") == "8 0" and dotted, "Most on Screen at Any number to start with: all eight, and the DoTs")
ng.execute("__settings.plateMaxCount:SetValue(8)")
run(ng, 0.5)
check(ng.eval("__count()") == "8 0", "set to 8 with eight on screen: they keep it, a forbidden one not counted")
ng.execute("__combat = true; __showPlate('nameplate9', { reaction = 2 })")
check(ng.eval("__count()") == "0 9" and ng.eval("__ns.Bars.Liquid(__pbar('nameplate9'))") is None,
      "a ninth: every nameplate is the game's at once, in combat too, and the ninth never gets a liquid")
run(ng, 0.5)
check(not ng.eval("__pm().clip.shown"), "with no DoT marker")
check(ng.eval("(select(2, __liquid(PlayerFrame.healthbar)))") > 0, "the unit frames keep theirs")
ng.execute("__hidePlate('nameplate9')")
run(ng, 1.2)
held = ng.eval("__count()")
ng.execute("__showPlate('nameplate9', { reaction = 2 })")
run(ng, 1)
ng.execute("__hidePlate('nameplate9')")
run(ng, 1.2)
again = ng.eval("__count()")
run(ng, 1.5)
check(held == "0 8" and again == "0 8" and ng.eval("__count()") == "8 0" and ng.eval("__pm().clip.shown"),
      "back to eight: the liquid and the DoTs once it has stayed there two seconds, a ninth in between starting them "
      f"over, still in combat ({held}, {again}, {ng.eval('__count()')})")
ng.execute("__settings.plateMaxCount:SetValue(6)")
fewer = ng.eval("__count()")
ng.execute("__settings.plateMaxCount:SetValue(10)")
run(ng, 0.2)
check(fewer == "0 8" and ng.eval("__count()") == "8 0", "the slider moved: off and on again at once")
# The target's nameplate keeps the liquid in a crowd.
ng.execute("function __target_(u) __target = u; __fire('PLAYER_TARGET_CHANGED') end; __target_(BOAR)")
run(ng, 0.3)
ng.execute("__settings.plateMaxCount:SetValue(6)")
run(ng, 0.5)
ONLY = """(function(token)
    for t, base in pairs(__plates) do
        if not base.forbidden and (select(2, __liquid(__pbar(t))) > 0) ~= (t == token) then return false end
    end
    return __count() == (token and '1 7' or '0 8')
end)"""
check(ng.eval(ONLY + "('nameplate1')") and ng.eval("__pm().clip.shown"),
      "too many on screen: your target's nameplate alone keeps the liquid, and its DoTs")
ng.execute("__target_(__units.nameplate5)")
run(ng, 0.05)
now = ng.eval(ONLY + "('nameplate5')")
run(ng, 0.5)
check(now and ng.eval(ONLY + "('nameplate5')") and not ng.eval("__pm().clip.shown"),
      "another target: the liquid moves to its nameplate at once, in combat too")
ng.execute("__target_(__units.nameplate2)")
run(ng, 0.05)
friend = ng.eval(ONLY + "('nameplate2')")
ng.execute("__settings.plateFriendly:SetValue(false)")
off = ng.eval(ONLY + "(nil)")
ng.execute("__settings.plateFriendly:SetValue(true); __target_({ name = 'Far Away', reaction = 2 })")
check(friend and off and ng.eval(ONLY + "(nil)"),
      "a friend's too, but not with friendly nameplates off; a target with no nameplate: none")
ng.execute("__late = { reaction = 2 }; __target_(__late); __hidePlate('nameplate8'); __showPlate('nameplate8', __late, { late = true })")
run(ng, 0.4)
check(ng.eval(ONLY + "('nameplate8')"), "a target whose nameplate comes into view after: it takes the liquid")
# A target whose nameplate cannot take the liquid is not tried again at every count.
ng.execute("""__settings.plateFriendly:SetValue(false); __target_(__units.nameplate2)
    __list, __lists = C_NamePlate.GetNamePlates, 0
    C_NamePlate.GetNamePlates = function() __lists = __lists + 1; return __list() end""")
run(ng, 1)
ng.execute("C_NamePlate.GetNamePlates = __list; __settings.plateFriendly:SetValue(true)")
check(ng.eval("__lists") <= 5, f"a friend with friendly nameplates off: only the count itself ({ng.eval('__lists')} a second)")
ng.execute("""__target_(__units.nameplate3); __chat = {}
    __broken = __ns.Bars.Liquid(__pbar('nameplate3'))
    __broken.Update = function() error('broken on purpose') end""")
run(ng, 2)
said = sum("broken on purpose" in m for m in chat(ng))
check(said == 1 and ng.eval(ONLY + "(nil)"), f"one that fails: the game's bar, said once ({said})")
ng.execute("__broken.Update = nil; __chat = {}; SlashCmdList.SMOOTHANIMATEDBARS('perf')")
check(ng.eval("SmoothAnimatedBarsDB.perfLog[#SmoothAnimatedBarsDB.perfLog].platesOn") is True,
      "/sab perf says nameplates are on in a crowd")
ng.execute("__target_(nil)")
none = ng.eval(ONLY + "(nil)")
ng.execute("__target_(BOAR); __settings.plateMaxCount:SetValue(10)")
run(ng, 0.3)
check(none and ng.eval("__count()") == "8 0", "no target: none; few enough again: all of them")
ng.execute("__target_(nil)")
# Friends count with their liquid off too, and the nameplates may be the only liquids there are.
ng.execute("""__settings.plateFriendly:SetValue(false)
    for _, k in ipairs({ 'player', 'target', 'pet', 'focus', 'tot', 'party', 'prd' }) do
        __settings[k .. 'Health']:SetValue(false); __settings[k .. 'Power']:SetValue(false)
    end
    for _, k in ipairs({ 'castBar', 'targetCastBar', 'focusCastBar' }) do __settings[k]:SetValue(false) end
    for i = 10, 12 do __showPlate('nameplate' .. i, { friendly = true, reaction = 5 }) end""")
run(ng, 0.5)
alone = ng.eval("__count()")
ng.execute("__hidePlate('nameplate12')")
run(ng, 2.6)
check(alone == "0 11" and ng.eval("__count()") == "7 3", f"with every other bar off, and friends counted: {alone}, then 7 3")
ng.execute("__showPlate('nameplate12', { friendly = true, reaction = 5 }); __target_(__units.nameplate3)")
run(ng, 0.2)
check(ng.eval("__count()") == "1 10", "and a new target is still seen")
ng.execute("__target_(nil); __hidePlate('nameplate12')")
ng.execute("__settings.plateMaxCount:SetValue(5); __ns.Editor.Open('plates')")
run(ng, 1.2)
NPAGE = "__ns.Editor.State().ui.pages.plates.sliders.plateMaxCount"
check(ng.eval(NPAGE + ".value.text") == "5 nameplates" and ng.eval("__count()") == "0 10"
      and ng.eval("(select(2, __liquid(__ns.Editor.State().ui.examples.plates.plates[1])))") > 0,
      "the Nameplates page's slider says 5 nameplates, and its examples keep the liquid with ten on screen")
ng.execute(NPAGE + ".slider:SetValue(40)")
run(ng, 0.2)
check(ng.eval(NPAGE + ".value.text") == "Any number" and ng.eval("__count()") == "7 3", "slid to the end: Any number")
check(not any("Error" in m for m in chat(ng)), "no errors")
np.execute("SlashCmdList.SMOOTHANIMATEDBARS('off')")
run(np, 0.2)
check(np.eval("__ns.Core.db.plateHealth") is False, "/sab off leaves the plate setting as it was")
check(not any("Error in" in m for m in chat(np)), "no errors")

print("== DoT marker on enemy nameplates")
pd = session("{ setupDone = true, heals = false, manaBuild = false, plateHealth = true }")
pd.execute("""
    __spells[172] = { 'Corruption', 'Corrupts the target, causing 90 Shadow damage over 18 sec.' }
    __spells[348] = { 'Immolate', 'Burns the enemy for 11 Fire damage and then an additional 20 Fire damage over 15 sec.' }
    function __cast(id, guid)
        __fire('UNIT_SPELLCAST_SENT', 'player', __target and __target.name or '', guid, id)
        __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', guid, id)
    end
    BOAR = { guid = 'Creature-0-1-2-3-299-0001', name = 'Mottled Boar', reaction = 2 }
    WOLF = { guid = 'Creature-0-1-2-3-525-0002', name = 'Prowler', reaction = 2 }
    __showPlate('nameplate1', BOAR)
    __showPlate('nameplate2', WOLF)
    function __pbar(token) return __plates[token].UnitFrame.HealthBarsContainer.healthBar end
    function __pm(token)
        local _, _, markers = __ns.Marker.State()
        return markers[__pbar(token)]
    end
    function __aim(t) __target = t; __fire('PLAYER_TARGET_CHANGED') end
""")
run(pd, 0.3)
check(not pd.eval("__ns.Dots.IsEnabled()"), "off by default: no tracking for the plates either")
pd.execute("__settings.plateDots:SetValue(true)")
run(pd, 0.3)
check(pd.eval("__ns.Dots.IsEnabled()") and pd.eval("__ns.Core.db.dots") is False,
      "on: tracking runs for the plates, with the target frame's marker still off")
check(pd.eval("__pm('nameplate1')") is None, "a plate is given no marker before the mob carries your DoTs")
pd.execute("__aim(BOAR); __cast(172, 'Cast-1')")
run(pd, 1)
check(pd.eval("__pm('nameplate1') ~= nil and __pm('nameplate1').clip.shown")
      and pd.eval("__pm('nameplate1').liquids[1].themeKey") == "shadow"
      and pd.eval("__pm('nameplate1').liquids[1].value") == 90 and pd.eval("__pm('nameplate1').liquids[1].run.value") > 85,
      "Corruption on the boar: a Shadow liquid of 90 on its plate")
check(pd.eval("__pm('nameplate1').clip.parent == __pbar('nameplate1')")
      and pd.eval("__pm('nameplate1').clip.points.TOPLEFT.y") == 0
      and pd.eval("__pm('nameplate1').clip.points.BOTTOMRIGHT.x") == 0,
      "on the plate's bar, clipped to it")
check(pd.eval("""(function()
    local _, _, mover = __ours(__pbar('nameplate1'))
    local a = mover.points.TOPRIGHT
    return a.rel == __pm('nameplate1').endFill and a.relPoint == 'TOPLEFT'
end)()"""), "the plate's health liquid draws back to where its health will end")
check(pd.eval("""(function()
    local mask = __ns.Bars.PlateMask(__pbar('nameplate1'))
    for _, t in ipairs(__pm('nameplate1').liquids[1].liquid.textures) do
        if t.masks and t.masks[1] == mask then return true end
    end
end)()"""), "the plate's DoT liquids take its mask too, so they keep to the bar's cut corners")
check(pd.eval("__pm('nameplate1').hasIcon") and pd.eval("__pm('nameplate1').window.shown")
      and pd.eval("issecretvalue(__pm('nameplate1').killBar.max)") and pd.eval("__pm('nameplate1').killBar.value") == 90
      and pd.eval("__pm('nameplate1').window.clipsChildren"),
      "the kill icon on a plate: its bar runs over the mob's (secret) health to the DoTs' damage, in its window")
check(pd.eval("__pm('nameplate1').window.parent == __pbar('nameplate1')")
      and pd.eval("__pm('nameplate1').window.points.RIGHT.rel == __pbar('nameplate1')")
      and pd.eval("__pm('nameplate1').window.points.RIGHT.relPoint") == "LEFT"
      and pd.eval("__pm('nameplate1').window.points.RIGHT.x") == -7
      and pd.eval("__pm('nameplate1').window.h") == 20,
      "left of the plate's bar, clear of the target's glow, the height of the plate's background")
check(pd.eval("__pm('nameplate1').window.level") == pd.eval("__pbar('nameplate1'):GetFrameLevel()") + 5,
      "over the plate's liquids and text copies (up to +4), not +20 as on the target frame")
pd.execute("__settings.plateKillIcon:SetValue(false)")
run(pd, 0.3)
check(not pd.eval("__pm('nameplate1').window.shown") and pd.eval("__pm('nameplate1').clip.shown"),
      "Kill Icon on Nameplates off: the plate's marker without the skull")
pd.execute("__settings.dotKillIcon:SetValue(false); __settings.plateKillIcon:SetValue(true)")
run(pd, 0.3)
check(pd.eval("__pm('nameplate1').window.shown"), "the target frame's Kill Icon setting leaves the plates' alone")
pd.execute("__settings.dotKillIcon:SetValue(true)")
check(pd.eval("__pm('nameplate1').liquids[1].liquid.body.sub") == -7, "under the plate's health liquid")
check(pd.eval("__pm('nameplate1').clip.useParentLevel") is False
      and pd.eval("__pm('nameplate1').clip.level") == pd.eval("__pbar('nameplate1'):GetFrameLevel()") + 1,
      "the plate's DoT liquids a level above the bar too, and under the plate's health liquid, a level higher")
check(pd.eval("(select(2, __ours(__pbar('nameplate1')))).level") == pd.eval("__pm('nameplate1').clip.level") + 1,
      "the plate's health liquid a level over its DoT liquids, so the game cannot draw them over its front")
check(not pd.eval("(__ns.Marker.State())"), "the target frame's marker is not built while DoT Marker is off")
pd.execute("__aim(WOLF); __cast(348, 'Cast-2')")
run(pd, 1)
check(pd.eval("__pm('nameplate1').clip.shown") and pd.eval("__pm('nameplate2').clip.shown")
      and pd.eval("__pm('nameplate2').liquids[1].themeKey") == "fire"
      and pd.eval("__pm('nameplate1').liquids[1].themeKey") == "shadow",
      "Immolate on the wolf: Fire on its plate, and the boar left behind keeps its Corruption")
pd.execute("""
    __spells[6546] = { 'Rend', 'Wounds the target causing them to bleed for 28 damage over 12 sec.' }
    RAT = { guid = 'Creature-0-1-2-3-77-0005', name = 'Tunnel Rat', reaction = 2 }
    __showPlate('nameplate5', RAT)
    __aim(RAT); __cast(6546, 'Cast-3')
""")
run(pd, 1)
fill = pd.eval("__pm('nameplate5').liquids[1].liquid.theme.fillB")
health = pd.eval("__ns.Bars.Liquid(__pbar('nameplate5')).theme.fillB")
target_blood = pd.eval("__ns.Bars.Theme('blood').fillB")
check(health[1] < 0.6 and health[1] > 0.45 and health[2] < 0.1,
      f"a red plate's health takes the game's deep red, the plate's colour at the fill's 57%, no white in it "
      f"({health[1]:.2f}, "
      f"{health[2]:.2f}, {health[3]:.2f})")
def plate_theme(target_color, mobs):
    pd.execute(f"__ns.Core.db.targetHealthColor = '{target_color}'; __ns.Core.db.mobClassColor = '{mobs}'")
    pd.execute("__ns.Bars.ApplyColors()")
    run(pd, 0.1)
    return pd.eval("(function() local t = __ns.Bars.Liquid(__pbar('nameplate5')).theme "
                   "return t.fillA[1], t.fillB[1], t.fillB[2], t.pureLight == true end)()")


for target_color, mobs in (("class", "game"), ("class", "reaction")):
    fa, fb, fg, pure = plate_theme(target_color, mobs)
    check(pure and fg < 0.1 and fa > 0.8 * fb and fb < 0.6,
          f"plates following a target on Class Color with mobs on {mobs.title()} take the plate's deep colour too "
          f"(seen in game: Game Colour there fell back on the unit frames' theme, greyed) ({fa:.2f}, {fb:.2f}, {fg:.2f})")
plate_theme("same", "reaction")
check(pd.eval("__pm('nameplate5').liquids[1].themeKey") == "blood"
      and all(abs(fill[i] - target_blood[i]) < 1e-9 for i in (1, 2, 3)),
      f"a bleed on a plate is the target frame's Blood, the same colour ({fill[1]}, {fill[2]}, {fill[3]})")
pd.execute("__hidePlate('nameplate5')")
run(pd, 0.3)
pd.execute("__showPlate('nameplate3', { guid = 'Creature-0-1-2-3-99-0003', name = 'Kobold', reaction = 2 })")
run(pd, 0.3)
check(pd.eval("__pm('nameplate3') == nil or not __pm('nameplate3').clip.shown"), "a mob without your DoTs shows no marker")
pd.execute("__units.nameplate2.dead = true")
run(pd, 0.3)
check(not pd.eval("__pm('nameplate2').clip.shown"), "a dead mob's plate: marker hidden")
pd.execute("__bar1 = __pbar('nameplate1'); __hidePlate('nameplate1')")
run(pd, 0.3)
check(pd.eval("(function() local _, _, m = __ns.Marker.State(); "
              "return not m[__bar1].clip.shown and not m[__bar1].live end)()"),
      "the boar's plate goes: its marker hides")
pd.execute("__showPlate('nameplate4', { guid = 'Creature-0-1-2-3-99-0004', name = 'Kobold', reaction = 2 })")
run(pd, 0.3)
check(pd.eval("__pbar('nameplate4') == __bar1") and not pd.eval("__pm('nameplate4').clip.shown")
      and pd.eval("""(function()
    local _, _, mover = __ours(__bar1)
    return mover.points.TOPRIGHT.relPoint == 'TOPRIGHT'
end)()"""), "the game gives that bar to an undotted mob: no marker, its health liquid on its own health's edge")
pd.execute("__hidePlate('nameplate4'); __showPlate('nameplate1', BOAR)")
run(pd, 0.3)
check(pd.eval("__pm('nameplate1').clip.shown") and pd.eval("__pm('nameplate1').liquids[1].themeKey") == "shadow",
      "the boar's plate shows again: its Corruption is still there")
pd.execute("__settings.plateHealth:SetValue(false)")
run(pd, 0.3)
check(pd.eval("(function() local _, _, m = __ns.Marker.State(); "
              "for _, x in pairs(m) do if x.clip.shown then return false end end return true end)()")
      and not pd.eval("__ns.Dots.IsEnabled()"),
      "Enemy Nameplates off: the plates' markers go too, and tracking stops")
pd.execute("SlashCmdList.SMOOTHANIMATEDBARS('dots')")
check(any("DoT marker on nameplates: off" in m for m in chat(pd)), "/sab dots reports the plates' marker")
check(not any("Error in" in m for m in chat(pd)), "no errors")

print("== probe for DoTs on the player")
sp = session()
check(not sp.eval("__ns.SelfProbe.IsListening()"), "off by default: listens to nothing")
sp.execute("SlashCmdList.SMOOTHANIMATEDBARS('self on')")
sp.execute("""
    __playerDebuffs = { { name = 'Poison', spellId = 744, auraInstanceID = 7, duration = 30, expirationTime = 130,
                          dispelName = 'Poison', isHarmful = true } }
    __spells[744] = { 'Poison', 'Inflicts 10 Nature damage every 3 sec for 30 sec.' }
    __combat = true
    __fire('UNIT_AURA', 'player', __secret())
    __fire('UNIT_COMBAT', 'player', 'WOUND', '', __secret(), 8)
    __fire('UNIT_COMBAT', 'target', 'WOUND', '', 5, 1)
""")
sp.execute("SlashCmdList.SMOOTHANIMATEDBARS('self')")
lines = chat(sp)
check(any("UNIT_AURA (combat)" in m and "payload 0/1" in m for m in lines), "a secret UNIT_AURA payload counts as secret")
check(any("GetUnitAuras (combat)" in m and "whole aura 0/1" in m for m in lines), "and so does a secret debuff")
check(any("UNIT_COMBAT (combat)" in m and "amount 0/1" in m and "school 1/0" in m for m in lines),
      "a hit on the player: secret amount, readable school")
check(sp.eval("#SmoothAnimatedBarsDB.selfProbe.events") > 0, "the events are kept for /reload")
sp.execute("""
    __aurasReadable = true; __combat = false
    __fire('UNIT_AURA', 'player', { addedAuras = { __playerDebuffs[1] } })
""")
events = list(sp.eval("SmoothAnimatedBarsDB.selfProbe.events").values())
check(any("spellId=744" in e and "Nature damage every 3 sec" in e and "GetRemainingDuration=30" in e for e in events),
      "readable debuffs are logged with their spell, description and duration")
sp.execute("SlashCmdList.SMOOTHANIMATEDBARS('self clear')")
check(sp.eval("#SmoothAnimatedBarsDB.selfProbe.events") == 0, "/sab self clear starts afresh")
sp2 = session("{ setupDone = true, selfProbe = { on = true } }")
check(sp2.eval("__ns.SelfProbe.IsListening()"), "stays on across a reload")
sp2.execute("SlashCmdList.SMOOTHANIMATEDBARS('self off')")
check(not sp2.eval("__ns.SelfProbe.IsListening()") and not sp2.eval("SmoothAnimatedBarsDB.selfProbe.on"), "/sab self off stops it")
check(not any("ERROR" in e for e in events) and not any("Error in" in m for m in chat(sp)), "no errors")

print("== friendly nameplates")
fp = session("{ setupDone = true, heals = false, manaBuild = false, plateHealth = true }")
fp.execute("""
    function __pbar(token) return __plates[token].UnitFrame.HealthBarsContainer.healthBar end
    function __shown(token) return (select(2, __liquid(__pbar(token)))) > 0 end
    __showPlate('nameplate1', { reaction = 2 })
    __showPlate('nameplate2', { friendly = true, reaction = 5, color = { 0.1, 0.9, 0.1 } })
""")
run(fp, 0.3)
check(fp.eval("__shown('nameplate1')") and not fp.eval("__shown('nameplate2')")
      and fp.eval("__pbar('nameplate2').fill.alpha") == 1, "off by default: enemies only, friends keep the game's bar")
fp.execute("__settings.plateFriendly:SetValue(true)")
run(fp, 0.3)
check(fp.eval("__shown('nameplate2')") and fp.eval("__pbar('nameplate2').fill.alpha") == 0,
      "turned on: a friendly plate already showing gets the liquid")
r, g, b = fp.eval("__tint(__pbar('nameplate2'))")
check(g > 0.4 and r < 0.2, f"in the plate's own colour, green for a friendly NPC ({r:.2f}, {g:.2f}, {b:.2f})")
check(fp.eval("__ns.Bars.PlateMask(__pbar('nameplate2')) ~= nil")
      and fp.eval("(select(2, __ours(__pbar('nameplate2')))).useParentLevel") is False
      and fp.eval("__ns.Bars.Liquid(__pbar('nameplate2')).theme.fillB[2]") < 0.8,
      "a friendly plate as an enemy one: the plate mask, a level above the bar, the game's shade of its colour")
fp.execute("__showPlate('nameplate3', { isOtherPlayer = true, friendly = true, reaction = 5, class = 'MAGE', color = { 0.1, 0.9, 0.1 } })")
run(fp, 0.3)
check(fp.eval("__shown('nameplate3')"), "another player's plate gets it too")
fp.execute("__settings.plateHealthColor:SetValue('fire')")
run(fp, 0.7)
r, g, b = fp.eval("__tint(__pbar('nameplate2'))")
r1, g1, b1 = fp.eval("__tint(__pbar('nameplate1'))")
check(g > 0.4 and r < 0.2 and r1 > 0.6, f"friends keep their own colour while the enemies take Fire ({r:.2f}, {g:.2f}, {b:.2f})")
fp.execute("__settings.plateFriendlyColor:SetValue('same')")
run(fp, 0.7)
# Their themes, not a moment of their tint: Fire flickers at random, so two plates' fronts drift apart.
r, g, b = fp.eval("unpack(__ns.Bars.Liquid(__pbar('nameplate2')).theme.fillB)")
r1, g1, b1 = fp.eval("unpack(__ns.Bars.Liquid(__pbar('nameplate1')).theme.fillB)")
check((r, g, b) == (r1, g1, b1) and r > 0.9 and g < 0.6,
      f"Same as Enemy Nameplates: Fire too ({r:.2f}, {g:.2f}, {b:.2f})")
check(not mob_shown(fp, "target") and not mob_shown(fp, "plates"),
      "no nameplate or target on Class Color: the editor's Class Color on Mobs hidden")
fp.execute("__settings.plateFriendlyColor:SetValue('class')")
run(fp, 0.7)
check(mob_shown(fp, "plates") and not mob_shown(fp, "target"),
      "friendly nameplates on Class Color: Class Color on Mobs shows under Nameplates, not under Target")
fp.execute("__ns.Editor.Close()")
r, g, b = fp.eval("__tint(__pbar('nameplate3'))")
check(b > 0.6 and r < 0.5, f"Class Color: another player in their class colour, a mage blue ({r:.2f}, {g:.2f}, {b:.2f})")
r, g, b = fp.eval("__tint(__pbar('nameplate2'))")
check(g > 0.5 and r < 0.4, f"and a friendly NPC by its reaction, green ({r:.2f}, {g:.2f}, {b:.2f})")
fp.execute("__settings.plateFriendlyColor:SetValue('game'); __settings.plateHealthColor:SetValue('class')")
run(fp, 0.3)
check(mob_shown(fp, "plates"), "enemy nameplates on Class Color show it under Nameplates too")
fp.execute("__ns.Editor.Close()")
fp.execute("__settings.plateHealthColor:SetValue('same')")
run(fp, 0.7)
fp.execute("__showPlate('nameplate4', { friendly = true, reaction = 5 }, { forbidden = true })")
run(fp, 1.5)
check(not any("Error in" in m for m in chat(fp)), "a forbidden friendly plate (in an instance) is passed over without an error")
fp.execute("__settings.plateDots:SetValue(true); __settings.plateHealth:SetValue(false)")
run(fp, 0.3)
check(not fp.eval("__shown('nameplate1')") and fp.eval("__pbar('nameplate1').fill.alpha") == 1
      and fp.eval("__shown('nameplate2')") and fp.eval("__shown('nameplate3')"),
      "enemies off, friends on: each side on its own")
check(fp.eval("next(__ns.Bars.Plates()) == nil"), "the DoT marker is offered enemy plates only")
fp.execute("__settings.plateHealth:SetValue(true)")
fp.execute("for i = 10, 30 do __showPlate('nameplate' .. i, { friendly = true, isOtherPlayer = true, reaction = 5 }) end")
fp.execute("for i = 40, 44 do __showPlate('nameplate' .. i, { reaction = 2 }) end")
run(fp, 0.3)
counts = fp.eval("""(function()
    local friends, enemies = 0, 0
    for token, base in pairs(__plates) do
        local bar = base.UnitFrame and base.UnitFrame.HealthBarsContainer.healthBar
        if bar and select(2, __liquid(bar)) > 0 then
            if __units[token].friendly then friends = friends + 1 else enemies = enemies + 1 end
        end
    end
    return friends .. "/" .. enemies
end)()""")
check(counts == "10/6", f"a city's crowd of friends: 10 of them get it, and the enemies keep their own slots ({counts})")
fp.execute("SlashCmdList.SMOOTHANIMATEDBARS('debug')")
check(any("friendly: on, 10 (at most 10)" in m for m in chat(fp)), "/sab debug counts each side")
fp.execute("__settings.plateFriendly:SetValue(false)")
run(fp, 0.3)
check(not fp.eval("__shown('nameplate2')") and fp.eval("__pbar('nameplate2').fill.alpha") == 1
      and fp.eval("__shown('nameplate40')"), "friends off again: their bars go back to the game's, the enemies keep theirs")
check(not any("Error in" in m for m in chat(fp)), "no errors")

print("== what's new (the in-game changelog)")
sys.path.insert(0, os.path.join(HERE, ".."))
import whatsnew_data  # noqa: E402

SAMPLE = """# Changelog

Notes for players.

## 1.2.0

### New
- **A feature**: the window shows
  this under its title.
- A `/sab` thing on **two**
  lines.

### Fixed
- One fix.

## 1.1.0

### New
- Older.

## Unreleased draft
- not a version
"""
parsed = whatsnew_data.parse(SAMPLE)
check([v["version"] for v in parsed] == ["1.2.0", "1.1.0"]
      and parsed[0]["sections"] == [("New", [("A feature", "The window shows this under its title."),
                                            "A /sab thing on two lines."]), ("Fixed", ["One fix."])]
      and parsed[1]["sections"] == [("New", ["Older."])],
      "whatsnew_data.py reads the changelog's versions and notes as players read them, Markdown marks dropped")
check(whatsnew_data.for_release(parsed, "1.1.0")[0]["version"] == "1.1.0"
      and whatsnew_data.for_release(parsed, "1.3.0") is None,
      "for a release it leaves out later versions, and has nothing for a version without a section")
real = whatsnew_data.parse(open(os.path.join(HERE, "..", "..", "CHANGELOG.md"), encoding="utf-8").read())
DATA = whatsnew_data.lua(real)


def wn_session(saved, version, data=None):
    lua = session(saved, f"__addonVersion = {version!r}")
    lua.globals().__wnd = data or DATA
    lua.execute("assert(loadstring(__wnd))(nil, __ns)")
    return lua


def window(lua):
    return lua.eval("SmoothAnimatedBarsWhatsNew and SmoothAnimatedBarsWhatsNew.shown")


newest, older = real[0]["version"], real[2]["version"]

wn = wn_session("{ setupDone = true }", "@project-version@")
wn.execute("__fire('PLAYER_LOGIN')")
run(wn, 7)
check(not window(wn) and wn.eval("SmoothAnimatedBarsDB.whatsNewSeen") is None, "a dev build shows nothing at login")

wn = wn_session("nil", newest)
wn.execute("__fire('PLAYER_LOGIN')")
run(wn, 7)
check(not window(wn) and wn.eval("SmoothAnimatedBarsDB.whatsNewSeen") == newest,
      "a new account (the setup greets it) shows nothing and notes its version quietly")

wn = wn_session("{ setupDone = true }", newest)
wn.execute("__fire('PLAYER_LOGIN')")
run(wn, 5)
check(not window(wn) and wn.eval("SmoothAnimatedBarsDB.whatsNewSeen") is None, "an account that had the addon: not yet")
run(wn, 2)
check(window(wn) and wn.eval("SmoothAnimatedBarsWhatsNew.subtitle.text") == "Version " + newest
      and wn.eval("SmoothAnimatedBarsDB.whatsNewSeen") == newest,
      "then, six seconds after login, this version's notes, noted as seen once shown")

wn = wn_session(f"{{ setupDone = true, whatsNewSeen = {older!r} }}", newest)
wn.execute("__fire('PLAYER_LOGIN')")
run(wn, 7)
heads = wn.eval("""(function()
    local out = {}
    for _, fs in ipairs(SmoothAnimatedBarsWhatsNew.pools.GameFontHighlightLarge or {}) do
        if fs.shown then out[#out + 1] = fs.text end
    end
    return table.concat(out, ",")
end)()""")
notes = wn.eval("""(function()
    local n = 0
    for _, fs in ipairs(SmoothAnimatedBarsWhatsNew.pools.GameFontHighlight or {}) do
        if fs.shown then n = n + 1 end
    end
    return n
end)()""")
want = sum(len(n) for v in real[:2] for _, n in v["sections"])
check(heads == f"{real[0]['version']},{real[1]['version']}" and notes == want,
      f"updating from {older}: every version since, newest first, each note ({heads}, {notes} notes)")
# Titled notes: shown from the version before the newest one that has any, as fix releases (often several in a row)
# have none.
def titled(v):
    return [n[0] for _, ns_ in v["sections"] for n in ns_ if isinstance(n, tuple)]
upto = next(i for i, v in enumerate(real) if titled(v))
titles = titled(real[upto])
# As that version's own build: the window shows eight versions at most, and there may be more since.
wn = wn_session(f"{{ setupDone = true, whatsNewSeen = {real[upto + 1]['version']!r} }}", real[upto]["version"],
                whatsnew_data.lua(real[upto:]))
wn.execute("__fire('PLAYER_LOGIN')")
run(wn, 7)
shown_titles = wn.eval("""(function()
    local out = {}
    for _, fs in ipairs(SmoothAnimatedBarsWhatsNew.pools.GameFontNormal or {}) do
        if fs.shown then out[fs.text] = true end
    end
    return out
end)()""")
check(titles and all(shown_titles[t] for t in titles),
      f"a note's title shows on a line of its own ({len(titles)} titles in {real[upto]['version']})")

wn = wn_session(f"{{ setupDone = true, whatsNewSeen = {newest!r} }}", newest)
wn.execute("__fire('PLAYER_LOGIN')")
run(wn, 7)
check(not window(wn), "a version already seen shows nothing")

wn = wn_session(f"{{ setupDone = true, whatsNewSeen = {older!r} }}", newest)
wn.execute("__fire('PLAYER_LOGIN'); __combat = true")
run(wn, 7)
check(not window(wn) and wn.eval("SmoothAnimatedBarsDB.whatsNewSeen") == older, "never in combat: it waits")
wn.execute("__combat = false; __fire('PLAYER_REGEN_ENABLED')")
check(window(wn) and wn.eval("SmoothAnimatedBarsDB.whatsNewSeen") == newest, "and shows once combat ends")
wn.execute("SmoothAnimatedBarsWhatsNew:Hide(); SlashCmdList.SMOOTHANIMATEDBARS('changes')")
check(window(wn), "/sab changes opens it again")
wn.execute("""(function()
    for _, f in ipairs(__frames) do
        if f.parent == SmoothAnimatedBarsWhatsNew and f.text == "Open Editor" then f.scripts.OnClick(f) end
    end
end)()""")
check(not window(wn) and wn.eval("SmoothAnimatedBarsEditor.shown"), "Open Editor closes it and opens the editor")
wn.execute("SmoothAnimatedBarsEditor:Hide()")
check(wn.eval("__ns.Options.Page().whatsNew.text") == "What's New", "a What's New button on the settings page")
wn.execute("local b = __ns.Options.Page().whatsNew; b.scripts.OnClick(b)")
check(window(wn), "which opens it")
wn.execute("SmoothAnimatedBarsWhatsNew:Hide(); __ns.Editor.Open(); local b = __ns.Editor.State().ui.whatsNew; b.scripts.OnClick(b)")
check(window(wn), "and the editor's")
CR = "SmoothAnimatedBarsWhatsNew.credit"
check("patreon.com/Hotdoghands" in wn.eval(CR + ".label.text") and "Hotdoghands" in wn.eval(CR + ".label.text")
      and wn.eval(CR + ".points.BOTTOM ~= nil") and wn.eval(CR + ".w") > 100,
      "the credit and the Patreon on a strip of its own above the buttons, as Road to Sixty's")
check(wn.eval(f"(select(1, {CR}.label:GetTextColor()))") > 0.9 and wn.eval(f"(select(2, {CR}.label:GetTextColor()))") < 0.9,
      "in gold, so it is seen")
wn.execute(CR + ".scripts.OnEnter(" + CR + ")")
check(wn.eval("GameTooltip.lines[1]") == "Support Smooth Animated Bars" and wn.eval("GameTooltip.owner == " + CR)
      and wn.eval(f"(select(1, {CR}.label:GetTextColor()))") == 1 and wn.eval(f"(select(2, {CR}.label:GetTextColor()))") == 1,
      "under the mouse it lights up, with a tooltip saying a click copies the link")
wn.execute(CR + ".scripts.OnLeave(" + CR + "); " + CR + ".scripts.OnClick(" + CR + ")")
check(wn.eval(f"(select(2, {CR}.label:GetTextColor()))") < 0.9, "and goes back to gold after")
check(wn.eval("__popup and __popup.shown and __popup.editBox.text") == "https://www.patreon.com/Hotdoghands"
      and wn.eval("__popup.editBox.highlight ~= nil and __popup.editBox:HasFocus()")
      and wn.eval("__popup.strata") == "FULLSCREEN_DIALOG",
      "a click shows the link selected in a box to copy, over this window (the game can't open a browser)")
wn.execute("__popup.editBox:SetText('typed'); __popup.info.EditBoxOnTextChanged(__popup.editBox, __popup.data)")
check(wn.eval("__popup.editBox.text") == "https://www.patreon.com/Hotdoghands", "typing there puts the link back")
wn.execute("__popup.info.EditBoxOnEnterPressed(__popup.editBox)")
check(not wn.eval("__popup.shown"), "Enter closes it")
check(wn.eval("__ns.Editor.State().ui.credit.label.text").startswith("Made by Hotdoghands")
      and wn.eval("__ns.Editor.State().ui.credit.scripts.OnClick ~= nil"),
      "the editor's credit copies the link too")
many = [{"version": f"1.{i}.0", "sections": [("New", ["x"])]} for i in range(12, 0, -1)]
wn.globals().__many = whatsnew_data.lua(many)
wn.execute("assert(loadstring(__many))(nil, __ns)")
check(wn.eval("#__ns.WhatsNew.Unseen(__ns.WhatsNewData, '1.12.0', '0.1.0')") == 8
      and wn.eval("__ns.WhatsNew.Unseen(__ns.WhatsNewData, '1.12.0', '0.1.0').cut"),
      "at most eight versions, then a line pointing to the release notes")
nodata = session("{ setupDone = true }")
nodata.execute("__ns.WhatsNewData = nil")  # as in a dev install, whatever WhatsNewData.lua is on this disk
nodata.execute("SlashCmdList.SMOOTHANIMATEDBARS('changes')")
check(any("no changelog" in m for m in chat(nodata)), "a dev install without notes says how to make them")
check(not any("Error in" in m for m in chat(wn)), "no errors")

print("== other addons' bars (SmoothAnimatedBars.AddBar)")
ex = session("{ setupDone = true, heals = false, dots = false, manaBuild = false }")
ex.execute("""
    -- A unit frame addon's own bars, as Frames Forever builds them: plain StatusBars on a frame of its own, with
    -- values from the client's secrets.
    __uf = CreateFrame("Frame", nil, UIParent)
    __uf.level = 5
    function __ufBar(w, h)
        local b = CreateFrame("StatusBar", nil, __uf)
        b.w, b.h, b.level = w, h, 6
        local fill = b:CreateTexture(nil, "ARTWORK")
        b:SetStatusBarTexture(fill)
        b:SetMinMaxValues(0, __secret())
        b:SetValue(__secret())
        b:SetStatusBarColor(0.2, 0.8, 0.2)
        return b
    end
    __ufHealth, __ufPower, __ufParty = __ufBar(180, 24), __ufBar(180, 12), __ufBar(120, 16)
""")
check(ex.eval("type(SmoothAnimatedBars) == 'table' and SmoothAnimatedBars.apiVersion == 2 "
              "and type(SmoothAnimatedBars.AddBar) == 'function'"), "a global table for other addons, with a version")
check(ex.eval("__ns.Core.db.externalBars") is True, "allowed by default")
taken = ex.eval("SmoothAnimatedBars.AddBar(__ufHealth, 'player', 'health')")
run(ex, 0.5)
n, shown, alpha, masked, free = ex.eval("__liquid(__ufHealth)")
check(taken is True and shown > 0 and alpha == 0, f"a handed bar gets the liquid, its fill hidden ({shown}/{n})")
check(masked == 0, "a plain rectangle takes no mask: the clip frame cuts it")
check(ex.eval("""(function()
    local _, clip = __ours(__ufHealth)
    local tl, br = clip.points.TOPLEFT, clip.points.BOTTOMRIGHT
    return not clip.useParentLevel and clip.level == 7 and tl.rel == __ufHealth and tl.x == 0 and tl.y == 0
        and br.x == 0 and br.y == 0
end)()"""), "a level above the bar, over the bar's own background (which drew over it at the bar's level in game), under "
      "the addon's text higher up, motes kept in the bar")
r, g, b = ex.eval("__tint(__ufHealth)")
check(g > r and g > b, f"keeps the colour the addon gave its bar, not ours ({r:.2f}, {g:.2f}, {b:.2f})")
ex.execute("__ufHealth:SetStatusBarColor(0.9, 0.1, 0.1)")
run(ex, 0.3)
r, g, b = ex.eval("__tint(__ufHealth)")
check(r > g and r > b, f"and follows it when it changes ({r:.2f}, {g:.2f}, {b:.2f})")
ex.execute("__ufHealth:SetStatusBarColor(__secret(0.9), __secret(0.5), __secret(0.1))")
run(ex, 0.3)
check(ex.eval("""(function()
    local _, _, mover = __ours(__ufHealth)
    for _, r in ipairs(__regions) do
        if r.parent == mover and r.blend == "MOD" then return r.shown and r end
    end
end)()""") is not None, "a secret colour (a health gradient from the client's curves) goes onto a tint over a white liquid")
# The tint is MOD blended, which takes no alpha: on a faded-out frame it stayed over the world as a coloured box (FlareUI,
# seen in game). Faded to a readable 0 it hides with the liquid; faded by a secret alpha (FlareUI's Show conditions, from
# the unit's secret health) the liquid takes a readable stand-in colour and no tint.
ex.execute("""
    function __modTint(bar)
        local _, _, mover = __ours(bar)
        for _, r in ipairs(__regions) do
            if r.parent == mover and r.blend == "MOD" then return r end
        end
    end
""")
ex.execute("__uf:SetAlpha(0)")
run(ex, 0.3)
check(ex.eval("__modTint(__ufHealth).shown") is False, "faded to alpha 0: the secret colour's tint hides with the liquid")
ex.execute("__fire('UNIT_HEALTH', 'player'); __fire('UNIT_FACTION', 'player')")
run(ex, 0.3)
check(ex.eval("__modTint(__ufHealth).shown") is False, "and the unit's events do not bring it back while faded")
ex.execute("__uf:SetAlpha(1)")
run(ex, 0.3)
check(ex.eval("__modTint(__ufHealth).shown") is True, "seen again: the tint is back")
ex.execute("__uf:SetAlpha(0)")
run(ex, 0.3)
ex.execute("SmoothAnimatedBars.RemoveBar(__ufHealth); SmoothAnimatedBars.AddBar(__ufHealth, 'player', 'health')")
run(ex, 0.3)
check(ex.eval("__modTint(__ufHealth).shown") is False, "taken away and added again while faded: still no tint")
ex.execute("__settings.externalBars:SetValue(false)")
run(ex, 0.3)
ex.execute("__settings.externalBars:SetValue(true)")
ex.execute("SmoothAnimatedBars.RemoveBar(__ufHealth); SmoothAnimatedBars.AddBar(__ufHealth, 'player', 'health')")
run(ex, 0.3)
check(ex.eval("__modTint(__ufHealth).shown") is False, "nor with Other Addons' Bars turned off and on")
ex.execute("__uf:SetAlpha(1)")
run(ex, 0.3)
check(ex.eval("__modTint(__ufHealth).shown") is True, "and back once it is seen")
ex.execute("__uf:SetAlpha(__secret(0))")
run(ex, 0.3)
r, g, b = ex.eval("__tint(__ufHealth)")
check(ex.eval("__modTint(__ufHealth).shown") is False and r > b > g,
      f"a secret alpha (faded by the unit's secret health): no tint, the player's class colour stands in ({r:.2f}, {g:.2f}, {b:.2f})")
ex.execute("__childAlphaRefused = true")
run(ex, 0.3)
check(ex.eval("__modTint(__ufHealth).shown") is False, "nor where the client refuses the bar's alpha instead of answering a secret")
ex.execute("__childAlphaRefused = false; __uf:SetAlpha(1)")
run(ex, 0.3)
check(ex.eval("__modTint(__ufHealth).shown") is True, "a readable alpha again: the bar's own secret colour through the tint")
ex.execute("__ufHealth:SetStatusBarColor(0.2, 0.8, 0.2)")
run(ex, 0.3)
# The stand-in for a power bar and a mob's health, on a frame faded by a secret alpha.
sa = session("{ setupDone = true, heals = false, dots = false, manaBuild = false }")
sa.execute("""
    __uf = CreateFrame("Frame", nil, UIParent)
    __uf.level = 5
    function __ufBar(w, h)
        local b = CreateFrame("StatusBar", nil, __uf)
        b.w, b.h, b.level = w, h, 6
        local fill = b:CreateTexture(nil, "ARTWORK")
        b:SetStatusBarTexture(fill)
        b:SetMinMaxValues(0, __secret())
        b:SetValue(__secret())
        b:SetStatusBarColor(__secret(0.9), __secret(0.5), __secret(0.1))
        return b
    end
    function __modTint(bar)
        local _, _, mover = __ours(bar)
        for _, r in ipairs(__regions) do
            if r.parent == mover and r.blend == "MOD" then return r end
        end
    end
    __target = { reaction = 2 }
    __player.power = 0 -- mana
    __ufMana, __ufMob = __ufBar(180, 12), __ufBar(180, 24)
    SmoothAnimatedBars.AddBar(__ufMana, 'player', 'power')
    SmoothAnimatedBars.AddBar(__ufMob, 'target', 'health')
""")
run(sa, 0.5)
sa.execute("__childAlphaRefused = true; __uf:SetAlpha(__secret(0))")
run(sa, 0.3)
r, g, b = sa.eval("__tint(__ufMana)")
check(sa.eval("__modTint(__ufMana).shown") is False and b > r and b > g,
      f"a power bar faded by a secret alpha: its power type's colour stands in, not a class colour ({r:.2f}, {g:.2f}, {b:.2f})")
r, g, b = sa.eval("__tint(__ufMob)")
check(sa.eval("__modTint(__ufMob).shown") is False and r > g and r > b,
      f"a hostile mob's health: its reaction colour stands in ({r:.2f}, {g:.2f}, {b:.2f})")
check(not any("Error in" in m for m in chat(sa)), "no errors")
ex.execute("__ns.Bars.Liquid(__ufHealth).energy = 0; __fire('UNIT_HEALTH', 'player')")
run(ex, 0.05)
check(ex.eval("__ns.Bars.Liquid(__ufHealth).energy") > 0, "the unit's changes stir it")

ex.execute("__ufHealth:SetReverseFill(true)")
run(ex, 0.3)
check(ex.eval("""(function()
    local proxy, clip, mover = __ours(__ufHealth)
    local a = mover.points.TOPLEFT
    return proxy.reverse == true and a and a.rel == proxy.fill and a.relPoint == "TOPLEFT"
        and mover.points.TOPRIGHT == nil and __ns.Bars.Liquid(__ufHealth).mirror == true
end)()"""), "a bar turned to fill from the right: the liquid follows its fill's left edge, drawn mirrored")
check(ex.eval("""(function()
    local liquid = __ns.Bars.Liquid(__ufHealth)
    for _, t in ipairs(liquid.rows) do
        if t.shown then return t.points.TOPRIGHT ~= nil and t.points.TOPLEFT == nil and t.points.TOPRIGHT.x <= 0 end
    end
end)()"""), "its slices laid out from the right edge")
ex.execute("__ufHealth:SetReverseFill(false)")
run(ex, 0.3)
check(ex.eval("""(function()
    local proxy, _, mover = __ours(__ufHealth)
    local liquid = __ns.Bars.Liquid(__ufHealth)
    return proxy.reverse == false and mover.points.TOPRIGHT ~= nil and mover.points.TOPLEFT == nil
        and not liquid.mirror and liquid.rows[1].points.TOPRIGHT == nil
end)()"""), "and back")

taken = ex.eval("SmoothAnimatedBars.AddBar(__ufPower, 'player', 'power', { theme = 'arcane', level = 2, spill = true })")
run(ex, 0.5)
check(taken is True and ex.eval("""(function()
    local _, clip = __ours(__ufPower)
    return clip.level == 8 and not clip.useParentLevel and clip.points.TOPLEFT.y > 0
end)()"""), "options: a level above the bar and motes free to fly")
check(ex.eval("__ns.Bars.Liquid(__ufPower).theme.fillA[1]") != ex.eval("__ns.Bars.Liquid(__ufHealth).theme.fillA[1]"),
      "and a theme of ours when asked for")
check(ex.eval("__ns.Bars.FuryLiquid(__ufPower) ~= nil"), "a player's rage bar gets the fury")

ex.execute("SmoothAnimatedBars.AddBar(__ufParty, 'party1', 'health')")
run(ex, 0.3)
check(ex.eval("(select(2, __liquid(__ufParty)))") > 0, "a party member's bar")
ex.execute("SmoothAnimatedBars.AddBar(__ufParty, 'party2', 'health')")
check(ex.eval("""(function()
    local n = 0
    for _, f in ipairs(__frames) do if f.parent == __ufParty and f.clipsChildren then n = n + 1 end end
    return n
end)()""") == 1, "added again with a new unit: the same liquid follows it")
run(ex, 2)
ex.execute("__ns.Bars.Liquid(__ufParty).energy = 0; __fire('UNIT_HEALTH', 'party1')")
run(ex, 0.05)
check(ex.eval("__ns.Bars.Liquid(__ufParty).energy") == 0, "and no longer stirs with the old one")
ex.execute("__fire('UNIT_HEALTH', 'party2')")
run(ex, 0.1)
check(ex.eval("__ns.Bars.Liquid(__ufParty).energy") > 0, "but with the new one")

check(ex.eval("SmoothAnimatedBars.RemoveBar(__ufParty)") is True, "RemoveBar takes it")
run(ex, 0.2)
check(ex.eval("(select(2, __liquid(__ufParty)))") == 0 and ex.eval("__ufParty.fill.alpha") == 1
      and not ex.eval("SmoothAnimatedBars.HasBar(__ufParty)"), "and gives the bar its own fill back")
ex.execute("__settings.playerHealth:SetValue(false)")
run(ex, 0.2)
check(ex.eval("(select(2, __liquid(__ufHealth)))") > 0, "our own bars' settings leave other addons' bars alone")
ex.execute("__settings.externalBars:SetValue(false)")
run(ex, 0.2)
check(ex.eval("(select(2, __liquid(__ufHealth)))") == 0 and ex.eval("__ufHealth.fill.alpha") == 1,
      "switched off: their bars get their own fill back")
ex.execute("__settings.externalBars:SetValue(true)")
run(ex, 0.2)
check(ex.eval("(select(2, __liquid(__ufHealth)))") > 0 and ex.eval("(select(2, __liquid(__ufParty)))") == 0,
      "and on again, without the removed one")
for args, what in [("nil, 'player', 'health'", "not a bar"), ("__ufHealth, 5, 'health'", "no unit"),
                   ("__ufHealth, 'player', 'mana'", "an unknown kind")]:
    err = ex.eval(f"select(2, pcall(SmoothAnimatedBars.AddBar, {args}))")
    check(isinstance(err, str) and "SmoothAnimatedBars.AddBar:" in err, f"refuses {what} as the caller's error ({err})")
for args, what in [("__ufHealth, 'player', 'health', { level = 2.5 }", "a level that is not whole"),
                   ("__ufHealth, 'player', 'health', { level = -1 }", "a negative level"),
                   ("__ufHealth, 'player', 'health', { level = 99 }", "a level past 20"),
                   ("__ufHealth, 'player', 'health', { level = '2' }", "a level as text"),
                   ("__ufHealth, 'player', 'health', { mask = {} }", "a mask that is no MaskTexture"),
                   ("__ufHealth, 'player', 'health', { spill = 'yes' }", "spill as text"),
                   ("__ufHealth, 'player', 'health', { name = 5 }", "a name that is no string"),
                   ("__ufHealth, 'player', 'health', { theme = 5 }", "a theme that is no string")]:
    err = ex.eval(f"select(2, pcall(SmoothAnimatedBars.AddBar, {args}))")
    check(isinstance(err, str) and "SmoothAnimatedBars.AddBar:" in err, f"refuses {what} as the caller's error ({err})")
ex.execute("__ufHealth:SetStatusBarColor(0.2, 0.8, 0.2)")
taken = ex.eval("SmoothAnimatedBars.AddBar(__ufHealth, 'player', 'health', { theme = 'nope' })")
run(ex, 0.3)
check(taken is True
      and ex.eval("__ns.Bars.Liquid(__ufHealth).theme.fillA[2]") > ex.eval("__ns.Bars.Liquid(__ufHealth).theme.fillA[1]"),
      "an unknown theme (one renamed or added later) falls back to the bar's own colour rather than failing")
ex.execute("SmoothAnimatedBars.AddBar(__ufHealth, 'player', 'health')")
run(ex, 0.3)
check(ex.eval("__ns.Core.db.externalColors") is False, "your colours on their bars: off by default")
ex.execute("__settings.healthColor:SetValue('arcane'); __settings.externalColors:SetValue(true)")
run(ex, 0.3)
check(ex.eval("__ns.Bars.Liquid(__ufHealth).theme.fillA[1]") == ex.eval("__ns.Bars.Liquid(PlayerFrame.healthbar).theme.fillA[1]"),
      "on: a player bar that asked for no theme takes the colour picked for our player frame")
ex.execute("__ufHealth:SetStatusBarColor(0.78, 0.61, 0.43); __settings.healthColor:SetValue('game')")
run(ex, 0.3)
r, g, b = ex.eval("__tint(__ufHealth)")
check(g > r and g > b, f"with Game Colour there, the game's green health, not the addon's warrior tan (FlareUI's, seen "
      f"in game) ({r:.2f}, {g:.2f}, {b:.2f})")
ex.execute("__settings.targetHealthColor:SetValue('fire'); __ufLate = __ufBar(180, 24)")
taken = ex.eval("SmoothAnimatedBars.AddBar(__ufLate, 'target', 'health')")
run(ex, 0.3)
check(taken is True and ex.eval("(select(2, __liquid(__ufLate)))") > 0
      and ex.eval("__ns.Bars.Liquid(__ufLate).theme.fillA[1]") == ex.eval("__ns.Bars.Liquid(TargetFrame.healthbar).theme.fillA[1]"),
      "a bar handed over while it is on (after a /reload) is taken, in its frame's colour (it failed to set up, seen in game)")
ex.execute("SmoothAnimatedBars.RemoveBar(__ufLate); __settings.targetHealthColor:SetValue('same')")
ex.execute("__settings.externalColors:SetValue(false)")
run(ex, 0.3)
r, g, b = ex.eval("__tint(__ufHealth)")
check(r > g > b, f"off again: the addon's own colour back ({r:.2f}, {g:.2f}, {b:.2f})")
ex.execute("__ufHealth:SetStatusBarColor(0.2, 0.8, 0.2)")
run(ex, 0.3)

# Called again with nothing changed, as an addon may on every update: nothing happens.
ex.execute("__ns.Bars.Liquid(__ufHealth):Splash(0.8, 170, 180)")
run(ex, 0.05)
before = ex.eval("__motes(__ufHealth)")
ex.execute("""
    __themeBefore = __ns.Bars.Liquid(__ufHealth).theme
    local proxy = __ours(__ufHealth)
    proxy:SetValue(__secret(), 'eased')
    for _ = 1, 20 do SmoothAnimatedBars.AddBar(__ufHealth, 'player', 'health') end
""")
check(before > 0 and ex.eval("__motes(__ufHealth)") == before
      and ex.eval("__ns.Bars.Liquid(__ufHealth).theme == __themeBefore")
      and ex.eval("(__ours(__ufHealth)).interpolation") == "eased",
      f"added again with the same arguments: no reset, its motes ({before}), theme and smoothing left as they were")

# Declined bars.
check(ex.eval("SmoothAnimatedBars.AddBar(PlayerFrame.healthbar, 'player', 'health')") is False
      and ex.eval("""(function()
          local n = 0
          local shield = __ns.Shield.State() -- the shield's own clip frames are not a liquid
          for _, f in ipairs(__frames) do
              if f.parent == PlayerFrame.healthbar and f.clipsChildren and f ~= shield.clip then
                  n = n + 1
              end
          end
          return n
      end)()""") == 1, "one of our own bars (the game's player health) is declined: no second liquid")
check(ex.eval("SmoothAnimatedBars.AddBar(__ufBar(100, 10), 'nameplate3', 'power')") is False
      and ex.eval("SmoothAnimatedBars.AddBar(__ufBar(100, 10), 'nameplate', 'health')") is False
      and ex.eval("__ns.Bars.Declined(__ufBar(100, 10), 'nameplate3', 'power')") is True,
      "a nameplate's power is declined, and a unit that is no plate's token (before the settings have loaded too)")
ex.execute("__turning = __ufBar(120, 14); SmoothAnimatedBars.AddBar(__turning, 'target', 'health')")
run(ex, 0.3)
ex.execute("__turning:SetOrientation('VERTICAL')")
run(ex, 0.3)
check(not ex.eval("SmoothAnimatedBars.HasBar(__turning)") and ex.eval("(select(2, __liquid(__turning)))") == 0
      and ex.eval("__turning.fill.alpha") == 1, "a bar turned vertical later loses the liquid and gets its fill back")

# Party and raid members' bars: at most ten, no fury, a roster change resets only them.
ex.execute("""
    __units.party1 = { power = 1 }
    __group = {}
    for i = 1, 11 do __group[i] = __ufBar(80, 10) end
    __taken = 0
    for i = 1, 11 do
        if SmoothAnimatedBars.AddBar(__group[i], 'raid' .. i, i % 2 == 0 and 'power' or 'health') then
            __taken = __taken + 1
        end
    end
    SmoothAnimatedBars.RemoveBar(__group[1])
    SmoothAnimatedBars.AddBar(__group[1], 'party1', 'power')
""")
run(ex, 0.5)
check(ex.eval("__taken") == 10 and not ex.eval("SmoothAnimatedBars.HasBar(__group[11])"),
      "at most ten party and raid members' bars at once (a raid frame would cost more than the game's whole frame)")
check(ex.eval("SmoothAnimatedBars.HasBar(__group[1])") and ex.eval("__ns.Bars.FuryLiquid(__group[1]) == nil"),
      "a party warrior's rage bar has no fury, as on the game's party frames")
ex.execute("""
    local proxy = __ours(__ufHealth)
    proxy:SetValue(__secret(), 'eased')
    __fire('GROUP_ROSTER_UPDATE')
""")
check(ex.eval("(__ours(__ufHealth)).interpolation") == "eased",
      "a roster change leaves the player's bar easing, only group members' bars start afresh")
ex.execute("for i = 1, 11 do SmoothAnimatedBars.RemoveBar(__group[i]) end")

# Errors: reported once, however often the addon adds the bar again.
ex.execute("""
    __broken = __ufBar(120, 14)
    SmoothAnimatedBars.AddBar(__broken, 'target', 'health')
    __broken.GetMinMaxValues = function() error('broken range') end
""")
run(ex, 0.2)
for _ in range(5):
    ex.execute("SmoothAnimatedBars.AddBar(__broken, 'focus', 'health'); SmoothAnimatedBars.AddBar(__broken, 'target', 'health')")
    run(ex, 0.1)
errors = [m for m in chat(ex) if "broken range" in m]
check(len(errors) == 1, f"an error in a bar's update is reported once, however often it is added again ({len(errors)})")
ex.execute("""
    __bad = __ufBar(120, 14)
    __bad.GetWidth = function() error('no width') end
    __badTaken = SmoothAnimatedBars.AddBar(__bad, 'target', 'health')
""")
check(ex.eval("__badTaken") is False and not ex.eval("SmoothAnimatedBars.HasBar(__bad)"),
      "a bar that fails to set up: AddBar says false and HasBar agrees")

# What an author can ask, and be told.
check(ex.eval("SmoothAnimatedBars.IsEnabled()") is True and ex.eval("SmoothAnimatedBars.IsLive(__ufHealth)") is True
      and ex.eval("SmoothAnimatedBars.IsLive(__ufParty)") is False,
      "IsEnabled, and IsLive for a bar showing the liquid and one removed")
check(ex.eval("""(function()
    for _, k in ipairs(SmoothAnimatedBars.GetThemes()) do if k == 'arcane' then return true end end
end)()"""), "GetThemes lists the theme keys")
ex.execute("""
    __told = {}
    SmoothAnimatedBars.RegisterCallback(function(event, on) __told[#__told + 1] = event .. ':' .. tostring(on) end)
    SmoothAnimatedBars.RegisterCallback(function() error('a careless callback') end)
""")
ex.execute("SlashCmdList.SMOOTHANIMATEDBARS('off')")
run(ex, 0.2)
check(ex.eval("__told[1]") == "enabled:false" and ex.eval("(select(2, __liquid(__ufHealth)))") == 0
      and not ex.eval("SmoothAnimatedBars.IsLive(__ufHealth)"),
      "/sab off takes other addons' bars too, and a callback hears of it, even with another callback failing")
ex.execute("SlashCmdList.SMOOTHANIMATEDBARS('on')")
run(ex, 0.2)
check(ex.eval("__told[2]") == "enabled:true" and ex.eval("SmoothAnimatedBars.IsLive(__ufHealth)") is True, "and /sab on")
check(not ex.eval("(pcall(function() SmoothAnimatedBars.AddBar = nil end))")
      and ex.eval("type(SmoothAnimatedBars.AddBar)") == "function", "the table is read-only: no addon can replace a function")
check(any("other addon's" in line and "added" in line for line in ex.eval("__ns.Bars.Debug()").values()),
      "/sab debug lists other addons' bars")
ex.execute("__vbar = __ufBar(12, 60); __vbar:SetOrientation('VERTICAL')")
check(ex.eval("SmoothAnimatedBars.AddBar(__vbar, 'player', 'health')") is False, "a vertical bar is declined")
check(not any(("Error in" in m or "Could not" in m) and "broken range" not in m and "no width" not in m
              and "careless" not in m for m in chat(ex)), "no other errors")

# An aura button's duration bar (issue #13): on Forever addons show a target's debuffs only through the game's
# CustomAuraContainer, which drives the bar handed to a button's SetDurationBar and, once an aura is assigned, makes the
# button and everything in it forbidden, our liquid's frames too.
ab = session("{ setupDone = true, heals = false, dots = false, manaBuild = false }")
ab.execute("""
    function __abBar(parent)
        local b = CreateFrame("StatusBar", nil, parent)
        b.w, b.h, b.level = 120, 8, 6
        b:SetStatusBarTexture(b:CreateTexture(nil, "ARTWORK"))
        b:SetMinMaxValues(0, __secret())
        b:SetValue(__secret())
        return b
    end
    __btn = CreateFrame("Button", nil, UIParent)
    __btn.SetDurationBar = function(self, bar) self.durationBar = bar end  -- CustomAuraButtonSharedMixin's
    __timer = __abBar(__btn)
    __btn:SetDurationBar(__timer)
    __deep = __abBar(CreateFrame("Frame", nil, __btn))
    __locked = CreateFrame("Frame", nil, UIParent)
    __forbid(__locked)
    __lockedBar = __abBar(UIParent)
    __lockedBar:SetParent(__locked)
""")
check(ab.eval("SmoothAnimatedBars.AddBar(__timer, 'target', 'health')") is False
      and ab.eval("SmoothAnimatedBars.AddBar(__deep, 'target', 'health')") is False
      and not ab.eval("SmoothAnimatedBars.HasBar(__timer)"),
      "an aura button's duration bar, or any bar inside the button, is declined")
check(ab.eval("SmoothAnimatedBars.AddBar(__lockedBar, 'target', 'health')") is False,
      "a bar the game has already made forbidden is declined, not an error")
check(ab.eval("__ns.Bars.Declined(__timer, 'target')") is True, "and before the settings have loaded")
ab.execute("__holder = CreateFrame('Frame', nil, UIParent); __later = __abBar(__holder)")
taken = ab.eval("SmoothAnimatedBars.AddBar(__later, 'target', 'health')")
run(ab, 0.3)
check(taken is True and ab.eval("SmoothAnimatedBars.IsLive(__later)") is True, "a plain bar is taken")
ab.execute("__forbid(__holder)")
run(ab, 0.5)
check(not ab.eval("SmoothAnimatedBars.HasBar(__later)") and not ab.eval("SmoothAnimatedBars.IsLive(__later)"),
      "made forbidden once added (an aura assigned to its button): dropped")
check(ab.eval("SmoothAnimatedBars.AddBar(__later, 'target', 'health')") is False, "and declined if added again")
run(ab, 0.3)
check(not any("Error in" in m or "Could not" in m for m in chat(ab)),
      "without an error in chat: nothing the player could act on")

# DoTs on the target, on another addon's target health bar.
ed = session("{ setupDone = true, dots = true, heals = false, manaBuild = false, rageFury = false }")
ed.execute("""
    __spells[172] = { 'Corruption', 'Corrupts the target, causing 90 Shadow damage over 18 sec.' }
    function __cast(id, guid)
        __fire('UNIT_SPELLCAST_SENT', 'player', __target and __target.name or '', guid, id)
        __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', guid, id)
    end
    __ufT = CreateFrame("StatusBar", nil, UIParent)
    __ufT.w, __ufT.h, __ufT.level = 180, 24, 6
    __ufT:SetStatusBarTexture(__ufT:CreateTexture(nil, "ARTWORK"))
    __ufT:SetMinMaxValues(0, 100); __ufT:SetValue(65)  -- a percentage, as Frames Forever's bars hold
    SmoothAnimatedBars.AddBar(__ufT, 'target', 'health')
    function __em() return (select(4, __ns.Marker.State()))[__ufT] end
    __target = { guid = 'Creature-0-1-2-3-299-0001', name = 'Mottled Boar' }
    __fire('PLAYER_TARGET_CHANGED')
""")
run(ed, 0.3)
check(ed.eval("__em() ~= nil") and not ed.eval("__em().clip.shown"),
      "another addon's target health bar gets a DoT marker, hidden with no DoTs")
ed.execute("__cast(172, 'Cast-1')")
run(ed, 1)
check(ed.eval("__em().clip.shown") and ed.eval("__em().liquids[1].themeKey") == "shadow"
      and ed.eval("__em().liquids[1].run.value") == 90,
      "Corruption on the target shows there as a Shadow liquid of 90 damage to come")
check(ed.eval("issecretvalue(__em().liquids[1].run.max)") and ed.eval("issecretvalue(__em().liquids[1].clamp.max)"),
      "measured against the target's real health, not the bar's percentage")
check(ed.eval("__em().clip.level") == 7 and not ed.eval("__em().window.shown"),
      "at the level the addon asked for, with no kill icon: with no portrait it would cover the name on the bar")
ed.execute("__settings.dotKillIconAnchor:SetValue('LEFT')")
run(ed, 0.3)
check(ed.eval("__em().window.shown") and ed.eval("__em().window.level") == 27
      and ed.eval("__em().window.points.LEFT.rel == __ufT"),
      "a place picked for the icon: it shows there, raised above the liquid")
ed.execute("__settings.dotKillIconAnchor:SetValue('PORTRAIT')")
run(ed, 0.3)
check(not ed.eval("__em().window.shown"), "back on the portrait there is not: gone again")
check(ed.eval("(select(2, __ours(__ufT))).level") == 8,
      "and the bar's liquid a level above it, so its front always lies over the DoT liquids")
check(ed.eval("""(function()
    local _, _, mover = __ours(__ufT)
    local a = mover.points.TOPRIGHT
    return a and a.rel == __em().endFill and a.relPoint == "TOPLEFT"
end)()"""), "the bar's liquid ends where the health will end, the DoTs past it")
ed.execute("__ufT:SetReverseFill(true)")
run(ed, 0.5)
check(ed.eval("__em().clip.shown") and ed.eval("""(function()
    local m = __em()
    local _, _, mover = __ours(__ufT)
    local a = mover.points.TOPLEFT
    return m.mirror == true and m.proxy:GetReverseFill() == true
        and m.liquids[1].run:GetReverseFill() == false and m.liquids[1].liquid.mirror == true
        and a and a.rel == m.endFill and a.relPoint == "TOPRIGHT" and mover.points.TOPRIGHT == nil
end)()"""), "a bar filling from the right: the DoT marker mirrors with it, and the liquid's front sits on its right edge")
ed.execute("__spells[348] = { 'Immolate', 'Burns the enemy for 30 Fire damage and then an additional 90 Fire damage over 15 sec.' }"
           " __cast(348, 'Cast-1b')")
run(ed, 0.5)
check(ed.eval("""(function()
    local m = __em()
    local a, b = m.liquids[1], m.liquids[2]
    return a.pool.shown and b.pool.shown and a.mover.points.TOPLEFT.rel == m.proxy.fill
        and a.mover.points.TOPLEFT.relPoint == "TOPLEFT" and b.mover.points.TOPLEFT.rel == a.fill
        and b.mover.points.TOPLEFT.relPoint == "TOPRIGHT" and b.pool.points.BOTTOMRIGHT.rel == b.fill
end)()"""), "two schools there: the second from where the first ends, further right")
ed.execute("__ufT:SetReverseFill(false)")
run(ed, 0.5)
check(ed.eval("__em().clip.shown") and ed.eval("""(function()
    local m = __em()
    local _, _, mover = __ours(__ufT)
    local a = mover.points.TOPRIGHT
    return not m.mirror and not m.proxy:GetReverseFill()
        and m.liquids[1].run:GetReverseFill() == true and not m.liquids[1].liquid.mirror
        and a and a.rel == m.endFill and a.relPoint == "TOPLEFT" and mover.points.TOPLEFT == nil
end)()"""), "and back")
ed.execute("__target = { guid = 'Creature-0-1-2-3-300-0002', name = 'Kobold' }; __fire('PLAYER_TARGET_CHANGED')")
run(ed, 0.5)
check(not ed.eval("__em().clip.shown"), "a new target without DoTs: hidden")
# An external target frame with a portrait: the kill icon centres on the portrait, above it.
ed.execute("""
    __ufHost = CreateFrame("Frame", nil, UIParent)
    __ufHost.level = 5
    __ufHost.Portrait = CreateFrame("Frame", nil, __ufHost)
    __ufHost.Portrait.level = 10
    __ufT2 = CreateFrame("StatusBar", nil, __ufHost)
    __ufT2.w, __ufT2.h, __ufT2.level = 180, 24, 6
    __ufT2:SetStatusBarTexture(__ufT2:CreateTexture(nil, "ARTWORK"))
    __ufT2:SetMinMaxValues(0, 100); __ufT2:SetValue(65)
    SmoothAnimatedBars.AddBar(__ufT2, 'target', 'health')
    __cast(172, 'Cast-2')
""")
run(ed, 0.5)
check(ed.eval("""(function()
    local m = (select(4, __ns.Marker.State()))[__ufT2]
    local a = m and m.window.points.CENTER
    return m and m.window.shown and a and a.rel == __ufHost.Portrait and m.window.level == 25
end)()"""), "an external target frame with a portrait: the kill icon centres on the portrait, under +21 above it")
MT2 = "(select(4, __ns.Marker.State()))[__ufT2]"
check(ed.eval(MT2 + ".window.parent == __ufHost"), "and belongs to that frame, not the bar")
ed.execute("__ufHost.Portrait:Hide()")
run(ed, 0.3)
check(not ed.eval(MT2 + ".window.shown"), "the portrait turned off: no icon over the bar's text")
ed.execute("__ufHost.Portrait:Show()")
run(ed, 0.3)
check(ed.eval(MT2 + ".window.shown and " + MT2 + ".window.parent == __ufHost and " + MT2 + ".window.level == 25"),
      "and on again: back on it, with its frame")
check(not any("Error in" in m for m in chat(ed)), "no errors")

# Nameplates of another addon's own (FlareUI's, asked for), handed over with their tokens: the plates' DoT marker on
# each, not only on the target's.
fp = session("{ setupDone = true, dots = false, heals = false, manaBuild = false, plateHealth = true, plateDots = true }")
fp.execute("""
    __spells[172] = { 'Corruption', 'Corrupts the target, causing 90 Shadow damage over 18 sec.' }
    function __cast(id, guid)
        __fire('UNIT_SPELLCAST_SENT', 'player', __target and __target.name or '', guid, id)
        __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', guid, id)
    end
    function __aim(t) __target = t; __fire('PLAYER_TARGET_CHANGED') end
    BOAR = { guid = 'Creature-0-1-2-3-299-0001', name = 'Mottled Boar', reaction = 2 }
    WOLF = { guid = 'Creature-0-1-2-3-525-0002', name = 'Prowler', reaction = 2 }
    KOBOLD = { guid = 'Creature-0-1-2-3-99-0003', name = 'Kobold', reaction = 2 }
    function __fpBar()
        local b = CreateFrame("StatusBar", nil, UIParent)
        b.w, b.h, b.level = 120, 10, 6
        b:SetStatusBarTexture(b:CreateTexture(nil, "ARTWORK"))
        b:SetMinMaxValues(0, 100); b:SetValue(80)  -- a percentage, as an addon's bar may hold
        b:SetStatusBarColor(0.9, 0.1, 0.1)
        return b
    end
    -- The game's plates, faded by the addon as FlareUI fades them, and its own plates on the same tokens.
    __fp = {}
    for i, mob in ipairs({ BOAR, WOLF, KOBOLD }) do
        local token = 'nameplate' .. i
        __showPlate(token, mob)
        __plates[token].UnitFrame:SetAlpha(0)
        __fp[i] = __fpBar()
        __fp[i].taken = SmoothAnimatedBars.AddBar(__fp[i], token, 'health', { name = 'FlareUI', level = 1 })
    end
    function __fm(i) return (select(3, __ns.Marker.State()))[__fp[i]] end
""")
run(fp, 0.5)
check(fp.eval("__fp[1].taken and __fp[2].taken and __fp[3].taken")
      and fp.eval("(select(2, __liquid(__fp[1])))") > 0 and fp.eval("__fp[1].fill.alpha") == 0,
      "another addon's nameplates are taken with their tokens and get the liquid")
fp.execute("__aim(BOAR); __cast(172, 'Cast-1'); __aim(WOLF); __cast(172, 'Cast-2'); __aim(nil)")
run(fp, 1)
check(fp.eval("__fm(1) ~= nil and __fm(1).clip.shown") and fp.eval("__fm(2) ~= nil and __fm(2).clip.shown")
      and fp.eval("__fm(1).liquids[1].themeKey") == "shadow" and fp.eval("__fm(1).liquids[1].value") == 90,
      "your DoTs on every one of their plates (not only your target's, as reported): Corruption on the boar's and the "
      "wolf's, with no target at all")
check(fp.eval("__fm(3) == nil or not __fm(3).clip.shown"), "a mob without your DoTs: no marker on its plate")
check(fp.eval("issecretvalue(__fm(1).liquids[1].run.max)"),
      "measured against the mob's real health, not the bar's percentage")
check(fp.eval("__fm(1).clip.level") == 7 and fp.eval("(select(2, __ours(__fp[1]))).level") == 8
      and not fp.eval("__fm(1).window.shown"),
      "at the level the addon asked for, the plate's liquid a level above it, and no kill icon (beside the plate is the "
      "addon's own)")
fp.execute("__fp[1]:SetReverseFill(true)")
run(fp, 0.5)
check(fp.eval("""(function()
    local m = __fm(1)
    local _, _, mover = __ours(__fp[1])
    local a, c = mover.points.TOPLEFT, m.clip.points.TOPLEFT
    return m.clip.shown and m.mirror == true and a and a.rel == m.endFill and a.relPoint == "TOPRIGHT" and c.x == 0
end)()"""), "a plate filling from the right: its DoTs mirror with it, still cut at the bar")
fp.execute("__fp[1]:SetReverseFill(false)")
run(fp, 0.5)
check(fp.eval("""(function()
    local _, _, mover = __ours(__fp[1])
    local a = mover.points.TOPRIGHT
    return a and a.rel == __fm(1).endFill and a.relPoint == "TOPLEFT"
end)()"""), "the plate's liquid ends where the mob's health will end, the DoTs past it")
fp.execute("__ns.Bars.Liquid(__fp[2]).energy = 0; __fire('UNIT_HEALTH', 'nameplate2')")
run(fp, 0.05)
check(fp.eval("__ns.Bars.Liquid(__fp[2]).energy") > 0, "its mob's health changes stir it")
# The addon moves a plate to another mob: it hands it over again with the new token.
fp.execute("SmoothAnimatedBars.AddBar(__fp[1], 'nameplate3', 'health', { name = 'FlareUI', level = 1 })")
run(fp, 0.5)
check(not fp.eval("__fm(1).clip.shown"), "a plate handed over again for an undotted mob: no marker")
fp.execute("SmoothAnimatedBars.AddBar(__fp[1], 'nameplate1', 'health', { name = 'FlareUI', level = 1 })")
run(fp, 0.5)
check(fp.eval("__fm(1).clip.shown") and fp.eval("(select(2, __ours(__fp[1]))).level") == 8,
      "and back on the boar: its Corruption is still there")
fp.execute("__units.nameplate2.friendly = true")
run(fp, 0.5)
check(not fp.eval("__fm(2).clip.shown"), "a mob turned friendly: no marker")
fp.execute("__units.nameplate2.friendly = nil; __settings.plateDots:SetValue(false)")
run(fp, 0.5)
check(not fp.eval("__fm(1).clip.shown") and fp.eval("(select(2, __ours(__fp[1]))).level") == 7
      and fp.eval("(select(2, __liquid(__fp[1])))") > 0,
      "Your DoTs on Nameplates off: the markers go, the liquid stays at the addon's level")
fp.execute("__settings.plateDots:SetValue(true); __aim(BOAR); __cast(172, 'Cast-3'); __aim(nil)")
run(fp, 1)
check(fp.eval("__fm(1).clip.shown") and fp.eval("(select(2, __ours(__fp[1]))).level") == 8,
      "on again: a new Corruption shows there")
fp.execute("SmoothAnimatedBars.RemoveBar(__fp[1])")
run(fp, 0.5)
check(not fp.eval("__fm(1).clip.shown") and fp.eval("__fp[1].fill.alpha") == 1, "removed: marker and liquid gone")
fp.execute("""
    local proxy = __ours(__fp[2])
    proxy:SetValue(__secret(), 'eased')
    __fire('GROUP_ROSTER_UPDATE')
""")
check(fp.eval("(__ours(__fp[2])).interpolation") == "eased",
      "a roster change (constant in a battleground) leaves a plate easing: it is no group member's bar")
# Your Colours on Their Bars: the nameplates' colours, Game Colour being the plate's own.
fp.execute("""
    __showPlate('nameplate4', { guid = 'Creature-0-1-2-3-12-0004', name = 'Guard', reaction = 5, friendly = true })
    __fp[4] = __fpBar()
    __fp[4]:SetStatusBarColor(0.1, 0.9, 0.1)
    SmoothAnimatedBars.AddBar(__fp[4], 'nameplate4', 'health', { name = 'FlareUI', level = 1 })
    __settings.plateHealthColor:SetValue('arcane'); __settings.plateFriendlyColor:SetValue('fire')
    __settings.externalColors:SetValue(true)
""")
run(fp, 0.5)
check(fp.eval("__ns.Bars.Liquid(__fp[2]).theme.fillA[1] == __ns.Bars.Theme('arcane').fillA[1]")
      and fp.eval("__ns.Bars.Liquid(__fp[4]).theme.fillA[1] == __ns.Bars.Theme('fire').fillA[1]"),
      "with Your Colours on Their Bars, an enemy's plate takes the enemy nameplates' colour, a friend's the friendly "
      "nameplates'")
fp.execute("__units.nameplate2.tapDenied = true")
run(fp, 0.5)
r, g, b = fp.eval("__tint(__fp[2])")
check(abs(r - g) < 0.1 and abs(g - b) < 0.1, f"and grey once another player tags the mob ({r:.2f}, {g:.2f}, {b:.2f})")
fp.execute("__settings.externalColors:SetValue(false)")
run(fp, 0.5)
r, g, b = fp.eval("__tint(__fp[2])")
check(r > 0.4 and g < 0.3, f"without Your Colours on Their Bars, the addon's own colour ({r:.2f}, {g:.2f}, {b:.2f})")
fp.execute("__units.nameplate2.tapDenied = nil; __settings.externalColors:SetValue(true)")
fp.execute("__settings.plateHealthColor:SetValue('game')")
run(fp, 0.5)
r, g, b = fp.eval("__tint(__fp[2])")
check(r > g and r > b, f"and Game Colour there is the plate's own red, not green health ({r:.2f}, {g:.2f}, {b:.2f})")
FIRE = "__ns.Bars.Theme('fire').fillA[1]"
fp.execute("__units.nameplate4.friendly = nil; __fire('NAME_PLATE_UNIT_ADDED', 'nameplate4')")
run(fp, 0.5)
took_enemy = fp.eval(f"__ns.Bars.Liquid(__fp[4]).theme.fillA[1] ~= {FIRE}")
fp.execute("__units.nameplate4.friendly = true")
fp.execute("SmoothAnimatedBars.AddBar(__fp[4], 'nameplate4', 'health', { name = 'FlareUI', level = 1 })")
run(fp, 0.5)
check(took_enemy and fp.eval(f"__ns.Bars.Liquid(__fp[4]).theme.fillA[1] == {FIRE}"),
      "a kept plate whose token goes to a mob of the other side takes that side's colour, by the plate event or handed "
      "over again with the same arguments (a review found it kept the old side's)")
# A bar handed over as a plate, then as the target (FlareUI before its pull request): the two markers share its raise.
fp.execute("""
    __settings.dots:SetValue(true)
    __aim(WOLF); __cast(172, 'Cast-4')
""")
run(fp, 1)
fp.execute("SmoothAnimatedBars.AddBar(__fp[2], 'target', 'health', { name = 'FlareUI', level = 1 })")
run(fp, 1)
check(fp.eval("(select(2, __ours(__fp[2]))).level") == 8 and fp.eval("(select(4, __ns.Marker.State()))[__fp[2]].clip.shown"),
      "a plate's bar handed over as the target: the target's marker on it, the liquid still over it (a review found the "
      "plate's marker going took the raise away)")
fp.execute("""
    __aim(nil); __settings.dots:SetValue(false)
    SmoothAnimatedBars.AddBar(__fp[2], 'nameplate2', 'health', { name = 'FlareUI', level = 1 })
""")
run(fp, 0.5)
# A hidden plate the addon keeps on a token another of its plates shows, handed over last: the shown one still stirs.
fp.execute("""
    __kept = __fpBar()
    SmoothAnimatedBars.AddBar(__kept, 'nameplate2', 'health', { name = 'FlareUI', level = 1 })
    __kept:Hide()
    SmoothAnimatedBars.AddBar(__fp[2], 'nameplate2', 'health', { name = 'FlareUI', level = 1 })
    SmoothAnimatedBars.AddBar(__kept, 'nameplate2', 'health', { name = 'FlareUI', level = 1 })
""")
run(fp, 0.5)
fp.execute("__ns.Bars.Liquid(__fp[2]).energy = 0; __fire('UNIT_HEALTH', 'nameplate2')")
run(fp, 0.05)
check(fp.eval("__ns.Bars.Liquid(__fp[2]).energy") > 0,
      "a hidden plate kept on the same token does not take the shown one's events (a review found it could)")
fp.execute("SmoothAnimatedBars.RemoveBar(__kept)")
fp.execute("__settings.externalColors:SetValue(false); __settings.plateHealthColor:SetValue('same'); "
           "__settings.plateFriendlyColor:SetValue('same')")
# At most 25 shown at once; plates the addon has hidden (kept for the next mob, as FlareUI keeps them) do not count.
fp.execute("""
    __crowd, __crowdTaken = {}, 0
    for i = 1, 26 do
        __crowd[i] = __fpBar()
        if SmoothAnimatedBars.AddBar(__crowd[i], 'nameplate' .. (10 + i), 'health') then __crowdTaken = __crowdTaken + 1 end
    end
""")
check(fp.eval("__crowdTaken") == 22, f"at most 25 plates showing ({fp.eval('__crowdTaken')} more taken beside 3)")
fp.execute("__crowd[1]:Hide(); __late = SmoothAnimatedBars.AddBar(__crowd[26], 'nameplate36', 'health')")
check(fp.eval("__late") is True, "a plate the addon hid frees a place")
fp.execute("SmoothAnimatedBars.AddBar(__crowd[1], 'nameplate40', 'health')")
check(fp.eval("SmoothAnimatedBars.HasBar(__crowd[1])"),
      "and a plate it kept is taken back on a new token, whatever the count (the addon caps its own)")
check(not any("Error in" in m or "Could not" in m for m in chat(fp)), "no errors")

# Loaded before us (no OptionalDeps): the call comes before our settings are there.
early = LuaRuntime(unpack_returned_tuples=True)
early.execute(open(os.path.join(HERE, "wowmock.lua"), encoding="utf-8").read())
early.execute(HELPERS)
early.execute("SmoothAnimatedBarsDB = { setupDone = true }")
early.globals().__ns = early.globals().__loadAddon(ADDON, "SmoothAnimatedBars")
early.execute("""
    __early = CreateFrame("StatusBar", nil, UIParent)
    __early.w, __early.h = 150, 20
    __early:SetMinMaxValues(0, __secret()); __early:SetValue(__secret())
    __earlyTaken = SmoothAnimatedBars.AddBar(__early, 'target', 'health')
    __earlyV = CreateFrame("StatusBar", nil, UIParent)
    __earlyV:SetOrientation('VERTICAL')
    __earlyVTaken = SmoothAnimatedBars.AddBar(__earlyV, 'target', 'health')
""")
early.execute("__fire('ADDON_LOADED', 'SmoothAnimatedBars'); __fire('PLAYER_ENTERING_WORLD', true, false)")
run(early, 0.5)
# Food, drink and heals on another addon's player bars: the heal marker on them too.
eh = session("{ setupDone = true }", "__player.class = 'MAGE'; __player.power = 0")
eh.execute("""
    __spells[433] = { 'Food', 'Restores 61 health over 18 sec. Must remain seated while eating.' }
    __spells[430] = { 'Drink', 'Restores 151 mana over 18 sec. Must remain seated while drinking.' }
    function __use(id, guid)
        __fire('UNIT_SPELLCAST_SENT', 'player', '', guid, id)
        __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', guid, id)
    end
    __uf = CreateFrame("Frame", nil, UIParent)
    function __ufBar(w, h)
        local b = CreateFrame("StatusBar", nil, __uf)
        b.w, b.h, b.level = w, h, 6
        b:SetStatusBarTexture(b:CreateTexture(nil, "ARTWORK"))
        b:SetMinMaxValues(0, __secret()); b:SetValue(__secret())
        return b
    end
    __ufHealth, __ufPower = __ufBar(180, 24), __ufBar(180, 12)
    SmoothAnimatedBars.AddBar(__ufHealth, 'player', 'health')
    SmoothAnimatedBars.AddBar(__ufPower, 'player', 'power')
    function __marker(bar) return (select(3, __ns.HealMarker.State()))[bar] end
""")
eh.execute("__use(433, 'Cast-1'); __use(430, 'Cast-2')")
run(eh, 1)
check(eh.eval("__marker(__ufHealth) ~= nil and __marker(__ufHealth).clip.shown")
      and eh.eval("__marker(__ufHealth).liquids[1].themeKey") == "honey"
      and eh.eval("__marker(__ufPower).clip.shown") and eh.eval("__marker(__ufPower).liquids[1].themeKey") == "nagrand",
      "another addon's player bars get food (Honey) ahead of the health and drink (Nagrand) ahead of the mana")
check(eh.eval("__marker(__ufHealth).clip.level") == 7 and eh.eval("(select(2, __ours(__ufHealth))).level") == 7,
      "the marker at the level of the bar's liquid, a level above the bar, under it by sublevels")
check(eh.eval(INFLOW + "(__ufHealth, __marker(__ufHealth).liquids[1].liquid)") > 0,
      "and pours into the bar's liquid")
check(eh.eval("issecretvalue(__marker(__ufPower).liquids[1].run.max)"),
      "the drink is measured against the player's real mana (secret), not the bar's range, which may be a percentage")
eh.execute("""
    __ufHealth:SetMinMaxValues(0, 100); __ufHealth:SetValue(50)  -- Frames Forever's bars hold a percentage
""")
run(eh, 0.3)
check(eh.eval("issecretvalue(__marker(__ufHealth).liquids[1].run.max)"),
      "and the food against the player's real health")
eh.execute("__ufHealth:SetStatusBarColor(__secret(0.2), __secret(0.8), __secret(0.2))")
run(eh, 0.5)
check(eh.eval("""(function()
    local s = __marker(__ufHealth).liquids[1].seam
    return s.mover.shown and issecretvalue(s.rows[1].vc[1]) and not s.fade.shown
end)()"""), "over a bar whose colour is secret, the seam takes that colour too, not the white under its tint")
eh.execute("__ufHealth:SetReverseFill(true)")
run(eh, 0.5)
check(not eh.eval("__marker(__ufHealth).clip.shown"), "a bar filling from the right (missing health) shows no marker")
eh.execute("__ufHealth:SetReverseFill(false)")
run(eh, 0.5)
check(eh.eval("__marker(__ufHealth).clip.shown"), "and shows it again filling from the left")
eh.execute("SmoothAnimatedBars.RemoveBar(__ufHealth)")
run(eh, 0.5)
check(not eh.eval("__marker(__ufHealth).clip.shown"), "a removed bar's marker goes with it")
check(eh.eval("""(function()
    __ns.ManaRule.Apply()
    __spellCosts[133] = { { type = 0, name = 'MANA', cost = 30 } }
    __use(133, 'Cast-3')
    return true
end)()"""), "a spell that costs mana")
run(eh, 1)
check(eh.eval("__ns.Bars.Liquid(__ufPower).steady") > 0, "starts the mana build-up on another addon's power bar")
check(not any("Error in" in m for m in chat(eh)), "no errors")

eh.execute("SmoothAnimatedBars.AddBar(__ufHealth, 'player', 'health'); SmoothAnimatedBars.AddBar(__ufHealth, 'player', 'power')")
run(eh, 0.3)
check(eh.eval("__marker(__ufHealth).name") == "mana",
      "a player bar added again as the other kind gets the marker of that kind")

# All our own bars off: the last other addon's bar removed stops the driver's unit events.
keys = ["playerHealth", "playerPower", "targetHealth", "targetPower", "petHealth", "petPower", "focusHealth",
        "focusPower", "totHealth", "totPower", "partyHealth", "partyPower", "prdHealth", "prdPower"]
quiet = session("{ setupDone = true, " + ", ".join(k + " = false" for k in keys) + " }")
quiet.execute("""
    __q = CreateFrame("StatusBar", nil, UIParent)
    __q.w, __q.h = 150, 20
    __q:SetStatusBarTexture(__q:CreateTexture(nil, "ARTWORK"))
    __q:SetMinMaxValues(0, __secret()); __q:SetValue(__secret())
    function __listening(e)
        for _, f in ipairs(__frames) do if f.events and f.events[e] then return true end end
        return false
    end
    SmoothAnimatedBars.AddBar(__q, 'target', 'health')
""")
run(quiet, 0.3)
on = quiet.eval("__listening('UNIT_MAXPOWER')") and quiet.eval("(select(2, __liquid(__q)))") > 0
quiet.execute("SmoothAnimatedBars.RemoveBar(__q)")
check(on and not quiet.eval("__listening('UNIT_MAXPOWER')"),
      "with only another addon's bar live, removing it stops the unit events")

check(early.eval("__earlyTaken") is True and early.eval("(select(2, __liquid(__early)))") > 0,
      "a bar handed over before our settings loaded gets the liquid once they have")
check(early.eval("__earlyVTaken") is False, "and a vertical one is declined then too")

print("== ClassicUI Forever (Adaptors/ClassicUIForever.lua)")
# Its unit frames as 0.58.0 builds them: the game's bars faded out, StatusBars of its own in frame.fcui.host.fcui (and
# tot.fcui.totHealth/totPower), and the pet's game bars kept, moved, with the game's mask taken off their fill.
CUIF = """
    function __cuifBar(parent, w, h)
        local b = CreateFrame("StatusBar", nil, parent)
        b.w, b.h, b.level = w, h, 4
        b:SetStatusBarTexture(b:CreateTexture(nil, "ARTWORK"))
        b:SetMinMaxValues(0, __secret()); b:SetValue(__secret())
        b:SetStatusBarColor(0, 1, 0)
        return b
    end
    function __cuifHost(frame, hw, hh, pw, ph)
        local host = CreateFrame("Frame", nil, frame)
        host.level = 3
        host.fcui = { health = __cuifBar(host, hw, hh), power = __cuifBar(host, pw, ph) }
        frame.fcui = { host = host }
        return host.fcui.health, host.fcui.power
    end
    function __cuifSkin()
        __cP, __cPp = __cuifHost(PlayerFrame, 119, 12, 119, 12)
        __cT, __cTp = __cuifHost(TargetFrame, 119, 12, 119, 12)
        PlayerFrame.PlayerFrameContent.PlayerFrameContentMain.HealthBarsContainer:SetAlpha(0)
        TargetFrame.healthbar:SetAlpha(0)
        local barHost = CreateFrame("Frame", nil, TargetFrameToT)
        TargetFrameToT.fcui = { barHost = barHost, totHealth = __cuifBar(barHost, 46, 7), totPower = __cuifBar(barHost, 46, 7) }
        __cTot = TargetFrameToT.fcui.totHealth
        local m = PartyFrame.MemberFrame1
        m:Show()
        __cM, __cMp = __cuifHost(m, 70, 10, 74, 7)
        PetFrame.fcui = { petArt = CreateFrame("Frame", nil, PetFrame) }
        PetFrameHealthBar:GetStatusBarTexture():RemoveMaskTexture(PetFrameHealthBarMask)
    end
"""
cu = session("{ setupDone = true, heals = false, dots = false, manaBuild = false }",
             "__addons.ClassicUIForever = true" + CUIF)
run(cu, 0.5)
_, _, _, pet_masked_before, _ = cu.eval("__liquid(PetFrameHealthBar)")
cu.execute("__cuifSkin()")
run(cu, 1.2)
for bar, what in [("__cP", "player health"), ("__cPp", "player power"), ("__cT", "target health"),
                  ("__cTot", "target of target health"), ("__cM", "party member health")]:
    n, shown, alpha, masked, free = cu.eval(f"__liquid({bar})")
    check(shown > 0 and alpha == 0 and masked == 0,
          f"its {what} bar, built after ours, gets the liquid, its fill hidden, no mask ({shown}/{n})")
check(cu.eval("""(function()
    local _, clip = __ours(__cP)
    return clip.useParentLevel == true and clip.points.TOPLEFT.y == 0
end)()"""), "at the bar's own level, under its art, motes kept in the bar")
check(cu.eval("(__ns.Bars.External(__cT))") == "target"
      and cu.eval("(__ns.Bars.External(__cTot))") == "targettarget"
      and cu.eval("(__ns.Bars.External(__cM))") == "party1", "each follows its frame's unit")
r, g, b = cu.eval("__tint(__cP)")
check(g > r and g > b, f"with Game Colour, the colour it gives its bar ({r:.2f}, {g:.2f}, {b:.2f})")
cu.execute("__settings.healthColor:SetValue('arcane')")
run(cu, 0.3)
r2, g2, b2 = cu.eval("__tint(__cP)")
check(cu.eval("__ns.Bars.Liquid(__cP).theme.fillA[1]") == cu.eval("__ns.Bars.Liquid(PlayerFrame.healthbar).theme.fillA[1]")
      and (r2, g2, b2) != (r, g, b), f"and the theme picked for our player frame's health ({r2:.2f}, {g2:.2f}, {b2:.2f})")
check(cu.eval("__ns.Bars.Sight(PlayerFrame.healthbar)") == "faded", "the game's bar under it is faded, so its liquid pauses")
_, _, _, pet_masked, _ = cu.eval("__liquid(PetFrameHealthBar)")
check(pet_masked_before > 0 and pet_masked == 0 and cu.eval("(select(2, __liquid(PetFrameHealthBar)))") > 0,
      f"the pet's moved bar keeps its liquid, no longer cut by the game's mask ({pet_masked_before} masked before)")
check(cu.eval("""(function()
    local _, clip = __ours(PetFrameHealthBar)
    local tl, br = clip.points.TOPLEFT, clip.points.BOTTOMRIGHT
    return tl.rel == PetFrameHealthBar and tl.x == 0 and tl.y == 0 and br.x == 0 and br.y == 0
end)()"""), "and cut by its clip frame at the bar's edges instead, as the mask did")
cu.execute("PartyFrame.MemberFrame1.unit = 'party3'")
run(cu, 1.2)
check(cu.eval("(__ns.Bars.External(__cM))") == "party3", "a party button given another member: the liquid follows")
cu.execute("PartyFrame.MemberFrame1.unit = 'player'")
run(cu, 1.2)
check(cu.eval("(__ns.Bars.External(__cM))") == "party3",
      "a member frame on the player (Edit Mode's preview) is not handed over as the player's bar")
cu.execute("PartyFrame.MemberFrame1.unit = 'party3'")
cu.execute("SmoothAnimatedBars.AddBar(__cT, 'target', 'health', { name = 'ClassicUI Forever' })")
run(cu, 1.2)
check(cu.eval("__ns.Bars.HandedBy(__cT)") == "addon",
      "once the addon hands a bar over itself, the adaptor leaves it to the addon's options")
cu.execute("SmoothAnimatedBars.RemoveBar(__cT)")
run(cu, 1.2)
check(not cu.eval("SmoothAnimatedBars.HasBar(__cT)") and cu.eval("__cT.fill.alpha") == 1,
      "and its RemoveBar holds: the adaptor does not take the bar back")

cu.execute("__settings.playerHealth:SetValue(false)")
run(cu, 0.2)
check(cu.eval("(select(2, __liquid(__cP)))") == 0 and cu.eval("__cP.fill.alpha") == 1
      and cu.eval("(select(2, __liquid(__cPp)))") > 0, "follows our player health setting: off, its own fill back")
cu.execute("__settings.playerHealth:SetValue(true); __settings.externalBars:SetValue(false)")
run(cu, 1.2)
check(cu.eval("(select(2, __liquid(__cP)))") > 0, "and not the Other Addons' Bars setting")
cu.execute("__ns.Core.SetEffect('playerHealth', 'lightning', false)")
run(cu, 0.2)
check(cu.eval("__ns.Bars.EffectOptions(__cP).lightning") is False and cu.eval("__ns.Bars.EffectOptions(__cT).lightning"),
      "with the player health bar's own effects")
cu.execute("__cP:GetParent():Hide()")
run(cu, 0.3)
check(cu.eval("__ns.Bars.Sight(__cP)") == "hidden", "a piece turned off (its bars hidden): paused there")
check(not any("Error" in m or "ClassicUI" in m for m in chat(cu)), "no errors")

plain = session("{ setupDone = true }", CUIF)
plain.execute("__cuifSkin()")
run(plain, 1.2)
check(not plain.eval("SmoothAnimatedBars.HasBar(__cP)") and plain.eval("(select(4, __liquid(PetFrameHealthBar)))") > 0,
      "without ClassicUI Forever loaded, nothing is looked for")
piece = session("{ setupDone = true }", "__addons.ClassicUIForeverStandaloneUnitFrames = true" + CUIF)
piece.execute("__cuifSkin()")
run(piece, 1.2)
check(piece.eval("SmoothAnimatedBars.HasBar(__cP)") and piece.eval("(select(2, __liquid(__cP)))") > 0,
      "its standalone unit frames piece is looked for too")

print("== EllesmereUI (Adaptors/EllesmereUI.lua)")
# Its frames as 10.2.5 builds them: global unit buttons with .Health and .Power, party buttons whose bars are in the
# module's own table for each (GetFFD), and nameplates by token in its nameplate module's table.
EUI = """
    function __euiBar(parent, w, h, level, r, g, b)
        local bar = CreateFrame("StatusBar", nil, parent)
        bar.w, bar.h, bar.level = w, h, level
        bar:SetStatusBarTexture(bar:CreateTexture(nil, "ARTWORK"))
        bar:SetMinMaxValues(0, __secret()); bar:SetValue(__secret())
        bar:SetStatusBarColor(r, g, b)
        return bar
    end
    function __euiFrame(name, unit)
        local f = CreateFrame("Button", name, UIParent)
        _G[name] = f
        f._euiUnit, f._euiBaseUnit = unit, unit
        f.Health, f.Power = __euiBar(f, 181, 46, 5, 0.9, 0.5, 0.7), __euiBar(f, 181, 6, 7, 0, 0.5, 1)
        return f
    end
    function __euiBuild()
        __eP, __eT = __euiFrame("EllesmereUIUnitFrames_Player", "player"), __euiFrame("EllesmereUIUnitFrames_Target", "target")
        __eF, __ePet = __euiFrame("EllesmereUIUnitFrames_Focus", "focus"), __euiFrame("EllesmereUIUnitFrames_Pet", "pet")
        __eTot = __euiFrame("EllesmereUIUnitFrames_TargetTarget", "targettarget")
    end
    -- As its raid module: the buttons, and a weak table with each one's bars.
    __euiData = {}
    function __euiButton(unit)
        local b = CreateFrame("Button", nil, UIParent)
        b.attributes = { unit = unit }
        function b:GetAttribute(k) return self.attributes[k] end
        __euiData[b] = { health = __euiBar(b, 125, 59, 5, 0.2, 0.7, 0.9), power = __euiBar(b, 125, 4, 6, 0, 0.5, 1) }
        __euiData[b].power:Hide()
        return b
    end
    EllesmereUI = { _ModuleNS = { EllesmereUIRaidFrames = {
        GetFFD = function(b) return __euiData[b] end, _partyAllButtons = {} } } }
    EllesmereNameplates_NS = { plates = {}, friendlyPlates = {} }
    function __euiPlate(side, token)
        local p = CreateFrame("Frame", nil, UIParent)
        p.health = __euiBar(p, 150, 17, 10, 0.8, 0.2, 0.2)
        EllesmereNameplates_NS[side][token] = p
        return p
    end
"""
EUI_ON = "__addons.EllesmereUIUnitFrames = true; __addons.EllesmereUIRaidFrames = true; __addons.EllesmereUINameplates = true"
eu = session("{ setupDone = true, heals = false, dots = false, manaBuild = false }", EUI_ON + EUI)
eu.execute("__euiBuild()")
run(eu, 1.2)
for bar, what in [("__eP.Health", "player health"), ("__eP.Power", "player power"), ("__eT.Health", "target health"),
                  ("__eF.Health", "focus health"), ("__ePet.Health", "pet health"), ("__eTot.Health", "target of target health")]:
    n, shown, alpha, masked, free = eu.eval(f"__liquid({bar})")
    check(shown > 0 and alpha == 0 and free == 0, f"its {what} gets the liquid, its fill hidden ({shown}/{n})")
# It paints on the bar's own frame level (its background, a dispel's colour, the mouseover highlight) and one above
# (shields), so the liquid is between the background and the rest: the bar's level, BORDER, cut by a mask of ours.
LAYERED = """(function(bar)
    local _, clip, mover = __ours(bar)
    for _, r in ipairs(__regions) do
        if r.parent == mover and r.kind == "Texture" then
            if not (r.layer == "BORDER" and r.sub >= 3 or r.layer == "ARTWORK" and r.sub <= -6) then return false end
            local square = false
            for _, m in ipairs(r.masks or {}) do
                if m.file:find("Square$") and m.points.TOPLEFT.rel == bar or m.allPoints == bar then square = true end
            end
            if not square then return false end
        end
    end
    return not clip.clipsChildren, clip.useParentLevel and true or false, clip:GetFrameLevel()
end)"""
for bar in ("__eP.Health", "__eP.Power", "__eF.Health"):
    ok, parent, level = eu.eval(f"{LAYERED}({bar})") or (False, False, 0)
    check(ok and parent and level == eu.eval(f"{bar}.level"),
          f"{bar[2:]}: at the bar's own level, over its background and under what it paints on the bar, motes too")
r, g, b = eu.eval("__tint(__eP.Health)")
check(r > b > g, f"with Game Colour, the colour it gives its bar ({r:.2f}, {g:.2f}, {b:.2f})")
eu.execute("__settings.healthColor:SetValue('arcane')")
run(eu, 0.3)
check(eu.eval("__ns.Bars.Liquid(__eP.Health).theme.fillA[1]") == eu.eval("__ns.Bars.Liquid(PlayerFrame.healthbar).theme.fillA[1]"),
      "and the theme picked for our player frame's health")
eu.execute("__settings.playerHealth:SetValue(false)")
run(eu, 1.2)
check(eu.eval("(select(2, __liquid(__eP.Health)))") == 0 and eu.eval("__eP.Health.fill.alpha") == 1
      and eu.eval("(select(2, __liquid(__eP.Power)))") > 0, "off with our player health setting, its own fill back")
eu.execute("__settings.playerHealth:SetValue(true); __eP._euiUnit = 'vehicle'")
run(eu, 1.2)
check(eu.eval("(__ns.Bars.External(__eP.Health))") == "vehicle", "in a vehicle the player's bars follow it")
eu.execute("__eP._euiUnit = 'player'")
# A stock style's rounded mask cuts the liquid too, but not on a small frame it draws mirrored.
st = session("{ setupDone = true, heals = false }", EUI_ON + EUI)
st.execute("""__euiBuild()
    __mask = __eP.Health:CreateMaskTexture(); __eP.Health._blizzMask = __mask
    __eTot.Health._blizzMask = __eTot.Health:CreateMaskTexture(); __eTot._blizzMirror = true""")
run(st, 1.2)
ROUNDED = """(function(bar)
    local _, _, mover = __ours(bar)
    local n = 0
    for _, r in ipairs(__regions) do
        if r.parent == mover then for _, m in ipairs(r.masks or {}) do if m == bar._blizzMask then n = n + 1 end end end
    end
    return n
end)"""
masked = st.eval(f"{ROUNDED}(__eP.Health)")
check(masked > 0 and st.eval(f"{ROUNDED}(__eTot.Health)") == 0,
      f"in its stock styles the bar's rounded mask cuts the liquid, one drawn mirrored has none ({masked})")
# The markers on a layered bar: the player's heals laid out as on a raid-style frame, at the bar's level; the DoT marker,
# whose frames clip, a level up with the liquid over it.
lm = session("{ setupDone = true, manaBuild = false, dots = true }", EUI_ON + EUI + """
    __spells[433] = { 'Food', 'Restores 61 health over 18 sec. Must remain seated while eating.' }
    __spells[172] = { 'Corruption', 'Corrupts the target, causing 90 Shadow damage over 18 sec.' }
    function __cast(id, guid)
        __fire('UNIT_SPELLCAST_SENT', 'player', __target and __target.name or '', guid, id)
        __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', guid, id)
    end
""")
lm.execute("""__euiBuild()
    __eP.Health._blizzMask = __eP.Health:CreateMaskTexture() -- a stock style's shape
    __target = { guid = 'Creature-0-1-2-3-299-0001', name = 'Mottled Boar' }
    __fire('PLAYER_TARGET_CHANGED')""")
run(lm, 1.3)
lm.execute("__cast(433, 'Cast-1')")
run(lm, 1)
check(lm.eval("""(function()
    local m = (select(3, __ns.HealMarker.State()))[__eP.Health]
    if not m or not m.clip.shown or m.clip.clipsChildren or not m.clip.useParentLevel or #m.liquids ~= 1 then return false end
    for _, t in ipairs(m.liquids[1].liquid.textures) do
        if not (t.layer == "BACKGROUND" and t.sub >= 3 or t.layer == "ARTWORK" and t.sub <= -7) then return false end
        local shaped = false
        for _, k in ipairs(t.masks) do shaped = shaped or k == __eP.Health._blizzMask end
        if not shaped then return false end
    end
    return true
end)()"""), "food on its player bar: at the bar's level, over its background and under the health liquid, in the bar's shape")
lm.execute("__cast(172, 'Cast-2')")
run(lm, 1)
# Every texture of a marker's liquid on a layered bar: in our layers, in its own band under the health's, cut to the bar.
BANDS = """(function(m, bar)
    if not m or not m.clip.shown or not m.clip.useParentLevel or m.clip.clipsChildren then return "marker" end
    local clip = __ns.Bars.Mover(bar).parent
    if not clip.useParentLevel or clip.clipsChildren then return "liquid" end
    for i, d in ipairs(m.liquids) do
        if d.pool.clipsChildren then return "pool" end
        local motes = {}
        for _, mote in ipairs(d.liquid.motes) do motes[mote.tex] = true end
        for _, t in ipairs(d.liquid.textures) do
            local layer, lo = "BACKGROUND", 3 -- the first in a layer of its own, a second in the health's, below it
            if i == 2 then layer, lo = "BORDER", -2 end
            if d.liquid.drawLayers[t][1] == "OVERLAY" then
                if t.layer ~= "ARTWORK" or t.sub > -7 then return "motes" end
            elseif t.layer ~= layer or t.sub < lo or t.sub > lo + 4 then
                return "band " .. i .. " " .. t.layer .. t.sub
            end
            local onBar, onPool = false, false
            for _, k in ipairs(t.masks or {}) do
                if k.file:find("Square$") then
                    onBar = onBar or k.points.TOPLEFT.rel == bar
                    onPool = onPool or k.points.TOPLEFT.rel == d.pool
                end
            end
            if not onBar or onPool == (motes[t] or false) then return "masks" end
        end
    end
    return "ok"
end)"""
check(lm.eval(BANDS + "((select(4, __ns.Marker.State()))[__eT.Health], __eT.Health)") == "ok",
      "a DoT on its target: the marker at the bar's level too, in layers under the health liquid, cut to the bar")
check(lm.eval("""(function()
    local a = __ns.Bars.Mover(__eT.Health).points.TOPRIGHT
    return a.rel == (select(4, __ns.Marker.State()))[__eT.Health].endFill and a.relPoint == "TOPLEFT"
end)()"""), "the health's liquid ending where the health will end, the DoTs past it")
check(not any("Error" in m for m in chat(lm)), "no errors")
# Rage's fury is drawn over the liquid in a frame of its own: cut to the bar too, sparks and all.
fu = session("{ setupDone = true, heals = false, dots = false }", EUI_ON + EUI + "\n__player.power = 1")
fu.execute("__euiBuild()")
run(fu, 1.3)
check(fu.eval("""(function()
    local f = __ns.Bars.FuryLiquid(__eP.Power)
    if not f then return false end
    for _, t in ipairs(f.textures) do
        if not (t.masks and t.masks[1] and t.masks[1].file:find("Square$")) then return false end
    end
    return #f.textures > 0
end)()"""), "rage on its player's power bar: the fury cut to the bar, sparks too, as no frame clips it")
# Party buttons: each follows its header's member, the power bar only while its module shows it.
eu.execute("""
    __units.party1 = { isOtherPlayer = true, class = 'MAGE', name = 'Alys' }
    __units.party2 = { isOtherPlayer = true, class = 'WARRIOR', name = 'Borin' }
    __eM, __eEmpty = __euiButton('party1'), __euiButton(nil)
    __eEmpty:Hide()
    local all = EllesmereUI._ModuleNS.EllesmereUIRaidFrames._partyAllButtons
    all[1], all[2] = __eM, __eEmpty""")
run(eu, 1.2)
check(eu.eval("(select(2, __liquid(__euiData[__eM].health)))") > 0
      and eu.eval("(__ns.Bars.External(__euiData[__eM].health))") == "party1"
      and not eu.eval("SmoothAnimatedBars.HasBar(__euiData[__eM].power)")
      and not eu.eval("SmoothAnimatedBars.HasBar(__euiData[__eEmpty].health)"),
      "a party member's health gets it; a power bar it hides and a button with nobody are left alone")
eu.execute("__eM.attributes.unit = 'party2'; __euiData[__eM].power:Show()")
run(eu, 1.2)
check(eu.eval("(__ns.Bars.External(__euiData[__eM].health))") == "party2"
      and eu.eval("(select(2, __liquid(__euiData[__eM].power)))") > 0, "given another member it follows, its power too once shown")
eu.execute("__settings.partyHealth:SetValue(false)")
run(eu, 0.3)
check(eu.eval("(select(2, __liquid(__euiData[__eM].health)))") == 0, "off with our party health setting")
# IsVisible can come back secret. The mock lets a truth test on one through, so the helper is asked for what it returns:
# a plain true, for a secret true or false alike.
sv = session("{ setupDone = true, heals = false }", EUI_ON + EUI)
sv.execute("""__euiBuild()
    __units.party1 = { isOtherPlayer = true, class = 'MAGE', name = 'Alys' }
    __eM = __euiButton('party1'); EllesmereUI._ModuleNS.EllesmereUIRaidFrames._partyAllButtons[1] = __eM
    local d = __euiData[__eM]
    function __eM:IsVisible() return __secret(true) end
    function d.power:IsVisible() return __secret(true) end""")
run(sv, 1.2)
check(sv.eval("__ns.Adaptors.Shown(__eM) == true and __ns.Adaptors.Shown({ IsVisible = function() return false end }) == false")
      and sv.eval("SmoothAnimatedBars.HasBar(__euiData[__eM].health)") and sv.eval("SmoothAnimatedBars.HasBar(__euiData[__eM].power)"),
      "a secret answer to whether they show is taken as shown")
# One look failing does not stop the others.
sv.execute("""EllesmereUI._ModuleNS.EllesmereUIRaidFrames.GetFFD = function() error('gone') end
    __settings.plateHealth:SetValue(true)
    __units.nameplate1 = { reaction = 2 }; __e1 = __euiPlate('plates', 'nameplate1')""")
run(sv, 2.4)
check(sv.eval("SmoothAnimatedBars.HasBar(__e1.health)") and sum("gone" in m for m in chat(sv)) == 1,
      "its party's look failing is said once, and its plates still get it")
# Nameplates: only with our nameplates on, at once for a new one, each side with its own setting.
eu.execute("__units.nameplate1 = { reaction = 2 }; __e1 = __euiPlate('plates', 'nameplate1')")
run(eu, 1.2)
check(not eu.eval("SmoothAnimatedBars.HasBar(__e1.health)"), "nameplates off: its plates are not touched, no liquid built")
eu.execute("__settings.plateHealth:SetValue(true)")
run(eu, 1.2)
check(eu.eval("(select(2, __liquid(__e1.health)))") > 0, "Enemy Nameplates on: its enemy plates get it")
eu.execute("""__units.nameplate2 = { reaction = 2 }; __e2 = __euiPlate('plates', 'nameplate2')
    __units.nameplate3 = { friendly = true, reaction = 5 }; __e3 = __euiPlate('friendlyPlates', 'nameplate3')
    __fire('NAME_PLATE_UNIT_ADDED', 'nameplate2')""")
run(eu, 0.1)
check(eu.eval("(select(2, __liquid(__e2.health)))") > 0 and not eu.eval("SmoothAnimatedBars.HasBar(__e3.health)"),
      "one that appears gets it at once, not at the next look")
eu.execute("__settings.plateFriendly:SetValue(true)")
run(eu, 1.2)
check(not eu.eval("SmoothAnimatedBars.HasBar(__e3.health)"),
      "a friend's is left alone, whose health text is on the bar itself")
eu.execute("EllesmereNameplates_NS.plates.nameplate1 = nil; EllesmereNameplates_NS.plates.nameplate7 = __e1; __units.nameplate7 = { reaction = 2 }")
run(eu, 1.2)
check(eu.eval("(__ns.Bars.External(__e1.health))") == "nameplate7", "a plate reused for another mob follows its token")
# Reported by a player: with a theme picked, a mob another player tagged did not turn grey on its plates.
tg = session("{ setupDone = true, heals = false, dots = false, plateHealth = true }", EUI_ON + EUI)
tg.execute("""__euiBuild()
    __units.nameplate1 = { reaction = 2 }; __e1 = __euiPlate('plates', 'nameplate1')
    __target = { guid = 'Creature-0-1-2-3-299-0001', name = 'Mottled Boar', reaction = 2 }
    __fire('PLAYER_TARGET_CHANGED')
    __units.focus = { reaction = 2 }
    __settings.healthColor:SetValue('arcane')""")
run(tg, 1.3)


def is_grey(lua, bar):
    r, g, b = lua.eval(f"__tint({bar})")
    return abs(r - g) < 0.1 and abs(g - b) < 0.1


TAGGED = ["__e1.health", "__eT.Health", "__eF.Health"]
check(not any(is_grey(tg, b) for b in TAGGED), "a theme picked: its plate, target and focus in the theme")
tg.execute("""__units.nameplate1.tapDenied, __target.tapDenied, __units.focus.tapDenied = true, true, true""")
run(tg, 0.5)
check(all(is_grey(tg, b) for b in TAGGED), "tagged by another player: all three grey over the theme")
check(not is_grey(tg, "__eP.Health"), "the player's own keeps the theme")
tg.execute("__settings.plateTapped:SetValue(false)")
run(tg, 0.5)
check(not is_grey(tg, "__e1.health") and is_grey(tg, "__eT.Health"),
      "Grey When Tagged by Others off for nameplates: the theme stays there alone")
tg.execute("__settings.plateTapped:SetValue(true); __settings.targetTapped:SetValue(false)")
run(tg, 0.5)
check(is_grey(tg, "__e1.health") and not is_grey(tg, "__eT.Health") and not is_grey(tg, "__eF.Health"),
      "and off for the target: its frames keep the theme")
tg.execute("""__settings.targetTapped:SetValue(true); __settings.healthColor:SetValue('game')
    __e1.health:SetStatusBarColor(0.2, 0.8, 0.9)""")
run(tg, 0.5)
check(not is_grey(tg, "__e1.health"), "on Game Colour the plate keeps the colour EllesmereUI gives a tagged mob")
tg.execute("__settings.healthColor:SetValue('arcane'); __units.nameplate1.tapDenied = nil")
run(tg, 0.5)
check(not is_grey(tg, "__e1.health") and not any("Error" in m for m in chat(tg)), "no longer tagged: the theme back")
# The game's own plate stays under its (hidden by it): no second liquid for the mob there, whichever came first.
cv = session("{ setupDone = true, heals = false, dots = false, plateHealth = true, plateFriendly = true, plateDots = true }", EUI_ON + EUI + """
    __spells[172] = { 'Corruption', 'Corrupts the target, causing 90 Shadow damage over 18 sec.' }
    function __cast(id, guid)
        __fire('UNIT_SPELLCAST_SENT', 'player', __target and __target.name or '', guid, id)
        __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', guid, id)
    end
    function __pbar(token) return __plates[token].UnitFrame.HealthBarsContainer.healthBar end
    function __built(token) return __ns.Bars.Liquid(__pbar(token)) ~= nil end
    function __lit(token) return (__ns.Bars.IsLive(__pbar(token))) and true or false end
""")
cv.execute("""__euiBuild()
    BOAR = { guid = 'Creature-0-1-2-3-299-0001', name = 'Mottled Boar', reaction = 2 }
    __showPlate('nameplate1', BOAR); __e1 = __euiPlate('plates', 'nameplate1')""")
run(cv, 0.5)
check(cv.eval("SmoothAnimatedBars.HasBar(__e1.health)") and not cv.eval("__lit('nameplate1')"),
      "its plate handed over after the game's took the liquid: the game's lets go")
cv.execute("""local fire = __fire -- it hides the game's plate as the game sets it up, before the event reaches us
    __fire = function(event, token)
        if event == 'NAME_PLATE_UNIT_ADDED' then __plates[token].UnitFrame.HealthBarsContainer:Hide() end
        return fire(event, token)
    end
    __showPlate('nameplate2', { guid = 'Creature-0-1-2-3-525-0002', name = 'Prowler', reaction = 2 })
    __fire = fire; __e2 = __euiPlate('plates', 'nameplate2')
    __showPlate('nameplate3', { reaction = 5, friendly = true })""")
run(cv, 2.5)
check(cv.eval("SmoothAnimatedBars.HasBar(__e2.health)") and not cv.eval("__built('nameplate2')"),
      "the game's hidden before that: nothing is built on it")
check(cv.eval("__lit('nameplate3')"), "a friend's, which it leaves to the game, still gets the liquid")
cv.execute("__target = BOAR; __fire('PLAYER_TARGET_CHANGED'); __cast(172, 'Cast-1')")
run(cv, 1)
check(cv.eval(BANDS + "((select(3, __ns.Marker.State()))[__e1.health], __e1.health)") == "ok",
      "a DoT on its plate: in layers under the health liquid, as on its target frame")
cv.execute("SmoothAnimatedBars.RemoveBar(__e1.health); __e1.health:Hide(); EllesmereNameplates_NS.plates.nameplate1 = nil")
run(cv, 0.5)
check(cv.eval("__lit('nameplate1')"), "its plate gone and the game's shown again: the liquid back on the game's")
check(not any("Error" in m for m in chat(cv)), "no errors")
# Fields that are gone or changed: nothing found, nothing said.
eu.execute("""EllesmereUI._ModuleNS = 5; EllesmereNameplates_NS = nil; EllesmereUIUnitFrames_Pet.Health = 'gone'
    EllesmereUIUnitFrames_Focus = nil""")
run(eu, 1.2)
check(not any("Error" in m or "EllesmereUI" in m for m in chat(eu)), "no errors, also with its fields gone")
off = session("{ setupDone = true }", EUI)
off.execute("__euiBuild()")
run(off, 1.2)
check(not off.eval("SmoothAnimatedBars.HasBar(__eP.Health)"), "without EllesmereUI loaded, nothing is looked for")

print("== animation speed and wave intensity")
sp = session("{ setupDone = true }")
run(sp, 0.5)
sp.execute("""
    __lp = __ns.Bars.Liquid(PlayerFrame.healthbar)
    __lt = __ns.Bars.Liquid(TargetFrame.healthbar)
    -- How far the liquid's clock moves in 0.1 s of real time, and its front offsets after a splash.
    function __tick(l) local t = l.t; l:Update(0.1, l.edge); return l.t - t end
    function __fronts(l) local out = {}; for i = 1, l.n do out[i] = l:FrontOffset(i) end; return out end
""")
check(sp.eval("__lp.opts.speed") == 1 and sp.eval("__lp.opts.intensity") == 1, "both at 100% by default")
check(abs(sp.eval("__tick(__lp)") - 0.1) < 1e-9, "at 100% the liquid's clock keeps real time")
sp.execute("__settings.animationSpeed:SetValue(200)")
check(sp.eval("__lp.opts.speed") == 2 and abs(sp.eval("__tick(__lp)") - 0.2) < 1e-9,
      "Animation Speed 200%: the liquid runs twice as fast")
sp.execute("__settings.animationSpeed:SetValue(50)")
check(abs(sp.eval("__tick(__lp)") - 0.05) < 1e-9, "and 50% half as fast")
sp.execute("__lp:Splash(1, 20, 40); __lp:Update(0.05, __lp.edge)")
sp.execute("__settings.waveIntensity:SetValue(100); __one = __fronts(__lp)")
sp.execute("__settings.waveIntensity:SetValue(200); __two = __fronts(__lp)")
sp.execute("__settings.waveIntensity:SetValue(0); __none = __fronts(__lp)")
n = sp.eval("__lp.n")
one = [sp.eval(f"__one[{i}]") for i in range(1, n + 1)]
two = [sp.eval(f"__two[{i}]") for i in range(1, n + 1)]
none = [sp.eval(f"__none[{i}]") for i in range(1, n + 1)]
check(max(abs(v) for v in one) > 0.5 and all(abs(b - 2 * a) < 1e-9 for a, b in zip(one, two)),
      f"Wave Intensity 200%: the front's waves twice as far ({max(abs(v) for v in one):.2f} px at 100%)")
check(all(v == 0 for v in none), "Wave Intensity 0%: a flat front")
sp.execute("__settings.waveIntensity:SetValue(100); __settings.animationSpeed:SetValue(100)")
sp.execute("__ns.Core.SetEffect('playerHealth', 'waveIntensity', 50)")
check(sp.eval("__lp.opts.intensity") == 0.5 and sp.eval("__lt.opts.intensity") == 1,
      "a bar's own Wave Intensity, the others on the global one")
sp.execute("__ns.Core.SetUseGlobal(false); __ns.Core.SetUseGlobal(true)")
check(sp.eval("__ns.Core.db.effects.playerHealth.waveIntensity") == 50 and sp.eval("__lp.opts.intensity") == 0.5,
      "and kept through a profile change (a review found the levels dropped by the settings' clean-up)")
# The fury follows the bar's front: at 0% its own tremble is still, as its body's cut expects.
sp.execute("""__ns.Core.SetEffect('playerHealth', 'waveIntensity', 0)
    __f = __ns.Liquid.New(CreateFrame('Frame', nil, UIParent), 100, 20, __lp.theme, __lp.opts, __lp.n)
    __f:Follow(__lp, 1.25); __f.t = 3.1""")
check(all(abs(sp.eval(f"__f:FrontOffset({i})")) < 1e-9 for i in range(1, sp.eval("__lp.n") + 1)),
      "Wave Intensity 0%: a follower's (the fury's) tremble is still too")
sp.execute("__ns.Core.SetEffect('playerHealth', 'waveIntensity', 50)")
lv = session("{ setupDone = true, global = { effects = { playerHealth = { waveIntensity = 50, animationSpeed = 'fast' },"
             " targetHealth = { waveIntensity = 900 } } } }")
run(lv, 0.5)
check(lv.eval("__ns.Bars.Liquid(PlayerFrame.healthbar).opts.intensity") == 0.5
      and lv.eval("__ns.Core.db.effects.playerHealth.animationSpeed") is None
      and lv.eval("__ns.Bars.Liquid(TargetFrame.healthbar).opts.intensity") == 2,
      "a bar's own levels are kept at login, a saved one that is no number dropped, one out of range held to it")
sp.execute("__ns.Core.ClearEffects('playerHealth'); __ns.Core.db.animationSpeed = 5000; __ns.Bars.ApplyOptions()")
check(sp.eval("__lp.opts.speed") == 2, "a saved speed out of range is held to the slider's (200%)")
sp.execute("__ns.Core.db.animationSpeed = 100; __ns.Bars.ApplyOptions()")
sp.execute("SlashCmdList.SMOOTHANIMATEDBARS('')")
run(sp, 0.3)
check(not any("Error" in m for m in chat(sp)), "no errors")

print("== the player's cast bar (CastBar.lua)")
cb = session()
cb.execute("""
    __cb = PlayerCastingBarFrame
    function __b() return __ns.Bars.stateOf[__cb] end
    function __theme() return __b().liquid.theme.name end
""")
run(cb, 0.2)
check(cb.eval("__b() ~= nil and __b().live") and not cb.eval("__b().clip.clipsChildren")
      and cb.eval("__b().mask ~= nil and __b().mask.file:find('Square') ~= nil"),
      "the player's cast bar gets a liquid, cut by a square mask of ours, not a clipping frame")
check(cb.eval("__b().liquid.body.layer") == "BORDER" and cb.eval("__cb.Border.layer") == "ARTWORK"
      and cb.eval("__b().clip.useParentLevel"),
      "drawn at the bar's level in its BORDER layer: under the game's border, spark, flash and text")
check(cb.eval("__b().asleep") is True and not cb.eval("__cb.shown"), "no cast: the bar hidden, its liquid asleep")
cb.execute("__g = __cast('cast', 1.5)")
run(cb, 0.05)
check(cb.eval("__cb.fill.alpha") == 0 and cb.eval("__cb.fill.atlas") == "ui-castingbar-filling-standard",
      "a cast: the game's fill, swapped and at full alpha again, hidden under the liquid")
check(cb.eval("__theme()") == "Spellfire", "a cast in gold (Spellfire)")
same = True
for _ in range(20):
    run(cb, 1 / 60)
    same = same and cb.eval("__b().proxy.value == __cb.value and __b().proxy.interpolation == nil")
check(same, "fed every frame, unsmoothed: the liquid's front where the game's spark is")
# Its particles build up as the cast nears its end, and never show left of the bar.
check(cb.eval("__b().moteMask ~= nil and __b().liquid.motes[1].tex.masks ~= nil") and cb.eval(
      "(function() for _, m in ipairs(__b().liquid.motes[1].tex.masks) do if m == __b().moteMask then return true end end"
      " return false end)()"), "its motes cut by a mask of their own, from the bar's left edge")
early = cb.eval("__b().liquid.ambientGain")
e0 = cb.eval("__b().liquid.energy")
cb.execute("__fire('UNIT_SPELLCAST_SUCCEEDED', 'player', 'Cast-other', 2)")
check(cb.eval("__b().liquid.energy") == e0, "an instant spell during the cast: no splash")
run(cb, 1.0)
late = cb.eval("__b().liquid.ambientGain")
check(early < 0.1 and late > 0.6 and late <= 1, f"its particles build up through the cast ({early:.2f}, then {late:.2f})")
run(cb, 0.5)
cb.execute("__castEnd('done', __g)")
check(cb.eval("__b().liquid.energy") > e0 + 0.5 and cb.eval("__cb.fill.atlas") == "ui-castingbar-full-standard",
      "its completion: a splash off the front")
run(cb, 0.05)
check(cb.eval("__cb.fill.alpha") == 0, "the game's full art swapped in, hidden too")
run(cb, 1)
check(not cb.eval("__cb.shown") and cb.eval("__b().asleep") is True, "faded out and hidden: the liquid asleep again")
cb.execute("__g = __cast('channel', 2)")
run(cb, 0.1)
check(cb.eval("__theme()") == "Emerald" and cb.eval("__cb.shown"), "a channel in green (Emerald)")
check(cb.eval("__b().liquid.ambientGain") < 0.1, "a channel's build up too as it runs out: little at its start")
cb.execute("__castEnd('channel interrupted', __g)")
check(cb.eval("__theme()") == "Crimson", "a channel interrupted: red (Crimson)")
run(cb, 1)
cb.execute("__g = __cast('cast', 2)")
run(cb, 0.3)
check(cb.eval("__theme()") == "Spellfire", "the next cast: gold again")
cb.execute("__castEnd('interrupted', __g)")
check(cb.eval("__theme()") == "Crimson" and cb.eval("__ns.CastBar.BY_UNIT.player.going") is None, "a cast interrupted: red")
check(cb.eval("__b().liquid.cloudDark.u == 0 and __b().liquid.cloudDark.v == 0 and __b().liquid.cloudLight.v == 0"),
      "its still cracks drawn from their top, not where Spellfire's clouds had drifted to")
run(cb, 1)
check(cb.eval("__theme()") == "Crimson", "red while the game's bar holds and fades")
run(cb, 2)
check(cb.eval("__theme()") == "Spellfire", "gold again once faded (Edit Mode shows the bar with no cast going)")
cb.execute("__fire('UNIT_SPELLCAST_FAILED', 'player', 'Cast-x', 3); __g = __cast('cast', 1)")
run(cb, 0.1)
cb.execute("__fire('UNIT_SPELLCAST_FAILED', 'player', 'Cast-y', 4)")
check(cb.eval("__theme()") == "Spellfire" and cb.eval("__ns.CastBar.BY_UNIT.player.going") == "cast",
      "another spell pressed during a cast fails with its own GUID: the cast goes on, gold (the game's castID check)")
e0 = cb.eval("__b().liquid.energy")
cb.execute("__fire('UNIT_SPELLCAST_SUCCEEDED', 'player', __g, 1)")
check(cb.eval("__b().liquid.energy") > e0, "and its completion still splashes")
cb.execute("__fire('UNIT_SPELLCAST_STOP', 'player', __g, 1)")
run(cb, 3)
cb.execute("__g = __cast('cast', 1)")
run(cb, 0.1)
cb.execute("__fire('UNIT_SPELLCAST_FAILED', 'player', __g, 4)")
check(cb.eval("__theme()") == "Crimson", "a failure of the cast going: red")
run(cb, 3)
cb.execute("__g = __cast('channel', 2)")
run(cb, 0.1)
cb.execute("__fire('UNIT_SPELLCAST_FAILED', 'player', 'Cast-z9', 4); __fire('UNIT_SPELLCAST_INTERRUPTED', 'player', 'Cast-z9', 4)")
check(cb.eval("__theme()") == "Emerald", "a spell failing during a channel: the channel stays green")
cb.execute("__castEnd('channel done', __g)")
run(cb, 3)
# Two interrupts close together: only the second's timer clears its red.
cb.execute("__g = __cast('cast', 2)")
run(cb, 0.1)
cb.execute("__castEnd('interrupted', __g)")
run(cb, 1.0)
cb.execute("__g = __cast('cast', 2)")
run(cb, 0.8)
cb.execute("__castEnd('interrupted', __g)")
run(cb, 0.8)
check(cb.eval("__theme()") == "Crimson", "a second interrupt soon after the first: red until its own timer, not the first's")
run(cb, 2)
check(cb.eval("__theme()") == "Spellfire", "then gold again")
cb.execute("__g = __cast('cast', 1); __fire('UNIT_SPELLCAST_FAILED', 'player', __g, 4)")
check(cb.eval("__theme()") == "Crimson", "a failure during a cast: red")
run(cb, 3)
# The client may send a cast's stop just before its success or interrupt (Dots.lua and Heals.lua allow for it): either
# way round, it lands with its splash, or turns red.
cb.execute("__g = __cast('cast', 1)")
run(cb, 0.3)
e0 = cb.eval("__b().liquid.energy")
cb.execute("__fire('UNIT_SPELLCAST_STOP', 'player', __g, 1); __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', __g, 1)")
check(cb.eval("__b().liquid.energy") > e0 and cb.eval("__theme()") == "Spellfire",
      "its stop before its success: the landing splash all the same")
run(cb, 3)
cb.execute("__g = __cast('cast', 1)")
run(cb, 0.3)
cb.execute("__fire('UNIT_SPELLCAST_STOP', 'player', __g, 1); __fire('UNIT_SPELLCAST_INTERRUPTED', 'player', __g, 1)")
check(cb.eval("__theme()") == "Spellfire",
      "an interrupt after its stop: gold, as the game's bar, which is no longer casting and ignores it")
run(cb, 3)
cb.execute("__g = __cast('cast', 1)")
run(cb, 0.3)
cb.execute("__fire('UNIT_SPELLCAST_STOP', 'player', __g, 1)")
run(cb, 1)
e0 = cb.eval("__b().liquid.energy")
cb.execute("__fire('UNIT_SPELLCAST_SUCCEEDED', 'player', __g, 1)")
check(cb.eval("__b().liquid.energy") <= e0, "but not a success long after its stop")
run(cb, 3)
# A channel's end and its interrupt: each splashes off the front.
cb.execute("__g = __cast('channel', 1)")
run(cb, 0.3)
e0 = cb.eval("__b().liquid.energy")
cb.execute("__castEnd('channel done', __g)")
check(cb.eval("__b().liquid.energy") > e0, "a channel run out: its splash")
run(cb, 3)
cb.execute("__g = __cast('channel', 2)")
run(cb, 0.3)
e0 = cb.eval("__b().liquid.energy")
cb.execute("__castEnd('channel interrupted', __g)")
check(cb.eval("__b().liquid.energy") > e0 and cb.eval("__theme()") == "Crimson", "a channel interrupted: red, and its splash")
# The game then fills the bar to full: its particles stay up through the fade, a channel's as a cast's (one whose
# Interrupted colour has particles: Crimson has none of its own).
run(cb, 0.3)
check(cb.eval("__b().liquid.ambientGain") > 0.9,
      f"filled after a channel's interrupt: read as full, not as a channel run out ({cb.eval('__b().liquid.ambientGain'):.2f})")
run(cb, 3)
# Where the bar's value is secret, its particles all show, not none.
cb.execute("__g = __cast('cast', 2)")
run(cb, 0.2)
cb.execute("__ns.CastBar.Update(__ns.CastBar.BY_UNIT.player, { bar = { GetValue = function() return __secret(1) end, "
           "GetMinMaxValues = function() return 0, 2 end }, liquid = __b().liquid })")
check(cb.eval("__b().liquid.ambientGain") == 1, "a secret value: its particles all shown")
cb.execute("__castEnd('done', __g)")
run(cb, 3)
# Your bar turned on mid-craft: looked up as crafting.
cb.execute("__settings.castBar:SetValue(false)")
run(cb, 0.1)
cb.execute("__g = __cast('craft', 3)")
run(cb, 0.2)
cb.execute("__settings.castBar:SetValue(true)")
run(cb, 0.2)
check(cb.eval("__theme()") == "Artisan", "your cast bar turned on mid-craft: the crafting look")
cb.execute("__castEnd('done', __g)")
run(cb, 3)
# A trade skill on the target: the game's target bar hides for it, and ours keeps a cast's look.
cb.execute("__tg = __cast('craft', 1, 'target')")
run(cb, 0.1)
check(cb.eval("__ns.CastBar.BY_UNIT.target.kind") == "cast", "a target's trade skill: no crafting look (its bar hides for it)")
e0 = cb.eval("__ns.Bars.stateOf[TargetFrameSpellBar].liquid.energy")
cb.execute("__castEnd('done', __tg, 'target')")
check(cb.eval("__ns.Bars.stateOf[TargetFrameSpellBar].liquid.energy") <= e0, "and no splash on its hidden bar when it completes")
run(cb, 3)
cb.execute("__g = __cast('cast', 1); __castEnd('done', __g); __fire('UNIT_SPELLCAST_FAILED', 'player', 'Cast-z', 5)")
check(cb.eval("__theme()") == "Spellfire", "a failure with no cast going (out of range): the bar fading out stays gold")
# Crafting: a look of its own (the game's ApplyingCrafting), told by UnitCastingInfo's isTradeSkill; a cast all the same.
run(cb, 3)
cb.execute("__g = __cast('craft', 2)")
run(cb, 0.1)
check(cb.eval("__theme()") == "Artisan" and cb.eval("__ns.CastBar.BY_UNIT.player.going") == "cast",
      "a craft in its own look (Artisan), a cast all the same")
e0 = cb.eval("__b().liquid.energy")
cb.execute("__castEnd('done', __g)")
check(cb.eval("__b().liquid.energy") > e0, "a craft completed: the splash off its front")
run(cb, 0.5)
cb.execute("__g = __cast('cast', 1)")
run(cb, 0.1)
check(cb.eval("__theme()") == "Spellfire", "the next spell: gold again")
cb.execute("__castEnd('done', __g); __g = __cast('craft', 2)")
run(cb, 0.3)
cb.execute("__castEnd('interrupted', __g)")
check(cb.eval("__theme()") == "Crimson", "a craft interrupted: red, as the game shows it")
run(cb, 3)
cb.execute("__g = __cast('craft secret', 1)")
run(cb, 0.1)
check(cb.eval("__theme()") == "Spellfire", "a craft whose isTradeSkill came secret: never compared, shown as a cast")
cb.execute("__castEnd('done', __g)")
run(cb, 3)
cb.execute("__settings.castCraftColor:SetValue('frost'); __g = __cast('craft', 1)")
run(cb, 0.1)
check(cb.eval("__theme()") == cb.eval("__ns.Themes.Get('frost').name"), "Crafting's own colour setting")
cb.execute("__castEnd('done', __g); __settings.castCraftColor:SetValue('game')")
run(cb, 3)
# /sab cast: every cast bar change of ours off, to compare with the game's, and back as they were.
cb.execute("__settings.focusCastBar:SetValue(false); SlashCmdList.SMOOTHANIMATEDBARS('cast')")
run(cb, 0.1)
check(not cb.eval("__ns.Core.db.castBar") and not cb.eval("__ns.Core.db.targetCastBar") and not cb.eval("__b().live"),
      "/sab cast: the game's own cast bars")
cb.execute("SlashCmdList.SMOOTHANIMATEDBARS('cast')")
run(cb, 0.1)
check(cb.eval("__ns.Core.db.castBar") and cb.eval("__ns.Core.db.targetCastBar") and not cb.eval("__ns.Core.db.focusCastBar")
      and cb.eval("__b().live"), "/sab cast again: ours back, as they were (the focus's left off)")
cb.execute("SlashCmdList.SMOOTHANIMATEDBARS('cast on')")
check(cb.eval("__ns.Core.db.castBar") and not cb.eval("__ns.Core.db.focusCastBar"),
      "/sab cast on: no change when on already, the focus's left off")
cb.execute("__settings.focusCastBar:SetValue(true)")
run(cb, 0.1)
# Bar Height for your cast bar (castBarHeight, CastBar.Tall): at the game's 11 nothing of ours, taller a bar of ours
# over the game's, grown up from its bottom, with the liquid; locked under the player frame, the game's again.
cb.execute("""function __pu() return __ns.CastBar.BY_UNIT.player end
    function __tb2() return __ns.Bars.stateOf[__pu().tall] end""")
check(cb.eval("__pu().tall") is None and cb.eval("__cb.Spark:GetAlpha()") == 1,
      "your cast bar at the game's height: no bar of ours built, the game's spark left alone")
cb.execute("__settings.castBarHeight:SetValue(20)")
run(cb, 0.1)
check(cb.eval("__pu().tall ~= nil and __pu().tall:GetParent() == __cb and __pu().tall.h") == 20
      and cb.eval("select(2, __pu().tall:GetPoint(1)) == __cb")
      and cb.eval("(__pu().tall:GetPoint(1))") == "BOTTOMLEFT",
      "taller: a bar of ours 20 high, a child of the game's, grown up from its bottom edge")
check(cb.eval("__tb2() ~= nil and __tb2().live") and not cb.eval("__b().live"),
      "the liquid on ours, not on the game's bar")
check(cb.eval("#__pu().tall.art.border") == 3 and cb.eval("__pu().tall.art.border[1].h") == 4
      and cb.eval("__pu().tall.art.spark.h") == 29,
      "its border in three slices, the edges keeping their 4, its spark as tall as it and 4.5 over each edge")
check(cb.eval("#__pu().tall.art.sparkSlices") == 3 and cb.eval("__pu().tall.art.sparkSlices[1].h") == 4.5
      and cb.eval("__pu().tall.art.sparkSlices[3].h") == 4.5,
      "its spark in three slices, its tapered ends kept at 4.5, only its middle stretched")
check(cb.eval("select(2, __pu().tall.art.spark:GetPoint(1)) == __pu().tall:GetStatusBarTexture()")
      and cb.eval("(__pu().tall.art.spark:GetPoint(1))") == "CENTER"
      and cb.eval("(select(3, __pu().tall.art.spark:GetPoint(1)))") == "RIGHT",
      "its spark on its fill's edge, wherever the game's value puts it (a channel's shrinking too)")
check(cb.eval("__tb2().liquid.n") == cb.eval("__ns.Liquid.RowsFor(30)"),
      "its liquid's front sliced for the tallest it can be, so it stays smooth at any height")
cb.execute("__g = __cast('cast', 2)")
run(cb, 0.6)
check(cb.eval("__pu().tall.value == __cb.value and select(2, __pu().tall:GetMinMaxValues()) == 2")
      and cb.eval("__ns.Bars.stateOf[__pu().tall].liquid.theme.name") == "Spellfire",
      "it takes the game's bar's value every frame, and the cast's look")
check(cb.eval("__cb.Spark:GetAlpha()") == 0 and cb.eval("__pu().tall.art.spark:GetAlpha()") == 1,
      "the game's spark faded while ours shows")
check(cb.eval("__cb.Background:GetAlpha()") == 0 and cb.eval("__cb.Border:GetAlpha()") == 0
      and cb.eval("__cb:GetStatusBarTexture():GetAlpha()") == 0,
      "and its background, border and fill, so none shows through ours as the bar fades out")
check(cb.eval("__tb2().width") == 208 and cb.eval("""(function() local n = 0
    for _, t in ipairs(__tb2().liquid.textures) do if t.shown then n = n + 1 end end return n end)()""") > 0,
      "its liquid drawn, the game's bar's width")
e0 = cb.eval("__tb2().liquid.energy")
cb.execute("__tb2().sight = 'shown'; __castEnd('interrupted', __g)")
run(cb, 0.05)
check(cb.eval("__tb2().liquid.energy") > e0 and cb.eval("__tb2().liquid.theme.name") == "Crimson"
      and cb.eval("__pu().tall.art.sparkAtlas") == "ui-castingbar-pip-red",
      "interrupted: red, its splash on ours, our spark the game's red pip")
run(cb, 3)
cb.execute("__cb.look = 'UNITFRAME'; __g = __cast('cast', 1)")
run(cb, 0.2)
check(not cb.eval("__pu().tall:IsShown()") and cb.eval("__b().live") and cb.eval("__cb.Spark:GetAlpha()") == 1
      and cb.eval("__cb.Background:GetAlpha()") == 1 and cb.eval("__cb.Border:GetAlpha()") == 1
      and cb.eval("__cb:GetStatusBarTexture():GetAlpha()") == 0,
      "locked under the player frame (the game's UNITFRAME look): the game's bar again, its spark, background and "
      "border given back, its fill under the liquid again")
cb.execute("__castEnd('done', __g); __cb.look = 'CLASSIC'")
run(cb, 0.2)
cb.execute("__g = __cast('cast', 1)")
run(cb, 0.2)
check(cb.eval("__pu().tall:IsShown()") and cb.eval("__tb2().live"), "freed again: taller again")
# Edit Mode's box: raised by however much taller ours is, out of combat; given back at the game's height.
cb.execute("""function __box() local s = __cb.Selection
    local _, _, _, x1, y1 = s:GetPoint(1); local _, _, _, x2, y2 = s:GetPoint(2)
    return x1 .. ',' .. y1 .. ',' .. x2 .. ',' .. y2 end""")
check(cb.eval("__box()") == "0,9,0,-12", f"Edit Mode's box round ours: its top 9 higher ({cb.eval('__box()')})")
cb.execute("__combat = true; __settings.castBarHeight:SetValue(24)")
run(cb, 0.1)
check(cb.eval("__box()") == "0,9,0,-12", "in combat: the box left as it is till out of it")
cb.execute("__combat = false; __fire('PLAYER_REGEN_ENABLED')")
check(cb.eval("__box()") == "0,13,0,-12", f"out of combat: round the 24 high bar ({cb.eval('__box()')})")
# The game anchors its box anew (Cast Bar Underneath toggled, a layout applied): raised round ours again within a second.
cb.execute("__cb.Selection:ClearAllPoints(); __cb.Selection:SetPoint('TOPLEFT', __cb, 'TOPLEFT', 0, 0)"
           "; __cb.Selection:SetPoint('BOTTOMRIGHT', __cb, 'BOTTOMRIGHT', 0, -12)")
run(cb, 1.2)
check(cb.eval("__box()") == "0,13,0,-12", f"the game's box anchored anew: raised round ours again ({cb.eval('__box()')})")
# Locked under the player frame with no cast going: noticed within a second, the game's pieces given back.
cb.execute("__castEnd('done', __g)")
run(cb, 3)
cb.execute("__cb.look = 'UNITFRAME'")
run(cb, 1.2)
check(not cb.eval("__pu().tall:IsShown()") and cb.eval("__cb.Border:GetAlpha()") == 1 and cb.eval("__box()") == "0,0,0,-12",
      "locked under the player frame with no cast going: ours given back within a second, the box too")
cb.execute("__cb.look = 'CLASSIC'")
run(cb, 1.2)
cb.execute("__g = __cast('cast', 2)")
run(cb, 0.2)
cb.execute("__castEnd('done', __g); __settings.castBarHeight:SetValue(11)")
run(cb, 3)
check(cb.eval("__box()") == "0,0,0,-12", f"the game's height: the game's own box back ({cb.eval('__box()')})")
check(not cb.eval("__pu().tall:IsShown()") and cb.eval("__b().live") and cb.eval("__cb.Spark:GetAlpha()") == 1
      and not cb.eval("__tb2().live"),
      "back at the game's height: ours hidden, the game's bar and spark as they were")
# Secret arguments, as Forever may give a unit's casts: never compared.
cb.execute("__g = __cast('cast', 1)")
run(cb, 0.05)
cb.execute("__b().liquid.energy = 0; __fire('UNIT_SPELLCAST_SUCCEEDED', 'player', __secret(), 6)")
check(cb.eval("__b().liquid.energy") > 0, "a secret cast GUID: taken as the cast's own, not compared")
run(cb, 1.5)
cb.execute("""__g = __cast('channel', 1)
    __fire('UNIT_SPELLCAST_CHANNEL_STOP', 'player', __secret(), 7, __secret())""")
check(cb.eval("__theme()") == "Crimson", "a channel stopped by a secret interrupter: red")
run(cb, 1.5)
cb.execute("__settings.castBar:SetValue(false)")
cb.execute("__g = __cast('cast', 1)")
run(cb, 0.1)
check(not cb.eval("__b().live") and cb.eval("__cb.fill.alpha") == 1
      and not cb.eval("__ns.CastBar.events.events.UNIT_SPELLCAST_START"),
      "Cast Bar off: the game's own cast bar, and no cast events listened to")
cb.execute("__settings.castBar:SetValue(true)")
run(cb, 0.1)
check(cb.eval("__b().live") and cb.eval("__cb.fill.alpha") == 0 and cb.eval("__ns.CastBar.events.events.UNIT_SPELLCAST_START"),
      "and on again")
# The colours: Game Colour is the game's for each cast type; a theme picked for one shows on that type only.
run(cb, 1.5)
cb.execute("__settings.castChannelColor:SetValue('frost'); __g = __cast('cast', 1)")
run(cb, 0.1)
check(cb.eval("__theme()") == "Spellfire", "a channel's colour picked: a cast still Game Colour (gold)")
cb.execute("__castEnd('interrupted', __g)")
run(cb, 1.5)
cb.execute("__g = __cast('channel', 1)")
run(cb, 0.1)
check(cb.eval("__theme()") == cb.eval("__ns.Themes.Get('frost').name"), "a channel in the colour picked for channels")
cb.execute("__ns.Core.Try('castChannelColor', 'fire')")
check(cb.eval("__theme()") == cb.eval("__ns.Themes.Get('fire').name"), "a colour tried in the editor shows on it at once")
cb.execute("__ns.Core.Try(nil); __settings.castChannelColor:SetValue('game')")
check(cb.eval("__theme()") == "Emerald", "Game Colour again: green")
cb.execute("SlashCmdList.SMOOTHANIMATEDBARS('off')")
check(not cb.eval("__ns.Core.db.castBar") and not cb.eval("__b().live"), "/sab off turns the cast bar's liquid off too")
cb.execute("SlashCmdList.SMOOTHANIMATEDBARS('on')")
check(cb.eval("__ns.Core.db.castBar") and cb.eval("__b().live"), "and /sab on back on")
# The target's and focus's cast bars, under their frames: the same liquid, told apart by unit.
cb.execute("""__tb, __fb = TargetFrameSpellBar, FocusFrameSpellBar
    function __st(bar) return __ns.Bars.stateOf[bar] end
    function __tname(bar) return __st(bar).liquid.theme.name end""")
run(cb, 2)
check(cb.eval("__st(__tb) ~= nil and __st(__tb).live and __st(__fb) ~= nil and __st(__fb).live")
      and cb.eval("__st(__tb).liquid.body.layer") == "BORDER",
      "the target's and focus's cast bars get the liquid too, under their own border and spark")
cb.execute("__settings.castChannelColor:SetValue('game'); __mine = __theme(); __tg = __cast('channel', 2, 'target')")
run(cb, 0.1)
check(cb.eval("__tname(__tb)") == "Emerald" and cb.eval("__theme() == __mine"),
      "the target channelling: its bar green, yours untouched")
same = True
for _ in range(10):
    run(cb, 1 / 60)
    same = same and cb.eval("__st(__tb).proxy.value == __tb.value")
check(same, "fed every frame, as yours")
cb.execute("__castEnd('channel interrupted', __tg, 'target')")
check(cb.eval("__tname(__tb)") == "Crimson", "kicked: red")
run(cb, 3)
cb.execute("__fg = __cast('cast', 1, 'focus')")
run(cb, 0.1)
cb.execute("__castEnd('interrupted', __fg, 'focus')")
check(cb.eval("__tname(__fb)") == "Crimson" and cb.eval("__tname(__tb)") == "Spellfire", "the focus's interrupted, on its own bar")
run(cb, 3)
# A new target already casting: looked up as the game's bar does, a secret name never compared.
cb.execute("__casting.target = { kind = 'channel', name = __secret() }; __fire('PLAYER_TARGET_CHANGED')")
check(cb.eval("__tname(__tb)") == "Emerald" and cb.eval("__ns.CastBar.BY_UNIT.target.going") == "channel",
      "a new target already channelling (its spell's name secret): green")
cb.execute("__casting.target = nil; __fire('PLAYER_TARGET_CHANGED')")
check(cb.eval("__tname(__tb)") == "Spellfire" and cb.eval("__ns.CastBar.BY_UNIT.target.going") is None,
      "a new target casting nothing: back to a cast's colour, nothing going")
cb.execute("__casting.target = { kind = 'cast', name = 'Frostbolt' }; __fire('PLAYER_TARGET_CHANGED')")
cb.execute("__st(__tb).sight = 'shown'; __st(__tb).liquid.energy = 0; __fire('UNIT_SPELLCAST_SUCCEEDED', 'target', 'Cast-99', 9)")
check(cb.eval("__st(__tb).liquid.energy") > 0, "its cast, met mid-way, splashes as it lands (its GUID unknown)")
cb.execute("__casting.target = nil")
# Met mid-cast with its castID known (UnitCastingInfo's seventh return): another spell of its succeeding is not its end.
cb.execute("__casting.target = { kind = 'cast', name = 'Frostbolt', guid = 'Cast-77' }; __fire('PLAYER_TARGET_CHANGED')")
cb.execute("__st(__tb).sight = 'shown'; __st(__tb).liquid.energy = 0; __fire('UNIT_SPELLCAST_SUCCEEDED', 'target', 'Cast-78', 9)")
check(cb.eval("__st(__tb).liquid.energy") == 0 and cb.eval("__ns.CastBar.BY_UNIT.target.going") == "cast",
      "a new target met mid-cast: its castID read, an instant spell of its succeeding is not the cast's end")
cb.execute("__fire('UNIT_SPELLCAST_SUCCEEDED', 'target', 'Cast-77', 9)")
check(cb.eval("__st(__tb).liquid.energy") > 0, "its own completion splashes")
# Its castID secret: never compared, any success counts as the cast's.
cb.execute("__casting.target = { kind = 'cast', name = 'Frostbolt', guid = __secret('Cast-55') }; __fire('PLAYER_TARGET_CHANGED')")
cb.execute("__st(__tb).sight = 'shown'; __st(__tb).liquid.energy = 0; __fire('UNIT_SPELLCAST_SUCCEEDED', 'target', 'Cast-56', 9)")
check(cb.eval("__st(__tb).liquid.energy") > 0, "a cast met mid-way with a secret castID: its success taken as its own")
# A trade skill met mid-way on the target: its bar shows none, so no crafting look.
cb.execute("__casting.target = { kind = 'cast', name = 'Copper Bar', trade = true }; __fire('PLAYER_TARGET_CHANGED')")
check(cb.eval("__ns.CastBar.BY_UNIT.target.kind") == "cast", "a new target met mid-craft: a cast's look, not crafting")
cb.execute("__casting.target = nil; __fire('PLAYER_TARGET_CHANGED')")
# The focus is looked up too when it changes.
cb.execute("__casting.focus = { kind = 'channel', name = 'Drain Life' }; __fire('PLAYER_FOCUS_CHANGED')")
check(cb.eval("__tname(__fb)") == "Emerald" and cb.eval("__ns.CastBar.BY_UNIT.focus.going") == "channel",
      "a new focus already channelling: green")
cb.execute("__casting.focus = nil; __fire('PLAYER_FOCUS_CHANGED')")
run(cb, 3)
# Turned off mid-channel and on again with nothing going: the look follows, though recolouring waits while it is off.
cb.execute("__tg = __cast('channel', 2, 'target')")
run(cb, 0.1)
check(cb.eval("__tname(__tb)") == "Emerald", "the target channelling: green")
cb.execute("__settings.targetCastBar:SetValue(false)")
run(cb, 0.1)
cb.execute("__castEnd('channel done', __tg, 'target'); __settings.targetCastBar:SetValue(true)")
run(cb, 0.1)
check(cb.eval("__tname(__tb)") == "Spellfire", "turned off, the channel ending meanwhile, on again: a cast's look")
cb.execute("__tg = __cast('cast', 1, 'target')")
run(cb, 0.1)
check(cb.eval("__tname(__tb)") == "Spellfire", "and its next cast gold")
cb.execute("__castEnd('done', __tg, 'target')")
run(cb, 3)
# Class Color where the unit has none (a mob, Mob's Class off): the cast type's own look, not its power colour.
cb.execute("__settings.mobClassColor:SetValue('game'); __settings.castColor:SetValue('class'); __settings.castChannelColor:SetValue('class')")
cb.execute("__tg = __cast('cast', 1, 'target')")
run(cb, 0.1)
check(cb.eval("__tname(__tb)") == "Spellfire", "Class Color on a mob's cast: the cast's own look (Spellfire)")
cb.execute("__castEnd('done', __tg, 'target'); __tg = __cast('channel', 1, 'target')")
run(cb, 0.1)
check(cb.eval("__tname(__tb)") == "Emerald", "and a channel's (Emerald), following the cast type")
cb.execute("""__castEnd('channel done', __tg, 'target'); __settings.castColor:SetValue('game')
    __settings.castChannelColor:SetValue('game'); __settings.mobClassColor:SetValue('reaction')""")
run(cb, 3)
# Your own bar turned on mid-channel (or a /reload): its cast looked up, green, its build up running the right way.
cb.execute("__settings.castBar:SetValue(false)")
run(cb, 0.1)
cb.execute("__g = __cast('channel', 3)")
run(cb, 0.3)
cb.execute("__settings.castBar:SetValue(true)")
run(cb, 0.2)
check(cb.eval("__theme()") == "Emerald" and cb.eval("__ns.CastBar.BY_UNIT.player.going") == "channel"
      and cb.eval("__b().liquid.ambientGain") < 0.2,
      f"your cast bar turned on mid-channel: green, its particles building as it runs out ({cb.eval('__b().liquid.ambientGain'):.2f})")
cb.execute("__castEnd('channel done', __g)")
run(cb, 3)
# Effects: every cast bar takes the ones set on the Casts card (the player's cast bar's own).
cb.execute("__ns.Core.SetEffect('castBar', 'bubbles', false)")
check(cb.eval("__st(__tb).opts.bubbles") is False and cb.eval("__b().opts.bubbles") is False,
      "the Casts card's own effects reach the target's and focus's cast bars too")
cb.execute("__ns.Core.ClearEffects('castBar')")
cb.execute("__settings.targetCastBar:SetValue(false)")
run(cb, 0.1)
check(not cb.eval("__st(__tb).live") and cb.eval("__b().live") and cb.eval("__st(__fb).live")
      and not cb.eval("__ns.CastBar.BY_UNIT.target.events.events.UNIT_SPELLCAST_START")
      and not cb.eval("__ns.CastBar.BY_UNIT.target.events.events.PLAYER_TARGET_CHANGED"),
      "Your Target's Cast Bar off: only it back to the game's, and its events no longer listened to")
cb.execute("__settings.targetCastBar:SetValue(true)")
run(cb, 0.1)
check(cb.eval("__st(__tb).live"), "and on again")

# The editor: a Cast Bar frame on the screen, its cards, and an example playing the open card's kind of cast.
cb.execute("function __click(b) b.scripts.OnClick(b) end; __ns.Editor.Open('cast'); __pg = __ns.Editor.State().ui.pages.cast; __ex = __ns.Editor.State().ui.examples.cast")
run(cb, 0.2)
check(cb.eval("#__pg.cards") == 4 and not cb.eval("__pg.cards[1].check.shown") and cb.eval("__pg.cards[1].tabs.effects ~= nil")
      and cb.eval("next(__pg.cards[2].tabs)") is None
      and cb.eval("__pg.rows.castBar ~= nil and __pg.rows.targetCastBar ~= nil and __pg.rows.focusCastBar ~= nil")
      and cb.eval("__pg.items[1] == __pg.rows.castBar"),
      "the editor's Cast Bar: an on/off for yours, your target's and your focus's first, then Casts with the effects, "
      "Channels, Crafting and Interrupted with only their colour")
check(cb.eval("__ns.Editor.State().ui.hots.cast.shown") and cb.eval("__ex ~= nil and __ex:GetScale()") == 0.9,
      "a Cast Bar example on the screen, with its spot to click")
check(cb.eval("__ex.castKind") == "cast", "the open card's kind (Casts) plays on it")
cb.execute("__click(__pg.cards[2].header)")
run(cb, 0.3)
check(cb.eval("__ex.castKind") == "channel" and cb.eval("__ns.Bars.stateOf[__ex.bar].liquid.theme.name") == "Emerald",
      "Channels opened: the example plays a channel, in its colour")
cb.execute("__click(__pg.cards[2].colour.tiles.frost)")
run(cb, 0.1)
check(cb.eval("__ns.Core.db.castChannelColor") == "frost"
      and cb.eval("__ns.Bars.stateOf[__ex.bar].liquid.theme.name") == cb.eval("__ns.Themes.Get('frost').name")
      and cb.eval("__pg.cards[2].summary.text") == cb.eval("__ns.Themes.Get('frost').name"),
      "a tile picked: saved, on the example, and named on the card")
cb.execute("__click(__pg.cards[3].header)")
run(cb, 1.0)
check(cb.eval("__ex.castKind") == "craft" and cb.eval("__ns.Bars.stateOf[__ex.bar].liquid.theme.name") == "Artisan",
      "Crafting opened: the example plays a craft, in its colour (Artisan)")
cb.execute("__click(__pg.cards[4].header)")
run(cb, 1.0)
check(cb.eval("__ex.castKind") == "interrupted", "Interrupted opened: a cast cut short plays")
cb.execute("__pg.open = nil; __ns.Editor.Refresh()")
run(cb, 6)
check(cb.eval("__ex.castKind") in ("cast", "channel", "craft", "interrupted"), "none open: every kind in turn")
cb.execute("__settings.castBar:SetValue(false)")
check(not cb.eval("__pg.cards[2].summary.text").startswith("Off"),
      "your cast bar off, your target's on: the colours still there to change")
run(cb, 0.1)
check(cb.eval("__ns.Bars.stateOf[__ex.bar].live"), "and the example still shows them in its liquid")
# Your cast bar's height: a slider on the page, the example's bar following it, grown up from its text box.
check(cb.eval("__pg.sliders.castBarHeight ~= nil"), "a Cast Bar Height slider on the Cast Bar page")
cb.execute("__pg.sliders.castBarHeight.slider:SetValue(24)")
run(cb, 0.1)
check(cb.eval("__ns.Core.db.castBarHeight") == 24 and cb.eval("__ex.bar.h") == 24 and cb.eval("__ex.h") == 36,
      "set to 24: saved, and the example's bar 24 high over its text box")
cb.execute("__pg.sliders.castBarHeight.slider:SetValue(11)")
run(cb, 0.1)
check(cb.eval("__ex.bar.h") == 11, "back to the game's 11")
# Channels open, then another frame's page: the example goes back to every kind in turn, not channels alone.
cb.execute("__pg.open = nil; __click(__pg.cards[2].header)")
run(cb, 0.3)
cb.execute("__ns.Editor.Open('player')")
kinds = set()
for _ in range(40):  # an example not being edited plays at a third of its speed (Preview.SetActive)
    run(cb, 0.5)
    kinds.add(cb.eval("__ex.castKind"))
check(len(kinds) > 1, f"Channels open, then the Player page: the cast example plays every kind again ({sorted(kinds)})")
cb.execute("__ns.Editor.Open('cast')")
cb.execute("__settings.targetCastBar:SetValue(false); __settings.focusCastBar:SetValue(false)")
check(cb.eval("__pg.cards[2].summary.text").startswith("Off"), "all three off: off")
cb.execute("""for _, k in ipairs({ 'castBar', 'targetCastBar', 'focusCastBar' }) do __settings[k]:SetValue(true) end
    __settings.castChannelColor:SetValue('game'); __ns.Editor.Close()""")
check(not any("Error" in m for m in chat(cb)), "no errors")

print("== our options in Edit Mode's dialog (EditModePanel.lua)")
# The game's dialog as Forever's (Blizzard_EditMode/Shared/EditModeDialogs.lua): UpdateDialog runs its four steps in
# this order, and its size step lays the box out round every shown child that does not opt out (ResizeLayoutMixin), by
# reading the children's Lua fields. The frames carry their system and index as the game's XML gives them; the Party
# frame answers its Raid-Style Party Frames setting.
EDIT_MODE = """
    Enum.EditModeSystem = { UnitFrame = 3, CastBar = 2, PersonalResourceDisplay = 21 }
    Enum.EditModeUnitFrameSystemIndices = { Player = 1, Target = 2, Focus = 3, Party = 4, Raid = 5, Boss = 6, Arena = 7,
                                            Pet = 8 }
    Enum.EditModeUnitFrameSetting = { UseRaidStylePartyFrames = 5 }
    local function sys(f, index) f.system, f.systemIndex = 3, Enum.EditModeUnitFrameSystemIndices[index] end
    sys(PlayerFrame, 'Player'); sys(TargetFrame, 'Target'); sys(FocusFrame, 'Focus'); sys(PetFrame, 'Pet')
    sys(PartyFrame, 'Party')
    PersonalResourceDisplayFrame.system = Enum.EditModeSystem.PersonalResourceDisplay
    PlayerCastingBarFrame.system = Enum.EditModeSystem.CastBar
    CompactRaidFrameContainer = CreateFrame('Frame', 'CompactRaidFrameContainer', UIParent)
    sys(CompactRaidFrameContainer, 'Raid')
    __boss = CreateFrame('Frame', nil, UIParent); sys(__boss, 'Boss')
    __raidStyle = false
    function PartyFrame:GetSettingValueBool(setting)
        assert(setting == Enum.EditModeUnitFrameSetting.UseRaidStylePartyFrames)
        return __raidStyle
    end
    local d = CreateFrame('Frame', 'EditModeSystemSettingsDialog', UIParent)
    d.Buttons = CreateFrame('Frame', nil, d)
    d.steps = {}
    function d:UpdateSettings(s) table.insert(self.steps, 'settings') end
    function d:UpdateButtons(s) table.insert(self.steps, 'buttons') end
    function d:UpdateExtraButtons(s) table.insert(self.steps, 'extra') end
    function d:UpdateSizeAndAnchors(s)
        table.insert(self.steps, 'size')
        if s ~= self.attachedToSystem then return end
        self.laidOut = {}
        for _, c in ipairs({ self:GetChildren() }) do
            if c:IsShown() and not c.ignoreInLayout and not c.IsLayoutFrame then table.insert(self.laidOut, c) end
        end
    end
    function d:UpdateDialog(s)
        self:UpdateSettings(s); self:UpdateButtons(s); self:UpdateExtraButtons(s); self:UpdateSizeAndAnchors(s)
    end
    function d:AttachToSystemFrame(s) self.attachedToSystem = s; self:UpdateDialog(s); self:Show() end
"""
em = session(setup=EDIT_MODE)
em.execute("""
    function __keys(t) local k = {} for key, v in pairs(t) do k[key] = v end return k end
    -- The dialog's keys that changed, but for what its own code above writes; "" for none.
    local OWN = { steps = true, laidOut = true, attachedToSystem = true }
    function __changed(a, b)
        local out = {}
        for key, v in pairs(b) do if a[key] ~= v and not OWN[key] then out[#out + 1] = tostring(key) end end
        for key in pairs(a) do if b[key] == nil and not OWN[key] then out[#out + 1] = tostring(key) end end
        table.sort(out)
        return table.concat(out, ',')
    end
    __dlg = EditModeSystemSettingsDialog
    __before = __keys(__dlg)
    function __laid(f) for _, c in ipairs(__dlg.laidOut or {}) do if c == f then return true end end return false end
    -- The panels laid out in the box: which, by id.
    function __laidIds()
        local t = {}
        for id, P in pairs(__ns.EditMode.State().panels) do if __laid(P.frame) then t[#t + 1] = id end end
        table.sort(t)
        return table.concat(t, ',')
    end
    function __P(id) return __ns.EditMode.State().panels[id] end
    function __click(b) b.scripts.OnClick(b) end
    function __clean(f)
        return f.ignoreInLayout == nil and f.includeInLayout == nil and f.layoutIndex == nil
            and f.includeAsLayoutChildWhenHidden == nil and f.IsLayoutFrame == nil and f.Layout == nil
    end
""")
check(em.eval("__ns.EditMode.State().installed") and em.eval("next(__ns.EditMode.State().panels)") is None,
      "hooked at load, no panel built until a frame of ours is picked")
em.execute("__dlg:AttachToSystemFrame(__boss)")
check(em.eval("next(__ns.EditMode.State().panels)") is None and em.eval("__ns.EditMode.State().current") is None,
      "nothing on a frame we do not cover (Boss)")
# Each frame of ours: the panel built from the editor's own description of it, alone in the box.
FRAME_CASES = [("PlayerFrame", "player", "playerHealth,playerPower", 2, 2),
               ("TargetFrame", "target", "targetHealth,targetPower,totHealth,totPower", 4, 2),
               ("FocusFrame", "focus", "focusHealth,focusPower,totHealth,totPower", 4, 2),
               ("PetFrame", "pet", "petHealth,petPower", 2, 2),
               ("PartyFrame", "party", "partyHealth,partyPower", 2, 2),
               ("CompactRaidFrameContainer", "raid", "raidHealth,raidPower", 2, 1),
               ("PersonalResourceDisplayFrame", "prd", "prdHealth,prdPower", 2, 0),
               ("PlayerCastingBarFrame", "cast", "", 4, 1)]
for gf, fid, keys, swatches, sliders in FRAME_CASES:
    em.execute(f"__dlg:AttachToSystemFrame({gf})")
    got = em.eval(f"(function() local t = {{}} for k in pairs(__P('{fid}').checks) do t[#t + 1] = k end"
                  " table.sort(t) return table.concat(t, ',') end)()")
    ok = (em.eval("__ns.EditMode.State().current") == fid and em.eval("__laidIds()") == fid
          and em.eval(f"__P('{fid}').frame:GetParent() == __dlg and __clean(__P('{fid}').frame)")
          and got == ",".join(sorted(keys.split(","))) and em.eval(f"#__P('{fid}').swatches") == swatches
          and em.eval(f"#__P('{fid}').sliders") == sliders)
    check(ok, f"{gf}: its panel alone in the box ({got}, {swatches} colours, {sliders} sliders), "
              "with none of the fields the game's layout reads")
check(em.eval("__changed(__before, __keys(__dlg))") == "", "nothing written on the dialog")
check(em.eval("__P('focus').frame:GetHeight()") == em.eval("__P('target').frame:GetHeight()") - 32
      and em.eval("__P('focus').swatches[3].bar.on") == "totHealth",
      "Focus's with its target of target too (the same settings as Target's), without Grey When Tagged")
check(em.eval("__P('player').frame:GetHeight()") < em.eval("__P('target').frame:GetHeight()")
      and em.eval("__P('raid').frame:GetHeight()") < em.eval("__P('player').frame:GetHeight()"),
      "each panel as tall as its own options (Target's with its targets of target, Raid's without heights)")
em.execute("__dlg:AttachToSystemFrame(CompactRaidFrameContainer); __rs = __P('raid').sliders[1]")
any_size = em.eval("__rs.value.text")
em.execute("__rs.slider:SetValue(15)")
check(any_size == "Any" and em.eval("__rs.value.text") == "15" and em.eval("__ns.Core.db.raidMaxSize") == 15,
      "Raid's Largest Group: Any at the end, else the number, saved")
em.execute("__settings.raidMaxSize:SetValue(40)")
em.execute("__raidStyle = true; __dlg:AttachToSystemFrame(PartyFrame)")
check(em.eval("__ns.EditMode.State().current") == "raid" and em.eval("__laidIds()") == "raid",
      "Party Frames with Raid-Style Party Frames on: the Raid options, as our raid settings colour them")
em.execute("__raidStyle = false; __dlg:AttachToSystemFrame(PartyFrame)")
check(em.eval("__ns.EditMode.State().current") == "party", "and the Party options again with it off")
em.execute("__dlg:AttachToSystemFrame(__boss)")
check(em.eval("__laidIds()") == "" and em.eval("__ns.EditMode.State().current") is None,
      "on a frame we do not cover, every panel hidden and out of the layout")

# The player's panel in full.
em.execute("__dlg:AttachToSystemFrame(PlayerFrame); __ui = __P('player')")
check(em.eval("__ui.sliders[1].label.h") == 32 and em.eval("__ui.sliders[1].label.justifyV") == "MIDDLE",
      "its labels a row tall and centred, as the game's rows', so a wrapped one stays in its row")
check(em.eval("__ui.checks.playerHealth.checked") is True and em.eval("__ui.sliders[1].slider.value") == 20
      and em.eval("__ui.sliders[1].label.text") == "Health Height",
      "its controls show the settings: Health Liquid on, Health Height the game's 20")
em.execute("__click(__ui.checks.playerHealth)")
check(em.eval("__ns.Core.db.playerHealth") is False and em.eval("__settings.playerHealth:GetValue()") is False
      and em.eval("__ui.checks.playerHealth.checked") is False,
      "Health Liquid off: saved through the game's registered setting")
em.execute("__click(__ui.checks.playerHealth); __ui.sliders[1].slider:SetValue(27.4)")
check(em.eval("__ns.Core.db.playerHealthHeight") == 27 and em.eval("__ui.sliders[1].value.text") == "27",
      "Health Height: a value between steps lands on one, and is saved")
check(em.eval("__ui.sliders[2].spec.max") == 20 and em.eval("__ui.sliders[1].spec.max") == 40,
      "the heights' ranges are the editor's")
em.execute("__settings.playerHealthHeight:SetValue(20); __settings.playerPower:SetValue(false)")
check(em.eval("__ui.sliders[1].slider.value") == 20 and em.eval("__ui.checks.playerPower.checked") is False,
      "changed elsewhere while it is open (the editor beside it): it follows")
em.execute("__settings.playerPower:SetValue(true); __click(__ui.more)")
check(em.eval("SmoothAnimatedBarsEditor.shown") and em.eval("__ns.Editor.State().section") == "player"
      and (em.eval("SmoothAnimatedBarsEditor.raised") or 0) > 0,
      "More Options opens the editor at Player, raised over the dialog")
em.execute("SmoothAnimatedBarsEditor:Hide()")

# The colours: a swatch for each bar, that opens the editor's Colour tab in a flyout beside the dialog.
em.execute("__hs = __ui.swatches[1]; __ps = __ui.swatches[2]")
check(em.eval("__hs.bar.color") == "healthColor" and em.eval("__hs.text.text") == "Game Colour"
      and em.eval("__ps.bar.color") == "powerColor", "Health and Power Colour swatches, showing the game's colour")
em.execute("__click(__hs.box); __fly = __ns.EditMode.State().fly; __hp = __fly.panes['player:1']")
check(em.eval("__fly.frame.shown and __fly.title.text") == "Health Colour" and em.eval("__hp.shown")
      and em.eval("__hp.tiles.fire ~= nil and __hp.tiles.game ~= nil and __hp.add ~= nil"),
      "a click opens the editor's Colour tab for it beside the dialog: its tiles, Yours and its + tile")
check(em.eval("__fly.frame:GetParent() == UIParent and not __laid(__fly.frame)"),
      "the flyout is no child of the dialog, so the game's layout never counts it")
check(em.eval("__hs.edges[1].color[2]") > 0.8, "its swatch outlined in gold while open")
em.execute("__hp.tiles.fire.scripts.OnEnter(__hp.tiles.fire)")
check(em.eval("__ns.Core.ColorChoice('player', 'health')") == "fire" and em.eval("__ns.Core.db.healthColor") == "game"
      and "Trying" in em.eval("__hp.trying.text"), "the mouse on a tile tries it on the bar, as in the editor")
em.execute("__hp.tiles.fire.scripts.OnLeave(__hp.tiles.fire)")
check(em.eval("__ns.Core.ColorChoice('player', 'health')") == "game", "and lets it go as it leaves")
em.execute("__hp.tiles.fire.scripts.OnEnter(__hp.tiles.fire); __click(__hp.tiles.fire)")
check(em.eval("__ns.Core.db.healthColor") == "fire" and em.eval("__settings.healthColor:GetValue()") == "fire"
      and em.eval("__hs.text.text") == em.eval("__ns.Themes.Get('fire').name") and em.eval("__hp.tiles.fire.picked"),
      "a click picks it, through the registered setting: the tile outlined, the swatch named")
check(em.eval("__hs.box.tileH == 22 and __hs.box.swatch ~= nil and __hs.box.vein.file ~= nil and __hs.box.glow.h") == 22
      and em.eval("__hs.box.particle") == em.eval("__hp.tiles.fire.particle"),
      "the swatch is painted as the tiles are, the liquid's layers at its own size, Fire's sparks too")
em.execute("__click(__ps.box)")
check(em.eval("__fly.title.text") == "Power Colour" and em.eval("__fly.panes['player:2'].shown")
      and not em.eval("__hp.shown"), "Power Colour's swatch shows the power bar's tiles in its place")
em.execute("__click(__ps.box)")
check(not em.eval("__fly.frame.shown"), "and a second click closes them")
em.execute("__click(__hs.box); __hp.tiles.frost.scripts.OnEnter(__hp.tiles.frost); __dlg:Hide()")
check(not em.eval("__fly.frame.shown") and em.eval("__ns.Core.ColorChoice('player', 'health')") == "fire",
      "Edit Mode closed: the flyout goes, and a tile still tried is let go")
em.execute("__dlg:AttachToSystemFrame(PlayerFrame); __click(__hs.box); __dlg:AttachToSystemFrame(TargetFrame)")
check(not em.eval("__fly.frame.shown"), "another frame picked: it goes too")
em.execute("__dlg:AttachToSystemFrame(PlayerFrame); __click(__hs.box); __click(__hp.add)")
check(em.eval("SmoothAnimatedBarsEditor.shown") and em.eval("__ns.Editor.State().section") == "themes"
      and em.eval("#__ns.Themes.custom") == 1, "+ makes a theme of the player's in the editor, at Themes")
# The editor already open behind the dialog: + brings it to the front.
em.execute("__r0 = SmoothAnimatedBarsEditor.raised or 0; __click(__hp.add)")
check((em.eval("SmoothAnimatedBarsEditor.raised") or 0) > em.eval("__r0") and em.eval("#__ns.Themes.custom") == 2,
      "+ with the editor already open behind the dialog: a new theme, the editor raised to show it")
em.execute("__ns.Core.DeleteTheme(__ns.Themes.custom[2])")
em.execute("__user = __ns.Themes.custom[1]; SmoothAnimatedBarsEditor:Hide(); __ns.EditMode.Refresh()")
check(em.eval("__hp.tiles[__user] ~= nil and __hp.tiles[__user].shown"), "and it is a tile under Yours")
em.execute("__click(__hp.tiles[__user])")
check(em.eval("__ns.Core.db.healthColor") == em.eval("__user"), "picked from there")
# A tile of the editor's own under the mouse as Edit Mode closes: its trial is the editor's, and stays.
em.execute("""__ns.Editor.Open('player'); __dlg:AttachToSystemFrame(PlayerFrame); __click(__hs.box)
    __et = __ns.Editor.State().ui.pages.player.cards[2].colour.tiles.arcane
    __et.scripts.OnEnter(__et); __dlg:Hide()""")
check(em.eval("__ns.Core.ColorChoice('player', 'power')") == "arcane" and em.eval("__ns.Editor.trying") is not None,
      "closing never lets go of a trial an editor tile made")
em.execute("__et.scripts.OnLeave(__et); SmoothAnimatedBarsEditor:Hide(); __settings.healthColor:SetValue('game')")
# A tile hovered in the flyout while the colour changes from elsewhere: the editor's pane still names the new colour.
em.execute("""__ns.Editor.Open('player'); __dlg:AttachToSystemFrame(PlayerFrame); __click(__hs.box)
    __hp.tiles.frost.scripts.OnEnter(__hp.tiles.frost); __settings.healthColor:SetValue('fire')""")
check(em.eval("__ns.Editor.State().ui.pages.player.cards[1].colour.trying.text") == em.eval("__ns.Themes.Get('fire').name")
      and "Trying" in em.eval("__hp.trying.text"),
      "a tile tried in the flyout leaves the editor's pane naming what is picked, and its own saying what is tried")
em.execute("""__hp.tiles.frost.scripts.OnLeave(__hp.tiles.frost); SmoothAnimatedBarsEditor:Hide()
    __settings.healthColor:SetValue('game'); __dlg:Hide()""")
check(em.eval("__ns.EditMode.State().current") is None, "closed, no panel is refreshed any longer")
# The swatch keeps the saved colour while a tile is tried, even through an update of the dialog in between.
em.execute("""__dlg:AttachToSystemFrame(PlayerFrame); __click(__hs.box)
    __hp.tiles.frost.scripts.OnEnter(__hp.tiles.frost); __dlg:UpdateDialog(PlayerFrame)
    __hp.tiles.frost.scripts.OnLeave(__hp.tiles.frost)""")
check(em.eval("__hs.text.text") == "Game Colour" and em.eval("__hs.box.particle")
      == em.eval("__hp.tiles.game.particle"), "a tile tried never sticks on the swatch")
# Clicking the tile already picked, the editor closed: the pane says what is picked again, not what was tried.
em.execute("__hp.tiles.game.scripts.OnEnter(__hp.tiles.game); __click(__hp.tiles.game)")
check(em.eval("__hp.trying.text") == "Game Colour", "the picked tile clicked again: the pane names it, not a trial")
em.execute("__settings.playerHealth:SetValue(false)")
check(em.eval("__hs.box.alpha") < 1 and em.eval("__ps.box.alpha") == 1, "a bar's swatch dimmed while its liquid is off")
em.execute("__settings.playerHealth:SetValue(true); __dlg:Hide()")

# The target's panel: its colours follow the player's by default, its targets of target under it, Grey When Tagged.
em.execute("__dlg:AttachToSystemFrame(TargetFrame); __tp = __P('target')")
check(em.eval("__tp.swatches[1].text.text") == "Same as Yours" and em.eval("__tp.swatches[3].bar.on") == "totHealth"
      and em.eval("__tp.swatches[3].text.text") == "Same as Target",
      "Target's colours read Same as Yours, its targets of target's Same as Target, as the editor names them")
em.execute("__settings.healthColor:SetValue('frost')")
check(em.eval("""(function()
          local t = CreateFrame('Button', nil, UIParent); t:SetSize(40, 20)
          __ns.Editor.PaintTile(t, 'frost', 'target', 'health')
          local w = __tp.swatches[1].box
          return t.particle ~= nil and w.particle == t.particle and w.wisps.file == t.wisps.file
      end)()""") and em.eval("__tp.swatches[1].text.text") == "Same as Yours",
      "following, it shows the colour it follows (Frost's, once yours is Frost)")
em.execute("__click(__tp.swatches[1].box); __tpane = __fly.panes['target:1']")
check(em.eval("__fly.title.text") == "Health Colour" and em.eval("__tpane.follow ~= nil and __tpane.follow.checked"),
      "its tiles with the editor's Follow your health colour")
em.execute("__click(__tpane.tiles.fire)")
check(em.eval("__ns.Core.db.targetHealthColor") == "same", "following, its tiles wait, as the editor's")
em.execute("__click(__tpane.follow)")
check(em.eval("__ns.Core.db.targetHealthColor") == "frost" and not em.eval("__tpane.follow.checked"),
      "Follow unticked: it keeps what it showed, now its own")
em.execute("__click(__tpane.tiles.fire)")
check(em.eval("__ns.Core.db.targetHealthColor") == "fire" and em.eval("__ns.Core.db.healthColor") == "frost"
      and em.eval("__tp.swatches[1].text.text") == em.eval("__ns.Themes.Get('fire').name"),
      "a tile picked there is the target's own")
em.execute("__click(__tp.swatches[3].box)")
check(em.eval("__fly.title.text") == "Target of Target Health Colour" and em.eval("__fly.title:GetNumPoints()") == 2,
      "its targets of target's titled so, between the flyout's sides clear of its close button")
em.execute("__settings.targetHealthColor:SetValue('same'); __settings.healthColor:SetValue('game')")
em.execute("__tapped = __tp.rows[1]")
check(em.eval("__tapped.spec.key") == "targetTapped" and em.eval("__tapped.button.checked") is True
      and em.eval("__tapped.button:IsEnabled()"), "Grey When Tagged by Others, on")
em.execute("__settings.targetHealth:SetValue(false)")
check(not em.eval("__tapped.button:IsEnabled()") and em.eval("__tapped.label.alpha") < 1,
      "greyed while the target's health liquid is off, as the editor hides it then")
em.execute("__settings.targetHealth:SetValue(true); __click(__tp.more)")
check(em.eval("__ns.Editor.State().section") == "target", "its More Options opens the editor at Target")
em.execute("SmoothAnimatedBarsEditor:Hide(); __dlg:AttachToSystemFrame(CompactRaidFrameContainer)")
check(em.eval("__P('raid').swatches[1].text.text") == "Game Colour", "Raid's colours, the raid frames' own by default")
# The cast bar's: one Cast Bar Liquid check, a colour for each cast type, Game Colour painted the game's for each.
em.execute("__dlg:AttachToSystemFrame(PlayerCastingBarFrame); __cp = __P('cast')")
check(em.eval("#__cp.rows") == 3 and em.eval("__cp.rows[1].spec.key") == "castBar"
      and em.eval("__cp.rows[2].spec.key") == "targetCastBar" and em.eval("__cp.swatches[2].text.text") == "Game Colour"
      and em.eval("__cp.swatches[1].box.swatch ~= nil"),
      "the cast bar's: yours, your target's and your focus's on/off, Casts, Channels, Crafting and Interrupted, each Game "
      "Colour")
em.execute("""__t = CreateFrame('Button', nil, UIParent); __t:SetSize(40, 20)
    __ns.Editor.PaintTile(__t, 'emerald', 'cast', 'channel')""")
check(em.eval("__cp.swatches[2].box.wisps.file == __t.wisps.file and __cp.swatches[2].box.vein.file == __t.vein.file"),
      "Channels' Game Colour painted as the game's green (Emerald)")
em.execute("__click(__cp.swatches[4].box)")
check(em.eval("__fly.title.text") == "Interrupted Colour", "its flyout titled for the cast type")
em.execute("__click(__cp.swatches[4].box)")
# Raid-Style Party Frames switched in the box: the game updates the dialog (UpdateSystemSetting), not attach again.
em.execute("__dlg:AttachToSystemFrame(PartyFrame); __raidStyle = true; __dlg:UpdateDialog(PartyFrame)")
check(em.eval("__ns.EditMode.State().current") == "raid" and em.eval("__laidIds()") == "raid",
      "Raid-Style Party Frames switched on in the box: the Raid options at once")
em.execute("__raidStyle = false; __gamepadUI = true; __dlg:UpdateDialog(PartyFrame)")
check(em.eval("__ns.EditMode.State().current") == "raid",
      "under the controller interface the party frames are raid-style whatever the setting, as the game decides")
em.execute("__gamepadUI = false; __dlg:UpdateDialog(PartyFrame)")
check(em.eval("__ns.EditMode.State().current") == "party", "and Party again without it")
em.execute("__dlg:UpdateDialog(TargetFrame)")
check(em.eval("__ns.EditMode.State().current") == "party" and em.eval("__laidIds()") == "party",
      "another frame's update (the game updates every frame's) leaves the box alone")
# Without the enums: told by the game's frames.
em.execute("__es = Enum.EditModeSystem; Enum.EditModeSystem = nil; __dlg:AttachToSystemFrame(FocusFrame)")
check(em.eval("__ns.EditMode.State().current") == "focus", "without the game's enums, told by its frames")
em.execute("Enum.EditModeSystem = __es")
check(em.eval("__changed(__before, __keys(__dlg))") == "", "still nothing written on the dialog")

# Edit Mode loaded after us: hooked when it loads.
el = session()
check(not el.eval("__ns.EditMode.State().installed"), "no dialog yet: not hooked")
el.execute(EDIT_MODE + """
    __keysBefore = {}; for k, v in pairs(EditModeSystemSettingsDialog) do __keysBefore[k] = v end
    __fire('ADDON_LOADED', 'Blizzard_EditMode')""")
check(el.eval("""(function()
        local d, out = EditModeSystemSettingsDialog, {}
        for k, v in pairs(d) do if __keysBefore[k] ~= v then out[#out + 1] = tostring(k) end end
        for k in pairs(__keysBefore) do if d[k] == nil then out[#out + 1] = '-' .. tostring(k) end end
        return table.concat(out, ',')
    end)()""") == "UpdateExtraButtons", "hooking changes only the dialog's UpdateExtraButtons, wrapped by hooksecurefunc")
el.execute("EditModeSystemSettingsDialog:AttachToSystemFrame(PlayerFrame)")
check(el.eval("__ns.EditMode.State().installed") and el.eval("__ns.EditMode.State().panels.player.frame.shown"),
      "Edit Mode loaded after us: hooked then")
# Shown again without an update of the dialog (its parent hidden and shown, Alt+Z): it follows the settings again.
el.execute("UIParent:Hide(); UIParent:Show(); __settings.playerPower:SetValue(false)")
check(el.eval("__ns.EditMode.State().current") == "player"
      and el.eval("__ns.EditMode.State().panels.player.checks.playerPower.checked") is False,
      "the box hidden and shown again with its parent: the panel follows the settings still")
el.execute("__settings.playerPower:SetValue(true)")
# A panel that fails to build, with an error handler as the client's (it shows the error and carries on, to the
# layout): its error shown once, no panel left in the box, and not built again every update.
el.execute("""__frameFn = __ns.Editor.Frame
    __ns.Editor.Frame = function(id) if id == 'pet' then error('broken') end return __frameFn(id) end
    __errors = {}; __handler = geterrorhandler
    geterrorhandler = function() return function(e) table.insert(__errors, tostring(e)) end end
    __dlg = EditModeSystemSettingsDialog
    __dlg:AttachToSystemFrame(PetFrame)""")
check(el.eval("#__errors") == 1 and el.eval("__ns.EditMode.State().current") is None
      and el.eval("__ns.EditMode.State().panels.pet") is None
      and not el.eval("__ns.EditMode.State().panels.player.frame.shown")
      and el.eval("__dlg.steps[#__dlg.steps]") == "size",
      "a panel that fails to build: its error shown, the box laid out without any panel, the Player's hidden")
el.execute("__dlg:UpdateDialog(PetFrame)")
check(el.eval("#__errors") == 1, "and not built again on the next update")
el.execute("__ns.Editor.Frame = __frameFn; geterrorhandler = __handler")
check(not any("Error" in m for m in chat(em) + chat(el)), "no errors")

if failures:
    print(f"\n{len(failures)} check(s) failed:")
    for f in failures:
        print("  -", f)
    sys.exit(1)
print("\nok")
