# 抖店创建页控件速查（2026-11-30 在 5 号店「卫衣」实测；2026-12-02 新 UI 补测）

目的：不再靠截图、不再逐字段试探。按下表直接定位，一个区一次 `browser_run_code_unsafe`/`browser_click`/`browser_type` 批量完成，最后统一回读一次。字段名/选项以本机实时字段规则缓存 `~/.doudian-listing-prep/cache/field-rules/<cid>.json` 与 Base 为准，这里只记**控件怎么操作**。

## 通用

- 每个字段都有 `[attr-field-id="字段名"]` 容器，一律用它定位；批量实现见 `scripts/draft/doudian_fill.js`。
- 下拉里可能多出字典之外的值（AI 预填塞入，如厚度「常规」、适用季节「通用」，内部 id 带 `_#_#_`）。以抓取字典为准选「常规款」「四季通用」。
- 视口先 `browser_resize` 到 1600×1500，一屏能看到整个属性区。
- **创建入口与「返回旧版」（2026-12-02 实测）**：直接打开 `https://fxg.jinritemai.com/ffa/g/create` 默认是 AI 导入页（标题「复杂信息帮你填，省时省力更规范」，中间是「点击或拖拽文件/文件夹到此处上传」大框）。只要看到这个 AI 页，**先点右上角「返回旧版」，不要先在上传框里传任何文件**。
  - 位置：页面顶部 header 最右侧，与「发品手册」同一行、在它右边；灰色浅底圆角小块，文字前有回退箭头。DOM 在 `div.styles-module_pageHeader__h1Sa0 > div.styles-module_topActions__fPFGF` 内，文本 div 的 class 是 `styles-module_lightButton__vvQte`。
  - 定位：用文本精确匹配，如 `page.getByText('返回旧版', {exact:true})` 或 `div.styles-module_topActions__fPFGF div:has-text("返回旧版")`。**不要只写 `div.styles-module_lightButton__vvQte`**——「发品手册」用的是同一个 class，会 strict mode 命中 2 个元素。它是 `div`（cursor=pointer），不是 `button`，按 button role 找不到。
  - 点击后：URL 不变（仍是 `/ffa/g/create`），无跳转直接切到手动创建**首步「商品材料」**（商品主图、商品详情、商品标题、商品类目），「返回旧版」按钮随即消失。
  - 首步不是完整表单：需先上传 ≥1 张主图、填商品标题、选「商品类目」（可点「手动选择类目」搜类目），底部「确认信息，继续生成」才由 disabled 变为可点；点它后才进入带 `[attr-field-id]` 的完整填写表单（URL 变为 `/ffa/g/create?...`）。**首步不要跑批量填写脚本**，此时 `[attr-field-id]` 字段还不存在。
  - 首步类目选择：点「手动选择类目」→ 弹窗「最近创建」区第一项即常用叶子类目（如 `服装 > ... > 卫衣`），选择器 `.ecom-g-modal .style_recomTags__sFSTU .style_item__vB81m`，点后弹窗底部「确认」；标题先填再选类目，否则类目区不出现。
  - 「返回旧版」只在 AI 导入页出现。若进入的页面已是「商品材料」首步或完整表单（页面上没有该按钮），不要去找或反复刷新查找，直接继续当前流程。
- 进入完整表单后，AI 可能已按首步图片预填一批属性，**以 Base 为准逐项覆盖或清空**，不能留 AI 预填值（例：颜色「浅蓝色」、尺码与 ERP 不一致、体重区间、衣长/胸围/肩宽/袖长）。
- 菜单项只在菜单打开后存在；多选菜单选一项后可能自动收起，需要重新打开再选下一项。

## 2026-12-02 新 UI（tab 表单）

