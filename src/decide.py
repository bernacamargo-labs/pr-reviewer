"""Decide what the bot may do with a pull request. Pure functions, no I/O."""
import re

APPROVE, REQUEST_CHANGES, COMMENT = "APPROVE", "REQUEST_CHANGES", "COMMENT"

# Red in every repository, whatever its policy says: a pull request must not be
# able to get the policy or the workflow that reviews it approved by the bot.
ALWAYS_RED = [".github/**"]

CATEGORY_LABELS = {
    "security_high_or_critical": "mudança de segurança alta ou crítica",
    "data_deletion": "exclusão de dados",
    "public_api_change": "mudança na API pública",
}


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


def path_list(section):
    """The section's paths, or None when they are not a usable list."""
    paths = section.get("paths") if isinstance(section, dict) else None
    if not isinstance(paths, list) or not paths:
        return None
    if not all(isinstance(p, str) and p for p in paths):
        return None
    return paths


def has_green_list(policy):
    """Whether the policy limits approvals to `green.paths`, well written or not.

    A `green` mapping without `paths` describes auto-merge and does not count.
    """
    green = policy.get("green")
    return "paths" in green if isinstance(green, dict) else green is not None


def red_paths(policy):
    """The red paths, [] when a green list stands alone, None without a usable policy."""
    if not isinstance(policy, dict):
        return None
    if has_green_list(policy):
        if path_list(policy["green"]) is None:
            return None
        if "red" not in policy:
            return []
    return path_list(policy.get("red"))


def matching(names, patterns):
    regexes = [glob_to_regex(p) for p in patterns]
    return [n for n in names if any(r.match(n) for r in regexes)]


def shown(names):
    items = [f"`{n}`" for n in names[:5]]
    if len(names) > 5:
        items.append(f"mais {len(names) - 5}")
    return " e ".join(filter(None, [", ".join(items[:-1]), items[-1]]))


def touched(files):
    """Every path a pull request touches, both sides of a rename included."""
    names = set()
    for f in files:
        names.add(f["filename"])
        if f.get("previous_filename"):
            names.add(f["previous_filename"])
    return sorted(names)


def needs_human(names):
    verb = "precisa" if len(names) == 1 else "precisam"
    return f"Não aprovei porque {shown(names)} {verb} de aprovação humana."


def decide(files, changed_files, policy, result):
    """Return (event, why the bot did not approve; "" when the event says it all).

    A grave finding always requests changes, red path or not. Otherwise anything
    unclear ends in COMMENT, never APPROVE.
    """
    if any(f["severity"] == "grave" for f in result["findings"]):
        return REQUEST_CHANGES, ""
    paths = red_paths(policy)
    if policy is None:
        return COMMENT, "Neste repositório eu não aprovo PRs."
    if paths is None:
        return COMMENT, "Não aprovei porque a política deste repositório está inválida."
    if not files or len(files) != changed_files:
        return COMMENT, "Não aprovei porque a lista de arquivos do PR veio incompleta."

    names = touched(files)
    red = matching(names, ALWAYS_RED + paths)
    if red:
        return COMMENT, needs_human(red)
    if has_green_list(policy):
        green = matching(names, path_list(policy["green"]))
        if len(green) != len(names):
            return COMMENT, needs_human([n for n in names if n not in green])
    if result["red_categories"]:
        labels = ", ".join(CATEGORY_LABELS[c] for c in result["red_categories"])
        return COMMENT, f"Não aprovei porque o PR precisa de aprovação humana: {labels}."
    if not result["review_complete"]:
        return COMMENT, "Não aprovei porque a revisão ficou incompleta."
    return APPROVE, ""
