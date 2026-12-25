"""Turn the review into the text posted on the pull request."""
import json
import re
from urllib.parse import quote

MARKER = "<!-- pr-reviewer -->"
MAX_LISTED = 20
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


def diff_lines(patch):
    """Line numbers of the new file that a patch shows, the only ones GitHub takes."""
    lines, n = set(), None
    for row in (patch or "").split("\n"):
        hunk = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)", row)
        if hunk:
            n = int(hunk.group(1))
        elif n is not None and row[:1] in ("+", " "):
            lines.add(n)
            n += 1
    return lines


def split_findings(findings, files):
    """Worst first: (findings to comment on their line, findings for the review text)."""
    shown = {f["filename"]: diff_lines(f.get("patch")) for f in files}
    inline, rest = [], []
    for f in sorted(findings, key=lambda f: SEVERITIES.index(f["severity"])):
        fits = len(inline) < MAX_LISTED and f["line"] in shown.get(f["file"], ())
        (inline if fits else rest).append(f)
    return inline, rest


def comments(inline):
    return [{"path": f["file"], "line": f["line"], "side": "RIGHT",
             "body": f"**{LABELS[f['severity']]}**: {clean(f['title'], 200)}\n\n{clean(f['detail'], 1500)}"}
            for f in inline]


def body(event, reasons, result, repo, sha, inline, rest):
    lines = [MARKER, f"{HEADLINES[event]} Motivo: {'; '.join(reasons)}.", ""]
    lines += [clean(result["summary"], 3000), ""]
    if inline:
        lines += [f"Achados comentados na linha: {len(inline)}.", ""]
    if rest:
        lines.append("**Achados fora das linhas do diff**" if inline else "**Achados**")
        for f in rest[:MAX_LISTED]:
            path = clean(f["file"], 300).replace("`", "").replace("\n", " ")
            anchor = f"#L{f['line']}" if f["line"] > 0 else ""
            where = f"{path}:{f['line']}" if anchor else path
            url = f"https://github.com/{repo}/blob/{sha}/{quote(path)}{anchor}"
            title = clean(f["title"], 200).replace("\n", " ")
            detail = clean(f["detail"], 1500).replace("\n", "\n  ")
            lines.append(f"- **{LABELS[f['severity']]}** · [`{where}`]({url}): {title}\n  {detail}")
        if len(rest) > MAX_LISTED:
            lines.append(f"- E mais {len(rest) - MAX_LISTED} achados não listados.")
    elif not inline:
        lines.append("Nenhum achado.")
    lines += ["", f"_Revisão automática do commit `{sha[:12]}`._"]
    return "\n".join(lines)
