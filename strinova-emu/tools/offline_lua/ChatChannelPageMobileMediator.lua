local ChatChannelPageMobileMediator = class("ChatChannelPageMobileMediator", PureMVC.Mediator)
local ChatChannelPageMB
local chatDataDefine = require("Business/ChatNew/Proxies/ChatDataDefine")
local RoomEnum = require("Business/Room/Proxies/RoomEnumDefine")

function ChatChannelPageMobileMediator:ListNotificationInterests()
  return {
    NotificationDefines.Chat.GetGroupChatList,
    NotificationDefines.Chat.CreateChatGroup,
    NotificationDefines.Chat.ChangeChatPageStyle,
    NotificationDefines.Chat.ChangedCurrentSelectionFirstTab,
    NotificationDefines.Chat.Setting.ChatSettingUpdateCmd,
    NotificationDefines.Chat.OnResAllWorldChannel,
    NotificationDefines.Chat.SendMsgReback,
    NotificationDefines.Chat.RecvMsg,
    NotificationDefines.Chat.UpdateCacheTeamCardData,
    NotificationDefines.Chat.CacheCurrentClickTeamCard,
    NotificationDefines.Chat.RefreshAllCacheTeamCard,
    NotificationDefines.Chat.FastEnterTeam,
    NotificationDefines.Chat.FastEnterTeamResult,
    NotificationDefines.Chat.LoadPublicChannelHistoryMsg
  }
end

function ChatChannelPageMobileMediator:HandleNotification(notification)
  local name = notification:GetName()
  local body = notification:GetBody()
  if nil == body then
    return
  end
  if name == NotificationDefines.Chat.GetGroupChatList then
    for key, value in pairs(body) do
      self:ActivateChatChannel(value)
    end
    self:CreateChatHistory()
    self:EnsureChatHistory()
    self:SetChannelMsgUpdateSpeed()
  elseif name == NotificationDefines.Chat.CreateChatGroup then
    self:EnsureChatHistory()
    local type
    local menuType = ChatChannelPageMB:GetClickChannelMenuType()
    if menuType == chatDataDefine.EChatChannel.world then
      type = chatDataDefine.EChatPubicChannelItemType.WorldChannel
    elseif menuType == chatDataDefine.EChatChannel.region then
      type = chatDataDefine.EChatPubicChannelItemType.RegionChannel
    elseif menuType == chatDataDefine.EChatChannel.language then
      type = chatDataDefine.EChatPubicChannelItemType.LanguageChannel
    end
    if nil ~= type and (body.group_type == chatDataDefine.EChatChannel.world or body.group_type == chatDataDefine.EChatChannel.region or body.group_type == chatDataDefine.EChatChannel.language) then
      local worldChatProxy = GameFacade:RetrieveProxy(ProxyNames.WorldChatProxy)
      if worldChatProxy then
        if body.bModify then
          if body.group_type == menuType then
            worldChatProxy:SetPublicChannelChatId(type, body.group_id)
            self:ClearOldChatHistory(type)
            self:ActivateChatChannel(body)
            ChatChannelPageMB:OnSelectChatType(type, body.group_type)
            ChatChannelPageMB:OnItemSelectionChangedCallback(type)
            self:SetChannelMsgUpdateSpeed(body.group_id)
          else
            LogError("ChatChannelPageMobileMediator", "\230\155\180\230\141\162\233\162\145\233\129\147\229\164\177\232\180\165\239\188\140\232\175\183\230\177\130\231\154\132\233\162\145\233\129\147\231\177\187\229\158\139\228\184\186: %s,   \229\155\158\229\164\141\231\154\132\233\162\145\233\129\147\231\177\187\229\158\139\228\184\186\239\188\154 %s", menuType, body.group_type)
          end
        else
          worldChatProxy:SetPublicChannelChatId(type, body.group_id)
          self:ClearOldChatHistory(type)
          self:ActivateChatChannel(body)
          ChatChannelPageMB:OnSelectChatType(type, body.group_type)
          ChatChannelPageMB:OnItemSelectionChangedCallback(type)
          self:SetChannelMsgUpdateSpeed(body.group_id)
        end
      end
    end
  elseif name == NotificationDefines.Chat.ChangeChatPageStyle then
    self.bPreMode = body
    if not self.bPreMode then
      self:ClearUpdateSelectFirstTabTimer()
      self.UpdateSelectFirstTabTH = TimerMgr:AddTimeTask(0.01, 0, 1, function()
        if self.curSelectionFirstTab == chatDataDefine.EChatTabType.ChatPubicChannel then
          ChatChannelPageMB:SelectionAllMsgTab()
          ChatChannelPageMB:ChangeRightFunPanel(0)
          if not ChatChannelPageMB.TeamCardList.bOpen then
            ChatChannelPageMB.TeamCardList.bAutoOpen = true
            ChatChannelPageMB.TeamCardList:SwitchListVisibility()
          end
          self:ClearUpdateSelectFirstTabTimer()
        end
      end)
    else
    end
    self:SetChannelMsgUpdateSpeed()
  elseif name == NotificationDefines.Chat.ChangedCurrentSelectionFirstTab then
    self.curSelectionFirstTab = body
    if self.curSelectionFirstTab == chatDataDefine.EChatTabType.ChatPubicChannel then
      ChatChannelPageMB:RestoreSelectChatTab()
      ChatChannelPageMB:SelectionAllMsgTab()
      self:OnSelectionMsgTab(chatDataDefine.EPubicChannelMsgTab.Team)
    end
    self:SetChannelMsgUpdateSpeed()
  elseif name == NotificationDefines.Chat.Setting.ChatSettingUpdateCmd then
    self.msgSwitch = 0 == body.msg[1]
    self.notifySwitch = 0 == body.notice[1]
  elseif name == NotificationDefines.Chat.OnResAllWorldChannel then
    local curChannelType = ChatChannelPageMB:GetCurrentSelectionChannelTab()
    local chatId = ChatChannelPageMB:GetChatInfoByChannelType(curChannelType)
    if chatId then
      self:ShowChannelList(body)
    else
      self:AutoReqEnterChannel(curChannelType, body)
    end
  elseif name == NotificationDefines.Chat.SendMsgReback then
    local inType = notification:GetType()
    local type = self:NotificationTypeCheck(inType)
    if nil == type then
      return
    end
    GameFacade:SendNotification(NotificationDefines.Chat.SendCardLastFlowServerResult, body.code)
    if 0 == body.code then
      ChatChannelPageMB:OnSendMsgCallback(body.code)
      ChatChannelPageMB:OnModifySendStatus(true)
    elseif body.code == 20306 then
      GameFacade:SendNotification(NotificationDefines.Chat.ShowChatForbiddenInfo)
      ChatChannelPageMB:OnModifySendStatus(false)
    else
      ChatChannelPageMB:OnModifySendStatus(false)
    end
  elseif name == NotificationDefines.Chat.RecvMsg then
    local inType = notification:GetType()
    local type = self:NotificationTypeCheck(inType)
    if nil == type then
      return
    end
    self:ReceiveMsg(type, body)
  elseif name == NotificationDefines.Chat.CacheCurrentClickTeamCard then
    self.reqEnterTeamId = body.teamId
    local teams = {
      [1] = self.reqEnterTeamId
    }
    GameFacade:RetrieveProxy(ProxyNames.WorldChatProxy):ReqTeamsBrief(teams)
  elseif name == NotificationDefines.Chat.UpdateCacheTeamCardData then
    if self.reqEnterTeamId > 0 then
      self:UpdateCacheTeamCardData(body)
    else
      self:UpdateAllCacheTeamCardData(body)
    end
  elseif name == NotificationDefines.Chat.RefreshAllCacheTeamCard then
    if self.viewComponent.TeamCardList then
      self.viewComponent.TeamCardList:CheckAllTeamCardState()
    end
  elseif name == NotificationDefines.Chat.FastEnterTeam then
    if not self.isWaitFastEnter then
      self.isWaitFastEnter = true
      local cardList = self.historyMsgMap[chatDataDefine.EChatPubicChannelItemType.TeamCardChannel][chatDataDefine.EPubicChannelMsgTab.Team]
      GameFacade:SendNotification(NotificationDefines.Chat.FastEnterTeamFilterCmd, cardList)
    end
  elseif name == NotificationDefines.Chat.FastEnterTeamResult then
    self.isWaitFastEnter = false
    if not body.enterSuccess then
      if body.errorTeamIds then
        self:ClearErrorTeamCard(body.errorTeamIds)
      end
    else
      UE.UPMDLogXSdk.CustomEvent("ChatPageType", "16")
    end
  elseif name == NotificationDefines.Chat.LoadPublicChannelHistoryMsg then
    self:LoadPublicChannelHistoryMsg(body.channelType, body.msgTabType, body.index)
  end
