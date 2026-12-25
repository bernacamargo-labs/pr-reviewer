"""Apply the policy and post the review. The only step that holds the App token."""
import os
import sys

import yaml

import gh
from decide import decide
from render import body, parse_result


def dismiss(app_token, read_token, repo, number, states, message):
    for r in gh.bot_reviews(read_token, repo, number):
        if r["state"] in states:
            gh.call(app_token, "PUT", f"/repos/{repo}/pulls/{number}/reviews/{r['id']}/dismissals",
                    {"message": message, "event": "DISMISS"})
            print(f"dismissed review {r['id']}")


def publish(app_token, read_token, repo, number, sha, workflow, policy_path, wanted, raw):
    """Return the process exit code."""
    def drop_approvals(message):
        dismiss(app_token, read_token, repo, number, {"APPROVED"}, message)

    if not wanted:
        drop_approvals("O CI não passou no commit atual.")
        return 0
    if not raw:
        drop_approvals("A revisão do commit atual falhou.")
        print("the review step produced no result", file=sys.stderr)
        return 1
    try:
        result = parse_result(raw)
    except ValueError as e:
        drop_approvals("A revisão do commit atual falhou.")
        print(f"unusable review: {e}", file=sys.stderr)
        return 1

    default = gh.call(read_token, "GET", f"/repos/{repo}")["default_branch"]
    text = gh.file_or_none(read_token, repo, policy_path, default)
    policy = yaml.safe_load(text) if text else None
    files = gh.pages(read_token, f"/repos/{repo}/pulls/{number}/files")

    # Read the head after the files: if it moved, the files may not be the reviewed ones.
    pr = gh.call(read_token, "GET", f"/repos/{repo}/pulls/{number}")
    if pr["state"] != "open" or pr["head"]["sha"] != sha:
        drop_approvals("Há commits novos depois desta aprovação.")
        print("the pull request moved on; nothing posted")
        return 0
    if not gh.ci_passed(read_token, repo, workflow, sha):
        drop_approvals("O CI não passou no commit atual.")
        print("CI is no longer green; nothing posted")
        return 0

    event, reasons = decide(files, pr["changed_files"], policy, result)
    dismiss(app_token, read_token, repo, number, {"APPROVED", "CHANGES_REQUESTED"},
            "Substituída por uma revisão mais nova.")
    gh.call(app_token, "POST", f"/repos/{repo}/pulls/{number}/reviews",
            {"commit_id": sha, "event": event, "body": body(event, reasons, result, repo, sha)})
    print(f"posted {event}: {'; '.join(reasons)}")
    return 0


if __name__ == "__main__":
    e = os.environ
    sys.exit(publish(e["APP_TOKEN"], e["GH_TOKEN"], e["GITHUB_REPOSITORY"], int(e["PR_NUMBER"]),
                     e["HEAD_SHA"], e.get("CI_WORKFLOW"), e["POLICY_PATH"],
                     e["REVIEW_WANTED"] == "true", e.get("RESULT", "")))
