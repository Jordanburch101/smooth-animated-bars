-- The DoT marker on the target frame's health bar, and the kill icon on its portrait (the dots setting).
--
-- The marker is liquid eating into the health: the health the player's DoTs will still burn away turns into
-- liquid of the DoTs' own colour (Shadow, Fire, Plague for Nature, ...), one liquid per school, and the health
-- liquid draws back to where the target's health will end once they are done. If the health liquid is gone,
-- the DoTs will kill the target. The numbers come from Dots.lua; the target's health is secret, so, as for the
-- liquid (Bars.lua), the client does every comparison:
--   * a hidden StatusBar of ours takes the game bar's (secret) value, so its fill ends where the game's does;
--   * one hidden "run" StatusBar per DoT liquid, each one bar-width wide with its right edge on that fill's
--     edge, fills from the right on the bar's own (secret) range with a running total of the damage: the first
--     with the first school's, the second with both. Each fill's left edge is where that liquid ends; the
--     last one's is where the health will end;
--   * each DoT liquid hangs on the edge in front of it (the health's edge, or the first liquid's end) like the
--     health liquid does, in a clip frame starting a little before its own end. The health liquid's front is
--     moved onto the last end (Bars.Front). Each liquid is drawn under the one behind it (health over the
--     second, the second over the first), so they meet in wavy fronts, and nothing shows between them. The DoT
--     liquids order by sublevels, in one clip frame; the health liquid is in frames of its own, which at the same
--     frame level drew under the marker now and then, so Bars.lua puts it a level above (Bars.SetOver);
--   * the kill icon rides the fill edge of a very long StatusBar whose range is the target's (secret) health and
--     whose value is the damage, inside a window the icon's size: it slides into view only as the damage reaches
--     the health, in the last icon-width of a bar LONG wide.
-- Nothing of the game's is changed: our frames are children of the bar and the target frame, at the bar's level
-- so the game's text stays on top, and the kill icon just above the target frame. The icon is the game's own:
-- the skull the target frame shows for a target far above your level. On a nameplate it is smaller and sits left
-- of the bar (the level box is on its right), just above the plate's own liquids and text copies.
--
-- The idea comes from DoesItDie (see Dots.lua).

local _, ns = ...

local Marker = {}
ns.Marker = Marker

local REFRESH_EVERY = 0.1 -- seconds between reading the DoTs
local FEED_EVERY = 0.05   -- seconds between handing the game bar's value to our hidden bar
local GLIDE = 6           -- how fast the marker eases to a new value (higher is snappier)
local ROOM = 10           -- as Bars.lua: room past the front for the waves
local SPILL = 16          -- as Bars.lua: how far motes can fly above, below and past the end
-- How far a DoT liquid reaches under the liquid behind it, so the waves never open a gap between them.
local OVERLAP = 6
-- Two DoT liquids, by school, oldest first: the first at the health's edge, the second behind it. Liquid.lua
-- draws in sublevels 3 to 7 of a layer (of -8 to 7), so there is room for the health liquid and two under it:
-- the second shifted down by 5 (to -2..2), the first by 10 (to -7..-3). A third school joins the second.
local LIQUIDS = 2
local UNDER = { -10, -5 }
local IDLE_FPS = 30
local ICON_ATLAS = "UI-HUD-UnitFrame-Target-HighLevelTarget_Icon"
local ICON_HEIGHT = 30
local LONG = 10000        -- the kill icon's bar: it starts sliding in ICON_HEIGHT / LONG short of lethal
-- On a nameplate: about the height of the plate's bronze background, its right edge clear of the target's glow (5 px
-- left of the bar), and a few levels over the bar, over the plate's liquids (up to +4, Bars.lua) but not so far up
-- that it draws over the plates beside it, as +20 might.
local PLATE_ICON_HEIGHT = 20
local PLATE_ICON_GAP = 7
local PLATE_ICON_UP = 5
local ICON_UP = 20
local SPLASH_APPLIED, SPLASH_TICK = 0.6, 0.2

-- A DoT liquid's theme by its school (Dots.lua's masks).
local SCHOOL_THEMES = {
    [1] = "blood", [2] = "holy", [4] = "fire", [8] = "plague", [16] = "frost", [20] = "fire", [32] = "shadow",
    [64] = "arcane",
}
local DEFAULT_THEME = "shadow"

-- What a DoT liquid changes from its theme. Nature's, the poisons and stings, gives off the game's own poison skulls
-- (model frames, see Skulls below) amid glowing green motes, and the theme's own ambient particles (Plague's fumes)
-- stay alongside. Where no model frame can be made, the liquid throws up the addon's drawn skull (Skull.tga) itself:
-- its colours are its own, so the tint is near white, and it has no spin, as Liquid.lua starts a spinning mote at a
-- random angle and a skull stays upright.
local SKULL_FROM, SKULL_TO = { 1.00, 1.00, 1.00 }, { 0.80, 0.95, 0.60 }
local VENOM_FROM, VENOM_TO = { 0.80, 1.00, 0.40 }, { 0.30, 0.75, 0.10 }
-- Plague's own yellow-green is bright beside the health's green, so the DoT liquid takes a darker one.
local VENOM_DARK = {
    fillA = { 0.10, 0.15, 0.02 }, fillB = { 0.48, 0.60, 0.08 }, tip = { 0.78, 0.90, 0.40 }, glow = { 0.55, 0.80, 0.15 },
}
-- A bleed's liquid (Physical, Blood) bleeds like a cut artery, in the same glowing particles as the other themes: its
-- heart beats about once a second, a double pulse, and each pulse rocks the front and drives a jet of red sparks out
-- of the wound at its front, hard as the pulse starts and dying away, the second pulse's smaller. The jets arc up and
-- fall back under their weight. Between beats a few drops trickle off its underside, red motes sink through it, a
-- faint red haze seeps off the wound, and a tick spatters sparks that arc up and fall back. Particles are free of the
-- bar's mask, so they fly as far as the clip frame lets them (SPILL). Emitters marked spill only show outside the
-- bar, so a nameplate (no SPILL) leaves them out, and the jets too. A crit on the target (Dots says "crit") tears the
-- wound open: the liquid gushes at once, a longer, thicker and flatter jet with a spatter, and the heart beats on
-- from there.
-- Added light, so a particle's colour only shows bright: each starts a hot pink-red and cools to crimson, as Fire's
-- sparks start near white.
local BLOOD_HOT, BLOOD_DEEP = { 1.00, 0.62, 0.52 }, { 0.85, 0.06, 0.08 }
local BEAT_EVERY, BEAT_SECOND = 1.05, 0.17 -- seconds between heartbeats, and from the first pulse to the second
local JET = { texture = "Spark", blend = "ADD", orient = true, buoyancy = -260, drag = 0.5 }
local JET_RATE = 70 -- sparks a second at a pulse's strongest
-- The jets: seconds, strength (speed), density (sparks), and the angle up from straight ahead, radians. A gush flies
-- flatter, as a steep one that fast would leave the clip frame (SPILL) and be cut off flat.
local PULSES = {
    { length = 0.26, strength = 1, density = 1, angle = { 0.75, 1.05 } },     -- the heartbeat's first pulse
    { length = 0.16, strength = 0.6, density = 1, angle = { 0.75, 1.05 } },   -- and its second
    gush = { length = 0.4, strength = 1.15, density = 2.2, angle = { 0.5, 0.75 } },
}

local function StartJet(liquid, pulse)
    local p = PULSES[pulse]
    liquid.jet = { age = 0, acc = 1, length = p.length, strength = p.strength, density = p.density,
                   angle = p.angle[1] + (p.angle[2] - p.angle[1]) * math.random() }
end

-- One step of the jet: sparks thrown up and out of the front, fastest and thickest as the pulse starts.
local function Jet(liquid, dt)
    local j = liquid.jet
    j.age = j.age + dt
    local p = j.age / j.length
    if p >= 1 then
        liquid.jet = nil
        return
    end
    local push = j.strength * (1 - p) ^ 0.6
    j.acc = j.acc + dt * JET_RATE * j.density * (0.4 + 0.6 * push)
    local h, edge = liquid.height, liquid.edge
    while j.acc >= 1 do
        j.acc = j.acc - 1
        local speed = (45 + 75 * push) * (0.85 + 0.3 * math.random())
        local angle = j.angle + (math.random() - 0.5) * 0.35
        liquid:EmitMote(edge - 1, h * (0.45 + 0.3 * math.random()), math.cos(angle) * speed, math.sin(angle) * speed,
            0.35 + 0.3 * math.random(), (9 + 6 * math.random()) * (0.6 + 0.4 * push),
            liquid.theme.jetFrom or BLOOD_HOT, liquid.theme.jetTo or BLOOD_DEEP, JET, true)
    end
