# doudian-draft-lab 变更记录

当前版本：**0.3.11**（2026-12-03）
本技能与 `doudian-listing-prep` 是同一任务的 B 段／A 段，**统一发版、版本号始终相同**。本文件只记 B 段的技术变更；面向运营的合并发行说明见 `output/skill/抖店智能上新技能使用说明_v0.3.11.md`。
本文件按小版本倒序记录。只有页面控件、平台规则、执行路径真正变化时才升位；纯文档措辞调整不占版本号。

> 0.3.0–0.3.3、0.3.5 在原始版本说明里没有单独留档（当时只用一段合并文字记录，没有标注小版本号）。这里不补写推测内容，未标注版本号的记录统一放在最后一节。

---

## 0.3.11 — 2026-12-03 保存即取草稿 ID

**改了什么**：保存后不再进草稿箱翻列表取 ID，改为从保存接口响应里直接拿。

**实测依据**（2026-12-03 当天两次）
- 保存接口：新建 `POST /product/tproduct/addWithSchema`，已有草稿 `POST /product/tproduct/editWithSchema`；响应 `errno:0`，返回体含 19 位 `product_id`。
- 新建实测：最小草稿（主图 1 + 标题 + 类目）保存后返回 `{"ok":true,"draft_id":"3857454811205206238","id_source":"save_api"}`，用该 ID 重开 `?product_id=…&entrance=draft` 能正常加载、标题一致。
- 失败形态也确认了：已删除的草稿保存返回 `errno:10013「商品已删除，请先将商品恢复，再做修改」`，脚本通过 `api_failed` 原样透出，不会假装成功。

**新增** `scripts/save_draft.js`
- 装 `page.on('response')` 监听 → 点一次「保存草稿」（真实鼠标坐标点击，找不到按钮直接抛错且不点）→ 轮询「保存成功/失败/请完善/商品已删除」弹窗（上限 60 秒）→ 点「我知道了」→ 从响应或当前 URL 取 `product_id`。
- 返回 `{ok, draft_id, id_source, save_api, modal, api_failed, url}`；`id_source` 为 `save_api`（正常）/`url`/`none`，`none` 时回退草稿箱列表流程。
- 用法：`browser_run_code_unsafe { filename: "output/skill/doudian-draft-lab/scripts/save_draft.js" }`，不要重复调用。

**收益**：省掉「保存成功 → 打开 /ffa/g/draft → 等表格 → 找行 → 点编辑 → 切标签页」整段，按第七轮记录这一段约占保存阶段的大头。

**改动文件**：新增 `scripts/save_draft.js`；`references/browser-draft.md`（保存时默认路径 + 回退）、`references/doudian-controls.md`（保存接口与 errno；草稿删除策略补充「用户点名时可代删」及实测做法）、`references/draft-policy.md`（取到 ID 可直接重开）、`SKILL.md`（执行路由加一条）、本文件。

**遗留**：为验证新建的测试草稿 `3857454811205206238` 已按用户要求删除；草稿箱现余 5 条历史草稿，与本轮无关。

---

## 0.3.10 — 2026-12-03 第七轮计时跑

**实测结果**：全新创建页 → 保存草稿 → 重开核对，`draft_guard verify` 50/50 通过、`differences` 为空；**批量脚本 0 失败、46.7 秒**（历史首次一次跑完规格/尺码/尺码表全流程，上一轮 85 秒且有 2 处失败）。创建页到保存 331 秒，含人工复填风格后二次保存共 465 秒。整轮墙钟 1145 秒，其中约 5 分钟是现场排查勾选框。

**修复**

1. **级联勾选框被点了两下（根因）**
   尺码级联的复选框结构是 `<label class="…cascader-menu-item-checkbox"><span class="ecom-g-checkbox"><input type=checkbox>`。`jsClick()` 会把五段事件同时打在元素和它的 `span/svg` 上，命中 label 时等于连点两次——先勾上又取消。表现是「点完了，弹层底部的『确定 (N)』计数没变、回读还是缺码」。
   改法：级联项一律优先取 `input[type=checkbox]`，用 `n.click()` 只点一次；颜色是单选没有 checkbox 时才退回点 `li`。
   同时**确定后必须回读**：把尺码集合加上 `spec_remarks` 合起来比对，仍缺值就抛错，不再静默成功。

