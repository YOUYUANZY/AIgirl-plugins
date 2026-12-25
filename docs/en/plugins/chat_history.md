# Search chat history

[简体中文](../../../plugins/chat_history/README.md)

Ask a companion “When we talked about camping last week, what did I say I’d bring?” If you remember an exact phrase, include it. The chat model decides whether to look it up.

Use a model that supports tools. In **插件 → 工具管理**, check that this companion can use **查聊天记录**. Open **运行日志** to see the actual query and results for a reply. Proactive conversations need separate permission to use this tool for each task.

## What the model can see

Search covers messages already sent in this companion’s chat. It accepts a literal phrase, an inclusive local date range, or both. Matching ignores ASCII case. A phrase can still find an older message with no timestamp.

By default, the tool takes the three latest matches and one message on each side of each match, then returns them in conversation order. Long messages are shortened around the match. **If you use a cloud model, the next request sends these excerpts to the provider.**

## Tool settings

`chat_history__search` returns message IDs, speakers, local timestamps, excerpts and match flags. In [config.toml](../../../plugins/chat_history/config.toml), `max_matches` defaults to 3 and accepts up to 10. `excerpt_chars` defaults to 240 characters per message. Uninstalling removes the tool and leaves the chat history intact.
