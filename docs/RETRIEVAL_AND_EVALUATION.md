# CareerLens 检索、推荐与评价

## 本地演示

在仓库根目录用 Python 3.10+ 启动。PowerShell 示例使用项目自己的虚拟环境。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m careerlens
```

打开 `http://127.0.0.1:8765`。点击 **Try a sample profile**，再点 **Confirm and see recommendations**。搜索 `marketing internship` 或 `UK graduate programme`，点击任一结果的 **View original posting**。清空搜索框或点 **Back to recommendations** 可恢复推荐。示例、手动填写、检索和评价均可离线运行，原帖由外部站点提供。网页界面使用英文，搜索仍接受中英文查询。

## 画像交接与排序

`POST /api/profiles/confirm` 保留原有 `profile`，并返回 `retrieval_profile`。结果页把这份小型对象放在页面内存中，再传给两个机会接口。它不包含简历正文或提取证据。

```json
{
  "topic_scores": {"embedded_systems": 3, "networking": 2},
  "preferences": {"locations": ["Singapore"], "opportunity_types": ["internship"]}
}
```

Junwei 的画像数据可直接生成这个对象。只有确认画像还没有 `topic_scores` 字段时，当前适配器才从用户确认的兴趣与目标方向匹配目录别名，权重分别为 3 和 2。同一主题取较高权重。显式空向量保持为空。确认画像的现有模型、简历提取和编辑逻辑继续由原模块处理。

- **Pull** 先识别双语国家、地区、类型，以及语料中可以识别的公司名。同一属性内取并集，不同属性求交。两路各自召回，分别使用 BM25 和查询 topic cosine，按 `doc_id` 合并。BM25 以正文为索引，必要时补入正文缺少的标题和公司，保留 C++、C# 和 .NET 等词。属性查询直接返回对应候选。
- **融合** 使用带权倒数名次。BM25 和 topic 分别贡献 `61/(60 + rank)` 和 `0.85 × 61/(60 + rank)`，仅正分参与。个性化模式只在已召回候选上额外加入最多 0.05 的画像 cosine。显式查询条件约束 Pull，画像中的地点和类型偏好用于 Push。并列按 `doc_id` 升序。
- **Push** 按画像与岗位向量的 cosine 降序，只推荐有正重合的岗位，同时执行画像明确选择的国家、地区和机会类型。无法映射到现有国家或地区目录的地点会显示提示。工作方式和可参与时间缺少一致的岗位字段，当前未用于筛选。
- 可在 Python 中从 `careerlens.retrieval` 导入 `search(query, profile, top_k)` 和 `recommend(profile, top_k)`。HTTP 分别使用 `POST /api/opportunities/search` 和 `POST /api/opportunities/recommend`，在请求体传入可选的 `mode` 和 `top_k`。Pull 模式为 `bm25`、`hybrid`、`personalized`，Push 模式为 `generic` 和 `personalized`。通用排序预先固定为通过相同筛选后按 `doc_id` 升序。

## 人工评价

默认案例固定在 `examples/retrieval_evaluation_cases.json`。建议先确定案例和 cutoff，再由团队根据原文本、岗位标题和原帖对池内每个案例的岗位人工打分。生成池会隐藏排名、来源系统和岗位 topic 分数，优先展示原始正文较长的记录。

```powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_retrieval pool --pool-k 5 --output tmp/retrieval_annotation_pool.json
# 复制上述 JSON 为 tmp/retrieval_judgments.json，填写每个 grade
.\.venv\Scripts\python.exe -m scripts.evaluate_retrieval score --judgments tmp/retrieval_judgments.json --k 3 5 --output tmp/retrieval_metrics.json
```

- **3** 明确满足核心方向和显式条件。**2** 有充分证据支持大部分需求。**1** 仅部分相关。**0** 不相关，或在查看可用原文后仍缺乏证明相关的证据。可用 `note` 记录证据不足或判断依据。
- 每个案例的标注池是对应模式 Top 5 的并集。脚本核对语料和排序代码哈希、案例、候选范围和完整相关性分数后计算指标。文本哈希统一 LF 和 CRLF 换行。Precision@K 把等级 1–3 计为相关，并用 K 作分母。nDCG@K 使用指数增益和池内标签的理想排序。Pull 和 Push 分别报告每个案例与宏平均。
- 这批固定语料含 1,126 条机会，其中 225 条没有 topic 分数。部分记录只有标题、公司和少量索引词。所有 42 条毕业生培养项目均标为英国，东南亚机会没有 networking 正分。指标只覆盖小型标注池，不能据此估计全语料召回率。团队尚未填入真实相关性标签。

### AI 辅助标注结果

`outputs/retrieval/ai_judgments.json` 包含 6 个案例的全部 50 个分数及逐条英文依据。`outputs/retrieval/ai_metrics.json` 包含 @3 和 @5 的逐案例及宏平均指标。标注依据为冻结语料中的标题、地点和原始检索文本，未使用排名、生成的岗位主题分数、生成简介或实时原帖。人工尚未复核。报告引用时应注明 AI 辅助标注。

```powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_retrieval score --judgments outputs/retrieval/ai_judgments.json --k 3 5 --output outputs/retrieval/ai_metrics.json
```

## 已执行验证

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

- 固定 fixture 覆盖中文地点与类型、缺少 network 字样的 topic-only 候选、排除异地和异类岗位、美国毕业生项目的属性查询，以及画像不会引入搜索意图之外的结果。
- 真实语料检查英国毕业生项目的 42 条纯属性命中、美国同类项目与东南亚网络实习的空结果、美国 networking 查询和空向量岗位的 BM25 命中。
- 无 Azure 的 Chrome 自动化检查了示例画像、推荐、搜索、空结果、返回推荐和刷新后的数据状态。自动化验证了新标签页导航到原帖 URL，测试时拦截了外部页面请求。
- 缺少可访问的 TextData 原帖链接或课程登录会话，未能核对原 proposal 与 `#progress`。本轮以仓库交接文件为范围。
