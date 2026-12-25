# Model Manager

[简体中文](../../../plugins/model_manager/README.md)

For your first chat model, enter your API key directly in **Settings → Default model (设置 → 默认模型)**. Open **Plugins → Model Manager (插件 → 模型管理)** to give different companions different models or choose a separate model for memory.

See [Models](https://github.com/YOUYUANZY/AIgirl/blob/main/docs/en/models.md) for endpoint and model ID examples. Access, tool support and prices vary by provider and account.

Under **用途**, each row saves separately. **未保存** marks a changed row. Use **撤销** to revert it. Saving one row or using the page’s **刷新** button keeps other drafts. Save the changes you want before leaving the page. Changing the chat default leaves individually assigned companions on their chosen models.

## Connect a provider and choose models

1. Open **Connections (服务连接)**. Connections saved in **Settings (设置)** appear here. Return to Settings to change those keys. To add another connection, click **Add connection (添加连接)** and enter a name, API base URL, key variable name, and timeout. Enter only the variable name, such as `MY_MODEL_KEY`, in **密钥环境变量名**. Store the key itself in the working directory’s `.env` file or the process environment.
2. For official URLs, leave **自动识别官方连接** selected. For a gateway, choose the API it provides under **API protocol (接口协议)**. For example, use **Gemini · generateContent** for the native API and **Gemini · OpenAI 兼容** for the OpenAI-compatible endpoint.
3. Save the connection and click **Fetch models (获取模型)**. Find your model and choose **Register from catalog (带入登记…)** or **Update registration (更新登记…)**. Check **支持工具调用** (tool support) and **推理模式** (reasoning mode) before saving. AIgirl imports reasoning levels and defaults when available. Manual settings take precedence. If an older registration shows reasoning support as unknown, update it or enter the supported levels and select a default yourself.
4. In **Uses (用途)**, select a model for **Default chat (默认聊天)** or an enabled plugin and click **Save selection (保存选择)**. For **Memory organization (记忆整理)**, choose a model that can call tools, read the results, and continue responding. If it's missing from the list, verify that it supports tools and check **支持工具调用** under **Models → Edit (模型 → 编辑)**.
5. To switch models in chat, select a model under **Companion model choices (主伴侣可选模型)** and click **Add to list (加入清单)**. The list always includes the global default. Open **Chat settings (聊天设置)** in the upper-right corner of the conversation and choose a model and reasoning effort. Reasoning starts enabled for supported configurations. AIgirl saves both choices per companion and applies them to the next reply. Memory uses the assigned model's registered **默认强度** (default effort).

Click **Expand form (展开表单)** beside the title when adding or editing a model or connection. **Restore size (还原大小)** keeps your input. Save and Cancel are at the bottom.

## Responses or Chat Completions

In **设置 → 默认模型**, choose a protocol and check the effective protocol after saving. Automatic selection prefers Responses for [supported models](https://github.com/YOUYUANZY/AIgirl/blob/main/docs/en/models.md) at `https://api.openai.com/v1`. Other OpenAI models default to Chat Completions. For a gateway, check its supported protocol and explicitly select **OpenAI · Responses** or **OpenAI · Chat Completions** as needed. Failed requests are never automatically retried with a different protocol.

**服务连接** shows saved connection settings. **模型** shows the effective protocol for each registered model. Editing a connection affects all its models. Check affected models and uses before saving. Changing the address resets protocol selection to automatic, so reselect it if needed. To change only the default chat model, use **设置 → 默认模型**.

## Check a connection or run a test

**Test connection (测试连通)** and **Fetch models (获取模型)** each request the provider’s catalog once. Reading the list does not tell you whether a specific model can answer. When a native Gemini or Claude catalog has more pages, the UI marks the first batch. Register missing IDs manually under **Models → Register model (模型 → 登记模型)**.

On the **Models (模型)** tab, click **Test inference (推理测试…)** to review the model, protocol, reasoning level, endpoint, call count, output limit, and estimated cost. After confirmation, AIgirl makes at most one inference call, which your provider may bill. Older Qwen models may count reasoning separately from the visible reply limit. The test sends only “请只回复 OK。” (Reply only with OK), with no chat history or tools. A text reply leaves tool use and journal writing untested. The page shows the result and operation ID. You can also inspect the host’s operation record.

If the catalog cannot refresh after a successful save, the page keeps the confirmation and operation ID. Reopen Model Manager to read the saved settings.

## Read the model catalog

Each row lists the model, context window, known output limit, and reasoning support. The button on the right imports a chat model. The form fills in the context window when known. Set your own maximum output as needed.

Catalog prices are the provider’s quote at lookup time, in US dollars per million input or output tokens. Actual charges depend on usage. OpenRouter publishes prices, context size, and maximum output. Some compatible services return only model IDs. Missing values appear as **Not provided (未提供)**.

See [OpenRouter model and price fields](https://openrouter.ai/docs/guides/overview/models) and [OpenAI’s model list](https://developers.openai.com/api/reference/resources/models/methods/list).

## Send photos and stickers

Import image support through **Connections → Fetch models → Register from catalog (服务连接 → 获取模型 → 带入登记)**, or edit the model manually. The setting belongs to a specific endpoint and provider model ID. It applies to both photos and stickers.

| Image input | What the model receives |
| --- | --- |
| Send new photos with the message (新照片随消息直传) | New photos in the current model step |
| Read images from tool results on demand (按需读取工具结果) | Images when the model requests them through the image reader |
| Unknown or text only | Text markers for the images |

When enforcing a context window, the host reserves space using an upper bound on tokens per image. Official DeepSeek connections have a built-in value. For other routes, enter a bound appropriate to that route. If you leave it blank, Settings explains the constraint. [Run logs](logs.md) show how many images were attached and why others were skipped. The ledger records the provider’s reported usage.

## Saved settings and removal

The host owns connections, registered models, and task assignments. Removing Model Manager leaves saved chat and plugin assignments usable. To clear a disabled plugin’s assignments, open **Bindings for disabled uses (已停用用途的绑定)**.

Plugin ID `model_manager` uses `page`, `model_config`, and `model_connection_catalog` in host API v2. A plugin can [register a new model use through the SDK](https://github.com/YOUYUANZY/AIgirl/blob/main/docs/en/sdk/python.md#models-and-model-uses). It appears after restart. The page reads and edits host settings through the bridge.