end

function ChatChannelPageMobileMediator:OnRegister()
  ChatChannelPageMobileMediator.super.OnRegister(self)
  self:SetValidPage()
  self:Init()
  ChatChannelPageMB.actionOnSelectionMsgTab:Add(self.OnSelectionMsgTab, self)
  ChatChannelPageMB.actionAutoRefChannelMsg:Add(self.SetChannelMsgUpdateSpeed, self)
  if TimerMgr then
    self.EnsureHistoryTH = TimerMgr:AddTimeTask(0.1, 0, 1, function()
      if self.historyMsgMap then
        self:EnsureChatHistory()
      end
    end)
  end
end

function ChatChannelPageMobileMediator:OnRemove()
  local worldChatProxy = GameFacade:RetrieveProxy(ProxyNames.WorldChatProxy)
  if worldChatProxy then
    worldChatProxy:SetPublicChannelHistoryMsg(self.historyMsgMap)
  end
  ChatChannelPageMB.actionOnSelectionMsgTab:Remove(self.OnSelectionMsgTab, self)
  ChatChannelPageMB.actionAutoRefChannelMsg:Remove(self.SetChannelMsgUpdateSpeed, self)
  for index, v in pairs(self.AutoRefreshMsgTH) do
    self:EndAutoRefreshMsgTask(index)
  end
  self:Init()
  self:ClearValidPage()
  ChatChannelPageMobileMediator.super.OnRemove(self)
end

function ChatChannelPageMobileMediator:SetValidPage()
  if not ChatChannelPageMB then
    ChatChannelPageMB = self:GetViewComponent()
  end
end

function ChatChannelPageMobileMediator:ClearValidPage()
  if ChatChannelPageMB then
    ChatChannelPageMB = nil
  end
end

function ChatChannelPageMobileMediator:Init()
  self.historyMsgMap = {}
  self.bPreMode = false
  self.msgSwitch = true
  self.notifySwitch = true
  self.curSelectionFirstTab = chatDataDefine.EChatTabType.ChatPubicChannel
  self.playerId = GameFacade:RetrieveProxy(ProxyNames.PlayerProxy):GetPlayerId()
  self.AutoRefreshMsgTH = {}
  self.reqEnterTeamId = -1
  self.lastTime = {}
  self.isWaitFastEnter = false
  self:ClearUpdateSelectFirstTabTimer()
end

function ChatChannelPageMobileMediator:ClearUpdateSelectFirstTabTimer()
  if self.UpdateSelectFirstTabTH then
    self.UpdateSelectFirstTabTH:EndTask()
    self.UpdateSelectFirstTabTH = nil
  end
  if self.EnsureHistoryTH then
    self.EnsureHistoryTH:EndTask()
    self.EnsureHistoryTH = nil
  end
end

