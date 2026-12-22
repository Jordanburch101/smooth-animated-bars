-- Our options inside the game's Edit Mode dialog (EditModeSystemSettingsDialog), under its own, for each frame of the
-- game's we put liquid in: the Player, Target and Focus (each with its target of target), Pet, Party (or Raid, with
-- Raid-Style Party Frames on), Raid Frames, Personal Resource Display and Cast Bar (asked for: docs/findings/editor.md,
-- "Edit Mode's dialog"). Each frame's panel is built from the editor's own description of that frame (Editor.Frame):
-- its bars' liquid on or off, their colours (the editor's tiles, in a flyout beside the dialog), their heights where it
-- has them, its other rows (Grey When Tagged by Others), and More Options.
--
-- The dialog has no place for an addon's settings: its rows come from the game's own tables, and its row templates
-- (EditModeSetting*Template) send every change to Edit Mode (EditModeManagerFrame:OnSystemSettingChange), so ours are
-- built from the plain templates (UICheckButtonTemplate, MinimalSliderWithSteppersTemplate) and save through
-- Core.SetSetting, never into the Edit Mode layout.
--
-- How it gets into the box without writing on it: the dialog is a ResizeLayoutFrame, which sizes itself round every
-- shown child that does not opt out (ResizeLayoutMixin:Layout, in UpdateDialog's last step, UpdateSizeAndAnchors). So
-- our panels are children of the dialog, the selected frame's shown and the others hidden in a hook on the step before
-- (UpdateExtraButtons, only called from UpdateDialog), and the game's own Layout grows the box round the one shown. The
-- dialog's Layout reads its children's Lua fields (ignoreInLayout, includeInLayout, layoutIndex, IsLayoutFrame...):
-- none is ever set on a panel, whose state lives in the local tables instead, so the game's code reads nothing an
-- addon wrote. Nothing else is written on the dialog: only the game's own hooksecurefunc wraps its UpdateExtraButtons,
-- leaving the game's function as it was.

local _, ns = ...

local EditMode = {}
ns.EditMode = EditMode

local W = 330   -- the dialog's extra buttons' width, under which the panel sits: the box keeps its width
local LABEL_W = 100 -- as the dialog's own setting rows: a label, then the slider beside it
local SLIDER_W = 186
local ROW = 32

-- Which of our frames (the editor's ids) each Edit Mode frame stands for: by its system and index (Enum.EditModeSystem,
-- Enum.EditModeUnitFrameSystemIndices), or by the game's frame where an enum is missing. extra: another frame of ours
-- drawn on it (the target's and the focus's targets of target, which share one set of settings); raidStyle: what it
-- is with the game's Raid-Style Party Frames on.
local SYSTEMS = {
    { index = "Player", global = "PlayerFrame", id = "player" },
    { index = "Target", global = "TargetFrame", id = "target", extra = "tot" },
    -- The focus's target of target takes the "tot" settings too.
    { index = "Focus", global = "FocusFrame", id = "focus", extra = "tot" },
    { index = "Pet", global = "PetFrame", id = "pet" },
    { index = "Party", global = "PartyFrame", id = "party", raidStyle = "raid" },
    { index = "Raid", global = "CompactRaidFrameContainer", id = "raid" },
    { system = "PersonalResourceDisplay", global = "PersonalResourceDisplayFrame", id = "prd" },
    { system = "CastBar", global = "PlayerCastingBarFrame", id = "cast" },
}

-- Our state, never fields on the panels (above). panels[id]: { frame, checks, rows, sliders, swatches }.
local panels = {}
local current -- the id of the panel shown, or nil
local failed = {} -- frames whose panel failed to build: not built again on every update (a Frame Size drag)
-- The colour flyout: frame, title, close, panes[pane key], open (a pane key), shown (kept by its OnShow and OnHide).
local fly = { panes = {} }
local installed = false

local function Get(key) return ns.Core.Get(key) end

local function Dialog() return rawget(_G, "EditModeSystemSettingsDialog") end

-- Whether the game's Party Frames are raid-style: always under the controller interface, else the Party frame's own
-- Edit Mode setting, through its read-only getter (EditModeSystemMixin:GetSettingValueBool), as the game's
-- EditModeManagerFrame:UseRaidStylePartyFrames decides it.
local function RaidStyle(sys)
    if ns.Options.GamepadUI() then return true end
    local settings = Enum and Enum.EditModeUnitFrameSetting
    local setting = settings and settings.UseRaidStylePartyFrames
    if setting == nil or type(sys.GetSettingValueBool) ~= "function" then return false end
    local ok, on = pcall(sys.GetSettingValueBool, sys, setting)
    return ok and on == true
end

-- Which of our frames the dialog's frame (sys) stands for, and the one drawn with it; nil for one we do not cover
-- (Boss, Arena, the action bars...).
local function FrameFor(sys)
    if type(sys) ~= "table" then return nil end
    local systems = Enum and Enum.EditModeSystem
    local indices = Enum and Enum.EditModeUnitFrameSystemIndices
    for _, s in ipairs(SYSTEMS) do
        local hit = false
        if s.index and systems and indices and systems.UnitFrame ~= nil and indices[s.index] ~= nil then
            hit = sys.system == systems.UnitFrame and sys.systemIndex == indices[s.index]
        elseif s.system and systems and systems[s.system] ~= nil then
            hit = sys.system == systems[s.system]
        end
        if not hit then
            local g = rawget(_G, s.global)
            hit = g ~= nil and sys == g
        end
        if hit then
            if s.raidStyle and RaidStyle(sys) then return s.raidStyle end
            return s.id, s.extra
        end
    end
    return nil
end

local function Font(parent, template, text)
    local fs = parent:CreateFontString(nil, "OVERLAY", template)
    fs:SetText(text or "")
    fs:SetJustifyH("LEFT")
    return fs
end

local function Snap(spec, v)
    return math.max(spec.min, math.min(spec.max, math.floor(v + 0.5)))
end

-- A slider's value as shown: the number, unless its spec says (short).
local function ValueText(spec, v) return spec.short and spec.short(v) or tostring(v) end

-- A 1 px outline round a frame, its edges returned to recolour.
local function Outline(f)
    local edges = {}
    for _, side in ipairs({ { "TOPLEFT", "TOPRIGHT" }, { "BOTTOMLEFT", "BOTTOMRIGHT" },
                            { "TOPLEFT", "BOTTOMLEFT", true }, { "TOPRIGHT", "BOTTOMRIGHT", true } }) do
        local t = f:CreateTexture(nil, "BORDER")
        t:SetColorTexture(0, 0, 0, 1)
        t:SetPoint(side[1])
        t:SetPoint(side[2])
        if side[3] then t:SetWidth(1) else t:SetHeight(1) end
        edges[#edges + 1] = t
    end
    return edges
end

--------------------------------------------------------------------------------
-- The colour flyout
--------------------------------------------------------------------------------

-- The colours: a bar's Colour tab from the editor (Editor.ColourPane: its tiles, Yours, following another frame's
-- colour where it can, what is picked or tried) in a flyout of ours beside the dialog, one bar's at a time. Beside it,
-- not in it: the tiles are about 270 tall, which would make the box very tall (an estimate, not measured: near the
-- screen's height at a UI scale of 1); and the flyout is not the dialog's child, so the game's layout never counts it
-- (and its height can follow the player's own themes).
local FLY_PAD = 16
local function BuildFlyout()
    local f = CreateFrame("Frame", nil, UIParent)
    f:SetFrameStrata("DIALOG")
    f:SetFrameLevel(250) -- over the dialog (200)
    f:SetClampedToScreen(true)
    f:EnableMouse(true)
    f:Hide()
    local ok, border = pcall(CreateFrame, "Frame", nil, f, "DialogBorderTranslucentTemplate")
    if ok and border then
        border:SetAllPoints()
    else
        local bg = f:CreateTexture(nil, "BACKGROUND")
        bg:SetAllPoints()
        bg:SetColorTexture(0.05, 0.05, 0.05, 0.9)
    end
    f:SetScript("OnShow", function() fly.shown = true end)
    fly.title = Font(f, "GameFontHighlightLarge", "")
    fly.title:SetPoint("TOPLEFT", 36, -15)
    fly.title:SetPoint("TOPRIGHT", -36, -15) -- clear of the close button
    fly.title:SetJustifyH("CENTER")
    fly.title:SetWordWrap(false)
    fly.close = CreateFrame("Button", nil, f, "UIPanelCloseButton")
    fly.close:SetPoint("TOPRIGHT")
    fly.close:SetScript("OnClick", function() EditMode.CloseColour() end)
    f:SetScript("OnHide", function()
        fly.shown = false
        -- A tile of ours left under the mouse as the flyout goes: its colour no longer tried (never the editor's own).
        local from = ns.Editor.tryingPane
        if ns.Editor.trying and from then
            for _, p in pairs(fly.panes) do
                if p == from then
                    ns.Editor.trying, ns.Editor.tryingPane = nil, nil
                    ns.Core.Try(nil)
                    break
                end
            end
        end
    end)
    fly.frame = f
end

local function FlyoutOpen() return fly.shown == true end

-- The open bar's pane shown and the flyout sized round it.
function EditMode.RefreshFlyout()
    if not FlyoutOpen() then return end
    local pane
    for key, p in pairs(fly.panes) do
        p:SetShown(key == fly.open)
        if key == fly.open then pane = p end
    end
    if not pane then return end
    pane.Refresh()
    fly.frame:SetSize(pane.width + 2 * FLY_PAD, (pane.height or 0) + 44 + FLY_PAD)
end

-- Opens a swatch's tiles beside the dialog (left of it where the right has no room).
function EditMode.OpenColour(w)
    if not fly.frame then BuildFlyout() end
    if not fly.panes[w.pane] then
        local pane = ns.Editor.ColourPane(fly.frame, w.id, w.i)
        pane.width = 270
        pane:SetWidth(pane.width)
        pane:SetPoint("TOPLEFT", FLY_PAD - 6, -44)
        fly.panes[w.pane] = pane
    end
    fly.open = w.pane
    fly.title:SetText(w.title)
    local f, dialog = fly.frame, Dialog()
    f:ClearAllPoints()
    local okR, right = pcall(dialog.GetRight, dialog)
    local secret = issecretvalue and issecretvalue(right)
    if okR and not secret and type(right) == "number" and right + 300 > UIParent:GetWidth() then
        f:SetPoint("TOPRIGHT", dialog, "TOPLEFT", 2, 0)
    else
        f:SetPoint("TOPLEFT", dialog, "TOPRIGHT", -2, 0)
    end
    f:Show()
    EditMode.Refresh()
end

function EditMode.CloseColour()
    if fly.frame then fly.frame:Hide() end
    EditMode.Refresh()
end

--------------------------------------------------------------------------------
-- A frame's panel
--------------------------------------------------------------------------------

-- Its controls set from the settings: when shown, and on any change while shown (Editor.Refresh calls this).
function EditMode.Refresh()
    local P = current and panels[current]
    if not P then return end
    for key, b in pairs(P.checks) do b:SetChecked(Get(key) and true or false) end
    for _, r in ipairs(P.rows) do
        r.button:SetChecked(Get(r.spec.key) and true or false)
        -- Greyed while it does nothing (Grey When Tagged with the target's health liquid off), as the editor hides it.
        local usable = not r.spec.shown or r.spec.shown() and true or false
        r.button:SetEnabled(usable)
        r.label:SetAlpha(usable and 1 or 0.45)
    end
    for _, s in ipairs(P.sliders) do
        local v = Snap(s.spec, tonumber(Get(s.spec.key)) or s.spec.min)
        s.refreshing = true
        if s.slider then s.slider:SetValue(v) end
        s.refreshing = false
        s.value:SetText(ValueText(s.spec, v))
    end
    for _, w in ipairs(P.swatches) do
        -- What the bar keeps (another frame's colour it follows), named as its setting is; not a colour being tried,
        -- which nothing repaints the swatch from when the trial ends. Dimmed while its liquid is off, as the editor's.
        local saved = Get(w.bar.color) or "game"
        local shows = saved == "same" and ns.Core.SameChoice(w.bar.frame, w.bar.kind) or saved
        ns.Editor.PaintTile(w.box, shows or "game", w.bar.frame, w.bar.kind)
        w.text:SetText(ns.Editor.ChoiceName(saved, w.id, w.i))
        w.box:SetAlpha(ns.Editor.BarOn(w.bar) and 1 or 0.3) -- as the editor's cards' swatches
        local open = FlyoutOpen() and fly.open == w.pane
        for _, t in ipairs(w.edges) do
            if open then t:SetColorTexture(1, 0.82, 0, 1) else t:SetColorTexture(0, 0, 0, 1) end
        end
    end
    EditMode.RefreshFlyout()
end

local function Check(P, key, label, x, y)
    local b = CreateFrame("CheckButton", nil, P.frame, "UICheckButtonTemplate")
    b:SetSize(32, 32)
    b:SetPoint("TOPLEFT", x - 5, y)
    b:SetScript("OnClick", function()
        ns.Core.SetSetting(key, not Get(key))
        EditMode.Refresh()
    end)
    local fs = Font(P.frame, "GameFontHighlightMedium", label)
    fs:SetPoint("LEFT", b, "RIGHT", 0, 0)
    return b, fs
end

local function Slider(P, spec, y)
    local s = { spec = spec }
    s.label = Font(P.frame, "GameFontHighlightMedium", (spec.label:gsub(" Bar Height", " Height")))
    -- As the game's row labels (EditModeTemplates.xml): a row tall and centred in it, so a wrapped one stays inside.
    s.label:SetSize(LABEL_W, ROW)
    s.label:SetJustifyV("MIDDLE")
    s.label:SetPoint("TOPLEFT", 0, y)
    s.value = Font(P.frame, "GameFontNormal", "")
    local ok, slider = pcall(CreateFrame, "Frame", nil, P.frame, "MinimalSliderWithSteppersTemplate")
    if ok and slider and slider.Init and slider.RegisterCallback and MinimalSliderWithSteppersMixin then
        slider:SetSize(SLIDER_W, ROW)
        slider:SetPoint("TOPLEFT", LABEL_W + 5, y)
        s.refreshing = true
        slider:Init(Snap(spec, tonumber(Get(spec.key)) or spec.min), spec.min, spec.max, spec.max - spec.min)
        s.refreshing = false
        slider:RegisterCallback(MinimalSliderWithSteppersMixin.Event.OnValueChanged, function(_, v)
            v = Snap(spec, v)
            s.value:SetText(ValueText(spec, v))
            if not s.refreshing and v ~= tonumber(Get(spec.key)) then ns.Core.SetSetting(spec.key, v) end
        end, s)
        s.slider = slider
        s.value:SetPoint("LEFT", slider, "RIGHT", 6, 0)
    else
        s.value:SetPoint("TOPLEFT", LABEL_W + 5, y - 9)
    end
    P.sliders[#P.sliders + 1] = s
end

-- A bar's colour row: its name, and a swatch of what it shows (as the editor's cards have) that opens its tiles beside
-- the dialog, or closes them. id, i: the editor's frame and the bar's place in it; prefix: the frame's name, for the
-- flyout's title, on a frame drawn with another (the target's or the focus's targets of target).
local function Swatch(P, id, i, bar, prefix, y)
    local w = { id = id, i = i, bar = bar, pane = id .. ":" .. i,
                title = (prefix and prefix .. " " or "") .. (bar.colourTitle or (bar.label .. " Colour")) }
    local fs = Font(P.frame, "GameFontHighlightMedium", bar.colourLabel or (bar.label .. " Colour"))
    fs:SetSize(LABEL_W, ROW)
    fs:SetJustifyV("MIDDLE")
    fs:SetPoint("TOPLEFT", 0, y)
    w.box = CreateFrame("Button", nil, P.frame)
    w.box:SetPoint("TOPLEFT", LABEL_W + 5, y - 5)
    -- A colour tile of the editor's at this size (Editor.PaintTile): a still of the liquid, as in the flyout.
    w.box.tileW, w.box.tileH = W - LABEL_W - 5, 22
    w.box:SetSize(w.box.tileW, w.box.tileH)
    w.edges = Outline(w.box)
    -- Over the liquid's layers (ARTWORK 0 to 5), so the name reads over any colour.
    local shade = w.box:CreateTexture(nil, "ARTWORK", nil, 6)
    shade:SetPoint("TOPLEFT", 2, -2)
    shade:SetPoint("BOTTOMRIGHT", -2, 2)
    shade:SetColorTexture(0, 0, 0, 0.25)
    local hl = w.box:CreateTexture(nil, "HIGHLIGHT")
    hl:SetAllPoints()
    hl:SetColorTexture(1, 1, 1, 0.1)
    w.text = w.box:CreateFontString(nil, "OVERLAY", "GameFontHighlight")
    w.text:SetDrawLayer("OVERLAY", 7) -- over the tile's particles
    w.text:SetPoint("LEFT", 6, 0)
    w.text:SetPoint("RIGHT", -6, 0)
    w.text:SetWordWrap(false)
    w.box:SetScript("OnClick", function()
        if FlyoutOpen() and fly.open == w.pane then
            EditMode.CloseColour()
        else
            EditMode.OpenColour(w)
        end
    end)
    P.swatches[#P.swatches + 1] = w
end

-- One frame's part of a panel, from top: its bars' liquid, two to a line, their colours, its heights (full only) and its
-- other rows; titled with the frame's name when drawn with another. The y below it.
local function Section(P, id, y, full, titled)
    local f = ns.Editor.Frame(id)
    if titled then
        local head = Font(P.frame, "GameFontNormalSmall", f.label:upper())
        head:SetTextColor(0.66, 0.64, 0.60)
        head:SetPoint("TOPLEFT", 0, y - 6)
        y = y - 20
    end
    -- A check for each bar's own on/off: none for bars whose on/off is a row (the cast bars', in its rows below).
    local checks = {}
    for _, bar in ipairs(f.bars) do
        if not (bar.shared or bar.noCheck) then checks[#checks + 1] = bar end
    end
    for i, bar in ipairs(checks) do
        local col = (i - 1) % 2
        P.checks[bar.on] = Check(P, bar.on, bar.label .. " Liquid", col * W / 2, y)
        if col == 1 or i == #checks then y = y - (ROW + 2) end
    end
    for i, bar in ipairs(f.bars) do
        Swatch(P, id, i, bar, titled and f.label, y)
        y = y - ROW
    end
    if full then
        for _, spec in ipairs(f.sliders or {}) do
            Slider(P, spec, y)
            y = y - ROW
        end
        for _, spec in ipairs(f.rows or {}) do
            local r = { spec = spec }
            r.button, r.label = Check(P, spec.key, spec.label, 0, y)
            P.rows[#P.rows + 1] = r
            y = y - ROW
        end
    end
    return y
end

local function Build(dialog, id, extra)
    local P = { checks = {}, rows = {}, sliders = {}, swatches = {} }
    P.frame = CreateFrame("Frame", nil, dialog)
    -- One point, under the dialog's buttons (re-anchored by the game each update; ours follows them).
    P.frame:SetPoint("TOPLEFT", dialog.Buttons, "BOTTOMLEFT", 0, -10)
    P.frame:Hide()
    -- A rule of solid colour, as the dialog's divider (which is a game file by path).
    local line = P.frame:CreateTexture(nil, "ARTWORK")
    line:SetColorTexture(0.6, 0.6, 0.6, 0.35)
    line:SetSize(W, 1)
    line:SetPoint("TOPLEFT", 0, -2)
    Font(P.frame, "GameFontNormal", "Smooth Animated Bars"):SetPoint("TOPLEFT", 0, -12)
    local y = Section(P, id, -28, true, false)
    if extra then y = Section(P, extra, y - 4, false, true) end
    P.more = CreateFrame("Button", nil, P.frame, "UIPanelButtonTemplate")
    P.more:SetSize(180, 28)
    P.more:SetPoint("TOPLEFT", 0, y - 6)
    P.more:SetText("More Options")
    P.more:SetScript("OnClick", function() ns.Editor.Open(id) end)
    -- Its height fixed here, before the game lays the box out round it.
    P.frame:SetSize(W, -(y - 6 - 28) + 2)
    -- Shown again without an update of the dialog (its parent hidden and shown): the one refreshed again.
    P.frame:SetScript("OnShow", function()
        current = id
        EditMode.Refresh()
    end)
    -- The flyout goes with it (Edit Mode closed, or another frame picked), and it is no longer refreshed.
    P.frame:SetScript("OnHide", function()
        if current == id then current = nil end
        if fly.frame then fly.frame:Hide() end
    end)
    panels[id] = P
    return P
end

-- Before the dialog lays itself out (UpdateDialog: settings, buttons, extra buttons, then size): the selected frame's
-- panel shown and every other hidden, so the game's Layout sizes the box round it, or without any.
local function Sync(dialog, systemFrame)
    if systemFrame ~= dialog.attachedToSystem then return end
    local id, extra = FrameFor(dialog.attachedToSystem)
    -- A frame whose panel failed to build is left as one we do not cover: its error shown once, and every other panel
    -- hidden still, so none is left in its box (the client's error handler carries on to the layout).
    if id and failed[id] then id = nil end
    if id and not panels[id] then
        local ok, err = pcall(Build, dialog, id, extra)
        if not ok then
            failed[id] = true
            id = nil
            geterrorhandler()(err)
        end
    end
    current = id
    for pid, P in pairs(panels) do
        if pid ~= id then P.frame:Hide() end
    end
    if id then
        EditMode.Refresh()
        panels[id].frame:Show()
    end
end

function EditMode.Install()
    if installed then return true end
    local dialog = Dialog()
    if type(dialog) ~= "table" or type(dialog.UpdateExtraButtons) ~= "function" or type(dialog.Buttons) ~= "table" then
        return false
    end
    installed = true
    hooksecurefunc(dialog, "UpdateExtraButtons", function(d, systemFrame)
        -- An error of ours must not stop the game's next step (its layout).
        local ok, err = pcall(Sync, d, systemFrame)
        if not ok then geterrorhandler()(err) end
    end)
    return true
end

-- For the tests.
function EditMode.State()
    return { installed = installed, current = current, panels = panels, fly = fly }
end

-- Edit Mode is part of the game's interface, loaded before us; if not, it is hooked once it loads.
if not EditMode.Install() then
    local watch = CreateFrame("Frame")
    watch:RegisterEvent("ADDON_LOADED")
    watch:SetScript("OnEvent", function(self, _, name)
        if name == "Blizzard_EditMode" and EditMode.Install() then self:UnregisterAllEvents() end
    end)
end
