"""Small GitHub REST client on the standard library."""
import json
import os
import urllib.error
import urllib.request

from render import MARKER

API = os.environ.get("GITHUB_API_URL", "https://api.github.com")


def call(token, method, path, data=None, accept="application/vnd.github+json"):
    req = urllib.request.Request(
        API + path,
        method=method,
        data=None if data is None else json.dumps(data).encode(),
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": accept,
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "pr-reviewer",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as res:
        raw = res.read()
    return raw.decode() if accept.endswith("raw+json") else json.loads(raw or b"null")


def pages(token, path):
    items, page, sep = [], 1, "&" if "?" in path else "?"
    while True:
        got = call(token, "GET", f"{path}{sep}per_page=100&page={page}")
        items += got
        if len(got) < 100:
            return items
        page += 1


def file_or_none(token, repo, path, ref):
    try:
        return call(token, "GET", f"/repos/{repo}/contents/{path}?ref={ref}",
                    accept="application/vnd.github.raw+json")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def ci_passed(token, repo, workflow, sha):
    """True when the newest pull_request run of `workflow` on `sha` succeeded."""
    if not workflow:
        return True
    runs = call(token, "GET", f"/repos/{repo}/actions/workflows/{workflow}/runs"
                              f"?head_sha={sha}&event=pull_request&per_page=100")["workflow_runs"]
    if not runs:
        return False
    newest = max(runs, key=lambda r: r["run_number"])
    return newest["status"] == "completed" and newest["conclusion"] == "success"


def bot_reviews(token, repo, number):
    return [r for r in pages(token, f"/repos/{repo}/pulls/{number}/reviews")
            if (r.get("user") or {}).get("type") == "Bot" and MARKER in (r.get("body") or "")]
