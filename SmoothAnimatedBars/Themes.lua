-- Liquid themes, ported from Smooth Experience Bar. A theme only needs the fields it changes; anything
-- missing falls back to the default theme. Colours are { r, g, b } in 0..1.
--
-- Besides colours a theme can set (see Liquid.lua for the defaults):
--   physics   = { amplitude, stiffness, damping, coupling, slosh, ambient, crest }  how the liquid moves
--   swirl     = { texture, flow = { u, v }, alpha, pulse, pulseRate, rise }  the veins inside
--   clouds    = { texture, dark, light, scale }                           slow clouds behind the veins
--   core      = { alpha, pulseRate }                                      glow through the middle (glow colour)
--   shade     = { dark, color, hot, hotColor }                            dark from the top, hot light from the bottom
--   flicker   = { amount, rate }                                          the whole liquid brightening and dimming
--   crackle   = { rate, energyRate, alpha, glow, sheet, strokes, length, color }  lightning in the clouds
--   swirlC    = third vein colour for the clouds; defaults to swirlA turned a little round the colour wheel
--   bubbles   = { texture, blend, rate, energyRate, rise, size, alpha, drift, splash }
--   burst     = { texture, blend, mode = "throw" | "attract", buoyancy, drag, spin, twinkle, wander, orient }
--   ambient   = { { area, rate, energyRate, texture, blend, size, life, vx, vy, buoyancy, drag,
--                   spin, twinkle, wander, orient, grow, alpha, from, to, reach }, ... }  continuous particles
--   Resolve(self, unit, preview) -> theme   pick colours once the unit is known (class, faction); nil for none
--   Colors(self, t, frac)  -> fillA, fillB, accent   animate colours every frame
--   Animate(self, liquid, t, dt)   stir the liquid every frame (liquid:Warm, :Ripple); state goes on liquid

local _, ns = ...

local floor = math.floor

local Themes = { list = {}, order = {}, default = "luxthos" }
ns.Themes = Themes

function Themes.Register(key, theme)
    theme.key = key
    if key ~= Themes.default then
        setmetatable(theme, { __index = Themes.list[Themes.default] })
    end
    Themes.list[key] = theme
    Themes.order[#Themes.order + 1] = key
end

function Themes.Get(key)
    return Themes.list[key] or Themes.list[Themes.default]
end

--------------------------------------------------------------------------------
-- Colour helpers
--------------------------------------------------------------------------------

local WHITE = { 1, 1, 1 }

local function Mix(a, b, t)
    return { a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t, a[3] + (b[3] - a[3]) * t }
end

local function Scale(c, k)
    return { c[1] * k, c[2] * k, c[3] * k }
end

local function HSV(h, s, v)
    h = (h % 1) * 6
    local i = floor(h)
    local f = h - i
    local p, q, t = v * (1 - s), v * (1 - s * f), v * (1 - s * (1 - f))
    if i == 0 then return v, t, p
    elseif i == 1 then return q, v, p
    elseif i == 2 then return p, v, t
    elseif i == 3 then return p, q, v
    elseif i == 4 then return t, p, v end
    return v, p, q
end

-- A full colour set built from one base colour, for the game's bar colours, class and similar themes.
-- deep: for a nameplate's colour, which the game fills at full saturation (an enemy's measured (144, 0, 0) in game).
-- The white the unit frames' themes take toward the front and in the swirl greyed it out there, to (145, 45, 42), so
-- a deep theme takes no white at all, and keeps its clouds, lightning and particles to its own hue.
local function FromColor(c, template, deep)
    local t
    if deep then
        t = {
            -- Nearly flat along the bar, as the game's fill is (its shading runs top to bottom only).
            fillA = Scale(c, 0.9), fillB = c,
            -- The front line is added light: in the colour itself it saturated into a solid bright block ahead of
            -- whatever lies behind the health (a DoT liquid), so it is half as strong.
            tip = Scale(c, 0.5), glow = c, swirlA = c, swirlB = c, bubble = c, splashFrom = c, splashTo = c,
            -- The light clouds and dark pockets otherwise drift to hues round the wheel (orange and magenta from a
            -- red), which in game still greyed it to (119, 37, 36) with the white gone.
            swirlC = c, deepColor = c,
            -- Lightning's arc and bloom are otherwise drawn most of the way to white, and the default theme's own
            -- particles (inherited) have colours of their own. With the effects off the plate measured pure red
            -- in game, and with them on still grey, so on a deep theme every light is its colour.
            pureLight = true, ambient = false,
            crackle = { color = c },
        }
    else
        t = {
            fillA = Scale(c, 0.42), fillB = Mix(c, WHITE, 0.15),
            tip = Mix(c, WHITE, 0.75), glow = Mix(c, WHITE, 0.3),
            swirlA = Mix(c, WHITE, 0.55), swirlB = Mix(c, WHITE, 0.35), bubble = Mix(c, WHITE, 0.8),
            splashFrom = Mix(c, WHITE, 0.6), splashTo = c,
        }
    end
    return setmetatable(t, { __index = template })
end
Themes.FromColor = FromColor

--------------------------------------------------------------------------------
-- The player's own themes
--------------------------------------------------------------------------------

-- Themes the player makes in the editor (Core.NewTheme), kept account-wide (SmoothAnimatedBarsDB.customThemes) and
-- picked like any other. Each is four colours on the look of a built-in theme (its base: how it moves, its textures and
-- particles). Keys are "user:<n>", never used twice, so a built-in theme can never take one. They are in Themes.list
-- but not Themes.order (the built-in themes, which other addons are offered); Themes.custom lists them in the order
-- made. Themes.customVersion counts every change, for the editor's tiles.
Themes.custom = {}
Themes.customVersion = 0
-- The colours a player sets, by name: the fill at the back, the fill at the front, the front's line and glow, and the
-- veins inside (with the sparks and particles).
Themes.CUSTOM_COLORS = { "fillA", "fillB", "glow", "swirlA" }

-- Whether a theme can be a custom one's base: a built-in one whose colours are its own. Class Color, Faction and
-- Prismatic work theirs out (Resolve, Colors), which would override the player's.
function Themes.IsBase(key)
    local theme = Themes.list[key]
    return theme ~= nil and not theme.custom and not theme.Resolve and not theme.Colors
end

