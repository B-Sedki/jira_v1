import re
from html import unescape
from datetime import datetime, timezone
from .models import Ticket
from .exclusions import contains_excluded_phrase


def value(field):
    if field is None: return ""
    if isinstance(field, dict): return str(field.get("displayName") or field.get("value") or field.get("name") or "")
    return str(field)


def client_name(fields, client_field=""):
    if client_field and fields.get(client_field):
        return value(fields[client_field])
    components = fields.get("components") or []
    return ", ".join(
        component.get("name", "").strip()
        for component in components
        if component.get("name", "").strip()
    )


def _comment_timestamp(comment):
    timestamp = comment["created"].replace("Z", "+00:00")
    if re.search(r"[+-]\d{4}$", timestamp):
        timestamp = timestamp[:-5] + timestamp[-5:-2] + ":" + timestamp[-2:]
    parsed = datetime.fromisoformat(timestamp)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _ordered_comments(fields):
    comments = (fields.get("comment") or {}).get("comments", [])
    dated = [comment for comment in comments if comment.get("created")]
    undated = [comment for comment in comments if not comment.get("created")]
    dated.sort(key=_comment_timestamp, reverse=True)
    return dated + list(reversed(undated))


def _team_member_for_identity(identity_values, team):
    normalized_identities = {
        str(identity).strip().casefold()
        for identity in identity_values
        if identity
    }
    identity_tokens = [
        set(re.findall(r"[^\W_]+", identity))
        for identity in normalized_identities
    ]
    for member in team:
        normalized_member = member.strip().casefold()
        member_tokens = set(re.findall(r"[^\W_]+", normalized_member))
        if normalized_member in normalized_identities or any(
            member_tokens == tokens for tokens in identity_tokens
        ):
            first_name = re.split(r"[.@]", member.strip(), maxsplit=1)[0]
            return first_name[:1].upper() + first_name[1:]
    return ""


def _assignee_name(fields, team):
    assignee = fields.get("assignee") or {}
    if isinstance(assignee, dict):
        assignee_identity = [
            assignee.get(field)
            for field in ("name", "key", "accountId", "emailAddress", "displayName")
        ]
        team_member = _team_member_for_identity(assignee_identity, team)
        if team_member:
            return team_member

    for comment in _ordered_comments(fields):
        author = comment.get("author") or {}
        if not isinstance(author, dict):
            continue
        author_identity = [
            author.get(field)
            for field in ("name", "key", "accountId", "emailAddress", "displayName")
        ]
        team_member = _team_member_for_identity(author_identity, team)
        if team_member:
            return team_member
    return value(assignee) or "Non assigné"


def _comment_text(comment):
    text = unescape(str(comment.get("body", "")))
    text = re.sub(
        r"\{code(?::[^}]*)?\}.*?(?:\{code\}|$)",
        " ",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
    text = re.sub(r"<img\b[^>]*>", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"![^!\r\n]+!", " ", text)
    text = re.sub(
        r"\[\^[^\]\r\n]+\.(?:png|jpe?g|gif|bmp|webp|svg)\]",
        " ",
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"<br\s*/?>|</(?:p|div|li)>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"[*_`~#]", "", text)
    return text


def _summarize_comment(comment):
    boilerplate = re.compile(
        r"^(?:bonjour|bonsoir|cordialement|bien cordialement|cdlt|crdt|"
        r"merci\b.*|je vous remercie\b.*|thank you\b.*|cordially|regards)"
        r"[.! ,]*$",
        re.IGNORECASE,
    )
    signature = re.compile(
        r"^\s*(?:bien\s+cordialement|cordialement|cdlt|crdt|cordially|regards)\b",
        re.IGNORECASE,
    )
    inline_signature = re.compile(
        r"\s+(?:bien\s+cordialement|cordialement|cdlt|crdt|cordially|regards)"
        r"\b.*$",
        re.IGNORECASE,
    )
    log_line = re.compile(
        r"^(?:\[.*\]\$|filesystem\b|size\s+used\s+avail|/dev/|"
        r"[-\w./]+@\S+\s+\S+\s+)",
        re.IGNORECASE,
    )
    text = _comment_text(comment)
    text = re.sub(r"\[[^\]\r\n]+\]\$.*", "", text)
    text = re.sub(r"(?im)^\s*Filesystem\b.*$", "", text)
    lines = []
    for line in text.splitlines():
        if signature.match(line):
            break
        line = inline_signature.sub("", line)
        line = re.sub(r"\s+", " ", line).strip(" \t|")
        if not line or log_line.match(line):
            continue
        lines.append(line)

    sentences = []
    for line in lines:
        sentences.extend(re.split(r"(?<=[.!?])\s+", line))
    sentences = [
        sentence.strip()
        for sentence in sentences
        if sentence.strip() and not boilerplate.match(sentence.strip())
    ]
    if not sentences:
        return ""
    action_words = re.compile(
        r"\b(effectu\w*|réalis\w*|install\w*|corrig\w*|résol\w*|"
        r"relanc\w*|repris\w*|déploy\w*|termin\w*|succès|attend\w*|"
        r"en cours|test\w*|compil\w*|ménage|nettoy\w*|devrai\w*|retour)\b",
        re.IGNORECASE,
    )
    ranked = sorted(
        enumerate(sentences),
        key=lambda item: (not bool(action_words.search(item[1])), item[0]),
    )
    selected = sorted(index for index, _ in ranked[:2])
    summary = " ".join(sentences[index] for index in selected).strip()
    if len(summary) > 260:
        summary = summary[:257].rsplit(" ", 1)[0].rstrip(" ,;:") + "..."
    return summary


def latest_action(fields, action_field="", excluded_phrases=()):
    if action_field and fields.get(action_field):
        action = value(fields[action_field])
        return "" if contains_excluded_phrase(action, excluded_phrases) else action
    for comment in _ordered_comments(fields):
        if contains_excluded_phrase(comment.get("body", ""), excluded_phrases):
            continue
        summary = _summarize_comment(comment)
        if summary:
            return summary
    return ""

def transform_issue(issue, cfg):
    f = issue.get("fields", {})
    issue_type = value(f.get("issuetype"))
    priority = value(f.get("priority")).strip().casefold()
    if priority == "p1": category = "Incident"
    elif issue_type in cfg["incident_types"]: category = "Incident"
    elif issue_type in cfg["request_types"]: category = "Demande"
    else: category = "À classer"
    raw_date = f.get("updated") or f.get("created") or ""
    try: date = datetime.fromisoformat(raw_date.replace("Z", "+00:00")).strftime("%d/%m/%Y")
    except ValueError: date = raw_date[:10]
    key = issue.get("key", "")
    return Ticket(
        key=key, url=f'{cfg["base_url"].rstrip("/")}/browse/{key}',
        client=client_name(f, cfg.get("client_field", "")),
        client_ticket=value(f.get(cfg.get("client_ticket_field", ""))),
        date=date, category=category, description=value(f.get("summary")),
        actions=latest_action(
            f,
            cfg.get("action_field", ""),
            cfg.get("excluded_description_phrases", []),
        ),
        assignee=_assignee_name(f, cfg.get("team", [])), status=value(f.get("status"))
    )
