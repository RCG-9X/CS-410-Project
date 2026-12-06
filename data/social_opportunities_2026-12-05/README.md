# CareerLens 社交平台职业机会快照

参考日为 2026-12-05（America/Chicago）。最近三个自然月从 2026-09-05 起算。
本次包含 **1,126 条 LinkedIn 机会，来自 699 家按公司名称归并的雇主**。
同一职位按平台 ID 去重，再按标准化的公司、标题和地点去重。42 条是毕业生项目。
目标是近期可溯源的职业文档，包含实习，不等于截至参考日仍可申请的机会列表。

| 文件 | 内容 |
| --- | --- |
| `opportunities.jsonl` | 全部 1,126 条，一行一个机会，含 `doc_id`、公司、标题、地点、来源 URL、日期证据及检索字段 `content` |
| `detail_enriched.jsonl` | 628 条有正文关键词线索的子集，适合先做主题匹配实验 |
| `manifest.json` | 数据量、平台、内容、类型、日期证据等汇总 |
| `../curation/social_linkedin_2026-12-05.jsonl` | 由索引发现并整理的源记录，用来重建导出 |

LinkedIn 记录来自搜索引擎可读的公开职位列表和详情页。日期证据是列表中的相对时间标签与索引刷新时间，
两者分别保留。只收录保守估计落在时间窗内的标签。相对日期可能反映重发，`published_date` 因此留空。
详情关键词从可读正文中与项目词库匹配得到，可能含有通用词和非核心职责。
它们可作为检索词，并不能直接作为 topic 或相关性的人工标签。
其余 498 条只有标题、公司和地点等元数据。所有条目的当前可申请状态均待核验。

Instagram 和 X 的公开搜索本次均未核验到能入库的条目。平台计数为 0，不将官网或 ATS 条目标为这两个平台。
因此这份快照是 LinkedIn 语料。横向平台比较需要后续采集。

## 重建和扩充

从项目根目录运行，下文的参数可按新的快照日期调整。

```powershell
python scripts/collect_social_opportunities.py build --inputs data/curation/social_linkedin_2026-12-05.jsonl --output data/social_opportunities_2026-12-05 --as-of 2026-12-05
```

对 X 及 Instagram，脚本支持按公司官方账号清单查询。清单是一个 JSON 对象，将公开账号 handle
映射到公司名称，例如 `{"YOUR_COMPANY_HANDLE": "Your Company"}`。把各平台真实账号分别放进本机的
`tmp/x-accounts.json` 和 `tmp/instagram-accounts.json`。环境变量只需在本机提供。

- X 使用 [官方历史搜索 API](https://docs.x.com/x-api/posts/search-all-posts)。需要有历史搜索权限的
  `X_BEARER_TOKEN`。接口调用可能消耗 API 额度，`--max-pages` 可控制每次运行的请求数。
  因为窗口查询采用 UTC 日期，使用完整已结束 UTC 日。
- Instagram 使用 [Business Discovery](https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-facebook-login/business-discovery)，
  需要有权限的专业账号 `INSTAGRAM_USER_ID` 和 `INSTAGRAM_ACCESS_TOKEN`。可通过
  `--graph-version` 指定与应用配置对应的版本。只读取清单所列专业账号的公开帖子文字。
  招聘信息只出现在图片或视频里的帖子可能被漏掉。
- LinkedIn 后续可以导入已有授权的数据导出。公开职位索引无需在本工具内登录。

```powershell
python scripts/collect_social_opportunities.py fetch-x --accounts tmp/x-accounts.json --output tmp/x-candidates.jsonl --max-pages 10 --as-of 2026-12-05
python scripts/collect_social_opportunities.py fetch-instagram --accounts tmp/instagram-accounts.json --output tmp/instagram-candidates.jsonl --max-pages 30 --pages-per-account 2 --as-of 2026-12-05
```

接口输出是待核对的候选帖。筛掉宣传转发、与招聘无关的帖子和重复招聘。复核公司、原帖日期和真实机会后，
将 `source_platform`、`source_url`、`company`、`title`、`published_date`（ISO 日期）、
`locations`（数组）和自己整理的简短 `summary` 写入复核后的 JSONL，并将 `review_status` 设为
`reviewed`。允许用 `opportunity_type` 明确机会类型。保留完整原帖文字的原始候选放在本机 `tmp/`。
将复核后的文件加到 `build --inputs` 后即可合并，`pending` 的候选不会进入导出。
