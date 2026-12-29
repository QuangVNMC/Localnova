local LoginPageBase = class("LoginPageBase", PureMVC.ViewComponentPage)
local LoginMediator = require("Business/Login/Mediators/LoginMediator")
local LoginDefine = require("Business/Login/Proxies/LoginDefine")

function LoginPageBase:OnOpen()
  GameFacade:SendNotification(NotificationDefines.Login.NtfInitPage)
end

function LoginPageBase:ListNeededMediators()
  return {LoginMediator}
end

function LoginPageBase:SetWidgetVisibility(widgetName, visibleType)
  if not widgetName or not self[widgetName] then
    return
  end
  self[widgetName]:SetVisibility(visibleType)
end

function LoginPageBase:InitPage(loginInfo)
  self:SetWidgetVisibility("CanvasLoginLobby", UE4.ESlateVisibility.Collapsed)
  self:SetWidgetVisibility("CanvasPanel_Policy", UE4.ESlateVisibility.Collapsed)
  self:SetWidgetVisibility("Text_Hint", UE4.ESlateVisibility.Collapsed)
  self:SetWidgetVisibility("Border_ErrorHint", UE4.ESlateVisibility.Collapsed)
  if BUILD_SHIPPING then
    self:SetWidgetVisibility("CanvasPanel_DirServerSelect", UE4.ESlateVisibility.Collapsed)
  else
    self:SetWidgetVisibility("CanvasPanel_DirServerSelect", UE4.ESlateVisibility.SelfHitTestInvisible)
  end
  if self.Swicher_PwdVisible then
    self.Swicher_PwdVisible:SetActiveWidgetIndex(0)
  end
  if type(loginInfo.privacyFlag) == "boolean" and self.CheckBox_Policy then
    self.CheckBox_Policy:SetIsChecked(loginInfo.privacyFlag)
  end
  if GameFacade:RetrieveProxy(ProxyNames.BasicFunctionProxy):IsAgeTipsOpen() then
    self:SetWidgetVisibility("Button_AgeTips", UE4.ESlateVisibility.Visible)
  else
    self:SetWidgetVisibility("Button_AgeTips", UE4.ESlateVisibility.Collapsed)
  end
  if GameFacade:RetrieveProxy(ProxyNames.BasicFunctionProxy):IsBeginStoryCGOpen() then
    self:SetWidgetVisibility("CanvasReplayCG", UE4.ESlateVisibility.SelfHitTestInvisible)
  else
    self:SetWidgetVisibility("CanvasReplayCG", UE4.ESlateVisibility.Collapsed)
  end
  if GameFacade:RetrieveProxy(ProxyNames.BasicFunctionProxy):IsCustomerServiceOpen() then
    self:SetWidgetVisibility("CanvasCustomService", UE4.ESlateVisibility.SelfHitTestInvisible)
  else
    self:SetWidgetVisibility("CanvasCustomService", UE4.ESlateVisibility.Collapsed)
  end
  if not GameFacade:RetrieveProxy(ProxyNames.BasicFunctionProxy):IsLoginPolicyOpen() then
    if not loginInfo.privacyFlag then
      self.CheckBox_Policy:SetIsChecked(true)
      self:OnCheckStateChangedPolicy(true)
    end
    self:SetWidgetVisibility("CanvasPanel_Link", UE4.ESlateVisibility.Collapsed)
    if _G.PM_I18N then
      self:SetWidgetVisibility("Canvas_Declears", UE4.ESlateVisibility.Collapsed)
    end
  end
  local versionStr = ObjectUtil:GetTextFromFormat(loginInfo.verContent, {
    gameVersion = loginInfo.gameVersion,
    resVersion = loginInfo.resVersion
  })
  self.TxtGameVersion:SetText(versionStr)
  self:BindEvent()
  self:AddDelayTimeTask(0.1, function()
    if SpecifySever then
      self:OnClickReLoginDirServer()
    end
    if AutoLogin then
      self:OnClickedLogin()
    end
  end)
end

