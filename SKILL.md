---
name: doudian-listing
description: 抖店上新全链路：接收款目录（ERP 表 + 商品图 + 水洗标），整理进飞书 Base、补默认值、生成标题与图序，运营在 Base 确认视图里核对改值后自动建抖店草稿。只建草稿不发布，绝不删除草稿。
---

# 抖店上新（A 段准备 + B 段建草稿）

版本：1.2.1。本技能由原 `doudian-listing-prep`（A 段）与 `doudian-draft-lab`（B 段）合并，**统一发版**。目录内 `scripts/prep/` 与 `references/prep/` 是 A 段，`scripts/draft/` 与 `references/draft/` 是 B 段，`resources/` 共用。

**每款商品一个多维表格**：Base 标题 = ERP 款式编码（如 `wt26101392`），只装这一款的资料、SKU 与流水。模板 Base「抖店上新模板」只含结构；每款第一次处理时从模板复制出它自己的 Base，再校准。

## 第 0 步：依赖自检（每次启动必做）

```bash
python scripts/prep/cli/check_env.py
```

输出 `{ok, blocks, warnings, checks}`。`blocks` 非空就停下，把原因告诉用户、等修好再跑；`warnings` 转告即可。

检查项：

| 项 | 检查方式 | 失败处理 |
|---|---|---|
| lark-cli 已安装 | `lark-cli --version` | block：引导安装 |
| lark-cli 已登录 | `lark-cli auth status` | block：引导 `lark-cli auth login` |
| Base 可访问 | 任一商品 Base 或模板 Base 能读一次商品表 | warning：首次运行会自动建模板和该款 Base |
| Pillow | `import PIL` | warning：看图直接用原片，可能超时 |
| Playwright MCP | 宿主能力探测 | block：B 段无法上传，提示在 Claude Code 里启用 playwright |
| 豆包 OCR 技能 | 宿主能力探测 | warning：水洗标只能靠 ERP 面料成分 |
| 网络 | 访问抖店域名 | warning |

宿主能力（MCP/技能）脚本无法直接探测时，输出 `unknown` 并提示用户在首次执行时确认；不要假装检查过。

## 入口：先判定单款还是批量

| 用户提示词 | 模式 | 范围 |
|---|---|---|
| 含「全部」「所有」「批量」且提到抖店草稿/上传 | 批量 | 给了父文件夹就跑该文件夹下的款，否则跑素材库根目录；只跑未完成的款 |
| 给了款式编码或款文件夹路径 | 单款 | 只跑这一款；已上传的先问重跑方式（见「重跑已上传的款」） |
| 什么都没给 | 单款 | `scan_next.py` 的 `selected` |

批量模式一次只说一句话即可，例如「把商品素材库里全部商品上传到抖店草稿」。**串行处理**：浏览器只有一份登录态，不并发。

### 单款（默认）

**用户没给路径**：

```bash
python scripts/prep/cli/scan_next.py
```

它按 `resources/config/workspace.json` 的 `root`（默认 `D:/ange_doubao_workspace/商品素材库`）扫描款目录，用各款自己的 Base（或旧 Base 只读兜底）判断已处理（`资料状态=已确认` 且 `草稿状态=草稿已保存`），返回 `selected`：

- `selected` 非空：用它的 `path` 作为 `F` 直接开跑，**不要反问用户处理哪一款**。
- `selected` 为 null：说明全部款都已处理，报出 `total` / `done` 后停下，不要自己挑一款重跑。
- `warnings` 原样转告（没有建过 Base 的款会按未处理继续，仍取第一个）。

**用户显式给了款文件夹**（如 `D:/ange_doubao_workspace/商品素材库/wt26101392`）：直接用该路径作为 `F`，跳过扫描。

**用户只给了款式编码**：若 `<root>/<编码>` 是款目录就用它；否则在 `scan_next.py` 的 `pending` 里找 `style_code` 等于该编码的项；都找不到就报错，请用户给款文件夹路径。

