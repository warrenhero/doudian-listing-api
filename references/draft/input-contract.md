# 来源输入与冻结契约

## 输入层级

客户Base是事实/规则/结果的唯一维护源。聊天附件可作为本次新来源，通过正式接口登记原件和来源；项目本地只存不可变技术快照、运行证据和部署坐标。不将所有款的Excel第一行表头套全表。上传商品资料不代表批准其对应全类目规则。

按本轮实际表格结构建立header segments和真合并区域，读取所选款所有SKU，保留源单元格/原值/数字格式/图片锚点和hash。采用安歌策略的未开价草稿用99999CNY，明确标业务占位价而非真实售价，不反复问单位；其他客户按其已确认单位与实际规则。新增资料与Base事实冲突不能默认覆盖，业务策略覆盖来源价格时保留源值与覆盖依据。

## packet.json（draft_guard.py plan）

顶层必需：mode=draft_only、publish=false、save_authorized=true、shop、style_key、category（本轮源与页面完全相同叶子路径）、source_hash；page包含shop/category/eligibility=confirmed/blocked=false/new_or_authorized_draft=true/fields。适用所有平台合法类目，不用预置类目名单。

顶层另可execution_paused=true，阻止写入计划；已保存未回读journal.state=saved_pending_verify，先只读恢复。字段brand_exact_required=true时无完全同名唯一品牌即hard_blocks。page.color_spec_image_required或row.spec_image_required要求每色来源图1:1（spec_image.value.aspect_ratio='1:1'），缺图不准保存。coverage.must_fill=true必需项未实际回读不得通过。

page.fields每项：key（本轮稳定逻辑身份）、label、type、required、context_hash、unit（数值必要）、options、options_complete、unsupported。options是本次页面真实菜单的label/id/disabled，不是示例自造。只打印名称没有ID的同名选项不能算唯一。

facts按field key：value、source_ref（原件单元格/客户Base记录字段或本次客户明确确认片段）、origin（customer/customer_confirmed/approved_warehouse）、nature=real，数值另含unit。origin只是输入声明，Agent必须检查真实出处，脚本不能证明用户授权或来源真实性。视觉推断不能改成customer_confirmed；客户针对本款确认后才记录。

- 枚举：type=enum，value是文本；multi_enum是完整文本集合，不首条取值。映射可放fact.mapping，但须Base真实审核状态及完整指纹/适用上下文。
- 数字：number/integer，unit与页面完全相同；库存用件，价格用CNY。缺值None，不填0。range是[下界,上界]且页面真的支持；不能把95–105斤取100。
- 材质编号：1主面料/2里料须有本次客户Base适用确认。原始成分字段不改，分别存原文段/源跨度/确认来源。客户确认真实表格材质原名/缩写照填，不追问缩写含义，UP不改PU。百分比逐部件完整解析合计100%，材质无精确项仅在当前正常自建入口按授权新增→回读ID→重冻，不能用mock/图片猜值。packet.material_source_name_authorization={enabled,shop,source_ref}，material字段记录material_options_complete/material_options按部件真实菜单、allow_material_custom/material_custom_entry_source_ref；无入口/观察未完整/同名歧义不新建。
- 材质：material，value是{部件名:[{name,percent},...]}；每个部件合计100%，非零真实来源。material_options_verified=true只在Agent已逐项核材质控件唯一后声明。多部件或报告不明先留字段缺口，不把100%检查当报告适用确认。
- 附件：attachment value是每份{hash,source_ref}，需要平台规范/业务声明适用时另claim_sensitive=true及真实claim_approved；上传原件不等于审核证书。
- 文本text：保留原文。自定义属性按当前界面能力及本轮/部署已授权策略优先新建原描述；新建后独立读真实label/id，重新冻结再填。没有来源/资格不明/同名歧义不得自建避核。

skus是实际组合列表；每行spec字典保留源颜色/尺码/包装等类型名的对应组合，必须含spec_source_ref和本次正常控件已核spec_options_verified=true，不能仅凭脚本列表证明平台规格可用。price/stock/merchant_code按facts形态带来源/单位。没有SKU的类目可空列表，是否必须由页面识别；不得为了脚本方便制造规格。商家编码按当前客户明确采用的源商品编码规则与linkage_confirmed执行，不调整ERP/库存系统。额外size_remark保留原体重文本，weight_range/height_range为带来源单位的两端点；spec_image含hash、source_ref、style_key、color逐色绑定。素材排序从明确source order，不采用名称相似判断款式归属。

## 全款尺码与图序冻结（0.1.4）

packet另记full_style_skus（完整款式资料，供SKU选择和商详图维护）、完整性/来源；skus只为本次实际售卖组合，size_media_rules.sizes按skus尺码去重/排序生成助手。全款未售尺码不列入助手，size_assistant_required替代旧size_assistant_full_required。本次客户已确认助手由实际SKU尺码生成。all_style_colors与完整性/来源仍取全款，首图单/多色判断不从售卖过滤后取。media_assets逐张含hash/source_ref/scope/style_key/role/source_order/enabled/brands及适用条件确认；当前只接受客户成品与保真适配，不自动合成。size_order例外带source_ref。缺图先不放，适用通用图照放；结果Base逐项反馈。此处JSON是技术快照，不替代客户Base维护源。

## verify输入

expected：shop/style_key/category、checks字典。checks在保存前从允许计划与保存前正常回读确定；不把后读变化改进expected。actual：published=false、list{complete,matches[{id,shop,status}]}, edit{id,shop,style_key,category,url}, observed{检查键:真实值}, platform_defaults[]。

observed必须来自重新打开草稿后的独立Browser Use读取，不复制expected。明细控件不同类布局不同，按当前真实标签/列头映射；原文件值不当actual。list.complete是当前匹配范围完整，不是笼统全店历史完整。只看到提示或一次空列表不能填写true。

packet.coverage每项{key,has_source,business_required,source_ref}，所有有源字段与业务必需项列入；SKU项用颜色尺码实际键定位，含编码/价格/备注/规格图与尺码助手。expected.required_coverage沿用保存前清单；actual.coverage按key写{status,evidence_ref,reason}，status=filled_verified/pending_customer/blocked_control/source_missing/customer_skip。filled_verified须同时存在真实observed值和expected检查；pending_customer须asked=true/question_ref，customer_skip须decision_ref。缺项不静默省略。自定义动作含当前allow_custom/custom_entry_source_ref与custom_option_authorization{enabled,shop,source_ref}，计划只生成动作，未新建回读ID前不得保存过门禁。

验证脚本输出entity_verified和content_passed分别表示身份实体确认/字段一致；任何差异如实报告，未读不等于空。stock来源缺且平台回读默认0，保存在platform_defaults，不能把0加入客户facts或作为计划一致字段。