function LoginPageBase:BindEvent()
  self.EnterAfterAuthedEvent = LuaEvent.new()
  if self.Btn_EnterGame then
    self.Btn_EnterGame.OnClicked:Add(self, self.OnClickedLogin)
  end
  if self.Btn_EnterGame_SkipSequence then
    self.Btn_EnterGame_SkipSequence.OnClicked:Add(self, self.OnClickedLoginSkipSequence)
  end
  if self.Btn_RandomNick then
    self.Btn_RandomNick.OnClicked:Add(self, self.OnClickRandomNick)
  end
  if self.Btn_CreatePlayer then
    self.Btn_CreatePlayer.OnClicked:Add(self, self.OnClickCreatePlayer)
  end
  if self.Btn_HidePassword then
    self.Btn_HidePassword.OnClicked:Add(self, self.OnPwdVisible)
  end
  if self.Btn_ShowPassword then
    self.Btn_ShowPassword.OnClicked:Add(self, self.OnPwdVisible)
  end
  if self.Button_AgeTips then
    self.Button_AgeTips.OnClicked:Add(self, self.OnClickAgeTips)
  end
  if self.Button_Known then
    self.Button_Known.OnClickEvent:Add(self, self.OnClickKnown)
  end
  if self.Btn_SelectDirServer then
    self.Btn_SelectDirServer.OnClicked:Add(self, self.OnClickSelectDirServer)
  end
  if self.Btn_ReLoginDirServer then
    self.Btn_ReLoginDirServer.OnClicked:Add(self, self.OnClickReLoginDirServer)
  end
  if self.CheckBox_Policy then
    self.CheckBox_Policy.OnCheckStateChanged:Add(self, self.OnCheckStateChangedPolicy)
  end
  if self.Button_UserAgreement then
    self.Button_UserAgreement.OnClicked:Add(self, self.OnClickedUserAgreement)
  end
  if self.Button_PrivacyPolicy then
    self.Button_PrivacyPolicy.OnClicked:Add(self, self.OnClickedPrivacyPolicy)
  end
  if self.Button_ChildrenPrivacyPolicy then
    self.Button_ChildrenPrivacyPolicy.OnClicked:Add(self, self.OnClickedChildrenPrivacyPolicy)
  end
  if self.Button_ThirdPartyList then
    self.Button_ThirdPartyList.OnClicked:Add(self, self.OnClickedThirdPartyList)
  end
  if self.BtnReplayCG then
    self.BtnReplayCG.OnClicked:Add(self, self.OnClickPlayPreStoryCG)
    self.BtnReplayCG.OnHovered:Add(self, self.ShowReplayCGTips)
    self.BtnReplayCG.OnUnhovered:Add(self, self.HideReplayCGTips)
  end
  if self.BtnHideQRCode then
    self.BtnHideQRCode.OnClickEvent:Add(self, self.HideCommunityQRCode)
  end
end

