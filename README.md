# Gibo-boot

Clé USB de dépannage : plusieurs ISO au choix au démarrage, plus un outil qui
**détecte les pannes d'un PC qui ne démarre plus et répare ce qui est réparable**.

## Comment c'est fait

- **Le démarrage multi-ISO, c'est [Ventoy](https://www.ventoy.net)** (UEFI + BIOS, Secure Boot,
  ISO Windows et Linux). Le réécrire prendrait des mois pour un résultat moins fiable ;
  la seule contrainte étant « ça doit marcher », gibo s'appuie dessus.
- **`gibo/gibo.py`** : fenêtre de diagnostic/réparation, à lancer depuis un Linux live démarré sur la clé.
- **`gibo/gibo-repair.cmd`** : réparation de Windows (chkdsk, sfc, DISM, bcdboot), à lancer depuis
  l'ISO Windows. Ces outils n'existent que côté Windows, d'où les deux fichiers.

## Installer (depuis un PC qui marche)

Télécharger l'archive de son système, l'extraire, brancher la clé USB :

| Système | Téléchargement |
|---|---|
| Windows | [gibo-boot-windows.zip](https://github.com/knsumed/gibo-boot/raw/main/dist/gibo-boot-windows.zip) |
| Linux | [gibo-boot-linux.tar.xz](https://github.com/knsumed/gibo-boot/raw/main/dist/gibo-boot-linux.tar.xz) (`tar -xf gibo-boot-linux.tar.xz`) |

Puis, dans le dossier `gibo-boot` extrait :

- **Windows** : double-cliquer **`install.bat`**. La fenêtre Ventoy s'ouvre : choisir la clé, cliquer *Install*, fermer.
- **Linux** : `sh install.sh`, puis taper le nom de la clé (ex. `/dev/sdb`) et confirmer.

⚠ La première installation **efface la clé**. Si Ventoy y est déjà, il est seulement mis à jour et les ISO restent.
L'installateur télécharge Ventoy (vérifié par son empreinte SHA-256), l'installe avec le Secure Boot,
puis copie le dossier `gibo` sur la clé.

Ensuite, copier sur la clé une ISO **Windows 11** et une ISO **[SystemRescue](https://www.system-rescue.org)**
(elle contient tout ce dont gibo a besoin). En option : Ubuntu (mise à jour du BIOS par fwupd) et Memtest86+.

Premier démarrage avec Secure Boot actif : Ventoy affiche un écran bleu « Enroll key from disk » ;
choisir la clé `ENROLL_THIS_KEY_IN_MOKMANAGER.cer`, une seule fois par PC.

## Dépanner le PC

**Étape 1 — diagnostic (SystemRescue).** Démarrer sur la clé, choisir SystemRescue, taper `startx`,
ouvrir un terminal :

```sh
mkdir -p /mnt/cle && mount /dev/disk/by-label/Ventoy /mnt/cle
python3 /mnt/cle/gibo/gibo.py
```

Bouton **Analyser** (réparation automatique cochée par défaut). Cliquer une ligne affiche son détail
complet. Le champ **Erreur** explique un message vu à l'écran (`0xc000000e`, `INACCESSIBLE_BOOT_DEVICE`…).
Sans écran graphique : `python3 gibo.py --texte`. Un journal `gibo.log` est écrit sur la clé.

**Étape 2 — réparer Windows (ISO Windows).** Démarrer sur l'ISO Windows 11, puis
*Réparer l'ordinateur > Dépannage > Invite de commandes* (ou Maj+F10), et taper :

```bat
for %d in (C D E F G H I J K) do @if exist %d:\gibo\gibo-repair.cmd %d:\gibo\gibo-repair.cmd
```

## Ce que gibo détecte et répare

| Élément | Détecté | Réparé automatiquement |
|---|---|---|
| Partition EFI / chargeur Windows | fichiers manquants, erreurs FAT, entrée firmware absente | fsck, chargeur de secours, entrée « Windows Boot Manager » |
| BCD / fichiers système Windows | BCD ou winload manquant, registre vide | par `gibo-repair.cmd` : chkdsk, sfc, annulation des mises à jour en attente, bcdboot |
| Partition NTFS | illisible | ntfsfix |
| Disque | SMART, secteurs réalloués, usure NVMe, disque absent | secteurs défectueux neutralisés (`gibo-repair.cmd`, analyse de surface) ; disque mourant copié sur un disque neuf (bouton « Cloner un disque ») |
| RAM | test rapide memtester | non : retirer la barrette fautive, le PC repart avec les autres |
| Secure Boot | désactivé, clés effacées | non : réglage du BIOS, gibo dit quoi faire et ouvre le BIOS |
| BIOS / carte mère | modèle, version, pile CMOS vide, erreurs matérielles, température | mise à jour du BIOS par fwupd, avec confirmation |
| BitLocker | partition chiffrée | non : il faut la clé de récupération |

La liste des messages d'erreur reconnus : `python3 gibo.py --liste-erreurs`.

## Limites à connaître

- Un composant cassé (carte mère, barrette de RAM, disque qui ne répond plus du tout) se **détecte** mais aucun
  logiciel ne le répare : gibo dit lequel changer. Ce qui se rattrape par logiciel, gibo le fait : secteurs
  défectueux, copie d'un disque mourant, mise à jour du BIOS, réglages.
- Le clonage efface le disque de destination. Gibo refuse une destination plus petite, montée, ou qui est la clé.
- Si le PC n'affiche rien du tout (pas de POST), aucune clé ne peut démarrer : voir `--erreur "écran noir"`.
- Le Secure Boot se réactive dans le BIOS, pas depuis un système ; gibo indique la manipulation.
- La mise à jour du BIOS ne marche que si le fabricant publie sur LVFS ; sinon gibo donne la marche manuelle.

## Tests et archives

Après une modification, `sh dist.sh` refabrique les deux archives du dossier `dist/`.

```sh
python3 -m unittest discover -s tests
```
