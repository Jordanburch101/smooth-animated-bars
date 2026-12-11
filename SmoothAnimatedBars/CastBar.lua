-- The liquid in the game's cast bars, asked for: the player's (PlayerCastingBarFrame,
-- Blizzard_UIPanels_Game/Shared/CastingBarFrame.lua on Forever's branch) and the target's and focus's (their frames'
-- spellbar, TargetSpellBarTemplate in Blizzard_UnitFrame/Mainline/TargetFrame.xml: the same CastingBarMixin, smaller).
-- Each on or off (castBar, targetCastBar, focusCastBar), all three in the same colour for each cast type (castColor,
-- castChannelColor, castInterruptedColor, castCraftColor: Game Colour is the game's gold, green and red, and Artisan
-- for crafting). docs/findings/cast-bar.md says what is known.
--
-- A cast bar is a StatusBar the game's own Lua fills every frame (CastingBarMixin:OnUpdate), so each is one more bar of
-- Bars.lua's (Bars.AddSpot): our hidden bar takes its value every frame, unsmoothed (exact), and the liquid's front sits
-- on its fill's edge, under the game's spark. Its border, spark, flash and text are textures of the bar itself, so the
-- liquid sorts among them, under them (cast).
--
-- Which look shows is told by the cast events' names, on a frame of ours for each unit: the game's own idea of it (the
-- bar's barType) is secret-wrapped for units whose casting is secret (WrapValueInSpellCastSecrecy), and is never read;
-- the events' arguments can be secret too, and are never compared then. So an uninterruptible cast (known only from a
-- secret) shows as a cast. Nothing of the game's bars is hooked or written; only their fill's alpha, as on every bar.

local _, ns = ...

local CastBar = {}
ns.CastBar = CastBar

-- Game Colour for each cast type: the themes made after the game's art (Themes.lua), gold for a cast, green for a
-- channel, red once interrupted or failed, and a look of its own for crafting (the game's ApplyingCrafting bar type;
-- asked for).
CastBar.THEMES = { cast = "spellfire", channel = "emerald", interrupted = "crimson", craft = "artisan" }
-- How hard the liquid splashes when a cast completes, and when it is interrupted (Liquid:Splash's intensity), and how
-- much of the bar's length, from its front back, the motes come off.
CastBar.FINISH = 0.9
CastBar.INTERRUPT = 0.45
CastBar.SPAN = 0.35
-- After an interrupt, the look goes back to a cast's once the game's bar has faded (its hold and fade take about a
-- second and a half): Edit Mode shows the bar with no cast going, and should not show it red.
CastBar.REDO_AFTER = 2.5

-- Whether an event's argument came secret (never compared then: Forever may keep a unit's casting secret).
local function Secret(v) return issecretvalue ~= nil and issecretvalue(v) end

-- The colour a cast type shows (the setting picked for it, or one being tried in the editor): Game Colour is the
-- game's for that type.
function CastBar.Choice(kind)
    local choice = ns.Core.ColorChoice("cast", kind)
    if choice == nil or choice == "game" or choice == "same" then return CastBar.THEMES[kind] or CastBar.THEMES.cast end
    return choice
end

-- The cast bars: each unit's on/off setting, how its bar is found, the event that puts another unit on it (the game
-- then looks the new unit's cast up again, TargetSpellBarMixin:OnEvent) and our state of it: the cast type showing
-- (kind, a key of THEMES), the cast going ("cast" with its castGUID, or "channel", else nil: a failure or an interrupt
-- shows only while one is going, as HandleInterruptOrSpellFailed asks, and a cast's completion only for its own GUID,
-- an instant cast during it succeeding too).
local function Spellbar(frame)
    local f = rawget(_G, frame)
    local bar = type(f) == "table" and f.spellbar
    return bar or rawget(_G, frame .. "SpellBar")
end
CastBar.UNITS = {
    { unit = "player", key = "castBar", label = "player cast bar",
      find = function() return rawget(_G, "PlayerCastingBarFrame") end },
    { unit = "target", key = "targetCastBar", label = "target cast bar", change = "PLAYER_TARGET_CHANGED",
      find = function() return Spellbar("TargetFrame") end },
    { unit = "focus", key = "focusCastBar", label = "focus cast bar", change = "PLAYER_FOCUS_CHANGED",
      find = function() return Spellbar("FocusFrame") end },
}
CastBar.BY_UNIT = {}

