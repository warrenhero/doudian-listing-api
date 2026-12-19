# API / CLI 上品链路（doudian-open-cli）

B 段主路径：不启动浏览器，通过官方 CLI `doudian-open-cli` 调用抖店开放平台接口建草稿。
入口脚本：`scripts/draft/api_draft.py`；全流程只传 `commit=false`（保存草稿），不提交审核、不发布、不改正式商品。

## 0. 前置条件

- 官方 CLI 已安装并已配置凭据：`doudian-open-cli --version`，`doudian-open-cli auth status --output json` 返回 `identity.kind="authorized"`（商家授权）或 `"generic"`（自用型应用凭据）。首次配置或凭据过期时用本机向导，不要让客户使用命令行：
  - Agent 运行 `python scripts/draft/setup_credentials.py --detach`，自动打开本机浏览器配置页并立即返回 `{ok, detached, pid, url}`（`url` 含一次性令牌，不要转发到对话）；
  - 客户双击技能根目录 `配置抖店凭据.bat` 也可打开同一页面（macOS：`python3 scripts/draft/setup_credentials.py`）；
  - 客户在页面填写 `app_key` / `app_secret` / `access_token` 后点「保存并验证」；页面提交给本机服务后依次执行 `doudian-open-cli init --kind generic --app-key ... --app-secret ... --access-token ...` → `auth status` → 只读 `/product/listV2` 验证；
  - 本机已有凭据时返回 `already_configured`，页面二次确认后先 `doudian-open-cli auth logout` 再保存；`/product/listV2` 鉴权失败会退出坏凭据并报错，其他接口失败只提示 `verified=false`；
  - `python scripts/draft/setup_credentials.py --status` 只读查看凭据与会话状态（脱敏）；`--timeout` 默认 600 秒；会话摘要存 `~/.doudian-listing-prep/setup-session.json`，结束后不含令牌；
  - 安全：只绑定 `127.0.0.1` 随机端口；URL 一次性随机 token + Host 校验；仅本机页面内联资源（无外部 CDN）；不记访问日志；错误信息把三项密钥替换为 `***`；密钥只经 argv 传给本机 CLI，不落技能文件/日志/Base/对话。
  - 客户获取 `app_key` / `app_secret` / `access_token` 的详细图文步骤（开发者认证、类目资质、创建应用、接口权限、店铺授权、API 调试工具 `/token/create`、回填向导）见根目录《抖店开放平台凭据获取指引.html》（Markdown 版 `抖店开放平台凭据获取指引.md`）；开发者认证只能客户本人用店铺管理员账号操作。
- 开放平台应用需具备以下接口权限：

| 阶段 | 接口 | 说明 |
|---|---|---|
| 类目/规则读取 | `/shop/getShopCategory`、`/product/getCatePropertyV2`、`/product/getProductUpdateRule` | 与 A 段共用本地磁盘缓存（`~/.doudian-listing-prep/cache/`，`ANGE_CACHE_DIR` 可改），未命中或过期才实时读取；不依赖静态类目字典或类目索引 |
| 品牌/运费 | `/brand/list`、`/freightTemplate/list` | 品牌精确匹配 `brand_id`；不包邮时校验运费模板 id |
| 素材上传 | `/open/materialToken`、`/material/uploadImageSync`、`/material/queryMaterialDetail` | 另需向 ImageX 临时地址 PUT 文件 |
| 尺码表 | `/product/createComponentTemplateV2` | 权限不足时记 `failed: 尺码表`，草稿仍创建，Base 记「阻塞」并保留草稿ID |
| 建草稿 | `/product/addV2` | **必须权限**；`commit=false` |
| 回读 | `/product/detail`（`show_draft="true"`） | 核对 payload 与草稿实际值；3:4 主图优先读 `main_pic_3_4` 列表 |

- 配置 `resources/config/doudian-api.json`：
  - `mobile`：客服电话，`/product/addV2` 文档必填（`mobile` 必填、`description` 必填），留空时 `build_payload` 直接阻塞并提示配置；平台示例可为座机号（如 `40012345`），不限定 11 位手机号；
  - `freight_template_id`：不包邮款使用的运费模板 id；`包邮` 款固定 `freight_id=0`，为空时不包邮款直接阻塞。

## 1. 一键执行

