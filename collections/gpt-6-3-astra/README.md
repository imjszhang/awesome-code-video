# GPT-6.3 Astra 代码视频独立收藏

这是 GPT-6.3 Astra（Astra X）代码视频的独立收藏，保留原始快照与待处理队列。

- **已索引条目**：`items` 中媒体有效的 **1,643** 条展示帖（另有 7 条因上游缩略图失效/为空已跳过）及由展示帖引用的 **24** 个去重 GitHub 仓库（合计 **1,646** 条 `origin: "gpt-6-3-astra"` 记录）已索引至 `data/cases.json` 与公开站点 `/spotlight/gpt-6-3-astra/`、`/spotlight/gpt-6-3-astra/projects/`。
- **未进入主精选索引**：仍不写入 `data/tools.json`、`data/projects.json`、`data/evidence.json`、README 主目录或 `data/isolated-archive.json`；`pending_next_round` 待处理队列保持隔离，不参与索引。
- **封面与版权**：卡片封面使用本地生成的 WebP 缩略图（`<= 640px`，来源与 SHA-256 记录于 `data/media-provenance.json` 的 `astra_posters`），视频通过原帖地址 `no-referrer` 播放，不拷贝第三方 HTML。

- `gpt-6-3-astra-x-collection.json`：结构化收藏。含已收录条目、待处理队列，以及去重和已见记录。当前快照取自 2026-12-16 06:00（Asia/Shanghai）。
- `gpt-6-3-astra-x-collection.md`：同一收藏的可读清单。

之后的每日更新应增量追加新收录条目，并保留已有历史与待处理队列。不要整份覆盖，以免丢掉旧记录或待处理项。

收录进仓库：2026-12-15（Asia/Shanghai）。

# Independent GPT-6.3 Astra collection

This directory stores the standalone GPT-6.3 Astra code-video snapshot and pending queue.

- **Indexed into the unified case store**: **1,643** showcase posts with valid media (7 skipped due to empty/dead upstream thumbnails) and **24** unique cited GitHub repositories (**1,646** `origin: "gpt-6-3-astra"` entries total) are indexed into `data/cases.json` and served at `/spotlight/gpt-6-3-astra/` and `/spotlight/gpt-6-3-astra/projects/`.
- **Outside the curated main index**: These entries are not written into `data/tools.json`, `data/projects.json`, `data/evidence.json`, the README index, or `data/isolated-archive.json`. The `pending_next_round` queue remains strictly isolated and unindexed.
- **Media & provenance**: Cards use local derived WebP posters (`<= 640px`, provenance and SHA-256 hashes recorded under `astra_posters` in `data/media-provenance.json`). Videos play directly from original X links with `no-referrer`; no third-party HTML is copied.

Later daily updates should add newly collected items incrementally and keep existing history and the pending queue. Do not replace the snapshot blindly.
