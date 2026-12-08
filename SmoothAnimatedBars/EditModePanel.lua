-- The player's bar options inside the game's Edit Mode dialog (EditModeSystemSettingsDialog), under its own while the
-- Player Frame is selected (asked for, as a trial: docs/findings/editor.md, "Edit Mode's dialog"): Health and Power
-- Liquid, their colours (the editor's tiles, in a flyout beside the dialog), their heights, and More Options.
--
-- The dialog has no place for an addon's settings: its rows come from the game's own tables, and its row templates
-- (EditModeSetting*Template) send every change to Edit Mode (EditModeManagerFrame:OnSystemSettingChange), so ours are
-- built from the plain templates (UICheckButtonTemplate, MinimalSliderWithSteppersTemplate) and save through
-- Core.SetSetting, never into the Edit Mode layout.
--
-- How it gets into the box without writing on it: the dialog is a ResizeLayoutFrame, which sizes itself round every
-- shown child that does not opt out (ResizeLayoutMixin:Layout, in UpdateDialog's last step, UpdateSizeAndAnchors). So
-- our panel is a child of the dialog, shown or hidden in a hook on the step before (UpdateExtraButtons, only called
-- from UpdateDialog), and the game's own Layout grows the box round it. The dialog's Layout reads its children's Lua
-- fields (ignoreInLayout, includeInLayout, layoutIndex, IsLayoutFrame...): none is ever set on the panel, whose state
-- lives in the local ui instead, so the game's code reads nothing an addon wrote. Nothing is written on the dialog
-- either; hooksecurefunc leaves the game's function as it was.

local _, ns = ...

local EditMode = {}
ns.EditMode = EditMode

local W = 330   -- the dialog's extra buttons' width, under which the panel sits: the box keeps its width
local H = 226
local LABEL_W = 100 -- as the dialog's own setting rows: a label, then the slider beside it
local SLIDER_W = 186

-- Our state, never fields on the panel (above).
local panel
local ui = { checks = {}, sliders = {}, swatches = {} }
local installed = false

local function Get(key) return ns.Core.Get(key) end

local function Dialog() return rawget(_G, "EditModeSystemSettingsDialog") end

-- Whether the dialog is open on the Player Frame.
local function OnPlayer(dialog)
    local pf = rawget(_G, "PlayerFrame")
    return pf ~= nil and dialog.attachedToSystem == pf
end

local function Font(parent, template, text)
    local fs = parent:CreateFontString(nil, "OVERLAY", template)
    fs:SetText(text or "")
    fs:SetJustifyH("LEFT")
    return fs
end

-- The bar heights' sliders: the editor's (Editor.Frame("player").sliders), so their ranges are kept in one place.
local function HeightSpecs()
    local f = ns.Editor and ns.Editor.Frame and ns.Editor.Frame("player")
    return f and f.sliders or {}
end
local SHORT = { playerHealthHeight = "Health Height", playerPowerHeight = "Power Height" }

local function Snap(spec, v)
    return math.max(spec.min, math.min(spec.max, math.floor(v + 0.5)))
end

-- Its controls set from the settings: when shown, and on any change while shown (Editor.Refresh calls this).
function EditMode.Refresh()
    if not (panel and ui.shown) then return end
    for key, b in pairs(ui.checks) do b:SetChecked(Get(key) and true or false) end
    for _, s in ipairs(ui.sliders) do
        local v = Snap(s.spec, tonumber(Get(s.spec.key)) or s.spec.min)
        s.refreshing = true
        if s.slider then s.slider:SetValue(v) end
        s.refreshing = false
        s.value:SetText(tostring(v))
    end
    for i, w in ipairs(ui.swatches) do
        local choice = Get(w.key) or "game"
        ns.Editor.PaintTile(w.box, choice, "player", w.kind)
        w.text:SetText(ns.Editor.ChoiceName(choice))
        local open = ui.flyout and ui.flyout:IsShown() and ui.open == i
        for _, t in ipairs(w.edges) do
            if open then t:SetColorTexture(1, 0.82, 0, 1) else t:SetColorTexture(0, 0, 0, 1) end
        end
    end
    EditMode.RefreshFlyout()
end

local function Check(key, label, x, y)
    local b = CreateFrame("CheckButton", nil, panel, "UICheckButtonTemplate")
    b:SetSize(32, 32)
    b:SetPoint("TOPLEFT", x - 5, y)
    b:SetScript("OnClick", function()
        ns.Core.SetSetting(key, not Get(key))
        EditMode.Refresh()
    end)
    local fs = Font(panel, "GameFontHighlightMedium", label)
    fs:SetPoint("LEFT", b, "RIGHT", 0, 0)
    ui.checks[key] = b
end

local function Slider(spec, y)
    local s = { spec = spec }
    s.label = Font(panel, "GameFontHighlightMedium", SHORT[spec.key] or spec.label)
    s.label:SetWidth(LABEL_W)
    s.label:SetPoint("TOPLEFT", 0, y - 9)
    s.value = Font(panel, "GameFontNormal", "")
    local ok, slider = pcall(CreateFrame, "Frame", nil, panel, "MinimalSliderWithSteppersTemplate")
    if ok and slider and slider.Init and slider.RegisterCallback and MinimalSliderWithSteppersMixin then
        slider:SetSize(SLIDER_W, 32)
        slider:SetPoint("TOPLEFT", LABEL_W + 5, y)
        s.refreshing = true
        slider:Init(Snap(spec, tonumber(Get(spec.key)) or spec.min), spec.min, spec.max, spec.max - spec.min)
        s.refreshing = false
        slider:RegisterCallback(MinimalSliderWithSteppersMixin.Event.OnValueChanged, function(_, v)
            v = Snap(spec, v)
            s.value:SetText(tostring(v))
            if not s.refreshing and v ~= tonumber(Get(spec.key)) then ns.Core.SetSetting(spec.key, v) end
        end, s)
        s.slider = slider
        s.value:SetPoint("LEFT", slider, "RIGHT", 6, 0)
    else
        s.value:SetPoint("TOPLEFT", LABEL_W + 5, y - 9)
    end
    ui.sliders[#ui.sliders + 1] = s
end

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

-- The colours: a bar's Colour tab from the editor (Editor.ColourPane: its tiles, Yours, what is picked or tried) in a
-- flyout of ours beside the dialog, one bar's at a time. Beside it, not in it: the tiles are about 270 tall, which
-- would make the box taller than the game's screen at its default scale; and the flyout is not the dialog's child,
-- so the game's layout never counts it (and its height can follow the player's own themes).
local FLY_PAD = 16
local function BuildFlyout()
    local fly = CreateFrame("Frame", nil, UIParent)
    fly:SetFrameStrata("DIALOG")
    fly:SetFrameLevel(250) -- over the dialog (200)
    fly:SetClampedToScreen(true)
    fly:EnableMouse(true)
    fly:Hide()
    local ok, border = pcall(CreateFrame, "Frame", nil, fly, "DialogBorderTranslucentTemplate")
    if ok and border then
        border:SetAllPoints()
    else
        local bg = fly:CreateTexture(nil, "BACKGROUND")
        bg:SetAllPoints()
        bg:SetColorTexture(0.05, 0.05, 0.05, 0.9)
    end
    ui.flyTitle = Font(fly, "GameFontHighlightLarge", "")
    ui.flyTitle:SetPoint("TOP", 0, -15)
    local close = CreateFrame("Button", nil, fly, "UIPanelCloseButton")
    close:SetPoint("TOPRIGHT")
    close:SetScript("OnClick", function() EditMode.CloseColour() end)
    ui.flyClose = close
    ui.panes = {}
    fly:SetScript("OnHide", function()
        -- A tile left under the mouse as the flyout goes: its colour no longer tried.
        if ns.Editor.trying then
            ns.Editor.trying = nil
            ns.Core.Try(nil)
        end
    end)
    ui.flyout = fly
end

-- The open bar's pane shown and the flyout sized round it, beside the dialog (left of it where the right has no room).
function EditMode.RefreshFlyout()
    local fly = ui.flyout
    if not (fly and fly:IsShown()) then return end
    local pane
    for i, p in pairs(ui.panes) do
        p:SetShown(i == ui.open)
        if i == ui.open then pane = p end
    end
    if not pane then return end
    pane.Refresh()
    fly:SetSize(pane.width + 2 * FLY_PAD, (pane.height or 0) + 44 + FLY_PAD)
end

function EditMode.OpenColour(i)
    if not ui.flyout then BuildFlyout() end
    local w = ui.swatches[i]
    if not ui.panes[i] then
        local pane = ns.Editor.ColourPane(ui.flyout, "player", i)
        pane.width = 270
        pane:SetWidth(pane.width)
        pane:SetPoint("TOPLEFT", FLY_PAD - 6, -44)
        ui.panes[i] = pane
    end
    ui.open = i
    ui.flyTitle:SetText(w.label)
    local fly, dialog = ui.flyout, panel:GetParent()
    fly:ClearAllPoints()
    local okR, right = pcall(dialog.GetRight, dialog)
    local room = UIParent:GetWidth()
    if okR and type(right) == "number" and right + 300 > room then
        fly:SetPoint("TOPRIGHT", dialog, "TOPLEFT", 2, 0)
    else
        fly:SetPoint("TOPLEFT", dialog, "TOPRIGHT", -2, 0)
    end
    fly:Show()
    EditMode.Refresh()
end

function EditMode.CloseColour()
    if ui.flyout then ui.flyout:Hide() end
    EditMode.Refresh()
end

-- A colour setting's row: its name, and a swatch of what it shows (as the editor's cards have) that opens its tiles
-- beside the dialog, or closes them.
local function Swatch(key, kind, label, y)
    local w = { key = key, kind = kind, label = label }
    local fs = Font(panel, "GameFontHighlightMedium", label)
    fs:SetWidth(LABEL_W)
    fs:SetPoint("TOPLEFT", 0, y - 9)
    w.box = CreateFrame("Button", nil, panel)
    w.box:SetPoint("TOPLEFT", LABEL_W + 5, y - 5)
    -- A colour tile of the editor's at this size (Editor.PaintTile): a still of the liquid, as in the flyout.
    w.box.w, w.box.h = W - LABEL_W - 5, 22
    w.box:SetSize(w.box.w, w.box.h)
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
    local i = #ui.swatches + 1
    w.box:SetScript("OnClick", function()
        if ui.flyout and ui.flyout:IsShown() and ui.open == i then
            EditMode.CloseColour()
        else
            EditMode.OpenColour(i)
        end
    end)
    ui.swatches[i] = w
end

local function Build(dialog)
    panel = CreateFrame("Frame", nil, dialog)
    panel:SetSize(W, H)
    -- One point, under the dialog's buttons (re-anchored by the game each update; ours follows them).
    panel:SetPoint("TOPLEFT", dialog.Buttons, "BOTTOMLEFT", 0, -10)
    panel:Hide()
    -- A rule of solid colour, as the dialog's divider (which is a game file by path).
    local line = panel:CreateTexture(nil, "ARTWORK")
    line:SetColorTexture(0.6, 0.6, 0.6, 0.35)
    line:SetSize(W, 1)
    line:SetPoint("TOPLEFT", 0, -2)
    local title = Font(panel, "GameFontNormal", "Smooth Animated Bars")
    title:SetPoint("TOPLEFT", 0, -12)
    Check("playerHealth", "Health Liquid", 0, -28)
    Check("playerPower", "Power Liquid", W / 2, -28)
    Swatch("healthColor", "health", "Health Colour", -62)
    Swatch("powerColor", "power", "Power Colour", -94)
    local y = -126
    for _, spec in ipairs(HeightSpecs()) do
        Slider(spec, y)
        y = y - 32
    end
    ui.more = CreateFrame("Button", nil, panel, "UIPanelButtonTemplate")
    ui.more:SetSize(180, 28)
    ui.more:SetPoint("TOPLEFT", 0, y - 6)
    ui.more:SetText("More Options")
    ui.more:SetScript("OnClick", function() ns.Editor.Open("player") end)
    panel:SetScript("OnShow", EditMode.Refresh)
    -- Its flyout goes with it (Edit Mode closed, or another frame picked).
    panel:SetScript("OnHide", function() if ui.flyout then ui.flyout:Hide() end end)
end

-- Before the dialog lays itself out (UpdateDialog: settings, buttons, extra buttons, then size): ours shown on the
-- Player Frame's, hidden on any other's, so the game's Layout sizes the box round it or without it.
local function Sync(dialog, systemFrame)
    if systemFrame ~= dialog.attachedToSystem then return end
    local want = OnPlayer(dialog)
    if want and not panel then Build(dialog) end
    if not panel then return end
    -- Kept here, not asked of the panel (IsShown can answer secret on Forever).
    ui.shown = want
    if want then EditMode.Refresh() end
    panel:SetShown(want)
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
    return { panel = panel, ui = ui, installed = installed }
end

-- Edit Mode is part of the game's interface, loaded before us; if not, it is hooked once it loads.
if not EditMode.Install() then
    local watch = CreateFrame("Frame")
    watch:RegisterEvent("ADDON_LOADED")
    watch:SetScript("OnEvent", function(self, _, name)
        if name == "Blizzard_EditMode" and EditMode.Install() then self:UnregisterAllEvents() end
    end)
end
