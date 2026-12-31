# Stickers

[简体中文](../../../plugins/stickers/README.md)

Click the smiley **表情** beside the chat box to open **Emoji**. The first tab has common picks. Use the row at the bottom for faces, gestures, hearts, everyday objects and animals. Click to insert at the cursor or replace a selection. Pick several, keep typing, then click Send or press Ctrl+Enter.

Open **我的表情** (My stickers) for your own pictures. Click **导入第一张** or drag or paste an image, then click **保存到图库**. Pick an image and add a caption, emoji or a quote. Use **选梗** to choose an inside joke. With an image attached, press Enter to send or Shift+Enter for a new line.

Stickers 1.5.0 requires a host with `draft_insert`. Update the app first. Emoji are saved as text in the conversation and remain visible if you disable the plugin.

Each companion has a separate draft. The recent list follows the order of stickers actually sent in that conversation. Look for **已选梗** (a specific meaning) or **按当前聊天理解** (use the conversation for context) above the composer. **换图或选梗** lets you check the meaning or pick a different sticker.

The switch allowing a companion to send stickers in **伴侣设置** takes effect immediately. Selection preferences, image details and inside jokes each have their own save action. **未保存 · 仅本页** marks a draft. Switching images keeps it. Save before closing the picker, leaving the page or switching companions. **放弃修改** discards only the selected draft.

## Find a sticker

The sticker library opens with **All moods (全部心情)** selected. Combine a mood with recent items, favorites, search, and multiple tags. Expand **More tags (细分标签)** to pick tags. The collapsed control shows how many are selected. **Clear filters (清除筛选)** returns to the whole library.

Each sticker has one main category. Automatic categorization uses exact matches against ordinary tags.

| Category | Matching tags |
| --- | --- |
| Happy (开心) | `开心`, `高兴` |
| Sad (难过) | `难过`, `伤心` |
| Angry (生气) | `生气`, `愤怒` |
| Surprised (惊讶) | `惊讶`, `吃惊` |
| Affection (喜欢) | `喜欢`, `喜爱` |
| Speechless (无语) | `无语` |

If exactly one category matches, the sticker goes there. No match or several matching categories put it in **Other (其他)**.

Choose a category during import, edit one sticker, or use **Organize (整理)** to change several at once. A manual choice stays in effect until you choose **Categorize by tags (按标签归类)**. Importing a duplicate reuses the existing entry. Adding tags recalculates automatic categories.

## Import and organize images

The management page opens on the library. Choose **Import stickers (导入表情)**, drag images onto the page, or paste them. Review the preview and click **Save to library (保存到图库)**. Find new stickers under **All (全部)**.

AIgirl reports how many files were added, how many were duplicates, and how many did not finish importing. If the image was saved but an organization step failed, the list identifies what you can retry. Identical files share an entry. You can add tags in bulk.

- PNG, JPEG, WebP, and GIF are supported.
- Each file can be up to 8 MiB, with up to 16 million pixels per frame.
- Animations can have up to 120 frames and 40 million pixels in total.

The library keeps the original file and uses thumbnails for previews. Search looks at ordinary tags, the image description, and any text on the image. Select multiple tags to filter by all of them.

Use **Organize (整理)** to select several images, add or remove tags, or control which companions can send them. Under **Manage library tags (管理图库标签)**, you can rename or merge tags. Beside an image in chat, choose **More actions → Favorites and usage (更多操作 → 收藏与用法)** to save it as a sticker, add context for an inside joke, or flag a case where it was used incorrectly.

## Explain an inside joke

A starry sky can be available to all companions while only one knows that it means “I miss you. Come to the window.” Set the audience for the image and each meaning separately.

Use the description for a neutral account of what the image shows and the name for your own shorthand. Under **Add background (补充梗背景)**, record the story behind the joke, private nicknames, typical lines, or situations where the sticker might come across the wrong way.

Each meaning has its own audience, initially the current companion. You can link an existing meaning to other images or give one image several meanings. Select one or more companions to share it with. The app shows what you are about to share first. The original chat reference is visible only in the source conversation.

Editing the details or removing a sticker leaves the image and caption in earlier messages intact.

## Decide who can send a sticker

By default, all companions, including future ones, can send stickers you import or save from chat.