```bash
python scripts/draft/api_draft.py --style-code <款式编码> --folder <款目录> \
  [--base-token T] [--allow-rerun] [--dry-run]
```

- `--base-token`：省略时按本机 `~/.doudian-listing-prep/binding.json` 解析（与 `resolve_base.py` 一致）。
- `--allow-rerun`：允许读取「草稿已保存 / 阻塞」的款；`填充中 / 未知` 仍被 `base_input.load_confirmed` 拒绝。
- `--dry-run`：完整构建并本地校验 addV2 payload，用 `doudian-open-cli ... addV2 --dry-run` 演练；**不上传素材、不建尺码表、不写 Base、不创建草稿**。
- 已有草稿（`draft_status=1/4/2`）**脚本一律不删不改，直接阻塞**：官方文档/SDK 无公开的草稿删除接口，不调用任何非公开路径；需先在抖店后台处理旧草稿（并人工清理 Base 草稿ID/状态）后再重跑。

成功输出单行 JSON：
`{ok, dry_run, style_key, draft_id, base_state, failed, diffs, seconds, warnings, log_path}`。
失败（参数/接口/预检）stderr 输出原因并非 0 退出；调用方把 stderr 原样告知用户，不要绕过脚本改 Base。

## 2. 流程

1. **读 Base**：`base_input.load_confirmed` 读取已确认款（含 `title`、`draft_state`、`draft_id`、`facts`、`skus`）。
2. **类目与实时规则**：款字段「类目」为 cid 数字时直接使用；否则按 Base 类目路径经 A 段共享缓存 `core.live_catalog.LiveCatalog.resolve_path` 解析（未命中时递归调用 `/shop/getShopCategory`，从 `cid=0` 逐级匹配，要求唯一命中叶子类目）。随后经同一缓存实例读取 `schema(cid)`（`/product/getCatePropertyV2`：属性/控件类型/选项/`diy_type`）与 `update_rule(cid)`（`/product/getProductUpdateRule`：颜色/尺码规格 `required_spec_details.support_diy` 与选项、尺码表 `component_template_rule.size_dimensions.useful_dimensions`/`other_dimensions`），由 `live_category.category_from_live` 构造成实时类目规则；缓存命中时不再发对应接口请求；不读取 `references/draft/categories/` 或 `resources/config/categories_index.json`。
3. **图与 job**：读 `F/02_图片处理/01_识别/media-plan.json`，`api_media.resolve_media` 解析绝对路径（售后图 `src=b_stage` 按「包邮」取值，缺图/未知值阻塞；`media-plan.json` 缺 `spec_by_color` 时按 `03_成图/规格图/` 文件名重建）；`fill_plan.build_job` 基于实时类目规则生成 job v2；`check_images.check` 校验比例/尺寸/单张文件大小（素材中心上限 <3MiB，3×1024×1024 字节，所有上传图片统一）与文件存在，`ok=false` 直接阻塞。
4. **品牌/运费**：调 `/brand/list` 匹配品牌 id；不包邮时调 `/freightTemplate/list`（`page/size=100` 翻页取全）校验运费模板 id。
5. **预校验**：用占位 URL 先 `api_payload.build_payload`，把标题/品牌/规格/价格/图片数量/`mobile` 非空/商详非空等问题挡在上传素材之前。
6. **Base 置「填充中」**：`base_writeback.begin_fill`（重跑走 `begin_update`）。
7. **素材上传**（逐张顺序）：
   - `/open/materialToken`（`upload_num=1`，`file_extension=".jpg/.jpeg/.png"`，`biz_type=1`）→ GET `auth_query` 解析 `Result.UploadAddress`；
   - PUT `https://{UploadHosts[0]}/{StoreUri}`，headers：`Authorization: {Auth}`、`Content-CRC32: {crc32 8位小写}`、`Content-Type: application/octet-stream`；
   - `/material/uploadImageSync`（`folder_id="0"`、`file_uri`、`material_name≤50`、`need_distinct=true`）；
   - 轮询 `/material/queryMaterialDetail` 直到 `audit_status=3` 取 `byte_url`（默认最多 15 次 × 2 秒 ≈ 30 秒）；`audit_status=1` 待审核 / `2` 审核中 / `4` 拒绝。
   - 硬规则：每次一张、顺序执行；任一张待审核超时或失败立即停止后续上传；按文件 sha256 缓存于 `F/02_图片处理/01_识别/material-cache.json`，同内容复用 URL，pending 可续查；`material_id` 按字符串传递。
   - 图片映射：`main→pic`、`main_3_4→main_image_three_to_four`、`white_bg[0]→white_back_ground_pic_url`、`detail→description`、`spec_by_color` 按颜色顺序→`spec_pic`。
