"""理論層：切法（partition）→ 介面資訊量 I(π) 與變更成本 C_cross、C_intra。

對應報告 §4。所有函式都只依賴 domain/spec.py，不需要跑任何 LLM。
"""

from collections.abc import Iterator
from dataclasses import dataclass

from confinium.domain.spec import BLOCKS, FIXED, element_consumers, element_owner

Partition = tuple[frozenset[str], ...]


def set_partitions(items) -> Iterator[list[list[str]]]:
    """列舉一組元素的所有分割方式（6 個元素共 203 種）。"""
    items = list(items)
    if not items:
        yield []
        return
    first, rest = items[0], items[1:]
    for sub in set_partitions(rest):
        for i in range(len(sub)):
            yield sub[:i] + [[first] + sub[i]] + sub[i + 1:]
        yield [[first]] + sub


def all_partitions() -> list[Partition]:
    return [tuple(frozenset(g) for g in p) for p in set_partitions(BLOCKS)]


def label(p: Partition) -> str:
    order = {b: i for i, b in enumerate(BLOCKS)}
    groups = sorted(("".join(sorted(g, key=order.get)) for g in p), key=lambda s: (order[s[0]]))
    return "{" + "}{".join(groups) + "}"


def service_of(p: Partition) -> dict[str, int]:
    """區塊 → 服務編號；FE、GOV 永遠各自獨立。"""
    svc = {b: i for i, g in enumerate(p) for b in g}
    for j, f in enumerate(FIXED):
        svc[f] = len(p) + j
    return svc


@dataclass(frozen=True)
class Change:
    """一個需求變更 r：被新增或修改的介面元素 Δ(r)。"""
    scenario: str
    elements: tuple[str, ...]
    kind: str  # "structural" | "behavioral"


OWNER = element_owner()
CONSUMERS = element_consumers()


def resolve(x: str) -> tuple[str, set[str]]:
    """元素 → (擁有者, 使用者)。「Schema.+欄位」是新欄位，沿用同 schema 既有欄位的使用者。"""
    if ".+" in x:
        schema = x.split(".+")[0]
        sibling = next(e for e in OWNER if e.startswith(schema + "."))
        return OWNER[sibling], CONSUMERS[sibling]
    return OWNER[x], CONSUMERS[x]


def boundary_elements(p: Partition) -> set[str]:
    """X_π：被其他服務使用、因此必須寫進公開文件的元素。"""
    svc = service_of(p)
    return {x for x, users in CONSUMERS.items()
            if any(svc[u] != svc[OWNER[x]] for u in users)}


def interface_info(p: Partition) -> int:
    """I(π) = |X_π|"""
    return len(boundary_elements(p))


def change_cost(change: Change, p: Partition) -> tuple[int, int]:
    """回傳 (C_cross, C_intra)。

    C_cross：每個被改到的元素，有幾個「外部服務」使用它（需要跨團隊通知的對象數）。
    C_intra：每個被改到的元素，同服務內有幾位隊友使用它（需要團隊內協調的人數）。
    """
    svc = service_of(p)
    cross = intra = 0
    for x in change.elements:
        owner, users = resolve(x)
        users = users - {owner}
        cross += len({svc[u] for u in users if svc[u] != svc[owner]})
        intra += sum(1 for u in users if svc[u] == svc[owner])
    return cross, intra


def boundary_contributions(change: Change, p: Partition) -> dict[tuple[str, str], int]:
    """可解釋性：把 C_cross 拆到每一條（提供方服務 → 使用方服務）邊界上。"""
    svc = service_of(p)
    names = {i: "".join(sorted(g)) for i, g in enumerate(p)} | {
        len(p) + j: f for j, f in enumerate(FIXED)}
    out: dict[tuple[str, str], int] = {}
    for x in change.elements:
        owner, users = resolve(x)
        for s in {svc[u] for u in users - {owner} if svc[u] != svc[owner]}:
            key = (names[svc[owner]], names[s])
            out[key] = out.get(key, 0) + 1
    return out
