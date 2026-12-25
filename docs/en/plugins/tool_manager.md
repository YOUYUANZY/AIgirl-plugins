# Tool Manager

[简体中文](../../../plugins/tool_manager/README.md)

To let a companion search chat history while preventing voice replies, open **插件 → 工具管理**, select **当前伴侣**, allow **查聊天记录** and turn off **准备语音**. You can still dictate a message, preview a voice and play earlier recordings.

## Set permissions

1. Choose global defaults (**全局默认**) or the current companion (**当前伴侣**). The companion can inherit the default (**跟随全局**), allow (**允许**) or disable (**关闭**) a tool. The upper-right selector changes the chat mode used for preview.
2. Check availability in the list. An allowed tool still needs its dependencies. For example, disabling **发送媒体** also removes **准备语音** from interactive replies. **执行时确认** means availability depends on loading the tool at runtime.
3. Choose **预览变更** to see direct edits and their effects on other tools. The preview estimates tokens for tool definitions alone and then with the interactive chat instructions.
4. Click **保存** to save all edits in the current scope. The next new reply uses them. Leaving the page in the same window preserves the draft. If another window saved changes, click **重新比对** first.

## Edit the descriptions shown to the model

Select a tool to edit its description. Expand **参数说明** to edit public parameter descriptions. The provider still defines types, required fields and runtime checks. Use **展开** for a larger editor or to inspect the declaration. Collapsing keeps your draft.

A companion can override individual global fields. Restoring inheritance picks up the latest parent values. AIgirl continues enforcing saved settings if you remove or disable this management page. You can clear overrides for tools whose providers have stopped. Permanently deleting a companion removes that companion’s tool settings.

To check which definitions were active for an earlier reply, open **运行日志** and find **选定工具** in that operation.
