import pytest

from decide import APPROVE, COMMENT, REQUEST_CHANGES, decide, glob_to_regex

POLICY = {"red": {"paths": ["infra/**", "**/Dockerfile", "api/users/*Auth*.kt", "web/src/server.ts"]}}


def result(**kw):
    return {"summary": "", "review_complete": True, "red_categories": [], "findings": [], **kw}


def grave():
    return result(findings=[{"severity": "grave"}])


def run(names, res=None, policy=POLICY, total=None):
    files = [n if isinstance(n, dict) else {"filename": n} for n in names]
    return decide(files, len(files) if total is None else total, policy, res or result())[0]


@pytest.mark.parametrize("pattern,path,hit", [
    ("infra/**", "infra/a/b.sh", True),
    ("infra/**", "web/infra/a", False),
    ("**/Dockerfile", "Dockerfile", True),
    ("**/Dockerfile", "api/Dockerfile", True),
    ("**/Dockerfile", "api/Dockerfile.md", False),
    ("**/docker-compose*.yml", "docker-compose.prod.yml", True),
    ("api/users/*Auth*.kt", "api/users/UserAuthService.kt", True),
    ("api/users/*Auth*.kt", "api/users/sub/Auth.kt", False),
    (".env.example", "xenv.example", False),
    ("a.ts", "a.ts\n", False),
])
def test_glob(pattern, path, hit):
    assert bool(glob_to_regex(pattern).match(path)) is hit


def test_clean_change_is_approved():
    assert run(["web/src/app/a.ts"]) == APPROVE


def test_minor_findings_do_not_block():
    assert run(["web/a.ts"], result(findings=[{"severity": "medio"}])) == APPROVE


def test_grave_finding_requests_changes():
    assert run(["web/a.ts"], grave()) == REQUEST_CHANGES


def test_grave_finding_wins_over_every_comment_rule():
    assert run(["web/a.ts", "infra/deploy.sh"], grave()) == REQUEST_CHANGES
    assert run([".github/workflows/x.yml"], grave()) == REQUEST_CHANGES
    assert run(["web/a.ts"], {**grave(), "red_categories": ["data_deletion"]}) == REQUEST_CHANGES
    assert run(["web/a.ts"], {**grave(), "review_complete": False}) == REQUEST_CHANGES
    assert run(["web/a.ts"], grave(), policy=None) == REQUEST_CHANGES
    assert run(["web/a.ts"], grave(), total=2) == REQUEST_CHANGES


def test_red_path_without_a_grave_finding_comments():
    assert run(["web/a.ts", "infra/deploy.sh"]) == COMMENT
    assert run(["infra/deploy.sh"], result(findings=[{"severity": "medio"}])) == COMMENT


def test_rename_out_of_a_red_path_is_red():
    assert run([{"filename": "web/x.sh", "previous_filename": "infra/x.sh"}]) == COMMENT


def test_policy_and_workflows_are_always_red():
    assert run([".github/auto-merge-policy.yml"]) == COMMENT


def test_red_category_comments():
    assert run(["web/a.ts"], result(red_categories=["data_deletion"])) == COMMENT


@pytest.mark.parametrize("policy", [
    None, {}, "text", {"red": None}, {"red": {}}, {"red": {"paths": []}},
    {"red": {"paths": "infra/**"}}, {"red": {"paths": [None]}},
])
def test_without_a_usable_policy_it_never_approves(policy):
    assert run(["web/a.ts"], policy=policy) == COMMENT


def test_incomplete_input_never_approves():
    assert run(["web/a.ts"], total=2) == COMMENT
    assert run([]) == COMMENT
    assert run(["web/a.ts"], result(review_complete=False)) == COMMENT
