# Base 自动化（workflow）能力验证记录

验证日期：2026-11-30。环境：本机 `lark-cli` 1.0.100，`--as user`（王勇），测试 Base「AG-Task1-验证用(可删)」。
**未在豆包宿主内验证**：下列结论证明 lark-cli 路径可行；宿主能否直接执行 lark-cli 仍需单独确认（`deploy.json.host_verified=false`）。

## 所需 scope（用户身份，授权 `--domain base --domain im --domain contact` 后均已具备）
`base:workflow:create` `base:workflow:read` `base:workflow:update`、`base:record:*`、`base:field:*`、`base:table:*`、`base:app:create`、`base:app:copy`、`im:message`（搜索消息用，Skill 运行时不需要）。
Bot 身份默认不可用于操作用户的 Base；一律 `--as user`。

## 结果
| 步骤 | 结论 |
|-|-|
| 建 Base（含表与字段） | 通过。`+base-create --table-name --fields` 一次建好。 |
| 公式字段 | 通过。创建须先读公式指南并带 `--i-have-read-guide`。 |
| `+workflow-create` | 通过。新建后为 disabled，需 `+workflow-enable`。 |
| 新增记录触发 → 发飞书消息 | 通过。消息约 30 秒内到达，发送者显示为该 Base 同名应用，私聊形式。 |
| **公式字段变化触发** | **通过**（`SetRecordTrigger` + `field_watch_info:[{field_name:"状态公式"}]`）。改动依赖字段使公式值变化即触发。故 `notify_trigger="formula"`，不需要"通知状态"兜底字段。 |
| 单选字段变化触发 | 通过（兜底路径可用）。 |
| `+workflow-get` 取回 | 通过。 |
| `+workflow-update`（全量替换） | 通过。**不改变启停状态**。 |
| `+workflow-disable / enable` | 通过。 |

## 规范化：服务端对提交定义的改写
提交 → 取回，出现以下差异，比较前必须抹平（见 `deploy.json.server_added_defaults`）：
- 顶层新增：`create_time creator_id update_time updater_id workflow_id status`；`client_token` 不回传。
- 每个 step 新增 `children: {"links": []}`；`next: null` 被丢弃。
- 触发器 `data.trigger_control_list` 被补默认值。
- 消息动作：`btn_list: []` 被丢弃；新增 `button_config`、`content_type`、`title_template_color`。
- 规范化规则：删除上述键；`next:null`、`btn_list:[]` 视同缺省；steps 按 id 排序。

## 其他注意
- `+messages-search` 的输出含未转义换行，不能直接 `json.load`；Skill 不应依赖解析该输出。
- 命令输出在 Windows 控制台可能显示乱码，属终端编码问题，数据本身正确。
- 授权 token 约 2 小时有效，refresh 7 天；脚本应先 `auth status --verify`。
- 验证用资源（可删）：Base `YHwvb09thawHkHs3zjdcWaDFndf`，含 3 个 `[AG-托管] spike-*` workflow。