-- The built-in themes a custom one can take its look from, in their order.
function Themes.Bases()
    local out = {}
    for _, key in ipairs(Themes.order) do
        if Themes.IsBase(key) then out[#out + 1] = key end
    end
    return out
end

-- A copy of a base's table of settings with its colours replaced (colors: field -> colour), or nil if it has none.
local function Recolored(t, colors)
    if type(t) ~= "table" then return nil end
    local out = {}
    for k, v in pairs(t) do out[k] = v end
    for k, v in pairs(colors) do
        if out[k] ~= nil then out[k] = v end
    end
    return out
end

-- The theme for a custom one's spec ({ name, base, colors = { fillA, fillB, glow, swirlA } as { r, g, b } }): the base's
-- look in the player's colours. Every colour the base sets is taken from those four, its particles' and lightning's
-- too, so none of the base's own hues is left (a custom theme on Fire's look in blue had orange sparks otherwise).
function Themes.BuildCustom(spec)
    local base = Themes.IsBase(spec.base) and Themes.list[spec.base] or Themes.list[Themes.default]
    local c = spec.colors
    local A, B, G, V = c.fillA, c.fillB, c.glow, c.swirlA
    local t = {
        name = spec.name, custom = true, base = base.key,
        fillA = A, fillB = B, glow = G, swirlA = V,
        tip = Mix(G, WHITE, 0.7),
        swirlB = Mix(V, B, 0.5),
        swirlC = Mix(V, G, 0.5),
        deepColor = A,
        bubble = Mix(V, WHITE, 0.6),
        splashFrom = Mix(G, WHITE, 0.5),
        splashTo = V,
    }
    t.crackle = Recolored(base.crackle, { color = G })
    t.shade = Recolored(base.shade, { color = Scale(A, 0.25), hotColor = Mix(G, B, 0.5) })
    if type(base.ambient) == "table" then
        t.ambient = {}
        for i, em in ipairs(base.ambient) do
            t.ambient[i] = Recolored(em, { from = Mix(G, WHITE, 0.3), to = V })
        end
    end
    return setmetatable(t, { __index = base })
end

