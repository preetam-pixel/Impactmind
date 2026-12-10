"""Unit tests for unified-diff parsing (synthetic, format-focused input)."""

from __future__ import annotations

import pytest

from impactmind.contracts.changes import DiffPayload
from impactmind.contracts.common import ChangeType
from impactmind.core.errors import ResourceLimitError
from impactmind.core.limits import ResourceLimits
from impactmind.domain.changes.parser import DiffParser


def _payload(text: str) -> DiffPayload:
    return DiffPayload(text=text, source="commits", byte_size=len(text.encode("utf-8")))


def _parser(max_diff_bytes: int = 52_428_800) -> DiffParser:
    return DiffParser(
        ResourceLimits(
            git_timeout_seconds=30,
            max_diff_bytes=max_diff_bytes,
            max_file_bytes=2_097_152,
            max_graph_nodes=50_000,
            max_snippet_chars=2_000,
        )
    )


MODIFIED_DIFF = """diff --git a/app.py b/app.py
index 1111111..2222222 100644
--- a/app.py
+++ b/app.py
@@ -1,3 +1,4 @@
 import os
-print("old")
+print("new")
+print("extra")
 pass
"""

ADDED_DIFF = """diff --git a/new.py b/new.py
new file mode 100644
index 0000000..3333333
--- /dev/null
+++ b/new.py
@@ -0,0 +1,2 @@
+def hello():
+    return 1
"""

DELETED_DIFF = """diff --git a/old.py b/old.py
deleted file mode 100644
index 3333333..0000000
--- a/old.py
+++ /dev/null
@@ -1,2 +0,0 @@
-def gone():
-    return 0
"""

RENAME_DIFF = """diff --git a/old.py b/new.py
similarity index 92%
rename from old.py
rename to new.py
index 4444444..5555555 100644
--- a/old.py
+++ b/new.py
@@ -1,3 +1,3 @@
 import os
-print("old")
+print("new")
 pass
"""

BINARY_DIFF = """diff --git a/logo.png b/logo.png
index 6666666..7777777 100644
Binary files a/logo.png and b/logo.png differ
"""

QUOTED_DIFF = '''diff --git "a/my file.py" "b/my file.py"
index 8888888..9999999 100644
--- "a/my file.py"
+++ "b/my file.py"
@@ -1 +1 @@
-x = 1
+y = 2
'''

NO_NEWLINE_DIFF = """diff --git a/a.txt b/a.txt
index aaaaaaa..bbbbbbb 100644
--- a/a.txt
+++ b/a.txt
@@ -1 +1 @@
-old
\\ No newline at end of file
+new
\\ No newline at end of file
"""


def test_modified_file_hunks_and_counts() -> None:
    changes = _parser().parse(_payload(MODIFIED_DIFF))
    assert len(changes) == 1
    change = changes[0]
    assert change.change_type is ChangeType.MODIFIED
    assert change.path == "app.py"
    assert change.old_path is None
    assert change.language == "python"
    assert change.unsupported_language is False
    assert (change.insertions, change.deletions) == (2, 1)
    assert [(line.kind, line.old_line, line.new_line) for line in change.hunks] == [
        ("context", 1, 1),
        ("deleted", 2, None),
        ("added", None, 2),
        ("added", None, 3),
        ("context", 3, 4),
    ]
    assert change.hunks[1].content == 'print("old")'


def test_added_and_deleted_files() -> None:
    added = _parser().parse(_payload(ADDED_DIFF))[0]
    assert added.change_type is ChangeType.ADDED
    assert added.path == "new.py"
    assert added.old_path is None
    assert (added.insertions, added.deletions) == (2, 0)
    assert [line.new_line for line in added.hunks] == [1, 2]

    deleted = _parser().parse(_payload(DELETED_DIFF))[0]
    assert deleted.change_type is ChangeType.DELETED
    assert deleted.path == "old.py"
    assert deleted.old_path == "old.py"
    assert (deleted.insertions, deleted.deletions) == (0, 2)
    assert [line.old_line for line in deleted.hunks] == [1, 2]


def test_rename_uses_rename_headers_not_path_guessing() -> None:
    change = _parser().parse(_payload(RENAME_DIFF))[0]
    assert change.change_type is ChangeType.RENAMED
    assert change.path == "new.py"
    assert change.old_path == "old.py"
    assert (change.insertions, change.deletions) == (1, 1)


def test_binary_file_has_no_hunks() -> None:
    change = _parser().parse(_payload(BINARY_DIFF))[0]
    assert change.binary is True
    assert change.hunks == ()
    assert change.language is None
    assert change.unsupported_language is True


def test_quoted_paths_with_spaces_are_decoded() -> None:
    change = _parser().parse(_payload(QUOTED_DIFF))[0]
    assert change.path == "my file.py"
    assert change.language == "python"


def test_no_newline_marker_is_not_a_changed_line() -> None:
    change = _parser().parse(_payload(NO_NEWLINE_DIFF))[0]
    assert len(change.hunks) == 2
    assert [line.kind for line in change.hunks] == ["deleted", "added"]


def test_octal_escaped_utf8_path_is_decoded() -> None:
    diff = (
        'diff --git "a/caf\\303\\251.py" "b/caf\\303\\251.py"\n'
        "index aaaaaaa..bbbbbbb 100644\n"
        "@@ -1 +1 @@\n"
        "-x\n"
        "+y\n"
    )
    assert _parser().parse(_payload(diff))[0].path == "café.py"


def test_ignored_directories_are_excluded() -> None:
    diff = MODIFIED_DIFF.replace("a/app.py", "a/node_modules/app.py").replace(
        "b/app.py", "b/node_modules/app.py"
    )
    assert _parser().parse(_payload(diff)) == ()


def test_implemented_and_unsupported_languages_are_flagged() -> None:
    py = _parser().parse(_payload(MODIFIED_DIFF))[0]
    assert py.language == "python"
    assert py.unsupported_language is False

    java = _parser().parse(_payload(MODIFIED_DIFF.replace("app.py", "Main.java")))[0]
    assert java.language is None
    assert java.unsupported_language is True

    unknown = _parser().parse(_payload(MODIFIED_DIFF.replace("app.py", "notes.txt")))[0]
    assert unknown.language is None
    assert unknown.unsupported_language is True


def test_malformed_sections_are_ignored() -> None:
    assert _parser().parse(_payload("diff --git only-one-token\n")) == ()
    assert _parser().parse(_payload("garbage\n@@ -1 +1 @@\n")) == ()


def test_oversized_diff_is_rejected() -> None:
    with pytest.raises(ResourceLimitError):
        _parser(max_diff_bytes=10).parse(_payload(MODIFIED_DIFF))


def test_empty_diff_returns_no_changes() -> None:
    assert _parser().parse(_payload("")) == ()