- 完整表单分页签：**基础信息 / 图文信息 / 价格库存 / 尺码表 / 服务与履约 / 其他信息**。`[attr-field-id]` 容器仍全量存在（实测约 73 个），批量脚本和整页回读不必切页签。
- **不要主动缩小视口**：右栏字段在 CSS x≈1800（视口 1600 时已在可视区外，靠 Playwright 自动滚动才点得到）。批量脚本不再 `setViewportSize`；单字段点击超时时先 `scrollIntoViewIfNeeded` 再 `click({force:true})` 一次（`open()` 已实现），仍失败记 `failed`。
- **尺码表不再有 `[attr-field-id="尺码表"]`**：它是「尺码表」页签里的普通 `<table>`，用表头定位：`[...document.querySelectorAll('table')].find(t => t.innerText.includes('身高(cm)'))`。
- 「添加行」在表格外，且祖先 `.style_bgWrapperV2__RlNOu` 是 `aria-disabled`：Playwright `click` 报 `element is not enabled`，改 `page.evaluate(() => 按钮.click())`。
- 尺码表单元格被平台判 disabled：`elementHandle().evaluate(e=>{e.focus();e.select()})` → `keyboard.type()` → `blur`；**逐格串行、间隔 ≥100ms**，一次写整行会丢值（实测 L 行丢身高/体重）。
- 「身高(cm)/体重(斤)」区间开关用 `boundingBox()` + `mouse.click`，`click` 会因 aria-disabled 超时。
- 图片上传后可能残留 `.ecom-g-drawer-mask` 挡住后续点击：先关「AI素材工具」抽屉（`button[aria-label="关闭AI素材工具"]`，class `editor-container-module_closeButton__mBAav`）或点抽屉「取消」。
- 草稿箱页顶「共 N 条」常是旧统计（实测重开显示「共0条」但列表有 6 行），以表格实际行为准。

## 单选下拉（服饰工艺/领型/适用年龄/适用人群/产地…）

1. 点已选值文字或空占位（`getByTitle('当前值')`，空时点该字段的 `.ecom-g-select-selector`）。直接点 combobox 的 input 会被已选值遮挡而超时。
2. 点 `.ecom-g-select-dropdown:not(.ecom-g-select-dropdown-hidden) .ecom-g-select-item-option[title="目标值"]`。
3. 同名值重复（适用季节和适用人群都有「通用」）时按字段标签后第一个 selector 定位，不要用 `getByText('通用').nth(n)`。

## 搜索框（品牌）

- `品牌` 是 search 控件：直接键入 Base 值（如 `ANGE QUYANG`），平台会按输入弹出对应品牌候选，点 `[title="ANGE QUYANG"]` 选中。抓取字典里通常只有「无品牌」，不能因此判缺项。
- 没有弹出候选时停下报告，不改写成「无品牌」或近似品牌。

## 允许新建的单选/多选（适用年龄/适用季节，2026-12-02 新 UI）

新 UI 的「新建」不是下拉选项，而是**内联表单**，按顺序做：

1. 打开字段下拉，**先点「+新建<字段名>」**（如「+新建适用年龄」）；不点这一步，输入框根本不出现，直接找 `input[placeholder="请输入自定义属性"]` 会失败。
2. 在出现的 `input[placeholder="请输入自定义属性"]` 键入原值（如 `18岁以上`）。
3. 点旁边 `img[alt="确认"]` 提交。
4. 新建值以 `_#_#_<值>` 形式出现在选项列表（如 `_#_#_18岁以上`），再点 `[title="18岁以上"]` 选中，回读应为 `18岁以上`。
5. 直接找「新建…」文本项会失败；不要反复追加输入或改选近似值。找不到输入框/确认图标时该字段记 `failed`。
6. `doudian_fill.js` 的 `pick(create)` 已按此顺序实现，且等选项只等 2s，不会为没选项的字段空耗 20s。

## 多选（流行元素/风格/里料材质/辅料材质）

1. 点字段 selector 打开；`input[role=combobox][aria-expanded="true"]` 里 `fill` 搜索词。
2. 点 `.ecom-g-select-tree-title` 中文本**精确等于**目标的项（搜「棉」会同时出现「木棉」，必须选精确项）。
3. 平台标准名与来源不同时（氨纶 → 「聚氨酯弹性纤维（氨纶）」）：平台唯一候选且语义等同才选，并在回写里记「平台标准名」。
4. 删除已选项：点该 tag 内的 `remove` 图标。
5. 多选展示顺序由平台按**选择先后**排列（AI 预填的在前），与来源顺序无关；比对时按集合比，不要按顺序判差异。`fill_plan.compare` 用 `sorted()` 比对；`draft_guard.verify` 需在 expected 里给该字段加 `unordered` 才按集合比。
6. 平台标准名：风格来源「休闲风」在平台叫「**休闲**」（该字段唯一语义等同候选），`fill_plan.ALIASES` 已登记；仅当字典里确有「休闲」时才替换，避免误映射。
7. **这三个字段是 tree-select，弹层没有 `auto-dropdown-id-*`，且列表虚拟化（一次只渲染约 10 项）**（2026-12-03 二次实测）。按 `auto-dropdown-id-风格` 定位会 20s 超时；正确做法：定位可见的 `.ecom-g-tree-select-dropdown`，再往字段自己的输入框打字过滤，过滤后才渲染出目标项（例：图案首屏只有「卡通图案」，打「卡通」才出现「卡通动漫」）。`doudian_fill.js` 的 `dropdownFor()` 已改为「有 `auto-dropdown-id-*` 就用它，否则退回可见的 tree-select 弹层」，`pick()` 打前会先清空搜索框。
8. **自定义值要先打字搜出「暂无数据 + 新建<字段名>」再点**：适用季节搜「秋冬」首屏只有「通用/夏季/秋季/春季/冬季/四季通用」，打「秋冬」后显示「暂无数据 +新建适用季节」，点它才出内联表单。新建后原选中值会被清掉，需再点一次新建出的选项。