-- An effect's look (the markers' changes to a theme: a bandage's pluses, a poison's skulls, a bleed's heartbeat) taken
-- onto a theme the player picked for it (HealMarker.lua, Marker.lua): a copy of look's changes with its own colours
-- left out (colors, its splash), and its particles in the theme's colours, as a custom theme's are (BuildCustom), beside
-- the theme's own (a review found Frost's snow lost on a bleed: the look's list hid the theme's). Its behaviour stays:
-- what it throws and how it moves.
function Themes.OnTheme(look, theme)
    local out = {}
    for field, value in pairs(look or {}) do
        if field ~= "colors" and field ~= "splashFrom" and field ~= "splashTo" then out[field] = value end
    end
    if type(out.ambient) == "table" then
        local both = {}
        if type(theme.ambient) == "table" then
            for _, em in ipairs(theme.ambient) do both[#both + 1] = em end
        end
        for _, em in ipairs(out.ambient) do
            both[#both + 1] = Recolored(em, { from = Mix(theme.glow, WHITE, 0.3), to = theme.swirlA })
        end
        out.ambient = both
    end
    return out
end

-- Puts a custom theme in (or replaces it), built from its spec.
function Themes.SetCustom(key, spec)
    local theme = Themes.BuildCustom(spec)
    theme.key = key
    if not Themes.list[key] then Themes.custom[#Themes.custom + 1] = key end
    Themes.list[key] = theme
    Themes.customVersion = Themes.customVersion + 1
    return theme
end

function Themes.RemoveCustom(key)
    if not (Themes.list[key] and Themes.list[key].custom) then return end
    Themes.list[key] = nil
    for i, k in ipairs(Themes.custom) do
        if k == key then
            table.remove(Themes.custom, i)
            break
        end
    end
    Themes.customVersion = Themes.customVersion + 1
end

--------------------------------------------------------------------------------
-- Default
--------------------------------------------------------------------------------

-- The look of Smooth Experience Bar's default theme (after the Luxthos Experience Bar WeakAura).
Themes.Register("luxthos", {
    name = "Amethyst",

    fillA      = { 0.337, 0.388, 1.000 },   -- left edge of the fill gradient
    fillB      = { 0.776, 0.380, 1.000 },   -- colour at the liquid front
    tip        = { 1.00, 0.92, 1.00 },      -- bright line along the liquid front
    glow       = { 0.85, 0.70, 1.00 },      -- glow around the front
    swirlA     = { 0.85, 0.72, 1.00 },      -- magic veins, two layers
    swirlB     = { 0.55, 0.85, 1.00 },
    bubble     = { 1.00, 1.00, 1.00 },
    splashFrom = { 0.90, 0.75, 1.00 },      -- motes thrown off by changes fade between these
    splashTo   = { 1.00, 0.55, 0.95 },
})

--------------------------------------------------------------------------------
-- Smart themes
--------------------------------------------------------------------------------

local HOSTILE, NEUTRAL, FRIENDLY = { 0.90, 0.15, 0.10 }, { 0.95, 0.80, 0.20 }, { 0.20, 0.85, 0.25 }

local function IsSecret(v)
    return issecretvalue and issecretvalue(v)
end

-- A class's colour by its token ("WARRIOR"), or nil.
local function ColorOfClass(class)
    local colors = CUSTOM_CLASS_COLORS or RAID_CLASS_COLORS
    local cc = class and colors and colors[class]
    if not cc then return nil end
    local c = { cc.r, cc.g, cc.b }
    if c[1] + c[2] + c[3] > 2.6 then c = Scale(c, 0.8) end -- priests: silver rather than white
    return c
end

-- A unit's class colour, or nil if the client will not say.
local function ClassOf(unit)
    local ok, _, class = pcall(UnitClass, unit)
    if not ok or IsSecret(class) then return nil end
    return ColorOfClass(class)
end

-- The colours the game gives nameplates' bars: pure red, yellow and green (its fill shows an enemy's as (144, 0, 0)).
local PLATE_HOSTILE, PLATE_NEUTRAL, PLATE_FRIENDLY = { 1, 0, 0 }, { 1, 1, 0 }, { 0, 1, 0 }

-- A unit's colour by how it stands with the player, or nil if the client will not say. plate: in the nameplates'
-- pure colours rather than the softer ones the unit frames' Reaction uses.
local function ReactionOf(unit, plate)
    local ok, reaction = pcall(UnitReaction, unit, "player")
    if not ok or IsSecret(reaction) or not reaction then return nil end
    if reaction <= 3 then return plate and PLATE_HOSTILE or HOSTILE end
    if reaction == 4 then return plate and PLATE_NEUTRAL or NEUTRAL end
    return plate and PLATE_FRIENDLY or FRIENDLY
end
-- Red, yellow or green by how the unit stands to the player, or nil if the client will not say (nameplates, Bars.lua).
Themes.ReactionColor = ReactionOf

-- The colour Class Color gives a bar of this unit, or nil if the client will not say: the player's own class (on
-- the pet's bars too), another player's class (target, focus, target of target), and for a mob what the
-- mobClassColor setting asks for (nil for "game"). A preview's target stands for a
-- hostile mob, whose class it does not have, so there it shows the player's class in place of the mob's. class: the
-- class a preview's bar stands for (the setup's example party members).
function Themes.UnitColor(unit, preview, class)
    if class then return ColorOfClass(class) end
    if not unit or unit == "player" or unit == "pet" then return ClassOf("player") end
    local mobs = ns.Core.Get("mobClassColor")
    if preview then
        if mobs == "game" then return nil end
        if mobs == "reaction" then return HOSTILE end
        return ClassOf("player")
    end
    local ok, isPlayer = pcall(UnitIsPlayer, unit)
    if not ok or IsSecret(isPlayer) then return nil end
    if isPlayer or mobs == "class" then return ClassOf(unit) end
    if mobs == "game" then return nil end
    if mobs == "own" then return ClassOf("player") end
    return ReactionOf(unit)
end

Themes.Register("class", {
    name = "Class Color",
    Resolve = function(self, unit, preview, class)
        local c = Themes.UnitColor(unit, preview, class)
        if c then return FromColor(c, self) end
        if unit and unit ~= "player" and unit ~= "pet" then return nil end -- the bar's own colour
        return self
    end,
})

local ALLIANCE = {
    fillA = { 0.06, 0.14, 0.48 }, fillB = { 0.25, 0.50, 1.00 },
    tip = { 1.00, 0.90, 0.55 }, glow = { 1.00, 0.85, 0.40 },
    swirlA = { 1.00, 0.85, 0.40 }, swirlB = { 0.50, 0.70, 1.00 },
    splashFrom = { 1.00, 0.92, 0.60 }, splashTo = { 1.00, 0.75, 0.25 },
}

local HORDE = {
    fillA = { 0.30, 0.02, 0.02 }, fillB = { 0.85, 0.12, 0.08 },
    tip = { 1.00, 0.80, 0.50 }, glow = { 1.00, 0.55, 0.25 },
    swirlA = { 1.00, 0.60, 0.30 }, swirlB = { 0.70, 0.25, 0.15 },
    splashFrom = { 1.00, 0.75, 0.40 }, splashTo = { 0.90, 0.20, 0.10 },
}

Themes.Register("faction", {
    name = "Faction",
    Resolve = function(self)
        local faction = UnitFactionGroup("player")
        local set = faction == "Alliance" and ALLIANCE or faction == "Horde" and HORDE
        if not set then return self end
        return setmetatable(set, { __index = self })
    end,
})

local prismA, prismB, prismAccent = { 0, 0, 0 }, { 0, 0, 0 }, { 0, 0, 0 }

Themes.Register("prismatic", {
    name = "Prismatic",
    tip = { 1, 1, 1 }, swirlB = { 1, 1, 1 }, bubble = { 1, 1, 1 },
    Colors = function(self, t)
        local h = t * 0.04 -- one full cycle every 25 seconds
        prismA[1], prismA[2], prismA[3] = HSV(h, 0.85, 0.55)
        prismB[1], prismB[2], prismB[3] = HSV(h + 0.1, 0.65, 1)
        prismAccent[1], prismAccent[2], prismAccent[3] = HSV(h + 0.1, 0.4, 1)
        return prismA, prismB, prismAccent
    end,
})

--------------------------------------------------------------------------------
-- Colour themes
--------------------------------------------------------------------------------

Themes.Register("arcane", {
    name = "Arcane",
    crackle    = { rate = 0.2 },                               -- restless arcane energy
    fillA      = { 0.55, 0.10, 0.65 },
    fillB      = { 0.30, 0.85, 1.00 },
    tip        = { 0.90, 1.00, 1.00 },
    glow       = { 0.60, 0.90, 1.00 },
    swirlA     = { 1.00, 0.60, 1.00 },
    swirlB     = { 0.50, 1.00, 1.00 },
    bubble     = { 0.90, 0.90, 1.00 },
    splashFrom = { 1.00, 0.70, 1.00 },
    splashTo   = { 0.40, 0.90, 1.00 },
    burst      = { texture = "Star", twinkle = 6 },
})

Themes.Register("fel", {
    name = "Fel",
    fillA      = { 0.10, 0.42, 0.06 },
    fillB      = { 0.55, 1.00, 0.15 },
    tip        = { 0.90, 1.00, 0.80 },
    glow       = { 0.50, 1.00, 0.30 },
    swirlA     = { 0.70, 1.00, 0.40 },
    swirlB     = { 0.30, 1.00, 0.60 },
    bubble     = { 0.85, 1.00, 0.80 },
    splashFrom = { 0.80, 1.00, 0.50 },
    splashTo   = { 0.30, 1.00, 0.20 },
    ambient    = {
        -- Fel smoke rising off the front.
        { area = "vapour", rate = 2.4, energyRate = 3, texture = "Wisp", blend = "BLEND", size = { 14, 24 },
          life = { 1.8, 2.8 }, vx = { -3, 3 }, vy = { 6, 12 }, buoyancy = 3, drag = 0.6, spin = { -0.4, 0.4 },
          grow = true, alpha = 0.59, from = { 0.60, 1.00, 0.40 }, to = { 0.25, 0.55, 0.15 } },
    },
})

Themes.Register("holy", {
    name = "Holy",
    fillA      = { 0.80, 0.50, 0.08 },
    fillB      = { 1.00, 0.92, 0.45 },
    tip        = { 1.00, 1.00, 0.90 },
    glow       = { 1.00, 0.90, 0.50 },
    swirlA     = { 1.00, 0.95, 0.70 },
    swirlB     = { 1.00, 0.85, 0.50 },
    bubble     = { 1.00, 1.00, 0.90 },
    splashFrom = { 1.00, 0.95, 0.70 },
    splashTo   = { 1.00, 0.80, 0.30 },
})

Themes.Register("blood", {
    name = "Blood",
    fillA      = { 0.38, 0.02, 0.05 },
    fillB      = { 0.95, 0.15, 0.15 },
    tip        = { 1.00, 0.80, 0.80 },
    glow       = { 1.00, 0.30, 0.30 },
    swirlA     = { 1.00, 0.50, 0.50 },
    swirlB     = { 1.00, 0.30, 0.40 },
    bubble     = { 1.00, 0.85, 0.85 },
    splashFrom = { 1.00, 0.60, 0.60 },
    splashTo   = { 0.90, 0.15, 0.20 },
})

Themes.Register("ember", {
    name = "Ember",
    fillA      = { 0.50, 0.10, 0.00 },
    fillB      = { 1.00, 0.62, 0.10 },
    tip        = { 1.00, 0.95, 0.70 },
    glow       = { 1.00, 0.60, 0.20 },
    swirlA     = { 1.00, 0.70, 0.30 },
    swirlB     = { 1.00, 0.45, 0.15 },
    bubble     = { 1.00, 0.85, 0.60 },
    splashFrom = { 1.00, 0.90, 0.50 },
    splashTo   = { 1.00, 0.35, 0.05 },
    swirl      = { texture = "Heat", flow = { 0.2, -1 }, alpha = 0.8 },
    burst      = { texture = "Ember", buoyancy = 45 },
})

Themes.Register("tidal", {
    name = "Tidal",
    fillA      = { 0.00, 0.22, 0.34 },
    fillB      = { 0.10, 0.80, 0.80 },
    tip        = { 0.95, 1.00, 1.00 },
    glow       = { 0.50, 1.00, 1.00 },
    swirlA     = { 0.70, 1.00, 1.00 },
    swirlB     = { 0.40, 0.90, 1.00 },
    bubble     = { 1.00, 1.00, 1.00 },
    splashFrom = { 0.90, 1.00, 1.00 },
    splashTo   = { 0.30, 0.90, 0.90 },
    physics    = { damping = 2.2, coupling = 1100, slosh = 0.25, ambient = 1.8 }, -- livelier waves
    swirl      = { texture = "Caustics", flow = { 1, 0.2 }, alpha = 1.2 },
    bubbles    = { rate = 1.5, energyRate = 20 },
})

Themes.Register("plague", {
    name = "Plague",
    fillA      = { 0.22, 0.28, 0.04 },
    fillB      = { 0.75, 0.85, 0.15 },
    tip        = { 0.95, 1.00, 0.70 },
    glow       = { 0.80, 1.00, 0.30 },
    swirlA     = { 0.80, 1.00, 0.30 },
    swirlB     = { 0.60, 0.80, 0.20 },
    bubble     = { 0.85, 1.00, 0.45 },
    splashFrom = { 0.90, 1.00, 0.50 },
    splashTo   = { 0.50, 0.70, 0.10 },
    swirl      = { texture = "Nebula", alpha = 1.3 },
    bubbles    = { rate = 1.2 },
    ambient    = {
        -- Toxic fumes rising off the front.
        { area = "vapour", rate = 3, energyRate = 3, texture = "Wisp", blend = "BLEND", size = { 14, 24 },
          life = { 1.8, 2.8 }, vx = { -3, 3 }, vy = { 6, 12 }, buoyancy = 3, drag = 0.6, spin = { -0.4, 0.4 },
          grow = true, alpha = 0.68, from = { 0.80, 0.90, 0.40 }, to = { 0.45, 0.50, 0.15 } },
    },
})

Themes.Register("midnight", {
    name = "Midnight",
    fillA      = { 0.04, 0.06, 0.22 },
    fillB      = { 0.55, 0.62, 0.80 },
    tip        = { 0.90, 0.95, 1.00 },
    glow       = { 0.70, 0.80, 1.00 },
    swirlA     = { 0.80, 0.85, 1.00 },
    swirlB     = { 0.60, 0.65, 0.90 },
    bubble     = { 0.90, 0.92, 1.00 },
    splashFrom = { 0.90, 0.95, 1.00 },
    splashTo   = { 0.60, 0.70, 1.00 },
    swirl      = { alpha = 0.7 },
})

Themes.Register("sunset", {
    name = "Sunset",
    fillA      = { 0.62, 0.10, 0.45 },
    fillB      = { 1.00, 0.55, 0.20 },
    tip        = { 1.00, 0.92, 0.80 },
    glow       = { 1.00, 0.60, 0.40 },
    swirlA     = { 1.00, 0.70, 0.60 },
    swirlB     = { 1.00, 0.50, 0.70 },
    bubble     = { 1.00, 0.92, 0.85 },
    splashFrom = { 1.00, 0.85, 0.60 },
    splashTo   = { 1.00, 0.40, 0.60 },
})

--------------------------------------------------------------------------------
-- Outland zones
--------------------------------------------------------------------------------

Themes.Register("zangarmarsh", {
    name = "Zangarmarsh",
    fillA      = { 0.03, 0.18, 0.32 },
    fillB      = { 0.20, 0.75, 0.75 },
    tip        = { 0.85, 1.00, 0.95 },
    glow       = { 0.40, 1.00, 0.90 },
    swirlA     = { 0.50, 1.00, 0.90 },
    swirlB     = { 0.40, 0.70, 1.00 },
    bubble     = { 0.80, 1.00, 0.95 },
    splashFrom = { 0.70, 1.00, 0.90 },
    splashTo   = { 0.30, 0.80, 1.00 },
    swirl      = { texture = "Caustics", alpha = 0.8, flow = { 0.6, 0.3 } },
    -- Glowing mushroom spores drifting in the liquid and floating up out of it.
    ambient    = {
        { area = "liquid", rate = 1.5, texture = "Glow", size = { 9, 16 }, life = { 2, 3.5 },
          vx = { -4, 4 }, vy = { 2, 8 }, buoyancy = 2, drag = 0.5, twinkle = 0.7,
          from = { 0.60, 1.00, 0.90 }, to = { 0.30, 0.80, 1.00 } },
        { area = "surface", rate = 0.6, texture = "Glow", size = { 8, 13 }, life = { 2, 3 },
          vx = { -6, 6 }, vy = { 6, 14 }, buoyancy = 2, drag = 0.4, twinkle = 0.9,
          from = { 0.60, 1.00, 0.90 }, to = { 0.40, 0.70, 1.00 } },
    },
})

Themes.Register("netherstorm", {
    name = "Netherstorm",
    crackle    = { rate = 0.35, energyRate = 7 },              -- a storm in a bottle
    fillA      = { 0.22, 0.04, 0.42 },
    fillB      = { 0.65, 0.35, 1.00 },
    tip        = { 0.60, 1.00, 0.95 },
    glow       = { 0.40, 1.00, 0.90 },
    swirlA     = { 0.40, 1.00, 0.90 },
    swirlB     = { 0.60, 0.50, 1.00 },
    bubble     = { 0.70, 1.00, 0.95 },
    splashFrom = { 0.60, 1.00, 0.95 },
    splashTo   = { 0.60, 0.40, 1.00 },
    swirl      = { texture = "Tendrils", flow = { 1.5, 0 } }, -- crackling mana arcs
    burst      = { texture = "Star", twinkle = 8 },
})

Themes.Register("hellfire", {
    name = "Hellfire",
    fillA      = { 0.28, 0.03, 0.02 },
    fillB      = { 0.85, 0.26, 0.06 },
    tip        = { 1.00, 0.85, 0.60 },
    glow       = { 1.00, 0.50, 0.20 },
    swirlA     = { 1.00, 0.60, 0.30 },
    swirlB     = { 0.50, 1.00, 0.30 },
    bubble     = { 0.50, 1.00, 0.30 }, -- fel bubbles in the fire
    splashFrom = { 0.60, 1.00, 0.40 },
    splashTo   = { 0.30, 0.90, 0.20 },
    swirl      = { texture = "Cracks", alpha = 0.6, flow = { 0.4, 0 } },
    bubbles    = { rate = 1 },
})

Themes.Register("nagrand", {
    name = "Nagrand",
    fillA      = { 0.15, 0.45, 0.15 },
    fillB      = { 0.45, 0.75, 1.00 },
    tip        = { 1.00, 1.00, 1.00 },
    glow       = { 0.80, 0.95, 1.00 },
    swirlA     = { 1.00, 1.00, 1.00 },
    swirlB     = { 0.80, 0.95, 1.00 },
    bubble     = { 1.00, 1.00, 1.00 },
    splashFrom = { 1.00, 1.00, 1.00 },
    splashTo   = { 0.50, 0.80, 1.00 },
    swirl      = { texture = "Nebula", alpha = 0.9, flow = { 0.5, 0 } }, -- drifting clouds
})

--------------------------------------------------------------------------------
-- Effect themes: these change how the liquid moves and what it throws off
--------------------------------------------------------------------------------

Themes.Register("fire", {
    name = "Fire",
    fillA      = { 0.32, 0.02, 0.00 },
    fillB      = { 1.00, 0.44, 0.04 },
    tip        = { 1.00, 1.00, 0.85 },
    glow       = { 1.00, 0.60, 0.18 },
    -- Green stays well under red throughout: added light that takes both to 1 reads lemon, nearly green, by the
    -- orange, and anything dark laid over yellow reads olive.
    swirlA     = { 1.00, 0.70, 0.28 },
    swirlB     = { 1.00, 0.40, 0.04 },
    swirlC     = { 1.00, 0.42, 0.05 },
    splashFrom = { 1.00, 0.95, 0.60 },
    splashTo   = { 1.00, 0.25, 0.00 },
    -- Quick, jumpy and always flickering: flame tongues licking upward, a hot base and a smoky top.
    physics    = { stiffness = 150, damping = 2.4, coupling = 1250, slosh = 0.24, ambient = 2.4 },
    swirl      = { texture = "Flames", flow = { 0.05, -1 }, rise = 24, alpha = 2.4 },
    clouds     = { dark = 0.08, light = 0.25 }, -- the shade's dark top does the clouds' darkening
    shade      = { dark = 0.62, color = { 0.10, 0.01, 0.00 }, hot = 0.55, hotColor = { 1.00, 0.62, 0.18 } },
    flicker    = { amount = 0.22, rate = 7 },
    crackle    = { rate = 0, energyRate = 3, sheet = 1, glow = 0.8 }, -- flare-ups, never arcs
    bubbles    = { rate = 0, energyRate = 0, splash = 0 },
    burst      = { texture = "Spark", orient = true, wander = 90, buoyancy = 60, drag = 1.0 },
    ambient    = {
        -- Quick small sparks spat off the top of the fire, cooling from white-gold to deep red.
        { area = "surface", rate = 7, energyRate = 35, texture = "Spark", orient = true, wander = 140,
          size = { 7, 11 }, life = { 0.5, 1.1 }, vx = { -14, 14 }, vy = { 30, 65 }, buoyancy = 20, drag = 0.9,
          twinkle = 9, from = { 1.00, 0.95, 0.70 }, to = { 0.85, 0.12, 0.00 } },
        -- A few bigger, slower embers that drift higher and wander more.
        { area = "surface", rate = 1.2, energyRate = 5, texture = "Spark", orient = true, wander = 70,
          size = { 11, 15 }, life = { 1.1, 1.9 }, vx = { -8, 8 }, vy = { 14, 28 }, buoyancy = 6, drag = 0.4,
          twinkle = 4, from = { 1.00, 0.82, 0.45 }, to = { 0.70, 0.07, 0.00 } },
    },
})

Themes.Register("frost", {
    name = "Frost",
    fillA      = { 0.10, 0.32, 0.85 },
    fillB      = { 0.45, 0.90, 1.00 },
    tip        = { 0.90, 1.00, 1.00 },
    glow       = { 0.60, 0.90, 1.00 },
    swirlA     = { 0.80, 0.95, 1.00 },
    swirlB     = { 0.50, 0.80, 1.00 },
    splashFrom = { 0.85, 0.95, 1.00 },
    splashTo   = { 0.40, 0.80, 1.00 },
    -- Thick and slow, nearly frozen.
    physics    = { stiffness = 60, damping = 7, coupling = 500, slosh = 0.1, ambient = 0.3 },
    swirl      = { texture = "Frost", flow = { 0.3, 0 }, alpha = 1.1 },
    bubbles    = { rate = 0, energyRate = 0 },
    burst      = { texture = "Snow", buoyancy = -15, drag = 1.2, spin = { -2, 2 } },
    ambient    = {
        -- Ice crystals forming along the front.
        { area = "front", rate = 3, energyRate = 6, texture = "Crystal", size = { 8, 14 }, life = { 1.5, 3 },
          vx = { -2, 0 }, vy = { -1, 1 }, buoyancy = 0, drag = 3, grow = true, alpha = 0.8,
          from = { 0.90, 1.00, 1.00 }, to = { 0.60, 0.85, 1.00 } },
        -- Snow drifting down onto the bar.
        { area = "above", rate = 1.2, texture = "Snow", size = { 7, 12 }, life = { 2.5, 4 },
          vx = { 3, 10 }, vy = { -14, -8 }, buoyancy = 0, drag = 0.2, spin = { -1.5, 1.5 }, alpha = 0.8,
          from = { 1.00, 1.00, 1.00 }, to = { 0.70, 0.90, 1.00 } },
        -- Cold mist rising off the front.
        { area = "vapour", rate = 2, energyRate = 3, texture = "Wisp", blend = "BLEND", size = { 14, 24 },
          life = { 1.8, 2.8 }, vx = { -3, 3 }, vy = { 6, 12 }, buoyancy = 3, drag = 0.6, spin = { -0.4, 0.4 },
          grow = true, alpha = 0.51, from = { 0.95, 1.00, 1.00 }, to = { 0.70, 0.85, 1.00 } },
    },
})

Themes.Register("honey", {
    name = "Honey",
    crackle    = { rate = 0, energyRate = 0 },
    fillA      = { 0.55, 0.30, 0.02 },
    fillB      = { 1.00, 0.75, 0.20 },
    tip        = { 1.00, 0.95, 0.70 },
    glow       = { 1.00, 0.80, 0.30 },
    swirlA     = { 1.00, 0.90, 0.50 },
    swirlB     = { 1.00, 0.70, 0.30 },
    bubble     = { 1.00, 0.95, 0.70 },
    splashFrom = { 1.00, 0.90, 0.50 },
    splashTo   = { 0.90, 0.55, 0.05 },
    -- Very slow and sticky, with big lazy waves.
    physics    = { amplitude = 14, stiffness = 25, damping = 5, coupling = 250, slosh = 0.35, ambient = 0.5 },
    swirl      = { texture = "Nebula", alpha = 0.9, flow = { 0.3, 0.05 } },
    bubbles    = { rate = 0.3, energyRate = 3, rise = { 4, 8 }, size = { 5, 9 }, alpha = 0.7 },
    burst      = { texture = "Glow", buoyancy = -30, drag = 2.5 }, -- drips that fall
})

Themes.Register("lava", {
    name = "Lava",
    fillA      = { 0.25, 0.02, 0.00 },
    fillB      = { 1.00, 0.35, 0.00 },
    tip        = { 1.00, 0.80, 0.30 },
    glow       = { 1.00, 0.40, 0.05 },
    swirlA     = { 1.00, 0.75, 0.20 },
    swirlB     = { 1.00, 0.40, 0.05 },
    bubble     = { 1.00, 0.60, 0.10 },
    splashFrom = { 1.00, 0.90, 0.40 },
    splashTo   = { 1.00, 0.25, 0.00 },
    -- Heavy and slow; the cracks throb with heat.
    physics    = { stiffness = 35, damping = 4, coupling = 350, slosh = 0.25, ambient = 0.7 },
    swirl      = { texture = "Cracks", flow = { 0.15, 0 }, alpha = 1.4, pulse = 0.25, pulseRate = 0.35 },
    bubbles    = { texture = "Glow", blend = "ADD", rate = 0.8, energyRate = 6, rise = { 5, 10 }, size = { 5, 9 }, alpha = 0.8 },
    burst      = { texture = "Ember", buoyancy = -40, drag = 0.8 }, -- sparks that arc up and fall back
    ambient    = {
        { area = "surface", rate = 0.8, energyRate = 8, texture = "Mote", size = { 5, 9 }, life = { 0.5, 1 },
          vx = { -15, 15 }, vy = { 30, 60 }, buoyancy = -80, drag = 0.5,
          from = { 1.00, 0.90, 0.50 }, to = { 1.00, 0.30, 0.00 } },
    },
})

Themes.Register("cosmic", {
    name = "Cosmic",
    fillA      = { 0.03, 0.02, 0.12 },
    fillB      = { 0.30, 0.15, 0.55 },
    tip        = { 0.80, 0.80, 1.00 },
    glow       = { 0.50, 0.40, 1.00 },
    swirlA     = { 0.60, 0.40, 1.00 },
    swirlB     = { 0.30, 0.60, 1.00 },
    splashFrom = { 1.00, 1.00, 1.00 },
    splashTo   = { 0.60, 0.70, 1.00 },
    swirl      = { texture = "Nebula", alpha = 1.6, flow = { 0.4, 0.1 } },
    bubbles    = { rate = 0, energyRate = 0 },
    burst      = { texture = "Star", twinkle = 5, buoyancy = 0, drag = 1.2 },
    ambient    = {
        -- Stars twinkling inside the liquid.
        { area = "liquid", rate = 8, energyRate = 10, texture = "Mote", size = { 8, 14 }, life = { 1.5, 3 },
          vx = { -1, 1 }, vy = { -1, 1 }, buoyancy = 0, drag = 1, twinkle = 1.5,
          from = { 1.00, 1.00, 1.00 }, to = { 0.70, 0.80, 1.00 } },
    },
})

Themes.Register("nature", {
    name = "Nature",
    crackle    = { rate = 0, energyRate = 0 },
    fillA      = { 0.10, 0.30, 0.05 },
    fillB      = { 0.45, 0.80, 0.20 },
    tip        = { 0.90, 1.00, 0.70 },
    glow       = { 0.70, 1.00, 0.40 },
    swirlA     = { 1.00, 1.00, 0.70 },
    swirlB     = { 0.70, 1.00, 0.40 },
    bubble     = { 0.90, 1.00, 0.80 },
    splashFrom = { 0.60, 0.90, 0.30 },
    splashTo   = { 0.90, 0.75, 0.20 },
    swirl      = { texture = "Caustics", alpha = 0.7, flow = { 0.4, 0.2 } }, -- dappled sunlight
    bubbles    = { rate = 0.3 },
    burst      = { texture = "Leaf", blend = "BLEND", buoyancy = -12, drag = 1.5, spin = { -3, 3 } },
    ambient    = {
        -- Leaves drifting down onto the bar.
        { area = "above", rate = 0.5, energyRate = 3, texture = "Leaf", blend = "BLEND", size = { 7, 11 },
          life = { 2.5, 4 }, vx = { 4, 12 }, vy = { -12, -6 }, buoyancy = 0, drag = 0.2, spin = { -2, 2 },
          from = { 0.60, 0.90, 0.30 }, to = { 0.90, 0.75, 0.20 } },
        -- Specks of pollen glinting in the liquid.
        { area = "liquid", rate = 1, texture = "Mote", size = { 6, 10 }, life = { 1, 2 },
          vx = { -3, 3 }, vy = { 2, 6 }, buoyancy = 0, drag = 1, twinkle = 2,
          from = { 1.00, 0.95, 0.60 }, to = { 1.00, 0.85, 0.30 } },
    },
})

Themes.Register("void", {
    name = "Void",
    crackle    = { rate = 0.15 },
    fillA      = { 0.16, 0.04, 0.32 },
    fillB      = { 0.55, 0.25, 0.95 },
    tip        = { 0.85, 0.70, 1.00 },
    glow       = { 0.60, 0.30, 1.00 },
    swirlA     = { 0.75, 0.50, 1.00 },
    swirlB     = { 0.40, 0.30, 1.00 },
    splashFrom = { 0.70, 0.50, 1.00 },
    splashTo   = { 0.35, 0.15, 0.80 },
    physics    = { damping = 2.8, ambient = 1.4 },
    swirl      = { texture = "Tendrils", flow = { -0.6, 0 }, alpha = 1.3 }, -- writhing back against the flow
    bubbles    = { rate = 0, energyRate = 0 },
    -- Instead of throwing motes out, the void pulls them in.
    burst      = { texture = "Mote", mode = "attract", drag = 1.5 },
    ambient    = {
        { area = "above", mode = "attract", rate = 1.5, energyRate = 6, texture = "Glow", size = { 9, 15 },
          life = { 1.5, 2.5 }, vx = { -10, 10 }, vy = { -5, 5 }, drag = 1.2,
          from = { 0.60, 0.30, 1.00 }, to = { 0.20, 0.05, 0.50 } },
        -- Dark vapour rising off the front.
        { area = "vapour", rate = 2, energyRate = 3, texture = "Wisp", blend = "BLEND", size = { 14, 24 },
          life = { 1.8, 2.8 }, vx = { -3, 3 }, vy = { 6, 12 }, buoyancy = 3, drag = 0.6, spin = { -0.4, 0.4 },
          grow = true, alpha = 0.59, from = { 0.45, 0.25, 0.75 }, to = { 0.12, 0.04, 0.25 } },
    },
})

--------------------------------------------------------------------------------
-- Casting: the game's cast bar fills
--------------------------------------------------------------------------------

-- The game's cast bar looks (Blizzard_UIPanels_Game CastingBarFrame.xml on Forever's branch), as themes any bar can
-- take: the cast bar's Game Colour for each cast type (CastBar.lua), asked for. Each matched to the game's fill as
-- /sab capture cast captured it (branding/art/cast-fill*.png), measured with tools/harness/castmatch.py: the game's
-- fills are flat along the bar and shade top to bottom, dark above and bright below, so these are nearly flat along it
-- (fillA close to fillB), shaded by height (shade: a dark top, a bright base), with little of the light band through
-- the middle (core). Spellfire: a cast's saturated gold, its flakes thrown off as sparks. The scores are in
-- docs/findings/cast-bar.md.
Themes.Register("spellfire", {
    name = "Spellfire",
    crackle    = { rate = 0, energyRate = 0 },
    fillA      = { 0.86, 0.72, 0.05 },
    fillB      = { 0.94, 0.80, 0.10 },
    tip        = { 1.00, 1.00, 0.85 },
    glow       = { 1.00, 0.95, 0.45 },
    swirlA     = { 1.00, 0.92, 0.78 },
    swirlB     = { 1.00, 0.78, 0.20 },
    core       = { alpha = 0.2 },
    shade      = { dark = 0.75, color = { 0.45, 0.22, 0.00 }, hot = 0.45, hotColor = { 1.00, 0.93, 0.40 } },
    bubble     = { 1.00, 1.00, 0.80 },
    splashFrom = { 1.00, 1.00, 0.70 },
    splashTo   = { 1.00, 0.75, 0.10 },
    -- The liquid's own water veins at half strength, flowing calmly toward the front: chosen over textures after the
    -- game's strokes, which looked like worms once they moved (docs/findings/cast-bar.md).
    swirl      = { flow = { 1, 0 }, alpha = 0.8 },
    -- Asked for: its sparks and particles shown more. A cast landing throws its sparks wide and high.
    burst      = { texture = "Spark", orient = true, wander = 120, buoyancy = 55, drag = 1.0 },
    ambient    = {
        -- Golden flakes glinting in the liquid, as the game's cast throws off.
        { area = "liquid", rate = 3, energyRate = 10, texture = "Star", size = { 6, 10 }, life = { 0.6, 1.3 },
          vx = { -2, 2 }, vy = { 1, 4 }, buoyancy = 0, drag = 1, twinkle = 3,
          from = { 1.00, 1.00, 0.80 }, to = { 1.00, 0.80, 0.20 } },
        -- Gold sparks spat off its surface, as Fire's are but fewer, cooling from white-gold to amber.
        { area = "surface", rate = 3, energyRate = 20, texture = "Spark", orient = true, wander = 120,
          size = { 6, 10 }, life = { 0.5, 1.0 }, vx = { -12, 12 }, vy = { 25, 55 }, buoyancy = 18, drag = 0.9,
          twinkle = 8, from = { 1.00, 1.00, 0.80 }, to = { 0.95, 0.60, 0.05 } },
    },
})