8. **尺码表**（有 `size_rows` 时）：`api_payload.build_size_template` 从实时规则的 `component_template_rule.size_dimensions.useful_dimensions` 取尺码表列（默认选前两列 `身高(cm)`/`体重(斤)`）生成 `template_type=size_info` / `template_sub_type=<support_template_sub_type>` 请求；创建成功把模板 id 缓存到 `F/02_图片处理/01_识别/api-state.json`（按款式键）；失败（如无权限）记 `failed=[{field:'尺码表', error}]`，不带 `size_info_template_id` 继续建草稿。
9. **建草稿**：`POST /product/addV2`，`commit=false`、`start_sale_type=1`、`presell_type=0`。
   - 成功后立刻把 `product_id` 写回 Base `草稿ID`，防止重跑重复建。
   - 明确失败：业务/权限错误（exit_code=1）、参数错误（2）、鉴权失败（3）、命令不存在/不可执行（126/127）记「阻塞」；其中鉴权失败（3）的阻塞原因会附带运行 `setup_credentials.py` 的提示。
   - 不确定结果：超时（124）、网络（4）、内部错误（5）、无退出码、`addV2` 返回结构无法识别/缺少 `product_id`，以及网关服务超时（exit_code=1 且 `code`/`sub_code` 含 timeout 或 body `code=20001`）记「未知」，先只读核对草稿箱，禁止盲目重放。
10. **回读比对**：`POST /product/detail` `{product_id, show_draft:"true"}`，`api_compare.compare` 对比 name/category/brand/运费/发货时效/库存计数/售后/图片/pic/3:4（优先 `main_pic_3_4` 列表，兼容方括号空格/`|`/JSON 列表格式）/白底/description/specs/spec_prices（含 remark、自定义颜色 value_id=0、无 code 时按规格名匹配、重复 SKU 标识报差异）/spec_pic（颜色→URL）/product_format_new/非清空字段；`mobile` 兼容脱敏与明文两种回读；空差异记为 `无差异`。
11. **终态写回**：`base_writeback.finish_result`；只有无 `failed` 且 `diffs` 为空才写「草稿已保存」，否则写「阻塞」并保留草稿ID与原因。
12. **日志**：`F/05_日志/<style_code>.json` 记录解析后的图片路径/sha256、素材 URL、尺码模板 id、diffs/failed、耗时；不写 token/密码。

## 3. payload 关键映射（`api_payload.py`）

