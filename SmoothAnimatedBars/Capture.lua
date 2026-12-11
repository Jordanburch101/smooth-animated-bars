-- For the gallery, not for players: /sab capture photographs Forever's unit frame art, which lives in
-- the game's data files where tools/harness/gallery.py cannot read it.
--
-- Each piece of the art (built by Preview.lua, so placed exactly as on the preview frames) gets a cell
-- of its own in a grid over the whole screen, which is screenshotted on black and then on white. From
-- the two, tools/capture_art.py works out every pixel's colour and transparency and cuts out the
-- cells. Two red squares mark the grid so the tool can find it at any resolution and UI scale. Bar
-- masks are photographed as a white fill cut by the mask. The screenshot format is switched to TGA
-- (lossless) for the two shots and put back afterwards.
--
-- /sab capture plates does the same for the Classic style nameplate (Blizzard_NamePlateUnitFrame.lua, forever
-- branch): its border, the bottom half of Interface\Tooltips\Nameplate-Border, 128 x 16 with the level box on the
-- right, and its bar fill, on a grid of its own drawn much larger, so the cut-out is sharp. Game files by path are
-- used here only, for the gallery, never in what players see. The source leaves the bar's place inside the border
-- to the plate's container, so a real plate (the target's, if it has one up) is measured too and saved as
-- SmoothAnimatedBarsDB.plateArt for capture_art.py --plates.
--
-- /sab capture party does the same for the party member frame (Mainline PartyFrameTemplates.xml), built by Preview.lua
-- as the setup's party step shows it: its art, its health and power masks, and the four class portraits the gallery's
-- party uses, each in a cell the frame's size (120 x 53), on a grid of its own drawn large, for capture_art.py --party.
--
-- /sab capture raid does the same for the raid-style frame's atlases (RAID_CELLS below), for capture_art.py --raid.
--
-- /sab capture cast does the same for the player's cast bar (Mainline/CastingBarFrame.xml, CAST_CELLS below): its text
-- box, background, border and spark at the 208 x 11 bar's sizes, and the game's own fills (a cast, a channel, an
-- interrupt, a finished cast, a craft) to match the cast bar's themes against, for capture_art.py --cast.

local _, ns = ...

local Capture = {}
ns.Capture = Capture

local CELL_W, CELL_H, STEP_X, STEP_Y = 232, 100, 252, 120 -- a frame, and the grid's pitch
local GRID_W, GRID_H = 1030, 420                           -- room the grid needs, in its own units
local MARKS = { 8, 1008 }                                  -- red squares' left edges, 6 wide, 8 down
local SETTLE, FADE = 0.5, 4 -- seconds before the first shot, and before the second, so the game's
                            -- "screen captured" notice has gone

-- Cells in grid order (four to a row): file name, frame, piece.
local CELLS = {
    { "player-art", "player", "art" }, { "player-portrait", "player", "portrait" },
    { "player-circle", "player", "circle" }, { "player-health-mask", "player", "health" },
    { "player-power-mask", "player", "power" }, { "target-art", "target", "art" },
    { "target-portrait", "target", "portrait" }, { "target-circle", "target", "circle" },
    { "target-banner", "target", "banner" }, { "target-health-mask", "target", "health" },
    { "target-power-mask", "target", "power" }, { "target-killicon", "target", "killicon" },
}
Capture.CELLS = CELLS

-- The plate grid: in its own units, scaled to fill the screen; marks as above, 280 apart. Cells: file name, left, top,
-- width, height, and a texture file with its coordinates or an atlas. The first row is the Classic style; the second
-- the other styles' background and fill (UI-HUD-CoolDownManager-Bar), which the game stretches around a bar, so they
-- are drawn at a 128 x 10 bar's size: the background 2 left, 3 up, 6 right and 6 down of it. Then Forever's own pieces
-- (Camelot/Blizzard_NamePlateLevelFrame.xml and Camelot/Blizzard_NamePlateConstants.lua): the level box, its outline
-- on the target, the skull for a mob far above the player, the target's yellow glow around the bar, and the darkening
-- every plate but the target's gets.
local PLATE_GRID_W, PLATE_GRID_H = 300, 145
local PLATE_MARKS = { 8, 288 }
local PLATE_CELLS = {
    { "plate-border", 20, 40, 128, 16, file = "Interface\\Tooltips\\Nameplate-Border", coords = { 0, 1, 0.5, 1 } },
    { "plate-fill", 160, 43, 128, 10, file = "Interface\\TargetingFrame\\UI-TargetingFrame-BarFill" },
    { "plate-modern-bg", 20, 66, 136, 19, atlas = "UI-HUD-CoolDownManager-Bar-BG" },
    { "plate-modern-fill", 160, 69, 128, 10, atlas = "UI-HUD-CoolDownManager-Bar" },
    { "plate-level", 20, 92, 28, 25, atlas = "ui-hud-nameplates-levelindicator" },
    { "plate-level-selected", 60, 92, 34, 32, atlas = "ui-hud-nameplates-levelindicator-rectangle-selected" },
    { "plate-level-skull", 105, 92, 18, 18, atlas = "ui-hud-nameplates-levelindicator-skull" },
    { "plate-selected", 140, 92, 139, 19, atlas = "UI-HUD-CoolDownManager-Selected-yellow" },
    { "plate-deselected", 20, 130, 128, 10, atlas = "ui-hud-nameplates-deselected-overlay" },
}
Capture.PLATE_CELLS = PLATE_CELLS

