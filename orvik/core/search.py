"""Linear/binary search, inverted index, boolean filter tree, AVL range index, and pagination."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Optional

from orvik.core.structures import AVLTree, DynamicArray, HashSet, HashTable, Trie
from orvik.core.text import normalize_text, tokenize


def linear_search(items: list[Any], predicate: Callable[[Any], bool]) -> list[int]:
    """Return all indices matching predicate. Time: O(n), Space: O(k)."""
    hits: list[int] = []
    for i, item in enumerate(items):
        if predicate(item):
            hits.append(i)
    return hits


def binary_search(sorted_items: list[Any], target: Any, key: Callable[[Any], Any] = lambda x: x) -> int:
    """Return index of target in ascending sorted_items, or -1 if absent. Time: O(log n)."""
    lo = 0
    hi = len(sorted_items) - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        val = key(sorted_items[mid])
        if val == target:
            return mid
        if val < target:
            lo = mid + 1
        else:
            hi = mid - 1
    return -1


# ---------------------------------------------------------------------------
# Inverted Index (token -> HashSet of doc IDs)
# ---------------------------------------------------------------------------
class InvertedIndex:
    """Word-level inverted index backed by our HashTable and HashSet."""

    def __init__(self) -> None:
        self._postings: HashTable[str, HashSet[str]] = HashTable()
        self._doc_tokens: HashTable[str, list[str]] = HashTable()

    def index_doc(self, doc_id: str, text: str) -> None:
        # Remove old postings if re-indexing an updated record
        if self._doc_tokens.contains(doc_id):
            self.remove_doc(doc_id)
        tokens = tokenize(text)
        unique: list[str] = []
        seen = HashSet[str]()
        for tok in tokens:
            if not seen.contains(tok):
                seen.add(tok)
                unique.append(tok)
                posting = self._postings.get(tok)
                if posting is None:
                    posting = HashSet[str]()
                    self._postings.set(tok, posting)
                posting.add(doc_id)
        self._doc_tokens.set(doc_id, unique)

    def remove_doc(self, doc_id: str) -> None:
        tokens = self._doc_tokens.get(doc_id)
        if not tokens:
            return
        for tok in tokens:
            posting = self._postings.get(tok)
            if posting is not None:
                posting.remove(doc_id)
                if len(posting) == 0:
                    self._postings.delete(tok)
        self._doc_tokens.delete(doc_id)

    def search_all_terms(self, query: str) -> HashSet[str]:
        tokens = tokenize(query)
        result = HashSet[str]()
        if not tokens:
            return result
        first = self._postings.get(tokens[0])
        if first is None:
            return result
        for doc_id in first:
            result.add(doc_id)
        for tok in tokens[1:]:
            posting = self._postings.get(tok)
            if posting is None:
                return HashSet[str]()
            next_res = HashSet[str]()
            for doc_id in result:
                if posting.contains(doc_id):
                    next_res.add(doc_id)
            result = next_res
            if len(result) == 0:
                break
        return result

    def clear(self) -> None:
        self._postings.clear()
        self._doc_tokens.clear()


# ---------------------------------------------------------------------------
# Boolean Filter Tree (AND, OR, NOT with nesting)
# ---------------------------------------------------------------------------
@dataclass
class FilterNode:
    """AST node for boolean filtering.

    op: 'AND' | 'OR' | 'NOT' | 'TERM'
    For TERM: field, operator ('eq'|'contains'|'gte'|'lte'|'gt'|'lt'), value.
    """

    op: str
    field: str = ""
    operator: str = "eq"
    value: Any = None
    children: Optional[list[FilterNode]] = None


def evaluate_filter(node: Optional[FilterNode], record: dict[str, Any]) -> bool:
    if node is None:
        return True
    op = node.op.upper()
    if op == "AND":
        for child in node.children or []:
            if not evaluate_filter(child, record):
                return False
        return True
    if op == "OR":
        children = node.children or []
        if not children:
            return True
        for child in children:
            if evaluate_filter(child, record):
                return True
        return False
    if op == "NOT":
        children = node.children or []
        if not children:
            return True
        return not evaluate_filter(children[0], record)
    # TERM leaf
    actual = record.get(node.field)
    cmp_op = node.operator.lower()
    if cmp_op == "eq":
        if isinstance(actual, str) or isinstance(node.value, str):
            return normalize_text(str(actual or "")) == normalize_text(str(node.value or ""))
        return actual == node.value
    if cmp_op == "contains":
        return normalize_text(str(node.value or "")) in normalize_text(str(actual or ""))
    if cmp_op in ("gte", "lte", "gt", "lt"):
        try:
            a_num = float(actual if actual is not None else 0)
            v_num = float(node.value)
        except (ValueError, TypeError):
            return False
        if cmp_op == "gte":
            return a_num >= v_num
        if cmp_op == "lte":
            return a_num <= v_num
        if cmp_op == "gt":
            return a_num > v_num
        return a_num < v_num
    return False


# ---------------------------------------------------------------------------
# Query Engine (combines DynamicArray, HashTable, InvertedIndex, Trie, AVLTree)
# ---------------------------------------------------------------------------
class QueryEngine:
    """In-memory indexed search, range filter, autocomplete, and pagination engine."""

    def __init__(self) -> None:
        self.records = DynamicArray[dict[str, Any]]()
        self.by_id: HashTable[str, dict[str, Any]] = HashTable()
        self.inverted = InvertedIndex()
        self.trie = Trie()
        self.quality_avl: AVLTree[int, str] = AVLTree()
        self.lead_avl: AVLTree[int, str] = AVLTree()

    @staticmethod
    def _doc_text(rec: dict[str, Any]) -> str:
        return " ".join(
            str(rec.get(k) or "")
            for k in ("name", "domain", "category", "city", "country", "address", "brand", "reg_no", "email")
        )

    def _remove_from_indexes(self, old: dict[str, Any]) -> None:
        cid = old["id"]
        self.inverted.remove_doc(cid)
        if old.get("name"):
            self.trie.remove(old["name"], cid)
        if old.get("domain"):
            self.trie.remove(old["domain"], cid)
        self.quality_avl.delete_value(int(old.get("quality_score") or 0), cid)
        self.lead_avl.delete_value(int(old.get("lead_score") or 0), cid)

    def _add_to_indexes(self, rec: dict[str, Any]) -> None:
        cid = rec["id"]
        self.inverted.index_doc(cid, self._doc_text(rec))
        if rec.get("name"):
            self.trie.insert(rec["name"], cid)
        if rec.get("domain"):
            self.trie.insert(rec["domain"], cid)
        self.quality_avl.insert(int(rec.get("quality_score") or 0), cid)
        self.lead_avl.insert(int(rec.get("lead_score") or 0), cid)

    def upsert(self, record: dict[str, Any]) -> None:
        cid = record["id"]
        old = self.by_id.get(cid)
        if old is not None:
            self._remove_from_indexes(old)
            for i in range(len(self.records)):
                if self.records[i]["id"] == cid:
                    self.records[i] = record
                    break
        else:
            self.records.append(record)
        self.by_id.set(cid, record)
        if not record.get("deleted") and not record.get("merged_into"):
            self._add_to_indexes(record)

    def rebuild(self, records: list[dict[str, Any]]) -> None:
        self.records.clear()
        self.by_id.clear()
        self.inverted.clear()
        self.trie = Trie()
        self.quality_avl.clear()
        self.lead_avl.clear()
        for rec in records:
            self.records.append(rec)
            self.by_id.set(rec["id"], rec)
            if not rec.get("deleted") and not rec.get("merged_into"):
                self._add_to_indexes(rec)

    def autocomplete(self, prefix: str, limit: int = 8) -> list[dict[str, Any]]:
        hits = self.trie.autocomplete(prefix, limit=limit * 2)
        seen = HashSet[str]()
        out: list[dict[str, Any]] = []
        for term, ids in hits:
            for cid in ids:
                if seen.contains(cid):
                    continue
                rec = self.by_id.get(cid)
                if rec and not rec.get("deleted") and not rec.get("merged_into"):
                    seen.add(cid)
                    out.append(
                        {
                            "id": cid,
                            "label": rec.get("name", term),
                            "domain": rec.get("domain", ""),
                            "city": rec.get("city", ""),
                            "country": rec.get("country", ""),
                        }
                    )
                    if len(out) >= limit:
                        return out
        return out

    def query(
        self,
        q: str = "",
        filter_tree: Optional[FilterNode] = None,
        min_quality: Optional[int] = None,
        max_quality: Optional[int] = None,
        min_lead: Optional[int] = None,
        max_lead: Optional[int] = None,
        include_deleted: bool = False,
    ) -> list[dict[str, Any]]:
        candidate_ids: Optional[HashSet[str]] = None
        if q and q.strip():
            # Inverted index for whole-word matches + substring check if needed
            inv_hits = self.inverted.search_all_terms(q)
            candidate_ids = inv_hits

        if min_quality is not None or max_quality is not None:
            q_ids = self.quality_avl.range_query(min_quality, max_quality)
            q_set = HashSet[str]()
            for cid in q_ids:
                q_set.add(cid)
            if candidate_ids is None:
                candidate_ids = q_set
            else:
                inter = HashSet[str]()
                for cid in candidate_ids:
                    if q_set.contains(cid):
                        inter.add(cid)
                candidate_ids = inter

        if min_lead is not None or max_lead is not None:
            l_ids = self.lead_avl.range_query(min_lead, max_lead)
            l_set = HashSet[str]()
            for cid in l_ids:
                l_set.add(cid)
            if candidate_ids is None:
                candidate_ids = l_set
            else:
                inter = HashSet[str]()
                for cid in candidate_ids:
                    if l_set.contains(cid):
                        inter.add(cid)
                candidate_ids = inter

        results: list[dict[str, Any]] = []
        if candidate_ids is not None:
            for cid in candidate_ids:
                rec = self.by_id.get(cid)
                if rec is None:
                    continue
                if not include_deleted and (rec.get("deleted") or rec.get("merged_into")):
                    continue
                if evaluate_filter(filter_tree, rec):
                    results.append(rec)
        else:
            for i in range(len(self.records)):
                rec = self.records[i]
                if not include_deleted and (rec.get("deleted") or rec.get("merged_into")):
                    continue
                if evaluate_filter(filter_tree, rec):
                    results.append(rec)
        return results

    @staticmethod
    def paginate(items: list[dict[str, Any]], page: int = 1, page_size: int = 25) -> dict[str, Any]:
        if page < 1:
            page = 1
        if page_size < 1:
            page_size = 25
        total = len(items)
        total_pages = (total + page_size - 1) // page_size if total > 0 else 1
        if page > total_pages:
            page = total_pages
        start = (page - 1) * page_size
        end = start + page_size
        return {
            "items": items[start:end],
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
        }