function ChatChannelPageMobileMediator:EnsureChatHistory()
  if not self.historyMsgMap then
    self.historyMsgMap = {}
  end
  local len = 0
  if ChatChannelPageMB and ChatChannelPageMB.GetChannelTabLen then
    len = ChatChannelPageMB:GetChannelTabLen() or 0
  end
  for i = 1, len do
    if not self.historyMsgMap[i] then
      self.historyMsgMap[i] = {}
    end
    for key, val in pairs(chatDataDefine.EPubicChannelMsgTab) do
      if not self.historyMsgMap[i][val] then
        self.historyMsgMap[i][val] = {}
      end
    end
  end
  local teamType = chatDataDefine.EChatPubicChannelItemType.TeamCardChannel
  if not self.historyMsgMap[teamType] then
    self.historyMsgMap[teamType] = {}
  end
  if not self.historyMsgMap[teamType][chatDataDefine.EPubicChannelMsgTab.Team] then
    self.historyMsgMap[teamType][chatDataDefine.EPubicChannelMsgTab.Team] = {}
  end
  return self.historyMsgMap
end

function ChatChannelPageMobileMediator:NotificationTypeCheck(notificationType)
  local type
  if notificationType == NotificationDefines.Chat.MsgType.WorldChannel then
    type = chatDataDefine.EChatPubicChannelItemType.WorldChannel
  elseif notificationType == NotificationDefines.Chat.MsgType.RegionChannel then
    type = chatDataDefine.EChatPubicChannelItemType.RegionChannel
  elseif notificationType == NotificationDefines.Chat.MsgType.LanguageChannel then
    type = chatDataDefine.EChatPubicChannelItemType.LanguageChannel
  end
  return type
end

function ChatChannelPageMobileMediator:ActivateChatChannel(data)
  local worldChatProxy = GameFacade:RetrieveProxy(ProxyNames.WorldChatProxy)
  local type, chatName
  local chatId = data.group_id
  local sub_type = math.floor(chatId / 100) % 1000
  local num = chatId % 100
  local cfgName = ""
  if data.group_type == chatDataDefine.EChatChannel.world then
    type = chatDataDefine.EChatPubicChannelItemType.WorldChannel
    chatName = chatDataDefine.ChannelName.world
    cfgName = worldChatProxy:GetWorldChannelName(sub_type)
    if "" == cfgName then
      cfgName = cfgName .. tostring(num)
    end
  elseif data.group_type == chatDataDefine.EChatChannel.region then
    type = chatDataDefine.EChatPubicChannelItemType.RegionChannel
    chatName = chatDataDefine.ChannelName.region
    local regionName = worldChatProxy:GetRegionNameByID(sub_type)
    if nil == regionName then
      regionName = "Area " .. tostring(sub_type)
    end
    cfgName = regionName .. "-" .. tostring(num)
  elseif data.group_type == chatDataDefine.EChatChannel.language then
    type = chatDataDefine.EChatPubicChannelItemType.LanguageChannel
    chatName = chatDataDefine.ChannelName.language
    local languageName = worldChatProxy:GetLanguageChannelName(sub_type)
    if nil == languageName then
      languageName = "Language " .. tostring(sub_type)
    end
    cfgName = languageName .. "-" .. tostring(num)
  else
    return
  end
  worldChatProxy:SetPublicChannelChatId(type, chatId)
  if type and chatId then
    ChatChannelPageMB:ActivateChatChannel(type, chatId, chatName, cfgName)
  end
end

function ChatChannelPageMobileMediator:CreateChatHistory()
  self:EnsureChatHistory()
  local len = ChatChannelPageMB:GetChannelTabLen()
  for i = 1, len do
    local worldChatProxy = GameFacade:RetrieveProxy(ProxyNames.WorldChatProxy)
    if worldChatProxy then
      local chatId = ChatChannelPageMB:GetChatInfoByChannelType(i)
      local lastChatId = worldChatProxy:GetPublicChannelChatId(i)
      local cacheHistoryMsgMap = worldChatProxy:GetPublicChannelHistoryMsg()
      if chatId == lastChatId and cacheHistoryMsgMap and table.count(cacheHistoryMsgMap) > 0 then
        self.historyMsgMap = cacheHistoryMsgMap
        self.historyMsgMap[chatDataDefine.EChatPubicChannelItemType.TeamCardChannel] = {}
        if not self.historyMsgMap[chatDataDefine.EChatPubicChannelItemType.TeamCardChannel][chatDataDefine.EPubicChannelMsgTab.Team] then
          self.historyMsgMap[chatDataDefine.EChatPubicChannelItemType.TeamCardChannel][chatDataDefine.EPubicChannelMsgTab.Team] = {}
        end
        break
      else
        worldChatProxy:SetPublicChannelHistoryMsg()
        if not self.historyMsgMap[i] then
          self.historyMsgMap[i] = {}
          for key, val in pairs(chatDataDefine.EPubicChannelMsgTab) do
            if not self.historyMsgMap[i][val] then
              self.historyMsgMap[i][val] = {}
            end
          end
        end
        if not self.historyMsgMap[chatDataDefine.EChatPubicChannelItemType.TeamCardChannel] then
          self.historyMsgMap[chatDataDefine.EChatPubicChannelItemType.TeamCardChannel] = {}
          if not self.historyMsgMap[chatDataDefine.EChatPubicChannelItemType.TeamCardChannel][chatDataDefine.EPubicChannelMsgTab.Team] then
            self.historyMsgMap[chatDataDefine.EChatPubicChannelItemType.TeamCardChannel][chatDataDefine.EPubicChannelMsgTab.Team] = {}
          end
        end
      end
    end
  end
end

function ChatChannelPageMobileMediator:ClearOldChatHistory(type)
  self:EnsureChatHistory()
  if self.historyMsgMap[type] then
    for key, msgTabType in pairs(chatDataDefine.EPubicChannelMsgTab) do
      self.historyMsgMap[type][msgTabType] = {}
    end
  end
end

