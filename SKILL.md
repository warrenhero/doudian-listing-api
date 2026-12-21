---
name: doudian-listing-api
description: 抖店上新全链路：接收款目录（ERP 表 + 商品图 + 水洗标），整理进飞书 Base、补默认值、生成标题与图序，运营在 Base 确认视图里核对改值后自动建抖店草稿。只建草稿不发布，绝不删除草稿。
---

# 抖店上新（A 段准备 + B 段建草稿）

版本：1.3.0。本技能由原 `doudian-listing-prep`（A 段）与 `doudian-draft-lab`（B 段）合并，**统一发版**。目录内 `scripts/prep/` 与 `references/prep/` 是 A 段，`scripts/draft/` 与 `references/draft/` 是 B 段，`resources/` 共用。B 段默认走官方 CLI `doudian-open-cli` 的 API 上品链路。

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
| Base 可访问 | 任一商品 Base 或模板 Base 能读一次商品表 | warning：首次运行会自动建模板和该款 Base；已绑定 Base 暂时不可访问也仅警告，不阻塞启动 |
| Pillow | `import PIL` | warning：看图直接用原片，可能超时 |
| `doudian-open-cli` | `doudian-open-cli --version` | block：A/B 段 API 无法执行，引导安装 `@bytedance/doudian-open-cli` |
| 抖店开放平台凭据 | `doudian-open-cli auth status` | warning：A 段实时类目/字段规则与 B 段建草稿均依赖，按下方「首次配置开放平台凭据」引导客户在本机页面填写 |
| 豆包 OCR 技能 | 宿主能力探测 | warning：水洗标只能靠 ERP 面料成分 |
| 网络 | 访问抖店域名 | warning |

宿主能力（MCP/技能）脚本无法直接探测时，输出 `unknown` 并提示用户在首次执行时确认；不要假装检查过。

## 首次配置开放平台凭据（客户本机）

A 段实时读取类目树/类目属性/商品更新规则与 B 段建草稿，都需要客户本机的 `doudian-open-cli` 配置开放平台自用型应用凭据（`app_key` / `app_secret` / `access_token`）。`check_env.py` 提示「抖店开放平台凭据未配置或已过期」或 A/B 段报鉴权失败（exit_code=3）时：

1. 运行 `python scripts/draft/setup_credentials.py --detach`，会在客户本机浏览器自动打开「抖店开放平台凭据配置」页面并立即返回。**返回 JSON 里的 `url` 含一次性令牌，不要转发到对话。**
2. 告诉客户：在刚打开的浏览器页面填写 App Key、App Secret、Access Token，点「保存并验证」，看到成功提示后关闭页面。**客户问凭据从哪里获取时，把技能根目录的《抖店开放平台凭据获取指引.html》（可离线打开 / 打印；同内容 Markdown 为 `抖店开放平台凭据获取指引.md`）发给客户照着做**：App Key / App Secret 在开放平台「应用概览 → 证书信息」，Access Token 在「常用工具 → API调试工具 → `/token/create`」获取；开发者认证、创建应用、店铺授权只能客户本人用店铺管理员账号操作。**不要让客户把三项密钥发到对话、截图或 Base。**
3. 浏览器没弹出：让客户双击技能根目录的 `配置抖店凭据.bat`（macOS 运行 `python3 scripts/draft/setup_credentials.py`），同样会打开配置页面。
4. 客户说填好后：运行 `python scripts/draft/setup_credentials.py --status` 或重跑 `check_env.py`；`authenticated=true` 就继续。
5. 页面/脚本失败时原样转告错误信息（脚本已把密钥替换为 `***`），让客户核对后重试；本机已有凭据时页面会二次确认，确认后先退出旧凭据再保存新凭据。
6. Access Token 过期或更换应用：重复以上流程，点页面上的「重新填写凭据」即可。