2. **尺码级联会记住上次的分组**
   再次打开可能直接停在「中国码」层、没有分组列；照旧硬点 `li[title="中国码"]` 会抛「元素不存在」，整步失败、一个码都没加上。改为分组列存在才点。

3. **「自定义排序」弹窗不能用 `:visible`**
   弹窗打开时 `.ecom-g-modal-root` 的 rect 仍为 0，`:visible` 判假。改按文案「请拖动规格值进行排序」取最后一个 root，再取 `ul[class*="sortGround"] > div`；取不到就明确抛「尺码排序弹窗未打开」，不再空跑。

4. **尺码表单元格写入失败要报错**
   `typeInto` 原来只 JS focus + 输入，失败时不报。尺码表「名称」单元格不认 JS focus，现在补「真实鼠标点进格子 → `Control+A` → 键入 → `Tab`」兜底，写完回读比对，不一致直接抛错（期望/实际都写进消息）。尺码表改名也补了 try/catch，不再让单格失败中断整表。

5. **AI 预填会改写已填好的值**
   本轮保存后「风格」从 休闲风 被改成 可爱风——AI 预填不只补空字段（流行元素/功能/下摆设计/是否含填充物），还会**覆盖已有值**。原来的 post-clear 只清空列表里的字段，没管其他字段。
   改法：清空字段后，把所有非 text 字段整体复核一遍（`same(selected(), values)` 不一致就复填），再过一遍清空 → 再复核。

**验证**：修完后在同一页面重跑批量脚本，0 失败、46.65 秒；`test_fill_plan.py` 27 项通过；`draft_guard verify` 50/50，`published: false`。

**遗留**：草稿箱同款已有 4 条草稿（`3857440828788179237`、`3857436314777550934`、`3857435466789945895`、`3857385374393434583`），按用户要求暂不删除。

**改动文件**：`scripts/doudian_fill.js`（级联 checkbox 单击 + 确定后回读、分组列守卫、排序弹窗定位、`typeInto` 兜底与报错、非文本字段整体复核）、`references/doudian-controls.md`、`references/browser-draft.md`、本文件。

---

## 0.3.9 — 2026-12-03 第五轮计时跑

**实测结果**：全新创建页 → 保存草稿 → 重开核对，**778 秒 / 13.0 分钟**（上一轮 17.0 分钟），`draft_guard verify` 50/50 通过，`differences` 为空。批量脚本本身 85 秒。

**修复**（都是「点击静默无效、不报错」这一类）

1. **JS 点击补 pointer 事件**
   `jsClick()` 原来只派发 `mousedown`/`mouseup`/`click`。实测尺码表「上移」、列表末尾「+新建<字段名>」、「删除」按钮**只认 pointer 序列**，缺 `pointerdown/pointerup` 时点了没反应也不报错。现在统一派发五段序列，并同时打在元素和它的 `span/svg` 上。

2. **自定义属性「新建」入口改成叶子节点**
   「+新建适用年龄／适用季节」是弹层末尾的 `div/span` 叶子文本，`button`、`[role=button]`、`.ecom-g-select-item-option`、`[class*="create"]` 全部匹配不到，所以上一轮 20 秒后报「新建表单也没出现」。改成在弹层内找 `children.length===0 && /^\+\s*新建/` 的最后一个元素再派发 pointer 序列。

3. **「自定义排序」弹窗定位与拖拽重写**
   页面上两个「自定义排序」（颜色、尺码），颜色那个带 `style_disabled`。改为取 `[data-kora="自定义排序"]` 中非 disabled 的那个容器；弹窗内排序项是 `ul[class*="sortGround"] > div`（横向），拖拽 30 步 ×25ms、只改 x、落点 `x+6`；「确定」是 `button.ecom-g-btn-primary`（`getByRole` 命不中）。上一轮尺码顺序卡在 S/M/XS/L 就是这个。

4. **尺码表截断名兜底**
   `XS→X` 改名后回读确认；仍不是目标名就删掉截断行、走「添加行」重建，不再反复强改。

**验证**：修完后在已保存的同一草稿上重跑批量脚本，0 失败、10.2 秒、字段全部保持（未产生新草稿）。

