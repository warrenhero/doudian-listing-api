# doudian-listing 变更记录

当前版本：**1.1.1**（2026-12-06）
本技能由原 `doudian-listing-prep`（A 段）与 `doudian-draft-lab`（B 段）合并而成，**统一发版、版本号始终相同**。0.3.x 历史见 `changelog-0.3.11.md`、`changelog-0.3.12.md`。

---

## 1.1.1 — 2026-12-06 交付包清理与技能标识确认

**交付包**
- 打包排除 `bash.exe.stackdump`、`*.stackdump`、`~$*.xlsx` 等非技能文件；确认包内无 `__pycache__`、`.pyc`、测试文件、历史 changelog、`_retired-*` 模板。

**技能标识**
- 确认 `SKILL.md` 的 `name: doudian-listing` 与 zip 顶层目录 `doudian-listing/` 一致，包内无任何 `Doudian Listing` 字样。豆包技能列表显示的 "Doudian Listing" 是平台把连字符按词断开、首字母大写的展示格式，调用与识别仍以 `name` 为准。

---

## 1.1.0 — 2026-12-06 默认扫描素材库、确认减负

**默认扫描与防重**
- 新增 `ingest/workspace.py` + `cli/scan_next.py`：按 `resources/config/workspace.json` 的 `root`（默认 `D:/ange_doubao_workspace/商品素材库`）扫描款目录，目录名以 `_` 开头的共用目录跳过，含 `01_原始资料/` 或 `03_成图/` 才算款。
- 排序按目录名；已处理判定为 Base 商品表 `资料状态=已确认` 且 `草稿状态=草稿已保存`，其余按待处理，返回第一个待处理的 `selected`；全处理完返回 null。
- Base 未绑定或读不到时按全部未处理继续，原因写 `warnings`，不阻断首次使用。`--root` 与 `ANGE_WORKSPACE_ROOT` 可覆盖配置。
- `SKILL.md` 入口改为：没给路径先跑 `scan_next.py` 直接开跑；给了路径则用该路径、跳过扫描。

**确认交互减负**
- 商品确认通知只保留一个「查看并确认字段」按钮（去掉「打开商品记录」），文案说明 10 秒后自动继续。
- `wait_confirm.py` 新增 `--auto-confirm-after N`：N 秒内没人处理就由脚本把该批次商品置「已确认」，直接进入 B 段；轮询间隔会压到剩余秒数，命中时间更准。默认不传仍只等人工。
- 安全边界改为：自动确认只解锁建草稿，不发布、不删除草稿、不改正式商品。

**B 段交互修复**
- `doudian_fill.js` 的 SKU 填写把 `!value` 改为严格判空：库存 `0` 是合法值，之前会被当作空值跳过，页面残留的旧库存（如 1）因此保留；现统一 `String(value)` 比较并覆盖。
- `SKILL.md` 明确：缺主图 3:4 时跳过错过的槽位、跑完一次性汇总缺口，不逐张询问用户；回读差异一律按 Base 值修正，不拿差异询问用户。

**测试**
- 新增 `tests/ingest/test_workspace.py`（8 例：排序、下划线目录、03_成图 判定、已处理/待处理、全处理完、未识别目录、根目录缺失、单选值解包）。
- `tests/cli/test_cli.py` 新增 `--auto-confirm-after 0` 自动确认用例。

---

## 1.0.1 — 2026-12-06 与生图 skill 目录联动、对齐规则 2.4

**与生图 skill 目录联动**
- `ingest/folder.py` 新增 `ERP_DIR = 02_图片处理/00_表格`：`_find_erp()` 优先取生图 skill 复制的 ERP 副本，没有才回退 `01_原始资料/`；两处都不唯一仍报 block。
- 新结构判断放宽为 `01_原始资料/` 或 `03_成图/` 任一存在，用户跑完生图 skill 后即使原始目录为空也能校验。
- `01_原始资料/review_cache` 加入静默忽略目录；未识别原图的告警改为只报数量（成图已覆盖时直接说明已跳过），不再列出文件名。
- 新增 3 条测试：ERP 只存在于 `00_表格`、两处同时存在时优先 `00_表格`、`00_表格` 内多个 xlsx 报 block。

**取图规则对齐整理规则 2.4（九个用途）**
- `ingest/folder.py`：`FINAL_USES` 扩到 9 个——主图、主图3x4、白底图、细节图、细节图3x4、模特尺码图、模特尺码图3x4、规格图、水洗标；新增 `DERIVED` 集合，三个 3:4 派生件只从成图取、不回退原始资料。`水洗标` 从 `RAW_ONLY` 移入 `FINAL_USES`，优先用 `03_成图/水洗标/` 美化成品，缺了回退 `01_原始资料/`。
- `TARGET_USES` 补 `detail_3_4`、`model_size_3_4`、`wash_label`，与款目录 `整理规则.json` 的 `final_dir` 对齐。
- `check_images.py`：新增角色 `detail_3_4`、`model_size_3_4`（3:4）与 `wash_label`（1:1）。
- **上传范围不变**：`细节图3x4`、`模特尺码图3x4`、`水洗标` 按规则只归档、暂不上传；商详 8 步与主图轮播顺序不动，细节图仍取 `细节图/`，尺码图仍取 `模特尺码图/尺码图.jpg`。
- 测试：`test_folder` 新增九个用途扫描、派生件不回退；`test_check_images` 新增三个角色通过/拒绝。

