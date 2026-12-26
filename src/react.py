"""Show that a review is running with an eyes reaction on the pull request.

A reaction is only a signal, so a failure here is printed and never stops the review.
"""
import os

import gh
from prepare import plan


def add(app_token, repo, number):
    # Asking twice returns the reaction that is already there.
    return gh.call(app_token, "POST", f"/repos/{repo}/issues/{number}/reactions",
                   {"content": "eyes"})["id"]


def start(app_token, read_token, repo, number, sha, workflow):
    try:
        pr, review, why = plan(read_token, repo, number, sha, workflow)
        print(why)
        if review:
            add(app_token, repo, pr["number"])
    except OSError as e:
        print(f"could not add the reaction: {e}")


def clear(app_token, repo, number):
    try:
        gh.call(app_token, "DELETE",
                f"/repos/{repo}/issues/{number}/reactions/{add(app_token, repo, number)}")
    except OSError as e:
        print(f"could not remove the reaction: {e}")


if __name__ == "__main__":
    e = os.environ
    start(e["APP_TOKEN"], e["GH_TOKEN"], e["GITHUB_REPOSITORY"],
          e.get("PR_NUMBER"), e.get("HEAD_SHA"), e.get("CI_WORKFLOW"))
