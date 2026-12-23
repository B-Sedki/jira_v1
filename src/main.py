import argparse, json, yaml
from datetime import datetime, timedelta
from pathlib import Path
import requests
from .jira_client import JiraClient
from .transform import transform_issue
from .exporters import export_jira_test_word, export_word
from .exclusions import contains_excluded_phrase, normalize_exclusion_text


def quote_jql(value):
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def build_jql(cfg):
    people = ", ".join(quote_jql(username) for username in cfg["team"])
    projects = ""
    if cfg.get("project_keys"):
        projects = f'project in ({", ".join(cfg["project_keys"])}) AND '

    end_exclusive = (
        datetime.strptime(cfg["end_date"], "%Y-%m-%d").date() + timedelta(days=1)
    ).isoformat()
    return (f'{projects}created >= "{cfg["start_date"]}" AND created < "{end_exclusive}" '
            f'AND assignee was in ({people}) ORDER BY created DESC')

def load_demo():
    return json.loads((Path(__file__).parents[1]/"data"/"demo_issues.json").read_text(encoding="utf-8"))["issues"]

def load_exclusion_list(path):
    return [
        line.strip()
        for line in Path(path).read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]


def filter_automated_issues(
    issues,
    automated_reporter,
    allowed_priority,
    excluded_description_phrases=(),
    excluded_ticket_keys=(),
):
    automated_reporter = automated_reporter.strip().casefold()
    allowed_priority = allowed_priority.strip().casefold()
    excluded_description_phrases = [
        normalize_exclusion_text(phrase)
        for phrase in excluded_description_phrases
        if str(phrase).strip()
    ]
    excluded_ticket_keys = {
        str(key).strip().casefold()
        for key in excluded_ticket_keys
        if str(key).strip()
    }
    included_issues = []
    excluded_count = 0
    for issue in issues:
        fields = issue.get("fields", {})
        priority = fields.get("priority") or {}
        priority_name = (
            priority.get("name", "").strip().casefold()
            if isinstance(priority, dict)
            else str(priority).strip().casefold()
        )
        if priority_name == allowed_priority:
            included_issues.append(issue)
            continue

        description = " ".join(
            str(fields.get(field) or "") for field in ("summary", "description")
        )
        if contains_excluded_phrase(description, excluded_description_phrases):
            excluded_count += 1
            continue

        if str(issue.get("key", "")).strip().casefold() in excluded_ticket_keys:
            excluded_count += 1
            continue

        reporter = fields.get("reporter") or {}
        reporter_values = {
            str(reporter.get(field, "")).strip().casefold()
            for field in ("name", "key", "displayName", "accountId", "emailAddress")
            if reporter.get(field)
        } if isinstance(reporter, dict) else {str(reporter).strip().casefold()}

        if automated_reporter not in reporter_values:
            included_issues.append(issue)
            continue

        excluded_count += 1
    return included_issues, excluded_count