## 商品规格级联（颜色/尺码，2026-12-02 新 UI）

- checkbox 的 class 是 `ecom-g-cascader-menu-item-checkbox`，**不是** `.ecom-g-cascader-checkbox`；用旧 class 会一个都勾不上。
- 顺序：点分组（`li[title="蓝色系"]` / `li[title="中国码"]`）→ 逐个勾值 → 点「确定(n)」→ 回读 chip 与价格库存表行。
- 颜色组与尺码组的选择器相同，按 `请选择/输入颜色分类` / `请选择/输入尺码大小` 文本区分。
- **AI 预填了别的颜色**（如「浅蓝色」）时，级联入口不再是「请选择/输入颜色分类」，而是那个颜色 chip 本身：点 chip → 打开级联 → 勾/选目标颜色 → 确定。`syncColors` 先删页面多余颜色（按 `color_group_map` 定色系），再补齐 job 颜色，最后回读颜色集合。
- **颜色单色时是单选、没有 checkbox**（2026-12-03 单色草稿实测）：`li[title="蓝色"]` 直接点就替换掉旧色。多色草稿是否改成每色一个 checkbox **尚未实测**；`cascader` 两种都处理（有 checkbox 就勾，没有就点 li），最终以回读的「颜色集合 == job.colors」为准，不靠控件形态判断。
- **尺码一旦勾上就 `-disabled`**：回打开级联时 XS/S/M/L 全部 checked+disabled，取消不了。顺序只能靠「自定义排序」弹窗拖，不能靠重勾。
- 点「确定」后弹窗常停在 `zoom-leave` 首帧、仍以整屏 `.ecom-g-modal-root` 存在并拦截点击：对含「请拖动规格值进行排序」的 root 直接 `display:none`。

## 清空 AI 预填（2026-12-02 实测）

- 多选：点 tag 的 `.ecom-g-select-selection-item-remove`。
- **单选（如「下摆设计」）没有 remove 图标**：先 `hover` selector，再点 `.ecom-g-select-clear`（force click）。
- 本类目实测会被 AI 预填、且必须清空的：**流行元素（刺绣）、功能（不易起球）、下摆设计（罗纹下摆）**；「服装口袋样式」预填「斜插袋」需删除后改选「明缉线贴袋」。
- 清空后再保存前**再回读一次**这几项：平台可能在填写过程中重新预填。实测 AI 预填会在后续交互（换图、切页签、改材质）后再跑一遍，所以清空后隔 1.5s 再清一次；`doudian_fill.js` 末尾已做两轮。

## 2026-12-03 关键发现：本页把 CSS 过渡禁用了

**根因**：创建页所有元素 `transition-duration` 恒为 `0s`。rc-motion 这类组件靠 `transitionend` 收尾，等不到就永远停在 enter/leave 首帧——弹层 `width/height=0`、`opacity=0`、`pointer-events:none`；弹窗停在 `zoom-leave` 却仍以整屏根节点存在。人眼看是「弹层已打开」，脚本点不到，遮罩还把后续所有点击吃掉。表现为：

- `click` 日志停在 `scrolling into view if needed` 然后 20s 超时（元素不可操作 → 一直重试滚动）。
- 弹层明明在 DOM、有文本，但 `getBoundingClientRect()` 宽高为 0，`elementFromPoint` 返回底下的表单元素。
- 点「保存草稿」毫无反应——`.ecom-g-drawer-mask` 盖在上面。

**统一处理**（`doudian_fill.js` 的 `forcePopup()` / `unstick()`）：

1. 打开弹层后立刻去掉 `*-enter`/`*-enter-active`/`*-leave`/`*-leave-active` 类，并把弹层内联样式置为终态：`opacity:1; transform:none; pointer-events:auto`。
2. 每次操作前把 `.ecom-g-modal-mask`、`.ecom-g-drawer-mask` 的 `pointer-events` 设为 `none`。
3. 对停在 leave 的 `.ecom-g-modal-root` 直接 `display:none`（**只对 modal-root**，绝不能 `display:none` 到 `body > div`——那会连 `#app` 一起隐藏，整页变白）。
4. 图片上传后主动点 `button[aria-label="关闭AI素材工具"]` 关抽屉。

