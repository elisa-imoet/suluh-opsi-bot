# Backtest sintetis v1 vs v2

**Jujur di depan: ini simulasi sintetis (Black-Scholes + GBM, seed tetap),
bukan data pasar, bukan janji hasil.** Semua angka adalah equity simulasi
paper — bukan hadiah, bukan cair. Expected value bisa dan memang negatif
di simulasi ini karena spread (beli di ask, jual di bid), fee US option
$0.65/kontrak (minimum $1/order, entry + exit), theta, dan IV yang
diasumsikan 2 poin di atas volatilitas terealisasi (vol risk premium).

Tujuan perbandingan ini hanya satu: melihat bentuk risiko v1 vs v2 pada
path harga yang sama persis, karena skor race adalah MPPM gamma=10 yang
menghukum ayunan besar jauh lebih berat daripada menghargai profit mentah.

## Model

- Underlying mirip SPY: S0=600, GBM mu=5%/tahun, sigma=18%/tahun,
  5 sesi (sama seperti race), langkah harian, 4.000 path, seed 20261228.
- Premium Black-Scholes, IV = sigma + 2 poin. Equity awal simulasi $100.000.
- v1: ATM call expiry 14 hari, clip besar $5.000/posisi, spread 3% mid,
  TP +25% / SL -25% premium.
- v2: deep-ITM call delta ~0,76 (strike 0,97x spot — lebih dalam dari itu
  premium 1 kontrak SPY melewati cap total 3% equity, jadi tidak pernah
  entry; temuan ini yang mengubah strike v2), expiry 21 hari, clip
  $650/posisi (minimum 1 kontrak), total premium <= 3% equity,
  spread 1,5% mid, TP +3% / SL -4%, DD guard harian -0,4%.
- Satu entry per sesi untuk keduanya (satu underlying sintetis; di live
  v2 menyebar ke maks 4 underlying, jadi fills live bisa lebih banyak
  daripada angka simulasi di bawah — gate race butuh >= 10 fills).
- MPPM gamma=10 per path dari 5 return harian, rf=0, 252 hari/tahun.

## Hasil persis (`python3 backtest.py`, 28 Des 2026)

| metrik | v1 ATM clip besar | v2 deep-ITM kecil |
|---|---:|---:|
| mean return 5 sesi (%) | -0.2118 | -0.0632 |
| median return (%) | -0.7597 | -0.1422 |
| return persentil 5 (%) | -8.0054 | -1.4488 |
| return persentil 95 (%) | +9.6899 | +1.6729 |
| mean profit simulasi ($) | -211.78 | -63.17 |
| win rate (%) | 45.0 | 43.8 |
| median MPPM gamma10 | -0.7658 | -0.0873 |
| path MPPM > 0 (%) | 40.3 | 42.4 |
| mean max drawdown (%) | 3.7584 | 0.6944 |
| mean hari terburuk (%) | -2.6827 | -0.5044 |
| mean fills per path | 8.00 | 6.21 |

## Bacaan jujur

- Keduanya EV negatif dalam simulasi ini. v2 bukan mesin uang; v2 kalah
  lebih pelan: mean profit simulasi -$63,17 vs -$211,78, max drawdown
  rata-rata 0,69% vs 3,76%, hari terburuk rata-rata -0,50% vs -2,68%.
- Median MPPM v2 (-0,0873) jauh lebih dekat ke lantai kas 0 daripada v1
  (-0,7658), dan peluang MPPM > 0 sedikit lebih tinggi (42,4% vs 40,3%).
  Untuk skor gamma=10, ekor kiri yang jinak lebih berharga daripada
  ekor kanan yang gemuk — persentil 95 v1 +9,69% tidak menolong
  median MPPM-nya.
- Kelemahan v2 yang terlihat: TP +3%/SL -4% premium dengan spread 1,5%
  berarti mid harus naik ~4,5% untuk TP tetapi cukup turun ~2,5% untuk
  SL, jadi win rate tetap di bawah 50%. Ukuran posisi kecil adalah
  kompensasinya, bukan akurasi arah.
- Simulasi tidak memodelkan: lompatan harga intraday, perubahan IV,
  spread yang melebar saat panik, quote basi/ditolak venue, atau
  korelasi antar-underlying. Hasil live bisa lebih buruk.
