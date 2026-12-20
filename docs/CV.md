# Présentation CV / entretien — LVM Studio

> Règle d'honnêteté : décrire le projet comme **en développement (alpha)**,
> jamais comme un produit fini. Un recruteur technique respecte un projet
> réel et bien structuré plus qu'un projet gonflé.

## Ligne CV (français)

**LVM Studio — outil graphique de gestion LVM sous Linux (projet personnel, en développement)**
Conception d'une application Python (PySide6) qui visualise l'arborescence
Disque → PV → VG → LV et génère des plans de commandes LVM validés
(`pvcreate`, `vgcreate`, `lvcreate`, `lvextend --resizefs`, snapshots)
avec aperçu avant exécution. Architecture « plan / apply » inspirée des
outils d'infrastructure, modèle de sécurité (protection du disque système,
confirmation explicite, moindre privilège via polkit), tests unitaires et
CI GitHub Actions. Dépôt : github.com/um7186447-hub/lvm-studio

## CV line (English)

**LVM Studio — safety-first graphical LVM manager for Linux (personal project, in development)**
Python/PySide6 desktop tool that visualises Disk → PV → VG → LV storage and
builds validated LVM command plans (create/extend/snapshot) with full preview
before execution. Plan/apply architecture, security model (system-disk
protection, typed confirmation, polkit least privilege), unit tests and
GitHub Actions CI. Repo: github.com/um7186447-hub/lvm-studio

## Compétences démontrées

- Administration système Linux : LVM (PV/VG/LV, snapshots, resize), filesystems, fstab
- Python : architecture modulaire, validation d'entrées, parsing JSON (`lsblk`, `pvs/vgs/lvs`)
- Sécurité : moindre privilège, prévention d'injection, confirmation des opérations destructives
- Ingénierie logicielle : Git, CI, tests, documentation, versioning (SemVer, changelog)

## Points à savoir expliquer en entretien

1. Pourquoi LVM plutôt que des partitions classiques (redimensionnement, snapshots, pools).
2. Le modèle plan/apply : séparer la décision de l'exécution.
3. Pourquoi des listes d'arguments plutôt que des chaînes shell (injection).
4. Comment tester sans risque : loop devices et VM, jamais un vrai disque.
5. La limite actuelle (aperçu seulement) et la feuille de route vers l'exécution gardée.
