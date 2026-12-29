local RoomCommonMobileProxy = class("RoomCommonMobileProxy", PureMVC.Proxy)
local RoomCommonProxy, GeneralRoomProxy
local RoomEnum = require("Business/Room/Proxies/RoomEnumDefine")
local SettingGameHelper = require("Business/Setting/Proxies/Helper/SettingGameHelper")
local chatDataDefine = require("Business/ChatNew/Proxies/ChatDataDefine")

function RoomCommonMobileProxy:OnRegister()
  self:InitParameters()
  local GlobalDelegateManager = GetGlobalDelegateManager()
  if GlobalDelegateManager and DelegateMgr then
    self.OnEndGameDelegateHandle = DelegateMgr:AddDelegate(GlobalDelegateManager.OnEndGameDelegateSubsystem, self, "OnEndGame")
    self.OnGuideEndDelegate = DelegateMgr:AddDelegate(GlobalDelegateManager.OnGuideEnd, self, "OnBoomGuideCompleted")
  end
  Proto.Msg.guide_unlock_room_mode_ntf:Reg(self.OnNtfGuideUnlockRoomMode, self)
  Proto.Msg.guide_unlock_room_mode_res:Reg(self.OnResGuideUnlockRoomMode, self)
  Proto.Msg.team_call_ready_ntf:Reg(self.OnNtfTeamCallReady, self)
  Proto.Msg.guide_battle_list_ntf:Reg(self.OnNtfGuideBattleList, self)
  Proto.Msg.guide_battle_list_res:Reg(self.OnResGuideBattleList, self)
end

function RoomCommonMobileProxy:OnRemove()
  local GlobalDelegateManager = GetGlobalDelegateManager()
  if self.OnEndGameDelegateHandle and GlobalDelegateManager then
    DelegateMgr:RemoveDelegate(GlobalDelegateManager.OnEndGameDelegateSubsystem, self.OnEndGameDelegateHandle)
    DelegateMgr:RemoveDelegate(GlobalDelegateManager.OnGuideEnd, self.OnGuideEndDelegate)
  end
  Proto.Msg.guide_unlock_room_mode_ntf:UnReg(self.OnNtfGuideUnlockRoomMode, self)
  Proto.Msg.guide_unlock_room_mode_res:UnReg(self.OnResGuideUnlockRoomMode, self)
  Proto.Msg.team_call_ready_ntf:UnReg(self.OnNtfTeamCallReady, self)
  Proto.Msg.guide_battle_list_ntf:UnReg(self.OnNtfGuideBattleList, self)
  Proto.Msg.guide_battle_list_res:UnReg(self.OnResGuideBattleList, self)
end

function RoomCommonMobileProxy:InitParameters()
  RoomCommonProxy = GameFacade:RetrieveProxy(ProxyNames.RoomDataProxy)
  GeneralRoomProxy = GameFacade:RetrieveProxy(ProxyNames.GeneralRoomProxy)
  self.guideBattleList = {}
end

function RoomCommonMobileProxy:UpdateRoomStatus()
  local roomMembers = RoomCommonProxy:GetRoomMembers()
  if table.count(roomMembers) > 0 then
    if GeneralRoomProxy:GetCachedPenaltyTime() > 0 then
      RoomCommonProxy:SetRoomStatus(RoomEnum.RoomStatus.Penalty)
      GeneralRoomProxy:SetTicket(0)
      return
    end
    for _, value in pairs(roomMembers) do
      if value.player_status then
        if value.player_status == Proto.Enum.EPlayerStatus.PlayerStatus_FIGHT then
          RoomCommonProxy:SetRoomStatus(RoomEnum.RoomStatus.InGame)
          return
        end
        if value.player_status == Proto.Enum.EPlayerStatus.PlayerStatus_MATCH then
          RoomCommonProxy:SetRoomStatus(RoomEnum.RoomStatus.Match)
          return
        end
        if value.player_status == Proto.Enum.EPlayerStatus.PlayerStatus_SETTLE then
          RoomCommonProxy:SetRoomStatus(RoomEnum.RoomStatus.NoReady)
          return
        end
        if value.player_status == Proto.Enum.EPlayerStatus.PlayerStatus_PRACTICE then
          RoomCommonProxy:SetRoomStatus(RoomEnum.RoomStatus.Practice)
          return
        end
      end
      if value.offline and RoomCommonProxy:IsInCustomRoom() then
        RoomCommonProxy:SetRoomStatus(RoomEnum.RoomStatus.Offline)
        return
      end
      if value.in_practice then
        RoomCommonProxy:SetRoomStatus(RoomEnum.RoomStatus.Practice)
        return
      end
      if value.status == Proto.Enum.EReadyStatus.ReadyStatus_NONE then
        RoomCommonProxy:SetRoomStatus(RoomEnum.RoomStatus.NoReady)
        return
      end
    end
    RoomCommonProxy:SetRoomStatus(RoomEnum.RoomStatus.Ready)
    GeneralRoomProxy:SetTicket(0)
  else
    RoomCommonProxy:SetRoomStatus(RoomEnum.RoomStatus.None)
  end