-- Emerald: a channel's lime green, the game's wisps drifting off it as a gas.
Themes.Register("emerald", {
    name = "Emerald",
    crackle    = { rate = 0, energyRate = 0 },
    fillA      = { 0.30, 0.56, 0.05 },
    fillB      = { 0.34, 0.62, 0.06 },
    tip        = { 0.92, 1.00, 0.70 },
    glow       = { 0.70, 1.00, 0.30 },
    swirlA     = { 0.70, 0.95, 0.30 },
    swirlB     = { 0.50, 0.85, 0.12 },
    core       = { alpha = 0.2 },
    shade      = { dark = 0.7, color = { 0.10, 0.28, 0.02 }, hot = 0.45, hotColor = { 0.70, 0.95, 0.35 } },
    bubble     = { 0.90, 1.00, 0.70 },
    splashFrom = { 0.85, 1.00, 0.55 },
    splashTo   = { 0.45, 0.80, 0.10 },
    -- Water veins at half strength as Spellfire's, flowing back along it as a channel runs out.
    swirl      = { flow = { -1, 0 }, alpha = 0.8 },
    burst      = { texture = "Glow", buoyancy = 25, drag = 1.6 },
    ambient    = {
        -- Wisps lifting off the surface, as the game's channel does: a gas asked to show a little more, so more of
        -- them, a little bigger, longer-lived and less faint.
        { area = "vapour", rate = 3.5, energyRate = 5, texture = "Wisp", blend = "BLEND", size = { 14, 23 },
          life = { 1.4, 2.4 }, vx = { -8, -2 }, vy = { 2, 6 }, buoyancy = 1, drag = 0.8, grow = true, alpha = 0.65,
          from = { 0.75, 1.00, 0.40 }, to = { 0.20, 0.50, 0.05 } },
    },
})