## 2026-12-03 第二轮计时跑补充（pointer 事件 / 排序弹窗 / 新建入口）

这一轮批量脚本 85 秒跑完，只剩 4 个字段失败，全部是「只派发 `mousedown/mouseup/click` 点不动」这一类：

1. **JS 点击必须带 pointer 事件**：`.dispatchEvent(new PointerEvent('pointerdown'))` + `mousedown` + `pointerup` + `mouseup` + `click`，缺 pointer 的两个事件时，尺码表「上移」、列表末尾「+新建<字段名>」、「删除」按钮都**静默无反应**（不报错，回读才发现没变）。`jsClick()` 已统一带上。
2. **自定义属性「新建」入口是叶子节点**：弹层末尾的 `+新建适用年龄` / `+新建适用季节` 是 `div/span` 叶子文本，`button`、`[role=button]`、`.ecom-g-select-item-option`、`[class*="create"]` 全都匹配不到。正确做法：在弹层里找 `children.length===0 && /^\+\s*新建/` 的最后一个元素再派发 pointer 序列。
3. **「自定义排序」要点带 `data-kora` 的容器**：页面上有两个（颜色、尺码），颜色那个带 `style_disabled`。`[data-kora="自定义排序"]` + 排除 disabled + 派发 pointer 序列才能打开；点文本节点无效。弹窗内排序项是 `ul[class*="sortGround"] > div`（横向排列），拖拽用 30 步 ×25ms、只改 x、目标 `x+6`；「确定」是 `button.ecom-g-btn-primary`（`getByRole` 命不中）。
4. **尺码表截断名（XS→X）改名可能被拦**：改名后必须回读；仍不是目标名就删掉截断行，走「添加行」重建，不要反复强改。
5. **新建（自定义值）会清掉原选中值**：适用季节原来有「通用」时，走新建会清空；提交后要再点一次新建出来的选项才算选中。

## 2026-12-03 第四轮计时跑补充（弹窗定位 / 级联记忆 / 勾选框双触发）

第六、七轮出现 5 处失败，都属「元素找错、状态没复位或事件重复」，不是控件本身难用：

1. **排序弹窗不能用 `:visible` 过滤**：`page.locator('.ecom-g-modal-root:visible')` 在弹窗明明打开时仍匹配不到（root 的 `getBoundingClientRect()` 为 0），`items` 为空后 `boundingBox()` 空等 30 秒超时。改按弹窗内唯一文案定位：`p.locator('.ecom-g-modal-root, .ecom-g-modal').filter({hasText:'请拖动规格值进行排序'}).last()`，并对 `items.count()===0` 立即报「排序弹窗未打开」。
2. **尺码级联会记住上次分组**：第二次打开「尺码大小」时直接停在中国码层、没有分组列，此时硬点 `li[title="中国码"]` 抛「元素不存在」，整步静默失败（尺码一个都没加上）。分组 `li` **存在才点**；确定后必须回读 `spec_remarks` + `skus` 的尺码集合，缺值立即抛错，别让后续排序/尺码表连带失败。
3. **尺码表名称单元格对 JS focus 不敏感**：`elementHandle.evaluate(e=>{e.focus();e.select()})` 后打字，`X→XS` 写不进去也不报错。补一条兜底：按 `boundingBox()` 真实点击 → `Control+A` → 打字 → `Tab`，仍不一致就抛「单元格写入失败」；上层改名失败则删掉截断行，交给「添加行」重建。
4. **级联勾选框会被同一个 `jsClick` 点两下（第七轮的根因）**：结构是 `<label class="…cascader-menu-item-checkbox"><span class="ecom-g-checkbox"><input type="checkbox">…`，`jsClick` 把五段事件同时打在元素和它的 `span/svg` 上，命中 label 就变成连点两次——先勾上又取消。表现很有迷惑性：不报错、`确定 (N)` 的 N 不变、回读还是缺码。
   改法：级联项一律先取 `input[type=checkbox]`，用 `n.click()` 只点一次；颜色是单选没有 checkbox 时才退回点 `li`。**确定后必须回读**（尺码集合 + `spec_remarks` 合并比对），仍有缺失就抛错。
5. **清空后要复核所有非文本字段**：AI 预填不只补空字段，还会**覆盖已填好的值**（第七轮把 风格 从 休闲风 改成 可爱风，保存后才暴露）。清完 `clear` 列表，再对所有非 text 字段做一次 `same(selected(), values)` 比对，不一致就复填。

