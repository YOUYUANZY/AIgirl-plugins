# Presets

[简体中文](../../../plugins/presets/README.md)

Use a preset to change how your companion talks or check which memories the model will see. Select a companion and open the current preset from **聊天设置** in the top right of chat, or open **插件 → 预设**.

**Before upgrading to AIgirl 1.2.0**, open each custom preset in the old plugin and click **导出 JSON** in the top bar. Check that each file was saved. Save any current variable values separately. The export includes the preset definition and variable defaults. Plugin API v2 does not import old host key-value settings automatically. Follow the [upgrade steps](https://github.com/YOUYUANZY/AIgirl/blob/main/docs/en/install.md#upgrade-from-an-earlier-version) to disable old plugins, restart, update the app and install and enable the new versions. Import your presets and select them for the relevant companions.

## Try a preset

1. From the default layout, choose **从日常相处示例开始**. The [everyday chat example](../../../plugins/presets/prompts/DAILY.md) opens as a new draft. You can also choose an existing preset or start blank with **空白新建**.
2. Expand an entry by clicking its title or summary. Try adding “When I say I just want to vent, hear me out first” to a system instruction. Drag the handle on the left to reorder entries. Use the switch on the right to enable one. Hover over or click **?** for help.
3. Enter a sample message and click **预览请求**. Read the model input in order. Preview again after changing the text, order, switches or sample. In a narrow window, switch between **编排** and **预览** at the top.
4. Check the name on **保存并应用给…** and click it to use this preset on the next chat. **仅保存** saves a new draft to the shared library. To return to the default layout, use **聊天设置**.

## Who gets the changes?

- If only this companion uses the preset, click **保存修改**. **仍用上次保存版** means your changes are still a draft. If saving succeeded but applying failed, use **重试应用给…** to apply the saved version.
- If others share it, the default action saves and applies a copy for this companion. To update everyone, choose **••• → 更新共享原件**, check the names and confirm. Applying an existing preset shares the original. Switch everyone away from it before deleting it.
- The window keeps separate drafts as you switch companions and presets. Find them under **继续编辑** or discard one through **••• → 放弃修改**. If the original changed or was deleted, save a copy. Drafts exclude the sample, preview and separate edits to current variables. Closing or reloading the window clears drafts.

## What the model receives

| Default entry | Contents |
| --- | --- |
| 角色指令 | Existing instructions supplied by the current role. The entry controls placement and can be empty. |
| 前置材料 | Eligible skills, standing memory and other plugin content |
| 历史 | Previous conversation, with related delivery actions and results in interactive chat previews |
| 发送前材料 | Local time and other context placed before the new message |
| 本轮输入 | The new message or proactive event, included once |

Expand a source for its description and example. **单独取样** samples that source alone, even if disabled. It uses your sample or the text “样例消息” when blank and skips the draft templates. Some sources limit previews or generate content only during a real chat.

**Use 预览请求 to check the full preset.** For example, **现实时间** normally needs a gap of at least ten minutes. On a first chat or after a shorter gap, you may see **本轮无材料**. The example shown in the help stays out of the request.

Click an item under **未带入** to find its place in the layout. If its group is disabled, **只加这一项** places that source after the group. **开启整组** enables the group. Dragging a source out or toggling it separately gives it its own position and switch. Its group then skips it. **恢复默认位置** returns it to the group, so it is omitted if the group is missing or off.

## Delivery and context

Open **预设名称与发送设置** to choose **即时回复发送方式**. The default **允许正文直接发送** allows direct text replies. With **通过工具发送**, the companion must use a delivery tool for text or media. A plain text response gets one chance to correct the omission, which can add a model step.

The total context limit follows the model by default. You can set a smaller limit, leave generation fields blank to inherit model settings, or clear a message count set in an older preset. If space runs out, AIgirl drops the oldest turns from the request. Your chat history stays intact. Removing the history entry also removes its delivery records from the request.

Open **完整请求与用量明细** in the preview to inspect retained history, instructions, tool definitions, results and estimated input. Unknown window sizes and output reserves are labeled. Without a known output cap, the window limits estimated input only. Estimates use `cl100k_base`. The provider reports actual usage.

In interactive chat, `<system_card>`, `<tools>`, `<delivery>` and `<delivery_record>` mark system guidance, available tools, delivery instructions and prior sends. `<role>`, `<material>`, `<preset>`, `<annotation>` and `<event>` distinguish role instructions, plugin material, preset instructions, message annotations and events. Tool definitions supply parameter details. AIgirl inserts these tags for you.

## Templates, variables and files

- Use **插入** to search by Chinese label or field name. **看取值** evaluates a sample with the current companion and draft. External fields register their source and major version. Dependencies can be made optional or removed. For example, `facts["host.tools"].value.some(t => t.name === "voice__prepare")` checks whether the voice tool is available.
- **时间分段示例** uses EJS to annotate historical gaps of at least ten minutes. Edit `minimumMinutes` to adjust the threshold. Start a blank rule with **随消息编排** and use `annotate(place.id, "before", text)` or `"after"`. Positions are recalculated when earlier history drops out.
- Under **•••**, choose **新建 ST 布局** or **导入 JSON**. Review the compatibility report after importing a SillyTavern (ST) file. Plain ST text stays literal until you select EJS. Edit order, switches, roles, history depth, EJS message lists, chat completion settings and outgoing regular expressions. Preview errors identify the entry, available line number or rule name.
- ST supports `{{isodate}}`, `{{isotime}}`, `{{idleDuration}}`, `{{timeDiff::left::right}}`, conditions and variable macros. EJS offers `emit`, `emitCurrent`, `emitHistory`, `emitSummaries`, `macros` and variable helpers. Read available content from `materials` and the previous timestamp from `history.at(-1)?.created_at`. Each template runs in a separate V8 environment.
- **变量默认值** belongs to the preset. Under **当前变量**, `local` belongs to one companion and `global` is shared across this instance. Preview shows proposed changes. A real chat saves changes before the first model request, even if the companion ultimately stays silent.
- **导出 JSON** keeps the native AIgirl format (`format: "harness-preset"`, `version: 1`). **导出 ST** includes a report on AIgirl-specific fields and message annotations. Both formats preserve the delivery setting. Older files default to direct text delivery. The Windows desktop shows the confirmed download path. In a browser, check the downloads list.

### Proactive conversations (experimental)

The current input is a system event. ST layouts insert it after their entries and history without creating a user message or using `send_if_empty`. Requiring `host.current_input` pauses proactive turns. Preview before granting permission and make the field optional if necessary.

Test `trigger === "event"` in a template. Here `current_input` is `null`, `emitCurrent()` emits nothing, `emitHistory()` includes only existing history, and `{{input}}` is empty. Skip positions without `step.sources[ref]` when annotating messages. `local_now`, `timezone` and `time_context` use the same clock reading. Gaps since the last user message and last published message are separate and return `null` when a timestamp is missing or the clock moved backward.

## Storage and development

Presets, revisions and template variables live in `plugin_files/presets/settings.sqlite3`. AIgirl stores companion assignments. You can return to the default layout after uninstalling. Reinstalling a plugin with the same ID can read the saved v2 presets.

The release ZIP includes V8. The plugin uses AGPL-3.0 and includes the license, macro engine source and build scripts. From the plugin repository root, use Windows Python 3.12 x64 to build it. Omit `--output` and its path for source development. The build script gives mini-racer 0.14.1 a relative ICU path to support Chinese installation paths.

```powershell
python -m pip install -r plugins/presets/requirements.txt
python -B harness_desktop/plugin_packages.py presets --output runtime/plugin-packages
```

See [turn policies](https://github.com/YOUYUANZY/AIgirl/blob/main/docs/en/sdk/chat.md#turn-policies).
