"""POST every sample to the intake webhook and save the returned records.

Usage: python scripts/run_samples.py [base_url] [samples.json] [records.json]
Default base_url: https://arcvault.loubalab.com
Needs the intake API key in env ARCVAULT_API_KEY (sent as header X-API-Key).
"""
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
base = (sys.argv[1] if len(sys.argv) > 1 else "https://arcvault.loubalab.com").rstrip("/")
samples_path = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "samples/samples.json"
out_path = Path(sys.argv[3]) if len(sys.argv) > 3 else ROOT / "output/records.json"
api_key = os.environ.get("ARCVAULT_API_KEY") or sys.exit("set ARCVAULT_API_KEY (intake API key)")

records = []
for i, sample in enumerate(json.loads(samples_path.read_text(encoding="utf-8")), 1):
    req = urllib.request.Request(f"{base}/webhook/intake", data=json.dumps(sample).encode(),
                                 headers={"Content-Type": "application/json", "User-Agent": "arcvault-samples",
                                          "X-API-Key": api_key})
    rec = json.loads(urllib.request.urlopen(req, timeout=120).read())
    records.append(rec)
    print(f"{i}. {rec['category']:<18} {rec['priority'] or '-':<6} conf={rec['confidence']} "
          f"-> {rec['queue']:<11} {','.join(rec['escalation_reasons'])}")
    time.sleep(8)  # Groq free tier: 8k tokens/min

out_path.parent.mkdir(exist_ok=True)
out_path.write_text(json.dumps(records, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print("wrote", out_path)
