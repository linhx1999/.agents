"""Read-only checks for one group of UTF-8 TeX and BibTeX sources."""

import argparse
import re
from pathlib import Path

# Match escaped characters before comments, including pairs of backslashes.
SKIP = re.compile(
    r"\\begin\{(verbatim\*?|lstlisting|minted|comment)\}.*?\\end\{\1\}"
    r"|\\verb\*?(?P<sep>[^\w\s]).*?(?P=sep)|\\[%\\]|%[^\n]*",
    re.DOTALL,
)
MULTI_REFS = {"cref", "Cref", "cpageref", "Cpageref", "labelcref", "labelcpageref"}
RANGE_CMDS = {
    "crefrange", "Crefrange", "cpagerefrange", "Cpagerefrange",
    "vrefrange", "Vrefrange", "vpagerefrange",
}
MULTICITE_CMDS = {
    "cites", "Cites", "parencites", "Parencites", "textcites", "Textcites",
    "autocites", "Autocites", "footcites", "Footcites",
    "smartcites", "Smartcites", "supercites",
}
SINGLE_REF_CMDS = {
    "ref", "Ref", "eqref", "refeq", "pageref", "autoref", "Autoref",
    "nameref", "Nameref", "subref", "vref", "Vref", "vpageref",
    "namecref", "nameCref", "namecrefs", "nameCrefs", "lcnamecref", "lcnamecrefs",
}
SINGLE_CITE_CMDS = {
    "cite", "Cite", "citet", "Citet", "citep", "Citep",
    "citealp", "Citealp", "citealt", "Citealt",
    "citeauthor", "Citeauthor", "citeyear", "Citeyear",
    "citeyearpar", "Citeyearpar", "citenum", "nocite",
    "parencite", "Parencite", "textcite", "Textcite",
    "autocite", "Autocite", "footcite", "Footcite",
    "smartcite", "Smartcite", "supercite",
}
ALL_CMDS = "|".join(sorted(
    {"label", "bibitem"} | RANGE_CMDS | MULTICITE_CMDS
    | MULTI_REFS | SINGLE_REF_CMDS | SINGLE_CITE_CMDS,
    key=len, reverse=True,
))
CMD = re.compile(rf"\\(?P<cmd>{ALL_CMDS})(?![a-zA-Z])\*?")
ENTRY = re.compile(r"^\s*@(?!comment\b|string\b|preamble\b)\w+\s*[{(]\s*([^,\s]+)\s*,",
                   re.MULTILINE | re.IGNORECASE)
MARKER = re.compile(
    r"(?P<q>\?\?+)"
    r"|[\[\【<]\s*(?:(?P<en>TODO|CITE|FIXME|TBD)\b|(?P<zh>待(?:作者)?(?:确认|核实|补充|补齐|查证|填写)))[^\[\]\【\】<>\n]*[\]\】>]?"
    r"|(?<![a-zA-Z\\])(?P<bare_en>TODO|CITE)(?![a-zA-Z])"
    r"|(?P<bare_zh>待作者(?:确认|核实|补充|补齐|查证|填写))"
)
IDENTITY = re.compile(
    r"\\(?:author|thanks|affiliation|institute|acknowledg(?:e)?ments?)\b"
    r"|\\begin\s*\{\s*acks\s*\}"
    r"|\\(?:section|chapter)\*?\s*\{\s*(?:acknowledg(?:e)?ments?|致谢)\s*\}"
    r"|(?<![\w.-])(?:www\.)?(?:github\.com|huggingface\.co)/[^\s{}?#]+", re.I,
)
LAYOUT = re.compile(
    r"\\(?:[vh]space\*?\s*\{\s*-(?:[^{}\n]*\})?|(?:vskip|hskip)\s*-|baselinestretch\b)"
    r"|\\linespread\s*\{\s*0?\.\d+\s*\}"
    r"|\\(?:setlength|addtolength)\s*\{\s*\\(?:textwidth|textheight|"
    r"oddsidemargin|evensidemargin|baselineskip|textfloatsep|floatsep|"
    r"intextsep|abovecaptionskip|belowcaptionskip)\s*\}"
)