**改动文件**：`scripts/doudian_fill.js`（`jsClick` 补 pointer、`pick` 新建入口、`sortSizes` 重写、尺码表改名/删除/添加行兜底）、`references/doudian-controls.md`、本文件。

---

## 0.3.8 — 2026-12-03 第四轮计时跑

**实测结果**：全新创建页 → 保存草稿 → 重开核对，**1017 秒 / 17.0 分钟**，`draft_guard verify` 50 项全部通过；`fill_plan compare` 唯一差异是风格平台标准名（来源「休闲风」→ 平台「休闲」），已登记为平台默认项。

**修复**

1. **风格 / 图案 / 里料材质 是 tree-select**
   这三个多选字段的弹层没有 `auto-dropdown-id-<字段名>`，而且列表虚拟化（一次只渲染约 10 项）。按 `auto-dropdown-id-风格` 定位会 20 秒超时，上一轮这三个字段各空耗 20 秒后失败。
   改法：`dropdownFor()` 变成 async —— 有 `auto-dropdown-id-*` 就用它，否则退回可见的 `.ecom-g-tree-select-dropdown`；`pick()` 打字过滤前先清空搜索框（否则会拼成「休闲卡通动漫」）。
   例：图案首屏只有「卡通图案」，打「卡通」才渲染出「卡通动漫」。

2. **自定义值要先搜出「暂无数据 + 新建<字段名>」再点**
   适用年龄「18岁以上」、适用季节「秋冬」都不在选项里。必须先在字段里打字，等出现「暂无数据 +新建适用季节」再点它，才会出 `input[placeholder="请输入自定义属性"]` 内联表单；新建会清掉原来的选中值，提交后还要再点一次新建出来的选项。
   另：平台标准名「休闲」的来源是「休闲风」，`fill_plan.ALIASES` 只在该字段确有标准名选项时才替换。

3. **首步「商品材料」三件事的最短路径**
   主图可 `browser_file_upload` 一次多传 3 张（槽位按数组顺序落位，比逐张快得多）；标题框 placeholder 是 `请输入2-60个字符（1-30个汉字）`，不是「标题内容需包含商品名称」那句提示文案（按后者定位会超时）；「商品类目」在标题填完后才出现，走「手动选择类目 → 最近创建里的 `服装 > ... > 卫衣`（同文案会出现 4 次，取最后一个）→ 弹层点确认」，「确认信息，继续生成」才从 disabled 变可点。

4. **商品详情会自动带入主图**
   首步上传主图后，商详自动多 1 张（显示 `1/50`）。删除入口：`[class*="styles_previewInstanceImgItem"]` 的第一项 hover 后点 `[class*="styles_iconDelete"]`，删完回读应等于来源张数（实测 13→12）。
   注意 `[attr-field-id="商品详情"]` 里的 `img` 全是 0 宽图标，缩略图要按 `styles_previewInstanceImgItem` 找。

5. **`setInputFiles` 补图无效**
   对 `[attr-field-id="主图"] input[type=file]` 调 `setInputFiles` 确实会发出 `POST /product/img/batchupload` 并返回 200，但**不落到槽位**，回读张数不变。可靠路径只有「点可见的『上传辅助图』槽位 → 等 `[File chooser]` → `browser_file_upload`」。
   同时：**平台按 md5 去重**，同一张图重复上传照样返回 200 和同一 URL，但不会新增——「补图后张数没变」先核对是不是同一张，不要反复重传。
   主图顺序 = 槽位顺序，没有拖拽入口，顺序错了只能 hover 缩略图点「删除」（无确认弹窗）再按正确顺序重传。

6. **主图张数变了要再点一次「从1:1主图智能裁剪」**
   否则 3:4 停在旧张数（实测主图补到 3 张后 3:4 还是 2 张）。回读时两张字段的计数应相等。

