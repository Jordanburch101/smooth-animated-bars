-- The editor: every setting beside live examples of every frame, in a window of our own. /sab opens it, as do the
-- settings page's Open Editor and the unit frames' menus (at that frame).
--
--   * Tabs along the top: Frames, Effects, Combat, Other Addons and Profiles (per character or account-wide settings,
--     and copying another character's), with Run Setup and What's New beside them.
--   * On the left a screen of examples where the game puts them (Preview.lua): the player and target frames, the party
--     stacked, nameplates, the Personal Resource Display, raid frames, and the focus, pet and target of target. Clicking
--     one edits it: a gold outline round it, and frames whose liquid is off are dimmed. Scenes (fight, damage, healing,
--     power) play on every
--     example at once; only the one being edited plays at full speed (Preview.SetActive).
--   * On the right the inspector: for a frame, a card per bar (on/off, what it shows, its colour) that opens a drawer
--     with two tabs. Colour: follow another frame's colour, or pick a theme from its tiles; hovering a tile tries it on
--     every bar it would reach (Core.Try) until the mouse leaves. Effects: the global effects, or the bar's own
--     (Core.SetEffect), each bar apart. For the other tabs, their settings.
-- Every change goes through the settings (Core.SetSetting, so the game's registered settings follow) and shows at once
-- on the examples and the real frames.
--
-- Built from the game's window, button and check button templates and plain frames; colours are SetColorTexture and
-- never game files by path (see the project rules about Forever). Pages are built the first time they show.

local _, ns = ...

local Editor = {}
ns.Editor = Editor

local W, H = 1180, 630
local INSPECT_W = 330
local STAGE_W = W - INSPECT_W - 12 - 12 - 8  -- 818
local LIST_W = INSPECT_W - 20 - 18           -- the inspector's scrolled list, beside its scroll bar
local GOLD = { 1, 0.82, 0 }
local EDGE = { 0.32, 0.30, 0.36 }
local MUTED = { 0.66, 0.64, 0.60 }

local function Get(key) return ns.Core.Get(key) end
-- Whether either threat colour setting is on (the Combat tab's role and colours show only then).
local function ThreatOn() return Get("plateThreat") or Get("targetThreat") end

--------------------------------------------------------------------------------
-- What there is to edit
--------------------------------------------------------------------------------

-- A frame's two bars: on/off setting, colour setting, whose colour ("frame", Core.ColorChoice's).
local function TwoBars(frame, prefix, healthColor, powerColor)
    return {
        { on = prefix .. "Health", color = healthColor, frame = frame, kind = "health", label = "Health" },
        { on = prefix .. "Power", color = powerColor, frame = frame, kind = "power", label = "Power" },
    }
end

-- A frame's bar heights, as sliders: taller than the game's, the frame is drawn by the addon (TallFrames.lua).
-- base: the game's heights (20 and 10 on the player, target and focus frames, 11 and 7 on the pet and targets of
-- target); each can be room taller (20 for health and 10 for power unless it says).
local function HeightSliders(prefix, base, room)
    base, room = base or { 20, 10 }, room or { 20, 10 }
    local grows = "Taller, the frame grows, drawn from the game's own art."
    return {
        { key = prefix .. "HealthHeight", label = "Health Bar Height", min = base[1], max = base[1] + room[1],
          desc = "The game's is " .. base[1] .. ". " .. grows, base = base[1] },
        { key = prefix .. "PowerHeight", label = "Power Bar Height", min = base[2], max = base[2] + room[2],
          desc = "The game's is " .. base[2] .. ". " .. grows, base = base[2] },
    }
end

-- same: what following is called on the frame's bars ("same" in its colour setting), and whose it follows; mobs: the
-- Core function saying when Class Color on Mobs matters there; rows: on/off settings with what they do; sliders: number
-- settings, { key, label, desc, min, max }.
-- The cast bars' on/off settings (FRAMES.cast).
local CAST_KEYS = { "castBar", "targetCastBar", "focusCastBar" }
local FRAMES = {
    player = { label = "Player", desc = "Your own health and power bars.",
               bars = TwoBars("player", "player", "healthColor", "powerColor"), sliders = HeightSliders("player") },
    target = { label = "Target", desc = "Your target's bars. Class Color shows a targeted player's class.",
               same = "Same as Yours", whose = "your", mobs = "TargetUsesClass",
               bars = TwoBars("target", "target", "targetHealthColor", "targetPowerColor"),
               rows = {
                   { key = "targetTapped", label = "Grey When Tagged by Others",
                     desc = "Your target's health turns grey once another player tags the mob, whatever colour you "
                         .. "pick. Your focus and targets of target too.",
                     shown = function() return Get("targetHealth") end },
               },
               sliders = HeightSliders("target") },
    focus = { label = "Focus", desc = "Your focus's bars.", same = "Same as Target", whose = "your target's",
              mobs = "TargetUsesClass", bars = TwoBars("focus", "focus", "focusHealthColor", "focusPowerColor"),
              sliders = HeightSliders("focus") },
    pet = { label = "Pet", desc = "Your pet's bars. With Class Color your pet takes your class.",
            same = "Same as Yours", whose = "your", bars = TwoBars("pet", "pet", "petHealthColor", "petPowerColor"),
            sliders = HeightSliders("pet", { 11, 7 }) },
    tot = { label = "Target of Target", desc = "Your target's target's and your focus's target's bars.",
            same = "Same as Target", whose = "your target's", mobs = "TargetUsesClass",
            bars = TwoBars("tot", "tot", "totHealthColor", "totPowerColor"), sliders = HeightSliders("tot", { 11, 7 }) },
    party = { label = "Party", desc = "Your party members' bars. While a member is offline the game's grey "
                  .. "bar comes back. Class Color shows each member's class.",
              same = "Same as Yours", whose = "your",
              bars = TwoBars("party", "party", "partyHealthColor", "partyPowerColor"),
              -- The game stacks the members 10 apart and each frame has 2 under its art: 12 of room, so 8 and 4.
              sliders = HeightSliders("party", { 10, 7 }, { 8, 4 }) },
    raid = { label = "Raid", desc = "The raid frames, and the party's in raid style. The game's names, icons, "
                 .. "heal prediction and shields stay on top. Game Colour takes the raid frames' own colours.",
             same = "Same as Party", whose = "your party's",
             bars = TwoBars("raid", "raid", "raidHealthColor", "raidPowerColor"),
             -- short: the value in the Edit Mode dialog's narrower row (EditModePanel.lua).
             sliders = { { key = "raidMaxSize", label = "Largest Group", min = 5, max = ns.Bars.raid.ANY_SIZE,
                           desc = "In a group with more players than this, the raid frames go back to the game's bars.",
                           text = function(v) return v >= ns.Bars.raid.ANY_SIZE and "Any size" or (v .. " players") end,
                           short = function(v) return v >= ns.Bars.raid.ANY_SIZE and "Any" or tostring(v) end } } },
    prd = { label = "Personal Resource", desc = "The extra bars the game shows with its Personal Resource Display "
                .. "option on, placed with Edit Mode, with a druid's mana under them in a form.",
            same = "Same as Yours", whose = "your", bars = TwoBars("prd", "prd", "prdHealthColor", "prdPowerColor") },
    -- The cast bars (CastBar.lua): yours, your target's and your focus's, each on or off (rows, first: rowsFirst), all
    -- three in a colour for each cast type (cards with no check of their own: noCheck; on while any cast bar is, anyOf).
    -- The Casts card carries every cast bar's effects; the others (shared) only their colour.
    cast = { label = "Cast Bar", desc = "Your cast bar and your target's and focus's, with a colour for each "
                 .. "kind of cast. Game Colour is the game's own: gold, green for a channel, red once interrupted, and "
                 .. "Artisan for your crafting.",
             rowsFirst = true,
             rows = {
                 { key = "castBar", label = "Your Cast Bar", desc = "The bar for your own casts." },
                 { key = "targetCastBar", label = "Your Target's Cast Bar", desc = "Under your target's frame." },
                 { key = "focusCastBar", label = "Your Focus's Cast Bar", desc = "Under your focus's frame." },
             },
             -- Your cast bar's height (CastBar.Tall), as the frames' Bar Height.
             sliders = { { key = "castBarHeight", label = "Your Cast Bar's Height", min = 11, max = 30, base = 11,
                           desc = "The game's is 11. Taller, your cast bar grows upward, drawn from the game's own "
                               .. "art. Left as the game's while it is locked under your frame." } },
             bars = {
                 -- colourLabel, colourTitle: as the Edit Mode dialog names them (EditModePanel.lua).
                 { on = "castBar", color = "castColor", frame = "cast", kind = "cast", label = "Casts", noCheck = true,
                   anyOf = CAST_KEYS, colourLabel = "Casts", colourTitle = "Cast Colour" },
                 { on = "castBar", color = "castChannelColor", frame = "cast", kind = "channel", label = "Channels",
                   noCheck = true, shared = true, anyOf = CAST_KEYS, colourLabel = "Channels",
                   colourTitle = "Channel Colour" },
                 -- Only your own bar shows crafting: the game's target and focus bars leave it out.
                 { on = "castBar", color = "castCraftColor", frame = "cast", kind = "craft", label = "Crafting",
                   noCheck = true, shared = true, anyOf = CAST_KEYS, colourLabel = "Crafting",
                   colourTitle = "Crafting Colour" },
                 { on = "castBar", color = "castInterruptedColor", frame = "cast", kind = "interrupted",
                   label = "Interrupted", noCheck = true, shared = true, anyOf = CAST_KEYS,
                   colourLabel = "Interrupted", colourTitle = "Interrupted Colour" },
             } },
    plates = { label = "Nameplates", desc = "Nameplates' health bars: up to 15 enemies and 10 friends in a "
                   .. "crowd, your target always among them. Friendly nameplates in dungeons are locked to addons.",
               mobs = "PlatesUseClass",
               bars = {
                   { on = "plateHealth", color = "plateHealthColor", frame = "plate", kind = "health",
                     label = "Enemy Nameplates", same = "Same as Target", whose = "your target's" },
                   { on = "plateFriendly", color = "plateFriendlyColor", frame = "friend", kind = "health",
                     label = "Friendly Nameplates", same = "Same as Enemy Nameplates", whose = "the enemy nameplates'" },
               },
               rows = {
                   { key = "plateTapped", label = "Grey When Tagged by Others",
                     desc = "An enemy nameplate turns the game's grey once another player tags its mob, whatever "
                         .. "colour you pick.",
                     shown = function() return Get("plateHealth") end },
                   { key = "plateDots", label = "Your DoTs on Nameplates",
                     desc = "The DoT marker on every mob carrying your damage over time.",
                     shown = function() return Get("plateHealth") end },
                   { key = "plateKillIcon", label = "Kill Icon on Nameplates",
                     desc = "The game's skull beside a nameplate when your DoTs will finish that mob off.",
                     shown = function() return Get("plateHealth") and Get("plateDots") end,
                     -- Placed under this row while it is on (row.place, set below), and on Combat's DoT Marker card;
                     -- put back with it here (Defaults).
                     also = { "plateKillIconAnchor", "plateKillIconX", "plateKillIconY" } },
               },
               sliders = { { key = "plateMaxCount", label = "Most on Screen", min = 5, max = ns.Bars.crowd.ANY,
                             desc = "With more nameplates than this on screen, friends' and enemies', all but your "
                                 .. "target's go back to the game's bars.",
                             text = function(v)
                                 return v >= ns.Bars.crowd.ANY and "Any number" or (v .. " nameplates")
                             end } } },
}

-- The effects that are amounts (Core.EFFECT_LEVELS), as sliders in steps of 5%: on the Effects tab, and in a bar's
-- own effects.
local EFFECT_SLIDER_TEXT = {
    animationSpeed = { label = "Animation Speed",
                       desc = "How fast the waves, swirl, bubbles and sparks move. The bar still follows your health "
                           .. "at the game's pace." },
    waveIntensity = { label = "Wave Intensity",
                      desc = "How far the liquid's front bulges and ripples. 0% is a flat front." },
}
local function EffectSliders(get, set)
    local out = {}
    for _, level in ipairs(ns.Core.EFFECT_LEVELS) do
        local text = EFFECT_SLIDER_TEXT[level.key]
        out[#out + 1] = { key = level.key, label = text.label, desc = text.desc, min = level.min, max = level.max,
                          step = 5, suffix = "%",
                          get = get and function() return get(level.key) end,
                          set = set and function(v) set(level.key, v) end }
    end
    return out
end

-- The markers' liquids' colours (asked for): each a slot in its marker's card, its own look ("default") or a theme,
-- the player's own too. own: the look's own theme, for its tile and swatch; name: in the card's list; label: over the
-- tiles.
local function Slot(color, name, label, own)
    return { color = color, name = name, label = label, effect = { own = own } }
end
local function HealLook(look) return function() return ns.HealMarker.DefaultTheme(look) end end
local function DotLook(key) return function() return ns.Marker.DefaultTheme(key) end end
-- The nameplate kill icon's anchors: the side of the plate's bar it sits beside.
local PLATE_ANCHOR_NAMES = { TOPLEFT = "Above, Left", TOP = "Above", TOPRIGHT = "Above, Right", LEFT = "Left of the Bar",
                             CENTER = "Over the Bar", RIGHT = "Right of the Bar", BOTTOMLEFT = "Below, Left",
                             BOTTOM = "Below", BOTTOMRIGHT = "Below, Right" }
-- Where the nameplates' kill icon sits: on the DoT Marker card, and under Kill Icon on Nameplates on the Nameplates page.
local PLATE_PLACE = { label = "Nameplate Icon Position", anchor = "plateKillIconAnchor", x = "plateKillIconX",
                      y = "plateKillIconY", names = PLATE_ANCHOR_NAMES,
                      on = function() return Get("plateHealth") and Get("plateDots") and Get("plateKillIcon") end }
for _, row in ipairs(FRAMES.plates.rows) do
    if row.key == "plateKillIcon" then row.place = PLATE_PLACE end
end
local DOT_SLOTS = {
    Slot("dotPhysicalColor", "Bleeds", "Bleeds", DotLook("blood")),
    Slot("dotNatureColor", "Poisons", "Poisons and Nature DoTs", DotLook("plague")),
    Slot("dotShadowColor", "Shadow", "Shadow DoTs", DotLook("shadow")),
    Slot("dotFireColor", "Fire", "Fire DoTs", DotLook("fire")),
    Slot("dotFrostColor", "Frost", "Frost DoTs", DotLook("frost")),
    Slot("dotArcaneColor", "Arcane", "Arcane DoTs", DotLook("arcane")),
    Slot("dotHolyColor", "Holy", "Holy DoTs", DotLook("holy")),
}
local HEAL_SLOTS = {
    Slot("healHolyColor", "Holy", "Holy Heals", HealLook("holy")),
    Slot("healNatureColor", "Nature", "Nature Heals", HealLook("nature")),
    Slot("healBandageColor", "Bandages", "Bandages", HealLook("bandage")),
    Slot("healFoodColor", "Food", "Food", HealLook("honey")),
    Slot("healDrinkColor", "Drink", "Drink", HealLook("nagrand")),
    Slot("healOthersColor", "Others' Heals", "Other Players' Heals", HealLook("others")),
}

-- The other tabs: their settings.
local TABS = {
    { id = "frames", label = "Frames" },
    { id = "effects", label = "Effects",
      desc = "What moves inside every liquid. A bar can have its own: open its card under Frames.",
      rows = {
          { key = "waves", label = "Liquid Waves", desc = "A wobbling front that ripples when the bar changes." },
          { key = "swirl", label = "Magic Swirl", desc = "Glowing veins, clouds and light drifting inside the liquid." },
          { key = "bubbles", label = "Bubbles", desc = "Bubbles rising through the liquid." },
          { key = "sparkles", label = "Sparkles", desc = "Motes thrown off the front when the bar changes." },
          { key = "ambient", label = "Theme Particles",
            desc = "Embers, snow, spores, stars and the like from themes that have them." },
          { key = "lightning", label = "Lightning",
            desc = "Faint flashes that build into a storm when the bar changes a lot." },
      },
      sliders = (function()
          local sliders = EffectSliders()
          local top = ns.Liquid.UNLIMITED_FPS
          sliders[#sliders + 1] = {
              key = "animationFps", label = "Animation Frame Rate", min = 30, max = top, step = 10,
              desc = "How many times a second a moving liquid redraws its waves, swirl and sparks. Lower costs less "
                  .. "CPU at high frame rates; the bar still follows your health every frame.",
              text = function(v) return v >= top and "Unlimited" or (v .. " fps") end }
          return sliders
      end)() },
    { id = "themes", label = "Themes", themes = true,
      desc = "Make liquids of your own: four colours on the look of any theme. Every character can use them, on any "
          .. "bar: pick one under Yours in a bar's colours." },
    -- Three sub-tabs (subs): each item names the one it is on (sub). The markers are cards like the bars': on/off, what
    -- they show, a strip of their colours, and a drawer with their options (opts), their colours (slots, each opening
    -- the tiles under the list) or the shield's one colour (color).
    { id = "combat", label = "Combat",
      desc = "Markers on your bars for what is still to come, threat, and how your mana and rage behave.",
      subs = { { "markers", "Markers" }, { "threat", "Threat" }, { "mana", "Mana & Rage" } },
      markers = {
          { key = "dots", label = "DoT Marker", sub = "markers",
            desc = "The health your damage over time will still burn away, as a liquid of its own on your target.",
            -- Open while either DoT marker is on: the nameplates' takes its colours and its kill icon from here too, with the
            -- target's off (a review found them out of reach then).
            active = function() return Get("dots") or (Get("plateHealth") and Get("plateDots")) end,
            opts = { { key = "dotKillIcon", label = "Kill Icon on your target", shown = function() return Get("dots") end },
                     { key = "plateKillIcon", label = "Kill Icon on nameplates",
                       shown = function() return Get("plateHealth") and Get("plateDots") end } },
            places = {
                { label = "Target Icon Position", anchor = "dotKillIconAnchor", x = "dotKillIconX", y = "dotKillIconY",
                  portrait = true, on = function() return Get("dots") and Get("dotKillIcon") end },
                PLATE_PLACE,
            },
            slots = DOT_SLOTS },
          { key = "heals", label = "Heal Marker", sub = "markers",
            desc = "Your heals over time, bandages, food and drink, ahead of your health and mana, and your heals on "
                .. "your party and raid ahead of theirs, and other players' heals after yours. Play Healing to see "
                .. "yours.",
            slots = HEAL_SLOTS },
          { key = "shield", label = "Shield", sub = "markers",
            desc = "Golden glass over the end of your health bar while a shield is on you, Power Word: Shield or any "
                .. "other. It flares as it soaks a hit and shatters when it ends.",
            color = { key = "shieldColor", label = "Colour", desc = "Its glow, rim and sparks." } },
          { key = "manaCost", label = "Mana Cost While Casting", sub = "mana",
            desc = "The mana your spell will cost charges up while you cast it. Only spells with a cast time have it. "
                .. "Play Power to see it on a mana bar.",
            opts = { { key = "manaCostBurst", label = "Burst into sparks as the spell lands" } },
            slots = { Slot("manaCostColor", "Colour", "Colour", function() return ns.ManaCost.DefaultTheme() end) } },
      },
      rows = {
          { key = "weakenedSoul", label = "Weakened Soul", sub = "markers",
            desc = "After a Power Word: Shield, your health's front turns to ash and warms back to gold as Weakened "
                .. "Soul wears off, then flashes when you can be shielded again." },
          { key = "plateThreat", label = "Threat Colours on Nameplates", sub = "threat",
            desc = "An enemy nameplate's health takes the colour below for how its threat stands with you, whatever "
                .. "colour you pick. In a group, or with a pet out." },
          { key = "targetThreat", label = "Threat Colours on Your Target", sub = "threat",
            desc = "The same on your target's, focus's and targets of target's health." },
          { key = "manaBuild", label = "Mana Regen Build-Up", sub = "mana",
            desc = "Your mana bar builds up through the five seconds after a spell, and lets go in stars." },
          { key = "rageFury", label = "Rage Fury", sub = "mana",
            desc = "Your rage bar grows more furious as it fills, and bursts in sparks when you spend it." },
      },
      -- Shown while either threat setting is on.
      choices = {
          { key = "threatRole", label = "Threat Colours For", sub = "threat", shown = function() return ThreatOn() end,
            desc = "Auto takes a tank's view while you are in a tank's stance, form or group role.",
            options = { { "auto", "Auto" }, { "tank", "Tank" }, { "dps", "DPS & Healer" } } },
      },
      colors = {
          { key = "threatSafeColor", label = "Safe", sub = "threat", shown = function() return ThreatOn() end,
            desc = "Tank: you hold the mob. Others: it is not on you." },
          { key = "threatWarnColor", label = "Warning", sub = "threat", shown = function() return ThreatOn() end,
            desc = "Tank: someone is about to pull it off you. Others: you are about to pull it." },
          { key = "threatDangerColor", label = "Danger", sub = "threat", shown = function() return ThreatOn() end,
            desc = "Tank: it is on someone else. Others: it is on you." },
      } },
    { id = "addons", label = "Other Addons",
      desc = "Unit frame addons can hand their health and power bars to Smooth Animated Bars.",
      rows = {
          { key = "externalBars", label = "Other Addons' Bars",
            desc = "Their bars too. They keep the colours you set in that addon, unless it offers a theme from here." },
          { key = "externalColors", label = "Your Colours on Their Bars",
            desc = "Their bars take the colour you pick here for the frame each one stands for, Game Colour too: green "
                .. "health, and power in its own colour.",
            shown = function() return Get("externalBars") end },
      } },
    { id = "profiles", label = "Profiles", profiles = true,
      desc = "Share one set of settings across your characters, or give a character its own." },
}
local TAB_BY_ID = {}
for _, t in ipairs(TABS) do TAB_BY_ID[t.id] = t end
-- Sections the editor opened at before it had tabs (and the unit menus' older names), and where they are now.
local ALIASES = { dots = "combat", heals = "combat", mana = "combat", fury = "combat", threat = "combat" }
-- And the Combat sub-tab each opens at.
local ALIAS_SUB = { dots = "markers", heals = "markers", mana = "mana", fury = "mana", threat = "threat" }

-- The colour choices in groups, as Themes.lua lays them out; a theme not named here goes in Elements.
local THEME_GROUPS = {
    { "Basics", { "game", "class", "faction", "luxthos", "prismatic" } },
    { "Colours", { "arcane", "fel", "holy", "blood", "ember", "tidal", "plague", "midnight", "sunset" } },
    { "Outland", { "zangarmarsh", "netherstorm", "hellfire", "nagrand" } },
    { "Elements", { "fire", "frost", "honey", "lava", "cosmic", "nature", "void", "shadow" } },
    -- The game's cast bar looks (the cast bar's Game Colour, CastBar.THEMES), for any bar.
    { "Casting", { "spellfire", "emerald", "crimson", "artisan" } },
}
local MOBS = { { "reaction", "Reaction" }, { "game", "Game Colour" }, { "class", "Mob's Class" }, { "own", "Your Class" } }
local SCENE_LABELS = { fight = "Fight", damage = "Damage", heal = "Healing", power = "Power" }
local EFFECT_LABELS = { waves = "Waves", swirl = "Magic Swirl", bubbles = "Bubbles", sparkles = "Sparkles",
                        ambient = "Theme Particles", lightning = "Lightning" }

-- Every setting a frame or tab has a control for; with sub, only those on that sub-tab (and any on none).
local function Keys(f, sub)
    local keys = {}
    for _, bar in ipairs(f.bars or {}) do
        keys[#keys + 1] = bar.on
        keys[#keys + 1] = bar.color
    end
    if f.mobs then keys[#keys + 1] = "mobClassColor" end
    local function On(item) return not sub or not item.sub or item.sub == sub end
    for _, marker in ipairs(f.markers or {}) do
        if On(marker) then
            keys[#keys + 1] = marker.key
            for _, opt in ipairs(marker.opts or {}) do keys[#keys + 1] = opt.key end
            for _, place in ipairs(marker.places or {}) do
                for _, k in ipairs({ "anchor", "x", "y" }) do keys[#keys + 1] = place[k] end
            end
            for _, slot in ipairs(marker.slots or {}) do keys[#keys + 1] = slot.color end
            if marker.color then keys[#keys + 1] = marker.color.key end
        end
    end
    for _, list in ipairs({ f.rows or {}, f.choices or {}, f.colors or {} }) do
        for _, row in ipairs(list) do
            if On(row) then
                keys[#keys + 1] = row.key
                for _, key in ipairs(row.also or {}) do keys[#keys + 1] = key end
            end
        end
    end
    for _, slider in ipairs(f.sliders or {}) do keys[#keys + 1] = slider.key end
    return keys
end

local function FrameOn(f)
    for _, bar in ipairs(f.bars) do
        if Get(bar.on) then return true end
        for _, key in ipairs(bar.anyOf or {}) do -- the cast bars': any of them on
            if Get(key) then return true end
        end
    end
    return false
end

--------------------------------------------------------------------------------
-- Colours of the choices, for swatches and tiles
--------------------------------------------------------------------------------

local function PowerColor()
    local _, token = UnitPowerType("player")
    if (issecretvalue and issecretvalue(token)) or not token then token = "MANA" end
    local c = PowerBarColor and PowerBarColor[token]
    return c and { c.r, c.g, c.b } or { 0, 0, 1 }
end

-- The two ends of a choice's fill: the game's own colour for the bar, or the theme's fill as it shows on your frame.
-- bar: what is painted for; a marker's colour (bar.effect) has "default", its own look (bar.effect.own()).
local function Ends(choice, frame, kind, bar)
    -- The cast bar's Game Colour is the game's for that cast type (CastBar.THEMES).
    if choice == "game" and frame == "cast" then choice = ns.CastBar.THEMES[kind] or ns.CastBar.THEMES.cast end
    if choice == "default" and bar and bar.effect then
        local own = bar.effect.own()
        return own.fillA, own.fillB
    end
    if choice == "game" and frame == "raid" and kind == "health" then
        -- The raid frames' own colour: class colours with the game's setting for them, else the colour it sets.
        local getCVar = (C_CVar and C_CVar.GetCVar) or rawget(_G, "GetCVar")
        local ok, byClass = pcall(getCVar, "raidFramesDisplayClassColor")
        if ok and byClass == "1" then return Ends("class", frame, kind) end
        local okHex, hex = pcall(getCVar, "raidFramesHealthBarColor")
        local c = okHex and ns.Bars.raid.Hex(hex)
        if c then return { c[1] * 0.45, c[2] * 0.45, c[3] * 0.45 }, c end
    end
    if choice == "game" then
        local c
        if frame == "plate" then c = { 1, 0, 0 }
        elseif frame == "friend" then c = { 0, 1, 0 }
        elseif kind == "health" then c = { 0, 0.8, 0 }
        elseif frame == "player" or frame == "pet" or frame == "prd" then c = PowerColor()
        else c = { 0, 0, 1 } end
        return { c[1] * 0.45, c[2] * 0.45, c[3] * 0.45 }, c
    end
    local theme = ns.Themes.Get(choice)
    if theme.Colors then
        local a, b = theme:Colors(0, 1)
        return a, b
    end
    if theme.Resolve then theme = theme:Resolve("player", true) or theme end
    return theme.fillA, theme.fillB
end

local function Paint(tex, choice, frame, kind, bar)
    local a, b = Ends(choice, frame, kind, bar)
    tex:SetColorTexture(1, 1, 1, 1)
    if CreateColor and tex.SetGradient then
        tex:SetGradient("HORIZONTAL", CreateColor(a[1], a[2], a[3], 1), CreateColor(b[1], b[2], b[3], 1))
    else
        tex:SetColorTexture(b[1], b[2], b[3], 1)
    end
end

-- A colour tile: a still of the theme's liquid, built from the layers Liquid.lua draws it with: its fill, its clouds
-- and veins (the theme's own textures, in its colours), the glow and bright line of its front on the right, and the
-- particles it throws (snow for Frost, sparks for Fire, leaves for Nature...), a couple of them over the top. Still, so
-- a drawer of tiles costs nothing while it is open.
local TILE_W, TILE_H, TILE_GAP, TILES_PER_ROW = 40, 20, 4, 6
local MEDIA = "Interface\\AddOns\\SmoothAnimatedBars\\Media\\"
-- Particles too small or too soft to read at a tile's size, where a theme has nothing better.
local FAINT = { Mote = true, Glow = true, Wisp = true }

local function TileTheme(choice, frame, kind, bar)
    if choice == "game" and frame == "cast" then choice = ns.CastBar.THEMES[kind] or ns.CastBar.THEMES.cast end
    local a, b = Ends(choice, frame, kind, bar)
    local theme
    if choice == "default" and bar and bar.effect then
        theme = bar.effect.own()
    elseif choice == "game" then
        theme = ns.Themes.FromColor(b, ns.Themes.Get(ns.Themes.default))
    else
        theme = ns.Themes.Get(choice)
        if theme.Resolve then theme = theme:Resolve("player", true) or theme end
    end
    return theme, a, b
end

-- The particle a theme shows best at a tile's size: its own ambient particles, else what it throws, else none.
local function TileParticle(theme)
    local ambient = type(theme.ambient) == "table" and theme.ambient or {}
    for _, em in ipairs(ambient) do
        if em.texture and not FAINT[em.texture] then return em.texture, em.blend end
    end
    local burst = type(theme.burst) == "table" and theme.burst
    if burst and burst.texture and not FAINT[burst.texture] then return burst.texture, burst.blend end
end

local function Layer(tile, sub)
    local t = tile:CreateTexture(nil, "ARTWORK", nil, sub)
    t:SetPoint("TOPLEFT", 2, -2)
    t:SetPoint("BOTTOMRIGHT", -2, 2)
    return t
end

local function Dress(t, file, blend, color, alpha)
    t:SetTexture(MEDIA .. file)
    t:SetBlendMode(blend)
    t:SetVertexColor(color[1], color[2], color[3], alpha)
end

-- A tile's layers, made once (PaintTile paints them again, as a theme of the player's changes). A tile of another size
-- (the Edit Mode dialog's swatches) says so in tile.tileW and tile.tileH before it is first painted.
local function TileLayers(tile)
    tile.swatch = Layer(tile, 0)
    tile.dark, tile.wisps = Layer(tile, 1), Layer(tile, 2)
    tile.vein, tile.vein2 = Layer(tile, 3), Layer(tile, 3)
    tile.glow = tile:CreateTexture(nil, "ARTWORK", nil, 4)
    tile.glow:SetTexture(MEDIA .. "Glow")
    tile.glow:SetBlendMode("ADD")
    tile.glow:SetSize(14, tile.tileH or TILE_H)
    tile.glow:SetPoint("RIGHT", -2, 0)
    tile.tip = tile:CreateTexture(nil, "ARTWORK", nil, 5)
    tile.tip:SetWidth(1)
    tile.tip:SetPoint("TOPRIGHT", -2, -2)
    tile.tip:SetPoint("BOTTOMRIGHT", -2, 2)
    tile.motes = { tile:CreateTexture(nil, "OVERLAY", nil, 1), tile:CreateTexture(nil, "OVERLAY", nil, 2) }
end

-- Paints tile (a button TILE_W x TILE_H) as choice's liquid on a bar of this frame and kind (bar: what it is for).
local function PaintTile(tile, choice, frame, kind, bar)
    local theme, a, b = TileTheme(choice, frame, kind, bar)
    if not tile.swatch then TileLayers(tile) end
    tile.swatch:SetColorTexture(1, 1, 1, 1)
    if CreateColor and tile.swatch.SetGradient then
        tile.swatch:SetGradient("HORIZONTAL", CreateColor(a[1], a[2], a[3], 1), CreateColor(b[1], b[2], b[3], 1))
    else
        tile.swatch:SetColorTexture(b[1], b[2], b[3], 1)
    end
    local clouds = type(theme.clouds) == "table" and theme.clouds or {}
    local swirl = type(theme.swirl) == "table" and theme.swirl or {}
    local light = theme.swirlB or b
    local veins = theme.swirlA or b
    -- Each texture at the scale Liquid.lua draws it on a bar (its DrawLayer calls): a vein texture repeats every 256 px
    -- across and 64 down, the second veins at 0.7 of that, the clouds at their scale (0.55) and the light ones 1.4 times
    -- that. Mapping a whole slice of a texture into the tile squeezed it (seen in game).
    local w, h = (tile.tileW or TILE_W) - 4, (tile.tileH or TILE_H) - 4
    local function Span(layer, k, u, v)
        layer:SetTexCoord(u, u + w * k / 256, v, v + h * k / 64)
    end
    local cs = clouds.scale or 0.55
    Dress(tile.dark, clouds.texture or "Nebula", "BLEND", { 0, 0, 0 }, (clouds.dark or 0.55) * 0.6)
    Span(tile.dark, cs, 0.1, 0.2)
    Dress(tile.wisps, clouds.texture or "Nebula", "ADD", light, (clouds.light or 0.25) * 1.2)
    Span(tile.wisps, cs * 1.4, 0.5, 0.55)
    -- Veins, two layers as on a bar, as bright as the theme makes them.
    Dress(tile.vein, swirl.texture or "Swirl", "ADD", veins, math.min(0.8, 0.45 * (swirl.alpha or 1)))
    Span(tile.vein, 1, 0.2, 0.3)
    Dress(tile.vein2, swirl.texture or "Swirl", "ADD", light, math.min(0.6, 0.3 * (swirl.alpha or 1)))
    Span(tile.vein2, 0.7, 0.6, 0.1)
    -- The front: a glow and a bright line along the tile's right edge.
    local glowColor = theme.glow or b
    tile.glow:SetVertexColor(glowColor[1], glowColor[2], glowColor[3], 0.7)
    local tipColor = theme.tip or b
    tile.tip:SetColorTexture(tipColor[1], tipColor[2], tipColor[3], 0.85)
    -- Its particles.
    local file, blend = TileParticle(theme)
    local from, to = theme.splashFrom or tipColor, theme.splashTo or b
    for i, spot in ipairs({ { 10, -3, 10, from }, { 24, -8, 8, to } }) do
        local p = tile.motes[i]
        if file then
            p:SetTexture(MEDIA .. file)
            p:SetBlendMode(blend or "ADD")
            p:SetVertexColor(spot[4][1], spot[4][2], spot[4][3], 0.95)
            p:SetSize(spot[3], spot[3])
            p:SetPoint("TOPLEFT", spot[1], spot[2])
        end
        p:SetShown(file ~= nil)
    end
    tile.particle = file
end

local function ChoiceName(choice, bar, f)
    if choice == "same" then return bar.same or f.same or "Same" end
    if choice == "game" then return "Game Colour" end
    if choice == "default" then return "Its Own Look" end
    return ns.Themes.Get(choice).name
end
-- A frame painted as a colour tile of a bar's choice (tile.tileW and tile.tileH its size, if not a tile's).
function Editor.PaintTile(tile, choice, frame, kind) PaintTile(tile, choice, frame, kind) end
-- A bar's colour choice by name (id: its frame, "player"...; i: the bar), for the Edit Mode dialog's options
-- (EditModePanel.lua): "same" as the bar calls it ("Same as Yours").
function Editor.ChoiceName(choice, id, i)
    local f = FRAMES[id] or {}
    return ChoiceName(choice, f.bars and f.bars[i] or {}, f)
end

local function BarOn(bar)
    if bar.anyOf then -- on while any of these is (the cast bars' colours, shared by all three)
        for _, key in ipairs(bar.anyOf) do
            if Get(key) then return true end
        end
        return false
    end
    return Get(bar.on) and true or false
end
Editor.BarOn = BarOn

-- What a card's bar shows now ("same" followed through, and what is tried).
local function BarChoice(bar)
    if bar.effect then return ns.Core.EffectChoice(bar.color) or "default" end
    return ns.Core.ColorChoice(bar.frame, bar.kind) or "game"
end

--------------------------------------------------------------------------------
-- Building blocks
--------------------------------------------------------------------------------

local frame, ui, current, tab
local Refresh, Layout
local SliderRow -- below, and used by a card's Effects tab above it
local CustomTiles -- below its Colour tab, which uses it
local RefreshColour -- below, and used by the marker cards above it

local function Font(parent, template, text, justify)
    local fs = parent:CreateFontString(nil, "OVERLAY", template)
    fs:SetText(text or "")
    if justify then fs:SetJustifyH(justify) end
    return fs
end

local function Muted(fs)
    fs:SetTextColor(MUTED[1], MUTED[2], MUTED[3])
    return fs
end

local function Button(parent, text, width, onClick)
    local b = CreateFrame("Button", nil, parent, "UIPanelButtonTemplate")
    b:SetSize(width, 22)
    b:SetText(text)
    b:SetScript("OnClick", onClick)
    return b
end

-- A 1 px outline of solid colour around a frame, its edges returned to recolour.
local function Outline(f, color, alpha)
    local edges = {}
    for _, side in ipairs({ { "TOPLEFT", "TOPRIGHT" }, { "BOTTOMLEFT", "BOTTOMRIGHT" },
                            { "TOPLEFT", "BOTTOMLEFT" }, { "TOPRIGHT", "BOTTOMRIGHT" } }) do
        local t = f:CreateTexture(nil, "BORDER")
        t:SetColorTexture(color[1], color[2], color[3], alpha or 1)
        t:SetPoint(side[1])
        t:SetPoint(side[2])
        if side[1]:sub(1, 3) == side[2]:sub(1, 3) then t:SetHeight(1) else t:SetWidth(1) end
        edges[#edges + 1] = t
    end
    return edges
end

local function Recolor(edges, color, alpha)
    for _, t in ipairs(edges) do t:SetColorTexture(color[1], color[2], color[3], alpha or 1) end
end

local function Shade(f, alpha)
    local bg = f:CreateTexture(nil, "BACKGROUND")
    bg:SetAllPoints()
    bg:SetColorTexture(0, 0, 0, alpha)
    return bg
end

-- A panel in Road to Sixty's style (its Screens.Pane): the game's tooltip border, grey, on a dark ground, as
-- BackdropTemplate draws it. The border and ground are the tooltip's files by ID, not by path (the project's rule on game
-- files; AceGUI on Forever uses the same IDs, and Road to Sixty shows the border there). groundAlpha nil: the border only.
local TOOLTIP_BORDER, TOOLTIP_GROUND = 137057, 137056 -- Interface/Tooltips/UI-Tooltip-Border and -Background
local PANE_EDGE = { 0.6, 0.6, 0.6 }
local function Pane(parent, groundAlpha)
    local ok, f = pcall(CreateFrame, "Frame", nil, parent, "BackdropTemplate")
    if not (ok and f.SetBackdrop) then
        f = CreateFrame("Frame", nil, parent)
        if groundAlpha then Shade(f, groundAlpha) end
        f.outline = Outline(f, PANE_EDGE)
        return f
    end
    f:SetBackdrop({ edgeFile = TOOLTIP_BORDER, edgeSize = 12, bgFile = groundAlpha and TOOLTIP_GROUND or nil,
                    insets = { left = 3, right = 3, top = 3, bottom = 3 } })
    if groundAlpha then f:SetBackdropColor(0, 0, 0, groundAlpha) end
    f:SetBackdropBorderColor(PANE_EDGE[1], PANE_EDGE[2], PANE_EDGE[3])
    return f
end

-- A pane's border in another colour: gold for the one open, as Road to Sixty frames its picked window.
local function PaneEdge(f, color)
    if f.outline then Recolor(f.outline, color) else f:SetBackdropBorderColor(color[1], color[2], color[3]) end
end

-- Every change goes into the settings, through their registered settings, and the window follows.
local function Set(key, value)
    ns.Core.SetSetting(key, value)
    -- The editor and the Edit Mode dialog's options, whose panes are the editor's (a value set again changes nothing,
    -- so no setting's callback refreshes them).
    Editor.Refresh()
end

-- A chip: a small button with a name, outlined in gold while picked.
local function Chip(parent, w, h, text, onClick)
    local c = CreateFrame("Button", nil, parent)
    c:SetSize(w, h)
    c.bg = Shade(c, 0.55)
    local hl = c:CreateTexture(nil, "HIGHLIGHT")
    hl:SetAllPoints()
    hl:SetColorTexture(1, 1, 1, 0.08)
    c.edges = Outline(c, EDGE)
    c.text = Font(c, "GameFontHighlightSmall", text, "CENTER")
    c.text:SetPoint("LEFT", 4, 0)
    c.text:SetPoint("RIGHT", -4, 0)
    c.text:SetWordWrap(false)
    c:SetScript("OnClick", onClick)
    function c.SetPicked(_, on)
        c.picked = on and true or false
        Recolor(c.edges, on and GOLD or EDGE)
        c.bg:SetColorTexture(on and 0.16 or 0, on and 0.12 or 0, on and 0.02 or 0, 0.55)
        if on then c.text:SetTextColor(GOLD[1], GOLD[2], GOLD[3]) else c.text:SetTextColor(1, 1, 1) end
    end
    return c
end

-- A tab along the top: the character sheet's title plaque (atlas UI-Character-Info-Title) with the name in gold, as
-- Road to Sixty's mode switch has it; the picked one in full colour with its name in white, the others faded and grey.
local function Tab(parent, w, text, onClick)
    local b = CreateFrame("Button", nil, parent)
    b:SetSize(w, 28)
    b.bg = b:CreateTexture(nil, "BACKGROUND")
    b.bg:SetAllPoints()
    if not (b.bg.SetAtlas and b.bg:SetAtlas("UI-Character-Info-Title")) then b.bg:SetColorTexture(0.14, 0.11, 0.06, 0.9) end
    local hl = b:CreateTexture(nil, "HIGHLIGHT")
    hl:SetAllPoints()
    hl:SetColorTexture(1, 1, 1, 0.06)
    b.text = Font(b, "GameFontNormal", text, "CENTER")
    b.text:SetPoint("CENTER", 0, 1)
    b:SetScript("OnClick", onClick)
    function b.SetPicked(_, on)
        b.picked = on and true or false
        if b.bg.SetDesaturated then b.bg:SetDesaturated(not on) end
        b.bg:SetAlpha(on and 1 or 0.7)
        if on then b.text:SetTextColor(1, 1, 1) else b.text:SetTextColor(GOLD[1], GOLD[2], GOLD[3]) end
    end
    return b
end

-- A check box from the game's template with a label beside it; onClick decides what a click does.
local function Check(parent, label, onClick, template)
    local b = CreateFrame("CheckButton", nil, parent, "UICheckButtonTemplate")
    b:SetSize(24, 24)
    b:SetScript("OnClick", onClick)
    if label then
        b.label = Font(parent, template or "GameFontHighlightSmall", label, "LEFT")
        b.label:SetPoint("LEFT", b, "RIGHT", 2, 0)
    end
    return b
end

--------------------------------------------------------------------------------
-- The inspector: a frame's cards and drawers
--------------------------------------------------------------------------------


-- The Colour tab of a bar's drawer: follow another frame's colour, or a theme from the tiles, each tried on the bars
-- while the mouse is on it.
local function ColourPane(drawer, bar, f)
    local p = CreateFrame("Frame", nil, drawer)
    local y = 4
    if bar.same or f.same then
        local whose = bar.whose or f.whose
        p.follow = Check(p, "Follow " .. whose .. " " .. (bar.kind == "power" and "power" or "health") .. " colour",
            function()
                if Get(bar.color) == "same" then
                    -- Keep showing what it showed: the followed colour, now its own.
                    Set(bar.color, ns.Core.SameChoice(bar.frame, bar.kind) or "game")
                else
                    Set(bar.color, "same")
                end
            end)
        p.follow:SetPoint("TOPLEFT", 4, -y)
        y = y + 28
    end
    p.tiles = {}
    p.tileFrame = CreateFrame("Frame", nil, p)
    p.tileFrame:SetPoint("TOPLEFT", 0, -y)
    p.tileFrame:SetPoint("TOPRIGHT", 0, -y)
    p.top = y
    -- A tile for a choice: tried while the mouse is on it, picked when clicked. Its key can change (the player's themes'
    -- tiles are reused).
    function p.Tile()
        local t = CreateFrame("Button", nil, p.tileFrame)
        t:SetSize(TILE_W, TILE_H)
        t.edges = Outline(t, { 0, 0, 0 })
        t:SetScript("OnEnter", function()
            if p.following then return end
            Editor.trying, Editor.tryingPane = t.name, p
            ns.Core.Try(bar.color, t.key)
            p.trying:SetText("Trying " .. t.name .. ": click to keep it")
            p.trying:SetTextColor(GOLD[1], GOLD[2], GOLD[3])
        end)
        t:SetScript("OnLeave", function()
            Editor.trying, Editor.tryingPane = nil, nil
            ns.Core.Try(nil)
            p.trying:SetText(p.picked or "")
            Muted(p.trying)
        end)
        t:SetScript("OnClick", function()
            if p.following then return end
            Editor.trying, Editor.tryingPane = nil, nil
            ns.Core.Try(nil)
            Set(bar.color, t.key)
        end)
        return t
    end
    local listed, groups = {}, {}
    for _, g in ipairs(THEME_GROUPS) do
        for _, key in ipairs(g[2]) do listed[key] = true end
    end
    for i, g in ipairs(THEME_GROUPS) do
        local keys = {}
        for _, key in ipairs(g[2]) do
            -- A marker's colour has its own look where a bar has the game's colour.
            if key == "game" and bar.effect then key = "default" end
            if key == "game" or key == "default" or ns.Themes.list[key] then keys[#keys + 1] = key end
        end
        if g[1] == "Elements" then -- a theme listed in no group (a review: not under Casting, the last)
            for _, key in ipairs(ns.Themes.order) do
                if not listed[key] then keys[#keys + 1] = key end
            end
        end
        groups[i] = { g[1], keys }
    end
    local ty = 0
    for _, g in ipairs(groups) do
        local head = Muted(Font(p.tileFrame, "GameFontNormalSmall", g[1]:upper(), "LEFT"))
        head:SetPoint("TOPLEFT", 6, -ty)
        ty = ty + 13
        for n, key in ipairs(g[2]) do
            local col, line = (n - 1) % TILES_PER_ROW, math.floor((n - 1) / TILES_PER_ROW)
            local t = p.Tile()
            t:SetPoint("TOPLEFT", 6 + col * (TILE_W + TILE_GAP), -(ty + line * (TILE_H + TILE_GAP)))
            PaintTile(t, key, bar.frame, bar.kind, bar)
            t.key, t.name = key, ChoiceName(key, bar, f)
            p.tiles[key] = t
        end
        ty = ty + math.ceil(#g[2] / TILES_PER_ROW) * (TILE_H + TILE_GAP) + 4
    end
    -- The player's own themes last (CustomTiles), with a tile that makes a new one.
    p.yoursAt = ty
    p.yoursHead = Muted(Font(p.tileFrame, "GameFontNormalSmall", "YOURS", "LEFT"))
    p.yoursHead:SetPoint("TOPLEFT", 6, -ty)
    p.pool = {}
    p.add = CreateFrame("Button", nil, p.tileFrame)
    p.add:SetSize(TILE_W, TILE_H)
    Shade(p.add, 0.55)
    Outline(p.add, EDGE)
    local hl = p.add:CreateTexture(nil, "HIGHLIGHT")
    hl:SetAllPoints()
    hl:SetColorTexture(1, 1, 1, 0.1)
    Font(p.add, "GameFontNormal", "+", "CENTER"):SetPoint("CENTER", 0, 1)
    p.add:SetScript("OnEnter", function()
        p.trying:SetText("Make a theme of your own")
        p.trying:SetTextColor(GOLD[1], GOLD[2], GOLD[3])
    end)
    p.add:SetScript("OnLeave", function()
        p.trying:SetText(p.picked or "")
        Muted(p.trying)
    end)
    -- Starting from what the bar shows: a copy of a theme of the player's, a built-in theme's look and colours, or
    -- Amethyst's (Core.NewTheme).
    p.add:SetScript("OnClick", function()
        ns.Core.Try(nil)
        local choice = BarChoice(bar)
        -- A marker's colour on its own look: that look's colours on its base theme's look (a review found Amethyst's).
        if choice == "default" and bar.effect then
            local own = bar.effect.own()
            Editor.NewTheme(own.key, own)
        else
            Editor.NewTheme(choice)
        end
    end)
    p.trying = Muted(Font(p, "GameFontHighlightSmall", "", "LEFT"))
    p.bar, p.f = bar, f
    CustomTiles(p)
    return p
end

-- The Yours group of a Colour tab: a tile for each of the player's themes, painted as it is now, then the new theme
-- tile. Tiles are reused as themes come and go; done again whenever a theme changes (Themes.customVersion).
function CustomTiles(p)
    if p.customVersion == ns.Themes.customVersion then return end
    p.customVersion = ns.Themes.customVersion
    local bar, f = p.bar, p.f
    for _, t in ipairs(p.pool) do
        if p.tiles[t.key] == t then p.tiles[t.key] = nil end
        t:Hide()
    end
    local ty = p.yoursAt + 13
    local n = 0
    local function Place(t)
        local col, line = n % TILES_PER_ROW, math.floor(n / TILES_PER_ROW)
        t:ClearAllPoints()
        t:SetPoint("TOPLEFT", 6 + col * (TILE_W + TILE_GAP), -(ty + line * (TILE_H + TILE_GAP)))
        t:Show()
        n = n + 1
    end
    for i, key in ipairs(ns.Themes.custom) do
        local t = p.pool[i]
        if not t then
            t = p.Tile()
            p.pool[i] = t
        end
        t.key, t.name = key, ChoiceName(key, bar, f)
        PaintTile(t, key, bar.frame, bar.kind, bar)
        p.tiles[key] = t
        Place(t)
    end
    Place(p.add)
    ty = ty + math.ceil(n / TILES_PER_ROW) * (TILE_H + TILE_GAP) + 4
    p.tileFrame:SetHeight(ty)
    p.trying:ClearAllPoints()
    p.trying:SetPoint("TOPLEFT", 6, -(p.top + ty + 2))
    p.height = p.top + ty + 20
    p:SetHeight(p.height)
end

-- The Effects tab: the global effects, or this bar's own.
local function EffectsPane(drawer, bar)
    local p = CreateFrame("Frame", nil, drawer)
    p.global = Check(p, "Use the global effects", function()
        local key = bar.on
        -- Both apply the effects once and refresh the editor.
        if ns.Core.db.effects and ns.Core.db.effects[key] then
            ns.Core.ClearEffects(key)
        else
            ns.Core.OwnEffects(key)
        end
    end)
    p.global:SetPoint("TOPLEFT", 4, -4)
    p.fx = {}
    for i, effect in ipairs(ns.Core.EFFECTS) do
        local col, line = (i - 1) % 2, math.floor((i - 1) / 2)
        local c = Check(p, EFFECT_LABELS[effect], function()
            ns.Core.SetEffect(bar.on, effect, not ns.Core.Effect(bar.on, effect)) -- refreshes the editor
        end)
        c:SetPoint("TOPLEFT", 4 + col * 140, -(34 + line * 24))
        p.fx[effect] = c
    end
    -- Speed and wave intensity: this bar's own, or the global ones shown greyed while it follows them.
    local y = 34 + 3 * 24 + 2
    p.levels = {}
    for _, spec in ipairs(EffectSliders(function(key) return ns.Core.Effect(bar.on, key) end,
                                        function(key, v) ns.Core.SetEffect(bar.on, key, v) end)) do
        spec.bare, spec.desc = true, ""
        local r = SliderRow(p, spec)
        r:SetPoint("TOPLEFT", 0, -y)
        r:SetPoint("TOPRIGHT", 0, -y)
        p.levels[#p.levels + 1] = r
        y = y + r.height
    end
    p.height = y + 4
    p:SetHeight(p.height)
    return p
end

-- A bar's card: its on/off box, its name, what it shows, its colour; opening its drawer under it.
local function Card(page, bar, f)
    local c = Pane(page, 0.35)
    local left = bar.noCheck and 10 or 38 -- no check to leave room for (noCheck, below)
    c.check = Check(c, nil, function() Set(bar.on, not Get(bar.on)) end)
    c.check:SetPoint("TOPLEFT", 8, -10)
    c.header = CreateFrame("Button", nil, c)
    c.header:SetPoint("TOPLEFT", left, 0)
    c.header:SetPoint("TOPRIGHT", 0, 0)
    c.header:SetHeight(44)
    local hl = c.header:CreateTexture(nil, "HIGHLIGHT")
    hl:SetAllPoints()
    hl:SetColorTexture(1, 1, 1, 0.04)
    c.label = Font(c.header, "GameFontNormal", bar.label, "LEFT")
    c.label:SetPoint("TOPLEFT", 0, -9)
    c.summary = Muted(Font(c.header, "GameFontHighlightSmall", "", "LEFT"))
    c.summary:SetPoint("TOPLEFT", 0, -25)
    c.summary:SetWidth(LIST_W - left - 58)
    c.summary:SetWordWrap(false)
    c.swatch = c.header:CreateTexture(nil, "ARTWORK")
    c.swatch:SetSize(40, 10)
    c.swatch:SetPoint("RIGHT", -10, 0)
    c.header:SetScript("OnClick", function()
        page.open = page.open ~= bar and bar or nil
        Refresh()
    end)

    -- The drawer: tabs, then the tab's pane.
    c.drawer = CreateFrame("Frame", nil, c)
    c.drawer:SetPoint("TOPLEFT", 0, -44)
    c.drawer:SetPoint("TOPRIGHT", 0, -44)
    local rule = c.drawer:CreateTexture(nil, "BORDER")
    rule:SetColorTexture(EDGE[1], EDGE[2], EDGE[3], 1)
    rule:SetPoint("TOPLEFT", 6, 0)
    rule:SetPoint("TOPRIGHT", -6, 0)
    rule:SetHeight(1)
    c.tabs = {}
    c.paneTop = 32
    -- A card whose on/off is elsewhere (the cast bars', rows above): no check. One sharing another's effects (the cast
    -- bar's channels and interrupts): only its colour.
    if bar.noCheck then c.check:Hide() end
    if bar.shared then c.paneTop = 6 end
    for i, name in ipairs(bar.shared and {} or { "colour", "effects" }) do
        local t = Chip(c.drawer, 72, 20, name == "colour" and "Colour" or "Effects", function()
            page.pane = name
            Refresh()
        end)
        t:SetPoint("TOPLEFT", 8 + (i - 1) * 76, -6)
        c.tabs[name] = t
    end
    -- Anchored by both top corners: a "RIGHT" point would also pin the pane's vertical middle to the drawer's, which
    -- in game gave it a negative height, and nothing in it drew (seen: an empty drawer).
    c.colour = ColourPane(c.drawer, bar, f)
    c.colour:SetPoint("TOPLEFT", 0, -c.paneTop)
    c.colour:SetPoint("TOPRIGHT", 0, -c.paneTop)
    c.effects = EffectsPane(c.drawer, bar)
    c.effects:SetPoint("TOPLEFT", 0, -32)
    c.effects:SetPoint("TOPRIGHT", 0, -32)
    c.bar = bar
    return c
end

-- An on/off setting's row: the box, its name and what it does.
local function OptionRow(page, row)
    local r = Pane(page, 0.35)
    r.check = Check(r, nil, function() Set(row.key, not Get(row.key)) end)
    r.check:SetPoint("TOPLEFT", 6, -6)
    r.label = Font(r, "GameFontNormal", row.label, "LEFT")
    r.label:SetPoint("TOPLEFT", 36, -10)
    r.desc = Muted(Font(r, "GameFontHighlightSmall", row.desc, "LEFT"))
    r.desc:SetPoint("TOPLEFT", 36, -26)
    r.desc:SetWidth(LIST_W - 44)
    r.desc:SetWordWrap(true)
    r.height = math.max(40, 32 + r.desc:GetStringHeight())
    r:SetHeight(r.height)
    r.row = row
    return r
end

-- A number setting's row: its name and value, what it does, and the game's slider with steppers
-- (MinimalSliderWithSteppersTemplate, which other addons use on Forever); where the client has no such template, a
-- minus and a plus button. spec.step: what one step moves (1 unless it says); spec.suffix: after the value ("%");
-- spec.text: the value as shown, if not the number and suffix ("Unlimited");
-- spec.get/spec.set: where the value lives, if not a registered setting (a bar's own effects).
function SliderRow(page, spec)
    -- Bare inside a card's drawer, which is a pane already.
    local r = spec.bare and CreateFrame("Frame", nil, page) or Pane(page, 0.35)
    r.label = Font(r, "GameFontNormal", spec.label, "LEFT")
    r.label:SetPoint("TOPLEFT", 10, -10)
    r.value = Font(r, "GameFontHighlight", "", "RIGHT")
    r.value:SetPoint("TOPRIGHT", -10, -10)
    r.desc = Muted(Font(r, "GameFontHighlightSmall", spec.desc, "LEFT"))
    r.desc:SetPoint("TOPLEFT", 10, -26)
    r.desc:SetWidth(LIST_W - 20)
    r.desc:SetWordWrap(true)
    local top = (spec.desc or "") == "" and 28 or 32 + r.desc:GetStringHeight()
    local step, suffix = spec.step or 1, spec.suffix or ""
    local function Text(v) return spec.text and spec.text(v) or (v .. suffix) end
    local get = spec.get or function() return Get(spec.key) end
    local set = spec.set or function(v) Set(spec.key, v) end
    local function Snap(v) return math.max(spec.min, math.min(spec.max, math.floor(v / step + 0.5) * step)) end
    local function Value() return Snap(tonumber(get()) or spec.min) end
    r.Set = function(v) set(Snap(v)) end
    local ok, slider = pcall(CreateFrame, "Frame", nil, r, "MinimalSliderWithSteppersTemplate")
    if ok and slider and slider.Init and slider.RegisterCallback and MinimalSliderWithSteppersMixin then
        -- Both top corners, as the panes: a "RIGHT" point would pin its middle to the row's.
        slider:SetPoint("TOPLEFT", 6, -top)
        slider:SetPoint("TOPRIGHT", -6, -top)
        slider:SetHeight(20)
        r.refreshing = true
        slider:Init(Value(), spec.min, spec.max, (spec.max - spec.min) / step)
        r.refreshing = false
        slider:RegisterCallback(MinimalSliderWithSteppersMixin.Event.OnValueChanged, function(_, v)
            v = Snap(v)
            r.value:SetText(Text(v))
            if not r.refreshing and v ~= Value() then set(v) end
        end, r)
        r.slider = slider
    else
        local minus = Button(r, "-", 30, function() set(Snap(Value() - step)) end)
        minus:SetPoint("TOPLEFT", 6, -top)
        local plus = Button(r, "+", 30, function() set(Snap(Value() + step)) end)
        plus:SetPoint("LEFT", minus, "RIGHT", 4, 0)
        r.steppers = { minus, plus }
    end
    r.height = top + 28
    r:SetHeight(r.height)
    function r.Refresh()
        local v = Value()
        r.refreshing = true
        if r.slider then r.slider:SetValue(v) end
        r.refreshing = false
        r.value:SetText(Text(v))
    end
    -- Greyed and still while it does not apply (a bar following the global effects).
    function r.SetUsable(on)
        if r.slider and r.slider.SetEnabled then r.slider:SetEnabled(on and true or false) end
        for _, b in ipairs(r.steppers or {}) do b:SetEnabled(on) end
        r:SetAlpha(on and 1 or 0.45)
    end
    r.spec = spec
    return r
end

-- Class Color on Mobs: one choice of four, shown while a bar here shows Class Color.
local function MobRow(page)
    local r = CreateFrame("Frame", nil, page)
    r.height = 74
    r:SetHeight(r.height)
    Font(r, "GameFontNormal", "Class Color on Mobs", "LEFT"):SetPoint("TOPLEFT", 6, -4)
    r.chips = {}
    -- Two to a line, wide enough for their names.
    for i, mob in ipairs(MOBS) do
        local col, line = (i - 1) % 2, math.floor((i - 1) / 2)
        local c = Chip(r, 136, 20, mob[2], function() Set("mobClassColor", mob[1]) end)
        c:SetPoint("TOPLEFT", 6 + col * 142, -(24 + line * 24))
        r.chips[mob[1]] = c
    end
    return r
end

-- A setting of a few choices (spec.options, { value, label }): its name, the choices as chips side by side, and what it
-- means under them.
local function ChoiceRow(page, spec)
    local r = Pane(page, 0.35)
    r.label = Font(r, "GameFontNormal", spec.label, "LEFT")
    r.label:SetPoint("TOPLEFT", 10, -10)
    r.chips = {}
    local n = #spec.options
    local w = math.floor((LIST_W - 20 - (n - 1) * 4) / n)
    for i, option in ipairs(spec.options) do
        local c = Chip(r, w, 20, option[2], function() Set(spec.key, option[1]) end)
        c:SetPoint("TOPLEFT", 10 + (i - 1) * (w + 4), -28)
        r.chips[option[1]] = c
    end
    r.desc = Muted(Font(r, "GameFontHighlightSmall", spec.desc, "LEFT"))
    r.desc:SetPoint("TOPLEFT", 10, -54)
    r.desc:SetWidth(LIST_W - 20)
    r.desc:SetWordWrap(true)
    r.height = 62 + r.desc:GetStringHeight()
    r:SetHeight(r.height)
    r.row = spec
    function r.Refresh()
        for value, c in pairs(r.chips) do c:SetPicked(Get(spec.key) == value) end
    end
    return r
end

-- The game's colour picker (ColorPickerFrame:SetupColorPickerAndShow, as other addons on Forever open it), starting at
-- hex ("RRGGBB"). Each change is handed to set at once, so the bars follow while it is dragged; Cancel, Escape or a
-- click outside it (the client's own GLOBAL_MOUSE_DOWN) hands back the colour it opened with. The picker is the game's,
-- DIALOG strata and toplevel as the editor is: it is raised over the editor, never given another strata (a review
-- found the first build left it at FULLSCREEN_DIALOG for every later user). Editor.picking: how to cancel it ourselves
-- while it is open (LeaveTheme).
local function Hex(r, g, b)
    local function Byte(v) return math.max(0, math.min(255, math.floor(v * 255 + 0.5))) end
    return string.format("%02X%02X%02X", Byte(r), Byte(g), Byte(b))
end

function Editor.PickColor(hex, set, theme)
    local picker = rawget(_G, "ColorPickerFrame")
    if not (picker and picker.SetupColorPickerAndShow) then return false end
    local c = ns.Bars.raid.Hex(hex) or { 1, 1, 1 }
    picker:Hide()
    local cancel = function() set(hex) end
    picker:SetupColorPickerAndShow({
        r = c[1], g = c[2], b = c[3], hasOpacity = false,
        swatchFunc = function()
            local nr, ng, nb = picker:GetColorRGB()
            set(Hex(nr, ng, nb))
        end,
        cancelFunc = cancel,
    })
    if picker.Raise then picker:Raise() end
    -- theme: opened for a theme of the player's (LeaveTheme cancels only such a one, never a threat or shield colour's).
    Editor.picking = { picker = picker, cancel = cancel, theme = theme and true or false }
    return true
end

-- A colour setting ("RRGGBB"): its name, what it is for, and a swatch that opens the colour picker. spec.get/spec.set:
-- where the colour lives, if not a registered setting (a theme of the player's); spec.bare: inside a pane already.
local function ColorRow(page, spec)
    local get = spec.get or function() return Get(spec.key) end
    local set = spec.set or function(v) Set(spec.key, v) end
    local r = spec.bare and CreateFrame("Frame", nil, page) or Pane(page, 0.35)
    r.label = Font(r, spec.bare and "GameFontHighlight" or "GameFontNormal", spec.label, "LEFT")
    r.label:SetPoint("TOPLEFT", 10, spec.bare and -7 or -10)
    r.desc = Muted(Font(r, "GameFontHighlightSmall", spec.desc, "LEFT"))
    r.desc:SetPoint("TOPLEFT", 10, -26)
    r.desc:SetWidth(LIST_W - 20 - 56)
    r.desc:SetWordWrap(true)
    r.swatch = CreateFrame("Button", nil, r)
    r.swatch:SetSize(44, 20)
    r.swatch:SetPoint("TOPRIGHT", -10, spec.bare and -4 or -10)
    r.swatch.fill = r.swatch:CreateTexture(nil, "ARTWORK")
    r.swatch.fill:SetPoint("TOPLEFT", 1, -1)
    r.swatch.fill:SetPoint("BOTTOMRIGHT", -1, 1)
    Outline(r.swatch, EDGE)
    local hl = r.swatch:CreateTexture(nil, "HIGHLIGHT")
    hl:SetAllPoints()
    hl:SetColorTexture(1, 1, 1, 0.15)
    r.swatch:SetScript("OnClick", function()
        Editor.PickColor(get(), function(hex)
            if hex ~= get() then set(hex) end
        end, spec.theme)
    end)
    r.height = (spec.desc or "") == "" and 28 or math.max(40, 32 + r.desc:GetStringHeight())
    r:SetHeight(r.height)
    r.row = spec
    function r.Refresh()
        local c = ns.Bars.raid.Hex(get()) or { 1, 1, 1 }
        r.swatch.fill:SetColorTexture(c[1], c[2], c[3], 1)
    end
    return r
end

-- The Profiles tab, kept as plain as Smooth Experience Bar's Profile section: Use Account-Wide Settings
-- (Core.SetUseGlobal), a picker for what to copy (Core.CopySources) with arrows either side, as the game's stepped
-- dropdowns have, and Copy (Core.CopyProfile), with a line saying what it replaces: while this character shares, the
-- account-wide settings of every character sharing them. Clicking the picker lists them all in the game's own menu,
-- except under the controller interface, where a menu takes the gamepad's focus and, opened from our code, ran
-- tainted (Options.lua, GamepadUI): there a click steps to the next, as the arrows do.
-- A tab's sub-tabs (Combat's): chips across the top of its list, each showing only its own items (page.sub).
local function SubTabs(page, subs)
    local r = CreateFrame("Frame", nil, page)
    r.height = 26
    r:SetHeight(r.height)
    r.chips = {}
    local n = #subs
    local w = math.floor((LIST_W - (n - 1) * 4) / n)
    for i, sub in ipairs(subs) do
        local c = Chip(r, w, 24, sub[2], function()
            if page.sub == sub[1] then return end
            page.sub = sub[1]
            Editor.ThreatDemo(sub[1] == "threat")
            ui.scroll:SetVerticalScroll(0)
            Refresh()
        end)
        c:SetPoint("TOPLEFT", (i - 1) * (w + 4), 0)
        r.chips[sub[1]] = c
    end
    return r
end

-- A marker's card (Combat's Markers, asked for: option A of the redesign): its on/off box, its name, what it shows
-- and a strip of its colours, opening a drawer with what it does, its options, and its colours. A marker of several
-- colours (marker.slots: the DoTs by school, the heals by kind) lists them two to a line; clicking one opens its tiles
-- under the list, one at a time (card.openSlot), as a bar's Colour tab. The shield's one colour is a swatch
-- (marker.color). Each slot's tiles are made once and shown while it is open. A marker of one slot (the mana cost) has
-- no list: its tiles are always open.
local SLOT_H, SLOT_GAP, STRIP_W = 22, 4, 42
local ANCHOR_NAMES = { TOPLEFT = "Frame's Top Left", TOP = "Frame's Top", TOPRIGHT = "Frame's Top Right",
                       LEFT = "Frame's Left", CENTER = "Frame's Middle", RIGHT = "Frame's Right",
                       BOTTOMLEFT = "Frame's Bottom Left", BOTTOM = "Frame's Bottom",
                       BOTTOMRIGHT = "Frame's Bottom Right", PORTRAIT = "On the Portrait" }

-- Where a kill icon sits (place: label, anchor, x, y and their settings, names, portrait), as a box on parent: its
-- title, which point (a grid of the nine, and for the target frame On Portrait beside it), then how far off it.
-- box.height is its height, box.Refresh shows the settings. On the DoT Marker card, and under the Nameplates page's Kill
-- Icon on Nameplates (a player looked for it there and found only the switch).
function Editor.PlaceBox(parent, place)
    local box = CreateFrame("Frame", nil, parent)
    box.spec, box.on = place, place.on
    local y = 0
    Font(box, "GameFontHighlightSmall", place.label, "LEFT"):SetPoint("TOPLEFT", 10, -(y + 4))
    box.anchorName = Muted(Font(box, "GameFontHighlightSmall", "", "LEFT"))
    box.anchorName:SetPoint("TOPLEFT", 10, -(y + 20))
    box.anchors = {}
    local cell, gap = 16, 2
    local left = LIST_W - 10 - 3 * cell - 2 * gap
    local function Cell(anchor, w)
        local b = CreateFrame("Button", nil, box)
        b:SetSize(w or cell, cell)
        b.bg = Shade(b, 0.6)
        b.edges = Outline(b, EDGE)
        local shine = b:CreateTexture(nil, "HIGHLIGHT")
        shine:SetAllPoints()
        shine:SetColorTexture(1, 1, 1, 0.15)
        b.anchor = anchor
        b:SetScript("OnClick", function() Set(place.anchor, anchor) end)
        box.anchors[#box.anchors + 1] = b
        return b
    end
    for i, anchor in ipairs(ns.Core.KILL_ANCHORS) do
        local col, line = (i - 1) % 3, math.floor((i - 1) / 3)
        local b = Cell(anchor)
        b:SetPoint("TOPLEFT", left + col * (cell + gap), -(y + line * (cell + gap)))
        b.dot = b:CreateTexture(nil, "ARTWORK")
        b.dot:SetSize(6, 6)
        b.dot:SetPoint("CENTER")
    end
    if place.portrait then
        local b = Cell("PORTRAIT", 74)
        b:SetPoint("TOPRIGHT", box, "TOPLEFT", left - 8, -(y + cell + gap))
        b.text = Font(b, "GameFontHighlightSmall", "On Portrait", "CENTER")
        b.text:SetPoint("CENTER")
    end
    y = y + 3 * cell + 2 * gap + 4
    box.offsets = {}
    for _, axis in ipairs({ { place.x, "X Offset" }, { place.y, "Y Offset" } }) do
        local r = SliderRow(box, { key = axis[1], label = axis[2], desc = "", bare = true, step = 1,
                                   min = -ns.Core.KILL_OFFSET, max = ns.Core.KILL_OFFSET })
        r:SetPoint("TOPLEFT", 0, -y)
        r:SetPoint("TOPRIGHT", 0, -y)
        box.offsets[#box.offsets + 1] = r
        y = y + r.height
    end
    box.height = y
    box:SetHeight(y)
    function box.Refresh()
        local at = Get(place.anchor)
        for _, b in ipairs(box.anchors) do
            local picked = b.anchor == at
            Recolor(b.edges, picked and GOLD or EDGE)
            if b.dot then
                b.dot:SetColorTexture(picked and GOLD[1] or 0.4, picked and GOLD[2] or 0.4, picked and GOLD[3] or 0.4, 1)
            else
                b.text:SetTextColor(picked and GOLD[1] or 1, picked and GOLD[2] or 1, picked and GOLD[3] or 1)
            end
        end
        box.anchorName:SetText((place.names or ANCHOR_NAMES)[at] or at)
        for _, r in ipairs(box.offsets) do r.Refresh() end
    end
    return box
end

-- A Frames page's position box (a row's place), in a pane of its own under that row, shown while place.on says.
function Editor.PlaceRow(page, place)
    local r = Pane(page, 0.35)
    r.box = Editor.PlaceBox(r, place)
    r.box:SetPoint("TOPLEFT", 0, -6)
    r.box:SetPoint("TOPRIGHT", 0, -6)
    r.height = r.box.height + 10
    r.row = { shown = place.on } -- Layout shows it by this
    return r
end

local function MarkerCard(page, marker, f)
    local c = Pane(page, 0.35)
    c.marker = marker
    c.check = Check(c, nil, function() Set(marker.key, not Get(marker.key)) end)
    c.check:SetPoint("TOPLEFT", 8, -10)
    c.header = CreateFrame("Button", nil, c)
    c.header:SetPoint("TOPLEFT", 38, 0)
    c.header:SetPoint("TOPRIGHT", 0, 0)
    c.header:SetHeight(44)
    local hl = c.header:CreateTexture(nil, "HIGHLIGHT")
    hl:SetAllPoints()
    hl:SetColorTexture(1, 1, 1, 0.04)
    c.label = Font(c.header, "GameFontNormal", marker.label, "LEFT")
    c.label:SetPoint("TOPLEFT", 0, -9)
    c.summary = Muted(Font(c.header, "GameFontHighlightSmall", "", "LEFT"))
    c.summary:SetPoint("TOPLEFT", 0, -25)
    c.summary:SetWidth(LIST_W - 38 - STRIP_W - 18)
    c.summary:SetWordWrap(false)
    -- The strip: each of its colours side by side, as the bars' cards show theirs.
    c.strip = {}
    local n = marker.slots and #marker.slots or 1
    local seg = math.floor(STRIP_W / n)
    for i = 1, n do
        local t = c.header:CreateTexture(nil, "ARTWORK")
        t:SetSize(seg, 10)
        t:SetPoint("RIGHT", -10 - (n - i) * seg, 0)
        c.strip[i] = t
    end
    c.header:SetScript("OnClick", function()
        page.openMarker = page.openMarker ~= marker and marker or nil
        Refresh()
    end)

    c.drawer = CreateFrame("Frame", nil, c)
    c.drawer:SetPoint("TOPLEFT", 0, -44)
    c.drawer:SetPoint("TOPRIGHT", 0, -44)
    local rule = c.drawer:CreateTexture(nil, "BORDER")
    rule:SetColorTexture(EDGE[1], EDGE[2], EDGE[3], 1)
    rule:SetPoint("TOPLEFT", 6, 0)
    rule:SetPoint("TOPRIGHT", -6, 0)
    rule:SetHeight(1)
    local y = 8
    c.desc = Muted(Font(c.drawer, "GameFontHighlightSmall", marker.desc, "LEFT"))
    c.desc:SetPoint("TOPLEFT", 10, -y)
    c.desc:SetWidth(LIST_W - 20)
    c.desc:SetWordWrap(true)
    y = y + c.desc:GetStringHeight() + 6
    -- Its options, a box each, in the stack with the position boxes below (each shown only while it applies).
    c.placeTop = y
    c.opts, c.stack = {}, {}
    for _, opt in ipairs(marker.opts or {}) do
        local box = CreateFrame("Frame", nil, c.drawer)
        box.height = 26
        box:SetHeight(box.height)
        local b = Check(box, opt.label, function() Set(opt.key, not Get(opt.key)) end)
        b:SetPoint("TOPLEFT", 6, 0)
        box.on = opt.shown or function() return true end
        c.opts[opt.key] = b
        c.stack[#c.stack + 1] = box
    end
    -- Where its icons sit (marker.places, asked for): a box for each, its title, which point (a grid of the nine, and
    -- for the target frame On Portrait beside it), then how far off it. Each hidden while its icon is off (asked for),
    -- what is below moving up into its room (Refresh).
    c.places = {}
    for _, place in ipairs(marker.places or {}) do
        local box = Editor.PlaceBox(c.drawer, place)
        c.places[#c.places + 1] = box
        c.stack[#c.stack + 1] = box
    end
    -- The rest, placed under the position box or where it would be (Place).
    c.rest = CreateFrame("Frame", nil, c.drawer)
    c.rest:SetPoint("TOPLEFT", 0, -c.placeTop)
    c.rest:SetPoint("TOPRIGHT", 0, -c.placeTop)
    y = 0
    if marker.color then
        local spec = marker.color
        c.colorRow = ColorRow(c.rest, { key = spec.key, label = spec.label, desc = spec.desc, bare = true })
        c.colorRow:SetPoint("TOPLEFT", 0, -y)
        c.colorRow:SetPoint("TOPRIGHT", 0, -y)
        y = y + c.colorRow.height
    end
    c.slots = {}
    local single = marker.slots and #marker.slots == 1
    if single then c.openSlot = marker.slots[1] end
    if marker.slots then
        local heading = Muted(Font(c.rest, "GameFontNormalSmall", "COLOURS", "LEFT"))
        heading:SetPoint("TOPLEFT", 10, -y)
        heading:SetShown(not single)
        if not single then y = y + 16 end
        local sw = math.floor((LIST_W - 20 - SLOT_GAP) / 2)
        for i, slot in ipairs(marker.slots) do
            local col, line = (i - 1) % 2, math.floor((i - 1) / 2)
            local b = CreateFrame("Button", nil, c.rest)
            b:SetSize(sw, SLOT_H)
            b:SetPoint("TOPLEFT", 10 + col * (sw + SLOT_GAP), -(y + line * (SLOT_H + SLOT_GAP)))
            Shade(b, 0.6)
            b.edges = Outline(b, EDGE)
            local shine = b:CreateTexture(nil, "HIGHLIGHT")
            shine:SetAllPoints()
            shine:SetColorTexture(1, 1, 1, 0.08)
            b.swatch = b:CreateTexture(nil, "ARTWORK")
            b.swatch:SetSize(24, 10)
            b.swatch:SetPoint("LEFT", 6, 0)
            b.name = Font(b, "GameFontHighlightSmall", slot.name, "LEFT")
            b.name:SetPoint("LEFT", b.swatch, "RIGHT", 6, 0)
            b.name:SetPoint("RIGHT", -4, 0)
            b.name:SetWordWrap(false)
            b.slot = slot
            b:SetScript("OnClick", function()
                c.openSlot = c.openSlot ~= slot and slot or nil
                ns.Core.Try(nil)
                Refresh()
            end)
            b:SetShown(not single)
            c.slots[i] = b
        end
        if not single then y = y + math.ceil(#marker.slots / 2) * (SLOT_H + SLOT_GAP) + 4 end
        -- Over the open one's tiles: what it is.
        c.pickTitle = Font(c.rest, "GameFontNormal", "", "LEFT")
        c.pickTitle:SetPoint("TOPLEFT", 10, -(y + 2))
    end
    c.restH = y
    c.rest:SetHeight(math.max(1, y))

    -- The room the stack takes: its boxes that apply.
    local function StackH()
        local h = 0
        for _, box in ipairs(c.stack) do
            if box.on() then h = h + box.height end
        end
        return h
    end
    -- The drawer down to the end of the colour list.
    local function BaseH()
        return c.placeTop + StackH() + c.restH
    end

    -- Whether it is in use: its own setting, or what marker.active says.
    function c.Active()
        if marker.active then return marker.active() and true or false end
        return Get(marker.key) and true or false
    end

    -- A slot's tiles, made the first time it opens (13 drawers of tiles up front were thousands of textures on the
    -- tab's first showing, a review found).
    local function SlotPane(b)
        if not b.pane then b.pane = ColourPane(c.rest, b.slot, f) end
        return b.pane
    end

    -- The open slot's tiles, or nil.
    local function OpenPane()
        for _, b in ipairs(c.slots) do
            if c.openSlot == b.slot then return SlotPane(b) end
        end
    end

    -- Its height as things are: the header alone, or with its drawer and the open slot's tiles.
    function c.Height()
        if not (c.Active() and page.openMarker == marker) then return 44 end
        local pane = OpenPane()
        local h = BaseH() + (pane and (20 + pane.height) or 0) + 6
        c.drawer:SetHeight(h)
        return 44 + h
    end

    function c.Refresh()
        local on = Get(marker.key) and true or false
        local active = c.Active()
        local open = active and page.openMarker == marker
        c.check:SetChecked(on)
        c.drawer:SetShown(open)
        PaneEdge(c, open and GOLD or PANE_EDGE)
        local text
        if not active then
            text = "Off"
        elseif marker.slots then
            local changed = 0
            for _, slot in ipairs(marker.slots) do
                if Get(slot.color) ~= "default" then changed = changed + 1 end
            end
            text = changed == 0 and "Their own colours" or (changed .. " of " .. #marker.slots .. " colours changed")
            if single then text = changed == 0 and "Its own violet" or "Your colour" end
            if not on then text = "Nameplates only · " .. text end
        else
            text = Get(marker.color.key) == ns.Core.Defaults()[marker.color.key] and "Its own gold" or "Your colour"
        end
        c.summary:SetText(text)
        if marker.slots then
            for i, slot in ipairs(marker.slots) do
                local _, front = Ends(BarChoice(slot), nil, nil, slot)
                c.strip[i]:SetColorTexture(front[1], front[2], front[3], 1)
            end
        else
            local col = ns.Bars.raid.Hex(Get(marker.color.key)) or { 1, 1, 1 }
            c.strip[1]:SetColorTexture(col[1], col[2], col[3], 1)
        end
        for _, t in ipairs(c.strip) do t:SetAlpha(active and 1 or 0.3) end
        for key, b in pairs(c.opts) do b:SetChecked(Get(key) and true or false) end
        local restTop = c.placeTop
        for _, box in ipairs(c.stack) do
            local shown = box.on() and true or false
            box:SetShown(shown)
            box.visible = shown
            if shown then
                box:ClearAllPoints()
                box:SetPoint("TOPLEFT", 0, -restTop)
                box:SetPoint("TOPRIGHT", 0, -restTop)
                restTop = restTop + box.height
            end
        end
        for _, box in ipairs(c.places) do
            if box.visible then box.Refresh() end
        end
        c.rest:ClearAllPoints()
        c.rest:SetPoint("TOPLEFT", 0, -restTop)
        c.rest:SetPoint("TOPRIGHT", 0, -restTop)
        if c.colorRow then c.colorRow.Refresh() end
        for _, b in ipairs(c.slots) do
            local isOpen = open and c.openSlot == b.slot -- a closed card's tiles are not made
            Recolor(b.edges, isOpen and GOLD or EDGE)
            Paint(b.swatch, BarChoice(b.slot), nil, nil, b.slot)
            if isOpen then SlotPane(b) end
            if b.pane then b.pane:SetShown(open and isOpen) end
            if isOpen then
                RefreshColour(b.pane, b.slot, f)
                b.pane:ClearAllPoints()
                b.pane:SetPoint("TOPLEFT", 0, -(c.restH + 20))
                b.pane:SetPoint("TOPRIGHT", 0, -(c.restH + 20))
                c.pickTitle:SetText(b.slot.label)
            end
        end
        if c.pickTitle then c.pickTitle:SetShown(open and OpenPane() ~= nil) end
    end
    return c
end

local STEP = 24

local function ProfilesPane(page)
    local p = CreateFrame("Frame", nil, page)
    p.global = Check(p, nil, function() ns.Core.SetUseGlobal(not ns.Core.UsesGlobal()) end) -- refreshes the editor
    p.global:SetPoint("TOPLEFT", 2, -2)
    Font(p, "GameFontNormal", "Use Account-Wide Settings", "LEFT"):SetPoint("TOPLEFT", 30, -7)

    Font(p, "GameFontNormal", "Copy Settings From", "LEFT"):SetPoint("TOPLEFT", 4, -40)
    local function Step(by)
        local sources = p.sources or {}
        if #sources == 0 then return end
        local at = 1
        for i, source in ipairs(sources) do
            if p.picked and source.key == p.picked.key then at = i end
        end
        p.picked = sources[(at - 1 + by) % #sources + 1]
        Refresh()
    end
    p.prev = Button(p, "<", STEP, function() Step(-1) end)
    p.prev:SetPoint("TOPLEFT", 2, -58)
    p.next = Button(p, ">", STEP, function() Step(1) end)
    p.next:SetPoint("TOPRIGHT", -2, -58)
    p.box = CreateFrame("Button", nil, p)
    p.box:SetPoint("TOPLEFT", p.prev, "TOPRIGHT", 4, 0)
    p.box:SetPoint("BOTTOMRIGHT", p.next, "BOTTOMLEFT", -4, 0)
    Shade(p.box, 0.6)
    Outline(p.box, EDGE)
    local hl = p.box:CreateTexture(nil, "HIGHLIGHT")
    hl:SetAllPoints()
    hl:SetColorTexture(1, 1, 1, 0.06)
    p.box.text = Font(p.box, "GameFontHighlightSmall", "", "CENTER")
    p.box.text:SetPoint("LEFT", 6, 0)
    p.box.text:SetPoint("RIGHT", -6, 0)
    p.box.text:SetWordWrap(false)
    p.box:SetScript("OnClick", function()
        local sources = p.sources or {}
        if #sources == 0 then return end
        if MenuUtil and MenuUtil.CreateContextMenu and not ns.Options.GamepadUI() then
            MenuUtil.CreateContextMenu(p.box, function(_, root)
                for _, source in ipairs(sources) do
                    root:CreateRadio(source.label, function() return p.picked and p.picked.key == source.key end,
                        function()
                            p.picked = source
                            Refresh()
                        end)
                end
            end)
        else
            Step(1)
        end
    end)

    p.copy = Button(p, "Copy", LIST_W - 4, function()
        local source = p.picked
        if not source then return end
        if ns.Core.CopyProfile(source.key) then
            ns.Core.Print("Copied the settings from " .. source.label .. ".")
        end
        Refresh()
    end)
    p.copy:SetHeight(24)
    p.copy:SetPoint("TOPLEFT", 2, -90)
    p.replaces = Muted(Font(p, "GameFontHighlightSmall", "", "LEFT"))
    p.replaces:SetPoint("TOPLEFT", 4, -120)
    p.replaces:SetWidth(LIST_W - 8)
    p.replaces:SetWordWrap(true)
    return p
end

-- The Profiles tab as things are: the box, and what the picker offers (the first until one is picked).
local function RefreshProfiles(p)
    p.global:SetChecked(ns.Core.UsesGlobal())
    local sources = ns.Core.CopySources()
    p.sources = sources
    local still
    for _, source in ipairs(sources) do
        if p.picked and p.picked.key == source.key then still = source end
    end
    -- A pick no longer offered (the settings in use changed) goes back to the first.
    p.picked = still or sources[1]
    local any = p.picked ~= nil
    p.box.text:SetText(any and p.picked.label or "No other characters' settings yet")
    if any then p.box.text:SetTextColor(1, 1, 1) else Muted(p.box.text) end
    p.box:SetEnabled(any)
    p.prev:SetEnabled(#sources > 1)
    p.next:SetEnabled(#sources > 1)
    p.copy:SetEnabled(any)
    p.replaces:SetText(ns.Core.UsesGlobal()
        and "Replaces the account-wide settings, for every character sharing them."
        or "Replaces this character's settings.")
    p.replaces:SetShown(any)
    p.height = 120 + (any and (p.replaces:GetStringHeight() + 6) or 0)
end

-- The Themes tab: the player's own themes (Core.NewTheme...), shared by every character, each four colours on the look
-- of a built-in theme. A chip for each picks the one to change; under them, the one picked: a bar of its liquid, its
-- name, the theme whose look it takes (stepped through, or the game's menu as on Profiles), its four colours (the
-- game's colour picker), and Copy and Delete. Delete asks for a second click. Every bar showing the theme follows each
-- change at once (Core's ThemesChanged).
local THEME_COLORS = {
    { "fillA", "Fill at the Back" }, { "fillB", "Fill at the Front" }, { "glow", "Glow" }, { "swirlA", "Swirl and Sparks" },
}
local CHIP_W = math.floor((LIST_W - 4) / 2)

-- Another theme is about to be picked: the name being typed is kept for the one it was typed for, and a colour picker
-- open for it is cancelled (the colour it opened with back), as both act on the theme picked when they fire.
-- In game a click elsewhere has already cancelled the picker (the client's GLOBAL_MOUSE_DOWN); this covers a change
-- made otherwise, as the client would: the colour it opened with back, and the picker closed.
local function LeaveTheme(p)
    p.edit.name:ClearFocus()
    local open = Editor.picking
    if open and open.theme and open.picker:IsShown() then
        open.cancel()
        open.picker:Hide()
    end
end

local function PickTheme(p, key)
    if key == p.picked then return end
    LeaveTheme(p)
    p.picked, p.confirm = key, nil
    -- The bar of its liquid shows the one now picked: that bar alone (a review found every example's particles dropped).
    if p.edit and p.edit.bar then ns.Bars.ApplyStateColor(p.edit.bar.state) end
end

local function ThemesPane(page)
    local p = CreateFrame("Frame", nil, page)
    p.none = Muted(Font(p, "GameFontHighlightSmall", "You have no themes of your own yet. Make one, then pick it for "
        .. "any bar under Frames.", "LEFT"))
    p.none:SetPoint("TOPLEFT", 4, -4)
    p.none:SetWidth(LIST_W - 8)
    p.none:SetWordWrap(true)
    p.chips = {}
    p.new = Button(p, "New Theme", LIST_W - 4, function() Editor.NewTheme() end)

    -- The one picked.
    local e = Pane(p, 0.35)
    p.edit = e
    local W = LIST_W - 20
    -- A bar of its liquid, rising and falling.
    local back = e:CreateTexture(nil, "BACKGROUND", nil, 1)
    back:SetColorTexture(0, 0, 0, 0.8)
    back:SetPoint("TOPLEFT", 10, -10)
    back:SetSize(W, 22)
    e.bar = CreateFrame("StatusBar", nil, e)
    e.bar:SetPoint("TOPLEFT", 11, -11)
    e.bar:SetSize(W - 2, 20)
    local fill = e.bar:CreateTexture(nil, "ARTWORK")
    fill:SetColorTexture(1, 1, 1, 1)
    e.bar:SetStatusBarTexture(fill)
    e.bar:SetMinMaxValues(0, 100)
    e.bar:SetValue(80)
    e.bar.state = ns.Bars.Preview(e.bar, { key = "themePreview", unit = "player", kind = "health", always = true,
                                          choice = function() return p.picked end })
    local t, high = 0, true
    e:SetScript("OnUpdate", function(_, elapsed)
        t = t + elapsed
        if t < 2.5 then return end
        t, high = 0, not high
        e.bar:SetValue(high and 80 or 45)
        ns.Bars.Stir(e.bar.state)
    end)

    Font(e, "GameFontNormal", "Name", "LEFT"):SetPoint("TOPLEFT", 10, -44)
    e.name = CreateFrame("EditBox", nil, e, "InputBoxTemplate")
    e.name:SetSize(W - 90, 20)
    e.name:SetPoint("TOPRIGHT", -10, -40)
    e.name:SetAutoFocus(false)
    e.name:SetMaxLetters(24)
    -- Kept when it changed (an unchanged name would theme every bar showing it again for nothing, a review found).
    -- The template's own focus-lost handler, replaced here, cleared the highlight its focus-gained one makes.
    local function Commit(box)
        if box and box.HighlightText then box:HighlightText(0, 0) end
        local saved = p.picked and ns.Core.Theme(p.picked)
        if not saved or ns.Core.CleanName(e.name:GetText()) == saved.name then
            e.name:SetText(saved and saved.name or "")
            return
        end
        if not ns.Core.SetTheme(p.picked, "name", e.name:GetText()) then e.name:SetText(saved.name) end
    end
    e.name:SetScript("OnEnterPressed", function(box) box:ClearFocus() end)
    -- Escape leaves the box with the name as it was, and does not close the editor.
    e.name:SetScript("OnEscapePressed", function(box)
        local saved = p.picked and ns.Core.Theme(p.picked)
        box:SetText(saved and saved.name or "")
        box:ClearFocus()
    end)
    e.name:SetScript("OnEditFocusLost", Commit)

    -- The theme whose look it takes.
    Font(e, "GameFontNormal", "Looks Like", "LEFT"):SetPoint("TOPLEFT", 10, -72)
    local function Step(by)
        local bases = ns.Themes.Bases()
        local theme = p.picked and ns.Core.Theme(p.picked)
        if not theme then return end
        local at = 1
        for i, key in ipairs(bases) do
            if key == theme.base then at = i end
        end
        ns.Core.SetTheme(p.picked, "base", bases[(at - 1 + by) % #bases + 1])
    end
    e.prev = Button(e, "<", STEP, function() Step(-1) end)
    e.prev:SetPoint("TOPLEFT", LIST_W - 10 - (W - 90), -68) -- under the name box's left edge
    e.next = Button(e, ">", STEP, function() Step(1) end)
    e.next:SetPoint("TOPRIGHT", -10, -68)
    e.base = CreateFrame("Button", nil, e)
    e.base:SetPoint("TOPLEFT", e.prev, "TOPRIGHT", 4, 0)
    e.base:SetPoint("BOTTOMRIGHT", e.next, "BOTTOMLEFT", -4, 0)
    Shade(e.base, 0.6)
    Outline(e.base, EDGE)
    local hl = e.base:CreateTexture(nil, "HIGHLIGHT")
    hl:SetAllPoints()
    hl:SetColorTexture(1, 1, 1, 0.06)
    e.base.text = Font(e.base, "GameFontHighlightSmall", "", "CENTER")
    e.base.text:SetPoint("LEFT", 6, 0)
    e.base.text:SetPoint("RIGHT", -6, 0)
    e.base:SetScript("OnClick", function()
        if not p.picked then return end
        if MenuUtil and MenuUtil.CreateContextMenu and not ns.Options.GamepadUI() then
            MenuUtil.CreateContextMenu(e.base, function(_, root)
                for _, key in ipairs(ns.Themes.Bases()) do
                    root:CreateRadio(ns.Themes.list[key].name, function()
                        local theme = p.picked and ns.Core.Theme(p.picked)
                        return theme ~= nil and theme.base == key
                    end, function() ns.Core.SetTheme(p.picked, "base", key) end)
                end
            end)
        else
            Step(1)
        end
    end)
    local hint = Muted(Font(e, "GameFontHighlightSmall", "How it moves, its swirl and its particles.", "LEFT"))
    hint:SetPoint("TOPLEFT", 10, -96)

    -- Its colours.
    e.colors = {}
    local y = 114
    for _, c in ipairs(THEME_COLORS) do
        local field = c[1]
        local r = ColorRow(e, { label = c[2], bare = true, theme = true,
            get = function()
                local theme = p.picked and ns.Core.Theme(p.picked)
                return theme and theme.colors[field] or "FFFFFF"
            end,
            set = function(hex) if p.picked then ns.Core.SetTheme(p.picked, field, hex) end end })
        r:SetPoint("TOPLEFT", 0, -y)
        r:SetPoint("TOPRIGHT", 0, -y)
        e.colors[field] = r
        y = y + r.height
    end

    local half = math.floor((W - 6) / 2)
    e.copy = Button(e, "Copy", half, function()
        if p.picked then Editor.NewTheme(p.picked) end
    end)
    e.copy:SetPoint("TOPLEFT", 10, -(y + 8))
    e.delete = Button(e, "Delete", half, function()
        if not p.picked then return end
        if p.confirm ~= p.picked then
            p.confirm = p.picked
            Refresh()
            return
        end
        p.confirm = nil
        LeaveTheme(p)
        ns.Core.DeleteTheme(p.picked) -- refreshes the editor
    end)
    e.delete:SetPoint("TOPRIGHT", -10, -(y + 8))
    e.height = y + 8 + 22 + 10
    e:SetHeight(e.height)
    return p
end

-- The Themes tab as things are: a chip for each theme, the one picked (the first until one is), and what it is.
local function RefreshThemes(p)
    local list = ns.Core.Themes()
    local still
    for _, theme in ipairs(list) do
        if theme.key == p.picked then still = theme.key end
    end
    PickTheme(p, still or (list[1] and list[1].key))
    local y = 0
    p.none:SetShown(#list == 0)
    if #list == 0 then y = p.none:GetStringHeight() + 12 end
    for i, theme in ipairs(list) do
        local c = p.chips[i]
        if not c then
            c = Chip(p, CHIP_W, 20, "", function()
                PickTheme(p, c.key)
                Refresh()
            end)
            p.chips[i] = c
        end
        c.key = theme.key
        c.text:SetText(theme.name)
        c:SetPicked(theme.key == p.picked)
        c:ClearAllPoints()
        c:SetPoint("TOPLEFT", 2 + ((i - 1) % 2) * (CHIP_W + 4), -(y + math.floor((i - 1) / 2) * 24))
        c:Show()
    end
    for i = #list + 1, #p.chips do p.chips[i]:Hide() end
    y = y + math.ceil(#list / 2) * 24
    p.new:ClearAllPoints()
    p.new:SetPoint("TOPLEFT", 2, -(y + 2))
    y = y + 32
    local e = p.edit
    local theme = p.picked and ns.Core.Theme(p.picked)
    e:SetShown(theme ~= nil)
    if theme then
        e:ClearAllPoints()
        e:SetPoint("TOPLEFT", 0, -y)
        e:SetPoint("TOPRIGHT", 0, -y)
        if not e.name:HasFocus() then e.name:SetText(theme.name) end
        e.base.text:SetText(ns.Themes.list[theme.base].name)
        for _, r in pairs(e.colors) do r.Refresh() end
        e.delete:SetText(p.confirm == p.picked and "Click Again" or "Delete")
        y = y + e.height
    end
    p.height = y
end

-- A new theme of the player's, from one of theirs (Copy), a built-in theme's look and colours (the "+" tile, from the
-- bar's colour) or Amethyst's: shown on the Themes tab, picked to be changed.
function Editor.NewTheme(from, look)
    -- From a Colour pane outside the editor (the Edit Mode dialog's): the editor opens at Themes, or comes to the front
    -- if it was open behind the dialog.
    if not (frame and frame:IsShown()) then
        Editor.Open("themes")
    elseif frame.Raise then
        frame:Raise()
    end
    local page = ui.pages.themes
    if page then LeaveTheme(page.themes) end -- before a Copy reads the theme, so a name being typed is in it
    local key = ns.Core.NewTheme(from, look)
    Editor.Show("themes")
    PickTheme(ui.pages.themes.themes, key)
    Refresh()
    return key
end

local function BuildPage(id)
    local page = CreateFrame("Frame", nil, ui.list)
    page:SetPoint("TOPLEFT")
    page:SetWidth(LIST_W)
    page.items, page.cards, page.rows, page.sliders = {}, {}, {}, {}
    local f = FRAMES[id] or TAB_BY_ID[id]
    if f.profiles then
        page.profiles = ProfilesPane(page)
        RefreshProfiles(page.profiles)
        page.items[#page.items + 1] = page.profiles
    end
    if f.themes then
        page.themes = ThemesPane(page)
        RefreshThemes(page.themes)
        page.items[#page.items + 1] = page.themes
    end
    page.places = {}
    -- Its on/off rows: after its cards and markers, or before them (rowsFirst: the cast bars', whose cards are their
    -- colours).
    local function AddRows()
        for _, row in ipairs(f.rows or {}) do
            local r = OptionRow(page, row)
            page.rows[row.key] = r
            page.items[#page.items + 1] = r
            if row.place then
                local p = Editor.PlaceRow(page, row.place)
                page.places[#page.places + 1] = p
                page.items[#page.items + 1] = p
            end
        end
    end
    if f.rowsFirst then AddRows() end
    for i, bar in ipairs(f.bars or {}) do
        page.cards[i] = Card(page, bar, f)
        page.items[#page.items + 1] = page.cards[i]
    end
    page.open = f.bars and f.bars[1] or nil
    page.pane = "colour"
    if f.mobs then
        page.mob = MobRow(page)
        page.items[#page.items + 1] = page.mob
    end
    page.choices, page.colors, page.markers = {}, {}, {}
    if f.subs then
        page.subBar = SubTabs(page, f.subs)
        page.items[#page.items + 1] = page.subBar
        page.sub = f.subs[1][1]
    end
    for _, marker in ipairs(f.markers or {}) do
        local m = MarkerCard(page, marker, f)
        page.markers[#page.markers + 1] = m
        page.items[#page.items + 1] = m
    end
    -- The first marker in use opens to begin with, as a frame's first bar does.
    page.openMarker = nil
    for _, m in ipairs(page.markers) do
        if not page.openMarker and m.Active() then page.openMarker = m.marker end
    end
    if not f.rowsFirst then AddRows() end
    for _, spec in ipairs(f.choices or {}) do
        local r = ChoiceRow(page, spec)
        page.choices[spec.key] = r
        page.items[#page.items + 1] = r
    end
    for _, spec in ipairs(f.colors or {}) do
        local r = ColorRow(page, spec)
        page.colors[spec.key] = r
        page.items[#page.items + 1] = r
    end
    for _, spec in ipairs(f.sliders or {}) do
        local r = SliderRow(page, spec)
        page.sliders[spec.key] = r
        page.items[#page.items + 1] = r
    end
    return page
end

--------------------------------------------------------------------------------
-- The screen: the examples, where the game puts them
--------------------------------------------------------------------------------

-- Each example: how to build it (Preview.lua), where it goes on the screen (from its top-left), and at what scale. Laid
-- out on one grid, measured on a screenshot of the editor and agreed on a mockup (canvas board F): a 20 px margin; the
-- player, target and focus along the top, the focus flush right; under them the pet (left edges with the player's),
-- the target of target (right edges with the focus's) and between them the cast bar and the Personal Resource Display,
-- evenly spaced; then the party
-- down the left, and beside it the nameplates on the party's top line with the raid frames under them.
local EXAMPLES = {
    -- 490 wide rather than 480, so the outlines round the player and the target are 20 px apart, as on the mockup.
    frames = { make = function(p) return ns.Preview.Create(p, nil, true) end, x = 21, y = 38, width = 490 },
    focus = { make = function(p) return ns.Preview.CreateSingle(p, "focus") end, x = 617, y = 38, scale = 0.8 },
    -- The pet and the target of target in their own art (120 x 49), the target of target's right edge with the focus's.
    pet = { make = function(p) return ns.Preview.CreateSingle(p, "pet") end, x = 21, y = 169 },
    tot = { make = function(p) return ns.Preview.CreateSingle(p, "tot") end, x = 683, y = 169 },
    -- The pet's right edge (145) to the target of target's left (679), with the cast bar between: the cast bar and the
    -- Personal Resource Display spaced evenly across it, about 45 apart (asked for: the cast bar looked cramped, seen in
    -- game).
    prd = { make = function(p) return ns.Preview.CreatePRD(p) end, x = 424, y = 186 },
    party = { make = function(p) return ns.Preview.CreateParty(p, "party", true) end, x = 21, y = 270 },
    plates = { make = function(p) return ns.Preview.CreatePlates(p) end, x = 242, y = 270 },
    raid = { make = function(p) return ns.Preview.CreateRaid(p) end, x = 233, y = 406 },
    -- The cast bar (208 x 23 with its text box) in the gap between the pet and the Personal Resource Display, about where
    -- Cast Bar Underneath puts it under the frames, a little smaller to clear both.
    cast = { make = function(p) return ns.Preview.CreateCast(p) end, x = 186, y = 194, scale = 0.9 },
}
-- Which example a frame is edited on, and each example's frames' place on the screen.
local EXAMPLE_OF = { player = "frames", target = "frames", focus = "focus", pet = "pet", tot = "tot", party = "party",
                     plates = "plates", prd = "prd", raid = "raid", cast = "cast" }
local SCREEN = { "player", "target", "tot", "pet", "focus", "party", "plates", "prd", "raid", "cast" }

local function Example(key)
    local e = ui.examples[key]
    if not e then
        local spec = EXAMPLES[key]
        e = spec.make(ui.stage)
        if spec.scale then e:SetScale(spec.scale) end
        if spec.width then e:SetWidth(spec.width) end
        local s = spec.scale or 1
        e:SetPoint("TOPLEFT", ui.stage, "TOPLEFT", spec.x / s, -spec.y / s)
        if e.SetScene and ui.scene then e:SetScene(ui.scene) end
        ui.examples[key] = e
    end
    return e
end

-- The frame a spot on the screen covers.
local function Region(id)
    if id == "player" or id == "target" then
        local e = ui.examples.frames
        return e and (id == "player" and e.player or e.target)
    end
    return ui.examples[EXAMPLE_OF[id]]
end

-- A spot on the screen to click: outlined in gold while edited, dimmed while its liquid is off, with its name above.
local function Hotspot(id)
    local h = CreateFrame("Button", nil, ui.stage)
    h:SetFrameLevel(ui.stage:GetFrameLevel() + 40)
    h.dim = h:CreateTexture(nil, "BACKGROUND")
    h.dim:SetAllPoints()
    h.dim:SetColorTexture(0, 0, 0, 0.55)
    local hl = h:CreateTexture(nil, "HIGHLIGHT")
    hl:SetAllPoints()
    hl:SetColorTexture(1, 0.82, 0, 0.07)
    -- Solid gold while edited; the others dashed (as in the mockup), faint, to show they can be clicked.
    h.edges = Outline(h, GOLD)
    h.dashes = {}
    h.tag = h:CreateTexture(nil, "ARTWORK")
    h.tag:SetColorTexture(0.05, 0.05, 0.07, 0.6)
    h.name = Font(h, "GameFontNormalSmall", "", "LEFT")
    h.name:SetPoint("BOTTOMLEFT", h, "TOPLEFT", 6, 3)
    h.tag:SetPoint("BOTTOMLEFT", h, "TOPLEFT", 0, 0)
    h.tag:SetHeight(16)
    h:SetScript("OnClick", function() Editor.Show(id) end)
    h.id = id
    return h
end

-- A dashed outline round a frame of w x h: dashes of solid colour along each edge, in h.dashes. Drawn again (a frame's
-- size changed), it reuses the textures it made before (h.dashPool).
local DASH, GAP = 6, 4
local function Dash(h, w, height)
    h.dashPool = h.dashPool or {}
    for _, t in ipairs(h.dashPool) do t:Hide() end
    h.dashes = {}
    local function Piece(x, y, dw, dh)
        local t = h.dashPool[#h.dashes + 1]
        if not t then
            t = h:CreateTexture(nil, "BORDER")
            t:SetColorTexture(0.78, 0.60, 0.29, 0.45)
            h.dashPool[#h.dashes + 1] = t
        end
        t:ClearAllPoints()
        t:SetPoint("TOPLEFT", x, -y)
        t:SetSize(dw, dh)
        t:Show()
        h.dashes[#h.dashes + 1] = t
    end
    for x = 0, w - 1, DASH + GAP do
        Piece(x, 0, math.min(DASH, w - x), 1)
        Piece(x, height - 1, math.min(DASH, w - x), 1)
    end
    for y = 0, height - 1, DASH + GAP do
        Piece(0, y, 1, math.min(DASH, height - y))
        Piece(w - 1, y, 1, math.min(DASH, height - y))
    end
end

-- How far a frame example's grown ring reaches past it (Preview.TallArt): left, top, right, bottom.
local function Overhang(r)
    local f = r.tall and r or r.target
    local over = f and f.tall and f.tall.over
    if not over then return 0, 0, 0, 0 end
    return over[1], over[2], over[3], over[4]
end

local function PlaceHotspots()
    for _, id in ipairs(SCREEN) do
        local h, r = ui.hots[id], Region(id)
        if r then
            -- Round the frame, and round its ring where a taller frame's has grown past it, in the screen's units (the
            -- example's own times its scale).
            local scale = r.GetScale and r:GetScale() or 1
            local l, t, rr, b = Overhang(r)
            l, t, rr, b = l * scale, t * scale, rr * scale, b * scale
            h:ClearAllPoints()
            h:SetPoint("TOPLEFT", r, "TOPLEFT", -4 - l, 4 + t)
            h:SetPoint("BOTTOMRIGHT", r, "BOTTOMRIGHT", 4 + rr, -4 - b)
            h:Show()
            -- Its size on the screen: the frame's at its example's scale, the ring's overhang and the margin.
            local w = math.floor(r:GetWidth() * scale + l + rr + 8)
            local height = math.floor(r:GetHeight() * scale + t + b + 8)
            if h.dashW ~= w or h.dashH ~= height then
                h.dashW, h.dashH = w, height
                Dash(h, w, height)
                -- Shown or not as the frame is edited or not (Refresh).
                local edited = tab == "frames" and current == id
                for _, t in ipairs(h.dashes) do t:SetShown(not edited) end
            end
        else
            h:Hide()
        end
    end
end

-- The player's and target's bar heights (playerHealthHeight...) on the frames' example, laid out again when they change,
-- and the outlines round them with it.
-- How much taller than the game's a frame's bars are asked to be ({ health, power }), by its sliders.
local function Taller(id)
    local sliders = FRAMES[id].sliders
    local out = {}
    for i, slider in ipairs(sliders) do out[i] = math.max(0, (tonumber(Get(slider.key)) or slider.base) - slider.base) end
    return out
end

local function ApplyHeights()
    local e = ui.examples.frames
    if not (e and e.SetTall) then return end
    local want = { player = Taller("player"), target = Taller("target") }
    local singles = { focus = Taller("focus"), pet = Taller("pet"), tot = Taller("tot"), party = Taller("party") }
    local parts = { want.player[1], want.player[2], want.target[1], want.target[2] }
    for _, id in ipairs({ "focus", "pet", "tot", "party" }) do
        parts[#parts + 1] = singles[id][1]
        parts[#parts + 1] = singles[id][2]
    end
    local castH = tonumber(Get("castBarHeight")) or 11
    parts[#parts + 1] = castH
    local applied = table.concat(parts, ",")
    if applied == ui.heights then return end
    ui.heights = applied
    if ui.examples.cast and ui.examples.cast.SetBarHeight then ui.examples.cast:SetBarHeight(castH) end
    -- The single frames (Preview.CreateSingle), each laid out as its real frame is.
    for id, tall in pairs(singles) do
        if ui.examples[id] and ui.examples[id].SetTall then ui.examples[id]:SetTall(tall) end
    end
    -- The party's stack, taller, is drawn smaller to keep within the screen's bottom edge.
    local party, spec = ui.examples.party, EXAMPLES.party
    if party then
        local room = (ui.stage:GetHeight() or (H - 62 - 50)) - spec.y - 8 -- the stage: the window less its bars
        local s = math.min(1, room / math.max(1, party:GetHeight()))
        party:SetScale(s)
        party:ClearAllPoints()
        party:SetPoint("TOPLEFT", ui.stage, "TOPLEFT", spec.x / s, -spec.y / s)
    end
    e:SetTall(want)
    -- The examples under them (the pet's, the Personal Resource Display's) move down as far as they grew.
    local extra = e:GetHeight() - 100
    for _, key in ipairs({ "pet", "prd" }) do
        local below, spec = ui.examples[key], EXAMPLES[key]
        if below then
            local s = spec.scale or 1
            below:ClearAllPoints()
            below:SetPoint("TOPLEFT", ui.stage, "TOPLEFT", spec.x / s, -(spec.y + extra) / s)
        end
    end
    PlaceHotspots()
end

--------------------------------------------------------------------------------
-- Showing and refreshing
--------------------------------------------------------------------------------

-- Places the inspector's rows, the open card's drawer in it, and sizes the scrolled list.
function Layout()
    local page = ui.pages[current]
    if not page then return end
    local y = 0
    for _, item in ipairs(page.items) do
        local shown = true
        if item == page.mob then shown = ns.Core[FRAMES[current].mobs]() end
        if item.row and item.row.shown then shown = item.row.shown() and true or false end
        -- On a tab of sub-tabs, only the picked one's.
        local sub = item.row and item.row.sub or item.marker and item.marker.sub
        if sub and sub ~= page.sub then shown = false end
        if shown then
            local height = item.height
            if item.marker then height = item.Height() end
            if item.bar then
                local open = page.open == item.bar and BarOn(item.bar)
                item.drawer:SetShown(open and true or false)
                height = 44
                if open then
                    local pane = (page.pane == "effects" and not item.bar.shared) and item.effects or item.colour
                    item.colour:SetShown(pane == item.colour)
                    item.effects:SetShown(pane == item.effects)
                    height = 44 + item.paneTop + pane.height + 4
                    item.drawer:SetHeight(height - 44)
                end
            end
            item:ClearAllPoints()
            item:SetPoint("TOPLEFT", 0, -y)
            item:SetPoint("TOPRIGHT", 0, -y)
            item:SetHeight(height)
            item:Show()
            y = y + height + 6
        else
            item:Hide()
        end
    end
    page:SetHeight(math.max(1, y))
    ui.list:SetHeight(math.max(1, y))
end

-- What a bar's card says it shows: its colour and its effects.
local function Summary(bar, f)
    if not BarOn(bar) then return "Off: the game's own bar" end
    if bar.shared then return ChoiceName(Get(bar.color), bar, f) end -- its effects are the first card's
    local own = ns.Core.db.effects and ns.Core.db.effects[bar.on]
    local fx = "global effects"
    if own then
        local off = {}
        for _, effect in ipairs(ns.Core.EFFECTS) do
            if not ns.Core.Effect(bar.on, effect) then off[#off + 1] = "no " .. EFFECT_LABELS[effect]:lower() end
        end
        for _, level in ipairs(ns.Core.EFFECT_LEVELS) do
            local v = ns.Core.EffectLevel(bar.on, level.key) * 100
            if math.abs(v - 100) > 0.5 then
                off[#off + 1] = EFFECT_SLIDER_TEXT[level.key].label:lower() .. " " .. math.floor(v + 0.5) .. "%"
            end
        end
        fx = "own effects" .. (#off > 0 and (": " .. table.concat(off, ", ")) or "")
    end
    return ChoiceName(Get(bar.color), bar, f) .. " · " .. fx
end

-- A colour tab's tiles as things are: the Yours group, the one picked outlined, and what is picked.
function RefreshColour(p, bar, f)
    CustomTiles(p)
    local choice = Get(bar.color)
    p.following = choice == "same"
    if p.follow then p.follow:SetChecked(p.following) end
    p.tileFrame:SetAlpha(p.following and 0.3 or 1)
    for key, t in pairs(p.tiles) do
        local picked = not p.following and choice == key
        t.picked = picked
        Recolor(t.edges, picked and GOLD or { 0, 0, 0 })
    end
    p.picked = p.following and ("Following: " .. ChoiceName(ns.Core.SameChoice(bar.frame, bar.kind) or "game", bar, f))
        or ChoiceName(choice, bar, f)
    -- Not over this pane's own "Trying" line while one of its tiles is under the mouse; another pane's (the editor's
    -- and the Edit Mode dialog's flyout can both be open) is no reason to leave this one's stale.
    if not Editor.trying or Editor.tryingPane ~= p then
        p.trying:SetText(p.picked)
        Muted(p.trying)
    end
end

local function RefreshCards(page, f)
    -- The cast bar's example plays the open card's kind of cast, so a colour tried shows on it at once; all in turn with
    -- none open, or with another frame's page shown (a review found it kept playing channels there).
    local castEx = ui.examples.cast
    if castEx then
        castEx:Follow(f == FRAMES.cast and page.open and BarOn(page.open) and page.open.kind or nil)
    end
    for _, c in ipairs(page.cards) do
        local bar = c.bar
        local on = BarOn(bar)
        local open = on and page.open == bar
        c.check:SetChecked(on)
        c.summary:SetText(Summary(bar, f))
        Paint(c.swatch, BarChoice(bar), bar.frame, bar.kind, bar)
        c.swatch:SetAlpha(on and 1 or 0.3)
        PaneEdge(c, open and GOLD or PANE_EDGE)
        for name, t in pairs(c.tabs) do t:SetPicked(name == page.pane) end
        RefreshColour(c.colour, bar, f)
        -- Effects.
        local e = c.effects
        local own = ns.Core.db.effects and ns.Core.db.effects[bar.on] ~= nil
        e.global:SetChecked(not own)
        for effect, box in pairs(e.fx) do
            box:SetChecked(ns.Core.Effect(bar.on, effect) and true or false)
            box:SetEnabled(own)
            box.label:SetAlpha(own and 1 or 0.45)
        end
        for _, r in ipairs(e.levels) do
            r.Refresh()
            r.SetUsable(own)
        end
    end
    for _, m in ipairs(page.markers or {}) do m.Refresh() end
    if page.subBar then
        for id, chip in pairs(page.subBar.chips) do chip:SetPicked(id == page.sub) end
    end
end

function Refresh()
    if not (frame and frame:IsShown()) then return end
    -- The tabs, and the screen: who is edited, who is off.
    for id, t in pairs(ui.tabs) do t:SetPicked(id == tab) end
    for _, id in ipairs(SCREEN) do
        local h = ui.hots[id]
        local edited = tab == "frames" and current == id
        for _, t in ipairs(h.edges) do t:SetShown(edited) end
        for _, t in ipairs(h.dashes) do t:SetShown(not edited) end
        h.name:SetText(FRAMES[id].label)
        if edited then h.name:SetTextColor(GOLD[1], GOLD[2], GOLD[3]) else h.name:SetTextColor(1, 1, 1) end
        h.tag:SetWidth(h.name:GetStringWidth() + 12)
        h.off = not FrameOn(FRAMES[id])
        h.dim:SetShown(h.off)
    end

    local page = ui.pages[current]
    local f = FRAMES[current] or TAB_BY_ID[current]
    if page.cards then RefreshCards(page, f) end
    if page.mob then
        for key, chip in pairs(page.mob.chips) do chip:SetPicked(Get("mobClassColor") == key) end
    end
    for key, r in pairs(page.rows) do r.check:SetChecked(Get(key) and true or false) end
    for _, r in ipairs(page.places or {}) do r.box.Refresh() end
    for _, r in pairs(page.choices) do r.Refresh() end
    for _, r in pairs(page.colors) do r.Refresh() end
    for _, r in pairs(page.sliders or {}) do r.Refresh() end
    if page.profiles then RefreshProfiles(page.profiles) end
    if page.themes then RefreshThemes(page.themes) end
    ApplyHeights()
    Layout()
end
-- A frame's bar's Colour tab (id: "player"...; i: its bar), the editor's own, in a frame of another's: the Edit Mode
-- dialog's (EditModePanel.lua). The pane, with Refresh; its height is pane.height.
function Editor.ColourPane(parent, id, i)
    local f = FRAMES[id]
    local bar = f.bars[i]
    local p = ColourPane(parent, bar, f)
    function p.Refresh() RefreshColour(p, bar, f) end
    return p
end

-- With the Edit Mode dialog's options (EditModePanel.lua), which can be open beside the editor.
Editor.Refresh = function()
    Refresh()
    if ns.EditMode then ns.EditMode.Refresh() end
end

-- The examples show the threat colours (each enemy plate one of the three, the target Safe) only while the Combat tab
-- is open, where they are set; elsewhere they show the colours picked and tried (Bars.threat.Color).
function Editor.ThreatDemo(on)
    on = on and true or false
    if ns.Bars.threat.demo == on then return end
    ns.Bars.threat.demo = on
    if ThreatOn() then ns.Bars.ApplyPreviewColors() end
end

-- Which examples play at full speed: the one being edited, or the frames' for the other tabs.
local function Activate(key)
    for k, e in pairs(ui.examples) do ns.Preview.SetActive(e, k == key) end
end

-- Edits a frame ("player", "party"...) or opens a tab ("effects", "combat", "addons").
function Editor.Show(id)
    local sub = ALIAS_SUB[id]
    id = ALIASES[id] or id
    if not FRAMES[id] and not (TAB_BY_ID[id] and id ~= "frames") then id = "player" end
    ns.Core.Try(nil)
    Editor.trying, Editor.tryingPane = nil, nil
    current = id
    tab = FRAMES[id] and "frames" or id
    if FRAMES[id] then ui.lastFrame = id end
    Activate(FRAMES[id] and EXAMPLE_OF[id] or "frames")
    if not ui.pages[id] then ui.pages[id] = BuildPage(id) end
    if sub and ui.pages[id].sub then ui.pages[id].sub = sub end
    Editor.ThreatDemo(id == "combat" and ui.pages[id].sub == "threat")
    for k, page in pairs(ui.pages) do page:SetShown(k == id) end
    local f = FRAMES[id] or TAB_BY_ID[id]
    ui.kicker:SetText(FRAMES[id] and "EDITING" or "")
    ui.title:SetText(f.label)
    ui.desc:SetText(f.desc or "")
    -- The Profiles and Themes tabs have no settings of their own to put back.
    ui.defaults:SetShown(not f.profiles and not f.themes)
    -- Delete's second click is asked for again after going elsewhere (a review found it armed for good).
    if ui.pages.themes and id ~= "themes" then ui.pages.themes.themes.confirm = nil end
    ui.scroll:SetVerticalScroll(0)
    Refresh()
end

-- The shown frame's or tab's settings back to their defaults; a frame's bars follow the global effects again.
-- On a tab of sub-tabs, only the sub-tab shown.
local function Defaults()
    local defaults = ns.Core.Defaults()
    local f = FRAMES[current] or TAB_BY_ID[current]
    for _, key in ipairs(Keys(f, ui.pages[current] and ui.pages[current].sub)) do
        if Get(key) ~= defaults[key] then ns.Core.SetSetting(key, defaults[key]) end
    end
    for _, bar in ipairs(f.bars or {}) do ns.Core.ClearEffects(bar.on) end
    Refresh()
end

-- Plays a scene on every example that has scenes.
local function PlayScene(name)
    ui.scene = name
    for _, e in pairs(ui.examples) do
        if e.SetScene then e:SetScene(name) end
    end
    for n, chip in pairs(ui.scenes) do chip:SetPicked(n == name) end
end

--------------------------------------------------------------------------------
-- The window
--------------------------------------------------------------------------------

-- The game's own window, as the setup's (Wizard.lua): metal border, dark background, gold title.
local function Window()
    local ok, f = pcall(CreateFrame, "Frame", "SmoothAnimatedBarsEditor", UIParent, "ButtonFrameTemplate")
    if not ok then
        f = CreateFrame("Frame", "SmoothAnimatedBarsEditor", UIParent)
        Shade(f, 0.96):SetColorTexture(0.06, 0.06, 0.08, 0.96)
        Outline(f, EDGE)
        local close = Button(f, "Close", 80, function() f:Hide() end)
        close:SetPoint("TOPRIGHT", -8, -8)
        return f
    end
    if ButtonFrameTemplate_HidePortrait then ButtonFrameTemplate_HidePortrait(f) end
    if ButtonFrameTemplate_HideButtonBar then ButtonFrameTemplate_HideButtonBar(f) end
    if f.Inset then f.Inset:Hide() end
    if f.Bg then
        f.Bg:SetPoint("TOPLEFT", 6, -21)
        if f.TopTileStreaks then f.TopTileStreaks:SetPoint("TOPLEFT", 6, -21) end
    end
    return f
end

local function Build()
    frame = Window()
    frame:SetSize(W, H)
    frame:SetPoint("CENTER")
    frame:SetFrameStrata("DIALOG")
    frame:SetToplevel(true)
    frame:SetClampedToScreen(true)
    frame:EnableMouse(true)
    frame:SetMovable(true)
    frame:RegisterForDrag("LeftButton")
    frame:SetScript("OnDragStart", frame.StartMoving)
    frame:SetScript("OnDragStop", frame.StopMovingOrSizing)
    frame:Hide()
    -- Escape closes it like the game's windows; a colour being tried goes with it.
    table.insert(UISpecialFrames, "SmoothAnimatedBarsEditor")
    frame:SetScript("OnHide", function()
        ns.Core.Try(nil)
        Editor.ThreatDemo(false)
    end)
    frame:SetScript("OnShow", function() ns.Bars.WakePreviews() end)
    if frame.SetTitle then
        frame:SetTitle("Smooth Animated Bars")
    elseif frame.TitleText then
        frame.TitleText:SetText("Smooth Animated Bars")
    end
    ui = { tabs = {}, pages = {}, examples = {}, hots = {}, scenes = {}, scene = "fight" }

    -- The tabs along the top, with the setup and the changelog on the right.
    local x = 14
    for _, t in ipairs(TABS) do
        local chip = Tab(frame, 104, t.label, function()
            if t.id == "frames" then
                Editor.Show(FRAMES[current] and current or ui.lastFrame or "player")
            else
                Editor.Show(t.id)
            end
        end)
        chip:SetPoint("TOPLEFT", x, -28)
        ui.tabs[t.id] = chip
        x = x + 108
    end
    ui.whatsNew = Button(frame, "What's New", 100, function() ns.WhatsNew.Open() end)
    ui.whatsNew:SetPoint("TOPRIGHT", -14, -31)
    ui.setup = Button(frame, "Run Setup", 100, function()
        frame:Hide()
        ns.Wizard.Open()
    end)
    ui.setup:SetPoint("RIGHT", ui.whatsNew, "LEFT", -6, 0)

    -- The screen, its frames, and the scenes under it.
    ui.stage = CreateFrame("Frame", nil, frame)
    ui.stage:SetPoint("TOPLEFT", 12, -62)
    ui.stage:SetPoint("BOTTOMLEFT", 12, 50)
    ui.stage:SetWidth(STAGE_W)
    ui.stage:SetClipsChildren(true)
    -- A dusky blue backdrop, lighter toward the top, as behind the frames in game.
    local backdrop = ui.stage:CreateTexture(nil, "BACKGROUND")
    backdrop:SetAllPoints()
    backdrop:SetColorTexture(1, 1, 1, 1)
    if CreateColor and backdrop.SetGradient then
        backdrop:SetGradient("VERTICAL", CreateColor(0.06, 0.07, 0.10, 1), CreateColor(0.16, 0.19, 0.26, 1))
    else
        backdrop:SetColorTexture(0.10, 0.12, 0.16, 1)
    end
    -- Its border, as Road to Sixty frames its views: a frame of its own over the examples (which keep a 20 px margin),
    -- on the screen's edges so it lines up with the inspector's.
    ui.stageEdge = Pane(frame)
    ui.stageEdge:SetAllPoints(ui.stage)
    ui.stageEdge:SetFrameLevel(ui.stage:GetFrameLevel() + 60)
    Muted(Font(ui.stage, "GameFontHighlightSmall", "Click a frame to change it.", "RIGHT")):SetPoint("TOPRIGHT", -8, -6)
    for key in pairs(EXAMPLES) do Example(key) end
    for _, id in ipairs(SCREEN) do ui.hots[id] = Hotspot(id) end
    PlaceHotspots()

    local play = Muted(Font(frame, "GameFontNormalSmall", "PLAY", "LEFT"))
    play:SetPoint("BOTTOMLEFT", 16, 24)
    local last
    for _, name in ipairs(ns.Preview.SCENES) do
        local chip = Tab(frame, 90, SCENE_LABELS[name] or name, function() PlayScene(name) end)
        if last then chip:SetPoint("LEFT", last, "RIGHT", 4, 0) else chip:SetPoint("LEFT", play, "RIGHT", 10, 0) end
        ui.scenes[name] = chip
        last = chip
    end
    Muted(Font(frame, "GameFontHighlightSmall", "on every frame at once", "LEFT")):SetPoint("LEFT", last, "RIGHT", 10, 0)
    ui.scenes.fight:SetPicked(true)

    -- The inspector.
    local side = Pane(frame, 0.6)
    side:SetPoint("TOPRIGHT", -12, -62)
    side:SetPoint("BOTTOMRIGHT", -12, 50)
    side:SetWidth(INSPECT_W)
    ui.side = side
    ui.kicker = Muted(Font(side, "GameFontNormalSmall", "", "LEFT"))
    ui.kicker:SetPoint("TOPLEFT", 10, -10)
    ui.title = Font(side, "GameFontNormalLarge", "", "LEFT")
    ui.title:SetPoint("TOPLEFT", 10, -24)
    ui.desc = Muted(Font(side, "GameFontHighlightSmall", "", "LEFT"))
    ui.desc:SetPoint("TOPLEFT", ui.title, "BOTTOMLEFT", 0, -5)
    ui.desc:SetWidth(INSPECT_W - 20)
    ui.desc:SetWordWrap(true)
    ui.scroll = CreateFrame("ScrollFrame", nil, side)
    ui.scroll:SetPoint("TOPLEFT", ui.desc, "BOTTOMLEFT", 0, -10)
    ui.scroll:SetPoint("BOTTOMRIGHT", -24, 8)
    ui.list = CreateFrame("Frame", nil, ui.scroll)
    ui.list:SetSize(LIST_W, 1)
    ui.scroll:SetScrollChild(ui.list)
    if ScrollUtil and ScrollUtil.InitScrollFrameWithScrollBar then
        local bar = CreateFrame("EventFrame", nil, side, "MinimalScrollBar")
        -- Hidden while there is nothing to scroll (ScrollBarMixin, Forever's Blizzard_SharedXML), as on most tabs.
        if bar.SetHideIfUnscrollable then bar:SetHideIfUnscrollable(true) end
        ScrollUtil.InitScrollFrameWithScrollBar(ui.scroll, bar)
        bar:SetPoint("TOPLEFT", ui.scroll, "TOPRIGHT", 6, -2)
        bar:SetPoint("BOTTOMLEFT", ui.scroll, "BOTTOMRIGHT", 6, 2)
    else
        ui.scroll:EnableMouseWheel(true)
        ui.scroll:SetScript("OnMouseWheel", function(self, delta)
            local offset = self:GetVerticalScroll() - delta * 40
            self:SetVerticalScroll(math.max(0, math.min(self:GetVerticalScrollRange(), offset)))
        end)
    end

    ui.close = Button(frame, "Close", 100, function() frame:Hide() end)
    ui.close:SetPoint("BOTTOMRIGHT", -14, 16)
    ui.defaults = Button(frame, "Defaults", 100, Defaults)
    ui.defaults:SetPoint("RIGHT", ui.close, "LEFT", -8, 0)
    -- The credit, as Road to Sixty's: in the bottom bar's free middle, beside the buttons; a click copies the link.
    ui.credit = ns.Core.CreditButton(frame, "GameFontDisableSmall", "Made by Hotdoghands  \194\183  patreon.com/Hotdoghands")
    ui.credit:SetPoint("RIGHT", ui.defaults, "LEFT", -16, 0)
end

-- Opens the editor at a frame ("player", "party"...) or a tab ("effects", "combat", "addons"), else where it was left.
-- Nothing in it is protected, so it opens in combat too.
function Editor.Open(section)
    if not frame then Build() end
    local scale = math.min(1, (UIParent:GetHeight() - 40) / H, (UIParent:GetWidth() - 40) / W)
    frame:SetScale(scale)
    frame:Show()
    -- Over the Edit Mode dialog and its flyout of ours when opened from there (More Options, the + tile).
    if frame.Raise then frame:Raise() end
    Editor.Show(section or current or "player")
    return true
end

function Editor.Close()
    if frame then frame:Hide() end
end

-- A frame's spec ("player"...): its bars and sliders, for the Edit Mode dialog's options (EditModePanel.lua).
function Editor.Frame(id)
    return FRAMES[id]
end

-- For the tests: the window, its controls and what is shown; every setting the editor has a control for; the frames
-- and tabs it can show.
function Editor.State()
    return { frame = frame, ui = ui, section = current, tab = tab }
end

function Editor.Keys()
    local keys, seen = {}, {}
    local function Add(f)
        for _, key in ipairs(Keys(f)) do
            if not seen[key] then
                seen[key] = true
                keys[#keys + 1] = key
            end
        end
    end
    for _, f in pairs(FRAMES) do Add(f) end
    for _, t in ipairs(TABS) do Add(t) end
    return keys
end

function Editor.Sections()
    local ids = {}
    for _, id in ipairs({ "player", "target", "focus", "pet", "tot", "party", "raid", "prd", "plates", "cast" }) do
        ids[#ids + 1] = id
    end
    for _, t in ipairs(TABS) do
        if t.id ~= "frames" then ids[#ids + 1] = t.id end
    end
    return ids
end