-- Crimson: an interrupted cast's red, dark above and rosy below, cracked as the game's art is, crackling as the game's
-- bar shakes.
Themes.Register("crimson", {
    name = "Crimson",
    crackle    = { rate = 0.05, energyRate = 3, glow = 0.5, color = { 1.00, 0.55, 0.52 } },
    fillA      = { 0.70, 0.10, 0.11 },
    fillB      = { 0.76, 0.12, 0.13 },
    tip        = { 1.00, 0.85, 0.85 },
    glow       = { 1.00, 0.40, 0.38 },
    swirlA     = { 1.00, 0.55, 0.55 },
    swirlB     = { 0.95, 0.35, 0.34 },
    core       = { alpha = 0.2 },
    deepColor  = { 0.55, 0.00, 0.03 },
    shade      = { dark = 0.85, color = { 0.25, 0.00, 0.01 }, hot = 0.85, hotColor = { 1.00, 0.50, 0.40 } },
    bubble     = { 1.00, 0.82, 0.80 },
    splashFrom = { 1.00, 0.70, 0.68 },
    splashTo   = { 0.85, 0.10, 0.12 },
    -- Dark cracks across it after the game's (make_media.py, Shards), fitted to the bar's height and held still. The
    -- light cloud layer draws the same cracks lit and closer together, as the game's are lit along their edges, and
    -- glowing cracks drift faint between them. All toned down with the other two's veins (asked for), its crackle too.
    swirl      = { texture = "Cracks", flow = { 0.3, 0 }, alpha = 0.5 },
    clouds     = { texture = "Shards", fit = true, still = true, scale = 1, dark = 0.5, light = 0.15 },
    burst      = { texture = "Spark", orient = true, wander = 120, buoyancy = 10, drag = 1.4 },
})

