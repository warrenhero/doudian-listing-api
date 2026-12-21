# doudian-listing-api

抖店上新全链路技能。接收款目录（ERP 表格 + 商品图 + 水洗标），把资料整理进该款独立的飞书 Base，运营在确认视图核对改值后，自动在抖店创建商品草稿。默认一次处理一款，也可以一句话串行处理整批。

**只建草稿**：不发布、不提交审核、不改正式商品/ERP；不调用任何草稿删除接口，已有草稿时不删不改直接阻塞。

- 当前版本：1.3.0
- 运行环境：Claude Code / 豆包工作台（需 lark-cli、doudian-open-cli）
- 面向用户的操作说明：`抖店智能上新技能使用说明_v1.3.0.md`（旧版 `v1.2.1` 文件保留）
- 客户获取开放平台凭据的图文指引：`抖店开放平台凭据获取指引.html`（离线自包含，可打印 / 存为 PDF）、`抖店开放平台凭据获取指引.md`（同内容 Markdown）
- 面向模型的执行流程：`SKILL.md`

## 架构

技能由两段组成，A 段跑完等运营确认，确认后同一技能直接接 B 段，不需要再调用第二个技能。

```
素材库（D:/ange_doubao_workspace/商品素材库）
   │  单款：scan_next.py 取第一个待处理；批量：「全部商品」→ pending 串行
   ▼
款目录 ──A 段──> 该款独立 Base（标题 = 款式编码，字段 + 本地路径 + hash）
                    │
              飞书通知「查看并确认字段」→ 运营可改值，10 秒无操作自动确认
                    │
                    └──B 段──> 抖店商品草稿（只保存，不发布）
```

每款一个多维表格：首次处理某款时，`bootstrap.py` 从模板 Base「抖店上新模板」复制出结构，再校准表、视图与托管自动化；之后的 A/B 脚本只读写该款的 Base。

### A 段：资料准备

| 步骤 | 脚本 | 产出 |
|---|---|---|
| 选款 | `scripts/prep/cli/scan_next.py` | 单款取 `selected`；批量用 `pending[]`；全处理完 `selected` 为 null |
| 环境自检 | `scripts/prep/cli/check_env.py` | `{ok, blocks, warnings, checks}`，`blocks` 非空即停 |
| 建/复用该款 Base | `scripts/prep/cli/bootstrap.py --style-code <款式编码> --folder F` | 模板复制 + 校准，写入本机 binding |
| 已上传检查 | `scripts/prep/cli/rerun.py --mode check` | 已上传提示，供入口询问是否重跑 |
| 断点续跑 | `scripts/prep/cli/batch_status.py` | `next_step`，决定从哪步继续 |
| 原图兜底准备 | `scripts/prep/cli/prepare_raw_classify.py` | `03_成图` 全空时判断是否需分类，生成缩略图与提示词路径；已有可用识别清单则复用 |
| 原图分类落盘 | `scripts/prep/cli/apply_raw_classify.py` | 校验宿主分类回复，写 `识别清单_<批次>.json` 并复制原图到 `02_已分类/<用途>/` |
| 读 ERP | `scripts/prep/cli/ingest_erp.py` | 「SKU图片明细」、商品记录 |
| 登记素材 | `scripts/prep/cli/register_assets.py` | 路径 + sha256，图片原件不入库 |
| 识别 | `make_vision_proxy.py` → 类目 / 水洗标 OCR / 看图 → `apply_vision.py`、`apply_ocr.py` | 类目、材质、字段置信度 |
| 默认值 | `scripts/prep/cli/apply_defaults.py` | 品牌、厚度、年龄、季节、包邮 |
| 弹力 | `scripts/prep/cli/derive_stretch.py` | 弹力字段 |
| 颜色归一 | `scripts/prep/cli/normalize_colors.py` | ERP 颜色名 → 类目标准色，写回「SKU图片明细」 |
| 原图适配（7.5） | `scripts/prep/cli/adapt_raw_images.py` | 仅 `03_成图` 全空时：原图保真裁切/缩放副本写 `02_图片处理/04_加工中间/适配/` |
| 图序 | `scripts/prep/cli/plan_media.py` | `02_图片处理/01_识别/media-plan.json` |
| 标题 | `scripts/prep/cli/generate_title.py` | 商品标题 |
| 完成 | `scripts/prep/cli/batch_status.py --mark-collected` | 资料状态置「待确认」 |

确认后轮询 `scripts/prep/cli/wait_confirm.py --auto-confirm-after 10`：10 秒内没人处理就自动置「已确认」，`next_step=done` 即进入 B 段。

