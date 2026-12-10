# Management Consulting & Big-Tech Strategy/BA Pack — 面试校准笔记与隐私威胁模型

> **定位**：InterviewBuddy Tier-B Domain Pack `management-consulting`（双出口轨：`consulting_upgrade` 与 `tech_strategy_ba`）的评测口径、NDA 脱敏威胁模型与实战母题基线文档。

---

## 一、双出口轨 Rubric 校准标尺

管理咨询与大厂战略/商业分析在底层思维上同源（问题定义 → 结构化拆解 → 定量推演 → 落地闭环），但在追问重心、数字粒度与表达形态上存在明确分叉，必须使用差异化评分权重：

| 评估维度 | `consulting_upgrade`（MBB / 精品战略咨询） | `tech_strategy_ba`（大厂战略 / 商业分析 BA） |
|---|---|---|
| **核心方法论** | **MECE** 树状穷举无重叠、**Hypothesis-Driven** 假设先行，拒绝枚举清单 | **North Star** 北极星指标拆解（公式树 + 漏斗/留存/LTV 乘数），聚焦可干预的数据抓手 |
| **定量与心算** | 商业测算（Market Sizing）量级自洽、单位换算与心算零错误、盈亏平衡敏锐 | A/B 实验统计显著性、因果归因（排除大盘季节性与混杂因子）、双边补贴 ROI / Take-Rate |
| **商业直觉与 Exhibit** | 从财务表/市占率图表一眼读出异常拐点并立刻反推业务原因 | 从 SQL/看板漏斗识别转化卡点，定位供给侧效率、流量分发或定价杠杆 |
| **落地与对齐** | **Executive Presence** & 金字塔原则（Conclusion-First），明确高管可拍板建议与风险兜底 | **Cross-Functional Landing** 跨产研/运营/销售落地，拆解 OKR 冲突、排期代价与灰度节奏 |
| **一票否决项（Fail-Closed）** | 树不互斥/遗漏主分支、只列维度不下判断、心算数量级错 10 倍、结尾没给可执行结论 | 指标只讲现象不给分母、把相关性说成因果、建议“加预算/全量推”而无 ROI 测算 |

### 1.1 `/case` 四阶段推进标尺
1. **`clarify`（界定边界与目标）**：在 60–90 秒内确认商业目标（利润率 vs 绝对利润、短期止血 vs 长期份额）、时间窗口、地域/客群约束与核心口径，绝不未澄清即套模板。
2. **`issue_tree`（MECE 树 / 北极星拆解）**：先讲树的结构逻辑与假设优先级（“为什么先切这条分支”），再展开子分支，并借助 `render_visual(kind="mindmap")` 固化树结构。
3. **`quant_exhibit`（定量推演与图表解读）**：读 Exhibit 图表先报主趋势与异常拐点，再做算术公式拆解（`公式 → 代入 → 单位校验 → 商业含义`）；若遇卡壳，先由教练通过 `render_visual(kind="table"|"chart")` 讲透结构，再当场换条件复测。
4. **`synthesis`（金字塔电梯汇报）**：30–45 秒内做到「结论先行 → 2–3 条带数字的支撑论据 → 1–2 个最大风险与下一步验证动作」。

### 1.2 `/pei`（个人经历深挖）校准标尺
- **剥离模糊“我们”**：将团队背景剥离，只认“你个人拍板了什么判断、说服了谁、亲自做了哪一步模型或访谈”。
- **客户抵制与跨部门冲突**：必须交代利益相关方反对的**真实利益诉求**，以及你用什么数据证据或折中方案打破僵局（而非“我真诚沟通后大家同意了”）。
- **零编造与归因真实性**：缺少基线数据时显式占位 `[待补充：原基线口径]`，严禁把行业大盘回暖归因于个人项目收益。

---

## 二、NDA PPTX / PDF 隐私威胁模型与全链路脱敏设计

咨询顾问与战略分析师的日常材料（战略汇报 Deck、商业尽调 Memo、单店经营看板）高度包含保密信息，直接进入云端大模型或持久化索引会构成严重 NDA 违约风险。

