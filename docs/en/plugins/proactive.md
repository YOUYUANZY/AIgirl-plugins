# Proactive conversations (experimental)

[简体中文](../../../plugins/proactive/README.md)

Pick a companion in chat and open **插件 → 主动会话**. Both options start off. You can let this companion occasionally start a conversation or agree on a time to talk.

**When the time comes, your companion can still choose to stay silent.** Sleep, quitting the app, quiet hours or a busy app can cause a missed appointment. Set a separate alarm for important deadlines. Granting permission also enables **关闭窗口时留在托盘**. Closing the window leaves AIgirl in the system tray with all authorized tasks running. Right-click the tray icon and choose **彻底退出** to quit.

## Choose when to hear from a companion

- **平时也可以来找我** allows everyday check-ins without a new message from you. By default the companion can choose when to check in. Use **我设频率** to set your own interval.
- **聊天里约好联系** lets you say “Check in with me in half an hour” or use **添加约定** to enter a time. Each appointment allows one turn. Review the original message and expiry, reschedule or cancel under **约定**. Notes in the memory library’s **约定与后续** section do not schedule anything.

Use an interactive chat model with tool support. Choose **预览并开启** for the option you want, then review the role, model, chat context, tools and external destinations. Set daily limits for attempts, turns with sent messages and media use separately for each option. **Blank means unlimited.** Confirm and check the card’s permission status. Saving preferences alone leaves permissions unchanged.

**Even a silent turn may cost money.** Reading tool results can take additional model steps. Services such as speech synthesis may charge separately. Check the operation ID in **最近结果** and usage in **费用**. To change tools or limits, open **查看授权** and enable the option again. Renewing everyday contact replaces the next check-in plan, including a choice to wait for you. Only renewing appointment permissions requires you to reconfirm old appointments.

## After a model connection failure

**最近结果** distinguishes a decision to stay silent (**这次选择了安静**) from a connection failure before any message went out (**日常联系时模型连接失败，未发送消息**). A silent turn follows the usual scheduling rules. A failed connection is never retried automatically.

If the last everyday check-in failed to connect before sending anything and no new check-in is scheduled, choose **重新安排日常联系** next to **平时也可以来找我**. This schedules a new check-in using the saved pace. It makes no model call and sends no missed messages. Permissions, tools, limits and appointments stay intact. Quiet hours and daily limits still apply. The later model request may incur charges.

The button appears only when the failure can be verified, permission is active, and there are no newer messages or pending changes or turns. It stays hidden when your companion is waiting for you to speak, part of a message sequence was sent, a different error occurred or an appointment was missed. Refresh to check changes made in another window.

## Picking up an earlier conversation

When a recent check-in is still in **最近结果** and its first message is visible to the model, AIgirl marks that opening in the model input. A series of messages gets one marker. Silent turns get none. The markers leave chat bubbles unchanged. Keep the **主动会话** material and plugin history annotations enabled in your preset.

The prompt asks your companion to check what you said later before bringing something up again. For example, suggesting a walk gives your companion no reason to assume you went outside. Your companion can talk about an interest, pick up a shared joke or leave space after a goodnight. Elapsed time helps with timing but cannot tell your companion what you did. These hints use a few input tokens in the existing request. The model can still misunderstand.

If timestamps appear in regular chat but are missing from check-ins, expand the history under **运行日志 → 模型调用 → 输入消息**. An older permission may exclude [Local time](real_time.md). Open **查看授权** for the affected option, review the proposed context, tools and limits, then enable it again. The preview shows the proposed permissions. History timestamps work even with the clock query tool unchecked.

## Change the pace or pause

- Under **我设频率**, enter minutes. Leave the upper limit blank for a fixed interval. After an unanswered message, keep the interval, double it or wait until you speak. **这次先不来** waits for your next message and keeps separate appointments.
- **免打扰** follows the local clock every day and can span midnight. **临时安静到** ends at a specific time. Both apply to both types of contact for this companion. You can still start a chat.
- Click **保存设置** to apply changes. A new interval reschedules everyday contact. Switching companions or refreshing the plugin page keeps separate drafts. Closing or reloading the entire window discards them. Check for changes in other windows before overwriting settings.
- **全部暂停** pauses all companions in this instance. Resuming checks plans that are still valid. **关闭** revokes only the selected permission for this companion. If you reply first, any unsent part of the proactive reply stops. Sent messages stay in chat.

## Timing and storage

Unless another time is set, the first check after enabling or after a regular chat is in 12–18 minutes. After a completed proactive turn with no next plan, the [念起 algorithm](../../../plugins/proactive/NOTICE.md) uses recent conversation and idle time to select a time 15–60 minutes later. Refreshing keeps that time.

Appointments take priority over everyday contact when both are due. An appointment with no end time stays valid for 30 minutes by default. Everyday check-ins expire after 15 minutes. Missed opportunities do not accumulate.

The plugin uses API v2’s `event_turn` and stores settings, plans and progress under `contact:<session_id>` for each companion. Appointments made in chat refer back to the original message on the timeline. Uninstalling keeps sent messages, usage records and plugin data. Reinstalling or manually replacing the ZIP with different contents requires fresh permission. Compatible updates from the same official source can keep permissions for unchanged tasks. If a plan cannot be read, its original record stays intact. Check the plugin version.

[Default settings](../../../plugins/proactive/config.toml) · [Timing algorithm and MIT license](../../../plugins/proactive/NOTICE.md)
