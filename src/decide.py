"""Decide what the bot may do with a pull request. Pure functions, no I/O."""
import re

APPROVE, REQUEST_CHANGES, COMMENT = "APPROVE", "REQUEST_CHANGES", "COMMENT"

# Red in every repository, whatever its policy says: a pull request must not be
# able to get the policy or the workflow that reviews it approved by the bot.
ALWAYS_RED = [".github/**"]


def glob_to_regex(pattern):
    """`**` crosses directories, `*` does not; `**/x` also matches `x`."""
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif pattern.startswith("**", i):
            out, i = out + ".*", i + 2
        elif pattern[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif pattern[i] == "?":
            out, i = out + "[^/]", i + 1
        else:
            out, i = out + re.escape(pattern[i]), i + 1
    return re.compile(out + r"\Z", re.DOTALL)


def red_paths(policy):
    """The policy's red paths, or None when there is no usable list."""
    if not isinstance(policy, dict) or not isinstance(policy.get("red"), dict):
        return None
    paths = policy["red"].get("paths")
    if not isinstance(paths, list) or not paths:
        return None
    if not all(isinstance(p, str) and p for p in paths):
        return None
    return paths


def touched(files):
    """Every path a pull request touches, both sides of a rename included."""
    names = set()
    for f in files:
        names.add(f["filename"])
        if f.get("previous_filename"):
            names.add(f["previous_filename"])
    return sorted(names)


def decide(files, changed_files, policy, result):
    """Return (event, reasons).

    A grave finding always requests changes, red path or not. Otherwise anything
    unclear ends in COMMENT, never APPROVE.
    """
    if any(f["severity"] == "grave" for f in result["findings"]):
        return REQUEST_CHANGES, ["há achado grave"]
    paths = red_paths(policy)
    if paths is None:
        return COMMENT, ["o repositório não tem uma política com caminhos vermelhos"]
    if not files or len(files) != changed_files:
        return COMMENT, ["a lista de arquivos do PR veio incompleta"]

    regexes = [glob_to_regex(p) for p in ALWAYS_RED + paths]
    red = [n for n in touched(files) if any(r.match(n) for r in regexes)]
    if red:
        more = f" e mais {len(red) - 5}" if len(red) > 5 else ""
        return COMMENT, ["caminho vermelho: " + ", ".join(f"`{n}`" for n in red[:5]) + more]
    if result["red_categories"]:
        return COMMENT, ["categoria vermelha: " + ", ".join(result["red_categories"])]
    if not result["review_complete"]:
        return COMMENT, ["a revisão ficou incompleta ou com dúvida séria"]
    return APPROVE, ["fora dos caminhos vermelhos e sem achado grave"]
