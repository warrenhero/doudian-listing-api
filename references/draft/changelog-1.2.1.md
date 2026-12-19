# doudian-listing 变更记录

当前版本：**1.2.1**（2026-12-15）
更早历史见 `changelog-1.2.0.md`、`changelog-1.1.1.md`、`changelog-0.3.11.md`、`changelog-0.3.12.md`。

---

## 1.2.1 — 全部服装品类、颜色归一与多色款

**品类**
- 新增 `resources/config/common-categories.json`：抖店「服装」一级类目下全部 **180 个叶子**，按二级类目分组（女装 39、男装 33、童装 36、内衣裤袜 18、运动户外服装 22、特殊服装 5、服装配饰 12、儿童配饰 15）。
- 新增 `resources/config/categories_index.json`：180 个叶子的类目名 → category_id 索引；`references/draft/categories/` 存 180 份完整类目字典，索引与文件一一对应、无死链。
- `sync_category_assets.py --build-list` 按二级类目重新分组；`--audit` 检查颜色/尺码维度是否缺失。
- 新增 `gen_field_rules.py`：按 category_id 生成 `references/prep/field-rules/<cid>.json`，共 180 份。同名不同 cid 的叶子（如童装卫衣、男装卫衣）各有一份，不串规则。

**颜色归一**
- 新增 `cli/normalize_colors.py`：把 ERP 颜色名按 `resources/config/color-alias.json`（当前 47 条一一映射，如米白→米白色、黑→黑色、海军蓝→藏青色）映射到类目标准色；单色不做模糊匹配、不自动新建自定义颜色。
- **双色拼接**（`黑色/杏色`、`海军蓝／象牙白`）逐段映射后拼成 `A/B`：命中类目选项直接用；未命中但类目颜色维度 `allow_custom=true` 且未 `disable_add` 时作为自定义色放行（`source=custom`，返回 `custom[]`），不阻塞流程；`disable_add=true` 的类目（如童装西装外套、女装西装外套）仍进 `pending`。
- 类目 cid 可省略，默认读商品「类目」字段行；也可用 `--category <cid>` 显式指定。
- `--dry-run` 只看计划；有 `pending`（未命中/缺编码/缺颜色）或写回 `failed` 时非 0 退出，停下把清单交给用户改 Base 原值后重跑。

**多色款**
- job 升级为 **v2**：新增 `colors`、`color_groups`、`color_group_map`、`spec_dims`、`skus[].color`、`custom_colors`，按颜色分组排序；旧版 job 一律重新 build，`render` 拒绝旧格式。
- 类目没有「颜色 × 尺码」两个维度时 `build` 直接报错，不生成半套 job。
- `check_images.py` 校验规格图逐色齐全，缺色报「规格图缺 <颜色>」；`spec_by_color` 为空时不再误报。
- `plan_media.py` 支持多色：`spec_by_color` 记录每个颜色的规格图路径；商详第 2 步为「组合图 + 每色主图」。双色拼接颜色按去掉分隔符后的名字匹配规格图（`黑色-杏色.jpg` 或 `规格图/黑色／杏色/规格图.jpg`）；`folder.py` 对 `规格图/` 允许一层颜色子目录，其余成图目录仍只读一层。
- `doudian_fill.js` 按颜色分组填 SKU，规格图逐色上传，一色一张；缺某色先停下报缺口，不拿别的颜色顶替。双色拼接自定义色在颜色级联里点「+新建」输入后勾选。

**定位与重跑**
- 款目录名不是款式编码时，`scan_next.py` 读取该款 ERP 表格里的款式编码来定位 Base 和记录；`pending[].style_code` 优先用 ERP 编码，目录名只用于索引本机绑定。
- 去掉「Base 只有一行就当作本款」的兜底：只按款式键精确匹配，避免用别的款的记录把当前款误判为已完成。

**终态判定**
- `base_writeback.finish_result`：保存后无失败字段且比对「无差异」才写「草稿已保存」；有失败字段或仍有差异写「阻塞」，保留草稿ID，并把失败字段与差异写进「阻塞原因」。
- 批量扫描只跳过「草稿已保存」的款，「阻塞」的款下次再次处理；`begin_fill` 允许在已有草稿ID的阻塞款上继续，不新建重复草稿。

**测试**
- 补充分块写入（`MAX_BATCH=200`）中途失败后的恢复测试：第二次分块失败、重跑只补剩余记录，不产生重复。