function ChatChannelPageMobileMediator:ShowChannelList(data)
  local worldChatProxy = GameFacade:RetrieveProxy(ProxyNames.WorldChatProxy)
  local menuType = ChatChannelPageMB:GetClickChannelMenuType()
  local needRefreshChatTab = 0
  local needRefreshChatId = 0
  if menuType == chatDataDefine.EChatChannel.world then
    needRefreshChatTab = chatDataDefine.EChatPubicChannelItemType.WorldChannel
    needRefreshChatId = ChatChannelPageMB:GetChatInfoByChannelType(needRefreshChatTab)
  elseif menuType == chatDataDefine.EChatChannel.region then
    needRefreshChatTab = chatDataDefine.EChatPubicChannelItemType.RegionChannel
    needRefreshChatId = ChatChannelPageMB:GetChatInfoByChannelType(needRefreshChatTab)
  elseif menuType == chatDataDefine.EChatChannel.language then
    needRefreshChatTab = chatDataDefine.EChatPubicChannelItemType.LanguageChannel
    needRefreshChatId = ChatChannelPageMB:GetChatInfoByChannelType(needRefreshChatTab)
  end
  local selfCityCode = tonumber(GameFacade:RetrieveProxy(ProxyNames.PlayerProxy):GetPlayerAttr(GlobalEnumDefine.PlayerAttributeType.emLocation))
  local selfSubType = 0
  if needRefreshChatId and 0 ~= needRefreshChatId then
    selfSubType = math.floor(needRefreshChatId / 100) % 1000
  else
    selfSubType = math.floor(selfCityCode / 10000)
  end
  local channelList = {}
  local selfChannel = {}
  for i, val in ipairs(data.items) do
    local channel = {}
    local subType = math.floor(val.channel / 100) % 1000
    if _G.PM_I18N then
      subType = math.floor(val.channel / 100) % 100
    end
    local num = val.channel % 100
    channel.channel = val.channel
    channel.channelType = math.floor(val.channel / 10000000)
    channel.subType = subType
    channel.num = num
    channel.count = val.count
    channel.markIsShow = false
    if val.channel == needRefreshChatId then
      ChatChannelPageMB:UpdateShowMenuChatTabHot(needRefreshChatTab, val.count)
    end
    if menuType == chatDataDefine.EChatChannel.world then
      if 0 ~= subType and subType < 100 then
        channel.name = worldChatProxy:GetWorldChannelName(subType)
        if channel.name == "" then
          channel.name = channel.name .. tostring(num)
          if channel.channel == needRefreshChatId then
            selfChannel = channel
          else
            table.insert(channelList, channel)
          end
        elseif channel.channel == needRefreshChatId then
          selfChannel = channel
        else
          table.insert(channelList, channel)
        end
      end
    elseif menuType == chatDataDefine.EChatChannel.region then
      channel.name = worldChatProxy:GetRegionNameByID(subType) .. "-" .. tostring(num)
      channel.cityCodeLevel = 0
      if subType == math.floor(selfCityCode / 10000) then
        channel.cityCodeLevel = 1
        channel.markIsShow = true
      end
      if subType == selfSubType then
        selfChannel = channel
      else
        table.insert(channelList, channel)
      end
    else
      channel.name = worldChatProxy:GetLanguageChannelName(subType) .. "-" .. tostring(num)
      if channel.channel == needRefreshChatId then
        selfChannel = channel
      else
        table.insert(channelList, channel)
      end
    end
  end
  local bSelect
  if menuType == chatDataDefine.EChatChannel.world then
    table.sort(channelList, function(a, b)
      if a.count == b.count then
        if a.subType == b.subType then
          return a.num < b.num
        else
          return a.subType < b.subType
        end
      else
        return a.count > b.count
      end
    end)
  elseif menuType == chatDataDefine.EChatChannel.region then
    table.sort(channelList, function(a, b)
      if a.cityCodeLevel == b.cityCodeLevel then
        if a.subType == b.subType then
          return a.num < b.num
        else
          return a.subType < b.subType
        end
      else
        return a.cityCodeLevel > b.cityCodeLevel
      end
    end)
    local tabWidget = ChatChannelPageMB:GetChatChannelTabByChannelType(chatDataDefine.EChatPubicChannelItemType.RegionChannel)
    bSelect = tabWidget:ChatChannelIsEmpty()
  elseif menuType == chatDataDefine.EChatChannel.language then
    table.sort(channelList, function(a, b)
      if a.count == b.count then
        if a.subType == b.subType then
          return a.num < b.num
        else
          return a.subType < b.subType
        end
      else
        return a.count > b.count
      end
    end)
  end
  if selfChannel and table.count(selfChannel) > 0 then
    table.insert(channelList, 1, selfChannel)
  end
  local openData = {
    channelList = channelList,
    menuType = ChatChannelPageMB:GetClickChannelMenuType(),
    bSelect = bSelect,
    newSelectChannelInfo = ChatChannelPageMB.newSelectChannelInfo
  }
  ViewMgr:OpenPage(ChatChannelPageMB, UIPageNameDefine.ChatChannelListPage, false, openData)
end

