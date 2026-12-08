"""Statement normalization for Markdown + sanitized HTML package content.

PigeonOJ stores statement fields as Markdown (docs/contracts.md §7.1). External
packages also contain HTML and LaTeX; this module converts them to a safe
Markdown + HTML subset. Sanitization happens on import and again in the
frontend with DOMPurify.
"""
from __future__ import annotations

import html as html_lib
import re
from dataclasses import dataclass

import nh3

# Tags accepted from imported statements and emitted by our converters.
STATEMENT_ALLOWED_TAGS = {
    "a", "b", "blockquote", "br", "caption", "code", "col", "colgroup",
    "dd", "del", "div", "dl", "dt", "em", "h1", "h2", "h3", "h4", "h5",
    "h6", "hr", "i", "img", "li", "ol", "p", "pre", "s", "span", "strong",
    "sub", "sup", "table", "tbody", "td", "tfoot", "th", "thead", "tr", "u",
    "ul",
}
STATEMENT_ALLOWED_ATTRS = {
    "*": {"class"},
    "a": {"href", "title"},
    "img": {"src", "alt", "title", "width", "height"},
    "td": {"colspan", "rowspan"},
    "th": {"colspan", "rowspan"},
    "ol": {"start"},
}
# These tags remove their content entirely (not just the tag).
STATEMENT_DROP_CONTENT_TAGS = {
    "script", "style", "iframe", "object", "embed", "form", "input",
    "button", "select", "textarea", "base", "meta", "link", "template",
    "svg", "math",
}

_IMAGE_MD_RE = re.compile(r"!\[[^\]]*\]\(\s*([^)\s\"']+)")
_IMAGE_HTML_RE = re.compile(r"<img\b[^>]*\bsrc\s*=\s*[\"']([^\"']+)[\"']", re.IGNORECASE)


def sanitize_html(value: str | None) -> str:
    """Allowlist-sanitize an HTML fragment; returns an empty string for falsy input."""
    if not value:
        return ""
    return nh3.clean(
        value,
        tags=STATEMENT_ALLOWED_TAGS,
        attributes=STATEMENT_ALLOWED_ATTRS,
        clean_content_tags=STATEMENT_DROP_CONTENT_TAGS,
        url_schemes={"http", "https", "mailto"},
        link_rel="noopener noreferrer nofollow",
    ).strip()


# ---------- HTML -> Markdown (used for plain-text fallbacks / exports) ----------

_BLOCK_TAGS = {
    "p", "div", "section", "article", "header", "footer", "blockquote",
    "pre", "table", "ul", "ol", "li", "h1", "h2", "h3", "h4", "h5", "h6",
}