### B 段：建草稿（API / doudian-open-cli）

| 步骤 | 脚本/文档 | 说明 |
|---|---|---|
| 一键建草稿 | `scripts/draft/api_draft.py --style-code C --folder F [--dry-run] [--allow-rerun]` | 读 Base → 图序解析 → job/图片预检 → 素材上传 → 尺码表模板 → addV2（`commit=false`）→ 回读比对 → Base 终态 → 日志 |
| 图片预检 | `scripts/draft/check_images.py`（由入口调用） | 比例、尺寸、大小、文件存在 |
| 回读比对 | `scripts/draft/api_compare.py`（由入口调用） | `/product/detail?show_draft=true` 对比 payload |
| 素材上传 | `scripts/draft/material_upload.py`（由入口调用） | 素材中心 token → ImageX PUT → uploadImageSync → query 审核通过 |
| payload/规格 | `scripts/draft/api_payload.py`（由入口调用） | job v2 + 实时类目 schema/规则 → addV2 payload、尺码表模板请求 |
| 备用浏览器路径 | `fill_plan.py render`、`doudian_fill.js`、`save_draft.js` | 仅 API 不可用时使用，正常流程不调用 Playwright |

API 链路、权限要求、payload 映射与重跑策略见 `references/draft/api-draft.md`；旧页面控件规则仍保留在 `references/draft/browser-draft.md`、`doudian-controls.md`。

### 首次配置开放平台凭据（客户本机）

B 段建草稿需要客户本机的 `doudian-open-cli` 配置开放平台自用型应用凭据（`app_key` / `app_secret` / `access_token`），客户不需要使用命令行：

| 方式 | 操作 |
|---|---|
| 技能自动拉起（推荐） | Agent 运行 `python scripts/draft/setup_credentials.py --detach`，客户本机浏览器自动打开配置页面；填写三项凭据后点「保存并验证」 |
| 客户双击 | 双击技能根目录 `配置抖店凭据.bat`，浏览器打开同一配置页面 |
| 查询状态 | `python scripts/draft/setup_credentials.py --status`（只返回脱敏状态，不输出密钥） |

- 客户获取三项凭据的完整图文步骤（开发者认证、类目资质、创建应用、接口权限、店铺授权、API 调试工具 `/token/create`、回填本机配置页，含操作截图、常见报错与 FAQ）见根目录 `抖店开放平台凭据获取指引.html`（与 `抖店开放平台凭据获取指引.md` 同内容）；**开发者认证只能客户本人操作**，Agent 不代办、不索要账号密码 / 验证码 / 证件照。
- 页面只监听 `127.0.0.1` 随机端口，访问需一次性随机令牌；只接受本机 Host；无外部 CDN/脚本；不记录访问日志。
- 提交后脚本调用 `doudian-open-cli init --kind generic --app-key ... --app-secret ... --access-token ...`，再读 `auth status` 并用只读接口 `/product/listV2` 验证；鉴权失败会自动退出坏凭据，权限不足只给警告。
- 本机已有凭据时页面会二次确认，确认后先 `doudian-open-cli auth logout` 再保存新凭据；Access Token 过期后重新填写即可。
- 错误信息中三项密钥一律替换为 `***`；密钥不进入对话、日志、技能文件、Base。配置页默认等待 10 分钟（`--timeout` 可调），提交成功或超时后本机服务自动退出。

## 目录

