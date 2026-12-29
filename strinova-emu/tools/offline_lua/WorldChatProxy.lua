local WorldChatProxy = class("WorldChatProxy", PureMVC.Proxy)
local ChatEnum = require("Business/Chat/Proxies/ChatEnumDefine")
local chatDataDefine = require("Business/ChatNew/Proxies/ChatDataDefine")
local RoomEnum = require("Business/Room/Proxies/RoomEnumDefine")
local BusinessCardCfg = {}
local TeamCardCfg = {}
local FriendShortCutMsgCfg = {}
local TeamShortCutMsgCfg = {}
local RegionIdCfg = {}
local LanguageIdCfg = {}

function WorldChatProxy:ctor(proxyName, data)
  WorldChatProxy.super.ctor(self, proxyName, data)
  self:CleanData()
end

function WorldChatProxy:GetWorldChat()
  return self.worldChatInfo
end

function WorldChatProxy:SetWorldMsgSetting(newSetting)
  LogDebug("WorldChatProxy", "Set world msg receive:%d", newSetting)
  self.msgReceiveSetting = newSetting
  if self.msgReceiveSetting == ChatEnum.EWorldMsgSetting.ignore then
    self:ClearReservedMsg()
  end
end

function WorldChatProxy:GetWorldMsgSetting()
  return self.msgReceiveSetting
end

function WorldChatProxy:GetWorldChannelId(channelType)
  return self.worldChatInfo and self.worldChatInfo[channelType] and self.worldChatInfo[channelType].group_id or nil
end

function WorldChatProxy:GetWorldChannelName(channelId)
  if nil == channelId then
    channelId = self:GetWorldChannelId()
  end
  if nil == channelId then
    return ""
  end
  if nil == self.worldChatChannelNameCfg[channelId] then
    local formatText = ConfigMgr:FromStringTable(StringTablePath.ST_Chat, "WorldChatChannel")
    local stringMap = {
      [0] = channelId
    }
    return ObjectUtil:GetTextFromFormat(formatText, stringMap)
  else
    LogInfo("WorldChatProxy", "channelId" .. tostring(channelId))
    return self.worldChatChannelNameCfg[channelId] or ""
  end
end

function WorldChatProxy:GetRegionNameByID(id)
  local name = RegionIdCfg[id]
  if nil == name then
    local fallback = {
      [1] = "East Asia",
      [2] = "Southeast Asia",
      [3] = "Europe",
      [4] = "South America",
      [5] = "Oceania",
      [6] = "North America"
    }
    name = fallback[id] or ("Area " .. tostring(id))
  end
  return name
end

function WorldChatProxy:GetLanguageChannelName(id)
  if LanguageIdCfg[id] then
    return LanguageIdCfg[id].LanguageChannelName
  end
  return "Language " .. tostring(id)
end

function WorldChatProxy:GetBattleArea(id)
  local battleArea = {}
  local cfg = LanguageIdCfg[id]
  if not cfg then
    return battleArea
  end
  for i = 1, cfg.BattleArea:Length() do
    table.insert(battleArea, cfg.BattleArea:Get(i))
  end
  return battleArea
end

function WorldChatProxy:GetLanguageChannelIdBelongToInterfaceLanguage(currentInterfaceLanguage)
  for key, value in pairs(LanguageIdCfg) do
    for i = 1, value.InterfaceLanguage:Length() do
      local item = value.InterfaceLanguage:Get(i)
      if item == currentInterfaceLanguage then
        return value.LanguageChannelId
      end
    end
  end
  return 1
end

function WorldChatProxy:ClearReservedMsg()
  if self.showMsgTask then
    self.showMsgTask:EndTask()
    self.showMsgTask = nil
  end
  self.reservedMsgs = {}
end

function WorldChatProxy:InitWorldChannelNameCfg()
  local cfg = {}
  local arrRows = ConfigMgr:GetWorldChatChannelTableRow()
  if arrRows then
    for rowName, rowData in pairs(arrRows:ToLuaTable()) do
      cfg[tonumber(rowData.WorldChannelId)] = rowData.WorldChannelName
    end
  end
  self.worldChatChannelNameCfg = cfg
end

function WorldChatProxy:InitDefaultCardInfroCfg()
  local arrRows = ConfigMgr:GetDefaultCardIntroTableRow()
  if arrRows then
    for rowName, rowData in pairs(arrRows:ToLuaTable()) do
      if 1 == rowData.MessageType then
        table.insert(BusinessCardCfg, rowData.Message)
      else
        table.insert(TeamCardCfg, rowData.Message)
      end
    end
  end
