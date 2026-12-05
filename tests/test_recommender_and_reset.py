import importlib
import os
import sys
import tempfile
import types
import unittest
from unittest.mock import MagicMock

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import database
from recommender import get_card_recommendations


def _make_sample_cards():
    return [
        {
            "name": "Cashback SBI Card",
            "issuer": "SBI Card",
            "joining_fee": 999.0,
            "annual_fee": 999.0,
            "reward_type": "Cashback",
            "reward_rate": 0.02,
            "special_perks": "5% cashback on online spends",
            "affiliate_link": "https://example.com/sbi",
            "image_url": "https://example.com/sbi.png",
        },
        {
            "name": "Axis Atlas Credit Card",
            "issuer": "Axis Bank",
            "joining_fee": 5000.0,
            "annual_fee": 5000.0,
            "reward_type": "Travel Points",
            "reward_rate": 0.05,
            "special_perks": "Airport lounge access and travel rewards",
            "affiliate_link": "https://example.com/atlas",
            "image_url": "https://example.com/atlas.png",
        },
        {
            "name": "YES Bank PaisaSave",
            "issuer": "YES Bank",
            "joining_fee": 0.0,
            "annual_fee": 499.0,
            "reward_type": "Cashback",
            "reward_rate": 0.015,
            "special_perks": "Cashback on everyday spends",
            "affiliate_link": "https://example.com/yes",
            "image_url": "https://example.com/yes.png",
        },
        {
            "name": "IDFC FIRST Power+",
            "issuer": "IDFC FIRST Bank",
            "joining_fee": 499.0,
            "annual_fee": 499.0,
            "reward_type": "Fuel",
            "reward_rate": 0.05,
            "special_perks": "Fuel savings at HPCL",
            "affiliate_link": "https://example.com/idfc",
            "image_url": "https://example.com/idfc.png",
        },
    ]


class TestRecommenderBreakdown(unittest.TestCase):
    def test_returns_structured_breakdown_and_backwards_compatible_keys(self):
        cards = _make_sample_cards()
        user_data = {
            "spending_habits": {
                "dining": 5000,
                "groceries": 10000,
                "travel": 15000,
                "fuel": 4000,
            },
            "preferred_benefits": ["cashback", "lounge access"],
        }

        recs = get_card_recommendations(cards, user_data)
        self.assertGreaterEqual(len(recs), 3)

        expected_keys = {
            "card_name",
            "issuer",
            "joining_fee",
            "annual_fee",
            "reward_type",
            "estimated_annual_rewards",
            "image_url",
            "key_reasons",
            "reward_simulation",
            "net_benefit",
            "affiliate_link",
        }
        for rec in recs:
            self.assertTrue(expected_keys.issubset(rec.keys()))
            self.assertIsInstance(rec["issuer"], str)
            self.assertIsInstance(rec["reward_type"], str)
            self.assertIsInstance(rec["joining_fee"], float)
            self.assertIsInstance(rec["annual_fee"], float)
            self.assertIsInstance(rec["estimated_annual_rewards"], float)
            self.assertIsInstance(rec["net_benefit"], float)
            self.assertEqual(
                rec["net_benefit"],
                round(
                    rec["estimated_annual_rewards"]
                    - (rec["joining_fee"] + rec["annual_fee"]),
                    2,
                ),
            )

        by_name = {rec["card_name"]: rec for rec in recs}
        sbi = by_name["Cashback SBI Card"]
        # Total monthly spend = 34000; base cashback = 34000 * 0.02 * 12 = 8160
        # Online bonus (dining + groceries + travel = 30000) * 0.01 * 12 = 3600
        # Total estimated annual rewards = 11760; fees = 999 + 999 = 1998; net = 9762
        self.assertEqual(sbi["issuer"], "SBI Card")
        self.assertEqual(sbi["reward_type"], "Cashback")
        self.assertEqual(sbi["joining_fee"], 999.0)
        self.assertEqual(sbi["annual_fee"], 999.0)
        self.assertEqual(sbi["estimated_annual_rewards"], 11760.0)
        self.assertEqual(sbi["net_benefit"], 9762.0)

        # Verify descending sort by net_benefit
        net_benefits = [rec["net_benefit"] for rec in recs]
        self.assertEqual(net_benefits, sorted(net_benefits, reverse=True))

    def test_low_fee_card_included_with_zero_spending(self):
        cards = _make_sample_cards()
        recs = get_card_recommendations(cards, {"spending_habits": {}, "preferred_benefits": []})
        names = [rec["card_name"] for rec in recs]
        self.assertIn("YES Bank PaisaSave", names)
        self.assertIn("IDFC FIRST Power+", names)
        self.assertNotIn("Axis Atlas Credit Card", names)

        yes_card = next(rec for rec in recs if rec["card_name"] == "YES Bank PaisaSave")
        self.assertEqual(yes_card["estimated_annual_rewards"], 0.0)
        self.assertEqual(yes_card["joining_fee"], 0.0)
        self.assertEqual(yes_card["annual_fee"], 499.0)
        self.assertEqual(yes_card["net_benefit"], -499.0)

    def test_recommender_with_populated_sqlite_db(self):
        original_db = database.DATABASE_NAME
        with tempfile.TemporaryDirectory() as tmpdir:
            database.DATABASE_NAME = os.path.join(tmpdir, "test_cards.db")
            try:
                database.init_db()
                database.populate_initial_data()
                raw_cards = database.get_cards_by_criteria(80000.0, 760, [])
                recs = get_card_recommendations(
                    raw_cards,
                    {
                        "spending_habits": {"dining": 8000, "travel": 12000, "groceries": 10000},
                        "preferred_benefits": ["cashback", "travel"],
                    },
                )
                self.assertGreater(len(recs), 0)
                self.assertLessEqual(len(recs), 5)
                for rec in recs:
                    self.assertTrue(rec["issuer"])
                    self.assertTrue(rec["reward_type"])
                    self.assertGreaterEqual(rec["joining_fee"], 0.0)
                    self.assertGreaterEqual(rec["annual_fee"], 0.0)
                    self.assertGreaterEqual(rec["estimated_annual_rewards"], 0.0)
            finally:
                database.DATABASE_NAME = original_db