-- The party grid: four cells to a row, each a member frame's 120 x 53, 140 and 70 apart, from (20, 40); marks as above,
-- 540 apart. Cells: file name, then what goes in it: the art, a bar's mask, or a class's portrait.
local PARTY_GRID_W, PARTY_GRID_H = 580, 190
local PARTY_MARKS = { 8, 548 }
local PARTY_CELL_W, PARTY_CELL_H, PARTY_STEP_X, PARTY_STEP_Y = 120, 53, 140, 70
local PARTY_CELLS = {
    { "party-art", "art" }, { "party-health-mask", "health" }, { "party-power-mask", "power" },
    { "party-portrait-warrior", "WARRIOR" }, { "party-portrait-priest", "PRIEST" }, { "party-portrait-mage", "MAGE" },
    { "party-portrait-rogue", "ROGUE" },
}
Capture.PARTY_CELLS = PARTY_CELLS

-- The raid grid (/sab capture raid): the raid-style frame's art (Blizzard_UnitFrame/Shared/CompactUnitFrame.xml and
-- CompactRaidGroup.xml), all atlases, each at the size it takes on a 98 x 44 frame with its power bar: the frame's
-- background (tinted as CompactUnitFrame_UpdateHealthColor tints it), the target's highlight, the power bar's
-- background (96 x 8), and a group's border, which runs from 2 outside its first member to 2 right and 3 below its fifth
-- (CompactRaidGroup.lua, SetupBorderFrameAnchor). Same cells as PLATE_CELLS; marks 450 apart.
local RAID_GRID_W, RAID_GRID_H = 470, 280
local RAID_MARKS = { 8, 458 }
local RAID_CELLS = {
    { "raid-bg", 20, 40, 98, 44, atlas = "raidframe-hp-bg-white", tint = "COMPACT_UNIT_FRAME_FRIENDLY_HEALTH_COLOR_BG" },
    { "raid-selected", 130, 40, 98, 44, atlas = "RaidFrame-TargetFrame" },
    { "raid-power-bg", 240, 40, 96, 8, atlas = "_RaidFrame-Resource-Background" },
    { "raid-group", 350, 40, 102, 225, atlas = "options_frame_child" },
}
Capture.RAID_CELLS = RAID_CELLS

-- The cast bar's grid: each piece at its size round the 208 x 11 bar (the background 1 out each way, the border 2, the
-- text box the bar's width and 12 below it).
local CAST_GRID_W, CAST_GRID_H = 480, 170
local CAST_MARKS = { 8, 468 }
local CAST_CELLS = {
    { "cast-textbox", 20, 40, 208, 23, atlas = "ui-castingbar-textbox" },
    { "cast-bg", 250, 40, 210, 13, atlas = "ui-castingbar-background" },
    { "cast-border", 20, 80, 212, 15, atlas = "ui-castingbar-frame" },
    { "cast-spark", 250, 78, 8, 20, atlas = "ui-castingbar-pip" },
    { "cast-fill", 20, 110, 208, 11, atlas = "ui-castingbar-filling-standard" },
    { "cast-fill-channel", 250, 110, 208, 11, atlas = "ui-castingbar-filling-channel" },
    { "cast-fill-interrupted", 20, 135, 208, 11, atlas = "ui-castingbar-interrupted" },
    { "cast-fill-full", 250, 135, 208, 11, atlas = "ui-castingbar-full-standard" },
    { "cast-fill-craft", 20, 155, 208, 11, atlas = "ui-castingbar-filling-applyingcrafting" },
}
Capture.CAST_CELLS = CAST_CELLS

-- One piece of the party frame in its cell, placed as on the preview's member frames.
local function PartyPiece(cell, piece)
    local P = ns.Preview
    if piece == "art" then
        P.PartyArt(cell)
    elseif piece == "health" or piece == "power" then
        local spec = P.PARTY[piece]
        local fill = cell:CreateTexture(nil, "ARTWORK")
        fill:SetAllPoints()
        fill:SetColorTexture(1, 1, 1, 1)
        local mask = cell:CreateMaskTexture()
        if P.PlaceMask(mask, spec, cell, spec.x, spec.y) then fill:AddMaskTexture(mask) else fill:Hide() end
    else
        P.PartyPortrait(cell, piece)
    end
