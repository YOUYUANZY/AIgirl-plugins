# Local time in chat

[简体中文](../../../plugins/real_time/README.md)

Once enabled, keep chatting as usual. If the last message was at 12:30 and you return at 14:30, the model receives a line like the one below. It stays out of the visible conversation.

> 现实时间 2026-12-24 14:30+08:00 星期四，距上一条消息约 2 小时。

It gives the local date, time, UTC offset, weekday and approximate gap. The default threshold is **10 minutes**. The line is omitted on the first chat, when a timestamp is missing or unreliable, or when a clock change produces a negative gap.

## Check a preset

The default layout puts this line before your input. In **预设**, keep **发送前材料** enabled or place **现实时间** separately. Preview uses the current time to calculate the gap.

If the source appears under **未带入**, select it to see why. When the whole group is off, **只加这一项** brings back time alone. Preview the full preset again to verify the result. Templates can still use their own local time and message timestamp fields.

## How timing works

The plugin measures from the previous published message to the arrival of your first message in the batch. Queueing, waiting for more messages and model processing time are excluded. The first step adds the hint once, and subsequent steps keep it. The hint counts toward input tokens.

Set `minimum_gap_minutes` to a nonnegative integer in [config.toml](../../../plugins/real_time/config.toml) and restart the app. With `0`, the plugin supplies time whenever it can calculate a nonnegative gap.
