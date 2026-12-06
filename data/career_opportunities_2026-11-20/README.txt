CareerLens 职业机会样本数据集
采集基准日：2026-11-20，America/Chicago。

这批数据包含 12 家公司、18 个机会条目，来自 17 个主要来源文档。
覆盖美国、新加坡和英国。The Hartford 公告没有提供地点，保留为空。
内容涵盖实习、招聘公告、低年级人才项目及毕业生培养项目。

文件
opportunities.jsonl：推荐程序读取。一行一个 JSON 对象，UTF-8，无 BOM。
opportunities.json：同一批记录的 JSON 数组，方便人工查看。
opportunities.csv：同一批记录的 CSV，UTF-8 BOM，适合 Excel 或数据工具导入。
career_opportunities.xlsx：便于筛选和审阅的表格，包含来源与采集说明。
collection_manifest.json：统计、来源覆盖、日期政策及已排除页面的例子。

正文说明
content 是根据实际检索到的公开资料整理的英文检索文本，不是原帖全文。
summary 是英文转述，summary_zh 是中文简述。未生成虚构公司或岗位。
role_family 是人工归类。skills_explicit 仅记录来源明确提及的技能/工具/能力；
来源未指明技能、地点、工作许可等字段时，使用空列表或 null，不据岗位名称补造。
这些摘要适合先跑通 BM25，但不能把它们描述为完整自动爬取的原始招聘语料。

日期与“近期”
近 90 天的工作窗口为 2026-08-22 至 2026-11-20。
published_date 只记录有日期证据的发布日，证据类型见 date_evidence_type。
application_open_date 是申请开放日期，与发布日不同。
application_deadline 是源文所述截止日。没有显示就保留 null。
recency_date 是用于判断本轮招聘活动近期性的日期，可能是发布日或申请开放日。
它不一定是 published_date。
LinkedIn 的“1 month ago”“2mo”保留原样，不推算精确发布日。
HSBC 文件路径包含 20261117，但无法据此确定发布日，两个条目单独标为 publication_unverified。
Dyson 的二手日期与官网缓存中的相对日期有差异，已保留说明，不强行确定发布日。
14 个条目具有具体近期日期证据，2 个具有近期相对日期标签，2 个无法验证发布近期性。
具体日期不全来自官网：请同时查看 date_evidence_type、date_note 和 supporting_sources。

可申请状态
listed：读取到职位说明以及申请链接或申请说明，不代表测试过提交，也不保证继续开放。
deadline_today：Nordex 的源文截止日为采集日，未给定具体时刻。
deadline_passed：The Hartford 公告中的截止日已过，不代表公司其他职位关闭。
closed_confirmed：NVIDIA Ignite 本轮已由公司论坛工作人员转达 HR 确认关闭。
not_live_verified：HSBC 只有公告，Dyson 官网动态正文无法读取，不能确认实时申请入口。
做有效机会推荐时，至少排除已关闭、已过期条目；其他状态仍应回到原链接复核。
做历史文本检索实验可以保留全部条目，但应明确这是带状态标记的快照。

来源覆盖
company_website：官网招聘页或公司发布的项目 PDF。
company_ats：公司使用的 Greenhouse / Workday 招聘页，仍属雇主来源。
linkedin：公开职位列表或公开招聘公告。
university_website：大学托管的雇主宣传资料。
X/Twitter 与 Instagram 已进行公开索引搜索，未核实到适合纳入的近期公司公告。
数据集中这两个平台的条目数均为零，不能宣称已经完成这两个平台的采集。
source_access 区分直接读取、PDF、仅搜索索引以及索引加二手镜像。

关键字段
doc_id：稳定的机会条目编号。
parent_source_id：按主要来源 URL 分组，用于防止共享公告被当成独立样本。
company / title / opportunity_type：公司、原始机会标题及机会类型。
locations / country_codes / work_mode：地点、国家代码和已知工作模式。
program_period / eligibility / work_authorization：项目时间、资格与工作许可条件。
source_url / supporting_sources：主要出处，以及补充日期或状态证据。
content_type：明确标记整理后的转述文本。
content_sha256：检索正文的 SHA-256，方便检查导出一致性。

读取示例（Python 标准库）
import json
from pathlib import Path
docs = [json.loads(line) for line in Path("opportunities.jsonl").read_text(encoding="utf-8").splitlines()]
# 用 docs 中的 content 建 BM25；使用 doc_id 返回结果，用元数据实施筛选。

实验注意
HSBC 两条机会来自同一份宣传资料，parent_source_id 相同。
有训练/验证拆分时按 parent_source_id 分组，避免共享来源跨集合。
这批数据没有人工相关性标签，也没有证明个性化方法优于基线。
采集事实与缺失情况可以写入 progress report；检索实现和评价结果需完成后再报告。

重新导出
在项目根目录运行 python scripts/build_career_dataset.py。
人工核对后的原始整理输入位于 data/curation/opportunities_2026-11-20.json。
