# CareerLens topic 与词概率模型

## 当前产物

已建立 **16 个领域、100 个细分 topic、870 个共享词项**的目录。每个 topic 包含：

- 稳定的英文 ID、英文名、中文名、所属领域和名称别名。
- 三档关键词/短语：`core=15`、`related=8`、`supporting=3`。
- 归一化的关键词短语分布 `P(keyword phrase | topic)`。
- 在同一个词表 `V` 上归一化的词分布 `P(word | topic)`。
- 来源信息：沿用的参考 subarea，或 CareerLens 补充的职业方向。

这些是**人工初始化的主题语言模型先验**，并非从岗位语料估计的词频、LDA 结果或已校准的相关性概率。
构建与使用均不调用 LLM，也不需要 Azure Key。

## 粒度与来源

参考项目：`F:/LLM Playground/MS HK hackathon/cuhk-course-agent/`。
`subareas.py` 的 `SUBAREA_KEYWORDS` 中 71 个 subarea 全部保留，每个映射到一个 topic。
参考原始词表和名称别名保存在 `data/topics/reference_taxonomy.json`，含原文件 SHA-256；
重建只读项目内的快照，不依赖 F 盘。

采用“领域 → 细分方向”两层结构。例如：

| 领域 | 细分 topic 示例 |
| --- | --- |
| AI and Machine Learning | Machine Learning、Generative AI、Large Language Models、Agentic AI、Recommender Systems |
| Data, Search and Analytics | Databases、Data Science、Information Retrieval、Data Engineering、Business Intelligence |
| Software and Product | Software Engineering、Web Applications、Mobile Development、Product Management、UX Research |
| Systems, Infrastructure and Security | Operating Systems、Distributed Systems、Cloud Computing、Cybersecurity、MLOps、DevOps |
| Electronics and Communications | IC Design、Embedded Systems、Signal Processing、Communication Systems |
| Finance and Investment | Financial Engineering、Quantitative Research and Trading、Investment Banking、Asset Management |
| Accounting and Assurance | Accounting、Audit and Assurance、Tax Advisory |
| Marketing and Communications | Digital Marketing、Public Relations and Communications、Market Research |

另补 29 个同等粒度的职业 topic，覆盖原参考目录缺少的信息检索、数据工程、金融业务、审计、市场、人力等方向。
领域只作目录分组，不是额外的 16 个概率模型；相邻 topic 可以重叠，不要求互斥。
实习、毕业生项目是 `opportunity_types`，地点与可参与时间是偏好，不作为学科/职业 topic。

参考项目的 `recommender.py` 使用 15/8/3 作为 primary/secondary/supporting subarea 的**匹配分数**。
这里借用其相对层级，人工赋予关键词权重。**参考项目本身没有提供这些词概率**，也没有提供这里新增的职业词库。
原有关键词默认权重为 related=8；`topic_seeds.json` 中显式设定的档位覆盖此默认值。
同一 topic 内完全相同的关键词只计一次，不同拼写/单复数仍可作为不同词项。

## 从关键词权重到概率

设 topic 为 `t`，关键词短语为 `k`，人工权重为 `a(k,t)`。

关键词短语概率：

```text
P(k | t) = a(k,t) / Σ_j a(j,t)
```

短语分词之后，将该短语的权重均分给它的词位置，避免较长短语凭长度贡献更多总质量：

```text
c(w,t) = Σ_k a(k,t) × count(w, tokens(k)) / len(tokens(k))
P_seed(w | t) = c(w,t) / Σ_k a(k,t)
P(w | t) = 0.95 × P_seed(w | t) + 0.05 / |V|
```

`V` 是所有 topic 关键词分词后的并集。每个 topic 的 `Σ_w P(w|t)=1`。
5% 的质量均匀分配给共享词表，使其他 topic 中出现的词保有背景概率；词表外的词返回 0。
这不是语料背景模型。新增 topic 或词项会改变共享词表，需统一重建全部分布。
JSON 保存完整精度；显示时可四舍五入，不能用截断的 top words 检查概率和。

