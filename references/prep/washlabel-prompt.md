# 水洗标 OCR 指令（豆包技能"图片OCR验证"）

## 调用方式

- 每次调用只传 **一张** 水洗标图片。
- 指令原文（逐字使用）：

```
识别这张水洗标图片，仅输出json，不要解释和说明，不要代码块。
JSON 结构：
{
  "sections": [
    {
      "section": "段名，如 SHELL / 面料、RIB / 罗纹",
      "components": [
        {"chinese": "中文成分名", "english": "英文成分名", "percentage": "44.6%"}
      ]
    }
  ],
  "origin": {"raw_text": "产地原文", "status": "已验证 或 待确认"}
}
要求：percentage 为带 % 的字符串；看不清或被遮挡的内容不要猜测，origin.status 填"待确认"。
```

## 输出处理

- 同一张图不加"仅输出json"时，技能会返回 Markdown 表格加解释；因此指令必须保留"仅输出json，不要解释和说明，不要代码块"。
- 调用方拿到回复后，**任何无法解析为 JSON 的回复一律视为 OCR 失败**：对应字段进入缺项，不得猜测或手工补值。
- 原始输出由 `scripts/prep/core/ocr_adapter.py` 的 `adapt_ocr` 转换（容错剥离代码块、截取首尾花括号；段名按 `resources/config/section-map.json` 映射：面料/SHELL → 主面料，里/LINING/罗纹/RIB → 里料；未映射段名进待确认，不写入），再交给 `scripts/prep/core/materials.py` 的 `validate_parts` 校验（每件成分比例之和须为 100，百分比无法解析则阻塞）。
- `origin.status` 为"待确认"时不采用 OCR 产地，改用默认值并标明依据。
- 样例输出见 `resources/examples/washlabel-sample.json`。