-- Artisan: crafting's look, asked for, after the game's ApplyingCrafting fill as a screenshot of it shows (a Runecloth
-- Bandage, 2026-12-11): a blue, dark navy at the top (about 14, 33, 65) to sky blue near the bottom (90, 191, 240), a
-- pale line along its base. Calm as the other three (water veins at half strength, a dark top and a bright base), with
-- small glints in it as a craft takes shape, and a shine thrown off when it completes.
Themes.Register("artisan", {
    name = "Artisan",
    crackle    = { rate = 0, energyRate = 0 },
    fillA      = { 0.17, 0.43, 0.73 },
    fillB      = { 0.20, 0.49, 0.79 },
    tip        = { 0.88, 0.97, 1.00 },
    glow       = { 0.55, 0.85, 1.00 },
    swirlA     = { 0.78, 0.93, 1.00 },
    swirlB     = { 0.36, 0.70, 1.00 },
    core       = { alpha = 0.2 },
    shade      = { dark = 0.75, color = { 0.02, 0.08, 0.22 }, hot = 0.4, hotColor = { 0.62, 0.88, 1.00 } },
    bubble     = { 0.85, 0.96, 1.00 },
    splashFrom = { 0.90, 0.98, 1.00 },
    splashTo   = { 0.25, 0.60, 0.95 },
    swirl      = { flow = { 1, 0 }, alpha = 0.8 },
    burst      = { texture = "Star", buoyancy = 30, drag = 1.4 },
    ambient    = {
        -- Glints catching the light in the liquid, building up as the craft nears its end (CastBar.Update).
        { area = "liquid", rate = 2.5, energyRate = 6, texture = "Star", size = { 5, 9 }, life = { 0.5, 1.1 },
          vx = { -2, 2 }, vy = { 0, 3 }, buoyancy = 0, drag = 1, twinkle = 4,
          from = { 0.92, 0.98, 1.00 }, to = { 0.40, 0.75, 1.00 } },
    },
})

