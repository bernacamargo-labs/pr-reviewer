"""Find the pull request and say whether it needs a review. Reads only."""
import json
import os
import sys

import gh


def plan(token, repo, number, sha, workflow):
    """Return (pull request or None, whether to review it, why)."""
    if number:
        pr, forced = gh.call(token, "GET", f"/repos/{repo}/pulls/{int(number)}"), True
    else:
        found = [p for p in gh.pages(token, f"/repos/{repo}/commits/{sha}/pulls")
                 if p["state"] == "open" and p["head"]["sha"] == sha]
        if not found:
            return None, False, "no open pull request has this commit as its head"
        pr, forced = gh.call(token, "GET", f"/repos/{repo}/pulls/{found[0]['number']}"), False
    if pr["state"] != "open":
        return None, False, "the pull request is closed"
    if (pr["head"].get("repo") or {}).get("full_name") != repo:
        return None, False, "the pull request comes from a fork"
    head = pr["head"]["sha"]
    if not gh.ci_passed(token, repo, workflow, head):
        return pr, False, "CI has not passed on this commit"
    if not forced and any(r["commit_id"] == head and r["state"] != "DISMISSED"
                          for r in gh.bot_reviews(token, repo, pr["number"])):
        return None, False, "this commit already has a review"
    return pr, True, "ready for review"


def main():
    env = os.environ
    pr, review, why = plan(env["GH_TOKEN"], env["GITHUB_REPOSITORY"],
                           env.get("PR_NUMBER"), env.get("HEAD_SHA"), env.get("CI_WORKFLOW"))
    print(why)
    out = {"pr": "", "sha": "", "base": "", "review": "false"}
    if pr:
        out = {"pr": pr["number"], "sha": pr["head"]["sha"], "base": pr["base"]["sha"],
               "review": str(review).lower()}
        os.makedirs("ctx", exist_ok=True)
        with open("ctx/pr.json", "w") as f:
            json.dump({"title": pr["title"], "body": pr["body"], "base": pr["base"]["ref"],
                       "head": pr["head"]["ref"], "author": pr["user"]["login"]},
                      f, ensure_ascii=False, indent=2)
    with open(env["GITHUB_OUTPUT"], "a") as f:
        f.writelines(f"{k}={v}\n" for k, v in out.items())


if __name__ == "__main__":
    sys.exit(main())