安全说明：配置页面只监听 `127.0.0.1` 随机端口并校验一次性随机令牌与 Host；三项密钥只由页面提交给本机脚本并转交 `doudian-open-cli init --kind generic` 保存，不进入对话、日志、技能文件、Base；脚本结束即退出。

## 入口：先判定单款还是批量

| 用户提示词 | 模式 | 范围 |
|---|---|---|
| 含「全部」「所有」「批量」且提到抖店草稿/上传 | 批量 | 给了父文件夹就跑该文件夹下的款，否则跑素材库根目录；只跑未完成的款 |
| 给了款式编码或款文件夹路径 | 单款 | 只跑这一款；已上传的先问重跑方式（见「重跑已上传的款」） |
| 什么都没给 | 单款 | `scan_next.py` 的 `selected` |

批量模式一次只说一句话即可，例如「把商品素材库里全部商品上传到抖店草稿」。**串行处理**：抖店开放平台授权和素材审核状态全店共用一份，不并发。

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
- 单款失败不中断整批；全局问题（lark-cli 未装/未登录、缺依赖、`doudian-open-cli` 未装/未配置凭据、模板 Base 不可建）立即停整批；凭据问题先按「首次配置开放平台凭据」引导客户填写。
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
| 全量重跑 | `source=product` 时先 `rerun.py --mode full`，再重跑 A 段（含识别、字段、图序、标题、确认）→ B 段（重跑保留旧 `草稿ID`；若已有草稿直接阻塞，不删旧草稿，需人工处理后清理 Base 再重跑） |
| 只重跑 B | `rerun.py --mode b` → 直接用 Base 现有已确认数据重建抖店草稿。**仅 `source=product` 时提供**；只在旧 Base 完成过的不提供（数据不在新表的已确认结构里） |
| 取消 | 什么都不做 |

- 重跑会保留 `草稿ID`；B 段发现已有草稿（`draft_status=1/4/2`）时**不删不改、直接阻塞**：开放平台无公开的草稿删除接口，脚本不会自动清旧草稿。需用户在抖店后台自行处理旧草稿（并清理 Base 草稿ID/状态）后再重跑；正式商品状态不改。
- 未选重跑但 Base 是「阻塞」且已有 `草稿ID` 时，B 段同样只读检查后阻塞，不自动删除。
- 只在旧 Base 完成过的款（`source=legacy`）：**不跑** `rerun --mode full`（新表本来就是空的，没有状态可复位）。`bootstrap --style-code/--folder` 新建该款独立 Base 后正常跑 A 段；`ingest_erp` 建出商品行后，把旧记录的 `草稿ID`/`草稿URL` 写进该行，再继续 A 段与 B 段；若旧记录已有 `草稿ID`，B 段同样只读检查后阻塞，需人工在抖店后台处理旧草稿并清理 Base 草稿ID/状态后再重跑。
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
    │   ├── 02_已分类/           图片处理 skill 写（原图兜底分类时 A 段也会写入）
    │   ├── 03_待审核/
    │   ├── 04_加工中间/         A 段写：vision/ 缩放副本、缩略图/ 分类缩略图、适配/ 原图保真适配副本
    │   └── 05_审核记录/
    ├── 03_成图/                 审核后成图：主图/ 主图3x4/ 白底图/ 细节图/ 细节图3x4/ 模特尺码图/ 模特尺码图3x4/ 规格图/ 水洗标/
    ├── 04_存档/
    └── 05_日志/
