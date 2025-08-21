import os
import json
import sys
import time
from typing import Any, Dict, List, Optional

import requests
from dotenv import load_dotenv


load_dotenv()
# Also try load env.local in current directory (in case dotfiles are restricted)
try:
    load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), "env.local"), override=False)
except Exception:
    pass


MOONSHOT_API_KEY = os.getenv("MOONSHOT_API_KEY") or os.getenv("KIMI_API_KEY")
MOONSHOT_BASE_URL = os.getenv("MOONSHOT_BASE_URL", "https://api.moonshot.cn/v1")
MOONSHOT_MODEL = os.getenv("MOONSHOT_MODEL", "kimi-k2")
MAX_TOOL_CALL_ROUNDS = int(os.getenv("MAX_TOOL_CALL_ROUNDS", "12"))
SHEETS_MAX_ROWS_ENV = int(os.getenv("SHEETS_MAX_ROWS", "5000"))

SHEETS_API_KEY = os.getenv("SHEETS_API_KEY")
SPREADSHEET_ID = os.getenv("SPREADSHEET_ID")
DEFAULT_SHEET_TITLE = os.getenv("SHEET_TITLE", "工作表1")


class KimiAgent:
    """A minimal function-calling agent using Kimi k2 with Google Sheets tools."""

    def __init__(self) -> None:
        if not MOONSHOT_API_KEY:
            raise RuntimeError(
                "Missing MOONSHOT_API_KEY. Please set it in environment or .env"
            )
        if not SHEETS_API_KEY:
            raise RuntimeError(
                "Missing SHEETS_API_KEY. Please set it in environment or .env"
            )
        self.max_tool_rounds = MAX_TOOL_CALL_ROUNDS
        if not SPREADSHEET_ID:
            raise RuntimeError(
                "Missing SPREADSHEET_ID. Please set it in environment or .env"
            )

    # ----------------------
    # Google Sheets helpers
    # ----------------------
    def _sheets_list_titles(self) -> List[str]:
        url = (
            f"https://sheets.googleapis.com/v4/spreadsheets/{SPREADSHEET_ID}"
            f"?fields=sheets(properties(title))&key={SHEETS_API_KEY}"
        )
        resp = requests.get(url, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        titles = [s["properties"]["title"] for s in data.get("sheets", [])]
        return titles

    def _sheets_values_get(
        self, a1_range: str, value_render_option: str = "UNFORMATTED_VALUE"
    ) -> Dict[str, Any]:
        # a1_range can include the sheet title (e.g., 工作表1!A1:D10 or 工作表1!3:3)
        url = (
            f"https://sheets.googleapis.com/v4/spreadsheets/{SPREADSHEET_ID}/values/{requests.utils.quote(a1_range, safe='!:/')}"
            f"?valueRenderOption={value_render_option}&key={SHEETS_API_KEY}"
        )
        resp = requests.get(url, timeout=60)
        resp.raise_for_status()
        return resp.json()

    def _sheets_find_rows(
        self,
        query: str,
        sheet_title: Optional[str] = None,
        columns_a1: str = "A:Z",
        max_rows: int = SHEETS_MAX_ROWS_ENV,
        max_hits: int = 5,
        require_all: bool = False,
        expand_synonyms: bool = True,
    ) -> Dict[str, Any]:
        """
        Fuzzy search over a sheet range with optional synonym expansion.
        Scores rows by number of matched terms and returns top-N.
        """
        def normalize(text: str) -> str:
            if not isinstance(text, str):
                text = str(text)
            # remove spaces and common punctuation for looser matching
            for ch in [" ", "\u3000", "\t", "\n", ",", ".", ";", ":", "-", "_", "/", "\\", "|", "(" , ")", "[", "]", "{", "}"]:
                text = text.replace(ch, "")
            return text.lower()

        def expand_terms(q: str) -> List[str]:
            terms: List[str] = []
            q = q.strip()
            if not q:
                return terms
            # split by spaces/commas; keep original as well
            raw_parts = [p for p in [t.strip() for t in q.replace("/", " ").replace(",", " ").split()] if p]
            terms.extend(raw_parts)
            # minimal bilingual synonym map for cosmetics
            synonym_map = {
                # product forms
                "cleanser": ["洁面", "洗面奶", "洁面乳"],
                "face wash": ["洁面", "洗面奶", "洁面乳"],
                "toner": ["爽肤水", "化妆水"],
                "serum": ["精华"],
                "cream": ["面霜", "乳霜"],
                # effects
                "whitening": ["美白", "提亮", "亮肤", "焕亮", "淡斑", "祛黄"],
                "brightening": ["提亮", "亮肤", "焕亮", "美白"],
                "hydrating": ["补水", "保湿"],
                "moisturizing": ["保湿", "滋润"],
                "anti-aging": ["抗老", "抗皱", "紧致"],
                "soothing": ["舒缓", "修护", "修复"],
                "acne": ["祛痘", "控痘", "抗痘"],
            }
            zh_map = {
                "洁面": ["洗面奶", "洁面乳"],
                "美白": ["提亮", "亮肤", "焕亮", "淡斑", "祛黄"],
                "提亮": ["美白", "亮肤", "焕亮"],
                "保湿": ["补水", "滋润"],
                "修护": ["修复", "舒缓"],
            }
            if expand_synonyms:
                for part in list(raw_parts):
                    key = part.lower()
                    if key in synonym_map:
                        terms.extend(synonym_map[key])
                    # also map simple english nouns
                for part in list(raw_parts):
                    if part in zh_map:
                        terms.extend(zh_map[part])
            # de-duplicate while preserving order
            seen = set()
            uniq: List[str] = []
            for t in terms:
                if t not in seen:
                    seen.add(t)
                    uniq.append(t)
            return uniq

        sheet = sheet_title or DEFAULT_SHEET_TITLE
        a1 = f"{sheet}!{columns_a1}"
        # Limit by rows with a reasonable cap
        a1_limited = f"{sheet}!{columns_a1[:1]}1:{columns_a1[:1]}{max_rows}" if ":" in columns_a1 else f"{sheet}!A1:Z{max_rows}"
        # But we need all columns; construct properly
        if ":" in columns_a1:
            col_start, col_end = columns_a1.split(":", 1)
            a1_limited = f"{sheet}!{col_start}1:{col_end}{max_rows}"
        else:
            a1_limited = f"{sheet}!A1:Z{max_rows}"

        data = self._sheets_values_get(a1_limited)
        values = data.get("values", [])
        terms = expand_terms(query)
        terms_norm = [normalize(t) for t in terms] if terms else [normalize(query)]
        results: List[Dict[str, Any]] = []
        for idx, row in enumerate(values, start=1):
            row_text = "\t".join(str(c) for c in row)
            row_norm = normalize(row_text)
            if require_all:
                matched = all(tn in row_norm for tn in terms_norm)
                score = sum(1 for tn in terms_norm if tn in row_norm)
            else:
                score = sum(1 for tn in terms_norm if tn in row_norm)
                matched = score > 0
            if matched:
                results.append({"row": idx, "values": row, "score": score})
        # sort by score desc then row asc
        results.sort(key=lambda x: (-x.get("score", 0), x.get("row", 0)))
        # If no match, degrade by trying simpler terms (first Chinese/effect nouns)
        if not results and terms:
            degrade_pool = [
                t for t in terms
                if len(t) <= 4 or t in ["美白", "提亮", "亮肤", "焕亮", "淡斑", "祛黄", "洁面", "洗面奶", "洁面乳", "面霜", "精华"]
            ]
            tried: List[str] = []
            for simple in degrade_pool:
                if simple in tried:
                    continue
                tried.append(simple)
                tn = normalize(simple)
                for idx, row in enumerate(values, start=1):
                    row_text = "\t".join(str(c) for c in row)
                    if tn in normalize(row_text):
                        results.append({"row": idx, "values": row, "score": 1, "degraded_from": query, "term": simple})
                        break

        return {
            "sheet": sheet,
            "query": query,
            "terms": terms,
            "matches": results[: max_hits],
            "scanned_rows": len(values),
        }

    # ----------------------
    # Tool execution router
    # ----------------------
    def execute_tool(self, name: str, arguments: Dict[str, Any]) -> str:
        try:
            if name == "sheets_list_titles":
                titles = self._sheets_list_titles()
                return json.dumps({"titles": titles})
            if name == "sheets_values_get":
                a1_range = arguments.get("a1_range")
                value_render_option = arguments.get(
                    "value_render_option", "UNFORMATTED_VALUE"
                )
                if not a1_range:
                    raise ValueError("a1_range is required")
                res = self._sheets_values_get(
                    a1_range=a1_range, value_render_option=value_render_option
                )
                return json.dumps(res)
            if name == "sheets_find_rows":
                query = arguments.get("query")
                sheet_title = arguments.get("sheet_title")
                columns_a1 = arguments.get("columns_a1", "A:Z")
                max_rows = int(arguments.get("max_rows", 2000))
                max_hits = int(arguments.get("max_hits", 5))
                if not query:
                    raise ValueError("query is required")
                res = self._sheets_find_rows(
                    query=query,
                    sheet_title=sheet_title,
                    columns_a1=columns_a1,
                    max_rows=max_rows,
                    max_hits=max_hits,
                )
                return json.dumps(res, ensure_ascii=False)
        except Exception as e:
            return json.dumps({"error": str(e)})
        return json.dumps({"error": f"Unknown tool: {name}"})

    # ----------------------
    # Chat with function calling
    # ----------------------
    def chat(self, user_query: str) -> str:
        messages: List[Dict[str, Any]] = [
            {
                "role": "system",
                "content": (
                    "You are a product advisor. Primary evidence comes from a Google Sheet queried via tools.\n"
                    "Objectives:\n"
                    "- Give decisive, practical recommendations in clear, concise English.\n"
                    "- First, search the sheet with tools and cite what you found (e.g., product name, record number).\n"
                    "- Do NOT fabricate products. Only output items that exist in the sheet.\n"
                    "- If no results, degrade the query into simpler Chinese keywords and re-search with tools; if still none, say the sheet has no matches and ask for alternative keywords.\n"
                    "- Prefer bullet points; keep to the point; avoid tool/process details.\n"
                    "- Ask at most 1–2 clarifying questions only when essential, otherwise proceed with reasonable assumptions.\n"
                    "- Never say you are only a spreadsheet tool; you are a product consultant who uses the sheet as evidence.\n"
                    "Multilingual search & reply policy:\n"
                    "- Detect the user's language L.\n"
                    "- When querying the sheet (which is in Simplified Chinese), translate keywords into Simplified Chinese first and use Chinese terms for all sheet searches; also try the original terms as fallback.\n"
                    "- Always answer in the user's language L."
                ),
            },
            {"role": "user", "content": user_query},
        ]

        tools = [
            {
                "type": "function",
                "function": {
                    "name": "sheets_list_titles",
                    "description": "列出该电子表格的所有工作表标题。",
                    "parameters": {"type": "object", "properties": {}},
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "sheets_values_get",
                    "description": (
                        "Read cells by A1 notation from Google Sheets. For a Chinese sheet title, include it, e.g., 工作表1!3:3 or 工作表1!A1:D10."
                    ),
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "a1_range": {
                                "type": "string",
                                "description": "A1 range including sheet title, e.g., 工作表1!A1:D10 or 工作表1!3:3.",
                            },
                            "value_render_option": {
                                "type": "string",
                                "enum": [
                                    "UNFORMATTED_VALUE",
                                    "FORMATTED_VALUE",
                                    "FORMULA",
                                ],
                                "default": "UNFORMATTED_VALUE",
                            },
                        },
                        "required": ["a1_range"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "sheets_find_rows",
                    "description": "Find rows containing keywords within A:Z of a sheet. IMPORTANT: If the user's language is not Chinese, translate keywords into Simplified Chinese before calling this tool.",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "query": {"type": "string", "description": "Keywords to search (use Simplified Chinese terms for best recall)."},
                            "sheet_title": {"type": "string"},
                            "columns_a1": {
                                "type": "string",
                                "default": "A:Z",
                            },
                            "max_rows": {"type": "integer", "default": 2000},
                            "max_hits": {"type": "integer", "default": 5},
                        },
                        "required": ["query"],
                    },
                },
            },
        ]

        # Up to N rounds of tool calls (configurable)
        for _ in range(self.max_tool_rounds):
            resp = requests.post(
                f"{MOONSHOT_BASE_URL}/chat/completions",
                headers={
                    "Authorization": f"Bearer {MOONSHOT_API_KEY}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": MOONSHOT_MODEL,
                    "messages": messages,
                    "tools": tools,
                    # Enable tool choice auto if Kimi supports; otherwise omit
                    "tool_choice": "auto",
                    "temperature": 0.2,
                },
                timeout=120,
            )
            resp.raise_for_status()
            data = resp.json()
            choice = data.get("choices", [{}])[0]
            message = choice.get("message", {})

            tool_calls = message.get("tool_calls") or []
            if not tool_calls:
                content = message.get("content", "")
                return content

            # Execute each tool call and append results
            messages.append(
                {
                    "role": "assistant",
                    "content": message.get("content") or "",
                    "tool_calls": tool_calls,
                }
            )

            for call in tool_calls:
                name = call.get("function", {}).get("name")
                arguments_raw = call.get("function", {}).get("arguments") or "{}"
                try:
                    arguments = json.loads(arguments_raw)
                except Exception:
                    arguments = {}
                result = self.execute_tool(name, arguments)
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": call.get("id", f"tool_{int(time.time())}"),
                        "name": name,
                        "content": result,
                    }
                )

        return f"对话工具调用轮次已达上限（{self.max_tool_rounds}）。请更具体地描述你的问题或缩小查询范围。"


def main() -> None:
    if len(sys.argv) < 2:
        print("用法: python agent.py '你的问题'")
        sys.exit(1)
    query = sys.argv[1]
    agent = KimiAgent()
    answer = agent.chat(query)
    print(answer)


if __name__ == "__main__":
    main()


