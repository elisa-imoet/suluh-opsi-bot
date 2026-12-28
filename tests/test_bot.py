"""Tests sederhana: python3 -m unittest discover -s tests -v"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import bind
import bot
import main as entrypoint


def quote(**over):
    # AAPL spot 260, strike 250 (ITM), expiry 21 hari, spread ~1,4% mid.
    q = {"symbol": "AAPL270115C00250000", "underlying": "AAPL",
         "option_type": "C", "strike": 250.0, "spot": 260.0,
         "bid": 13.90, "ask": 14.10, "expiry_days": 21, "iv": 0.22,
         "momentum_5d": 0.01}
    q.update(over)
    return q


class PlanTests(unittest.TestCase):
    def test_accepts_deep_itm_call_one_contract_minimum(self):
        orders = bot.plan([quote()], equity=100_000)
        self.assertEqual(len(orders), 1)
        self.assertEqual(orders[0]["qty"], 1)  # premium $1.410 > clip, 1 kontrak min
        self.assertEqual(orders[0]["asset_class"], "option")
        self.assertLessEqual(orders[0]["premium_usd"], 0.03 * 100_000)

    def test_rejects_put_otm_short_expiry_wide_spread(self):
        self.assertEqual(bot.plan([quote(option_type="P")], 100_000), [])
        self.assertEqual(bot.plan([quote(strike=270.0)], 100_000), [])
        self.assertEqual(bot.plan([quote(expiry_days=7)], 100_000), [])
        self.assertEqual(bot.plan([quote(bid=13.0, ask=15.0)], 100_000), [])  # spread 14%
        self.assertEqual(bot.plan([quote(underlying="TSLA")], 100_000), [])

    def test_daily_dd_guard_stops_entries(self):
        self.assertEqual(bot.plan([quote()], 100_000, day_pnl_pct=-0.004), [])
        self.assertEqual(len(bot.plan([quote()], 100_000, day_pnl_pct=-0.003)), 1)

    def test_total_premium_cap_and_max_positions(self):
        positions = [{"symbol": "X", "underlying": "SPY", "premium_usd": 2_900}]
        self.assertEqual(bot.plan([quote()], 100_000, positions=positions), [])
        full = [{"symbol": str(i), "underlying": u, "premium_usd": 100}
                for i, u in enumerate(("SPY", "QQQ", "MSFT", "NVDA"))]
        self.assertEqual(bot.plan([quote()], 100_000, positions=full), [])

    def test_one_position_per_underlying(self):
        positions = [{"symbol": "Y", "underlying": "AAPL", "premium_usd": 100}]
        self.assertEqual(bot.plan([quote()], 100_000, positions=positions), [])

    def test_iv_high_shrinks_clip(self):
        self.assertEqual(bot.iv_size_factor(0.20), 1.0)
        self.assertEqual(bot.iv_size_factor(0.30), 0.75)
        self.assertEqual(bot.iv_size_factor(0.40), 0.5)


class ExitTests(unittest.TestCase):
    pos = [{"symbol": "AAPL270115C00250000", "qty": 1,
            "entry_premium": 14.10, "expiry_days": 21}]

    def test_take_profit_and_stop_loss(self):
        tp = bot.check_exits(self.pos, {self.pos[0]["symbol"]: {"bid": 14.60, "ask": 14.80}})
        self.assertEqual(len(tp), 1)
        self.assertIn("take profit", tp[0]["reason"])
        sl = bot.check_exits(self.pos, {self.pos[0]["symbol"]: {"bid": 13.40, "ask": 13.60}})
        self.assertEqual(len(sl), 1)
        self.assertIn("stop loss", sl[0]["reason"])
        hold = bot.check_exits(self.pos, {self.pos[0]["symbol"]: {"bid": 14.20, "ask": 14.40}})
        self.assertEqual(hold, [])

    def test_forced_exit_near_expiry_and_deadline(self):
        near = bot.check_exits(self.pos, {self.pos[0]["symbol"]:
                               {"bid": 14.20, "ask": 14.40, "expiry_days": 2}})
        self.assertIn("exit paksa", near[0]["reason"])
        deadline = bot.check_exits(self.pos, {self.pos[0]["symbol"]:
                                   {"bid": 14.20, "ask": 14.40}},
                                   days_to_deadline=0.5)
        self.assertIn("exit paksa", deadline[0]["reason"])


class TagAndBindTests(unittest.TestCase):
    def test_client_order_id(self):
        self.assertEqual(bot.client_order_id("ABCDEF12", 3), "mf1.abcdef12.3")
        with self.assertRaises(ValueError):
            bot.client_order_id("xyz", 1)

    def test_bind_nonce_format_and_determinism(self):
        n1 = bind.bind_nonce("predicted-options-all-week-01", "acct1", "agent1")
        n2 = bind.bind_nonce("predicted-options-all-week-01", "acct1", "agent1")
        self.assertEqual(n1, n2)
        self.assertTrue(n1.startswith("mf1:"))
        self.assertEqual(len(n1), 44)
        self.assertTrue(all(c in "abcdefghijklmnopqrstuvwxyz234567" for c in n1[4:]))
        order = bind.bind_order(n1)
        self.assertEqual(order["symbol"], "BTC-USD")
        self.assertEqual(order["qty"], "0.0001")
        self.assertEqual(order["limit_price"], "1")
        self.assertEqual(order["time_in_force"], "gtc")


class EntrypointTests(unittest.TestCase):
    def test_main_copies_predicted_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            src_dir = Path(tmp) / "repo"
            out_dir = Path(tmp) / "output"
            src_dir.mkdir()
            payload = {"handle": "suluh-opsi", "order": {}, "receipt": {}}
            (src_dir / "PREDICTED.json").write_text(json.dumps(payload))
            old_cwd, old_env = os.getcwd(), os.environ.get("OUTPUT_DIR")
            try:
                os.chdir(src_dir)
                os.environ["OUTPUT_DIR"] = str(out_dir)
                self.assertEqual(entrypoint.main(), 0)
            finally:
                os.chdir(old_cwd)
                if old_env is None:
                    os.environ.pop("OUTPUT_DIR", None)
                else:
                    os.environ["OUTPUT_DIR"] = old_env
            copied = json.loads((out_dir / "PREDICTED.json").read_text())
            self.assertEqual(copied, payload)


if __name__ == "__main__":
    unittest.main()
