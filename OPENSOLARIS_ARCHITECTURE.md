# Architecture d'OpenSolaris — guide de lecture du noyau SunOS

> Guide en français pour étudier le code C et l'assembleur du noyau OpenSolaris, à partir de ce dépôt. Objectif : comprendre les problèmes de conception, les structures, les appels et les événements, puis naviguer de manière autonome dans les sources.

## Périmètre et méthode

Cette archive historique contient le code ON (OS/Networking) sous `usr/src`, dont le noyau `uts`, des bibliothèques, commandes, outils et composants de boot. Elle ne doit pas être assimilée à Oracle Solaris actuel ou à illumos actuel. La révision de référence est [80192cd](https://github.com/gcourchinoux/opensolaris/commit/80192cd83bf665e708269dae856f9145f7190f74). Le guide privilégie i86pc/amd64 et le code commun ; SPARC et Xen existent mais ne sont pas mélangés dans un parcours unique. Respecter les licences [OPENSOLARIS.LICENSE](usr/src/OPENSOLARIS.LICENSE) et [README.license-files](usr/src/README.license-files).

Organisation et format repris du [guide WRK](https://github.com/gcourchinoux/Windows-Research-Kernel-WRK-/blob/master/WINDOWS_NT_ARCHITECTURE.md). Les graphes sont des sous-graphes sélectionnés ; les arêtes pleines représentent des appels ou macros repérés dans des corps de fonctions, les autres des interfaces et scénarios. Le repérage textuel n'est pas une résolution exhaustive des appels ou des macros ; certaines feuilles et relations restent à confirmer. Les sources répertoriées servent également de pistes de lecture. Ni compilation du noyau ni trace d'exécution n'ont été effectuées. Les arborescences et DOT sont générés des mêmes relations et ne prouvent pas la chronologie.

### Lire la nomenclature

| Préfixe | Rôle habituel |
|---|---|
| vn / VOP / VFS | Vnodes et opérations des systèmes de fichiers |
| as / seg / page / hat | Mémoire virtuelle, segments, pages, MMU |
| disp / thread / lwp | Ordonnancement et exécution |
| ddi / ndi | Interfaces pilotes et nexus |
| mod / kobj | Modules et édition de liens |
| cr / priv / secpolicy | Identités et politiques |
| cv / mutex / turnstile | Synchronisation |
| bio / buf | I/O bloc |
| so / tcp / ip / mac | Réseau |
| dmu / arc / zio / spa | ZFS |

### Carte mentale

Utilisateur → libc → entrée syscall (assembleur) → sysent → service C → VFS / VM / réseau / sécurité → dispatcher, pilotes, HAT, PSM et matériel. Les callbacks remontent vers les demandeurs ; la frontière n'est pas une pile strictement linéaire.

### Légende des graphes DOT

- Trait plein foncé : appel direct ou invocation de macro repéré dans le code.
- Trait plein violet « ASM » : entrée ou transition impliquant l'assembleur, parcours indicatif.
- Tirets bleus « indirect » : pointeur, table d'opérations ou callback.
- Tirets orange « asynchrone » : file, interruption, callback ou reprise ultérieure.
- Pointillés gris « concept / à vérifier » : dépendance, scénario ou appel non établi directement.
- Une arborescence est une projection, pas une pile réelle ; « voir ailleurs » évite les cycles.

## Sommaire

1. [Object Manager — descripteurs, vnodes et durée de vie](#01-object-manager)
2. [Boot process : initialiser le noyau sans dépendances circulaires](#02-boot)
3. [Memory Manager (VM) : espaces d'adresses, segments et pages](#03-memory)
4. [Scheduler (dispatcher) : du thread bloqué au processeur](#04-scheduler)
5. [Syscall : franchissement contrôlé de la frontière utilisateur/noyau](#05-syscall)
6. [Sécurité (credentials, privileges, zones) : décisions d'accès](#06-security)
7. [Driver management : modules, arbre des périphériques et attachement](#07-driver-management)
8. [I/O Manager : VFS, uio, buf et complétion](#08-io)
9. [Cache Manager : pages de fichiers, write-back et ARC](#09-cache)
10. [Mutex, rwlock et synchronisation : exclure les accès concurrents](#10-mutex)
11. [Interruptions, ISR, soft interrupts et task queues](#11-interruptions)
12. [Driver models : DDI/DKI, nexus, leaf, STREAMS et MAC](#12-driver-models)
13. [Événements : condition variables, poll, ports et timers](#13-events)
14. [HAL — abstraction matérielle : HAT, PSM, nexus et DDI](#16-hal)
15. [Réseau — sockets, TCP/IP, STREAMS, MAC et I/O asynchrones](#17-network)
16. [Stockage — disques, partitions, volumes, systèmes de fichiers et I/O](#18-storage)
17. [SMP — Symmetric Multiprocessing : CPU, IPI et cohérence](#19-smp)
18. [Memory Map — mémoire physique, virtuelle et MMIO](#20-memory-map)
19. [Mais si Gaspard ? — Construire nos propres composants Solaris-like](#21-mais-si-gaspard)
20. [20. Scénario transversal : IRQ → I/O → événement → scheduler](#14-transversal)
21. [Générer les SVG et approfondir](#15-outils)

<a id="01-object-manager"></a>

## Object Manager — descripteurs, vnodes et durée de vie

**Problème technique.** Comment partager un fichier ou un périphérique sans divulguer une adresse noyau ?

**Théorie.** OpenSolaris n'a pas d'Object Manager universel comparable à Ob. Le descripteur entier indexe une table propre au processus ; l'entrée désigne un file_t qui contient notamment le vnode, la position et les flags. Le vnode représente l'objet du système de fichiers indépendamment de son ouverture ; les opérations VOP sont polymorphes. Un fork ou dup peut partager la description ouverte et donc son offset ; deux open indépendants n'impliquent pas ce partage. La résolution du nom traverse des montages, des liens et des contrôles d'accès. La suppression d'un nom ne signifie pas la destruction immédiate du vnode.

**Structures à inspecter :** `file_t, uf_info_t, uf_entry_t, vnode_t, vnodeops_t, pathname_t, cred_t`.

**Sources :** [common/os/fio.c](usr/src/uts/common/os/fio.c) · [common/syscall/open.c](usr/src/uts/common/syscall/open.c) · [common/fs/vnode.c](usr/src/uts/common/fs/vnode.c) · [common/fs/lookup.c](usr/src/uts/common/fs/lookup.c) · [common/sys/file.h](usr/src/uts/common/sys/file.h) · [common/sys/vnode.h](usr/src/uts/common/sys/vnode.h).

### Arborescence haut niveau → bas niveau (sélection) — Descripteur et vnode

```text
open
└── copen [concept / à vérifier]
    ├── falloc
    ├── vn_openat
    │   ├── lookupnameat
    │   ├── VOP_ACCESS
    │   └── VOP_OPEN
    │       └── opération du système de fichiers [indirect]
    ├── setf
    ├── getf
    └── releasef
        └── cv_broadcast
openat
└── copen [concept / à vérifier] (voir ailleurs)
closef
├── VOP_CLOSE
└── crfree
vn_rele
└── VOP_INACTIVE
```

### Graphe Graphviz — Descripteur et vnode

```dot
digraph solaris_object_manager {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "open" [fillcolor="#DBEAFE", penwidth=2];
  "openat" [fillcolor="#DBEAFE", penwidth=2];
  "closef" [fillcolor="#DBEAFE", penwidth=2];
  "vn_rele" [fillcolor="#DBEAFE", penwidth=2];
  "open" -> "copen" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "openat" -> "copen" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "copen" -> "falloc";
  "copen" -> "vn_openat";
  "copen" -> "setf";
  "copen" -> "getf";
  "copen" -> "releasef";
  "vn_openat" -> "lookupnameat";
  "vn_openat" -> "VOP_ACCESS";
  "vn_openat" -> "VOP_OPEN";
  "VOP_OPEN" -> "opération du système de fichiers" [style=dashed, color="#2563EB", label="indirect"];
  "closef" -> "VOP_CLOSE";
  "closef" -> "crfree";
  "vn_rele" -> "VOP_INACTIVE";
  "releasef" -> "cv_broadcast";
}
```

**Gestion des événements.** copen réserve et publie le descripteur ; la fermeture relâche une référence d'ouverture. releasef peut réveiller un thread qui attend la fin d'un usage transitoire. Les événements de disponibilité appartiennent aux objets et à poll/ports, pas au descripteur entier.

**Invariants et pièges.** Ne jamais conserver un file_t après releasef sans référence appropriée. Distinguer VN_RELE et closef, et le verrou de table du verrou du fichier. Vérifier les chemins d'erreur entre allocation et publication.

**Exercice de lecture.** Suivre copen sur le chemin avec et sans répertoire de base, puis closef et vn_rele. Repérer l'effet de O_CREAT sur vn_openat et le passage vers VOP_OPEN.

---

<a id="02-boot"></a>

## Boot process : initialiser le noyau sans dépendances circulaires

**Problème technique.** Comment obtenir des allocateurs et un ordonnanceur alors que les pages et CPU ne sont pas encore gérés ?

**Théorie.** Le dépôt contient des sources GRUB, stand et plusieurs plateformes. Sur i86pc, locore.s et mlsetup.c constituent une entrée dépendante de la plateforme ; main appelle startup. Les phases startup_init, startup_memlist, startup_kmem et startup_vm préparent la mémoire, puis startup_modules et startup_end poursuivent les dépendances de modules et de périphériques. La branche Xen ne doit pas être confondue avec un boot PC natif. Les processus système et services utilisateur suivent l'initialisation ; le firmware et l'environnement exact de chargement ne sont pas déduits d'un seul fichier.

**Structures à inspecter :** `bootops, memlist, page_t, as_t, cpu_t, kthread_t, proc_t`.

**Sources :** [i86pc/ml/locore.s](usr/src/uts/i86pc/ml/locore.s) · [i86pc/os/mlsetup.c](usr/src/uts/i86pc/os/mlsetup.c) · [i86pc/os/startup.c](usr/src/uts/i86pc/os/startup.c) · [common/os/main.c](usr/src/uts/common/os/main.c) · [common/os/kmem.c](usr/src/uts/common/os/kmem.c) · [common/os/modctl.c](usr/src/uts/common/os/modctl.c).

### Arborescence haut niveau → bas niveau (sélection) — Démarrage i86pc

```text
firmware / chargeur
└── locore [concept / à vérifier]
    ├── mlsetup [ASM]
    └── main [ASM]
        ├── startup
        │   ├── startup_init
        │   ├── startup_memlist
        │   │   └── page_lock_init
        │   ├── startup_kmem
        │   ├── startup_vm
        │   │   ├── hat_init
        │   │   ├── hat_kern_setup
        │   │   ├── segkp_create
        │   │   └── segmap_create
        │   ├── startup_modules
        │   └── startup_end
        │       └── modload
        └── thread_create
```

### Graphe Graphviz — Démarrage i86pc

```dot
digraph solaris_boot {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "firmware / chargeur" [fillcolor="#DBEAFE", penwidth=2];
  "firmware / chargeur" -> "locore" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "locore" -> "mlsetup" [color="#7C3AED", label="ASM"];
  "locore" -> "main" [color="#7C3AED", label="ASM"];
  "main" -> "startup";
  "startup" -> "startup_init";
  "startup" -> "startup_memlist";
  "startup" -> "startup_kmem";
  "startup" -> "startup_vm";
  "startup" -> "startup_modules";
  "startup" -> "startup_end";
  "startup_memlist" -> "page_lock_init";
  "startup_vm" -> "hat_init";
  "startup_vm" -> "hat_kern_setup";
  "startup_vm" -> "segkp_create";
  "startup_vm" -> "segmap_create";
  "startup_end" -> "modload";
  "main" -> "thread_create";
}
```

**Gestion des événements.** Les transitions de phase rendent de nouveaux services utilisables ; un thread ne peut être planifié sur un CPU non initialisé. Les modules et les périphériques peuvent poursuivre leur initialisation après les structures fondamentales.

**Invariants et pièges.** Ne pas appeler un allocateur général avant sa mise en place. Distinguer les adresses de boot des mappings définitifs et le BSP des AP. Les branches conditionnelles ne sont pas des phases obligatoires.

**Exercice de lecture.** Lire startup dans l'ordre des appels ; annoter ce que chaque phase exige et produit, puis suivre main et le premier thread système.

---

<a id="03-memory"></a>

## Memory Manager (VM) : espaces d'adresses, segments et pages

**Problème technique.** Comment résoudre un accès virtuel absent tout en préservant protection, partage et copy-on-write ?

**Théorie.** as_t décrit l'espace d'adresses et les segments seg_t déléguent leurs opérations à un pilote de segment. segvn couvre les mappings anonymes et de fichiers ; la couche HAT traduit les opérations génériques vers la MMU. page_t décrit une page physique gérée, pas une PTE. Lors d'un défaut, le type de faute et l'accès demandé déterminent si une page peut être recherchée, créée ou copiée, et si la protection doit changer. Les pages de fichier peuvent être fournies par VOP_GETPAGE. Le pageout récupère de la mémoire, distinctement du remplacement des traductions TLB.

**Structures à inspecter :** `as_t, seg_t, seg_ops, segvn_data, page_t, anon, hat_t`.

**Sources :** [common/vm/as.h](usr/src/uts/common/vm/as.h) · [common/vm/seg.h](usr/src/uts/common/vm/seg.h) · [common/vm/page.h](usr/src/uts/common/vm/page.h) · [common/vm/vm_as.c](usr/src/uts/common/vm/vm_as.c) · [common/vm/seg_vn.c](usr/src/uts/common/vm/seg_vn.c) · [common/vm/hat.c](usr/src/uts/common/vm/hat.c) · [i86pc/os/trap.c](usr/src/uts/i86pc/os/trap.c) · [common/os/vm_pageout.c](usr/src/uts/common/os/vm_pageout.c).

### Arborescence haut niveau → bas niveau (sélection) — Défaut de page

```text
exception CPU
└── trap [ASM]
    └── pagefault [concept / à vérifier]
        └── as_fault [concept / à vérifier]
            ├── as_segat
            └── opération fault du segment [indirect]
                └── segvn_fault [indirect]
                    ├── VOP_GETPAGE
                    ├── segvn_fault_vnodepages
                    ├── segvn_fault_anonpages
                    └── segvn_faultpage [concept / à vérifier]
                        ├── hat_memload
                        │   └── PTE / TLB [concept / à vérifier]
                        └── page_unlock
as_map
└── as_map_locked
```

### Graphe Graphviz — Défaut de page

```dot
digraph solaris_memory {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "exception CPU" [fillcolor="#DBEAFE", penwidth=2];
  "as_map" [fillcolor="#DBEAFE", penwidth=2];
  "exception CPU" -> "trap" [color="#7C3AED", label="ASM"];
  "trap" -> "pagefault" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "pagefault" -> "as_fault" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "as_fault" -> "as_segat";
  "as_fault" -> "opération fault du segment" [style=dashed, color="#2563EB", label="indirect"];
  "opération fault du segment" -> "segvn_fault" [style=dashed, color="#2563EB", label="indirect"];
  "segvn_fault" -> "VOP_GETPAGE";
  "segvn_fault" -> "segvn_fault_vnodepages";
  "segvn_fault" -> "segvn_fault_anonpages";
  "segvn_fault" -> "segvn_faultpage" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "segvn_faultpage" -> "hat_memload";
  "segvn_faultpage" -> "page_unlock";
  "hat_memload" -> "PTE / TLB" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "as_map" -> "as_map_locked";
}
```

**Gestion des événements.** Une faute valide peut attendre une I/O ; une faute non résolue devient une erreur ou un signal selon le contexte. Les défauts de protection ne sont pas tous des défauts de présence. Le thread reprend l'instruction seulement si la résolution le permet.

**Invariants et pièges.** Les verrous de page, références et mappings ont des durées de vie distinctes. Respecter les permissions et ne pas traiter le HAT comme un allocateur. Une adresse peut changer de traduction après un unmap.

**Exercice de lecture.** Tracer as_fault puis le dispatch segvn ; repérer les chemins fichier et anonyme ainsi que le traitement de l'écriture COW dans segvn_faultpage.

---

<a id="04-scheduler"></a>

## Scheduler (dispatcher) : du thread bloqué au processeur

**Problème technique.** Comment choisir le prochain thread sans perdre un réveil ni monopoliser un CPU ?

**Théorie.** Le kthread_t est l'unité d'ordonnancement ; un LWP représente le contexte d'exécution visible par le processus. Les classes TS, RT, IA, FSS et FX définissent des politiques de priorité et de quantum, tandis que le dispatcher manipule les files d'exécution. Le choix du CPU tient compte notamment des priorités, affinités et partitions CPU. swtch mène au choix d'un thread par disp ; la commutation de contexte bas niveau dépend de l'architecture. Runnable ne veut pas dire running.

**Structures à inspecter :** `kthread_t, klwp_t, proc_t, disp_t, cpu_t, dispq_t`.

**Sources :** [common/disp/disp.c](usr/src/uts/common/disp/disp.c) · [common/disp/thread.c](usr/src/uts/common/disp/thread.c) · [common/disp/class.c](usr/src/uts/common/disp/class.c) · [common/disp/ts.c](usr/src/uts/common/disp/ts.c) · [common/disp/rt.c](usr/src/uts/common/disp/rt.c) · [common/disp/fss.c](usr/src/uts/common/disp/fss.c) · [common/disp/cpupart.c](usr/src/uts/common/disp/cpupart.c) · [intel/ia32/ml/swtch.s](usr/src/uts/intel/ia32/ml/swtch.s).

### Arborescence haut niveau → bas niveau (sélection) — Sélection et remise en file

```text
cv_wait
└── swtch
    └── disp
        ├── disp_getbest
        ├── disp_ratify
        ├── disp_getwork
        └── thread_onproc
            └── commutation ASM [concept / à vérifier]
setfrontdq
├── disp_lowpri_cpu
└── cpu_resched
    └── préemption ultérieure [asynchrone]
setbackdq
├── disp_lowpri_cpu (voir ailleurs)
└── cpu_resched (voir ailleurs)
```

### Graphe Graphviz — Sélection et remise en file

```dot
digraph solaris_scheduler {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "cv_wait" [fillcolor="#DBEAFE", penwidth=2];
  "setfrontdq" [fillcolor="#DBEAFE", penwidth=2];
  "setbackdq" [fillcolor="#DBEAFE", penwidth=2];
  "cv_wait" -> "swtch";
  "swtch" -> "disp";
  "disp" -> "disp_getbest";
  "disp" -> "disp_ratify";
  "disp" -> "disp_getwork";
  "disp" -> "thread_onproc";
  "setfrontdq" -> "disp_lowpri_cpu";
  "setbackdq" -> "disp_lowpri_cpu";
  "setfrontdq" -> "cpu_resched";
  "setbackdq" -> "cpu_resched";
  "cpu_resched" -> "préemption ultérieure" [style=dashed, color="#B45309", label="asynchrone"];
  "thread_onproc" -> "commutation ASM" [style=dotted, color="#64748B", label="concept / à vérifier"];
}
```

**Gestion des événements.** cv_wait libère le mutex après inscription au sommeil et appelle swtch. Un signal ou une condition peut remettre le thread en file ; le dispatcher choisit quand l'exécuter. Les demandes de préemption peuvent être envoyées à un autre CPU.

**Invariants et pièges.** Respecter thread_lock et les verrous de dispatcher. Une priorité de classe n'est pas nécessairement la priorité globale. Ne pas supposer que le thread réveillé est immédiatement élu.

**Exercice de lecture.** Comparer setfrontdq et setbackdq, puis disp_getbest et disp_getwork ; chercher la politique TS dans ts.c.

---

<a id="05-syscall"></a>

## Syscall : franchissement contrôlé de la frontière utilisateur/noyau

**Problème technique.** Comment transformer un appel utilisateur en service noyau sans faire confiance à ses arguments ?

**Théorie.** Sur amd64 le fichier syscall_asm_amd64.s contient le chemin assembleur de l'entrée système ; la table sysent sélectionne les services selon le numéro et l'ABI. Les variantes 32 bits et les traps ne doivent pas être fusionnés. Les helpers de copie traitent les adresses utilisateur avec les conventions de faute appropriées. Le service peut dormir, retourner une erreur, être interrompu par un signal ou demander un traitement de retour. La bibliothèque utilisateur transforme généralement l'erreur noyau en errno.

**Structures à inspecter :** `sysent, regs, klwp_t, kthread_t, proc_t, uio_t`.

**Sources :** [i86pc/ml/syscall_asm_amd64.s](usr/src/uts/i86pc/ml/syscall_asm_amd64.s) · [i86pc/ml/syscall_asm.s](usr/src/uts/i86pc/ml/syscall_asm.s) · [common/os/sysent.c](usr/src/uts/common/os/sysent.c) · [common/syscall/rw.c](usr/src/uts/common/syscall/rw.c) · [common/syscall/open.c](usr/src/uts/common/syscall/open.c) · [common/os/sig.c](usr/src/uts/common/os/sig.c) · [intel/ia32/ml/copy.s](usr/src/uts/intel/ia32/ml/copy.s).

### Arborescence haut niveau → bas niveau (sélection) — De l'ABI au service

```text
libc / instruction syscall
└── entrée amd64 [ASM]
    └── sysent [concept / à vérifier]
        ├── read [indirect]
        │   ├── getf
        │   ├── VOP_RWLOCK
        │   ├── VOP_READ
        │   │   └── implémentation FS [indirect]
        │   ├── VOP_RWUNLOCK
        │   ├── releasef
        │   └── retour utilisateur / errno [concept / à vérifier]
        └── open [indirect]
```

### Graphe Graphviz — De l'ABI au service

```dot
digraph solaris_syscall {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "libc / instruction syscall" [fillcolor="#DBEAFE", penwidth=2];
  "libc / instruction syscall" -> "entrée amd64" [color="#7C3AED", label="ASM"];
  "entrée amd64" -> "sysent" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "sysent" -> "read" [style=dashed, color="#2563EB", label="indirect"];
  "sysent" -> "open" [style=dashed, color="#2563EB", label="indirect"];
  "read" -> "getf";
  "read" -> "VOP_RWLOCK";
  "read" -> "VOP_READ";
  "read" -> "VOP_RWUNLOCK";
  "read" -> "releasef";
  "VOP_READ" -> "implémentation FS" [style=dashed, color="#2563EB", label="indirect"];
  "read" -> "retour utilisateur / errno" [style=dotted, color="#64748B", label="concept / à vérifier"];
}
```

**Gestion des événements.** Le syscall s'exécute dans le contexte du thread demandeur ; il ne crée pas un nouveau thread pour chaque service. Une I/O peut bloquer et un signal peut affecter le résultat ou le retour.

**Invariants et pièges.** Valider tailles, flags, droits, débordements et mode de copie. Un pointeur utilisateur n'est pas un pointeur noyau de confiance ; copyin/copyout peuvent échouer. Distinguer ABI LP64 et ILP32.

**Exercice de lecture.** Comparer les entrées assembleur 32 et 64 bits, localiser read dans sysent et suivre le traitement du uio jusqu'à VOP_READ.

---

<a id="06-security"></a>

## Sécurité (credentials, privileges, zones) : décisions d'accès

**Problème technique.** Comment appliquer les droits du demandeur même quand le code s'exécute en mode noyau ?

**Théorie.** cred_t porte identités, groupes et contexte de privilèges ; les fonctions crhold/crfree gèrent sa durée de vie. Le contrôle discrétionnaire des vnodes, les ACL et les politiques secpolicy ne sont pas un unique Security Reference Monitor. Les ensembles de privilèges de Solaris et les zones réduisent les capacités disponibles. Les décisions dépendent de l'objet, de l'action et du credential fourni ; un UID seul ne suffit pas à résumer la politique.

**Structures à inspecter :** `cred_t, priv_set_t, zone_t, vnode_t, vattr_t`.

**Sources :** [common/os/cred.c](usr/src/uts/common/os/cred.c) · [common/os/priv.c](usr/src/uts/common/os/priv.c) · [common/os/policy.c](usr/src/uts/common/os/policy.c) · [common/os/zone.c](usr/src/uts/common/os/zone.c) · [common/fs/vnode.c](usr/src/uts/common/fs/vnode.c) · [common/sys/cred.h](usr/src/uts/common/sys/cred.h) · [common/sys/priv.h](usr/src/uts/common/sys/priv.h).

### Arborescence haut niveau → bas niveau (sélection) — Accès et références de credentials

```text
falloc
└── crhold
closef
└── crfree
    └── crgrprele
crdup
└── crdup_flags
vn_openat
└── VOP_ACCESS
    └── politique du FS [indirect]
        └── secpolicy_vnode_access [concept / à vérifier]
            └── priv_policy_va
zone
└── contexte de décision [concept / à vérifier]
```

### Graphe Graphviz — Accès et références de credentials

```dot
digraph solaris_security {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "falloc" [fillcolor="#DBEAFE", penwidth=2];
  "closef" [fillcolor="#DBEAFE", penwidth=2];
  "crdup" [fillcolor="#DBEAFE", penwidth=2];
  "vn_openat" [fillcolor="#DBEAFE", penwidth=2];
  "zone" [fillcolor="#DBEAFE", penwidth=2];
  "falloc" -> "crhold";
  "closef" -> "crfree";
  "crdup" -> "crdup_flags";
  "crfree" -> "crgrprele";
  "vn_openat" -> "VOP_ACCESS";
  "VOP_ACCESS" -> "politique du FS" [style=dashed, color="#2563EB", label="indirect"];
  "politique du FS" -> "secpolicy_vnode_access" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "secpolicy_vnode_access" -> "priv_policy_va";
  "zone" -> "contexte de décision" [style=dotted, color="#64748B", label="concept / à vérifier"];
}
```

**Gestion des événements.** Un changement de credential n'autorise pas rétroactivement une opération déjà capturée ; les opérations asynchrones doivent retenir les références nécessaires. Un refus est retourné au demandeur, pas signalé comme une condition variable universelle.

**Invariants et pièges.** Ne pas substituer kcred au credential utilisateur. Ne pas confondre visibilité d'un nom et autorisation d'accès ; respecter zone, ACL et droits du montage.

**Exercice de lecture.** Partir de vn_openat, inspecter VOP_ACCESS puis secpolicy_vnode_access et la gestion de crhold dans falloc.

---

<a id="07-driver-management"></a>

## Driver management : modules, arbre des périphériques et attachement

**Problème technique.** Comment découvrir un périphérique puis charger et attacher le bon pilote ?

**Théorie.** Le noyau modulaire charge les objets par modctl et krtld. L'arbre devinfo représente les instances matérielles ou pseudo-périphériques ; le nexus énumère et fournit des services bus, le leaf driver gère le périphérique. Les callbacks dev_ops incluent attach/detach et les cb_ops décrivent les opérations de caractères/blocs. L'association nom/major et instance/minor permet de sélectionner le pilote, sans supposer que chaque nœud est déjà attaché. devfs et les liens /dev ne sont pas la même couche.

**Structures à inspecter :** `dev_info_t, dev_ops, cb_ops, modlinkage, modldrv, dev_t`.

**Sources :** [common/os/modctl.c](usr/src/uts/common/os/modctl.c) · [common/os/devcfg.c](usr/src/uts/common/os/devcfg.c) · [common/os/driver.c](usr/src/uts/common/os/driver.c) · [common/os/sunddi.c](usr/src/uts/common/os/sunddi.c) · [common/krtld](usr/src/uts/common/krtld) · [common/fs/devfs](usr/src/uts/common/fs/devfs) · [intel/os/name_to_major](usr/src/uts/intel/os/name_to_major).

### Arborescence haut niveau → bas niveau (sélection) — Chargement et configuration

```text
modload
└── modrload
    └── krtld / résolution ELF [concept / à vérifier]
ndi_devi_config
├── ddi_driver_name
└── ddi_get_instance
configuration devinfo
└── i_ddi_attachchild [concept / à vérifier]
    ├── ddi_get_parent
    └── attach du pilote [indirect]
        └── rd_attach [indirect]
            └── ddi_create_minor_node
                └── ddi_create_minor_common
```

### Graphe Graphviz — Chargement et configuration

```dot
digraph solaris_driver_management {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "modload" [fillcolor="#DBEAFE", penwidth=2];
  "ndi_devi_config" [fillcolor="#DBEAFE", penwidth=2];
  "configuration devinfo" [fillcolor="#DBEAFE", penwidth=2];
  "modload" -> "modrload";
  "modrload" -> "krtld / résolution ELF" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "ndi_devi_config" -> "ddi_driver_name";
  "ndi_devi_config" -> "ddi_get_instance";
  "configuration devinfo" -> "i_ddi_attachchild" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "i_ddi_attachchild" -> "ddi_get_parent";
  "i_ddi_attachchild" -> "attach du pilote" [style=dashed, color="#2563EB", label="indirect"];
  "attach du pilote" -> "rd_attach" [style=dashed, color="#2563EB", label="indirect"];
  "rd_attach" -> "ddi_create_minor_node";
  "ddi_create_minor_node" -> "ddi_create_minor_common";
}
```

**Gestion des événements.** Le hotplug, la configuration ou un accès peuvent déclencher un attachement selon le bus. Le détachement doit attendre ou refuser les usages incompatibles ; la suppression d'un lien n'arrête pas mécaniquement une DMA.

**Invariants et pièges.** Initialiser les ressources dans un ordre réversible. L'état attaché n'est pas l'état ouvert. Ne pas décharger le module si des callbacks peuvent encore s'exécuter.

**Exercice de lecture.** Suivre modload/modrload puis ndi_devi_config et i_ddi_attachchild ; comparer l'enregistrement de rd_attach avec les opérations du ramdisk.

---

<a id="08-io"></a>

## I/O Manager : VFS, uio, buf et complétion

**Problème technique.** Comment transmettre des lectures et écritures à différentes implémentations puis rendre le résultat ?

**Théorie.** Contrairement à l'IRP NT, il n'existe pas une requête unique pour toutes les I/O. read/write prennent un file_t, construisent un uio_t et invoquent les VOP du vnode. Pour les blocs, buf_t contient notamment adresse, compte, erreur, flags et callback. La stratégie d'un pilote de blocs accepte un buf_t ; biodone et biowait organisent la fin de requête. Les sockets, STREAMS et ZFS disposent également de leurs propres abstractions ; un zio_t n'est pas un buf_t.

**Structures à inspecter :** `file_t, vnode_t, uio_t, iovec_t, buf_t, cb_ops`.

**Sources :** [common/syscall/rw.c](usr/src/uts/common/syscall/rw.c) · [common/fs/vnode.c](usr/src/uts/common/fs/vnode.c) · [common/os/bio.c](usr/src/uts/common/os/bio.c) · [common/sys/buf.h](usr/src/uts/common/sys/buf.h) · [common/sys/uio.h](usr/src/uts/common/sys/uio.h) · [common/io/ramdisk.c](usr/src/uts/common/io/ramdisk.c) · [common/io/scsi/targets/sd.c](usr/src/uts/common/io/scsi/targets/sd.c).

### Arborescence haut niveau → bas niveau (sélection) — Lecture et I/O bloc

```text
read
├── getf
├── VOP_RWLOCK
├── VOP_READ
│   └── FS / stratégie bloc [indirect]
│       ├── rd_strategy [indirect]
│       │   └── biodone
│       │       └── attente de complétion [asynchrone]
│       └── sdstrategy [indirect]
│           ├── ddi_xbuf_qstrategy
│           └── biodone (voir ailleurs)
└── releasef
biowait
└── attente de complétion [concept / à vérifier] (voir ailleurs)
```

### Graphe Graphviz — Lecture et I/O bloc

```dot
digraph solaris_io {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "read" [fillcolor="#DBEAFE", penwidth=2];
  "biowait" [fillcolor="#DBEAFE", penwidth=2];
  "read" -> "getf";
  "read" -> "VOP_RWLOCK";
  "read" -> "VOP_READ";
  "read" -> "releasef";
  "VOP_READ" -> "FS / stratégie bloc" [style=dashed, color="#2563EB", label="indirect"];
  "FS / stratégie bloc" -> "rd_strategy" [style=dashed, color="#2563EB", label="indirect"];
  "FS / stratégie bloc" -> "sdstrategy" [style=dashed, color="#2563EB", label="indirect"];
  "rd_strategy" -> "biodone";
  "sdstrategy" -> "ddi_xbuf_qstrategy";
  "sdstrategy" -> "biodone";
  "biowait" -> "attente de complétion" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "biodone" -> "attente de complétion" [style=dashed, color="#B45309", label="asynchrone"];
}
```

**Gestion des événements.** Une lecture synchrone peut attendre une complétion. Le callback et le réveil peuvent se produire sur un autre CPU ; B_DONE et l'état d'erreur doivent être publiés avant consommation. Une requête async n'est pas forcément attachée à un event port.

**Invariants et pièges.** Un seul achèvement logique par requête ; ne pas réutiliser un buffer encore détenu par le matériel. Respecter résidu, erreur et transfert partiel ; ne pas dormir dans un contexte interdit.

**Exercice de lecture.** Suivre read puis VOP_READ dans un FS ; comparer le chemin stratégie immédiat de rd_strategy et sdstrategy.

---

<a id="09-cache"></a>

## Cache Manager : pages de fichiers, write-back et ARC

**Problème technique.** Comment réduire les accès disque sans perdre les modifications ou incohérencer mmap et read ?

**Théorie.** Le cache de fichiers Unix s'appuie sur le système VM et les vnodes ; seg_map fournit des mappings temporaires du cache, pvn les primitives de pages de fichier. segmap_release peut déclencher VOP_PUTPAGE en fonction des flags. fsflush et pageout répondent à des objectifs différents. ZFS ajoute son propre ARC (Adaptive Replacement Cache) et ses dbufs ; il ne faut pas assimiler ARC à tout le page cache ni supposer qu'un succès de write signifie persistance. Le ZIL et les transaction groups organisent des garanties différentes.

**Structures à inspecter :** `page_t, vnode_t, segmap_data, arc_buf_t, dmu_buf_t, txg, zio_t`.

**Sources :** [common/vm/seg_map.c](usr/src/uts/common/vm/seg_map.c) · [common/vm/vm_pvn.c](usr/src/uts/common/vm/vm_pvn.c) · [common/fs/fsflush.c](usr/src/uts/common/fs/fsflush.c) · [common/fs/zfs/arc.c](usr/src/uts/common/fs/zfs/arc.c) · [common/fs/zfs/dbuf.c](usr/src/uts/common/fs/zfs/dbuf.c) · [common/fs/zfs/zil.c](usr/src/uts/common/fs/zfs/zil.c) · [common/fs/zfs/txg.c](usr/src/uts/common/fs/zfs/txg.c).

### Arborescence haut niveau → bas niveau (sélection) — Cache de pages et ARC

```text
segmap_getmapflt
├── page_lookup
├── VOP_GETPAGE
└── segmap_fault
segmap_release
├── VOP_PUTPAGE
│   └── écriture FS [indirect]
└── hat_unload
fsflush
└── pages sales [concept / à vérifier]
arc_read
└── arc_read_nolock
arc_write
└── zio_write
    └── zio_create
```

### Graphe Graphviz — Cache de pages et ARC

```dot
digraph solaris_cache {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "segmap_getmapflt" [fillcolor="#DBEAFE", penwidth=2];
  "segmap_release" [fillcolor="#DBEAFE", penwidth=2];
  "fsflush" [fillcolor="#DBEAFE", penwidth=2];
  "arc_read" [fillcolor="#DBEAFE", penwidth=2];
  "arc_write" [fillcolor="#DBEAFE", penwidth=2];
  "segmap_getmapflt" -> "page_lookup";
  "segmap_getmapflt" -> "VOP_GETPAGE";
  "segmap_getmapflt" -> "segmap_fault";
  "segmap_release" -> "VOP_PUTPAGE";
  "segmap_release" -> "hat_unload";
  "VOP_PUTPAGE" -> "écriture FS" [style=dashed, color="#2563EB", label="indirect"];
  "fsflush" -> "pages sales" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "arc_read" -> "arc_read_nolock";
  "arc_write" -> "zio_write";
  "zio_write" -> "zio_create";
}
```

**Gestion des événements.** Une faute de page peut lancer une lecture ; une page sale peut être écrite plus tard. Une demande de synchronisation doit attendre les opérations nécessaires au contrat du FS. La pression mémoire entraîne des évictions, pas systématiquement des écritures.

**Invariants et pièges.** Protéger l'identité vnode/offset et les références. Distinguer données propres, sales, write-back en cours et données durables. Vérifier les erreurs de write-back et les garanties de fsync.

**Exercice de lecture.** Comparer segmap_getmapflt et segmap_release puis arc_read et arc_write ; repérer les chemins du cache hit et du miss.

---

<a id="10-mutex"></a>

## Mutex, rwlock et synchronisation : exclure les accès concurrents

**Problème technique.** Comment protéger une donnée partagée en tenant compte des priorités et du contexte interruptible ?

**Théorie.** Les mutex adaptatifs peuvent tourner brièvement si le propriétaire s'exécute puis bloquer via turnstile. Les spin mutex sont réservés aux contextes et niveaux d'interruption appropriés. Les rwlocks distinguent lecteurs et écrivains, les sémaphores comptent des unités et les condition variables attendent un prédicat sous verrou. Les turnstiles permettent notamment l'héritage de priorité afin de limiter l'inversion de priorité.

**Structures à inspecter :** `kmutex_t, krwlock_t, kcondvar_t, turnstile_t, kthread_t`.

**Sources :** [common/os/mutex.c](usr/src/uts/common/os/mutex.c) · [common/os/rwlock.c](usr/src/uts/common/os/rwlock.c) · [common/os/turnstile.c](usr/src/uts/common/os/turnstile.c) · [common/os/condvar.c](usr/src/uts/common/os/condvar.c) · [common/os/semaphore.c](usr/src/uts/common/os/semaphore.c) · [intel/ia32/ml/lock_prim.s](usr/src/uts/intel/ia32/ml/lock_prim.s).

### Arborescence haut niveau → bas niveau (sélection) — Chemin lent et priorité

```text
mutex_enter
└── mutex_vector_enter [concept / à vérifier]
    ├── mutex_owner_running
    ├── turnstile_lookup
    └── turnstile_block
        ├── sleepq_insert
        ├── turnstile_pi_inherit
        └── swtch
mutex_exit
└── mutex_vector_exit [concept / à vérifier]
    └── turnstile_wakeup
        ├── turnstile_pi_waive
        └── turnstile_dequeue
```

### Graphe Graphviz — Chemin lent et priorité

```dot
digraph solaris_mutex {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "mutex_enter" [fillcolor="#DBEAFE", penwidth=2];
  "mutex_exit" [fillcolor="#DBEAFE", penwidth=2];
  "mutex_enter" -> "mutex_vector_enter" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "mutex_vector_enter" -> "mutex_owner_running";
  "mutex_vector_enter" -> "turnstile_lookup";
  "mutex_vector_enter" -> "turnstile_block";
  "turnstile_block" -> "sleepq_insert";
  "turnstile_block" -> "turnstile_pi_inherit";
  "turnstile_block" -> "swtch";
  "mutex_exit" -> "mutex_vector_exit" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "mutex_vector_exit" -> "turnstile_wakeup";
  "turnstile_wakeup" -> "turnstile_pi_waive";
  "turnstile_wakeup" -> "turnstile_dequeue";
}
```

**Gestion des événements.** Le chemin lent d'acquisition bloque le waiter ; le relâchement réveille les threads selon la politique du verrou. L'héritage de priorité n'est ni un transfert arbitraire de propriété ni une garantie de temps réel.

**Invariants et pièges.** Éviter les cycles d'ordre des locks, le sommeil sous spin lock et le callback réentrant sous verrou. Retester toujours un prédicat après cv_wait. Distinguer protection de données et publication mémoire.

**Exercice de lecture.** Repérer mutex_owner_running, turnstile_block et turnstile_wakeup ; suivre l'héritage et sa révocation.

---

<a id="11-interruptions"></a>

## Interruptions, ISR, soft interrupts et task queues

**Problème technique.** Comment servir rapidement un événement matériel et différer le traitement coûteux ?

**Théorie.** Les interruptions x86 passent par des entrées assembleur, puis des chemins d'interruption de la plateforme. Les niveaux PIL et les threads d'interruption déterminent le contexte ; une routine haut niveau n'a pas les mêmes droits au sommeil qu'un thread ordinaire. Les soft interrupts et taskq offrent deux formes distinctes de travail différé ; les callouts représentent des échéances. Une interruption matérielle peut être partagée ou délivrée par MSI/MSI-X selon le matériel et le support du bus.

**Structures à inspecter :** `av_intr, cpu_t, kthread_t, ddi_intr_handle_t, taskq_t`.

**Sources :** [i86pc/ml/interrupt.s](usr/src/uts/i86pc/ml/interrupt.s) · [i86pc/os/intr.c](usr/src/uts/i86pc/os/intr.c) · [common/disp/thread_intr.c](usr/src/uts/common/disp/thread_intr.c) · [common/io/avintr.c](usr/src/uts/common/io/avintr.c) · [common/os/ddi_intr.c](usr/src/uts/common/os/ddi_intr.c) · [common/os/softint.c](usr/src/uts/common/os/softint.c) · [common/os/taskq.c](usr/src/uts/common/os/taskq.c) · [common/os/callout.c](usr/src/uts/common/os/callout.c).

### Arborescence haut niveau → bas niveau (sélection) — IRQ et travail différé

```text
IRQ
└── interrupt.s [ASM]
    └── do_interrupt [ASM]
        └── dispatch_hilevel
            └── handler du pilote [indirect]
                ├── soft interrupt [asynchrone]
                └── taskq_dispatch [concept / à vérifier]
                    ├── taskq_ent_alloc
                    ├── taskq_bucket_dispatch
                    └── worker taskq [asynchrone]
taskq_wait
└── cv_wait
timeout
└── callback d'échéance [asynchrone]
```

### Graphe Graphviz — IRQ et travail différé

```dot
digraph solaris_interruptions {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "IRQ" [fillcolor="#DBEAFE", penwidth=2];
  "taskq_wait" [fillcolor="#DBEAFE", penwidth=2];
  "timeout" [fillcolor="#DBEAFE", penwidth=2];
  "IRQ" -> "interrupt.s" [color="#7C3AED", label="ASM"];
  "interrupt.s" -> "do_interrupt" [color="#7C3AED", label="ASM"];
  "do_interrupt" -> "dispatch_hilevel";
  "dispatch_hilevel" -> "handler du pilote" [style=dashed, color="#2563EB", label="indirect"];
  "handler du pilote" -> "soft interrupt" [style=dashed, color="#B45309", label="asynchrone"];
  "handler du pilote" -> "taskq_dispatch" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "taskq_dispatch" -> "taskq_ent_alloc";
  "taskq_dispatch" -> "taskq_bucket_dispatch";
  "taskq_dispatch" -> "worker taskq" [style=dashed, color="#B45309", label="asynchrone"];
  "taskq_wait" -> "cv_wait";
  "timeout" -> "callback d'échéance" [style=dashed, color="#B45309", label="asynchrone"];
}
```

**Gestion des événements.** Le périphérique signale une cause ; l'ISR reconnaît l'événement et peut programmer du travail différé. Le thread de taskq peut exécuter des travaux bloquants si le contrat le permet. L'acquittement du périphérique et du contrôleur d'interruptions sont distincts.

**Invariants et pièges.** Ne pas utiliser une API pouvant dormir à PIL élevé. Prévenir les interruptions tardives après detach ; synchroniser files et registres et respecter les barrières DMA.

**Exercice de lecture.** Comparer do_interrupt et dispatch_hilevel ; suivre un handler DDI et taskq_dispatch jusqu'à la file de travail.

---

<a id="12-driver-models"></a>

## Driver models : DDI/DKI, nexus, leaf, STREAMS et MAC

**Problème technique.** Comment offrir une interface stable aux pilotes tout en isolant bus, périphérique et protocole ?

**Théorie.** DDI/DKI définit les contrats du noyau ; le modèle nexus/leaf résout les dépendances de bus. Un pilote peut exposer des opérations character ou block, gérer des queues STREAMS, ou enregistrer un fournisseur MAC pour le réseau. Les services de mapping, DMA et interruption proviennent de DDI et du nexus. Le modèle Solaris n'est ni WDM, ni KMDF, ni UMDF : le dispatch s'effectue à travers plusieurs tables d'opérations plutôt qu'une pile IRP universelle.

**Structures à inspecter :** `dev_ops, cb_ops, bus_ops, streamtab, qinit, mac_register_t, ddi_dma_handle_t`.

**Sources :** [common/sys/conf.h](usr/src/uts/common/sys/conf.h) · [common/os/sunddi.c](usr/src/uts/common/os/sunddi.c) · [common/os/devcfg.c](usr/src/uts/common/os/devcfg.c) · [common/io/ramdisk.c](usr/src/uts/common/io/ramdisk.c) · [common/io/stream.c](usr/src/uts/common/io/stream.c) · [common/io/mac](usr/src/uts/common/io/mac) · [common/io/e1000g](usr/src/uts/common/io/e1000g).

### Arborescence haut niveau → bas niveau (sélection) — Interfaces et dispatch

```text
dev_ops
└── attach / detach [indirect]
    └── rd_attach [indirect]
        ├── ddi_soft_state_zalloc
        └── ddi_create_minor_node
cb_ops
├── open / close / strategy [indirect]
└── rd_strategy [indirect]
    └── biodone
bus_ops
└── services du nexus [indirect]
streamtab
└── qinit / service [indirect]
MAC
└── callbacks réseau [indirect]
```

### Graphe Graphviz — Interfaces et dispatch

```dot
digraph solaris_driver_models {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "dev_ops" [fillcolor="#DBEAFE", penwidth=2];
  "cb_ops" [fillcolor="#DBEAFE", penwidth=2];
  "bus_ops" [fillcolor="#DBEAFE", penwidth=2];
  "streamtab" [fillcolor="#DBEAFE", penwidth=2];
  "MAC" [fillcolor="#DBEAFE", penwidth=2];
  "dev_ops" -> "attach / detach" [style=dashed, color="#2563EB", label="indirect"];
  "cb_ops" -> "open / close / strategy" [style=dashed, color="#2563EB", label="indirect"];
  "bus_ops" -> "services du nexus" [style=dashed, color="#2563EB", label="indirect"];
  "streamtab" -> "qinit / service" [style=dashed, color="#2563EB", label="indirect"];
  "MAC" -> "callbacks réseau" [style=dashed, color="#2563EB", label="indirect"];
  "attach / detach" -> "rd_attach" [style=dashed, color="#2563EB", label="indirect"];
  "rd_attach" -> "ddi_soft_state_zalloc";
  "rd_attach" -> "ddi_create_minor_node";
  "cb_ops" -> "rd_strategy" [style=dashed, color="#2563EB", label="indirect"];
  "rd_strategy" -> "biodone";
}
```

**Gestion des événements.** Attach installe les ressources et callbacks ; open/close gèrent les usages. STREAMS peut ordonnancer ses services selon les files et le flow control ; un pilote MAC publie les paquets reçus via son contrat réseau.

**Invariants et pièges.** Respecter les callbacks et états de chaque modèle ; ne pas supposer qu'un pilote char possède strategy. Désactiver et drainer le matériel avant de détruire ses données privées.

**Exercice de lecture.** Comparer dev_ops du ramdisk avec un pilote réseau e1000g ; identifier bus_ops du nexus et les opérations STREAMS.


### Inventaire des sources des pilotes x86 (i86pc et Intel)

Il faut distinguer trois arbres : [uts/i86pc/io](usr/src/uts/i86pc/io) contient les pilotes et services propres au PC ; [uts/intel/io](usr/src/uts/intel/io) contient les implémentations Intel partagées ; [uts/common/io](usr/src/uts/common/io) contient de nombreux pilotes portables qui sont aussi construits pour x86. Les répertoires [uts/intel](usr/src/uts/intel) et [uts/i86pc](usr/src/uts/i86pc) contiennent en outre les Makefiles des modules. Par exemple intel/e1000g ne contient que le Makefile, le code C est dans common/io/e1000g.

| Famille | Sources d'implémentation | Point de lecture |
|---|---|---|
| Nexus racine x86 | [rootnex.c](usr/src/uts/i86pc/io/rootnex.c) | Mapping, DMA, interruptions et bus_ops |
| PCI / PCI Express | [i86pc/io/pci](usr/src/uts/i86pc/io/pci), [i86pc/io/pciex](usr/src/uts/i86pc/io/pciex), [intel/io/pci](usr/src/uts/intel/io/pci), [common/io/pciex](usr/src/uts/common/io/pciex) | Énumération, configuration, ponts, hotplug |
| APIC / plateforme | [pcplusmp](usr/src/uts/i86pc/io/pcplusmp), [psm](usr/src/uts/i86pc/io/psm), [intr.c](usr/src/uts/i86pc/os/intr.c) | Interruptions et routage |
| ACPI | [acpi](usr/src/uts/i86pc/io/acpi), [acpi_drv](usr/src/uts/i86pc/io/acpi_drv), [acpica](usr/src/uts/intel/io/acpica) | Firmware, configuration et ressources |
| IOMMU Intel / AMD | [intel_iommu.c](usr/src/uts/i86pc/io/intel_iommu.c), [dmar_acpi.c](usr/src/uts/i86pc/io/dmar_acpi.c), [amd_iommu](usr/src/uts/i86pc/io/amd_iommu), [iommulib.c](usr/src/uts/intel/io/iommulib.c) | Traduction et isolation DMA |
| Ethernet Intel | [e1000g](usr/src/uts/common/io/e1000g), [igb](usr/src/uts/common/io/igb), [ixgbe](usr/src/uts/common/io/ixgbe) | MAC, RX/TX, rings, DMA |
| Ethernet autres | [bge](usr/src/uts/common/io/bge), [rge](usr/src/uts/common/io/rge), [nge](usr/src/uts/common/io/nge), [dnet](usr/src/uts/intel/io/dnet), [amd8111s](usr/src/uts/intel/io/amd8111s) | Drivers physiques et PHY |
| Wi-Fi | [iwh](usr/src/uts/common/io/iwh), [iwk](usr/src/uts/common/io/iwk), [ath](usr/src/uts/common/io/ath), [net80211](usr/src/uts/common/io/net80211) | Pilotes radio et couche 802.11 |
| SATA | [ahci](usr/src/uts/common/io/sata/adapters/ahci), [nv_sata](usr/src/uts/common/io/sata/adapters/nv_sata), [si3124](usr/src/uts/common/io/sata/adapters/si3124) | HBA SATA, commandes et interruptions |
| SCSI/SAS | [mpt_sas](usr/src/uts/common/io/scsi/adapters/mpt_sas), [pmcs](usr/src/uts/common/io/scsi/adapters/pmcs), [sd.c](usr/src/uts/common/io/scsi/targets/sd.c), [intel/io/scsi](usr/src/uts/intel/io/scsi) | Transport HBA, cibles disque |
| Disques et RAID virtuels | [ramdisk.c](usr/src/uts/common/io/ramdisk.c), [lofi.c](usr/src/uts/common/io/lofi.c), [lvm](usr/src/uts/common/io/lvm), [zvol.c](usr/src/uts/common/fs/zfs/zvol.c) | Périphériques bloc logiques |
| USB | [hcd](usr/src/uts/common/io/usb/hcd), [usba](usr/src/uts/common/io/usb/usba), [clients](usr/src/uts/common/io/usb/clients) | Hôtes USB, bus et périphériques |
| Graphique | [drm](usr/src/uts/intel/io/drm), [vgatext](usr/src/uts/intel/io/vgatext), [agpgart](usr/src/uts/intel/io/agpgart) | Affichage et gestion graphique |
| Audio | [audio/drv](usr/src/uts/common/io/audio/drv), [audio/impl](usr/src/uts/common/io/audio/impl) | Pilotes et couche audio |
| Clavier / souris / série | [i8042.c](usr/src/uts/common/io/i8042.c), [kb8042](usr/src/uts/common/io/kb8042), [mouse8042.c](usr/src/uts/common/io/mouse8042.c), [asy.c](usr/src/uts/common/io/asy.c) | Contrôleurs et entrées traditionnelles |

Ce tableau est un inventaire thématique, non une liste de compatibilité matérielle garantie. La présence d'un Makefile ne prouve pas qu'un binaire est construit dans toutes les configurations, ni que le périphérique est supporté sur un matériel contemporain.

### De DDI au matériel x86 : rootnex

Dans [rootnex.c](usr/src/uts/i86pc/io/rootnex.c#L242), la table bus_ops contient notamment rootnex_map, rootnex_dma_allochdl, rootnex_dma_bindhdl, rootnex_dma_unbindhdl, rootnex_dma_sync et rootnex_intr_ops. Le nexus fournit ainsi les opérations que le leaf driver invoque par DDI, éventuellement à travers d'autres nexus PCI.

```text
pilote leaf
├── ddi_regs_map_setup
│   └── ddi_map
│       └── bus_map du nexus [indirect, selon hiérarchie]
│           └── rootnex_map [indirect]
├── allocation / bind DMA [interface DDI]
│   └── bus_ops du nexus [indirect]
│       ├── rootnex_dma_allochdl
│       ├── rootnex_dma_bindhdl
│       └── rootnex_dma_sync
└── demande d'interruption [interface DDI]
    └── rootnex_intr_ops [indirect, selon hiérarchie]
```

Repères : [rootnex_attach:431](usr/src/uts/i86pc/io/rootnex.c#L431), [rootnex_map:796](usr/src/uts/i86pc/io/rootnex.c#L796), [rootnex_intr_ops:1361](usr/src/uts/i86pc/io/rootnex.c#L1361), [rootnex_dma_allochdl:1745](usr/src/uts/i86pc/io/rootnex.c#L1745). Ces relations décrivent des contrats de dispatch, pas un appel direct de chaque driver au rootnex.

### Retrouver la construction d'un pilote x86

1. Ouvrir le Makefile de module, par exemple [intel/e1000g/Makefile](usr/src/uts/intel/e1000g/Makefile). Les champs MODULE, OBJECTS, ROOTMODULE, CONF_SRCDIR et les includes définissent le nom, les objets, la cible et les sources de configuration.
2. Suivre la variable E1000G_OBJS dans les Makefiles.files et Makefiles.rules. Le fichier [i86pc/Makefile.files](usr/src/uts/i86pc/Makefile.files) déclare notamment ROOTNEX_OBJS (rootnex.o, iommu_rscs.o, dmar_acpi.o, intel_iommu.o).
3. Rechercher dev_ops, cb_ops et bus_ops, puis le couple _init/_fini et le callback attach. Comparer les fichiers .conf, [driver_aliases](usr/src/uts/intel/os/driver_aliases) et [name_to_major](usr/src/uts/intel/os/name_to_major).
4. Pour une instance réelle dans une VM historique, consulter prtconf -D et modinfo ; associer le nom de module à ses fichiers C et à ses identifiants de périphérique.

```bash
cd usr/src/uts
find i86pc/io intel/io common/io -type f -name '*.c'
rg -n 'E1000G_OBJS|IGB_OBJS|IXGBE_OBJS|ROOTNEX_OBJS' -g 'Makefile*' .
rg -n 'rootnex_(map|dma_bindhdl|intr_ops)' i86pc/io/rootnex.c
rg -n 'struct (dev_ops|cb_ops|bus_ops)' i86pc/io intel/io common/io
```

---

<a id="13-events"></a>

## Événements : condition variables, poll, ports et timers

**Problème technique.** Comment attendre une condition, une disponibilité ou une échéance sans perdre le signal ?

**Théorie.** Une CV n'est pas un KEVENT mémorisant un bit : elle est associée à un prédicat protégé. cv_wait inscrit le thread, relâche le mutex et le reprend avant retour. poll observe la disponibilité d'un descripteur ; pollwakeup notifie des waiters. Les event ports fournissent une file d'événements associés à des sources (descripteurs, AIO, timers ou utilisateur selon le contrat), avec réassociation à vérifier pour chaque source. timeout appelle ultérieurement un callback. Les signaux POSIX sont encore un autre mécanisme.

**Structures à inspecter :** `kcondvar_t, sleepq_t, pollhead, port_event_t, kthread_t`.

**Sources :** [common/os/condvar.c](usr/src/uts/common/os/condvar.c) · [common/os/sleepq.c](usr/src/uts/common/os/sleepq.c) · [common/syscall/poll.c](usr/src/uts/common/syscall/poll.c) · [common/os/port_subr.c](usr/src/uts/common/os/port_subr.c) · [common/os/callout.c](usr/src/uts/common/os/callout.c) · [common/os/sig.c](usr/src/uts/common/os/sig.c) · [common/fs/portfs](usr/src/uts/common/fs/portfs).

### Arborescence haut niveau → bas niveau (sélection) — Attente et notification

```text
cv_wait
├── cv_block
├── mutex_exit
├── swtch
└── mutex_enter
cv_broadcast
└── sleepq_wakeall_chan
pollsys
└── poll_common
timeout
└── callback [asynchrone]
cv_signal
└── sleepq_wakeone_chan
    └── thread runnable [concept / à vérifier]
sleepq_wakeone_chan (voir ailleurs)
pollwakeup
├── port_send_event
│   ├── cv_signal (voir ailleurs)
│   └── pollwakeup (voir ailleurs)
└── cv_signal (voir ailleurs)
port_send_event (voir ailleurs)
thread runnable (voir ailleurs)
```

### Graphe Graphviz — Attente et notification

```dot
digraph solaris_events {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "cv_wait" [fillcolor="#DBEAFE", penwidth=2];
  "cv_broadcast" [fillcolor="#DBEAFE", penwidth=2];
  "pollsys" [fillcolor="#DBEAFE", penwidth=2];
  "timeout" [fillcolor="#DBEAFE", penwidth=2];
  "cv_wait" -> "cv_block";
  "cv_wait" -> "mutex_exit";
  "cv_wait" -> "swtch";
  "cv_wait" -> "mutex_enter";
  "cv_signal" -> "sleepq_wakeone_chan";
  "cv_broadcast" -> "sleepq_wakeall_chan";
  "pollsys" -> "poll_common";
  "pollwakeup" -> "port_send_event";
  "pollwakeup" -> "cv_signal";
  "port_send_event" -> "cv_signal";
  "port_send_event" -> "pollwakeup";
  "timeout" -> "callback" [style=dashed, color="#B45309", label="asynchrone"];
  "sleepq_wakeone_chan" -> "thread runnable" [style=dotted, color="#64748B", label="concept / à vérifier"];
}
```

**Gestion des événements.** cv_signal réveille un waiter ; cv_broadcast peut réveiller plusieurs. Le réveil ne garantit pas que le prédicat est encore vrai. port_send_event peut signaler une CV ou réveiller poll. Une échéance peut entrer en course avec la complétion.

**Invariants et pièges.** Écrire while (!condition) cv_wait(...), non if. Distinguer notification et possession de ressource ; protéger les données avant le signalement. Traiter EINTR, timeout, annulation et fermeture concurrente.

**Exercice de lecture.** Suivre cv_wait/cv_signal et pollwakeup ; comparer les chemins port_send_event et le callback de timeout.

---

<a id="16-hal"></a>

## HAL — abstraction matérielle : HAT, PSM, nexus et DDI

**Problème technique.** Comment isoler le code commun des particularités CPU, MMU et bus ?

**Théorie.** Il n'existe pas de HAL unique sous forme de DLL NT. OpenSolaris répartit cette responsabilité entre le HAT (traduction d'adresses), les sources spécifiques i86pc/intel et SPARC, les modules PSM (interruptions, plateforme), les nexus et DDI. Le code commun appelle des interfaces qui peuvent se résoudre par tables de fonctions. Le mapping d'un registre MMIO et le mapping DMA d'un buffer sont deux opérations différentes ; le bus peut produire des adresses distinctes des adresses physiques CPU.

**Structures à inspecter :** `hat_t, dev_info_t, bus_ops, ddi_acc_handle_t, ddi_dma_handle_t, ddi_dma_cookie_t`.

**Sources :** [common/vm/hat.c](usr/src/uts/common/vm/hat.c) · [i86pc/os/ddi_impl.c](usr/src/uts/i86pc/os/ddi_impl.c) · [i86pc/os/intr.c](usr/src/uts/i86pc/os/intr.c) · [i86pc/os/x_call.c](usr/src/uts/i86pc/os/x_call.c) · [common/os/sunddi.c](usr/src/uts/common/os/sunddi.c) · [common/os/ddi_intr.c](usr/src/uts/common/os/ddi_intr.c) · [common/sys/ddi.h](usr/src/uts/common/sys/ddi.h) · [common/sys/sunddi.h](usr/src/uts/common/sys/sunddi.h).

### Arborescence haut niveau → bas niveau (sélection) — Interfaces de plateforme

```text
startup_vm
├── hat_init
└── hat_kern_setup
ddi_regs_map_setup
└── ddi_map
    └── bus_map du nexus [indirect]
ddi_dma_alloc_handle
└── nexus / mapping DMA [indirect]
HAT
└── MMU CPU [concept / à vérifier]
PSM
└── contrôleur d'interruptions [indirect]
```

### Graphe Graphviz — Interfaces de plateforme

```dot
digraph solaris_hal_interfaces {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "startup_vm" [fillcolor="#DBEAFE", penwidth=2];
  "ddi_regs_map_setup" [fillcolor="#DBEAFE", penwidth=2];
  "ddi_dma_alloc_handle" [fillcolor="#DBEAFE", penwidth=2];
  "HAT" [fillcolor="#DBEAFE", penwidth=2];
  "PSM" [fillcolor="#DBEAFE", penwidth=2];
  "startup_vm" -> "hat_init";
  "startup_vm" -> "hat_kern_setup";
  "ddi_regs_map_setup" -> "ddi_map";
  "ddi_map" -> "bus_map du nexus" [style=dashed, color="#2563EB", label="indirect"];
  "ddi_dma_alloc_handle" -> "nexus / mapping DMA" [style=dashed, color="#2563EB", label="indirect"];
  "HAT" -> "MMU CPU" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "PSM" -> "contrôleur d'interruptions" [style=dashed, color="#2563EB", label="indirect"];
}
```

### Arborescence haut niveau → bas niveau (sélection) — DMA et interruptions

```text
buffer CPU
└── mapping DMA [concept / à vérifier]
    └── cookies / adresse bus [concept / à vérifier]
        └── périphérique [concept / à vérifier]
            └── IRQ [asynchrone]
                └── do_interrupt [ASM]
                    └── dispatch_hilevel
                        └── handler DDI [indirect]
                            └── synchronisation DMA / notification [concept / à vérifier]
```

### Graphe Graphviz — DMA et interruptions

```dot
digraph solaris_hal_events {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "buffer CPU" [fillcolor="#DBEAFE", penwidth=2];
  "buffer CPU" -> "mapping DMA" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "mapping DMA" -> "cookies / adresse bus" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "cookies / adresse bus" -> "périphérique" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "périphérique" -> "IRQ" [style=dashed, color="#B45309", label="asynchrone"];
  "IRQ" -> "do_interrupt" [color="#7C3AED", label="ASM"];
  "do_interrupt" -> "dispatch_hilevel";
  "dispatch_hilevel" -> "handler DDI" [style=dashed, color="#2563EB", label="indirect"];
  "handler DDI" -> "synchronisation DMA / notification" [style=dotted, color="#64748B", label="concept / à vérifier"];
}
```

**Gestion des événements.** Un IRQ est remis au handler selon le PSM et les tables d'interruptions ; les mécanismes de DMA et de synchronisation garantissent la visibilité des données selon le contrat du mapping. Une notification de fin n'est pas la barrière elle-même.

**Invariants et pièges.** Ne pas employer une adresse virtuelle CPU comme adresse de bus. Respecter les attributs de mapping, ordre des accès, alignement, limites de DMA et contexte PIL. Ne pas porter directement le code x86 vers SPARC.

**Exercice de lecture.** Suivre ddi_regs_map_setup jusqu'à ddi_map, puis identifier les bus_ops ; examiner l'enchaînement PSM/interruptions et les helpers de DMA.

---

<a id="17-network"></a>

## Réseau — sockets, TCP/IP, STREAMS, MAC et I/O asynchrones

**Problème technique.** Comment transporter un flux utilisateur jusqu'à la carte réseau puis remettre les données au bon socket ?

**Théorie.** sockfs représente les sockets, avec des chemins socket natifs et TPI/STREAMS selon le protocole. TCP maintient l'état de connexion, séquences, retransmissions, fenêtre et congestion ; IP effectue la décision de routage. La couche MAC/DLS/DLD et les pilotes relient les paquets aux interfaces. Les mblk_t représentent des messages ; les squeues sérialisent certains traitements réseau. Les variantes du dépôt sont à distinguer : une lecture socket ne correspond pas à un paquet Ethernet unique, et le chemin TX n'est pas le chemin RX inversé.

**Structures à inspecter :** `sonode, mblk_t, conn_t, tcp_t, squeue_t, pollhead, mac_handle_t`.

**Sources :** [common/fs/sockfs/socksyscalls.c](usr/src/uts/common/fs/sockfs/socksyscalls.c) · [common/fs/sockfs/sockcommon_sops.c](usr/src/uts/common/fs/sockfs/sockcommon_sops.c) · [common/fs/sockfs/socktpi.c](usr/src/uts/common/fs/sockfs/socktpi.c) · [common/inet/tcp/tcp.c](usr/src/uts/common/inet/tcp/tcp.c) · [common/inet/ip](usr/src/uts/common/inet/ip) · [common/inet/squeue.c](usr/src/uts/common/inet/squeue.c) · [common/io/mac](usr/src/uts/common/io/mac) · [common/io/e1000g](usr/src/uts/common/io/e1000g) · [common/os/port_subr.c](usr/src/uts/common/os/port_subr.c).

### Arborescence haut niveau → bas niveau (sélection) — Émission et socket

```text
so_socket
├── falloc
└── setf
send / sendmsg
└── so_sendmsg [concept / à vérifier]
    ├── so_snd_wait_qnotfull
    └── protocole socket [indirect]
        └── tcp_output [concept / à vérifier]
            ├── tcp_wput_data
            └── tcp_send_data
                └── IP / MAC [concept / à vérifier]
                    └── pilote réseau [indirect]
```

### Graphe Graphviz — Émission et socket

```dot
digraph solaris_network_stack {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "so_socket" [fillcolor="#DBEAFE", penwidth=2];
  "send / sendmsg" [fillcolor="#DBEAFE", penwidth=2];
  "so_socket" -> "falloc";
  "so_socket" -> "setf";
  "send / sendmsg" -> "so_sendmsg" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "so_sendmsg" -> "so_snd_wait_qnotfull";
  "so_sendmsg" -> "protocole socket" [style=dashed, color="#2563EB", label="indirect"];
  "protocole socket" -> "tcp_output" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "tcp_output" -> "tcp_wput_data";
  "tcp_output" -> "tcp_send_data";
  "tcp_send_data" -> "IP / MAC" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "IP / MAC" -> "pilote réseau" [style=dashed, color="#2563EB", label="indirect"];
}
```

### Arborescence haut niveau → bas niveau (sélection) — Réception réseau

```text
NIC / DMA
└── IRQ ou polling [asynchrone]
    └── pilote MAC [indirect]
        └── IP / TCP [concept / à vérifier]
            ├── squeue_enter [concept / à vérifier]
            │   ├── squeue_worker_wakeup
            │   └── cv_signal
            └── file socket [asynchrone]
                └── so_recvmsg [asynchrone]
                    └── so_dequeue_msg
```

### Graphe Graphviz — Réception réseau

```dot
digraph solaris_network_rx {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "NIC / DMA" [fillcolor="#DBEAFE", penwidth=2];
  "NIC / DMA" -> "IRQ ou polling" [style=dashed, color="#B45309", label="asynchrone"];
  "IRQ ou polling" -> "pilote MAC" [style=dashed, color="#2563EB", label="indirect"];
  "pilote MAC" -> "IP / TCP" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "IP / TCP" -> "squeue_enter" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "squeue_enter" -> "squeue_worker_wakeup";
  "squeue_enter" -> "cv_signal";
  "IP / TCP" -> "file socket" [style=dashed, color="#B45309", label="asynchrone"];
  "so_recvmsg" -> "so_dequeue_msg";
  "file socket" -> "so_recvmsg" [style=dashed, color="#B45309", label="asynchrone"];
}
```

### Arborescence haut niveau → bas niveau (sélection) — Disponibilité et backpressure

```text
file socket
└── pollwakeup [concept / à vérifier]
    └── port_send_event
        └── cv_signal
            └── worker runnable [asynchrone]
                └── recv non bloquant [concept / à vérifier]
                    └── drainer / EAGAIN [concept / à vérifier]
                        └── réassociation port FD [concept / à vérifier]
```

### Graphe Graphviz — Disponibilité et backpressure

```dot
digraph solaris_network_port {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "file socket" [fillcolor="#DBEAFE", penwidth=2];
  "file socket" -> "pollwakeup" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "pollwakeup" -> "port_send_event";
  "port_send_event" -> "cv_signal";
  "cv_signal" -> "worker runnable" [style=dashed, color="#B45309", label="asynchrone"];
  "worker runnable" -> "recv non bloquant" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "recv non bloquant" -> "drainer / EAGAIN" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "drainer / EAGAIN" -> "réassociation port FD" [style=dotted, color="#64748B", label="concept / à vérifier"];
}
```

**Gestion des événements.** Une réception peut provenir d'une interruption ou d'un traitement différé/polling selon le driver. Le protocole met les données en file, réveille les lecteurs et signale la disponibilité. Une disponibilité poll/port n'est ni la fin d'un send ni un accusé de réception TCP ; un send peut être partiel et EAGAIN peut suivre un réveil.

**Invariants et pièges.** Ne pas dormir sous un verrou de réception de haut niveau. Respecter propriété des mblk, capacité des files, contrôle de flux et durée de vie des connexions. Ne pas confondre fenêtre TCP, file socket et ring matériel.

**Exercice de lecture.** Suivre so_socket (falloc/setf), puis so_sendmsg, tcp_output et la file de réception so_recvmsg. Identifier dans un pilote le callback MAC RX et la gestion des descripteurs.


### Carte des sources de la pile réseau

Le dépôt fournit la pile elle-même, et pas seulement l'interface d'I/O du noyau. Les répertoires ci-dessous constituent une carte de lecture de bas en haut. Les chemins sont relatifs à la racine du dépôt.

| Couche | Sources | Rôle |
|---|---|---|
| Appels système socket | [socksyscalls.c](usr/src/uts/common/fs/sockfs/socksyscalls.c) | Création, envoi, réception, acceptation, ABI utilisateur |
| Socket natif et TPI | [sockcommon_sops.c](usr/src/uts/common/fs/sockfs/sockcommon_sops.c), [socktpi.c](usr/src/uts/common/fs/sockfs/socktpi.c), [sockcommon.h](usr/src/uts/common/fs/sockfs/sockcommon.h) | Opérations socket, files, compatibilité STREAMS |
| TCP | [tcp.c](usr/src/uts/common/inet/tcp/tcp.c), [tcp_fusion.c](usr/src/uts/common/inet/tcp/tcp_fusion.c), [tcp_sack.c](usr/src/uts/common/inet/tcp/tcp_sack.c), [tcp_impl.h](usr/src/uts/common/inet/tcp_impl.h) | Connexions, fenêtres, ACK, retransmissions, SACK |
| UDP | [udp.c](usr/src/uts/common/inet/udp/udp.c), [udp_impl.h](usr/src/uts/common/inet/udp_impl.h) | Datagrammes, démultiplexage, émission |
| IP v4/v6 | [ip_input.c](usr/src/uts/common/inet/ip/ip_input.c), [ip_output.c](usr/src/uts/common/inet/ip/ip_output.c), [ip6_input.c](usr/src/uts/common/inet/ip/ip6_input.c), [ip6_output.c](usr/src/uts/common/inet/ip/ip6_output.c) | Entrée, routage, livraison locale, émission |
| Adresses et routes | [ip_ire.c](usr/src/uts/common/inet/ip/ip_ire.c), [ip_if.c](usr/src/uts/common/inet/ip/ip_if.c), [ip_arp.c](usr/src/uts/common/inet/ip/ip_arp.c), [ip_ndp.c](usr/src/uts/common/inet/ip/ip_ndp.c) | Entrées de routage, interfaces, voisins IPv4/IPv6 |
| Classification et sérialisation | [ipclassifier.c](usr/src/uts/common/inet/ip/ipclassifier.c), [squeue.c](usr/src/uts/common/inet/squeue.c) | Recherche des connexions, exécution ordonnée |
| Filtrage et sécurité | [ipsecah.c](usr/src/uts/common/inet/ip/ipsecah.c), [ipsecesp.c](usr/src/uts/common/inet/ip/ipsecesp.c), [sadb.c](usr/src/uts/common/inet/ip/sadb.c), [ipf](usr/src/uts/common/inet/ipf) | IPsec, politiques et filtrage |
| Data-link | [dls_link.c](usr/src/uts/common/io/dls/dls_link.c), [dld_drv.c](usr/src/uts/common/io/dld/dld_drv.c), [dld_str.c](usr/src/uts/common/io/dld/dld_str.c) | Services de liaison, périphériques et STREAMS |
| MAC | [mac_provider.c](usr/src/uts/common/io/mac/mac_provider.c), [mac_client.c](usr/src/uts/common/io/mac/mac_client.c), [mac_sched.c](usr/src/uts/common/io/mac/mac_sched.c), [mac_soft_ring.c](usr/src/uts/common/io/mac/mac_soft_ring.c), [mac_flow.c](usr/src/uts/common/io/mac/mac_flow.c) | Fournisseurs, clients, classification, rings et files |
| Pilotes Ethernet | [e1000g](usr/src/uts/common/io/e1000g), [igb](usr/src/uts/common/io/igb), [ixgbe](usr/src/uts/common/io/ixgbe) | Descripteurs matériels, DMA, interruptions, offloads |
| Réseaux virtuels | [vnic](usr/src/uts/common/io/vnic), [aggr](usr/src/uts/common/io/aggr), [bridge.c](usr/src/uts/common/io/bridge.c), [simnet](usr/src/uts/common/io/simnet) | Interfaces virtuelles, agrégation, ponts, simulation |

Le tableau décrit des responsabilités et non une chaîne unique obligatoire. Le fast path, le loopback, les sockets natifs, STREAMS, le polling et les offloads peuvent contourner certaines couches.

### Lecture C — émission et réception socket

Dans [socksyscalls.c:1153](usr/src/uts/common/fs/sockfs/socksyscalls.c#L1153), send prépare un iovec et un uio avec UIO_USERSPACE, puis délègue à sendit. recv (ligne 879) fait de même vers recvit. sendit (ligne 1066) et recvit (ligne 760) résolvent le descripteur par getsonode, récupèrent le file_t et utilisent les opérations de socket appropriées. Le résidu uio permet de calculer le nombre d'octets réellement transférés ; releasef termine l'usage transitoire du descripteur.

```text
send / sendmsg
└── sendit
    ├── getsonode
    ├── opération send du socket [indirect]
    │   └── so_sendmsg [selon le type de socket]
    └── releasef
recv / recvmsg
└── recvit
    ├── getsonode
    ├── opération recv du socket [indirect]
    │   └── so_recvmsg [selon le type de socket]
    └── releasef
```

[so_sendmsg](usr/src/uts/common/fs/sockfs/sockcommon_sops.c#L390) peut appeler so_snd_wait_qnotfull. [so_recvmsg](usr/src/uts/common/fs/sockfs/sockcommon_sops.c#L1396) utilise so_lock_read_intr et so_dequeue_msg. Un envoi qui rend la main n'est pas nécessairement arrivé au pair ; une réception TCP restitue un flux d'octets et non les frontières des segments.

### Lecture C — TCP, UDP et IP

- [tcp_output:13907](usr/src/uts/common/inet/tcp/tcp.c#L13907) : chemins tcp_fuse_output, tcp_wput_data et tcp_send_data. Lire les branches de congestion et de flow control avant de suivre la sortie IP.
- [tcp_input_data:9805](usr/src/uts/common/inet/tcp/tcp.c#L9805) : traitement d'entrée TCP, options, fenêtre, ACK, état de connexion. Comparer les chemins avec tcp_fusion.c (communications locales) et tcp_sack.c.
- [udp_input:2388](usr/src/uts/common/inet/udp/udp.c#L2388) : réception, distinction IPv4/IPv6 et udp_ulp_recv. [udp_wput:3805](usr/src/uts/common/inet/udp/udp.c#L3805) : variantes connectée, destination mémorisée et nouvelle destination.
- [ip_input:159](usr/src/uts/common/inet/ip/ip_input.c#L159) appelle ip_input_common_v4 ; [ip_fanout_v4:2299](usr/src/uts/common/inet/ip/ip_input.c#L2299) est une étape de distribution à lire avec ipclassifier.c.
- [ip_output_simple:763](usr/src/uts/common/inet/ip/ip_output.c#L763) sélectionne ip_output_simple_v4 ou ip_output_simple_v6. Les routes, voisins et attributs de transmission conditionnent la livraison effective.

### Lecture C — pilote Intel e1000g, du ring matériel au MAC

| Fichier | Symboles et responsabilités |
|---|---|
| [e1000g_main.c](usr/src/uts/common/io/e1000g/e1000g_main.c) | e1000g_attach, e1000g_register_mac, e1000g_intr, e1000g_intr_work |
| [e1000g_rx.c](usr/src/uts/common/io/e1000g/e1000g_rx.c) | e1000g_receive, gestion des buffers RX |
| [e1000g_tx.c](usr/src/uts/common/io/e1000g/e1000g_tx.c) | e1000g_m_tx, e1000g_send, e1000g_recycle |
| [e1000g_alloc.c](usr/src/uts/common/io/e1000g/e1000g_alloc.c) | Allocation des ressources DMA |
| [e1000g_sw.h](usr/src/uts/common/io/e1000g/e1000g_sw.h) | Structures privées du pilote |
| [e1000_hw.h](usr/src/uts/common/io/e1000g/e1000_hw.h), [e1000_regs.h](usr/src/uts/common/io/e1000g/e1000_regs.h) | Interface matérielle, registres et définitions |
| [e1000g.conf](usr/src/uts/common/io/e1000g/e1000g.conf), [Makefile x86](usr/src/uts/intel/e1000g/Makefile) | Configuration et construction du module |

Arborescence d'appels directs repérés (sous-ensemble) :

```text
e1000g_attach
├── e1000g_identify_hardware
├── e1000g_regs_map
├── e1000g_add_intrs
├── e1000g_init
├── e1000g_register_mac
│   ├── mac_alloc
│   ├── mac_register
│   └── mac_free
└── e1000g_enable_intrs

e1000g_intr
└── e1000g_intr_work
    ├── e1000g_receive
    │   ├── ddi_dma_sync
    │   ├── e1000g_get_buf
    │   └── allocb
    ├── mac_rx_ring
    │   └── mac_rx
    │       └── mac_rx_common
    ├── e1000g_recycle
    ├── mac_tx_update
    └── mac_link_update

e1000g_m_tx
└── e1000g_send
    ├── e1000g_recycle
    ├── e1000g_tx_copy
    ├── e1000g_tx_bind
    ├── e1000g_fill_tx_ring
    └── mac_tx_update
```

Points de départ vérifiés : [attach:395](usr/src/uts/common/io/e1000g/e1000g_main.c#L395), [register_mac:592](usr/src/uts/common/io/e1000g/e1000g_main.c#L592), [intr:2124](usr/src/uts/common/io/e1000g/e1000g_main.c#L2124), [intr_work:2161](usr/src/uts/common/io/e1000g/e1000g_main.c#L2161), [receive:403](usr/src/uts/common/io/e1000g/e1000g_rx.c#L403), [m_tx:115](usr/src/uts/common/io/e1000g/e1000g_tx.c#L115), [send:154](usr/src/uts/common/io/e1000g/e1000g_tx.c#L154), [mac_rx_ring:610](usr/src/uts/common/io/mac/mac_provider.c#L610). Les branches ne sont pas toutes exécutées lors de chaque interruption ; mac_rx peut passer par un bridge. La réception peut aussi emprunter un chemin poll.

**RX :** le périphérique écrit les buffers DMA et les descripteurs du ring ; le driver synchronise les accès, récupère les messages et remet une chaîne de mblk au MAC. La classification et la livraison IP/socket peuvent être différées. **TX :** le MAC appelle le callback de transmission du pilote ; celui-ci copie ou mappe les données, remplit le ring et recycle les descripteurs terminés. Si le ring est saturé, le contrat MAC permet de renvoyer les messages non acceptés et de notifier la reprise. Ne pas traiter une indication de libération de ring comme un ACK TCP.

### Comparer les pilotes Intel igb et ixgbe

| Pilote | Attachement et interruptions | RX/TX | Build |
|---|---|---|---|
| igb | [igb_main.c](usr/src/uts/common/io/igb/igb_main.c#L323) | [igb_rx.c](usr/src/uts/common/io/igb/igb_rx.c), [igb_tx.c](usr/src/uts/common/io/igb/igb_tx.c) | [Makefile](usr/src/uts/intel/igb/Makefile) |
| ixgbe | [ixgbe_main.c](usr/src/uts/common/io/ixgbe/ixgbe_main.c#L326) | [ixgbe_rx.c](usr/src/uts/common/io/ixgbe/ixgbe_rx.c), [ixgbe_tx.c](usr/src/uts/common/io/ixgbe/ixgbe_tx.c) | [Makefile](usr/src/uts/intel/ixgbe/Makefile) |

igb_attach initialise notamment les interruptions, les rings, les DMA et l'enregistrement MAC. [igb_intr_rx_work](usr/src/uts/common/io/igb/igb_main.c#L3739) appelle igb_rx puis mac_rx_ring. [ixgbe_intr_rx_work](usr/src/uts/common/io/ixgbe/ixgbe_main.c#L3181) appelle ixgbe_ring_rx puis mac_rx_ring ; ixgbe_attach mappe aussi les rings aux vecteurs d'interruption. Les fonctions TX work notifient mac_tx_ring_update. Ces différences sont utiles pour comprendre MSI-X et les files multiples, sans présumer du nombre de rings effectivement configuré.

### Scénario de lecture : serveur TCP asynchrone

1. Un serveur crée un socket, écoute et associe les descripteurs à un event port.
2. La carte reçoit une trame : ring RX → e1000g_receive → mac_rx_ring.
3. Le chemin MAC/IP/TCP (callbacks et classification dépendants du flux) livre les octets au socket.
4. Si le socket devient lisible, le chemin de notification poll/port réveille le serveur. Il lit jusqu'à EAGAIN et réassocie le FD quand le contrat le demande.
5. Le serveur émet sa réponse. Le ring TX peut appliquer une contre-pression ; la progression des descripteurs et la progression TCP sont des événements différents.

Pour naviguer dans les sources : 

```bash
cd usr/src/uts
rg -n 'sendit\(|recvit\(|getsonode\(' common/fs/sockfs
rg -n 'tcp_input_data|tcp_output|udp_input|ip_input_common_v4' common/inet
rg -n 'mac_rx_ring|mac_tx_ring_update|mac_register\(' common/io
rg -n 'e1000g_intr_work|e1000g_receive|e1000g_fill_tx_ring' common/io/e1000g
```

---

<a id="18-storage"></a>

## Stockage — disques, partitions, volumes, systèmes de fichiers et I/O

**Problème technique.** Comment traduire une adresse de fichier en accès au stockage et garantir les propriétés de persistance ?

**Théorie.** Il faut séparer le disque et ses secteurs, le partitionnement (VTOC, EFI/GPT selon support), la couche logique et les systèmes de fichiers. cmlb fournit des services de labels aux pilotes ; sd gère les cibles SCSI. VFS organise les montages et VOP les opérations par fichier. ZFS introduit pools, vdevs, datasets, DMU, ARC et ZIO ; un zvol présente un volume de blocs. Le modèle ne requiert pas une lettre de lecteur. UFS et ZFS ont des chemins d'écriture et de synchronisation distincts.

**Structures à inspecter :** `buf_t, dev_t, scsi_pkt, vfs_t, vnode_t, znode_t, spa_t, vdev_t, zio_t, dmu_tx_t`.

**Sources :** [common/io/cmlb.c](usr/src/uts/common/io/cmlb.c) · [common/io/scsi/targets/sd.c](usr/src/uts/common/io/scsi/targets/sd.c) · [common/fs/vfs.c](usr/src/uts/common/fs/vfs.c) · [common/fs/ufs](usr/src/uts/common/fs/ufs) · [common/fs/zfs/zfs_vnops.c](usr/src/uts/common/fs/zfs/zfs_vnops.c) · [common/fs/zfs/dmu.c](usr/src/uts/common/fs/zfs/dmu.c) · [common/fs/zfs/arc.c](usr/src/uts/common/fs/zfs/arc.c) · [common/fs/zfs/zio.c](usr/src/uts/common/fs/zfs/zio.c) · [common/fs/zfs/vdev_disk.c](usr/src/uts/common/fs/zfs/vdev_disk.c) · [common/fs/zfs/zvol.c](usr/src/uts/common/fs/zfs/zvol.c) · [common/fs/zfs/zil.c](usr/src/uts/common/fs/zfs/zil.c).

### Arborescence haut niveau → bas niveau (sélection) — Découverte et labels

```text
arbre devinfo
└── pilote sd [concept / à vérifier]
    └── cmlb_attach [concept / à vérifier]
        └── mutex_enter
cmlb_validate
├── mutex_enter (voir ailleurs)
└── label VTOC / EFI [concept / à vérifier]
    └── minor / slice [concept / à vérifier]
        └── volume logique ou FS [concept / à vérifier]
```

### Graphe Graphviz — Découverte et labels

```dot
digraph solaris_storage_partitions {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "arbre devinfo" [fillcolor="#DBEAFE", penwidth=2];
  "cmlb_validate" [fillcolor="#DBEAFE", penwidth=2];
  "arbre devinfo" -> "pilote sd" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "pilote sd" -> "cmlb_attach" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "cmlb_attach" -> "mutex_enter";
  "cmlb_validate" -> "mutex_enter";
  "cmlb_validate" -> "label VTOC / EFI" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "label VTOC / EFI" -> "minor / slice" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "minor / slice" -> "volume logique ou FS" [style=dotted, color="#64748B", label="concept / à vérifier"];
}
```

### Arborescence haut niveau → bas niveau (sélection) — Montage VFS et vnode

```text
mount syscall
└── VFS_MOUNT [indirect]
    └── UFS / ZFS mount [indirect]
        └── vfs_add [concept / à vérifier]
            ├── VFS_HOLD
            └── vn_vfswlock_held
lookup
└── vnode monté [concept / à vérifier]
    └── VOP_READ [indirect]
```

### Graphe Graphviz — Montage VFS et vnode

```dot
digraph solaris_storage_mount {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "mount syscall" [fillcolor="#DBEAFE", penwidth=2];
  "lookup" [fillcolor="#DBEAFE", penwidth=2];
  "mount syscall" -> "VFS_MOUNT" [style=dashed, color="#2563EB", label="indirect"];
  "VFS_MOUNT" -> "UFS / ZFS mount" [style=dashed, color="#2563EB", label="indirect"];
  "UFS / ZFS mount" -> "vfs_add" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "vfs_add" -> "VFS_HOLD";
  "vfs_add" -> "vn_vfswlock_held";
  "lookup" -> "vnode monté" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "vnode monté" -> "VOP_READ" [style=dashed, color="#2563EB", label="indirect"];
}
```

### Arborescence haut niveau → bas niveau (sélection) — Lecture, transactions et persistance

```text
zfs_read
├── zfs_range_lock
├── dmu_read_uio
└── zfs_range_unlock
dmu_read
└── dmu_buf_hold_array_by_dnode
zfs_write
├── dmu_tx_create
├── dmu_tx_hold_write
├── dmu_tx_assign
├── dmu_write_uio
└── dmu_tx_commit
    └── TXG sync ultérieur [asynchrone]
arc_write
└── zio_write
    └── zio_create
```

### Graphe Graphviz — Lecture, transactions et persistance

```dot
digraph solaris_storage_cache {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "zfs_read" [fillcolor="#DBEAFE", penwidth=2];
  "dmu_read" [fillcolor="#DBEAFE", penwidth=2];
  "zfs_write" [fillcolor="#DBEAFE", penwidth=2];
  "arc_write" [fillcolor="#DBEAFE", penwidth=2];
  "zfs_read" -> "zfs_range_lock";
  "zfs_read" -> "dmu_read_uio";
  "zfs_read" -> "zfs_range_unlock";
  "dmu_read" -> "dmu_buf_hold_array_by_dnode";
  "zfs_write" -> "dmu_tx_create";
  "zfs_write" -> "dmu_tx_hold_write";
  "zfs_write" -> "dmu_tx_assign";
  "zfs_write" -> "dmu_write_uio";
  "zfs_write" -> "dmu_tx_commit";
  "dmu_tx_commit" -> "TXG sync ultérieur" [style=dashed, color="#B45309", label="asynchrone"];
  "arc_write" -> "zio_write";
  "zio_write" -> "zio_create";
}
```

### Arborescence haut niveau → bas niveau (sélection) — ZIO et complétion disque

```text
zio_nowait
└── zio_execute
    └── vdev_disk_io_start [indirect]
        ├── bioinit
        └── ldi_strategy
            └── sdstrategy [indirect]
                ├── ddi_xbuf_qstrategy
                └── biodone
                    └── vdev_disk_io_intr [indirect]
                        └── fin de ZIO [concept / à vérifier]
                            └── attente zio_wait [asynchrone]
zio_wait
├── zio_execute (voir ailleurs)
└── cv_wait
IRQ
└── sdintr [indirect]
```

### Graphe Graphviz — ZIO et complétion disque

```dot
digraph solaris_storage_completion {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "zio_nowait" [fillcolor="#DBEAFE", penwidth=2];
  "zio_wait" [fillcolor="#DBEAFE", penwidth=2];
  "IRQ" [fillcolor="#DBEAFE", penwidth=2];
  "zio_nowait" -> "zio_execute";
  "zio_wait" -> "zio_execute";
  "zio_wait" -> "cv_wait";
  "zio_execute" -> "vdev_disk_io_start" [style=dashed, color="#2563EB", label="indirect"];
  "vdev_disk_io_start" -> "bioinit";
  "vdev_disk_io_start" -> "ldi_strategy";
  "ldi_strategy" -> "sdstrategy" [style=dashed, color="#2563EB", label="indirect"];
  "sdstrategy" -> "ddi_xbuf_qstrategy";
  "IRQ" -> "sdintr" [style=dashed, color="#2563EB", label="indirect"];
  "sdstrategy" -> "biodone";
  "biodone" -> "vdev_disk_io_intr" [style=dashed, color="#2563EB", label="indirect"];
  "vdev_disk_io_intr" -> "fin de ZIO" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "fin de ZIO" -> "attente zio_wait" [style=dashed, color="#B45309", label="asynchrone"];
}
```

**Gestion des événements.** sdstrategy soumet un buf ; les callbacks de fin réconcilient l'état et les erreurs. ZIO coordonne des dépendances parent/enfant ; zio_wait peut dormir sur une CV. vdev_disk_io_start passe au stockage via LDI. Le ZIL et les transaction groups ne sont pas interchangeables, et une écriture mise en cache n'est pas encore un flush matériel.

**Invariants et pièges.** Vérifier unités (octets, secteurs, blocs FS), limites et alignements. Respecter le résidu et les erreurs ; distinguer durabilité synchrone, checksum, redondance et sauvegarde. Ne pas inférer qu'un IRQ signifie succès.

**Exercice de lecture.** Suivre zfs_read vers dmu_read_uio, puis zfs_write et dmu_tx_assign/commit. Examiner vdev_disk_io_start et sdstrategy ; comparer le chemin de montage à la découverte d'un label.

---

<a id="19-smp"></a>

## SMP — Symmetric Multiprocessing : CPU, IPI et cohérence

**Problème technique.** Comment gérer plusieurs processeurs sans exécuter un thread deux fois ni conserver des traductions périmées ?

**Théorie.** Chaque CPU a son état, ses données d'interruption et des files du dispatcher ; les classes et partitions influencent le placement. start_other_cpus prépare les AP et les structures de cross-call. Les IPI déclenchent un traitement sur un autre CPU ; xc_call et xc_sync emploient xc_common avec des contrats différents. Un changement de mapping partagé peut nécessiter un shootdown du TLB ; le HAT et le mécanisme de cross-call coopèrent selon l'architecture. Cohérence cache et cohérence des traductions ne sont pas la même propriété.

**Structures à inspecter :** `cpu_t, kthread_t, disp_t, cpuset_t, hat_t`.

**Sources :** [i86pc/os/mp_startup.c](usr/src/uts/i86pc/os/mp_startup.c) · [i86pc/ml/mpcore.s](usr/src/uts/i86pc/ml/mpcore.s) · [i86pc/os/x_call.c](usr/src/uts/i86pc/os/x_call.c) · [common/os/cpu.c](usr/src/uts/common/os/cpu.c) · [common/disp/disp.c](usr/src/uts/common/disp/disp.c) · [common/disp/cpupart.c](usr/src/uts/common/disp/cpupart.c) · [common/vm/hat.c](usr/src/uts/common/vm/hat.c).

### Arborescence haut niveau → bas niveau (sélection) — AP et placement

```text
start_other_cpus
├── cpu_pause_init
├── xc_init_cpu
└── cpu_state_change_notify
setbackdq
├── disp_lowpri_cpu
└── cpu_resched
    └── CPU distant [asynchrone]
        └── disp [concept / à vérifier]
```

### Graphe Graphviz — AP et placement

```dot
digraph solaris_smp_scheduler {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "start_other_cpus" [fillcolor="#DBEAFE", penwidth=2];
  "setbackdq" [fillcolor="#DBEAFE", penwidth=2];
  "start_other_cpus" -> "cpu_pause_init";
  "start_other_cpus" -> "xc_init_cpu";
  "start_other_cpus" -> "cpu_state_change_notify";
  "setbackdq" -> "disp_lowpri_cpu";
  "setbackdq" -> "cpu_resched";
  "cpu_resched" -> "CPU distant" [style=dashed, color="#B45309", label="asynchrone"];
  "CPU distant" -> "disp" [style=dotted, color="#64748B", label="concept / à vérifier"];
}
```

### Arborescence haut niveau → bas niveau (sélection) — Cross-call

```text
xc_call
└── xc_common
    └── IPI distante [asynchrone]
        └── fonction demandée [indirect]
            └── acquittement [asynchrone]
                └── appelant [asynchrone]
xc_sync
└── xc_common (voir ailleurs)
```

### Graphe Graphviz — Cross-call

```dot
digraph solaris_smp_ipi {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "xc_call" [fillcolor="#DBEAFE", penwidth=2];
  "xc_sync" [fillcolor="#DBEAFE", penwidth=2];
  "xc_call" -> "xc_common";
  "xc_sync" -> "xc_common";
  "xc_common" -> "IPI distante" [style=dashed, color="#B45309", label="asynchrone"];
  "IPI distante" -> "fonction demandée" [style=dashed, color="#2563EB", label="indirect"];
  "fonction demandée" -> "acquittement" [style=dashed, color="#B45309", label="asynchrone"];
  "acquittement" -> "appelant" [style=dashed, color="#B45309", label="asynchrone"];
}
```

### Arborescence haut niveau → bas niveau (sélection) — Cohérence TLB

```text
as_unmap
└── segvn_unmap
    └── HAT unload [concept / à vérifier]
        ├── invalidation locale [concept / à vérifier]
        └── cross-call selon mapping [concept / à vérifier]
            └── invalidation distante [asynchrone]
                └── réutilisation sûre [concept / à vérifier]
```

### Graphe Graphviz — Cohérence TLB

```dot
digraph solaris_smp_tlb {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "as_unmap" [fillcolor="#DBEAFE", penwidth=2];
  "as_unmap" -> "segvn_unmap";
  "segvn_unmap" -> "HAT unload" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "HAT unload" -> "invalidation locale" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "HAT unload" -> "cross-call selon mapping" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "cross-call selon mapping" -> "invalidation distante" [style=dashed, color="#B45309", label="asynchrone"];
  "invalidation distante" -> "réutilisation sûre" [style=dotted, color="#64748B", label="concept / à vérifier"];
}
```

**Gestion des événements.** Les réveils et demandes de préemption peuvent cibler un CPU distant. Une IPI est une notification matérielle ; la publication des données et la synchronisation d'achèvement doivent être explicites. Une invalidation doit être terminée avant réutilisation dangereuse d'une page.

**Invariants et pièges.** Respecter l'ordre mémoire, l'affinité, le contexte d'interruption et l'état online/offline. Ne pas attendre un CPU tout en tenant un verrou dont il a besoin. Vérifier le protocole HAT plutôt que supposer un flush global.

**Exercice de lecture.** Lire start_other_cpus et xc_common ; comparer xc_call/xc_sync et repérer cpu_resched dans les chemins de remise en file.

---

<a id="20-memory-map"></a>

## Memory Map — mémoire physique, virtuelle et MMIO

**Problème technique.** Comment distinguer une adresse physique, une adresse virtuelle et une adresse visible par un périphérique ?

**Théorie.** La carte physique du boot décrit RAM et régions réservées ; memlist et page_t participent à sa gestion. L'espace virtuel d'un processus contient des segments, et le noyau ses propres mappings. Les limites exactes varient selon architecture, mode 32/64 bits, taille installée et configuration ; ne pas importer des constantes NT. Les tables de pages et le TLB traduisent l'adresse virtuelle. Les BAR PCI représentent des ressources de bus ; DDI les mappe avec des attributs de cache et d'ordre adaptés. DMA peut utiliser une traduction différente.

**Structures à inspecter :** `memlist, page_t, as_t, seg_t, hat_t, ddi_acc_handle_t, ddi_dma_cookie_t`.

**Sources :** [i86pc/os/startup.c](usr/src/uts/i86pc/os/startup.c) · [common/os/memlist_new.c](usr/src/uts/common/os/memlist_new.c) · [common/vm/as.h](usr/src/uts/common/vm/as.h) · [common/vm/page.h](usr/src/uts/common/vm/page.h) · [common/vm/hat.h](usr/src/uts/common/vm/hat.h) · [common/vm/seg_vn.c](usr/src/uts/common/vm/seg_vn.c) · [i86pc/os/pci_cfgspace.c](usr/src/uts/i86pc/os/pci_cfgspace.c) · [common/os/sunddi.c](usr/src/uts/common/os/sunddi.c).

### Arborescence haut niveau → bas niveau (sélection) — Initialisation de la carte

```text
boot / régions physiques
└── startup_memlist [concept / à vérifier]
    ├── startup_build_mem_nodes
    └── page_lock_init
startup
└── startup_vm
    ├── hat_kern_alloc
    ├── hat_kern_setup
    ├── seg_attach
    └── as_setprot
```

### Graphe Graphviz — Initialisation de la carte

```dot
digraph solaris_memorymap_boot {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "boot / régions physiques" [fillcolor="#DBEAFE", penwidth=2];
  "startup" [fillcolor="#DBEAFE", penwidth=2];
  "boot / régions physiques" -> "startup_memlist" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "startup_memlist" -> "startup_build_mem_nodes";
  "startup_memlist" -> "page_lock_init";
  "startup" -> "startup_vm";
  "startup_vm" -> "hat_kern_alloc";
  "startup_vm" -> "hat_kern_setup";
  "startup_vm" -> "seg_attach";
  "startup_vm" -> "as_setprot";
}
```

### Arborescence haut niveau → bas niveau (sélection) — Traduction virtuelle

```text
adresse virtuelle
└── TLB / tables [concept / à vérifier]
    ├── adresse physique RAM [concept / à vérifier]
    └── faute CPU [asynchrone]
        └── as_fault [concept / à vérifier]
            └── opération segment [indirect]
                └── segvn_faultpage [concept / à vérifier]
                    └── hat_memload
                        └── TLB / tables [concept / à vérifier] (voir ailleurs)
```

### Graphe Graphviz — Traduction virtuelle

```dot
digraph solaris_memorymap_translation {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "adresse virtuelle" [fillcolor="#DBEAFE", penwidth=2];
  "adresse virtuelle" -> "TLB / tables" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "TLB / tables" -> "adresse physique RAM" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "TLB / tables" -> "faute CPU" [style=dashed, color="#B45309", label="asynchrone"];
  "faute CPU" -> "as_fault" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "as_fault" -> "opération segment" [style=dashed, color="#2563EB", label="indirect"];
  "opération segment" -> "segvn_faultpage" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "segvn_faultpage" -> "hat_memload";
  "hat_memload" -> "TLB / tables" [style=dotted, color="#64748B", label="concept / à vérifier"];
}
```

### Arborescence haut niveau → bas niveau (sélection) — MMIO et DMA

```text
BAR PCI
└── ddi_regs_map_setup [concept / à vérifier]
    └── ddi_map
        └── mapping MMIO [indirect]
            └── registres du périphérique [concept / à vérifier]
buffer RAM
└── ddi_dma_alloc_handle [concept / à vérifier]
    └── mapping DMA / cookies [indirect]
        └── adresse bus [concept / à vérifier]
```

### Graphe Graphviz — MMIO et DMA

```dot
digraph solaris_memorymap_mmio {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "BAR PCI" [fillcolor="#DBEAFE", penwidth=2];
  "buffer RAM" [fillcolor="#DBEAFE", penwidth=2];
  "BAR PCI" -> "ddi_regs_map_setup" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "ddi_regs_map_setup" -> "ddi_map";
  "ddi_map" -> "mapping MMIO" [style=dashed, color="#2563EB", label="indirect"];
  "mapping MMIO" -> "registres du périphérique" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "buffer RAM" -> "ddi_dma_alloc_handle" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "ddi_dma_alloc_handle" -> "mapping DMA / cookies" [style=dashed, color="#2563EB", label="indirect"];
  "mapping DMA / cookies" -> "adresse bus" [style=dotted, color="#64748B", label="concept / à vérifier"];
}
```

**Gestion des événements.** Les fautes déclenchent une résolution, les changements de mapping peuvent exiger une invalidation TLB, et les périphériques signalent une fin DMA distincte. Un MMIO n'est pas une page RAM ordinaire pouvant être évincée ou copiée librement.

**Invariants et pièges.** Ne pas additionner des espaces d'adresses incompatibles. Les accès MMIO passent par les helpers appropriés ; une adresse de cookie DMA n'est pas un pointeur. Vérifier les attributs et permissions de page.

**Exercice de lecture.** Repérer les listes initialisées par startup_memlist et les mappings de startup_vm ; dans une VM de test, comparer les vues mdb du processus et du noyau avec prtconf et la mémoire physique.

---

<a id="21-mais-si-gaspard"></a>

## Mais si Gaspard ? — Construire nos propres composants Solaris-like

**Problème technique.** Comment transformer la lecture en expérimentations contrôlées sans modifier un noyau de production ?

**Théorie.** Préparer une VM isolée avec snapshot, console de secours, sources et environnement de build correspondant à la révision. Trois ateliers progressifs : (A) pseudo-périphérique char avec soft state, minor node et read/ioctl ; ensuite PCI émulé, mapping des registres, interruption et éventuellement DMA ; (B) système de fichiers minimal avec vfsops/vnodeops, montage et répertoire racine en mémoire ; (C) disque RAM avec strategy et biodone, puis pilote d'un contrôleur émulé en utilisant le contrat SCSI ou autre bus approprié. Ne jamais tester une écriture brute sur un disque réel contenant des données. Ces plans ne sont pas des drivers compilables.

**Structures à inspecter :** `dev_ops, cb_ops, dev_info_t, ddi_acc_handle_t, vfsops_t, vnodeops_t, buf_t`.

**Sources :** [common/io/ramdisk.c](usr/src/uts/common/io/ramdisk.c) · [common/io/gen_drv.c](usr/src/uts/common/io/gen_drv.c) · [common/os/sunddi.c](usr/src/uts/common/os/sunddi.c) · [common/fs/tmpfs](usr/src/uts/common/fs/tmpfs) · [common/fs/vnode.c](usr/src/uts/common/fs/vnode.c) · [common/fs/vfs.c](usr/src/uts/common/fs/vfs.c) · [common/io/scsi/targets/sd.c](usr/src/uts/common/io/scsi/targets/sd.c) · [common/io/scsi/adapters](usr/src/uts/common/io/scsi/adapters).

### Arborescence haut niveau → bas niveau (sélection) — Atelier PCI

```text
attach
└── soft state [concept / à vérifier]
    └── ddi_regs_map_setup [concept / à vérifier]
        └── ddi_map
mapping valide
└── installer handler [concept / à vérifier]
    └── activer périphérique [concept / à vérifier]
IRQ
└── handler [indirect]
detach
└── désactiver / drainer [concept / à vérifier]
    └── libérer ressources [concept / à vérifier]
```

### Graphe Graphviz — Atelier PCI

```dot
digraph solaris_lab_pci {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "attach" [fillcolor="#DBEAFE", penwidth=2];
  "mapping valide" [fillcolor="#DBEAFE", penwidth=2];
  "IRQ" [fillcolor="#DBEAFE", penwidth=2];
  "detach" [fillcolor="#DBEAFE", penwidth=2];
  "attach" -> "soft state" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "soft state" -> "ddi_regs_map_setup" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "ddi_regs_map_setup" -> "ddi_map";
  "mapping valide" -> "installer handler" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "installer handler" -> "activer périphérique" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "IRQ" -> "handler" [style=dashed, color="#2563EB", label="indirect"];
  "detach" -> "désactiver / drainer" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "désactiver / drainer" -> "libérer ressources" [style=dotted, color="#64748B", label="concept / à vérifier"];
}
```

### Arborescence haut niveau → bas niveau (sélection) — Atelier VFS

```text
module FS
└── enregistrer vfsops [concept / à vérifier]
mount
└── VFS_MOUNT [indirect]
    └── construire racine [indirect]
lookup
└── VOP_LOOKUP [indirect]
    └── vnode référencé [concept / à vérifier]
read
└── VOP_READ
unmount
└── contrôle des références [concept / à vérifier]
```

### Graphe Graphviz — Atelier VFS

```dot
digraph solaris_lab_fs {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "module FS" [fillcolor="#DBEAFE", penwidth=2];
  "mount" [fillcolor="#DBEAFE", penwidth=2];
  "lookup" [fillcolor="#DBEAFE", penwidth=2];
  "read" [fillcolor="#DBEAFE", penwidth=2];
  "unmount" [fillcolor="#DBEAFE", penwidth=2];
  "module FS" -> "enregistrer vfsops" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "mount" -> "VFS_MOUNT" [style=dashed, color="#2563EB", label="indirect"];
  "VFS_MOUNT" -> "construire racine" [style=dashed, color="#2563EB", label="indirect"];
  "lookup" -> "VOP_LOOKUP" [style=dashed, color="#2563EB", label="indirect"];
  "VOP_LOOKUP" -> "vnode référencé" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "read" -> "VOP_READ";
  "unmount" -> "contrôle des références" [style=dotted, color="#64748B", label="concept / à vérifier"];
}
```

### Arborescence haut niveau → bas niveau (sélection) — Atelier disque RAM

```text
rd_attach
├── ddi_soft_state_zalloc
└── ddi_create_minor_node
strategy
└── rd_strategy [indirect]
    ├── ddi_get_soft_state
    ├── mutex_enter
    └── biodone
biowait
└── fin de requête [asynchrone]
detach
└── drain et libération [concept / à vérifier]
```

### Graphe Graphviz — Atelier disque RAM

```dot
digraph solaris_lab_disk {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "rd_attach" [fillcolor="#DBEAFE", penwidth=2];
  "strategy" [fillcolor="#DBEAFE", penwidth=2];
  "biowait" [fillcolor="#DBEAFE", penwidth=2];
  "detach" [fillcolor="#DBEAFE", penwidth=2];
  "rd_attach" -> "ddi_soft_state_zalloc";
  "rd_attach" -> "ddi_create_minor_node";
  "strategy" -> "rd_strategy" [style=dashed, color="#2563EB", label="indirect"];
  "rd_strategy" -> "ddi_get_soft_state";
  "rd_strategy" -> "mutex_enter";
  "rd_strategy" -> "biodone";
  "biowait" -> "fin de requête" [style=dashed, color="#B45309", label="asynchrone"];
  "detach" -> "drain et libération" [style=dotted, color="#64748B", label="concept / à vérifier"];
}
```

**Gestion des événements.** Atelier PCI : compter les IRQ et simuler une erreur ; atelier FS : faire échouer lookup et tester mount/unmount avec références ouvertes ; atelier disque : tester transfert hors limites, résidu, complétion exactement une fois et échec d'I/O. Le retrait doit drainer les callbacks avant libération.

**Invariants et pièges.** À chaque étape définir rollback et ordre des ressources. Commencer sans DMA, sans écriture sur disque réel, et sans concurrence complexe. Ne pas remplacer un driver système existant ; employer un module expérimental distinct.

**Exercice de lecture.** Critères : attach/detach répétés, erreurs contrôlées, tests concurrents, aucun blocage, absence de fuite détectable. Documenter les contrats d'ABI et le contexte d'exécution de chaque callback.

---

<a id="14-transversal"></a>

## 20. Scénario transversal : IRQ → I/O → événement → scheduler

**Problème technique.** Comment une lecture bloquante reprend-elle après une interruption sur un autre CPU ?

**Théorie.** Scénario pédagogique : T1 soumet une lecture via VOP_READ. Le FS peut lancer une I/O bloc ; si le résultat n'est pas disponible, le thread attend. La carte ou le disque signale une interruption. Le handler ou un callback différé met à jour le résultat, complète le buf ou la requête privée, puis réveille le waiter. Le dispatcher rend le thread exécutable et peut le choisir plus tard. T1 vérifie le résultat et reprend le syscall. Un cache hit peut éviter la totalité de la branche matérielle. Un chemin ZFS comporte en plus les dépendances ZIO et son attente propre.

**Structures à inspecter :** `buf_t, zio_t, kcondvar_t, kthread_t, cpu_t, uio_t`.

**Sources :** [common/syscall/rw.c](usr/src/uts/common/syscall/rw.c) · [common/os/bio.c](usr/src/uts/common/os/bio.c) · [common/io/scsi/targets/sd.c](usr/src/uts/common/io/scsi/targets/sd.c) · [i86pc/os/intr.c](usr/src/uts/i86pc/os/intr.c) · [common/os/condvar.c](usr/src/uts/common/os/condvar.c) · [common/disp/disp.c](usr/src/uts/common/disp/disp.c) · [common/fs/zfs/zio.c](usr/src/uts/common/fs/zfs/zio.c).

### Arborescence haut niveau → bas niveau (sélection) — Lecture bloquante et reprise

```text
T1
└── read [concept / à vérifier]
    ├── getf
    └── VOP_READ
        └── stratégie bloc [indirect]
            ├── sdstrategy [indirect]
            └── biowait [concept / à vérifier]
                └── T1 endormi [concept / à vérifier]
IRQ
└── do_interrupt [ASM]
    └── dispatch_hilevel
        └── handler / callback [indirect]
            └── biodone [concept / à vérifier]
                └── T1 réveillable [asynchrone]
                    └── file runnable [concept / à vérifier]
                        └── disp [concept / à vérifier]
                            └── thread_onproc
                                └── T1 reprend / résultat [concept / à vérifier]
cv_wait
└── swtch
    └── disp (voir ailleurs)
```

### Graphe Graphviz — Lecture bloquante et reprise

```dot
digraph solaris_transversal {
  graph [rankdir=LR, bgcolor="white", pad=0.25, nodesep=0.3, ranksep=0.6];
  node [shape=box, style="rounded,filled", fillcolor="#EFF6FF", color="#45627C", fontname="Helvetica", fontsize=10];
  edge [fontname="Helvetica", fontsize=9, color="#334155"];
  "T1" [fillcolor="#DBEAFE", penwidth=2];
  "IRQ" [fillcolor="#DBEAFE", penwidth=2];
  "cv_wait" [fillcolor="#DBEAFE", penwidth=2];
  "T1" -> "read" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "read" -> "getf";
  "read" -> "VOP_READ";
  "VOP_READ" -> "stratégie bloc" [style=dashed, color="#2563EB", label="indirect"];
  "stratégie bloc" -> "sdstrategy" [style=dashed, color="#2563EB", label="indirect"];
  "stratégie bloc" -> "biowait" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "biowait" -> "T1 endormi" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "IRQ" -> "do_interrupt" [color="#7C3AED", label="ASM"];
  "do_interrupt" -> "dispatch_hilevel";
  "dispatch_hilevel" -> "handler / callback" [style=dashed, color="#2563EB", label="indirect"];
  "handler / callback" -> "biodone" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "biodone" -> "T1 réveillable" [style=dashed, color="#B45309", label="asynchrone"];
  "T1 réveillable" -> "file runnable" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "file runnable" -> "disp" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "disp" -> "thread_onproc";
  "thread_onproc" -> "T1 reprend / résultat" [style=dotted, color="#64748B", label="concept / à vérifier"];
  "cv_wait" -> "swtch";
  "swtch" -> "disp";
}
```

**Gestion des événements.** Le graphe est volontairement un scénario, et non une pile d'appels. L'IRQ, la fin de DMA, la complétion, le réveil et l'élection du thread sont des événements distincts. Un event port n'est pas requis pour la lecture bloquante.

**Invariants et pièges.** Ne pas tenir un verrou nécessaire au producteur en dormant ; publier l'état avant le réveil et traiter l'erreur. Le thread réveillé peut attendre encore ; un signal n'est pas la preuve de succès matériel.

**Exercice de lecture.** Construire deux traces, cache hit et cache miss, puis identifier les points de blocage. Comparer biowait/biodone avec zio_wait et le chemin cv_wait/swtch.

---

<a id="15-outils"></a>

## 21. Générer les SVG et approfondir

Les 32 graphes DOT figurent dans ce fichier Markdown unique. Pour produire les fichiers .dot et .svg localement, installer Graphviz et Python 3, puis exécuter depuis la racine :

```bash
python3 - <<'PY'
from pathlib import Path
import re, subprocess
source = Path("OPENSOLARIS_ARCHITECTURE.md").read_text(encoding="utf-8")
out = Path("graphviz")
out.mkdir(exist_ok=True)
for block in re.findall(r"```dot\n(.*?)\n```", source, re.S):
    name = re.search(r"^digraph\s+(\w+)", block).group(1)
    dot = out / (name + ".dot")
    svg = out / (name + ".svg")
    dot.write_text(block + "\n", encoding="utf-8")
    subprocess.run(["dot", "-Tsvg", str(dot), "-o", str(svg)], check=True)
    print(svg)
PY
```

### Navigation et extraction d'appels

```bash
cd usr/src/uts
rg -n '^(copen|getf|vn_openat|vn_rele)\s*\(' common
rg -n 'as_fault|segvn_fault|hat_memload' common/vm i86pc
rg -n 'cv_wait|turnstile_block|setbackdq|swtch' common
rg -n 'VOP_READ|VOP_WRITE|biodone|biowait' common
rg -n 'zio_wait|vdev_disk_io_start|dmu_tx_assign' common/fs/zfs
rg -n 'xc_call|xc_sync|do_interrupt' i86pc
```

Utiliser ripgrep, ctags, cscope ou clangd avec les commandes de compilation de la configuration réelle. Les Makefile historiques, outils de construction et en-têtes générés sont des prérequis ; une base synthétique n'est pas une preuve de compilation. Consulter [uts/README](usr/src/uts/README), [Makefile.master](usr/src/Makefile.master) et [usr/src/tools](usr/src/tools). Ne pas supposer qu'un build avec GCC moderne suffit.

### Programme de lecture conseillé

| Étape | Lecture | Question de contrôle |
|---|---|---|
| 1 | Descripteurs, vnodes et événements | Comment une référence survit-elle à close ? |
| 2 | Wait, scheduler, mutex | Comment un thread se bloque et reprend ? |
| 3 | Syscall et sécurité | Quel credential autorise l'opération ? |
| 4 | VM et Memory Map | Comment résoudre une faute ? |
| 5 | Interruptions et I/O | Qui complète un buf ? |
| 6 | Cache et stockage | Quand une écriture est-elle durable ? |
| 7 | DDI, réseau et pilotes | Comment les callbacks relient-ils les couches ? |
| 8 | Boot, SMP et HAL | Quelles dépendances sont disponibles ? |
| 9 | Atelier Gaspard | Comment valider les invariants dans une VM ? |

### Références externes (compléments, pas preuves du code historique)

- [illumos source](https://github.com/illumos/illumos-gate) — descendant du code ON, susceptible de différer.
- [Oracle Solaris documentation](https://docs.oracle.com/en/operating-systems/solaris.html) — contrats et manuels de versions potentiellement ultérieures.
- [Graphviz — langage DOT](https://graphviz.org/doc/info/lang.html).
- *Solaris Internals*, 2e édition, McDougall et Mauro — contexte historique.

**Limites :** parcours représentatifs, pas une analyse exhaustive de tous les corps, ni une validation dynamique sur le noyau. Les 32 graphes sont structurés pour génération SVG ; les tests du site sont séparés. Les relations indirectes et conceptuelles doivent être confirmées dans la configuration étudiée.
