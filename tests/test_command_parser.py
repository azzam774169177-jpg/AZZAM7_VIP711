import unittest

from telegram_bot import parse_trade


class TradeParserTests(unittest.TestCase):
    def test_english_buy(self):
        command = parse_trade("BUY SL=4200 TP=4220")
        self.assertEqual(command["action"], "market_buy")
        self.assertEqual(command["symbol"], "XAUUSD")
        self.assertEqual(command["sl"], 4200.0)
        self.assertEqual(command["tp"], 4220.0)
        self.assertEqual(command["volume"], 0.01)

    def test_arabic_sell(self):
        command = parse_trade("بيع استوب: 4220 هدف: 4200")
        self.assertEqual(command["action"], "market_sell")
        self.assertEqual(command["sl"], 4220.0)
        self.assertEqual(command["tp"], 4200.0)

    def test_missing_stop_or_target_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_trade("BUY XAUUSD")

    def test_invalid_equal_levels_are_rejected(self):
        with self.assertRaises(ValueError):
            parse_trade("SELL SL=4200 TP=4200")

    def test_direction_is_required(self):
        with self.assertRaises(ValueError):
            parse_trade("SL=4200 TP=4220")


if __name__ == "__main__":
    unittest.main()