**通用图：`_通用图/` 优先，技能自带兜底**
- `resources/shared/` 长期保留在技能包里（7 张：提示图、售前须知、洗护方式、养护图 4 张），不卸载。
- `cli/plan_media.py` 的 `common_image()` 先取款目录同级的 `_通用图/`，缺项时回退 `resources/shared/` 的同名图；两边都没有的记 `skipped` 并写「图片待补说明」。售后图不在兜底范围，必须自备 `有运费险.jpg` / `无运费险.jpg`。

**交付包**
- 不含测试、参考案例图、历史 changelog、验收记录与已退役 workflow 模板。

---

## 0.4.1 — 2026-12-05 主图3:4 成品化与目录契约

**主图3:4 改为提前准备成品（不再平台裁剪）**
- 3:4 成为独立素材：`03_成图/主图3x4/`，与 `03_成图/主图/` 文件名一一对应、张数相等。B 段上传该成品，**不再点「从1:1主图智能裁剪」**；缺图跳过该槽位并告警。
- 3:4 由已审核的 1:1 主图裁切派生（保持全高、主体居中，超宽等比缩小不硬裁），成品 3000×4000，上品时可缩到 900×1200；随所选主图版本走，不单独送审。
- `ingest/folder.py`：`FINAL_USES` 新增派生用途 `主图3x4`，只从成图取、不拿 `01_原始资料` 回退；识别清单也不能把原图标成该用途（`IDENTIFY_USES`）。
- `core/media_plan.py`：`main_3_4` 由固定字符串 `auto_crop_from_main` 改为路径数组，缺图进 `skipped`，随「图片待补说明」回写。
- `check_images.py`：新增 `main_3_4` 角色，校验 3:4（0.75，偏差 >1% 判不合规）；`_check_square` 合并为通用 `_check_ratio`。
- 模板 `_商品图片模板` 新增 `03_成图/主图3x4/` 与 `02_图片处理/{02_已分类,03_待审核,04_加工中间}/主图3x4/`；`00_说明` 三件套同步（`整理规则.json` 升 2.2）。
- 测试：`test_media_plan` 新增缺 3:4 跳过；`test_folder` 新增 3:4 只从成图取；`test_check_images` 新增 3:4 通过/拒绝 1:1 两例。

**成图目录改为读款目录自带的 `00_说明/整理规则.json`**
- `ingest/folder.py` 不再写死 `03_成图/<用途>`：运行时读 `targets[].final_dir`（`id` → 内部用途名的映射在 `TARGET_USES`），与生图环节共用同一份模板；缺文件、缺项、解析失败都回退内置默认并记 warning。
- 改目录名只改模板的 `整理规则.json`，不改代码。新增两条测试：把目录改成 `主图_竖版` 仍能扫到、JSON 损坏回落默认。

**`00_说明/` 改为生图 skill 与上品 skill 共用**
- 三份文件明确分工：`图片要求.md` 同时约束出图规格与上传校验；`README.md` 写明目录归属与流转；`整理规则.json` 的 `main_3_4` 拆 `produced_by` / `consumed_by` / `missing`，并加 `recommend_px`。
- 原「图片一律由客户提供、技能只上传不生成」只对上传环节成立，已按环节分述；术语统一为「生图 skill / 上品 skill」。
- `output/skill/抖店上传图片要求.md` 改为索引，只保留模板目录一处真源；`references/draft/media-layout.md` 的引用同步改向模板。
- `SKILL.md` 取图段新增目录绑定说明；使用说明重写「素材怎么放」，写明款目录必须整目录复制模板。

---

## 0.4 — 2026-12-04 全链路实测与 B 段修复

**实测结论（wt26101392 实跑）**
- A 段 2 分 13 秒到待确认；B 段 14 分 35 秒；整条链路 19 分 04 秒。草稿保存成功（ID 3857601651674316932）。
- 属性 23 项、清空 8 项、商详 15 张、规格图 1 张、4 个 SKU、尺码表 4 行、备注 4 条全部落库并回读一致。

**新增图片预检 `scripts/draft/check_images.py`**
- 上传前校验：主图/白底图 1:1（偏差 >1% 判不合规）、商详宽 620–1290 / 高 ≤2000 / 单张 <5MB、文件存在。
- 实跑中 5 张 3:2 原片当主图只落地 3 张，平台提示「3张图片比例不符合要求」；商详也是手工缩图才过。现在 `ok=false` 就停下报告，不硬传。
- `SKILL.md` B 段第 2 步前置该检查；新增 `test_check_images.py`（8 例）。