### 2.1 威胁面识别（Threat Model）
1. **显式实名标识**：真实客户公司名、品牌名、高管姓名、未公开并购标的名称（M&A Targets）。
2. **未公开财务敏感数**：未披露营收、EBITDA、毛利率/净利率、单店回本周期、大客户采购单价。
3. **隐蔽载体泄漏（易被忽略的盲区）**：
   - PPTX **演讲者备注（Speaker Notes）**：常写有内部口径修正、真实亏损原因或客户内部阻力批注；
   - **内嵌表格与页眉水印**（如 `Confidential - Client X`）以及**原始文件名**（如 `星辰集团商业尽调_终版.pptx`）。
4. **原始二进制留存风险**：若服务器将原始 `.pptx` / `.pdf` 落盘或写入对象存储/日志，即便文本脱敏仍存在原文件泄漏面。

### 2.2 三层纵深防御架构
1. **浏览器端前置替换与规则映射（Browser Pre-Redaction）**：
   - `web/src/lib/privacyRedactor.ts` + `web/src/interview/kit/PrivacyRedactionModal.tsx` 提供自定义替换对（如 `真实客户名 → 某头部消费品客户A`、`18.5亿元 → XX亿元`、`标的公司 → Project Alpha`）与内置 NDA 候选规则提示。
   - 纯文本文件（`.txt` / `.md` / `.csv` / `.json`）在浏览器内存完成单遍最长匹配替换并预览匹配次数，**原文本不离开浏览器**；
   - 二进制 `.pptx` / `.pdf` 在上传 `FormData` 时附带 `redaction_map` JSON 映射表。
2. **服务端纯内存解析与脱敏前置（In-Memory Extraction + Redaction Before LLM/DB）**：
   - `server/app/domains/project/ephemeral_scanner.py` 新增 `_extract_pptx_in_memory`，委托 `app.platform.documents.markdown.office_and_code._parse_pptx`（受 `KNOWLEDGE_POLICY` ZIP 膨胀比与条目数闸门保护），完整提取幻灯片标题、表格与**演讲者备注（Speaker Notes）**；
   - `apply_redaction_rules(text, rules)` 在**返回提取文本、调用 `enrich_dossier_with_llm`、写入 `Project` / `MemoryItem` / `KnowledgeDocument` / `SearchChunk` 之前**严格于内存中完成替换（同步脱敏文件名与项目名推断）。
   - `/api/v1/projects/scan-ephemeral-upload` 与 `/api/v1/knowledge/documents` 均校验 `redaction_map`（非法 JSON 返回 `422`）。
3. **用后即焚内存擦除（Zero-in-`finally`）**：
   - 上传原始字节包装为可变 `bytearray`，无论解析成功或异常，在 `finally` 块中强制覆写 `\x00` 并 `clear()`、关闭全部 `io.BytesIO` 流，且持久化标记 `raw_file_persisted = false`。

---

## 三、14 道实战校准题库（Case × BA × PEI）

以下 14 道中文母题对应 `packs/management-consulting/starter_bank.json`，覆盖 MBB Case、大厂战略/BA 与 PEI 三类核心场景：

### Case 01 · 盈利能力诊断（连锁茶饮单店利润下滑）
- **轨向**：`consulting_upgrade` ｜ **考察重点**：MECE 拆解收入（杯量×客单价）与成本（COGS/人工/租金/外卖佣金），识别外卖补贴稀释毛利的真实根因并给出 90 天止血方案。

### Case 02 · 市场进入策略（新能源汽车东南亚建厂 vs 整车出口）
- **轨向**：`consulting_upgrade` ｜ **考察重点**：市场吸引力、关税与本地化政策（进口关税 40% vs CKD 免税）、单店盈亏平衡测算与首年直营+经销渠道组合。

### Case 03 · 商业尽调（Commercial DD：消费医疗连锁并购估值口径纠偏）
- **轨向**：`consulting_upgrade` ｜ **考察重点**：识别一次性政府补贴、关联交易与扩张期店面亏损对 EBITDA 口径的扭曲，区分内生同店增长与外延开店幻觉。

### Case 04 · 商业定价与打包策略（B2B SaaS 企业版分层定价）
- **轨向**：`consulting_upgrade` ｜ **考察重点**：基于客户 WTP（支付意愿）、价值度量单位（Seat vs 用量阶梯）与价格弹性设计 Good-Better-Best 分层，防范老客降档套利。