-- Our state of a unit's bar while its liquid shows, else nil: the taller bar's while it is in use (CastBar.Tall).
local function Live(bar)
    local b = bar and ns.Bars.stateOf[bar]
    if b and b.live and not b.err then return b end
end
local function State(u)
    return Live(u.tall) or Live(u.find())
end

-- The cast type showing on a unit's bar now: its liquid takes its look, on the taller bar too.
local function Show(u, kind)
    if u.kind == kind then return end
    u.kind = kind
    local bar = u.find()
    if bar then ns.Bars.Recolor(bar) end
    if u.tall then ns.Bars.Recolor(u.tall) end
end

-- Red after an interrupt until the next cast, or until the bar has faded: only this interrupt's timer clears it, not an
-- earlier one's running out just after a second interrupt (a review found it).
local function Interrupted(u)
    -- The game then fills the bar to full (ApplyInterruptFilledState), a channel's too: read as a cast's from here, so
    -- its particles stay up through the fade rather than reading a full bar as a channel run out.
    u.channel = false
    Show(u, "interrupted")
    u.redo = (u.redo or 0) + 1
    local redo = u.redo
    C_Timer.After(CastBar.REDO_AFTER, function()
        if u.redo == redo and not u.going and u.kind == "interrupted" then Show(u, "cast") end
    end)
end

-- A burst off the front of the bar, where the game's fill ends: on a cast's completion and its interruption. Only on
-- a bar in sight (an instant spell has no bar showing).
local function Splash(u, intensity)
    local b = State(u)
    if not b or b.sight ~= "shown" then return end
    b.liquid:Splash(intensity, b.width * (1 - CastBar.SPAN), b.width)
end

-- Whether a cast or channel going is crafting: the info's sixth return, isTradeSkill, as the game's bar reads it
-- (GetEffectiveType, which checks it first and leaves it unwrapped). A secret answer is never compared: it shows as the
-- plain cast or channel. Only the player's bar shows crafting at all (the target's and focus's are set up with
-- showTradeSkills false, TargetFrame.lua).
local function Crafting(info, unit)
    local ok, _, _, _, _, _, trade = pcall(info, unit)
    return ok and not Secret(trade) and trade == true
end

-- Another unit on the bar (a new target or focus): its cast looked up as the game's bar does, a name there (or a secret
-- one) meaning a cast going. Never a truth test on a secret.
local function Present(v) return Secret(v) or v ~= nil end
local function LookUp(u)
    local okC, channel = pcall(UnitChannelInfo, u.unit)
    local okS, spell, _, _, _, _, _, castID = pcall(UnitCastingInfo, u.unit)
    -- Crafting only on the player's bar: the target's and focus's hide theirs for a trade skill.
    local craft = u.unit == "player"
    if okC and Present(channel) then
        u.going, u.guid, u.channel = "channel", nil, true
        Show(u, craft and Crafting(UnitChannelInfo, u.unit) and "craft" or "channel")
    elseif okS and Present(spell) then
        -- Its castID (the seventh return) is the GUID its events carry, as the game's bar keeps it; none, or a
        -- secret one, and its completion is taken as its own.
        u.going, u.guid, u.channel = "cast", castID, false
        Show(u, craft and Crafting(UnitCastingInfo, u.unit) and "craft" or "cast")
    else
        u.going, u.guid, u.channel = nil, nil, false
        Show(u, "cast")
    end
end

-- Whether an event is about the cast going, as the game's bar asks (castID == self.castID). A secret GUID cannot be
-- compared: taken as the cast's own, as is any where the cast's own is not known.
local function Own(u, guid)
    return Secret(guid) or Secret(u.guid) or u.guid == nil or (guid ~= nil and guid == u.guid)
end

-- A cast's stop may come just before its success (as Dots.lua and Heals.lua allow for): that still counts for a cast
-- stopped this recently (a review found the landing splash lost that way round). Only its success: the game's bar
-- never reads one, while after a stop it ignores a failure or interrupt (no longer casting) and fades gold, so the
-- liquid does too (a later review).
CastBar.STOP_GRACE = 0.5
local function Landing(u, guid)
    if u.going == "cast" then return Own(u, guid) end
    return u.stoppedAt ~= nil and GetTime() - u.stoppedAt < CastBar.STOP_GRACE and Own(u, guid)
