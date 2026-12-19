from sneak.indexing.postings_reader import read_postings
from sneak.indexing.tokenizer import tokenize

BOOLEAN_OPERATORS = frozenset({"AND", "OR", "NOT"})
_PRECEDENCE = {
    "UNARY_NOT": 3,
    "NOT": 2,
    "AND": 1,
    "OR": 0,
}


def bool_and(a: list[int], b: list[int]) -> list[int]:
    result: list[int] = []
    i = j = 0
    while i < len(a) and j < len(b):
        if a[i] == b[j]:
            result.append(a[i])
            i += 1
            j += 1
        elif a[i] < b[j]:
            i += 1
        else:
            j += 1
    return result


def bool_or(a: list[int], b: list[int]) -> list[int]:
    result: list[int] = []
    i = j = 0
    while i < len(a) and j < len(b):
        if a[i] == b[j]:
            result.append(a[i])
            i += 1
            j += 1
        elif a[i] < b[j]:
            result.append(a[i])
            i += 1
        else:
            result.append(b[j])
            j += 1
    result.extend(a[i:])
    result.extend(b[j:])
    return result


def bool_not(a: list[int], b: list[int]) -> list[int]:
    result: list[int] = []
    i = j = 0
    while i < len(a) and j < len(b):
        if a[i] == b[j]:
            i += 1
            j += 1
        elif a[i] < b[j]:
            result.append(a[i])
            i += 1
        else:
            j += 1
    result.extend(a[i:])
    return result


def _apply_operator(
    op: str,
    operands: list[list[int]],
    all_doc_ids: list[int],
) -> bool:
    if op == "UNARY_NOT":
        if not operands:
            return False
        operands.append(bool_not(all_doc_ids, operands.pop()))
        return True

    if len(operands) < 2:
        return False
    right = operands.pop()
    left = operands.pop()
    if op == "AND":
        operands.append(bool_and(left, right))
    elif op == "OR":
        operands.append(bool_or(left, right))
    else:
        operands.append(bool_not(left, right))
    return True


def boolean_search(
    query: str,
    index: dict[str, int],
    all_doc_ids: list[int] | None = None,
) -> list[int]:
    """Evaluate a Boolean query (AND / OR / binary & unary NOT) over postings."""
    tokens = query.split()
    if not tokens:
        return []

    universe = all_doc_ids or []
    operators: list[str] = []
    operands: list[list[int]] = []
    expect_operand = True

    for raw_token in tokens:
        upper = raw_token.upper()
        if upper in BOOLEAN_OPERATORS:
            op = "UNARY_NOT" if upper == "NOT" and expect_operand else upper
            while (
                operators
                and op != "UNARY_NOT"
                and _PRECEDENCE[operators[-1]] >= _PRECEDENCE[op]
            ):
                if not _apply_operator(operators.pop(), operands, universe):
                    return []
            operators.append(op)
            expect_operand = True
        else:
            processed = tokenize(raw_token)
            if not processed:
                operands.append([])
            else:
                operands.append([p.doc_id for p in read_postings(processed[0], index)])
            expect_operand = False

    while operators:
        if not _apply_operator(operators.pop(), operands, universe):
            return []

    return operands.pop() if len(operands) == 1 else []