end

function WorldChatProxy:InitDefaultShortCutMsgCfg()
  local arrRows = ConfigMgr:GetDefaultShortCutMsgTableRow()
  if arrRows then
    for rowName, rowData in pairs(arrRows:ToLuaTable()) do
      if 1 == rowData.MessageType then
        FriendShortCutMsgCfg[rowData.ShowIndex] = rowData.Message
        self.friendShortCutMsgList[rowData.ShowIndex] = rowData.Message
      else
        TeamShortCutMsgCfg[rowData.ShowIndex] = rowData.Message
        self.teamShortCutMsgList[rowData.ShowIndex] = rowData.Message
      end
    end
  end
end

function WorldChatProxy:InitRegionChannelCfg()
  if _G.PM_I18N then
    local arrRows = ConfigMgr:GetRegionChannelName()
    if arrRows then
      for rowName, rowData in pairs(arrRows:ToLuaTable()) do
        local subId = rowData.RegionChannelId
        if not RegionIdCfg[subId] then
          RegionIdCfg[subId] = rowData.RegionChannelName
        end
      end
    end
  else
    local arrRows = ConfigMgr:GetCityCode()
    if arrRows then
      for rowName, rowData in pairs(arrRows:ToLuaTable()) do
        local subId = math.floor(rowData.Id / 10000)
        if not RegionIdCfg[subId] then
          RegionIdCfg[subId] = rowData.Province
        end
      end
    end
  end
end

function WorldChatProxy:InitLanguageChannelCfg()
  local arrRows = ConfigMgr:GetLanguageChannelName()
  if arrRows then
    for rowName, rowData in pairs(arrRows:ToLuaTable()) do
      local subId = rowData.LanguageChannelId
      if not LanguageIdCfg[subId] then
        LanguageIdCfg[subId] = rowData
      end
    end
  end
end

function WorldChatProxy:InitTableCfg()
  self:InitWorldChannelNameCfg()
  self:InitDefaultCardInfroCfg()
  self:InitDefaultShortCutMsgCfg()
  self:InitRegionChannelCfg()
  if _G.PM_I18N then
    self.InitLanguageChannelCfg()
  end
end

function WorldChatProxy:CleanData()
  BusinessCardCfg = {}
  TeamCardCfg = {}
  FriendShortCutMsgCfg = {}
  TeamShortCutMsgCfg = {}
  self.isShowDivision = false
  self.isCustomBusinessCard = false
  self.isCustomTeamCard = false
  self.businessCardStr = ""
  self.teamCardStr = ""
  self.friendShortCutMsgList = {}
  self.teamShortCutMsgList = {}
  self.msgSwitch = 0
  self.noticeSwitch = 0
  self.defaltChatChannel = chatDataDefine.EChatChannel.world
  self.currentPublicChatChannel = nil
  self.sendChannelTypeStack = {}
  self.hiddenDivisionSwitch = chatDataDefine.HiddenDivisionSwitch.None
  self.rankModePreference = {}
  self.baseModePreference = {}
  self.publicChannelIdList = {}
  self.publicChannelHistoryMsg = {}
  self.lastRequestedChannel = -1
end

function WorldChatProxy:OnRegister()
  LogDebug("WorldChatProxy", "Register world Chat Data Proxy")
  WorldChatProxy.super.OnRegister(self)
  self.worldChatInfo = {}
  self.msgReceiveSetting = ChatEnum.EWorldMsgSetting.display
  self.reservedMsgs = {}
  self.updateFreq = 0
  self.updateFreqMaxTime = 5
  self.showMsgTask = nil
  self:InitTableCfg()
  local lobbyService = GetLobbyServiceHandle()
  if lobbyService then
    Proto.Msg.world_chat_channel_ntf:Reg(self.OnNtfWorldChatChannel, self)
    Proto.Msg.world_chat_modify_channel_res:Reg(self.OnResModifyChannel, self)
    Proto.Msg.world_chat_send_res:Reg(self.OnResSendWorldMsg, self)
    Proto.Msg.world_chat_recv_ntf:Reg(self.OnNtfWorldChatRecv, self)
    Proto.Msg.world_chat_msgs_res:Reg(self.OnResWorldChatMsgs, self)
    Proto.Msg.world_chat_clear_ntf:Reg(self.OnNtfWorldChatClear, self)
    Proto.Msg.business_team_card_ntf:Reg(self.OnNtfBusinessTeamCard, self)
    Proto.Msg.edit_business_team_card_res:Reg(self.OnResEditBusinessTeamCard, self)
    Proto.Msg.quick_reply_ntf:Reg(self.OnNtfQuickReply, self)
    Proto.Msg.edit_quick_reply_res:Reg(self.OnResEditQuickReply, self)
    Proto.Msg.chat_setting_ntf:Reg(self.OnNtfChatSetting, self)
    Proto.Msg.chat_setting_res:Reg(self.OnResChatSetting, self)
    Proto.Msg.teams_brief_query_res:Reg(self.OnResTeamsBrief, self)
  end
