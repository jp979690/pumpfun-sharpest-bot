"""Sharpest paper-sprint bot: small, fast momentum round trips.

Idea in one breath: on pump.fun bonding curves, short bursts of buying
tend to continue for a little while and then die violently. So this bot
only rides the middle of a burst -- a coin whose price has already
risen a few percent over recent batches, with real SOL in the curve --
takes a small position, and leaves quickly: a tight stop-loss, a
modest take-profit, a trailing give-back cap, and a hard time stop.
Small size plus fast rotation is also what clears the guardrail of
round trips on at least twenty distinct coins without risking the
drawdown limit on any single rug.

Everything is deterministic: no clock, no randomness, sorted scans.
"""

import os
import sys
from collections import deque

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL

# --- sizing -------------------------------------------------------------
TARGET_BUY = SOL // 8            # 0.125 SOL a trade: many shots, none fatal
MIN_BUY = 12_000_000             # above the 0.01 SOL round-trip floor
MAX_POSITIONS = 5                # the harness cap, mirrored
CASH_FLOOR = SOL // 2            # never commit the last half SOL

# --- entry filters ------------------------------------------------------
MIN_REAL_QUOTE = 2 * SOL         # curve must hold real SOL, not just virtual
MAX_REAL_QUOTE = 120 * SOL       # late curves have little burst left
MIN_TRADES_SEEN = 6              # somebody else is trading it too
HISTORY = 24                     # batches of price memory per coin
RISE_MIN = 0.03                  # at least +3% across the window ...
RISE_MAX = 0.45                  # ... but not already vertical
RECENT_MIN = 0.005               # and still rising in the last few batches

# --- exits --------------------------------------------------------------
TAKE_PROFIT = 0.16               # bank +16% before the burst dies
STOP_LOSS = -0.09                # cut -9%; fees make deeper holes pointless
TRAIL_ARM = 0.08                 # once up 8%, protect the gain ...
TRAIL_GIVEBACK = 0.05            # ... sell if it gives back 5 points
TIME_STOP_BATCHES = 90           # a burst that stalls is over; rotate out
COOLDOWN_BATCHES = 240           # do not re-enter a coin we just left

price_history = {}   # mint -> deque of (batch_index, price)
entry_mark = {}      # mint -> dict(price, batch, peak)
traded_mints = set()  # coins we have already round-tripped or hold
cooldown_until = {}  # mint -> batch index when re-entry is allowed
batch_index = 0


def curve_price(curve):
    """Spot price in lamports per token unit, or None if unusable."""
    if curve.virtual_token_reserves <= 0 or curve.virtual_quote_reserves <= 0:
        return None
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def remember_prices(state):
    """Append this batch's spot price for every live curve we can see."""
    for mint in sorted(state.curves):
        curve = state.curves[mint]
        if curve.complete:
            continue
        price = curve_price(curve)
        if price is None:
            continue
        history = price_history.setdefault(mint, deque(maxlen=HISTORY))
        if not history or history[-1][0] != batch_index:
            history.append((batch_index, price))


def momentum(mint):
    """(window rise, recent rise) for a coin, or None without history."""
    history = price_history.get(mint)
    if not history or len(history) < 5:
        return None
    first_price = history[0][1]
    recent_price = history[-4][1]
    last_price = history[-1][1]
    if first_price <= 0 or recent_price <= 0:
        return None
    return last_price / first_price - 1.0, last_price / recent_price - 1.0


def position_value(state, mint):
    """Mark-to-market lamports of a holding at the current spot price."""
    holding = state.positions.get(mint)
    curve = state.curves.get(mint)
    if holding is None or curve is None:
        return None
    price = curve_price(curve)
    if price is None:
        return None
    return holding.token_amount * price