```

- **成图目录名以款目录自带的 `00_说明/整理规则.json` 为准**：读 `targets[].final_dir`（如 `03_成图/主图3x4`），与生图 skill 共用同一份模板；缺该文件或某项时回退 `03_成图/<用途>`。改目录名只改模板，不改代码。
- **取图优先级**：`03_成图/<用途>/` 优先 → `02_图片处理/04_加工中间/适配/<用途>/`（仅成图全空时的原图保真适配层，成图一旦有图自动优先成图）→ `02_图片处理/01_识别/识别清单*.json` 指定的 `01_原始资料/` → 文件名关键词兜底。识别清单兼容图片处理 skill 的 `purposes`（英文用途 id）与本技能旧 `items` 格式；`unknown` 原图明确跳过、不归入主图。材质图只从 `01_原始资料/` 取；`主图3x4`、`细节图3x4`、`模特尺码图3x4` 是派生用途，只从成图取、不回退。
- **原图兜底规则（`03_成图` 全空时）**：不修改/移动 `01_原始资料/`、不写 `03_成图/`；由宿主多模态模型逐张看缩略图分类，枚举 `main/white_bg/detail/wash_label/model_size/spec/unknown`（对应目录 `主图/白底图/细节图/水洗标/模特尺码图/规格图/未识别`），至少 1 张 `main`。适配副本只写 `02_图片处理/04_加工中间/适配/`：主图/白底图/规格图居中裁切 1:1（1200×1200 JPEG）；细节图/模特尺码图等比缩进 620–1290 的正方形白底画布（不裁切、居中留白，保证同时过 B 段主图 1:1 与商详宽度校验）；水洗标/材质图不走适配，直接从原图取。单色款识别不到规格图时适配层用主图副本顶替并告警；多色款缺某色不顶替，B 段照常报「规格图缺 <颜色>」；`主图3x4` 等派生用途不从原图造，缺图跳过告警。适配副本单张须 <3MiB（素材中心上限）。
- **`03_成图` 九个用途**：主图、主图3x4、白底图、细节图、细节图3x4、模特尺码图、模特尺码图3x4、规格图、水洗标。其中 `细节图3x4`、`模特尺码图3x4`、`水洗标` 按整理规则**只归档、暂不上传**（唯一例外：`主图3x4` 只有 1 张时各补 1 张进 3:4 主图，见 B 段）；商详 8 步顺序与主图轮播顺序不变，细节图仍用 `细节图/`，尺码图仍用 `模特尺码图/尺码图.jpg`。
- **规格图按颜色匹配**：文件名等于颜色名或以颜色名开头（`规格图/蓝色-正面.jpg`）。双色拼接颜色名含 `/`，文件名/目录名不能带 `/`：按去掉分隔符后的名字匹配（`规格图/黑色-杏色.jpg`，或颜色目录 `规格图/黑色／杏色/规格图.jpg`；`规格图/` 允许一层颜色子目录，其余成图目录仍只读一层）。
- **ERP**：优先取 `02_图片处理/00_表格/`（生图 skill 复制过来的那一份）；那里没有唯一一份（目录不存在、空目录、或不止 1 个 xlsx）就去 `01_原始资料/` 找；多份时 `warnings` 会说明改用了哪份。两处都拿不到恰好 1 个 xlsx 才阻塞。
- **与生图 skill 联动**：用户发来款目录路径后，ERP 先看 `02_图片处理/00_表格/`，没有唯一一份再回退 `01_原始资料/`；成品图去 `03_成图/`，水洗标和材质图去 `01_原始资料/`。`02_图片处理` 下的识别、候选、加工中间目录不遍历，`01_原始资料/review_cache` 静默忽略。
- **旧结构兼容**：没有 `01_原始资料/` 时按根目录 `主图/`、`白底图/` 等旧结构读取，并在 warnings 里提示。

## 数据与安全边界（须告知用户）

1. 客户原始资料（图片、ERP 表）**只留在本机**，唯一例外：看图、水洗标 OCR 时会把图片发给豆包的模型服务识别。原件不上传飞书，也不上传任何云盘。
2. 飞书 Base 只存结构化数据、文件的本地相对路径和 sha256；图片顺序写在本地 `F/02_图片处理/01_识别/media-plan.json`。
3. 只建草稿不发布；抖店由用户自己登录，本 Skill 不接触任何账号密码或 Cookie。开放平台凭据由客户本人在本机配置向导页面填写，只保存在本机 CLI 凭据文件，不进入对话、日志、技能文件、Base。
4. 「已确认」默认只由运营在 Base 勾选；只有显式传 `--auto-confirm-after` 时，技能才会在超时无人操作后自动确认（仅用于解锁建草稿，不发布）。

## 进度汇报（硬规则）

每完成一步就发一条简短消息（步骤名 + 关键结果），出错、重试、修改/覆盖、阻塞等待都要及时说清。汇报只写事实和状态，不重复已报过的内容。**最终核对交给 Base 确认视图，不在对话里逐条罗列字段。**

## A 段：资料准备

### 类目与字段规则（实时接口 + 本地缓存）

A 段不依赖静态类目字典（`references/draft/categories/`）、`resources/config/categories_index.json` 或静态 `references/prep/field-rules/`，改为通过 `doudian-open-cli` 实时调用开放平台接口：
- 类目树：`/shop/getShopCategory`（`cid=0` 为一级，逐级按名称匹配路径；完整路径见 `resources/config/category-hints.json`，粗类目按其中的完整路径展开候选）。
- 类目属性：`/product/getCatePropertyV2`（由实时 schema 推导 A 段字段规则；属性 → 控件类型、选项、`diy_type` 可自定义、Klass 映射见 `resources/config/attribute-klass.json`）。
- 商品更新规则：`/product/getProductUpdateRule`（颜色维度选项与 `support_diy` 决定颜色能力；尺码维度供尺码表使用）。

**调用次数与缓存**：缓存默认在 `~/.doudian-listing-prep/cache/`（环境变量 `ANGE_CACHE_DIR` 可改目录），跨脚本调用复用磁盘缓存：
- `category-tree.json`：类目节点子列表与已解析路径，默认 TTL 7 天（`ANGE_TREE_TTL`）。首次解析 `服装 > 女装 > 卫衣` 只需 3 次 `getShopCategory`，同一路径之后 0 次；只按已缓存树反查路径，不为反查额外发请求。
- `category-schema.json` / `category-rules.json`：按叶子 cid 缓存类目属性与更新规则，默认 TTL 24 小时（`ANGE_LIVE_TTL`）；同一类目多次运行只请求 1 次 schema。**B 段复用同一缓存**（`api_draft.py` 通过同一个 `LiveCatalog` 读取类目树、类目属性与更新规则），A→B 或 B→A 对同一类目只请求一次。
- `field-rules/<cid>.json`：由实时 schema 推导的字段规则，供看图提示词读取；每条字段规则按其 cid 生成，随 schema 过期重建。缓存损坏自动忽略并重取。

**鉴权与失败**：调用失败（如 exit_code=3 凭据未配置/过期）时脚本非 0 退出并提示运行 `python scripts/draft/setup_credentials.py` 由客户在本机填写凭据；不要手工编造类目或字段规则绕过。加点新粗类目时只需在 `resources/config/category-hints.json` 增加完整路径列表，无需同步或生成静态资产。

> 旧静态资产维护脚本（`scripts/prep/cli/sync_category_assets.py`、`scripts/prep/cli/gen_field_rules.py` 及 `scripts/prep/tools/build_field_rules.py`）仅保留作离线兼容/历史参考，正常 A 段流程不再需要运行。

### 原图兜底准备（`03_成图` 全空时，在断点续跑第 1 步之前）

用户还没收到图片处理 skill 的成图、`03_成图` 九个用途目录都没有图片时，先完成原图分类与后续适配副本，不阻塞上品：

1. `python scripts/prep/cli/prepare_raw_classify.py --folder F`
   - `final_empty=false`：`03_成图` 已有成品图，跳过本小节，按原流程走。
   - `need_classify=true`：按返回的 `prompt` 读提示词 `references/prep/classify-raw-prompt.md`（把 `{images}` 替换为返回的 `images` 每行一个文件名，`{colors}` 替换为 `colors` 的 JSON 数组），**逐张 Read** `thumbs[].thumb` 后输出分类 JSON，回复存成文件，执行 `python scripts/prep/cli/apply_raw_classify.py --folder F --reply <文件> --batch <batch>`。校验失败按 stderr 修正回复重试，不要绕过校验，也不要只看文件名猜用途。
   - `need_classify=false`：已有覆盖全部原图的可用识别清单（`reused_identify`），直接继续。
2. 正常跑完 A 段 1–7 步；第 7.5 步（仅 `final_empty=true`）执行原图适配，再跑第 8 步 `plan_media.py`。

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
2. **读 ERP**：`python scripts/prep/cli/ingest_erp.py --folder F`。按 SKU 行写「SKU图片明细」；材质 ERP 优先，水洗标 OCR 只做交叉核对。类目候选与字段规则由实时接口 + 本地缓存解析（不读静态类目表）。记下 `R`。
3. **登记素材**：`python scripts/prep/cli/register_assets.py --product R --folder F`（只登记路径与 sha256）。
4. **识别**（顺序固定）：
   a. 生成上传副本：`python scripts/prep/cli/make_vision_proxy.py --folder F`，输出 `category` / `washlabel` / `vision` 三组副本绝对路径，下面一律传副本，不传原片。
   b. **类目**（`needs_vision` 为 true 时）：候选来自实时类目树（`category-hints.json` 中的完整路径展开，经缓存解析 cid）；看副本 `category` 第一张，提示词 `references/prep/category-vision-prompt.md`，回复存文件后 `python scripts/prep/cli/apply_vision.py --product R --category-vision <文件>`。
   c. **水洗标 OCR**：调用豆包技能 **"图片OCR验证"**，指令照 `references/prep/washlabel-prompt.md`，每次只传一张，最多试 2 张；回复存文件后 `python scripts/prep/cli/apply_ocr.py --product R --washlabel <文件>`。
   d. **看图**：字段规则取自实时类目属性推导并缓存到 `~/.doudian-listing-prep/cache/field-rules/<cid>.json`；看副本 `vision`（≤5 张，逐张 Read），提示词 `references/prep/vision-prompt.md`，回复存文件后 `python scripts/prep/cli/apply_vision.py --product R --vision <文件>`。
5. **默认值**：`python scripts/prep/cli/apply_defaults.py --product R`。品牌、厚度（常规款）、适用年龄、适用季节、包邮（默认「包邮」）直接填；不填流行元素/加大码/下摆/含填充物。
6. **弹力**：`python scripts/prep/cli/derive_stretch.py --product R`。
7. **颜色归一**：`python scripts/prep/cli/normalize_colors.py --product R`（类目 cid 默认从商品「类目」字段行读取，也可用 `--category <cid>` 显式指定）。类目颜色能力来自实时 `/product/getProductUpdateRule`（按 cid 缓存 24 小时）。ERP 颜色名按 `resources/config/color-alias.json` 一一映射到类目标准色（米白→米白色）；单色不做模糊匹配、不自动新建自定义颜色。**双色拼接**（`黑色/杏色`、`海军蓝／象牙白`）逐段映射后拼成 `A/B`：命中类目选项直接用；未命中但类目颜色维度 `allow_custom=true` 且 `disable_add=false` 时作为自定义色放行（返回 `custom[]`，B 段会新建该规格值）；`disable_add=true` 的类目仍进 `pending`。可先加 `--dry-run` 只看计划。有 `pending`（未命中/缺编码/缺颜色）或写回 `failed` 时脚本非 0 退出：**停下把清单报给用户，在 Base「SKU图片明细」改原值后重跑**，不要带着未归一颜色继续，也不要让自动确认放行。
7.5 **原图适配**（仅原图兜底即 `final_empty=true` 时）：`python scripts/prep/cli/adapt_raw_images.py --product R --folder F`。在 `02_图片处理/04_加工中间/适配/` 生成合规副本并按 Base 归一颜色对齐规格图文件名；重复运行幂等。`03_成图` 有图时脚本自动跳过。缺识别清单会非 0 退出，先回到「原图兜底准备」完成分类。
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

## B 段：建草稿（API / doudian-open-cli）

只建草稿，**绝不发布、绝不提交审核、不改正式商品/ERP**。默认路径不启动浏览器，通过官方 CLI `doudian-open-cli` 调用开放平台接口完成建草稿。首次使用或凭据过期时先按「首次配置开放平台凭据」让客户在本机页面填写凭据。详细规则读：

- API 链路、权限、payload 映射、改错与耗时：`references/draft/api-draft.md`
- 图序与素材编排：`references/draft/media-layout.md`
- 草稿策略与边界：`references/draft/draft-policy.md`
- 备用浏览器路径（仅 API 不可用时）：`references/draft/browser-draft.md`、`doubao-playwright.md`

### 一键命令

```bash
python scripts/draft/api_draft.py --style-code <款式编码> --folder <款目录> \
  [--base-token T] [--allow-rerun] [--dry-run]