7. **刷新 / 重开前必须处理 `beforeunload` 原生对话框**（本轮 Playwright MCP 整体卡死的真正原因）
   表单有未保存改动时 `page.reload()` / `browser_navigate` 会弹原生 `beforeunload`，工具调用一直挂着直到超时，后续所有浏览器调用排队堵死。
   做法：导航后立刻 `browser_handle_dialog {accept:true}`，或用 `page.goto(url,{waitUntil:'domcontentloaded'})` 后马上 handle。
   已经卡死时：杀掉 Playwright 的 chrome 根进程（`--user-data-dir=...\ms-playwright-mcp\...` 那个，**别杀用户自己的 Chrome**），profile 是持久化的，重启后登录态还在。

8. **保存后 AI 预填会再补字段**
   重开后 `流行元素` / `下摆设计` 被 AI 补成「刺绣」「罗纹下摆」。`JOB.clear` 里的字段要在**保存后重开再核一次**，有值就清空并二次保存；单选（下摆设计）没有 remove 图标，要 hover 后点 `.ecom-g-select-clear`（坐标点击，图标才显形）。

**改动文件**：`scripts/doudian_fill.js`（`dropdownFor` async 化 + `pick` 清空搜索框）、`references/doudian-controls.md`、`references/browser-draft.md`、本文件。

---

## 0.3.7 — 2026-12-03 第三轮实测

**实测结果**：同款复跑到保存成功 **64.7 分钟**，其中约 50 分钟是现场排障，不代表技能正常路径。

**根因：本页把 CSS 过渡禁用了**
`transition-duration` 恒为 `0s`，rc-motion 等不到 `transitionend`，弹层/弹窗永久停在 enter/leave 首帧（`rect=0`、`pointer-events:none`），遮罩整屏拦截点击。这一条同时解释了「`click` 卡在 `scrolling into view if needed` 直到超时」和「保存草稿点了没反应」。

**修复**

1. 新增 `forcePopup()`：去掉 `*-enter*` / `*-leave*` 类并置终态样式（`opacity:1; transform:none; pointer-events:auto`）。
2. 新增 `unstick()`：mask 置 `pointer-events:none`、关掉 AI 素材抽屉、隐藏停在 leave 的 `.ecom-g-modal-root`。**只对 `.ecom-g-modal-root`，绝不可对 `body > div`——那会隐藏 `#app` 让整页变白。**
3. ecom 下拉弹层改用 `auto-dropdown-id-<字段名>` 定位，不再用 `.last()`。
4. 面料材质入口改为 `input.aurora-select-input` 上的 mousedown / mouseup / click / focus 序列；「新建材质」要派发 pointer+mouse 事件序列；比例逐行 `fill` + `Tab` 提交。
5. 颜色级联是单选（点 `li[title]` 即替换，没有 checkbox）；尺码勾选后 disabled，顺序只能走「自定义排序」慢拖，点确定后要隐藏残留 modal-root。
6. 尺码表只在「尺码表」页签激活时才有布局；新增同名行去重、`X` → `XS` 补全、删除多余行、按目标顺序「上移」。
7. 主图第 0 个 file input 是「替换正面图」，追加必须用 `nth(2)` 起的辅助图槽（此项已被 0.3.8 第 5 条推翻，见上）。
8. 白底图必须 1:1，否则保存被静默拦下（`白底图比例要求1:1`，无报错弹窗）。

---

## 0.3.6 — 第二轮实测（21.7 分钟，原说明未写具体日期）

超出 20 分钟目标，主因是批量脚本中途失败转人工。

1. 视口不再由脚本改写：右栏字段在 CSS x≈1800，缩视口曾导致点击全部超时；点击超时先滚动再 force 点一次。
2. 面料材质没有已选行时 `.aurora-dorami-composition-select-clear` 根本不存在，去掉 `waitFor`。
3. 自定义属性必须先点「+新建<字段名>」才出现内联表单；没选项时只等 2 秒，不等满 20 秒。
4. 「自定义排序」拖 chip 改慢拖（20 步、每步 20ms），快拖不生效。
5. AI 预填了别的颜色时，点颜色 chip 走级联换值。
6. 商详会自动多带一张主图，保存前要删掉。
7. AI 预填会在后续交互后再跑一遍：清空后隔 1.5 秒再清一次。
8. 风格平台标准名为「休闲」（来源「休闲风」），`ALIASES` 仅在该字段确有标准名选项时替换。
9. 批量脚本新增「付款减库存 / 下架」设置与回读校验。
10. `draft_guard.verify` 支持 `expected.unordered`，多选字段按集合比较。

