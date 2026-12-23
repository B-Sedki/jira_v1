import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

from src.webapp import create_app


class WebAppTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.project_root = Path(self.directory.name)
        self.config_path = self.project_root / "config.yaml"
        self.config_path.write_text(yaml.safe_dump({
            "jira": {"base_url": "https://jira.example", "auth_mode": "bearer", "token_env": "JIRA_TOKEN", "token": "", "verify_ssl": True},
            "report": {"start_date": "2026-12-01", "end_date": "2026-12-07", "output_dir": "output", "team": ["sedki.bani"], "incident_types": ["Incident"], "request_types": ["Demande"]},
        }, sort_keys=False), encoding="utf-8")
        self.password_patch = patch.dict(os.environ, {"WEB_USERNAME": "admin", "WEB_PASSWORD": "test-password"})
        self.password_patch.start()
        self.app = create_app(self.config_path, self.project_root)
        self.app.config["TESTING"] = True
        self.client = self.app.test_client()
        self.auth = ("admin", "test-password")

    def tearDown(self):
        self.password_patch.stop()
        self.directory.cleanup()

    def test_requires_authentication(self):
        self.assertEqual(self.client.get("/").status_code, 401)

    def test_index_shows_team(self):
        response = self.client.get("/", auth=self.auth)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"sedki.bani", response.data)

    def test_save_updates_dates_team_and_token_without_displaying_it(self):
        response = self.client.post("/config", auth=self.auth, data={
            "base_url": "https://jira.example", "auth_mode": "bearer", "token_env": "JIRA_TOKEN",
            "token": "new-secret", "verify_ssl": "on", "start_date": "2026-12-10",
            "end_date": "2026-12-17", "output_dir": "output", "team": "sedki.bani\nrania.nasri",
            "incident_types": "Incident", "request_types": "Demande", "automated_reporter": "Supervision_Open",
            "automated_priority": "P1", "client_field": "", "client_ticket_field": "", "action_field": "",
        })
        self.assertEqual(response.status_code, 302)
        config = yaml.safe_load(self.config_path.read_text(encoding="utf-8"))
        self.assertEqual(config["report"]["start_date"], "2026-12-10")
        self.assertEqual(config["report"]["team"], ["sedki.bani", "rania.nasri"])
        self.assertEqual(config["jira"]["token"], "new-secret")
        page = self.client.get("/", auth=self.auth)
        self.assertNotIn(b"new-secret", page.data)


if __name__ == "__main__":
    unittest.main()