def exit_orders(state):
    """Sell anything that hit its profit, stop, trail, or time limit."""
    orders = []
    for mint in sorted(state.positions):
        holding = state.positions[mint]
        if holding.token_amount <= 0 or holding.cost_lamports <= 0:
            continue
        value = position_value(state, mint)
        if value is None:
            continue
        gain = value / holding.cost_lamports - 1.0
        mark = entry_mark.setdefault(
            mint, {"batch": batch_index, "peak": gain}
        )
        mark["peak"] = max(mark["peak"], gain)
        aged = batch_index - mark["batch"] >= TIME_STOP_BATCHES
        trailed = (
            mark["peak"] >= TRAIL_ARM
            and gain <= mark["peak"] - TRAIL_GIVEBACK
        )
        if gain >= TAKE_PROFIT or gain <= STOP_LOSS or trailed or aged:
            orders.append(
                {
                    "side": "sell",
                    "mint": mint,
                    "token_amount": holding.token_amount,
                    "max_slippage_bps": 800,
                }
            )
            cooldown_until[mint] = batch_index + COOLDOWN_BATCHES
            entry_mark.pop(mint, None)
    return orders


def candidate_score(state, mint):
    """Rank a possible entry; None means the coin fails a filter."""
    curve = state.curves[mint]
    if curve.complete or mint in state.positions:
        return None
    if batch_index < cooldown_until.get(mint, 0):
        return None
    if not MIN_REAL_QUOTE <= curve.real_quote_reserves <= MAX_REAL_QUOTE:
        return None
    if curve.trades < MIN_TRADES_SEEN:
        return None
    moves = momentum(mint)
    if moves is None:
        return None
    window_rise, recent_rise = moves
    if not RISE_MIN <= window_rise <= RISE_MAX:
        return None
    if recent_rise < RECENT_MIN:
        return None
    if state.max_buy_lamports(mint) < MIN_BUY:
        return None
    # Prefer fresh coins (the twenty-coin guardrail), then clean rises
    # that are strong but not vertical, then deeper real reserves.
    fresh_bonus = 0.0 if mint in traded_mints else 1.0
    shape = 1.0 - abs(window_rise - 0.15)
    depth = min(curve.real_quote_reserves / (40 * SOL), 1.0)
    return fresh_bonus * 10.0 + shape + depth * 0.25 + recent_rise


def entry_orders(state, slots_free):
    """Buy the best-scoring fresh momentum coins that fit the caps."""
    if slots_free <= 0:
        return []
    scored = []
    for mint in sorted(state.curves):
        score = candidate_score(state, mint)
        if score is not None:
            scored.append((score, mint))
    scored.sort(key=lambda pair: (-pair[0], pair[1]))
    orders = []
    budget = state.free_cash_lamports() - CASH_FLOOR
    for _score, mint in scored:
        if len(orders) >= slots_free or budget < MIN_BUY:
            break
        if mint in traded_mints and len(traded_mints) < 24:
            # Until the twenty-coin guardrail is safely covered, spend
            # every slot on a coin we have not round-tripped yet.
            continue
        cap = state.max_buy_lamports(mint)
        size = min(TARGET_BUY, cap * 95 // 100, budget)
        if size < MIN_BUY:
            continue
        orders.append(
            {
                "side": "buy",
                "mint": mint,
                "quote_lamports": size,
                "max_slippage_bps": 600,
            }
        )
        traded_mints.add(mint)
        entry_mark[mint] = {"batch": batch_index, "peak": 0.0}
        budget -= size + state.tx_fee_lamports()
    return orders


def on_batch(state, batch):
    """One reply per batch: exits first, then fill free slots."""
    global batch_index
    batch_index += 1
    remember_prices(state)
    orders = exit_orders(state)
    selling = {order["mint"] for order in orders}
    held_after = len([m for m in state.positions if m not in selling])
    pending_buys = sum(
        1 for p in state.pending.values() if p.order["side"] == "buy"
    )
    slots_free = MAX_POSITIONS - held_after - pending_buys
    orders.extend(entry_orders(state, slots_free))
    cap = state.hello["caps"]["max_orders_per_batch"]
    return orders[:cap]


if __name__ == "__main__":
    makefun_bot.run(on_batch)