---

## 0.3.4 — 2026-12-01 第一轮（卫衣草稿）

1. **及时汇报进度**：阶段完成、卡点、做错、阶段成果都要即时告知用户。
2. 尺码与商品编码只从 Base「SKU图片明细」读取，填写前一次性写入全部尺码，新增尺码行要回读；`XS` 显示成 `X` 时重输 1 次。
3. 售后图按款字段表「包邮」选图：包邮 → `1.（有运费险）`，不包邮 → `4.（无运费险）`，不再查店铺运费险。
4. 豆包只做填写 / 上传 / 保存核对，不调用修图类工具。
5. 主图 3:4 点「从1:1主图智能裁剪」生成。
6. **执行路由收紧**：正常填写只走一次 `render` + 一次 `browser_run_code_unsafe`；整页快照全程 ≤4 次、非图片浏览器调用超 10 次熔断（图片上传按张另计）。`control-engine.md` 降级为离线调研文档。
7. 防重与保存后核对只查草稿箱、按货号定位（刷新 ≤2 次、等待 ≤10 秒、不翻页）；回收站同货号旧记录视为已删除，不进去翻找。
8. 商详图序改为：尺码图 → 主图 → 提示图 → 细节图 → 售后图（运费险二选一）→ 售前须知 → 洗护方式；白底图单独 1 张；规格图按颜色上传。
9. 库存扣减默认付款减库存、初始下架。
10. 尺码以 Base 里本款 ERP SKU 行为准（有几档用几档，不默认 XS/S/M/L 四档），三处顺序同为本款尺码从小到大，回读必须含 `spec_remarks`。
11. 品牌按搜索框直填；适用年龄 / 季节无选项时点新建。
12. 新增续填既有草稿四条禁则；Playwright 绑定改为插件优先、技能链接回退。

---

## 未标注小版本号的历史记录

原版本说明里这几条只写了日期，没标小版本号，按原样归档。

### 2026-12-02 晚：新 UI（tab 表单）实测

- 完整表单分页签：基础信息 / 图文信息 / 价格库存 / 尺码表 / 服务与履约 / 其他信息；`[attr-field-id]` 仍全量存在，批量脚本与整页回读不必切页签。
- 尺码表没有 `[attr-field-id]`，按表头「身高(cm)」定位 `<table>`；「添加行」在表格外且被 aria-disabled 祖先挡住，用 JS `click()`。
- 自定义属性走内联新建（先点「+新建<字段名>」）。
- 规格级联 checkbox 的 class 是 `ecom-g-cascader-menu-item-checkbox`，不是 `.ecom-g-cascader-checkbox`。
- 图片上传后先关抽屉 mask，否则后续点击被拦截。
- 规格图必须在弹窗里把图片匹配到颜色再点「确定」。
- 草稿箱页顶「共0条」不可信；搜索框不支持货号。

### 2026-12-02：创建入口

打开创建页先判定是 AI 导入页（出现「复杂信息帮你填」），点右上角「返回旧版」（`div` 不是 button，用文本精确匹配，别和同 class 的「发品手册」混淆），再走「商品材料」首步到达 `[attr-field-id]` 完整表单，然后才跑批量脚本。

### 2026-12-02：A 段自动交接

由 `doudian-listing-prep` 在 `next_step=done` 后自动加载本技能时，直接按本机 binding 开工，不要求用户显式调用或复述信息；「及时汇报进度」细化为每步成功、出错、重试、修改/覆盖都要发简短消息。

### 数据驱动与材质来源

- 新增 `references/material-parts.md`：读取客户 Base 确认的 1 主面料 / 2 里料并保留各段来源；表格真实材质名称/缩写照填，缺项在正常可自定义材质入口新建原名 → 回读 ID → 重冻，不问缩写含义、不把 UP 改 PU。
- `scripts/material_parts.py` 只做来源 / 部件 / 比例整理，实际平台选项核验与草稿门禁另做，不自动改历史草稿。
- 先读 `references/data-driven-engine.md`；正常填写只走第 4 节批量脚本，`references/control-engine.md` 只用于离线计划和新控件调研，**不得用于正常商品填写**。