### 批量

```bash
python scripts/prep/cli/scan_next.py            # 给了父文件夹就加 --root <父文件夹>
```

取返回的 `pending[]`，按顺序串行处理每一项（`path` 是该款目录，`style_code` 先用目录名，`validate_folder` 后再以 ERP 编码为准）：

1. `validate_folder --folder <path>`：阻塞则记该款失败，继续下一款。
2. `bootstrap.py --style-code <ERP 款式编码> --folder <path>`：建/复用该款的独立 Base。
3. 跑完整 A 段，再 `wait_confirm --auto-confirm-after 10`，再跑 B 段。
4. 记下该款结果：款式编码、成功/失败、草稿ID、Base 链接、失败原因。

边界：

- `pending` 为空：报 `total` / `done`，结束。
- `pending` 里出现重复的目录名：直接报错，让用户分开跑（本机绑定按目录名索引，同名会串数据）。
- 单款失败不中断整批；全局问题（lark-cli 未装/未登录、缺依赖、Playwright 不可用、模板 Base 不可建）立即停整批。
- 批量「全部」不弹重跑询问：已完成的款在 `scan_next` 阶段就被排除了。要重跑就单独指定那一款。
- 每款完成发一条简短进度；整批结束给汇总表，不逐字段罗列。

### 重跑已上传的款

单款模式在 `validate_folder` 之后，先只读查该款是否已上传：

```bash
python scripts/prep/cli/rerun.py --folder F --style-code <ERP 款式编码> --mode check
```

返回 `{found, source, product_rid, style_code, 资料状态, 草稿状态, 草稿ID, uploaded}`。`source=legacy` 表示只找到 1.1.1 旧 Base 里的记录。

`uploaded=true` 时**不报错、不跳过**，先问用户三选一：

| 选项 | 做法 |
|---|---|
| 全量重跑 | `source=product` 时先 `rerun.py --mode full`，再重跑 A 段（含识别、字段、图序、标题、确认）→ B 段更新已有草稿 |
| 只重跑 B | `rerun.py --mode b` → 直接用 Base 现有已确认数据更新抖店草稿。**仅 `source=product` 时提供**；只在旧 Base 完成过的不提供（数据不在新表的已确认结构里） |
| 取消 | 什么都不做 |

- 全量重跑保留 `草稿ID`，B 段据此打开同一份草稿更新，不新建重复草稿。
- 只在旧 Base 完成过的款（`source=legacy`）：**不跑** `rerun --mode full`（新表本来就是空的，没有状态可复位）。`bootstrap --style-code/--folder` 新建该款独立 Base 后正常跑 A 段；`ingest_erp` 建出商品行后，把旧记录的 `草稿ID`/`草稿URL` 写进该行，再继续 A 段与 B 段。
- 重跑复位只清状态（`收集完成`/`已确认`/`草稿状态`），不删字段行、流水或 Base。

`F` 的目录约定见下。所有脚本在本 Skill 根目录下运行；A 段脚本在 `scripts/prep/cli/`，B 段脚本在 `scripts/draft/`。每个脚本向 stdout 输出一行 JSON；非 0 退出时原因在 stderr，照原因告诉用户，不要自己绕过。

款目录结构（一个文件夹 = 一个款，目录名 = 款式编码）：