def html_to_markdown(value: str | None) -> str:
    """Conservative HTML -> Markdown conversion for packages without structured JSON.

    The converter deliberately keeps unknown markup as text rather than risking
    data loss. Tables are preserved as HTML because Markdown tables are lossy.
    """
    if not value:
        return ""
    from html.parser import HTMLParser

    class _Converter(HTMLParser):
        def __init__(self) -> None:
            super().__init__(convert_charrefs=True)
            self.parts: list[str] = []
            self._list_stack: list[str] = []
            self._in_pre = False
            self._table_depth = 0

        def handle_starttag(self, tag: str, attrs) -> None:
            attrs_dict = dict(attrs)
            if tag == "br":
                self.parts.append("\n")
            elif tag in {"strong", "b"}:
                self.parts.append("**")
            elif tag in {"em", "i"}:
                self.parts.append("*")
            elif tag == "code" and not self._in_pre:
                self.parts.append("`")
            elif tag == "pre":
                self._in_pre = True
                self.parts.append("\n```\n")
            elif tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
                self.parts.append("\n" + "#" * int(tag[1]) + " ")
            elif tag == "li":
                indent = "  " * max(0, len(self._list_stack) - 1)
                marker = "- " if not self._list_stack or self._list_stack[-1] == "ul" else "1. "
                self.parts.append(f"\n{indent}{marker}")
            elif tag in {"ul", "ol"}:
                self._list_stack.append(tag)
            elif tag == "table":
                self._table_depth += 1
                self.parts.append("\n<table>")
            elif self._table_depth:
                self.parts.append(f"<{tag}>")
            elif tag == "a":
                href = attrs_dict.get("href", "")
                if href:
                    self.parts.append("[")
            elif tag == "img":
                src = attrs_dict.get("src", "")
                alt = attrs_dict.get("alt", "")
                if src:
                    self.parts.append(f"![{alt}]({src})")
            elif tag in {"blockquote"}:
                self.parts.append("\n> ")

        def handle_endtag(self, tag: str) -> None:
            if tag in {"strong", "b"}:
                self.parts.append("**")
            elif tag in {"em", "i"}:
                self.parts.append("*")
            elif tag == "code" and not self._in_pre:
                self.parts.append("`")
            elif tag == "pre":
                self.parts.append("\n```\n")
                self._in_pre = False
            elif tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
                self.parts.append("\n")
            elif tag in {"ul", "ol"} and self._list_stack:
                self._list_stack.pop()
            elif tag == "table":
                self._table_depth = max(0, self._table_depth - 1)
                self.parts.append("</table>\n")
            elif self._table_depth:
                self.parts.append(f"</{tag}>")
            elif tag in _BLOCK_TAGS:
                self.parts.append("\n")

        def handle_data(self, data: str) -> None:
            self.parts.append(data)

    parser = _Converter()
    parser.feed(value)
    parser.close()
    text = "".join(parser.parts)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    return text.strip()


# ---------- LaTeX -> Markdown ----------

_LATEX_INLINE = (
    (re.compile(r"\\textbf\{([^{}]*)\}"), r"**\1**"),
    (re.compile(r"\\textit\{([^{}]*)\}"), r"*\1*"),
    (re.compile(r"\\emph\{([^{}]*)\}"), r"*\1*"),
    (re.compile(r"\\texttt\{([^{}]*)\}"), r"`\1`"),
    (re.compile(r"\\underline\{([^{}]*)\}"), r"<u>\1</u>"),
    (re.compile(r"\\href\{([^{}]*)\}\{([^{}]*)\}"), r"[\2](\1)"),
    (re.compile(r"\\url\{([^{}]*)\}"), r"<\1>"),
    (re.compile(r"\\includegraphics(?:\[[^\]]*\])?\{([^{}]*)\}"), r"![](\1)"),
)