### Case 05 · 市场规模测算与心算（一线城市现磨咖啡外卖日均订单与 TAM）
- **轨向**：`consulting_upgrade` ｜ **考察重点**：自上而下/自下而上双口径交叉验证（白领人口基数 × 渗透率 × 饮用频次 × 客单价），保持心算量级与单位零失误。

### Case 06 · 竞争应对与渠道冲突（快消品牌线上低价冲击线下经销商）
- **轨向**：`consulting_upgrade` ｜ **考察重点**：产品区隔（SKU 专供化）、返利与控价机制、动销数据透明化与经销商利益再平衡。

### Case 07 · 供应链与产能降本（制造企业华东工厂交付延迟与库存积压）
- **轨向**：`consulting_upgrade` ｜ **考察重点**：区分预测偏差、MOQ 约束与换线损耗，量化安全库存释放的营运资金（Working Capital）收益。

### Case 08 · 金融/零售数字化转型 ROI 评估（区域银行网点智能化改造）
- **轨向**：`consulting_upgrade` ｜ **考察重点**：高管汇报（Synthesis）结构化取舍，平衡前期 CapEx、长尾客群迁移率与合规风控成本。

### BA 09 · 大厂增长战略（内容社区 DAU 停滞的北极星指标拆解）
- **轨向**：`tech_strategy_ba` ｜ **考察重点**：`DAU = 新登 + 留存 + 回流`，定位次留/7留拐点与冷启动消费深度阈值，设计可落地的实验优先级排序。

### BA 10 · 双边平台供给侧与补贴 ROI（本地生活即时配送运力缺口治理）
- **轨向**：`tech_strategy_ba` ｜ **考察重点**：区分结构性高峰缺口与全局运力不足，计算动态补贴边际履约率（GMV 增量 ÷ 补贴成本）与长期留存弹性。

### BA 11 · 平台商业化与变现平衡（信息流广告加载率提升 vs 生态留存护栏）
- **轨向**：`tech_strategy_ba` ｜ **考察重点**：建立核心护栏指标（次留、负反馈率、有机点击率），用 LTV 净现值权衡短期 eCPM 提升与长期用户流失代价。

### PEI 12 · 客户/业务方强硬抵制下的破局经历
- **轨向**：`consulting_upgrade` / `tech_strategy_ba` ｜ **考察重点**：面对客户 VP 或业务一号位当场否定你的核心假设，你如何拆解对方的隐性顾虑并用增量证据完成对齐。

### PEI 13 · 极度模糊信息下的快速拍板与个人驱动力
- **轨向**：`consulting_upgrade` ｜ **考察重点**：在 48 小时内缺乏完整财务明细时，你如何设计最小可行代理指标（Proxy Metric）推进项目并承担误判风险。

### PEI 14 · 跨部门目标冲突与量化归因复盘
- **轨向**：`tech_strategy_ba` ｜ **考察重点**：产研重稳定性、运营重短期 GMV 的冲突下如何重构共同北极星指标，并给出严格剔除大盘波动后的真实净收益归因。

---

## 四、[Partner Interview Calibration Hook]

> **[Partner Interview Calibration Hook]**
> 本文档中的 14 道题目与双轨 Rubric 权重均为 **Synthetic Baseline（合成校准基线）**，已按真实咨询面经与大厂 BA 口径完成结构化落盘。
> **晨间 30 分钟设计伙伴（真实管理咨询顾问）访谈替换清单**：
> 1. **真题替换**：请顾问伙伴挑出最贴近当前 MBB/精品咨询与大厂战略真实终面的 5–8 道Case/PEI，直接替换 `packs/management-consulting/starter_bank.json` 与本节对应条目；
> 2. **口吻与心算门槛微调**：核对 `consulting_rubrics.json` 中各维度的扣分红线（尤其是心算容差、Exhibit 解读追问深度与 PEI 个人归属严苛度）；
> 3. **NDA 脱敏预设校验**：由顾问伙伴确认 `web/src/lib/privacyRedactor.ts` 默认 NDA 提示词表（项目代号、客户简称、未披露毛利/估值倍数、演讲者备注水印）是否覆盖其真实脱敏焦虑。
