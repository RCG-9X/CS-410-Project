# CareerLens: User Profile and Retrieval Topic Representation

## 1. 本模块在 TR 中的位置

本模块将简历或用户自述转为结构化用户画像，为后续检索表示用户的信息需求。
其作用不止是文件读取：文件解析提供原始文字，画像构建决定哪些信息表示已有能力、
哪些表示用户兴趣、哪些是明确的求职目标或条件。

课程资料的相关内容：

- `Week 1_3.pdf`，PDF 第 4–6 页：query 表达 information need，但表达可能不完整；相关文档集合通常依赖用户。
- `w6.5-6.pdf`，PDF 第 3–4 页：Pull 对应用户主动表达的临时需求，Push 对应较稳定的信息需求。
- `w6.5-6.pdf`，PDF 第 6–9 页：用户兴趣画像的初始化，以及 profile/document 的表示与评分，是 content-based filtering 的组成部分。
- `w7.14.pdf`，PDF 第 3–5 页：topic mining 侧重发现文本集合中讨论的主题。
- `w8.1.pdf`，PDF 第 3–5 页：probabilistic topic model 用词分布表示主题，并估计文档的主题覆盖。

本地课件目录：`../Lecture Slides/`（相对于项目根目录）。

因此，本项目当前完成的部分适合称为 **user profiling、profile initialization、information-need representation**。
它也为定义 retrieval topic 提供结构化输入。现另建有 100 个细分 topic 的人工词库及归一化词概率先验，
见 [TOPIC_WORD_MODELS.md](TOPIC_WORD_MODELS.md)；它尚未接入画像或检索，亦未实现 LDA、从语料估计主题分布或自动主题发现。

## 2. 用户画像与 retrieval topic 的区别

画像可以保存较稳定的背景和兴趣，一次检索则有具体的任务与意图。一个画像可以支持多个检索 topic。

建议在后续检索模块中采用以下设计记号，尚未将这一用户检索任务表示接入召回或评分：

`T(u, q) = (q, R_u, I_u, S_u, C_u)`

| 组成 | 意义 | 当前字段/状态 |
| --- | --- | --- |
| `q` | 本次显式查询 | 待实现的 Pull 查询输入；初始化页没有搜索框 |
| `R_u` | 用户明确的目标岗位或方向 | `preferences.target_roles` |
| `I_u` | 用户明确表达的兴趣 | `interests` |
| `S_u` | 技能和能力背景 | `skills`、`projects[].skills`；教育和经历另有结构化记录 |
| `C_u` | 地点、时间、工作方式等条件 | `preferences`；目前仅保存，未执行检索过滤 |

Push 可以使用用户确认后的画像构造主动检索任务；Pull 应以显式查询为主，画像提供上下文。
例如，同一个具有 Python 技能的用户可以查询数据工程实习，也可以明确查询市场分析实习。
系统不应仅因简历出现 Python 就把目标改成软件开发。

这里的 topic 不应简化为“简历中出现过的所有词”。应保留以下区别：

1. **已有能力不等于兴趣。** 用过某项技术，不代表用户希望以它为求职方向。
2. **历史经历不等于当前意图。** 过去的工作岗位、学校所在地不自动成为目标岗位和目标地点。
3. **偏好不自动成为硬约束。** 目前尚未设计严格性标记和过滤规则，不能宣称地点、时间过滤已完成。
4. **未知不等于不满足。** 用户或岗位未提供资格条件时，应保留未知状态，后续另定处理政策。

## 3. 已实现的处理流程与代码位置

```text
PDF / DOCX / TXT / 粘贴文字 / 自然语言自述
                    |
                    v
       原始文字与用户明确填写的偏好
                    |
         Azure LLM 结构化提取接口
         或用户直接填写结构化字段
                    |
                    v
   格式校验 + 原文依据检查 + 少量技能名规范化
                    |
                    v
         用户修改、确认的统一画像
                    |
                    v
          去重后的 search_terms
                    |
                    v
    [后续工作] topic/query 构造、召回、过滤与排序
```

注意：Azure 调用代码已经实现，但没有使用真实 API Key 验证过模型效果。
手动填写和虚构示例可以运行；示例输出不会被标记为真实模型解析。

| 文件 | 主要内容 | 当前验证情况 |
| --- | --- | --- |
| `careerlens/documents.py` | `extract_resume_text`，文字型 PDF、DOCX、UTF-8 TXT 的纯文本提取 | 文件提取测试通过；扫描 PDF/OCR 未实现 |
| `careerlens/models.py` | `Extraction`、`Preferences`、`UserProfile` 和原文依据/来源字段 | Pydantic 格式及接口测试通过 |
| `careerlens/profiling.py` | 提取提示词、Azure 调用、原文依据检查、画像确认、检索词生成 | 本地逻辑和模拟 Azure SDK 请求测试通过；真实模型输出待验证 |
| `careerlens/topics.py` | 独立的人工 topic 词库、短语权重与词概率构建/查询 | 目录、归一化、手算概率与可复现性测试通过；尚未与画像或 BM25 连接 |
| `careerlens/server.py` | 提取、手动输入和画像确认 HTTP 接口 | 本地 HTTP 流程测试通过 |
| `careerlens/static/` | 输入、编辑确认、保存与 JSON 导出页面 | 手动流程经浏览器验证；文件选择器自动化未完成 |
| `tests/test_onboarding.py` | 缺失偏好、无依据内容、人工修改、文件解析、HTTP、Azure 请求格式 | 既有 18 项测试通过 |