```
商品素材库/
├── _通用图/                     店级通用图，用户维护，不逐款复制
│   ├── 提示图/ 提示图_每款.jpg
│   ├── 售后图/ 有运费险.jpg、无运费险.jpg
│   ├── 售前须知/ 2.售前须知.jpg
│   ├── 洗护方式/ 3.洗护方式.jpg
│   └── 养护图/ 首页 + 羊毛/皮草/真皮（羽绒/丝绸/PU 待补）
└── <款式编码>/                  例：wt26101392
    ├── 00_说明/
    ├── 01_原始资料/             用户唯一要放的目录：ERP 表格 + 全部原图，平铺
    ├── 02_图片处理/
    │   ├── 00_表格/             生图 skill 复制的 ERP 表格，A 段优先从这里读
    │   ├── 01_识别/             A 段写：识别清单_<批次>.json、media-plan.json
    │   ├── 02_已分类/           图片处理 skill 写
    │   ├── 03_待审核/
    │   ├── 04_加工中间/         A 段写：vision/ 缩放副本
    │   └── 05_审核记录/
    ├── 03_成图/                 审核后成图：主图/ 主图3x4/ 白底图/ 细节图/ 细节图3x4/ 模特尺码图/ 模特尺码图3x4/ 规格图/ 水洗标/
    ├── 04_存档/
    └── 05_日志/
```

- **成图目录名以款目录自带的 `00_说明/整理规则.json` 为准**：读 `targets[].final_dir`（如 `03_成图/主图3x4`），与生图 skill 共用同一份模板；缺该文件或某项时回退 `03_成图/<用途>`。改目录名只改模板，不改代码。
- **取图优先级**：`03_成图/<用途>/` 优先；缺的用途按 `02_图片处理/01_识别/识别清单*.json` 回退到 `01_原始资料/`，再按文件名关键词兜底。材质图只从 `01_原始资料/` 取；`主图3x4`、`细节图3x4`、`模特尺码图3x4` 是派生用途，只从成图取、不回退。
- **`03_成图` 九个用途**：主图、主图3x4、白底图、细节图、细节图3x4、模特尺码图、模特尺码图3x4、规格图、水洗标。其中 `细节图3x4`、`模特尺码图3x4`、`水洗标` 按整理规则**只归档、暂不上传**（唯一例外：`主图3x4` 只有 1 张时各补 1 张进 3:4 主图，见 B 段）；商详 8 步顺序与主图轮播顺序不变，细节图仍用 `细节图/`，尺码图仍用 `模特尺码图/尺码图.jpg`。
- **规格图按颜色匹配**：文件名等于颜色名或以颜色名开头（`规格图/蓝色-正面.jpg`）。双色拼接颜色名含 `/`，文件名/目录名不能带 `/`：按去掉分隔符后的名字匹配（`规格图/黑色-杏色.jpg`，或颜色目录 `规格图/黑色／杏色/规格图.jpg`；`规格图/` 允许一层颜色子目录，其余成图目录仍只读一层）。
- **ERP**：优先取 `02_图片处理/00_表格/`（生图 skill 复制过来的那一份）；那里没有唯一一份（目录不存在、空目录、或不止 1 个 xlsx）就去 `01_原始资料/` 找；多份时 `warnings` 会说明改用了哪份。两处都拿不到恰好 1 个 xlsx 才阻塞。
- **与生图 skill 联动**：用户发来款目录路径后，ERP 先看 `02_图片处理/00_表格/`，没有唯一一份再回退 `01_原始资料/`；成品图去 `03_成图/`，水洗标和材质图去 `01_原始资料/`。`02_图片处理` 下的识别、候选、加工中间目录不遍历，`01_原始资料/review_cache` 静默忽略。
- **旧结构兼容**：没有 `01_原始资料/` 时按根目录 `主图/`、`白底图/` 等旧结构读取，并在 warnings 里提示。

## 数据与安全边界（须告知用户）

1. 客户原始资料（图片、ERP 表）**只留在本机**，唯一例外：看图、水洗标 OCR 时会把图片发给豆包的模型服务识别。原件不上传飞书，也不上传任何云盘。
2. 飞书 Base 只存结构化数据、文件的本地相对路径和 sha256；图片顺序写在本地 `F/02_图片处理/01_识别/media-plan.json`。
3. 只建草稿不发布；抖店由用户自己登录，本 Skill 不接触任何密码。
4. 「已确认」默认只由运营在 Base 勾选；只有显式传 `--auto-confirm-after` 时，技能才会在超时无人操作后自动确认（仅用于解锁建草稿，不发布）。