end

function WorldChatProxy:OnRemove()
  local lobbyService = GetLobbyServiceHandle()
  if lobbyService then
    Proto.Msg.world_chat_channel_ntf:UnReg(self.OnNtfWorldChatChannel, self)
    Proto.Msg.world_chat_modify_channel_res:UnReg(self.OnResModifyChannel, self)
    Proto.Msg.world_chat_send_res:UnReg(self.OnResSendWorldMsg, self)
    Proto.Msg.world_chat_recv_ntf:UnReg(self.OnNtfWorldChatRecv, self)
    Proto.Msg.world_chat_msgs_res:UnReg(self.OnResWorldChatMsgs, self)
    Proto.Msg.world_chat_clear_ntf:UnReg(self.OnNtfWorldChatClear, self)
    Proto.Msg.business_team_card_ntf:UnReg(self.OnNtfBusinessTeamCard, self)
    Proto.Msg.edit_business_team_card_res:UnReg(self.OnResEditBusinessTeamCard, self)
    Proto.Msg.quick_reply_ntf:UnReg(self.OnNtfQuickReply, self)
    Proto.Msg.edit_quick_reply_res:UnReg(self.OnResEditQuickReply, self)
    Proto.Msg.chat_setting_ntf:UnReg(self.OnNtfChatSetting, self)
    Proto.Msg.chat_setting_res:UnReg(self.OnResChatSetting, self)
    Proto.Msg.teams_brief_query_res:UnReg(self.OnResTeamsBrief, self)
  end
  if self.showMsgTask then
    self.showMsgTask:EndTask()
    self.showMsgTask = nil
  end
  self:CleanData()
  WorldChatProxy.super.OnRemove(self)
end

function WorldChatProxy:CreateNewChatGroup(chatGroupInfo)
  self.worldChatInfo[chatGroupInfo.group_type] = chatGroupInfo
  GameFacade:SendNotification(NotificationDefines.Chat.CreateChatGroup, chatGroupInfo)
end

function WorldChatProxy:OnNtfWorldChatChannel(data)
  for index, value in ipairs(data.chat_channels) do
    LogDebug("WorldChatProxy", "Ntf initial world channel: %d", value.channel)
    if 0 ~= value.channel then
      self:UpdateNewWorldChannel(value.channel)
    end
  end
end

function WorldChatProxy:QueryAllWorldChannel(chatType)
  local data = Proto.Msg.world_chat_all_channel_req()
  data.chat_type = chatType or Proto.Enum.EChatType.ChatType_WORLD
  data:Send(FuncSlot(self.OnResAllChannel, self))
end

function WorldChatProxy:QueryWorldChannelCount(channelId)
  local data = Proto.Msg.world_chat_all_channel_req()
  data.chat_type = Proto.Enum.EChatType.ChatType_WORLD
  data:Send(FuncSlot(function(data)
    for i, val in ipairs(data.items) do
      if val.channel == channelId then
        GameFacade:SendNotification(NotificationDefines.Chat.RefreshChannelHot, val)
      end
    end
  end))
end

function WorldChatProxy:OnResAllChannel(data)
  LogDebug("WorldChatProxy", "Res all world channel...")
  local allChannels = data
  LogDebug("WorldChatProxy", TableToString(allChannels))
  GameFacade:SendNotification(NotificationDefines.Chat.OnResAllWorldChannel, allChannels)
end

function WorldChatProxy:ReqModifyWorldChannel(channelIndex)
  LogDebug("WorldChatProxy", "Require change world channel: %d", channelIndex)
  local data = {new_channel = channelIndex}
  Proto.Msg.world_chat_modify_channel_req(data):Send()
  self.lastRequestedChannel = channelIndex
end

