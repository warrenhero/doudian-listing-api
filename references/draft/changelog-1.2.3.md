# 1.2.3（2026-12-18）本机凭据配置向导

## 背景

B 段 API 上品通过 `doudian-open-cli` 调用抖店开放平台接口，客户电脑首次使用需填写自用型应用的 `app_key`、`app_secret`、`access_token`。客户是小白，不能要求其使用命令行或把密钥发到对话里，因此提供本机浏览器配置向导。

## 新增模块

| 文件 | 作用 |
|---|---|
| `scripts/draft/setup_credentials.py` | 本机 HTTP 向导服务（仅绑定 `127.0.0.1` 随机端口）：`CredentialService` 校验并调用 `doudian-open-cli init --kind generic`、`auth status`、只读 `/product/listV2` 验证；`--detach` 后台启动、`--status` 查询状态、`--timeout` 默认 600 秒、`--no-browser`、`--session-file` |
| `scripts/draft/setup_credentials.html` | 纯内联 CSS/JS 配置页：三项密码输入框 + 显示/隐藏、状态卡片、覆盖确认、成功/失败提示；无外部 CDN/脚本 |
| `配置抖店凭据.bat` | Windows 双击入口：前台运行 `setup_credentials.py` 并自动打开浏览器 |
| `scripts/draft/test_setup_credentials.py` | 单元与本地 HTTP 端到端测试（14 项） |
| `抖店开放平台凭据获取指引.html` / `.md` | 给客户看的凭据获取详细图文指引：准备材料、9 步操作（开发者认证 → 类目资质 → 创建应用 → App Key / App Secret → 接口权限 → 店铺授权 → API 调试工具 `/token/create` → 本机配置页回填）、常见报错排查、FAQ、安全提醒；HTML 内嵌 17 张标注截图与全部样式，离线可打开 / 打印 |
| `references/draft/guide/images/` | 指引截图：`01_flow.jpg` … `17_wizard.png`（live 截图为当前控制台实拍并加红框编号；官方截图来自开放平台《自用型应用入驻指南》《权限包介绍》并标注来源示意） |

## 行为变更

- `doudian_cli.py` 新增 `init_generic(app_key, app_secret, access_token)`、`logout()`、`_simple()`。
- `api_draft.py`：
  - CLI 鉴权失败（exit_code=3）在报错/阻塞原因中附带「运行 `setup_credentials.py` 或双击 `配置抖店凭据.bat`」提示；
  - `addV2` 结果判定修正：仅超时（124）、网络（4）、内部错误（5）或无退出码记「未知」；鉴权（3）、业务（1）、参数（2）、命令缺失（126/127）等确定失败记「阻塞」，不再误标「未知」。
- `check_env.py`：`auth status` 同时认可 `authorized` 与 `generic`（或 `data.authenticated=true`）；未配置/过期时 warning 引导运行配置向导。
- `SKILL.md` / `README.md` / `references/draft/api-draft.md` / `抖店智能上新技能使用说明_v1.2.1.md` 补充「首次配置开放平台凭据」流程、安全说明与《抖店开放平台凭据获取指引》入口。
- `setup_credentials.html` 顶部提示文案改为准确的获取路径（应用管理 → 应用中心 → 详情 → 应用概览；常用工具 → API调试工具 → `/token/create`），并指向指引文件。

## 安全设计

- 服务只监听 `127.0.0.1`；页面与 API 均需 URL 一次性随机 token（`secrets.token_urlsafe(24)`，`hmac.compare_digest` 校验）且校验 `Host` 为 `127.0.0.1`/`localhost`。
- 页面资源全部内联，CSP 限制 `connect-src 'self'`、`form-action 'none'`、`frame-ancestors 'none'`；响应 `Cache-Control: no-store`、`X-Content-Type-Options: nosniff`；`log_message` 空实现避免 token 落日志。
- 三项密钥只存在于页面输入框与本次请求内存中：通过 `subprocess` argv（不经 shell）传给 `doudian-open-cli`，不写入技能文件/日志/Base/会话文件；错误信息 `redact` 将三项密钥替换为 `***`；状态仅显示脱敏 app_key（如 `1234****6789`）。
- 会话文件 `~/.doudian-listing-prep/setup-session.json` 运行中只含本机 URL/端口/pid，结束后改写为无 token 的状态摘要。
- 本机已有凭据且未确认覆盖时返回 409，不触碰旧凭据；确认覆盖后先 `auth logout` 再保存；`/product/listV2` 鉴权失败会自动清理刚写入的坏凭据。

