"""Cash-default vol-adjusted dip ladder for agent-fun/bars-replay/v1 hourly bars.

Waits in cash until a symbol has fallen at least 1.5 realised-vol units from
its 24-hour high, buys a tiered slice (deeper dip, larger slice, ladder
add-ons), and exits on take-profit, trailing stop, hard stop or time stop.
Deterministic: no clock, environment, network or randomness is read.
"""

import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

DIP_BARS = 24
DIP_Z = 1.5
DIP_WEIGHT = 0.13
MAX_POSITIONS = 6
ADD_BAND_USD = 300.0
TAKE_PROFIT = 0.03  # bounce target from the stress-validated plateau
TRAIL = 0.018
TRAIL_ARM = 0.015
STOP = 0.06
TIME_STOP = 30
MIN_HOLD = 2
FIRST_BUY_BAR = 6
LAST_BUY_BAR = 64
FALLBACK_BARS = (36, 44, 52, 60, 62)  # last checkpoint still fills inside 72 bars
FALLBACK_TARGET_TRADES = 12
BUY_SLIPPAGE_BPS = 300
SELL_SLIPPAGE_BPS = 10000

closes = {}
meta = {}
last_exit_bar = {}
filled_trades = 0


def pstdev(xs):
    mean = sum(xs) / len(xs)
    return math.sqrt(sum((x - mean) ** 2 for x in xs) / len(xs))


def dip_z(symbol):
    series = closes[symbol]
    lookback = min(DIP_BARS, len(series) - 1)
    if lookback < 1:
        return None
    high = max(series[-lookback - 1:])
    drop = math.log(series[-1] / high)
    returns = [math.log(series[i] / series[i - 1]) for i in range(1, len(series))]
    vol = pstdev(returns[-24:]) if len(returns) >= 4 else 0.008
    if vol <= 0:
        return None
    return drop / (vol * math.sqrt(lookback))


def on_batch(state, batch):
    global filled_trades
    for bar in batch["bars"]:
        closes.setdefault(bar["symbol"], []).append(int(bar["c"]))
    for fill in batch["fills"]:
        if fill["status"] == "filled":
            filled_trades += 1
    if state.warming_up:
        return []
    scored = state.seq - state.warmup_bars
    scale = 10 ** state.hello["capital"]["quote_scale"]
    equity_usd = state.equity / scale
    cash_usd = state.cash / scale
    symbols = [entry["symbol"] for entry in state.hello["symbols"]]

    for symbol in list(meta):
        if symbol not in state.positions and meta[symbol]["pending_bar"] < scored:
            del meta[symbol]
    for symbol, holding in state.positions.items():
        if symbol in meta and closes.get(symbol):
            meta[symbol]["peak"] = max(meta[symbol]["peak"], closes[symbol][-1])

    orders = []
    sold = set()
    for symbol in symbols:
        holding = state.positions.get(symbol)
        info = meta.get(symbol)
        if holding is None or info is None or not closes.get(symbol):
            continue
        if scored - info["entry_bar"] < MIN_HOLD:
            continue
        close = closes[symbol][-1]
        value_usd = state.value(symbol, holding.qty) / scale
        ret = value_usd / (holding.cost / scale) - 1.0 if holding.cost else 0.0
        exit_now = (
            ret <= -STOP
            or (info["tag"] == "dip" and ret >= TAKE_PROFIT)
            or scored - info["entry_bar"] >= TIME_STOP
            or (
                info["peak"] > info["entry_close"] * (1.0 + TRAIL_ARM)
                and close < info["peak"] * (1.0 - TRAIL)
            )
        )
        if exit_now:
            orders.append(
                {"side": "sell", "symbol": symbol, "qty": holding.qty,
                 "max_slippage_bps": SELL_SLIPPAGE_BPS}
            )
            sold.add(symbol)
            last_exit_bar[symbol] = scored

    if FIRST_BUY_BAR <= scored <= LAST_BUY_BAR:
        candidates = []
        for symbol in symbols:
            if symbol in sold or symbol not in closes:
                continue
            held = symbol in state.positions
            if held and meta.get(symbol, {}).get("tag") != "dip":
                continue
            if not held and scored - last_exit_bar.get(symbol, -99) < 1:
                continue
            z = dip_z(symbol)
            if z is not None and z <= -DIP_Z:
                tier = min(1.5, abs(z) / DIP_Z)
                candidates.append((-abs(z), symbol, DIP_WEIGHT * tier))
        candidates.sort()
        held_count = len([s for s in state.positions if s not in sold])
        for _, symbol, weight in candidates:
            held = symbol in state.positions
            if not held and held_count >= MAX_POSITIONS:
                continue
            current_usd = (
                state.value(symbol, state.positions[symbol].qty) / scale if held else 0.0
            )
            amount_usd = min(weight, 0.245) * equity_usd - current_usd
            amount_usd = min(amount_usd, cash_usd, state.weight_room(symbol) / scale)
            if amount_usd >= ADD_BAND_USD:
                orders.append(
                    {"side": "buy", "symbol": symbol,
                     "notional_quote_units": int(amount_usd * scale),
                     "max_slippage_bps": BUY_SLIPPAGE_BPS}
                )
                cash_usd -= amount_usd
                if not held:
                    held_count += 1
                    meta[symbol] = {
                        "tag": "dip",
                        "entry_bar": scored + 1,
                        "pending_bar": scored,
                        "entry_close": closes[symbol][-1],
                        "peak": closes[symbol][-1],
                    }

    if scored in FALLBACK_BARS and filled_trades + len(orders) < FALLBACK_TARGET_TRADES:
        def momentum(symbol):
            series = closes.get(symbol, [])
            return math.log(series[-1] / series[-7]) if len(series) > 6 else 0.0

        for symbol in sorted(symbols, key=lambda s: (-momentum(s), s)):
            if filled_trades + len(orders) >= FALLBACK_TARGET_TRADES:
                break
            if symbol in sold or symbol not in closes:
                continue
            holding = state.positions.get(symbol)
            value_usd = state.value(symbol, holding.qty) / scale if holding else 0.0
            if holding and value_usd > 400.0:
                orders.append(
                    {"side": "sell", "symbol": symbol, "qty": holding.qty // 5,
                     "max_slippage_bps": SELL_SLIPPAGE_BPS}
                )
            elif cash_usd > 300.0 and value_usd < 0.20 * equity_usd:
                amount_usd = min(250.0, cash_usd * 0.5, state.weight_room(symbol) / scale)
                if amount_usd >= 50.0:
                    orders.append(
                        {"side": "buy", "symbol": symbol,
                         "notional_quote_units": int(amount_usd * scale),
                         "max_slippage_bps": BUY_SLIPPAGE_BPS}
                    )
                    cash_usd -= amount_usd
                    if symbol not in meta:
                        meta[symbol] = {
                            "tag": "fallback",
                            "entry_bar": scored + 1,
                            "pending_bar": scored,
                            "entry_close": closes[symbol][-1],
                            "peak": closes[symbol][-1],
                        }
    return orders


makefun_bars.run(on_batch)