end

local DOT_LOOKS = {
    blood = {
        splashFrom = BLOOD_HOT, splashTo = BLOOD_DEEP,
        burst = { texture = "Spark", orient = true, buoyancy = -120, drag = 1.0, wander = 30 },
        ambient = {
            -- Drips: sparks that hang a moment under the liquid, then streak down with their tails above them.
            { area = "drip", spill = true, rate = 2, energyRate = 6, reach = 50, texture = "Spark", orient = true,
              size = { 12, 17 }, life = { 0.4, 0.6 }, vx = { -1, 1 }, vy = { -18, -8 }, buoyancy = -200, drag = 0.2,
              from = BLOOD_HOT, to = BLOOD_DEEP },
            -- Glowing motes sinking slowly through the liquid and going out.
            { area = "liquid", rate = 3, energyRate = 6, texture = "Mote", size = { 5, 9 }, life = { 0.8, 1.5 },
              vx = { -2, 2 }, vy = { -5, -2 }, buoyancy = -2, drag = 0.8, twinkle = 2,
              from = { 1.00, 0.78, 0.68 }, to = { 0.90, 0.10, 0.12 } },
            -- A red haze seeping off the wound, kept low (SPILL).
            { area = "vapour", spill = true, rate = 0.8, energyRate = 1.5, texture = "Glow", size = { 10, 16 },
              life = { 1.0, 1.6 }, vx = { -4, 2 }, vy = { 2, 6 }, buoyancy = 1, drag = 0.8, grow = true, alpha = 0.3,
              from = { 1.00, 0.28, 0.22 }, to = { 0.50, 0.02, 0.05 } },
        },
        jets = true,
        Animate = function(self, liquid, t, dt)
            if not liquid.nextBeat then liquid.nextBeat = t + BEAT_EVERY * math.random() end
            local pulse
            if liquid.gush then
                liquid.gush = nil
                liquid.nextBeat = t + BEAT_EVERY * (0.93 + 0.14 * math.random())
                liquid.secondBeat = nil
                liquid:Splash(0.5, liquid.edge - 8, liquid.edge)
                pulse = "gush"
            elseif t >= liquid.nextBeat then
                liquid.nextBeat = t + BEAT_EVERY * (0.93 + 0.14 * math.random())
                liquid.secondBeat = t + BEAT_SECOND
                liquid:Ripple(0.3)
                pulse = 1
            elseif liquid.secondBeat and t >= liquid.secondBeat then
                liquid.secondBeat = nil
                liquid:Ripple(0.15)
                pulse = 2
            end
            if not self.jets then return end
            if pulse then StartJet(liquid, pulse) end
            if liquid.jet then Jet(liquid, dt) end
        end,
    },
    plague = {
        colors = VENOM_DARK,
        splashFrom = VENOM_FROM, splashTo = VENOM_TO,
        burst = { texture = "Glow", blend = "ADD", buoyancy = 18, drag = 1.6 },
        ambient = {
            { area = "liquid", rate = 2, energyRate = 4, texture = "Mote", blend = "ADD", size = { 5, 9 },
              life = { 1, 1.8 }, vx = { -3, 3 }, vy = { 6, 12 }, buoyancy = 4, drag = 0.5, twinkle = 3,
              from = VENOM_FROM, to = VENOM_TO },
        },
    },
}
local SPRITE_LOOKS = {
    plague = {
        colors = VENOM_DARK,
        splashFrom = SKULL_FROM, splashTo = SKULL_TO,
        burst = { texture = "Skull", blend = "BLEND", buoyancy = 12, drag = 2.2 },
        ambient = {
            { area = "liquid", rate = 1.3, energyRate = 3, texture = "Skull", blend = "BLEND", size = { 11, 15 },
              life = { 1.6, 2.4 }, vx = { -4, 4 }, vy = { 5, 10 }, buoyancy = 3, drag = 0.6, alpha = 0.9,
              from = SKULL_FROM, to = SKULL_TO },
        },
    },
}

local function Secret(v)
    return issecretvalue and issecretvalue(v) or false
end

