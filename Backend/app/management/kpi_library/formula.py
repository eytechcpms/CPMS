"""Safe KPI formula language.

Expressions are parsed with Python's ``ast`` and only a whitelist of nodes is accepted:
numbers, operand names, + - * / % **, unary +/-, comparisons inside if_(), and the functions below.
Nothing is ever passed to eval/exec.

    nc_cases / total_mi * 100
    safe_div(sat_on_time, sat_due) * 100
    max(wfm - mdm, 0)
"""
import ast
import math
import operator

FUNCTIONS = {
    'min': ('min(a, b, ...)', 'Smallest value'),
    'max': ('max(a, b, ...)', 'Largest value'),
    'abs': ('abs(x)', 'Absolute value'),
    'round': ('round(x, digits)', 'Round to digits'),
    'safe_div': ('safe_div(a, b)', 'a / b, applying the zero-denominator rule when b = 0'),
    'coalesce': ('coalesce(a, b, ...)', 'First non-missing value'),
    'if_': ('if_(condition, then, else)', 'Conditional value, e.g. if_(a > b, a, b)'),
}
BIN_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
           ast.Mod: operator.mod, ast.Pow: operator.pow}
CMP_OPS = {ast.Gt: operator.gt, ast.GtE: operator.ge, ast.Lt: operator.lt, ast.LtE: operator.le,
           ast.Eq: operator.eq, ast.NotEq: operator.ne}
MAX_LEN = 1000


class FormulaError(ValueError):
    pass


class MissingOperand(Exception):
    def __init__(self, name):
        super().__init__(name)
        self.name = name


class ZeroDenominator(Exception):
    pass


def _parse(expr: str) -> ast.Expression:
    if not expr or not expr.strip():
        raise FormulaError('Formula is empty.')
    if len(expr) > MAX_LEN:
        raise FormulaError(f'Formula must be at most {MAX_LEN} characters.')
    try:
        return ast.parse(expr.strip(), mode='eval')
    except SyntaxError as exc:
        raise FormulaError(f'Syntax error near position {exc.offset or 0}.') from None


def analyse(expr: str, operands: set[str] | None = None) -> dict:
    """Validate an expression. Returns {'names': set, 'functions': set, 'has_division': bool, 'errors': [str]}."""
    out = {'names': set(), 'functions': set(), 'has_division': False, 'errors': []}
    try:
        tree = _parse(expr)
    except FormulaError as exc:
        out['errors'].append(str(exc))
        return out

    def walk(n, in_call_func=False):
        if isinstance(n, ast.Expression):
            walk(n.body)
        elif isinstance(n, ast.Constant):
            if not isinstance(n.value, (int, float)) or isinstance(n.value, bool):
                out['errors'].append('Only numeric constants are allowed.')
        elif isinstance(n, ast.Name):
            out['names'].add(n.id)
        elif isinstance(n, ast.BinOp):
            if type(n.op) not in BIN_OPS:
                out['errors'].append(f'Operator {type(n.op).__name__} is not supported.')
            if isinstance(n.op, (ast.Div, ast.Mod)):
                out['has_division'] = True
            walk(n.left)
            walk(n.right)
        elif isinstance(n, ast.UnaryOp):
            if not isinstance(n.op, (ast.UAdd, ast.USub)):
                out['errors'].append('Only + and - unary operators are supported.')
            walk(n.operand)
        elif isinstance(n, ast.Compare):
            if any(type(o) not in CMP_OPS for o in n.ops):
                out['errors'].append('Unsupported comparison.')
            walk(n.left)
            for c in n.comparators:
                walk(c)
        elif isinstance(n, ast.Call):
            if not isinstance(n.func, ast.Name) or n.func.id not in FUNCTIONS:
                fname = n.func.id if isinstance(n.func, ast.Name) else '?'
                out['errors'].append(f'Unsupported function "{fname}". Allowed: {", ".join(FUNCTIONS)}.')
            else:
                out['functions'].add(n.func.id)
                if n.func.id == 'safe_div':
                    out['has_division'] = True
            if n.keywords:
                out['errors'].append('Keyword arguments are not supported.')
            for a in n.args:
                walk(a)
        else:
            out['errors'].append(f'Unsupported expression element: {type(n).__name__}.')

    walk(tree)
    if operands is not None:
        unknown = sorted(out['names'] - set(operands))
        if unknown:
            out['errors'].append('Unknown operand(s): ' + ', '.join(unknown) + '. Map them under Sources & operands.')
    return out


def evaluate(expr: str, values: dict[str, float | None]) -> float:
    """Evaluate; raises MissingOperand for a missing (None) input and ZeroDenominator on division by zero."""
    tree = _parse(expr)

    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant):
            return float(n.value)
        if isinstance(n, ast.Name):
            if n.id not in values or values[n.id] is None:
                raise MissingOperand(n.id)
            return float(values[n.id])
        if isinstance(n, ast.BinOp):
            a, b = ev(n.left), ev(n.right)
            if isinstance(n.op, (ast.Div, ast.Mod)) and b == 0:
                raise ZeroDenominator()
            return BIN_OPS[type(n.op)](a, b)
        if isinstance(n, ast.UnaryOp):
            v = ev(n.operand)
            return -v if isinstance(n.op, ast.USub) else v
        if isinstance(n, ast.Compare):
            left = ev(n.left)
            for op, c in zip(n.ops, n.comparators):
                right = ev(c)
                if not CMP_OPS[type(op)](left, right):
                    return 0.0
                left = right
            return 1.0
        if isinstance(n, ast.Call):
            f = n.func.id
            if f == 'coalesce':
                for a in n.args:
                    try:
                        return ev(a)
                    except MissingOperand:
                        continue
                raise MissingOperand('coalesce')
            if f == 'if_':
                if len(n.args) != 3:
                    raise FormulaError('if_ needs 3 arguments.')
                return ev(n.args[1]) if ev(n.args[0]) else ev(n.args[2])
            args = [ev(a) for a in n.args]
            if f == 'min':
                return min(args)
            if f == 'max':
                return max(args)
            if f == 'abs':
                return abs(args[0])
            if f == 'round':
                return round(args[0], int(args[1]) if len(args) > 1 else 0)
            if f == 'safe_div':
                if args[1] == 0:
                    raise ZeroDenominator()
                return args[0] / args[1]
        raise FormulaError('Unsupported expression.')

    v = ev(tree)
    if math.isnan(v) or math.isinf(v):
        raise ZeroDenominator()
    return v