end

function RoomCommonMobileProxy:OnMobileNtfTeamInfo(data)
  local roomSetData = GameFacade:RetrieveProxy(ProxyNames.RoomModeSelectProxy):GetRoomSetDataMB()
  if not roomSetData or #roomSetData <= 0 then
    LogDebug("RoomCommonMobileProxy", "OnMobileNtfTeamInfo: roomSetData not initialized or no data")
    return
  end
  
  local function PushPageBasedOnModes()
    GameFacade:SendNotification(NotificationDefines.Room.BeforeEnterRoom, data)
    RoomCommonProxy:SetRoomPageType(RoomEnum.RoomShowType.Show)
    if data.mode == Proto.Enum.ERoomMode.RoomMode_ROOM then
      ViewMgr:PushPage(LuaGetWorld(), UIPageNameDefine.RoomPagePC, nil, true)
    else
      local openData = {}
      openData.bIsFirstEnter = true
      ViewMgr:PushPage(LuaGetWorld(), UIPageNameDefine.RankPCPage, openData, true)
    end
  end
  
  local GameState = UE4.UGameplayStatics.GetGameState(LuaGetWorld())
  if GameState and GameState.GetModeType then
    if GameState:GetModeType() == UE4.EPMGameModeType.FrontEnd then
      PushPageBasedOnModes()
    end
  else
    PushPageBasedOnModes()
  end
end

function RoomCommonMobileProxy:GetCustomRoomCampCapacityMB()
  local roomInfo = RoomCommonProxy:GetRoomInfo()
  if roomInfo and roomInfo.custom_camp_capacity then
    return roomInfo.custom_camp_capacity
  end
  return {}
end

function RoomCommonMobileProxy:GetCustomRoomMaxPlayerNumMB()
  if #self:GetCustomRoomCampCapacityMB() > 0 then
    local campCapacity = self:GetCustomRoomCampCapacityMB()
    local maxPlayer = 0
    for _, v in pairs(campCapacity) do
      maxPlayer = maxPlayer + v
    end
    return maxPlayer
  end
  return 10
end

function RoomCommonMobileProxy:GetCustomRoomPlayMode()
  if RoomCommonProxy:GetRoomInfo() then
    return GameFacade:RetrieveProxy(ProxyNames.MapProxy):GetMapType(RoomCommonProxy:GetRoomInfo().map_id)
  end
  return nil
end

function RoomCommonMobileProxy:GetGetCustomRoomWatchSlotMB()
  local roomInfo = RoomCommonProxy:GetRoomInfo()
  if roomInfo and roomInfo.watch_slot ~= nil then
    return roomInfo.watch_slot
  end
  return 0
end

function RoomCommonMobileProxy:GetGetCustomRoomWatchCountMB()
  local roomInfo = RoomCommonProxy:GetRoomInfo()
  if roomInfo and roomInfo.watcher_count ~= nil then
    return roomInfo.watcher_count
  end
  return 0
end

function RoomCommonMobileProxy:GetMatchMapsByRoomModes(roomModes)
  local modeMaps = {}
  if roomModes then
    for _, roomMode in ipairs(roomModes) do
      local maps = GameFacade:RetrieveProxy(ProxyNames.PeakRankMatchDataProxy):GetMapsByRoomMode(roomMode)
      for _, mapId in ipairs(maps) do
        if not table.containsValue(modeMaps, mapId) then
          table.insert(modeMaps, mapId)
        end
      end
    end
  else
    LogDebug("RoomCommonMobileProxy", "function GetMatchMapsByRoomModes: Get a nil param: roomModes")
  end
  return modeMaps
