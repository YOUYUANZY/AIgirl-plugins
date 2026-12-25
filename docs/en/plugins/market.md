# Plugin marketplace

[简体中文](../../../plugins/market/README.md)

Open **插件 → 发现** and search by task, plugin name or ID. Try **现实时间**. Select **查看详情** to check requirements, compatibility, license and source code.

1. Select **安装** for a single plugin or check several and choose **安装所选**. Clear the search box to see **选中常用插件**, which selects recommended plugins you haven’t installed. Uncheck any you don’t want.
2. Review versions, download size, dependencies and any change of source before confirming. **Plugins run with your Windows account’s permissions. Install only plugins you trust.**
3. Finish any unsent drafts, quit AIgirl and reopen it. If it stays in the tray, right-click the icon and choose **彻底退出**. Check **插件 → 已安装** for the running version or the reason a plugin failed to start.

## Updates, cancellation and offline installation

**插件 → 更新** lists newer versions of installed official plugins. Updating a disabled plugin leaves it disabled. The marketplace itself updates with AIgirl.

AIgirl downloads, checks and saves one plugin at a time in the order shown at confirmation. Cancellation or failure stops the rest. **Saved plugins stay installed**, including any that finished saving while you canceled. Review the result, then submit any remaining selections again.

The first visit to **发现** or **更新** after startup refreshes the [official catalog](https://github.com/YOUYUANZY/AIgirl-plugins/releases/latest) online. Switching pages uses the local copy. Click **刷新目录** to fetch it again. If that fails, the last verified copy remains available.

Offline, go to **插件 → 已安装 → 从本地 ZIP 安装** and choose one plugin ZIP. Extract a bundle first. You can still manage local plugins and check for app updates with the marketplace disabled. Uninstalling keeps private data available to a future plugin with the same ID.

## How the page works

AIgirl reads the catalog from the latest immutable release and checks file sizes and SHA-256 digests. Only the verified built-in marketplace page can use this dedicated channel. It signals readiness with `market:ready`, reads the theme from `harness:context`, and receives the catalog, revision, view and busy state through `market:catalog`. A `market:install` message returns the revision and selected IDs and versions. The host handles confirmation, downloads, verification, storage, cancellation and logging.