## 选择器速查

- **ecom 单选/多选弹层常驻 DOM，class 带 `auto-dropdown-id-<字段名>`**：`document.querySelector('.auto-dropdown-id-服饰工艺')` 直接拿到该字段的弹层，不要用 `.last()` 猜。
- aurora 面料弹层：`.aurora-dorami-composition-select-dropdown`；选项文本节点 `.aurora-dorami-composition-select-option-label`（不是 `[title]`）。
- 级联弹层：`.ecom-g-cascader-menu`（颜色 2 个 + 尺码 2 个同时存在于 DOM，按顺序取）。

## 面料材质（2026-12-03 实测修正）

1. **入口是 `input.aurora-select-input`**：点 wrapper、点 `.aurora-select` 都不会展开；要在 input 上依次派发 `mousedown`→`mouseup`→`click`→`focus()`，再 `forcePopup()`。
2. 选已有材质：搜索框 `input[placeholder="搜索材质"]` 填名字 → 点 `.aurora-dorami-composition-select-option-label` 文本精确匹配的项。
3. **「新建材质」普通 click 无效**：必须同时派发 `pointerdown`+`mousedown`+`pointerup`+`mouseup`+`click`（对 `.aurora-dorami-composition-select-create` 和它内部的 span 各发一遍），出现 `input[placeholder="请输入材质"]` 后填名 → 点 `[alt="确认"]`。
4. 比例：每行 `.aurora-dorami-composition-select-selected-row` 的 `input`，`fill` 后必须 `Tab` 提交；**逐行串行**，不提交时字段上方会显示「该项为必填，请输入」，整字段 `ant-form-item-has-error`。
5. 回读以 wrapper 文本为准：`棉 44.6% 低弹丝 55.4%`。


## 面料材质（2026-12-02 旧版记录，以上节为准）

1. 点「面料材质」combobox 打开；选项文本节点是 `span.aurora-dorami-composition-select-option-label`，不是 role=option（role=option 节点不可见）。
2. 搜索框 `input[placeholder="搜索材质"]`；无结果 →「新建材质」→ `input[placeholder="请输入材质"]` → 点 `.aurora-dorami-composition-select-create [alt="确认"]`（按回车无效）。
3. 自建材质一旦从「已选」移除，列表里就搜不到。名称已一致时只改比例，不要点「清空」。
4. 已选每行 `.aurora-dorami-composition-select-selected-row`：先点比例框，再填，再 Tab，逐行提交；只 fill 不聚焦时标签不更新且不报错。合计 100，回读 tag 文本。
5. **没有已选行时 `.aurora-dorami-composition-select-clear` 根本不存在**：不要 `clear.waitFor()`，会白等 20s 让整段失败；只在 `rows.count()>0 && clear.count()` 时才点清空。

## 货号 / 文本

- 货号是文本 input；用 ref 或 label 后第一个 `input`，**不要用「第 n 个 placeholder=请输入」**（曾误把比例写进货号）。
- 「里料材质成分含量」`input[placeholder^="示例：棉90%"]`，里料材质选了才变必填。

## SKU（价格库存）

- 颜色：点已选色块打开级联，点精确项（「蓝色」≠「浅蓝色」「深蓝色」）。
- 尺码：点「请选择/输入尺码大小」→ 中国码多选 → 勾选 → 点「确定(n)」。以 Base 的 SKU 为准，缺的补、多的取消。
- 下方价格库存表：以 `input[placeholder="请输入erp编码"]` 为行锚点，同行 `input` 第 1 个=价格，`input[placeholder="请输入库存"]`=库存。**行顺序必须修到 Base 本款 ERP 尺码从小到大**（有几档用几档；先读行首尺码再对应编码；平台初始顺序可能乱，用「自定义排序」后随之同序，不同步时按行内排序修正）。
- 发货时间 radio 用 `role=radio[name="48小时"]`。

## 规格值备注（尺码备注）

- 尺码备注**不在「尺码表」的列里**，而在「商品规格」区每个尺码 chip 的备注框：`[attr-field-id="商品规格"] div[class*="style_skuValue__"]` 内 `input[placeholder="备注"]`。
- 按尺码 chip 逐个填「<体重区间>斤 卡码往小拍」，上限 18 字；填后价格库存表尺码格会显示「S（95-105斤 …）」。
- 回读里的 `spec_remarks` 必须包含（键=chip 文本，值=备注）；缺该字段视为回读不完整。