end

function RoomCommonMobileProxy:GetCurTeamRankMaps()
  local roomModeSelectProxy = GameFacade:RetrieveProxy(ProxyNames.RoomModeSelectProxy)
  local maps = {}
  local members = RoomCommonProxy:GetRoomMembers()
  if members then
    local maxRank = -1
    for index, value in ipairs(members) do
      maxRank = maxRank < value.rank and value.rank or maxRank
    end
    if RoomCommonProxy:GetRoomInfo() and roomModeSelectProxy:GetCurRoomModeType() == RoomEnum.ModeType.Rank and roomModeSelectProxy:GetMatchModes() and -1 ~= maxRank then
      for _, mode in pairs(roomModeSelectProxy:GetMatchModes()) do
        local modeMaps = GameFacade:RetrieveProxy(ProxyNames.PeakRankMatchDataProxy):GetMapsByRoomMode(mode) or {}
        for _, mapId in pairs(modeMaps) do
          local mapMinRank, mapMaxRank = GameFacade:RetrieveProxy(ProxyNames.PeakRankMatchDataProxy):GetMapRankRangeByMapId(mode, mapId)
          if mapMinRank and maxRank >= mapMinRank and not table.containsValue(maps, mapId) then
            table.insert(maps, mapId)
          end
        end
      end
    end
  end
  return maps
end

function RoomCommonMobileProxy:CheckMembersMapDownloadState(maps)
  local roomMembers = RoomCommonProxy:GetRoomMembers()
  local bIsAllDownload = true
  local NotDownloadMembers = {}
  if roomMembers then
    for _, member in ipairs(roomMembers) do
      if not member.robot then
        if not member.download_maps then
          LogDebug("RoomCommonMobileProxy", "CheckMembersMapDownloadState: member has not download_maps")
          return false, {}
        end
        for _, map in ipairs(maps) do
          if not table.containsValue(member.download_maps, map) then
            bIsAllDownload = false
            table.insert(NotDownloadMembers, member)
            break
          end
        end
      end
    end
    return bIsAllDownload, NotDownloadMembers
  end
  LogDebug("RoomCommonMobileProxy", "CheckMembersMapDownloadState: roomMembers is nil")
  return false, {}
end

function RoomCommonMobileProxy:IsOpenTrainingOutsideRoom()
  if self.bIsOpenTrainingOutsideRoom == nil then
    return false, nil
  end
  return self.bIsOpenTrainingOutsideRoom, self.trainingData
end

function RoomCommonMobileProxy:SetIsOpenTrainingOutsideRoom(bIsOutsideRoom, trainingData)
  self.bIsOpenTrainingOutsideRoom = bIsOutsideRoom
  self.trainingData = trainingData
end