def skip_ws(raw, text, i):
    """Skip whitespace and masked comments; stop at a genuinely blank line (\\par)."""
    n = len(text)
    while i < n and text[i] in " \t\r\n":
        if text[i] != "\n":
            i += 1
            continue
        line_start = i + 1
        j = line_start
        while j < n and text[j] in " \t\r":
            j += 1
        if j < n and text[j] == "\n" and not raw[line_start:j].strip(" \t\r"):
            return i
        i = j
    return i


def read_group(text, i, open_ch, close_ch):
    """Read a balanced delimiter group, skipping nested brace groups inside [] or ()."""
    if i >= len(text) or text[i] != open_ch:
        return None
    depth = 0
    j = i
    while j < len(text):
        ch = text[j]
        if ch == "\\":
            j += 2
            continue
        if ch == "{" and open_ch != "{":
            inner = read_group(text, j, "{", "}")
            if inner is None:
                return None
            j = inner[2]
            continue
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return (i + 1, j, j + 1)
        j += 1
    return None


def skip_opt(raw, text, i, open_ch="[", close_ch="]", limit=None):
    count = 0
    while limit is None or count < limit:
        grp = read_group(text, skip_ws(raw, text, i), open_ch, close_ch)
        if grp is None:
            break
        i = grp[2]
        count += 1
    return i


def sources(paths):
    """Each invocation has one shared label and citation namespace."""
    found = {}
    for path in paths:
        if path.is_dir():
            for file in sorted(path.rglob("*")):
                if any(p.startswith(".") for p in file.relative_to(path).parts):
                    continue
                if file.suffix.lower() in (".tex", ".bib") and file.is_file():
                    found.setdefault(file.resolve(), file)
        elif path.is_file() and path.suffix.lower() in (".tex", ".bib"):
            found.setdefault(path.resolve(), path)
        else:
            raise ValueError(f"Expected a directory, .tex or .bib file: {path}")
    if not any(p.suffix.lower() == ".tex" for p in found.values()):
        raise ValueError("No .tex files in the selected sources")
    return sorted(found.values())