--------------------------------------------------------------------------------
-- Shadow: darker and heavier than Void, the liquid for Shadow DoTs too (Marker.lua)
--------------------------------------------------------------------------------

-- Ink: nearly black and thick as tar. Smoke trails low off its surface, tar bubbles rise through it and burst, and
-- a violet light far down in it waxes and wanes.
--
-- The smoke is kept low: motes fly free of the bar's mask only as far as the clip frame (Bars.lua SPILL, 16 px
-- above the bar), which would cut a tall plume off flat. So it drifts back over the liquid rather than rising, and
-- fades out before it gets there. The bubbles are inside the mask, so they stay in the bar.
Themes.Register("shadow", {
    name = "Shadow",
    crackle    = { rate = 0.06, energyRate = 4, glow = 0.9, sheet = 0.6, color = { 0.70, 0.30, 1.00 } },
    fillA      = { 0.01, 0.00, 0.03 },
    fillB      = { 0.15, 0.04, 0.30 },
    tip        = { 0.80, 0.45, 1.00 },
    glow       = { 0.50, 0.15, 0.90 },
    swirlA     = { 0.55, 0.25, 0.95 },
    swirlB     = { 0.30, 0.10, 0.70 },
    bubble     = { 0.40, 0.12, 0.75 },
    splashFrom = { 0.22, 0.08, 0.38 },
    splashTo   = { 0.01, 0.00, 0.03 },
    physics    = { amplitude = 12, stiffness = 45, damping = 4.5, coupling = 400, slosh = 0.3, ambient = 0.8 },
    swirl      = { texture = "Tendrils", flow = { -0.3, 0.4 }, alpha = 1.6 },
    clouds     = { dark = 1.0, light = 0.15, scale = 0.4 },
    -- Darkness pressing down from the top, a violet light far down in it...
    shade      = { dark = 0.85, color = { 0.00, 0.00, 0.02 }, hot = 0.32, hotColor = { 0.45, 0.12, 0.80 } },
    -- ...that waxes and wanes slowly and unevenly, like something breathing down there.
    flicker    = { amount = 0.35, rate = 0.6 },
    -- Tar bubbles: few, slow and heavy, a faint violet rim, bursting at the surface.
    bubbles    = { texture = "Bubble", blend = "ADD", rate = 0.5, energyRate = 4, rise = { 4, 8 }, size = { 5, 9 },
                   alpha = 0.55, drift = 0.6 },
    -- A hit throws up a puff of black smoke that spreads out and settles rather than shooting up.
    burst      = { texture = "Smoke", blend = "BLEND", buoyancy = -12, drag = 6, spin = { -0.3, 0.3 }, alpha = 0.6 },
    ambient    = {
        -- Smoke trailing low off the whole surface and drifting back over the liquid, lit violet from below as it
        -- leaves and going black as it drifts off (the frame behind is nearly black, so only lit smoke reads
        -- there). Kept even: puffs much alike, long-lived so they fade softly, and hardly more of them after a hit,
        -- so the smoke is a steady haze rather than puffs popping up...
        { area = "surface", rate = 4, energyRate = 1, texture = "Smoke", blend = "BLEND", size = { 14, 18 },
          life = { 2.2, 3.2 }, vx = { -8, -3 }, vy = { 1.5, 4 }, buoyancy = 0.8, drag = 0.8, spin = { -0.15, 0.15 },
          grow = true, alpha = 0.55, from = { 0.30, 0.12, 0.52 }, to = { 0.04, 0.01, 0.08 } },
        -- ...a little thicker at the front, where it boils off.
        { area = "vapour", rate = 2, energyRate = 1.5, texture = "Smoke", blend = "BLEND", size = { 14, 20 },
          life = { 1.8, 2.6 }, vx = { -10, -4 }, vy = { 2, 5 }, buoyancy = 0.8, drag = 0.9, spin = { -0.2, 0.2 },
          grow = true, alpha = 0.6, from = { 0.40, 0.17, 0.68 }, to = { 0.05, 0.01, 0.10 } },
        -- Violet sparks sinking a little way into it and going out.
        { area = "liquid", rate = 2, energyRate = 6, texture = "Mote", size = { 4, 7 }, life = { 0.8, 1.4 },
          vx = { -2, 2 }, vy = { -5, -2 }, buoyancy = -2, drag = 0.8, twinkle = 2,
          from = { 0.90, 0.55, 1.00 }, to = { 0.30, 0.05, 0.60 } },
    },
    -- Now and then, never on a beat, a slow heavy swell rolls through the tar.
    Animate = function(self, liquid, t)
        if not liquid.nextSwell then liquid.nextSwell = t + 1 end
        if t >= liquid.nextSwell then
            liquid.nextSwell = t + 1.8 + 2.4 * math.random()
            liquid:Ripple(0.8)
        end
    end,
})