end

-- Whether a cast starting is crafting: only the player's bar shows a trade skill (the target's and focus's hide
-- their bar for one), so only the player's takes the look.
local function CraftLook(u, info)
    return u.unit == "player" and Crafting(info, u.unit)
end

local function OnEvent(u, event, _, guid, _, interruptedBy)
    if event == u.change then
        u.stoppedAt = nil
        LookUp(u)
    elseif event == "UNIT_SPELLCAST_START" then
        -- A crafting cast is a cast all the same (its completion, its build up): only its look differs.
        u.going, u.guid, u.channel, u.stoppedAt = "cast", guid, false, nil
        Show(u, CraftLook(u, UnitCastingInfo) and "craft" or "cast")
    elseif event == "UNIT_SPELLCAST_CHANNEL_START" then
        u.going, u.guid, u.channel, u.stoppedAt = "channel", nil, true, nil
        Show(u, CraftLook(u, UnitChannelInfo) and "craft" or "channel")
    elseif event == "UNIT_SPELLCAST_SUCCEEDED" then
        -- A cast's completion (a channel's comes at its stop); an instant spell during it succeeds too.
        if Landing(u, guid) then
            u.going, u.stoppedAt = nil, nil
            Splash(u, CastBar.FINISH)
        end
    elseif event == "UNIT_SPELLCAST_STOP" then
        if u.going == "cast" and Own(u, guid) then u.going, u.stoppedAt = nil, GetTime() end
    elseif event == "UNIT_SPELLCAST_CHANNEL_STOP" then
        if u.going ~= "channel" then return end
        u.going = nil
        -- A channel stopped by another's interrupt says who did it (interruptedBy); one run to its end does not.
        -- A secret one is someone's.
        if Present(interruptedBy) then
            Interrupted(u)
            Splash(u, CastBar.INTERRUPT)
        else
            Splash(u, CastBar.FINISH)
        end
    elseif u.going == "cast" and Own(u, guid) then
        -- Interrupted, or failed: the game shows both alike, only for the cast going (HandleInterruptOrSpellFailed:
        -- another spell pressed during a cast fails with its own GUID, and the cast goes on; a channel's interrupt
        -- comes at its stop).
        u.going, u.stoppedAt = nil, nil
        Interrupted(u)
        Splash(u, CastBar.INTERRUPT)
    end
end

-- How far a cast has gone (a channel's run out), 0 to 1, from the bar's own value; nil where the client keeps it secret
-- (an enemy's cast, perhaps). Never compared while secret.
function CastBar.Progress(u, bar)
    local v, lo, hi = bar:GetValue(), bar:GetMinMaxValues()
    if Secret(v) or Secret(lo) or Secret(hi) or type(v) ~= "number" or type(hi) ~= "number" then return nil end
    local span = hi - (lo or 0)
    if span <= 0 then return nil end
    local f = math.max(0, math.min(1, (v - (lo or 0)) / span))
    -- A channel runs out: the last run's kind, kept after it ends (u.channel), for a crafting channel's too.
    if u.channel then f = 1 - f end
    return f
end

-- Its theme's particles (Spellfire's sparks and flakes, Emerald's gas) build up as the cast nears its end, asked for
-- (they had come all at once as the cast began): a share growing with the cast's progress squared, and all of them
-- where the progress cannot be read.
CastBar.BUILD = 2
function CastBar.Update(u, b)
    local f = CastBar.Progress(u, b.bar)
    b.liquid.ambientGain = f and f ^ CastBar.BUILD or 1
    b.liquid.ownPace = true -- its veins flow at their own calm pace, not hurried by the fill (Liquid.lua)
    -- Your bar locked under the player frame or freed (Edit Mode's Cast Bar Underneath: the game's look changes), while
    -- it shows: the taller bar taken up or given back.
    if u.unit == "player" and CastBar.Tall.Wanted(u) ~= (u.tallOn or false) and not u.tallPending then
        u.tallPending = true
        C_Timer.After(0, function()
            u.tallPending = nil
            CastBar.Tall.Apply()
            ns.Bars.Apply()
        end)
    end
end

--------------------------------------------------------------------------------
-- Bar Height for your cast bar (castBarHeight), asked for "like we do with the health bars"
--------------------------------------------------------------------------------

-- Taller than the game's 11, your cast bar is a bar of ours drawn over the game's (TallFrames does the same for the unit
-- frames): a child of the game's bar, so it shows, hides, fades, shakes and scales (Edit Mode's Bar Size) with it,
-- grown upward from its bottom edge, so the game's text box, spell name and cast time stay where the game put them,
-- below it. It has the game's background, border and spark at its height (Preview.CastArt), and the liquid, on a spot
-- of its own (the game's bar's spot is not wanted meanwhile). Its frame level is above the game's bar, so the game's
-- background, border, fill and the glows and flashes it plays at its own 11 high are under ours. The game's pieces ours
-- redraws (its spark, which stands out above and below its bar, its background, border and fill: Tall.FadePieces) are
-- faded every frame, as the game shows them and its animations set their alpha, since half faded with the bar they
-- showed through ours; and given their alpha back with the game's height. Locked under the player frame (the game's
-- UNITFRAME look, Cast Bar Underneath) the game's bar is left as it is. The target's and focus's: not yet.
local Tall = { BASE = 11, MAX = 30 }
CastBar.Tall = Tall

