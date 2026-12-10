"""Translate rendered documentation locally, without sending it to a translation API.

The French guide is canonical. Translate prose only; preserve HTML structure,
links, code blocks, call trees, and Graphviz assets. Cache text translations.
"""
from pathlib import Path
import json
import re
from importlib.metadata import version

from bs4 import BeautifulSoup, NavigableString, Comment
from mkdocs.plugins import event_priority

HERE = Path(__file__).resolve().parent
CACHE = HERE / ".translation-cache.json"
CACHE_VERSION = "v1-argos-" + version("argostranslate")
translations = {}
translator = None

# Protect C identifiers, constants, paths, URLs and numerical literals.
PROTECTED = re.compile(
    r"https?://[^\s<>]+"
    r"|(?:[A-Za-z0-9_.-]+/)+[A-Za-z0-9_.*-]+"
    r"|\b[A-Za-z_][A-Za-z0-9_]*\.(?:c|h|asm|dll|sys|md|exe|dot|svg)\b"
    r"|\b0[xX][0-9A-Fa-f]+\b"
    r"|\b[0-9A-Fa-f]{8,16}\b"
    r"|\b(?:[A-Z][A-Z0-9_]{1,}|[A-Za-z_][A-Za-z0-9]*_[A-Za-z0-9_*]+)\b"
    r"|\b[A-Za-z]+[A-Z][A-Za-z0-9_]*\b"
)
SKIP_TAGS = {"pre", "code", "script", "style", "svg", "kbd", "samp"}
FIXED = {
    "Explorer les chapitres": "Explore the chapters",
    "Ouvrir le SVG": "Open the SVG",
    "Télécharger le DOT": "Download the DOT",
    "Périmètre et méthode": "Scope and methodology",
    "Architecture d'OpenSolaris — guide de lecture du noyau SunOS":
        "OpenSolaris architecture — SunOS kernel reading guide",
}


def on_config(config):
    global translations
    if CACHE.exists():
        try:
            stored = json.loads(CACHE.read_text(encoding="utf-8"))
            if stored.get("version") == CACHE_VERSION:
                translations = stored.get("entries", {})
        except (ValueError, OSError):
            translations = {}
    return config


def get_translator():
    global translator
    if translator is None:
        from argostranslate import package, translate
        installed = package.get_installed_packages()
        if not any(p.from_code == "fr" and p.to_code == "en" for p in installed):
            package.update_package_index()
            model = next(
                p for p in package.get_available_packages()
                if p.from_code == "fr" and p.to_code == "en"
            )
            package.install_from_path(model.download())
        translator = lambda s: translate.translate(s, "fr", "en")
    return translator


def translate_plain(text):
    if not re.search(r"[A-Za-zÀ-ÿ]{2}", text):
        return text
    if text in FIXED:
        return FIXED[text]
    if text not in translations:
        # Keep a complete sentence when the model preserves all placeholders.
        protected = []
        def substitute(match):
            protected.append(match.group())
            return f"ZXQ{len(protected)-1:04d}QXZ"

        masked = PROTECTED.sub(substitute, text)
        if not re.search(r"[A-Za-zÀ-ÿ]{2}", re.sub(r"ZXQ\d{4}QXZ", "", masked)):
            result = text
        elif not protected:
            result = get_translator()(text)
        else:
            result = get_translator()(masked)
            expected = [f"ZXQ{i:04d}QXZ" for i in range(len(protected))]
            if sorted(re.findall(r"ZXQ\d{4}QXZ", result)) == expected:
                for token, original in zip(expected, protected):
                    result = result.replace(token, original)
            else:
                # The model changed a placeholder. Fall back to translating
                # surrounding prose independently; never lose a C identifier.
                pieces = []
                pos = 0
                for match in PROTECTED.finditer(text):
                    pieces.append(translate_fragment(text[pos:match.start()]))
                    pieces.append(match.group())
                    pos = match.end()
                pieces.append(translate_fragment(text[pos:]))
                result = "".join(pieces)
        translations[text] = result.strip() or text
    return translations[text]


def translate_fragment(text):
    if not text.strip():
        return text
    lead = text[:len(text) - len(text.lstrip())]
    trail = text[len(text.rstrip()):]
    return lead + translate_plain(text.strip()) + trail


@event_priority(50)
def on_page_content(html, page, config, files):
    soup = BeautifulSoup(html, "html.parser")
    for node in list(soup.find_all(string=True)):
        if isinstance(node, Comment) or any(
            parent.name in SKIP_TAGS for parent in node.parents
        ):
            continue
        if not node.strip():
            continue
        translated = translate_fragment(str(node))
        if translated != str(node):
            node.replace_with(NavigableString(translated))
    # Keep a visible quality note and a stable link to the original page.
    note = soup.new_tag("p", attrs={"class": "translation-note"})
    note.append("English machine translation — the French source is authoritative. Code, call trees and Graphviz diagrams are preserved. ")
    original = soup.new_tag("a", href="https://gcourchinoux.github.io/opensolaris/" + page.url)
    original.string = "Read in French."
    note.append(original)
    first_heading = soup.find("h1")
    if first_heading:
        first_heading.insert_after(note)
    else:
        soup.insert(0, note)
    return str(soup)


@event_priority(50)
def on_page_context(context, page, config, nav):
    # The HTML headings retain their original IDs. Translate TOC labels only.
    def walk(items):
        for item in items:
            item.title = translate_fragment(item.title)
            walk(item.children)
    walk(page.toc.items)
    return context


def on_post_build(config):
    tmp = CACHE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"version": CACHE_VERSION, "entries": translations},
                              ensure_ascii=False), encoding="utf-8")
    tmp.replace(CACHE)