```

脚本内部依次完成：读该款已确认 Base → 实时解析类目树/类目属性/商品更新规则（不读静态类目字典）→ 读 `media-plan.json` 解析绝对图路径 → `fill_plan.build_job` + `check_images` → 实时读品牌/运费 → 上传素材中心 → 创建/复用尺码表模板 → 组装 addV2 payload → 调 `/product/addV2`（`commit=false`）→ 写回 Base 草稿ID → `/product/detail?show_draft=true` 回读比对 → `finish_result` 终态 → 写 `F/05_日志/<款式编码>.json`。不需要再手工调用 `fill_plan.py build` / `render` / `save_draft.js`。

- `--dry-run`：完整构建校验 payload 并调 CLI `addV2 --dry-run` 演练；不上传素材、不写 Base、不建草稿。建议首次或改字段规则后先跑一次。
- 成功输出单行 JSON：`{ok, dry_run, style_key, draft_id, base_state, failed, diffs, seconds, warnings, log_path}`；非 0 退出时把 stderr 原样告诉用户。
- 配置 `resources/config/doudian-api.json`：`mobile` 必填（客服电话，`/product/addV2` 文档必填；留空直接阻塞）；`freight_template_id` 用于不包邮款（包邮固定 `freight_id=0`）。

### 取图

- 图序读 `F/02_图片处理/01_识别/media-plan.json`，`path` 相对款目录；`api_media.resolve_media` 统一解析成绝对路径。
- **主图3:4**：取 `03_成图/主图3x4/` 成品，与 `03_成图/主图/` 同名同序；成品只有 1 张时 `plan_media.py` 已从 `细节图3x4/`、`模特尺码图3x4/` 各补 1 张进 `main_3_4`。
- **只归档、暂不上传**：`03_成图/细节图3x4/`、`模特尺码图3x4/`、`水洗标/`（主图3:4 补位例外）。
- **通用图**：售后图按款字段「包邮」= 包邮→`有运费险.jpg`，不包邮→`无运费险.jpg`（无兜底，缺图阻塞）；提示图/售前须知/洗护方式/养护图优先 `_通用图/`，缺项回退技能自带 `resources/shared/`。
- 规格图按颜色一色一张：读 `spec_by_color`（颜色→路径，可来自 `03_成图/规格图/` 或成图全空时的 `02_图片处理/04_加工中间/适配/规格图/`）；旧 `media-plan.json` 缺该键时从 `03_成图/规格图/` 文件名重建。缺任一所售颜色的规格图 `check_images` 报「规格图缺 <颜色>」并阻塞，不拿别的颜色顶替。
- 解析结果与素材 URL、sha256 写 `F/05_日志/<款式编码>.json`。

### 素材上传与图片约束

- 素材中心流程：`/open/materialToken` → ImageX PUT（`Authorization` / `Content-CRC32` / `Content-Type: application/octet-stream`）→ `/material/uploadImageSync` → 轮询 `/material/queryMaterialDetail` 直到 `audit_status=3` 取 `byte_url`。
- 硬规则：每次只传一张、逐张顺序；任一张待审核超时（默认轮询 15 次 × 2 秒 ≈ 30 秒，pending 可重跑续查）或失败立即停止后续；JPEG/PNG 单张 <3 MiB（素材中心限制）；`material_id` 按字符串传递；本地按 sha256 缓存（`F/02_图片处理/01_识别/material-cache.json`），同内容复用 URL，pending 可续查。
- `check_images` 必须 `ok=true`：主图/白底图/规格图 1:1，主图3:4 3:4（偏差 >1% 不合规），商详宽 620–1290 / 高 ≤2000 / 单张 <3MiB（3×1024×1024 字节，素材中心上限，所有上传图片统一校验）。不合规就停下报告，不硬传。
- 平台数量上限：`pic`≤5、`main_image_three_to_four`≤5、`description`≤50、`pic+description+spec_pic`≤50。

### Base 与重跑

- 读该款 Base 用 `base_input.load_confirmed`：正常跑法自动跳过已保存/填充中/未知的款；重跑（用户选全量重跑或只重跑 B）传 `--allow-rerun`，`填充中/未知` 仍拒绝，只读恢复。
- 已有 `草稿ID` 时脚本先只读 `/product/detail` 看 `draft_status`：
  - `2` 审核中：不删不改，直接阻塞；
  - `1` 未提审 / `4` 驳回：**不删草稿，直接阻塞**；开放平台无公开的草稿删除接口，脚本不调用任何删除接口，需用户在抖店后台处理旧草稿并清理 Base 草稿ID/状态后再重跑；
  - 其他状态（正式商品/已发布）：不改正式商品，直接阻塞。
- `addV2` 成功立即把 `product_id` 写回 Base「草稿ID」防重；若超时、网络/内部错误（exit_code=124/4/5/无）或网关服务超时（exit 1 且 code/sub_code 含 timeout 或 body code=20001）或返回无法识别，Base 记「未知」，只能只读核对草稿箱，禁止盲目重放。鉴权失败（exit_code=3）会阻塞并提示先运行凭据配置向导，不计为未知。
- 终态按 `base_writeback.finish_result`：无失败字段且回读比对「无差异」才写「草稿已保存」；有失败字段（如尺码表模板权限不足）或差异写「阻塞」，保留草稿ID与阻塞原因；已有草稿ID 时下次 B 段直接阻塞，需用户处理旧草稿并清理 Base 草稿ID/状态后再重跑。

### 权限、失败与边界

- 依赖开放平台接口权限（A 段实时类目/规则与 B 段共用）：`/product/listV2`（配置向导只读验证）、`/shop/getShopCategory`、`/product/getCatePropertyV2`、`/product/getProductUpdateRule`、`/brand/list`、`/freightTemplate/list`、`/open/materialToken`、`/material/uploadImageSync`、`/material/queryMaterialDetail`、`/product/addV2`、`/product/detail`、`/product/createComponentTemplateV2`（尺码表；失败记 `failed: 尺码表` 但草稿仍保存为阻塞）。权限不足时把接口错误原样报告，不绕过。
- 只建草稿（`commit=false`、`start_sale_type=1`），不发布、不提交审核、不改正式商品。
- 白底图、主图3:4 均为成品，只上传，不调用平台 AI 修图/裁剪；`03_成图` 全空时白底图可来自 A 段保真适配副本（`适配/白底图/`），主图3:4 缺图按原规则跳过并告警。
- 不调用也不依赖平台 AI/分类器/模型服务；开放平台凭据由客户本人在本机向导页面填写，脚本只转交本机 `doudian-open-cli` 保存，不接触抖店账号密码、不读 Cookie，密钥不进对话/日志/技能文件/Base。
- 旧浏览器路径（`fill_plan.py render`、`doudian_fill.js`、`save_draft.js`）只在 API 链路不可用时备用，正常流程不调用 Playwright。
