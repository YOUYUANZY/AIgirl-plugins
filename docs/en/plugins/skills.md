# Skills

[简体中文](../../../plugins/skills/README.md)

Skills are short instructions that help a chat model decide when and how to use its tools. Open **插件 → 技能**, select a companion and choose the tab with their name followed by **· 试算**. Enter a sentence and click **试算** to see which instructions reach the model.

**Before upgrading to AIgirl 1.2.0**, copy custom skills and edited built-in instructions to a text file while the old plugin is still enabled. Note the required tools, global defaults and per-companion choices. Plugin API v2 does not import old host key-value settings automatically. Follow the [upgrade steps](https://github.com/YOUYUANZY/AIgirl/blob/main/docs/en/install.md#upgrade-from-an-earlier-version) to disable old plugins, restart, update the app and install and enable the new plugin. Restore your text and choices from the saved notes.

## Edit a global skill

Open **Plugins → Skills (插件 → 技能)**. The default tab, **Global skills (全局技能)**, works even before you select a companion.

Each skill has one Markdown document. You can change the text and default switch of a built-in skill. Its name and required tools are fixed. **Restore built-in text (恢复内置正文)** changes your draft. Click **Save globally (保存到全局)** to apply it.

To add a skill, choose **New skill (新建技能)**, enter a name and instructions, and select one or more required tools. Describe when to act, what to do, and when to stop. For a skill that uses chat history search and text messages, you might write the following.

> When checking an arrangement, look up who suggested it and whether the time changed. If you can’t find the original message, ask for another clue.

Editing the global text affects every companion using the skill. Deleting a custom skill requires confirmation and removes its individual settings for every companion. Reusing its name creates a new skill.

The desktop window keeps one unsaved global draft while you switch pages or companions. Switching to another skill asks whether to discard it. Refreshing or closing the window clears it. If there is a revision conflict, copy any text you want to keep before clicking **Discard changes (放弃修改)** to load the latest version.

## Choose skills for a companion

Select a companion and switch to the tab labeled with the companion’s name and **· 试算**. Each choice saves immediately, leaving your global draft untouched.

| Choice | Global default on | Global default off |
| --- | --- | --- |
| Follow global setting (跟随全局) | On | Off |
| Always on (单独开启) | On | On |
| Always off (单独关闭) | Off | Off |

Existing and new companions start by following the global setting. Explicit choices persist even if they match today’s default. Select **Follow global setting (跟随全局)** to remove an override.

Enter a sample message and click **试算**. Expand **查看本次带入的技能原文** to read the included text. The preview uses the current companion, chat mode, role, and preset. It shows the saved skill text the model would see or explains why it was omitted. It sends no chat message. At runtime, if a required tool fails to load and is removed, its skill is omitted too.

## When a skill appears

| Built-in skill | Required functions |
| --- | --- |
| Recall exact wording | `chat_history__search` |
| Recall shared experiences (回想共同经历) | `memory__recall` |
| Send a voice message | `voice__prepare` and `send_media` |
| Pick a sticker | `stickers__search` and `send_media` |

Use chat history to check who said what. **Recall shared experiences** suggests consulting a diary or a review when context is missing. It is on by default and requires [Memory](memory.md) and its recall tool for this companion. The guide itself reads no files and starts no organizer. If the model calls the tool, the next chat request includes the results and may cost extra. **Pick a sticker** suggests letting a picture speak for itself and avoiding recent repeats. The model chooses whether to send one.

All required functions must be available in the current turn. Enabling a skill leaves tool permissions unchanged. Disabling a skill still allows the model to call the tool. Use [Tool Manager (工具管理)](tool_manager.md) to restrict calls.

The model receives the instructions as text. The plugin does not execute scripts or open files mentioned in the text. Keep secrets out of skills. Whether the model follows the guidance depends on the conversation and the model’s capabilities.

**Proactive conversations (experimental)** also check the tools you authorized for each task. Allowing voice preparation without media delivery leaves out the voice instructions.

By default, AIgirl groups eligible skills into one block before the chat history. Presets can collect them in a pre-history slot or place or disable the **Skills (技能)** source, `skills.guides`, separately. A preset that omits this source sends no skills.

AIgirl reads saved skills when it first assembles a reply. A change saved while it waits for consecutive messages can affect that batch. Once the first step has been assembled, interruptions and later steps in that reply keep the same version.

## Limits and cost

Skill text counts toward input tokens on every request that includes it and may add to the cost. Follow-up steps after a tool call are billed normally. The usual logging and history rules apply to model inputs and published messages.

In [config.toml](../../../plugins/skills/config.toml), `max_enabled_chars` defaults to 1,720 characters, including headings, function names, text, and separators. Skills 1.2.0 adds 120 characters to accommodate the new recall guide even if existing skills filled the previous default allowance. Every enabled skill counts toward this editing limit, even if a required tool is temporarily unavailable. Saving checks the combination for the scope you are editing, either global defaults or the current companion.

If a global edit, plugin update, or lower limit puts one companion over the cap, AIgirl leaves skills out of that companion’s requests. Chat still works. You can shorten the text or disable skills in stages. The instructions return once the total is within the limit.

## Where settings are saved

The plugin stores global definitions, built-in edits, and per-companion switches in the `library` key in `plugin_files/skills/settings.sqlite3`. Disabling the plugin stops it supplying instructions. Uninstalling the ZIP preserves the configuration for a reinstall with the same ID. Permanently deleting a companion follows the host’s retention rules. A new companion does not inherit the previous companion’s overrides.