function Tall.Height()
    local h = tonumber(ns.Core.Get("castBarHeight")) or Tall.BASE
    return math.max(Tall.BASE, math.min(Tall.MAX, math.floor(h + 0.5)))
end

-- Whether a unit's bar is drawn taller: your cast bar on, a height not the game's, in its own place.
function Tall.Wanted(u)
    if u.unit ~= "player" or not ns.Core.Get(u.key) or Tall.Height() <= Tall.BASE then return false end
    local gb = u.find()
    return gb ~= nil and gb.look ~= "UNITFRAME"
end

-- The game's pieces ours draws again at its height, set to an alpha: its background and border (kept once found) and its
-- fill, asked for each time, as Bars.lua's HideGameFill does (the game sets its fill's art at every cast's start and
-- end, and the texture might not stay the same one). The text box stays the game's, below ours.
Tall.pieces = {} -- the game's bar -> its background and border (kept here: nothing is written onto the game's frames)
function Tall.FadePieces(gb, alpha)
    local p = Tall.pieces[gb]
    if not p then
        p = {}
        for _, piece in ipairs({ gb.Background, gb.Border }) do
            if type(piece) == "table" and piece.SetAlpha then p[#p + 1] = piece end
        end
        Tall.pieces[gb] = p
    end
    for i = 1, #p do p[i]:SetAlpha(alpha) end
    local fill = gb:GetStatusBarTexture()
    if fill then fill:SetAlpha(alpha) end
end

-- Each frame while it shows: our bar takes the game's range and value (secret or not: only handed to the widget), and
-- our spark shows while the game's does, in its colour (red once interrupted), the game's faded.
local function Mirror(u)
    local f, gb = u.tall, u.find()
    if not gb then return end
    if gb.look == "UNITFRAME" and not u.tallPending then -- locked under the player frame: the game's bar again
        u.tallPending = true
        C_Timer.After(0, function()
            u.tallPending = nil
            Tall.Apply()
            ns.Bars.Apply()
        end)
    end
    f:SetMinMaxValues(gb:GetMinMaxValues())
    f:SetValue(gb:GetValue())
    -- The game's pieces ours redraws faded, every frame: under ours they are hidden, but as the game fades its bar out
    -- (ours, its child, with it) they showed through ours half faded (seen in game: its border's top edge across ours,
    -- "the original bar can be seen briefly on the fade out"). Its fill too: its liquid is on ours meanwhile, so
    -- Bars.lua has given its alpha back.
    Tall.FadePieces(gb, 0)
    local spark, art = gb.Spark, f.art
    if spark then
        spark:SetAlpha(0)
        local ok, shown = pcall(spark.IsShown, spark)
        if ok and Secret(shown) then
            if not pcall(art.spark.SetAlphaFromBoolean, art.spark, shown, 1, 0) then art.spark:SetAlpha(1) end
        else
            art.spark:SetAlpha(ok and shown and 1 or 0)
        end
    end
    local atlas = u.kind == "interrupted" and "ui-castingbar-pip-red" or "ui-castingbar-pip"
    if art.sparkAtlas ~= atlas then ns.Preview.CastSparkAtlas(art, atlas) end
end

-- Edit Mode's box round your cast bar (gf.Selection), asked for: anchored once by the game from the bar's top left to
-- 12 under its bottom right (EditModeCastBarSystemMixin:AnchorSelectionFrame), so it outlined the game's 11 high bar
-- inside our taller one. While ours shows it is re-anchored to the game's bar with its top raised by however much
-- taller ours is, and given the game's own offsets back after, as TallFrames does for the frames' boxes (SyncSelection;
-- its ReadBox, SameBox and SetBox). Out of combat only (pending till then); nothing of Edit Mode's called or hooked.
-- The game's own box is read whenever the box is not the one we set (it anchors it anew when the bar is locked to the
-- player frame or freed).
function Tall.SyncSelection(u, want)
    local gb = u.find()
    local sel = gb and gb.Selection
    local TF = ns.TallFrames
    if type(sel) ~= "table" or not TF then return end
    if InCombatLockdown() then
        u.selPending = true
        return
    end
    u.selPending = nil
    local ok, cur = pcall(TF.ReadBox, sel, gb)
    if not (ok and cur) then return end
    if want then
        if not TF.SameBox(cur, u.selSet) then u.selOrig = cur end
        local o = u.selOrig
        local box = { o[1], o[2] + (Tall.Height() - Tall.BASE), o[3], o[4] }
        if not TF.SameBox(cur, box) then pcall(TF.SetBox, sel, gb, box) end
        u.selSet = box
    else
        if u.selOrig and TF.SameBox(cur, u.selSet) then pcall(TF.SetBox, sel, gb, u.selOrig) end
        u.selSet = nil
    end