## 尺码顺序（三处必须同时成立）

三处尺码集合都必须等于本次售卖 SKU 的全部尺码（从 Base `skus` 取），顺序从小到大；**不以平台默认行（常为 S/M/L）为准**，填写前先算出完整列表并一次性写入，不先写默认再补（尤其 XS 不能漏）；未知尺码按自然序排在常见尺码后。缺一处即判不一致：

| 位置 | 判定方式 | 修正方式 |
|---|---|---|
| 商品规格值（chip） | `readback.spec_remarks` 的键顺序 | 商品规格区「自定义排序」弹窗拖动 chip（**必须慢拖**：`mouse.down` 后分 20 步移动、每步停 20ms，再 `up`；快速 move+up 平台不触发排序） |
| 价格库存表（行） | `readback.skus` 的行顺序 | 「自定义排序」后随之同序；不同步时按行内排序修正 |
| 尺码表（行） | `readback.size_rows` 的键顺序 | 行内「上移」（force click） |

## 尺码表（2026-12-02 新 UI）

- 定位：`[attr-field-id="尺码表"]` 已不存在。用表头找表格：`const chart = [...document.querySelectorAll('table')].find(t => t.innerText.includes('身高(cm)'))`；回读也用同一方式，不要再 `field('尺码表')`。
- 行集合 = 本次售卖 SKU 的全部尺码（含 XS 则必须有 XS 行），行顺序从小到大；用行内「上移」（force click）调整，比对脚本会查顺序。
- 「添加行」在表格外、祖先 `aria-disabled`：`click({force:true})` 仍报 `element is not enabled`，用 JS `按钮.click()`，再回读行数。
- 「身高(cm)/体重(斤)」区间开关：`boundingBox()` + `mouse.click`。
- 单元格写入：`elementHandle().evaluate(e=>{e.focus();e.select()})` → `keyboard.type()` → `blur`；**逐格串行、间隔 ≥100ms**，一次写整行会丢值。清空用 select + Backspace。
- 新增行的尺码名是文本输入（首次常只收到 `X`）。输入后必须回读：若是 `X`，select 后整体重输 `XS`，只重试 1 次；仍不对则报告，不得跳过 XS 行。
- 衣长/胸围/肩宽/袖长「推荐填写」是 AI 预填，**无来源一律清空**。
- 体重按 Base 的 `体重区间` 逐码；身高用款级区间 `身高`。
- **表格只在「尺码表」页签激活时才有布局**（2026-12-03 实测）：在「基础信息」页签下 `getBoundingClientRect()` 全是 0，按钮宽高也是 0，按坐标点会打空。先 `chart.evaluate(el => el.scrollIntoView({block:'center'}))` 并等 800ms，`boundingBox()` 仍为 0 就报「页签未切换」，不要继续点。
- **AI 预填会补出重复行**（实测出现两行 `X`，其中一行身高只填了 155）：先按名字去重（同名只留第一行，用行内「删除」`button.click()`），再补全被截断的名字（`X`→`XS`：focus+select+type+blur），最后删掉仍不属于本次尺码的非空行。
- 行内「上移」用 `button.click()` 循环调用即可，一次一行，每行后重读行名再定位。

## 库存扣减与上架状态（2026-12-01 在卫衣草稿实测）

- **订单库存计数**（即「库存扣减方式」）：`[attr-field-id="订单库存计数"]` 内两个 radio，`下单减库存` / `付款减库存`；选后者，回读 `checked`。
- **商品状态**：页面底部两个 radio，`上架` / `下架`；保存前选 `下架`，回读 `下架` 为 `checked`。文案是「商品状态」，不是「上架状态」。
- 注意区分 SKU 状态列的「已上架」：那是表单配置，不是发布结果。

## 规格图（2026-12-02 实测，2026-12-03 补前置清场）

0. **先跑清场脚本**：`browser_run_code_unsafe { filename: "output/skill/doudian-listing-api/scripts/draft/close_overlays.js" }`，直到返回的 `blockers` 为空再点「批量上传规格图」。第八轮实测：上一步传详情图后「AI 素材工具」抽屉没关，点击被拦截，`browser_click` 等满超时，整段图片环节从 75 秒涨到 393 秒。
1. 点「批量上传规格图」（`input[type=file]`）→ `browser_file_upload` 传该颜色主图。
2. 上传后自动弹出「**规格图设置**」抽屉：左侧是已传图片，右侧「规格值」下拉默认「请选择规格，未选择默认生成新规格」。
3. 在**有图片的那一行**点规格值下拉，选对应颜色（如「蓝色」）→ 点「确定」。
4. **点「取消」会把图片一起丢弃**（chip 无图），误取消就重新上传一次，不复用旧 file input。
5. 回读：`[attr-field-id="商品规格"]` 内该颜色 chip 出现 `<img>` 才算成功；不要以「上传调用成功」代替回读。
6. 上传后若出现 `.ecom-g-drawer-mask`，先按上节关闭素材工具抽屉再操作。

