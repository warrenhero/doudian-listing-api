# 通用控件引擎调用（Playwright 计划器）

> **已停用（2026-12-01）：本文档只用于离线计划和新控件调研，不得用于正常商品填写。**
> 正常填写只走 `SKILL.md` 第 4 节的批量脚本（一次 `browser_run_code_unsafe`）。若看到本文档就按「每字段点击 + 每步整页快照」执行，单个商品会退化成 60–80 次工具往返，实测 20 分钟以上。

浏览器由豆包调用 **`playwright-browser-automation`** 技能（Playwright MCP）执行。`scripts/draft/control_engine.py` 不启动浏览器、不接触页面，只把现场观察校验成动作序列；默认 `write=False`。它不访问账号状态/私有接口，也不产出发布/保存/删除动作。

1. `Engine.attach(target, tabs, page)`：用 `browser_tabs` 与 `browser_snapshot` 的真实结果核唯一标签、URL 与店名；写模式须 `target.new_or_authorized_draft=true`。返回的动作序列先 `browser_tabs` 选中，再 `browser_snapshot`。
2. `Engine.discover(rows)`：把当前快照里提取的字段行（`label/text/selected/types/class/ref`）整理成 `{label,type,ref,...}`。ref 与容器只属于当前页面，不存成永久字段身份。
3. 每个写动作返回 `{status, field, steps:[{tool,args}], next}`；正常填写不逐字段执行这些步骤，只用于离线核对动作形状。调研时回读用定点 `browser_evaluate`，不每步整页 `browser_snapshot`。`steps` 为空表示页面上已一致，不重填。
4. 枚举分两段观察：`open_enum`（点击打开）→ 重新快照只读当前字段菜单，核完整分页/可见/真实 ID → `choose(field, wants, options, complete)`。menu 不完整或名字不唯一就不选。
5. 文本/数字/区间用 `fill(field, value, source_ref, unit, inputs)`；`inputs` 是执行方从快照读到的输入框 `[{ref,value,disabled}]`，数量须与值配对，区间必须两端递增。材质比例、图片上传、SKU 表按各自处理器（`material_percent`/`upload`），SKU 表按当次快照的列头与真实组合逐行填。
6. 离线计划器只产出 `browser_tabs / browser_snapshot / browser_click / browser_type / browser_file_upload` 供调研参考；正常填写使用批量脚本的 `browser_run_code_unsafe`，并使用脚本返回的 `readback` 或 `browser_evaluate` 定点回读，不逐字段快照。
7. 引擎不复用旧 ref、不自动重试、不把动作成功当落值；异常由 Agent 重新观察后定向修复，最多修该项，不盲重复保存/上传。保存与防重依 `draft-policy` 独立执行。
8. 上传前核对页面已有资源，已存在则返回 `already_present` 且不重传；上传后必须重新观察计数再取新的文件输入。

目前验收：针织只读 discover/attach 已在真机核对；填字/选项/区间/比例门禁为注入观察的离线回归。Playwright 计划器尚无从头填写保存的性能数据，不承诺已从 43 分钟提速。
