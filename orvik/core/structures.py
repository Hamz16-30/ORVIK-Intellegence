"""Hand-written core data structures for ORVIK Intelligence.

No FastAPI, SQLite, or built-in data-structure shortcuts (e.g. dict-backed HashTable,
list-backed DynamicArray growth tricks, heapq, bisect, collections.deque).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Generic, Iterator, Optional, TypeVar

T = TypeVar("T")
K = TypeVar("K")
V = TypeVar("V")


# ---------------------------------------------------------------------------
# 1. Dynamic Array
# ---------------------------------------------------------------------------
class DynamicArray(Generic[T]):
    """Resizable contiguous array backed by a fixed-size Python buffer.

    Time: index O(1), append amortized O(1), insert/remove O(n), resize O(n).
    Space: O(n) (capacity grows 2x and shrinks when <= 1/4 full).
    """

    def __init__(self, initial_capacity: int = 8) -> None:
        if initial_capacity < 1:
            initial_capacity = 1
        self._capacity = initial_capacity
        self._size = 0
        self._data: list[Optional[T]] = [None] * self._capacity

    def __len__(self) -> int:
        return self._size

    def __bool__(self) -> bool:
        return self._size > 0

    def capacity(self) -> int:
        return self._capacity

    def _resize(self, new_capacity: int) -> None:
        if new_capacity < 1:
            new_capacity = 1
        new_data: list[Optional[T]] = [None] * new_capacity
        for i in range(self._size):
            new_data[i] = self._data[i]
        self._data = new_data
        self._capacity = new_capacity

    def _check_index(self, index: int) -> int:
        if index < 0:
            index += self._size
        if index < 0 or index >= self._size:
            raise IndexError(f"DynamicArray index out of range: {index}")
        return index

    def get(self, index: int) -> T:
        idx = self._check_index(index)
        return self._data[idx]  # type: ignore[return-value]

    def set(self, index: int, value: T) -> None:
        idx = self._check_index(index)
        self._data[idx] = value

    def __getitem__(self, index: int) -> T:
        return self.get(index)

    def __setitem__(self, index: int, value: T) -> None:
        self.set(index, value)

    def append(self, value: T) -> None:
        if self._size == self._capacity:
            self._resize(self._capacity * 2)
        self._data[self._size] = value
        self._size += 1

    def insert(self, index: int, value: T) -> None:
        if index < 0:
            index = max(0, self._size + index)
        if index > self._size:
            index = self._size
        if self._size == self._capacity:
            self._resize(self._capacity * 2)
        for i in range(self._size, index, -1):
            self._data[i] = self._data[i - 1]
        self._data[index] = value
        self._size += 1

    def pop(self, index: Optional[int] = None) -> T:
        if self._size == 0:
            raise IndexError("pop from empty DynamicArray")
        if index is None:
            index = self._size - 1
        idx = self._check_index(index)
        value = self._data[idx]
        for i in range(idx, self._size - 1):
            self._data[i] = self._data[i + 1]
        self._data[self._size - 1] = None
        self._size -= 1
        if self._capacity > 8 and self._size * 4 <= self._capacity:
            self._resize(self._capacity // 2)
        return value  # type: ignore[return-value]

    def clear(self) -> None:
        self._capacity = 8
        self._size = 0
        self._data = [None] * self._capacity

    def to_list(self) -> list[T]:
        out: list[T] = [None] * self._size  # type: ignore[list-item]
        for i in range(self._size):
            out[i] = self._data[i]  # type: ignore[assignment]
        return out

    def swap(self, i: int, j: int) -> None:
        ii = self._check_index(i)
        jj = self._check_index(j)
        self._data[ii], self._data[jj] = self._data[jj], self._data[ii]

    def __iter__(self) -> Iterator[T]:
        for i in range(self._size):
            yield self._data[i]  # type: ignore[misc]


# ---------------------------------------------------------------------------
# 2. Doubly Linked List (used for Activity Timeline)
# ---------------------------------------------------------------------------
@dataclass
class _ListNode(Generic[T]):
    value: T
    prev: Optional[_ListNode[T]] = None
    next: Optional[_ListNode[T]] = None


class LinkedList(Generic[T]):
    """Doubly linked list.

    Time: push/pop front & back O(1), iteration O(n), search O(n).
    Space: O(n).
    """

    def __init__(self) -> None:
        self._head: Optional[_ListNode[T]] = None
        self._tail: Optional[_ListNode[T]] = None
        self._size = 0

    def __len__(self) -> int:
        return self._size

    def __bool__(self) -> bool:
        return self._size > 0

    def append(self, value: T) -> None:
        node = _ListNode(value=value, prev=self._tail, next=None)
        if self._tail is None:
            self._head = node
            self._tail = node
        else:
            self._tail.next = node
            self._tail = node
        self._size += 1

    def prepend(self, value: T) -> None:
        node = _ListNode(value=value, prev=None, next=self._head)
        if self._head is None:
            self._head = node
            self._tail = node
        else:
            self._head.prev = node
            self._head = node
        self._size += 1

    def pop_front(self) -> T:
        if self._head is None:
            raise IndexError("pop_front from empty LinkedList")
        value = self._head.value
        self._head = self._head.next
        if self._head is None:
            self._tail = None
        else:
            self._head.prev = None
        self._size -= 1
        return value

    def pop_back(self) -> T:
        if self._tail is None:
            raise IndexError("pop_back from empty LinkedList")
        value = self._tail.value
        self._tail = self._tail.prev
        if self._tail is None:
            self._head = None
        else:
            self._tail.next = None
        self._size -= 1
        return value

    def peek_front(self) -> T:
        if self._head is None:
            raise IndexError("peek_front on empty LinkedList")
        return self._head.value

    def peek_back(self) -> T:
        if self._tail is None:
            raise IndexError("peek_back on empty LinkedList")
        return self._tail.value

    def remove_first(self, predicate: Callable[[T], bool]) -> bool:
        curr = self._head
        while curr is not None:
            if predicate(curr.value):
                if curr.prev is not None:
                    curr.prev.next = curr.next
                else:
                    self._head = curr.next
                if curr.next is not None:
                    curr.next.prev = curr.prev
                else:
                    self._tail = curr.prev
                self._size -= 1
                return True
            curr = curr.next
        return False

    def clear(self) -> None:
        self._head = None
        self._tail = None
        self._size = 0

    def to_list(self, reverse: bool = False) -> list[T]:
        out: list[T] = []
        if reverse:
            curr = self._tail
            while curr is not None:
                out.append(curr.value)
                curr = curr.prev
        else:
            curr = self._head
            while curr is not None:
                out.append(curr.value)
                curr = curr.next
        return out

    def __iter__(self) -> Iterator[T]:
        curr = self._head
        while curr is not None:
            yield curr.value
            curr = curr.next


# ---------------------------------------------------------------------------
# 3. Stack & Queue (DFS and BFS frontiers)
# ---------------------------------------------------------------------------
class Stack(Generic[T]):
    """LIFO stack backed by LinkedList. All ops O(1), space O(n)."""

    def __init__(self) -> None:
        self._list: LinkedList[T] = LinkedList()

    def push(self, value: T) -> None:
        self._list.append(value)

    def pop(self) -> T:
        if len(self._list) == 0:
            raise IndexError("pop from empty Stack")
        return self._list.pop_back()

    def peek(self) -> T:
        if len(self._list) == 0:
            raise IndexError("peek on empty Stack")
        return self._list.peek_back()

    def is_empty(self) -> bool:
        return len(self._list) == 0

    def __len__(self) -> int:
        return len(self._list)

    def to_list(self) -> list[T]:
        return self._list.to_list()


class Queue(Generic[T]):
    """FIFO queue backed by LinkedList. All ops O(1), space O(n)."""

    def __init__(self) -> None:
        self._list: LinkedList[T] = LinkedList()

    def enqueue(self, value: T) -> None:
        self._list.append(value)

    def dequeue(self) -> T:
        if len(self._list) == 0:
            raise IndexError("dequeue from empty Queue")
        return self._list.pop_front()

    def peek(self) -> T:
        if len(self._list) == 0:
            raise IndexError("peek on empty Queue")
        return self._list.peek_front()

    def is_empty(self) -> bool:
        return len(self._list) == 0

    def __len__(self) -> int:
        return len(self._list)

    def to_list(self) -> list[T]:
        return self._list.to_list()


# ---------------------------------------------------------------------------
# 4. Hash Table (separate chaining) & Hash Set
# ---------------------------------------------------------------------------
class _HashEntry(Generic[K, V]):
    __slots__ = ("key", "value", "next")

    def __init__(self, key: K, value: V, next_entry: Optional[_HashEntry[K, V]] = None) -> None:
        self.key = key
        self.value = value
        self.next = next_entry


class HashTable(Generic[K, V]):
    """Separate-chaining hash table with dynamic resizing.

    Time: get/set/delete average O(1), worst-case O(n) on total collisions.
    Space: O(n + capacity).
    """

    def __init__(self, initial_capacity: int = 16, load_factor: float = 0.75) -> None:
        if initial_capacity < 4:
            initial_capacity = 4
        self._capacity = initial_capacity
        self._load_factor = load_factor
        self._size = 0
        self._buckets: list[Optional[_HashEntry[K, V]]] = [None] * self._capacity
        self._collision_count = 0

    def __len__(self) -> int:
        return self._size

    def __contains__(self, key: K) -> bool:
        return self.contains(key)

    def capacity(self) -> int:
        return self._capacity

    def collisions(self) -> int:
        return self._collision_count

    def _bucket_index(self, key: K, capacity: Optional[int] = None) -> int:
        cap = capacity if capacity is not None else self._capacity
        return (hash(key) & 0x7FFFFFFF) % cap

    def _resize(self, new_capacity: int) -> None:
        new_buckets: list[Optional[_HashEntry[K, V]]] = [None] * new_capacity
        self._collision_count = 0
        for head in self._buckets:
            entry = head
            while entry is not None:
                nxt = entry.next
                idx = self._bucket_index(entry.key, new_capacity)
                if new_buckets[idx] is not None:
                    self._collision_count += 1
                entry.next = new_buckets[idx]
                new_buckets[idx] = entry
                entry = nxt
        self._buckets = new_buckets
        self._capacity = new_capacity

    def set(self, key: K, value: V) -> None:
        if (self._size + 1) / self._capacity > self._load_factor:
            self._resize(self._capacity * 2)
        idx = self._bucket_index(key)
        entry = self._buckets[idx]
        while entry is not None:
            if entry.key == key:
                entry.value = value
                return
            entry = entry.next
        if self._buckets[idx] is not None:
            self._collision_count += 1
        self._buckets[idx] = _HashEntry(key, value, self._buckets[idx])
        self._size += 1

    def get(self, key: K, default: Optional[V] = None) -> Optional[V]:
        idx = self._bucket_index(key)
        entry = self._buckets[idx]
        while entry is not None:
            if entry.key == key:
                return entry.value
            entry = entry.next
        return default

    def contains(self, key: K) -> bool:
        idx = self._bucket_index(key)
        entry = self._buckets[idx]
        while entry is not None:
            if entry.key == key:
                return True
            entry = entry.next
        return False

    def delete(self, key: K) -> bool:
        idx = self._bucket_index(key)
        entry = self._buckets[idx]
        prev: Optional[_HashEntry[K, V]] = None
        while entry is not None:
            if entry.key == key:
                if prev is None:
                    self._buckets[idx] = entry.next
                else:
                    prev.next = entry.next
                self._size -= 1
                if self._capacity > 16 and self._size * 4 <= self._capacity:
                    self._resize(self._capacity // 2)
                return True
            prev = entry
            entry = entry.next
        return False

    def items(self) -> Iterator[tuple[K, V]]:
        for head in self._buckets:
            entry = head
            while entry is not None:
                yield (entry.key, entry.value)
                entry = entry.next

    def keys(self) -> Iterator[K]:
        for k, _ in self.items():
            yield k

    def values(self) -> Iterator[V]:
        for _, v in self.items():
            yield v

    def __getitem__(self, key: K) -> V:
        idx = self._bucket_index(key)
        entry = self._buckets[idx]
        while entry is not None:
            if entry.key == key:
                return entry.value
            entry = entry.next
        raise KeyError(key)

    def __setitem__(self, key: K, value: V) -> None:
        self.set(key, value)

    def clear(self) -> None:
        self._capacity = 16
        self._size = 0
        self._collision_count = 0
        self._buckets = [None] * self._capacity


class HashSet(Generic[K]):
    """Hash set built on top of our HashTable.

    Time: add/remove/contains average O(1). Space: O(n).
    """

    def __init__(self, initial_capacity: int = 16) -> None:
        self._table: HashTable[K, bool] = HashTable(initial_capacity=initial_capacity)

    def add(self, value: K) -> None:
        self._table.set(value, True)

    def remove(self, value: K) -> bool:
        return self._table.delete(value)

    def contains(self, value: K) -> bool:
        return self._table.contains(value)

    def __contains__(self, value: K) -> bool:
        return self._table.contains(value)

    def __len__(self) -> int:
        return len(self._table)

    def __iter__(self) -> Iterator[K]:
        return self._table.keys()

    def to_list(self) -> list[K]:
        return [k for k in self._table.keys()]

    def clear(self) -> None:
        self._table.clear()


# ---------------------------------------------------------------------------
# 5. Trie (prefix autocomplete)
# ---------------------------------------------------------------------------
class _TrieNode:
    __slots__ = ("children", "is_end", "payloads")

    def __init__(self) -> None:
        self.children: HashTable[str, _TrieNode] = HashTable(initial_capacity=4)
        self.is_end: bool = False
        self.payloads: DynamicArray[Any] = DynamicArray(initial_capacity=2)


class Trie:
    """Case-insensitive Trie for prefix autocomplete.

    Time: insert/search O(L), prefix lookup O(L + K) where K is matched nodes.
    Space: O(total characters inserted).
    """

    def __init__(self) -> None:
        self._root = _TrieNode()
        self._word_count = 0

    def __len__(self) -> int:
        return self._word_count

    def insert(self, key: str, payload: Any = None) -> None:
        norm = key.strip().casefold()
        if not norm:
            return
        node = self._root
        for ch in norm:
            nxt = node.children.get(ch)
            if nxt is None:
                nxt = _TrieNode()
                node.children.set(ch, nxt)
            node = nxt
        if not node.is_end:
            node.is_end = True
            self._word_count += 1
        if payload is not None:
            for i in range(len(node.payloads)):
                if node.payloads[i] == payload:
                    return
            node.payloads.append(payload)

    def remove(self, key: str, payload: Any = None) -> bool:
        norm = key.strip().casefold()
        if not norm:
            return False
        node = self._root
        for ch in norm:
            nxt = node.children.get(ch)
            if nxt is None:
                return False
            node = nxt
        if not node.is_end:
            return False
        if payload is None:
            node.is_end = False
            node.payloads.clear()
            self._word_count -= 1
            return True
        for i in range(len(node.payloads)):
            if node.payloads[i] == payload:
                node.payloads.pop(i)
                if len(node.payloads) == 0:
                    node.is_end = False
                    self._word_count -= 1
                return True
        return False

    def search_exact(self, key: str) -> bool:
        node = self._find_node(key.strip().casefold())
        return node is not None and node.is_end

    def _find_node(self, norm: str) -> Optional[_TrieNode]:
        node = self._root
        for ch in norm:
            nxt = node.children.get(ch)
            if nxt is None:
                return None
            node = nxt
        return node

    def autocomplete(self, prefix: str, limit: int = 10) -> list[tuple[str, list[Any]]]:
        norm = prefix.strip().casefold()
        if limit <= 0:
            return []
        start = self._find_node(norm) if norm else self._root
        if start is None:
            return []
        results: list[tuple[str, list[Any]]] = []
        stack: Stack[tuple[_TrieNode, str]] = Stack()
        stack.push((start, norm))
        while not stack.is_empty() and len(results) < limit:
            node, word = stack.pop()
            if node.is_end:
                results.append((word, node.payloads.to_list()))
                if len(results) >= limit:
                    break
            children = list(node.children.items())
            for ch, child_node in children:
                stack.push((child_node, word + ch))
        return results


# ---------------------------------------------------------------------------
# 6. Binary Heap (min-heap or max-heap via key/reverse)
# ---------------------------------------------------------------------------
class BinaryHeap(Generic[T]):
    """Array-backed binary heap supporting min-heap and max-heap ordering.

    Time: push/pop O(log n), peek O(1), heapify O(n).
    Space: O(n).
    """

    def __init__(
        self,
        key: Optional[Callable[[T], Any]] = None,
        is_max: bool = False,
    ) -> None:
        self._data: DynamicArray[T] = DynamicArray()
        self._key = key if key is not None else (lambda x: x)
        self._is_max = is_max
        self._counter = 0
        self._order: DynamicArray[int] = DynamicArray()

    def __len__(self) -> int:
        return len(self._data)

    def is_empty(self) -> bool:
        return len(self._data) == 0

    def _higher_priority(self, i: int, j: int) -> bool:
        ki = self._key(self._data[i])
        kj = self._key(self._data[j])
        if ki == kj:
            return self._order[i] < self._order[j]
        return ki > kj if self._is_max else ki < kj

    def _swap(self, i: int, j: int) -> None:
        self._data.swap(i, j)
        self._order.swap(i, j)

    def push(self, value: T) -> None:
        self._data.append(value)
        self._order.append(self._counter)
        self._counter += 1
        self._sift_up(len(self._data) - 1)

    def peek(self) -> T:
        if len(self._data) == 0:
            raise IndexError("peek on empty BinaryHeap")
        return self._data[0]

    def pop(self) -> T:
        n = len(self._data)
        if n == 0:
            raise IndexError("pop from empty BinaryHeap")
        top = self._data[0]
        last_idx = n - 1
        if last_idx == 0:
            self._data.pop()
            self._order.pop()
            return top
        self._data[0] = self._data.pop()
        self._order[0] = self._order.pop()
        self._sift_down(0)
        return top

    def _sift_up(self, idx: int) -> None:
        while idx > 0:
            parent = (idx - 1) // 2
            if self._higher_priority(idx, parent):
                self._swap(idx, parent)
                idx = parent
            else:
                break

    def _sift_down(self, idx: int) -> None:
        n = len(self._data)
        while True:
            left = 2 * idx + 1
            right = 2 * idx + 2
            best = idx
            if left < n and self._higher_priority(left, best):
                best = left
            if right < n and self._higher_priority(right, best):
                best = right
            if best == idx:
                break
            self._swap(idx, best)
            idx = best

    def to_sorted_list(self) -> list[T]:
        copy_heap: BinaryHeap[T] = BinaryHeap(key=self._key, is_max=self._is_max)
        for i in range(len(self._data)):
            copy_heap.push(self._data[i])
        out: list[T] = []
        while not copy_heap.is_empty():
            out.append(copy_heap.pop())
        return out

    def clear(self) -> None:
        self._data.clear()
        self._order.clear()


# ---------------------------------------------------------------------------
# 7. AVL Tree (self-balancing BST for numeric range filters)
# ---------------------------------------------------------------------------
class _AVLNode(Generic[K, V]):
    __slots__ = ("key", "values", "left", "right", "height")

    def __init__(self, key: K, value: V) -> None:
        self.key: K = key
        self.values: DynamicArray[V] = DynamicArray(initial_capacity=2)
        self.values.append(value)
        self.left: Optional[_AVLNode[K, V]] = None
        self.right: Optional[_AVLNode[K, V]] = None
        self.height: int = 1


class AVLTree(Generic[K, V]):
    """Self-balancing AVL tree storing duplicate keys in node value lists.

    Time: insert/delete/search O(log n), range_query O(log n + k).
    Space: O(n).
    """

    def __init__(self) -> None:
        self._root: Optional[_AVLNode[K, V]] = None
        self._size = 0

    def __len__(self) -> int:
        return self._size

    @staticmethod
    def _height(node: Optional[_AVLNode[K, V]]) -> int:
        return node.height if node is not None else 0

    @classmethod
    def _update_height(cls, node: _AVLNode[K, V]) -> None:
        lh = cls._height(node.left)
        rh = cls._height(node.right)
        node.height = (lh if lh > rh else rh) + 1

    @classmethod
    def _balance(cls, node: Optional[_AVLNode[K, V]]) -> int:
        if node is None:
            return 0
        return cls._height(node.left) - cls._height(node.right)

    @classmethod
    def _rotate_right(cls, y: _AVLNode[K, V]) -> _AVLNode[K, V]:
        x = y.left
        assert x is not None
        t2 = x.right
        x.right = y
        y.left = t2
        cls._update_height(y)
        cls._update_height(x)
        return x

    @classmethod
    def _rotate_left(cls, x: _AVLNode[K, V]) -> _AVLNode[K, V]:
        y = x.right
        assert y is not None
        t2 = y.left
        y.left = x
        x.right = t2
        cls._update_height(x)
        cls._update_height(y)
        return y

    @classmethod
    def _rebalance(cls, node: _AVLNode[K, V]) -> _AVLNode[K, V]:
        cls._update_height(node)
        bal = cls._balance(node)
        if bal > 1:
            if cls._balance(node.left) < 0:
                assert node.left is not None
                node.left = cls._rotate_left(node.left)
            return cls._rotate_right(node)
        if bal < -1:
            if cls._balance(node.right) > 0:
                assert node.right is not None
                node.right = cls._rotate_right(node.right)
            return cls._rotate_left(node)
        return node

    def insert(self, key: K, value: V) -> None:
        self._root = self._insert(self._root, key, value)
        self._size += 1

    def _insert(self, node: Optional[_AVLNode[K, V]], key: K, value: V) -> _AVLNode[K, V]:
        if node is None:
            return _AVLNode(key, value)
        if key < node.key:  # type: ignore[operator]
            node.left = self._insert(node.left, key, value)
        elif key > node.key:  # type: ignore[operator]
            node.right = self._insert(node.right, key, value)
        else:
            node.values.append(value)
            return node
        return self._rebalance(node)

    def delete_value(self, key: K, value: V) -> bool:
        deleted = [False]
        self._root = self._delete(self._root, key, value, deleted)
        if deleted[0]:
            self._size -= 1
        return deleted[0]

    def _min_node(self, node: _AVLNode[K, V]) -> _AVLNode[K, V]:
        curr = node
        while curr.left is not None:
            curr = curr.left
        return curr

    def _delete(
        self,
        node: Optional[_AVLNode[K, V]],
        key: K,
        value: V,
        deleted: list[bool],
    ) -> Optional[_AVLNode[K, V]]:
        if node is None:
            return None
        if key < node.key:  # type: ignore[operator]
            node.left = self._delete(node.left, key, value, deleted)
        elif key > node.key:  # type: ignore[operator]
            node.right = self._delete(node.right, key, value, deleted)
        else:
            found_idx = -1
            for i in range(len(node.values)):
                if node.values[i] == value:
                    found_idx = i
                    break
            if found_idx == -1:
                return node
            deleted[0] = True
            node.values.pop(found_idx)
            if len(node.values) > 0:
                return node
            if node.left is None:
                return node.right
            if node.right is None:
                return node.left
            succ = self._min_node(node.right)
            node.key = succ.key
            node.values = succ.values
            node.right = self._remove_node_by_key(node.right, succ.key)
        return self._rebalance(node)

    def _remove_node_by_key(self, node: Optional[_AVLNode[K, V]], key: K) -> Optional[_AVLNode[K, V]]:
        if node is None:
            return None
        if key < node.key:  # type: ignore[operator]
            node.left = self._remove_node_by_key(node.left, key)
        elif key > node.key:  # type: ignore[operator]
            node.right = self._remove_node_by_key(node.right, key)
        else:
            if node.left is None:
                return node.right
            if node.right is None:
                return node.left
            succ = self._min_node(node.right)
            node.key = succ.key
            node.values = succ.values
            node.right = self._remove_node_by_key(node.right, succ.key)
        return self._rebalance(node)

    def search(self, key: K) -> list[V]:
        curr = self._root
        while curr is not None:
            if key < curr.key:  # type: ignore[operator]
                curr = curr.left
            elif key > curr.key:  # type: ignore[operator]
                curr = curr.right
            else:
                return curr.values.to_list()
        return []

    def range_query(self, low: Optional[K] = None, high: Optional[K] = None) -> list[V]:
        out: list[V] = []
        self._range(self._root, low, high, out)
        return out

    def _range(
        self,
        node: Optional[_AVLNode[K, V]],
        low: Optional[K],
        high: Optional[K],
        out: list[V],
    ) -> None:
        if node is None:
            return
        if low is None or node.key > low:  # type: ignore[operator]
            self._range(node.left, low, high, out)
        above_low = low is None or node.key >= low  # type: ignore[operator]
        below_high = high is None or node.key <= high  # type: ignore[operator]
        if above_low and below_high:
            for i in range(len(node.values)):
                out.append(node.values[i])
        if high is None or node.key < high:  # type: ignore[operator]
            self._range(node.right, low, high, out)

    def height(self) -> int:
        return self._height(self._root)

    def is_balanced(self) -> bool:
        def _check(node: Optional[_AVLNode[K, V]]) -> bool:
            if node is None:
                return True
            if abs(self._balance(node)) > 1:
                return False
            return _check(node.left) and _check(node.right)

        return _check(self._root)

    def clear(self) -> None:
        self._root = None
        self._size = 0


# ---------------------------------------------------------------------------
# 8. Graph (Adjacency List)
# ---------------------------------------------------------------------------
@dataclass
class GraphEdge:
    target: str
    edge_type: str
    evidence: str = ""


class Graph:
    """Adjacency-list graph backed by our HashTable and DynamicArray.

    Time: add_node/add_edge O(1), BFS/shortest_path/components O(V + E).
    Space: O(V + E).
    """

    def __init__(self, directed: bool = False) -> None:
        self._directed = directed
        self._adj: HashTable[str, DynamicArray[GraphEdge]] = HashTable()

    def add_node(self, node_id: str) -> None:
        if not self._adj.contains(node_id):
            self._adj.set(node_id, DynamicArray(initial_capacity=4))

    def has_node(self, node_id: str) -> bool:
        return self._adj.contains(node_id)

    def nodes(self) -> list[str]:
        return list(self._adj.keys())

    def node_count(self) -> int:
        return len(self._adj)

    def edge_count(self) -> int:
        total = 0
        for edges in self._adj.values():
            total += len(edges)
        return total if self._directed else total // 2

    def add_edge(self, source: str, target: str, edge_type: str, evidence: str = "") -> bool:
        if source == target:
            return False
        self.add_node(source)
        self.add_node(target)
        added = self._add_directed_edge(source, target, edge_type, evidence)
        if not self._directed:
            self._add_directed_edge(target, source, edge_type, evidence)
        return added

    def _add_directed_edge(self, src: str, dst: str, edge_type: str, evidence: str) -> bool:
        edges = self._adj.get(src)
        assert edges is not None
        for i in range(len(edges)):
            e = edges[i]
            if e.target == dst and e.edge_type == edge_type:
                return False
        edges.append(GraphEdge(target=dst, edge_type=edge_type, evidence=evidence))
        return True

    def neighbors(self, node_id: str) -> list[GraphEdge]:
        edges = self._adj.get(node_id)
        if edges is None:
            return []
        return edges.to_list()

    def bfs_subgraph(
        self, start: str, max_depth: int = 2, max_nodes: int = 60
    ) -> tuple[list[str], list[dict[str, str]]]:
        if not self._adj.contains(start):
            return ([], [])
        visited = HashSet[str]()
        q: Queue[tuple[str, int]] = Queue()
        visited.add(start)
        q.enqueue((start, 0))
        node_order: list[str] = [start]
        seen_edges = HashSet[str]()
        edge_list: list[dict[str, str]] = []

        while not q.is_empty():
            curr, depth = q.dequeue()
            if depth >= max_depth:
                continue
            for e in self.neighbors(curr):
                if not visited.contains(e.target):
                    if len(node_order) >= max_nodes:
                        continue
                    visited.add(e.target)
                    node_order.append(e.target)
                    q.enqueue((e.target, depth + 1))
                if visited.contains(e.target):
                    key = (
                        f"{curr}|{e.target}|{e.edge_type}"
                        if self._directed
                        else f"{min(curr, e.target)}|{max(curr, e.target)}|{e.edge_type}"
                    )
                    if not seen_edges.contains(key):
                        seen_edges.add(key)
                        edge_list.append(
                            {
                                "source": curr,
                                "target": e.target,
                                "edge_type": e.edge_type,
                                "evidence": e.evidence,
                            }
                        )
        return (node_order, edge_list)

    def shortest_path(self, start: str, goal: str) -> list[str]:
        if not self._adj.contains(start) or not self._adj.contains(goal):
            return []
        if start == goal:
            return [start]
        visited = HashSet[str]()
        parent = HashTable[str, str]()
        q: Queue[str] = Queue()
        visited.add(start)
        q.enqueue(start)
        while not q.is_empty():
            curr = q.dequeue()
            for e in self.neighbors(curr):
                if visited.contains(e.target):
                    continue
                visited.add(e.target)
                parent.set(e.target, curr)
                if e.target == goal:
                    path: list[str] = [goal]
                    node = goal
                    while node != start:
                        p = parent.get(node)
                        assert p is not None
                        path.append(p)
                        node = p
                    path.reverse()
                    return path
                q.enqueue(e.target)
        return []

    def connected_components(self) -> list[list[str]]:
        visited = HashSet[str]()
        components: list[list[str]] = []
        for node in self.nodes():
            if visited.contains(node):
                continue
            comp: list[str] = []
            q: Queue[str] = Queue()
            visited.add(node)
            q.enqueue(node)
            while not q.is_empty():
                curr = q.dequeue()
                comp.append(curr)
                for e in self.neighbors(curr):
                    if not visited.contains(e.target):
                        visited.add(e.target)
                        q.enqueue(e.target)
            components.append(comp)
        return components

    def clear(self) -> None:
        self._adj.clear()


# ---------------------------------------------------------------------------
# 9. Union-Find (Disjoint Set for duplicate grouping)
# ---------------------------------------------------------------------------
class UnionFind:
    """Disjoint-set union with path compression and union by rank.

    Time: find/union amortized O(alpha(n)) ~ O(1).
    Space: O(n).
    """

    def __init__(self) -> None:
        self._parent: HashTable[str, str] = HashTable()
        self._rank: HashTable[str, int] = HashTable()

    def make_set(self, item: str) -> None:
        if not self._parent.contains(item):
            self._parent.set(item, item)
            self._rank.set(item, 0)

    def find(self, item: str) -> str:
        if not self._parent.contains(item):
            self.make_set(item)
            return item
        root = item
        while True:
            p = self._parent.get(root)
            assert p is not None
            if p == root:
                break
            root = p
        # Iterative path compression (safe for deep chains)
        curr = item
        while curr != root:
            nxt = self._parent.get(curr)
            assert nxt is not None
            self._parent.set(curr, root)
            curr = nxt
        return root

    def union(self, a: str, b: str) -> bool:
        ra = self.find(a)
        rb = self.find(b)
        if ra == rb:
            return False
        rank_a = self._rank.get(ra, 0) or 0
        rank_b = self._rank.get(rb, 0) or 0
        if rank_a < rank_b:
            self._parent.set(ra, rb)
        elif rank_a > rank_b:
            self._parent.set(rb, ra)
        else:
            self._parent.set(rb, ra)
            self._rank.set(ra, rank_a + 1)
        return True

    def connected(self, a: str, b: str) -> bool:
        return self.find(a) == self.find(b)

    def groups(self) -> list[list[str]]:
        buckets: HashTable[str, DynamicArray[str]] = HashTable()
        for item in list(self._parent.keys()):
            root = self.find(item)
            grp = buckets.get(root)
            if grp is None:
                grp = DynamicArray(initial_capacity=2)
                buckets.set(root, grp)
            grp.append(item)
        return [g.to_list() for g in buckets.values()]
