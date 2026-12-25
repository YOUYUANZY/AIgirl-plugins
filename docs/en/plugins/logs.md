# Operation logs

[简体中文](../../../plugins/logs/README.md)

If you sent a message and saw no reply, choose **查看日志** next to the error when available. You can also open **插件 → 运行日志**, paste an operation ID from **费用** and press Enter.

The list starts with the last seven local calendar days for all companions. Open **筛选** to narrow it by companion, status or date. **定位回复** appears when there is an accessible assistant message and jumps to the last one for this operation.

## Trace a reply

1. **Check the result.** The details distinguish the model response, message publication, HTTP response and desktop display receipt. For a closer look, filter the timeline by stage, severity or tag and expand an event.
2. **Check what the model received.** Expand a call under **模型调用**, then **输入消息**. Previous messages are grouped under **背景聊天**. Expand a group or select **查看全部原文**. For a missing image, compare candidate and attached counts and read the reason. If the model lacks a per-image token bound, enter it in its image input settings.
3. **Compare output with delivery.** Check the model output, tool requests, results and number of published messages. Text labeled **工具调用附带文字 · 仅日志可见** stays in the log. If you interrupted a series of messages, only those already sent appear in chat.
4. **Read usage.** The details distinguish known, partially known and unknown costs. A missing token count is shown as unknown. An explicit zero appears as 0.

When a provider supplies a reasoning summary, it appears under that call. If it also supplies text, click **查看服务商思考原文**. Some responses include only encrypted state or a reasoning token count. Expand long messages, tool results or event details separately and press Esc to return.

## Share a diagnostic summary

Expand **操作编号与排障摘要**, preview the summary and click **复制排障摘要**. It uses selected fields such as the operation ID, status, counts and error codes. **Detailed logs can include chat text, tool results and reasoning content returned by the provider.** Review screenshots and copied details for private information before sharing.

AIgirl stores these records locally. Basic operation records stay available after you disable or uninstall this plugin.