## 进度汇报（硬规则）

每完成一步就发一条简短消息（步骤名 + 关键结果），出错、重试、修改/覆盖、阻塞等待都要及时说清。汇报只写事实和状态，不重复已报过的内容。**最终核对交给 Base 确认视图，不在对话里逐条罗列字段。**

## A 段：资料准备

### 类目资产维护（新增品类或平台更新类目后）

```bash
python scripts/prep/cli/sync_category_assets.py --sync --source <docs/抖店字段/template> --out references/draft/categories --list resources/config/common-categories.json
python scripts/prep/cli/gen_field_rules.py --categories references/draft/categories --out references/prep/field-rules --klass resources/config/attribute-klass.json
```

- `sync_category_assets.py` 的 `--build-list` 按二级类目分组生成「服装」一级类目下全部 180 个叶子的清单（女装 39、男装 33、童装 36、内衣裤袜 18、运动户外服装 22、特殊服装 5、服装配饰 12、儿童配饰 15）；`--audit --out references/draft/category-capabilities.json` 检查颜色/尺码维度是否缺失。
- `gen_field_rules.py` 按 category_id 生成；已存在的叶子名手工规则优先，不覆盖。

### 断点续跑（每次启动先做）

1. `python scripts/prep/cli/validate_folder.py --folder F` —— 有阻塞项（非 0 退出）就把 `blocks` 原样告诉用户，停下等修好；`warnings` 转告即可。返回里的 `style_code` 就是 ERP 款式编码（下称 `style_code`），Base 用它命名。
2. `python scripts/prep/cli/bootstrap.py --style-code <style_code> --folder F` —— 建/复用该款独立 Base 并校准。之后本款所有 A/B 脚本自动用这个 Base，不用再传 token。同名表会直接接管；新建表前如判断可能已有同款表（旧安装或查不到标题），`warnings` 会提示先到飞书搜款式编码确认，原始告警转告用户。**技能不删、不改、不迁移旧表。**
3. `python scripts/prep/cli/batch_status.py --batch-no <style_code>`，按 `next_step` 续跑；商品 record_id（下称 `R`）取自 `products[].record_id`。

| next_step | 从哪步继续 |
|---|---|
| `validate_folder` | 第 1 步 |
| `run_vision` | 第 4 步（类目 / OCR / 看图），然后 5–8 |
| `mark_collected` | 第 8 步 |
| `wait_confirm` | 告诉用户去 Base 商品确认视图核对（见「确认与自动衔接」） |
| `done` | 已确认，直接进入 B 段 |

### 处理步骤

1. **初始化 Base**：断点续跑第 2 步已建/复用该款 Base。用户明确给了 Base ID 才加 `--base-token <Base ID>`；不要用别的款的 Base。
2. **读 ERP**：`python scripts/prep/cli/ingest_erp.py --folder F`。按 SKU 行写「SKU图片明细」；材质 ERP 优先，水洗标 OCR 只做交叉核对。记下 `R`。
3. **登记素材**：`python scripts/prep/cli/register_assets.py --product R --folder F`（只登记路径与 sha256）。
4. **识别**（顺序固定）：
   a. 生成上传副本：`python scripts/prep/cli/make_vision_proxy.py --folder F`，输出 `category` / `washlabel` / `vision` 三组副本绝对路径，下面一律传副本，不传原片。
   b. **类目**（`needs_vision` 为 true 时）：看副本 `category` 第一张，提示词 `references/prep/category-vision-prompt.md`，回复存文件后 `python scripts/prep/cli/apply_vision.py --product R --category-vision <文件>`。
   c. **水洗标 OCR**：调用豆包技能 **"图片OCR验证"**，指令照 `references/prep/washlabel-prompt.md`，每次只传一张，最多试 2 张；回复存文件后 `python scripts/prep/cli/apply_ocr.py --product R --washlabel <文件>`。
   d. **看图**：看副本 `vision`（≤5 张，逐张 Read），提示词 `references/prep/vision-prompt.md`，回复存文件后 `python scripts/prep/cli/apply_vision.py --product R --vision <文件>`。
