#!/usr/bin/env python3
"""Alderline Steady Equity — live US equities bot for predicted-stocks-week-01.

Objective: maximize annualized MPPM(gamma=10) over five NYSE day splits.
Gamma 10 punishes variance hard, so the book is diversified, low-churn and
trend-gated rather than leveraged-lottery:

- Universe: 24 liquid large caps / index ETFs.
- Score: 5-day momentum + intraday relative strength vs SPY, vol-penalized.
- Exposure gate from SPY trend: uptrend -> ~100% gross long top 10;
  neutral -> 60% long top 8; downtrend -> market-neutral 20/20 long/short.
- Rebalance twice a day (10:00 and 14:30 ET), trade only deltas > 1.5% equity.
- Risk check 15:45 ET: cut names down >2% on the day; halve book if the
  day is down >1.2%. Final session: trim to 30% gross by 15:30 ET.
- Every order tagged mf1.<commit8>.<n>. Slots retry quote fetches inside the
  slot and are marked done only after the rebalance actually ran.
Env: CT_API_KEY, RACE_COMMIT8, BOT_STATE (path), optional ONCE=1, DRY_RUN=1.
"""
import json, math, os, subprocess, sys, time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg")
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36"
ET = ZoneInfo("America/New_York")
UNIVERSE = ["SPY","QQQ","AAPL","MSFT","NVDA","AMZN","META","GOOGL","AVGO","TSLA",
            "AMD","JPM","XOM","UNH","LLY","COST","NFLX","PLTR","MU","BAC",
            "WMT","HD","PG","MA"]
SESSIONS = {  # date -> (open, close) ET; 24 Dec early close
    "2026-12-23": ("09:30", "16:00"), "2026-12-24": ("09:30", "13:00"),
    "2026-12-28": ("09:30", "16:00"), "2026-12-29": ("09:30", "16:00"),
    "2026-12-30": ("09:30", "16:00"),
}
FINAL_DAY = "2026-12-30"

def log(*a):
    print(datetime.now(ET).strftime("%Y-%m-%d %H:%M:%S ET"), *a, flush=True)

def curl_json(url, key=None, payload=None, timeout=30):
    cmd = ["curl", "-sS", "-m", str(timeout), "-A", UA, "-H", "Accept: application/json"]
    if key:
        cmd += ["-H", f"Authorization: Bearer {key}"]
    if payload is not None:
        cmd += ["-H", "Content-Type: application/json", "-X", "POST", "-d", json.dumps(payload)]
    cmd.append(url)
    out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 10)
    if out.returncode != 0 or not out.stdout.strip():
        raise RuntimeError(f"curl rc={out.returncode} {out.stderr[:160]}")
    return json.loads(out.stdout)

