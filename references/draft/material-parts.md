# 材质编号分段（0.1.7）

1. 将客户明确的“1是主面料、2是里料”登记客户Base规则的确认原文、适用表结构、来源和范围。当前答复能确认这次待解决的1/2分段，不自动覆盖其他历史样例的1/2：若客户没有明确全表/全类适用，先限本款，其他款读取已批准适用规则或询问范围。
2. 原面料成分字段原文保持不动；把主面料段、里料段分别登记为解析结果/补充事实，带源单元格、源Hash和确认来源。不要把“2:100%聚酯纤维”同时算主面料的一部分。
3. 调用scripts/draft/material_parts.py的split_parts(raw, part_mapping, source_ref, confirmation_ref)，或已批准Base的声明式material_parts规则由declarative_rules.resolve解析。part_mapping必须为1主面料/2里料；支持中英文冒号、换行/同一格连续编号，保留原始跨度。重复编号、未知3段、缺段、无归属前缀停止解析，列缺口，不丢剩余成分。
4. 客户已明确**表格有来源的材质原名或缩写原样填写，不要求解释缩写**。UP保持UP，绝不自动改PU/聚氨酯。调用parse_composition(raw, source_ref, source_name_policy)完整解析每个部件的名称/比例，source_name_policy记录本客户真实授权；比例必须逐部件100%，不识别的写法/缺比例需核数据结构，而不是追问缩写化学含义。
5. 正常搜索精确原名，有唯一可选项就选；无项且当前正常材质入口允许自定义时，按原名新建，独立回读名称/实际ID再重新冻结计划。draft_guard的material_source_name_authorization及字段allow_material_custom/material_custom_entry_source_ref/material_options_complete/material_options只生成custom_actions，不伪称新建已完成。没有入口、权限/资质阻塞、同名不同身份仍不能绕过或随意替代，也不能把新增其他属性当材质选项。
6. 主面料、里料独立核当前平台字段/部件及100%比例。若一个部件暂受控件限制，另一个已有真实来源可独立准备。结构解析不自动生成UI通过证据；本次规则更新不修改已存草稿，补填须用户明确选择草稿与动作。
7. 第一次部署向客户展示可选择的分段种子，不硬编码款式/内部Base。采用后把配置写客户Base；已有本款例外/其他部件编号/原件与补料冲突按事实优先级处理。Base已批准material_source_name_policy可由声明式default解析为policy事实；其confirmed/source_ref用于parse_composition和当前packet.material_source_name_authorization，不代表当前UI允许新建。声明式解析回归通过不等于真实UI写入验证，候选不自动生效。
