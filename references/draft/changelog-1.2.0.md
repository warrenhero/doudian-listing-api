# doudian-listing 变更记录

当前版本：**1.2.0**（2026-12-09）
本技能由原 `doudian-listing-prep`（A 段）与 `doudian-draft-lab`（B 段）合并而成，**统一发版、版本号始终相同**。更早历史见 `changelog-1.1.1.md`、`changelog-0.3.11.md`、`changelog-0.3.12.md`。

---

## 1.2.0 — 2026-12-09 每款一个多维表格，单款/批量与重跑

**一款一个 Base**
- Base 标题 = ERP 款式编码（如 `wt26101392`），只装这一款的资料、SKU 与流水。新增模板 Base「抖店上新模板」，只含结构。
- `bootstrap.py` 新增 `--style-code` / `--folder`：模板有效就复用，否则按标题查找/新建并校准一次；该款 Base 已绑定且可访问就复用，其次按标题接管（须含核心表），再从模板 `+base-copy --without-content` 复制，最后才回退逐表创建。
- 本机 binding 升级为 `template_base` / `bases[款目录名] = {style_code, base_token, base_url}` / `active` / `last_batch`；旧字段 `base_token` 保留，只在完全没有分款 Base 的旧安装里兜底，避免写错表。
- `scan_next.py` 按款解析自己的 Base（binding → 标题查找 → 旧 Base 只读兜底），输出 `pending[]` 带 `folder`。
- `resolve_base.py` 支持 `--style-code` / `--folder`，返回 `source`（`product` / `last_batch` / `legacy`）。
- `check_env.py`：没有商品 Base 时降为 warning，首次运行会自动建模板与该款 Base。

**单款 / 批量**
- `SKILL.md` 入口先判定模式：提示词含「全部」「所有」「批量」且提到抖店草稿/上传 → 串行跑 `pending[]`；显式给款式编码或款文件夹 → 只跑那一款；什么都没给 → 跑 `selected`。
- 批量逐款执行 A 段 + `wait_confirm` + B 段；单款失败记录后继续，全局依赖问题停整批；结束给逐款汇总（款式编码、结果、草稿ID、Base 链接、失败原因）。

**重跑已上传的款**
- 新增 `cli/rerun.py`：`--mode check` 只读返回 `{资料状态, 草稿状态, 草稿ID, uploaded, source}`；`--mode full` 清 `收集完成`/`已确认` 并把 `草稿状态` 置「未开始」；`--mode b` 只置 `草稿状态`；两种都保留 `草稿ID`，只动状态。
- `SKILL.md` 规定：已上传不报错，先问「全量重跑 / 只重跑 B / 取消」；只在旧 Base 完成过的款不提供「只重跑 B」。
- 全量重跑不看旧 `vision_done`，识别照做；字段合仍按 人工 > ERP > 水洗标OCR > 看图 > 默认值，空值不覆盖人工值。只在旧 Base 完成过的款，新建独立 Base 后把旧 `草稿ID`/`草稿URL` 带进新记录。
- 旧表一律不动：旧 Base 不写、不删、不迁移；新建独立表前若可能已有同款表（旧安装或标题查不到），`bootstrap` 在 `warnings` 里提示先搜索款式编码确认，避免两套数据并存。
- `base_input.load_confirmed(..., allow_rerun=True)` 允许读取「草稿已保存」的款并带出 `draft_id`；「填充中」「未知」仍拒绝。
- `base_writeback.begin_update` 用于明确重跑：允许已有草稿ID进入「填充中」，「未知」仍只读恢复。
- B 段重跑定位草稿：`草稿ID` 优先；没有就在草稿箱按标题搜索并用商家编码确认，唯一才用，多条停下问用户，0 条才新建。打开后核对草稿ID、店铺、款式键、类目；图片按 hash 比对，相同保留、不同替换、多余删除、缺失补传；仍只保存一次并重开回读。

**取数与图片**
- ERP 表格：`02_图片处理/00_表格/` 没有唯一一份（目录不存在、空目录、多于 1 个 xlsx）时回退 `01_原始资料/`；多份时 `warnings` 说明改用了哪份。两处都拿不到才阻塞。
- 主图3:4：`03_成图/主图3x4/` 成品只有 1 张时，`plan_media.py` 从 `细节图3x4/`、`模特尺码图3x4/` 各取 1 张补进 `main_3_4`，把页面 3:4 槽位填满；这两类图其余情况仍只归档、不上传。

**兼容**
- 1.1.1 的旧 Base「抖店上新资料准备」原样保留，不迁移、不删改；旧款是否完成仍由它只读判断，避免升级后重复建草稿。
- 每款 Base 的配置表（字段字典、选项字典、字段规则、现场观察）本期只有结构、没有数据；A/B 主流程不读这些表。