def scan(files, anonymous=False, strict_layout=False):
    labels, bibliography, uses, findings = {}, set(), [], []

    for file in files:
        try:
            raw = file.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError as error:
            raise ValueError(f"{file}: {error}") from error
        if file.suffix.lower() == ".bib":
            bibliography.update(ENTRY.findall(raw))
            continue

        def report(offset, code, key=""):
            findings.append((file, raw.count("\n", 0, offset) + 1, code, key))

        comment_starts = {}
        possible_percents = set()

        def mask(match):
            start = match.start()
            if match[0].startswith("%"):
                comment_starts[match.end()] = start
                # A percent following a number may have truncated visible prose.
                if re.search(r"\d[ \t]*$", raw[raw.rfind("\n", 0, start) + 1:start]):
                    possible_percents.add(start)
            return re.sub(r"[^\n]", " ", match[0])

        def key_at(pos, value):
            # Keep offsets in the masked source. TeX discards a comment, its
            # newline and the indentation on the next line, even inside a key.
            trimmed = value.lstrip()
            lead = len(value) - len(trimmed) if trimmed else 0
            line = raw.count("\n", 0, pos + lead) + 1
            if "\n" not in value:
                return trimmed.rstrip(), line
            parts = []
            start = 0
            for newline in re.finditer(r"\n[ \t]*", raw[pos:pos + len(value)]):
                comment = comment_starts.get(pos + newline.start())
                if comment is not None:
                    parts.append(value[start:comment - pos])
                    start = newline.end()
                    possible_percents.discard(comment)
            parts.append(value[start:])
            return "".join(parts).strip(), line

        def add_comma_keys(start_pos, raw_keys, cmd, kind):
            pos = start_pos
            for item in raw_keys.split(","):
                key, item_line = key_at(pos, item)
                if not key:
                    findings.append((file, item_line, "empty-" + kind, f"\\{cmd}"))
                elif "\\" not in key and not (cmd == "nocite" and key == "*"):
                    uses.append((file, item_line, kind, key))
                pos += len(item) + 1

        def add_single_ref(start_pos, raw_val, cmd):
            key, ep_line = key_at(start_pos, raw_val)
            if not key:
                findings.append((file, ep_line, "empty-ref", f"\\{cmd}"))
            elif "\\" not in key:
                uses.append((file, ep_line, "ref", key))

        text = SKIP.sub(mask, raw)
        for hit in MARKER.finditer(text):
            tag = next(v for v in hit.groups() if v is not None)
            report(hit.start(), "placeholder", tag)
        for enabled, pattern, code in [(anonymous, IDENTITY, "check-anonymity"),
                                       (strict_layout, LAYOUT, "check-layout")]:
            if enabled:
                for hit in pattern.finditer(text):
                    report(hit.start(), code, " ".join(hit[0].split()))
        for hit in CMD.finditer(text):
            cmd = hit["cmd"]
            i = hit.end()
            if cmd in RANGE_CMDS:
                i = skip_opt(raw, text, i, "[", "]")
                first = read_group(text, skip_ws(raw, text, i), "{", "}")
                if first is None:
                    continue
                add_single_ref(first[0], text[first[0]:first[1]], cmd)
                second = read_group(text, skip_ws(raw, text, first[2]), "{", "}")
                if second is not None:
                    add_single_ref(second[0], text[second[0]:second[1]], cmd)
                continue
            if cmd in MULTICITE_CMDS:
                i = skip_opt(raw, text, i, "(", ")", limit=2)
                while True:
                    k = skip_opt(raw, text, i, "[", "]")
                    grp = read_group(text, skip_ws(raw, text, k), "{", "}")
                    if grp is None:
                        break
                    add_comma_keys(grp[0], text[grp[0]:grp[1]], cmd, "cite")
                    i = grp[2]
                continue
            i = skip_opt(raw, text, i, "[", "]")
            grp = read_group(text, skip_ws(raw, text, i), "{", "}")
            if grp is None:
                continue
            raw_val = text[grp[0]:grp[1]]
            if cmd in SINGLE_CITE_CMDS or cmd in MULTI_REFS:
                kind = "cite" if cmd in SINGLE_CITE_CMDS else "ref"
                add_comma_keys(grp[0], raw_val, cmd, kind)
                continue
            key, line = key_at(grp[0], raw_val)
            if not key:
                empty_kind = cmd if cmd in ("label", "bibitem") else "ref"
                findings.append((file, line, "empty-" + empty_kind, f"\\{cmd}"))
            elif "\\" in key:
                continue
            else:
                if cmd == "label":
                    if key in labels:
                        shown = re.split(r"[?#]", key, maxsplit=1)[0] if anonymous else key
                        findings.append((file, line, "duplicate-label",
                                         f"{shown} (first {labels[key]})"))
                    else:
                        labels[key] = f"{file}:{line}"
                elif cmd == "bibitem":
                    bibliography.add(key)
                else:
                    uses.append((file, line, "ref", key))
        for offset in possible_percents:
            report(offset, "possible-percent")

    for file, line, kind, key in uses:
        if key not in (bibliography if kind == "cite" else labels):
            shown = re.split(r"[?#]", key, maxsplit=1)[0] if anonymous else key
            findings.append((file, line, "missing-" + kind, shown))
    return sorted(findings)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="+", type=Path,
                        help="Directories (recursive) or explicit .tex and .bib files for one document")
    parser.add_argument("--anonymous", action="store_true", help="Flag potential identity leaks")
    parser.add_argument("--strict-layout", action="store_true", help="Flag spacing and layout overrides")
    args = parser.parse_args()
    try:
        files = sources(args.paths)
        findings = scan(files, args.anonymous, args.strict_layout)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    for file, line, code, key in findings:
        print(f"{file}:{line}: {code} {key}".rstrip())
    print(f"Scanned {len(files)} files, {len(findings)} findings to review.")
    return int(bool(findings))


if __name__ == "__main__":
    raise SystemExit(main())
