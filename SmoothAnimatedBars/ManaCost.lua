-- The mana the spell being cast will cost (the manaCost setting): a liquid of its own ahead of the player's mana, violet
-- and calm as the cast starts, brighter and stirred by lightning as it goes on, bursting into sparks as the spell lands.
-- Cut short, it fizzles out as the mana rises back through it.
-- The game shows the same as a flat segment (ManaCostPredictionBar): from the cast's start it takes the cost off the bar
-- (UnitFrameManaBar_Update, and the Personal Resource Display's UpdatePower) and lays the segment over the gap. So ours
-- shows only while the game shows its segment, whose texture is transparent meanwhile, and only for spells with a cast
-- time, as the game's.
-- Mana is secret and the cost may be, so the client lays it out: a hidden bar on the bar's own range takes the cost, from
-- the edge of the mana's own liquid (Bars.Edge). The game takes the cost off as this adds it, both eased by the client,
-- so where the mana was before the cast stays put. HealMarker.lua builds and layers the liquid as it does its own, on the
-- player frame, the Personal Resource Display and our taller player frame. Other addons' bars are left alone: they do not
-- take the cost off the bar as the game does.
-- Its colour can be any theme (manaCostColor), charging up in that theme's own colours and bursting into its own
-- particles, and the burst can be off (manaCostBurst). The editor's examples cast in their scenes to show it (Demo).

local _, ns = ...

local ManaCost = {}
ns.ManaCost = ManaCost

local Kit = ns.HealMarker.Kit
local MANA = Enum and Enum.PowerType and Enum.PowerType.Mana or 0
local INTERPOLATION = Enum and Enum.StatusBarInterpolation and Enum.StatusBarInterpolation.ExponentialEaseOut

local ASSUMED = 2.5         -- seconds a cast is taken to last where the client will not say
local LAND_FADE = 0.3       -- seconds the liquid takes to go as the spell lands, its sparks flying on
local CANCEL_FADE = 0.4     -- and as the cast is cut short
local LINGER = 4.5          -- seconds after a cast its last particles have to go by themselves (snow lives longest), at
                            -- the liquid's own pace (Animation Speed)
local FIT_EVERY = 0.1       -- seconds between looks at the bar's range and size during a cast
local SUCCESS_AFTER = 0.3   -- a success this soon after the cast's stop is still that cast's
local OVERDUE = 0.5         -- seconds past its length a cast is asked after, should its end never be heard
local SPLASH_START = 0.35
local BURSTS, BURST = 3, 1.2 -- splashes as the spell lands, and how big
local BURSTS_BIG = 1        -- of particles other than thin sparks: three of snow or leaves hid the health's number
local BURST_REACH = 20      -- px behind the liquid's end the sparks start in (its width is secret)
-- As the cast goes on (its progress squared): the liquid's energy, its lightning (by progress) and how far its front
-- turns to HOT.
local ENERGY_FROM, ENERGY, STORM, HEAT = 0.1, 0.75, 1.9, 0.45
local HOT = { fillB = { 0.90, 0.66, 1.00 }, tip = { 1, 1, 1 }, glow = { 0.95, 0.90, 1.00 } }
local LOOK = {
    fillA = { 0.34, 0.08, 0.66 }, fillB = { 0.58, 0.20, 0.95 }, tip = { 0.80, 0.80, 1.00 }, glow = { 0.60, 0.55, 1.00 },
    swirlA = { 0.85, 0.55, 1.00 }, swirlB = { 0.60, 0.50, 1.00 },
    splashFrom = { 1.00, 0.95, 1.00 }, splashTo = { 0.60, 0.55, 1.00 },
    burst = { texture = "Spark", orient = true, wander = 60, buoyancy = 20, drag = 1.2 },
}
local TRACE_LINES = 12

local enabled = false
local markers = {} -- by bar
local cast         -- the cast shown, or the last one while it goes: { guid, spellID, cost, startedAt, length, phase =
                   -- "casting", "landed" or "cancelled", at = when that began, stopped = its stop was heard }
local lines = {}
local demos = {}   -- the examples' (Demo), by bar
local driver = CreateFrame("Frame")
driver:Hide()

local function Secret(v)
    return issecretvalue and issecretvalue(v) or false
end

local function Trace(msg)
    lines[#lines + 1] = string.format("%.1f %s", GetTime(), msg)
    if #lines > TRACE_LINES then table.remove(lines, 1) end
end

-- A theme's particles as this liquid throws them. Most themes spread theirs along the whole liquid, which reaches back
-- under all of the mana, and nothing cuts them here (HealMarker.lua, spec.sparks): off the front alone, and fewer.
local FRONT_SHARE = 0.3
local function FrontOnly(ambient)
    if type(ambient) ~= "table" then return ambient end
    local out = {}
    for i, em in ipairs(ambient) do
        local own = {}
        for k, v in pairs(em) do own[k] = v end
        if em.area ~= "front" and em.area ~= "vapour" then
            own.area, own.rate, own.energyRate = "front", em.rate * FRONT_SHARE, (em.energyRate or 0) * FRONT_SHARE
        end
        out[i] = own
    end
    return out
end

local function Whiter(c, k)
    return { c[1] + (1 - c[1]) * k, c[2] + (1 - c[2]) * k, c[3] + (1 - c[3]) * k }
end

-- Its own look, whatever is picked for it (the editor's Default tile).
function ManaCost.DefaultTheme()
    if not getmetatable(LOOK) then setmetatable(LOOK, { __index = ns.Bars.Theme("arcane") }) end
    return LOOK
end

-- The theme picked for a marker, and what its front turns to as it charges up. A theme that works its colours out each
-- frame (Prismatic) shows no inflow (Liquid:Draw), so its own are turned paler as they come.
local function Theme(m)
    local choice = ns.Core.EffectChoice("manaCostColor")
    if not choice or choice == "default" or not ns.Themes.list[choice] then return ManaCost.DefaultTheme(), HOT end
    local base = ns.Bars.Theme(choice)
    local theme = setmetatable({ ambient = FrontOnly(base.ambient) }, { __index = base })
    if base.Colors then
        function theme.Colors(_, t, full)
            local a, b, accent = base:Colors(t, full)
            local heat = m.heat or 0
            if heat > 0 then
                b = Whiter(b, 0.5 * heat)
                if accent then accent = Whiter(accent, 0.6 * heat) end
            end
            return a, b, accent
        end
    end
    return theme,
        { fillB = Whiter(base.fillB, 0.5), tip = HOT.tip, glow = Whiter(base.glow, 0.6) }
end

local function Dress(m)
    local theme
    theme, m.hot = Theme(m)
    m.liquids[1].liquid:SetInflow(nil)
    m.liquids[1].liquid:SetTheme(theme)
    m.heat = 0
end

-- Whether a spell costs mana, and how much, which may be secret (so never compared, not with nil either). A cost of a
-- kind the client will not name is left to the game's segment to answer for (Wanted).
local function CostOf(spellID)
    local read = C_Spell and C_Spell.GetSpellPowerCost
    if not read then return false end
    local ok, costs = pcall(read, spellID)
    if not ok or type(costs) ~= "table" then return false end
    for _, c in ipairs(costs) do
        if Secret(c.type) or c.type == MANA then
            local cost = c.cost
            if Secret(cost) then return true, cost end
            return type(cost) == "number" and cost > 0, cost
        end
    end
    return false
end

-- When the cast began and how long it is, by GetTime's clock; assumed where the client keeps either secret.
local function Times()
    local ok, _, _, _, from, to = pcall(UnitCastingInfo, "player")
    if ok and not Secret(from) and not Secret(to) and type(from) == "number" and type(to) == "number" and to > from then
        return from / 1000, (to - from) / 1000
    end
    return nil
end

-- Whether the player is still casting, as the client says (its answer may be secret, so only its type is looked at).
local function StillCasting()
    local ok, name = pcall(UnitCastingInfo, "player")
    return ok and type(name) ~= "nil"
end

local function Land()
    cast.phase, cast.at, cast.stopped = "landed", GetTime(), nil
    Trace("LANDED")
end

local function Cancel()
    cast.phase, cast.at, cast.stopped = "cancelled", GetTime(), nil
    Trace("CANCELLED")
end

-- The game's segment on a bar: what says whether it shows (our taller frames' copy stands for the game's), and the
-- texture kept transparent while ours shows. The player frame's is a frame with a Fill, the Personal Resource Display's
-- a texture.
local function Segment(bar)
    local seg = bar.ManaCostPredictionBar
    if type(seg) ~= "table" or not seg.IsShown then return nil end
    return seg.MirrorOf or seg, type(seg.Fill) == "table" and seg.Fill or seg
end

-- Whether ours can show on a marker's bar (it shows mana and has the liquid), and whether it should: while the game shows
-- its segment there (a secret answer counts).
local function CanShow(m)
    if not ns.Bars.IsLive(m.bar) or ns.Bars.Sight(m.bar) ~= "shown" then return false end
    if m.demo then return enabled end
    return Kit.ManaShown()
end

local function Wanted(m)
    if m.demo then return true end
    local asked = Segment(m.bar)
    if not asked then return false end
    local ok, shown = pcall(asked.IsShown, asked)
    if not ok then return false end
    return Secret(shown) or shown == true
end

local function GameSegment(m, alpha)
    local _, fill = Segment(m.bar)
    if fill then Kit.AlphaTo(fill, alpha) end
end

local function Hide(m)
    m.on, m.phase, m.lostAt = false, nil, nil
    if not m.clip:IsShown() then return end
    m.clip:Hide()
    local d = m.liquids[1]
    d.run:SetValue(0)
    d.pool:Hide()
    d.liquid:HideAll()
    GameSegment(m, 1)
end

local function SetRun(d, value)
    if INTERPOLATION then d.run:SetValue(value, INTERPOLATION) else d.run:SetValue(value) end
end

-- The liquid laid out for the bar's range and size as they are: a buff can raise the most mana in mid-cast.
local function Fit(m)
    local d, bar = m.liquids[1], m.bar
    local w, h = ns.Bars.Size(bar, m.width, m.height)
    if (w ~= m.width or h ~= m.height) and w >= 1 and h >= 1 then
        m.width, m.height = w, h
        d.run:SetWidth(w)
        d.mover:SetWidth(w)
        d.seam.mover:SetWidth(w)
        d.liquid:SetSize(w + Kit.ROOM, h)
    end
    d.run:SetMinMaxValues(bar:GetMinMaxValues())
end

-- The liquid grows in from the mana's edge as the game draws the mana back.
local function Begin(m, cast)
    local d = m.liquids[1]
    Fit(m)
    m.on, m.phase, m.heat, m.fit, m.alpha, m.from = true, "casting", 0, 0, 1, 1
    m.clip:Show()
    Kit.Raise(m)
    Kit.Layer(m)
    d.run:SetValue(0)
    SetRun(d, cast.cost)
    d.pool:SetAlpha(1)
    d.pool:Show()
    local liquid = d.liquid
    liquid:SetInflow(nil)
    liquid.energy, liquid.charge = 0, 0
    liquid.ambientGain = 1
    liquid:Snap(m.width)
    liquid:Splash(SPLASH_START, m.width - 8, m.width)
end

-- The front turned toward HOT by mix, given to the liquid once it has moved enough to see.
local function Heat(m, mix)
    if math.abs(mix - m.heat) < 0.02 then return end
    m.heat = mix
    m.liquids[1].liquid:SetInflow(mix > 0 and m.hot or nil, mix)
end

local function Burst(m)
    if not ns.Core.Get("manaCostBurst") then return end
    local liquid = m.liquids[1].liquid
    for _ = 1, liquid.burst.texture == "Spark" and BURSTS or BURSTS_BIG do
        liquid:Splash(BURST, m.width - BURST_REACH, m.width)
    end
end

-- One marker's frame of a cast (the player's, or an example's, which says how far along it is itself: progress).
local function Step(m, dt, cast)
    local d = m.liquids[1]
    local liquid = d.liquid
    local now, phase, at = GetTime(), cast.phase, cast.at
    -- The game can take its segment back while the cast goes on: the Personal Resource Display does as any other spell is
    -- pressed (its UNIT_SPELLCAST_FAILED sets the cost to 0), its mana rising again. Ours then goes there as in a cast cut
    -- short, from m.lostAt, and comes again should the segment.
    if phase == "casting" then
        if not CanShow(m) then return Hide(m) end
        if Wanted(m) then
            m.lostAt = nil
        elseif m.on then
            m.lostAt = m.lostAt or now
            phase, at = "cancelled", m.lostAt
        else
            return
        end
    elseif m.lostAt then
        -- Lost just now: it went with the cast's end, as ever.
        if now - m.lostAt > SUCCESS_AFTER then phase, at = "cancelled", m.lostAt else m.lostAt = nil end
    end
    if phase == "casting" then
        if m.on and m.phase ~= "casting" then m.on = false end -- the last cast's liquid still going: begun again
        if not m.on then Begin(m, cast) end
        m.fit = m.fit + dt
        if m.fit >= FIT_EVERY then
            m.fit = 0
            Fit(m)
            SetRun(d, cast.cost)
        end
        local p = cast.progress or math.min(1, math.max(0, (now - cast.startedAt) / cast.length))
        liquid:Warm(ENERGY_FROM + ENERGY * p * p)
        liquid:Storm(STORM * p)
        Heat(m, HEAT * p * p)
    elseif not m.on then
        return
    else
        if not CanShow(m) then return Hide(m) end
        if m.phase ~= phase then
            -- Landed after all, a moment after it began to fizzle out: back at its length, from the alpha it had come to.
            if m.phase == "cancelled" then d.run:SetValue(cast.cost) end
            m.phase, m.from = phase, m.alpha
            liquid.ambientGain = 0 -- a theme's own particles stop with it: nothing would hide them once it has gone
            if phase == "landed" then
                Burst(m)
            else
                liquid.charge = 0
                -- Drawn back into the mana as the game gives the cost back.
                SetRun(d, 0)
            end
        end
        local gone = now - at
        local left = 1 - gone / (phase == "landed" and LAND_FADE or CANCEL_FADE)
        if gone * (liquid.opts.speed or 1) >= LINGER or (left <= 0 and #liquid.liveMotes == 0) then return Hide(m) end
        Heat(m, math.min(m.heat, HEAT * math.max(0, left)))
        m.alpha = math.max(0, left) * m.from
        if left > 0 then d.pool:SetAlpha(m.alpha) elseif d.pool:IsShown() then d.pool:Hide() end
    end
    GameSegment(m, 0)
    local step = liquid:Due(dt)
    if step and d.pool:IsShown() then
        liquid:Update(step, m.width)
    elseif step then
        -- Gone but for its particles: only they are moved, on the liquid's own clock as Liquid:Update has it.
        step = step * (liquid.opts.speed or 1)
        liquid.t = liquid.t + step
        liquid:UpdateParticles(step)
    end
    Kit.DrawSeams(m)
end

local function OnUpdate(_, elapsed)
    local dt = math.min(elapsed, 0.1)
    if dt <= 0 or not cast then return end
    -- Stopped with no success by now (they come together): cut short, unless a cast still runs, as the game asks too. The
    -- end heard was then another press of the spell failing, whose GUID could not be read. One whose end is never heard
    -- (a loading screen) is asked after once it is overdue.
    if cast.phase == "casting" and (cast.stopped or GetTime() > cast.startedAt + cast.length + OVERDUE) then
        if StillCasting() then
            cast.stopped = nil
        elseif cast.maybeAt and GetTime() - cast.maybeAt < SUCCESS_AFTER then
            Land()
        else
            Cancel()
        end
    end
    local any = cast.phase == "casting"
    for _, m in pairs(markers) do
        if not m.err then
            local ok, err = pcall(Step, m, dt, cast)
            if not ok then
                m.err = tostring(err)
                pcall(Hide, m)
                ns.Core.Print("Error in the mana cost on the " .. m.label .. ", which is off until a reload: " .. m.err)
            end
            any = any or m.on
        end
    end
    if not any then
        cast = nil
        driver:Hide()
    end
end
driver:SetScript("OnUpdate", ns.Timed("mana cost", OnUpdate))

-- A marker on each of the player's mana bars that has the liquid. Frames on the game's bars are made out of combat, but
-- with the bars' own liquid (always: login, a reload in a fight or a setting changed, as Bars.Apply makes them then).
-- Asked again as each cast starts and as combat starts and ends, for a bar given its liquid since: our taller frame comes
-- after login. As combat starts nothing is locked yet (PLAYER_REGEN_DISABLED comes before InCombatLockdown).
local function Build(always)
    if InCombatLockdown() and not always then return end
    local function On(bar, label)
        if type(bar) ~= "table" or markers[bar] or not Segment(bar) then return end
        local edge = ns.Bars.Edge(bar)
        if not edge then return end
        local m = Kit.Build(bar, "cost", nil, Kit.ManaShown, label, nil, { cost = edge })
        if not m then return end
        Dress(m)
        markers[bar] = m
    end
    On(ns.Bars.Find("playerPower"), "player frame")
    for _, found in ipairs(ns.Bars.FindAll("prdPower")) do
        -- Not the mana under a druid's form, which the game gives no segment.
        if not found.manaOnly then On(found.bar, "Personal Resource Display") end
    end
    for _, t in ipairs(ns.TallFrames and ns.TallFrames.Bars() or {}) do
        if t.which == "player" and t.kind == "power" then On(t.bar, "taller player frame") end
    end
end

-- Whether nothing an event carries can be compared with the shown cast.
local function Unsure(guid, spellID)
    local function Blank(v) return Secret(v) or v == nil end
    return (Blank(guid) or Blank(cast.guid)) and (Blank(spellID) or Blank(cast.spellID))
end

-- Whether an event is the shown cast's own: by its GUID, and by its spell where the GUID cannot be read.
local function Own(guid, spellID)
    if not ns.HealMarker.SameCast(cast.guid, guid) then return false end
    if Secret(spellID) or Secret(cast.spellID) or spellID == nil or cast.spellID == nil then return true end
    return spellID == cast.spellID
end

local events = CreateFrame("Frame")
events:SetScript("OnEvent", ns.Timed("mana cost: events", function(_, event, _, guid, spellID)
    if event == "PLAYER_REGEN_ENABLED" or event == "PLAYER_REGEN_DISABLED" then return Build() end
    if event == "UNIT_SPELLCAST_START" then
        -- Casting from a form sends a second start with no GUID (EllesmereUI's note): the cast already shown.
        if type(guid) == "nil" and cast and cast.phase == "casting" then return end
        Build()
        -- A cast whose success could not be placed (Unsure) landed, now another starts.
        if cast and cast.phase == "casting" and cast.maybeAt and GetTime() - cast.maybeAt < SUCCESS_AFTER then Land() end
        local costs, cost = CostOf(spellID)
        if not costs then
            -- The last cast's sparks fly on; one still shown as casting has ended unheard.
            if cast and cast.phase == "casting" then Cancel() end
            return
        end
        -- One cast right after another: the last one's burst, if no frame came between to play it.
        local landed = cast and cast.phase == "landed"
        for _, m in pairs(markers) do
            if landed and m.on and m.phase == "casting" then Burst(m) end
            m.phase, m.lostAt = nil, nil -- begun again (Step)
        end
        local from, length = Times()
        cast = { guid = guid, spellID = spellID, cost = cost, startedAt = from or GetTime(), length = length or ASSUMED,
                 phase = "casting" }
        Trace("CASTING, cost " .. (Secret(cost) and "secret" or tostring(cost)) .. ", time "
            .. (length and string.format("%.1f s", length) or "not readable"))
        driver:Show()
        return
    end
    if not cast then return end
    if event == "UNIT_SPELLCAST_DELAYED" then
        local from, length = Times()
        if from and cast.phase == "casting" then cast.startedAt, cast.length = from, length end
    elseif event == "PLAYER_DEAD" then
        cast.stopped = true
    elseif not Own(guid, spellID) then
        return
    elseif event == "UNIT_SPELLCAST_SUCCEEDED" then
        if cast.phase == "casting" or (cast.phase == "cancelled" and GetTime() - cast.at < SUCCESS_AFTER) then
            -- With neither its GUID nor its spell readable it may be an instant's used meanwhile: kept until the cast's
            -- end is heard (OnUpdate).
            if Unsure(guid, spellID) and StillCasting() then cast.maybeAt = GetTime() else Land() end
        end
    else
        cast.stopped = true -- stopped, failed or interrupted: a success may come with it (OnUpdate)
    end
end))

local CAST_EVENTS = { "UNIT_SPELLCAST_START", "UNIT_SPELLCAST_DELAYED", "UNIT_SPELLCAST_STOP", "UNIT_SPELLCAST_FAILED",
                      "UNIT_SPELLCAST_INTERRUPTED", "UNIT_SPELLCAST_SUCCEEDED" }

-- After the setting changes, and at login.
function ManaCost.Apply()
    enabled = ns.Core.Get("manaCost") and true or false
    events:UnregisterAllEvents()
    if enabled then
        for _, event in ipairs(CAST_EVENTS) do events:RegisterUnitEvent(event, "player") end
        events:RegisterEvent("PLAYER_DEAD")
        events:RegisterEvent("PLAYER_REGEN_ENABLED")
        events:RegisterEvent("PLAYER_REGEN_DISABLED")
        Build(true)
    else
        cast = nil
        driver:Hide()
        for _, m in pairs(markers) do Hide(m) end
        for _, m in pairs(demos) do Hide(m) end
    end
end

-- After its colour setting changed, or is tried in the editor, or a theme of the player's did (choice, only: as
-- HealMarker.Recolor's).
function ManaCost.Recolor(choice, only)
    if only and only ~= "manaCostColor" then return end
    if choice and ns.Core.EffectChoice("manaCostColor") ~= choice then return end
    for _, m in pairs(markers) do Dress(m) end
    for _, m in pairs(demos) do Dress(m) end
end

-- An example's mana bar (Preview.lua) playing a cast, each frame: cost = what it costs, in the bar's own range, and
-- progress = how far along it is, both nil between casts; id = which cast it is, as one may follow another at once. A
-- cast that ends near its full length landed, one left early (another scene picked) is cut short.
function ManaCost.Demo(bar, dt, id, cost, progress)
    local m = demos[bar]
    if not m then
        if not cost or not enabled then return end
        local edge = ns.Bars.Edge(bar)
        m = edge and Kit.Build(bar, "cost", nil, Kit.ManaShown, "example", nil, { cost = edge })
        if not m then return end
        m.demo = {}
        Dress(m)
        demos[bar] = m
    end
    local c = m.demo
    if m.err or not (cost or m.on) then
        c.phase = nil
        return
    end
    if c.phase == "casting" and id ~= c.id then
        c.phase, c.at = c.progress > 0.9 and "landed" or "cancelled", GetTime()
        if cost and m.on and c.phase == "landed" then Burst(m) end
    end
    if cost then
        if c.phase ~= "casting" then m.phase = nil end -- begun again (Step)
        c.phase, c.id, c.cost, c.progress = "casting", id, cost, progress
    end
    local ok, err = pcall(Step, m, dt, c)
    if not ok then
        m.err = tostring(err)
        pcall(Hide, m)
        ns.Core.Print("Error in the mana cost on an example, which is off until a reload: " .. m.err)
    end
end

-- After an effect toggle: clear what was just switched off.
function ManaCost.ApplyOptions()
    for _, m in pairs(markers) do m.liquids[1].liquid:ApplyOptions() end
    for _, m in pairs(demos) do m.liquids[1].liquid:ApplyOptions() end
end

-- For the tests: the markers by bar, the cast, and the examples' by bar.
function ManaCost.State()
    return markers, cast, demos
end

-- For /sab mana.
function ManaCost.Debug()
    if not enabled then return { "mana cost: off" } end
    local out = { "mana cost: on, " .. (cast and cast.phase or "no cast") }
    for bar, m in pairs(markers) do
        local asked, fill = Segment(bar)
        local ok, shown = false, nil
        if asked then ok, shown = pcall(asked.IsShown, asked) end
        local okA, alpha = false, nil
        if fill then okA, alpha = pcall(fill.GetAlpha, fill) end
        out[#out + 1] = string.format("mana cost (%s): %s, game's segment %s, its alpha %s%s", m.label,
            m.on and "showing" or "hidden",
            not ok and "unreadable" or Secret(shown) and "secret" or shown and "shown" or "hidden",
            not okA and "unreadable" or Secret(alpha) and "secret" or tostring(alpha), m.err and ", error: " .. m.err or "")
    end
    if not next(markers) then out[#out + 1] = "mana cost: no mana bar with the liquid and the game's segment" end
    for _, line in ipairs(lines) do out[#out + 1] = "mana cost: " .. line end
    return out
end
