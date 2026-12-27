"""prepare and publish against a fake GitHub."""
import json

import pytest

import gh
import prepare
import publish
import react
from render import MARKER, body, diff_lines, parse_result, split_findings

REPO, SHA, OLD = "o/r", "a" * 40, "b" * 40
POLICY = "red:\n  paths:\n    - infra/**\n"
GOOD = json.dumps({"summary": "ok", "review_complete": True, "red_categories": [], "findings": []})


class Fake:
    def __init__(self, monkeypatch, files=("web/a.ts",), policy=POLICY, ci="success", head=SHA,
                 reviews=(), head_repo=REPO):
        self.writes, self.refuse = [], None
        self.pr = {"number": 7, "state": "open", "changed_files": len(files), "title": "t", "body": "",
                   "head": {"sha": head, "ref": "h", "repo": {"full_name": head_repo}},
                   "base": {"sha": "c" * 40, "ref": "main"}, "user": {"login": "me"}}
        self.files = [{"filename": f} for f in files]
        self.reviews, self.policy, self.ci = list(reviews), policy, ci
        monkeypatch.setattr(gh, "call", self.call)

    def call(self, token, method, path, data=None, accept=""):
        if method != "GET":
            assert token == "app", "writes must use the App token"
            if "/reactions" in path:
                if self.refuse:
                    raise gh.urllib.error.HTTPError(path, self.refuse, "no", {}, None)
                self.writes.append((method, path, data))
                return {"id": 9}
            if data.get("comments") and self.refuse:
                raise gh.urllib.error.HTTPError(path, self.refuse, "no", {}, None)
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
    text = body("COMMENT", "r", res, REPO, SHA, [], res["findings"])
    assert "@alguem" not in text and text.count("<!--") == 1
    assert f"/blob/{SHA}/a%20b.ts#L3" in text


PATCH = "@@ -1,3 +1,4 @@ fn\n a\n-b\n+B\n+C\n d\n@@ -20 +21,2 @@\n x\n+y\n\\ No newline at end of file"


def finding(line, file="web/a.ts", severity="medio", title="t"):
    return {"severity": severity, "file": file, "line": line, "title": title, "detail": "d @x"}


def raw(*findings):
    return json.dumps({**json.loads(GOOD), "findings": list(findings)})


def test_diff_lines():
    assert diff_lines(PATCH) == {1, 2, 3, 4, 21, 22}
    assert diff_lines(None) == diff_lines("") == set()
    assert diff_lines("@@ -1,2 +0,0 @@\n-a\n-b") == set()


def test_findings_go_to_the_line_or_to_the_text(monkeypatch):
    f = Fake(monkeypatch)
    f.files[0]["patch"] = PATCH
    f.publish(raw(finding(2), finding(10, title="longe"), finding(2, "web/b.ts", title="outro")))
    review = f.writes[-1][2]
    assert [(c["path"], c["line"], c["side"]) for c in review["comments"]] == [("web/a.ts", 2, "RIGHT")]
    assert "@x" not in review["comments"][0]["body"]
    assert "**Aprovado. 3 achados médios.**" in review["body"]
    assert "longe" in review["body"] and "outro" in review["body"]


def test_only_line_comments(monkeypatch):
    f = Fake(monkeypatch)
    f.files[0]["patch"] = PATCH
    f.publish(raw(finding(2, severity="grave", title="senha\npública")))
    review = f.writes[-1][2]
    assert review["event"] == "REQUEST_CHANGES" and len(review["comments"]) == 1
    assert "**Precisa de correção: 1 achado grave.**\n\n- senha pública\n" in review["body"]


def test_refused_line_comments_fall_back_to_the_text(monkeypatch):
    f = Fake(monkeypatch)
    f.files[0]["patch"], f.refuse = PATCH, 422
    assert f.publish(raw(finding(2, title="na linha"))) == 0
    review = f.writes[-1][2]
    assert review["comments"] == [] and "na linha" in review["body"]
    f.refuse = 500
    with pytest.raises(gh.urllib.error.HTTPError):
        f.publish(raw(finding(2)))


def test_nothing_is_lost_past_the_limit():
    many = [finding(2) for _ in range(25)] + [finding(2, severity="grave")]
    inline, rest = split_findings(many, [{"filename": "web/a.ts", "patch": PATCH}])
    assert (len(inline), len(rest)) == (20, 6) and inline[0]["severity"] == "grave"


def rendered(event="COMMENT", reason="", found=(), **fields):
    res = parse_result(json.dumps({**json.loads(raw(*found)), **fields}))
    return body(event, reason, res, REPO, SHA, [], res["findings"])


@pytest.mark.parametrize("event,severities,complete,expected", [
    ("APPROVE", [], True, "Aprovado. Nenhum achado."),
    ("APPROVE", ["baixo", "medio", "medio"], True, "Aprovado. 2 achados médios e 1 baixo."),
    ("REQUEST_CHANGES", ["grave", "medio", "baixo", "baixo"], True,
     "Precisa de correção: 1 achado grave, 1 médio e 2 baixos."),
    ("COMMENT", [], True, "Nenhum achado."),
    ("COMMENT", ["baixo"], True, "Nada grave. 1 achado baixo."),
    ("COMMENT", [], False, "Revisão incompleta."),
    ("COMMENT", ["medio"], False, "Revisão incompleta. 1 achado médio até aqui."),
])
def test_headline_tells_the_outcome(event, severities, complete, expected):
    text = rendered(event, found=[finding(1, severity=s) for s in severities], review_complete=complete)
    assert text.split("\n")[1] == f"**{expected}**"


def test_unverified_and_reason_show_only_when_there_is_something_to_say():
    text = rendered()
    assert "Não verificado" not in text and text.endswith(f"\n_Commit `{SHA[:12]}`._")
    text = rendered(reason="Porque sim.", unverified="o script @x")
    assert "**Não verificado:** o script @\u200bx" in text
    assert text.endswith(f"\n_Porque sim. Commit `{SHA[:12]}`._")


def start(number=None):
    react.start("app", "read", REPO, number, SHA, "ci.yml")


def test_reacts_only_when_a_review_starts(monkeypatch):
    f = Fake(monkeypatch)
    start()
    assert f.writes == [("POST", f"/repos/{REPO}/issues/7/reactions", {"content": "eyes"})]
    for skipped in ({"ci": "failure"}, {"head_repo": "x/r"}, {"reviews": [review(sha=SHA)]}):
        f = Fake(monkeypatch, **skipped)
        start()
        assert f.writes == []


def test_removes_its_own_reaction(monkeypatch):
    f = Fake(monkeypatch)
    react.clear("app", REPO, 7)
    assert f.writes[-1] == ("DELETE", f"/repos/{REPO}/issues/7/reactions/9", None)


def test_a_refused_reaction_does_not_stop_the_review(monkeypatch, capsys):
    f = Fake(monkeypatch)
    f.refuse = 403
    start()
    react.clear("app", REPO, 7)
    assert "could not add" in capsys.readouterr().out
