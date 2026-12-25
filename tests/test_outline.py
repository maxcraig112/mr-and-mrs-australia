import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "scripts"))
from outline import outer_edges, chain_edges


def sq(x, y):
    return [(x, y), (x + 1, y), (x + 1, y + 1), (x, y + 1), (x, y)]


def test_outer_edges_cancels_shared_edges():
    # two unit squares side by side share the edge x=1
    edges = outer_edges([sq(0, 0), sq(1, 0)])
    assert len(edges) == 6
    assert frozenset({(1, 0), (1, 1)}) not in edges


def test_chain_edges_makes_closed_outline():
    lines = chain_edges(outer_edges([sq(0, 0), sq(1, 0)]))
    assert len(lines) == 1
    line = lines[0]
    assert line[0] == line[-1] and len(line) == 7
    assert set(line) == {(0, 0), (1, 0), (2, 0), (2, 1), (1, 1), (0, 1)}


def test_separate_islands_give_separate_lines():
    assert len(chain_edges(outer_edges([sq(0, 0), sq(5, 5)]))) == 2