function ChatChannelPageMobileMediator:AutoReqEnterChannel(channelTabType, data)
  if channelTabType == chatDataDefine.EChatPubicChannelItemType.RegionChannel then
    if _G.PM_I18N then
      local worldChatProxy = GameFacade:RetrieveProxy(ProxyNames.WorldChatProxy)
      local CountryCode = tonumber(GameFacade:RetrieveProxy(ProxyNames.PlayerProxy):GetPlayerAttr(GlobalEnumDefine.PlayerAttributeType.emCountry))
      local selfSubType = 6
      if "US" == CountryCode then
        selfSubType = 6
      end
      local num = 1
      local reqChannelId = 0
      for i, val in ipairs(data.items) do
        local subType = math.floor(val.channel / 100) % 100
        if subType == selfSubType then
          reqChannelId = val.channel
          num = val.channel % 100
          break
        end
      end
      local regionName = worldChatProxy:GetRegionNameByID(selfSubType)
      if nil == regionName then
        regionName = "Area " .. tostring(selfSubType)
      end
      local name = regionName .. "-" .. tostring(num)
      ChatChannelPageMB.newSelectChannelInfo = {hotType = 0, name = name}
      GameFacade:RetrieveProxy(ProxyNames.WorldChatProxy):ReqModifyWorldChannel(reqChannelId)
    else
      local worldChatProxy = GameFacade:RetrieveProxy(ProxyNames.WorldChatProxy)
      local selfCityCode = tonumber(GameFacade:RetrieveProxy(ProxyNames.PlayerProxy):GetPlayerAttr(GlobalEnumDefine.PlayerAttributeType.emLocation))
      local selfSubType = math.floor(selfCityCode / 10000)
      local num = 1
      if 0 == selfSubType then
        selfSubType = 44
      end
      local reqChannelId = 0
      for i, val in ipairs(data.items) do
        local subType = math.floor(val.channel / 100) % 1000
        if subType == selfSubType then
          reqChannelId = val.channel
          num = val.channel % 100
          break
        end
      end
      local regionName = worldChatProxy:GetRegionNameByID(selfSubType)
      if nil == regionName then
        regionName = "Area " .. tostring(selfSubType)
      end
      local name = regionName .. "-" .. tostring(num)
      ChatChannelPageMB.newSelectChannelInfo = {hotType = 0, name = name}
      GameFacade:RetrieveProxy(ProxyNames.WorldChatProxy):ReqModifyWorldChannel(reqChannelId)
    end
  elseif channelTabType == chatDataDefine.EChatPubicChannelItemType.LanguageChannel then
    local reqChannelId = 0
    local currentLanguage = FunctionUtil:GetCurrentLanguage()
    local selfSubType = 2
    local num = 1
    if "en" == currentLanguage then
      selfSubType = 2
    elseif "zh-Hans" == currentLanguage then
      selfSubType = 1
    elseif "ja" == currentLanguage then
      selfSubType = 3
    elseif "ko" == currentLanguage then
      selfSubType = 4
    elseif "pt-BR" == currentLanguage then
      selfSubType = 5
    elseif "es-419" == currentLanguage then
      selfSubType = 6
    elseif "de" == currentLanguage then
      selfSubType = 7
    elseif "fr" == currentLanguage then
      selfSubType = 8
    elseif "ru" == currentLanguage then
      selfSubType = 9
    end
    for i, val in ipairs(data.items) do
      local subType = math.floor(val.channel / 100) % 100
      if subType == selfSubType then
        reqChannelId = val.channel
        num = val.channel % 100
        break
      end
    end
    local worldChatProxy = GameFacade:RetrieveProxy(ProxyNames.WorldChatProxy)
    local languageName = worldChatProxy:GetLanguageChannelName(selfSubType)
    if nil == languageName then
      languageName = "Language " .. tostring(selfSubType)
    end
    local name = languageName .. "-" .. tostring(num)
    ChatChannelPageMB.newSelectChannelInfo = {hotType = 0, name = name}
    worldChatProxy:ReqModifyWorldChannel(reqChannelId)
  end
end

function ChatChannelPageMobileMediator:SetChannelMsgUpdateSpeed(chatId)
  for index, v in pairs(self.AutoRefreshMsgTH) do
    self:EndAutoRefreshMsgTask(index)
  end
  if nil == chatId then
    local defaultChatId = ChatChannelPageMB:GetChatInfoByChannelType(ChatChannelPageMB:GetCurrentSelectionChannelTab())
    if nil == defaultChatId then
      return
    end
    chatId = ChatChannelPageMB:GetChatInfoByChannelType(ChatChannelPageMB:GetCurrentSelectionChannelTab())
  end
  local refreshTime = 0
  local len = ChatChannelPageMB:GetChannelTabLen()
  for index = 1, len do
    local Id = ChatChannelPageMB:GetChatInfoByChannelType(index)
    if Id then
      if self.bPreMode or self.curSelectionFirstTab ~= chatDataDefine.EChatTabType.ChatPubicChannel or Id ~= chatId then
        refreshTime = ChatChannelPageMB.LowFrequencyRefresh
      else
        refreshTime = ChatChannelPageMB.HighFrequencyRefresh
      end
      if nil == self.lastTime[Id] then
        self.lastTime[Id] = -1
      end
      self:StartAutoRefreshMsgTask(refreshTime, Id, index)
      self.lastTime[Id] = UE4.UPMLuaBridgeBlueprintLibrary.GetServerTime()
    end
  end
end

function ChatChannelPageMobileMediator:StartAutoRefreshMsgTask(refreshTime, chatId, index)
  local deltaTime = UE4.UPMLuaBridgeBlueprintLibrary.GetServerTime() - self.lastTime[chatId]
  if -1 == self.lastTime[chatId] or refreshTime <= deltaTime then
    GameFacade:RetrieveProxy(ProxyNames.WorldChatProxy):ReqUpdateWorldMsg(refreshTime, chatId)
  end
  if refreshTime > 0 then
    self.AutoRefreshMsgTH[index] = TimerMgr:AddTimeTask(refreshTime, 0, 1, function()
      self:StartAutoRefreshMsgTask(refreshTime, chatId, index)
    end)
  end
end

function ChatChannelPageMobileMediator:EndAutoRefreshMsgTask(index)
  if self.AutoRefreshMsgTH and self.AutoRefreshMsgTH[index] then
    self.AutoRefreshMsgTH[index]:EndTask()
    self.AutoRefreshMsgTH[index] = nil
  end
end

function ChatChannelPageMobileMediator:AddTeamCardToList(teamId, index)
end