end

local grid, bg, step, oldFormat
local grids, mode = {}, nil

local function Piece(cell, which, piece)
    local P = ns.Preview
    if piece == "art" then
        P.Art(cell, which)
    elseif piece == "portrait" then
        P.Portrait(cell, which)
    elseif piece == "circle" then
        P.Circle(cell, which)
    elseif piece == "banner" then
        P.Banner(cell):SetVertexColor(1, 1, 1) -- untinted; the gallery tints it
    elseif piece == "killicon" then
        -- The DoT marker's kill icon, centred on the target's portrait as Marker.lua puts it.
        local p = P.LAYOUT.target.portrait
        local icon = cell:CreateTexture(nil, "OVERLAY")
        if ns.Marker.KillIcon(icon) then
            icon:SetPoint("CENTER", cell, "TOPRIGHT", p.x - p.size / 2, p.y - p.size / 2)
        else
            icon:Hide()
        end
    else
        -- A bar's mask: a white fill over the whole cell, cut by the mask where the game puts it.
        local spec = P.LAYOUT[which][piece]
        local fill = cell:CreateTexture(nil, "ARTWORK")
        fill:SetAllPoints()
        fill:SetColorTexture(1, 1, 1, 1)
        local mask = cell:CreateMaskTexture()
        if P.PlaceMask(mask, spec, cell, spec.x, spec.y) then fill:AddMaskTexture(mask) else fill:Hide() end
    end
end

local GRID_NAMES = { frames = "SmoothAnimatedBarsCapture", plates = "SmoothAnimatedBarsCapturePlates",
                     party = "SmoothAnimatedBarsCaptureParty", raid = "SmoothAnimatedBarsCaptureRaid",
                     cast = "SmoothAnimatedBarsCaptureCast" }

-- A colour the game keeps in a global (a ColorMixin), as r, g, b; nil when it has none.
local function GlobalColor(name)
    local c = rawget(_G, name)
    if type(c) == "table" and c.GetRGB then return c:GetRGB() end
end

local function Build(which)
    local plates, party, raid, cast = which == "plates", which == "party", which == "raid", which == "cast"
    local gridW = plates and PLATE_GRID_W or party and PARTY_GRID_W or raid and RAID_GRID_W or cast and CAST_GRID_W
        or GRID_W
    local gridH = plates and PLATE_GRID_H or party and PARTY_GRID_H or raid and RAID_GRID_H or cast and CAST_GRID_H
        or GRID_H
    grid = CreateFrame("Frame", GRID_NAMES[which], UIParent)
    grid:SetFrameStrata("FULLSCREEN_DIALOG")
    grid:EnableMouse(true)
    local scale = 0.98 * math.min(UIParent:GetWidth() / gridW, UIParent:GetHeight() / gridH)
    grid:SetScale(scale)
    grid:SetPoint("TOPLEFT", UIParent, "TOPLEFT", 0, 0)
    grid:SetSize(UIParent:GetWidth() / scale, UIParent:GetHeight() / scale)
    bg = grid:CreateTexture(nil, "BACKGROUND", nil, -8)
    bg:SetAllPoints()
    grids[which] = { grid = grid, bg = bg }
    for _, x in ipairs(plates and PLATE_MARKS or party and PARTY_MARKS or raid and RAID_MARKS or cast and CAST_MARKS
                       or MARKS) do
        local mark = grid:CreateTexture(nil, "OVERLAY", nil, 7)
        mark:SetColorTexture(1, 0, 0, 1)
        mark:SetSize(6, 6)
        mark:SetPoint("TOPLEFT", x, -8)
    end
    if party then
        for i, c in ipairs(PARTY_CELLS) do
            local cell = CreateFrame("Frame", nil, grid)
            cell:SetSize(PARTY_CELL_W, PARTY_CELL_H)
            cell:SetPoint("TOPLEFT", 20 + (i - 1) % 4 * PARTY_STEP_X, -(40 + math.floor((i - 1) / 4) * PARTY_STEP_Y))
            PartyPiece(cell, c[2])
        end
    elseif plates or raid or cast then
        for _, c in ipairs(plates and PLATE_CELLS or raid and RAID_CELLS or CAST_CELLS) do
            local t = grid:CreateTexture(nil, "ARTWORK")
            if c.atlas then
                if not t:SetAtlas(c.atlas) then t:Hide() end
                if c.tint and GlobalColor(c.tint) then t:SetVertexColor(GlobalColor(c.tint)) end
            else
                t:SetTexture(c.file)
                t:SetTexCoord(unpack(c.coords or { 0, 1, 0, 1 }))
            end
            t:SetPoint("TOPLEFT", c[2], -c[3])
            t:SetSize(c[4], c[5])
        end
    else
        for i, c in ipairs(CELLS) do
            local cell = CreateFrame("Frame", nil, grid)
            cell:SetSize(CELL_W, CELL_H)
            cell:SetPoint("TOPLEFT", 20 + (i - 1) % 4 * STEP_X, -(40 + math.floor((i - 1) / 4) * STEP_Y))
            Piece(cell, c[2], c[3])
        end
    end
    grid:Hide()
    grid:SetScript("OnEvent", function(_, event)
        if event == "SCREENSHOT_FAILED" then
            Capture.Finish("The screenshot failed.")
        elseif step == "black" then
            step = "white"
            bg:SetColorTexture(1, 1, 1, 1)
            C_Timer.After(FADE, function() Screenshot() end)
        else
            Capture.Finish()
        end
    end)
