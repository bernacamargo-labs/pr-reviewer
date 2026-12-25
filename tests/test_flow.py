"""prepare and publish against a fake GitHub."""
import json

import pytest

import gh
import prepare
import publish
from render import MARKER, body, parse_result

REPO, SHA, OLD = "o/r", "a" * 40, "b" * 40
POLICY = "red:\n  paths:\n    - infra/**\n"
GOOD = json.dumps({"summary": "ok", "review_complete": True, "red_categories": [], "findings": []})


class Fake:
    def __init__(self, monkeypatch, files=("web/a.ts",), policy=POLICY, ci="success", head=SHA,
                 reviews=(), head_repo=REPO):
        self.writes = []
        self.pr = {"number": 7, "state": "open", "changed_files": len(files), "title": "t", "body": "",
                   "head": {"sha": head, "ref": "h", "repo": {"full_name": head_repo}},
                   "base": {"sha": "c" * 40, "ref": "main"}, "user": {"login": "me"}}
        self.files = [{"filename": f} for f in files]
        self.reviews, self.policy, self.ci = list(reviews), policy, ci
        monkeypatch.setattr(gh, "call", self.call)

    def call(self, token, method, path, data=None, accept=""):
        if method != "GET":
            assert token == "app", "writes must use the App token"
            self.writes.append((method, path, data))
            return None
        assert token == "read"
        path, _, query = path.partition("?")
        if path == f"/repos/{REPO}":
            return {"default_branch": "main"}
        if "/contents/" in path:
            assert "ref=main" in query, "the policy must come from the default branch"
            if self.policy is None:
                raise gh.urllib.error.HTTPError(path, 404, "nf", {}, None)
            return self.policy
        if path.endswith("/runs"):
            return {"workflow_runs": [
                {"run_number": 1, "status": "completed", "conclusion": "success"},
                {"run_number": 2, "status": "completed", "conclusion": self.ci}]}
        if path.endswith("/files"):
            return self.files
        if path.endswith("/reviews"):
            return self.reviews
        if path.endswith("/pulls"):
            return [self.pr]
        return self.pr

    def publish(self, raw=GOOD, wanted=True, sha=SHA):
        return publish.publish("app", "read", REPO, 7, sha, "ci.yml", "p.yml", wanted, raw)

    def events(self):
        return [d["event"] for _, _, d in self.writes]


def review(state="APPROVED", sha=OLD, kind="Bot", text=MARKER):
    return {"id": 1, "state": state, "commit_id": sha, "user": {"type": kind}, "body": text}


def test_approves_and_replaces_the_old_review(monkeypatch):
    f = Fake(monkeypatch, reviews=[review()])
    assert f.publish() == 0
    assert f.events() == ["DISMISS", "APPROVE"]
    assert f.writes[-1][2]["commit_id"] == SHA


def test_reviews_by_others_are_left_alone(monkeypatch):
    f = Fake(monkeypatch, reviews=[review(kind="User"), review(text="other bot")])
    f.publish()
    assert f.events() == ["APPROVE"]


def test_red_path_and_missing_policy_comment(monkeypatch):
    f = Fake(monkeypatch, files=("infra/x",))
    f.publish()
    assert f.events() == ["COMMENT"]
    f = Fake(monkeypatch, policy=None)
    f.publish()
    assert f.events() == ["COMMENT"]


@pytest.mark.parametrize("raw", ["", "{}", "not json", GOOD.replace("ok", "sk-ant-x"), "[]"])
def test_unusable_review_fails_and_drops_the_approval(monkeypatch, raw):
    f = Fake(monkeypatch, reviews=[review()])
    assert f.publish(raw) == 1
    assert f.events() == ["DISMISS"]


def test_new_commit_or_red_ci_means_no_approval(monkeypatch):
    f = Fake(monkeypatch, head=OLD, reviews=[review()])
    assert f.publish() == 0
    assert f.events() == ["DISMISS"]
    f = Fake(monkeypatch, ci="failure", reviews=[review()])
    assert f.publish() == 0
    assert f.events() == ["DISMISS"]


def plan(number=None, workflow="ci.yml"):
    return prepare.plan("read", REPO, number, SHA, workflow)


def test_prepare(monkeypatch):
    Fake(monkeypatch)
    assert plan()[1] is True
    Fake(monkeypatch, ci="failure")
    pr, wanted, _ = plan()
    assert pr and not wanted
    assert plan(workflow="")[1] is True
    Fake(monkeypatch, head_repo="x/r")
    assert plan()[0] is None


def test_prepare_skips_a_reviewed_commit_unless_asked(monkeypatch):
    Fake(monkeypatch, reviews=[review(sha=SHA)])
    assert plan()[0] is None
    assert plan(number="7")[1] is True
    Fake(monkeypatch, reviews=[review(sha=SHA, state="DISMISSED")])
    assert plan()[1] is True


def test_body_neutralizes_pings_and_hidden_text():
    res = parse_result(json.dumps({
        "summary": "oi @alguem <!-- x -->", "review_complete": True, "red_categories": [],
        "findings": [{"severity": "baixo", "file": "a b.ts", "line": 3, "title": "t", "detail": "d"}]}))
    text = body("COMMENT", ["r"], res, REPO, SHA)
    assert "@alguem" not in text and text.count("<!--") == 1
    assert f"/blob/{SHA}/a%20b.ts#L3" in text
