"""Call Groq directly with the prompt + schema on each sample (no n8n). Used to iterate on the prompt.

Usage (on the VPS): python3 prompt_probe.py <dir with system.md schema.json samples.json> <api key file>
"""
import json
import sys
import urllib.request
from pathlib import Path

MODEL = "openai/gpt-oss-120b"

d, key_file = Path(sys.argv[1]), Path(sys.argv[2])
system = (d / "system.md").read_text()
schema = json.loads((d / "schema.json").read_text())
key = key_file.read_text().strip()

for i, s in enumerate(json.loads((d / "samples.json").read_text()), 1):
    body = {
        "model": MODEL,
        "temperature": 0,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": f'Source: {s["source"]}\nMessage:\n"""{s["message"]}"""'},
        ],
        "response_format": {"type": "json_schema", "json_schema": {"name": "triage", "strict": True, "schema": schema}},
    }
    req = urllib.request.Request(
        "https://api.groq.com/openai/v1/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json", "User-Agent": "arcvault-probe"},
    )
    try:
        out = json.loads(urllib.request.urlopen(req, timeout=60).read())
        print(i, out["choices"][0]["message"]["content"])
    except urllib.error.HTTPError as e:
        print(i, "HTTP", e.code, e.read().decode()[:300])
