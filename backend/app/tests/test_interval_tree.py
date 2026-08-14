from app.services.interval_tree import IntervalTree


def test_query_point_finds_containing_interval():
    tree = IntervalTree()
    tree.insert(10, 20, "a")
    tree.insert(30, 40, "b")
    assert tree.query_point(15) == ["a"]
    assert tree.query_point(35) == ["b"]
    assert tree.query_point(25) == []


def test_query_point_finds_multiple_overlapping_intervals():
    tree = IntervalTree()
    tree.insert(1, 10, "a")
    tree.insert(5, 15, "b")
    result = set(tree.query_point(7))
    assert result == {"a", "b"}


def test_query_overlap_finds_overlapping_ranges():
    tree = IntervalTree()
    tree.insert(20, 100, "existing")
    overlaps = tree.query_overlap(50, 150)
    assert overlaps == ["existing"]


def test_query_overlap_no_match_for_disjoint_ranges():
    tree = IntervalTree()
    tree.insert(1, 10, "a")
    assert tree.query_overlap(20, 30) == []


def test_empty_tree_queries_return_empty():
    tree = IntervalTree()
    assert tree.query_point(5) == []
    assert tree.query_overlap(0, 100) == []
