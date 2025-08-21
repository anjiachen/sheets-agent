import os
from flask import Flask, request, jsonify, render_template

# Import the agent (it loads env and provides chat())
from agent import KimiAgent


app = Flask(__name__, template_folder="templates", static_folder="static")

# Create a single agent instance (stateless across requests)
_agent = KimiAgent()


@app.get("/")
def index():
    return render_template("index.html")


@app.post("/chat")
def chat_api():
    try:
        data = request.get_json(force=True, silent=True) or {}
        message = data.get("message", "").strip()
        if not message:
            return jsonify({"error": "缺少 message"}), 400
        reply = _agent.chat(message)
        return jsonify({"reply": reply})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.get("/healthz")
def healthz():
    return jsonify({"ok": True})


if __name__ == "__main__":
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8000"))
    debug = bool(int(os.getenv("DEBUG", "1")))
    app.run(host=host, port=port, debug=debug)


