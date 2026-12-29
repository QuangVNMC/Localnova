local LoginPageMobile = class("LoginPageMobile", require("Business/Login/ViewComponents/LoginPageBase"))
local LoginDefine = require("Business/Login/Proxies/LoginDefine")

function LoginPageMobile:InitializeLuaEvent()
  self.actionChangeVolumeState = LuaEvent.new()
  self.actionRepairResource = LuaEvent.new()
  self.actionShowServicePage = LuaEvent.new()
  self.actionLogout = LuaEvent.new()
  self.actionShowAgeTipsPage = LuaEvent.new()
  self.actionShowPolicyPage = LuaEvent.new()
  self.actionShowLoginPage = LuaEvent.new()
  self.actionEnterGame = LuaEvent.new()
  self.actionPolicyCheckChanged = LuaEvent.new()
end

function LoginPageMobile:ListNeededMediators()
  return {
    require("Business/Login/Mediators/Mobile/LoginPageMediatorMobile")
  }
end

function LoginPageMobile:Construct()
  LoginPageMobile.super.Construct(self)
  local basicFuncProxy = GameFacade:RetrieveProxy(ProxyNames.BasicFunctionProxy)
  if basicFuncProxy and basicFuncProxy:CanUseNativeLogin() then
    self.DEV_ENVIRONMENT = true
  end
  local msldSubSystem = UE4.UPMMsldSdkSubsystem.GetInst(LuaGetWorld())
  self.bChannel = msldSubSystem.IsChannelPkg()
end

function LoginPageMobile:OnOpen()
  LoginPageMobile.super.OnOpen(self)
  self:TurnOnAudio()
  self:ShowAnimationBP()
  self:ChangeLoginState(LoginDefine.LoginPageState.Logout)
  self:PlayOpenOrCloseAnimation(true)
  self:CreateBindEvent("Btn_Notice", "actionOnClicked", "OnClickNoticeBtn")
  self:CreateBindEvent("Btn_Setting", "actionOnClicked", "OnClickSetting")
  self:CreateBindEvent("Btn_OffVolume", "actionOnClicked", "OnTurnOffVoice")
  self:CreateBindEvent("Btn_OnVolume", "actionOnClicked", "OnTurnOnVoice")
  self:CreateBindEvent("Btn_ReplayFix", "actionOnClicked", "AskForResourceRepair")
  self:CreateBindEvent("Btn_Logout", "actionOnClicked", "OnClickLogout")
  self:CreateBindEvent("Btn_ShowLoginPage", "OnClicked", "ShowLoginPage")
  self:CreateBindEvent("Btn_Enter", "OnClicked", "OnClickEnter")
  self:CreateBindEvent("Btn_CustomService", "actionOnClicked", "OnClickCustomerServiceBtn")
end

function LoginPageMobile:InitPage(loginInfo)
  if self.DEV_ENVIRONMENT then
    self.super.InitPage(self, loginInfo)
    self.LoginInfo = loginInfo
    self.Txt_OpenId:SetText(loginInfo.openId)
    self.Txt_Token:SetText(loginInfo.token)
    self.Txt_Token:SetIsPassword(true)
    self:CreateBindEvent("Btn_PufferEntry", "OnClicked", "OnClickPufferEntry")
  else
    local versionStr = ObjectUtil:GetTextFromFormat(loginInfo.verContent, {
      gameVersion = loginInfo.gameVersion,
      resVersion = loginInfo.resVersion
    })
    self.TxtGameVersion:SetText(versionStr)
    self:SetWidgetVisibility("CanvasLogoutState", UE4.ESlateVisibility.Collapsed)
  end
  if not GameUtil:IsForeignPlatform() then
    if self.CP_Law then
      self.CP_Law:SetVisibility(UE4.ESlateVisibility.SelfHitTestInvisible)
    end
    if self.Btn_AgeTips then
      self.Btn_AgeTips:SetVisibility(UE4.ESlateVisibility.SelfHitTestInvisible)
    end
    self:CreateBindEvent("Btn_AgeTips", "OnClicked", "OnClickAgeTips")
  end
  if self.bChannel then
    self.HB_PolicyPanel:SetVisibility(UE4.ESlateVisibility.SelfHitTestInvisible)
    self:CreateBindEvent("CB_Policy", "OnCheckStateChanged", "OnPolicyCheckChanged")
    self:CreateBindEvent("Btn_UserAgreement", "OnClicked", "OnClickUserAgreement")
    self:CreateBindEvent("Btn_PrivacyPolicy", "OnClicked", "OnClickPrivacyPolicy")
    self:CreateBindEvent("Btn_ChildrenPrivacyPolicy", "OnClicked", "OnClickChildrenPrivacyPolicy")
  end