function LoginPageBase:OnClose()
  if self.Btn_EnterGame then
    self.Btn_EnterGame.OnClicked:Remove(self, self.OnClickedLogin)
  end
  if self.Btn_EnterGame_SkipSequence then
    self.Btn_EnterGame_SkipSequence.OnClicked:Remove(self, self.OnClickedLoginSkipSequence)
  end
  if self.Btn_RandomNick then
    self.Btn_RandomNick.OnClicked:Remove(self, self.OnClickRandomNick)
  end
  if self.Btn_CreatePlayer then
    self.Btn_CreatePlayer.OnClicked:Remove(self, self.OnClickCreatePlayer)
  end
  if self.Btn_HidePassword then
    self.Btn_HidePassword.OnClicked:Remove(self, self.OnPwdVisible)
  end
  if self.Btn_ShowPassword then
    self.Btn_ShowPassword.OnClicked:Remove(self, self.OnPwdVisible)
  end
  if self.Button_AgeTips then
    self.Button_AgeTips.OnClicked:Remove(self, self.OnClickAgeTips)
  end
  if self.Button_Known then
    self.Button_Known.OnClickEvent:Remove(self, self.OnClickKnown)
  end
  if self.Btn_SelectDirServer then
    self.Btn_SelectDirServer.OnClicked:Remove(self, self.OnClickSelectDirServer)
  end
  if self.Btn_ReLoginDirServer then
    self.Btn_ReLoginDirServer.OnClicked:Remove(self, self.OnClickReLoginDirServer)
  end
  if self.CheckBox_Policy then
    self.CheckBox_Policy.OnCheckStateChanged:Remove(self, self.OnCheckStateChangedPolicy)
  end
  if self.Button_UserAgreement then
    self.Button_UserAgreement.OnClicked:Remove(self, self.OnClickedUserAgreement)
  end
  if self.Button_PrivacyPolicy then
    self.Button_PrivacyPolicy.OnClicked:Remove(self, self.OnClickedPrivacyPolicy)
  end
  if self.Button_ChildrenPrivacyPolicy then
    self.Button_ChildrenPrivacyPolicy.OnClicked:Remove(self, self.OnClickedChildrenPrivacyPolicy)
  end
  if self.Button_ThirdPartyList then
    self.Button_ThirdPartyList.OnClicked:Remove(self, self.OnClickedThirdPartyList)
  end
  if self.BtnReplayCG then
    self.BtnReplayCG.OnClicked:Remove(self, self.OnClickPlayPreStoryCG)
    self.BtnReplayCG.OnHovered:Remove(self, self.ShowReplayCGTips)
    self.BtnReplayCG.OnUnhovered:Remove(self, self.HideReplayCGTips)
  end
  if self.IsSoundEnable == false then
    self:K2_PostAkEvent(self.AkEventEmpty)
    self:TurnOffAudio()
  end
  if self.media_loop_timer then
    self.media_loop_timer:EndTask()
    self.media_loop_timer = nil
  end
end

function LoginPageBase:PlayBgVideo()
  if not self.BgMediaPlayer or not self.BgVideoPlaylist then
    return
  end
  if self.BgVideoPlaylist then
    self.BgVideoPlaylist:RemoveAt(0)
  end
  self.BgVideoPlaylist:AddFile(self.BgMediaFile.FilePath)
  self.BgMediaPlayer:OpenPlaylist(self.BgVideoPlaylist)
  self.BgMediaPlayer:SetLooping(true)
  self.BgMediaPlayer:Play()
  self.duration = 0.0
  self.BgMediaPlayer.OnMediaOpened:Add(self, function()
    self.duration = UE4.UKismetMathLibrary.GetTotalSeconds(self.BgMediaPlayer:GetDuration())
    LogDebug("LoginLog", "LoginPageBase:PlayBgVideo, BgMediaPlayer OnMediaOpened GetDuration: %f", self.duration)
  end)
  self.media_loop_timer = TimerMgr:AddFrameTask(0, 1, 0, function()
    if self.BgMediaPlayer then
      local playtime = UE4.UKismetMathLibrary.GetTotalSeconds(self.BgMediaPlayer:GetTime())
      if playtime < self.duration then
        local left_secs = self.duration - playtime
        if left_secs < 0.1 or left_secs < _G.GameDeltaTime * 2 then
          LogDebug("LoginLog", "LoginPageBase:PlayBgVideo, Rewind and PlayAndSeek on time: %f, duration: %f DeltaTime: %f", playtime, self.duration, _G.GameDeltaTime)
          self.BgMediaPlayer:Rewind()
          self.BgMediaPlayer:PlayAndSeek()
        end
      end
    end
  end)
end

function LoginPageBase:CloseMediaPlayer()
  if self.BgMediaPlayer then
    self.BgMediaPlayer:Close()
  end
end

function LoginPageBase:SetHintMsg(msg, errorCode)
  local errCode = errorCode or 0
  if (not msg or UE4.UKismetTextLibrary.TextIsEmpty(msg)) and 0 == errCode then
    return
  end
  local AkUserWidget = self:Cast(UE4.UPMLoginPageWidget)
  if AkUserWidget and AkUserWidget:IsValid() then
    self:K2_StopAkEvent(AkUserWidget.AkHintErrorMsg)
  end
  if errCode > 0 then
    if AkUserWidget and AkUserWidget:IsValid() then
      self:K2_PostAkEvent(AkUserWidget.AkHintErrorMsg, true)
    end
    GameFacade:SendNotification(NotificationDefines.ShowCommonTipCmd, msg)
    if UE4.UKismetTextLibrary.TextIsEmpty(msg) then
      LogError("LogOnline Error", "Error Code: %d, not in table", errCode)
    end
  end