## 测试

- `scripts/draft/test_setup_credentials.py`：掩码/脱敏/校验、保存流程与调用顺序、409 覆盖、错误脱敏、冒烟鉴权失败清理、HTTP token/Host/体积/JSON 校验、页面无外部资源；`test_doudian_cli.py` 新增 `init_generic`/`logout` 测试。
- 全量测试见交付验证。

## 已知限制

- 真实浏览器填写与 `init --kind generic` 写凭据尚未用真实密钥端到端验证（测试用 FakeCli 覆盖调用协议与本地 HTTP 流程）；验证过程未修改本机已有凭据。
- 本机已授权应用仍缺 `/product/addV2`、`/product/createComponentTemplateV2` 等权限，补齐权限后 `api_draft.py` 真实建草稿仍需实测。

## 开放平台接口核对修复（2026-12-19）

对照官方开放平台文档与真机只读接口核对后修正：

- **移除虚构接口 `/product/deleteProductDraft`**：官方文档目录（1045 篇）与 SDK 均无草稿删除接口。删除 `--allow-draft-reset` 参数及自动删草稿逻辑；已有草稿（`draft_status=1/4/2`）一律阻塞，提示在抖店后台处理。文档/指引同步更新。
- **修复 `main_image_three_to_four` 回读**：真机 `/product/detail` 该字段是 `'[url1 url2 url3]'` 空格分隔字符串且另有 `main_pic_3_4` 列表；比对优先读 `main_pic_3_4`，兼容方括号空格、`|` 与 JSON 列表格式；测试 fake 改为真机格式。
- **`mobile` / `description` 必填校验**：`build_payload` 校验 `mobile` 非空（座机/手机均可）与商详非空，缺失在预校验阶段阻塞并提示配置；文档补充配置要求。
- **运费模板分页**：`/freightTemplate/list` 改为 `page/size=100` 翻页取全，避免模板超过 10 个时误报不在列表。
- **无编码 SKU 回读匹配**：`spec_prices` 无 `code` 时按规格名（实际字段无 `spec_detail_name*`，改取 `sell_properties` 的 `value_name`）匹配；重复 SKU 标识报差异。
- **`mobile` 回读兼容**：同时接受脱敏值与明文值，避免平台返回格式不确定导致误报。
- **网关超时归类**：`addV2` 退出码 1 且 `code`/`sub_code` 含 timeout 或 body `code=20001` 也记「未知」，不误判为确定失败。
- **7 天无理由政策映射**：`supply_7day_return` 不再硬编码 `1`：`7-1`→`1`、`7-5`→`2`，未知代号阻塞待确认。
- **凭据过期判断**：`setup_credentials.py` 与 `check_env.py` 检查 `identity.expires_at`，已过期视为未授权并提示重新配置。
- **素材上传限制**：`check_images` 对所有上传图片校验单张 <3MiB（3×1024×1024 字节，素材中心限制）；默认轮询由 6 次调为 15 次（约 30 秒）。
- 未改动：`/brand/list` 的 `size` 官方已标记停用，保持仅按 `category_id + query` 精确匹配。

## 技能更名（2026-12-19）

- 技能名（`SKILL.md` 的 `name`）与技能目录名由 `doudian-listing` 改为 `doudian-listing-api`，同步更新脚本提示、文档示例与契约测试中的目录引用；本机状态目录 `~/.doudian-listing-prep/` 保持不变以兼容已有绑定与凭据。
