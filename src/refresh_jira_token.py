import argparse
import json
import os
import re
import tempfile
from pathlib import Path

import requests
import yaml


def _find_api_key(value):
    if isinstance(value, dict):
        for key, candidate in value.items():
            normalized_key = re.sub(r"[^a-z]", "", str(key).casefold())
            if normalized_key == "apikey" and isinstance(candidate, str):
                api_key = candidate.strip()
                if api_key and api_key.casefold() != "null":
                    return api_key
        for candidate in value.values():
            api_key = _find_api_key(candidate)
            if api_key:
                return api_key
    elif isinstance(value, list):
        for candidate in value:
            api_key = _find_api_key(candidate)
            if api_key:
                return api_key
    return None


def _atomic_write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f"{path.name}.", suffix=".tmp", dir=path.parent
    )
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as output_file:
            output_file.write(content)
        if os.name != "nt":
            os.chmod(temporary_path, 0o600)
        os.replace(temporary_path, path)
    finally:
        temporary_path.unlink(missing_ok=True)


def _replace_jira_token(config_text, token):
    jira_header = re.search(r"(?m)^jira:[ \t]*(?:#.*)?(?:\r?\n|$)", config_text)
    if not jira_header:
        raise ValueError("La section 'jira' est absente de la configuration.")

    section_start = jira_header.end()
    next_section = re.search(
        r"(?m)^[^\s#][^\r\n]*(?:\r?\n|$)", config_text[section_start:]
    )
    section_end = (
        section_start + next_section.start() if next_section else len(config_text)
    )
    section = config_text[section_start:section_end]

    key_lines = list(re.finditer(r"(?m)^(?P<indent> +)[\w-]+[ \t]*:", section))
    if not key_lines:
        raise ValueError("La section 'jira' ne contient aucun paramètre.")
    direct_indent = min(len(match.group("indent")) for match in key_lines)
    token_lines = [
        match
        for match in re.finditer(
            r"(?m)^(?P<indent> +)token[ \t]*:[^\r\n]*(?P<newline>\r?\n|$)",
            section,
        )
        if len(match.group("indent")) == direct_indent
    ]
    if len(token_lines) != 1:
        raise ValueError("Le paramètre jira.token doit exister une seule fois.")

    match = token_lines[0]
    replacement = (
        f'{match.group("indent")}token: {json.dumps(token)}{match.group("newline")}'
    )
    updated_section = section[: match.start()] + replacement + section[match.end() :]
    return config_text[:section_start] + updated_section + config_text[section_end:]


def refresh_token(base_url, current_token, verify_ssl=True):
    response = requests.post(
        f"{base_url.rstrip('/')}/plugins/servlet/fetchtokens",
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {current_token}",
        },
        json={
            "name": "newToken_2days",
            "expiryTime": "custom",
            "expiryInterval": "days",
            "expiryIntervalCount": "2",
        },
        verify=verify_ssl,
        timeout=60,
    )
    if not response.ok:
        raise requests.HTTPError(
            f"HTTP {response.status_code} lors du renouvellement du token.",
            response=response,
        )
    try:
        payload = response.json()
    except ValueError as exc:
        raise ValueError("La réponse Jira n'est pas un JSON valide.") from exc
    api_key = _find_api_key(payload)
    if not api_key:
        raise ValueError("La réponse Jira ne contient pas de champ 'Api Key'.")
    return api_key


def main():
    parser = argparse.ArgumentParser(
        description="Renouvelle le token Jira et met à jour jira.token dans la configuration."
    )
    parser.add_argument("--config", default="config.yaml")
    args = parser.parse_args()

    try:
        config_path = Path(args.config)
        with config_path.open("r", encoding="utf-8", newline="") as config_file:
            config_text = config_file.read()
        config = yaml.safe_load(config_text)
        jira = config["jira"]
        token_env = jira.get("token_env", "JIRA_TOKEN")
        current_token = jira.get("token") or os.getenv(token_env)
        if not current_token:
            raise ValueError(
                f"Renseignez jira.token dans {config_path} ou la variable {token_env}."
            )
        _replace_jira_token(config_text, "token-placeholder")
        new_token = refresh_token(
            jira["base_url"], current_token, jira.get("verify_ssl", True)
        )
        updated_config = _replace_jira_token(config_text, new_token)
        _atomic_write(config_path, updated_config)
    except FileNotFoundError as exc:
        print(f"Erreur : fichier requis absent ({exc.filename}).")
        return 1
    except requests.RequestException as exc:
        status = exc.response.status_code if exc.response is not None else "indisponible"
        print(f"Échec du renouvellement Jira (HTTP {status}).")
        print("Le token existant n'a pas été remplacé.")
        return 1
    except (KeyError, TypeError, ValueError, yaml.YAMLError) as exc:
        print(f"Échec du renouvellement Jira : {exc}")
        print("Le token existant n'a pas été remplacé.")
        return 1
    except OSError as exc:
        print(f"Erreur de lecture/écriture du token : {exc}")
        return 1

    print(f"Token Jira renouvelé et enregistré dans jira.token ({config_path}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