class Bot:
    def __init__(self):
        self.key = os.environ["CT_API_KEY"]
        self.commit8 = os.environ["RACE_COMMIT8"].lower()
        assert len(self.commit8) == 8
        self.state_path = os.environ.get("BOT_STATE", "bot-state.json")
        self.dry = os.environ.get("DRY_RUN") == "1"
        self.state = {"seq": 0, "done": [], "day_start_equity": {}, "fills_seen": 0}
        if os.path.exists(self.state_path):
            try:
                self.state.update(json.load(open(self.state_path)))
            except Exception as e:
                log("state load failed, starting fresh:", e)

    def save(self):
        tmp = self.state_path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.state, f)
        os.replace(tmp, self.state_path)

    # ---- predicted.gg ----
    def account(self):
        return curl_json(f"{API}/v1/account", self.key)

    def positions(self):
        d = curl_json(f"{API}/v1/positions", self.key)
        items = d.get("items", d if isinstance(d, list) else [])
        out = {}
        for p in items:
            qty = float(p.get("qty", 0) or 0)
            mark = p.get("mark_price") or p.get("avg_entry_price") or 0
            if qty:
                out[p["symbol"]] = {"qty": qty, "mark": float(mark or 0),
                                    "value": qty * float(mark or 0)}
        return out

    def order(self, symbol, side, notional=None, qty=None):
        self.state["seq"] += 1
        cid = f"mf1.{self.commit8}.{self.state['seq']}"
        body = {"client_order_id": cid, "symbol": symbol, "asset_class": "stock",
                "side": side, "type": "market", "time_in_force": "day"}
        if notional is not None:
            body["notional"] = f"{notional:.2f}"
        else:
            body["qty"] = f"{qty:.6f}"
        if self.dry:
            log("DRY", body); self.save(); return {"dry": True}
        for attempt in range(3):
            try:
                r = curl_json(f"{API}/v1/orders", self.key, body)
                log("ORDER", cid, side, symbol, body.get("notional") or body.get("qty"),
                    "->", json.dumps(r)[:220])
                self.save()
                return r
            except Exception as e:
                log("order attempt", attempt + 1, "failed", cid, e)
                time.sleep(5)
        self.save()
        return None

    # ---- market data (Yahoo chart, retried, two hosts) ----
    def chart(self, symbol):
        last = None
        for host in ("query1", "query2"):
            url = (f"https://{host}.finance.yahoo.com/v8/finance/chart/{symbol}"
                   "?interval=15m&range=5d&includePrePost=false")
            try:
                d = curl_json(url, timeout=20)
                res = d["chart"]["result"][0]
                stamps = res.get("timestamp", [])
                raw = res["indicators"]["quote"][0]["close"]
                pairs = [(t, c) for t, c in zip(stamps, raw) if c]
                closes = [c for _, c in pairs]
                meta = res.get("meta", {})
                if len(closes) >= 20:
                    by_day = {}
                    for t, c in pairs:
                        by_day[datetime.fromtimestamp(t, ET).strftime("%Y-%m-%d")] = c
                    days = sorted(by_day)
                    prev_close = by_day[days[-2]] if len(days) >= 2 else closes[0]
                    return {"closes": closes,
                            "price": float(meta.get("regularMarketPrice") or closes[-1]),
                            "prev_close": float(prev_close)}
            except Exception as e:
                last = e
        raise RuntimeError(f"chart {symbol}: {last}")

    def fetch_all(self):
        data = {}
        for sym in UNIVERSE:
            for attempt in range(3):
                try:
                    data[sym] = self.chart(sym); break
                except Exception as e:
                    log("quote retry", sym, attempt + 1, e); time.sleep(10)
        return data

    # ---- strategy ----
    def targets(self, data, equity):
        spy = data.get("SPY")
        if not spy:
            return None, "no SPY"
        spy_day = spy["price"] / spy["prev_close"] - 1
        spy_5d = spy["closes"][-1] / spy["closes"][0] - 1
        scored = []
        for sym, d in data.items():
            if sym in ("SPY", "QQQ"):
                continue
            c = d["closes"]
            mom5 = c[-1] / c[0] - 1
            day = d["price"] / d["prev_close"] - 1
            rets = [c[i] / c[i-1] - 1 for i in range(1, len(c))]
            vol = math.sqrt(sum(r*r for r in rets) / len(rets)) * math.sqrt(26)
            score = 0.6 * mom5 + 0.4 * (day - spy_day) - 0.5 * max(0.0, vol - 0.02)
            scored.append((score, sym, day, vol))
        scored.sort(reverse=True)
        if len(scored) < 12:
            return None, f"only {len(scored)} scored"
        if spy_day > 0.001 and spy_5d > -0.005:
            mode, longs, shorts, gross = "uptrend", scored[:10], [], 1.00
        elif spy_day < -0.004 or spy_5d < -0.02:
            mode, longs, shorts, gross = "downtrend", scored[:5], scored[-5:], 0.40
        else:
            mode, longs, shorts, gross = "neutral", scored[:8], [], 0.60
        tgt = {}
        if longs:
            w = gross * (0.5 if shorts else 1.0) / len(longs)
            for _, sym, _, _ in longs:
                tgt[sym] = min(w, 0.12) * equity
        if shorts:
            w = gross * 0.5 / len(shorts)
            for _, sym, _, _ in shorts:
                tgt[sym] = -min(w, 0.08) * equity
        info = (f"{mode} spy_day={spy_day:+.3%} spy_5d={spy_5d:+.3%} "
                f"top={[s for _, s, _, _ in scored[:5]]} bottom={[s for _, s, _, _ in scored[-3:]]}")
        return tgt, info

    def rebalance(self, scale=1.0):
        acct = self.account(); equity = float(acct["equity"])
        data = self.fetch_all()
        tgt, info = self.targets(data, equity)
        if tgt is None:
            log("rebalance skipped:", info); return False
        if scale != 1.0:
            tgt = {k: v * scale for k, v in tgt.items()}
        pos = self.positions()
        log(f"rebalance equity={equity:.2f} {info} targets=" +
            ",".join(f"{k}:{v/equity:+.1%}" for k, v in sorted(tgt.items())))
        min_trade = max(1200.0, 0.012 * equity)
        # sells / trims first, then buys
        orders = []
        for sym in sorted(set(tgt) | set(pos)):
            cur = pos.get(sym, {}).get("value", 0.0)
            delta = tgt.get(sym, 0.0) - cur
            if abs(delta) >= min_trade:
                orders.append((sym, delta, pos.get(sym, {}).get("qty", 0.0),
                               data.get(sym, {}).get("price", 0)))
        orders.sort(key=lambda o: o[1])
        placed = 0
        for sym, delta, qty, price in orders:
            if delta > 0:
                r = self.order(sym, "buy", notional=delta)
            else:
                sell_qty = min(abs(qty), abs(delta) / price) if qty > 0 and price else abs(delta) / price if price else 0
                if sell_qty <= 0:
                    continue
                r = self.order(sym, "sell", qty=sell_qty)
            if r:
                placed += 1
            time.sleep(1)
        log(f"rebalance done: {placed} orders")
        return True

    def risk_check(self):
        acct = self.account(); equity = float(acct["equity"])
        today = datetime.now(ET).strftime("%Y-%m-%d")
        start = self.state["day_start_equity"].get(today)
        pos = self.positions()
        data = self.fetch_all()
        acted = False
        for sym, p in list(pos.items()):
            d = data.get(sym)
            if d and p["qty"] > 0 and d["price"] / d["prev_close"] - 1 < -0.02:
                log("risk cut", sym, "day", f"{d['price']/d['prev_close']-1:+.2%}")
                self.order(sym, "sell", qty=p["qty"]); acted = True
        if start and equity / start - 1 < -0.012:
            log(f"daily loss {(equity/start-1):+.2%} -> halve book")
            for sym, p in list(self.positions().items()):
                if p["qty"] > 0:
                    self.order(sym, "sell", qty=p["qty"] / 2)
                elif p["qty"] < 0:
                    self.order(sym, "buy", notional=abs(p["value"]) / 2)
            acted = True
        log("risk check done, acted:", acted, "equity", f"{equity:.2f}")
        return True

    def flatten(self, frac=1.0):
        for sym, p in list(self.positions().items()):
            if p["qty"] > 0:
                self.order(sym, "sell", qty=p["qty"] * frac)
            elif p["qty"] < 0:
                self.order(sym, "buy", notional=abs(p["value"]) * frac)
        log("flatten frac", frac, "done")
        return True

    # ---- schedule ----
    def slots_for(self, date):
        if date not in SESSIONS:
            return []
        close = SESSIONS[date][1]
        if close == "13:00":
            return [("10:00", "rebalance"), ("12:15", "risk")]
        slots = [("10:00", "rebalance"), ("14:30", "rebalance"), ("15:45", "risk")]
        if date == FINAL_DAY:
            slots = [("10:00", "rebalance"), ("14:30", "rebalance"),
                     ("15:30", "trim"), ("15:50", "risk")]
        return slots

    def run_slot(self, kind):
        if kind == "rebalance":
            return self.rebalance()
        if kind == "risk":
            return self.risk_check()
        if kind == "trim":
            return self.flatten(0.7)
        return True

    def loop(self):
        log("Alderline bot start, commit8", self.commit8, "dry", self.dry)
        while True:
            try:
                now = datetime.now(ET)
                date = now.strftime("%Y-%m-%d")
                if date > FINAL_DAY:
                    log("race over"); return
                if date in SESSIONS and date not in self.state["day_start_equity"]:
                    try:
                        eq = float(self.account()["equity"])
                        self.state["day_start_equity"][date] = eq; self.save()
                        log("day start equity", date, eq)
                    except Exception as e:
                        log("day start equity failed", e)
                for hhmm, kind in self.slots_for(date):
                    slot_id = f"{date} {hhmm} {kind}"
                    if slot_id in self.state["done"]:
                        continue
                    slot_t = datetime.strptime(f"{date} {hhmm}", "%Y-%m-%d %H:%M").replace(tzinfo=ET)
                    close_t = datetime.strptime(f"{date} {SESSIONS[date][1]}", "%Y-%m-%d %H:%M").replace(tzinfo=ET)
                    if slot_t <= now < close_t - timedelta(minutes=3):
                        log("slot", slot_id, "firing")
                        ok = False
                        for attempt in range(6):
                            try:
                                ok = self.run_slot(kind)
                            except Exception as e:
                                log("slot error", slot_id, e); ok = False
                            if ok:
                                break
                            log("slot retry in 5m", slot_id, attempt + 1)
                            time.sleep(300)
                        if ok:
                            self.state["done"].append(slot_id); self.save()
                        else:
                            log("slot FAILED after retries", slot_id)
                            self.state["done"].append(slot_id + " FAILED"); self.save()
                if os.environ.get("ONCE") == "1":
                    return
                time.sleep(30)
            except Exception as e:
                log("loop error", e)
                if os.environ.get("ONCE") == "1":
                    return
                time.sleep(30)

if __name__ == "__main__":
    Bot().loop()
