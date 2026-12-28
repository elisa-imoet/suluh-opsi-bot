"""Suluh Opsi — strategi v2 untuk Predicted OPTIONS (paper, predicted.gg).

Filosofi v2 (perbaikan dari v1 ATM-momentum clip besar):
Skor race adalah MPPM gamma=10: menghukum ayunan besar jauh lebih berat
daripada menghargai profit mentah, dan tempat berbayar hanya untuk yang
mengalahkan lantai kas (MPPM > 0). Jadi v2 mengejar return kecil yang
stabil, bukan lotre premium:

- Long-only deep-ITM US listed calls (delta >= 0.70) pada underlying likuid
  SPY/QQQ/AAPL/MSFT/NVDA. Deep-ITM berperilaku mirip saham (delta tinggi,
  theta kecil relatif premium) sehingga ayunan equity jauh lebih jinak
  daripada ATM/OTM yang premiumnya bisa hangus oleh theta+spread.
- Expiry >= 14 hari: theta harian kecil, tidak ada risiko expiry di tengah
  race 5 sesi, dan exit paksa sebelum expiry selalu sempat.
- Spread <= 2% dari mid (tolak mutlak > 5%: di atas 5% venue menambah
  penalti 10% spread, di atas 10% order ditolak venue). Beli di ask,
  jual di bid — spread adalah biaya pasti, jadi ia disaring di depan.
- Premium clip kecil: target $400-$900 per posisi, total premium terbuka
  <= 3% equity simulasi, maks 4 posisi. Satu kontrak adalah minimum venue;
  untuk deep-ITM SPY/QQQ premium 1 kontrak bisa melewati clip (nilai
  intrinsiknya sendiri besar), jadi 1 kontrak tetap boleh selama total
  premium tidak melewati cap 3% — clip adalah target, cap adalah hukum.
- TP +3% premium / SL -4% premium: ambil untung kecil cepat (mengunci
  hari positif untuk MPPM), potong rugi sebelum theta menggerogoti.
- DD guard harian: bila P&L hari ini <= -0,4% equity, berhenti entry
  baru hari itu (exit tetap jalan). Satu hari buruk tidak boleh jadi dua.
- Sizing turun saat IV tinggi: IV > 25% clip x0,75, IV > 35% clip x0,5 —
  premium mahal berarti membayar terlalu banyak untuk gerakan yang sama.

Modul ini murni (pure functions): tidak ada network, tidak ada key,
tidak ada order sungguhan. Operator yang menjalankan order ke
predicted.gg memakai output plan()/check_exits() dan men-tag setiap
order `mf1.<commit8>.<n>` (lihat client_order_id()).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

ALLOWED_UNDERLYINGS = ("SPY", "QQQ", "AAPL", "MSFT", "NVDA")
MULTIPLIER = 100  # 1 kontrak US listed option = 100 saham


@dataclass(frozen=True)
class Config:
    min_expiry_days: float = 14.0
    min_delta: float = 0.70           # deep-ITM
    max_moneyness: float = 0.995      # strike harus di bawah spot (ITM)
    min_moneyness: float = 0.85       # terlalu dalam = premium raksasa
    spread_target_pct: float = 0.02   # <= 2% mid: diterima normal
    spread_reject_pct: float = 0.05   # > 5% mid: tolak mutlak (penalti venue)
    clip_min_usd: float = 400.0
    clip_max_usd: float = 900.0
    total_premium_cap_pct: float = 0.03   # <= 3% equity simulasi
    max_positions: int = 4
    take_profit_pct: float = 0.03     # +3% premium
    stop_loss_pct: float = -0.04      # -4% premium
    daily_dd_guard_pct: float = -0.004    # -0,4% equity: stop entry hari itu
    forced_exit_expiry_days: float = 3.0  # exit paksa bila expiry <= 3 hari
    min_momentum_5d: float = -0.02    # jangan tangkap pisau jatuh


DEFAULT = Config()


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def call_delta(spot: float, strike: float, expiry_days: float,
               iv: float, rate: float = 0.04) -> float:
    """Delta Black-Scholes call Eropa (aproksimasi cukup untuk saringan)."""
    t = max(expiry_days, 0.5) / 365.0
    vol = max(iv, 0.05)
    d1 = (math.log(spot / strike) + (rate + 0.5 * vol * vol) * t) / (vol * math.sqrt(t))
    return _norm_cdf(d1)


def iv_size_factor(iv: float) -> float:
    """Sizing turun saat IV/volatilitas tinggi."""
    if iv > 0.35:
        return 0.5
    if iv > 0.25:
        return 0.75
    return 1.0


def client_order_id(commit8: str, n: int) -> str:
    """Tag wajib race: mf1.<commit8>.<n>, n monoton naik mulai 1."""
    c = commit8.strip().lower()
    if len(c) != 8 or any(ch not in "0123456789abcdef" for ch in c):
        raise ValueError("commit8 harus 8 karakter hex pertama SHA commit")
    if n < 1:
        raise ValueError("n mulai dari 1")
    return f"mf1.{c}.{n}"


def _quote_ok(q: dict, cfg: Config) -> tuple[bool, str, dict]:
    """Saring satu quote. Mengembalikan (lolos, alasan, info turunan)."""
    underlying = str(q.get("underlying", "")).upper()
    if underlying not in ALLOWED_UNDERLYINGS:
        return False, f"underlying {underlying or '?'} di luar daftar", {}
    if str(q.get("option_type", "C")).upper() not in ("C", "CALL"):
        return False, "bukan call (v2 long-only calls)", {}
    spot, strike = float(q.get("spot", 0)), float(q.get("strike", 0))
    bid, ask = float(q.get("bid", 0)), float(q.get("ask", 0))
    expiry_days = float(q.get("expiry_days", 0))
    iv = float(q.get("iv", 0.20))
    if spot <= 0 or strike <= 0 or bid <= 0 or ask <= bid:
        return False, "quote tidak valid (spot/strike/bid/ask)", {}
    if expiry_days < cfg.min_expiry_days:
        return False, f"expiry {expiry_days:g} hari < {cfg.min_expiry_days:g}", {}
    moneyness = strike / spot
    if moneyness > cfg.max_moneyness:
        return False, f"strike/spot {moneyness:.3f} bukan ITM", {}
    if moneyness < cfg.min_moneyness:
        return False, f"strike/spot {moneyness:.3f} terlalu dalam (premium raksasa)", {}
    delta = call_delta(spot, strike, expiry_days, iv)
    if delta < cfg.min_delta:
        return False, f"delta {delta:.2f} < {cfg.min_delta} (belum deep-ITM)", {}
    mid = (bid + ask) / 2.0
    spread_pct = (ask - bid) / mid
    if spread_pct > cfg.spread_reject_pct:
        return False, f"spread {spread_pct:.1%} mid > 5% (penalti venue)", {}
    if spread_pct > cfg.spread_target_pct and (ask - bid) > 0.10:
        return False, f"spread {spread_pct:.1%} mid > target 2%", {}
    momentum = q.get("momentum_5d")
    if momentum is not None and float(momentum) < cfg.min_momentum_5d:
        return False, f"momentum 5 hari {float(momentum):.1%} (pisau jatuh)", {}
    info = {"mid": mid, "spread_pct": spread_pct, "delta": delta,
            "moneyness": moneyness, "iv": iv,
            "premium_per_contract": ask * MULTIPLIER}
    return True, "lolos", info


def plan(quotes: list[dict], equity: float, positions: list[dict] | None = None,
         day_pnl_pct: float = 0.0, cfg: Config = DEFAULT) -> list[dict]:
    """Rencana entry murni dari daftar quote dict. Tanpa efek samping.

    quotes: [{symbol, underlying, option_type, strike, spot, bid, ask,
              expiry_days, iv, momentum_5d?}]
    positions: posisi terbuka [{symbol, underlying, premium_usd, ...}]
    Mengembalikan daftar order beli (maks mengisi slot sampai 4 posisi),
    terurut dari kandidat terbaik (spread tersempit, delta tertinggi).
    """
    positions = positions or []
    if equity <= 0:
        return []
    if day_pnl_pct <= cfg.daily_dd_guard_pct:
        return []  # DD guard: berhenti entry hari ini
    open_premium = sum(float(p.get("premium_usd", 0)) for p in positions)
    cap_usd = cfg.total_premium_cap_pct * equity
    slots = cfg.max_positions - len(positions)
    if slots <= 0 or open_premium >= cap_usd:
        return []
    held = {str(p.get("underlying", "")).upper() for p in positions}

    candidates = []
    for q in quotes:
        ok, _reason, info = _quote_ok(q, cfg)
        if not ok:
            continue
        if str(q["underlying"]).upper() in held:
            continue  # satu posisi per underlying: diversifikasi, bukan tumpuk
        # Utamakan premium 1 kontrak yang muat di clip, lalu spread
        # tersempit, lalu delta tertinggi. Deep-ITM SPY/QQQ yang premiumnya
        # jauh di atas clip tetap boleh (1 kontrak minimum) tapi antre
        # di belakang kandidat yang lebih ringan.
        over_clip = max(0.0, info["premium_per_contract"] - cfg.clip_max_usd)
        candidates.append((over_clip, info["spread_pct"], -info["delta"], q, info))
    candidates.sort(key=lambda c: (c[0], c[1], c[2]))

    orders: list[dict] = []
    for _over, _spread, _neg_delta, q, info in candidates:
        if len(orders) >= slots:
            break
        remaining_cap = cap_usd - open_premium
        if remaining_cap <= 0:
            break
        clip = cfg.clip_max_usd * iv_size_factor(info["iv"])
        clip = max(clip, cfg.clip_min_usd * iv_size_factor(info["iv"]))
        per_contract = info["premium_per_contract"]
        contracts = int(clip // per_contract)
        if contracts < 1:
            contracts = 1  # minimum venue 1 kontrak, selama cap total aman
        # Jangan lewati cap total 3% equity; kurangi kontrak bila perlu.
        while contracts > 1 and contracts * per_contract > remaining_cap:
            contracts -= 1
        premium = contracts * per_contract
        if premium > remaining_cap:
            continue  # bahkan 1 kontrak melewati cap: lewati, jangan paksa
        orders.append({
            "symbol": q["symbol"],
            "underlying": str(q["underlying"]).upper(),
            "asset_class": "option",
            "side": "buy",
            "qty": contracts,
            "limit_price": round(float(q["ask"]), 2),
            "premium_usd": round(premium, 2),
            "delta": round(info["delta"], 3),
            "spread_pct": round(info["spread_pct"], 4),
            "expiry_days": float(q["expiry_days"]),
            "reason": (f"deep-ITM call delta {info['delta']:.2f}, "
                       f"spread {info['spread_pct']:.2%} mid, "
                       f"expiry {float(q['expiry_days']):g} hari"),
        })
        open_premium += premium
        held.add(str(q["underlying"]).upper())
    return orders


def check_exits(positions: list[dict], quotes_by_symbol: dict[str, dict],
                days_to_deadline: float | None = None,
                cfg: Config = DEFAULT) -> list[dict]:
    """Rencana exit murni: TP +3%, SL -4%, atau exit paksa.

    positions: [{symbol, qty, entry_premium (per saham), expiry_days}]
    quotes_by_symbol: {symbol: {bid, ask, expiry_days?}}
    Exit paksa bila expiry <= 3 hari atau deadline race <= 1 hari lagi,
    apa pun P&L-nya — posisi tidak boleh dibawa melewati expiry/deadline.
    """
    exits = []
    for p in positions:
        symbol = p["symbol"]
        q = quotes_by_symbol.get(symbol)
        if not q or float(q.get("bid", 0)) <= 0:
            continue
        bid = float(q["bid"])
        entry = float(p["entry_premium"])
        pnl_pct = bid / entry - 1.0 if entry > 0 else 0.0
        expiry_days = float(q.get("expiry_days", p.get("expiry_days", 999)))
        reason = None
        if expiry_days <= cfg.forced_exit_expiry_days:
            reason = f"exit paksa: expiry {expiry_days:g} hari lagi"
        elif days_to_deadline is not None and days_to_deadline <= 1.0:
            reason = "exit paksa: deadline race <= 1 hari"
        elif pnl_pct >= cfg.take_profit_pct:
            reason = f"take profit {pnl_pct:+.2%} premium"
        elif pnl_pct <= cfg.stop_loss_pct:
            reason = f"stop loss {pnl_pct:+.2%} premium"
        if reason:
            exits.append({
                "symbol": symbol,
                "asset_class": "option",
                "side": "sell",
                "qty": int(p["qty"]),
                "limit_price": round(bid, 2),
                "pnl_pct": round(pnl_pct, 4),
                "reason": reason,
            })
    return exits