function WorldChatProxy:OnResModifyChannel(data)
  LogDebug("WorldChatProxy", "Res modify world channel...")
  local modifyChannelRes = data
  if 0 ~= modifyChannelRes.code then
    GameFacade:SendNotification(NotificationDefines.ShowCommonTipCmd, modifyChannelRes.code)
    return
  end
  local chat_type = math.floor(modifyChannelRes.new_channel / 10000000)
  local subType = math.floor(modifyChannelRes.new_channel / 100) % 1000
  if _G.PM_I18N then
    subType = math.floor(modifyChannelRes.new_channel / 100) % 100
  end
  local name = ""
  if chat_type == chatDataDefine.EChatChannel.world then
    name = self:GetWorldChannelName(subType)
  elseif chat_type == chatDataDefine.EChatChannel.region then
    name = self:GetRegionNameByID(subType)
    local num = modifyChannelRes.new_channel % 100
    name = name .. "-" .. tostring(num)
  elseif chat_type == chatDataDefine.EChatChannel.language then
    name = self:GetLanguageChannelName(subType)
    local num = modifyChannelRes.new_channel % 100
    name = name .. "-" .. tostring(num)
  end
  local group_type = math.floor(modifyChannelRes.new_channel / 10000000)
  local chatGroupInfo = {
    group_id = modifyChannelRes.new_channel,
    group_type = group_type,
    newName = name,
    bModify = true
  }
  self:CreateNewChatGroup(chatGroupInfo)
  if self.lastRequestedChannel ~= modifyChannelRes.new_channel then
    local tip = ConfigMgr:FromStringTable(StringTablePath.ST_Chat, "ChannelFullTips")
    GameFacade:SendNotification(NotificationDefines.Chat.AddSystemMsg, tip)
  else
    local formatText = ConfigMgr:FromStringTable(StringTablePath.ST_Chat, "WorldChannelChangeSucceed")
    local stringMap = {
      [0] = name
    }
    local text = ObjectUtil:GetTextFromFormat(formatText, stringMap)
    GameFacade:SendNotification(NotificationDefines.Chat.AddSystemMsg, text)
  end
end

function WorldChatProxy:SendWorldChatMsg(content, channelId, channelType)
  LogDebug("WorldChatProxy", "Require send msg: %s, channelId = %s", content, channelId)
  local data = Proto.Msg.world_chat_send_req()
  data.item.msg = content
  data.channel = channelId
  data:Send()
  table.insert(self.sendChannelTypeStack, channelType)
end

function WorldChatProxy:OnResSendWorldMsg(data)
  local worldMsgSendRes = data
  local notifyType = NotificationDefines.Chat.MsgType.WorldChannel
  if self.sendChannelTypeStack[1] == Proto.Enum.EChatType.ChatType_LOCATION then
    notifyType = NotificationDefines.Chat.MsgType.RegionChannel
  end
  GameFacade:SendNotification(NotificationDefines.Chat.SendMsgReback, worldMsgSendRes, notifyType)
  table.remove(self.sendChannelTypeStack, 1)
end

function WorldChatProxy:ReqUpdateWorldMsg(frequence, channelId)
  if self.msgReceiveSetting == ChatEnum.EWorldMsgSetting.ignore then
    return
  end
  self.updateFreq = frequence
  local data = Proto.Msg.world_chat_msgs_req()
  data.channel = channelId
  data:Send()
end

function WorldChatProxy:OnResWorldChatMsgs(data)
  local worldChatMsgsRes = data
  if 0 == worldChatMsgsRes.code and table.count(worldChatMsgsRes.world_chats) > 0 then
    for key, value in pairs(worldChatMsgsRes.world_chats) do
      value.group_id = data.channel
      table.insert(self.reservedMsgs, value)
    end
    if self.showMsgTask == nil then
      self:ShowReservedMsg()
    end
  end
end

function WorldChatProxy:ShowReservedMsg()
  if #self.reservedMsgs > 0 then
    local msgItem = table.remove(self.reservedMsgs, 1)
    self:NewWorldMsgItem(msgItem)
    if self.showMsgTask then
      self.showMsgTask:EndTask()
    end
    self.showMsgTask = nil
    if #self.reservedMsgs > 0 then
      local updateInterval = self.updateFreq / table.count(self.reservedMsgs)
      if updateInterval > self.updateFreqMaxTime then
        updateInterval = self.updateFreqMaxTime
      end
      self.showMsgTask = TimerMgr:AddTimeTask(updateInterval, 0, 1, function()
        self:ShowReservedMsg()
      end)
    end
  end