end

function LoginPageBase:SetPageState(state, param)
  if state == LoginMediator.ViewState.LogoutState then
    self:GotoPageStateLogout(param)
  elseif state == LoginMediator.ViewState.Authed then
    self:GotoPageStateAuthed(param)
  elseif state == LoginMediator.ViewState.PlatformLogout then
    self:GotoPageStatePlatformLogout(param)
  elseif state == LoginMediator.ViewState.PlatformAuthed then
    self:GotoPageStatePlatformAuthed(param)
  elseif state == LoginMediator.ViewState.CreatePlayer then
    self:GotoPageStateCreatePlayer(param)
  end
end

function LoginPageBase:GotoPageStateLogout(publicChannel, bRetry)
end

function LoginPageBase:GotoPageStateAuthed(param)
end

function LoginPageBase:GotoPageStatePlatformLogout(param)
end

function LoginPageBase:GotoPageStatePlatformAuthed(param)
end

function LoginPageBase:GotoPageStateCreatePlayer(playerName)
  self:SetHintMsg()
end

function LoginPageBase:EnterGameAfterAuthed()
  self.EnterAfterAuthedEvent()
  self:SetWidgetVisibility("BtnLoginLobby", UE4.ESlateVisibility.Collapsed)
  self:SetWidgetVisibility("TextLoginLobby", UE4.ESlateVisibility.Collapsed)
  self:SetWidgetVisibility("TextEnterLobby", UE4.ESlateVisibility.SelfHitTestInvisible)
end

function LoginPageBase:LoginBtnsEnable(isEnable)
  if self.Btn_EnterGame then
    self.Btn_EnterGame:SetIsEnabled(isEnable)
  end
  if self.Btn_EnterGame_SkipSequence then
    self.Btn_EnterGame_SkipSequence:SetIsEnabled(isEnable)
  end
  if self.Btn_QQLogin then
    self.Btn_QQLogin:SetIsEnabled(isEnable)
  end
  if self.Btn_WeChatLogin then
    self.Btn_WeChatLogin:SetIsEnabled(isEnable)
  end
end

function LoginPageBase:PlatformLoginBtnsEnable(isEnable)
  if self.BtnAutoLogin then
    self.BtnAutoLogin:SetIsEnabled(isEnable)
  end
end

function LoginPageBase:ShowRandomName(RandomName)
  self.Txt_NickName:SetText(RandomName)
end

function LoginPageBase:ShowSelectServer(isShow)
end

function LoginPageBase:UpdateServerIpPort(serverIpPort)
  if self.Text_DirServerIpPort then
    self.Text_DirServerIpPort:SetText(serverIpPort)
    GameFacade:SendNotification(NotificationDefines.Login.NtfReLoginServer, self.Text_DirServerIpPort:GetText())
  end
end

function LoginPageBase:OnPwdVisible()
  local curIsPassword = not self.Txt_Token.IsPassword
  self.Swicher_PwdVisible:SetActiveWidgetIndex(curIsPassword and 0 or 1)
  self.Txt_Token:SetIsPassword(curIsPassword)
end

function LoginPageBase:OnClickedLogin()
  local gameInstance = UE4.UGameplayStatics.GetGameInstance(LuaGetWorld())
  if gameInstance then
    gameInstance:SetLoginIsSkipSequence(true)
  end
  local guideProxy = GameFacade:RetrieveProxy(ProxyNames.NewPlayerGuideProxy)
  if guideProxy then
    guideProxy:SkipLoggingStep()
  end
  if self.Txt_OpenId then
    self.Txt_OpenId:SetText("95be8ae9fa454920d5e5f58bab7700abef0e6464fd03b40b649e00ac6d47a831")
  end
  if self.Txt_Token then
    self.Txt_Token:SetText("012345678")
  end
  GameFacade:SendNotification(NotificationDefines.Login.NtfDoLogin, LoginDefine.LoginChannelType.LCT_Develop)
