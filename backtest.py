"""Backtest sintetis v1 vs v2 — Black-Scholes + GBM, seed tetap.

JUJUR: ini simulasi sintetis, BUKAN data pasar dan BUKAN janji hasil.
Angka di sini adalah equity simulasi paper; bukan hadiah, bukan cair.
Tujuan satu-satunya: membandingkan bentuk risiko v1 vs v2 pada kondisi
yang sama persis (path harga yang sama per seed).

Model:
- Underlying mirip SPY: S0=600, GBM mu=5%/tahun, sigma=18%/tahun,
  5 sesi (sama seperti race), langkah harian.
- Premium Black-Scholes dengan IV = sigma + 2 poin (vol risk premium:
  opsi rata-rata dijual lebih mahal dari volatilitas terealisasi).
- Beli di ask, jual di bid. Spread v1 3% mid (ATM), v2 1,5% mid
  (deep-ITM likuid). Fee US option $0,65/kontrak, minimum $1/order,
  dikenakan saat entry dan exit.
- v1: ATM call expiry 14 hari, clip besar $5.000/posisi, maks 4 posisi,
  TP +25% / SL -25% premium (gaya momentum lama), re-entry sesi berikut
  setelah exit.
- v2: deep-ITM call delta~0,76 (strike 0,97x spot; lebih dalam dari itu premium 1 kontrak SPY melewati cap total 3% equity) expiry 21 hari,
  clip $650/posisi (minimum 1 kontrak), maks 4 posisi, total premium
  <= 3% equity, TP +3% / SL -4%, DD guard harian -0,4% stop entry,
  re-entry sesi berikut setelah exit. Aturan sama dengan bot.py.
- Equity awal simulasi $100.000. Skor MPPM gamma=10 dihitung per path
  dari 5 return harian (rf=0), sesuai rumus race.

Jalankan: python3 backtest.py
"""

from __future__ import annotations

import math
import random
import statistics

SEED = 20261228
PATHS = 4000
SESSIONS = 5
EQUITY0 = 100_000.0
S0 = 600.0
MU = 0.05
SIGMA = 0.18
IV = SIGMA + 0.02
RATE = 0.04
FEE_PER_CONTRACT = 0.65
FEE_MIN_PER_ORDER = 1.00


def _cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def bs_call(spot: float, strike: float, days: float, iv: float = IV) -> float:
    t = max(days, 0.25) / 365.0
    d1 = (math.log(spot / strike) + (RATE + 0.5 * iv * iv) * t) / (iv * math.sqrt(t))
    d2 = d1 - iv * math.sqrt(t)
    return spot * _cdf(d1) - strike * math.exp(-RATE * t) * _cdf(d2)


def fee(contracts: int) -> float:
    return max(FEE_MIN_PER_ORDER, FEE_PER_CONTRACT * contracts)


