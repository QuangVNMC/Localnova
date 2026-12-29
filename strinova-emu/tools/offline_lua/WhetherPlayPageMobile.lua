local WhetherPlayPageMobile = class("WhetherPlayPageMobile", PureMVC.ViewComponentPage)
local NUM_OPTION = 2

-- "Have you played Strinova on PC?" is a one-time onboarding question.
-- Native login opens this page on every launch; remember that it has been
-- answered and immediately continue to the guide step on later launches.
local MARKER_PATHS = {
  "/data/data/com.idreamsky.strinova/files/.has_played_pc",
  "/sdcard/Android/data/com.idreamsky.strinova/files/.has_played_pc",
}

local function promptAlreadyAnswered()
  for _, path in ipairs(MARKER_PATHS) do
    local ok, data = pcall(function()
      local f = io.open(path, "r")
      if not f then
        return nil
      end
      local text = f:read("*a")
      f:close()
      return text
    end)
    if ok and data and string.find(data, "1", 1, true) then
      return true
    end
  end
  return false
end

local function markPromptAnswered()
  for _, path in ipairs(MARKER_PATHS) do
    pcall(function()
      local f = io.open(path, "w")
      if f then
        f:write("1\n")
        f:close()
      end
    end)
  end
end

function WhetherPlayPageMobile:InitializeLuaEvent()
end

function WhetherPlayPageMobile:Construct()
  WhetherPlayPageMobile.super.Construct(self)
  for i = 1, NUM_OPTION do
    local optionBtn = self["OptionBtn" .. i]
    if optionBtn then
      optionBtn.OnClicked:Add(self, function()
        self:SetSelection(i)
      end)
    end
  end
  self:CreateBindEvent("ButtonConfirm", "OnClickEvent", "OnClickConfirm")
end

function WhetherPlayPageMobile:Destruct()
  for i = 1, NUM_OPTION do
    local optionBtn = self["OptionBtn" .. i]
    if optionBtn then
      optionBtn.OnClicked:Clear()
    end
  end
  WhetherPlayPageMobile.super.Destruct(self)
end

local function guideDataReady()
  local ok, ready = pcall(function()
    local prepareProxy = GameFacade:RetrieveProxy(ProxyNames.EquipRoomPrepareProxy)
    local prepareMap = prepareProxy and prepareProxy:GetRolePrepareServerDataMap()
    if not prepareMap or next(prepareMap) == nil then
      return false
    end
    local navProxy = GameFacade:RetrieveProxy(ProxyNames.KaNavigationProxy)
    local roleId = navProxy and navProxy:GetCurrentRoleId()
    if not roleId or roleId <= 0 then
      return false
    end
    local condProxy = GameFacade:RetrieveProxy(ProxyNames.ApartmentConditionProxy)
    if not condProxy or not condProxy.roles_settings
        or condProxy.roles_settings[roleId] == nil then
      return false
    end
    return true
  end)
  return ok and ready
end

function WhetherPlayPageMobile:OnOpen(luaOpenData, nativeOpenData)
  self:SetSelection(1)
  if promptAlreadyAnswered() then
    if self.SetVisibility then
      self:SetVisibility(UE4.ESlateVisibility.Collapsed)
    end
    -- The prompt opens as soon as login_res arrives, while the server's
    -- 6101/7996/8002 sync pushes may still be in flight.  Wait until they
    -- have been applied before advancing the guide step, otherwise the
    -- apartment/lobby would initialize without its role data.
    local attempts = 0
    local function tryConfirm()
      attempts = attempts + 1
      if not self then
        return
      end
      if guideDataReady() or attempts >= 100 then
        self:OnClickConfirm()
      else
        TimerMgr:AddTimeTask(0.2, 0, 1, tryConfirm)
      end
    end
    TimerMgr:AddTimeTask(0.2, 0, 1, tryConfirm)
  end
end

function WhetherPlayPageMobile:SetSelection(index)
  for i = 1, NUM_OPTION do
    local isSelect = index == i
    self:SetWidgetVis(self["OptionBtn" .. i .. "_Select"], isSelect)
    self:SetWidgetVis(self["OptionBtn" .. i .. "_UnSelect"], not isSelect)
  end
  self.curSelectIndex = index
end

function WhetherPlayPageMobile:CloseSelf()
  if ViewMgr then
    ViewMgr:ClosePage(self)
  end
end

function WhetherPlayPageMobile:OnClickConfirm()
  LogInfo("WhetherPlayPageMobile", "OnClickConfirm Selected: %s", self.curSelectIndex)
  markPromptAnswered()
  UE.UPMDLogXSdk.CustomEvent("Has_Played_PC", tostring(self.curSelectIndex), "", {})
  local LoginSubSystem = UE4.UPMLoginSubSystem.GetInstance(LuaGetWorld())
  if LoginSubSystem then
    LoginSubSystem:StartGuideStep()
  end
  self:CloseSelf()
end

return WhetherPlayPageMobile