分词规则：英文大小写统一，去除一份显式的小型停用词表；保留 `C++`、`C#`、`Node.js`、`CI/CD` 等技术词，
连字符拆分（如 `tf-idf → tf, idf`）。不做 stemming 或自动翻译。
中文名/别名用于精确查找 topic，不自动生成跨语言检索词。

两个分布的事件不同：关键词 `information retrieval` 作为一个短语有自己的概率；
词 `information` 与 `retrieval` 分别属于 unigram 分布。二者不能混用。
词概率汇总多个短语的质量，所以某个词的最终概率还取决于它出现在哪些短语中。

例如当前 `Information Retrieval` 模型：

| 词 | P(word \| Information Retrieval)，约值 |
| --- | ---: |
| bm25 | 0.096341 |
| search | 0.073875 |
| ndcg | 0.051409 |
| precision | 0.051409 |
| recall | 0.051409 |

这只是模型中这些词的概率，不能解释为“岗位相关的概率为 9.6%”。

## 文件与使用方式

| 文件 | 用途 |
| --- | --- |
| `data/topics/topic_seeds.json` | 人工编辑：topic、领域、别名、关键词档位、平滑参数 |
| `data/topics/reference_taxonomy.json` | 参考目录快照，避免运行时依赖 F 盘 |
| `data/topics/topic_catalog.json` | 完整生成结果，含每个 topic 的全部关键词和词概率 |
| `outputs/topics/topic_summary.json` | 按领域浏览 100 个 topic 及各自概率最高的 8 个词 |
| `careerlens/topics.py` | 构建算法、校验、读取、名称解析、概率查询和 CLI |
| `scripts/build_topic_catalog.py` | 从本地 seed 与快照重建两个输出文件 |
| `tests/test_topics.py` | 覆盖目录、归一化、独立手算概率、分词、错误数据与可复现性 |

在项目根目录运行：

```powershell
python scripts/build_topic_catalog.py
python -m careerlens.topics list
python -m careerlens.topics show information_retrieval --top 12
python -m careerlens.topics show data_engineering --all-words
python -m careerlens.topics probability information_retrieval bm25
python -m unittest discover -s tests -v
```

Python 调用：

```python
from careerlens.topics import TopicCatalog

catalog = TopicCatalog.load()
topic = catalog.get("信息检索")  # 也支持 information_retrieval 或 Information Retrieval
keywords = topic["keywords"]
distribution = topic["word_probabilities"]  # 完整 P(w|t)，总和为 1
p = catalog.word_probability("information_retrieval", "bm25")
top = catalog.top_words("data_engineering", limit=10)
```

修改关键词时编辑 seed 文件，随后运行重建命令。不要直接修改生成的概率文件。
核心算法会校验参考方向无遗漏/重复、领域合法、权重为正，以及两类概率分布都归一化。
测试包含一份独立手算的小型词表，检验短语权重均分、重复词计数和背景平滑。

## 与画像和检索的衔接

本次完成的是 `P(w|t)`。用户对各 topic 的兴趣分布 `P(t|user)` 尚未计算，
文档主题分布 `P(t|document)` 也尚未计算。
目前 `profiling.py` 仍输出结构化字段与未加权的 `search_terms`；初始化页面没有新增 topic 选择或预测。

后续可以从用户明确的兴趣估计 topic 权重，再混合词模型：

```text
P(w | user) = Σ_t P(w | t) × P(t | user)
```

上述用户混合是后续设计，当前没有实现自动估计。已有技能应与明确兴趣分开建模，避免把“会 Python”直接当作“想找 Python 岗位”。
BM25 本身不依赖此类 topic 词概率；后续可将它们用于查询扩展或额外的主题匹配评分，
再与 query-only BM25 比较。当前没有完成这层接入，也没有检索效果提升的实验结论。

可用于 progress report 的新增事实：

> We constructed a manually seeded topic catalog with 100 fine-grained topics across
> 16 domains, adapted from a prior course-planning taxonomy and extended with career
> domains. Each topic has weighted keywords and a normalized word distribution over
> a shared vocabulary. The catalog is reproducible and locally validated; profile-to-topic
> mapping and integration with retrieval remain future work.