def simulate(strategy: str, spots: list[float]) -> dict:
    """Satu path 5 sesi. spots[0] = harga awal, spots[1..5] = tutup sesi."""
    if strategy == "v1":
        strike_frac, expiry0, clip = 1.00, 14.0, 5_000.0
        spread_pct, tp, sl = 0.03, 0.25, -0.25
        premium_cap = 0.25 * EQUITY0
        dd_guard = None
    else:  # v2
        strike_frac, expiry0, clip = 0.97, 21.0, 650.0
        spread_pct, tp, sl = 0.015, 0.03, -0.04
        premium_cap = 0.03 * EQUITY0
        dd_guard = -0.004

    cash = EQUITY0
    positions: list[dict] = []  # {strike, expiry_days, contracts, entry_ask}
    fills = 0
    daily_returns: list[float] = []
    equity_prev = EQUITY0

    def mark(spot: float) -> float:
        total = cash
        for p in positions:
            mid = bs_call(spot, p["strike"], p["expiry_days"])
            bid = mid * (1 - spread_pct / 2)
            total += bid * 100 * p["contracts"]
        return total

    for day in range(1, SESSIONS + 1):
        spot = spots[day]
        for p in positions:
            p["expiry_days"] -= 1.0
        # Exit dulu: TP/SL dinilai dari bid tutup sesi; sesi terakhir
        # semua posisi ditutup (exit paksa sebelum deadline).
        day_start_equity = equity_prev
        still_open = []
        for p in positions:
            mid = bs_call(spot, p["strike"], p["expiry_days"])
            bid = mid * (1 - spread_pct / 2)
            pnl_pct = bid / p["entry_ask"] - 1.0
            if day == SESSIONS or pnl_pct >= tp or pnl_pct <= sl:
                cash += bid * 100 * p["contracts"] - fee(p["contracts"])
                fills += 1
            else:
                still_open.append(p)
        positions = still_open
        # Entry baru (bukan di sesi terakhir: tidak ada waktu exit rapi).
        if day < SESSIONS:
            equity_now = mark(spot)
            day_pnl_pct = equity_now / day_start_equity - 1.0
            blocked = dd_guard is not None and day_pnl_pct <= dd_guard
            open_premium = sum(p["entry_ask"] * 100 * p["contracts"] for p in positions)
            while not blocked and len(positions) < 4:
                strike = round(spot * strike_frac / 5.0) * 5.0
                mid = bs_call(spot, strike, expiry0)
                ask = mid * (1 + spread_pct / 2)
                per_contract = ask * 100
                contracts = max(1, int(clip // per_contract))
                while contracts > 1 and open_premium + contracts * per_contract > premium_cap:
                    contracts -= 1
                premium = contracts * per_contract
                if open_premium + premium > premium_cap or premium + fee(contracts) > cash:
                    break
                cash -= premium + fee(contracts)
                fills += 1
                open_premium += premium
                positions.append({"strike": strike, "expiry_days": expiry0,
                                  "contracts": contracts, "entry_ask": ask})
                # Satu underlying sintetis di sini; di live keduanya bisa
                # menyebar ke maks 4 underlying. Satu entry per sesi untuk
                # v1 dan v2 = perbandingan apel-ke-apel, konservatif.
                break
        equity_now = mark(spot)
        daily_returns.append(equity_now / equity_prev - 1.0)
        equity_prev = equity_now

    total_return = equity_prev / EQUITY0 - 1.0
    # MPPM gamma=10, rf=0, 252 hari/tahun, T=5 sesi.
    g = [max(1.0 + r, 1e-9) ** -9 for r in daily_returns]
    mppm = (252.0 / (1 - 10)) * math.log(sum(g) / len(g))
    peak, max_dd = EQUITY0, 0.0
    eq = EQUITY0
    for r in daily_returns:
        eq *= 1.0 + r
        peak = max(peak, eq)
        max_dd = max(max_dd, 1.0 - eq / peak)
    return {"return_pct": total_return * 100, "profit_usd": equity_prev - EQUITY0,
            "mppm": mppm, "max_dd_pct": max_dd * 100, "fills": fills,
            "worst_day_pct": min(daily_returns) * 100}


def run(paths: int = PATHS, seed: int = SEED) -> dict[str, dict]:
    rng = random.Random(seed)
    dt = 1.0 / 252.0
    results: dict[str, list[dict]] = {"v1": [], "v2": []}
    for _ in range(paths):
        spots = [S0]
        for _day in range(SESSIONS):
            z = rng.gauss(0.0, 1.0)
            spots.append(spots[-1] * math.exp((MU - 0.5 * SIGMA ** 2) * dt
                                              + SIGMA * math.sqrt(dt) * z))
        for name in ("v1", "v2"):
            results[name].append(simulate(name, spots))
    summary = {}
    for name, rows in results.items():
        rets = sorted(r["return_pct"] for r in rows)
        summary[name] = {
            "mean_return_pct": statistics.fmean(rets),
            "median_return_pct": statistics.median(rets),
            "p5_return_pct": rets[int(0.05 * len(rets))],
            "p95_return_pct": rets[int(0.95 * len(rets))],
            "mean_profit_usd": statistics.fmean(r["profit_usd"] for r in rows),
            "win_rate_pct": 100.0 * sum(1 for r in rets if r > 0) / len(rets),
            "median_mppm": statistics.median(r["mppm"] for r in rows),
            "mppm_positive_pct": 100.0 * sum(1 for r in rows if r["mppm"] > 0) / len(rows),
            "mean_max_dd_pct": statistics.fmean(r["max_dd_pct"] for r in rows),
            "mean_worst_day_pct": statistics.fmean(r["worst_day_pct"] for r in rows),
            "mean_fills": statistics.fmean(r["fills"] for r in rows),
        }
    return summary


if __name__ == "__main__":
    s = run()
    print(f"Simulasi sintetis Black-Scholes/GBM — {PATHS} path x {SESSIONS} sesi, "
          f"seed {SEED}, equity simulasi awal ${EQUITY0:,.0f}")
    print("BUKAN data pasar, BUKAN hadiah/cair. EV bisa negatif karena "
          "spread + fee $0.65/kontrak (min $1/order) + theta.")
    header = f"{'metrik':<28}{'v1 ATM clip besar':>20}{'v2 deep-ITM kecil':>20}"
    print(header)
    print("-" * len(header))
    rows = [
        ("mean return 5 sesi (%)", "mean_return_pct", "{:+.4f}"),
        ("median return (%)", "median_return_pct", "{:+.4f}"),
        ("return persentil 5 (%)", "p5_return_pct", "{:+.4f}"),
        ("return persentil 95 (%)", "p95_return_pct", "{:+.4f}"),
        ("mean profit simulasi ($)", "mean_profit_usd", "{:+.2f}"),
        ("win rate (%)", "win_rate_pct", "{:.1f}"),
        ("median MPPM gamma10", "median_mppm", "{:+.4f}"),
        ("path MPPM > 0 (%)", "mppm_positive_pct", "{:.1f}"),
        ("mean max drawdown (%)", "mean_max_dd_pct", "{:.4f}"),
        ("mean hari terburuk (%)", "mean_worst_day_pct", "{:+.4f}"),
        ("mean fills per path", "mean_fills", "{:.2f}"),
    ]
    for label, key, fmt in rows:
        print(f"{label:<28}{fmt.format(s['v1'][key]):>20}{fmt.format(s['v2'][key]):>20}")