def run_jira_test(jira, report, output_dir):
    jql = "assignee = currentUser() ORDER BY updated DESC"
    print(f"JQL exécutée: {jql}")

    try:
        client = JiraClient(jira)
    except ValueError as exc:
        print("Connexion Jira : KO")
        print("HTTP status (connexion): N/A")
        print(f"Erreur: {exc}")
        return 1

    connection_ok = True
    connection_status = "OK"
    try:
        status_code = client.test_connection()
        print("Connexion Jira : OK")
        print(f"HTTP status (connexion): {status_code}")
    except requests.RequestException as exc:
        connection_ok = False
        connection_status = "KO"
        print("Connexion Jira : KO")
        print(f"HTTP status (connexion): {client.last_status_code or 'N/A'}")
        print(f"Erreur de connexion: {exc}")

    try:
        issues = client.search(
            jql,
            fields=["summary", "description", "issuetype", "assignee", "status", "updated", "components", "reporter", "priority"],
            page_size=10,
            max_issues=10,
        )
        search_status = client.last_status_code
        for issue in issues:
            issue["fields"]["comment"] = {
                "comments": client.get_comments(issue["key"])
            }
        issues, excluded_count = filter_automated_issues(
            issues,
            report.get("automated_reporter", "Supervision_Open"),
            report.get("automated_priority", "P1"),
            report.get("excluded_description_phrases", []),
            report.get("excluded_ticket_keys", []),
        )
        print(f"HTTP status (recherche): {search_status}")
        print(f"Nombre de tickets trouvés: {len(issues)}")
        print(f"Tickets exclus (règles d'exclusion): {excluded_count}")
        transform_cfg = {**report, "base_url": jira["base_url"]}
        tickets = [transform_issue(issue, transform_cfg) for issue in issues]
        for issue in issues:
            fields = issue.get("fields", {})
            assignee = fields.get("assignee") or {}
            status = fields.get("status") or {}
            updated = fields.get("updated") or ""
            if updated:
                updated = datetime.fromisoformat(updated.replace("Z", "+00:00")).strftime("%d/%m/%Y")
            assignee_name = assignee.get("displayName") or assignee.get("name") or "Non assigné"
            print(
                f"{issue.get('key', '')} | "
                f"{', '.join(c.get('name', '') for c in fields.get('components', []))} | "
                f"{updated} | "
                f"{fields.get('summary', '')} | "
                f"{assignee_name} | "
                f"{status.get('name', '')}"
            )
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)
        docx_path = output_path / f"jira_test_{datetime.now():%Y%m%d_%H%M%S}.docx"
        export_jira_test_word(jql, connection_status, search_status, tickets, docx_path)
        print(f"Rapport Word créé: {docx_path.resolve()}")
        print("Collecte Jira confirmée : les tickets affichés ci-dessus sont enregistrés dans ce document.")
    except requests.RequestException as exc:
        print(f"HTTP status (recherche): {client.last_status_code or 'N/A'}")
        print("Nombre de tickets trouvés: indisponible (échec de la recherche)")
        print(f"Erreur de recherche: {exc}")
        return 1
    return 0 if connection_ok else 1


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--config", default="config.yaml")
    p.add_argument("--demo", action="store_true")
    p.add_argument("--test-jira", action="store_true", help="Teste la connexion et recherche au maximum 10 tickets.")
    p.add_argument("--start-date", help="Date de début YYYY-MM-DD; remplace config.yaml pour ce lancement.")
    p.add_argument("--end-date", help="Date de fin YYYY-MM-DD; remplace config.yaml pour ce lancement.")
    args=p.parse_args()
    config_path = Path(args.config)
    cfg=yaml.safe_load(config_path.read_text(encoding="utf-8"))
    jira={**cfg["jira"]}
    report = {
        **cfg["report"],
        "excluded_description_phrases": load_exclusion_list(
            config_path.resolve().parent / "excluded_descriptions.txt"
        ),
        "excluded_ticket_keys": load_exclusion_list(
            config_path.resolve().parent / "excluded_tickets.txt"
        ),
    }
    if args.start_date:
        datetime.strptime(args.start_date, "%Y-%m-%d")
        report["start_date"] = args.start_date
    if args.end_date:
        datetime.strptime(args.end_date, "%Y-%m-%d")
        report["end_date"] = args.end_date
    if datetime.strptime(report["end_date"], "%Y-%m-%d") < datetime.strptime(report["start_date"], "%Y-%m-%d"):
        raise SystemExit("Erreur: la date de fin doit être supérieure ou égale à la date de début.")
    if args.test_jira:
        raise SystemExit(run_jira_test(jira, report, report.get("output_dir", "output")))
    fields=["summary","description","issuetype","status","assignee","created","updated","components","reporter","priority"]
    for x in (report.get("client_field"), report.get("client_ticket_field"), report.get("action_field")):
        if x: fields.append(x)
    jql=build_jql(report)
    print(f"JQL exécutée: {jql}")
    if args.demo:
        issues = load_demo()
        search_status = "DEMO"
    else:
        client = JiraClient(jira)
        issues = client.search(jql, fields)
        search_status = client.last_status_code
        for issue in issues:
            issue["fields"]["comment"] = {
                "comments": client.get_comments(issue["key"])
            }
    issues, excluded_count = filter_automated_issues(
        issues,
        report.get("automated_reporter", "Supervision_Open"),
        report.get("automated_priority", "P1"),
        report.get("excluded_description_phrases", []),
        report.get("excluded_ticket_keys", []),
    )
    print(f"HTTP status (recherche): {search_status}")
    print(f"Tickets exclus (règles d'exclusion): {excluded_count}")
    print(f"Nombre de tickets collectés: {len(issues)}")
    transform_cfg={**report, "base_url":jira["base_url"]}
    tickets=[transform_issue(i, transform_cfg) for i in issues]
    for category in ("Incident", "Demande"):
        print(f"{category}: {sum(ticket.category == category for ticket in tickets)}")
    print(f"Types non reconnus (exclus du Word): {sum(ticket.category not in ('Incident', 'Demande') for ticket in tickets)}")
    out=Path(report.get("output_dir","output")); out.mkdir(exist_ok=True)
    stamp=f'{report["start_date"]}_{report["end_date"]}'
    docx=out/f"V1_{stamp}.docx"
    export_word(tickets,docx)
    print(f"{len(tickets)} tickets exportés")
    print(f"Word créé: {docx.resolve()}")
if __name__ == "__main__": main()