function RoomCommonMobileProxy:OnNtfStartGame(data)
  -- OFFLINE FAKE QUEUE: server sends enter_battle_ntf with ip="offline".
  -- Skip the dedicated-server handshake and load the selected map locally.
  if data and 0 == data.code and (data.ip == "offline" or data.ip == "local") then
    pcall(function()
      local sdk = UE4.UPMGCloudSdkSubSystem.GetInst(LuaGetWorld())
      if sdk and sdk.CloseWebView then
        sdk:CloseWebView()
      end
    end)
    if GeneralRoomProxy then
      GeneralRoomProxy:SetTicket(0)
    end
    if RoomCommonProxy then
      RoomCommonProxy.dsRoomInfo = data
      RoomCommonProxy:SetRoomStatus(RoomEnum.RoomStatus.InGame)
    end
    GameFacade:SendNotification(NotificationDefines.Room.EnterBattleMobileCmd)
    local scenePath = nil
    pcall(function()
      local rows = ConfigMgr:GetMapCfgTableRows():ToLuaTable()
      local row = rows and rows[tostring(data.map_id)]
      if row and row.Scene and row.Scene ~= "None" and row.Scene ~= "" then
        scenePath = row.Scene
      end
    end)
    if not scenePath or "" == scenePath then
      scenePath = "/Game/PaperMan/Maps_MB/Envi_Umeda/Envi_Umeda_Bomb/Envi_Umeda"
    end
    LogInfo("RoomCommonMobileProxy", "OFFLINE enter battle map_id=%s scene=%s",
      tostring(data.map_id), tostring(scenePath))
    TimerMgr:AddTimeTask(0.4, 0, 1, function()
      UE4.UGameplayStatics.OpenLevel(LuaGetWorld(), scenePath, true, "")
    end)
    return
  end
  UE4.UPMGCloudSdkSubSystem.GetInst(LuaGetWorld()).CloseWebView()
  GeneralRoomProxy:SetTicket(0)
  if 0 ~= data.code then
    GameFacade:SendNotification(NotificationDefines.ShowCommonTipCmd, data.code)
    GameFacade:SendNotification(NotificationDefines.Room.EnterBattleMobileCmd)
    RoomCommonProxy:UpdateRoomStatus()
    return
  end
  
  local function DoStartGame()
    RoomCommonProxy.dsRoomInfo = data
    RoomCommonProxy:SetRoomStatus(RoomEnum.RoomStatus.InGame)
    local SM = UE4.UPMGlobalStateMachine.Get(LuaGetWorld())
    if SM then
      SM:TransferGlobalPlayingState_Pvp(data.map_id, RoomCommonProxy:GetDSUrl())
    end
  end
  
  local function DoCancelStart()
    GameFacade:SendNotification(NotificationDefines.ReConnectToDS, nil, NotificationDefines.ReConnectToDSType.GiveUp)
    GameFacade:SendNotification(NotificationDefines.Room.EnterBattleMobileCmd)
  end
  
  local resProxy = GameFacade:RetrieveProxy(ProxyNames.GameResProxy)
  local resInfo = resProxy:GetResInfoByMapID(data.map_id)
  if not resInfo or resInfo:IsResReady() then
    DoStartGame()
    return
  end
  local pageData = {}
  pageData.resID = resInfo:GetID()
  pageData.returnTxt = ConfigMgr:FromStringTable(StringTablePath.ST_Common, "Confirm_BackToLobby")
  
  function pageData.cb(isFinished)
    if isFinished then
      DoStartGame()
    else
      DoCancelStart()
    end
  end
  
  ViewMgr:OpenPage(LuaGetWorld(), UIPageNameDefine.DownloadDialogPage, false, pageData)
end

function RoomCommonMobileProxy:OnEndGame()
  if self.isPendingUpdateNtf then
    self:DoNtfClientNeedUpdate()
  end
end

function RoomCommonMobileProxy:OnNtfClientNeedUpdate(data)
  if SettingGameHelper.CheckIsInGame() then
    self.isPendingUpdateNtf = true
    return
  end
  self:DoNtfClientNeedUpdate()
end

function RoomCommonMobileProxy:DoNtfClientNeedUpdate()
  local pageData = {}
  if GameUtil:IsIOSPlatform() then
    pageData.contentTxt = ConfigMgr:FromStringTable(StringTablePath.ST_RoomMobile, "SelfNeedUpdateClientTips_IOS")
  else
    pageData.contentTxt = ConfigMgr:FromStringTable(StringTablePath.ST_RoomMobile, "SelfNeedUpdateClientTips")
  end
  pageData.confirmTxt = ConfigMgr:FromStringTable(StringTablePath.ST_RoomMobile, "TipsConfirmText")
  pageData.bIsOneBtn = "One"
  
  function pageData.cb(bIsConfirm)
    self.isPendingUpdateNtf = false
    UE4.UPMWidgetBlueprintLibrary.RestartApplication(LuaGetWorld())
  end
  
  ViewMgr:OpenPage(LuaGetWorld(), UIPageNameDefine.MsgDialogPage, false, pageData)
end

function RoomCommonMobileProxy:GetUnlockRoomModes()
  return self.unlockRoomModes
end

function RoomCommonMobileProxy:AddToUnlockRoomModes(mode)
  if not self.unlockRoomModes then
    self.unlockRoomModes = {}
  end
  if not table.containsValue(self.unlockRoomModes, mode) then
    table.insert(self.unlockRoomModes, mode)
  end
end

function RoomCommonMobileProxy:OnBoomGuideCompleted(inType)
  if not GameUtil:IsMobilePlatform() or inType ~= UE4.EPMGameModeType.BombGuide then
    return
  end
  GameFacade:RetrieveProxy(ProxyNames.RoomDataProxy):ReqTeamLeavePractice()
