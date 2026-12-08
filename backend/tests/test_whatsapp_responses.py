import unittest

from app.services.whatsapp_client import buttons, template_message
from app.services.whatsapp_responses import button_to_command, home_message, payment_review


class WhatsAppResponseTests(unittest.TestCase):
    def test_home_is_an_interactive_three_button_menu(self):
        text, payload = home_message(name="Ada")
        self.assertIn("Hi Ada", text)
        self.assertEqual(payload["type"], "interactive")
        self.assertEqual(len(payload["interactive"]["action"]["buttons"]), 3)

    def test_payment_review_has_explicit_confirmation_actions(self):
        text, payload = payment_review("₦5,000", "Lunch")
        self.assertIn("Review payment link", text)
        ids = [button["reply"]["id"] for button in payload["interactive"]["action"]["buttons"]]
        self.assertEqual(ids, ["confirm_payment", "change_payment", "cancel"])

    def test_button_ids_are_stable_internal_commands(self):
        self.assertEqual(button_to_command("recent_payments"), "recent")
        self.assertEqual(button_to_command("confirm_payment"), "confirm")
        self.assertIsNone(button_to_command("unknown"))

    def test_payload_helpers_validate_button_limits_and_templates(self):
        with self.assertRaises(ValueError):
            buttons("Choose", [("1", "1"), ("2", "2"), ("3", "3"), ("4", "4")])
        payload = template_message("payment_received", parameters=["₦5,000"])
        self.assertEqual(payload["type"], "template")
        self.assertEqual(payload["template"]["name"], "payment_received")


if __name__ == "__main__":
    unittest.main()