### 3.1 画像字段

已有背景：

- `education`：学校、学位、专业、毕业时间的原文信息；缺失时保留空值。
- `skills`：明确提供的技能。
- `projects`：项目名称、描述和技能。
- `experience`：组织、角色和经历描述。

需求相关信息：

- `interests`：明确表达的兴趣。
- `preferences.target_roles`：明确的求职目标。
- `preferences.locations`：期望地点。
- `preferences.opportunity_types`、`work_modes`：用户选择的机会类型和工作方式。
- `preferences.availability`、`constraints`：当前以文字保存的时间安排和条件；未转成可执行过滤规则。

可追溯性：

- `evidence`：初次提取的原文短句；本地检查该短句是否出现在输入中。
- `provenance`：区分 `manual`、`llm`、`example`，并记录人工修改字段。
- `missing_fields`：未提供的关键字段。
- `status`：`draft` 或 `confirmed`。

原文短句能被找到，不代表模型给出的解释必然正确。因此仍设置用户确认步骤。
人工修改字段对应的旧提取依据会被移除。

### 3.2 当前实际实现的检索表示

`careerlens/profiling.py` 中的 `finish_profile` 构造：

```python
profile.search_terms = clean_list([
    *profile.preferences.target_roles,
    *profile.interests,
    *profile.skills,
    *(skill for project in profile.projects for skill in project.skills),
])[:40]
```

这是有序、去重的词语/短语列表。`clean_list` 规范化空白并按大小写不敏感方式去重；
顶层技能还使用少量确定的别名映射，例如 `python3 -> Python`、`js -> JavaScript`。

**列表顺序不代表已经实现权重。** `search_terms` 这条画像流程仍未分词或加入 TF-IDF、查询词权重、概率归一化或排序。
独立的 `topics.py` 已实现人工 topic 词分布的分词与概率归一化，但尚未作用于这里的 `search_terms`。
地点、参与时间等保留在 `preferences` 中，不拼接为技能词。
教育与经历已经结构化保存，但其完整描述尚未加入 `search_terms`。

## 4. 可核对的样例

`outputs/onboarding/manual_profile_browser_test.json` 是浏览器测试导出的虚构手动画像，
不是 Azure 对真实简历的解析结果。

该画像包含：

```json
{
  "skills": ["Python", "SQL", "Git", "Java"],
  "interests": ["information retrieval", "data engineering"],
  "preferences": {
    "target_roles": ["Data Engineering Internship"],
    "locations": ["Singapore", "United States"],
    "opportunity_types": ["internship"],
    "work_modes": ["hybrid"],
    "availability": "May to August 2027",
    "constraints": []
  },
  "search_terms": [
    "Data Engineering Internship", "information retrieval", "data engineering",
    "Python", "SQL", "Git", "Java"
  ]
}
```

据此可以在后续实验中定义一个人工确认的检索任务，下面是设计示例，不是已实现的搜索结果：

- **Title**：Data engineering internships for a Python/SQL student.
- **Description**：Find internship opportunities related to data engineering, using the student's skills and stated interests as context.
- **Relevant information**：岗位职责与目标方向相符、技能和学生资格合理匹配的机会。
- **Additional preferences**：新加坡或美国、混合工作方式、2027 年 5–8 月可参与。
- **Judgment caveat**：当前语料存在日期、工作方式和资格缺失；缺失不能自动标成不满足。标注前需明确这些条件是严格要求还是偏好。

原始样例简历与预先整理的提取结构分别位于：
`examples/student_resume.txt`、`examples/student_extraction.json`。
确认画像和模型提取的 JSON Schema 已导出到：
`outputs/onboarding/profile.schema.json`、`outputs/onboarding/azure_extraction.schema.json`。

## 5. 尚待实现的 TR 工作

1. 将确认画像和本次显式查询组合成检索 topic/query；Push 与 Pull 使用不同的查询入口。
2. 将独立 topic 词库接入画像/查询，并设计查询分词、短语、同义词和跨语言处理；已有英文 topic 分词和精确名称别名，尚无自动画像到 topic 的映射或翻译。
3. 比较 query-only BM25 和 profile-aware 方法。当前尚无 BM25 检索或个性化评分实现。
4. 若组合查询相关性、兴趣匹配和技能匹配，需明确权重、分数归一化或融合方式，再进行实验。
5. 区分偏好与硬约束，对岗位元数据缺失采取明确政策。
6. 按 `(profile, query, document)` 标注相关性，比较相同任务下两种方法的排名。
7. 使用 Precision@K、nDCG@K 等评价；当前没有相关性标签或效果提升结论。

## 6. 可用于 progress report 的准确表述

> We have implemented a user-profile initialization module that represents students'
> background, explicit interests, and career preferences in a structured schema.
> The module supports resume text extraction and manual profile creation, with
> an Azure LLM extraction interface and a user review step. Confirmed profiles
> are converted into a deduplicated list of candidate retrieval terms, while
> location and availability preferences are stored separately. Live Azure
> validation, query construction, retrieval, ranking, and relevance evaluation
> remain to be completed.

上述表述只报告当前代码能支持的进展，不宣称已经实现 topic mining 或验证个性化检索提升。
