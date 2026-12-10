# OpenSolaris — SunOS / OS/Networking source code

Archive historique des sources OpenSolaris, avec un guide de lecture du noyau en français.

## Documentation de l'architecture

- [Architecture d'OpenSolaris — guide de lecture du noyau SunOS](OPENSOLARIS_ARCHITECTURE.md) : 21 chapitres, 32 graphes Graphviz DOT, arborescences d'appels, structures C, liens aux sources, événements, invariants et exercices.
- [Site de documentation MkDocs](site/README.md) : navigation, recherche, thème clair/sombre et version anglaise automatique.
- [GitHub Pages](https://gcourchinoux.github.io/opensolaris/) : accessible après activation et déploiement du workflow.

Le format reprend celui du [Windows Research Kernel](https://github.com/gcourchinoux/Windows-Research-Kernel-WRK-/blob/master/WINDOWS_NT_ARCHITECTURE.md), mais les mécanismes sont ceux de ce dépôt, et non de Windows NT. Le guide privilégie le code commun et i86pc/amd64. Il s'agit d'une lecture statique représentative, non d'une preuve de compilation ou de couverture exhaustive.

## Lecture ciblée : réseau et pilotes x86

- [Pile réseau : sockets, TCP/IP, MAC, pilotes Intel e1000g / igb / ixgbe](OPENSOLARIS_ARCHITECTURE.md#17-network).
- [Inventaire des sources pilotes x86 : PCI, ACPI, DMA, stockage, USB, graphique, réseau](OPENSOLARIS_ARCHITECTURE.md#12-driver-models).

## Organisation des sources

| Répertoire | Contenu |
|---|---|
| [usr/src/uts/common](usr/src/uts/common) | Noyau indépendant de la plateforme : VM, VFS, dispatcher, sécurité, réseau, pilotes |
| [usr/src/uts/i86pc](usr/src/uts/i86pc) | Plateforme x86 PC |
| [usr/src/uts/intel](usr/src/uts/intel) | Code Intel commun |
| [usr/src/uts/sparc](usr/src/uts/sparc) | Architecture SPARC |
| [usr/src/uts/i86xpv](usr/src/uts/i86xpv) | Plateforme Xen |
| [usr/src/cmd](usr/src/cmd) | Commandes utilisateur |
| [usr/src/lib](usr/src/lib) | Bibliothèques |
| [usr/src/grub](usr/src/grub) | Sources du chargeur GRUB |
| [usr/src/tools](usr/src/tools) | Outils de construction |

## Construction et licence

Consulter [uts/README](usr/src/uts/README), [Makefile.master](usr/src/Makefile.master) et les Makefile propres aux plateformes pour l'environnement de construction historique. Un build moderne non adapté n'est pas garanti ; aucun build du noyau n'a été exécuté pour ce guide.

Respecter les conditions de [OPENSOLARIS.LICENSE](usr/src/OPENSOLARIS.LICENSE) et [README.license-files](usr/src/README.license-files), ainsi que les notices propres à chaque fichier. Le code source original reste inchangé.

## Générer la documentation

Depuis la racine, avec Python et Graphviz installés :

```bash
python -m pip install -r site/requirements.txt
python site/prepare.py
python -m mkdocs serve --config-file site/mkdocs.yml
```

Pour l'anglais et la publication : [site/README.md](site/README.md).