| 路径 | 内容 |
|---|---|
| `SKILL.md` | 技能入口、步骤顺序、断点表 |
| `抖店开放平台凭据获取指引.html` / `.md` | 给客户看的凭据获取详细图文指引：9 步流程、17 张标注截图、常见报错排查、FAQ、安全提醒；HTML 内嵌图片，可离线打开 / 打印 |
| `references/draft/guide/` | `images/` 为凭据获取指引最终用图（`01_flow` … `17_wizard`）；未标注原图目录 `_source/` 已清理且不入库 |
| `配置抖店凭据.bat` | Windows 双击入口：打开本机「抖店开放平台凭据配置」页面 |
| `scripts/draft/setup_credentials.py`、`setup_credentials.html` | 本机凭据配置向导（HTTP 服务 + 单页表单），输出脱敏状态与错误 |
| `scripts/prep/` | A 段：`cli/` 入口、`core/` 业务、`ingest/` 读取、`base/` 飞书写入 |
| `scripts/draft/` | B 段：API 建草稿编排（`api_draft.py`、`api_payload.py`、`api_media.py`、`api_compare.py`、`material_upload.py`、`doudian_cli.py`、`base_update.py`）、校验与备用浏览器脚本 |
| `references/prep/` | A 段提示词（类目/水洗标/看图/原图分类）、流程文档；`references/prep/field-rules/` 旧短名文件为遗留归档（实时 A 段不读取，字段规则由实时接口推导并缓存到 `~/.doudian-listing-prep/cache/field-rules/`） |
| `references/draft/` | B 段控件说明、API 链路规则、变更记录；`references/draft/categories/`、`references/draft/field-rules/` 旧短名文件为遗留归档（实时 A/B 链路不读取） |
| `resources/config/` | 运行配置（A/B 实时使用）：契约 `base-contract.json`、部署 `deploy.json`、规则种子 `rules-seed.json`、材质映射 `care-map.json`/`erp-mapping.json`、类目路径提示 `category-hints.json`、属性映射 `attribute-klass.json`、颜色别名 `color-alias.json`、水洗标映射 `section-map.json`、意图 `intents.json`、素材库根目录 `workspace.json`、抖店 API 配置 `doudian-api.json`（客服电话、不包邮运费模板 id）；**离线/历史兼容资产（实时 A/B 链路不读取）**：`common-categories.json`、`categories_index.json`、`klass-map.json`、`vision-options.json` |
| `resources/template/` | Base 蓝图与托管 workflow 模板 |
| `resources/examples/` | 水洗标与字段规则样例 |
| `resources/shared/` | 技能自带的通用图（提示图、售前须知、洗护方式、养护图 4 张） |

## 款目录约定

```
商品素材库/
├── _通用图/                 店级通用图，全店共用一份
└── <款式编码>/
    ├── 00_说明/             生图 skill 与上品 skill 共用契约
    ├── 01_原始资料/         ERP 表格 + 全部原图，平铺，只读
    ├── 02_图片处理/         生图 skill 产物：00_表格/（ERP 副本）、01_识别/、02_已分类/、04_加工中间/（A 段另写 vision/、缩略图/、适配/）
    ├── 03_成图/             审核后成品，本技能只读：主图/ 主图3x4/ 白底图/ 细节图/ 细节图3x4/ 模特尺码图/ 模特尺码图3x4/ 规格图/ 水洗标/
    ├── 04_存档/
    └── 05_日志/
```

- 商品根目录只放 `00_`～`05_` 五个目录；同一文件夹内不能既有文件又有文件夹。
- `01_原始资料/` 下恰好 1 个 xlsx（`~$` 锁文件忽略）。
- 目录名以款目录自带的 `00_说明/整理规则.json` 为准：读 `targets[].final_dir`，缺文件或某项时回退 `03_成图/<用途>`。

## 关键规则

**一款一个 Base**：Base 标题 = ERP 款式编码（如 `wt26101392`），Template 名为「抖店上新模板」。本机 `~/.doudian-listing-prep/binding.json` 记录 `template_base`、`bases[款目录名] = {style_code, base_token, base_url}`、`active`（当前款）与 `last_batch`。写操作解析顺序：`--base-token` > 该款 `bases` 条目 > `active` > `last_batch`；旧版单一 `base_token` 只在完全没有分款 Base 的旧安装里兜底，避免写错表。

**单款 / 批量**：提示词含「全部」「所有」「批量」且提到抖店草稿/上传时，串行处理 `scan_next.py` 返回的 `pending[]`（给了父文件夹就只跑该文件夹）；显式给款式编码或款文件夹时只跑那一款；什么都没给时跑 `selected`。批量模式下单款失败不中断整批，最后给逐款汇总。

**多色款**：本 skill 支持颜色×尺码两个规格维度，job v2 按 ERP 实际的（颜色, 尺码）组合生成 SKU（不是完整笛卡尔积），规格图按颜色映射到 `images.spec_by_color`。配饰等没有尺码维度、或维度选项为空的叶子类目会在 `fill_plan.py build` 明确报「类目不支持颜色×尺码规格」，不生成 job；ERP 颜色名先按 `color-alias.json` 一一归一，单色未命中的停下报给用户，由运营在 Base「SKU图片明细」改值后重跑。双色拼接（如 `黑色/杏色`）逐段映射后拼成 `A/B`，类目颜色维度 `allow_custom=true` 且未 `disable_add` 时作为自定义规格值（job `custom_colors`），API 提交时 `value_id=0`；不做模糊拆色；规格图按去掉分隔符后的名字匹配（`规格图/黑色-杏色.jpg` 或 `规格图/黑色／杏色/规格图.jpg`，`规格图/` 允许一层颜色子目录）。