end

function WorldChatProxy:OnNtfWorldChatRecv(data)
  LogDebug("WorldChatProxy", "Ntf receive world chat msg...")
  if self.msgReceiveSetting == ChatEnum.EWorldMsgSetting.ignore then
    return
  end
  local worldChatRecvNtf = data
  local msgItem = worldChatRecvNtf.item
  msgItem.group_id = data.channel
  self:NewWorldMsgItem(msgItem)
end

function WorldChatProxy:NewWorldMsgItem(msgItem)
  local chatProxy = GameFacade:RetrieveProxy(ProxyNames.ChatDataProxy)
  if msgItem.player_id and chatProxy and chatProxy:IsInChatBlacklist(msgItem.player_id) then
    return
  end
  if 0 == table.count(self.worldChatInfo) then
    return
  end
  local channelType = math.floor(msgItem.group_id / 10000000)
  local notifyType = NotificationDefines.Chat.MsgType.WorldChannel
  if channelType == Proto.Enum.EChatType.ChatType_LOCATION then
    notifyType = NotificationDefines.Chat.MsgType.RegionChannel
  elseif channelType == Proto.Enum.EChatType.ChatType_LANGUAGE then
    notifyType = NotificationDefines.Chat.MsgType.LanguageChannel
  end
  GameFacade:SendNotification(NotificationDefines.Chat.RecvMsg, msgItem, notifyType)
end

function WorldChatProxy:UpdateNewWorldChannel(channelId, name)
  local group_type = math.floor(channelId / 10000000)
  local chatGroupInfo = {
    group_id = channelId,
    group_type = group_type,
    newName = name
  }
  self:CreateNewChatGroup(chatGroupInfo)
end

function WorldChatProxy:OnNtfWorldChatClear(data)
  LogDebug("WorldChatProxy", "Ntf clear world chat msg...")
  local worldChatClearNtf = data
  if worldChatClearNtf.player_id then
    LogDebug("WorldChatProxy", "Clear target player:%d msg", worldChatClearNtf.player_id)
    local chatProxy = GameFacade:RetrieveProxy(ProxyNames.ChatDataProxy)
    GameFacade:SendNotification(NotificationDefines.Chat.ClearBlacklistMsg, worldChatClearNtf.player_id)
  end
end

function WorldChatProxy:OnNtfBusinessTeamCard(data)
  self.isShowDivision = data.show_division
  self.isShowLeisureDivision = data.show_leisure_division
  if string.IsNilOrEmpty(data.business_text) then
    self.isCustomBusinessCard = false
    self.businessCardStr = BusinessCardCfg[1]
  else
    self.isCustomBusinessCard = true
    self.businessCardStr = data.business_text
  end
  if string.IsNilOrEmpty(data.team_text) then
    self.isCustomTeamCard = false
    self.teamCardStr = TeamCardCfg[1]
  else
    self.isCustomTeamCard = true
    self.teamCardStr = data.team_text
  end
end

function WorldChatProxy:ReqEditBusinessTeamCard(division, business, team, leisureDivision)
  local data = Proto.Msg.edit_business_team_card_req()
  data.business_text = business
  self.businessCardStrModifier = business
  data.team_text = team
  self.teamCardStrModifier = team
  if nil == division then
    data.show_division = self.isShowDivision
  else
    data.show_division = division
    self.isShowDivisionModifier = division
  end
  if nil == leisureDivision then
    data.show_leisure_division = self.isShowLeisureDivision
  else
    data.show_leisure_division = leisureDivision
    self.isShowLeisureDivision = leisureDivision
  end
  data:Send()
end

function WorldChatProxy:OnResEditBusinessTeamCard(data)
  local netData = data
  self:ProcessBusinessTeamCard(netData)
  local info = {
    division = self.isShowDivision,
    business = self.businessCardStr,
    team = self.teamCardStr,
    leisureDivision = self.isShowLeisureDivision
  }
  local body = {
    code = netData.code,
    data = info
  }
  GameFacade:SendNotification(NotificationDefines.Chat.Setting.OnResEditBusinessTeamCard, body)
end

