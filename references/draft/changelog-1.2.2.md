# 1.2.2（2026-12-18）B 段 API 上品链路

## 背景

官方无 MCP，但提供官方 CLI `doudian-open-cli`（已封装授权与签名）。原 B 段通过 Playwright 操作商品创建页，单款新建实测约 17 分钟（全链路 19 分 04 秒）。本版把 B 段改为直接调用开放平台接口建草稿，不再启动浏览器。

## 新增模块（`scripts/draft/`）

| 文件 | 作用 |
|---|---|
| `doudian_cli.py` | 官方 CLI 薄封装：`api()`（临时 JSON 文件传参、dry-run、结构化错误）、`auth_status()` |
| `material_upload.py` | 素材中心逐张上传：`/open/materialToken` → ImageX PUT（CRC32）→ `/material/uploadImageSync` → 轮询 `/material/queryMaterialDetail` 至 `audit_status=3` 取 `byte_url`；本地 sha256 缓存、pending 续查 |
| `api_media.py` | 解析 `media-plan.json` 为绝对路径；售后图按「包邮」选图；旧计划缺 `spec_by_color` 时按颜色文件名重建 |
| `api_payload.py` | job v2 + 实时类目属性/规则 + 图片 URL → `/product/addV2` payload；尺码表模板请求构造与模板 id 提取 |
| `api_compare.py` | `/product/detail`（`show_draft=true`）回读与 payload 逐项比对（属性、规格/备注/价格/库存、图片、白底、3:4、规格图、发货时效、售后等） |
| `base_update.py` | `lark-cli base +record-batch-update` 适配器（单选字段数组编码），与 `base_writeback` 配合 |
| `api_draft.py` | B 段一键编排入口：Base 读取 → 图/job/预检 → 实时规则 → 素材上传 → 尺码表 → addV2 → 回读比对 → Base 终态 → `F/05_日志/<款式编码>.json` |

## 行为变更

- B 段主路径改为 `python scripts/draft/api_draft.py --style-code <款式编码> --folder <款目录> [--dry-run]`；旧 Playwright 脚本保留为备用，正常流程不调用。
- 新增 `references/draft/api-draft.md`：权限清单、流程、payload 映射、重跑策略与边界。
- `resources/config/doudian-api.json`：`mobile`（默认空串）、`freight_template_id`（不包邮款必填）。
- `base_input.load_confirmed` 输出增加 `title`（Base 标题）与 `draft_state`（草稿状态）。
- 重跑已有草稿：默认阻塞不删草稿；仅显式 `--allow-draft-reset` 且 `draft_status=1/4` 时先 `/product/deleteProductDraft` 再重建；`draft_status=2` 与正式商品不改。`addV2` 超时/结果不明写 Base「未知」，不自动重放。
- 尺码表模板权限不足时记录 `failed: 尺码表`，草稿仍创建并把 Base 记「阻塞」保留草稿ID；模板 id 按款式缓存到 `F/02_图片处理/01_识别/api-state.json`。
- `check_env.py`：移除 Playwright MCP 检查，新增 `doudian-open-cli` 安装（block）与 `auth status` 授权（warning）检查。

## 测试

- `scripts/draft` 新增 `test_doudian_cli.py`、`test_material_upload.py`、`test_api_media.py`、`test_api_payload.py`、`test_api_compare.py`、`test_base_update.py`、`test_api_draft.py`；全量 399 passed。
- `scripts/prep` 全量通过（见交付验证）。

## 已知限制

- 当前已授权应用缺少 `/product/addV2`、`/product/createComponentTemplateV2` 等接口权限包，真实端到端建草稿需补齐权限后验证；已验证素材上传全链路（含 1 张测试 PNG 素材入库）与只读接口。
- 实测单次 CLI 调用约 1.5 秒；按每款约 15–20 次接口调用 + 约 10–15 张不同图片素材上传估算，无人工干预下 API 链路约 1–3 分钟/款，较浏览器方式（约 17 分钟）提升约 6–15 倍；具体受素材审核耗时与重试影响。
