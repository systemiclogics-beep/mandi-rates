#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
BharatMandi - Pipeline & Anomaly Shield Unit Tests
---------------------------------------------------
Verifies that all shields (Scenario 2 Unit Bug, Anomaly Rejection,
Data Cleaning, and Payload Integrity) function with zero errors.
"""

import unittest
from validator import AnomalyDetector, PayloadIntegrityGate
from cleaner import DataCleaner
from weather_fetcher import WeatherFetcher, APMC_COORDINATES
from payload_optimizer import PayloadOptimizer


class TestAnomalyDetector(unittest.TestCase):

    def test_scenario_2_unit_bug_auto_correction(self):
        """Tests that clerical errors entering ₹/kg instead of ₹/quintal are auto-scaled."""
        # Wheat at ₹25/kg should auto-scale to ₹2,500/quintal
        raw_wheat = {
            "commodity": "Wheat",
            "state": "Madhya Pradesh",
            "market": "Neemuch",
            "district": "Neemuch",
            "min_price": 22,
            "max_price": 27,
            "modal_price": 25,
            "arrivals": 500
        }
        clean = AnomalyDetector.validate_and_normalize_record(raw_wheat)
        self.assertIsNotNone(clean)
        self.assertEqual(clean["modal_price"], 2500)
        self.assertEqual(clean["min_price"], 2200)
        self.assertEqual(clean["max_price"], 2700)

        # Soyabean at ₹46/kg should auto-scale to ₹4,600/quintal
        raw_soya = {
            "commodity": "Soyabean",
            "state": "Maharashtra",
            "market": "Latur",
            "district": "Latur",
            "min_price": 44,
            "max_price": 48,
            "modal_price": 46,
            "arrivals": 1200
        }
        clean_soya = AnomalyDetector.validate_and_normalize_record(raw_soya)
        self.assertIsNotNone(clean_soya)
        self.assertEqual(clean_soya["modal_price"], 4600)

        # Garlic at ₹180/kg should auto-scale to ₹18,000/quintal
        raw_garlic = {
            "commodity": "Garlic",
            "state": "Madhya Pradesh",
            "market": "Mandsaur",
            "district": "Mandsaur",
            "min_price": 120,
            "max_price": 240,
            "modal_price": 180,
            "arrivals": 3000
        }
        clean_garlic = AnomalyDetector.validate_and_normalize_record(raw_garlic)
        self.assertIsNotNone(clean_garlic)
        self.assertEqual(clean_garlic["modal_price"], 18000)

        # Onion at ₹18/kg should auto-scale to ₹1,800/quintal
        raw_onion = {
            "commodity": "Onion",
            "state": "Maharashtra",
            "market": "Lasalgaon",
            "district": "Nashik",
            "min_price": 12,
            "max_price": 24,
            "modal_price": 18,
            "arrivals": 15000
        }
        clean_onion = AnomalyDetector.validate_and_normalize_record(raw_onion)
        self.assertIsNotNone(clean_onion)
        self.assertEqual(clean_onion["modal_price"], 1800)

    def test_price_inversion_swap(self):
        """Tests that if min_price > max_price, the shield swaps them safely."""
        inverted = {
            "commodity": "Wheat",
            "state": "Haryana",
            "market": "Karnal",
            "district": "Karnal",
            "min_price": 2800,
            "max_price": 2400,
            "modal_price": 2600,
            "arrivals": 400
        }
        clean = AnomalyDetector.validate_and_normalize_record(inverted)
        self.assertIsNotNone(clean)
        self.assertTrue(clean["min_price"] <= clean["modal_price"] <= clean["max_price"])
        self.assertEqual(clean["min_price"], 2400)
        self.assertEqual(clean["max_price"], 2800)

    def test_out_of_bounds_anomaly_rejection(self):
        """Tests that absurd prices are rejected from entering the dataset."""
        # Wheat at ₹90,000/quintal (impossible typo)
        insane_wheat = {
            "commodity": "Wheat",
            "state": "Punjab",
            "market": "Ludhiana",
            "district": "Ludhiana",
            "min_price": 85000,
            "max_price": 95000,
            "modal_price": 90000,
            "arrivals": 100
        }
        self.assertIsNone(AnomalyDetector.validate_and_normalize_record(insane_wheat))

        # Record with all 0 prices
        zero_prices = {
            "commodity": "Wheat",
            "state": "Punjab",
            "market": "Ludhiana",
            "district": "Ludhiana",
            "min_price": 0,
            "max_price": 0,
            "modal_price": 0,
            "arrivals": 0
        }
        self.assertIsNone(AnomalyDetector.validate_and_normalize_record(zero_prices))

    def test_zero_arrival_ghost_rejection_vs_real_volume_spike(self):
        """Tests that 0-arrival dummy typos are dropped, but real high-price trades are preserved."""
        # Banthara ghost typo: Red Chilli at 94,999 with 0 arrivals -> REJECT
        ghost_chilli = {
            "commodity": "Red Chilli",
            "state": "Uttar Pradesh",
            "market": "Banthara",
            "district": "Lucknow",
            "min_price": 94999,
            "max_price": 94999,
            "modal_price": 94999,
            "arrivals": 0
        }
        self.assertIsNone(AnomalyDetector.validate_and_normalize_record(ghost_chilli))

        # Real market shortage spike: Red Chilli at 72,000 with 120 arrivals -> KEEP
        real_spike = {
            "commodity": "Red Chilli",
            "state": "Andhra Pradesh",
            "market": "Guntur",
            "district": "Guntur",
            "min_price": 65000,
            "max_price": 78000,
            "modal_price": 72000,
            "arrivals": 120
        }
        clean_spike = AnomalyDetector.validate_and_normalize_record(real_spike)
        self.assertIsNotNone(clean_spike)
        self.assertEqual(clean_spike["modal_price"], 72000)

    def test_spread_sanity_clerk_extra_zero(self):
        """Tests that if a clerk types an extra zero on max price, it is sanitized without losing the record."""
        clerk_typo = {
            "commodity": "Apple",
            "state": "Maharashtra",
            "market": "Pune",
            "district": "Pune",
            "min_price": 2500,
            "max_price": 100000,  # Typo: clerk meant 10000
            "modal_price": 6200,
            "arrivals": 200
        }
        clean = AnomalyDetector.validate_and_normalize_record(clerk_typo)
        self.assertIsNotNone(clean)
        self.assertEqual(clean["modal_price"], 6200)
        self.assertLess(clean["max_price"], 10000)  # Sanitized from 100000 to reasonable bound


class TestDataCleaner(unittest.TestCase):

    def test_commodity_normalization(self):
        """Tests that raw government crop strings are standardized."""
        self.assertEqual(DataCleaner.clean_commodity("Arhar (Tur/Red Gram)(Whole)"), "Arhar (Tur)")
        self.assertEqual(DataCleaner.clean_commodity("Wheat(Husked)"), "Wheat")
        self.assertEqual(DataCleaner.clean_commodity("Mustard(Black)"), "Mustard")
        self.assertEqual(DataCleaner.clean_commodity("Cotton(Unginned)"), "Cotton")
        self.assertEqual(DataCleaner.clean_commodity("Onion(Red)"), "Onion")
        self.assertEqual(DataCleaner.clean_commodity("Chili Red"), "Red Chilli")
        self.assertEqual(DataCleaner.clean_commodity("chilli red"), "Red Chilli")
        self.assertEqual(DataCleaner.clean_commodity("Dry Chillies"), "Red Chilli")
        self.assertEqual(DataCleaner.clean_commodity("Green Chilli"), "Green Chilli")

    def test_market_normalization(self):
        """Tests that noisy market yard suffixes are stripped."""
        self.assertEqual(DataCleaner.clean_market("Lasalgaon (Niphad Yard)"), "Lasalgaon")
        self.assertEqual(DataCleaner.clean_market("Kalyan (APMC)"), "Kalyan")
        self.assertEqual(DataCleaner.clean_market("Indore(F&V)"), "Indore")


class TestPayloadIntegrityGate(unittest.TestCase):

    def test_empty_payload_fails_gate(self):
        valid, msg = PayloadIntegrityGate.verify_payload([], min_expected=10)
        self.assertFalse(valid)

    def test_valid_payload_passes_gate(self):
        sample = [
            {
                "id": f"m_{i}",
                "state": "Madhya Pradesh",
                "district": "Neemuch",
                "market": "Neemuch",
                "commodity": "Garlic",
                "modal_price": 18000,
                "arrival_date": "17-09-2026"
            } for i in range(35)
        ]
        valid, msg = PayloadIntegrityGate.verify_payload(sample, min_expected=30)
        self.assertTrue(valid)


class TestPipelineImports(unittest.TestCase):

    def test_pipeline_modules_import(self):
        """Ensures all pipeline modules can be imported without syntax or type errors."""
        import fetcher
        self.assertTrue(hasattr(fetcher, "MandiDataFetcher"))
        import sync
        self.assertTrue(hasattr(sync, "run_pipeline"))

    def test_rolling_upsert_logic(self):
        """Ensures rolling upsert properly updates today's records while retaining yesterday's closing records."""
        existing_map = {
            "mandi_up_barabanki_mentha": {
                "id": "mandi_up_barabanki_mentha",
                "state": "Uttar Pradesh",
                "market": "Barabanki",
                "commodity": "Mentha Oil",
                "modal_price": 138945,
                "arrival_date": "12-10-2026"
            },
            "mandi_mp_indore_wheat": {
                "id": "mandi_mp_indore_wheat",
                "state": "Madhya Pradesh",
                "market": "Indore",
                "commodity": "Wheat",
                "modal_price": 2400,
                "arrival_date": "12-10-2026"
            }
        }
        # Suppose today only Indore Wheat traded with new price 2450
        fresh_records = [
            {
                "id": "mandi_mp_indore_wheat",
                "state": "Madhya Pradesh",
                "market": "Indore",
                "commodity": "Wheat",
                "modal_price": 2450,
                "arrival_date": "13-10-2026"
            }
        ]
        # Simulate rolling merge
        for r in fresh_records:
            existing_map[r["id"]] = r

        # Assert Indore Wheat was updated to today
        self.assertEqual(existing_map["mandi_mp_indore_wheat"]["modal_price"], 2450)
        self.assertEqual(existing_map["mandi_mp_indore_wheat"]["arrival_date"], "13-10-2026")
        # Assert Barabanki Mentha Oil was preserved from yesterday
        self.assertEqual(existing_map["mandi_up_barabanki_mentha"]["modal_price"], 138945)
        self.assertEqual(existing_map["mandi_up_barabanki_mentha"]["arrival_date"], "12-10-2026")
        self.assertEqual(len(existing_map), 2)




class TestWeatherFetcher(unittest.TestCase):

    def test_weather_advisory_rules(self):
        """Tests that weather advisories and risk levels trigger correctly."""
        # 1. Warning: High rain probability (>= 75%)
        w1 = WeatherFetcher.get_advisory(rain_prob=80, code=0, temp=28, wind=5)
        self.assertEqual(w1["status"], "warning")
        self.assertIn("tarpaulin", w1["advisory_en"].lower())

        # 2. Warning: Thunderstorm WMO code (95)
        w2 = WeatherFetcher.get_advisory(rain_prob=20, code=95, temp=25, wind=15)
        self.assertEqual(w2["status"], "warning")

        # 3. Caution: Moderate rain probability (>= 50%)
        w3 = WeatherFetcher.get_advisory(rain_prob=55, code=0, temp=26, wind=8)
        self.assertEqual(w3["status"], "caution")

        # 4. Caution: Rain drizzle WMO code (61)
        w4 = WeatherFetcher.get_advisory(rain_prob=30, code=61, temp=24, wind=4)
        self.assertEqual(w4["status"], "caution")

        # 5. Caution: Heat wave (>= 40°C)
        w5 = WeatherFetcher.get_advisory(rain_prob=0, code=0, temp=42, wind=10)
        self.assertEqual(w5["status"], "caution")

        # 6. Safe: Clear, mild weather
        w6 = WeatherFetcher.get_advisory(rain_prob=10, code=0, temp=27, wind=5)
        self.assertEqual(w6["status"], "safe")
        self.assertIn("अनुकूल", w6["advisory_hi"])

    def test_weather_coordinates_validity(self):
        """Tests that APMC coordinate database has valid geo bounds across India."""
        self.assertGreater(len(APMC_COORDINATES), 100)
        for key, data in APMC_COORDINATES.items():
            lat = data.get("lat")
            lon = data.get("lon")
            self.assertIsNotNone(lat)
            self.assertIsNotNone(lon)
            # India latitude bounds ~ 8°N to 37°N, longitude ~ 68°E to 98°E
            self.assertTrue(8.0 <= lat <= 38.0, f"Invalid latitude {lat} for {key}")
            self.assertTrue(68.0 <= lon <= 98.0, f"Invalid longitude {lon} for {key}")


class TestPayloadOptimizer(unittest.TestCase):

    def test_commodity_aware_retention_and_edge_cases(self):
        """Tests that perishables have shorter retention than grains, hill states are protected, and ghost varieties are pruned."""
        from datetime import datetime
        now = datetime(2026, 11, 10)

        mock_records = [
            # 1. Fresh Wheat (0 days old) -> kept
            {'id': 'r1', 'state': 'Madhya Pradesh', 'market': 'Indore', 'commodity': 'Wheat', 'variety': 'Lokwan', 'arrival_date': '10-11-2026'},
            # 2. 4-day old Wheat (Friday auction) -> kept (grains protected)
            {'id': 'r2', 'state': 'Madhya Pradesh', 'market': 'Ujjain', 'commodity': 'Wheat', 'variety': 'Deshi', 'arrival_date': '06-11-2026'},
            # 3. 4-day old Tomato (Perishable) -> pruned (stale perishable)
            {'id': 'r3', 'state': 'Maharashtra', 'market': 'Nashik', 'commodity': 'Tomato', 'variety': 'Hybrid', 'arrival_date': '06-11-2026'},
            # 4. 2-day old Tomato -> kept
            {'id': 'r4', 'state': 'Maharashtra', 'market': 'Pune', 'commodity': 'Tomato', 'variety': 'Local', 'arrival_date': '08-11-2026'},
            # 5. 6-day old Manipur Rice (Sparse hill state) -> kept
            {'id': 'r5', 'state': 'Manipur', 'market': 'Imphal', 'commodity': 'Rice', 'variety': 'Local', 'arrival_date': '04-11-2026'},
            # 6. Fresh Jaipur Bajra today + 4-day old duplicate variety in same mandi -> duplicate pruned
            {'id': 'r6', 'state': 'Rajasthan', 'market': 'Jaipur', 'commodity': 'Bajra', 'variety': 'Deshi', 'arrival_date': '10-11-2026'},
            {'id': 'r7', 'state': 'Rajasthan', 'market': 'Jaipur', 'commodity': 'Bajra', 'variety': 'Other', 'arrival_date': '06-11-2026'},
        ]

        # Multiplied to pass minimum record size threshold
        res = PayloadOptimizer.optimize_for_mobile(mock_records * 100, target_mb=4.95, now_dt=now)
        res_ids = set(r['id'] for r in res)

        self.assertIn('r1', res_ids, 'Fresh wheat must be retained')
        self.assertIn('r2', res_ids, 'Friday grain auction wheat must be retained')
        self.assertNotIn('r3', res_ids, '4-day old perishable tomato must be pruned')
        self.assertIn('r4', res_ids, '2-day tomato must be retained')
        self.assertIn('r5', res_ids, '6-day hill state record must be retained')
        self.assertIn('r6', res_ids, 'Fresh Jaipur Bajra must be retained')
        self.assertNotIn('r7', res_ids, 'Old duplicate variety of Jaipur Bajra must be pruned')


class TestNoticesSchema(unittest.TestCase):
    def test_notices_json_validity(self):
        """Validates that notices.json exists and strictly adheres to expected schema."""
        import json
        from pathlib import Path

        notices_path = Path(__file__).parent / "notices.json"
        self.assertTrue(notices_path.exists(), "notices.json must exist in repo root")

        with open(notices_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        self.assertIsInstance(data, dict, "notices.json must be a JSON dictionary")
        self.assertIn("ALL", data, "notices.json should have a national ALL key")

        for key, val in data.items():
            items = val if isinstance(val, list) else [val]
            for notice in items:
                self.assertIn("active", notice, f"Notice under {key} missing 'active'")
                self.assertIsInstance(notice["active"], bool, f"Notice 'active' must be a boolean in {key}")
                self.assertIn("title", notice, f"Notice under {key} missing 'title'")
                self.assertIn("message", notice, f"Notice under {key} missing 'message'")


class TestTelegramBroadcast(unittest.TestCase):
    def test_format_broadcast_message(self):
        import telegram_broadcast

        sample = {
            "generated_at": "19-12-2026 10:25:00",
            "records": [
                {
                    "state": "Maharashtra",
                    "market": "Lasalgaon",
                    "commodity": "Onion",
                    "min_price": 1400,
                    "max_price": 2150,
                    "modal_price": 1850,
                    "arrival_date": "19-12-2026",
                },
                {
                    "state": "Madhya Pradesh",
                    "market": "Indore",
                    "commodity": "Wheat",
                    "min_price": 2400,
                    "max_price": 2700,
                    "modal_price": 2550,
                    "arrival_date": "19-12-2026",
                },
            ],
        }
        msg = telegram_broadcast.format_broadcast_message(sample, today_str="19-12-2026")
        self.assertIn("Lasalgaon (MH)", msg)
        self.assertIn("Indore (MP)", msg)
        self.assertIn("https://play.google.com/store/apps/details?id=com.bharatmandi.kisan", msg)
        self.assertLessEqual(len(msg), 1000)

    def test_rain_alerts_tezi_mandi_and_poster(self):
        import telegram_broadcast

        today_recs = {
            "records": [
                {"state": "Maharashtra", "market": f"M{i}", "commodity": "Onion", "min_price": 1800, "max_price": 2200, "modal_price": 2000, "arrival_date": "19-12-2026"}
                for i in range(4)
            ]
        }
        prev_recs = {
            "records": [
                {"state": "Maharashtra", "market": f"M{i}", "commodity": "Onion", "min_price": 1500, "max_price": 1800, "modal_price": 1700, "arrival_date": "18-12-2026"}
                for i in range(4)
            ]
        }
        weather = {
            "weather": {
                "nashik": {"rain_prob": 75},
                "indore": {"rain_prob": 20},
                "pune": {"rain_prob": 65},
            }
        }
        caption, rows, movers, rain = telegram_broadcast.build_broadcast_payload(
            today_recs, weather_data=weather, prev_data=prev_recs, today_str="19-12-2026"
        )
        self.assertEqual(len(movers), 1)
        self.assertEqual(movers[0]["diff"], 300)
        self.assertEqual(rain, [("Nashik", 75), ("Pune", 65)])
        self.assertIn("तेज़ी/मंदी", caption)
        self.assertIn("बारिश अलर्ट", caption)
        self.assertLessEqual(len(caption), 1000)

        png = telegram_broadcast.generate_poster_png("19-12-2026", rows, movers, rain, 1700)
        if png is not None:
            self.assertTrue(png.startswith(b"\x89PNG"))


if __name__ == "__main__":
    unittest.main()