| 字段 | 来源/规则 |
|---|---|
| `name` | Base `标题`，8–60 字符、禁 emoji |
| `category_leaf_id` | 款字段「类目」或平台实时类目树解析结果 |
| `standard_brand_id` | 品牌=`无品牌`→`596120136`；否则 `/brand/list` 按 `name_cn/name_en` 精确（回退大小写不敏感）唯一匹配；品牌不写入 `product_format_new` |
| `pic` / `main_image_three_to_four` / `white_back_ground_pic_url` / `description` | `|` 拼接素材中心 `byte_url`；`pic`≤5、3:4≤5、商详≤50；`pic+description+spec_pic`≤50 |
| `spec_pic` | 按 job `colors` 顺序逗号拼接；缺任一颜色规格图阻塞 |
| `specs` | `颜色分类|值1,值2^尺码大小|值1,值2`（维度名取规则 `sell_property_name`） |
| `spec_prices` | JSON 字符串；每 SKU 含 `spec_detail_name1/2/3`（兼容）与 `sell_properties:[{property_id,property_name,value_id,value_name,remark}]`、`stock_num`、`price`（分，>0 且最多两位小数）、`code`、`step_stock_num:0`、`supplier_id:''`、`outer_sku_id:''`；颜色备注空，尺码备注取 `job.size_remarks`；自定义颜色（`custom_colors` 且规则 `support_diy`）`value_id=0`；尺码不在选项直接阻塞 |
| `product_format_new` | JSON 字符串，键为属性 id；`面料材质` 用 schema 的 `measure_templates` 拼 `diy_type=1`、`measure_info.template_id/values`（名称 + 百分比 `unit_id=15`）；文本字段 `{value:0,name,diy_type:0}`；标准选项按 schema `options.name` 匹配 `value_id` 输出 `{value:value_id,name,diy_type:0}`；仅允许自定义且 `create` 的字段输出 `{value:0,name,diy_type:1}`；job `clear` 字段不写 |
| `reduce_type` | `付款减库存`→2、`拍下减库存`→1 |
| `delivery_delay_day` | 发货时间缺失/空值不得默认当日发，直接阻塞；明确为 `0小时`→9999（当日发）、`24小时`→1、`48小时`→2；须在规则 `delay_options` 内，其余阻塞 |
| `after_sale_service` | 取 `after_sale_rule.supply_day_return_rule.options[0]` 生成 5 键 map；已知政策代号 `7-1`→`supply_7day_return=1`、`7-5`→`supply_7day_return=2`，其他代号直接阻塞待确认 |
| `freight_id` | 包邮→0；不包邮→配置 `freight_template_id` 且校验在模板列表中（`/freightTemplate/list` 按 `size=100` 翻页取全） |
| `size_info_template_id` | 尺码表模板 id（整型） |
| `commit` / `start_sale_type` / `presell_type` / `mobile` | `false` / `1`（放入仓库）/ `0` / 配置（必填非空，客服电话座机或手机均可） |

## 4. 重跑与已有草稿

- Base `draft_id` 有值且非 dry-run：先 `POST /product/detail` 读取 `draft_status`：
  - `2`（审核中）：不删不改，直接阻塞；
  - `1`（未提审）/ `4`（驳回）：**不删草稿，直接阻塞**并提示「开放平台无公开的草稿删除接口，请先在抖店后台处理该草稿」；不要调用非公开接口；
  - 其他（正式商品/已发布状态）：不改正式商品，直接阻塞。
- `addV2` 成功即写回 `草稿ID`；超时（124）、网络（4）、内部错误（5）、无退出码、返回结构无法识别/缺少 `product_id` 或网关服务超时（exit 1 且 code/sub_code 含 timeout 或 body code=20001）写「未知」，先只读 `/product/detail` 或草稿箱确认，不自动重放；鉴权失败（exit_code=3）或其他确定失败记「阻塞」并保留原因。
- 凭据 `expires_at` 已过期时，配置向导状态与 `check_env.py` 均视为未授权/过期，需要重新配置凭据。

## 5. 限制与已知边界

- 同一款重新执行时，尺码表模板 id 走本地 `api-state.json` 缓存避免重复创建；换款目录或删除缓存会重新创建。
- `addV2` 与 `createComponentTemplateV2` 等权限依赖开放平台应用权限包；当前授权若缺权限，脚本按上表记阻塞/`failed`，不会绕过。
- 售后规则仅映射已知的 `7-1` / `7-5` 政策代号；若平台返回其他代号会阻塞，待确认后再补映射，避免发送错误的 `supply_7day_return`。
- `/brand/list` 的 `size` 参数官方已标记停用，仅能按 `category_id + query` 前缀搜索精确匹配；无法通过分页兜底。
- A/B 两段类目属性/规格/尺码表维度全部来自开放平台实时接口，并共用 `core.live_catalog` 的本地缓存（`category-tree.json` / `category-schema.json` / `category-rules.json`，默认 `~/.doudian-listing-prep/cache/`，`ANGE_CACHE_DIR` 可改；类目树默认 7 天、属性/更新规则默认 24 小时）；B 段不另建缓存，A 段已拉取过的类目在 B 段直接命中，反之亦然。静态 `references/draft/categories/` 与 `resources/config/categories_index.json` 仅供旧浏览器路径及历史离线工具参考，正常 A/B 流程不再读取。
- 颜色规格自定义由实时规则 `support_diy` 决定：`support_diy=true` 时双色拼接等组合色按自定义规格值（`value_id=0`）写入；`support_diy=false` 且颜色不在平台选项时阻塞。
- 旧浏览器路径（`fill_plan.py render`、`doudian_fill.js`、`save_draft.js`）保留作备用，正常流程不再调用 Playwright。
