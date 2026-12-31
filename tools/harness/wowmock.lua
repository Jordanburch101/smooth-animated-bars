-- Minimal WoW API mock of the Forever client: enough to load SmoothAnimatedBars, drive it with events
-- and read back every region's layout so Python can draw it. As strict as the client where it
-- matters: when the client rejects something the mock accepted, make the mock reject it too.

__regions, __frames, __timers, __now, __chat = {}, {}, {}, 0, {}
__player = {}

local function anchorPos(name, w, h)
    local x = name:find("LEFT") and 0 or (name:find("RIGHT") and w or w / 2)
    local y = name:find("TOP") and 0 or (name:find("BOTTOM") and h or h / 2)
    return x, y
end

local Region = {}

-- Forbidden objects: the client makes an aura button (CustomAuraContainer's) and everything in it forbidden once an
-- aura is assigned, frames an addon made inside it too, and then every method but IsForbidden fails for an addon
-- (issue #13, seen in game by its reporter). __forbid(region) does that here; until it is used nothing is looked up.
local forbids = 0
local function Forbidden(r)
    while r do
        if rawget(r, "__forbidden") then return true end
        r = rawget(r, "parent")
    end
    return false
end
Region.__index = function(self, k)
    local m = Region[k]
    if forbids > 0 and type(m) == "function" and k ~= "IsForbidden" and Forbidden(self) then
        return function()
            error("calling '" .. k .. "' on bad self (Attempt to access forbidden object from code tainted by an AddOn)", 2)
        end
    end
    return m
end
function Region:IsForbidden() return Forbidden(self) end
function __forbid(r)
    r.__forbidden = true
    forbids = forbids + 1
end

local function NewRegion(kind, parent, layer, sub)
    local r = setmetatable({
        kind = kind, parent = parent, layer = layer or "ARTWORK", sub = sub or 0,
        points = {}, w = 0, h = 0, shown = true, alpha = 1, vc = { 1, 1, 1, 1 },
        tc = { 0, 1, 0, 1 }, blend = "BLEND", order = #__regions + 1, scripts = {}, events = {},
    }, Region)
    __regions[#__regions + 1] = r
    return r
end

function Region:SetPoint(point, a, b, c, d)
    local rel, relPoint, x, y
    if a == nil then
        rel, relPoint, x, y = self.parent, point, 0, 0
    elseif type(a) == "number" then
        rel, relPoint, x, y = self.parent, point, a, b or 0
    elseif type(b) == "string" then
        rel, relPoint, x, y = a, b, c or 0, d or 0
    else
        rel, relPoint, x, y = a, point, b or 0, c or 0
    end
    self.points[point] = { rel = rel, relPoint = relPoint, x = x, y = y }
end
function Region:ClearAllPoints() self.points = {} end
-- Like the client: over the region given, else over the parent.
function Region:SetAllPoints(rel)
    self.points = {}
    if rel then
        self:SetPoint("TOPLEFT", rel, "TOPLEFT")
        self:SetPoint("BOTTOMRIGHT", rel, "BOTTOMRIGHT")
    else
        self:SetPoint("TOPLEFT")
        self:SetPoint("BOTTOMRIGHT")
    end
end
-- The points in a fixed order (the client's index; Edit Mode reads GetPoint(1) of a box set TOPLEFT then BOTTOMRIGHT as
-- its top left).
local POINT_ORDER = { "TOPLEFT", "TOP", "TOPRIGHT", "LEFT", "CENTER", "RIGHT", "BOTTOMLEFT", "BOTTOM", "BOTTOMRIGHT" }
function Region:GetPoint(index)
    index = index or 1
    local n = 0
    for _, p in ipairs(POINT_ORDER) do
        local v = self.points[p]
        if v then
            n = n + 1
            if n == index then return p, v.rel, v.relPoint, v.x, v.y end
        end
    end
end
function Region:GetNumPoints()
    local n = 0
    for _ in pairs(self.points) do n = n + 1 end
    return n
end
function Region:SetWidth(w) self.w = w end
function Region:SetHeight(h) self.h = h end
function Region:SetSize(w, h)
    local changed = w ~= self.w or h ~= self.h
    self.w, self.h = w, h
    if changed and self.scripts.OnSizeChanged then self.scripts.OnSizeChanged(self, w, h) end
end
function Region:GetSize() return self.w, self.h end
function Region:GetWidth() return self.w end
function Region:GetHeight() return self.h end
-- Every region lies at the same place unless given one on the screen (sx, sy: its left and top in screen units), which
-- it answers in its own units, as the client does: divided by its effective scale (a texture with a scale of its own,
-- the player's PvP badge at 0.8, answers bigger numbers than its frame).
function Region:GetLeft() return self.sx and self.sx / self:GetEffectiveScale() or 660 end
function Region:GetTop() return self.sy and self.sy / self:GetEffectiveScale() or 1040 end
function Region:GetEffectiveScale()
    local s = self.scale or 1
    if self.parent and not self.ignoreParentScale then s = s * self.parent:GetEffectiveScale() end
    return s
end
function Region:SetResizable() end
function Region:SetResizeBounds(...) self.bounds = { ... } end
function Region:StartSizing(point) self.sizing = point end
function Region:SetFrameLevel(l) self.level = l end
-- A frame at its parent's level (SetUsingParentLevel) reports the parent's, as in the client.
function Region:GetFrameLevel()
    if self.useParentLevel and self.parent then return self.parent:GetFrameLevel() end
    return self.level or 1
end
-- Showing a hidden frame runs its OnShow and hiding a shown one its OnHide, as in the client.
-- SetShown does not go through Show or Hide.
-- A frame becoming visible or not takes its shown descendants with it, and the client runs their OnShow or OnHide too
-- (the bars' hidden bar wakes a sleeping liquid from its OnShow when the game shows its frame: Bars.Sleep).
local function visible(r)
    while r do
        if not r.shown then return false end
        r = r.parent
    end
    return true
end
local function propagate(root, show)
    local script = show and "OnShow" or "OnHide"
    for _, f in ipairs(__frames) do
        if f ~= root and f.scripts[script] then
            -- Under root, with every frame between them shown: it is visible exactly when root is.
            local p, chain = f, true
            while p and p ~= root do
                if not p.shown then chain = false break end
                p = p.parent
            end
            if chain and p == root then f.scripts[script](f) end
        end
    end
end
local function setShown(self, v)
    local was = self.shown
    local wasVisible = self.kind == "Frame" and visible(self)
    self.shown = not not v
    if self.shown and not was and self.scripts.OnShow then self.scripts.OnShow(self) end
    if was and not self.shown and self.scripts.OnHide then self.scripts.OnHide(self) end
    if self.kind == "Frame" then
        local nowVisible = visible(self)
        if nowVisible ~= wasVisible then propagate(self, nowVisible) end
    end
end
function Region:Show() setShown(self, true) end
function Region:Hide() setShown(self, false) end
function Region:IsShown() return self.shown end
-- To the top of its strata (toplevel frames do so themselves when clicked).
function Region:Raise() self.raised = (self.raised or 0) + 1 end
function Region:SetShown(v) setShown(self, v) end
function Region:SetScrollChild(child) self.scrollChild = child end
function Region:EnableMouseWheel(v) self.mouseWheel = v end
function Region:GetVerticalScroll() return self.vscroll or 0 end
function Region:SetVerticalScroll(v) self.vscroll = v end
-- How far a scroll frame scrolls: its scroll child's height past its own.
function Region:GetVerticalScrollRange()
    local child = self.scrollChild
    return child and math.max(0, (child.h or 0) - (self.h or 0)) or 0
end
-- Alpha from a boolean, which may be a secret (SimpleRegionAPI: AllowedWhenTainted); the mock keeps what it stands for.
function Region:SetAlphaFromBoolean(v, ifTrue, ifFalse)
    assert(type(v) == "boolean" or issecretvalue(v), "Usage: SetAlphaFromBoolean(value [, alphaIfTrue, alphaIfFalse])")
    local on = __reveal(v)
    self.alpha = __secret(__reveal(on and (ifTrue or 1) or (ifFalse or 0)))
end
-- A number, or a secret (Forever's SetAlpha takes one, from a curve, say).
function Region:SetAlpha(a)
    assert(type(a) == "number" or issecretvalue(a), "Usage: SetAlpha(alpha)")
    self.alpha = a
end
function Region:SetScale(s)
    assert(type(s) == "number" and not issecretvalue(s), "Usage: SetScale(scale)") -- a secret only untainted
    self.scale = s
end
function Region:GetScale() return self.scale or 1 end
function Region:SetIgnoreParentScale(v) self.ignoreParentScale = v and true or false end
function Region:IsIgnoringParentScale() return self.ignoreParentScale or false end
local STRATA = { BACKGROUND = true, LOW = true, MEDIUM = true, HIGH = true, DIALOG = true,
                 FULLSCREEN = true, FULLSCREEN_DIALOG = true, TOOLTIP = true }
function Region:SetFrameStrata(s)
    assert(STRATA[s], "bad frame strata " .. tostring(s))
    self.strata = s
end
function Region:GetFrameStrata() return self.strata or (self.parent and self.parent:GetFrameStrata()) or "MEDIUM" end
function Region:SetParent(p)
    assert(p == nil or (type(p) == "table" and p.kind == "Frame"), "SetParent needs a frame")
    self.parent = p
end
function Region:GetParent() return self.parent end
function Region:GetName() return self.name end
function Region:GetChildren()
    local out = {}
    for _, f in ipairs(__frames) do
        if f.parent == self then out[#out + 1] = f end
    end
    return unpack(out)
end
function Region:IsVisible()
    return self.shown and (not self.parent or self.parent:IsVisible())
end
-- A frame that ignores its parents' alpha (SimpleScriptRegionAPI) shows at its own whatever they fade to.
function Region:SetIgnoreParentAlpha(v) self.ignoreParentAlpha = v and true or false end
function Region:IsIgnoringParentAlpha() return self.ignoreParentAlpha or false end
-- A frame's alpha times its parents', up to one that ignores its parents' (SimpleFrameAPI, frames only;
-- SecretReturnsForAspect Alpha: a secret on the way makes the answer one). A frame whose own alpha is secret refuses it
-- (seen with /sab raid); whether one inside such a frame does was not seen: __childAlphaRefused, for both to be tested.
__childAlphaRefused = false
function Region:GetEffectiveAlpha()
    assert(self.kind == "Frame", "GetEffectiveAlpha on a " .. tostring(self.kind))
    local a, secret, f = 1, false, self
    while f do
        local own = f.alpha
        if issecretvalue(own) then
            if f == self or __childAlphaRefused then error("Predicate check failed: RequiresScriptObjectAlphaAccess") end
            secret, own = true, __reveal(own)
        end
        a = a * own
        if f.ignoreParentAlpha then break end
        f = f.parent
    end
    if secret then return __secret(a) end
    return a
end
function Region:SetClampedToScreen() end
function Region:SetMovable() end
function Region:RegisterForDrag() end
function Region:EnableMouse(v) self.mouse = v end
function Region:StartMoving() self.moving = true end
function Region:StopMovingOrSizing() self.moving, self.sizing = nil, nil end
function Region:SetScript(name, fn) self.scripts[name] = fn end
-- Forever blocks the combat log for addons, with a popup naming the addon.
local FORBIDDEN_EVENTS = { COMBAT_LOG_EVENT_UNFILTERED = true }
function Region:RegisterEvent(e)
    assert(not FORBIDDEN_EVENTS[e], e .. " is blocked for addons on Forever")
    self.events[e] = true
end
-- A unit event registered for a unit only reaches the frame for that unit.
function Region:RegisterUnitEvent(e, unit)
    assert(not FORBIDDEN_EVENTS[e], e .. " is blocked for addons on Forever")
    assert(type(unit) == "string", "RegisterUnitEvent needs a unit")
    self.events[e] = unit
end
function Region:UnregisterEvent(e) self.events[e] = nil end
function Region:UnregisterAllEvents() self.events = {} end
function Region:IsEventRegistered(e) return self.events[e] end
function Region:SetTexture(file, wh, wv) self.file, self.wrap, self.wrapV, self.color, self.atlas = file, wh, wv or wh, nil, nil end
function Region:SetColorTexture(r, g, b, a) self.file, self.color, self.atlas = "SOLID", { r, g, b, a or 1 }, nil end
function Region:GetTexCoord()
    local tc = self.tc or { 0, 1, 0, 1 }
    return tc[1], tc[2], tc[3], tc[4]
end
-- The texture's file (its ID, as the client answers), or nil.
function Region:GetTexture()
    if self.file == "SOLID" then return nil end
    return self.file
end
-- The client keeps one alpha for a texture: SetVertexColor's fourth value is the same alpha SetAlpha sets (seen in game:
-- the shield's sheen, given 0.16 here and then faded in with SetAlpha(1), drew opaque). So the mock keeps it in alpha.
function Region:SetVertexColor(r, g, b, a)
    self.vc, self.grad = { r, g, b, 1 }, nil
    if a ~= nil then self.alpha = a end
end
-- One alpha per region, as SetVertexColor's fourth value and SetAlpha set the same thing.
function Region:GetVertexColor() return self.vc[1], self.vc[2], self.vc[3], self.alpha end
function Region:SetGradient(_, c1, c2)
    self.grad = { { c1:GetRGBA() }, { c2:GetRGBA() } }
end
function Region:SetBlendMode(m) self.blend = m end
function Region:GetBlendMode() return self.blend or "BLEND" end
function Region:GetAtlas() return self.atlas end
function Region:SetDesaturated(v) self.desaturated = v and true or false end
function Region:SetHorizTile(v) self.horizTile = v end
function Region:SetVertTile(v) self.vertTile = v end
-- A texture showing an atlas drew nothing at all in game once given texture coordinates (the editor's taller frames:
-- every slice of the frame art cut that way was missing). A slice of an atlas is its file (C_Texture.GetAtlasInfo) with
-- coordinates, as FlareUI cuts Forever's unit frame art.
function Region:SetTexCoord(l, r, t, b)
    assert(not self.atlas, "SetTexCoord on a texture showing an atlas (" .. tostring(self.atlas) .. "): drew nothing in game")
    self.tc = { l, r, t, b }
end
function Region:SetRotation(rad) self.rotation = rad end
function Region:SetDrawLayer(layer, sub) self.layer, self.sub = layer, sub or 0 end
function Region:SetSnapToPixelGrid() end
function Region:SetTexelSnappingBias() end
function Region:SetFont(path, size, flags)
    self.fontPath, self.fontSize, self.fontFlags = path, size, flags
    return true
end
function Region:GetFont()
    if self.fontObject and not self.fontPath then return self.fontObject:GetFont() end
    return self.fontPath or "Fonts\\FRIZQT__.TTF", self.fontSize or 12, self.fontFlags or ""
end
-- A font object; GetFont then answers with its font, as in the client, not any SetTextHeight.
function Region:SetFontObject(object)
    assert(type(object) == "table" and object.GetFont, "SetFontObject needs a font object")
    self.fontObject, self.fontPath, self.fontFlags = object, nil, nil
    self.fontSize = select(2, object:GetFont())
end
function Region:GetFontObject() return self.fontObject end
function Region:SetTextHeight(h) self.textHeight = h end
-- The height of a line as drawn (SetTextHeight's, else the font's), and the font's size set to a number of pixels.
function Region:GetLineHeight() return self.fontHeight or self.textHeight or self.fontSize or 12 end
function Region:SetFontHeight(h)
    assert(type(h) == "number" and h > 0, "SetFontHeight needs a height")
    self.fontHeight = h
end
function Region:SetShadowColor(r, g, b, a) self.shadowColor = { r, g, b, a or 1 } end
function Region:GetShadowColor() return unpack(self.shadowColor or { 0, 0, 0, 1 }) end
function Region:SetShadowOffset(x, y) self.shadowOffset = { x, y } end
function Region:GetShadowOffset() return unpack(self.shadowOffset or { 0, 0 }) end
-- A FontString has one alpha too: the text colour's is the one SetAlpha sets (seen in game: a copy of a faded name,
-- given its GetTextColor, drew invisible).
function Region:SetTextColor(r, g, b, a)
    self.textColor = { r, g, b }
    if a ~= nil then self.alpha = a end
end
-- Until a colour is set, the font object's own, as the client answers: the Normal ones gold, Disable grey, the rest white.
function Region:GetTextColor()
    local t = self.template or ""
    local c = self.textColor or (t:find("^GameFontNormal") and { 1, 0.82, 0 })
        or (t:find("^GameFontDisable") and { 0.5, 0.5, 0.5 }) or { 1, 1, 1 }
    local a = self.alpha
    if a == nil then a = 1 end
    return c[1], c[2], c[3], a
end
function Region:SetJustifyH(j) self.justifyH = j end
function Region:GetJustifyH() return self.justifyH or "CENTER" end
function Region:SetJustifyV(j) self.justifyV = j end
function Region:GetJustifyV() return self.justifyV or "MIDDLE" end
function Region:SetWordWrap(v) self.wordWrap = v end
function Region:SetMaxLines(n) self.maxLines = n end
-- Forever's FontString answers with CanWordWrap; it has no GetWordWrap (SimpleFontStringAPIDocumentation).
function Region:CanWordWrap() return self.wordWrap ~= false end
function Region:SetToplevel() end
function Region:SetChecked(v) self.checked = not not v end
function Region:GetChecked() return self.checked end
function Region:SetText(t) self.text = t end
function Region:GetText() return self.text end
function Region:SetFormattedText(fmt, ...) self.text = string.format(fmt, ...) end
function Region:GetStringWidth()
    local plain = (self.text or ""):gsub("|c%x%x%x%x%x%x%x%x", ""):gsub("|r", "")
    return #plain * (self.fontSize or 12) * 0.55
end
-- Wrapped over its width, if it has one, a line per width's worth of text.
function Region:GetStringHeight()
    local lines = 1
    if self.w and self.w > 0 then lines = math.max(1, math.ceil(self:GetStringWidth() / self.w)) end
    return lines * (self.fontSize or 12)
end
function Region:CreateTexture(_, layer, _, sub) return NewRegion("Texture", self, layer, sub) end
function Region:CreateMaskTexture(_, layer, _, sub) return NewRegion("MaskTexture", self, layer, sub) end
function Region:GetObjectType() return self.kind end
function Region:GetRegions()
    local out = {}
    for _, r in ipairs(__regions) do
        if r.parent == self and r.kind ~= "Frame" then out[#out + 1] = r end
    end
    return unpack(out)
end
-- Masks: as in the client, only textures take them, only mask textures can be one, and a texture
-- cannot take the same mask twice.
function Region:AddMaskTexture(mask)
    assert(self.kind == "Texture", "AddMaskTexture on a " .. self.kind)
    assert(mask and mask.kind == "MaskTexture", "AddMaskTexture needs a MaskTexture")
    self.masks = self.masks or {}
    for _, m in ipairs(self.masks) do assert(m ~= mask, "mask already added") end
    self.masks[#self.masks + 1] = mask
end
function Region:RemoveMaskTexture(mask)
    for i, m in ipairs(self.masks or {}) do
        if m == mask then table.remove(self.masks, i) return end
    end
end
-- Font objects the game defines; the client errors on any other name.
local FONT_OBJECTS = {
    GameFontNormal = true, GameFontNormalSmall = true, GameFontNormalLarge = true, GameFontNormalHuge = true,
    GameFontHighlight = true, GameFontHighlightSmall = true, GameFontHighlightLarge = true,
    GameFontHighlightHuge = true, GameFontDisableSmall = true,
    GameFontHighlightMedium = true, -- Edit Mode's setting rows' (Blizzard_EditMode/Shared/EditModeTemplates.xml)
    TextStatusBarText = true, WhiteLargeNumberFont = true,
}
function Region:CreateFontString(_, layer, template)
    assert(template == nil or FONT_OBJECTS[template], "unknown font object " .. tostring(template))
    local fs = NewRegion("FontString", self, layer, 0)
    fs.template = template -- for drawing it (editor_shot.py)
    return fs
end

-- Rect relative to the region's parent, top-left origin, y down.
function Region:Rect()
    local pw, ph = 600, 30
    if self.parent and self.parent.w then pw, ph = self.parent.w, self.parent.h end
    local w, h = self.w, self.h
    if self.kind == "FontString" then
        w, h = self:GetStringWidth(), (self.fontSize or 12)
    end
    local left, right, cx, top, bottom, cy
    for p, a in pairs(self.points) do
        local ax, ay
        local rel = a.rel
        if rel and rel ~= self.parent and rel.kind == "Texture" and rel.parent == self.parent then
            -- On another texture of the same frame (a liquid layer's caps on its main texture), as the client lays it.
            local rl, rt, rw, rh = rel:Rect()
            ax, ay = anchorPos(a.relPoint, rw, rh)
            ax, ay = ax + rl, ay + rt
        else
            ax, ay = anchorPos(a.relPoint, pw, ph)
        end
        local x, y = ax + a.x, ay - a.y
        if p:find("LEFT") then left = x elseif p:find("RIGHT") then right = x else cx = x end
        if p:find("TOP") then top = y elseif p:find("BOTTOM") then bottom = y else cy = y end
    end
    if left and right then w = right - left
    elseif right then left = right - w
    elseif not left then left = (cx or 0) - w / 2 end
    if top and bottom then h = bottom - top
    elseif bottom then top = bottom - h
    elseif not top then top = (cy or 0) - h / 2 end
    return left, top, w, h
end

UIParent = NewRegion("Frame", nil, "BACKGROUND", 0)
UIParent.w, UIParent.h = 1920, 1080

-- The settings row templates (Blizzard_SettingControls.xml). Their Init reads the row's initializer
-- back through GetElementData, which the game's list (or a canvas of ours) puts on the frame, and
-- registers callbacks that Release drops, so a row is not initialised twice without a Release.
local ROW_TEMPLATES = {
    SettingsCheckboxControlTemplate = true, SettingsSliderControlTemplate = true,
    SettingsDropdownControlTemplate = true, SettingButtonControlTemplate = true,
    SettingsListSectionHeaderTemplate = true,
}
local TEMPLATES = { MinimalScrollBar = true, UIPanelButtonTemplate = true, UIRadioButtonTemplate = true,
                    UICheckButtonTemplate = true, MinimalSliderWithSteppersTemplate = true,
                    ButtonFrameTemplate = true, BackdropTemplate = true, RogueComboPointTemplate = true,
                    InputBoxTemplate = true,
                    -- The Edit Mode dialog's border and close button (Blizzard_EditMode/Shared/EditModeDialogs.xml).
                    DialogBorderTranslucentTemplate = true, UIPanelCloseButton = true }
-- The game's slider with steppers (Blizzard_SharedXML, MinimalSliderWithSteppersMixin): Init(value, min, max, steps),
-- callbacks on its value changing (RegisterCallback with the mixin's Event.OnValueChanged), SetValue kept in range and
-- calling them when the value changes, as the slider's OnValueChanged does in the client.
MinimalSliderWithSteppersMixin = { Event = { OnValueChanged = "OnValueChanged" }, Label = { Right = 1 } }
local function makeStepperSlider(f)
    function f:Init(value, lo, hi, steps)
        assert(type(lo) == "number" and type(hi) == "number" and lo < hi, "Init(value, min, max, steps)")
        assert(type(steps) == "number" and steps > 0, "Init needs a step count")
        self.min, self.max, self.steps = lo, hi, steps
        self:SetValue(value)
    end
    function f:RegisterCallback(event, fn, owner)
        assert(event == MinimalSliderWithSteppersMixin.Event.OnValueChanged, "unknown slider event " .. tostring(event))
        assert(owner ~= nil, "RegisterCallback needs an owner")
        self.callbacks = self.callbacks or {}
        self.callbacks[#self.callbacks + 1] = { fn, owner }
    end
    function f:SetValue(v)
        assert(self.min, "SetValue before Init")
        v = math.max(self.min, math.min(self.max, v))
        if v == self.value then return end
        self.value = v
        for _, c in ipairs(self.callbacks or {}) do c[1](c[2], v) end
    end
    function f:GetValue() return self.value end
    -- As the client's (MinimalSlider.lua): greys the slider and turns its steppers off.
    function f:SetEnabled(on)
        assert(type(on) == "boolean", "SetEnabled(enabled)")
        self.sliderEnabled = on
    end
    function f:IsSliderEnabled() return self.sliderEnabled ~= false end
end
-- A combo point (Blizzard_UnitFrame, RogueComboPointMixin): lit or not (isFull), with an animation or at once.
local function makeComboPoint(f)
    for _, key in ipairs({ "BGActive", "BGInactive", "IconUncharged" }) do f[key] = f:CreateTexture(nil, "ARTWORK") end
    for _, key in ipairs({ "unchargedEmptyToUnchargedFull", "unchargedFullToUnchargedEmpty" }) do
        f[key] = { IsPlaying = function(self) return self.playing or false end }
    end
    local function Set(full, how)
        assert(not issecretvalue(full), "a combo point compares its state: a secret only untainted")
        if f.isFull == full and f.isCharged == false then return end
        f.isFull, f.isCharged, f.how = full, false, how
        f.IconUncharged.alpha, f.BGActive.alpha, f.BGInactive.alpha = full and 1 or 0, full and 1 or 0, full and 0 or 1
    end
    function f:Setup() self.isFull, self.isCharged = nil, nil; self:Show() end
    function f:SetActive(full) Set(full, "animated") end
    function f:SetActiveNoAnimation(full) Set(full, "at once") end
end
local RowTemplate = {}
function RowTemplate.Init(self, initializer)
    assert(self.GetElementData and self:GetElementData() == initializer, "row Init without its GetElementData")
    assert(not self.initialized, "row initialised again without Release")
    self.initialized, self.initializer = true, initializer
    local setting = initializer.data.setting
    self.value = setting and setting:GetValue()
end
function RowTemplate.Release(self) self.initialized = false end

local function insideOpenSettings(f)
    while f do
        if f == __settingsPanel then return __settingsPanel.shown end
        f = f.parent
    end
end

-- The game's BackdropTemplate (Blizzard_SharedXML/Backdrop.lua): SetBackdrop lays its pieces out as textures of the
-- frame in its BACKGROUND layer and hands each its file with SetTexture (so a file ID or a path), SetBackdropColor tints
-- the centre and SetBackdropBorderColor the edges, with SetVertexColor. The corners are left out here; each edge is
-- drawn a fifth of edgeSize thick, about the visible line of a tooltip border, so editor_shot.py can show it.
local function makeBackdrop(f)
    function f:SetBackdrop(info)
        assert(type(info) == "table", "SetBackdrop(backdropInfo)")
        assert(info.edgeFile or info.bgFile, "a backdrop with neither edgeFile nor bgFile")
        for _, file in ipairs({ info.edgeFile or false, info.bgFile or false }) do
            assert(file == false or type(file) == "number" or type(file) == "string", "backdrop file: a file ID or path")
        end
        self.backdropInfo = info
        local size = info.edgeSize or 39
        if info.bgFile then
            local i = info.insets or {}
            self.Center = self.Center or NewRegion("Texture", self, "BACKGROUND", -8)
            self.Center:SetPoint("TOPLEFT", i.left or 0, -(i.top or 0))
            self.Center:SetPoint("BOTTOMRIGHT", -(i.right or 0), i.bottom or 0)
            self.Center:SetTexture(info.bgFile)
        end
        if info.edgeFile then
            local thick = math.max(1, size / 5)
            local edges = {
                TopEdge = { "TOPLEFT", "TOPRIGHT", "h" }, BottomEdge = { "BOTTOMLEFT", "BOTTOMRIGHT", "h" },
                LeftEdge = { "TOPLEFT", "BOTTOMLEFT", "w" }, RightEdge = { "TOPRIGHT", "BOTTOMRIGHT", "w" },
            }
            for name, e in pairs(edges) do
                local t = self[name] or NewRegion("Texture", self, "BACKGROUND", -7)
                t:SetPoint(e[1])
                t:SetPoint(e[2])
                if e[3] == "h" then t:SetHeight(thick) else t:SetWidth(thick) end
                t:SetTexture(info.edgeFile)
                self[name] = t
            end
        end
    end
    function f:SetBackdropColor(r, g, b, a)
        assert(self.Center, "SetBackdropColor without a bgFile")
        self.Center:SetVertexColor(r, g, b, a)
        self.backdropColor = { r, g, b, a or 1 }
    end
    function f:SetBackdropBorderColor(r, g, b, a)
        assert(self.TopEdge, "SetBackdropBorderColor without an edgeFile")
        for _, name in ipairs({ "TopEdge", "BottomEdge", "LeftEdge", "RightEdge" }) do self[name]:SetVertexColor(r, g, b, a) end
        self.backdropBorderColor = { r, g, b, a or 1 }
    end
end

-- A model frame (SimpleModelAPI): the model by file ID or path, its facing and its alpha, as Forever's docs list them.
function __makeModel(f)
    f.kind, f.modelAlpha, f.facing = "PlayerModel", 1, 0
    function f:SetModel(asset)
        assert(type(asset) == "number" or type(asset) == "string", "SetModel: a file ID or path")
        self.model = asset
    end
    function f:SetFacing(radians) assert(type(radians) == "number", "SetFacing: radians"); self.facing = radians end
    function f:GetFacing() return self.facing end
    function f:SetModelAlpha(a)
        assert(type(a) == "number" and a >= 0 and a <= 1, "SetModelAlpha: 0 to 1")
        self.modelAlpha = a
    end
    function f:GetModelAlpha() return self.modelAlpha end
end

-- An edit box (EditBoxAPI): its text, a letter limit, and keyboard focus, one box at a time (__focus). __type(box, text)
-- types into it as a player would (taking focus, kept to its limit), __key(box, "ENTER" or "ESCAPE") presses a key in it,
-- running its scripts as the client does; ClearFocus runs OnEditFocusLost.
__focus = nil
local function makeEditBox(f)
    f.kind2, f.text, f.maxLetters = "EditBox", "", 0
    function f:SetText(t) assert(type(t) == "string", "EditBox:SetText(text)"); self.text = t end
    function f:GetText() return self.text end
    function f:SetAutoFocus(on) self.autoFocus = on end
    function f:SetMaxLetters(n) assert(type(n) == "number", "SetMaxLetters(n)"); self.maxLetters = n end
    function f:HasFocus() return __focus == self end
    -- The highlighted text, from start to stop (0, 0 for none; the template highlights it all on focus).
    function f:HighlightText(start, stop) self.highlight = { start or 0, stop or -1 } end
    function f:SetFocus() __focus = self end
    function f:ClearFocus()
        if __focus ~= self then return end
        __focus = nil
        if self.scripts.OnEditFocusLost then self.scripts.OnEditFocusLost(self) end
    end
end
function __type(box, text)
    if __focus ~= box then
        if __focus then __focus:ClearFocus() end
        __focus = box
    end
    -- Letters, not bytes, as the client counts them.
    if box.maxLetters > 0 then
        local n = 0
        for at in text:gmatch("()[^\128-\191]") do
            n = n + 1
            if n > box.maxLetters then text = text:sub(1, at - 1) break end
        end
    end
    box.text = text
end
function __key(box, key)
    local script = key == "ENTER" and "OnEnterPressed" or key == "ESCAPE" and "OnEscapePressed"
    assert(script, "__key: ENTER or ESCAPE")
    if box.scripts[script] then box.scripts[script](box) end
end

function CreateFrame(frameType, name, parent, template)
    assert(template == nil or ROW_TEMPLATES[template] or TEMPLATES[template], "unknown template " .. tostring(template))
    assert(template ~= "InputBoxTemplate" or frameType == "EditBox", "InputBoxTemplate is an EditBox's")
    local f = NewRegion("Frame", parent, "BACKGROUND", 0)
    __frames[#__frames + 1] = f
    if name then _G[name], f.name = f, name end
    if frameType == "EditBox" then makeEditBox(f) end
    if frameType == "StatusBar" then __makeStatusBar(f) end
    if frameType == "PlayerModel" then __makeModel(f) end
    if template == "BackdropTemplate" then makeBackdrop(f) end
    if template == "MinimalSliderWithSteppersTemplate" then makeStepperSlider(f) end
    if template == "RogueComboPointTemplate" then makeComboPoint(f) end
    if ROW_TEMPLATES[template] then
        f.rowTemplate, f.Init, f.Release = template, RowTemplate.Init, RowTemplate.Release
    end
    -- The game's window: background, inset, a title and a close button that hides it.
    if template == "ButtonFrameTemplate" then
        f.Bg = NewRegion("Texture", f, "BACKGROUND", 0)
        f.Bg:SetPoint("TOPLEFT", 2, -21)
        f.Inset = CreateFrame("Frame", nil, f)
        f.CloseButton = CreateFrame("Button", nil, f)
        f.CloseButton.scripts.OnClick = function() f:Hide() end
        function f:SetTitle(text) self.title = text end
    end
    -- With the gamepad UI on, Forever's SmartNavigation hooks CreateFrame and, for a frame made
    -- inside the open settings panel, rebuilds the panel's navigation state from the caller's code,
    -- which then gets the panel's protected close blocked.
    if insideOpenSettings(parent) then __builtInOpenPanel = true end
    return f
end

local Color = {}
Color.__index = Color
function Color:SetRGBA(r, g, b, a) self.r, self.g, self.b, self.a = r, g, b, a end
function Color:GetRGBA() return self.r, self.g, self.b, self.a end
function CreateColor(r, g, b, a) return setmetatable({ r = r, g = g, b = b, a = a or 1 }, Color) end

__player.class, __player.faction = "PALADIN", "Alliance"
__player.name, __player.realm = "Testchar", "Mockrealm"
-- Like the client, UnitName gives no realm for your own character; GetRealmName has it. On Forever
-- the second value is the character's surname: set __player.surname for that.
-- A party or raid member's unit (party1..4, raid1..40): its __units entry, or nil. A raid unit can be the player's own
-- (isMe: UnitIsUnit with "player" says so).
function __groupUnit(unit)
    if type(unit) ~= "string" or not (unit:match("^party%d$") or unit:match("^raid%d+$")) then return nil end
    return __units[unit]
end
function UnitName(unit)
    if unit == "player" then return __player.name, __player.surname end
    if __identitySecret[unit] then return __secret() end
    if unit == "target" and __target then return __target.name end
    local u = (unit == "mouseover" or unit == "softenemy" or (type(unit) == "string" and unit:match("^nameplate%d+$")))
        and __units[unit]
    if u then return u.name end
    -- A party or raid member: { name, realm } on __units.partyN or raidN; the realm only for one from another realm.
    local member = __groupUnit(unit)
    if member then return member.name, member.realm end
end
-- Units whose identity is secret (in an instance or battleground): __identitySecret[unit] = true. Their names are
-- secret, and so is the width of a menu title showing one (see __openUnitMenu).
__identitySecret = {}
C_Secrets = {
    ShouldUnitIdentityBeSecret = function(unit)
        assert(type(unit) == "string", "ShouldUnitIdentityBeSecret(unit)")
        return __identitySecret[unit] == true
    end,
}
-- The game's controller interface (Blizzard_SharedXML InputUtil.IsGamepadUIEnabled): __gamepadUI = true turns it on.
__gamepadUI = false
C_InputInterfaceStyle = {
    GetCurrentStyle = function()
        return __gamepadUI and Enum.InputDeviceInterfaceType.Gamepad or Enum.InputDeviceInterfaceType.Mkb
    end,
}
function GetRealmName() return __player.realm end
-- Other units than the player: the target is __target, the rest __units[unit] (focus, targettarget, pet...). Each
-- has its class (__secret() for one kept secret), reaction and isOtherPlayer.
__units = {}
local function other(unit)
    if unit == "target" then return __target end
    return __units[unit]
end
function UnitClass(unit)
    if unit == "player" then return "Paladin", __player.class end
    local u = other(unit)
    return u and "Other", u and u.class
end
function UnitIsPlayer(unit)
    if unit == "player" then return true end
    local u = other(unit)
    return u ~= nil and u.isOtherPlayer or false
end
-- Whether a unit is online: false for one that is not there, as in game for an empty party slot (/sab party), and for
-- one with offline set.
function UnitIsConnected(unit)
    if unit == "player" then return true end
    local u = other(unit)
    return u ~= nil and not u.offline
end
function UnitReaction(unit) local u = other(unit); return u and u.reaction or nil end
-- Whether another player tagged the unit (tapDenied on its entry), and whether a player controls it (players, pets).
function UnitIsTapDenied(unit) local u = other(unit); return u ~= nil and u.tapDenied or false end
function UnitPlayerControlled(unit)
    if unit == "player" or unit == "pet" then return true end
    local u = other(unit)
    return u ~= nil and (u.isOtherPlayer or u.isPlayer or u.controlled) or false
end
function UnitFactionGroup() return __player.faction end
RAID_CLASS_COLORS = {
    PALADIN = { r = 0.96, g = 0.55, b = 0.73 }, MAGE = { r = 0.25, g = 0.78, b = 0.92 },
    DRUID = { r = 1.00, g = 0.49, b = 0.04 }, PRIEST = { r = 1.00, g = 1.00, b = 1.00 },
    WARLOCK = { r = 0.53, g = 0.53, b = 0.93 }, WARRIOR = { r = 0.78, g = 0.61, b = 0.43 },
    ROGUE = { r = 1.00, g = 0.96, b = 0.41 },
}

-- Secret values (Forever runs the Midnight API): health and power are secret to addons, in and out of
-- combat. __secret() makes one. As in the client, arithmetic, ordering and math functions on them
-- fail. Lua 5.1 cannot make == or a truth test fail on a table, so those slip through here.
local SecretValue = {}
-- A secret can carry the value it stands for, which only the mock reads back (__reveal), for drawing what the client
-- would draw from it (a frame's alpha from a curve).
local secretValues = setmetatable({}, { __mode = "k" })
function __secret(v)
    local s = setmetatable({}, SecretValue)
    secretValues[s] = v
    return s
end
function issecretvalue(v) return getmetatable(v) == SecretValue end
function __reveal(v)
    if issecretvalue(v) then return secretValues[v] end
    return v
end

function GetTime() return __now end
floor = math.floor

C_Timer = {}
-- Strict like the real client: the callback must be a Lua function. Game API functions are C
-- functions there and get rejected, so the mock rejects them too.
local C_FUNCTIONS = {}
function C_Timer.After(d, fn)
    assert(type(d) == "number", "Usage: C_Timer.After(seconds, callback)")
    assert(type(fn) == "function" and not C_FUNCTIONS[fn], "bad argument #2 (Usage: C_Timer.After(seconds, callback))")
    __timers[#__timers + 1] = { at = __now + d, fn = fn }
end
function __markCFunctions()
    for _, name in ipairs({ "UnitHealth", "UnitHealthMax", "UnitPower", "UnitPowerMax", "Screenshot" }) do
        C_FUNCTIONS[_G[name]] = true
    end
end
function C_Timer.NewTicker(d, fn)
    local t = { cancelled = false }
    function t:Cancel() self.cancelled = true end
    local function tick()
        if t.cancelled then return end
        fn()
        C_Timer.After(d, tick)
    end
    C_Timer.After(d, tick)
    return t
end

UISpecialFrames = {}
function ButtonFrameTemplate_HidePortrait(f) f.portraitHidden = true end
function ButtonFrameTemplate_HideButtonBar(f) f.buttonBarHidden = true end
-- Forever's build.
__interface = 16001
function GetBuildInfo() return "1.0.0", "1", "Nov 1 2026", __interface end
NUM_CHAT_WINDOWS = 1
ChatFrame1 = NewRegion("Frame", nil)
DEFAULT_CHAT_FRAME = { AddMessage = function(_, m) __chat[#__chat + 1] = m end }
SlashCmdList = {}
function wipe(t) for k in pairs(t) do t[k] = nil end return t end
function strlower(s) return s:lower() end
function strtrim(s) return (s:gsub("^%s+", ""):gsub("%s+$", "")) end
function strsplit(sep, s, n)
    local out, start = {}, 1
    while true do
        if n and #out == n - 1 then out[#out + 1] = s:sub(start); break end
        local i = s:find(sep, start, true)
        if not i then out[#out + 1] = s:sub(start); break end
        out[#out + 1] = s:sub(start, i - 1)
        start = i + 1
    end
    return unpack(out)
end

-- The client's shows the error and carries on; the mock's raises it, so a test sees it.
function geterrorhandler() return function(err) error(err, 0) end end

function hooksecurefunc(t, method, fn)
    local orig = t[method]
    t[method] = function(...)
        local r = orig(...)
        fn(...)
        return r
    end
end

function Region:GetAlpha() return self.alpha end
function Region:GetDrawLayer() return self.layer, self.sub end
-- A named frame's debug name is its name, as in the client.
function Region:GetDebugName() return self.debugName or self.name or "?" end

function Region:SetUsingParentLevel(v) self.useParentLevel = v end
-- Atlases by name; __missingAtlases[name] makes one fail, as an atlas the client does not have.
__missingAtlases = {}
function Region:SetAtlas(name, useSize)
    assert(type(name) == "string", "SetAtlas needs an atlas name")
    if __missingAtlases[name] then return false end
    self.atlas, self.file, self.color = name, nil, nil
    return true
end
-- Where an atlas's pixels are in its file (C_Texture.GetAtlasInfo): each atlas fills a file of its own here, at
-- __atlasSizes[name] (64 x 64 if not given; the frame art about as captured). None for a missing one.
__atlasSizes = {
    ["UI-HUD-UnitFrame-Player-PortraitOn"] = { 194, 68 },
    ["UI-HUD-UnitFrame-Target-PortraitOn"] = { 194, 68 },
    ["UI-HUD-UnitFrame-TargetofTarget-PortraitOn"] = { 120, 49 },
    ["UI-HUD-UnitFrame-Party-PortraitOn"] = { 120, 49 },
    -- The glows over the art (Forever's sheet: mod-forever-ui's atlas table).
    ["UI-HUD-UnitFrame-Player-PortraitOn-InCombat"] = { 198, 71 },
    ["UI-HUD-UnitFrame-Player-PortraitOn-Status"] = { 198, 71 },
}
C_Texture = {
    GetAtlasInfo = function(name)
        assert(type(name) == "string", "GetAtlasInfo needs an atlas name")
        if __missingAtlases[name] then return nil end
        local size = __atlasSizes[name] or { 64, 64 }
        return { width = size[1], height = size[2], leftTexCoord = 0, rightTexCoord = 1, topTexCoord = 0,
                 bottomTexCoord = 1, file = 100000 + (function() local n = 0; for i = 1, #name do n = n + name:byte(i) * i end; return n end)() }
    end,
}
function SetPortraitTexture(tex, unit)
    assert(tex and tex.kind == "Texture", "SetPortraitTexture needs a texture")
    tex.portrait = unit
end
function UnitLevel() return 10 end
-- Screenshots: each call is counted; the test fires SCREENSHOT_SUCCEEDED itself.
__screenshots = 0
function Screenshot() __screenshots = __screenshots + 1 end
__cvars = { screenshotFormat = "jpg" }
function GetCVar(name) return __cvars[name] end
function SetCVar(name, value) __cvars[name] = tostring(value) end
-- The player frame's name text, first name and surname on Forever.
PlayerName = NewRegion("FontString", UIParent)
PlayerName.text = "Hotdog Hootsman"
function Region:SetEnabled(v) self.enabled = not not v end
function Region:IsEnabled() return self.enabled ~= false end
function Region:SetClipsChildren(v) self.clipsChildren = v end

-- A StatusBar: a value in a range and a fill texture. Values can be secrets, which the bar takes
-- and hands back as they are, like the client; SetValue takes an interpolation as on Forever.
local StatusBar = {}
function __makeStatusBar(b)
    b.min, b.max, b.value = 0, 1, 0
    b.fill = b:CreateTexture(nil, "ARTWORK")
    for k, fn in pairs(StatusBar) do b[k] = fn end
end
function StatusBar:SetMinMaxValues(lo, hi) self.min, self.max = lo, hi end
function StatusBar:GetMinMaxValues() return self.min, self.max end
function StatusBar:SetValue(v, interpolation) self.value, self.interpolation = v, interpolation end
function StatusBar:GetValue() return self.value end
function StatusBar:GetStatusBarTexture() return self.fill end
function StatusBar:SetStatusBarColor(r, g, b) self.barColor = { r, g, b } end
function StatusBar:GetStatusBarColor()
    local c = self.barColor or { 1, 1, 1 }
    return c[1], c[2], c[3], 1
end
function StatusBar:SetReverseFill(v)
    assert(type(v) == "boolean", "Usage: SetReverseFill(isReverseFill)")
    self.reverse = v
end
function StatusBar:GetReverseFill() return self.reverse or false end
function StatusBar:SetOrientation(o)
    assert(o == "HORIZONTAL" or o == "VERTICAL", "Usage: SetOrientation(orientation)")
    self.orientation = o
end
function StatusBar:GetOrientation() return self.orientation or "HORIZONTAL" end
-- A texture, or an atlas's name as the game's cast bar gives (UpdateBarFillTexture): then its fill takes that atlas,
-- at full alpha again (assumed of the client, so a liquid must hide the fill afresh).
function StatusBar:SetStatusBarTexture(t)
    if type(t) == "string" then
        self.fill.atlas, self.fill.file, self.fill.alpha = t, nil, 1
        return
    end
    assert(type(t) == "table" and t.kind == "Texture", "SetStatusBarTexture takes a texture or an atlas name")
    self.fill = t
end
local function NewStatusBar(name, parent, w, h)
    local b = CreateFrame("StatusBar", name, parent)
    b.w, b.h, b.debugName = w, h, name
    return b
end
-- A bar known only by its parentKey, as the pooled party bars and the Personal Resource Display's are: no global name,
-- so GetName answers nil, but GetDebugName still tells where it is.
local function KeyedStatusBar(debugName, parent, w, h)
    local b = CreateFrame("StatusBar", nil, parent)
    b.w, b.h, b.debugName = w, h, debugName
    return b
end

-- Forever's unit frames (Blizzard_UnitFrame/Mainline): the bars sit deep in each frame, and
-- UnitFrame_Initialize also keeps them as .healthbar and .manabar. 124x20 and 124x10, as on Forever.
local function UnitFrame(name, contentKey, mainKey)
    local f = CreateFrame("Frame", name, UIParent)
    local content = CreateFrame("Frame", nil, f)
    local main = CreateFrame("Frame", nil, content)
    f[contentKey], content[mainKey] = content, main
    main.HealthBarsContainer = CreateFrame("Frame", nil, main)
    main.HealthBarsContainer.HealthBar = NewStatusBar(name .. ".HealthBar", main.HealthBarsContainer, 124, 20)
    main.ManaBar = NewStatusBar(name .. ".ManaBar", main, 124, 10)
    -- The masks that shape the bars: the player's health mask is on the container, the rest on the bar.
    main.HealthBarsContainer.HealthBarMask = main.HealthBarsContainer:CreateMaskTexture()
    main.ManaBar.ManaBarMask = main.ManaBar:CreateMaskTexture()
    f.healthbar, f.manabar = main.HealthBarsContainer.HealthBar, main.ManaBar
    -- The health texts: on the container, at the bar's level (OVERLAY), and on the bar as SetBarText puts them
    -- (TextStatusBar: TextString, LeftText, RightText).
    local container, bar = main.HealthBarsContainer, main.HealthBarsContainer.HealthBar
    for key, barKey in pairs({ HealthBarText = "TextString", LeftText = "LeftText", RightText = "RightText" }) do
        local fs = container:CreateFontString(nil, "OVERLAY", "TextStatusBarText")
        container[key], bar[barKey] = fs, fs
        fs:Hide()
    end
    bar.TextString:SetPoint("CENTER", container, "CENTER", 0, 0)
    bar.LeftText:SetPoint("LEFT", container, "LEFT", 2, 0)
    bar.RightText:SetPoint("RIGHT", container, "RIGHT", -5, 0)
    return f
end
-- The game's segments on a bar (StatusBarOverlaySegmentTemplate: a Fill the bar's size, shown through FillMask, which
-- the game lays from the fill's edge as wide as the amount), each hidden while it has nothing to show. keys: which, by
-- default a health bar's (UnitFrameHealPredictionBars_Update's four). frame: kept only on the frame instead, as
-- UnitFrame_Initialize keeps them (the pet's have global names, no parentKey).
function __segments(bar, keys, frame)
    for _, key in ipairs(keys or { "MyHealPredictionBar", "OtherHealPredictionBar", "HealAbsorbBar", "TotalAbsorbBar" }) do
        local segment = CreateFrame("Frame", nil, bar)
        segment.Fill = segment:CreateTexture(nil, "BORDER")
        segment.Fill:SetAtlas("UI-HUD-UnitFrame-Player-PortraitOn-Bar-Health-Status")
        segment.FillMask = segment:CreateMaskTexture()
        if frame then frame[key:sub(1, 1):lower() .. key:sub(2)] = segment else bar[key] = segment end
        segment:Hide()
    end
end
PlayerFrame = UnitFrame("PlayerFrame", "PlayerFrameContent", "PlayerFrameContentMain")
-- The player's health-loss animation: a red bar beside the health bar, shown for a moment after damage
-- (AnimatedHealthLossMixin, which stores itself on the health bar).
do
    local container = PlayerFrame.healthbar.parent
    local loss = NewStatusBar("PlayerFrame.HealthBarAnimatedLoss", container, 124, 20)
    container.PlayerFrameHealthBarAnimatedLoss = loss
    PlayerFrame.healthbar.AnimatedLossBar = loss
    loss:Hide()
    -- The client's prediction of the player's own heals and others' (PlayerFrame.xml): bar segments with a Fill.
    -- The game hides each while it has nothing to show (CompactUnitFrameUtil_UpdateFillBar's way).
    -- Its absorb segments (a Fill, and a tiled overlay on the shield's, shadows on the heal absorb's) and the glows at
    -- the bar's ends when the shield is more than the missing health, or the heal absorb more than the health
    -- (PlayerFrame.xml). The game hides the shield's segment when it has no width.
    __segments(PlayerFrame.healthbar)
    local absorb = PlayerFrame.healthbar.TotalAbsorbBar
    absorb.TiledFillOverlay = absorb:CreateTexture(nil, "BORDER")
    absorb.TiledFillOverlay:SetTexture(5003) -- Shield-Overlay, by file
    local healAbsorb = PlayerFrame.healthbar.HealAbsorbBar
    healAbsorb.LeftShadow = healAbsorb:CreateTexture(nil, "BORDER")
    healAbsorb.RightShadow = healAbsorb:CreateTexture(nil, "BORDER")
    PlayerFrame.healthbar.OverAbsorbGlow = PlayerFrame.healthbar:CreateTexture(nil, "ARTWORK")
    PlayerFrame.healthbar.OverAbsorbGlow:SetTexture(5004) -- Shield-Overshield
    PlayerFrame.healthbar.OverAbsorbGlow:SetBlendMode("ADD")
    PlayerFrame.healthbar.OverAbsorbGlow:Hide()
    PlayerFrame.healthbar.OverHealAbsorbGlow = PlayerFrame.healthbar:CreateTexture(nil, "ARTWORK")
    PlayerFrame.healthbar.OverHealAbsorbGlow:Hide()
    -- The mana a cast will cost, on the power bar (ManaCostPredictionBarTemplate).
    __segments(PlayerFrame.manabar, { "ManaCostPredictionBar" })
end
TargetFrame = UnitFrame("TargetFrame", "TargetFrameContent", "TargetFrameContentMain")
FocusFrame = UnitFrame("FocusFrame", "TargetFrameContent", "TargetFrameContentMain")
__segments(TargetFrame.healthbar)
__segments(FocusFrame.healthbar)
-- The targets of target (TargetFrameMixin:CreateTargetofTarget): .HealthBar 70x11 and .ManaBar 78x7 under Camelot,
-- each with its mask on the bar.
local function TargetOfTarget(name, owner)
    local f = CreateFrame("Button", name, owner)
    f.HealthBar = NewStatusBar(name .. ".HealthBar", f, 70, 11)
    f.ManaBar = NewStatusBar(name .. ".ManaBar", f, 78, 7)
    f.HealthBar.HealthBarMask = f.HealthBar:CreateMaskTexture()
    f.ManaBar.ManaBarMask = f.ManaBar:CreateMaskTexture()
    owner.totFrame = f
    return f
end
TargetFrameToT = TargetOfTarget("TargetFrameToT", TargetFrame)
FocusFrameToT = TargetOfTarget("FocusFrameToT", FocusFrame)
-- The pet's frame (PetFrame.xml): named bars, and masks named after them.
PetFrame = CreateFrame("Button", "PetFrame", UIParent)
PetFrameHealthBar = NewStatusBar("PetFrameHealthBar", PetFrame, 70, 11)
PetFrameManaBar = NewStatusBar("PetFrameManaBar", PetFrame, 77, 7)
PetFrameHealthBarMask = PetFrameHealthBar:CreateMaskTexture()
PetFrameManaBarMask = PetFrameManaBar:CreateMaskTexture()
PetFrame.healthbar, PetFrame.manabar = PetFrameHealthBar, PetFrameManaBar
__segments(PetFrameHealthBar, nil, PetFrame)
-- The cast bars (Blizzard_UIPanels_Game, CastingBarFrame.lua and Mainline/CastingBarFrame.xml on Forever's branch):
-- the player's, a StatusBar of 208x11 (PlayerCastingBarFrame), and the target's and focus's under their frames, 150x10
-- (TargetSpellBarTemplate, the frame's .spellbar, named <frame>SpellBar). Hidden until a cast; their border, spark,
-- flash and text are their own textures. The game fills each from its own OnUpdate; __cast starts a cast as the
-- game's handlers would (the art swapped by atlas name, range set, shown, the events fired), and the bar fills itself,
-- flashes its "full" art when done and fades out.
local function CastBarOf(cb)
    cb.shown = false
    cb.Background = cb:CreateTexture(nil, "BACKGROUND", nil, 2)
    cb.Border = cb:CreateTexture(nil, "ARTWORK", nil, 4)
    cb.Flash = cb:CreateTexture(nil, "OVERLAY", nil, 1)
    cb.Text = cb:CreateFontString(nil, "OVERLAY")
    cb.Spark = cb:CreateTexture(nil, "OVERLAY", nil, 2)
    cb:SetScript("OnUpdate", function(self, dt)
        if self.casting then
            self.v = self.v + dt
            if self.v >= self.maxV then
                self:SetValue(self.maxV)
                self.casting = nil
                self:SetStatusBarTexture("ui-castingbar-full-standard")
                self.fadeIn = 0.5
                return
            end
            self:SetValue(self.v)
        elseif self.channeling then
            self.v = self.v - dt
            if self.v <= 0 then
                self.channeling = nil
                self.fadeIn = 0.5
                return
            end
            self:SetValue(self.v)
        elseif self.fadeIn then
            self.fadeIn = self.fadeIn - dt
            if self.fadeIn <= 0 then
                self.fadeIn = nil
                self:Hide()
            end
        end
    end)
    return cb
end
PlayerCastingBarFrame = CastBarOf(NewStatusBar("PlayerCastingBarFrame", UIParent, 208, 11))
TargetFrameSpellBar = CastBarOf(NewStatusBar("TargetFrameSpellBar", TargetFrame, 150, 10))
FocusFrameSpellBar = CastBarOf(NewStatusBar("FocusFrameSpellBar", FocusFrame, 150, 10))
TargetFrame.spellbar, FocusFrame.spellbar = TargetFrameSpellBar, FocusFrameSpellBar
-- Your cast bar's Edit Mode box (EditModeCastBarSystemMixin:AnchorSelectionFrame, free of the player frame): from its
-- top left to 12 under its bottom right (editModeSelectionBottomOffset), anchored once by the game.
do
    local sel = CreateFrame("Frame", nil, PlayerCastingBarFrame)
    PlayerCastingBarFrame.Selection = sel
    sel:SetPoint("TOPLEFT", PlayerCastingBarFrame, "TOPLEFT", 0, 0)
    sel:SetPoint("BOTTOMRIGHT", PlayerCastingBarFrame, "BOTTOMRIGHT", 0, -12)
    sel:Hide()
end
__castBars = { player = PlayerCastingBarFrame, target = TargetFrameSpellBar, focus = FocusFrameSpellBar }
-- What each unit is casting, for UnitCastingInfo and UnitChannelInfo: { kind, name, trade, guid }, the name secret
-- where asked; trade is its isTradeSkill (the sixth return, as the client's), true, false or secret, and guid the
-- castID (a cast's seventh return), the GUID its events carry; from and to its start and end, in milliseconds (0 to 1000
-- if not given).
__casting = {}
function UnitCastingInfo(unit)
    local c = __casting[unit]
    if c and c.kind == "cast" then
        return c.name, c.name, 136243, c.from or 0, c.to or 1000, c.trade, c.guid, false, 1
    end
end
function UnitChannelInfo(unit)
    local c = __casting[unit]
    if c and c.kind == "channel" then return c.name, c.name, 136243, 0, 1000, c.trade, false, 1 end
end
__castGUID = 0
-- A cast (kind "cast") or channel ("channel") of dur seconds starting on a unit's bar (the player's if none), as the
-- game shows it; "craft" is a crafting cast (isTradeSkill true), "craft secret" one whose isTradeSkill came secret.
function __cast(kind, dur, unit)
    unit = unit or "player"
    local cb = __castBars[unit]
    __castGUID = __castGUID + 1
    local guid = "Cast-" .. __castGUID
    local trade = false
    if kind == "craft" then trade = true elseif kind == "craft secret" then trade = __secret(true) end
    if kind ~= "channel" then kind = "cast" end
    __casting[unit] = { kind = kind, name = "Spell", trade = trade, guid = guid }
    cb:SetStatusBarTexture(kind == "channel" and "ui-castingbar-filling-channel"
        or trade == true and "ui-castingbar-filling-applyingcrafting" or "ui-castingbar-filling-standard")
    cb.maxV, cb.fadeIn = dur, nil
    cb:SetMinMaxValues(0, dur)
    if kind == "channel" then
        cb.v, cb.channeling, cb.casting = dur, true, nil
    else
        cb.v, cb.casting, cb.channeling = 0, true, nil
    end
    cb:SetValue(cb.v)
    if trade == true and unit ~= "player" then
        -- The target's and focus's bars are set up with showTradeSkills false: the game hides them for a trade skill
        -- (HandleCastStart), and does not fill them.
        cb.casting, cb.channeling = nil, nil
        cb:Hide()
    else
        cb:Show()
    end
    __fire(kind == "channel" and "UNIT_SPELLCAST_CHANNEL_START" or "UNIT_SPELLCAST_START", unit, guid, 1)
    return guid
end
-- After an interrupt the game holds the bar for its InterruptSparkAnim (0.1 s), then fills it to full in red
-- (ApplyInterruptFilledState), a channel's as a cast's.
local function InterruptFill(cb)
    C_Timer.After(0.1, function()
        cb.v = cb.maxV
        cb:SetValue(cb.maxV)
    end)
end
-- The cast's end as the game reports it: "done" (succeeded, then stopped), "interrupted", or a channel's "channel
-- done" or "channel interrupted" stop.
function __castEnd(how, guid, unit)
    unit = unit or "player"
    local cb = __castBars[unit]
    __casting[unit] = nil
    if cb.channeling or how == "channel done" or how == "channel interrupted" then
        cb.channeling = nil
        if how == "channel interrupted" then
            cb:SetStatusBarTexture("ui-castingbar-interrupted")
            InterruptFill(cb)
        end
        __fire("UNIT_SPELLCAST_CHANNEL_STOP", unit, guid, 1, how == "channel interrupted" and "Player-1" or nil)
    elseif how == "interrupted" then
        cb.casting = nil
        cb:SetStatusBarTexture("ui-castingbar-interrupted")
        InterruptFill(cb)
        __fire("UNIT_SPELLCAST_INTERRUPTED", unit, guid, 1)
        __fire("UNIT_SPELLCAST_STOP", unit, guid, 1)
    else
        __fire("UNIT_SPELLCAST_SUCCEEDED", unit, guid, 1)
        __fire("UNIT_SPELLCAST_STOP", unit, guid, 1)
    end
    cb.fadeIn = 0.5
end
-- The Personal Resource Display (Blizzard_PersonalResourceDisplay, forever branch): health in a container, power, and
-- the mana a druid's form takes off the power bar (AlternatePowerBar, hidden unless the player is a druid in a form).
-- PersonalResourceStatusBar bars: the plates' art, no mask, texts TextString, LeftText and RightText (TextStatusBar,
-- shown on mouseover or with Edit Mode's bar text). The game hides the frame unless its option is on (nameplateShowSelf).
-- The bar texts' font object (TextStatusBarText, in SharedFonts.xml).
TextStatusBarText = { GetFont = function() return "Fonts\\FRIZQT__.TTF", 10, "OUTLINE" end }
PersonalResourceDisplayFrame = CreateFrame("Frame", "PersonalResourceDisplayFrame", UIParent)
do
    local prd = PersonalResourceDisplayFrame
    prd.HealthBarsContainer = CreateFrame("Frame", nil, prd)
    prd.HealthBarsContainer.healthBar = KeyedStatusBar("PersonalResourceDisplayFrame.HealthBarsContainer.healthBar",
        prd.HealthBarsContainer, 200, 10)
    prd.PowerBar = KeyedStatusBar("PersonalResourceDisplayFrame.PowerBar", prd, 200, 10)
    prd.AlternatePowerBar = KeyedStatusBar("PersonalResourceDisplayFrame.AlternatePowerBar", prd, 200, 10)
    prd.AlternatePowerBar:Hide()
    prd.HealthBarsContainer.healthBar:SetStatusBarColor(0, 1, 0)
    -- Its prediction of the player's own heals: a texture on the bar (UpdateHealthPrediction).
    prd.HealthBarsContainer.healthBar.myHealPrediction =
        prd.HealthBarsContainer.healthBar:CreateTexture(nil, "BORDER", nil, 5)
    prd.HealthBarsContainer.healthBar.myHealPrediction:Hide() -- hidden="true" until the game has a heal to show
    prd.HealthBarsContainer.healthBar.otherHealPrediction =
        prd.HealthBarsContainer.healthBar:CreateTexture(nil, "BORDER", nil, 5)
    prd.HealthBarsContainer.healthBar.otherHealPrediction:Hide()
    -- And of the mana a cast will cost, a texture on the power bar (SetupPowerBar), hidden while there is none.
    prd.PowerBar.ManaCostPredictionBar = prd.PowerBar:CreateTexture(nil, "BORDER", nil, 5)
    prd.PowerBar.ManaCostPredictionBar:Hide()
    prd.PowerBar:SetStatusBarColor(0.1, 0.25, 1)
    prd.AlternatePowerBar:SetStatusBarColor(0, 0, 1)
    for _, bar in ipairs({ prd.HealthBarsContainer.healthBar, prd.PowerBar, prd.AlternatePowerBar }) do
        for _, key in ipairs({ "TextString", "RightText", "LeftText" }) do
            bar[key] = bar:CreateFontString(nil, "OVERLAY", "TextStatusBarText")
            bar[key]:SetFontObject(TextStatusBarText)
            bar[key]:Hide()
        end
        bar.TextString:SetPoint("RIGHT", bar, "RIGHT", -5, 0)
        bar.RightText:SetPoint("RIGHT", bar, "RIGHT", -5, 0)
        bar.LeftText:SetPoint("LEFT", bar, "LEFT", 5, 0)
    end
    prd:Hide()
end
-- The party frames (Shared/PartyFrame.lua, Mainline/PartyFrameTemplates.xml): four pooled member buttons named
-- MemberFrame1..4 on PartyFrame, hidden outside a group. Health 70x10 in a container that holds its mask, mana 74x7
-- with its mask on the bar, and each member's pet with a health bar. The unit is on the frame and, as UnitFrame_SetUnit
-- puts it, on each bar too (party1..4).
PartyFrame = CreateFrame("Frame", "PartyFrame", UIParent)
for i = 1, 4 do
    local name = "PartyFrame.MemberFrame" .. i
    local unit = "party" .. i
    local f = CreateFrame("Button", nil, PartyFrame)
    f.layoutIndex, f.unit, f.unitToken = i, unit, unit
    f.HealthBarContainer = CreateFrame("Frame", nil, f)
    f.HealthBarContainer.HealthBar = KeyedStatusBar(name .. ".HealthBarContainer.HealthBar", f.HealthBarContainer, 70,
        10)
    f.HealthBarContainer.HealthBarMask = f.HealthBarContainer:CreateMaskTexture()
    -- The game's heal prediction and absorb segments on the health bar (PartyFrameTemplates.xml), child frames above it.
    __segments(f.HealthBarContainer.HealthBar)
    f.ManaBar = KeyedStatusBar(name .. ".ManaBar", f, 74, 7)
    f.ManaBar.ManaBarMask = f.ManaBar:CreateMaskTexture()
    f.HealthBarContainer.HealthBar.unit, f.ManaBar.unit = unit, unit
    f.PetFrame = CreateFrame("Button", nil, f)
    f.PetFrame.HealthBar = KeyedStatusBar(name .. ".PetFrame.HealthBar", f.PetFrame, 71, 10)
    f.PetFrame.HealthBar.unit = "partypet" .. i
    -- What a frame of ours takes the place of on a taller member (TallFrames.lua): the art, portrait, name and the
    -- icons on its overlay; the vehicle's art, hidden.
    f.w, f.h = 120, 53
    f.Texture = f:CreateTexture(nil, "BORDER")
    f.Texture:SetAtlas("UI-HUD-UnitFrame-Party-PortraitOn")
    f.VehicleTexture = f:CreateTexture(nil, "BORDER")
    f.VehicleTexture:Hide()
    f.Portrait = f:CreateTexture(nil, "BACKGROUND")
    f.Name = NewRegion("FontString", f)
    f.Name.text = "Member" .. i
    f.PartyMemberOverlay = CreateFrame("Frame", nil, f)
    f.PartyMemberOverlay.LeaderIcon = f.PartyMemberOverlay:CreateTexture(nil, "ARTWORK")
    f.PartyMemberOverlay.LeaderIcon:SetAtlas("UI-HUD-UnitFrame-Player-Group-LeaderIcon")
    f:Hide()
    PartyFrame["MemberFrame" .. i] = f
end
-- The target's portrait, on the frame's container (TargetFrame.xml).
TargetFrame.TargetFrameContainer = CreateFrame("Frame", nil, TargetFrame)
TargetFrame.TargetFrameContainer.Portrait = TargetFrame.TargetFrameContainer:CreateTexture(nil, "BACKGROUND")
-- The pieces of the player and target frames a frame of ours takes the place of (TallFrames.lua): their art, portrait,
-- name, level, the target's banner and the icons round the portrait (PlayerFrame.xml, TargetFrame.xml), all 232 x 100.
do
    local function Icon(parent, key, atlas)
        local t = parent:CreateTexture(nil, "ARTWORK")
        t:SetAtlas(atlas)
        t:SetSize(20, 20)
        t:Hide()
        parent[key] = t
        return t
    end
    PlayerFrame.w, PlayerFrame.h, TargetFrame.w, TargetFrame.h = 232, 100, 232, 100
    local pc = CreateFrame("Frame", nil, PlayerFrame)
    PlayerFrame.PlayerFrameContainer = pc
    pc.FrameTexture = pc:CreateTexture(nil, "BORDER")
    pc.FrameTexture:SetAtlas("UI-HUD-UnitFrame-Player-PortraitOn")
    pc.PlayerPortrait = pc:CreateTexture(nil, "BACKGROUND")
    -- The aggro flash (the threat indicator) and the status glow, shown by the game in combat or resting.
    pc.FrameFlash = pc:CreateTexture(nil, "OVERLAY")
    pc.FrameFlash:SetAtlas("UI-HUD-UnitFrame-Player-PortraitOn-InCombat")
    pc.FrameFlash:Hide()
    pc.AlternatePowerFrameTexture = pc:CreateTexture(nil, "BORDER")
    pc.AlternatePowerFrameTexture:Hide()
    local pmain = PlayerFrame.PlayerFrameContent.PlayerFrameContentMain
    pmain.ManaBarArea = CreateFrame("Frame", nil, pmain)
    pmain.LevelBackgroundCircle = pmain:CreateTexture(nil, "ARTWORK")
    pmain.StatusTexture = pmain:CreateTexture(nil, "OVERLAY")
    pmain.StatusTexture:SetAtlas("UI-HUD-UnitFrame-Player-PortraitOn-Status")
    pmain.StatusTexture:Hide()
    -- The hit numbers over the portrait (CombatFeedback).
    pmain.HitIndicator = CreateFrame("Frame", nil, pmain)
    pmain.HitIndicator.HitText = NewRegion("FontString", pmain.HitIndicator)
    pmain.HitIndicator.HitText:Hide()
    PlayerName.parent = pmain
    PlayerLevelText = NewRegion("FontString", pmain)
    PlayerLevelText.text = "38"
    -- The PvP badge (PlayerPvpBackgroundIconTemplate, scale 0.8) and its timer beside it, on the contextual frame.
    pmain.PvpBackgroundIcon = pmain:CreateTexture(nil, "OVERLAY")
    pmain.PvpBackgroundIcon:SetAtlas("UI-HUD-UnitFrame-SmallCircle-Alliance")
    pmain.PvpBackgroundIcon:SetScale(0.8)
    pmain.PvpBackgroundIcon:Hide()
    local pctx = CreateFrame("Frame", nil, PlayerFrame.PlayerFrameContent)
    PlayerFrame.PlayerFrameContent.PlayerFrameContentContextual = pctx
    PlayerPVPTimerText = NewRegion("FontString", pctx)
    PlayerPVPTimerText:Hide()
    Icon(pctx, "AttackIcon", "UI-HUD-UnitFrame-Player-CombatIcon")
    Icon(pctx, "LeaderIcon", "UI-HUD-UnitFrame-Player-Group-LeaderIcon")

    -- The target's template: the target and the focus.
    local function TargetPieces(frame)
        frame.w, frame.h = 232, 100
        frame.TargetFrameContainer = frame.TargetFrameContainer or CreateFrame("Frame", nil, frame)
        local tc = frame.TargetFrameContainer
        tc.Portrait = tc.Portrait or tc:CreateTexture(nil, "BACKGROUND")
        tc.FrameTexture = tc:CreateTexture(nil, "BORDER")
        tc.FrameTexture:SetAtlas("UI-HUD-UnitFrame-Target-PortraitOn")
        Icon(tc, "BossPortraitFrameTexture", "UI-HUD-UnitFrame-Target-PortraitOn-Boss-Gold")
        local tmain = frame.TargetFrameContent.TargetFrameContentMain
        tmain.Name = NewRegion("FontString", tmain)
        tmain.LevelText = NewRegion("FontString", tmain)
        tmain.ReputationColor = tmain:CreateTexture(nil, "BACKGROUND")
        tmain.LevelBackgroundCircle = tmain:CreateTexture(nil, "ARTWORK")
        local tctx = CreateFrame("Frame", nil, frame.TargetFrameContent)
        frame.TargetFrameContent.TargetFrameContentContextual = tctx
        Icon(tctx, "HighLevelTexture", "UI-HUD-UnitFrame-Target-HighLevelTarget_Icon")
    end
    TargetPieces(TargetFrame)
    TargetPieces(FocusFrame)
    -- The small frames, 120 x 49: the targets of target (their pieces on the frame) and the pet's (global).
    for _, f in ipairs({ TargetFrameToT, FocusFrameToT }) do
        f.w, f.h = 120, 49
        f.FrameTexture = f:CreateTexture(nil, "BORDER")
        f.FrameTexture:SetAtlas("UI-HUD-UnitFrame-TargetofTarget-PortraitOn")
        f.Portrait = f:CreateTexture(nil, "BACKGROUND")
        f.Name = NewRegion("FontString", f)
    end
    PetFrame.w, PetFrame.h = 120, 49
    PetFrameTexture = PetFrame:CreateTexture(nil, "BORDER")
    PetFrameTexture:SetAtlas("UI-HUD-UnitFrame-TargetofTarget-PortraitOn")
    PetPortrait = PetFrame:CreateTexture(nil, "BACKGROUND")
    -- The pet's name and its hit numbers share a frame of their own (PetFrame.xml).
    local petTexts = CreateFrame("Frame", nil, CreateFrame("Frame", nil, PetFrame))
    PetName = NewRegion("FontString", petTexts)
    PetHitIndicator = NewRegion("FontString", petTexts)
    PetHitIndicator:Hide()
    PetName.text = "Wolf"
    -- Edit Mode's boxes (EditModeUnitFrameSystemMixin:AnchorSelectionFrame), anchored once by the game.
    for _, e in ipairs({ { PlayerFrame, 20, -16, -20, 18 }, { TargetFrame, 20, -16, -20, 18 },
                         { FocusFrame, 20, -16, -20, 18 }, { PetFrame, 4, -3, -4, 6 } }) do
        local sel = CreateFrame("Frame", nil, e[1])
        e[1].Selection = sel
        sel:SetPoint("TOPLEFT", e[1], "TOPLEFT", e[2], e[3])
        sel:SetPoint("BOTTOMRIGHT", e[1], "BOTTOMRIGHT", e[4], e[5])
        sel:Hide()
    end
end

-- The target: nil for none, else { guid, name, dead }. Its health is secret like the player's.
__target = nil
-- A nameplate's unit (__units.nameplateN, set by __showPlate) exists, has its guid and can be dead like the target. So
-- do the mob under the mouse and the soft enemy (__units.mouseover, __units.softenemy: { guid, name, dead, friendly }).
local function plateUnit(unit)
    if unit == "mouseover" or unit == "softenemy" then return __units[unit] end
    return type(unit) == "string" and unit:match("^nameplate%d+$") and __units[unit] or nil
end
-- What each group member has targeted: __unitTargets["party2"] = "party1" (a group token, or nil for nothing), read
-- through "party2target". __inRaid: the player is in a raid.
__unitTargets, __inRaid = {}, false
function IsInRaid() return __inRaid end
function UnitExists(unit)
    if unit == "player" then return true end
    if plateUnit(unit) then return true end
    local caster = type(unit) == "string" and unit:match("^(.+)target$")
    if caster and caster ~= "" and __unitTargets[caster] then return true end
    if type(unit) == "string" and (unit:match("^party%d$") or unit:match("^raid%d+$")) then return __units[unit] ~= nil end
    return unit == "target" and __target ~= nil
end
-- Whether the client has the unit in sight (Forever's docs: a plain boolean): the player, the target, plates, and a
-- group member unless farAway is set on its __units entry.
function UnitIsVisible(unit)
    if unit == "player" then return true end
    if unit == "target" then return __target ~= nil end
    if plateUnit(unit) then return true end
    local member = __groupUnit(unit)
    return member ~= nil and not member.farAway
end
function UnitGUID(unit)
    if unit == "player" then return "Player-1-00000001" end
    if unit == "target" and __target then return __target.guid end
    local u = plateUnit(unit)
    if u then return u.guid end
    local member = __groupUnit(unit)
    if member then return member.isMe and "Player-1-00000001" or member.guid end
end
function UnitIsDead(unit)
    local u = plateUnit(unit)
    if u then return u.dead or false end
    return unit == "target" and __target ~= nil and __target.dead or false
end
function UnitIsDeadOrGhost(unit)
    if unit == "player" then return __player.dead or false end
    return UnitIsDead(unit)
end
-- The target: friendly when __target.friendly is set; "player" when it is you; a party member when __target.unit
-- names them (party1..4).
function UnitIsUnit(a, b)
    if a == b then return true end
    local caster = type(a) == "string" and a:match("^(.+)target$")
    if caster and caster ~= "" and __unitTargets[caster] then return __unitTargets[caster] == b end
    local function me(u)
        local member = __groupUnit(u)
        return u == "player" or (u == "target" and __target ~= nil and __target.isPlayer) or (member ~= nil and member.isMe)
    end
    if me(a) and me(b) then return true end
    local function member(x, y)
        return x == "target" and __target ~= nil and __target.unit ~= nil and __target.unit == y
    end
    return member(a, b) or member(b, a)
end
function UnitCanAssist(_, unit)
    if unit == "player" then return true end
    return unit == "target" and __target ~= nil and (__target.friendly or __target.isPlayer) or false
end
function UnitCanAttack(_, unit)
    if type(unit) == "string" and (unit:match("^nameplate%d+$") or unit == "mouseover" or unit == "softenemy") then
        local u = __units[unit]
        return u ~= nil and not u.friendly and not u.isPlayer
    end
    return unit == "target" and __target ~= nil and not __target.friendly and not __target.isPlayer
end
-- The player's combo points on the target, readable here (__comboPoints); the tests set them for finishers.
__comboPoints = 0
function GetComboPoints() return __comboPoints end
-- Wall-clock seconds, as the client's time(): moves with the mock's clock.
__epoch = 1800000000
function time() return __epoch + math.floor(__now) end
-- Temporary enchants (rogue poisons) on the weapons: __weapons.mainHand and offHand, true when coated. The client
-- answers hasMainHandEnchant, expiration, charges, enchantID, then the same for the off hand.
__weapons = { mainHand = false, offHand = false }
function GetWeaponEnchantInfo()
    return __weapons.mainHand, __weapons.mainHand and 1800000 or nil, 0, __weapons.mainHand and 7 or nil,
        __weapons.offHand, __weapons.offHand and 1800000 or nil, 0, __weapons.offHand and 7 or nil
end

-- Spells by ID: __spells[id] = { name, description, helpful = true for a spell cast on friends }. A spell the
-- player does not know may answer an empty description until its data is loaded (RequestLoadSpellData, counted in
-- __spellLoads): its description is then "".
__spells, __spellLoads = {}, {}
C_Spell = {
    GetSpellName = function(id) return __spells[id] and __spells[id][1] end,
    GetSpellDescription = function(id) return __spells[id] and __spells[id][2] end,
    IsSpellHelpful = function(id) return __spells[id] ~= nil and __spells[id].helpful == true end,
    RequestLoadSpellData = function(id) __spellLoads[id] = (__spellLoads[id] or 0) + 1 end,
    -- What each spell costs right now: __spellCosts[id] = { { type = 0, name = "MANA", cost = 65 } }, or nil if free.
    GetSpellPowerCost = function(id) return __spellCosts[id] end,
}
__spellCosts = {}
-- The player's auras by spell ID: __playerAuras[id] = { expirationTime = ... }. Forever may keep auras secret
-- (SecretWhenUnitAuraRestricted), so they are secret unless __aurasReadable is set.
__playerAuras, __aurasReadable = {}, false
-- The player's debuffs, in order: __playerDebuffs[i] = { name, spellId, auraInstanceID, duration, ... }. Each one is
-- secret unless __aurasReadable is set.
__playerDebuffs = {}
__playerBuffs = {}
local function debuffAt(unit, i)
    assert(type(unit) == "string", "aura lookups need a unit")
    assert(type(i) == "number", "aura lookups need an index")
    local aura = unit == "player" and __playerDebuffs[i]
    if not aura then return nil end
    return __aurasReadable and aura or __secret()
end
C_UnitAuras = {
    GetPlayerAuraBySpellID = function(id)
        assert(type(id) == "number", "GetPlayerAuraBySpellID needs a spell ID")
        if not __aurasReadable then return __secret() end
        return __playerAuras[id]
    end,
    -- A unit's aura by name (Forever's docs: unit, spellName, filter; RequiresNonSecretAura, as the player's lookup):
    -- a party member's from __units[unit].auras[name] = { expirationTime = ..., fromPlayer = bool }, secret unless
    -- __aurasReadable is set. A "PLAYER" filter keeps only the player's own.
    GetAuraDataBySpellName = function(unit, name, filter)
        assert(type(unit) == "string" and type(name) == "string", "Usage: GetAuraDataBySpellName(unit, spellName [, filter])")
        assert(filter == nil or type(filter) == "string", "GetAuraDataBySpellName: filter must be a string")
        if not __aurasReadable then return __secret() end
        local u = __units[unit]
        local aura = u and u.auras and u.auras[name]
        if aura and filter and filter:find("PLAYER") and not aura.fromPlayer then return nil end
        return aura
    end,
    GetUnitAuras = function(unit, filter)
        assert(type(unit) == "string" and type(filter) == "string", "Usage: GetUnitAuras(unit, filter)")
        local list = {}
        if filter:find("HARMFUL") then
            for i = 1, #__playerDebuffs do list[i] = debuffAt(unit, i) end
        end
        return list
    end,
    -- Buffs (HELPFUL): the player's __playerBuffs[i], a member's __units[unit].buffs[i] ({ spellId, sourceUnit,
    -- expirationTime, ... }). In combat the client throws for addon code, as seen in game for the player's debuffs.
    GetAuraDataByIndex = function(unit, i, filter)
        if filter and filter:find("HELPFUL") then
            assert(type(unit) == "string" and type(i) == "number", "Usage: GetAuraDataByIndex(unit, index, filter)")
            if __combat then error("Auras cannot be accessed when secret while tainted") end
            local list = unit == "player" and __playerBuffs or (__units[unit] and __units[unit].buffs)
            return list and list[i]
        end
        if filter and not filter:find("HARMFUL") then return nil end
        return debuffAt(unit, i)
    end,
    GetDebuffDataByIndex = function(unit, i) return debuffAt(unit, i) end,
    -- A duration object widgets take; its numbers are secret like the aura's.
    GetAuraDuration = function(unit, id)
        assert(type(unit) == "string" and type(id) == "number", "Usage: GetAuraDuration(unit, auraInstanceID)")
        for _, aura in ipairs(__playerDebuffs) do
            if aura.auraInstanceID == id then
                return {
                    GetRemainingDuration = function() return __aurasReadable and aura.duration or __secret() end,
                    GetTotalDuration = function() return __aurasReadable and aura.duration or __secret() end,
                }
            end
        end
        error("GetAuraDuration: no aura with that instance ID")
    end,
}
-- Other addons loaded: __addons[name] = true.
__addons = {}
-- The addon's toc fields: the version is the toc's own @project-version@ until a build fills it in.
__addonVersion = "@project-version@"
C_AddOns = {
    IsAddOnLoaded = function(name) return __addons[name] or false end,
    GetAddOnMetadata = function(name, field)
        assert(type(name) == "string" and type(field) == "string", "Usage: GetAddOnMetadata(addon, field)")
        if name == "SmoothAnimatedBars" and field == "Version" then return __addonVersion end
    end,
}
__player.power = 0 -- UnitPowerType index: 0 mana, 1 rage, 3 energy
local POWER_TOKENS = { [0] = "MANA", [1] = "RAGE", [2] = "FOCUS", [3] = "ENERGY" }
-- Another unit's power type where __units gives it one (party members), else the player's.
function UnitPowerType(unit)
    local u = unit and __units[unit]
    local index = u and u.power or __player.power
    return index, POWER_TOKENS[index]
end
function UnitHealth() return __secret() end
function UnitHealthMax() return __secret() end
-- The heal prediction calculator (UnitHealPredictionCalculatorAPIDocumentation): the client fills it for a unit, and
-- its damage absorbs come back secret, with whether they were cut to the clamp mode's bound (a secret boolean).
-- __absorb holds the player's: toMissing (cut to the missing health), whole (cut to the whole bar), clamped.
__absorb = { toMissing = 0, whole = 0, clamped = false }
local Calculator = {}
Calculator.__index = Calculator
function Calculator:SetDamageAbsorbClampMode(mode)
    assert(type(mode) == "number" and not issecretvalue(mode), "SetDamageAbsorbClampMode: an enum value")
    self.mode = mode
end
function Calculator:GetDamageAbsorbs()
    assert(self.filled, "GetDamageAbsorbs before UnitGetDetailedHealPrediction")
    if self.mode == Enum.UnitDamageAbsorbClampMode.MaximumHealth then
        return __secret(__absorb.whole), __secret(false)
    end
    return __secret(__absorb.toMissing), __secret(__absorb.clamped)
end
-- Incoming heals the client predicts, by unit: __incoming[unit] = { healer = n, others = n }, the healer being the
-- player. Back secret: the whole, the healer's (zero with no healer unit given, as Forever's docs say), everyone
-- else's, and whether clamped.
__incoming = {}
function Calculator:SetIncomingHealClampMode(mode)
    assert(type(mode) == "number" and not issecretvalue(mode), "SetIncomingHealClampMode: an enum value")
    self.incomingMode = mode
end
function Calculator:GetIncomingHeals()
    assert(self.filled, "GetIncomingHeals before UnitGetDetailedHealPrediction")
    local i = __incoming[self.unit] or {}
    local mine, others = i.healer or 0, i.others or 0
    if self.healer == nil then mine, others = 0, mine + others end
    return __secret(mine + others), __secret(mine), __secret(others), __secret(false)
end
function CreateUnitHealPredictionCalculator()
    return setmetatable({ mode = Enum.UnitDamageAbsorbClampMode.MissingHealth }, Calculator)
end
function UnitGetDetailedHealPrediction(unit, healer, calc)
    assert(type(unit) == "string" and getmetatable(calc) == Calculator,
        "Usage: UnitGetDetailedHealPrediction(unit, healerUnit, calculator)")
    assert(healer == nil or type(healer) == "string", "UnitGetDetailedHealPrediction: healerUnit is a unit token")
    calc.filled, calc.unit, calc.healer = true, unit, healer
end
function UnitPower() return __secret() end
function UnitPowerMax() return __secret() end
-- The client's own StatusBar smoothing (Forever).
Enum = { StatusBarInterpolation = { Immediate = 0, ExponentialEaseOut = 1 }, LuaCurveType = { Linear = 0, Step = 1 },
         InputDeviceInterfaceType = { Mkb = 0, Gamepad = 1 },
         UnitDamageAbsorbClampMode = { MissingHealth = 0, MissingHealthWithoutIncomingHeals = 1, MaximumHealth = 2 },
         UnitIncomingHealClampMode = { MissingHealth = 0, MaximumHealth = 1 } }

-- Curves (C_CurveUtil): plain points, evaluated on a value the client keeps secret into another secret, which widgets
-- take (Region:SetAlpha). UnitPowerPercent evaluates one on the unit's share of its power, __powerPercent[unit]
-- (0..1, the mock's own; addons only ever get a secret).
local Curve = {}
Curve.__index = Curve
local function evaluate(c, x)
    local pts = c.points
    if #pts == 0 then return 0 end
    if x <= pts[1][1] then return pts[1][2] end
    for i = #pts, 1, -1 do
        local p = pts[i]
        if x >= p[1] then
            local q = pts[i + 1]
            if not q or c.type == Enum.LuaCurveType.Step then return p[2] end
            return p[2] + (q[2] - p[2]) * (x - p[1]) / (q[1] - p[1])
        end
    end
end
function Curve:SetType(t)
    assert(t == Enum.LuaCurveType.Linear or t == Enum.LuaCurveType.Step, "SetType: bad curve type")
    self.type = t
end
function Curve:AddPoint(x, y)
    assert(type(x) == "number" and type(y) == "number", "Usage: curve:AddPoint(x, y)")
    local pts = self.points
    pts[#pts + 1] = { x, y }
    table.sort(pts, function(a, b) return a[1] < b[1] end)
end
function Curve:Evaluate(x)
    if issecretvalue(x) then return __secret(evaluate(self, secretValues[x] or 0)) end
    assert(type(x) == "number", "Usage: curve:Evaluate(x)")
    return evaluate(self, x)
end
C_CurveUtil = {
    CreateCurve = function() return setmetatable({ points = {}, type = Enum.LuaCurveType.Linear }, Curve) end,
}
__powerPercent = {}
function UnitPowerPercent(unit, powerType, unmodified, curve)
    assert(type(unit) == "string", "Usage: UnitPowerPercent(unit [, powerType, unmodified, curve])")
    assert(curve == nil or getmetatable(curve) == Curve, "bad argument #4 to 'UnitPowerPercent' (curve expected)")
    local p = __powerPercent[unit] or 0
    return __secret(curve and evaluate(curve, p) or p)
end
PowerBarColor = { MANA = { r = 0, g = 0, b = 1 }, RAGE = { r = 1, g = 0, b = 0 }, ENERGY = { r = 1, g = 1, b = 0 } }

GameFontNormal = { GetFont = function() return "Fonts\\FRIZQT__.TTF", 12, "" end }
SystemFont_NamePlate = { GetFont = function() return "Fonts\\FRIZQT__.TTF", 9, "" end }
-- What the plates are laid out with (Blizzard_NamePlates.lua); the texts' height comes from here.
-- unitNameAnchorStyle: where the name goes (NamePlateConstants.NAME_ANCHOR_STYLES), above the bar unless set.
NamePlateConstants = { NAME_ANCHOR_STYLES = { InsideHealthBar = 1, AboveHealthBar = 2, CenteredAboveHealthBar = 3 } }
NamePlateSetupOptions = { healthBarFontHeight = 11, unitNameAnchorStyle = 2 }

__combat = false
function InCombatLockdown() return __combat end
-- The damage meter (C_DamageMeter): the player's per-spell damage for the current combat session, __meter.spells =
-- { { spellID = ..., totalAmount = ... } }, or nil while it has nothing. __meter.secret makes the totals secret.
__meter = {}
C_DamageMeter = {
    GetCombatSessionSourceFromType = function(sessionType, damageType, guid)
        assert(type(sessionType) == "number" and type(damageType) == "number" and type(guid) == "string",
            "Usage: GetCombatSessionSourceFromType(sessionType, damageMeterType, sourceGUID)")
        if not __meter.spells then return nil end
        local rows = {}
        for i, sp in ipairs(__meter.spells) do
            rows[i] = { spellID = sp.spellID, totalAmount = __meter.secret and __secret(sp.totalAmount) or sp.totalAmount }
        end
        return { combatSpells = rows }
    end,
}
-- The player in combat (__combat), or another unit whose entry has fighting set.
function UnitAffectingCombat(unit)
    if unit == "player" then return __combat end
    local u = other(unit)
    return u ~= nil and u.fighting == true
end

-- Threat (Forever's UnitThreatSituation: 0 to 3, or nil off the mob's threat list; SecretWhenUnitThreatStateRestricted):
-- the player's on a mob is that unit's entry's threat (__target.threat, __units.nameplate1.threat). __threatSecret makes
-- every answer secret. Only the player's own situation against a mob is mocked.
__threatSecret = false
function UnitThreatSituation(unit, mob)
    assert(type(unit) == "string", "UnitThreatSituation(unit [, mobUnit])")
    assert(mob == nil or type(mob) == "string", "UnitThreatSituation: mobUnit is a unit token")
    if unit ~= "player" or not mob then return nil end
    local u = other(mob)
    local status = u and u.threat
    if status ~= nil then assert(status >= 0 and status <= 3, "a threat status is 0 to 3") end
    if __threatSecret then return __secret(status) end
    return status
end
-- In a group: __inGroup, or a raid (__inRaid). A unit in it: a party or raid member, the player while grouped, or a
-- mob's target ("nameplate1target") when its entry has onMember set (it is attacking someone of the group).
__inGroup = false
function IsInGroup() return __inGroup or __inRaid end
-- How many are in the group, the player counted; 0 alone. __groupSize: a number, or a secret one.
__groupSize = 0
function GetNumGroupMembers() return __groupSize end
function UnitInParty(unit)
    assert(type(unit) == "string", "UnitInParty(unit)")
    if unit == "player" then return IsInGroup() end
    if __groupUnit(unit) then return true end
    local mob = unit:match("^(.+)target$")
    local u = mob and other(mob)
    return u ~= nil and u.onMember == true
end
function UnitInRaid(unit)
    assert(type(unit) == "string", "UnitInRaid(unit)")
    if __inRaid and UnitInParty(unit) then return 1 end
    return nil
end
-- The player's role in a group ("TANK", "HEALER", "DAMAGER" or "NONE"), and whether the game takes them for a tank
-- (Blizzard_SharedXML UnitUtil.lua: a tank's aura, __tankAura, or the tank role).
__role, __tankAura = "NONE", false
function UnitGroupRolesAssigned(unit)
    assert(unit == nil or type(unit) == "string", "UnitGroupRolesAssigned([unit])")
    if unit == nil or unit == "player" then return __role end
    local u = __units[unit]
    return u and u.role or "NONE"
end
PlayerUtil = { IsPlayerEffectivelyTank = function() return __tankAura or __role == "TANK" end }

GameTooltip = NewRegion("Frame", UIParent)
GameTooltip.shown = false

-- The game's popups (StaticPopup.lua): StaticPopup_Show(which, text1, text2, data) shows the dialog registered in
-- StaticPopupDialogs[which] (nil when there is none), with an edit box when it asks for one, calling its OnShow(dialog,
-- data); its edit box's scripts get the data too. __popup is the dialog shown last.
StaticPopupDialogs = {}
function StaticPopup_Show(which, _, _, data)
    assert(type(which) == "string", "StaticPopup_Show(which, ...)")
    local info = StaticPopupDialogs[which]
    if not info then return nil end
    local dialog = __popup or NewRegion("Frame", UIParent)
    __popup = dialog
    dialog.which, dialog.data, dialog.info = which, data, info
    if info.hasEditBox then
        dialog.editBox = dialog.editBox or CreateFrame("EditBox", nil, dialog)
        function dialog:GetEditBox() return self.editBox end
    end
    dialog:Show()
    if info.OnShow then info.OnShow(dialog, data) end
    return dialog
end

-- The game's colour picker (Blizzard_ColorPickerFrame, Forever's Mainline): SetupColorPickerAndShow(info) keeps info's
-- swatchFunc and cancelFunc and the colour it opened at (previousValues) on the frame itself, never info, sets its colour
-- (SetColorRGB, whose OnColorSelect calls swatchFunc at once, before the player has picked anything) and shows it; it
-- calls swatchFunc as the colour changes, and on Cancel, Escape or a mouse press anywhere outside it (its
-- GLOBAL_MOUSE_DOWN) calls cancelFunc with previousValues and hides. __pickColor(r, g, b) drags it there,
-- __cancelColor() presses Cancel, __clickOutsidePicker() presses the mouse elsewhere.
ColorPickerFrame = NewRegion("Frame", UIParent)
ColorPickerFrame.shown = false
function ColorPickerFrame:SetupColorPickerAndShow(info)
    assert(type(info) == "table" and type(info.r) == "number" and type(info.g) == "number" and type(info.b) == "number",
        "SetupColorPickerAndShow(info): info.r, g and b")
    assert(type(info.swatchFunc) == "function", "SetupColorPickerAndShow(info): info.swatchFunc")
    self.swatchFunc, self.cancelFunc = info.swatchFunc, info.cancelFunc
    self.previousValues = { r = info.r, g = info.g, b = info.b }
    self.rgb = { info.r, info.g, info.b }
    self.swatchFunc()
    self:Show()
end
function ColorPickerFrame:GetColorRGB() return self.rgb[1], self.rgb[2], self.rgb[3] end
function __pickColor(r, g, b)
    assert(ColorPickerFrame.shown, "the colour picker is not open")
    ColorPickerFrame.rgb = { r, g, b }
    ColorPickerFrame.swatchFunc()
end
function __cancelColor()
    local f = ColorPickerFrame
    if f.cancelFunc then f.cancelFunc(f.previousValues) end
    f:Hide()
end
function __clickOutsidePicker()
    if ColorPickerFrame.shown then __cancelColor() end
end
function GameTooltip:SetOwner(owner) self.owner, self.lines = owner, {} end
function GameTooltip:AddLine(text) self.lines[#self.lines + 1] = text end
function GameTooltip:AddDoubleLine(left, right) self.lines[#self.lines + 1] = left .. " = " .. right end
function GameTooltip:IsOwned(frame) return self.owner == frame end

-- Native Settings API, with the signatures of the forever branch of the game's UI source
-- (Blizzard_Settings.lua, Blizzard_SettingControls.lua), which Era and Anniversary share.
__settings = {}
Settings = {}
-- The settings panel, and the frame inside it that a canvas category's page is shown in.
__settingsPanel = NewRegion("Frame", UIParent)
__settingsPanel.shown = false
__settingsCanvas = NewRegion("Frame", __settingsPanel)
local Setting = {}
Setting.__index = Setting
function Setting:SetValueChangedCallback(fn) self.cb = fn end
function Setting:GetValue() return self.tbl[self.key] end
-- Like the client: no change, no callback. Writing the table directly then calling SetValue is a no-op.
function Setting:SetValue(v)
    if self.tbl[self.key] == v then return end
    self.tbl[self.key] = v
    if self.cb then self.cb(self, v) end
end

-- Initializers (ScrollBoxFactoryInitializerMixin): a row template and its data.
local Initializer = {}
Initializer.__index = Initializer
function Initializer:GetTemplate() return self.template end
function Initializer:InitFrame(frame) if frame.Init then frame:Init(self) end end
function Initializer:Resetter(frame) if frame.Release then frame:Release(self) end end
-- SettingsListElementInitializer:Indent: the row's label moves in, as for a setting under another.
function Initializer:Indent() self.data.indent = 30 end
local function NewInitializer(template, kind, data)
    return setmetatable({ template = template, kind = kind, data = data }, Initializer)
end
local function SettingData(setting, options, tooltip)
    return { setting = setting, name = setting.name, options = options or {}, tooltip = tooltip }
end

-- A vertical layout list: the game draws its rows on row frames it reuses for every category. On
-- Forever rows our code set up carried our taint into the Social page, whose protected
-- IsUserOAuthed was then blocked in our name, so anything added to one is flagged.
local function AddToSharedList() __sharedListTainted = true end
function Settings.RegisterVerticalLayoutCategory(name)
    local cat = { name = name }
    function cat:GetID() return self.name end
    return cat, { AddInitializer = AddToSharedList }
end
function Settings.RegisterInitializer() AddToSharedList() end
function Settings.CreateCheckbox() AddToSharedList() end
function Settings.CreateSlider() AddToSharedList() end
function Settings.CreateDropdown() AddToSharedList() end

function Settings.RegisterCanvasLayoutCategory(frame, name)
    assert(type(frame) == "table" and frame.kind == "Frame" and type(name) == "string", "bad RegisterCanvasLayoutCategory args")
    local cat = { name = name, frame = frame }
    function cat:GetID() return self.name end
    return cat
end
function Settings.RegisterAddOnSetting(cat, variable, key, tbl, vtype, name, default)
    assert(type(cat) == "table" and type(variable) == "string" and type(key) == "string"
        and type(tbl) == "table" and type(name) == "string", "bad RegisterAddOnSetting args for " .. tostring(key))
    assert(vtype == type(default), "type/default mismatch for " .. key)
    assert(not __settings[key], "duplicate setting " .. key)
    if tbl[key] == nil then tbl[key] = default end
    local s = setmetatable({ key = key, tbl = tbl, name = name, vtype = vtype }, Setting)
    __settings[key] = s
    return s
end
function Settings.CreateCheckboxInitializer(s, options, tooltip)
    assert(s.vtype == "boolean", "checkbox on non-boolean " .. s.key)
    return NewInitializer("SettingsCheckboxControlTemplate", "checkbox", SettingData(s, options, tooltip))
end
function Settings.CreateSliderOptions(lo, hi, step)
    local o = { min = lo, max = hi, step = step }
    function o:SetLabelFormatter(_, f) self.fmt = f end
    return o
end
function Settings.CreateSliderInitializer(s, o, tooltip)
    assert(s.vtype == "number" and o ~= nil, "slider on non-number or without options " .. s.key)
    assert(type(o.fmt(s:GetValue())) == "string", "slider formatter for " .. s.key)
    return NewInitializer("SettingsSliderControlTemplate", "slider", SettingData(s, o, tooltip))
end
-- The game calls getOptions each time the menu opens; tests call it the same way.
function Settings.CreateDropdownInitializer(s, getOptions, tooltip)
    assert(type(getOptions) == "function" and #getOptions() > 0, "dropdown without options " .. s.key)
    return NewInitializer("SettingsDropdownControlTemplate", "dropdown", SettingData(s, getOptions, tooltip))
end
-- Add returns the option table, which the menu passes to the option's onEnter on hover.
function Settings.CreateControlTextContainer()
    local c = { data = {} }
    function c:Add(value, label, tooltip)
        local data = { text = label, label = label, tooltip = tooltip, value = value }
        self.data[#self.data + 1] = data
        return data
    end
    function c:GetData() return self.data end
    return c
end
__menuOpen = false
local menuManager = {}
function menuManager:IsAnyMenuOpen()
    assert(self == menuManager, "IsAnyMenuOpen is a method of the menu manager")
    return __menuOpen
end
Menu = { GetManager = function() return menuManager end }
-- Menu.ModifyMenu (Blizzard_Menu/Menu.lua): callbacks by tag, run with (owner, rootDescription, contextData) as each
-- menu with that tag is built. __openUnitMenu builds one as UnitPopup_OpenMenu does and returns its elements.
__menuCallbacks = {}
function Menu.ModifyMenu(tag, callback)
    assert(type(tag) == "string" and type(callback) == "function", "Menu.ModifyMenu(tag, callback)")
    __menuCallbacks[tag] = __menuCallbacks[tag] or {}
    table.insert(__menuCallbacks[tag], callback)
end
function __openUnitMenu(which, contextData)
    local root = { elements = {} }
    local function add(kind, text, fn)
        local e = { kind = kind, text = text, onClick = fn }
        table.insert(root.elements, e)
        return e
    end
    function root:CreateDivider() return add("divider") end
    function root:CreateTitle(text) return add("title", text) end
    function root:CreateButton(text, fn) return add("button", text, fn) end
    for _, cb in ipairs(__menuCallbacks["MENU_UNIT_" .. which] or {}) do cb(contextData.ownerFrame, root, contextData) end
    -- As in the client: a unit with a secret identity gives the menu a title with a secret width, which the layout
    -- can measure only untainted, and anything an addon added taints it.
    if #root.elements > 0 and contextData.unit and __identitySecret[contextData.unit] then
        error("FrameUtil.lua:223: attempt to perform arithmetic on local 'frameLeft' (a secret number value, "
              .. "while execution tainted by 'SmoothAnimatedBars')")
    end
    return root.elements
end
-- MenuUtil.CreateContextMenu (Blizzard_Menu/MenuUtil.lua): runs the generator on a new root and shows the menu at the
-- owner. __contextMenu keeps its elements; a radio's onClick sets it as the client's does on a click.
__contextMenu = nil
MenuUtil = {}
function MenuUtil.CreateContextMenu(owner, generator, ...)
    assert(type(owner) == "table" and type(generator) == "function", "MenuUtil.CreateContextMenu(ownerRegion, generator)")
    -- The menu takes the gamepad's focus and pushes its bindings; opened from addon code that runs tainted, and the
    -- gamepad action bar's protected call is blocked (seen in game with the unit menus; Options.lua, GamepadUI).
    assert(not __gamepadUI, "ADDON_ACTION_FORBIDDEN: SetPreferredGamepadInteractTarget() (a menu opened by an addon "
        .. "under the controller interface)")
    local root = { elements = {} }
    local function add(e)
        table.insert(root.elements, e)
        return e
    end
    function root:CreateRadio(text, isSelected, setSelected, data)
        assert(type(text) == "string" and type(isSelected) == "function" and type(setSelected) == "function",
            "CreateRadio(text, isSelected, setSelected, data)")
        return add({ kind = "radio", text = text, selected = function() return isSelected(data) end,
                     onClick = function() return setSelected(data) end })
    end
    function root:CreateButton(text, fn) return add({ kind = "button", text = text, onClick = fn }) end
    generator(owner, root, ...)
    __contextMenu = { owner = owner, elements = root.elements }
    return __contextMenu
end
function Settings.RegisterAddOnCategory(cat) __settingsCategory = cat end
-- Opening a canvas category puts its page in the panel and shows it (SettingsPanelMixin:DisplayLayout).
function Settings.OpenToCategory(id)
    __openedCategory = id
    local cat = __settingsCategory
    if cat and cat:GetID() == id and cat.frame then
        __settingsPanel:Show()
        cat.frame.parent = __settingsCanvas
        cat.frame:Show()
    end
end
-- Closing the panel hides the page, so the next open shows it afresh.
function __closeSettings()
    __settingsPanel.shown = false
    if __settingsCategory and __settingsCategory.frame then __settingsCategory.frame:Hide() end
end
function CreateSettingsButtonInitializer(name, buttonText, buttonClick, tooltip, addSearchTags)
    assert(addSearchTags ~= nil, "CreateSettingsButtonInitializer needs addSearchTags")
    local data = { name = name, buttonText = buttonText, buttonClick = buttonClick, tooltip = tooltip }
    return NewInitializer("SettingButtonControlTemplate", "button", data)
end
function CreateSettingsListSectionHeaderInitializer(name, tooltip)
    return NewInitializer("SettingsListSectionHeaderTemplate", "header", { name = name, tooltip = tooltip })
end

-- The settings rows as drawn, in page order: each row frame and what its initializer holds.
function __settingsRows()
    local out = {}
    for _, r in ipairs(__regions) do
        local init = r.initializer
        if r.rowTemplate and init then
            local d = init.data
            local getOptions = type(d.options) == "function" and d.options or nil
            out[#out + 1] = {
                kind = init.kind, key = d.setting and d.setting.key, name = d.name, frame = r, indent = d.indent,
                onClick = d.buttonClick, getOptions = getOptions, options = getOptions and getOptions(),
            }
        end
    end
    return out
end

-- Nameplates (Blizzard_NamePlates, forever branch): each token's plate base frame gets a unit frame from the game's
-- pool when the plate shows (NamePlateBaseMixin:AcquireUnitFrame) and gives it back when it goes, so one health bar
-- shows mob after mob. The health bar is UnitFrame.HealthBarsContainer.healthBar, with no mask. Forbidden plates
-- (friendly plates in instances) are not handed to addons at all.
__plates, __platePool = {}, {}
local plateBases = {}
local function NewPlateUnitFrame()
    local uf = CreateFrame("Button", nil, UIParent)
    uf.HealthBarsContainer = CreateFrame("Frame", nil, uf)
    local hb = NewStatusBar("NamePlate.healthBar", uf.HealthBarsContainer, 110, 10)
    uf.HealthBarsContainer.healthBar = hb
    -- The bar's texts (TextStatusBar: health numbers, hidden unless the game's settings show them) and the name, in
    -- the plates' font object at the plates' text height, as Blizzard_NamePlateUnitFrame.lua sets them.
    for _, key in ipairs({ "Text", "LeftText", "RightText" }) do
        hb[key] = hb:CreateFontString(nil, "OVERLAY")
        hb[key]:SetFontObject(SystemFont_NamePlate)
        hb[key]:SetTextHeight(NamePlateSetupOptions.healthBarFontHeight)
        hb[key]:Hide()
    end
    hb.LeftText:SetPoint("RIGHT", hb, "RIGHT", -4, 0)
    hb.RightText:SetPoint("RIGHT", hb.LeftText, "LEFT", -2, 0)
    hb.Text:SetPoint("RIGHT", hb.RightText, "LEFT", 2, 0)
    uf.name = uf:CreateFontString(nil, "OVERLAY")
    uf.name:SetFontObject(SystemFont_NamePlate)
    uf.name:SetTextHeight(NamePlateSetupOptions.healthBarFontHeight)
    uf.name:SetPoint("BOTTOM", hb, "TOP", 0, 2)
    return uf
end
-- __showPlate(token, unit, opts): the unit goes into __units[token] ({ friendly, isOtherPlayer, color, reaction });
-- opts.forbidden makes the plate forbidden; opts.late hands out its unit frame only after NAME_PLATE_UNIT_ADDED.
function __showPlate(token, unit, opts)
    opts = opts or {}
    __units[token] = unit
    local base = plateBases[token] or CreateFrame("Frame", nil, UIParent)
    plateBases[token] = base
    base.forbidden = opts.forbidden
    local function acquire()
        local uf = table.remove(__platePool) or NewPlateUnitFrame()
        uf:SetParent(base)
        uf:Show()
        base.UnitFrame, base.unitToken = uf, token
        local hb = uf.HealthBarsContainer.healthBar
        hb:SetMinMaxValues(0, __secret())
        hb:SetValue(__secret())
        local c = unit.color or { 0.9, 0.1, 0.1 }
        hb:SetStatusBarColor(c[1], c[2], c[3])
    end
    __plates[token] = base
    if not opts.late then acquire() end
    __fire("NAME_PLATE_UNIT_ADDED", token)
    if opts.late then acquire() end
    return base
end
function __hidePlate(token)
    local base = __plates[token]
    __fire("NAME_PLATE_UNIT_REMOVED", token)
    if base.UnitFrame then
        base.UnitFrame:Hide()
        table.insert(__platePool, base.UnitFrame)
        base.UnitFrame = nil
    end
    base.unitToken, __plates[token], __units[token] = nil, nil, nil
end
C_NamePlate = {
    GetNamePlateForUnit = function(token)
        assert(type(token) == "string", "GetNamePlateForUnit needs a unit token")
        if token == "target" then -- the plate showing the target's unit, if it has one
            for t in pairs(__plates) do
                if __target ~= nil and __units[t] == __target then token = t end
            end
        end
        local base = __plates[token]
        if base and not base.forbidden then return base end
    end,
    GetNamePlates = function()
        local out = {}
        for _, base in pairs(__plates) do
            if not base.forbidden then out[#out + 1] = base end
        end
        return out
    end,
}

-- Where the player is: __zone, and __instance as GetInstanceInfo's type ("none", "party", "raid"...).
__zone, __instance = "Elwynn Forest", "none"
function GetRealZoneText() return __zone end
function GetInstanceInfo() return __zone, __instance end
date = os.date

-- The client's millisecond timer, its frame rate and the addon's memory.
function debugprofilestop() return os.clock() * 1000 end
__fps = 60
function GetFramerate() return __fps end
function UpdateAddOnMemoryUsage() end
function GetAddOnMemoryUsage(name)
    assert(type(name) == "string" or type(name) == "number", "GetAddOnMemoryUsage needs an addon")
    return collectgarbage("count")
end

__markCFunctions()

function __fire(event, ...)
    local unit = ...
    for _, f in ipairs(__frames) do
        local reg = f.events[event]
        if reg and (reg == true or reg == unit) and f.scripts.OnEvent then f.scripts.OnEvent(f, event, ...) end
    end
end

function __step(dt)
    __now = __now + dt
    local due = {}
    for i = #__timers, 1, -1 do
        if __timers[i].at <= __now then
            due[#due + 1] = __timers[i]
            table.remove(__timers, i)
        end
    end
    for i = #due, 1, -1 do due[i].fn() end
    for _, f in ipairs(__frames) do
        if f.shown and f.scripts.OnUpdate then f.scripts.OnUpdate(f, dt) end
    end
end

function __load(path, name, ns)
    local chunk = assert(loadfile(path))
    chunk(name, ns)
end

-- Load every file listed in <dir>/<name>.toc, in order, sharing one addon namespace.
function __loadAddon(dir, name)
    local ns = {}
    for line in io.lines(dir .. "/" .. name .. ".toc") do
        line = line:gsub("%s+$", "")
        -- WhatsNewData.lua is written by the build (tools/whatsnew_data.py) and absent from the source; the client
        -- skips a toc file it cannot find, so the mock does for that one.
        local path = dir .. "/" .. line:gsub("\\", "/")
        local f = io.open(path, "rb")
        if f then f:close() end
        if line ~= "" and not line:find("^#") and (f or line ~= "WhatsNewData.lua") then
            __load(path, name, ns)
        end
    end
    return ns
end