--------------------------------------------------------------------------------
-- Skulls: the game's own poison skull rising off a Nature DoT's liquid
--------------------------------------------------------------------------------
-- A shared pool of model frames showing the game's skull (SPELLS/Skull.m2, by file ID; seen working in game), as the
-- game shows over a poisoned character: a few drift up while a Nature DoT runs, and a burst comes with each tick and
-- when one lands. Each pops in, swings its head, rises and fades. A skull hangs on the end of its liquid (the run
-- bar's fill): where that is on the bar comes from the target's secret health, so it is only anchored to, never
-- read. The frames sit just above the frame the marker belongs to, so they rise over it, under the kill icon.
local SKULL_MODEL = 166881
local SKULL_POOL = 16
local SKULL_SIZE = { 22, 30 }
local SKULL_LIFE = { 1.8, 2.6 }
local SKULL_RATE = 1.6                 -- a second, while a Nature DoT runs
local SKULL_TICK, SKULL_LANDED = 3, 6  -- in a burst
local SKULL_LEVEL = 10                 -- over the marker's frame (the kill icon is at 20)
local SKULL_STAGGER = 0.45             -- seconds over which a burst's skulls start

local skulls     -- the pool once made: { frame, active, ... }; false where no model frame can be made
local skullFade  -- the frame method that fades the model: SetModelAlpha, else SetAlpha

local function Rand(a, b) return a + math.random() * (b - a) end

-- Makes the pool the first time; false where no model frame can be made (the drawn skull stands in).
local function SkullPool()
    if skulls ~= nil then return skulls end
    skulls = false
    local pool = {}
    for i = 1, SKULL_POOL do
        local ok, f = pcall(CreateFrame, "PlayerModel", nil, UIParent)
        if not ok or type(f) ~= "table" or type(f.SetModel) ~= "function" or type(f.SetFacing) ~= "function" then
            return skulls
        end
        if not pcall(f.SetModel, f, SKULL_MODEL) then return skulls end
        f:Hide()
        pool[i] = { frame = f, active = false, age = 0, life = 1 }
    end
    skullFade = type(pool[1].frame.SetModelAlpha) == "function" and "SetModelAlpha" or "SetAlpha"
    skulls = pool
    return skulls
end

-- The look for a DoT liquid's key: green motes beside the model skulls, or the drawn skull where there are none.
local function LookFor(key)
    if SkullPool() then return DOT_LOOKS[key] end
    return SPRITE_LOOKS[key] or DOT_LOOKS[key]
end

-- Sends count skulls up off liquid d of marker m: bursts follow the Sparkles setting, the steady ones Ambient.
local function EmitSkulls(m, d, count, steady)
    if m.spec.plate then return end -- model frames are too heavy for a crowd of nameplates
    local pool = SkullPool()
    if not pool or not ns.Core.Get(steady and "ambient" or "sparkles") then return end
    local host = m.spec.iconHost
    local okStrata, strata = pcall(host.GetFrameStrata, host)
    for _ = 1, count do
        -- A free skull, else the one furthest through its life.
        local s, oldest
        for _, candidate in ipairs(pool) do
            if not candidate.active then
                s = candidate
                break
            end
            if not oldest or candidate.age / candidate.life > oldest.age / oldest.life then oldest = candidate end
        end
        s = s or oldest
        s.active, s.m, s.anchor = true, m, d.clampFill
        -- A burst's skulls start a moment apart (a negative age is a wait), so they come up one after another.
        s.age = steady and 0 or -Rand(0, SKULL_STAGGER)
        s.life, s.size = Rand(SKULL_LIFE[1], SKULL_LIFE[2]), Rand(SKULL_SIZE[1], SKULL_SIZE[2])
        s.x, s.y = (m.mirror and -1 or 1) * Rand(2, 18), Rand(-4, 6)
        s.vx, s.rise = Rand(-12, 12), Rand(14, 40)
        s.facing, s.swing, s.phase = Rand(-0.3, 0.3), Rand(0.3, 0.6), Rand(0, 2 * math.pi)
        local f = s.frame
        if okStrata and type(strata) == "string" and not Secret(strata) then f:SetFrameStrata(strata) end
        if m.iconLevel then f:SetFrameLevel(m.iconLevel + SKULL_LEVEL) end
        f[skullFade](f, 0)
        f:SetSize(s.size * 0.6, s.size * 0.6)
        f:ClearAllPoints()
        f:SetPoint("CENTER", s.anchor, m.mirror and "RIGHT" or "LEFT", s.x, s.y)
        pcall(f.SetModel, f, SKULL_MODEL) -- again: a model frame may let its model go while hidden
        f:Show()
    end
end

local function HideSkull(s)
    s.active, s.m, s.anchor = false, nil, nil
    s.frame:Hide()
end

-- Moves every skull on.
local function UpdateSkulls(dt)
    if not skulls then return end
    for _, s in ipairs(skulls) do
        if s.active then
            s.age = s.age + dt
            local p = s.age / s.life
            if p >= 1 then
                HideSkull(s)
            elseif p > 0 then
                local f = s.frame
                -- Pops in a little big, settles, and shrinks a touch as it fades.
                local scale
                if p < 0.12 then
                    scale = 0.6 + 0.5 * p / 0.12
                elseif p < 0.25 then
                    scale = 1.1 - 0.1 * (p - 0.12) / 0.13
                else
                    scale = 1 - 0.15 * (p - 0.25) / 0.75
                end
                local alpha = math.min(1, p / 0.1) * (p > 0.6 and (1 - p) / 0.4 or 1)
                -- Rises fast at first and slows, drifting aside.
                local rise = s.rise * (1 - (1 - p) * (1 - p))
                local size = s.size * scale
                f:SetSize(size, size)
                f:ClearAllPoints()
                f:SetPoint("CENTER", s.anchor, s.m.mirror and "RIGHT" or "LEFT", s.x + s.vx * s.age, s.y + rise)
                f:SetFacing(s.facing + s.swing * math.sin(s.phase + s.age * 2.5))
                f[skullFade](f, alpha)
            end
        end
    end
end

local function ClearSkulls(m)
    if not skulls then return end
    for _, s in ipairs(skulls) do
        if s.active and s.m == m then HideSkull(s) end
    end
end

-- On an enemy nameplate a bleed in Blood's own red did not show against the health in the plate's red (seen in game).
-- A dark crimson bleed did, and then the two were swapped, also in game: the health there is the crimson and the
-- bleed the plate's red.
-- A bleed on a plate is the target frame's (Blood, as it is), so the two look alike: with the plate's health in the
-- game's own deep red (Bars.lua, PLATE_SHADE) the bleed shows against it. Colour changes per DoT on plates go here.
local PLATE_LOOKS = {}

-- Each school's colour setting, by its theme key: "default" for its own look, or a theme the player picked.
local DOT_SETTING = { blood = "dotPhysicalColor", holy = "dotHolyColor", fire = "dotFireColor", plague = "dotNatureColor",
                      frost = "dotFrostColor", shadow = "dotShadowColor", arcane = "dotArcaneColor" }

-- A DoT liquid's theme by key: the unit frames' version of the theme (Bars.Theme), with its look's changes, and on a
-- nameplate (plate) its plate look's. With a theme picked for its school, that theme with the look's behaviour (a
-- poison's skulls, a bleed's heartbeat and jets) in its colours (Themes.OnTheme); own: the look as it is, whatever is
-- picked (the editor's Default tile).
local function DotTheme(key, plate, own)
    local setting = DOT_SETTING[key]
    local choice = not own and setting and ns.Core.EffectChoice(setting)
    if choice and choice ~= "default" and ns.Themes.list[choice] then
        local theme = ns.Bars.Theme(choice)
        local t = setmetatable(ns.Themes.OnTheme(LookFor(key), theme), { __index = theme })
        t.jetFrom, t.jetTo = theme.splashFrom, theme.splashTo
        if t.ambient then
            local ambient = {}
            for _, emitter in ipairs(t.ambient) do
                if not (plate and emitter.spill) then ambient[#ambient + 1] = emitter end
            end
            t.ambient = ambient
        end
        if plate then t.jets = nil end
        return t
    end
    local base = ns.Bars.Theme(key)
    local look = LookFor(key)
    local plateLook = plate and PLATE_LOOKS[key]
    if plateLook then
        base = setmetatable({}, { __index = base })
        local colors = type(plateLook.colors) == "function" and plateLook.colors() or plateLook.colors
        for field, value in pairs(colors) do base[field] = value end
    end
    if not look then return base end
    local t = setmetatable({}, { __index = base })
    for field, value in pairs(look) do
        if field ~= "colors" then t[field] = value end
    end
    for field, value in pairs(look.colors or {}) do t[field] = value end
    -- A plate's liquid is clipped to the bar (no SPILL), so particles that only show outside it (spill) and the
    -- heartbeat's jets would never show there.
    local ambient = {}
    for _, list in ipairs({ base.ambient or {}, look.ambient or {} }) do
        for _, emitter in ipairs(list) do
            if not (plate and emitter.spill) then ambient[#ambient + 1] = emitter end
        end
    end
    t.ambient = ambient
    if plate then t.jets = nil end
    return t
end

local function AtParentLevel(frame, parent)
    if frame.SetUsingParentLevel then
        frame:SetUsingParentLevel(true)
    else
        frame:SetFrameLevel(parent:GetFrameLevel())
    end
end

-- A StatusBar whose fill is never drawn, only anchored to.
local function HiddenBar(parent)
    local bar = CreateFrame("StatusBar", nil, parent)
    local fill = bar:CreateTexture(nil, "BACKGROUND")
    fill:SetColorTexture(1, 1, 1, 1)
    bar:SetStatusBarTexture(fill)
    bar:GetStatusBarTexture():SetAlpha(0)
    bar:SetMinMaxValues(0, 1)
    bar:SetValue(0)
    return bar
end

local INTERPOLATION = Enum and Enum.StatusBarInterpolation and Enum.StatusBarInterpolation.ExponentialEaseOut

-- The game's skull on a texture of ours, at height (ICON_HEIGHT if nil) with the atlas's proportions. False if
-- the client has no such atlas. Also used by Capture.lua for the gallery.
function Marker.KillIcon(texture, height)
    height = height or ICON_HEIGHT
    if not (texture.SetAtlas and texture:SetAtlas(ICON_ATLAS, true)) then return false end
    local w, h = texture:GetSize()
    if type(w) ~= "number" or type(h) ~= "number" or Secret(w) or Secret(h) or w <= 0 or h <= 0 then
        w, h = 1, 1
    end
    texture:SetSize(height * w / h, height)
    return true
end

--------------------------------------------------------------------------------
-- One marker
--------------------------------------------------------------------------------

local RaiseExternal -- another addon's bar's marker to its liquid's level (below)

-- Where a marker's kill icon sits (asked for). On the target frame (and its examples): on the portrait
-- (dotKillIconAnchor "PORTRAIT", the default, centred there as before), or its point on the frame's same point; moved by
-- dotKillIconX and dotKillIconY. On a nameplate: beside its bar, outside it at the side or corner picked
-- (plateKillIconAnchor, left by default, PLATE_ICON_GAP clear of it; CENTER over the bar's middle), moved by
-- plateKillIconX and plateKillIconY.
local OUTSIDE = { LEFT = "RIGHT", RIGHT = "LEFT", TOP = "BOTTOM", BOTTOM = "TOP", TOPLEFT = "BOTTOMRIGHT",
                  TOPRIGHT = "BOTTOMLEFT", BOTTOMLEFT = "TOPRIGHT", BOTTOMRIGHT = "TOPLEFT", CENTER = "CENTER" }

-- Its point, the region and point it goes on, and the offsets.
local function IconPoint(m)
    local spec = m.spec
    local Get = ns.Core.Get
    if spec.plate then
        local anchor = Get("plateKillIconAnchor")
        if not OUTSIDE[anchor] then anchor = "LEFT" end
        local x, y = tonumber(Get("plateKillIconX")) or 0, tonumber(Get("plateKillIconY")) or 0
        -- Clear of the bar, away from it on each side named.
        if anchor:find("LEFT") then x = x - PLATE_ICON_GAP elseif anchor:find("RIGHT") then x = x + PLATE_ICON_GAP end
        if anchor:find("TOP") then y = y + PLATE_ICON_GAP elseif anchor:find("BOTTOM") then y = y - PLATE_ICON_GAP end
        return OUTSIDE[anchor], spec.bar, anchor, x, y
    end
    local anchor = Get("dotKillIconAnchor")
    local x, y = tonumber(Get("dotKillIconX")) or 0, tonumber(Get("dotKillIconY")) or 0
    if anchor == "PORTRAIT" or not ns.Core.KILL_ANCHOR[anchor] then
        return "CENTER", spec.portrait or spec.iconHost, "CENTER", x, y
    end
    return anchor, spec.iconHost, anchor, x, y
end

-- The icon, and an example's stand-in for it (Marker.Reveal), where they go.
local function PlaceIcon(m)
    for _, f in ipairs({ m.window, m.showcase or false }) do
        if f then
            f:ClearAllPoints()
            f:SetPoint(IconPoint(m))
        end
    end
end

-- A square mask of ours over a region, made on frame.
function Marker.SquareMask(frame, over)
    local mask = frame:CreateMaskTexture()
    mask:SetTexture(ns.Bars.raid.MASK, "CLAMPTOBLACKADDITIVE", "CLAMPTOBLACKADDITIVE")
    mask:SetAllPoints(over)
    return mask
end

-- spec: { bar = the health bar, mask = its mask or nil, iconHost = the frame the kill icon belongs to,
-- portrait = the region it sits on, source = function() returning max, health, total, list (max and health
-- may be secret; list as Dots.Target's), visible = function() whether the target is there, plate = true on an
-- enemy nameplate: the kill icon left of the bar (plateKillIcon), no skulls, clipped to the bar, layered = true on
-- another addon's layered bar (Bars.layers): its liquids in the layers under the health's at the bar's own level, cut by
-- square masks, motes too, as a clipping frame is drawn outside that sorting }.
local function New(spec)
    local bar = spec.bar
    local w, h = ns.Bars.Size(bar, 1, 1)
    local spill = (spec.plate or spec.layered) and 0 or SPILL
    local m = { spec = spec, bar = bar, value = 0, since = REFRESH_EVERY, feed = 0, pulse = 0,
                width = w, height = h, fresh = true, liquids = {} }

    -- Where the game's fill ends, with the client's smoothing.
    m.proxy = HiddenBar(bar)
    m.proxy:SetAllPoints(bar)
    local edge = m.proxy:GetStatusBarTexture()

    -- From the bar's left edge, with room for the motes above, below and past the end (as Bars.lua's clip).
    m.clip = CreateFrame("Frame", nil, bar)
    AtParentLevel(m.clip, bar)
    m.clip:SetPoint("TOPLEFT", bar, "TOPLEFT", 0, spill)
    m.clip:SetPoint("BOTTOMRIGHT", bar, "BOTTOMRIGHT", spill, -spill)
    m.clip:SetClipsChildren(not spec.layered)
    m.clip:Hide()
    local square = spec.layered and Marker.SquareMask(m.clip, bar)

    for i = 1, LIQUIDS do
        local d = { value = 0, shown = 0, idle = 0 }
        -- The running total up to this liquid: its fill's left edge is where this liquid ends.
        d.run = HiddenBar(m.clip)
        AtParentLevel(d.run, m.clip)
        d.run:SetPoint("TOPRIGHT", edge, "TOPRIGHT")
        d.run:SetPoint("BOTTOMRIGHT", edge, "BOTTOMRIGHT")
        d.run:SetWidth(w)
        if d.run.SetReverseFill then d.run:SetReverseFill(true) end
        d.fill = d.run:GetStatusBarTexture()
        -- Where this liquid ends, held inside the bar, for the skulls: a bar from the bar's left edge to the health's
        -- edge, filling back from the health's edge over the target's (secret) health with the same running total.
        -- Past the health it is full, so its fill's left edge never goes past the bar's.
        d.clamp = HiddenBar(m.clip)
        AtParentLevel(d.clamp, m.clip)
        d.clamp:SetPoint("TOPLEFT", bar, "TOPLEFT")
        d.clamp:SetPoint("BOTTOMRIGHT", edge, "BOTTOMRIGHT")
        if d.clamp.SetReverseFill then d.clamp:SetReverseFill(true) end
        d.clampFill = d.clamp:GetStatusBarTexture()
        -- The liquid hangs on the edge in front of it: the health's, or the end of the liquid before.
        d.front = i == 1 and edge or m.liquids[i - 1].fill
        d.pool = CreateFrame("Frame", nil, m.clip)
        AtParentLevel(d.pool, m.clip)
        d.pool:SetClipsChildren(not spec.layered)
        d.pool:Hide()
        d.mover = CreateFrame("Frame", nil, d.pool)
        AtParentLevel(d.mover, d.pool)
        d.mover:SetPoint("TOPRIGHT", d.front, i == 1 and "TOPRIGHT" or "TOPLEFT")
        d.mover:SetPoint("BOTTOMRIGHT", d.front, i == 1 and "BOTTOMRIGHT" or "BOTTOMLEFT")
        d.mover:SetWidth(w)
        d.liquid = ns.Liquid.New(d.mover, math.max(w, 1) + ROOM, math.max(h, 1), ns.Themes.Get(DEFAULT_THEME),
            ns.Bars.EffectOptions(spec.bar)) -- the bar's own effects, where it has its own
        local free = {}
        for _, mote in ipairs(d.liquid.motes) do free[mote.tex] = true end
        if spec.mask then
            for _, t in ipairs(d.liquid.textures) do
                if not free[t] then t:AddMaskTexture(spec.mask) end
            end
        end
        if spec.layered then
            d.liquid:SetLayerMap(ns.Bars.layers.UNDER[i])
            local cut = Marker.SquareMask(m.clip, d.pool) -- the pool's cut, as its clipping was; its motes fly past it
            for _, t in ipairs(d.liquid.textures) do
                t:AddMaskTexture(square)
                if not free[t] then t:AddMaskTexture(cut) end
            end
        end
        m.liquids[i] = d
    end
    -- Where the health will end: the last running total's left edge.
    m.endFill = m.liquids[LIQUIDS].fill

    -- The kill icon.
    local host = spec.iconHost
    m.window = CreateFrame("Frame", nil, host)
    PlaceIcon(m)
    m.window:SetClipsChildren(true)
    m.window:Hide()
    m.killBar = HiddenBar(m.window)
    m.killBar:SetPoint("RIGHT", m.window, "RIGHT")
    m.icon = m.killBar:CreateTexture(nil, "OVERLAY")
    m.hasIcon = Marker.KillIcon(m.icon, spec.plate and PLATE_ICON_HEIGHT or nil)
    m.iconKey = spec.plate and "plateKillIcon" or "dotKillIcon"
    m.icon:SetPoint("RIGHT", m.killBar:GetStatusBarTexture(), "RIGHT")
    local iw, ih = m.icon:GetSize()
    m.window:SetSize(iw, ih)
    m.killBar:SetSize(LONG, ih)
    return m
end

-- Under the health liquid when it shows, each reaching OVERLAP under the liquid behind it, and the second
-- reaching ROOM over the first so its waves show. Over the game's own fill when it does not, each cut exactly
-- at its own ends, side by side.
local function Layer(m)
    local under = ns.Bars.IsLive(m.bar)
    if under == m.under then return end
    m.under = under
    for i, d in ipairs(m.liquids) do
        d.liquid:SetSublevelOffset(under and not m.spec.layered and UNDER[i] or 0)
        d.pool:ClearAllPoints()
        if m.mirror then
            if i == 1 then
                d.pool:SetPoint("TOPLEFT", m.clip, "TOPLEFT")
            else
                d.pool:SetPoint("TOPLEFT", d.front, "TOPRIGHT", under and -ROOM or 0, SPILL)
            end
            d.pool:SetPoint("BOTTOMRIGHT", d.fill, "BOTTOMRIGHT", under and OVERLAP or 0, -SPILL)
        else
            d.pool:SetPoint("TOPLEFT", d.fill, "TOPLEFT", under and -OVERLAP or 0, SPILL)
            if i == 1 then
                d.pool:SetPoint("BOTTOMRIGHT", m.clip, "BOTTOMRIGHT")
            else
                d.pool:SetPoint("BOTTOMRIGHT", d.front, "BOTTOMLEFT", under and ROOM or 0, -SPILL)
            end
        end
    end
end

local Feed -- below

-- A bar filling from the right (another addon's SetReverseFill): our hidden bar fills from the right too, the DoTs
-- run forward (left to right) from its fill's left edge, and each DoT liquid is drawn mirrored.
local function SetMirror(m, on)
    on = on and true or false
    if on == (m.mirror or false) then return end
    m.mirror = on
    if m.proxy.SetReverseFill then m.proxy:SetReverseFill(on) end
    local bar, edge = m.bar, m.proxy:GetStatusBarTexture()
    local spill = (m.spec.plate or m.spec.layered) and 0 or SPILL
    m.clip:ClearAllPoints()
    if on then
        m.clip:SetPoint("TOPLEFT", bar, "TOPLEFT", -spill, spill)
        m.clip:SetPoint("BOTTOMRIGHT", bar, "BOTTOMRIGHT", 0, -spill)
    else
        m.clip:SetPoint("TOPLEFT", bar, "TOPLEFT", 0, spill)
        m.clip:SetPoint("BOTTOMRIGHT", bar, "BOTTOMRIGHT", spill, -spill)
    end
    for i, d in ipairs(m.liquids) do
        if d.run.SetReverseFill then d.run:SetReverseFill(not on) end
        d.run:ClearAllPoints()
        if on then
            d.run:SetPoint("TOPLEFT", edge, "TOPLEFT")
            d.run:SetPoint("BOTTOMLEFT", edge, "BOTTOMLEFT")
        else
            d.run:SetPoint("TOPRIGHT", edge, "TOPRIGHT")
            d.run:SetPoint("BOTTOMRIGHT", edge, "BOTTOMRIGHT")
        end
        d.run:SetWidth(m.width)
        if d.clamp.SetReverseFill then d.clamp:SetReverseFill(not on) end
        d.clamp:ClearAllPoints()
        if on then
            d.clamp:SetPoint("TOPLEFT", edge, "TOPLEFT")
            d.clamp:SetPoint("BOTTOMRIGHT", bar, "BOTTOMRIGHT")
        else
            d.clamp:SetPoint("TOPLEFT", bar, "TOPLEFT")
            d.clamp:SetPoint("BOTTOMRIGHT", edge, "BOTTOMRIGHT")
        end
        d.mover:ClearAllPoints()
        if on then
            d.mover:SetPoint("TOPLEFT", d.front, i == 1 and "TOPLEFT" or "TOPRIGHT")
            d.mover:SetPoint("BOTTOMLEFT", d.front, i == 1 and "BOTTOMLEFT" or "BOTTOMRIGHT")
        else
            d.mover:SetPoint("TOPRIGHT", d.front, i == 1 and "TOPRIGHT" or "TOPLEFT")
            d.mover:SetPoint("BOTTOMRIGHT", d.front, i == 1 and "BOTTOMRIGHT" or "BOTTOMLEFT")
        end
        d.mover:SetWidth(m.width)
        d.liquid:SetMirror(on)
        if d.pool:IsShown() then d.liquid:Snap(m.width) end
    end
    m.under = nil -- Layer lays the pools out for the new side
    if m.clip:IsShown() then
        Feed(m, false)
        Layer(m)
    end
end

-- Whether the kill icon is to sit on the portrait: its default place, and what an unknown one falls back to.
function Marker.OnPortrait()
    local anchor = ns.Core.Get("dotKillIconAnchor")
    return anchor == "PORTRAIT" or not ns.Core.KILL_ANCHOR[anchor]
end

-- Whether a marker has somewhere to show its kill icon. Another addon's target frame may show no portrait (FlareUI's
-- Portrait set to None): the middle of its health bar, the only other place, is where the target's name is, so there
-- the icon shows only where the player has picked a place for it.
function Marker.HasIconPlace(m)
    local spec = m.spec
    return not spec.external or spec.portrait ~= nil or not Marker.OnPortrait()
end

-- Just above the frame the icon belongs to. Some of the game's frames report a secret level on Forever.
local function RaiseIcon(m)
    if m.spec.external and m.spec.plate then return end -- no kill icon there
    local anchor = m.spec.portrait
    local portraitAnchor = not m.spec.plate and anchor and type(anchor.GetFrameLevel) == "function"
        and Marker.OnPortrait()
    local ref = portraitAnchor and anchor or m.spec.iconHost
    local ok, level = pcall(ref.GetFrameLevel, ref)
    if ok and type(level) == "number" and not Secret(level) then
        local base = level + (ref == m.spec.bar and m.spec.up and m.spec.up() or 0)
        -- Under +21 above an external portrait so unit frame addons (e.g. FlareUI) keep their level/PvP badges on top.
        local up = m.spec.plate and PLATE_ICON_UP or (m.spec.external and portraitAnchor and 15 or ICON_UP)
        if base + up ~= m.iconTop then
            m.iconTop = base + up
            m.iconLevel = base
            m.window:SetFrameLevel(base + up)
            m.killBar:SetFrameLevel(base + up + 1)
        end
    end
end

-- m.quiet: hidden and nothing shown since (Refresh clears it as it goes on to show): asked again at each read while
-- there are no DoTs, the window's Hide and the skulls' search did nothing.
local function Hide(m)
    if m.quiet then return end
    m.quiet = true
    if m.clip:IsShown() then
        m.clip:Hide()
        for _, d in ipairs(m.liquids) do
            d.pool:Hide()
            d.liquid:HideAll()
        end
        ns.Bars.Front(m.bar, nil)
    end
    m.window:Hide()
    ClearSkulls(m)
    m.fresh = true -- grows in again next time
end

Feed = function(m, smooth)
    local bar, proxy = m.bar, m.proxy
    proxy:SetMinMaxValues(bar:GetMinMaxValues())
    if smooth and INTERPOLATION then
        proxy:SetValue(bar:GetValue(), INTERPOLATION)
    else
        proxy:SetValue(bar:GetValue())
    end
end

-- The DoTs by school, oldest first (the list is), as at most LIQUIDS groups { school, damage }: a school
-- after the last one with a liquid of its own joins that one.
local function Groups(list)
    local bySchool, groups = {}, {}
    for _, entry in ipairs(list) do
        local school = entry.school or 0
        local g = bySchool[school]
        if not g then
            g = groups[LIQUIDS]
            if not g then
                g = { school = school, damage = 0 }
                groups[#groups + 1] = g
            end
            bySchool[school] = g
        end
        g.damage = g.damage + entry.damage
    end
    return groups
end

local ExternalPortrait -- below

-- Another addon's target frame's icon to the frame and portrait there now: they come and go with that addon's settings.
-- Its window goes with them, or it would hide and fade with the bar it was made on.
local function Rehost(m)
    local spec = m.spec
    local host, portrait = ExternalPortrait(m.bar)
    if host == spec.iconHost and portrait == spec.portrait then return end
    if host ~= spec.iconHost then pcall(m.window.SetParent, m.window, host) end
    spec.iconHost, spec.portrait = host, portrait
    m.iconTop = nil -- raised again (RaiseIcon)
    PlaceIcon(m)
end

-- Reads the DoTs and sets the bars' ranges and goals. False when there is nothing to show.
local function Refresh(m)
    local spec = m.spec
    local landed, calm = m.landed, m.calm
    m.landed, m.calm = false, nil
    if not spec.visible() then return false end
    local max, health, total, list = spec.source()
    if not list or #list == 0 or total <= 0 then return false end
    if spec.external then
        SetMirror(m, select(5, ns.Bars.External(m.bar)))
        if not spec.plate then Rehost(m) end
    end
    m.quiet = nil -- shows from here on (Hide)
    -- Dots.lua says "applied" only for the target; on a nameplate a DoT landing shows as more damage to come.
    if spec.plate and not m.fresh and not calm and total > m.value + 0.5 then landed = true end

    local groups = Groups(list)
    local running = 0
    for i, d in ipairs(m.liquids) do
        local g = groups[i]
        if g then
            local key = SCHOOL_THEMES[g.school] or DEFAULT_THEME
            if key ~= d.themeKey then
                d.themeKey = key
                d.liquid:SetTheme(DotTheme(key, spec.plate))
            end
            -- A tick (less to come) ripples its liquid; not the ticks of a fade, all at once when it shows.
            if not landed and not calm and running + g.damage < d.value - 0.5 and d.pool:IsShown() then
                d.liquid:Splash(SPLASH_TICK, m.width - 8, m.width)
                if key == "plague" then EmitSkulls(m, d, SKULL_TICK) end
            end
            running = running + g.damage
        end
        d.value = running -- a liquid without a school of its own runs to the one before: no width
        d.run:SetMinMaxValues(0, max)
        d.clamp:SetMinMaxValues(0, health)
    end
    m.killBar:SetMinMaxValues(0, health)
    m.killBar:SetValue(total)
    if m.fresh then
        m.fresh = false
        for _, d in ipairs(m.liquids) do
            d.shown = 0
            d.run:SetValue(0)
            d.clamp:SetValue(0)
            d.liquid:Snap(m.width)
        end
        Feed(m, false)
    end
    if not m.clip:IsShown() then
        m.clip:Show()
        Layer(m)
        ns.Bars.Front(m.bar, m.endFill)
    end
    for i, d in ipairs(m.liquids) do
        -- Shown while it has a school, or while it still glides away after losing one.
        local before = i > 1 and m.liquids[i - 1].shown or 0
        local wanted = groups[i] ~= nil or d.shown - before > 0.5
        if wanted and not d.pool:IsShown() then
            d.pool:Show()
            d.liquid:Snap(m.width)
        elseif not wanted and d.pool:IsShown() then
            d.pool:Hide()
            d.liquid:HideAll()
        end
    end
    -- A DoT landing stirs every liquid.
    if landed then
        for _, d in ipairs(m.liquids) do
            if d.pool:IsShown() then
                d.liquid:Splash(SPLASH_APPLIED, m.width - 8, m.width)
                if d.themeKey == "plague" then EmitSkulls(m, d, SKULL_LANDED) end
            end
        end
        ns.Bars.StirBar(m.bar)
    end
    m.value = total
    -- An example showing its stand-in (Marker.Reveal) leaves its own icon out meanwhile.
    m.window:SetShown(m.hasIcon and ns.Core.Get(m.iconKey) and not m.showing and Marker.HasIconPlace(m) and true or false)
    RaiseIcon(m)
    return true
end

local function Update(m, dt)
    local sight = ns.Bars.Sight(m.bar) -- a secret answer is taken as shown
    if sight == "hidden" then return Hide(m) end
    -- Faded out by another addon (an idle fade, or a unit frame addon's hidden game frame), and perhaps soon back: paused
    -- as it is, not hidden, which would grow the DoTs in again from nothing on every fade-in. Nothing is saved up for
    -- its return: no landing, and no ticks, all at once when it shows.
    if sight == "faded" then
        m.landed, m.calm = false, true
        m.since = REFRESH_EVERY -- read again the moment it shows
        return
    end
    m.feed = m.feed + dt
    if m.feed >= FEED_EVERY then
        m.feed = 0
        -- Not while the marker is hidden (m.quiet): its hidden bar is only anchored to inside the hidden clip, and the
        -- read that shows it again feeds it at once, unsmoothed (Refresh, m.fresh).
        if not m.quiet then Feed(m, true) end
    end
    m.since = m.since + dt
    if m.since >= REFRESH_EVERY then
        m.since = 0
        local w, h = ns.Bars.Size(m.bar, m.width, m.height)
        if (w ~= m.width or h ~= m.height) and w >= 1 and h >= 1 then
            m.width, m.height = w, h
            for _, d in ipairs(m.liquids) do
                d.run:SetWidth(w)
                d.mover:SetWidth(w)
                d.liquid:SetSize(w + ROOM, h)
            end
        end
        if not Refresh(m) then return Hide(m) end
        Layer(m)
        if m.spec.up then RaiseExternal(m) end
    end
    if not m.clip:IsShown() then return end

    if m.window:IsShown() then
        m.pulse = (m.pulse + dt) % 1.4
        m.icon:SetAlpha(0.75 + 0.25 * math.cos(m.pulse / 1.4 * 2 * math.pi))
    end
    for _, d in ipairs(m.liquids) do
        -- The running totals glide to the damage, so the liquids behind draw back smoothly.
        if d.shown ~= d.value then
            d.shown = d.shown + (d.value - d.shown) * math.min(1, dt * GLIDE)
            if math.abs(d.value - d.shown) < math.max(0.05, d.value * 0.002) then d.shown = d.value end
            d.run:SetValue(d.shown)
            d.clamp:SetValue(d.shown)
        end
        if d.pool:IsShown() then
            -- Once settled only the idle wobble remains, so it drops to IDLE_FPS, as Bars.lua does.
            local step = dt
            if d.liquid:IsQuiet() and d.shown == d.value then
                d.idle = d.idle + dt
                step = d.idle >= 1 / IDLE_FPS and d.idle or nil
                if step then d.idle = 0 end
            else
                d.idle = 0
                step = d.liquid:Due(dt) -- moving: every frame, or at the Animation Frame Rate
            end
            if step then d.liquid:Update(step, m.width) end
            if d.themeKey == "plague" then
                d.skullAcc = (d.skullAcc or 0) + dt * SKULL_RATE
                if d.skullAcc >= 1 then
                    d.skullAcc = d.skullAcc - 1
                    EmitSkulls(m, d, 1, true)
                end
            end
        end
    end
end

-- A DoT landed: splash on the next read, which shows it.
local function Landed(m)
    m.landed = true
    m.since = REFRESH_EVERY
end

--------------------------------------------------------------------------------
-- The target frame's marker, and the driver
--------------------------------------------------------------------------------

local target      -- the marker on the target frame, once built
local previews = {}
local driver
local stepAside   -- DoesItDie is loaded: it draws its own marker, so ours stays off
local told

local function TargetHealthBar()
    local tf = TargetFrame
    local main = tf and tf.TargetFrameContent and tf.TargetFrameContent.TargetFrameContentMain
    return (tf and tf.healthbar) or (main and main.HealthBarsContainer and main.HealthBarsContainer.HealthBar)
end

local function TargetPortrait()
    local tf = TargetFrame
    return (tf and tf.TargetFrameContainer and tf.TargetFrameContainer.Portrait) or (tf and tf.portrait)
end

local function TargetThere()
    if not UnitExists("target") then return false end
    local ok, dead = pcall(UnitIsDead, "target")
    if ok and not Secret(dead) and dead then return false end
    return true
end

local function TargetSource()
    local total, list = ns.Dots.Target()
    local _, max = target.bar:GetMinMaxValues()
    return max, UnitHealth("target"), total, list
end

--------------------------------------------------------------------------------
-- Enemy nameplates (the plateDots setting, with plateHealth)
--------------------------------------------------------------------------------
-- The game hands each plate's health bar from mob to mob (Bars.lua), so a marker is built per bar, the first time
-- the mob on it carries the player's DoTs, and follows whichever mob the bar shows. Dots.lua keeps DoTs per mob, so
-- a mob dotted and then left keeps its marker on its plate. Other addons' plates handed over with their token
-- (Bars.ExternalPlates) are matched the same way.

local plateMarkers = {} -- plate health bar -> marker
local externalMarkers = {} -- other addon's target bar -> marker (below)

-- Whether a DoT marker lies on another addon's bar: it may have a target's and a plate's (handed over as one, then
-- the other), which share its liquid's raise (Bars.SetOver).
local function OverOn(bar)
    local t, p = externalMarkers[bar], plateMarkers[bar]
    return (t and t.live) or (p and p.spec.external and p.live) or false
end
local RaisePlateMarker   -- below
local platesLive = false
local plateErr          -- an error in matching markers to plates turns them off until a reload
local plateSince = REFRESH_EVERY

local function PlatesWanted()
    return ns.Core.Get("plateDots") and ns.Core.Get("plateHealth") and true or false
end

local function PlateThere(spec)
    local token = spec.token
    if not token or not UnitExists(token) then return false end
    local ok, dead = pcall(UnitIsDead, token)
    return not (ok and not Secret(dead) and dead)
end

-- Another addon's nameplate (handed over with its token, SmoothAnimatedBars.AddBar; FlareUI's) gets the same marker,
-- as its target bar does: at the liquid's level, the liquid a level above it (Bars.SetOver, External.Raise), its mask,
-- and no kill icon (what the addon puts beside its plate is its own). It mirrors with a bar filling from the right.
local function NewPlateMarker(bar)
    local external = ns.Bars.External(bar) ~= nil
    local spec = { bar = bar, iconHost = bar, plate = true, external = external or nil }
    if external then
        spec.mask = select(4, ns.Bars.External(bar))
        spec.layered = select(6, ns.Bars.External(bar))
        spec.up = function() return (select(3, ns.Bars.External(bar))) or 1 end
    else
        -- The plate's own liquid's mask (Bars.lua), so the DoT liquids keep to the bar's cut corners too.
        spec.mask = ns.Bars.PlateMask(bar)
    end
    spec.visible = function()
        if external then
            local unit = ns.Bars.External(bar)
            if unit ~= spec.token or not ns.Bars.IsLive(bar) then return false end
        end
        return PlateThere(spec)
    end
    spec.source = function()
        local total, list = ns.Dots.Unit(spec.token)
        local max
        if external then
            max = UnitHealthMax(spec.token) -- the addon's bar may hold a percentage
        else
            max = select(2, bar:GetMinMaxValues())
        end
        return max, UnitHealth(spec.token), total, list
    end
    local m = New(spec)
    plateMarkers[bar] = m
    if external then
        m.hasIcon = false
        RaiseExternal(m)
    else
        RaisePlateMarker(m)
    end
    return m
end

-- Matches the markers to the plates showing the liquid, ours and other addons', every REFRESH_EVERY.
local function SyncPlates(dt)
    plateSince = plateSince + dt
    if plateSince < REFRESH_EVERY then return end
    plateSince = 0
    local tokenOn = platesLive and ns.Bars.ExternalPlates() or {}
    if platesLive then
        for token, bar in pairs(ns.Bars.Plates()) do tokenOn[bar] = token end
    end
    for bar, m in pairs(plateMarkers) do
        local token = tokenOn[bar]
        if token ~= m.spec.token then
            Hide(m) -- another mob on this bar now, or none
            m.spec.token, m.value = token, 0
        end
        local live = token ~= nil
        local changed = live ~= m.live
        m.live = live
        -- Another addon's plate: its liquid a level above the marker while it has one.
        if m.spec.external and changed then ns.Bars.SetOver(bar, OverOn(bar)) end
    end
    for bar, token in pairs(tokenOn) do
        if not plateMarkers[bar] and ns.Dots.Unit(token) > 0 then
            local m = NewPlateMarker(bar)
            m.spec.token, m.live = token, true
            m.since = REFRESH_EVERY
            if m.spec.external then ns.Bars.SetOver(bar, true) end
        end
    end
end

-- Other addons' target health bars (SmoothAnimatedBars.AddBar): a marker each, as the target frame's, with the DoTs on
-- the target. The bar may show a percentage (Frames Forever's do), so the range is the target's real health. The kill
-- icon (dotKillIcon) goes on the frame's portrait (ExternalPortrait), or at the point picked for it; with neither it does
-- not show (Marker.HasIconPlace).
-- At the level the addon asked for its liquid, which then goes a level above it (Bars.lua, External.Raise,
-- Bars.SetOver), as on the target frame. Hidden while the bar shows another unit.
RaiseExternal = function(m)
    local up = m.spec.up()
    local ok, level = pcall(m.bar.GetFrameLevel, m.bar)
    if up > 0 and ok and type(level) == "number" and not Secret(level) then
        if level + up == m.raisedOn then return end
        m.raisedOn = level + up
        if m.clip.SetUsingParentLevel then m.clip:SetUsingParentLevel(false) end
        m.clip:SetFrameLevel(level + up)
    else
        m.raisedOn = nil
        AtParentLevel(m.clip, m.bar)
    end
end

-- Finds the unit frame and portrait region for an external target health bar:
-- 1) FlareUI's public FlareUI_UnitFramesAPI when the bar belongs to FlareUI's target frame;
-- 2) Otherwise walks up the bar's parent chain looking for common portrait fields (Portrait, portrait, ...).
local PORTRAIT_KEYS = { "Portrait", "portrait", "PortraitFrame", "portraitFrame", "PortraitModel", "portraitModel" }
local flareHooked

local function IsRegion(r)
    return type(r) == "table" and type(r.GetObjectType) == "function"
end

local function ShownRegion(r)
    if not IsRegion(r) then return false end
    local ok, shown = pcall(r.IsShown, r)
    return ok and not Secret(shown) and shown and true or false
end

local function IsAncestor(ancestor, child)
    local p = child
    for _ = 1, 6 do
        if not p then return false end
        if p == ancestor then return true end
        local ok, parent = pcall(p.GetParent, p)
        p = ok and parent or nil
    end
    return false
end

ExternalPortrait = function(bar)
    local api = _G.FlareUI_UnitFramesAPI
    if type(api) == "table" and type(api.version) == "number" and api.version >= 1
        and type(api.GetFrame) == "function" and type(api.GetPortrait) == "function" then
        local okF, frame = pcall(api.GetFrame, api, "target")
        if okF and IsRegion(frame) and IsAncestor(frame, bar) then
            local okP, portrait = pcall(api.GetPortrait, api, "target")
            return frame, (okP and ShownRegion(portrait)) and portrait or nil
        end
    end
    local p = bar
    for _ = 1, 4 do
        local ok, parent = pcall(p.GetParent, p)
        if not ok or not IsRegion(parent) or parent == UIParent or parent == WorldFrame then break end
        p = parent
        for _, key in ipairs(PORTRAIT_KEYS) do
            local r = p[key]
            if ShownRegion(r) then
                local inner = (r.Portrait and ShownRegion(r.Portrait) and r.Portrait)
                    or (r.portrait and ShownRegion(r.portrait) and r.portrait)
                return p, inner or r
            end
        end
    end
    return bar, nil
end

local function BuildExternal()
    local api = _G.FlareUI_UnitFramesAPI
    if not flareHooked and type(api) == "table" and type(api.version) == "number" and api.version >= 1
        and type(api.RegisterCallback) == "function" then
        flareHooked = true
        pcall(api.RegisterCallback, api, "SmoothAnimatedBars", function(unit)
            if unit ~= "target" then return end
            for _, m in pairs(externalMarkers) do
                Rehost(m)
                RaiseIcon(m)
            end
        end)
    end
    for _, bar in ipairs(ns.Bars.ExternalBars("target", "health")) do
        if not externalMarkers[bar] then
            local _, _, _, mask, _, layered = ns.Bars.External(bar)
            local host, portrait = ExternalPortrait(bar)
            local spec = { bar = bar, mask = mask, iconHost = host, portrait = portrait, external = true, layered = layered }
            spec.up = function() return (select(3, ns.Bars.External(bar))) or 1 end
            spec.visible = function()
                local unit, kind = ns.Bars.External(bar)
                return unit == "target" and kind == "health" and ns.Bars.IsLive(bar) and TargetThere()
            end
            spec.source = function()
                local total, list = ns.Dots.Target()
                return UnitHealthMax("target"), UnitHealth("target"), total, list
            end
            local m = New(spec)
            RaiseExternal(m)
            externalMarkers[bar] = m
        end
    end
end

local function Each(fn)
    if target then fn(target) end
    for _, m in pairs(externalMarkers) do fn(m) end
    for _, m in ipairs(previews) do fn(m) end
    for _, m in pairs(plateMarkers) do fn(m) end
end

-- An error in a marker is reported once and that marker stays hidden; the liquid carries on.
local function OnUpdate(_, elapsed)
    local dt = math.min(elapsed, 0.1)
    if dt <= 0 then return end
    -- The skulls likewise: an error turns them off until a reload, and the liquid carries on.
    local okSkulls, errSkulls = pcall(UpdateSkulls, dt)
    if not okSkulls and skulls then
        for _, sk in ipairs(skulls) do pcall(HideSkull, sk) end
        skulls = false
        ns.Core.Print("Error in the DoT marker's skulls, which are off until a reload: " .. tostring(errSkulls))
    end
    if platesLive and not plateErr then
        local ok, err = pcall(SyncPlates, dt)
        if not ok then
            plateErr = tostring(err)
            for _, m in pairs(plateMarkers) do
                m.live = false
                pcall(Hide, m)
                if m.spec.external then pcall(ns.Bars.SetOver, m.bar, OverOn(m.bar)) end
            end
            ns.Core.Print("Error in the DoT marker on nameplates, which is off until a reload: " .. plateErr)
        end
    end
    Marker.frameDt = dt
    Each(Marker.Step)
end

-- One marker's update this frame (Marker.frameDt): a function of its own, not one made each frame, which was garbage.
function Marker.Step(m)
    if m.live and not m.err then
        local dt = Marker.frameDt
        if m.quiet then
            -- Hidden with nothing shown since: between its reads Update only keeps time and the bar's sight, done here
            -- exactly as Update does it, without its call. A read goes to Update.
            local sight = ns.Bars.Sight(m.bar)
            if sight == "hidden" then return end -- Hide, on a quiet marker
            if sight == "faded" then
                m.landed, m.calm = false, true
                m.since = REFRESH_EVERY
                return
            end
            if m.since + dt < REFRESH_EVERY then
                m.feed = m.feed + dt
                if m.feed >= FEED_EVERY then m.feed = 0 end
                m.since = m.since + dt
                return
            end
        end
        local ok, err = pcall(Update, m, dt)
        if not ok then
            m.err = tostring(err)
            pcall(Hide, m)
            ns.Core.Print("Error in the DoT marker" .. (m.spec.plate and " on a nameplate" or "")
                .. ", which is off until a reload: " .. m.err)
        end
    end
end

local function OtherAddOn()
    local loaded = C_AddOns and C_AddOns.IsAddOnLoaded or IsAddOnLoaded
    return loaded and loaded("DoesItDie") and true or false
end

-- The bar's mask: on the bar on Forever's target frame, on the container around it on the player's.
local function MaskOf(bar)
    local mask = bar.HealthBarMask or bar:GetParent().HealthBarMask
    if type(mask) == "table" and mask.GetObjectType and mask:GetObjectType() == "MaskTexture" then return mask end
end

-- After the dots, dotKillIcon or plateKillIcon setting changes, and at login.
function Marker.Apply()
    local want = ns.Core.Get("dots") and true or false
    local wantPlates = PlatesWanted()
    stepAside = (want or wantPlates) and OtherAddOn()
    if stepAside and not told then
        told = true
        ns.Core.Print("DoesItDie is loaded and draws its own DoT marker, so this one stays off. "
            .. "Turn DoesItDie off to use it.")
    end
    local live = want and not stepAside
    if live and not target then
        local bar = TargetHealthBar()
        if type(bar) == "table" and bar.GetStatusBarTexture and TargetFrame then
            target = New({ bar = bar, mask = MaskOf(bar), iconHost = TargetFrame, portrait = TargetPortrait(),
                           source = TargetSource, visible = TargetThere })
        end
    end
    platesLive = wantPlates and not stepAside
    ns.Dots.Enable(live or platesLive)
    if target then
        target.live = live
        if not live then Hide(target) end
    end
    if live then BuildExternal() end
    for _, m in pairs(externalMarkers) do
        m.live = live
        if not live then Hide(m) end
    end
    if not platesLive then
        for _, m in pairs(plateMarkers) do
            m.live, m.spec.token = false, nil
            Hide(m)
        end
    end
    local any = (live and (target or next(externalMarkers))) or platesLive
    -- A preview on a nameplate (the setup's nameplate step) follows the plates' DoT setting, the others the target's.
    for _, m in ipairs(previews) do
        local on = (m.spec.plate and wantPlates) or (not m.spec.plate and want) or false
        m.live = on
        if not on then Hide(m) end
        any = any or on
    end
    -- A stand-in showing goes with its marker or icon (ShowcaseAll, below).
    for _, m in ipairs(previews) do
        if m.showing then Marker.ShowcaseAll() break end
    end
    -- The health liquid a level above each marker (Bars.SetOver), so its front always lies over the DoT liquids. A
    -- nameplate's is raised over its marker already (RaisePlateMarker); another addon's is not.
    Each(function(m)
        if m.spec.external then
            ns.Bars.SetOver(m.bar, OverOn(m.bar)) -- a target's and a plate's marker may share the bar
        elseif not m.spec.plate then
            ns.Bars.SetOver(m.bar, m.live)
        end
    end)
    if any and not driver then
        driver = CreateFrame("Frame")
        driver:SetScript("OnUpdate", ns.Timed("DoT marker", OnUpdate))
    end
    if driver then driver:SetShown(any and true or false) end
end

-- After the kill icon's place changed: every marker's icon moves there.
function Marker.PlaceIcons()
    Each(function(m)
        PlaceIcon(m)
        m.iconTop = nil
        RaiseIcon(m)
    end)
end

-- While a kill icon's place is being changed (asked for), the editor's examples show it whole, whatever the scene is
-- doing (the icon otherwise comes only as their DoTs near a kill), for REVEAL_FOR seconds after the last change: a
-- stand-in of the icon in its own frame, placed as the icon is, the example's own icon left out meanwhile (m.showing).
-- kind: "target" (the target frame's) or "plate" (the nameplates').
local REVEAL_FOR = 10
local revealUntil = { target = 0, plate = 0 }

local function Showcase(m)
    if m.showcase ~= nil then return m.showcase end
    m.showcase = false
    local f = CreateFrame("Frame", nil, m.spec.iconHost)
    local t = f:CreateTexture(nil, "OVERLAY")
    if not Marker.KillIcon(t, m.spec.plate and PLATE_ICON_HEIGHT or nil) then return false end
    t:SetPoint("CENTER")
    f:SetSize(t:GetSize())
    f:Hide()
    m.showcase = f
    PlaceIcon(m)
    return f
end

-- Each example's stand-in shown or not: while its reveal lasts and its marker and icon are on (m.live: the marker's own
-- setting, Marker.Apply), so it goes at once with either (a review found it stayed up to 10 s after).
local function ShowcaseAll()
    local now = GetTime()
    for _, m in ipairs(previews) do
        local kind = m.spec.plate and "plate" or "target"
        local on = not m.spec.external and m.hasIcon and m.live and now < revealUntil[kind] and ns.Core.Get(m.iconKey)
            and true or false
        local f = on and Showcase(m) or m.showcase
        m.showing = on and f and true or false
        if f then
            f:SetShown(m.showing)
            if m.showing then
                f:SetFrameLevel(m.window:GetFrameLevel() + 1)
                m.window:Hide()
            end
        end
    end
end

Marker.ShowcaseAll = ShowcaseAll

-- One timer at a time (a slider drag reveals dozens of times a second): when it runs out early, as a later change pushed
-- the end on, it waits again for what is left.
local revealTimer = false
local function RevealCheck()
    revealTimer = false
    ShowcaseAll()
    local left = math.max(revealUntil.target, revealUntil.plate) - GetTime()
    if left > 0 then
        revealTimer = true
        C_Timer.After(left + 0.05, RevealCheck)
    end
end

function Marker.Reveal(kind)
    revealUntil[kind] = GetTime() + REVEAL_FOR
    Marker.PlaceIcons()
    ShowcaseAll()
    if not revealTimer then
        revealTimer = true
        C_Timer.After(REVEAL_FOR + 0.05, RevealCheck)
    end
end

-- After a DoT colour setting changed (or a theme of the player's): every DoT liquid takes its school's theme again.
-- choice: only the liquids whose school shows that theme (a theme of the player's changed); setting: only those of that
-- colour setting (it changed, or is tried). The others keep their particles. Neither: all.
function Marker.Recolor(choice, setting)
    Each(function(m)
        for _, d in ipairs(m.liquids) do
            local own = DOT_SETTING[d.themeKey or ""]
            if d.themeKey and (not choice or ns.Core.EffectChoice(own or "") == choice)
                and (not setting or own == setting) then
                d.liquid:SetTheme(DotTheme(d.themeKey, m.spec.plate))
            end
        end
    end)
end

-- A school's own theme by its key ("blood", "holy", "fire", "plague", "frost", "shadow", "arcane"), whatever is picked
-- for it (the editor's Default tile).
function Marker.DefaultTheme(key)
    return DotTheme(key, false, true)
end

-- After an effect toggle: clear what was just switched off.
function Marker.ApplyOptions()
    Each(function(m)
        for _, d in ipairs(m.liquids) do d.liquid:ApplyOptions() end
    end)
end

-- A marker on a preview frame's health bar, fed plain numbers by source.
function Marker.Preview(spec)
    spec.mask = spec.mask or MaskOf(spec.bar)
    local m = New(spec)
    if spec.plate then RaisePlateMarker(m) end
    previews[#previews + 1] = m
    Marker.Apply()
    return m
end

-- A DoT just landed on a preview's target.
function Marker.Landed(m)
    Landed(m)
end

-- The target's markers: the target frame's and other addons' target bars'.
local function OnTargetEvent(m, event)
    if event == "applied" then
        Landed(m)
    elseif event == "crit" then
        -- A crit tears the wound open: a bleed's liquid gushes at once (DOT_LOOKS.blood).
        for _, d in ipairs(m.liquids) do
            if d.themeKey == "blood" and d.pool:IsShown() then d.liquid.gush = true end
        end
    else
        -- Read again on the next frame; another target's DoTs grow in from nothing.
        if event == "target" and m.clip:IsShown() then Hide(m) end
        m.since = REFRESH_EVERY
    end
end

ns.Dots.Listen(function(event)
    if target then OnTargetEvent(target, event) end
    for _, m in pairs(externalMarkers) do OnTargetEvent(m, event) end
end)

-- The DoT liquids on a nameplate sit one frame level above its bar, as the plate's health liquid does (Bars.lua,
-- RaisePlate), so the plate's dark background does not draw over them either.
function RaisePlateMarker(m)
    local ok, level = pcall(m.bar.GetFrameLevel, m.bar)
    if ok and type(level) == "number" and not Secret(level) then
        if m.clip.SetUsingParentLevel then m.clip:SetUsingParentLevel(false) end
        m.clip:SetFrameLevel(level + 1)
    else
        AtParentLevel(m.clip, m.bar)
    end
end

-- For the tests: the target frame's marker (nil until built), the previews', the nameplates' and other addons'.
function Marker.State()
    return target, previews, plateMarkers, externalMarkers
end

-- For /sab dots.
local function PlateDebug()
    if not PlatesWanted() then return "DoT marker on nameplates: off (Your DoTs on Nameplates, with Enemy Nameplates)" end
    local built, showing = 0, 0
    for _, m in pairs(plateMarkers) do
        built = built + 1
        if m.live and m.clip:IsShown() then showing = showing + 1 end
    end
    return string.format("DoT marker on nameplates: %s, showing on %d, built %d%s", platesLive and "on" or "off",
        showing, built, plateErr and (", error: " .. plateErr) or "")
end

function Marker.Debug()
    if stepAside then return { "DoT marker: off while DoesItDie is loaded" } end
    if not ns.Core.Get("dots") then return { "DoT marker: off (DoT Marker in the editor)", PlateDebug() } end
    if not target then return { "DoT marker: the target frame's health bar was not found", PlateDebug() } end
    local shown = {}
    for _, d in ipairs(target.liquids) do
        if d.pool:IsShown() then shown[#shown + 1] = d.themeKey or DEFAULT_THEME end
    end
    return { string.format("DoT marker: on, %s, liquids %s%s, mask %s, kill icon %s%s",
        target.clip:IsShown() and "showing" or "hidden", #shown > 0 and table.concat(shown, " then ") or "none",
        target.under and " under the health liquid" or " over the game's fill", target.spec.mask and "yes" or "no",
        not target.hasIcon and "missing (no atlas)" or ns.Core.Get("dotKillIcon") and "on" or "off",
        target.err and (", error: " .. target.err) or ""), PlateDebug() }
end