5. **默认值**：`python scripts/prep/cli/apply_defaults.py --product R`。品牌、厚度（常规款）、适用年龄、适用季节、包邮（默认「包邮」）直接填；不填流行元素/加大码/下摆/含填充物。
6. **弹力**：`python scripts/prep/cli/derive_stretch.py --product R`。
7. **颜色归一**：`python scripts/prep/cli/normalize_colors.py --product R`（类目 cid 默认从商品「类目」字段行读取，也可用 `--category <cid>` 显式指定）。ERP 颜色名按 `resources/config/color-alias.json` 一一映射到类目标准色（米白→米白色）；单色不做模糊匹配、不自动新建自定义颜色。**双色拼接**（`黑色/杏色`、`海军蓝／象牙白`）逐段映射后拼成 `A/B`：命中类目选项直接用；未命中但类目颜色维度 `allow_custom=true` 且 `disable_add=false` 时作为自定义色放行（返回 `custom[]`，B 段会新建该规格值）；`disable_add=true` 的类目仍进 `pending`。可先加 `--dry-run` 只看计划。有 `pending`（未命中/缺编码/缺颜色）或写回 `failed` 时脚本非 0 退出：**停下把清单报给用户，在 Base「SKU图片明细」改原值后重跑**，不要带着未归一颜色继续，也不要让自动确认放行。
8. **图序与白底图**：`python scripts/prep/cli/plan_media.py --product R --folder F`。商详固定 8 步：尺码图 → 主图 → 提示图 → 细节图 → 售后图 → 2.售前须知 → 3.洗护方式 → 养护图。图序写到 `02_图片处理/01_识别/media-plan.json`；通用图只记路径，从 `商品素材库/_通用图/` 取。
9. **标题**：`python scripts/prep/cli/generate_title.py --product R`。
10. **标记收集完成**：`python scripts/prep/cli/batch_status.py --batch-no <style_code> --mark-collected`。

### 阻塞与跳过

- `validate_folder` 的阻塞项：停下，不做半截处理。
- 缺细节图 / 模特尺码图 / 白底图：跳过并回写缺口，继续。
- 类目定不下、OCR 失败、看图低置信度：进"待确认"或"缺失"，交给运营在确认视图处理。
- 任何脚本非 0 退出：把 stderr 告诉用户，不要改 Base 数据绕过。

## 确认与自动衔接 B 段

A 段第 10 步完成后，资料状态置为 `待确认`，Base 托管自动化发一条**商品确认通知**（A 段唯一的通知）：

- 通知里只有一个按钮「查看并确认字段」，打开「商品确认视图」（本款全部字段，按款分组，缺失/待确认排在前面）。
- 用户在视图里改「值」，自动化「字段改值自动已填」会立刻把该行状态改为 `已填`；不需要去别的表改，也不需要再点任何确认按钮。
- **10 秒内没人处理，A 段自动把该款置「已确认」并进入 B 段**，尽量减少人工介入。

A 段随后轮询，**不需要用户再发任何提示词**：

```bash
python scripts/prep/cli/wait_confirm.py --batch-no <style_code> --auto-confirm-after 10
```

- 返回 `{next_step, waited_seconds, auto_confirmed, timeout}`。
- `auto_confirmed=true` 表示无人操作、由脚本自动确认；汇报时要说明这一点。
- `next_step=wait_confirm` 就再调一次；`next_step=done` 立即进入 B 段。
- 缺项不再是独立阶段：有缺失/待确认字段时同样停在这里，运营在同一个视图里一次处理完。
- 自动确认只解锁建草稿：不发布、不删除草稿、不改正式商品。草稿仍需用户在抖店自己发布。