## 图片

- 字段容器：`[attr-field-id="主图"]`、`[attr-field-id="主图3:4"]`、`[attr-field-id="白底图"]`、`[attr-field-id="商品详情"]`（2026-12-01 卫衣草稿实测）。
- 主图：点空槽 → `browser_file_upload`（一次一张）；槽顺序即主图顺序。
- 详情：点「上传材料」→ `browser_file_upload` 一次传多张，顺序即数组顺序。
- 上传源图用 `fit_product_image.py`/缩放后的副本（主图 1200×1200 留白、详情长边 2000，单张 <5MB）。
- 「主图3:4」**上传提前备好的 3:4 成品**：源图在 `03_成图/主图3x4/`，文件名与 `03_成图/主图/` 一一对应；比例必须 3:4（0.75，偏差 >1% 判不合规），上传前由 `scripts/draft/check_images.py` 校验。**不再点「从1:1主图智能裁剪」**。成品只有 1 张时，`media-plan.json` 的 `main_3_4` 已从 `细节图3x4/`、`模特尺码图3x4/` 各补 1 张填满槽位，按该列表上传。缺图时跳过该槽位并告警，不点裁剪、不拿 1:1 图顶替。传完回读该字段计数。
- 上传完成后常出现 `.ecom-g-drawer-mask` 拦截后续点击：先点 `button[aria-label="关闭AI素材工具"]` 或抽屉「取消」关闭；mask 未关时不要点其他字段。整段上传里每换一个上传控件（主图→详情→白底图→规格图）都先跑一次 `scripts/draft/close_overlays.js`，别等点击超时才回头查遮罩。
- **主图的多张图用不同 file input**：`[attr-field-id="主图"] input[type=file]` 共 5 个——第 0 个是「商品正面图」（**再传一次会替换**，不是追加），第 1 个替换第二张，第 2 个起才是「上传辅助图」的追加槽。
- **不要用 `setInputFiles` 补图**（2026-12-03 二次实测）：对上述 input 调 `setInputFiles` 确实会发出 `POST /product/img/batchupload` 并返回 200，但结果**不一定落到该槽位**，回读张数常常不变。可靠路径只有一条：点可见的「上传辅助图」槽位（`locator('div').filter({hasText:/^上传辅助图$/}).first()`）→ 等 `[File chooser]` → `browser_file_upload` 传一张。每次传完回读 `img` 数量。
- **平台按文件内容去重**：同一张图（md5 相同）重复上传，接口照样返回 200 和同一 URL，但**不会新增**。所以「补图后张数没变」先核对是不是同一张，不要反复重传；批量补图前先按 md5 去重源图清单。
- **主图顺序 = 槽位顺序**，没有拖拽入口。顺序错了就 hover 缩略图 → 点「删除」（无确认弹窗）→ 再按正确顺序重新点槽位上传。
- 删图/换图的可靠写法是 Playwright 定位器，不是坐标：`field.locator('img').nth(i).hover()` 后 `field.getByText('删除',{exact:true}).nth(i).click()`。坐标点击在 DPR=0.5 的视口里会打偏。
- **白底图必须 1:1**：传非正方形图保存会被 `白底图比例要求1:1` 挡住（`保存草稿` 点了没反应、也没有报错弹窗）。用 `白底图_sq.jpg` 这类方形副本；平台还会提示「识别未通过（边界模糊/主体不居中/色块遮挡）」，该提示不阻断保存。
- 每张上传后立即回读该字段计数，失败只重传该张（≤1 次），不整批重加。
- **首步「商品材料」的主图可一次多传**：点「商品正面图/上传主图」→ `browser_file_upload` 一次给 3 个路径，槽位按数组顺序落位（2026-12-03 实测，比逐张传快得多）。
- **商品详情会自动带入主图**：上传主图后商详自动多 1 张（首步就填了 `1/50`）。删法：`[class*="styles_previewInstanceImgItem"]` 的第一项 hover 后点 `[class*="styles_iconDelete"]`；删完回读计数应等于来源张数（实测 13→12）。注意 `[attr-field-id="商品详情"]` 里的 `img` 全是 0 宽图标，缩略图要按 `styles_previewInstanceImgItem` 找。
- **保存后 AI 预填会再补字段**（2026-12-03 实测）：重开后 `流行元素`/`下摆设计` 被 AI 补成「刺绣」「罗纹下摆」。`clear` 列表里的字段要在**保存后重开再核一次**，有值就清空并二次保存；单选（下摆设计）没有 remove 图标，hover 后点 `.ecom-g-select-clear`（坐标点击，图标才显形）。
- **商详会自动多出一张主图**：主图上传后，商品详情列表可能自动带入主图（实测 13/50，其中 1 张与主图重复）。保存前回读 `detail_count`，比来源多 1 时 hover 第一张缩略图点 `[class*="styles_iconDelete"]` 删掉，回读到来源张数。

