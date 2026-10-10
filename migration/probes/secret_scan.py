import re
import pathlib

patterns = [
    re.compile(r"(?i)(api[_-]?key|secret|private[_-]?key|password|token)\s*[:=]\s*['\"]([^'\"]+)['\"]"),
    re.compile(r"0x[a-fA-F0-9]{64}"),
    re.compile(r"\b[1-9A-HJ-NP-Za-km-z]{87,88}\b"),
]

findings = []
for p in sorted(pathlib.Path(".").rglob("*")):
    if any(x in p.parts for x in (".venv", ".mypy_cache", ".git", ".pytest_cache", ".ruff_cache", "migration/probes")):
        continue
    if not p.is_file():
        continue
    try:
        content = p.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        continue
    for line_no, line in enumerate(content.splitlines(), start=1):
        for pat in patterns:
            m = pat.search(line)
            if m:
                val = m.group(0)
                if any(x in val.lower() for x in ("${", "example", "redacted", "test", "fake", "supersecret", "mock", "none", "true", "false", "bearer")):
                    continue
                findings.append((str(p), line_no, m.group(1) if m.groups() else "hex/base58"))

print(f"Total potential secret findings: {len(findings)}")
for f, l, kind in findings[:50]:
    print(f"{f}:{l} -> {kind}")
