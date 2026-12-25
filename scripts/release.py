# Copyright (c) 2026, Hybrowlabs and contributors
# License: AGPL-3.0-or-later. See LICENSE.
"""Decide whether a release is due and what its version is.

A release is due when a push takes the number of pull requests merged since the last
``v*`` tag to a new multiple of ``--every``. While there is no new tag, the next merges try
again, ``TRIES`` in all, because a run can be lost or cancelled (#634). After that the next
try is at the next multiple. Prints ``due``, ``count`` and ``version`` as ``key=value`` lines,
the format of ``$GITHUB_OUTPUT``. ``--write`` also sets ``__version__``.
"""
import argparse
import pathlib
import re
import subprocess

ROOT = pathlib.Path(__file__).resolve().parent.parent
TRIES = 3
VERSION_FILE = "chatnext_plm/__init__.py"
VERSION = re.compile(r'__version__ = "(\d+\.\d+\.\d+)"')
# Gitea's merge commit, and the merge of one pull request into a batch branch.
MERGED = re.compile(r"^Merge pull request .*\(#(\d+)\)|^Merge #(\d+) ", re.M)
BREAKING = re.compile(r"^\w+(\([^)]*\))?!:|^BREAKING CHANGE", re.M)
FEATURE = re.compile(r"^(feat\b|Add )|^Merge pull request .* from feat/", re.M)


def git(*args, root=ROOT):
    return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True,
                          text=True).stdout


def merged_count(log):
    return len({a or b for a, b in MERGED.findall(log)})


def log_since(last, head, root):
    return git("log", "--format=%B", "%s..%s" % (last, head) if last else head, root=root)


def bump(version, log):
    """The version after the changes in ``log``. Before 1.0 a breaking change is a minor one."""
    major, minor, patch = (int(n) for n in version.split("."))
    if BREAKING.search(log) and major:
        return "%d.0.0" % (major + 1)
    if BREAKING.search(log) or FEATURE.search(log):
        return "%d.%d.0" % (major, minor + 1)
    return "%d.%d.%d" % (major, minor, patch + 1)


def plan(every, root=ROOT):
    # Not only tags merged here: a release branch with a cherry-picked fix is tagged off main.
    tags = git("tag", "--list", "v*", "--sort=-v:refname", root=root).split()
    last = next((t for t in tags if re.fullmatch(r"v\d+\.\d+\.\d+", t)), None)
    log = log_since(last, "HEAD", root)
    current = last[1:] if last else VERSION.search((root / VERSION_FILE).read_text()).group(1)
    count = merged_count(log)
    # The first parent is main as it was before this push; a root commit has none.
    parents = git("rev-list", "--parents", "-n", "1", "HEAD", root=root).split()[1:]
    before = merged_count(log_since(last, parents[0], root)) if parents else 0
    reached = count // every > before // every
    again = count > before and count > every and count % every < TRIES
    return {"due": reached or again, "count": count,
            "version": bump(current, log)}


def open_branch(root=ROOT):
    """A Release.X.Y.Z branch on origin that has no tag vX.Y.Z yet, or None."""
    tags = set(git("tag", "--list", "v*", root=root).split())
    heads = git("for-each-ref", "--format=%(refname)", "refs/remotes/origin/Release.*",
                root=root).split()
    names = (ref.split("/", 3)[3] for ref in heads)
    return next((name for name in names if "v" + name[len("Release."):] not in tags), None)


def write_version(version, root=ROOT):
    path = root / VERSION_FILE
    path.write_text(VERSION.sub('__version__ = "%s"' % version, path.read_text()))


def main(argv=None, root=ROOT):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--every", type=int, default=15)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--version", help="release this version, from the name of its branch")
    args = parser.parse_args(argv)
    result = plan(args.every, root)
    if args.version:
        if not re.fullmatch(r"\d+\.\d+\.\d+", args.version):
            parser.error("not a version: %s" % args.version)
        result["version"] = args.version
    if args.write:
        write_version(result["version"], root)
    for key, value in result.items():
        print("%s=%s" % (key, str(value).lower()))
    print("open=%s" % (open_branch(root) or ""))


if __name__ == "__main__":
    main()