function ChatChannelPageMobileMediator:DelTeamCardToList(teamId)
end

function ChatChannelPageMobileMediator:StartAutoRefreshTeamCardTask(refreshTime)
end

function ChatChannelPageMobileMediator:EndAutoRefreshTeamCardTask()
end

function ChatChannelPageMobileMediator:UpdateCacheTeamCardData(body)
  if self.reqEnterTeamId > 0 and 1 == #body then
    local enterTeamData = table.find(body, function(elem)
      return elem.team_id == self.reqEnterTeamId
    end)
    if enterTeamData then
      if 0 ~= enterTeamData.status and 0 == enterTeamData.in_match and 0 == enterTeamData.in_battle then
        GameFacade:RetrieveProxy(ProxyNames.ChatDataProxy):JoinTeam(enterTeamData.team_id, enterTeamData.player_id)
        UE.UPMDLogXSdk.CustomEvent("ChatPageType", "29")
      else
        local text = ConfigMgr:FromStringTable(StringTablePath.ST_RoomName, "TeamInvalid")
        GameFacade:SendNotification(NotificationDefines.ShowCommonTipCmd, text)
        if self.reqEnterTeamId > 0 then
          local inValidTeamIds = {
            [1] = self.reqEnterTeamId
          }
          self:ClearErrorTeamCard(inValidTeamIds)
        end
      end
    else
      local text = ConfigMgr:FromStringTable(StringTablePath.ST_RoomName, "TeamInvalid")
      GameFacade:SendNotification(NotificationDefines.ShowCommonTipCmd, text)
    end
  end
  self.reqEnterTeamId = -1
end

function ChatChannelPageMobileMediator:UpdateAllCacheTeamCardData(body)
  if body then
    local inValidTeamIds = {}
    local newTeamDatalist = {}
    for _, teamData in pairs(body) do
      if 0 ~= teamData.status and 0 == teamData.in_match and 0 == teamData.in_battle and teamData.player_count < teamData.total_player_count then
        local newTeamData = {}
        local roomModeSelectProxy = GameFacade:RetrieveProxy(ProxyNames.RoomModeSelectProxy)
        local modeType, modeList = roomModeSelectProxy:ParseMode(teamData.comb_mode)
        newTeamData.teamId = teamData.team_id
        newTeamData.allChildMode = modeList
        newTeamData.memberNum = tostring(teamData.player_count) .. "/" .. tostring(teamData.total_player_count)
        newTeamData.modeType = tostring(modeType)
        newTeamData.modeName = roomModeSelectProxy:GetModeTypeNameByModeType(modeType)
        table.insert(newTeamDatalist, newTeamData)
      else
        table.insert(inValidTeamIds, teamData.team_id)
      end
    end
    self:ClearErrorTeamCard(inValidTeamIds)
    self:RefreshTeamCardInfo(newTeamDatalist)
  end
end

function ChatChannelPageMobileMediator:ClearErrorTeamCard(body)
  local teamCardMsgList = self.historyMsgMap[chatDataDefine.EChatPubicChannelItemType.TeamCardChannel][chatDataDefine.EPubicChannelMsgTab.Team]
  for i = #teamCardMsgList, 1, -1 do
    local teamInfo = table.find(body, function(elem)
      return tonumber(elem) == tonumber(teamCardMsgList[i].cardData.teamId)
    end)
    if teamInfo then
      table.remove(teamCardMsgList, i)
    end
  end
  ChatChannelPageMB:ClearErrorTeamCard(body)
end

function ChatChannelPageMobileMediator:RefreshTeamCardInfo(body)
  local teamCardMsgList = self.historyMsgMap[chatDataDefine.EChatPubicChannelItemType.TeamCardChannel][chatDataDefine.EPubicChannelMsgTab.Team]
  for i = #teamCardMsgList, 1, -1 do
    local teamInfo = table.find(body, function(elem)
      return tonumber(elem.teamId) == tonumber(teamCardMsgList[i].cardData.teamId)
    end)
    if teamInfo then
      teamCardMsgList[i].cardData.allChildMode = teamInfo.allChildMode
      teamCardMsgList[i].cardData.memberNum = teamInfo.memberNum
      teamCardMsgList[i].cardData.modeName = teamInfo.modeName
      teamCardMsgList[i].cardData.modeType = teamInfo.modeType
    end
  end
  ChatChannelPageMB:UpdateTeamCardMsgList(self.historyMsgMap[chatDataDefine.EChatPubicChannelItemType.TeamCardChannel][chatDataDefine.EPubicChannelMsgTab.Team])
end

function ChatChannelPageMobileMediator:UpdateErrorTeamCardInfo()
end