def latex_to_markdown(tex: str | None, *, default_title: str = "") -> tuple[str, str]:
    """Best-effort LaTeX conversion. Returns (markdown, extracted problem name)."""
    if not tex:
        return "", default_title
    text = tex.replace("\r\n", "\n").replace("\r", "\n")
    title = default_title
    match = re.search(r"\\problemname\{([^{}]*)\}", text)
    if match:
        title = match.group(1).strip() or title
    plain = re.search(r"%%\s*plainproblemname:\s*(.+)", text)
    if plain:
        title = plain.group(1).strip() or title

    body = text
    doc = re.search(r"\\begin\{document\}(.*?)\\end\{document\}", text, re.S)
    if doc:
        body = doc.group(1)
    body = re.sub(r"(?m)^\s*%.*$", "", body)

    # Drop sample environments: samples are imported from data/, not statement.
    body = re.sub(r"\\begin\{sample\}.*?\\end\{sample\}", "", body, flags=re.S)
    body = re.sub(r"\\begin\{(?:verbatim|lstlisting)\}(.*?)\\end\{(?:verbatim|lstlisting)\}",
                  lambda m: f"\n```\n{m.group(1).strip()}\n```\n", body, flags=re.S)

    def _env(match: re.Match[str]) -> str:
        env, content = match.group(1), match.group(2)
        lines = [line.strip() for line in content.splitlines() if line.strip()]
        if env == "itemize":
            return "\n" + "\n".join(f"- {line}" for line in lines) + "\n"
        if env == "enumerate":
            return "\n" + "\n".join(f"1. {line}" for line in lines) + "\n"
        return "\n" + content.strip() + "\n"

    body = re.sub(r"\\begin\{(itemize|enumerate|description|center)\}(.*?)\\end\{\1\}",
                  _env, body, flags=re.S)
    body = re.sub(r"\\(?:section|subsection|subsubsection)\*?\{([^{}]*)\}",
                  lambda m: "\n" + "#" * (2 if m.group(0).startswith("\\section") else 3)
                  + " " + m.group(1) + "\n", body)
    for pattern, replacement in _LATEX_INLINE:
        body = pattern.sub(replacement, body)
    # Remaining environments are kept as their content.
    body = re.sub(r"\\begin\{[^{}]+\}", "", body)
    body = re.sub(r"\\end\{[^{}]+\}", "", body)
    # Common LaTeX escapes.
    for src, dst in (("\\%", "%"), ("\\_", "_"), ("\\&", "&"), ("\\#", "#"),
                     ("\\{", "{"), ("\\}", "}"), ("~", " ")):
        body = body.replace(src, dst)
    # Unknown commands: keep their braced argument text, drop the command.
    body = re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?", "", body)
    body = re.sub(r"\n{3,}", "\n\n", body)
    return body.strip(), title


# ---------- Section splitting ----------

@dataclass
class StatementSections:
    description: str
    input_description: str
    output_description: str
    note: str


_INPUT_HEADINGS = {"input", "input format", "输入", "输入格式", "input description"}
_OUTPUT_HEADINGS = {"output", "output format", "输出", "输出格式", "output description"}
_NOTE_HEADINGS = {
    "note", "notes", "explanation", "example", "examples", "hint", "hints",
    "说明", "提示", "样例解释", "constraints", "限制",
}


def split_statement_sections(markdown: str, *, title: str = "") -> StatementSections:
    """Split a free-form statement into description/input/output/note by headings."""
    text = (markdown or "").strip()
    if not text:
        return StatementSections("", "", "", "")
    if title:
        text = re.sub(rf"^\s*#\s*{re.escape(title)}\s*\n", "", text, count=1)
    headings = list(re.finditer(r"(?m)^(#{1,6})[ \t]+(.+?)[ \t]*$", text))
    if not headings:
        return StatementSections(text, "", "", "")

    segments: list[tuple[str, str]] = []
    for index, heading in enumerate(headings):
        start = heading.end()
        end = headings[index + 1].start() if index + 1 < len(headings) else len(text)
        segments.append((heading.group(2).strip().lower(), text[start:end].strip()))
    before = text[:headings[0].start()].strip()

    description_parts: list[str] = []
    input_parts: list[str] = []
    output_parts: list[str] = []
    note_parts: list[str] = []
    if before:
        description_parts.append(before)
    for name, content in segments:
        if not content:
            continue
        if name in _INPUT_HEADINGS:
            input_parts.append(content)
        elif name in _OUTPUT_HEADINGS:
            output_parts.append(content)
        elif name in _NOTE_HEADINGS:
            note_parts.append(content)
        else:
            description_parts.append(f"## {name}\n\n{content}")
    return StatementSections(
        description="\n\n".join(description_parts).strip(),
        input_description="\n\n".join(input_parts).strip(),
        output_description="\n\n".join(output_parts).strip(),
        note="\n\n".join(note_parts).strip(),
    )


# ---------- Images ----------