function WorldChatProxy:ProcessBusinessTeamCard(netData)
  if GameUtil:IsMobilePlatform() then
    if 0 == netData.code then
      self.isShowDivision = self.isShowDivisionModifier
    end
  elseif not self.businessCardStrModifier and not self.teamCardStrModifier and 0 == netData.code then
    self.isShowDivision = self.isShowDivisionModifier
  end
  if self.businessCardStrModifier then
    if 0 == netData.code then
      self.businessCardStr = self.businessCardStrModifier
    end
    self.businessCardStrModifier = nil
  end
  if string.IsNilOrEmpty(self.businessCardStr) then
    self.isCustomBusinessCard = false
    self.businessCardStr = BusinessCardCfg[1]
  else
    self.isCustomBusinessCard = true
  end
  if self.teamCardStrModifier then
    if 0 == netData.code then
      self.teamCardStr = self.teamCardStrModifier
    end
    self.teamCardStrModifier = nil
  end
  if string.IsNilOrEmpty(self.teamCardStr) then
    self.isCustomTeamCard = false
    self.teamCardStr = TeamCardCfg[1]
  else
    self.isCustomTeamCard = true
  end
end

function WorldChatProxy:OnNtfQuickReply(data)
  for index, value in ipairs(data.quick_msgs) do
    if 1 == value.quick_type then
      self.friendShortCutMsgList[value.id] = value.context
    else
      self.teamShortCutMsgList[value.id] = value.context
    end
  end
end

function WorldChatProxy:ReqEditQuickReply(msgs)
  local data = Proto.Msg.edit_quick_reply_req()
  for index, value in ipairs(msgs) do
    local content = Proto.Msg.quick_msg()
    content.id = value.id
    content.quick_type = value.type
    content.context = value.context
    table.insert(data.quick_msgs, content)
  end
  self.replyModify = msgs
  data:Send()
end

function WorldChatProxy:OnResEditQuickReply(data)
  local netData = data
  self:ProcessEditQuickReply(netData)
  local body = {
    code = netData.code,
    datas = self.replyModify
  }
  if 0 ~= netData.code then
    GameFacade:SendNotification(NotificationDefines.ShowCommonTipCmd, netData.code)
  end
  GameFacade:SendNotification(NotificationDefines.Chat.Setting.OnResEditQuickReply, body)
end

function WorldChatProxy:ProcessEditQuickReply(netData)
  if 0 == netData.code and self.replyModify then
    for key, value in pairs(self.replyModify) do
      if 1 == value.type then
        self.friendShortCutMsgList[value.id] = value.context
      else
        self.teamShortCutMsgList[value.id] = value.context
      end
    end
  end
end

function WorldChatProxy:OnNtfChatSetting(data)
  self.msgSwitch = data.chat_setting
  self.noticeSwitch = data.chat_ntf_settig
  self.defaltChatChannel = data.show_chat_type
end

function WorldChatProxy:ReqChatSetting(msg, notice, defaultSelectionChatChannel)
  local data = Proto.Msg.chat_setting_req()
  self.msgSwitchModify = msg
  self.noticeSwitchModify = notice
  self.defaltChatChannelModify = defaultSelectionChatChannel
  data.chat_setting = msg or self.msgSwitch
  data.chat_ntf_settig = notice or self.noticeSwitch
  data.show_chat_type = defaultSelectionChatChannel or chatDataDefine.EChatChannel.world
  data:Send()
end

function WorldChatProxy:OnResChatSetting(data)
  local netData = data
  self:ProcessChatSetting(netData)
  GameFacade:SendNotification(NotificationDefines.Chat.Setting.ChatSettingMacroCmd, netData.code)
end

function WorldChatProxy:ProcessChatSetting(netData)
  if self.msgSwitchModify then
    if 0 == netData.code then
      self.msgSwitch = self.msgSwitchModify
    end
    self.msgSwitchModify = nil
  end
  if self.noticeSwitchModify then
    if 0 == netData.code then
      self.noticeSwitch = self.noticeSwitchModify
    end
    self.noticeSwitchModify = nil
  end
  if self.defaltChatChannelModify then
    if 0 == netData.code then
      self.defaltChatChannel = self.defaltChatChannelModify
    end
    self.defaltChatChannelModify = nil
  end
end

function WorldChatProxy:ReqTeamsBrief(teams)
  local data = Proto.Msg.teams_brief_query_req()
  for key, value in pairs(teams) do
    table.insert(data.team_ids, value)
  end
  data:Send()
end

function WorldChatProxy:OnResTeamsBrief(data)
  local netData = data
  if 0 == netData.code then
    GameFacade:SendNotification(NotificationDefines.Chat.UpdateCacheTeamCardData, netData.team_briefs)
  end
end

function WorldChatProxy:GetDivision()
  return self.isShowDivision
end

