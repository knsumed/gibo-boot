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

## Préparer la clé (depuis un PC qui marche)

1. Installer Ventoy sur la clé avec l'outil officiel, option **Secure Boot activée**
   (Options > Secure Boot Support). ⚠ Cela efface la clé.
2. Copier sur la clé : une ISO **Windows 11**, une ISO **[SystemRescue](https://www.system-rescue.org)**
   (contient Python, tkinter, smartctl, memtester, ntfs-3g, efibootmgr) et, si voulu, Ubuntu
   (pour la mise à jour du BIOS par fwupd) et Memtest86+.
3. Copier le dossier **`gibo`** de ce dépôt à la racine de la clé.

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
| Disque | SMART, secteurs réalloués, usure NVMe, disque absent | non : sauvegarder et remplacer |
| RAM | test rapide memtester | non : remplacer la barrette |
| Secure Boot | désactivé, clés effacées | non : réglage du BIOS, gibo dit quoi faire et ouvre le BIOS |
| BIOS / carte mère | modèle, version, pile CMOS vide, erreurs matérielles, température | mise à jour du BIOS par fwupd, avec confirmation |
| BitLocker | partition chiffrée | non : il faut la clé de récupération |

La liste des messages d'erreur reconnus : `python3 gibo.py --liste-erreurs`.

## Limites à connaître

- Une panne matérielle (carte mère, RAM, disque mort) se **détecte** mais ne se répare pas par logiciel.
- Si le PC n'affiche rien du tout (pas de POST), aucune clé ne peut démarrer : voir `--erreur "écran noir"`.
- Le Secure Boot se réactive dans le BIOS, pas depuis un système ; gibo indique la manipulation.
- La mise à jour du BIOS ne marche que si le fabricant publie sur LVFS ; sinon gibo donne la marche manuelle.

## Tests

```sh
python3 -m unittest discover -s tests
```
