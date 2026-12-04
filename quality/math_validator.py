"""Independent exact checks for explicitly represented determinants and arithmetic.
No eval, sympify or execution of arbitrary model expressions. Other forms are NOT_CHECKED.
"""
import ast
import re
from fractions import Fraction
from dataclasses import dataclass


@dataclass(frozen=True)
class MathResult:
    status: str  # verified / failed / not_checked
    reason: str
    expected: str | None = None


def _number(text):
    # Remove explicit display labels only, not mathematical minus signs.
    text = re.sub(r"^\s*[A-D][.):]\s*", "", text).strip().replace("−", "-")
    if len(text) > 60 or not re.fullmatch(r"[+-]?\d+(?:\.\d+|/\d+)?", text):
        raise ValueError()
    return Fraction(text)


def _arithmetic(node):
    if isinstance(node, ast.Constant) and type(node.value) is int and abs(node.value) <= 10**9:
        return Fraction(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = _arithmetic(node.operand)
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
        a, b = _arithmetic(node.left), _arithmetic(node.right)
        if isinstance(node.op, ast.Add): return a+b
        if isinstance(node.op, ast.Sub): return a-b
        if isinstance(node.op, ast.Mult): return a*b
        return a/b
    raise ValueError()


def _solve(stem):
    # Deliberately narrow grammar: an isolated determinant task with a literal integer matrix.
    match = re.fullmatch(r"\s*(?:Tính định thức(?: của ma trận)?|Calculate the determinant of)\s*(?:A\s*=\s*)?(\[\[.*\]\])\s*[?.]?\s*", stem, re.I | re.S)
    if match:
        literal = match.group(1)
        if len(literal) > 800 or not re.fullmatch(r"[\[\],\s\d+-]+", literal):
            raise ValueError()
        matrix = ast.literal_eval(literal)
        n = len(matrix)
        if not 1 <= n <= 6 or any(not isinstance(row, list) or len(row) != n for row in matrix):
            raise ValueError()
        if any(type(x) is not int or abs(x) > 10**6 for row in matrix for x in row):
            raise ValueError()
        from sympy import Matrix
        return Fraction(int(Matrix(matrix).det()))
    match = re.fullmatch(r"\s*(?:Tính|Calculate)\s+([\d\s()+*/-]+?)\s*(?:\?|=\s*\?|\.)?\s*", stem, re.I)
    if match and len(match.group(1)) <= 100 and re.search(r"[+*/-]", match.group(1)):
        return _arithmetic(ast.parse(match.group(1).strip(), mode="eval").body)
    return None


def validate_math(question):
    try:
        value = _solve(question.question)
        if value is None:
            return MathResult("not_checked", "Dạng bài chưa được bộ giải hỗ trợ.")
        numbers = [_number(option) for option in question.options]
        hits = ["ABCD"[i] for i, number in enumerate(numbers) if number == value]
        if hits != [question.correct_answer]:
            return MathResult("failed", f"Giá trị đúng {value}; lựa chọn khớp: {hits}.", str(value))
        return MathResult("verified", "Tính độc lập cho đúng một lựa chọn khớp đáp án.", str(value))
    except (ValueError, SyntaxError, TypeError, ZeroDivisionError, ImportError, OverflowError, RecursionError):
        return MathResult("not_checked", "Không thể xác minh bằng bộ giải giới hạn.")