进入 B 段前先发一句：「资料已确认，开始建草稿。」然后直接执行下面的 B 段流程，不要让用户再调用任何技能。

## B 段：建草稿

只建草稿，**绝不发布、绝不删除草稿、不改正式商品/ERP**。详细规则读 `references/draft/`：

- 图序与素材编排：`references/draft/media-layout.md`
- 页面控件与填写：`references/draft/browser-draft.md`、`references/draft/doudian-controls.md`
- 草稿策略与边界：`references/draft/draft-policy.md`
- 豆包/Playwright 用法：`references/draft/doubao-playwright.md`

### 取图

- 图序读 `F/02_图片处理/01_识别/media-plan.json`，`path` 一律相对款目录。
- **主图3:4**：取 `03_成图/主图3x4/` 的 3:4 成品，与 `03_成图/主图/` 文件名一一对应；缺图就跳过该槽位并告警。**不点平台「从 1:1 主图智能裁剪」。** `media-plan.json` 的 `main_3_4` 已按规则补好：成品只有 1 张时，已从 `细节图3x4/`、`模特尺码图3x4/` 各补 1 张填槽位，直接按该列表上传。
- **只归档、暂不上传**：`03_成图/细节图3x4/`、`模特尺码图3x4/`、`水洗标/` 按整理规则 2.4 暂不进 B 段上传；唯一例外是上一条的 3:4 主图补位。商详细节图仍取 `细节图/`，尺码图仍取 `模特尺码图/尺码图.jpg`。
- 本款图在 `03_成图/`；通用图按款属性从 `商品素材库/_通用图/` 现取：
  - 售后图：款字段「包邮」= 包邮 → `有运费险.jpg`，不包邮 → `无运费险.jpg`
  - 养护图：面料命中 `resources/config/care-map.json` → 首页 + 对应材质图
  - 本款 `03_成图/<同名目录>/` 有同名图时优先用本款的（本地覆盖）
- **通用图优先取 `_通用图/`，缺了回退技能自带**：`商品素材库/_通用图/` 是店级图库；提示图、售前须知、洗护方式、养护图某项缺图时，用技能自带 `resources/shared/` 里的同名图兜底（技能始终保留这份，不卸载）。两边都没有的，对应商详位跳过并在「图片待补说明」里告警，不拿别的图顶替；售后图没有兜底，必须在 `_通用图/售后图/` 放 `有运费险.jpg`、`无运费险.jpg`。
- 解析结果写 `F/05_日志/<批次>.json`（源路径、hash、命中规则）。

### 取数（该款 Base）

- 先定位该款 Base：`python scripts/draft/resolve_base.py --style-code <style_code> --folder F`，用返回的 `base_token`。
- `base_input.load_confirmed(...)`：正常跑法不变；重跑（用户选了全量重跑或只重跑 B）用 `allow_rerun=True`，允许读取「草稿已保存」的款，并在输出里带上 `draft_id`。
- 重跑进入填充用 `base_writeback.begin_update`（允许已有草稿ID，只置「填充中」）；`草稿状态=未知` 仍然拒绝，只读恢复。

### 重跑时更新已有草稿

用户选了重跑时，B 段按顺序定位草稿，**不新建重复草稿**：

1. 单款 JSON 的 `draft_id` 有值 → 直接打开 `https://fxg.jinritemai.com/ffa/g/create?product_id=<draft_id>&entrance=draft`。
2. 没有 `draft_id` → 在草稿箱按商品标题搜索，并用商家编码辅助确认：恰好 1 条就用它的 `product_id` 打开；多条就停下，把候选列给用户；0 条才按正常 B 段新建。
3. 打开后先核对草稿ID、店铺、款式键/货号、类目与 Base 一致；不一致立即停，不改任何字段。
4. 图片与现有草稿比对：hash 相同保留不重复上传，不同则替换该槽位；计划里没有而页面上多出的删掉，计划里有而页面缺的补传。
5. 仍只点一次「保存草稿」，保存后重开同一 `product_id` 独立回读，再写回 Base（`草稿状态=草稿已保存`、`草稿ID` 不变）。