end

function LoginPageMobile:OnClose()
  LoginPageMobile.super.OnClose(self)
end

function LoginPageMobile:ShowAnimationBP()
  if not self.BP_Anim then
    return
  end
  local widgetArr = UE4.TArray(UE4.UUserWidget)
  local bpClass = ObjectUtil:LoadClass(self.BP_Anim)
  UE4.UWidgetBlueprintLibrary.GetAllWidgetsOfClass(LuaGetWorld(), widgetArr, bpClass, true)
  if widgetArr:Length() > 0 then
    self.animBP = widgetArr:Get(1)
    return
  else
    self.animBP = UE4.UWidgetBlueprintLibrary.Create(LuaGetWorld(), bpClass)
    if self.animBP then
      self.animBP:AddToViewport()
    end
  end
end

function LoginPageMobile:AskForResourceRepair()
  self.actionRepairResource()
end

function LoginPageMobile:OnTurnOnVoice()
  self.actionChangeVolumeState(true)
end

function LoginPageMobile:OnTurnOffVoice()
  self.actionChangeVolumeState(false)
end

function LoginPageMobile:VolumeStateChanged(bOn)
  if self.WS_Volume then
    self.WS_Volume:SetActiveWidgetIndex(bOn and 0 or 1)
    local volume = self:GetVolume()
    self.animBP:UpdateVolume(bOn and volume or 0)
  end
end

function LoginPageMobile:GetVolume()
  if GameUtil:IsAndroidPlatform() then
    return 0.75
  else
    return 0.5
  end
end

function LoginPageMobile:PolicyCheckChanged(bPolicyChecked)
  if self.CB_Policy then
    self.CB_Policy:SetIsChecked(bPolicyChecked)
  end
end

function LoginPageMobile:OnPolicyCheckChanged(bChecked)
  self.actionPolicyCheckChanged(bChecked)
end

function LoginPageMobile:OnClickCustomerServiceBtn()
  self.actionShowServicePage()
end

function LoginPageMobile:OnClickLogout()
  self.actionLogout()
end

function LoginPageMobile:ShowLoginPage()
  self:OnClickedLogin()
end

function LoginPageMobile:OnClickUserAgreement()
  self.actionShowPolicyPage(1)
end

function LoginPageMobile:OnClickPrivacyPolicy()
  self.actionShowPolicyPage(2)
end

function LoginPageMobile:OnClickChildrenPrivacyPolicy()
  self.actionShowPolicyPage(3)
end

function LoginPageMobile:OnClickedLogin()
  self:PlatformLoginBtnsEnable(false)
  LoginPageMobile.super.OnClickedLogin(self)
end

function LoginPageMobile:OnClickedLoginSkipSequence()
  self:OnClickedLogin()
end

function LoginPageMobile:OnClickEnter()
  self:OnClickedLogin()
end

function LoginPageMobile:OnClickNoticeBtn()
  GameFacade:SendNotification(NotificationDefines.LoadNoticeCmd, {noticeType = 1, isOpenPage = true})
  UE.UPMDLogXSdk.CustomEvent("Notice_Interaction", "1", "", {})
end

function LoginPageMobile:OnClickAgeTips()
  self.actionShowAgeTipsPage()
end

function LoginPageMobile:OnClickSetting()
  ViewMgr:OpenPage(self, UIPageNameDefine.LoginSettingPageMobile)
end

function LoginPageMobile:OnClickPufferEntry()
  ViewMgr:OpenPage(self, UIPageNameDefine.PufferResPage)
end

