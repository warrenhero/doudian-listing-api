# doudian-draft-lab 变更记录

当前版本：**0.3.12**（2026-12-03）
本技能与 `doudian-listing-prep` 是同一任务的 B 段／A 段，**统一发版、版本号始终相同**。本文件只记 B 段的技术变更；上一版见 `changelog-0.3.11.md`。
本文件按小版本倒序记录。只有页面控件、平台规则、执行路径真正变化时才升位；纯文档措辞调整不占版本号。

---

## 0.3.12 — 2026-12-03 保存前清场 + 第十轮实测

**核心变化：保存前单独清空明确要求不填的字段，再保存。**
平台 AI 预填在图片上传、属性交互之后还会再跑一遍，把 `clear` 列表里的字段补回去（第九、十轮连续出现 流行元素/功能/下摆设计 被回填）。只在批量填写脚本里清空不够，必须紧贴保存。

**新增 `render --mode clear`**
- `fill_plan.py render --job <job.json> --mode clear --url-part <片段> --output <clear.js>`，`browser_run_code_unsafe` 执行一次。
- 只清 `job.json` 的 `clear` 列表，不碰其他字段；清完等 1.5 秒再复清一次，返回 `{mode:'clear', after, still_filled, failed, uncleared, seconds}`。
- `still_filled` 非空就停下报告，不带着 AI 回填值保存。第十轮实测：7 个字段全部为空、3.6 秒。

**保存前清空的两个控件坑（第十轮实测）**
- 单选（下摆设计）没有 remove 图标，`clear` 图标要 **hover 才出现**，JS `click()` 无效。`clearField` 改为先 hover 选择器，再按坐标点 clear。
- 尺码表外层容器带 `aria-disabled="true"`：Playwright 的 `fill/type` 直接报 `element is not enabled`（`input.disabled` 却是 false）。新增行只能按坐标点击 + 键盘输入，`typeInto` 已含该兜底。

**`scripts/save_draft.js`（0.3.12）**
- 保存接口可能 `errno:0` 但 `msg` 是失败原因（如「白底图比例要求1:1」），按失败处理。
- 点击被残留遮罩吃掉时既无请求也无弹窗：10 秒内无动静先清场（关 AI 素材抽屉、遮罩放行、隐藏空 modal-root）再点一次，最多 2 次点击。

**商详图序改为 8 步（2026-12-03 用户确认）**
原 7 步（尺码图→主图→提示图→细节图→售后图→售前须知→洗护方式）在末尾加第 8 步「养护图」：材质命中 `care-map.json` 关键词时带首页 + 对应材质图，位置固定在洗护方式之后。`care-map.json` 新增羽绒、丝绸、PU 三组匹配关键词（氨纶/聚氨酯弹性纤维不匹配 PU）；羽绒/丝绸/PU 三张图暂无素材，命中时报告缺口，不用通用洗护图顶替。

**素材目录按平台槽位组织，通用图改为运行时取值（2026-12-03 用户确认）**
- `03_成图/` 收敛为 `主图/ 白底图/ 细节图/ 模特尺码图/ 规格图/`，去掉 `商品图/`、`通用图/` 两层——原来按「图片来源」分，`提示图` 是通用件却放在 `商品图/` 下，维度不统一；上品 skill 要的是按平台字段取图。
- `02_图片处理/{02_已分类,03_待审核,04_加工中间}` 同步去掉「提示图」用途；通用图是现成成品，不参与识别和两版候选。
- 提示图、售后图、售前须知、洗护方式、养护图**不再复制进本款**，上品时按款属性从 `商品素材库/_通用图/` 解析：包邮→售后图，材质→养护图；本款 `03_成图/<同名目录>/` 有同名图时优先用本款的（本地覆盖）。
- 解析结果（源路径、hash、命中规则）写 `05_日志/<批次>.json`，便于回读和追责。
- 售后图文件名统一为 `有运费险.jpg` / `无运费险.jpg`，去掉 `1.（…）`、`4.（…）` 前缀；`media_plan.py` 的 `map` 与对应测试同步。