end

function RoomCommonMobileProxy:BackToRoomWhenHide()
  if not RoomCommonProxy:IsInCustomRoom() then
    ViewMgr:PushPage(LuaGetWorld(), UIPageNameDefine.RankPCPage)
  else
    ViewMgr:PushPage(LuaGetWorld(), UIPageNameDefine.RoomPagePC)
  end
  RoomCommonProxy:SetRoomPageType(RoomEnum.RoomShowType.Show)
  if not RoomCommonProxy:GetIsInMatch() then
    ViewMgr:ClosePage(LuaGetWorld(), UIPageNameDefine.MatchTimeCounterPage)
  end
end

function RoomCommonMobileProxy:UpdateChatChannelOnUpdateMember()
  local roomMembers = RoomCommonProxy:GetRoomMembers()
  if roomMembers and #roomMembers > 1 then
    if RoomCommonProxy:IsInCustomRoom() then
      GameFacade:SendNotification(NotificationDefines.Chat.UpdateChatPreViewChannel, chatDataDefine.ModifyChatPreViewChannel.CustomRoom)
    else
      GameFacade:SendNotification(NotificationDefines.Chat.UpdateChatPreViewChannel, chatDataDefine.ModifyChatPreViewChannel.MatchRoom)
    end
  else
    GameFacade:SendNotification(NotificationDefines.Chat.UpdateChatPreViewChannel, chatDataDefine.ModifyChatPreViewChannel.Lobby)
  end
end

function RoomCommonMobileProxy:GetGuideBattleList()
  return self.guideBattleList
end

function RoomCommonMobileProxy:IsGuideBattleFinished(mode)
  if self.guideBattleList then
    return table.containsValue(self.guideBattleList, mode)
  end
  return false
end

function RoomCommonMobileProxy:OnNtfGuideUnlockRoomMode(data)
  LogInfo("OnNtfGuideUnlockRoomMode callback data:", TableToString(data))
  self.unlockRoomModes = {}
  for index, value in ipairs(data.mode_list) do
    if value.is_unlock then
      table.insert(self.unlockRoomModes, value.mode)
    end
  end
end

function RoomCommonMobileProxy:OnResGuideUnlockRoomMode(data)
  RoomCommonProxy:ReceiveResCode("OnResGuideUnlockRoomMode", data)
end

function RoomCommonMobileProxy:OnNtfTeamCallReady()
  LogDebug("RoomCommonMobileProxy", "OnNtfTeamCallReady")
  GameFacade:SendNotification(NotificationDefines.Room.OnNtfTeamCallReady)
  if not RoomCommonProxy:IsSelfLeader() and RoomCommonProxy:GetMemberInfo(RoomCommonProxy:GetPlayerId()).status == Proto.Enum.EReadyStatus.ReadyStatus_NONE then
    ShowCommonTip(ConfigMgr:FromStringTable(StringTablePath.ST_RoomMobile, "CallTeamPrepareReceive"))
  end
end

function RoomCommonMobileProxy:OnNtfGuideBattleList(data)
  LogDebug("RoomCommonMobileProxy", "OnNtfGuideBattleList")
  self.guideBattleList = data.arr_ids
end

function RoomCommonMobileProxy:OnResGuideBattleList(data)
  LogDebug("RoomCommonMobileProxy", "OnResGuideBattleList")
  if 0 == data.code then
    self.guideBattleList = data.arr_ids
  end
end

function RoomCommonMobileProxy:ReqGuideUnlockRoomMode(roomModes)
  local req = {}
  req.mode = roomModes
  LogInfo("ReqGuideUnlockRoomMode reqInfo:", TableToString(req))
  Proto.Msg.guide_unlock_room_mode_req(req):Send()
end

function RoomCommonMobileProxy:ReqTeamCallReady()
  local req = {}
  LogInfo("ReqTeamCallReady reqInfo:", TableToString(req))
  Proto.Msg.team_call_ready_req(req):Send()
end

function RoomCommonMobileProxy:ReqGuideBattleList()
  local req = {}
  LogInfo("ReqGuideBattleList reqInfo:", TableToString(req))
  Proto.Msg.guide_battle_list_req(req):Send()
end

return RoomCommonMobileProxy