class TestAppResetEndpoint(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._saved_modules = {
            name: sys.modules.get(name) for name in ("agent", "app")
        }

        stub_agent = types.ModuleType("agent")
        stub_executor = MagicMock()
        stub_executor.invoke.return_value = {"output": "Test response"}
        stub_agent.get_agent_executor = lambda: stub_executor
        stub_agent.create_empty_user_data = lambda: {
            "monthly_income": None,
            "spending_habits": {},
            "preferred_benefits": [],
            "existing_cards": [],
            "credit_score": None,
        }
        stub_agent.set_session_user_data = lambda data: None
        stub_agent.reset_session_user_data = lambda token: None

        sys.modules["agent"] = stub_agent
        sys.modules.pop("app", None)
        cls.app_module = importlib.import_module("app")
        cls.client = cls.app_module.app.test_client()

    @classmethod
    def tearDownClass(cls):
        for name, mod in cls._saved_modules.items():
            if mod is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = mod

    def setUp(self):
        self.app_module.user_sessions.clear()

    def test_reset_clears_only_target_session(self):
        self.app_module.user_sessions["session_a"] = {
            "chat_history": [{"role": "user", "content": "50000"}],
            "user_data": {"monthly_income": 50000},
        }
        self.app_module.user_sessions["session_b"] = {
            "chat_history": [{"role": "user", "content": "80000"}],
            "user_data": {"monthly_income": 80000},
        }

        response = self.client.post("/reset", json={"session_id": "session_a"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"status": "ok", "cleared": True})
        self.assertNotIn("session_a", self.app_module.user_sessions)
        self.assertIn("session_b", self.app_module.user_sessions)

        # Second reset is idempotent
        second = self.client.post("/reset", json={"session_id": "session_a"})
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.get_json(), {"status": "ok", "cleared": False})

    def test_reset_validates_payload(self):
        non_json = self.client.post("/reset", data="not json")
        self.assertEqual(non_json.status_code, 400)

        non_dict = self.client.post("/reset", json=["session_a"])
        self.assertEqual(non_dict.status_code, 400)

        missing_id = self.client.post("/reset", json={})
        self.assertEqual(missing_id.status_code, 400)

        empty_id = self.client.post("/reset", json={"session_id": "   "})
        self.assertEqual(empty_id.status_code, 400)

        non_str_id = self.client.post("/reset", json={"session_id": {"nested": 1}})
        self.assertEqual(non_str_id.status_code, 400)

    def test_index_renders_reset_and_comparison_controls(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn('id="reset-button"', html)
        self.assertIn("Start Over", html)
        self.assertIn('id="compare-toggle-button"', html)
        self.assertIn("Compare Selected", html)
        self.assertIn('id="comparison-panel"', html)
        self.assertIn("Joining Fee", html)
        self.assertIn("Annual Fee", html)
        self.assertIn("Est. Annual Rewards", html)
        self.assertIn("Net Annual Benefit", html)


if __name__ == "__main__":
    unittest.main()