function ChatChannelPageMobileMediator:ReceiveMsg(type, msgInfo)
  if not self.msgSwitch and msgInfo.player_id ~= self.playerId then
    return
  end
  local curSelectMsgTab = ChatChannelPageMB:GetCurrentSelectionMsgTab()
  local data = {
    chatId = msgInfo.group_id,
    chatNick = msgInfo.nick,
    chatMsg = msgInfo.msg,
    chatIcon = msgInfo.icon,
    chatIconFrame = msgInfo.icon_frame,
    chatIcon_Border = msgInfo.vc_border_id,
    isOwnMsg = msgInfo.player_id == self.playerId,
    playerId = msgInfo.player_id,
    level = msgInfo.level,
    bPreMode = self.bPreMode or curSelectMsgTab ~= chatDataDefine.EPubicChannelMsgTab.All,
    globalIndex = 0,
    localIndex = 0
  }
  if ChatChannelPageMB.EmoteFormat and string.startswith(data.chatMsg, UE4.UKismetStringLibrary.Left(ChatChannelPageMB.EmoteFormat, 15)) then
    data.bIsEmote = true
    data.emoteId = string.match(data.chatMsg, "[%d]+")
  else
    data.bIsEmote = false
  end
  local msgTabType
  self:splitMsgInfo(msgInfo.msg)
  if #self.strArr == #chatDataDefine.PlayerInfoCard or #self.strArr == #chatDataDefine.TeamCard then
    local cardData = {}
    local bIsShareCard = true
    for i, v in ipairs(self.strArr) do
      local cardInfo = string.split(v, "=")
      if #cardInfo > 1 then
        if cardInfo[1] ~= chatDataDefine.PlayerInfoCard[i] and cardInfo[1] ~= chatDataDefine.TeamCard[i] then
          bIsShareCard = false
          cardData = {}
          break
        end
        cardData[cardInfo[1]] = cardInfo[2]
      end
    end
    data.bIsShareCard = bIsShareCard
    if bIsShareCard then
      cardData.playerId = msgInfo.player_id
      data.cardData = cardData
      if tonumber(cardData.type) == chatDataDefine.EShareCard.Team then
        msgTabType = chatDataDefine.EPubicChannelMsgTab.Team
        if self:TeamCardMsgFilterCheck(cardData) then
          local cardMsgList = self.historyMsgMap[chatDataDefine.EChatPubicChannelItemType.TeamCardChannel][msgTabType]
          local isOverlay = false
          local key
          for i, cardMsgData in ipairs(cardMsgList) do
            if cardMsgData.cardData.teamId == data.cardData.teamId then
              key = i
              isOverlay = true
              break
            end
          end
          if isOverlay and key then
            table.remove(self.historyMsgMap[chatDataDefine.EChatPubicChannelItemType.TeamCardChannel][msgTabType], key)
          end
          local cacheTeamCardCnt = table.count(self.historyMsgMap[chatDataDefine.EChatPubicChannelItemType.TeamCardChannel][msgTabType])
          if cacheTeamCardCnt >= ChatChannelPageMB.TeamCardCacheMaxCount then
            table.remove(self.historyMsgMap[chatDataDefine.EChatPubicChannelItemType.TeamCardChannel][msgTabType], 1)
          end
          self:CacheNewMsgToHistoryMsg(chatDataDefine.EChatPubicChannelItemType.TeamCardChannel, msgTabType, data)
        else
          return
        end
      elseif tonumber(cardData.type) == chatDataDefine.EShareCard.PlayerInfo then
        cardData.nick = msgInfo.nick
        cardData.iconId = msgInfo.icon
        cardData.broderId = msgInfo.vc_border_id
        cardData.isOwnMsg = data.isOwnMsg
        msgTabType = chatDataDefine.EPubicChannelMsgTab.Card
        self:CacheNewMsgToHistoryMsg(type, chatDataDefine.EPubicChannelMsgTab.Card, data)
      end
    else
      msgTabType = chatDataDefine.EPubicChannelMsgTab.Other
      self:CacheNewMsgToHistoryMsg(type, chatDataDefine.EPubicChannelMsgTab.Other, data)
    end
  else
    data.bIsShareCard = false
    msgTabType = chatDataDefine.EPubicChannelMsgTab.Other
    self:CacheNewMsgToHistoryMsg(type, chatDataDefine.EPubicChannelMsgTab.Other, data)
  end
  if msgTabType ~= chatDataDefine.EPubicChannelMsgTab.Team then
    self:CacheNewMsgToHistoryMsg(type, chatDataDefine.EPubicChannelMsgTab.All, data)
  end
  if not self.bPreMode and self.curSelectionFirstTab == chatDataDefine.EChatTabType.ChatPubicChannel then
    if msgTabType ~= chatDataDefine.EPubicChannelMsgTab.Team then
      if curSelectMsgTab == msgTabType or curSelectMsgTab == chatDataDefine.EPubicChannelMsgTab.All then
        ChatChannelPageMB:ReceiveMsg(type, curSelectMsgTab, data, false)
      end
    elseif ChatChannelPageMB:TeamCardListIsDisplay() then
      ChatChannelPageMB:ReceiveMsg(nil, msgTabType, data, false)
    end
  end
end

function ChatChannelPageMobileMediator:OnSelectionMsgTab(type)
  self:EnsureChatHistory()
  local channelTab = ChatChannelPageMB:GetCurrentSelectionChannelTab()
  local data
  if type == chatDataDefine.EPubicChannelMsgTab.Team then
    channelTab = chatDataDefine.EChatPubicChannelItemType.TeamCardChannel
  end
  if self.historyMsgMap[channelTab] and self.historyMsgMap[channelTab][type] then
    data = self.historyMsgMap[channelTab][type]
  end
  if data then
    if type == chatDataDefine.EPubicChannelMsgTab.Team then
      ChatChannelPageMB:UpdateTeamCardMsgList(data)
    else
      local lastMsgIndex = #data + 1
      local msgLen = 0
      if type == chatDataDefine.EPubicChannelMsgTab.All then
        msgLen = ChatChannelPageMB.LoadAllMsgNum
      else
        msgLen = ChatChannelPageMB.LoadFilterMsgNum
      end
      local filterData = {}
      for i = 1, msgLen do
        if lastMsgIndex - i > 0 then
          local cacheMsgData = data[lastMsgIndex - i]
          if cacheMsgData then
            table.insert(filterData, 1, cacheMsgData)
          else
            break
          end
        end
      end
      ChatChannelPageMB:ChangedMsgTab(type, filterData)
    end
  end
end

function ChatChannelPageMobileMediator:LoadPublicChannelHistoryMsg(channelTabType, msgTabType, oldMsgIndex)
  self:EnsureChatHistory()
  if self.historyMsgMap[channelTabType] and self.historyMsgMap[channelTabType][msgTabType] then
    local data = {}
    local msgLen = 0
    if msgTabType == chatDataDefine.EPubicChannelMsgTab.All then
      msgLen = ChatChannelPageMB.LoadAllMsgNum
    else
      msgLen = ChatChannelPageMB.LoadFilterMsgNum
    end
    for i = 1, msgLen do
      if oldMsgIndex - i > 0 then
        local cacheMsgData = self.historyMsgMap[channelTabType][msgTabType][oldMsgIndex - i]
        if cacheMsgData then
          table.insert(data, 1, cacheMsgData)
        else
          break
        end
      end
    end
    ChatChannelPageMB:ReceiveMsg(channelTabType, msgTabType, data, true)
  end
