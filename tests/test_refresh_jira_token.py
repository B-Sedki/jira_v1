from contextlib import redirect_stdout
from io import StringIO
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from src.refresh_jira_token import (
    _atomic_write,
    _find_api_key,
    _replace_jira_token,
    main,
    refresh_token,
)


class RefreshJiraTokenTests(unittest.TestCase):
    def test_extracts_api_key_with_spaced_field_name(self):
        self.assertEqual(
            _find_api_key({"result": {"Api Key ": "new-secret"}}),
            "new-secret",
        )

    @patch("src.refresh_jira_token.requests.post")
    def test_requests_two_day_bearer_token(self, post):
        response = Mock(ok=True)
        response.json.return_value = {"Api Key ": "new-secret"}
        post.return_value = response

        token = refresh_token("https://jira.example/", "old-secret")

        self.assertEqual(token, "new-secret")
        args, kwargs = post.call_args
        self.assertEqual(
            args[0], "https://jira.example/plugins/servlet/fetchtokens"
        )
        self.assertEqual(
            kwargs["headers"]["Authorization"], "Bearer old-secret"
        )
        self.assertEqual(kwargs["json"]["expiryIntervalCount"], "2")

    def test_atomic_write_replaces_configuration(self):
        with tempfile.TemporaryDirectory() as directory:
            config_file = Path(directory) / "config.yaml"
            config_file.write_text(
                'jira:\n  token: "old-secret"\n', encoding="utf-8"
            )

            _atomic_write(
                config_file,
                _replace_jira_token(
                    config_file.read_text(encoding="utf-8"), "new-secret"
                ),
            )

            self.assertEqual(
                config_file.read_text(encoding="utf-8"),
                'jira:\n  token: "new-secret"\n',
            )
            self.assertEqual(
                sorted(path.name for path in Path(directory).iterdir()),
                ["config.yaml"],
            )

    def test_http_failure_preserves_existing_token(self):
        with tempfile.TemporaryDirectory() as directory:
            config_file = Path(directory) / "config.yaml"
            config_file.write_text(
                'jira:\n  base_url: "https://jira.example"\n  token: "current-secret"\n',
                encoding="utf-8",
            )
            response = Mock(ok=False, status_code=403)

            with (
                patch(
                    "sys.argv",
                    ["refresh_jira_token", "--config", str(config_file)],
                ),
                patch(
                    "src.refresh_jira_token.requests.post",
                    return_value=response,
                ),
                redirect_stdout(StringIO()),
            ):
                result = main()

            self.assertEqual(result, 1)
            self.assertEqual(
                config_file.read_text(encoding="utf-8"),
                'jira:\n  base_url: "https://jira.example"\n  token: "current-secret"\n',
            )

    def test_success_updates_config_without_printing_new_token(self):
        with tempfile.TemporaryDirectory() as directory:
            config_file = Path(directory) / "config.yaml"
            config_file.write_text(
                'jira:\n  base_url: "https://jira.example"\n  token: "current-secret"\n',
                encoding="utf-8",
            )
            response = Mock(ok=True)
            response.json.return_value = {"Api Key ": "rotated-secret"}
            output = StringIO()

            with (
                patch(
                    "sys.argv",
                    ["refresh_jira_token", "--config", str(config_file)],
                ),
                patch(
                    "src.refresh_jira_token.requests.post",
                    return_value=response,
                ),
                redirect_stdout(output),
            ):
                result = main()

            self.assertEqual(result, 0)
            self.assertEqual(
                config_file.read_text(encoding="utf-8"),
                'jira:\n  base_url: "https://jira.example"\n  token: "rotated-secret"\n',
            )
            self.assertNotIn("rotated-secret", output.getvalue())

    def test_success_uses_environment_token_and_saves_new_token_to_config(self):
        with tempfile.TemporaryDirectory() as directory:
            config_file = Path(directory) / "config.yaml"
            original_config = (
                'jira:\n  base_url: "https://jira.example"\n  token: ""\n'
            )
            config_file.write_text(original_config, encoding="utf-8")
            response = Mock(ok=True)
            response.json.return_value = {"Api Key ": "rotated-secret"}

            with (
                patch(
                    "sys.argv",
                    ["refresh_jira_token", "--config", str(config_file)],
                ),
                patch.dict("os.environ", {"JIRA_TOKEN": "initial-secret"}),
                patch(
                    "src.refresh_jira_token.requests.post",
                    return_value=response,
                ) as post,
                redirect_stdout(StringIO()),
            ):
                result = main()

            self.assertEqual(result, 0)
            self.assertEqual(
                config_file.read_text(encoding="utf-8"),
                'jira:\n  base_url: "https://jira.example"\n  token: "rotated-secret"\n',
            )
            post.assert_called_once()

    def test_replace_token_preserves_other_configuration_and_escapes_value(self):
        config_text = (
            'jira:\n  token: ""\n  verify_ssl: true\n'
            'report:\n  output_dir: "output"\n'
        )

        updated = _replace_jira_token(config_text, 'new"secret')

        self.assertEqual(
            updated,
            'jira:\n  token: "new\\"secret"\n  verify_ssl: true\n'
            'report:\n  output_dir: "output"\n',
        )


if __name__ == "__main__":
    unittest.main()
