# 豆包调用 Playwright 的链路（2026-11-30 实测；2026-12-01 绑定顺序调整）

## 结论

- 在**豆包工作客户端**里，下面两种写法都能绑定浏览器工具，实测 `用 browser_tabs 列出当前标签页` 均返回 `0（当前）：about:blank`：

  ```
  [Playwright](plugin://356955648002?type=5&plugin_version=1.0.10) 具体需求……
  [Playwright 浏览器自动化](skill://playwright-browser-automation?type=5&id=356699137282) 具体需求……
  ```

  **默认用第一种（`@` 艾特【Playwright】插件，`plugin://356955648002`）**；插件调不出浏览器时，才回退第二种（`/` 命令调出【Playwright 浏览器自动化】技能链接）。
- `doubao -p ...`（CLI 单次任务）**拿不到浏览器工具**：不带链接或只带技能链接，豆包回「连接器在当前运行时不可用」；带 `@playwright` 或 `plugin://` 链接，会话挂住无输出（bash 超时 124，stream-json 停在 SSE 通知后）。CLI 不能当浏览器执行入口；A 段（不需要浏览器）可继续用 CLI，B 段在客户端执行。

## B 段在豆包工作客户端的启动提示词

正文（两种绑定方式都适用）：

```
使用技能 doudian-listing-api（B 段），为刚处理完的款建抖店草稿。店铺我来登录，你基于当前登录态操作。
```

绑定方式二选一，放在正文前面：

```
① 默认：先在输入框用 @ 艾特【Playwright】插件，再粘贴正文发送。
② 回退：用 / 命令调出【Playwright 浏览器自动化】，再粘贴正文发送。
```

款式、项目文件夹、该款 Base 都从 A 段记在本机的记录里读（`python scripts/draft/resolve_base.py --style-code <款式编码> --folder <款目录>`；不带参数时按当前款/上一款回退），店铺以用户登录后页面显示的为准，都不用写进提示词；要处理别的款、换机器时才补上款式编码、项目文件夹、Base ID。已上传的款重跑时按 Base 的 `草稿ID` 打开原草稿更新，不新建。只建草稿，不发布。执行前先按下面的自检走。

批量填写需要连接器提供 `browser_run_code_unsafe`（部分版本叫 `browser_run_code`）。**该工具在豆包工作客户端是否可用尚未实测**；没有时停下报告。

## 自检（每次 B 段第一步）

1. 先试默认绑定：`@` 艾特【Playwright】插件后，`browser_tabs` 能返回标签页即通过。
2. 插件不可用（连接器不可用 / 工具不存在）时，回退 `/` 调出【Playwright 浏览器自动化】技能，再试 `browser_tabs`；两路都不通才停止并报告「Playwright 连接器未绑定」。
3. 不自行 `tool_search` 找替代，不改用 Aha Browser Use / computer_use。
4. 登录、验证码由用户处理，不读取 Cookie、存储、密码。
