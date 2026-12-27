-- EllesmereUI (CurseForge, by Ellesmere): a suite whose Unit Frames, Raid & Party Frames and Nameplates modules replace
-- the game's. Read from 10.2.5, not copied (all rights reserved); agent.md has what was found there.
--
-- It paints on the bars' own frame level (their dark background, a dispel's colour on unit frames, tints, the mouseover
-- highlight) and one above it (shields, heal absorbs, a dispel's colour on party frames), so the liquid is layered: at
-- the bar's level, between its background and the rest (Bars.lua, External.Square).
-- Unit frames: global buttons (EllesmereUIUnitFrames_Player...), each with its bars in .Health and .Power. In its stock
-- styles (Blizzard, Classic, WoW Forever) a bar can carry a rounded mask, which cuts the liquid as well.
-- Party frames: its header's buttons, their bars in the module's own table for each button (GetFFD).
-- Nameplates: its enemy plates by unit token, each with .health, their texts on frames far above. Not its friends': their
-- health percentage is a text on the bar itself, which the liquid would cover.
-- The bars keep the colours it gives them while our colour for the frame is Game Colour.

local _, ns = ...
local A = ns.Adaptors

local NAME = "EllesmereUI"
local OPTIONS = { theme = "settings", layered = true, name = NAME }
-- Its frame's name, the unit it starts on, and our frame it stands for.
local FRAMES = {
    { "EllesmereUIUnitFrames_Player", "player", "player" },
    { "EllesmereUIUnitFrames_Target", "target", "target" },
    { "EllesmereUIUnitFrames_Focus", "focus", "focus" },
    { "EllesmereUIUnitFrames_Pet", "pet", "pet" },
    { "EllesmereUIUnitFrames_TargetTarget", "targettarget", "tot" },
    { "EllesmereUIUnitFrames_FocusTarget", "focustarget", "tot" },
}

-- A module's own table, which its options file reads it through too.
local function Module(name)
    return A.Table(A.Table(rawget(_G, "EllesmereUI"), "_ModuleNS"), name)
end

-- A stock style's rounded mask on a bar, or nil; a small frame drawn mirrored has it off.
local function MaskOf(frame, bar)
    local mask = not frame._blizzMirror and bar._blizzMask
    if type(mask) == "table" and mask.GetObjectType and mask:GetObjectType() == "MaskTexture" then return mask end
end

local masked = {} -- bar -> its options with its mask, made once
local function OptionsFor(frame, bar)
    local mask = MaskOf(frame, bar)
    if not mask then return OPTIONS end
    if not masked[bar] then masked[bar] = { theme = "settings", layered = true, name = NAME, mask = mask } end
    return masked[bar]
end

local function LookFrames(self)
    for _, f in ipairs(FRAMES) do
        local frame = rawget(_G, f[1])
        if type(frame) == "table" then
            -- The unit it shows now: the vehicle in one, "player" on its previews.
            local unit = A.Unit(frame._euiUnit) or f[2]
            local health, power = A.Bar(frame, "Health"), A.Bar(frame, "Power")
            if health then A.Hand(self, health, unit, "health", f[3], OptionsFor(frame, health)) end
            if power then A.Hand(self, power, unit, "power", f[3], OptionsFor(frame, power)) end
        end
    end
end

local function LookParty(self)
    local module = Module("EllesmereUIRaidFrames")
    local buttons = A.Table(module, "_partyAllButtons")
    local dataOf = module and module.GetFFD
    if not (buttons and type(dataOf) == "function") then return end
    for _, button in ipairs(buttons) do
        -- One showing nobody is left as it was: the header gives it a member again, or none.
        local unit = button.GetAttribute and A.Shown(button) and A.Unit(button:GetAttribute("unit"))
        local data = unit and A.Table({ dataOf(button) }, 1)
        if data then
            local health, power = A.Bar(data, "health"), A.Bar(data, "power")
            if health then A.Hand(self, health, unit, "health", "party", OPTIONS) end
            if power and A.Shown(power) then A.Hand(self, power, unit, "power", "party", OPTIONS) end
        end
    end
end

local function LookPlates(self)
    for token, plate in pairs(A.Table(A.Table(_G, "EllesmereNameplates_NS"), "plates") or {}) do
        local health, unit = A.Bar(plate, "health"), A.Unit(token)
        if health and unit then A.Hand(self, health, unit, "health", "plate", OPTIONS) end
    end
end

-- A plate shows a mob from the moment it is added; the look each second would leave a new one plain until then.
local function WatchPlates(self)
    if self.watch or not A.Table(_G, "EllesmereNameplates_NS") then return end
    self.watch = CreateFrame("Frame")
    self.watch:RegisterEvent("NAME_PLATE_UNIT_ADDED")
    self.watch:SetScript("OnEvent", ns.Timed("adaptors: nameplates", function()
        if self.looking then return end
        self.looking = true
        C_Timer.After(0, function() -- after its own handler, which may run after this one
            self.looking = nil
            A.Try(self, LookPlates)
        end)
    end))
end

A.Register({ addons = { "EllesmereUIUnitFrames", "EllesmereUIRaidFrames", "EllesmereUINameplates" }, name = NAME,
             Look = function(self) -- each on its own: one that fails leaves the others going
                 A.Try(self, LookFrames)
                 A.Try(self, LookParty)
                 A.Try(self, WatchPlates)
                 A.Try(self, LookPlates)
             end })