end

function LoginPageBase:OnClickedLoginSkipSequence()
  local gameInstance = UE4.UGameplayStatics.GetGameInstance(LuaGetWorld())
  if gameInstance then
    gameInstance:SetLoginIsSkipSequence(true)
  end
  GameFacade:RetrieveProxy(ProxyNames.NewPlayerGuideProxy):SkipLoggingStep()
  GameFacade:SendNotification(NotificationDefines.Login.NtfDoLogin, LoginDefine.LoginChannelType.LCT_Develop)
end

function LoginPageBase:OnCheckStateChangedPolicy(bIsChecked)
  LogInfo("LoginPageBase:OnCheckStateChangedPolicy", tostring(bIsChecked))
  local LoginSubsystem = UE4.UPMLoginSubSystem.GetInstance(self)
  LoginSubsystem:SetCheckedPrivacyFlag(bIsChecked)
end

function LoginPageBase:CheckReadPolicy()
  local read = true
  if not PM_I18N and self.CheckBox_Policy and self.CheckBox_Policy:IsChecked() == false then
    read = false
    local readInfo = ConfigMgr:FromStringTable(StringTablePath.ST_Common, "PleaseRead")
    GameFacade:SendNotification(NotificationDefines.ShowCommonTipCmd, readInfo)
  end
  return read
end

function LoginPageBase:OnClickedUserAgreement()
  LogInfo("LoginPageBase:OnClickedUserAgreement", "")
  local WebUrlProxy = GameFacade:RetrieveProxy(ProxyNames.WebUrlProxy)
  local WebUrlMap = WebUrlProxy:GetWebUrlMap()
  if not GameUtil:IsMobilePlatform() then
    ViewMgr:OpenPage(LuaGetWorld(), UIPageNameDefine.WebViewPage, false, {
      url = WebUrlProxy:GetWebUrlByIndex(WebUrlMap.Enum_WebUrl.UserAgreement)
    })
  else
    local GCloudSdk = UE4.UPMGCloudSdkSubSystem.GetInst(LuaGetWorld())
    GCloudSdk:OpenWebView(WebUrlProxy:GetWebUrlByIndex(WebUrlMap.Enum_WebUrl.UserAgreement), 1, 0.7)
  end
end

function LoginPageBase:OnClickedPrivacyPolicy()
  LogInfo("LoginPageBase:OnClickedPrivacyPolicy", "")
  local WebUrlProxy = GameFacade:RetrieveProxy(ProxyNames.WebUrlProxy)
  local WebUrlMap = WebUrlProxy:GetWebUrlMap()
  if not GameUtil:IsMobilePlatform() then
    ViewMgr:OpenPage(LuaGetWorld(), UIPageNameDefine.WebViewPage, false, {
      url = WebUrlProxy:GetWebUrlByIndex(WebUrlMap.Enum_WebUrl.PrivacyPolicy)
    })
  else
    local GCloudSdk = UE4.UPMGCloudSdkSubSystem.GetInst(LuaGetWorld())
    GCloudSdk:OpenWebView(WebUrlProxy:GetWebUrlByIndex(WebUrlMap.Enum_WebUrl.PrivacyPolicy), 1, 0.7)
  end
end

function LoginPageBase:OnClickedChildrenPrivacyPolicy()
  LogInfo("LoginPageBase:OnClickedChildrenPrivacyPolicy", "")
  local WebUrlProxy = GameFacade:RetrieveProxy(ProxyNames.WebUrlProxy)
  local WebUrlMap = WebUrlProxy:GetWebUrlMap()
  if not GameUtil:IsMobilePlatform() then
    ViewMgr:OpenPage(LuaGetWorld(), UIPageNameDefine.WebViewPage, false, {
      url = WebUrlProxy:GetWebUrlByIndex(WebUrlMap.Enum_WebUrl.ChildrenPrivacyPolicy)
    })
  else
    local GCloudSdk = UE4.UPMGCloudSdkSubSystem.GetInst(LuaGetWorld())
    GCloudSdk:OpenWebView(WebUrlProxy:GetWebUrlByIndex(WebUrlMap.Enum_WebUrl.ChildrenPrivacyPolicy), 1, 0.7)
  end
