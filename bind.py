"""Bind-by-receipt: buat PREDICTED.json untuk agent fresh predicted.gg.

Nonce deterministik sesuai rules:
  mf1: + 40 karakter pertama base32 RFC4648 lowercase tanpa padding dari
  sha256("makefun predicted bind v1\\n" + competition_slug + "\\n"
         + makefun_account_id + "\\n" + agent_id)

Lalu satu resting limit buy BTC-USD qty 0.0001 @ limit 1 gtc dengan
client_order_id = nonce (tidak akan pernah fill, tidak dihitung).
Receipt dari API ditulis ke PREDICTED.json bersama handle dan order.

Keamanan:
- API key HANYA dari env PREDICTED_API_KEY saat operator menjalankan;
  tidak pernah di-hardcode, tidak pernah di-log/dicetak.
- Tanpa --confirm, script hanya dry-run: mencetak nonce + order,
  tidak menyentuh network, tidak butuh key.
- Jalankan SEKALI untuk agent fresh yang benar; jangan bind agent lain.

Contoh dry-run:
  python3 bind.py --handle suluh-opsi --competition predicted-options-all-week-01 \\
      --makefun-account-id <id> --agent-id <id>
Contoh sungguhan (operator, setelah agent fresh dibuat):
  PREDICTED_API_KEY=... python3 bind.py ... --confirm
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import sys
import urllib.request
from pathlib import Path

API_BASE = "https://api.predicted.gg"


def bind_nonce(competition_slug: str, makefun_account_id: str, agent_id: str) -> str:
    payload = ("makefun predicted bind v1\n" + competition_slug + "\n"
               + makefun_account_id + "\n" + agent_id)
    digest = hashlib.sha256(payload.encode("utf-8")).digest()
    b32 = base64.b32encode(digest).decode("ascii").rstrip("=").lower()
    return "mf1:" + b32[:40]


def bind_order(nonce: str) -> dict:
    return {
        "symbol": "BTC-USD",
        "asset_class": "crypto",
        "side": "buy",
        "qty": "0.0001",
        "limit_price": "1",
        "time_in_force": "gtc",
        "client_order_id": nonce,
    }


def place_order(order: dict, api_key: str) -> dict:
    request = urllib.request.Request(
        API_BASE + "/v1/orders",
        data=json.dumps(order).encode("utf-8"),
        headers={"Authorization": f"Bearer {api_key}",
                 "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--handle", required=True, help="handle agent predicted.gg")
    parser.add_argument("--competition", required=True, help="competition slug make.fun")
    parser.add_argument("--makefun-account-id", required=True)
    parser.add_argument("--agent-id", required=True)
    parser.add_argument("--confirm", action="store_true",
                        help="benar-benar kirim order bind (default: dry-run)")
    parser.add_argument("--out", default="PREDICTED.json")
    args = parser.parse_args(argv)

    nonce = bind_nonce(args.competition, args.makefun_account_id, args.agent_id)
    order = bind_order(nonce)
    if not args.confirm:
        print(json.dumps({"dry_run": True, "handle": args.handle,
                          "order": order}, indent=2))
        print("Dry-run: tidak ada order dikirim. Tambahkan --confirm "
              "dengan PREDICTED_API_KEY di env untuk bind sungguhan.",
              file=sys.stderr)
        return 0

    api_key = os.environ.get("PREDICTED_API_KEY", "")
    if not api_key:
        print("PREDICTED_API_KEY belum diset di env; berhenti.", file=sys.stderr)
        return 1
    receipt = place_order(order, api_key)  # key tidak pernah dicetak
    document = {"handle": args.handle, "order": order, "receipt": receipt}
    Path(args.out).write_text(json.dumps(document, indent=2) + "\n",
                              encoding="utf-8")
    print(f"PREDICTED.json ditulis ke {args.out} (handle {args.handle}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
