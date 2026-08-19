from app.services.text_diff import TreeNode, levenshtein, myers_diff, three_way_merge, tree_edit_distance


def test_myers_diff_identical_sequences_are_all_equal():
    ops = myers_diff(["a", "b", "c"], ["a", "b", "c"])
    assert ops == [("equal", "a"), ("equal", "b"), ("equal", "c")]


def test_myers_diff_pure_insertion():
    ops = myers_diff([], ["x", "y"])
    assert ops == [("insert", "x"), ("insert", "y")]


def test_myers_diff_pure_deletion():
    ops = myers_diff(["x", "y"], [])
    assert ops == [("delete", "x"), ("delete", "y")]


def test_myers_diff_reconstructs_both_sequences():
    a = ["A", "B", "C", "A", "B", "B", "A"]
    b = ["C", "B", "A", "B", "A", "C"]
    ops = myers_diff(a, b)
    assert [line for op, line in ops if op in ("equal", "insert")] == b
    assert [line for op, line in ops if op in ("equal", "delete")] == a


def test_myers_diff_single_line_replacement():
    ops = myers_diff(["AI recommendation"], ["corrected"])
    assert ("delete", "AI recommendation") in ops
    assert ("insert", "corrected") in ops


def test_three_way_merge_combines_non_conflicting_changes():
    base = ["a", "b", "c"]
    ours = ["a", "B", "c"]
    theirs = ["a", "b", "C"]
    merged, conflicts = three_way_merge(base, ours, theirs)
    assert merged == ["a", "B", "C"]
    assert conflicts == []


def test_three_way_merge_reports_conflicting_insert():
    base = ["x"]
    ours = ["x", "ours-addition"]
    theirs = ["x", "theirs-addition"]
    _merged, conflicts = three_way_merge(base, ours, theirs)
    assert conflicts  # both sides inserted something different after the same line


def test_levenshtein_known_distance():
    assert levenshtein("kitten", "sitting") == 3


def test_levenshtein_identical_strings_zero():
    assert levenshtein("same", "same") == 0


def test_levenshtein_empty_string():
    assert levenshtein("", "abc") == 3


def test_tree_edit_distance_identical_trees_is_zero():
    tree = TreeNode("root", [TreeNode("a"), TreeNode("b")])
    other = TreeNode("root", [TreeNode("a"), TreeNode("b")])
    assert tree_edit_distance(tree, other) == 0


def test_tree_edit_distance_extra_leaf_costs_one():
    base = TreeNode("root", [TreeNode("a")])
    changed = TreeNode("root", [TreeNode("a"), TreeNode("b")])
    assert tree_edit_distance(base, changed) == 1


def test_tree_edit_distance_relabel_costs_one():
    base = TreeNode("root", [TreeNode("a")])
    changed = TreeNode("root", [TreeNode("b")])
    assert tree_edit_distance(base, changed) == 1
