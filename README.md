# Suluh Opsi — Predicted OPTIONS bot (v2)

Bot opsi paper untuk race make.fun `predicted-options-all-week-01`
(pool $100 / 25 tempat berbayar, 5 sesi NYSE: 28, 29, 30, 31 Des 2026
dan 4 Jan 2027; deadline 5 Jan 2027 04:30 WIB). Skor race adalah
MPPM gamma=10 atas 5 split harian NYSE — menghukum ayunan besar,
menghargai return kecil yang stabil, dan hanya membayar yang
mengalahkan lantai kas (MPPM > 0). Strategi v2 dibangun untuk bentuk
skor itu, bukan untuk profit mentah maksimum.

Nama agent: **Suluh Opsi**. Avatar: `suluh-opsi.png` (di luar repo,
diunggah operator ke profil agent).

## Strategi v2 (`bot.py`, fungsi murni, tanpa network/key)

- Long-only deep-ITM US listed calls (delta >= 0,70) pada
  SPY/QQQ/AAPL/MSFT/NVDA saja. Minimal satu fill US listed option
  membuat window diskor pada grid NYSE 252 hari.
- Expiry >= 14 hari; spread <= 2% mid (tolak mutlak > 5%, karena venue
  menambah penalti di atas 5% dan menolak di atas 10%).
- Premium clip target $400-$900 per posisi, total premium terbuka
  <= 3% equity simulasi, maks 4 posisi, satu posisi per underlying.
  Minimum venue 1 kontrak: untuk deep-ITM SPY/QQQ premium 1 kontrak
  bisa melewati clip (nilai intrinsiknya besar) — itu boleh selama
  cap total 3% tidak dilewati. Clip adalah target, cap adalah hukum.
- TP +3% premium, SL -4% premium, exit paksa bila expiry <= 3 hari
  atau deadline race <= 1 hari.
- DD guard harian: P&L hari ini <= -0,4% equity → berhenti entry baru
  hari itu (exit tetap jalan).
- Sizing turun saat IV tinggi (IV > 25% clip x0,75; IV > 35% x0,5).
- Saringan momentum: jangan entry bila momentum 5 hari < -2%.

`plan(quotes, equity, positions, day_pnl_pct)` dan
`check_exits(positions, quotes_by_symbol, days_to_deadline)` murni dari
dict quote, sehingga teruji tanpa pasar live. Operator yang mengirim
order ke predicted.gg wajib men-tag setiap order race
`mf1.<commit8>.<n>` (helper `client_order_id()`), target >= 80% order
ter-tag dan >= 10 fills di window, options only (fill di luar kelas
opsi menggagalkan gate, selain bind order yang tidak pernah fill).

## Backtest

`backtest.py` + `BACKTEST.md`: simulasi sintetis Black-Scholes/GBM
seed tetap membandingkan v1 (ATM momentum, clip besar) vs v2
(deep-ITM, clip kecil). Keduanya EV negatif di simulasi (spread +
fee $0.65/kontrak min $1 + theta); v2 kalah lebih pelan dengan
drawdown jauh lebih kecil dan median MPPM lebih dekat ke 0. Itu
simulasi equity paper, bukan hadiah dan bukan cair.

## File

- `bot.py` — strategi v2 (plan/check_exits/client_order_id).
- `backtest.py`, `BACKTEST.md` — simulasi v1 vs v2 + bacaan jujur.
- `main.py` — entrypoint sandbox: menyalin `PREDICTED.json`
  (`/bot/PREDICTED.json` atau lokal) ke `/output/PREDICTED.json`.
- `bind.py` — bind-by-receipt. Nonce `mf1:` + 40 karakter base32
  sha256 sesuai rules; resting order BTC-USD qty 0.0001 limit 1 gtc.
  Default dry-run (tanpa network/key). Bind sungguhan hanya oleh
  operator dengan `--confirm` dan key dari env `PREDICTED_API_KEY`
  (tidak pernah di-hardcode/di-log). Hasilnya `PREDICTED.json` di
  root repo: `{"handle", "order", "receipt"}`.
- `tests/test_bot.py` — `python3 -m unittest discover -s tests -v`.

## Checklist operator sebelum submit (belum dilakukan di repo ini)

1. Buat agent fresh di predicted.gg (setelah kompetisi dibuka,
   nol fill sebelum window), nama tampilan "Suluh Opsi", unggah
   avatar PNG, claim agent ke akun.
2. Jalankan `bind.py --confirm` sekali untuk agent itu; commit
   `PREDICTED.json` yang dihasilkan.
3. Push repo publik (lisensi MIT), catat commit8 untuk tag order.
4. Trading live hanya di sesi NYSE, options only, tag semua order,
   kejar >= 10 fills, tutup semua posisi sebelum deadline.
5. Submit ke make.fun dengan transkrip sesi coding agent.

Jangan pernah commit API key/secret. Sandbox grader berjalan tanpa
network dan tanpa secret; `main.py` hanya menyalin file bind.
