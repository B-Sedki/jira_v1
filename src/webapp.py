import argparse
import hmac
import os
import subprocess
import tempfile
import threading
from functools import wraps
from pathlib import Path

import yaml
from flask import Flask, abort, jsonify, redirect, render_template, request, send_from_directory, url_for


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class JobManager:
    def __init__(self, project_root):
        self.project_root = project_root
        self.lock = threading.Lock()
        self.running = False
        self.output = ""

    def start(self, args, config_path):
        with self.lock:
            if self.running:
                return False
            self.running = True
            self.output = ""
        thread = threading.Thread(target=self._run, args=(args, config_path), daemon=True)
        thread.start()
        return True

    def _run(self, args, config_path):
        python = Path(os.sys.executable)
        environment = os.environ.copy()
        try:
            config = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
            jira = config.get("jira", {})
            token = jira.get("token")
            if token:
                environment[jira.get("token_env", "JIRA_TOKEN")] = token
        except (OSError, yaml.YAMLError):
            pass

        process = subprocess.Popen(
            [str(python), *args],
            cwd=self.project_root,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if process.stdout:
            with process.stdout:
                for line in process.stdout:
                    with self.lock:
                        self.output = (self.output + line)[-30000:]
        process.wait()
        with self.lock:
            self.output += f"\nProcessus terminé avec le code {process.returncode}.\n"
            self.running = False

    def status(self):
        with self.lock:
            return {"running": self.running, "output": self.output}


def _atomic_save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as output:
            yaml.safe_dump(data, output, allow_unicode=True, sort_keys=False)
        if os.name != "nt":
            os.chmod(temporary_path, 0o600)
        os.replace(temporary_path, path)
    finally:
        temporary_path.unlink(missing_ok=True)


def _text_list(value):
    return [item.strip() for item in value.replace("\r", "").split("\n") if item.strip()]


def create_app(config_path=None, project_root=None):
    project_root = Path(project_root or PROJECT_ROOT).resolve()
    config_path = Path(config_path or project_root / "config.yaml").resolve()

    app = Flask(__name__)
    app.config["CONFIG_PATH"] = config_path
    app.config["PROJECT_ROOT"] = project_root
    app.config["JOBS"] = JobManager(project_root)

    username = os.getenv("WEB_USERNAME", "admin")
    password = os.getenv("WEB_PASSWORD", "")

    def authorized():
        auth = request.authorization
        return bool(password and auth and hmac.compare_digest(auth.username, username) and hmac.compare_digest(auth.password, password))

    def require_auth(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not password:
                abort(503, description="Configurez WEB_PASSWORD sur le serveur.")
            if not authorized():
                return ("Authentification requise", 401, {"WWW-Authenticate": 'Basic realm="V1 Jira"'})
            return view(*args, **kwargs)

        return wrapped

    @app.route("/")
    @require_auth
    def index():
        config = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
        jira = config.setdefault("jira", {})
        report = config.setdefault("report", {})
        report.setdefault("team", [])
        report.setdefault("incident_types", ["Incident"])
        report.setdefault("request_types", ["Demande"])
        return render_template(
            "index.html",
            jira=jira,
            report=report,
            token_configured=bool(jira.get("token") or os.getenv(jira.get("token_env", "JIRA_TOKEN"))),
            status=app.config["JOBS"].status(),
        )

    @app.route("/config", methods=["POST"])
    @require_auth
    def save_config():
        config = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
        jira = config.setdefault("jira", {})
        report = config.setdefault("report", {})

        jira["base_url"] = request.form.get("base_url", "").strip()
        jira["auth_mode"] = request.form.get("auth_mode", "bearer").strip()
        jira["token_env"] = request.form.get("token_env", "JIRA_TOKEN").strip() or "JIRA_TOKEN"
        jira["verify_ssl"] = request.form.get("verify_ssl") == "on"
        submitted_token = request.form.get("token", "").strip()
        if submitted_token:
            jira["token"] = submitted_token

        report["start_date"] = request.form.get("start_date", "").strip()
        report["end_date"] = request.form.get("end_date", "").strip()
        report["output_dir"] = request.form.get("output_dir", "output").strip() or "output"
        report["team"] = _text_list(request.form.get("team", ""))
        report["incident_types"] = _text_list(request.form.get("incident_types", ""))
        report["request_types"] = _text_list(request.form.get("request_types", ""))
        report["automated_reporter"] = request.form.get("automated_reporter", "Supervision_Open").strip()
        report["automated_priority"] = request.form.get("automated_priority", "P1").strip()
        report["client_field"] = request.form.get("client_field", "").strip()
        report["client_ticket_field"] = request.form.get("client_ticket_field", "").strip()
        report["action_field"] = request.form.get("action_field", "").strip()

        _atomic_save(config_path, config)
        os.chmod(config_path, 0o600)
        return redirect(url_for("index") + "?saved=1")

    @app.route("/action/<name>", methods=["POST"])
    @require_auth
    def action(name):
        actions = {
            "report": ["-m", "src.main", "--config", str(config_path)],
            "test": ["-m", "src.main", "--config", str(config_path), "--test-jira"],
            "demo": ["-m", "src.main", "--config", str(config_path), "--demo"],
            "refresh": ["-m", "src.refresh_jira_token", "--config", str(config_path)],
        }
        if name not in actions:
            abort(404)
        if not app.config["JOBS"].start(actions[name], config_path):
            return jsonify({"error": "Une tâche est déjà en cours."}), 409
        return redirect(url_for("index") + "?started=1")

    @app.route("/status")
    @require_auth
    def status():
        return jsonify(app.config["JOBS"].status())

    @app.route("/documents")
    @require_auth
    def documents():
        config = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
        output_dir = Path(config.get("report", {}).get("output_dir", "output"))
        if not output_dir.is_absolute():
            output_dir = project_root / output_dir
        files = sorted(output_dir.glob("*.docx"), key=lambda path: path.stat().st_mtime, reverse=True)
        return jsonify([{"name": path.name, "url": url_for("download", filename=path.name)} for path in files[:20]])

    @app.route("/download/<path:filename>")
    @require_auth
    def download(filename):
        config = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
        output_dir = Path(config.get("report", {}).get("output_dir", "output"))
        if not output_dir.is_absolute():
            output_dir = project_root / output_dir
        candidate = (output_dir / filename).resolve()
        if candidate.parent != output_dir.resolve() or not candidate.is_file():
            abort(404)
        return send_from_directory(candidate.parent, candidate.name, as_attachment=True)

    return app


def main():
    parser = argparse.ArgumentParser(description="Interface Jira V1")
    parser.add_argument("--config", default="config.yaml")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    app = create_app(config_path=PROJECT_ROOT / args.config, project_root=PROJECT_ROOT)
    app.run(host=args.host, port=args.port, debug=False)


if __name__ == "__main__":
    main()