end

-- Our bar for a unit, built the first time it is wanted.
function Tall.Build(u)
    if u.tall then return u.tall end
    local gb = u.find()
    if not gb then return nil end
    local f = CreateFrame("StatusBar", nil, gb)
    f:SetPoint("BOTTOMLEFT", gb, "BOTTOMLEFT")
    f:SetPoint("BOTTOMRIGHT", gb, "BOTTOMRIGHT")
    -- Its width is the game's bar's by those anchors; given too where it reads plainly (the mock sizes by it).
    local ok, w = pcall(gb.GetWidth, gb)
    if ok and not Secret(w) and type(w) == "number" and w > 0 then f:SetWidth(w) end
    f:SetHeight(Tall.BASE)
    f:SetStatusBarTexture("ui-castingbar-filling-standard")
    f:SetMinMaxValues(0, 1)
    f:SetValue(0)
    f.art = ns.Preview.CastArt(f)
    -- Its spark on its fill's edge, wherever the game's value puts it (no arithmetic on the value).
    f.art.spark:SetPoint("CENTER", f:GetStatusBarTexture(), "RIGHT", 0, 0)
    f:SetScript("OnUpdate", function() Mirror(u) end)
    f:Hide()
    u.tall = f
    return f
end

-- Taken up or given back for each unit, as its settings and the game's look say (Core's ApplyBars, before the bars).
function Tall.Apply()
    for _, u in ipairs(CastBar.UNITS) do
        local on = Tall.Wanted(u)
        if on then
            local f = Tall.Build(u)
            if f then
                local h = Tall.Height()
                f:SetHeight(h)
                ns.Preview.CastArtHeight(f.art, h)
                f:Show()
                Mirror(u)
                Tall.SyncSelection(u, true)
            end
        elseif u.tall and u.tallOn then
            u.tall:Hide()
            local gb = u.find()
            if gb then -- the game's pieces given back (its fill hidden again by Bars.lua if its liquid comes back)
                if gb.Spark then gb.Spark:SetAlpha(1) end
                Tall.FadePieces(gb, 1)
            end
            Tall.SyncSelection(u, false)
        end
        u.tallOn = on and u.tall ~= nil
    end
end