end

function ChatChannelPageMobileMediator:CacheNewMsgToHistoryMsg(channelTabType, msgTabType, data)
  self:EnsureChatHistory()
  if not self.historyMsgMap[channelTabType] then
    self.historyMsgMap[channelTabType] = {}
  end
  if not self.historyMsgMap[channelTabType][msgTabType] then
    self.historyMsgMap[channelTabType][msgTabType] = {}
  end
  local index = #self.historyMsgMap[channelTabType][msgTabType] + 1
  if msgTabType == chatDataDefine.EPubicChannelMsgTab.All then
    data.globalIndex = index
  else
    data.localIndex = index
  end
  table.insert(self.historyMsgMap[channelTabType][msgTabType], data)
end

function ChatChannelPageMobileMediator:splitMsgInfo(msg)
  local tmpStrArr = string.split(msg, ",")
  self.strArr = {}
  local i = 1
  while i <= #tmpStrArr do
    if "" ~= tmpStrArr[i] then
      table.insert(self.strArr, tmpStrArr[i])
    end
    if string.find(tmpStrArr[i], chatDataDefine.PlayerInfoCard[2]) or string.find(tmpStrArr[i], chatDataDefine.TeamCard[2]) or string.find(tmpStrArr[i], chatDataDefine.ClanInfoCard[2]) then
      local k = i + 1
      for j = i + 1, #tmpStrArr do
        if string.find(tmpStrArr[j], chatDataDefine.PlayerInfoCard[3]) or string.find(tmpStrArr[j], chatDataDefine.TeamCard[3]) or string.find(tmpStrArr[j], chatDataDefine.ClanInfoCard[3]) then
          k = j - 1
          break
        end
      end
      local titleContentIndex = i + 1
      while k >= titleContentIndex do
        local emptyCharacterNumber = 0
        if "" == tmpStrArr[titleContentIndex] then
          local emptyCharacterIndex = titleContentIndex
          while k >= emptyCharacterIndex do
            if "" == tmpStrArr[emptyCharacterIndex] then
              emptyCharacterNumber = emptyCharacterNumber + 1
            else
              titleContentIndex = emptyCharacterIndex - 1
              break
            end
            emptyCharacterIndex = emptyCharacterIndex + 1
          end
          if emptyCharacterIndex == k + 1 then
            titleContentIndex = k + 1
          end
          self.strArr[i] = self.strArr[i] .. string.rep(",", emptyCharacterNumber)
        else
          self.strArr[i] = self.strArr[i] .. "," .. tmpStrArr[titleContentIndex]
        end
        titleContentIndex = titleContentIndex + 1
      end
      i = k + 1
    else
      i = i + 1
    end
  end
end

function ChatChannelPageMobileMediator:TeamCardMsgFilterCheck(cardData)
  local worldChatProxy = GameFacade:RetrieveProxy(ProxyNames.WorldChatProxy)
  local playModeProxy = GameFacade:RetrieveProxy(ProxyNames.PlayModeProxy)
  local playerProxy = GameFacade:RetrieveProxy(ProxyNames.PlayerProxy)
  local roomModeSelectProxy = GameFacade:RetrieveProxy(ProxyNames.RoomModeSelectProxy)
  local peakRankMatchDataProxy = GameFacade:RetrieveProxy(ProxyNames.PeakRankMatchDataProxy)
  if not (worldChatProxy and playModeProxy and playerProxy and roomModeSelectProxy) or not peakRankMatchDataProxy then
    return false
  end
  local playerInfo = playerProxy:GetPlayerInfo()
  local playerLevel = playerProxy:GetPlayerAttr(GlobalEnumDefine.PlayerAttributeType.emLevel) or 1
  local tmpStrArr = string.split(cardData.modeNumber, "/")
  local allChildMode = {}
  for i, modeIdStr in ipairs(tmpStrArr) do
    allChildMode[i] = tonumber(modeIdStr)
  end
  for i, childMode in ipairs(allChildMode) do
    local roomModeControlCfg = roomModeSelectProxy:GetModeCfg(childMode)
    if roomModeControlCfg then
      if playerLevel < roomModeControlCfg.Level then
        return false
      end
      if (childMode == RoomEnum.RoomModeControlMobile.RoomMode_RANK_BOMB or childMode == RoomEnum.RoomModeControlMobile.RoomMode_RANK_TEAM or childMode == RoomEnum.RoomModeControlMobile.RoomMode_RANK_PUSH_CAR) and cardData.playerId ~= self.playerId then
        local myRank = playerProxy:GetPlayerAttr(GlobalEnumDefine.PlayerAttributeType.emRank)
        local tmpRankStrArr, scoreMinLimit, scoreMaxLimit
        if string.IsNilOrEmpty(cardData.scoreLimit) then
          local DivisionCfg = peakRankMatchDataProxy:GetDivisionBConfigRow(0)
          scoreMinLimit = DivisionCfg.GroupMin
          scoreMaxLimit = DivisionCfg.GroupMax
        else
          tmpRankStrArr = string.split(cardData.scoreLimit, "-")
          scoreMinLimit = tonumber(tmpRankStrArr[1])
          scoreMaxLimit = tonumber(tmpRankStrArr[2])
        end
        if scoreMinLimit and scoreMaxLimit and myRank and myRank < scoreMinLimit or myRank > scoreMaxLimit then
          return false
        end
      end
    end
  end
  cardData.allChildMode = allChildMode
  return true
end

return ChatChannelPageMobileMediator