function WorldChatProxy:GetLeisureDivision()
  return self.isShowLeisureDivision
end

function WorldChatProxy:GetServerBusinessCardMsg()
  if self.isCustomBusinessCard then
    return self.businessCardStr
  end
  return nil
end

function WorldChatProxy:GetBusinessCardMsg()
  if self.isCustomBusinessCard then
    return self.businessCardStr
  else
    return BusinessCardCfg[math.random(1, #BusinessCardCfg)]
  end
end

function WorldChatProxy:GetRandomBusinessCardMsg()
  return BusinessCardCfg[math.random(1, #BusinessCardCfg)]
end

function WorldChatProxy:GetRandomTeamCardMsg()
  return TeamCardCfg[math.random(1, #TeamCardCfg)]
end

function WorldChatProxy:GetServerTeamCardMsg()
  if self.isCustomTeamCard then
    return self.teamCardStr
  end
  return nil
end

function WorldChatProxy:GetTeamCardMsg()
  if self.isCustomTeamCard then
    return self.teamCardStr
  else
    return TeamCardCfg[math.random(1, #TeamCardCfg)]
  end
end

function WorldChatProxy:GetFriendShortCutMsgList()
  return self.friendShortCutMsgList
end

function WorldChatProxy:GetTeamShortCutMsgList()
  return self.teamShortCutMsgList
end

function WorldChatProxy:GetMsgSwitch()
  local switchList = {}
  table.insert(switchList, self.msgSwitch & ChatEnum.MsgMask.Public)
  table.insert(switchList, self.msgSwitch & ChatEnum.MsgMask.Private)
  table.insert(switchList, self.msgSwitch & ChatEnum.MsgMask.Team)
  table.insert(switchList, self.msgSwitch & ChatEnum.MsgMask.Clan)
  return switchList
end

function WorldChatProxy:GetMsgSwitchMask()
  return self.msgSwitch
end

function WorldChatProxy:GetNoticeSwitch()
  local switchList = {}
  table.insert(switchList, self.noticeSwitch & ChatEnum.NoticeMask.Public)
  table.insert(switchList, self.noticeSwitch & ChatEnum.NoticeMask.Private)
  table.insert(switchList, self.noticeSwitch & ChatEnum.NoticeMask.Team)
  table.insert(switchList, self.noticeSwitch & ChatEnum.MsgMask.Clan)
  return switchList
end

function WorldChatProxy:GetNoticeSwitchMask()
  return self.noticeSwitch
end

function WorldChatProxy:GetDefaultChatChannel()
  return self.defaltChatChannel
end

function WorldChatProxy:GetCurrentPublicChatChannel()
  return self.currentPublicChatChannel
end

function WorldChatProxy:SetCurrentPublicChatChannel(currentPublicChatChannel)
  self.currentPublicChatChannel = currentPublicChatChannel
end

function WorldChatProxy:SavePlayerCardRankInfoSwitchState(newState)
  self.hiddenDivisionSwitch = newState
  local SettingSaveGameProxy = GameFacade:RetrieveProxy(ProxyNames.SettingSaveGameProxy)
  local playerProxy = GameFacade:RetrieveProxy(ProxyNames.PlayerProxy)
  if SettingSaveGameProxy and playerProxy then
    local playerId = playerProxy:GetPlayerInfo().player_id
    local saveData = {}
    local key = tostring(playerId) .. ProxyNames.WorldChatProxy .. "HiddenDivisionSwitch"
    saveData[key] = self.hiddenDivisionSwitch
    SettingSaveGameProxy:WriteExtraData(saveData)
  end
end

function WorldChatProxy:GetPlayerCardRankInfoSwitchState()
  if self.hiddenDivisionSwitch == chatDataDefine.HiddenDivisionSwitch.None then
    local SettingSaveGameProxy = GameFacade:RetrieveProxy(ProxyNames.SettingSaveGameProxy)
    local playerProxy = GameFacade:RetrieveProxy(ProxyNames.PlayerProxy)
    if SettingSaveGameProxy and playerProxy then
      local playerId = playerProxy:GetPlayerInfo().player_id
      local key = tostring(playerId) .. ProxyNames.WorldChatProxy .. "HiddenDivisionSwitch"
      local saveData = SettingSaveGameProxy:GetExtraDataByKey(key)
      if saveData and "" ~= saveData then
        self.hiddenDivisionSwitch = tonumber(saveData)
      else
        self.hiddenDivisionSwitch = chatDataDefine.HiddenDivisionSwitch.Close
        self:SavePlayerCardRankInfoSwitchState(chatDataDefine.HiddenDivisionSwitch.Close)
      end
    end
    return self.hiddenDivisionSwitch
  else
    return self.hiddenDivisionSwitch
  end
end

function WorldChatProxy:SaveRankModePreference(data)
  local saveData = {}
  local SettingSaveGameProxy = GameFacade:RetrieveProxy(ProxyNames.SettingSaveGameProxy)
  local playerProxy = GameFacade:RetrieveProxy(ProxyNames.PlayerProxy)
  local playerId = 0
  if SettingSaveGameProxy and playerProxy then
    playerId = playerProxy:GetPlayerInfo().player_id
    for key, val in pairs(data) do
      self.rankModePreference[key] = val
      local saveKey = tostring(playerId) .. ProxyNames.WorldChatProxy .. "RankModePreference" .. tostring(key)
      saveData[saveKey] = tostring(val)
    end
    if table.count(saveData) > 0 then
      SettingSaveGameProxy:WriteExtraData(saveData, playerId)
    end
  end
end

function WorldChatProxy:GetRankModePreference()
  return self.rankModePreference
end

function WorldChatProxy:SaveBaseModePreference(data)
  local saveData = {}
  local SettingSaveGameProxy = GameFacade:RetrieveProxy(ProxyNames.SettingSaveGameProxy)
  local playerProxy = GameFacade:RetrieveProxy(ProxyNames.PlayerProxy)
  local playerId = 0
  if SettingSaveGameProxy and playerProxy then
    playerId = playerProxy:GetPlayerInfo().player_id
    for key, val in pairs(data) do
      self.baseModePreference[key] = val
      local saveKey = tostring(playerId) .. ProxyNames.WorldChatProxy .. "BaseModePreference" .. tostring(key)
      saveData[saveKey] = tostring(val)
    end
    if table.count(saveData) > 0 then
      SettingSaveGameProxy:WriteExtraData(saveData, playerId)
    end
  end
end

function WorldChatProxy:GetBaseModePreference()
  return self.baseModePreference
end

function WorldChatProxy:SetPublicChannelChatId(publicChannelType, chatId)
  self.publicChannelIdList[publicChannelType] = chatId
end

function WorldChatProxy:GetPublicChannelChatId(publicChannelType)
  return self.publicChannelIdList[publicChannelType]
end

function WorldChatProxy:SetPublicChannelHistoryMsg(allMsg)
  self.publicChannelHistoryMsg = allMsg
end

function WorldChatProxy:GetPublicChannelHistoryMsg()
  return self.publicChannelHistoryMsg
end

function WorldChatProxy:CheckRoomChatIsAffectedBySpecialPlayMode()
  local isSpecialPlayMode = false
  local roomModeSelectProxy = GameFacade:RetrieveProxy(ProxyNames.RoomModeSelectProxy)
  local roomRuleProxy = GameFacade:RetrieveProxy(ProxyNames.RoomRuleProxy)
  if roomModeSelectProxy and roomRuleProxy then
    local modeType = roomModeSelectProxy:GetCurRoomModeType()
    local playMode
    if modeType == RoomEnum.ModeType.Custom then
      playMode = roomRuleProxy:GetCurRoomPlayMode()
      if playMode == Proto.Enum.EPlayMode.PlayMode_PERSONAL_MELEE then
        isSpecialPlayMode = true
      else
        isSpecialPlayMode = false
      end
    else
      playMode = roomModeSelectProxy:RoomModeToPlayMode(modeType)
      if playMode == Proto.Enum.EPlayMode.PlayMode_PERSONAL_MELEE then
        isSpecialPlayMode = true
      else
        isSpecialPlayMode = false
      end
    end
  end
  return isSpecialPlayMode
end

function WorldChatProxy:SendTLOG(QuickCardsType)
  local commonData = UE4.FChatQuickcardsData()
  UE4.UCyClientEventTrackSubsystem.Get(LuaGetWorld()):GetChatQuickCardData(commonData)
  if commonData then
    commonData.Quickcardstype = QuickCardsType
  end
  local str = UE4.UPMCliTLogApi.Make_ChatQuickcards_Data(commonData)
  LogDebug("CNYCollectBlessingsProxy", "SendTLOG = " .. str)
  UE4.UPMTLogHttpSubSystem.GetInst(LuaGetWorld()):SendTLogData(str, false)
end

return WorldChatProxy