**重跑已上传的款**：单款模式先 `rerun.py --mode check` 只读查状态；已上传时问「全量重跑 / 只重跑 B / 取消」。全量重跑 `rerun.py --mode full` 后重跑 A+B；只重跑 B 用 `rerun.py --mode b` 后直接进 B 段。两者都保留旧 `草稿ID`；B 段发现已有草稿（`draft_status=1/4/2`）时不删不改、直接阻塞：开放平台无公开的草稿删除接口，需在抖店后台自行处理旧草稿并清理 Base 草稿ID/状态后再重跑；正式商品状态不改。未选重跑时同样不删草稿。

**默认扫描与防重**：用户不传款目录时，`scan_next.py` 按 `resources/config/workspace.json` 的 `root`（默认 `D:/ange_doubao_workspace/商品素材库`）扫描；目录名以 `_` 开头的共用目录跳过；含 `01_原始资料/` 或 `03_成图/` 才算款目录。按该款自己的 Base（未建时按标题查找，再不行用旧 `base_token` 只读兜底）判断已处理：`资料状态=已确认` 且 `草稿状态=草稿已保存`，其余按待处理，取目录名排序后的第一个。

**确认与自动衔接**：A 段完成后 Base 发一条通知，只有一个「查看并确认字段」按钮。运营改值即由托管自动化置「已填」；10 秒内无操作，`wait_confirm.py --auto-confirm-after 10` 自动置「已确认」并进入 B 段。自动确认只解锁建草稿，不发布、不删除草稿。

**与生图 skill 的目录联动**：用户传入款目录后，ERP 优先取 `02_图片处理/00_表格/`（生图 skill 复制的副本）；那里没有唯一一份（不存在、空、或多于 1 个 xlsx）就回退 `01_原始资料/`，并说明用了哪份；两处都拿不到才阻塞。成品图取 `03_成图/`；水洗标与材质图只取 `01_原始资料/`。`02_图片处理` 下的识别、候选、加工中间目录不遍历，`01_原始资料/review_cache` 静默忽略。

**取图优先级**：`03_成图/<用途>/` → `02_图片处理/04_加工中间/适配/<用途>/`（仅成图全空时的原图保真适配层；成图一旦有图自动优先成图）→ `02_图片处理/01_识别/识别清单*.json` 指定的 `01_原始资料/` 文件 → 文件名关键词兜底。识别清单兼容图片处理 skill 的 `purposes`（英文用途 id）与本技能旧 `items` 格式；`unknown` 原图明确跳过、不归入主图。材质图只从 `01_原始资料/` 取；`主图3x4`、`细节图3x4`、`模特尺码图3x4` 是派生用途，只从成图取、不回退。

**原图兜底（`03_成图` 全空时）**：还没等到图片处理 skill 出成图时，A 段用宿主多模态模型逐张看缩略图把 `01_原始资料/` 原图分类（`main/white_bg/detail/wash_label/model_size/spec/unknown`），写 `识别清单_<批次>.json` 并复制到 `02_已分类/<用途>/`；再在 `02_图片处理/04_加工中间/适配/` 生成保真副本：主图/白底图/规格图居中裁切 1:1（1200×1200），细节图/模特尺码图等比缩进 620–1290 正方形白底画布（不裁切、居中留白，保证同时过主图 1:1 与商详宽度校验）；水洗标/材质图直接取原图。单色款没有规格图时用主图副本顶替并告警；多色款缺某色不顶替，B 段照常报「规格图缺 <颜色>」；`主图3x4` 等派生用途不从原图造，缺图跳过告警。不改 `01_原始资料/`、不写 `03_成图/`，成图存在时优先成图；适配副本单张 <3MiB（素材中心上限）。

**`03_成图` 九个用途**（规则 2.4）：主图、主图3x4、白底图、细节图、细节图3x4、模特尺码图、模特尺码图3x4、规格图、水洗标。上传范围仍是主图、主图3x4、白底图、细节图、模特尺码图、规格图；`细节图3x4`、`模特尺码图3x4`、`水洗标` 只归档、暂不上传，唯一例外是主图3:4 只有 1 张时各取 1 张补槽位。商详 8 步与主图轮播顺序不变。

