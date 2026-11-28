"""Evidence-based detection of data structures and algorithms.

Every hit carries the line that supports it. Weak, name-only signals are marked 'low'.
"""

import re

from app.services.code_parser import ParsedFile, Symbol

CONCEPTS = {
    "array": ("Arrays", "Ordered collections accessed by position."),
    "string": ("String processing", "Splitting, joining and searching text."),
    "linked-list": ("Linked list", "Nodes that point to the next node."),
    "stack": ("Stack", "Last in, first out access."),
    "queue": ("Queue", "First in, first out access."),
    "tree": ("Tree", "Hierarchical nodes with children."),
    "graph": ("Graph", "Nodes connected by edges, often explored with BFS or DFS."),
    "hash-map": ("Hash map / set", "Key based lookup in roughly constant time."),
    "sorting": ("Sorting", "Putting items in order."),
    "searching": ("Searching", "Locating an item, for example with binary search."),
    "recursion": ("Recursion", "A function that calls itself."),
    "dynamic-programming": ("Dynamic programming", "Reusing results of overlapping subproblems."),
    "greedy": ("Greedy", "Taking the locally best choice at each step."),
}

CODE = {"Python", "JavaScript", "TypeScript", "Java", "C", "C++", "C#", "Go", "Rust", "Ruby", "PHP", "Kotlin", "Swift"}

# (concept, confidence, languages or None, pattern, what the evidence shows)
LINE_PATTERNS = [
    ("array", "high", {"Python"}, r"^\s*\w+\s*=\s*\[.*\]\s*(#.*)?$", "list literal"),
    ("array", "high", {"JavaScript", "TypeScript"}, r"\b(const|let|var)\s+\w+[^=]*=\s*\[|new Array\(", "array creation"),
    ("array", "high", {"Java", "C", "C++", "C#", "Go"}, r"\b(int|char|float|double|long|String|string)\s*(\[\]\s*\w+|\w+\s*\[\w*\])|new (ArrayList|List<)|std::vector|:=\s*\[\]\w+", "array or list declaration"),
    ("string", "medium", None, r"\.(split|join|substring|substr|indexOf|charAt|startswith|startsWith|strip|trim|replace|toLowerCase|lower|upper)\(", "string operation"),
    ("hash-map", "high", {"Python"}, r"^\s*\w+\s*(:\s*[\w\[\], ]+)?=\s*(\{\}|dict\(|defaultdict\(|Counter\(|set\()|^\s*\w+\s*=\s*\{\s*['\"]\w+['\"]\s*:", "dictionary or set"),
    ("hash-map", "high", {"JavaScript", "TypeScript", "Java"}, r"new (Map|Set|WeakMap|HashMap|HashSet|LinkedHashMap|TreeMap)\b", "map or set instance"),
    ("hash-map", "high", {"C++", "Go", "C#", "Rust"}, r"unordered_(map|set)<|:?=\s*make\(map\[|\bmap\[\w+\]\w+\{|new (Dictionary|HashSet)<|HashMap::new|HashSet::new", "map or set instance"),
    ("queue", "high", None, r"\bdeque\(|new (ArrayDeque|LinkedBlockingQueue|PriorityQueue)\b|std::(queue|priority_queue)<|\bQueue<\w+>|VecDeque::new|asyncio\.Queue\(|queue\.Queue\(", "queue instance"),
    ("stack", "high", None, r"new Stack\b|std::stack<|\bStack<\w+>\s+\w+", "stack instance"),
    ("sorting", "high", None, r"\bsorted\(|\.sort\(|\.sort_by\(|sort\.(Slice|Ints|Strings)\(|std::sort\(|(Arrays|Collections)\.sort\(|\bqsort\(", "built-in sort call"),
    ("searching", "high", None, r"\bbisect(_left|_right)?\(|binarySearch\(|binary_search\(|\bbsearch\(", "library binary search"),
    ("searching", "medium", {"JavaScript", "TypeScript"}, r"\.(find|findIndex|indexOf|includes)\(", "linear search method"),
    ("dynamic-programming", "high", {"Python"}, r"\bdp\[[^\]]+\]\s*=.*\bdp\[", "table entry built from earlier entries"),
    ("dynamic-programming", "high", None, r"\b(dp|memo)(\[[^\]]+\])+\s*=.*\b(dp|memo)\[", "table entry built from earlier entries"),
]


def _body(lines: list[str], s: Symbol) -> str:
    return "\n".join(lines[s.start_line - 1 : s.end_line])


