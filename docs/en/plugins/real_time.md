# Local time in chat

[简体中文](../../../plugins/real_time/README.md)

Once **现实时间** is enabled, keep chatting as usual. The plugin works without **预设**. If you send a message at 23:59 and another at 00:01, the model receives a line like this before your second message.

> 现实时间 2026-12-24 00:01+08:00 星期四

The hint is part of the model input. It leaves the conversation, message text and visible time dividers unchanged.

## When the model sees the time

Open **插件 → 插件页面 → 现实时间**. All three switches are on by default and can be changed independently.

| Setting | What the model receives |
| --- | --- |
| 当前时间 | The local date and time when a chat starts, when the local calendar date changes, or when at least **10 minutes** have passed since the last published message. |
| 历史分段 | A timestamp before the first visible history message, such as “历史时间 2026-12-23 23:59”. Later messages get another marker when the date changes or the same interval is reached. If the history window shrinks, the plugin recalculates the markers for the remaining messages. |
| 允许伴侣查询时间 | An optional tool, `real_time__get_time`, that takes no arguments. It reads the local clock when called and returns the date, time to the second, UTC offset and weekday. |

The host supplies the time when your companion initiates a conversation, even if **当前时间** is off. The tool requires a model that supports tools and must be enabled in **工具管理**. Proactive conversations also need permission to use that tool. Turning the plugin’s tool switch off makes it unavailable even when enabled in the tool manager.

If your companion started checking in before this plugin supported proactive conversations, the existing permission can exclude history timestamps. Keep **历史分段** and the local time material enabled in the preset. Follow the [check-in instructions](proactive.md#picking-up-an-earlier-conversation) to review and renew the affected permission. Everyday check-ins and appointments have separate permissions. History timestamps work even if the clock query tool is off.

## Change the interval and formats

Enter the interval in minutes. In ordinary chat, it runs from the preceding published message to the arrival of the first message in your batch. Queueing, waiting for more input and generating replies do not extend the interval. Later steps in the same reply keep the initial hint. If a timestamp is missing or the clock moves backwards, the plugin skips that comparison. Use `0` to show a hint for every valid interval.

Edit the two formats separately. The previews use the local time when the page opened. For example, `YYYY年MM月DD日 dddd HH:mm` can produce “2026年12月24日 星期四 14:30”.

- Include year `YYYY`, month `MM`, day `DD`, hour `HH` and minute `mm` exactly once each.
- Optionally add seconds `ss`, weekday `dddd` and UTC offset `Z` once each. Use up to 64 characters on one line. Spaces, common punctuation and the Chinese date and time separators 年月日时点分秒 are supported.

Select **保存设置** to apply changes to all companions from the next turn. **恢复默认** fills in the defaults for you to save. Unsaved changes survive switching pages in the same window and are lost on reload or close. Defaults come from [config.toml](../../../plugins/real_time/config.toml) until the first save. Saved settings live in the plugin’s private storage and survive uninstalling and reinstalling the plugin.

Previewing formats, saving settings and reading the clock make no model calls. Hints and tool definitions consume input tokens. A model step after a tool result may incur a charge.

## Using presets

Keep **发送前材料** enabled or add **现实时间** (`real_time.local_time`) separately. Excluding this source removes both the current hint and history markers. The tool has its own switch.

Under **历史**, the **自动** option for **插件历史标注** gives an enabled per-message template priority. Choose **始终带入** to include both. History markers can appear in a preview even when the current hint is absent. Existing templates retain their own time fields and wording.