**主图 3:4**：成品放在 `03_成图/主图3x4/`，与 `03_成图/主图/` 同名同序。由审核通过的 1:1 主图裁切派生（保持全高、主体居中，超宽等比缩小），成品 3000×4000，上传时可缩到 900×1200。成品只有 1 张时，`plan_media.py` 会从 `细节图3x4/`、`模特尺码图3x4/` 各补 1 张进 `main_3_4`，把页面 3:4 槽位填满。B 段只上传成品，**不点平台「从1:1主图智能裁剪」**；缺图跳过该槽位，跑完一次性汇总缺口，不逐张询问用户。

**回读差异**：一律按 Base 值修正后重读，不拿差异询问用户。库存 `0` 是合法值，不能被当作空值跳过（页面残留的旧库存会被覆盖）。

**通用图**：提示图、售前须知、洗护方式、养护图优先取 `_通用图/`，缺项回退 `resources/shared/`；售后图没有兜底，必须自备 `有运费险.jpg`、`无运费险.jpg`。两边都没有的图记 `skipped` 并写入「图片待补说明」，不拿别的图顶替。

**上传前校验**：主图/白底图/规格图 1:1、主图 3:4 为 3:4（偏差 >1% 判不合规）、商详宽 620–1290 / 高 ≤2000、所有上传图片单张 <3MiB（3×1024×1024 字节，素材中心上限）。`ok=false` 就停下报 `issues`，不硬传。

**商详 8 步**：尺码图 → 主图 → 提示图 → 细节图 → 售后图 → 售前须知 → 洗护方式 → 养护图。

## 依赖

| 依赖 | 用途 | 缺失影响 |
|---|---|---|
| `lark-cli` 已安装并登录 | Base 读写、发送确认通知 | block |
| 飞书 Base 可访问 | 该款 Base 的字段与商品记录 | warning（首次运行会自动建模板与该款 Base；已绑定 Base 暂时不可访问也按 warning 提示，不阻塞启动） |
| `openpyxl` | 读 ERP xlsx | block |
| `Pillow` | 看图、缩放副本、原图缩略图/适配、比例校验 | warning（可能超时/校验失效；分类缩略图退回原图，原图适配缺失直接报错） |
| `doudian-open-cli` 已安装并配置凭据 | B 段调用开放平台 API 建草稿 | block（未安装）/ warning（未配置或过期，按「首次配置开放平台凭据」填写） |
| 豆包 OCR | 水洗标识别 | warning（只能用 ERP 面料成分） |
| 网络 | 访问抖店域名 | warning |

自检由 `scripts/prep/cli/check_env.py` 完成；宿主能力探测不到时输出 `unknown`，不假装检查过。

## 测试

```bash
# A 段
cd scripts/prep && python -m pytest tests

# B 段（Windows 需 UTF-8 模式）
cd scripts/draft && PYTHONUTF8=1 python -m pytest .
```

## 数据与安全边界

1. 客户原始资料只留在本机；唯一例外是看图、水洗标 OCR 时把图片发给豆包模型。
2. 飞书 Base 只存结构化字段、本地相对路径与 sha256，不存图片原件。
3. 抖店开放平台凭据（`app_key` / `app_secret` / `access_token`）由客户本人在本机配置向导页面填写，只保存在本机 `doudian-open-cli` 凭据文件，不进入对话、日志、技能文件、Base；技能不接触抖店账号密码、不读 Cookie。
4. 宿主/运行方只在客户本机拉起配置向导（`--detach`）并转达脱敏状态，不索要、不记录三项密钥。
5. 「已确认」只由运营在 Base 勾选，技能永远不勾。
6. 只建草稿（`commit=false`），不发布、不提交审核、不改正式商品；不调用任何草稿删除接口，已有草稿时直接阻塞，由用户在抖店后台处理。

## 版本变更记录

