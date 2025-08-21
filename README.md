## Google Sheets 问答 Agent（Kimi k2 + Tools）

该 Agent 使用 Kimi k2 的工具调用功能，连接 Google Sheets API，根据用户问题查询指定表格并返回答案。

参考文档：
- Kimi 工具调用说明：[`platform.moonshot.cn/docs/api/tool_use`](https://platform.moonshot.cn/docs/api/tool_use)
- Google Sheets API `spreadsheets.get`/`values.get`：[`google-developers.gonglchuangl.net/.../spreadsheets/get`](https://google-developers.gonglchuangl.net/workspace/sheets/api/reference/rest/v4/spreadsheets/get?apix=true&%3Bhl=zh-cn&hl=zh-cn#http-request)

### 1. 准备环境
在项目目录创建 `env.local`（或使用系统环境变量）：

```
MOONSHOT_API_KEY=你的_kimi_api_key
MOONSHOT_BASE_URL=https://api.moonshot.cn/v1
MOONSHOT_MODEL=kimi-k2

SHEETS_API_KEY=你的_google_sheets_api_key
SPREADSHEET_ID=你的_spreadsheet_id
SHEET_TITLE=工作表1
```

安装依赖：
```bash
pip install -r requirements.txt
```

### 2. 运行
```bash
python agent.py "帮我查第3行"
```

### 2.1 启动网页（Chatbot）
```bash
pip install -r requirements.txt
python app.py
```
打开浏览器访问：`http://localhost:8000`

### 3. 工作方式
- Agent 会让 LLM 自动决定是否调用以下工具：
  - `sheets_list_titles`: 列出工作表标题
  - `sheets_values_get`: 按 A1 范围读取数据（如 `工作表1!3:3` 或 `工作表1!A1:D10`）
  - `sheets_find_rows`: 在 `A:Z` 内做关键词行筛选
- 工具执行通过 Google Sheets API 完成，并返回 JSON 给模型组织中文回答。

### 4. 注意事项
- 仅使用 API Key 读取时，表格需对“拥有链接的任何人可查看”。否则需换 OAuth 流程。
- 需确保 `SPREADSHEET_ID`、`SHEET_TITLE` 正确；可用 `sheets_list_titles` 工具列出再确认。