def collect_image_refs(text: str | None) -> list[str]:
    """Return unique image references from Markdown and HTML image syntax."""
    if not text:
        return []
    refs = [m.group(1) for m in _IMAGE_MD_RE.finditer(text)]
    refs += [m.group(1) for m in _IMAGE_HTML_RE.finditer(text)]
    out: list[str] = []
    for ref in refs:
        ref = html_lib.unescape(ref.strip())
        if ref and ref not in out:
            out.append(ref)
    return out


def replace_image_refs(text: str | None, mapping: dict[str, str]) -> str:
    """Replace exact image references in both Markdown and HTML syntax."""
    if not text or not mapping:
        return text or ""
    result = text
    for old, new in sorted(mapping.items(), key=lambda item: len(item[0]), reverse=True):
        result = result.replace(old, new)
    return result


# ---------- Markdown -> HTML / LaTeX for exporters ----------

def markdown_to_html(markdown: str) -> str:
    """Very small Markdown->HTML converter for generated Polygon statements.

    HTML fragments already present are preserved; the result is intended for
    Polygon package compatibility, not for rendering user input.
    """
    lines = (markdown or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out: list[str] = []
    in_code = False
    list_kind: str | None = None
    paragraph: list[str] = []

    def flush_paragraph() -> None:
        if paragraph:
            out.append("<p>" + "\n".join(paragraph) + "</p>")
            paragraph.clear()

    def close_list() -> None:
        nonlocal list_kind
        if list_kind:
            out.append(f"</{list_kind}>")
            list_kind = None

    for line in lines:
        if line.strip().startswith("```"):
            flush_paragraph()
            close_list()
            if in_code:
                out.append("</code></pre>")
                in_code = False
            else:
                out.append("<pre><code>")
                in_code = True
            continue
        if in_code:
            out.append(html_lib.escape(line))
            continue
        heading = re.match(r"^(#{1,6})\s+(.*)$", line)
        if heading:
            flush_paragraph()
            close_list()
            level = len(heading.group(1))
            out.append(f"<h{level}>{heading.group(2)}</h{level}>")
            continue
        bullet = re.match(r"^\s*[-*]\s+(.*)$", line)
        numbered = re.match(r"^\s*\d+\.\s+(.*)$", line)
        if bullet or numbered:
            flush_paragraph()
            kind = "ul" if bullet else "ol"
            if list_kind != kind:
                close_list()
                out.append(f"<{kind}>")
                list_kind = kind
            out.append(f"<li>{bullet.group(1) if bullet else numbered.group(1)}</li>")
            continue
        if not line.strip():
            flush_paragraph()
            close_list()
            continue
        paragraph.append(line)
    flush_paragraph()
    close_list()
    if in_code:
        out.append("</code></pre>")
    return "\n".join(out)


def markdown_to_latex(markdown: str) -> str:
    """Best-effort Markdown->LaTeX conversion for legacy-icpc statements."""
    text = markdown or ""
    text = re.sub(r"^###\s+(.*)$", r"\\subsection*{\1}", text, flags=re.M)
    text = re.sub(r"^##\s+(.*)$", r"\\section*{\1}", text, flags=re.M)
    text = re.sub(r"^#\s+(.*)$", r"\\section*{\1}", text, flags=re.M)
    text = re.sub(r"\*\*(.+?)\*\*", r"\\textbf{\1}", text)
    text = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"\\emph{\1}", text)
    text = re.sub(r"`([^`]+)`", r"\\texttt{\1}", text)
    text = re.sub(r"!\[[^\]]*\]\(([^)]+)\)", r"\\includegraphics{\1}", text)
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\\href{\2}{\1}", text)
    text = text.replace("%", "\\%").replace("_", "\\_").replace("&", "\\&")
    text = text.replace("#", "\\#")
    return (
        "\\documentclass{article}\n"
        "\\usepackage[utf8]{inputenc}\n"
        "\\usepackage{graphicx}\n"
        "\\usepackage{amsmath}\n"
        "\\begin{document}\n"
        f"{text}\n"
        "\\end{document}\n"
    )