-- The box checked again once a second while ours is in use (the game may anchor it anew: Edit Mode opened, the bar
-- locked or freed), and out of combat when it waited for that.
local selTicker = CreateFrame("Frame")
selTicker:RegisterEvent("PLAYER_REGEN_ENABLED")
selTicker:SetScript("OnEvent", function()
    for _, u in ipairs(CastBar.UNITS) do
        if u.selPending then Tall.SyncSelection(u, u.tallOn or false) end
    end
end)
-- Whether ours is wanted is looked at again too: the bar locked under the player frame or freed (an Edit Mode layout
-- applied) while no cast is going, when neither the liquid nor ours looks at it (a review found the game's pieces left
-- faded till the next cast).
C_Timer.NewTicker(1, function()
    local changed = false
    for _, u in ipairs(CastBar.UNITS) do
        if u.unit == "player" and Tall.Wanted(u) ~= (u.tallOn or false) then changed = true end
    end
    if changed then
        Tall.Apply()
        ns.Bars.Apply()
    end
    for _, u in ipairs(CastBar.UNITS) do
        if u.tallOn then Tall.SyncSelection(u, true) end
    end
end)

-- Each unit's cast events, on a frame of its own, listened to only while its liquid is wanted.
CastBar.EVENTS = { "UNIT_SPELLCAST_START", "UNIT_SPELLCAST_CHANNEL_START", "UNIT_SPELLCAST_SUCCEEDED",
                   "UNIT_SPELLCAST_STOP", "UNIT_SPELLCAST_CHANNEL_STOP", "UNIT_SPELLCAST_INTERRUPTED",
                   "UNIT_SPELLCAST_FAILED" }
for _, u in ipairs(CastBar.UNITS) do
    u.kind = "cast"
    u.events = CreateFrame("Frame")
    u.events:SetScript("OnEvent", function(_, ...) OnEvent(u, ...) end)
    local function Spot(fields)
        local spot = { key = u.key, frame = "cast", unit = u.unit, kind = "cast", label = u.label, optional = true,
                       exact = true, cast = true, effects = "castBar", -- every cast bar takes the Casts card's effects
                       choice = function() return CastBar.Choice(u.kind) end, find = u.find,
                       gameTheme = function() return CastBar.THEMES[u.kind] or CastBar.THEMES.cast end,
                       update = function(b) CastBar.Update(u, b) end }
        for k, v in pairs(fields) do spot[k] = v end
        ns.Bars.AddSpot(spot)
        return spot
    end
    -- The game's bar, while it is not drawn taller; and your taller bar (CastBar.Tall), while it is.
    u.spot = Spot({ want = function() return ns.Core.Get(u.key) and not Tall.Wanted(u) end })
    if u.unit == "player" then
        -- Its front sliced for the tallest it can be: built at one height and stretched to another, the slices stepped
        -- (asked: "the leading edge is not scaling well").
        u.tallSpot = Spot({ label = u.label .. " (taller)", want = function() return Tall.Wanted(u) end,
                            find = function() return Tall.Build(u) end, rows = ns.Liquid.RowsFor(Tall.MAX) })
    end
    CastBar.BY_UNIT[u.unit] = u
end
CastBar.OnEvent = OnEvent
-- The player's events frame, and all three (for the tests).
CastBar.events = CastBar.BY_UNIT.player.events
CastBar.ours = {}
for _, u in ipairs(CastBar.UNITS) do CastBar.ours[u.events] = true end

-- Called whenever the bars are applied (Core's ApplyBars: at login and when a bar's setting changes), before the bars.
function CastBar.Listen()
    Tall.Apply()
    for _, u in ipairs(CastBar.UNITS) do
        local on = ns.Core.Get(u.key) and true or false
        for _, event in ipairs(CastBar.EVENTS) do
            if on then
                u.events:RegisterUnitEvent(event, u.unit)
            else
                u.events:UnregisterEvent(event)
            end
        end
        if u.change then
            if on then u.events:RegisterEvent(u.change) else u.events:UnregisterEvent(u.change) end
        end
        -- A cast already going on the unit: the player's too (a /reload, or the bar turned on, mid-channel).
        if on and not u.listening then LookUp(u) end
        u.listening = on
        if not on then u.going, u.guid, u.stoppedAt = nil, nil, nil end
    end
end