def detect(path: str, language: str, content: str, parsed: ParsedFile) -> list[dict]:
    if language not in CODE:
        return []
    lines = content.split("\n")
    hits: list[dict] = []
    seen: set[tuple[str, str]] = set()

    def add(concept, line, evidence, confidence="high", symbol=""):
        key = (concept, symbol or evidence)
        if key in seen:
            return
        seen.add(key)
        hits.append({"concept": concept, "path": path, "line": line, "evidence": evidence,
                     "confidence": confidence, "symbol": symbol,
                     "snippet": lines[line - 1].strip()[:160] if 0 < line <= len(lines) else ""})

    for number, line in enumerate(lines, 1):
        if line.lstrip().startswith(("#", "//", "*", "/*", "def ", "async def ", "import ", "from ", "function ")) or len(line) > 400:
            continue
        for concept, confidence, languages, pattern, what in LINE_PATTERNS:
            if (languages is None or language in languages) and re.search(pattern, line):
                add(concept, number, what, confidence)

    # push + pop on the same variable = stack; push + shift/popleft = queue
    for push_re, take_re, concept, what in (
        (r"\b(\w+)\.(?:append|push)\(", r"\b{v}\.pop\(\s*\)", "stack", "items are added and removed from the same end"),
        (r"\b(\w+)\.(?:append|push)\(", r"\b{v}\.(?:popleft\(|shift\(|pop\(\s*0\s*\))", "queue", "items are removed from the front"),
    ):
        for var in set(re.findall(push_re, content)):
            match = re.search(take_re.format(v=re.escape(var)), content)
            if match:
                add(concept, content.count("\n", 0, match.start()) + 1, f"'{var}': {what}")

    functions = [s for s in parsed.symbols if s.kind in ("function", "method")]
    for s in parsed.symbols:
        if s.kind in ("class", "struct", "type", "interface"):
            body = _body(lines, s)
            fields = lambda name: re.search(
                rf"(self|this)\.{name}\s*=|\b{re.escape(s.name)}\s*(<[^>]*>)?\s*[*&]?\s*{name}\b|(?m:^\s*{name}\??\s*:)", body)
            if fields("left") and fields("right") and re.search(r"(?i)node|tree", s.name):
                add("tree", s.start_line, f"'{s.name}' has left and right child references", "high", s.name)
            elif fields("children") and re.search(r"(?i)node|tree|trie", s.name):
                add("tree", s.start_line, f"'{s.name}' holds child nodes", "high", s.name)
            elif fields("next") and re.search(r"(?i)node|list", s.name):
                add("linked-list", s.start_line, f"'{s.name}' links to a next node", "high", s.name)

    for s in functions:
        body = _body(lines, s)
        name = s.name.lower()
        if s.recursive:
            add("recursion", s.start_line, f"'{s.name}' calls itself", "high", s.name)
            if re.search(r"@(functools\.)?(lru_cache|cache)\b", "\n".join(lines[max(0, s.start_line - 4) : s.start_line + 1])) or re.search(r"\bmemo\b", body):
                add("dynamic-programming", s.start_line, f"'{s.name}' is recursive and memoised", "high", s.name)
        low = re.search(r"\b(lo|low|left|start|l)\b", body)
        if s.loop_depth >= 1 or s.recursive:
            if low and re.search(r"\b(mid|middle|m)\b\s*:?=[^\n]*(//\s*2|/\s*2|>>\s*1)", body) and re.search(r"\b(hi|high|right|end|r)\b", body):
                if not re.search(r"merge", name):
                    add("searching", s.start_line, f"'{s.name}' halves a range around a midpoint (binary search pattern)", "medium", s.name)
        swap = re.search(r"(\w+)\[([^\]]+)\]\s*,\s*\1\[([^\]]+)\]\s*=\s*\1\[\3\]\s*,\s*\1\[\2\]|\[\s*(\w+)\[[^\]]+\]\s*,\s*\4\[[^\]]+\]\s*\]\s*=|\bswap\(", body)
        if s.loop_depth >= 2 and swap:
            add("sorting", s.start_line, f"'{s.name}' swaps elements inside nested loops (hand written sort)", "medium", s.name)
        if re.search(r"(merge_?sort|quick_?sort|heap_?sort|bubble_?sort|insertion_?sort|selection_?sort)", name):
            add("sorting", s.start_line, f"'{s.name}' is named after a sorting algorithm", "medium", s.name)
        if re.search(r"\b(visited|seen)\b", body) and re.search(r"(graph|adj|adjacency|neighbou?rs|edges)\b", body, re.I):
            add("graph", s.start_line, f"'{s.name}' traverses neighbours while tracking visited nodes", "high", s.name)
        if "greedy" in name:
            add("greedy", s.start_line, f"'{s.name}' is named as greedy; confirm the strategy by reading it", "low", s.name)
    return hits


def summarize(hits: list[dict], per_concept: int = 30) -> list[dict]:
    grouped = []
    for key, (label, description) in CONCEPTS.items():
        matches = [h for h in hits if h["concept"] == key]
        if not matches:
            continue
        matches.sort(key=lambda h: ({"high": 0, "medium": 1, "low": 2}[h["confidence"]], h["path"], h["line"]))
        grouped.append({"key": key, "label": label, "description": description, "count": len(matches),
                        "occurrences": matches[:per_concept]})
    return grouped