## 保存

- 草稿箱行上显示的时间在重新保存后不变，不能用它判断改动是否已保存；以重开后的回读为准。
- 只点一次「保存草稿」，出现「保存成功」弹窗点「我知道了」。
- **点保存没反应时先查遮罩**（2026-12-03 实测）：图片上传后 `.ecom-g-drawer-mask` 会盖住底部按钮，`document.elementFromPoint(按钮中心)` 返回 `ecom-g-drawer-mask`。先点 `button[aria-label="关闭AI素材工具"]` 关抽屉，再把残留 mask 的 `pointer-events` 置 `none`，然后重试；仍无反应就查表单校验错误（如 `白底图比例要求1:1`）。
- 到草稿箱标签页刷新，按标题+时间找唯一行取 ID，再从行内「编辑」重开核对。**优先用 `scripts/draft/save_draft.js` 直接取 ID**（见下条），草稿箱只作回退。
- **保存接口返回体自带 `product_id`**（2026-12-03 实测）：新建 = `POST /product/tproduct/addWithSchema`，已有草稿 = `editWithSchema`，响应 `errno:0` 且 data 里带 19 位 `product_id`。`scripts/draft/save_draft.js` 装响应监听后点一次保存，直接返回 `{ok, draft_id, id_source:"save_api"}`，省掉进草稿箱翻列表，一次调用十几秒。失败时 `api_failed` 会给 `errno/msg`（例：草稿已被删 → `10013 商品已删除，请先将商品恢复`）。
- **页顶「共0条」不可信**（实测列表已有 6 行仍显示 0），以表格实际行为准；页面刚打开时列表可能未加载，等 2–3 秒再读。
- **搜索框不支持货号**：placeholder 是「商品名称/商品ID/商家编码」，搜 `wt26101392` 返回 0 结果。按列表行标题/货号识别本款，或搜商家编码（如 `wt2610139201`）。
- 保存后更快的重开路径：直接打开 `https://fxg.jinritemai.com/ffa/g/draft`，等 2–3 秒读一次表格行（`.ecom-g-table-row`，文本含「标题 + ID:<草稿ID> + 待提交」），点该行「编辑」会在新标签页打开 `product_id=<草稿ID>&entrance=draft`；不必逐条翻页或反复刷新。
- **重开/刷新前先处理 `beforeunload`**（2026-12-03 实测，曾导致 MCP 整体卡死）：表单有未保存改动时 `page.reload()` / `browser_navigate` 会弹出原生 `beforeunload` 对话框，工具调用会一直挂着直到超时，后续所有浏览器调用排队堵死。做法：导航后用 `browser_handle_dialog {accept:true}` 放行；或用 `page.goto(url,{waitUntil:'domcontentloaded'})` 后立刻 handle。已经卡死时只能杀掉 Playwright 的 chrome 根进程（`--user-data-dir=...\ms-playwright-mcp\...` 那个，别杀用户自己的 Chrome），profile 是持久化的，重启后登录态还在。
- 浏览器顶部的「--disable-blink-features=AutomationControlled 不受支持」是 Playwright 启动参数带的黄条，不影响操作。
- **人工删除草稿时只看到灰底、看不到「删除/取消」**：不是按钮没渲染，是 Playwright 视口被放大后 DPR=0.5（视口 1600×1500 → `innerWidth` 3200×3000），确认弹窗按虚拟视口居中，跑到真实窗口右边外面。把窗口 `browser_resize` 到 1280×900 即可让弹窗回到中间；删除默认由用户本人点，Agent 不代删。**用户明确点名要删某条草稿时可以代删**（2026-12-03 实测）：先按 ID 精确定位行 → 点行内「删除」→ 在弹出框里点「删除」（`fire` pointer 序列即可，弹窗 `display` 正常时无需 resize）→ 刷新列表确认该 ID 已消失，其余行不变。