**`doudian_fill.js` 商品规格拆成三个独立 step**
- 规格值 / 排序 / 备注分开：旧实现任一环节抛错会连带丢掉排序和备注（实测尺码落了、顺序 L/M/S/XS、备注全空）。

**`doudian_fill.js` 级联入口改为「无占位 picker 就跳过」**
- 平台 AI 预填先建好规格后，「请选择/输入颜色分类」入口消失，旧代码在这里 `elementHandle` 等满 20 秒并让整步失败。

**`doudian_fill.js` 自定义排序重开一次再判定**
- 遮罩没收干净时点「自定义排序」无反应，重开一次避免排序静默跳过。

**契约副本同步**
- `references/draft/base-contract.json` 补齐「部署信息」表，与 `resources/config/base-contract.json` 完全一致。
- `output/skill/tests/test_contract_sync.py` 改为指向单技能目录（原来还在找已删除的两个旧目录）。

---

## 0.3.13 — 2026-12-04 两段合并 + 一次确认 + 启动自检

**合并为单技能 `doudian-listing`**
- 单目录内按段分层：`scripts/prep` + `references/prep`（A 段）、`scripts/draft` + `references/draft`（B 段）、`resources`（共用）。
- 内部路径整体加一层（`parents[n]`、`references/prep/field-rules`、`scripts/draft/...`），测试同步。
- A 段确认完成后同一技能直接跑 B 段，不再加载第二个技能、不再要求用户发提示词。

**启动自检 `scripts/prep/cli/check_env.py`**
- 每次调用技能先跑：lark-cli 安装/登录、Base 可访问、openpyxl、Pillow、抖店域名解析、宿主能力（Playwright MCP / 豆包 OCR，脚本探测不到时标 unknown 并提示用户确认）。
- 输出 `{ok, blocks, warnings, checks}`；`blocks` 非空即停，不带着坏依赖开跑。

**取消「待补录」独立阶段，只保留一次确认**
- `core/flow.py` 去掉 `wait_gaps`：`validate_folder → run_vision → mark_collected → wait_confirm → done`。缺项不再单独成步，缺失项就是确认视图里状态=缺失的行。
- `资料状态` 公式简化为 `收集完成 ? (已确认 ? 已确认 : 待确认) : 资料收集中`；`base-contract.json` 同步去掉「待补录」。
- 新增 `scripts/prep/cli/wait_confirm.py`：15 秒一轮、单次最多 9 分钟轮询 `next_step`，`done` 即自动进入 B 段。

**默认值**
- `rules-seed.json`：`always_confirm` 清空；`manual_required_fields` 的「包邮」默认 `包邮`，厚度由 `direct` 填 `常规款`。
- `apply_defaults` 支持人工必填字段的默认值，来源记「默认值」，运营可在确认视图改。

**Base 侧改为一个视图 + 两条自动化**
- 「补录视图」「待确认视图」合并为「商品确认视图」：不筛选、按款分组，露出 款/字段名/值/来源/置信度/状态/证据。
- `[AG-托管] 商品确认通知`：资料状态变待确认 → 消息带两个按钮（商品确认视图、商品记录）。
- `[AG-托管] 字段改值自动已填`：监听款字段「值」修改 → `SetRecordAction` 把该行状态置 `已填`（`ref_info` 指向触发记录）。
- 旧模板 `_retired-needs-confirm.json`、`_retired-needs-fill.json` 留档不加载；线上已存在的同类托管项由 `plan_sync` 产出 `disable`（只停用、绝不删除，客户自建的不碰）。

**workflow 幂等修复**
- 服务端会按名称给 option 值补 `id`、给按钮补 `style`、给 ref 补 `extra_info`；`normalize` 与 `deploy.json.server_added_defaults` 一并抹平，`bootstrap` 重复运行回到全 `noop`。

**目录与取图（承接 0.3.12）**
- 款目录 `商品素材库/<款式编码>/`，用户只往 `01_原始资料/` 平铺放表格和原图；成图在 `03_成图/<用途>/`。
- 取图优先级：`03_成图/<用途>/` → `02_图片处理/01_识别/识别清单*.json` → 文件名词表；水洗标、材质图只从 `01_原始资料/`。
- 提示图/售后图/售前须知/洗护方式/养护图从店级 `_通用图/` 运行时取值，本款同名图优先，不复制。

**改动文件**
- 根：`SKILL.md`、`resources/config/{base-contract,deploy,rules-seed}.json`、`resources/template/base-blueprint.json`、`resources/template/workflows/{product-confirm,field-autofill,_retired-*}.json`
- A 段：`scripts/prep/core/flow.py`、`cli/{check_env,wait_confirm,apply_defaults,bootstrap,plan_media}.py`、`base/{workflows,blueprint}.py`、`ingest/folder.py`
- B 段：`scripts/draft/{resolve_base,base_input,business_rules}.py`、`references/draft/{browser-draft,doudian-controls,doubao-playwright}.md`
- 测试：`scripts/prep/tests/{core/test_flow,cli/test_cli,base/test_blueprint,base/test_workflows}.py`