1. Open **Edit sticker → Which companions cannot send this sticker (编辑表情 → 禁止哪些伴侣发送这张表情)**.
2. Select the companions to exclude and click **Save details (保存资料)**.
3. To replace the exclusion list on several stickers, choose **Organize → Set sending restrictions in bulk (整理 → 批量设置发送限制)**.

An empty list restores the default. Select **All companions (所有伴侣)** to reserve a sticker for your own use.

After an upgrade, images that used the old default become available to everyone. Images with an explicit list of companions keep that list until you choose **Switch to an exclusion list (改用排除名单)** in the editor.

In [interactive chat](https://github.com/YOUYUANZY/AIgirl/blob/main/docs/en/api/chat.md#interactive-chat), a companion uses `stickers__search` to find stickers and `send_media` to send one. **Use only when there’s a relevant inside joke (有合适的梗才主动使用)** requires a description of that joke visible to the companion. You can turn off the companion’s ability to send stickers on its own under **Companion settings (伴侣设置)**.

In **Proactive conversations (experimental)**, allow both **找表情** and **发送媒体** for that task. The same companion-specific restrictions still apply.

## Suggest a search term from your message

Under **表情 → 管理表情 → 伴侣设置**, check **按当前消息提示表情线索** and click **保存挑选设置**. Suggestions start off for each companion, including after an upgrade. To switch them off, clear the checkbox and save. Before returning to 1.5.0, switch them off and save for each companion who used them. That version cannot read the new option when enabled.

If you type “想要抱抱” and an eligible sticker has the tag “抱抱”, the model can see “抱抱” as an optional search term. Matching happens locally on the text-only message that opens a regular interactive turn. The plugin looks for a complete tag or the name of an inside joke visible to this companion. It suggests one term, preferring longer matches and then the latest match. By default, the message can be up to 240 characters and a term can contain 2–12 Chinese characters, English letters or digits. Matching is case-sensitive. Images, captions, chat history and proactive turns supply no suggestions. Later messages in the same turn do not refresh the hint.

Suggestions require permission to send stickers and both **找表情** and **发送媒体**. They exclude restricted images, images missing a required visible joke and images marked **少发**. A message containing the full text of a visible joke’s **容易用错的场合** field also excludes that image. Literal matching can still miss the context.

In a preset, keep **发送前材料** or enable **表情线索** (`stickers.suggestions`) separately. Check **预览请求** to see the hint. It uses input tokens and contains one word or phrase from your message. No images, library entries or background stories are attached. The hint itself makes no extra model call. Your companion can skip it or search. **An actual search still shares candidate information and thumbnails according to your settings. Follow-up requests may incur charges.**

## How companions choose stickers

Open **Stickers → Manage stickers → Companion settings (表情 → 管理表情 → 伴侣设置)** and save your preferences for the current companion. The model gets up to three candidates by default. You can set any positive integer as the limit.

AIgirl first checks sending restrictions, explicit tags, and who can see each meaning. The default ranking priorities are listed below. You can reorder them. Ties are broken by asset ID.

1. **Use less often (少发)** lowers a sticker’s priority. It is a single flag, so clicking repeatedly has no extra effect.
2. **Text match** gives eight points for each whole search term and one point per matching pair of adjacent characters. You can adjust the weights in advanced settings.
3. **Rotation** puts unused stickers first, then the ones that have gone the longest without being used.

With **Use images when the model supports them (按模型能力看图)**, the current chat model must support tools and have image input registered. Only the model step immediately after the search receives candidate thumbnails. When no text matches, the model can still choose from images that meet the other conditions.

With **Choose from text only (仅按文字资料挑选)**, a nonempty query with no text matches returns no results. If your provider omits image capabilities from its catalog, [register them manually](model_manager.md) for the endpoint.

The model may reply with text instead. Only the selected sticker enters the timeline. For animations, the model sees the first frame and the sent sticker can still animate. Providers meter image input. Eligibility and context limits can reduce the number of images below the candidate cap.

## Image size, storage, and cost

Stickers sent by you or a companion retain their aspect ratio. The longest edge is capped at 224 pixels. Smaller images use the original file. Larger ones use the existing static PNG or animated GIF thumbnail. Chat displays stickers at up to 128 × 128 CSS pixels, including in older messages. Small images keep their natural size.

The library lives in `plugin_files/stickers/data/` under the data folder. AIgirl keeps published media separately. Removing an image from the library or uninstalling the plugin leaves the original image and caption visible in chat.
