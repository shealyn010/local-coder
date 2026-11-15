import copy
import importlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
merge_intervals = importlib.import_module("merge").merge_intervals


def test_empty():
    assert merge_intervals([]) == []


def test_sorted_overlap():
    assert merge_intervals([[1, 3], [2, 6], [8, 10]]) == [[1, 6], [8, 10]]


def test_unsorted():
    assert merge_intervals([[8, 10], [1, 3], [2, 6]]) == [[1, 6], [8, 10]]


def test_touching():
    assert merge_intervals([[1, 2], [2, 4]]) == [[1, 4]]


def test_contained():
    assert merge_intervals([[1, 10], [2, 3], [4, 5]]) == [[1, 10]]


def test_no_mutation():
    data = [[3, 5], [1, 4]]
    snapshot = copy.deepcopy(data)
    merge_intervals(data)
    assert data == snapshot