end

function LoginPageBase:OnClickedThirdPartyList()
  LogInfo("LoginPageBase:OnClickedThirdPartyList", "")
  local WebUrlProxy = GameFacade:RetrieveProxy(ProxyNames.WebUrlProxy)
  local WebUrlMap = WebUrlProxy:GetWebUrlMap()
  if not GameUtil:IsMobilePlatform() then
    ViewMgr:OpenPage(LuaGetWorld(), UIPageNameDefine.WebViewPage, false, {
      url = WebUrlProxy:GetWebUrlByIndex(WebUrlMap.Enum_WebUrl.ThirdPartyList)
    })
  else
    local GCloudSdk = UE4.UPMGCloudSdkSubSystem.GetInst(LuaGetWorld())
    GCloudSdk:OpenWebView(WebUrlProxy:GetWebUrlByIndex(WebUrlMap.Enum_WebUrl.ThirdPartyList), 1, 0.7)
  end
end

function LoginPageBase:OnClickRandomNick()
  GameFacade:SendNotification(NotificationDefines.Login.NtfReqRandomName)
end

function LoginPageBase:OnClickCreatePlayer()
  GameFacade:SendNotification(NotificationDefines.Login.NtfDoCreatPlayer, self.Txt_NickName:GetText())
end

function LoginPageBase:OnClickRegister()
  GameFacade:SendNotification(NotificationDefines.Login.NtfOpenRegisterPage)
end

function LoginPageBase:OnClickResetPwd()
  GameFacade:SendNotification(NotificationDefines.Login.NtfOpenResetPwdPage)
end

function LoginPageBase:OnClickAgeTips()
  self:SetWidgetVisibility("CanvasPanel_Policy", UE4.ESlateVisibility.Visible)
end

function LoginPageBase:OnClickKnown()
  self:SetWidgetVisibility("CanvasPanel_Policy", UE4.ESlateVisibility.Hidden)
end

function LoginPageBase:OnClickSelectDirServer()
  GameFacade:SendNotification(NotificationDefines.Login.NtfShowSelectServerPage)
end

function LoginPageBase:OnClickReLoginDirServer()
  if not self.Text_DirServerIpPort then
    return
  end
  GameFacade:SendNotification(NotificationDefines.Login.NtfReLoginServer, self.Text_DirServerIpPort:GetText())
end

function LoginPageBase:OnClickRealIdAuth()
  ViewMgr:OpenPage(self, UIPageNameDefine.AuthPage)
end

function LoginPageBase:OnClickPlayPreStoryCG(isFirstPlay)
  self:PreReplayCG()
  ViewMgr:OpenPage(self, UIPageNameDefine.PrefaceStoryPage, nil, {
    IsReplay = not isFirstPlay
  })
end

function LoginPageBase:ShowReplayCGTips()
  self:SetWidgetVisibility("CanvasReplayTips", UE4.ESlateVisibility.SelfHitTestInvisible)
end

function LoginPageBase:HideReplayCGTips()
  self:SetWidgetVisibility("CanvasReplayTips", UE4.ESlateVisibility.Collapsed)
end

function LoginPageBase:PreReplayCG()
  if self.AkEventEmpty and self.AkEventEmpty:IsValid() then
    self:K2_PostAkEvent(self.AkEventEmpty)
  end
  self:CloseMediaPlayer()
end

function LoginPageBase:AfterReplayCG()
  if self.AkEventBGM and self.AkEventBGM:IsValid() then
    self:K2_PostAkEvent(self.AkEventBGM)
  end
  self:PlayBgVideo()
end

function LoginPageBase:ShowCommunityQRCode()
  self:SetWidgetVisibility("CanvasCommunityQRCode", UE4.ESlateVisibility.SelfHitTestInvisible)
end

function LoginPageBase:HideCommunityQRCode()
  self:SetWidgetVisibility("CanvasCommunityQRCode", UE4.ESlateVisibility.Collapsed)
end

function LoginPageBase:CanUseAutoLogin()
  return false
end

return LoginPageBase