function LoginPageMobile:ChangeLoginState(pageState)
  self:SetWidgetVisibility("Btn_ShowLoginPage", UE4.ESlateVisibility.Collapsed)
  self:SetWidgetVisibility("Btn_Logout", UE4.ESlateVisibility.Collapsed)
  self:SetWidgetVisibility("Btn_Enter", UE4.ESlateVisibility.Collapsed)
  self:StopAnimation(self.BreathLog)
  self:StopAnimation(self.BreathJoin)
  if pageState == LoginDefine.LoginPageState.None then
    self:SetWidgetVisibility("Btn_ShowLoginPage", UE4.ESlateVisibility.Visible)
    self:PlayAnimation(self.BreathLog, 0, 0)
  elseif pageState == LoginDefine.LoginPageState.Logout then
    self:SetWidgetVisibility("Btn_ShowLoginPage", UE4.ESlateVisibility.Visible)
    self:OnPolicyCheckChanged(false)
    self:PlayAnimation(self.BreathLog, 0, 0)
  elseif pageState == LoginDefine.LoginPageState.Login then
    self:SetWidgetVisibility("Btn_Enter", UE4.ESlateVisibility.Visible)
    self:SetWidgetVisibility("Btn_Logout", UE4.ESlateVisibility.SelfHitTestInvisible)
    self:PlayAnimation(self.BreathJoin, 0, 0)
  elseif pageState == LoginDefine.LoginPageState.ResourceRepair then
    self:SetWidgetVisibility("VBFuncList", UE4.ESlateVisibility.Collapsed)
  end
end

function LoginPageMobile:PlayOpenOrCloseAnimation(bOpen)
  if self.Open and self.Close then
    self:PlayAnimationForward(bOpen and self.Open or self.Close)
  end
end

function LoginPageMobile:PlatformLoginBtnsEnable(isEnable)
  LoginPageMobile.super.PlatformLoginBtnsEnable(self, isEnable)
  if self.Btn_EnterGame_SkipSequence then
    self.Btn_EnterGame_SkipSequence:SetIsEnabled(isEnable)
  end
  if self.Btn_EnterGame then
    self.Btn_EnterGame:SetIsEnabled(isEnable)
  end
  if self.Btn_Enter then
    self.Btn_Enter:SetIsEnabled(isEnable)
  end
end

function LoginPageMobile:SetEnterLobbyBtnUseable(isEnable)
  if self.Btn_EnterGame_SkipSequence then
    self.Btn_EnterGame_SkipSequence:SetIsEnabled(isEnable)
  end
  if self.Btn_EnterGame then
    self.Btn_EnterGame:SetIsEnabled(isEnable)
  end
  if self.Btn_Enter then
    self.Btn_Enter:SetIsEnabled(isEnable)
  end
end

function LoginPageMobile:GotoPageStateLogout(_, bRetry)
  LoginPageMobile.super.GotoPageStateLogout(self)
  self:SetEnterLobbyBtnUseable(true)
  if bRetry then
    self:ChangeLoginState(LoginDefine.LoginPageState.Logout)
    local loginDataProxy = GameFacade:RetrieveProxy(ProxyNames.LoginDataProxy)
    if not loginDataProxy then
      return
    end
    loginDataProxy:LogoutByChannel()
  end
end

function LoginPageMobile:ShowQuitMsg()
  local msg = {}
  msg.contentTxt = ConfigMgr:FromStringTable(StringTablePath.ST_UICommon, "DoYouWantToExitTheGame")
  
  function msg.cb(isConfirm)
    if isConfirm then
      UE4.UPMWidgetBlueprintLibrary.ExitGameWithWorld(LuaGetWorld())
    end
  end
  
  ShowMsgDialog(msg)
end

function LoginPageMobile:LuaHandleKeyEvent(key, inputEvent)
  if inputEvent ~= UE4.EInputEvent.IE_Released then
    return false
  end
  if self.Btn_Enter and not self.Btn_Enter:GetIsEnabled() then
    return false
  end
  local keyName = key.KeyName
  LogDebug("LoginPageMobile", "LuaHandleKeyEvent: %s %s", tostring(keyName), tostring(inputEvent))
  if "Escape" == keyName or "Android_Back" == keyName then
    if GameFacade:RetrieveProxy(ProxyNames.LoginDataProxy):ChannelExit() then
    else
      self:ShowQuitMsg()
      LogDebug("NavigationBarPageMobile", "Not support Channel Exit")
    end
    return true
  end
  return false
end

return LoginPageMobile