| 版本 | 日期 | 主要变更 |
|---|---|---|
| 1.3.0 | 2026-12-21 | 原图兜底：`03_成图` 全空时自动分类 `01_原始资料` 原图（缩略图 → 宿主多模态看图 → 校验落盘，兼容图片处理 skill 的 `purposes` 识别清单）并生成平台合规的保真适配副本（主图/白底图/规格图居中裁切 1:1，细节图/模特尺码图等比缩进 1:1 白底画布，单色无规格图用主图顶替，多色缺色照常停下），A→B 跑通草稿 |
| 1.2.3 | 2026-12-18 | 新增本机浏览器凭据配置向导（`setup_credentials.py` + `setup_credentials.html` + `配置抖店凭据.bat`）：客户填写 `app_key`/`app_secret`/`access_token` 后由 `doudian-open-cli init --kind generic` 保存并用 `auth status` + `/product/listV2` 验证；错误脱敏、已有凭据二次确认覆盖；`api_draft.py` 鉴权失败（exit_code=3）给出向导提示且不算「未知」；`check_env.py` 兼容 generic 凭据并引导向导；新增客户图文指引 `抖店开放平台凭据获取指引.html` / `.md`（9 步、17 张截图、常见报错与 FAQ）；同步文档口径：已有草稿阻塞不删不改、权限表补 `/shop/getShopCategory`、静态资产标注为离线兼容 |
| 1.2.2 | 2026-12-18 | B 段改为基于官方 CLI `doudian-open-cli` 的 API 上品链路：素材中心逐张上传与 sha256 缓存、job v2 → addV2 payload、尺码表模板、`/product/detail?show_draft=true` 回读比对、Base lark-cli 写回与日志；默认不删除草稿（1.2.3 已移除虚构的草稿删除接口与 `--allow-draft-reset`，已有草稿改为不删不改直接阻塞）；启动自检改查 CLI 与开放平台授权；不调用浏览器 |
| 1.2.1 | 2026-12-15 | 「服装」一级类目下全部 180 个叶子类目（按二级类目分组）与按 cid 生成的字段规则；颜色归一（`color-alias.json` 颜色别名一一映射，类目可省略，双色拼接走自定义规格值）；多色款 job v2 按颜色分组、规格图逐色上传；目录名与 ERP 编码不一致时按 ERP 编码定位 Base；残缺草稿记「阻塞」并保留草稿ID（1.2.3 起已有草稿ID 时 B 段直接阻塞，需人工处理旧草稿并清理 Base 后再重跑） |
| 1.2.0 | 2026-12-09 | 每款一个独立 Base（标题 = 款式编码，模板复制 + 每款校准）；单款默认、说「全部」串行批量；已上传的款询问「全量重跑 / 只重跑 B / 取消」，重跑更新同一份草稿，不重复建；ERP 表格 `00_表格` 没有唯一一份时回退 `01_原始资料`；3:4 主图只有 1 张时从 `细节图3x4`、`模特尺码图3x4` 各补 1 张填槽位 |
| 1.1.1 | 2026-12-06 | 交付包排除 `bash.exe.stackdump`、`~$` 临时文件等非技能文件；确认技能标识为 `doudian-listing`，豆包界面显示的 "Doudian Listing" 是平台格式化展示，不影响调用 |
| 1.1.0 | 2026-12-06 | 默认扫描素材库、跳过已建草稿的款；确认通知只剩一个按钮，10 秒无操作自动确认；库存 0 不再被当作空值跳过；缺图与回读差异不再逐条询问用户 |
| 1.0.1 | 2026-12-06 | 与生图 skill 目录联动：ERP 优先取 `02_图片处理/00_表格/`；取图对齐整理规则 2.4，认全 `03_成图` 九个用途（细节图3x4、模特尺码图3x4、水洗标只归档暂不上传）；通用图 `_通用图/` 优先、技能自带兜底 |
| 0.4.1 | 2026-12-05 | 主图 3:4 改为成品上传，不再点平台智能裁剪；成图目录由 `00_说明/整理规则.json` 的 `targets[].final_dir` 决定；`00_说明` 改为生图 skill 与上品 skill 共用 |
| 0.4 | 2026-12-04 | 新增上传前图片校验 `check_images.py`；商品规格拆成填写/排序/备注三步；修复级联入口与排序重开；全链路实测 19 分 04 秒 |
| 0.3.13 | 2026-12-04 | A/B 两段合并为单技能；只保留一次确认；新增启动自检；取消「待补录」独立阶段；Base 侧改为一个视图 + 两条自动化 |
| 0.3.12 | 2026-12-03 | 保存前清场：`still_filled` 必须为空；第十轮实测 |
| 0.3.11 | 2026-12-03 | 保存即取草稿 ID |
| 0.3.10 及更早 | 2026-12-03 | 计时跑与早期实跑迭代 |

详细记录：`references/draft/changelog-1.3.0.md`（含 1.3.0）；更早见 `references/draft/changelog-1.2.3.md`（含 1.2.3）；`references/draft/changelog-1.2.2.md`（含 1.2.2）；`references/draft/changelog-1.2.1.md`（含 1.2.1）；更早见 `references/draft/changelog-1.2.0.md`（含 1.2.0、1.1.1、1.1.0、1.0.1、0.4.1、0.4、0.3.13）。
