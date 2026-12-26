"""Tests for hand-written Phase 2 core data structures."""

from __future__ import annotations

import pytest

from orvik.core.structures import (
    AVLTree,
    BinaryHeap,
    DynamicArray,
    Graph,
    HashSet,
    HashTable,
    LinkedList,
    Queue,
    Stack,
    Trie,
    UnionFind,
)


class BadHashKey:
    """Forces hash collisions to verify separate chaining."""

    def __init__(self, value: int) -> None:
        self.value = value

    def __hash__(self) -> int:
        return 42

    def __eq__(self, other: object) -> bool:
        return isinstance(other, BadHashKey) and self.value == other.value


def test_dynamic_array_ops_and_resize():
    arr: DynamicArray[int] = DynamicArray(initial_capacity=2)
    assert len(arr) == 0
    with pytest.raises(IndexError):
        arr.get(0)
    with pytest.raises(IndexError):
        arr.pop()

    arr.append(10)
    assert arr[0] == 10
    arr.insert(0, 5)
    arr.insert(2, 20)
    assert arr.to_list() == [5, 10, 20]
    assert arr.capacity() >= 4

    arr.swap(0, 2)
    assert arr.to_list() == [20, 10, 5]
    assert arr.pop(1) == 10
    assert arr.to_list() == [20, 5]
    assert arr[-1] == 5

    for i in range(100):
        arr.append(i)
    for _ in range(95):
        arr.pop()
    assert arr.capacity() < 128


def test_linked_list_stack_queue():
    ll: LinkedList[str] = LinkedList()
    assert len(ll) == 0
    with pytest.raises(IndexError):
        ll.pop_front()
    with pytest.raises(IndexError):
        ll.pop_back()

    ll.append("b")
    ll.prepend("a")
    ll.append("c")
    assert ll.to_list() == ["a", "b", "c"]
    assert ll.to_list(reverse=True) == ["c", "b", "a"]
    assert ll.remove_first(lambda x: x == "b") is True
    assert ll.remove_first(lambda x: x == "z") is False
    assert ll.pop_front() == "a"
    assert ll.pop_back() == "c"
    assert len(ll) == 0

    st: Stack[int] = Stack()
    assert st.is_empty()
    with pytest.raises(IndexError):
        st.pop()
    st.push(1)
    st.push(2)
    assert st.peek() == 2
    assert st.pop() == 2
    assert st.pop() == 1

    q: Queue[int] = Queue()
    assert q.is_empty()
    with pytest.raises(IndexError):
        q.dequeue()
    q.enqueue(1)
    q.enqueue(2)
    assert q.peek() == 1
    assert q.dequeue() == 1
    assert q.dequeue() == 2


def test_hash_table_and_set_collisions_and_resize():
    ht: HashTable[object, int] = HashTable(initial_capacity=4)
    assert ht.get("missing") is None
    assert ht.delete("missing") is False
    with pytest.raises(KeyError):
        _ = ht["missing"]

    # Force heavy collisions
    for i in range(50):
        ht.set(BadHashKey(i), i * 10)
    assert ht.collisions() > 0
    assert len(ht) == 50
    for i in range(50):
        assert ht.get(BadHashKey(i)) == i * 10
    # Overwrite duplicate key
    ht.set(BadHashKey(10), 999)
    assert len(ht) == 50
    assert ht[BadHashKey(10)] == 999
    assert ht.delete(BadHashKey(10)) is True
    assert BadHashKey(10) not in ht

    hs: HashSet[str] = HashSet()
    hs.add("a")
    hs.add("a")
    hs.add("b")
    assert len(hs) == 2
    assert "a" in hs
    assert hs.remove("a") is True
    assert "a" not in hs


def test_trie_prefix_and_unicode():
    trie = Trie()
    assert trie.autocomplete("a") == []
    trie.insert("Orvik Systems", "id1")
    trie.insert("orvik labs", "id2")
    trie.insert("Orbit Tech", "id3")
    trie.insert("Café Müller", "id4")
    assert len(trie) == 4
    assert trie.search_exact("ORVIK SYSTEMS") is True
    assert trie.search_exact("orvik") is False

    hits = trie.autocomplete("orv", limit=10)
    words = {w for w, _ in hits}
    assert words == {"orvik systems", "orvik labs"}
    assert len(trie.autocomplete("café")) == 1
    assert trie.remove("orvik labs", "id2") is True
    assert trie.search_exact("orvik labs") is False


def test_binary_heap_min_and_max():
    min_h: BinaryHeap[int] = BinaryHeap()
    with pytest.raises(IndexError):
        min_h.pop()
    for val in [5, 1, 8, 1, 3, 2]:
        min_h.push(val)
    assert min_h.to_sorted_list() == [1, 1, 2, 3, 5, 8]

    max_h: BinaryHeap[tuple[int, str]] = BinaryHeap(key=lambda x: x[0], is_max=True)
    max_h.push((10, "a"))
    max_h.push((30, "b"))
    max_h.push((30, "c"))
    max_h.push((20, "d"))
    assert max_h.pop() == (30, "b")  # FIFO tie-break
    assert max_h.pop() == (30, "c")
    assert max_h.pop() == (20, "d")
    assert max_h.pop() == (10, "a")


def test_avl_rotations_duplicates_and_range():
    avl: AVLTree[int, str] = AVLTree()
    # Trigger LL, RR, LR, RL rotations
    for k in [30, 20, 10, 40, 50, 25, 27, 5, 7, 45, 42]:
        avl.insert(k, f"v{k}")
        assert avl.is_balanced()
    avl.insert(25, "v25_dup")
    assert len(avl) == 12
    assert set(avl.search(25)) == {"v25", "v25_dup"}
    assert avl.search(999) == []

    rng = avl.range_query(20, 40)
    assert set(rng) == {"v20", "v25", "v25_dup", "v27", "v30", "v40"}

    assert avl.delete_value(25, "v25") is True
    assert avl.search(25) == ["v25_dup"]
    assert avl.delete_value(30, "v30") is True
    assert avl.is_balanced()
    assert avl.delete_value(999, "nope") is False


def test_graph_disconnected_shortest_path_and_components():
    g = Graph(directed=False)
    assert g.bfs_subgraph("missing") == ([], [])
    g.add_edge("a", "b", "same_address", "1 Main St")
    g.add_edge("b", "c", "links_to", "a->c")
    g.add_edge("a", "c", "same_brand", "Acme")
    g.add_node("d")
    g.add_edge("e", "f", "same_domain", "x.com")

    assert g.node_count() == 6
    assert g.edge_count() == 4
    assert g.shortest_path("a", "c") == ["a", "c"]
    assert g.shortest_path("a", "d") == []
    comps = g.connected_components()
    assert sorted(len(c) for c in comps) == [1, 2, 3]


def test_union_find_groups():
    uf = UnionFind()
    uf.make_set("x")
    uf.union("a", "b")
    uf.union("b", "c")
    assert uf.connected("a", "c") is True
    assert uf.connected("a", "x") is False
    groups = sorted(sorted(g) for g in uf.groups())
    assert groups == [["a", "b", "c"], ["x"]]


def test_scale_100k_items():
    n = 100_000
    arr: DynamicArray[int] = DynamicArray()
    ht: HashTable[int, int] = HashTable()
    heap: BinaryHeap[int] = BinaryHeap()
    for i in range(n):
        arr.append(i)
        ht.set(i, i * 2)
        heap.push(n - i)
    assert len(arr) == n
    assert arr[99_999] == 99_999
    assert len(ht) == n
    assert ht.get(54_321) == 108_642
    assert heap.peek() == 1
    assert len(heap) == n
