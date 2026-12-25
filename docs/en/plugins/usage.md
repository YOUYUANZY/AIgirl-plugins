# Usage and costs

[简体中文](../../../plugins/usage/README.md)

Open **插件 → 费用** to check recent spending or find out why one reply has several charges. The default view covers all companions over the last seven local calendar days, including today.

- Select a companion in the sidebar and choose **当前伴侣** to narrow the list. Click a model name to filter by model. Date options include today, this month and all time.
- Choose **详情** for the full timestamp, purpose, companion, model, input and output tokens, amount and source. **定位回复** jumps to the last accessible reply from the operation. Copy the operation ID into **运行日志** for a breakdown.
- **加载更早记录** keeps the same filters and totals. Choose **刷新** to include new calls.

## Read the totals

**Each row represents one call.** Several calls can contribute to the same reply. When a message is missing or inaccessible, you can still inspect the entry and copy its operation ID. You can jump to a reply directly from this page.

**已知费用** adds provider-reported and estimated amounts in US dollars. **金额未知** counts calls whose cost is unknown. If there are any, the known amount covers only part of your usage. Check your provider’s bill for final charges.

For the official OpenRouter endpoint, AIgirl records `usage.cost` when reported and labels it **服务商报告**. Older entries keep their recorded amounts. Disabling or uninstalling this plugin leaves the ledger intact.

The plugin reads the host ledger through the [page API](https://github.com/YOUYUANZY/AIgirl/blob/main/docs/en/sdk/pages.md) with the API v2 capabilities `page` and `operation_read`.
