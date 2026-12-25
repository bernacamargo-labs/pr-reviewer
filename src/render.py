"""Turn the review into the text posted on the pull request."""
import json
import re
from urllib.parse import quote

MARKER = "<!-- pr-reviewer -->"
CATEGORIES = {"security_high_or_critical", "data_deletion", "public_api_change"}
SEVERITIES = ["grave", "medio", "baixo"]
LABELS = {"grave": "Grave", "medio": "Médio", "baixo": "Baixo"}
HEADLINES = {
    "APPROVE": "**Aprovado.**",
    "REQUEST_CHANGES": "**Mudanças pedidas.**",
    "COMMENT": "**Só comentário: a decisão é sua.**",
}


def parse_result(raw):
    """Validate the model's answer again here: this side holds the App token."""
    if "sk-ant-" in raw:
        raise ValueError("the review contains something that looks like a credential")
    r = json.loads(raw)
    ok = (
        isinstance(r, dict)
        and isinstance(r.get("summary"), str)
        and isinstance(r.get("review_complete"), bool)
        and isinstance(r.get("red_categories"), list)
        and all(c in CATEGORIES for c in r["red_categories"])
        and isinstance(r.get("findings"), list)
        and all(
            isinstance(f, dict)
            and f.get("severity") in SEVERITIES
            and isinstance(f.get("line"), int)
            and all(isinstance(f.get(k), str) for k in ("file", "title", "detail"))
            for f in r["findings"]
        )
    )
    if not ok:
        raise ValueError("the review does not match the schema")
    return r


def clean(text, limit):
    """No hidden comments, no pings, bounded length."""
    text = text.replace("<!--", "&lt;!--")
    text = re.sub(r"@(?=\w)", "@\u200b", text).strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def body(event, reasons, result, repo, sha):
    lines = [MARKER, f"{HEADLINES[event]} Motivo: {'; '.join(reasons)}.", ""]
    lines += [clean(result["summary"], 3000), ""]
    findings = sorted(result["findings"], key=lambda f: SEVERITIES.index(f["severity"]))
    if findings:
        lines.append("**Achados**")
        for f in findings[:20]:
            path = clean(f["file"], 300).replace("`", "").replace("\n", " ")
            anchor = f"#L{f['line']}" if f["line"] > 0 else ""
            where = f"{path}:{f['line']}" if anchor else path
            url = f"https://github.com/{repo}/blob/{sha}/{quote(path)}{anchor}"
            title = clean(f["title"], 200).replace("\n", " ")
            detail = clean(f["detail"], 1500).replace("\n", "\n  ")
            lines.append(f"- **{LABELS[f['severity']]}** · [`{where}`]({url}): {title}\n  {detail}")
        if len(findings) > 20:
            lines.append(f"- E mais {len(findings) - 20} achados não listados.")
    else:
        lines.append("Nenhum achado.")
    lines += ["", f"_Revisão automática do commit `{sha[:12]}`._"]
    return "\n".join(lines)