**本轮同时修好并已验证的控件路径**
- 级联「确定」不在 `.ecom-g-cascader-menus` 里，在含按钮的外层容器（`styles_popupFooter`）；级联会记住上次分组，分组列存在才点。
- 尺码排序改「每次只修第一处不一致、拖完重读」，最多 3×n 次。
- 「适用年龄」新建入口搜到「暂无数据」时入口不在列表：Esc 重开再扫一次，仍没有才抛错。
- radio（订单库存计数/商品状态）要点 `label.ecom-g-radio-wrapper` 或内部 `input`，点文字 span 无效。
- 商详图平台限制宽度 620–1290px、高度 ≤2000px、<5MB：超宽图先等比缩到 1200 宽再上传；上传后自动多带 1 张主图，按 `styles_iconDelete` 删除。
- 规格图设置抽屉是 `.ecom-g-drawer-content-wrapper`（不是 `.ecom-g-drawer`）；点「批量上传规格图」前先跑 `scripts/close_overlays.js`，`blockers` 为空再点。

**第十轮计时（卫衣 wt26101392，全新草稿）**
create 914.9 秒 + attributes 369.6 秒 + media 514.3 秒 + save 26.5 秒 = 到首次保存 1825 秒（30.4 分钟），其中 create 段约 10 分钟是执行端模型/分类服务不可用的空等（与抖店平台无关），非页面操作；扣除后页面操作约 20.5 分钟。重开发现尺码表丢 L 行、AI 回填 3 个字段，修补后二次保存，重开 50 项核对全通过（草稿 `3857509823142822088`）。

**A/B 段适配新目录结构（2026-12-04）**
款目录改为 `商品素材库/<商品编码>/`，用户只往 `01_原始资料/` 平铺放 ERP 表格和全部原图。
- **A 段读取**（`ingest/folder.py`）：商品图优先取 `03_成图/<用途>/`；缺的用途按 `02_图片处理/01_识别/识别清单*.json` 回退到 `01_原始资料/`，再按文件名关键词兜底；水洗标、材质图始终取原始资料。没有 `01_原始资料/` 时自动按旧结构读取并警告，旧文件夹不用改也能跑。
- **中间产物**：`media-plan.json` 写 `02_图片处理/01_识别/`；vision 缩放副本写 `02_图片处理/04_加工中间/vision/`。
- **通用图**：`plan_media` 从款目录同级的 `_通用图/` 取提示图、售前须知、洗护方式与养护图，不再复制进款目录；`_通用图/` 不存在时回退 Skill 自带 `resources/shared/`。
- **商详 8 步**：`core/media_plan.py` 补第 8 位养护图（`care` 字段，路径来自 `_通用图/养护图/`）。
- **B 段**：从 `02_图片处理/01_识别/media-plan.json` 读图序，`plan` 里的 `path` 相对款目录；白底图取 `03_成图/白底图/`；通用图按款属性现取。

**改动文件**
- B 段：`scripts/fill_plan.py`（新增 `clear` 模式）、`scripts/doudian_fill.js`（clear 分支 + hover 清空）、`scripts/save_draft.js`、`SKILL.md`、`references/browser-draft.md`、`references/media-layout.md`、`references/ange-business-profile.json`、本文件。
- A 段：`scripts/ingest/folder.py`（新结构读取 + 旧结构兼容）、`scripts/cli/_common.py`（路径常量）、`scripts/cli/plan_media.py`（通用图取值 + 新输出路径）、`scripts/cli/make_vision_proxy.py`（用途反查 + 新副本目录）、`scripts/core/media_plan.py`（8 步 + `care_root`）、`SKILL.md`、`references/flow.md`。
- 测试：`scripts/tests/ingest/test_folder.py`（新增新结构用例）、`scripts/tests/core/test_care.py`（素材缺失改为按 `missing_asset_policy` 断言）、`scripts/tests/core/test_media_plan.py`、`scripts/tests/cli/test_cli.py`（media-plan 新路径）。

**遗留**：白底图无成品图，按规则跳过并记待补；旧草稿 `3857474445497205142`、`3857491853075152931` 按用户要求保留不动。
