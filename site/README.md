# Site de documentation — OpenSolaris Internals

Ce projet utilise **MkDocs Material** (français et anglais, thème clair/sombre, recherche, navigation par composant). Le fichier canonique est [OPENSOLARIS_ARCHITECTURE.md](../OPENSOLARIS_ARCHITECTURE.md), à la racine du dépôt. Le script prepare.py le découpe en chapitres, convertit les liens de sources en liens GitHub et génère les 32 graphes SVG avec Graphviz. Aucun code C du noyau n'est copié dans le site publié.

## Version anglaise

La version française reste la référence. La version anglaise utilise Argos Translate (modèle français → anglais exécuté localement sur le runner, sans API de traduction) et une configuration MkDocs distincte. Les liens, blocs de code, arborescences et SVG sont préservés ; leurs annotations peuvent rester en français. La traduction automatique doit être relue pour la terminologie noyau. Le premier build nécessite de télécharger le modèle ; les traductions sont ensuite mises en cache. Les deux langues sont publiées ensemble et le sélecteur Material permet de passer de l'une à l'autre.

Pour générer l'anglais localement après prepare.py :

```bash
python -m pip install -r requirements-en.txt
python -m mkdocs build --strict --config-file mkdocs.en.yml
```

Le résultat anglais est dans build-en/. GitHub Actions le copie dans build/en/. Le pied de page des deux versions référence https://courchinoux.org.

## Publication GitHub Pages

1. Dans le dépôt GitHub, ouvrir **Settings → Pages**.
2. Dans **Build and deployment → Source**, sélectionner **GitHub Actions**.
3. Dans **Actions → Deploy OpenSolaris documentation**, cliquer **Run workflow**, sur master.
4. Quand le déploiement est vert, ouvrir https://gcourchinoux.github.io/opensolaris/

Le workflow construit et déploie le site lors des modifications du guide, du dossier site/ ou du workflow. GitHub Pages doit être activé par un administrateur. Le site est public ; il ne publie que les fichiers générés de documentation.

## Développement local

Prérequis : Python 3.11+, Graphviz (dot disponible dans PATH). Depuis la racine du dépôt :

```bash
cd site
python -m venv .venv
# Linux/macOS :
source .venv/bin/activate
# Windows PowerShell, à la place :
# .\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python prepare.py
python -m mkdocs serve
```

Ouvrir http://127.0.0.1:8000/. Pour produire le HTML statique :

```bash
python prepare.py
python -m mkdocs build --strict
```

Les pages Markdown et les SVG intermédiaires se trouvent dans generated/docs/ ; le site HTML final dans build/. Ces dossiers sont ignorés par Git. Après une modification du guide canonique, relancer prepare.py ; MkDocs surveille ensuite les pages générées. Si le nombre de chapitres ou graphes change, ajuster EXPECTED, le compteur de graphes et la navigation dans mkdocs.yml.

## Installation de Graphviz

- Ubuntu/Debian : sudo apt install graphviz
- macOS : brew install graphviz
- Windows : installer Graphviz (https://graphviz.org/download/) et ajouter son dossier bin au PATH.

Vérifier avec dot -V.
