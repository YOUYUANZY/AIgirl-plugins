# AIgirl 官方插件

打开 [AIgirl](https://github.com/YOUYUANZY/AIgirl) 的「插件 → 发现」，搜想做的事，比如「找原话」「提醒我」或「账单」。选好插件，点「安装所选」，彻底退出再打开。插件市场随应用一起更新。

**从 1.2.x 升级**　先更新本体，再更新插件。新版预设、现实时间、主动会话和表情需要 AIgirl 1.3.0 或更高版本。预设 3.10.0 按 Token 预算取用历史，旧条数限制不再生效，输入费用可能增加。可先在「预设 → 预览请求」核对预算。

**从 1.1 升级**　旧版的自定义预设、技能和语音设置不会自动导入。请先在旧版逐个导出预设 JSON，另存持久变量和技能文本，记下音色和转写设置。按[升级指南](https://github.com/YOUYUANZY/AIgirl/blob/main/docs/install.md#从旧版升级)备份并更新 AIgirl，再到「插件 → 更新」换上新版插件。

**离线安装**　[下载插件](https://github.com/YOUYUANZY/AIgirl-plugins/releases)时，可以只拿需要的 ZIP。下载了合集就先解压一层，再到「插件 → 已安装」逐个导入里面的小包。

## 可以这样搭配

- 想留住聊天中的一句话？用「引用回复」接着聊，或者选中原话加到「记忆」里，核对后保存。
- 想知道伴侣怎么看昨天的聊天？启用「现实时间」，在「预设」里点「预览请求」，就能看到每段对话前的时间。
- 想让伴侣晚点来找你？打开「主动会话（实验版）」里的「聊天里约好联系」，试着约个时间。应用需要保持运行，重要的事请另设闹钟。

## 插件一览

| 插件 | 用法 | 版本 | Guide |
| --- | --- | --- | --- |
| [查聊天记录](plugins/chat_history/README.md) | 想找原话？聊天时请伴侣按日期或关键词翻查以前的聊天记录。 | 1.2.2 | [English](docs/en/plugins/chat_history.md) |
| [运行日志](plugins/logs/README.md) | 查看上次回复哪里出了问题，按操作核对请求、模型调用和工具结果。 | 1.3.6 | [English](docs/en/plugins/logs.md) |
| [插件市场](plugins/market/README.md) | 在「发现」找插件，在「更新」看新版。每次启动后首次进入会联网刷新目录。 | 1.0.3 | [English](docs/en/plugins/market.md) |
| [记忆](plugins/memory/README.md) | 想让伴侣记住你的喜好？选中聊天里的原话，存进常驻记忆。还可以整理回忆、日记和周期回顾。 | 1.5.0 | [English](docs/en/plugins/memory.md) |
| [模型管理](plugins/model_manager/README.md) | 给聊天、记忆整理等用途分别选模型，管理服务连接。 | 1.5.1 | [English](docs/en/plugins/model_manager.md) |
| [预设](plugins/presets/README.md) | 编排提示词、记忆和聊天历史，用一句话预览本轮会带入哪些内容。 | 3.10.0 | [English](docs/en/plugins/presets.md) |
| [主动会话](plugins/proactive/README.md) | 实验版 · 试着说「晚上八点提醒我订票」，也可以让伴侣平时主动来找你。 | 1.1.0 | [English](docs/en/plugins/proactive.md) |
| [引用回复](plugins/quote_reply/README.md) | 在消息旁点「引用」，带上原话回复。也可以一起发图片和配文。 | 1.0.3 | [English](docs/en/plugins/quote_reply.md) |
| [现实时间](plugins/real_time/README.md) | 给聊天记录标上时间。隔一阵再聊，伴侣知道现在几点，也能自己查时间。 | 1.2.0 | [English](docs/en/plugins/real_time.md) |
| [技能](plugins/skills/README.md) | 告诉伴侣什么时候适合用工具，例如聊起往事时先查聊天记录。可自己编写技能。 | 1.2.0 | [English](docs/en/plugins/skills.md) |
| [表情](plugins/stickers/README.md) | 点聊天框旁的笑脸就能发 emoji。「我的表情」里可以存图，也能给图加上彼此才懂的梗。 | 1.6.0 | [English](docs/en/plugins/stickers.md) |
| [工具管理](plugins/tool_manager/README.md) | 决定每位伴侣能用哪些工具，查看哪些已允许、哪些暂时用不了。 | 1.0.6 | [English](docs/en/plugins/tool_manager.md) |
| [费用](plugins/usage/README.md) | 在账单中核对每次调用的用途、模型用量和费用，查找关联回复。 | 1.0.5 | [English](docs/en/plugins/usage.md) |
| [语音](plugins/voice/README.md) | 对着麦克风说话，把录音转成输入草稿。也能给伴侣选音色，听语音回复。 | 1.7.0 | [English](docs/en/plugins/voice.md) |

## 从源码运行

按[开发指南](https://github.com/YOUYUANZY/AIgirl/blob/main/docs/development.md)准备环境，把需要的 `plugins/<id>/` 复制到本体项目的同名目录，重启宿主。语音和预设还需要按各自的说明准备依赖。

预设插件使用 [AGPL-3.0](plugins/presets/LICENSE)。第三方组件的许可和来源见各插件目录。
