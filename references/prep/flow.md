# 处理流程（简表）

```
validate_folder → bootstrap → ingest_erp → register_assets
  → [类目多候选] 看主图(category-vision-prompt) → apply_vision --category-vision
  → 图片OCR验证(水洗标, washlabel-prompt) → apply_ocr
  → 看图(vision-prompt) → apply_vision --vision
  → apply_defaults → derive_stretch → plan_media → generate_title
  → batch_status --mark-collected → 商品确认通知 → 运营可改值 → 10 秒无操作自动确认 → next_step=done：自动进入 B 段
```

| next_step | 含义 | 该做什么 |
|---|---|---|
| `validate_folder` | 这个款还没入 Base | 从头走：`validate_folder` → `bootstrap` → `ingest_erp` … |
| `run_vision` | 类目已定且有字段规则文件（由实时类目属性推导并缓存），但看图还没完成（类目未定/无规则文件时看图不适用，直接 `mark_collected`） | 补做类目 / OCR / 看图，再 `apply_defaults` → `plan_media` → `generate_title` |
| `mark_collected` | 看图已完成，还没标"收集完成" | `batch_status --mark-collected` |
| `wait_confirm` | 收集完成，等运营在确认视图核对 | 轮询 `wait_confirm --auto-confirm-after 10`；10 秒无操作会自动置已确认 |
| `done` | 已确认 | 直接进入 B 段，无需用户再发提示词 |

只有一条通知「商品确认通知」：只有一个按钮「查看并确认字段」，打开「款字段表」的商品确认视图（全部字段、按款分组，露出 款/字段名/值/来源/置信度/状态/证据），缺失和待确认的字段看「状态」列。运营改「值」后由「字段改值自动已填」自动化把该行状态置为 `已填`；不改也可以，`wait_confirm --auto-confirm-after 10` 在 10 秒无操作后自动把该款置「已确认」并进入 B 段。视图与按钮链接由 `bootstrap` 建/校准。

看图置信度阈值 0.7（`resources/config/rules-seed.json` 的 `vision_threshold`）。`上市时间` 不再取 ERP，由 `apply_defaults` 填运行当年；`弹力` 由 `derive_stretch` 按主面料成分推算（只填无弹力/微弹力，不确定待确认）。

来源优先级：人工 > ERP > 水洗标OCR > 看图 > 默认值；材质三行同样 ERP 优先，OCR 只做交叉核对：不一致时保留 ERP 值、把该行标「待确认」，差异写进 `ocr_erp_mismatch`。重复运行任何脚本都不覆盖人工值。运营手工填写或修改某行时，请同时把该行 `来源` 设为 `人工`；若只填了 `值` 而 `来源` 留空，脚本（store 合并）与 Skill B 读取时也按人工处理，重跑 apply_ocr / apply_vision / apply_defaults 不会覆盖。
- 标题里的 `明星同款` / `爆款词` 槽位在规则表填写前为空，标题不输出这两项。
- 商品资料 `类目` 会在每次 `batch_status` 时跟随已确认的 `类目` 字段行同步。

约定：
- 款字段表 `值` 是文本；多选值存 JSON 数组文本（如 `["棉","涤纶","氨纶"]`）；`面料材质` 存 `44.6%棉 55.4%低弹丝`，`里料材质成分含量` 存 `棉65% 涤纶30% 氨纶5%`。
- `类目` 行的值是叶子类目 id，一律 `待确认`，运营确认时把状态改为 `已填`（或来源改 `人工`）。
- "看图完成"记在草稿实验流水表（流水键 = `看图完成`），`batch_status` 据此判断 `run_vision` 是否完成。
- 图片顺序写在本地 `<款目录>/02_图片处理/01_识别/media-plan.json`，不上传。
- `batch_status` 每次运行都会为已定类目的必填字段补 `缺失` 行（幂等，不动已有行），所以类目在收集完成之后才确定也不会漏缺项。

- 类目树、类目属性、商品更新规则均由开放平台实时接口读取并缓存到本机 `~/.doudian-listing-prep/cache/`（`ANGE_CACHE_DIR` 可改）：类目树 7 天、属性/更新规则 24 小时（`ANGE_TREE_TTL` / `ANGE_LIVE_TTL` 可改）；字段规则文件为该缓存目录下 `field-rules/<cid>.json`。
