# pipeline/stepA_text/step_entities.py
# Minimal STEP (Part 21) entity streaming + argument parsing.
# Focus: PRODUCT / PRODUCT_DEFINITION* / NEXT_ASSEMBLY_USAGE_OCCURRENCE
# Rule-of-10 friendly: small functions, obvious flow.

from __future__ import annotations
from dataclasses import dataclass
from typing import Iterator, List, Optional, Tuple
import re

_RE_ENTITY = re.compile(
    r"^\s*#(?P<eid>\d+)\s*=\s*(?P<etype>[A-Z0-9_]+)\s*\((?P<args>.*)\)\s*;\s*$",
    re.DOTALL
)

@dataclass(frozen=True)
class StepEntity:
    eid: int
    etype: str
    args: str

def compact_upper(s: str) -> str:
    # Remove whitespace + uppercase for robust token matching
    return "".join(ch for ch in s.upper() if not ch.isspace())

def scan_text_for_token(step_path: str, token: str) -> bool:
    tok = compact_upper(token)
    with open(step_path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            if tok in compact_upper(line):
                return True
    return False

def count_text_token(step_path: str, token: str) -> int:
    tok = compact_upper(token)
    n = 0
    with open(step_path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            n += compact_upper(line).count(tok)
    return n

def _iter_data_lines(step_path: str) -> Iterator[str]:
    # Only stream lines inside DATA; ... ENDSEC;
    in_data = False
    with open(step_path, "r", encoding="utf-8", errors="ignore") as f:
        for raw in f:
            u = compact_upper(raw)
            if not in_data:
                if "DATA;" in u:
                    in_data = True
                continue
            if "ENDSEC;" in u:
                break
            yield raw

def iter_step_entities(step_path: str) -> Iterator[StepEntity]:
    # Stitch multi-line entities until ';'
    buf: List[str] = []
    for line in _iter_data_lines(step_path):
        if not buf:
            # entity lines begin with '#'
            if not line.lstrip().startswith("#"):
                continue
        buf.append(line.rstrip("\n"))
        if ";" not in line:
            continue
        text = "\n".join(buf)
        buf = []
        m = _RE_ENTITY.match(text)
        if not m:
            continue
        yield StepEntity(
            eid=int(m.group("eid")),
            etype=m.group("etype").strip().upper(),
            args=m.group("args").strip()
        )

def split_top_level_args(arg_str: str) -> List[str]:
    # Split by commas that are not inside (...) and not inside '...'
    out: List[str] = []
    cur: List[str] = []
    depth = 0
    in_str = False
    i = 0
    while i < len(arg_str):
        ch = arg_str[i]
        if ch == "'" and (i == 0 or arg_str[i - 1] != "\\"):
            in_str = not in_str
            cur.append(ch)
            i += 1
            continue
        if not in_str:
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth = max(0, depth - 1)
            elif ch == "," and depth == 0:
                out.append("".join(cur).strip())
                cur = []
                i += 1
                continue
        cur.append(ch)
        i += 1
    if cur:
        out.append("".join(cur).strip())
    return out

def tok_ref_id(tok: str) -> Optional[int]:
    t = tok.strip()
    if t.startswith("#"):
        try:
            return int(t[1:])
        except Exception:
            return None
    return None

def tok_str(tok: str) -> str:
    t = tok.strip()
    if t == "$" or t == "*":
        return ""
    if len(t) >= 2 and t[0] == "'" and t[-1] == "'":
        # STEP string escaping: '' inside strings
        inner = t[1:-1].replace("''", "'")
        return inner
    return ""
