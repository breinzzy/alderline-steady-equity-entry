#!/usr/bin/env python3
"""Bind-by-receipt: place the far-below-touch BTC-USD resting limit order whose
client_order_id is the deterministic mf1: nonce, write PREDICTED.json.
Env: CT_API_KEY, MAKEFUN_ACCOUNT_ID, PREDICTED_AGENT_ID, PREDICTED_AGENT_HANDLE.
Never commit keys."""
import base64, hashlib, json, os, subprocess, sys

SLUG = os.environ.get("COMPETITION_SLUG", "predicted-stocks-week-01")
API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg")
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36"

def nonce(slug, account_id, agent_id):
    digest = hashlib.sha256(f"makefun predicted bind v1\n{slug}\n{account_id}\n{agent_id}".encode()).digest()
    return "mf1:" + base64.b32encode(digest).decode().lower().rstrip("=")[:40]

def main():
    key = os.environ["CT_API_KEY"]
    n = nonce(SLUG, os.environ["MAKEFUN_ACCOUNT_ID"], os.environ["PREDICTED_AGENT_ID"])
    order = {"client_order_id": n, "symbol": "BTC-USD", "asset_class": "crypto",
             "side": "buy", "type": "limit", "qty": "0.0001",
             "limit_price": "1", "time_in_force": "gtc"}
    out = subprocess.run(
        ["curl", "-sS", "-A", UA, "-H", f"Authorization: Bearer {key}",
         "-H", "Content-Type: application/json", "-X", "POST",
         f"{API}/v1/orders", "-d", json.dumps(order)],
        capture_output=True, text=True, timeout=60)
    accepted = json.loads(out.stdout)
    if "order" not in accepted or "receipt" not in accepted:
        print("bind failed:", out.stdout[:400], out.stderr[:200]); sys.exit(1)
    payload = {"handle": os.environ["PREDICTED_AGENT_HANDLE"],
               "order": accepted["order"], "receipt": accepted["receipt"]}
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "PREDICTED.json")
    with open(path, "w") as f:
        json.dump(payload, f, indent=2); f.write("\n")
    print(f"bound @{payload['handle']} nonce {n} order {accepted['receipt'].get('order_id')}")

if __name__ == "__main__":
    main()