end

-- A number the client lets the addon read, else nil.
local function Readable(v)
    if type(v) ~= "number" or (issecretvalue and issecretvalue(v)) then return nil end
    return v
end

local function Edges(region)
    if type(region) ~= "table" or not region.GetLeft then return nil end
    local ok, l, r, t, b = pcall(function() return region:GetLeft(), region:GetRight(), region:GetTop(), region:GetBottom() end)
    if not ok then return nil end
    l, r, t, b = Readable(l), Readable(r), Readable(t), Readable(b)
    if l and r and t and b and r > l and t > b then return { l = l, r = r, t = t, b = b } end
end

-- Where a real plate puts its bar, level and name inside the border, in the border's own units (128 across), from
-- the target's plate. Saved for capture_art.py --plates; nil when no plate can be measured.
local function MeasurePlate()
    if not (C_NamePlate and C_NamePlate.GetNamePlateForUnit) then return nil end
    local ok, plate = pcall(C_NamePlate.GetNamePlateForUnit, "target")
    local uf = ok and type(plate) == "table" and plate.UnitFrame
    local bar = type(uf) == "table" and uf.HealthBarsContainer and uf.HealthBarsContainer.healthBar
    local border = Edges(bar and bar.bgTexture)
    local fill = Edges(bar)
    if not (border and fill) then return nil end
    local u = (border.r - border.l) / 128
    local function In(e)
        return e and { left = (e.l - border.l) / u, right = (e.r - border.l) / u, top = (border.t - e.t) / u,
                       bottom = (border.t - e.b) / u }
    end
    local out = { border = { width = 128, height = (border.t - border.b) / u }, bar = In(fill),
                  level = In(Edges(uf.LevelFrame)), name = In(Edges(uf.name)) }
    local okFont, _, size = pcall(function() return uf.name:GetFont() end)
    if okFont and Readable(size) then out.nameSize = size / u end
    return out
end

function Capture.Start(which)
    which = which or "frames"
    if step then return end
    if InCombatLockdown() then
        ns.Core.Print("Capture needs you out of combat.")
        return
    end
    if not grids[which] then Build(which) end
    grid, bg, mode = grids[which].grid, grids[which].bg, which
    if which == "plates" then
        local geometry = MeasurePlate()
        ns.Core.account.plateArt = geometry
        ns.Core.Print(geometry and "Measured your target's nameplate." or "No nameplate on your target to measure: "
            .. "target a mob with its nameplate showing for the exact layout. Capturing the art anyway.")
    end
    bg:SetColorTexture(0, 0, 0, 1)
    grid:Show()
    grid:RegisterEvent("SCREENSHOT_SUCCEEDED")
    grid:RegisterEvent("SCREENSHOT_FAILED")
    oldFormat = GetCVar("screenshotFormat")
    SetCVar("screenshotFormat", "tga")
    step = "black"
    C_Timer.After(SETTLE, function() Screenshot() end)
end

function Capture.Finish(problem)
    grid:UnregisterEvent("SCREENSHOT_SUCCEEDED")
    grid:UnregisterEvent("SCREENSHOT_FAILED")
    grid:Hide()
    if oldFormat then SetCVar("screenshotFormat", oldFormat) end
    step, oldFormat = nil, nil
    local what = mode
    mode = nil
    local done = {
        frames = "frame art: two screenshots, on black and on white. Run tools/capture_art.py to cut it out.",
        plates = "nameplate art: two screenshots, on black and on white. /reload, then run tools/capture_art.py "
            .. "--plates to cut it out.",
        party = "party frame art: two screenshots, on black and on white. Run tools/capture_art.py --party to cut it "
            .. "out.",
        raid = "raid frame art: two screenshots, on black and on white. Run tools/capture_art.py --raid to cut it out.",
        cast = "cast bar art: two screenshots, on black and on white. Run tools/capture_art.py --cast to cut it out.",
    }
    ns.Core.Print(problem or ("Captured the " .. (done[what] or done.frames)))
end
