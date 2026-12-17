import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app.services import parser


class GeminiParserTests(unittest.TestCase):
    def test_valid_dynamic_json_is_returned(self):
        payload = '{"title":"Contract","headings":[],"important_details":{"effective_date":"2026-01-01"},"itemized_data":{}}'
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}), patch.object(parser.genai, "Client") as client, patch.object(parser, "generate_with_retry", return_value=SimpleNamespace(text=payload)):
            result = parser.extract_data_with_llm("Synthetic agreement")
        self.assertEqual(result["important_details"]["effective_date"], "2026-01-01")
        client.assert_called_once()

    def test_keyword_mode_returns_only_the_requested_dynamic_key(self):
        payload = '{"title":"Invoice","important_details":{"vendor":"Acme","total_amount":"15000"},"keyword_result":"15000","total_amount":"15000","headings":[]}'
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}), patch.object(parser.genai, "Client"), patch.object(parser, "generate_with_retry", return_value=SimpleNamespace(text=payload)) as generate:
            result = parser.extract_data_with_llm("Synthetic invoice", "total_amount")
        self.assertEqual(result, {"total_amount": "15000"})
        prompt = generate.call_args.args[1]
        self.assertIn("Do not return a document summary, title, headings, or any other fields", prompt)
        self.assertIn('"total_amount"', prompt)

    def test_keyword_mode_normalizes_legacy_additive_shape(self):
        payload = '{"title":"Invoice","important_details":{"vendor":"Acme","total_amount":"15000"},"keyword_result":{"total_amount":"15000"},"headings":[]}'
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}), patch.object(parser.genai, "Client"), patch.object(parser, "generate_with_retry", return_value=SimpleNamespace(text=payload)):
            result = parser.extract_data_with_llm("Synthetic invoice", "total_amount")
        self.assertEqual(result, {"total_amount": "15000"})

    def test_missing_keyword_returns_a_clear_message_only(self):
        payload = '{"not_found":true,"message":"No matching value was found."}'
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}), patch.object(parser.genai, "Client"), patch.object(parser, "generate_with_retry", return_value=SimpleNamespace(text=payload)):
            result = parser.extract_data_with_llm("Synthetic invoice", "iban")
        self.assertEqual(result, {"message": "No matching value was found."})

    def test_malformed_json_and_invalid_schema_are_rejected_without_retrying_call(self):
        for response_text in (
            "not json",
            '{"title":4,"headings":[],"important_details":{},"itemized_data":{}}',
        ):
            with self.subTest(response_text=response_text), patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}), patch.object(parser.genai, "Client"), patch.object(parser, "generate_with_retry", return_value=SimpleNamespace(text=response_text)):
                with self.assertRaises(parser.GeminiRequestError):
                    parser.extract_data_with_llm("Synthetic document")

    def test_missing_key_and_empty_text_fail_before_api_request(self):
        with patch.dict(os.environ, {}, clear=True), patch.object(parser.genai, "Client") as client:
            with self.assertRaises(parser.GeminiRequestError):
                parser.extract_data_with_llm("Synthetic document")
            client.assert_not_called()
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}), patch.object(parser.genai, "Client") as client:
            with self.assertRaises(ValueError):
                parser.extract_data_with_llm("  ")
            client.assert_not_called()

    def test_retry_predicate_limits_retries_to_transient_failures(self):
        self.assertTrue(parser._is_transient_error(TimeoutError()))
        self.assertTrue(parser._is_transient_error(type("ConnectError", (), {})()))
        self.assertTrue(parser._is_transient_error(SimpleNamespace(status_code=503)))
        self.assertFalse(parser._is_transient_error(SimpleNamespace(status_code=429)))
        self.assertFalse(parser._is_transient_error(SimpleNamespace(status_code=400)))

    def test_long_document_input_is_bounded_before_gemini_call(self):
        prompts = []
        payload = '{"title":"Document","headings":[],"important_details":{},"itemized_data":{}}'
        with patch.dict(os.environ, {"GEMINI_API_KEY": "test-key"}), patch.object(parser.genai, "Client"), patch.object(parser, "generate_with_retry", side_effect=lambda client, prompt: (prompts.append(prompt) or SimpleNamespace(text=payload))):
            parser.extract_data_with_llm("A" * (parser.MAX_GEMINI_INPUT_CHARS + 100))
        self.assertEqual(len(prompts), 1)
        self.assertIn("omitted to fit the configured Gemini input limit", prompts[0])
        self.assertLess(len(prompts[0]), parser.MAX_GEMINI_INPUT_CHARS + 2000)


if __name__ == "__main__":
    unittest.main()
