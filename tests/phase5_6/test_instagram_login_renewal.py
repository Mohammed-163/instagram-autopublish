import os
import unittest
from unittest.mock import Mock, patch

import requests

from phase5_6.scripts import publish, refresh_token
from lib import instagram_client as ig


class InstagramLoginRenewalTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {
            "IG_AUTH_MODE": "instagram",
            "IG_LOGIN_ACCESS_TOKEN": "fixture-before",
            "IG_LOGIN_ACCOUNT_ID": "12345",
            "IG_EXPECTED_USERNAME": "expected-handle",
            "GH_PAT": "fixture-writer",
            "GH_REPO": "owner/repo",
        })
        self.env.start()
        self.addCleanup(self.env.stop)

    def request_result(self, data, status=200):
        response = Mock(status_code=status)
        response.json.return_value = data
        return response

    def test_explicit_mode_does_not_fall_back_to_old_secret(self):
        with patch.dict(os.environ, {"IG_LOGIN_ACCESS_TOKEN": "", "IG_ACCESS_TOKEN": "legacy"}):
            with self.assertRaisesRegex(ig.config.MissingEnvVarError, "IG_LOGIN_ACCESS_TOKEN"):
                ig.InstagramClient.from_env()

    def test_legacy_mode_keeps_existing_api(self):
        with patch.dict(os.environ, {"IG_AUTH_MODE": "", "IG_ACCESS_TOKEN": "legacy", "IG_BUSINESS_ID": "5"}):
            self.assertEqual(ig.InstagramClient.from_env().base, ig.config.GRAPH_API_BASE)

    def test_permission_code_is_not_reported_as_expiry(self):
        with patch.object(ig.requests, "request", return_value=self.request_result({
            "error": {"code": 200, "error_subcode": 4, "message": "do-not-print-me"},
        }, 400)):
            with self.assertRaises(ig.InstagramAPIError) as raised:
                ig.InstagramClient.from_env().verify_account()
        self.assertEqual(raised.exception.diagnostic(), "HTTP 400, Meta 200, subcode 4")
        self.assertNotIn("do-not-print-me", str(raised.exception))
        self.assertIn("صلاحية", raised.exception.access_alert()[0])
        self.assertIn("مصادقة", ig.InstagramAPIError(code=190).access_alert()[0])

    def test_only_verified_long_lived_candidate_can_be_saved(self):
        account = {"username": "expected-handle"}
        quota = {"data": [{"quota_usage": 1}]}
        with patch.object(ig.requests, "request", side_effect=[
            self.request_result(v) for v in (account, quota, account, quota)
        ]) as request, patch.object(ig.requests, "get", return_value=self.request_result({
            "access_token": "fixture-after", "expires_in": 60 * 86400,
        })) as refresh, patch.object(refresh_token, "update_github_secret") as save:
            deadline = refresh_token.run_instagram_login(verify_only=False)
        self.assertTrue(deadline.endswith(" UTC"))
        self.assertEqual(len(request.call_args_list), 4)
        self.assertTrue(all(c.args[0] == "GET" and c.args[1].startswith(ig.INSTAGRAM_LOGIN_BASE)
                            for c in request.call_args_list))
        self.assertEqual(request.call_args_list[-1].kwargs["headers"]["Authorization"], "Bearer fixture-after")
        self.assertEqual(refresh.call_args.args[0], ig.INSTAGRAM_REFRESH_URL)
        self.assertEqual(refresh.call_args.kwargs["params"]["grant_type"], "ig_refresh_token")
        self.assertFalse(refresh.call_args.kwargs["allow_redirects"])
        save.assert_called_once_with("fixture-writer", "owner/repo", "IG_LOGIN_ACCESS_TOKEN", "fixture-after")

    def test_wrong_target_makes_no_write_or_refresh(self):
        with patch.object(ig.requests, "request", return_value=self.request_result({"username": "another-handle"})), \
             patch.object(ig.requests, "get") as refresh, patch.object(refresh_token, "update_github_secret") as save:
            with self.assertRaises(ig.InstagramAPIError):
                refresh_token.run_instagram_login(verify_only=False)
        save.assert_not_called()
        refresh.assert_not_called()

    def test_revoked_candidate_makes_no_write(self):
        with patch.object(ig.requests, "request", side_effect=[
            self.request_result({"username": "expected-handle"}),
            self.request_result({"data": [{"quota_usage": 0}]}),
            self.request_result({"error": {"code": 190}}, 400),
        ]), patch.object(ig.InstagramClient, "refresh_instagram_login", return_value=("fixture-after", 60*86400)), \
             patch.object(refresh_token, "update_github_secret") as save:
            with self.assertRaises(ig.InstagramAPIError):
                refresh_token.run_instagram_login(verify_only=False)
        save.assert_not_called()

    def test_short_candidate_and_untrusted_errors_rejected(self):
        with patch.object(ig.requests, "get", return_value=self.request_result({
            "access_token": "fixture-after", "expires_in": 3600,
        })), self.assertRaises(ig.InstagramAPIError):
            ig.InstagramClient.refresh_instagram_login("fixture-before")
        with patch.object(ig.requests, "get", side_effect=requests.ConnectionError("fixture-before")), \
             self.assertRaises(ig.InstagramAPIError) as raised:
            ig.InstagramClient.refresh_instagram_login("fixture-before")
        self.assertNotIn("fixture-before", str(raised.exception))

    def test_preflight_script_entrypoint_never_refreshes_or_writes(self):
        with patch.dict(os.environ, {"IG_VERIFY_ONLY": "true", "IG_AUTH_MODE": "facebook"}), \
             patch.object(ig.requests, "request", side_effect=[
                self.request_result({"username": "expected-handle"}),
                self.request_result({"data": [{"quota_usage": 0}]}),
                self.request_result({"data": [{"id": "1", "media_type": "VIDEO"}]}),
                self.request_result({"data": [{"name": "reach", "values": [{"value": 14}]}]}),
             ]), patch.object(ig.requests, "get") as refresh, \
             patch.object(refresh_token, "update_github_secret") as save, \
             patch.object(refresh_token, "TelegramNotifier") as notifier:
            refresh_token.main()
        save.assert_not_called()
        refresh.assert_not_called()
        notifier.assert_not_called()

    def test_publish_permission_failure_never_reads_ready_queue_or_publishes(self):
        with patch.object(publish.config, "check_required_env_vars"), \
             patch.object(publish.config, "load_sheets_service_account_json"), \
             patch.object(publish, "SheetsClient") as sheets, \
             patch.object(publish, "TelegramNotifier") as notifier, \
             patch.object(publish, "DriveClient") as drive, \
             patch.dict(os.environ, {"GOOGLE_SHEET_ID": "sheet", "TELEGRAM_BOT_TOKEN": "fixture",
                                     "TELEGRAM_CHAT_ID": "chat"}), \
             patch.object(ig.requests, "request", return_value=self.request_result({"error": {"code": 200}}, 400)) as request:
            sheets.return_value.is_paused.return_value = False
            sheets.return_value.get_stale_publishing_rows.return_value = []
            with self.assertRaises(SystemExit):
                publish.main()
        self.assertIn("Meta 200", notifier.return_value.alert_critical.call_args.args[1])
        sheets.return_value.get_ready_posts_due_now.assert_not_called()
        drive.assert_not_called()
        self.assertEqual(request.call_args.args[0], "GET")