### 执行顺序

1. 用 Playwright 打开抖店商品创建页（用户自己登录，不碰密码）；重跑按上节用 `draft_id` 打开已有草稿。
2. 生成 job 并校验图片：`python scripts/draft/fill_plan.py build --style <load_confirmed 单款 JSON> --category <类目字典> --images <JSON> --output <job.json>`。`--images` 至少含 `main`、`main_3_4`、`detail`，路径取自 `media-plan.json` 的同名键并转绝对路径；多色款再加 `spec_by_color`（颜色 → 规格图路径）。job 为 **v2**：含 `colors`、`color_groups`、`color_group_map`、`spec_dims`、`skus[].color`、`custom_colors`，按颜色分组排序；旧版 job 一律重新 build，`render` 会拒绝。双色拼接等自定义颜色（不在类目标准选项、含 `/`、类目允许新增规格值）进入 `custom_colors`，由 `doudian_fill.js` 在颜色级联里点「新建」输入；`disable_add=true` 的类目仍报缺色 gap。类目没有颜色×尺码两个维度（如配饰无尺码款）时 `build` 直接报错。再跑 `python scripts/draft/check_images.py --job <job.json>`，`ok` 必须为 true —— 主图/白底图/规格图必须 1:1，主图3:4 必须 3:4，商详宽 620–1290、高 ≤2000、单张 <5MB；规格图缺某色会报「规格图缺 <颜色>」。不为 true 就停下，把 `issues` 报给用户，不要上传不合规的图。
3. 按 `media-plan.json` 上传主图、主图3:4、白底图、商详图、规格图。主图3:4 按 `main_3_4` 列表上传（成品，可能含补位的 1 张 `细节图3x4`、1 张 `模特尺码图3x4`），**不点平台「从 1:1 主图智能裁剪」**；缺图跳过该槽位并告警。规格图按 `spec_by_color` **逐色上传**，一色一张；缺某色先停下报缺口，不拿别的颜色顶替。多色款商详第 2 步仍为「组合图 + 每色主图」，顺序以 `media-plan.json` 的 `main`/`detail` 为准。**缺几张就跳过几张，不要逐张询问用户「要不要补」**；全部传完一次性汇总缺口（如「主图 3 张、3:4 成品 1 张，缺 2 张槽位」），继续往下走。
4. 批量填写字段：`python scripts/draft/fill_plan.py render --job <job.json> --mode fill ...`，用 `browser_run_code_unsafe` 执行生成的 JS。
5. 对比回读，**按 Base 值修正差异，不询问用户**：0 是合法库存（不能被当作空值跳过），页面预填的库存、别名写法、顺序不同都算差异，直接重填再回读；页面回读与 Base 一致才算通过。只有 Base 本身没有可依据的值时才报告。
6. **保存前清场**：`render --mode clear`，`still_filled` 必须为空，否则停下报告。
7. 保存：`scripts/draft/save_draft.js`；保存后从草稿箱重开，独立回读核对。
8. 结果写 Base 与 `F/05_日志/`。终态按 `scripts/draft/base_writeback.py` 的 `finish_result` 判定：**无失败字段且比对「无差异」才写「草稿已保存」**；有失败字段或仍有差异则写「阻塞」，保留草稿ID，并把失败字段与差异写进「阻塞原因」。批量扫描只跳过「草稿已保存」的款，「阻塞」的款下次会再次处理，并在同一草稿上继续。

### B 段边界

- 只建草稿，不发布、不删除草稿、不改正式商品。
- 白底图、主图3:4 均为成品（生图 skill 或客户提供），只上传，不点页面内 AI 修图、不点智能裁剪。
- 不调用也不依赖平台 AI/分类器/模型服务。
- 保存失败按 `save_draft.js` 的失败识别处理，最多重试 2 次，仍失败就报告。
