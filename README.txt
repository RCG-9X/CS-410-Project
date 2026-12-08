CareerLens 职业机会检索、推荐与用户画像

快速启动（Python 3.10+）
1. python -m pip install -r requirements.txt
2. python -m careerlens
3. 打开 http://127.0.0.1:8765
   如端口被占用，可运行 python -m careerlens --port 8766。

初始化流程
使用简历：上传文字型 PDF / DOCX / UTF-8 TXT，或直接粘贴简历。
聊聊自己：用自然语言描述兴趣、技能、项目和希望探索的方向。
直接填写：不调用模型，填写技能、兴趣和求职偏好。
三种方式都进入同一份可编辑画像，用户确认后才标记为 confirmed。
教育、项目和工作经历可以在确认页添加、修改和删除。
用户可在当前页面使用已确认画像、导出 JSON，或清除画像重新开始。
提供的 Alex 样例是虚构且预先整理的，页面和导出元数据均明确标记为 example。

Azure OpenAI 配置
把 .env.example 复制为项目根目录的 .env，填写：
AZURE_OPENAI_ENDPOINT：Azure 资源根地址，例如 https://YOUR-RESOURCE.openai.azure.com
AZURE_OPENAI_API_KEY：自己的 API Key
AZURE_OPENAI_DEPLOYMENT：Azure 中创建的模型部署名，不是泛指模型名称

默认调用 Azure /openai/v1/chat/completions，不要求填写日期版 api-version。
如果你已有使用日期版 API 的部署，可填写 AZURE_OPENAI_API_VERSION；
此时使用 AzureOpenAI 客户端，并将 Endpoint 填为资源根地址。
更改 .env 后重启本地服务。已有进程环境变量优先于 .env。

默认 AZURE_OPENAI_OUTPUT_FORMAT=json_schema，要求部署支持 Structured Outputs。
若特定部署只支持 JSON mode，可显式改为 json_object；本地仍会校验完整字段格式。
不会静默切换格式、重试收费请求或使用离线结果冒充模型解析。
SDK 仅在用户点击 AI 整理并同意发送文字时调用 Azure。
本次没有真实 API Key，因此真实 Azure 解析质量、部署支持和额度尚未实测。

画像格式
schema_version / status：格式版本及 draft / confirmed 状态。
education / skills / projects / experience：已有背景和能力。
interests：用户明确表达的兴趣，不从已用技能反推。
preferences：目标岗位、地点、机会类型、工作模式、可参与时间和其他要求。
evidence：AI 提取时的短原文依据；本地检查该文字是否存在于用户输入中。
provenance：manual / llm / example、部署名、时间、人工修改字段和处理提示。
missing_fields：未提供的重要画像字段；不会自动补造。
search_terms：根据目标方向、兴趣、技能与项目技能生成的去重检索词。
地点、签证、可参与时间等保持独立条件，不作为技能词拼入检索词。
原文依据检查只证明引用存在，不证明所有模型解释必然正确，仍需用户确认。
用户修改的字段会移除旧的 AI 依据，避免将修改后的信息误称为原文提取。

接口
GET  /api/config                  仅公开是否已配置 AI，不返回任何密钥。
GET  /api/example                 明确标记的虚构样例。
POST /api/resume/text             {filename, content_base64} -> {text}
POST /api/profiles/extract        {text, input_kind, consent:true, preferences?} -> {profile}
POST /api/profiles/manual         {display_name?, skills?, interests?, preferences?, education?, projects?, experience?}
POST /api/profiles/confirm        {profile, edited_fields:[]} -> {profile, retrieval_profile}
POST /api/opportunities/search    {query, profile?, top_k?, mode?} -> {results, total, filters, ...}
POST /api/opportunities/recommend {profile, top_k?, mode?} -> {results, total, filters, ...}

工程边界
这是绑定到 127.0.0.1 的课程项目原型，未部署到公网，也未实现账号体系。
服务端不保存原始文件、完整简历、用户画像或请求正文；文件提取在内存完成。
已确认画像含提取依据，只在当前页面内存中使用，导出文件由用户自行保存。
页面提供清除按钮。真实 .env 已加入 .gitignore。
PDF 不支持 OCR；支持最多 20 页，文件最多 5 MB，文字最多 40,000 字符。
确认画像后自动显示推荐，也可按岗位、公司、方向、地点或类型搜索。
不配置 Azure 时，可点击 **Try a sample profile** 走完整检索流程。
排序策略、画像交接字段及人工标注评价命令见 docs/RETRIEVAL_AND_EVALUATION.md。

验证
python -m unittest discover -s tests -v
覆盖真实 PDF / DOCX / TXT 文本提取、空白/加密/错误文件、原文引用检查、
缺失偏好、人工修改、HTTP 初始化流程和真实 SDK + MockTransport 的 Azure 请求格式。
测试不访问真实 Azure，不消耗 API 额度。
浏览器实测通过示例画像确认、推荐、搜索、打开原帖链接、空结果和返回推荐。刷新后重新进入画像入口。
文件选择器的浏览器自动化未完成；文件提取与上传接口已通过测试。

官方接口依据
https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/structured-outputs

已收集的职业机会数据仍位于 data/career_opportunities_2026-11-20/。

TR 概念与实现依据
docs/PROFILE_AND_TOPIC_DESIGN.md 对应说明画像初始化、信息需求表示和 retrieval topic 设计。
文档包含代码位置、与 CS410 课件的对应、可核对的画像样例，以及已实现/尚待实现的边界。

Topic 词库与词概率先验
已创建 16 个领域、100 个细分 topic，包含关键词档位与共享词表上的 P(word|topic)。
词概率是人工初始化先验。检索使用目录标签和别名映射查询及画像，并使用预计算岗位 topic 分数召回。
可编辑输入：data/topics/topic_seeds.json；参考目录快照：data/topics/reference_taxonomy.json。
完整概率：data/topics/topic_catalog.json；分组摘要：outputs/topics/topic_summary.json。
重建：python scripts/build_topic_catalog.py
查看：python -m careerlens.topics show information_retrieval --top 12
查词概率：python -m careerlens.topics probability information_retrieval bm25
算法、概率含义与代码用法：docs/TOPIC_WORD_MODELS.md。

Azure 批量分析岗位
配置项目根目录 .env 的 Endpoint、API Key 和部署名；Foundry 使用 /openai/v1/ 模型接口。
预览（无 API 调用）：python scripts/analyze_opportunities.py --dry-run
分析首批 10 条：python scripts/analyze_opportunities.py --limit 10 --workers 1
继续处理剩余语料：python scripts/analyze_opportunities.py --all --workers 2
默认输出 data/social_opportunities_2026-12-05/opportunity_topics.jsonl，通过 doc_id 和原岗位关联。
每条包含 topic_scores、opportunity_type、country_codes、locations（country 和 region）和必填 summary。
类型和已有国家代码保留。地区由 data/geography/country_regions.json 查表，未知地点留空。
summary 根据来源生成；只有标题等元数据时，卡片提示到原帖查看职责。完整原帖链接仍读原语料的 source_url。
可用 --input/--output 指定语料和输出，--doc-id 选择指定岗位。脚本按输入指纹跳过已有结果，可中断后续跑。
