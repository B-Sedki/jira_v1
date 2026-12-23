import base64
import binascii
import os

import requests


class JiraClient:
    def __init__(self, cfg):
        self.base_url = cfg["base_url"].rstrip("/")
        self.verify = cfg.get("verify_ssl", True)
        self.headers = {"Accept": "application/json"}
        auth_mode = cfg.get("auth_mode", "basic").lower()
        token_env = cfg.get("token_env", "JIRA_TOKEN")
        token = cfg.get("token")
        token_format = cfg.get("token_format", "plain") if token else "plain"
        token = token or os.getenv(token_env)
        if not token:
            raise ValueError(
                f"Renseignez jira.token dans la configuration ou la variable {token_env}."
            )

        username = cfg.get("username")
        self.auth = None
        if auth_mode == "basic":
            if not username:
                raise ValueError("Le champ jira.username doit être renseigné pour auth_mode: basic.")
            if token_format == "plain":
                self.auth = (username, token)
            elif token_format == "base64_basic":
                try:
                    padded_token = token + "=" * (-len(token) % 4)
                    decoded = base64.b64decode(padded_token, validate=True).decode("utf-8")
                except (binascii.Error, UnicodeDecodeError) as exc:
                    raise ValueError("jira.token n'est pas un Basic Auth Base64 valide.") from exc
                token_username, separator, password = decoded.partition(":")
                if not separator or not password or token_username != username:
                    raise ValueError(
                        "jira.token doit décoder vers username:token correspondant à jira.username."
                    )
                self.auth = (token_username, password)
            else:
                raise ValueError("jira.token_format doit être 'plain' ou 'base64_basic'.")
        elif auth_mode == "bearer":
            if token_format != "plain":
                raise ValueError("Un token Bearer doit être fourni au format brut.")
            self.headers["Authorization"] = f"Bearer {token}"
        else:
            raise ValueError("jira.auth_mode doit être 'basic' ou 'bearer'.")
        self.last_status_code = None

    def _request(self, method, path, **kwargs):
        response = requests.request(
            method,
            f"{self.base_url}{path}",
            headers=self.headers,
            auth=self.auth,
            verify=self.verify,
            timeout=60,
            **kwargs,
        )
        self.last_status_code = response.status_code
        try:
            response.raise_for_status()
        except requests.HTTPError:
            print(f"HTTP status: {response.status_code}")
            print("Réponse complète de Jira:")
            print(response.text)
            raise
        return response

    def test_connection(self):
        response = self._request("GET", "/rest/api/2/myself")
        return response.status_code

    def get_comments(self, issue_key, page_size=100):
        comments, start_at = [], 0
        while True:
            response = self._request(
                "GET",
                f"/rest/api/2/issue/{issue_key}/comment",
                params={"startAt": start_at, "maxResults": page_size},
            )
            data = response.json()
            batch = data.get("comments", [])
            comments.extend(batch)
            start_at += len(batch)
            if not batch or start_at >= data.get("total", 0):
                return comments

    def search(self, jql, fields, page_size=100, max_issues=None):
        issues, start_at = [], 0
        while True:
            request_size = page_size
            if max_issues is not None:
                remaining = max_issues - len(issues)
                if remaining <= 0:
                    break
                request_size = min(page_size, remaining)
            payload = {
                "jql": jql,
                "startAt": start_at,
                "maxResults": request_size,
                "fields": fields,
            }
            response = self._request("POST", "/rest/api/2/search", json=payload)
            data = response.json()
            batch = data.get("issues", [])
            issues.extend(batch)
            start_at += len(batch)
            if max_issues is not None and len(issues) >= max_issues:
                return issues[:max_issues]
            if not batch or start_at >= data.get("total", 0):
                break
        return issues
