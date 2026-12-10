"""Generate the MkDocs pages and SVG diagrams from the canonical OpenSolaris guide."""
from pathlib import Path
import re
import shutil
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SOURCE = ROOT / "OPENSOLARIS_ARCHITECTURE.md"
DOCS = HERE / "generated" / "docs"
REPO = "https://github.com/gcourchinoux/opensolaris/"
ANCHOR = re.compile(r'^<a id="([a-z0-9-]+)"></a>\s*\n\s*## ([^\n]+)\n', re.M)
DOT = re.compile(r'^\x60\x60\x60dot\s*\n(.*?)\n\x60\x60\x60\s*$', re.M | re.S)
EXPECTED = (
    "01-object-manager", "02-boot", "03-memory", "04-scheduler",
    "05-syscall", "06-security", "07-driver-management", "08-io",
    "09-cache", "10-mutex", "11-interruptions", "12-driver-models",
    "13-events", "16-hal", "17-network", "18-storage", "19-smp", "20-memory-map", "21-mais-si-gaspard", "14-transversal", "15-outils",
)


def github_links(markdown: str) -> str:
    # Only rewrite source links, not code identifiers or external URLs.
    return re.sub(
        r'\]\((README\.md|usr/src/[^)\s]+)\)',
        lambda m: "](" + REPO + ("tree/" if (ROOT / m.group(1)).is_dir() else "blob/") + "master/" + m.group(1) + ")",
        markdown,
    )


def main() -> None:
    if shutil.which("dot") is None:
        raise SystemExit("Graphviz introuvable : installer Graphviz et ajouter dot au PATH.")
    source = SOURCE.read_text(encoding="utf-8")
    headings = list(ANCHOR.finditer(source))
    slugs = tuple(m.group(1) for m in headings)
    if slugs != EXPECTED:
        raise SystemExit(f"Sommaire inattendu : {slugs!r}. Mettre à jour prepare.py et mkdocs.yml.")
    chapters = DOCS / "chapters"
    graphs = DOCS / "assets" / "graphs"
    styles = DOCS / "assets" / "stylesheets"
    for directory in (chapters, graphs, styles):
        directory.mkdir(parents=True, exist_ok=True)
    # Clean only files managed by this generator.
    for pattern, directory in (("*.md", chapters), ("*.dot", graphs), ("*.svg", graphs)):
        for path in directory.glob(pattern):
            path.unlink()
    shutil.copyfile(HERE / "extra.css", styles / "extra.css")

    intro = source[:headings[0].start()].split("## Sommaire", 1)[0].strip()
    intro = github_links(intro)
    intro += "\n\n## Explorer les chapitres\n\n"
    intro += "\n".join(f"- [{m.group(2)}](chapters/{m.group(1)}.md)" for m in headings)
    intro += "\n\nLes graphes SVG sont générés avec Graphviz à chaque build. Cliquez sur un graphe pour l'ouvrir en taille originale, ou téléchargez sa source DOT.\n"
    (DOCS / "index.md").write_text(intro + "\n", encoding="utf-8")

    count = 0
    for i, match in enumerate(headings):
        slug, title = match.groups()
        end = headings[i + 1].start() if i + 1 < len(headings) else len(source)
        body = github_links(source[match.end():end].strip())

        def render(block: re.Match) -> str:
            nonlocal count
            code = block.group(1)
            name_match = re.search(r'^digraph\s+([A-Za-z_][A-Za-z0-9_]*)\s*\{', code, re.M)
            if name_match is None:
                raise ValueError(f"Graphe DOT sans identifiant valide : {slug}")
            name = name_match.group(1)
            dot_path = graphs / f"{name}.dot"
            svg_path = graphs / f"{name}.svg"
            if dot_path.exists():
                raise ValueError(f"Graphe DOT dupliqué : {name}")
            dot_path.write_text(code + "\n", encoding="utf-8")
            subprocess.run(["dot", "-Tsvg", str(dot_path), "-o", str(svg_path)], check=True)
            count += 1
            rel = f"../assets/graphs/{name}"
            return (
                f'<figure class="graphviz-figure" markdown>\n\n'
                f'[![Graphe Graphviz : {slug}]({rel}.svg)]({rel}.svg)\n\n'
                f'</figure>\n\n'
                f'[Ouvrir le SVG]({rel}.svg) · [Télécharger le DOT]({rel}.dot)\n\n'
                f"\x60\x60\x60dot\n{code}\n\x60\x60\x60\n"
            )

        body = DOT.sub(render, body)
        (chapters / f"{slug}.md").write_text(f"# {title}\n\n{body}\n", encoding="utf-8")

    if count != 32:
        raise SystemExit(f"32 graphes attendus, {count} générés.")
    print(f"{len(headings)} chapitres et {count} graphes SVG générés.")


if __name__ == "__main__":
    main()
