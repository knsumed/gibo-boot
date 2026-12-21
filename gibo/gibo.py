#!/usr/bin/env python3
"""Gibo-boot : diagnostic et réparation d'un PC qui ne démarre plus.

À lancer en root depuis un Linux live démarré sur la clé :  sudo python3 gibo.py
Options : --texte (sans fenêtre)  --sans-reparer  --erreur "0xc000000e"  --liste-erreurs
          --cloner /dev/SOURCE /dev/DESTINATION (copie un disque mourant sur un disque neuf)
"""
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Callable, Optional

OK, INFO, WARN, BAD = "OK", "INFO", "ATTENTION", "PROBLEME"
EFI_GUID = "8be4df61-93ca-11d2-aa0d-00e098032b8c"
ESP_TYPE = "c12a7328-f81f-11d2-ba4b-00a0c93ec93b"
CMD = "lancer gibo-repair.cmd depuis l'ISO Windows (voir README)"
ICI = os.path.dirname(os.path.abspath(__file__))


@dataclass
class Result:
    nom: str
    etat: str
    detail: str
    reparer: Optional[Callable[[], str]] = None


def run(*cmd, timeout=900):
    """-> (code, sortie). code None si l'outil n'existe pas sur ce Linux."""
    if not shutil.which(cmd[0]):
        return None, f"outil absent : {cmd[0]}"
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout)
        return p.returncode, (p.stdout + p.stderr).strip()
    except subprocess.TimeoutExpired:
        return 1, "délai dépassé"


def lire(chemin, binaire=False):
    try:
        with open(chemin, "rb" if binaire else "r") as f:
            return f.read() if binaire else f.read().strip()
    except OSError:
        return None


@contextmanager
def monte(dev, opts="ro"):
    """Monte dev dans un dossier temporaire ; donne None si le montage échoue."""
    d = tempfile.mkdtemp(prefix="gibo-")
    code, _ = run("mount", "-o", opts, dev, d)
    if code != 0:  # le pilote noyau ntfs3 refuse certains volumes abîmés que ntfs-3g accepte
        code, _ = run("mount", "-t", "ntfs-3g", "-o", opts, dev, d)
    try:
        yield d if code == 0 else None
    finally:
        if code == 0:
            run("umount", d)
        os.rmdir(d)


# ---------- Fonctions pures (testées dans tests/) ----------

def efi_flag(data):
    """Une variable EFI = 4 octets d'attributs + la valeur."""
    return None if not data or len(data) < 5 else data[4] == 1


def secure_boot_verdict(sb, setup):
    if setup:
        return BAD, ("Clés Secure Boot effacées (Setup Mode). Dans le BIOS : Secure Boot > "
                     "« Restore/Install factory default keys », puis activer Secure Boot.")
    if sb:
        return OK, "Secure Boot activé"
    if sb is None:
        return INFO, "État illisible (firmware sans Secure Boot ?)"
    return WARN, ("Secure Boot désactivé. Dans le BIOS : désactiver CSM/Legacy, restaurer les clés "
                  "d'usine, activer Secure Boot (bouton « Ouvrir le BIOS »).")


def smart_verdict(j):
    bad, warn = [], []
    if j.get("smart_status", {}).get("passed") is False:
        bad.append("SMART annonce une panne imminente")
    for a in j.get("ata_smart_attributes", {}).get("table", []):
        v = a.get("raw", {}).get("value", 0)
        if a.get("id") in (5, 197, 198) and v > 0:
            warn.append(f"{a.get('name')}={v}")
    n = j.get("nvme_smart_health_information_log", {})
    if n.get("critical_warning"):
        bad.append("alerte critique NVMe")
    if n.get("media_errors"):
        warn.append(f"erreurs média={n['media_errors']}")
    if n.get("percentage_used", 0) >= 90:
        warn.append(f"usure {n['percentage_used']} %")
    if bad:
        return BAD, "; ".join(bad + warn) + ". Disque mourant : le copier sur un disque neuf (bouton « Cloner un disque »)."
    if warn:
        return WARN, ("; ".join(warn) + ". Secteurs défectueux : gibo-repair.cmd avec l'analyse de surface les "
                      "neutralise ; si ça empire, bouton « Cloner un disque ».")
    if "smart_status" not in j:
        return INFO, "SMART illisible sur ce disque"
    return OK, "SMART : disque sain"


def disques_internes(lsblk):
    """Disques hors USB/amovibles (donc hors la clé elle-même)."""
    return [d for d in lsblk.get("blockdevices", [])
            if d.get("type") == "disk" and d.get("tran") != "usb"
            and not str(d.get("path", "")).startswith("/dev/zram")
            and str(d.get("rm")).lower() not in ("true", "1")]


def verifier_clone(src, dst, lsblk):
    """-> message d'erreur, ou None si copier src sur dst est possible."""
    d = {x.get("path"): x for x in lsblk.get("blockdevices", []) if x.get("type") == "disk"}
    if src not in d or dst not in d:
        return "Disque inconnu. Disques présents : " + ", ".join(sorted(d))
    if src == dst:
        return "Source et destination identiques"
    if int(d[dst].get("size") or 0) < int(d[src].get("size") or 0):
        return "Le disque de destination est plus petit que la source"
    montes = [m for p in [d[dst]] + d[dst].get("children", []) for m in (p.get("mountpoints") or []) if m]
    if montes:
        return f"La destination est en cours d'utilisation ({montes[0]}) : c'est peut-être la clé gibo"
    return None


def pourcentage(texte):
    """Dernier « pct rescued: 12.34% » affiché par ddrescue, ou None."""
    m = re.findall(r"pct rescued:\s*([\d.]+)%", texte)
    return float(m[-1]) if m else None


def esp_verdict(i, entree_ok):
    """i : dict de inspecter_esp. -> (état, détail, réparable par gibo)."""
    if not i["montage"]:
        return BAD, "Partition EFI illisible (système de fichiers abîmé)", True
    if not i["loader"] or not i["bcd"]:
        manque = "bootmgfw.efi" if not i["loader"] else "BCD"
        return BAD, f"Chargeur Windows incomplet ({manque} manquant) : {CMD}", False
    soucis = []
    if i["fsck"]:
        soucis.append("erreurs FAT")
    if not i["fallback"]:
        soucis.append("chargeur de secours absent")
    if entree_ok is False:
        soucis.append("entrée « Windows Boot Manager » absente du firmware")
    if soucis:
        return WARN, "Démarrage Windows : " + ", ".join(soucis), True
    return OK, "Chargeur de démarrage Windows présent", False


# Messages vus à l'écran -> cause -> quoi faire. Complété au fil des pannes rencontrées.
ERREURS = [
    (r"c000000e|c000000f|c0000225|c0000034|c0000098|c000014c|c000000d|bootmgr|bcd",
     "Démarrage Windows (BCD/chargeur) abîmé ou introuvable",
     "Bouton « Analyser » (réparation automatique cochée), puis " + CMD + " (reconstruit le BCD avec bcdboot)."),
    (r"no boot|not found|introuvable|select proper|wasn.t found|aucun p.riph",
     "Le firmware ne trouve aucun système",
     "« Analyser » (réparation cochée) recrée l'entrée de démarrage. Si aucun disque n'est détecté : "
     "câble/disque mort, ou mode RAID/VMD à vérifier dans le BIOS."),
    (r"inaccessible.boot|0x7b\b|0000007b",
     "Windows ne lit plus son disque (pilote stockage, mode SATA changé, mise à jour ratée)",
     "Remettre le mode SATA/VMD du BIOS comme avant ; " + CMD + " (annule les mises à jour en attente)."),
    (r"c0000001|c000021a|critical.process|bad.system.config|0x74\b|c0000428|r.paration automatique|automatic repair",
     "Fichiers système ou registre Windows corrompus",
     CMD + " (chkdsk + sfc + DISM). Sinon, dans l'ISO Windows : Dépannage > Restauration du système."),
    (r"unmountable|ntfs.file|0xed\b|0x24\b",
     "Système de fichiers NTFS abîmé",
     "« Analyser » (réparation cochée) (ntfsfix), puis " + CMD + " (chkdsk /f)."),
    (r"c00000e9|c0000185|i/o|e/s",
     "Erreur de lecture disque (disque ou câble)",
     "Voir la ligne « Disque » de l'analyse (SMART). Rebrancher le câble/le SSD ; remplacer si SMART est mauvais."),
    (r"c0000017|badmemory",
     "Windows a marqué de la mémoire comme défectueuse",
     CMD + " (vide la liste badmemory), et tester la RAM avec l'ISO Memtest86+."),
    (r"memory.management|page.fault|whea|machine.check|0x124\b|clock.watchdog",
     "Panne matérielle probable : RAM, processeur, carte mère ou surchauffe",
     "Voir les lignes RAM / Température / Erreurs matérielles. Tester barrette par barrette. "
     "Aucun logiciel ne répare ça."),
    (r"bitlocker|recovery key|cl. de r.cup",
     "Disque chiffré BitLocker (souvent après un changement BIOS/Secure Boot)",
     "Récupérer la clé sur aka.ms/myrecoverykey (compte Microsoft) depuis un autre appareil."),
    (r"secure boot|invalid signature|security boot|violation",
     "Secure Boot refuse le chargeur (clés effacées ou chargeur modifié)",
     "BIOS : restaurer les clés d'usine du Secure Boot. Pour la clé Ventoy : enrôler sa clé au 1er démarrage."),
    (r"cmos|checksum|date.*heure|time.*date",
     "Pile de la carte mère (CR2032) vide : le BIOS perd ses réglages",
     "Remplacer la pile, puis refaire les réglages (UEFI, Secure Boot, mode SATA)."),
    (r"bip|beep|.cran noir|no post|no display|black screen",
     "La carte mère ne passe pas son auto-test (POST)",
     "Panne matérielle : réinsérer la RAM, tester une seule barrette, débrancher les périphériques, "
     "vider le CMOS (retirer la pile 1 min). Gibo ne peut pas démarrer dans ce cas."),
]


def chercher_erreur(texte):
    t = texte.lower()
    return [(cause, action) for motif, cause, action in ERREURS if re.search(motif, t)]


# ---------- Vérifications ----------

def uefi():
    return os.path.isdir("/sys/firmware/efi")


def check_demarrage():
    if uefi():
        return Result("Mode de démarrage", OK, "UEFI")
    return Result("Mode de démarrage", WARN, "BIOS hérité (Legacy/CSM). Windows 11 exige l'UEFI : "
                  "redémarrer la clé en mode UEFI, sinon Secure Boot et le firmware ne sont pas vérifiables.")


def check_secure_boot():
    v = lambda nom: efi_flag(lire(f"/sys/firmware/efi/efivars/{nom}-{EFI_GUID}", binaire=True))
    return Result("Secure Boot", *secure_boot_verdict(v("SecureBoot"), v("SetupMode")))


def carte():
    d = lambda f: lire(f"/sys/class/dmi/id/{f}") or "?"
    return f"{d('board_vendor')} {d('board_name')}"


def check_carte():
    d = lambda f: lire(f"/sys/class/dmi/id/{f}") or "?"
    return Result("Carte mère / BIOS", INFO, f"{carte()} — BIOS {d('bios_version')} du {d('bios_date')}")


def check_pile():
    date = lire("/sys/class/rtc/rtc0/date") or ""
    if date[:4].isdigit() and int(date[:4]) < 2025:
        return Result("Pile CMOS", WARN, f"L'horloge de la carte mère indique {date} : pile CR2032 "
                      "probablement vide (le BIOS perd ses réglages, dont Secure Boot). La remplacer.")
    return Result("Pile CMOS", OK, f"Horloge matérielle cohérente ({date or 'illisible'})")


def check_erreurs_materielles():
    code, out = run("dmesg")
    if code != 0:
        return Result("Erreurs matérielles", INFO, "journal noyau illisible")
    l = [x for x in out.splitlines() if re.search(r"hardware error|machine check|mce:.*error", x, re.I)]
    if l:
        return Result("Erreurs matérielles", BAD, f"{len(l)} erreur(s) signalée(s) par le processeur/la carte mère "
                      f"(ex. « {l[0][-90:]} »). Panne matérielle : aucun logiciel ne peut la corriger.")
    return Result("Erreurs matérielles", OK, "Aucune erreur matérielle dans le journal du noyau")


def check_temperature():
    t = [int(v) / 1000 for v in map(lire, glob.glob("/sys/class/hwmon/hwmon*/temp*_input")) if v and v.lstrip("-").isdigit()]
    if not t:
        return Result("Température", INFO, "Aucun capteur lisible")
    if max(t) >= 90:
        return Result("Température", WARN, f"{max(t):.0f} °C au repos : refroidissement à vérifier (ventilateur, pâte thermique)")
    return Result("Température", OK, f"{max(t):.0f} °C max")


def check_ram():
    libre = int(re.search(r"MemAvailable:\s+(\d+)", lire("/proc/meminfo") or "MemAvailable: 0").group(1)) // 1024
    taille = min(512, libre // 4)
    code, out = run("memtester", f"{taille}M", "1") if taille >= 16 else (None, "mémoire libre insuffisante")
    suite = "Pour un test complet : démarrer l'ISO Memtest86+ depuis la clé."
    if code is None:
        return Result("Mémoire RAM", INFO, f"Test rapide impossible ({out}). {suite}")
    if code != 0:
        return Result("Mémoire RAM", BAD, "Erreurs mémoire détectées : barrette défectueuse ou mal enfichée. "
"Retirer les barrettes une par une et relancer : le PC refonctionne dès que la fautive est enlevée.")
    return Result("Mémoire RAM", OK, f"Test rapide de {taille} Mo sans erreur. {suite}")


def inspecter_esp(dev):
    code, _ = run("fsck.vfat", "-n", dev)
    with monte(dev) as d:
        ex = lambda *p: bool(d) and os.path.exists(os.path.join(d, *p))
        return {"montage": bool(d), "fsck": code == 1,
                "loader": ex("EFI", "Microsoft", "Boot", "bootmgfw.efi"),
                "bcd": ex("EFI", "Microsoft", "Boot", "BCD"),
                "fallback": ex("EFI", "Boot", "bootx64.efi")}


def reparer_esp(disque, part, entree_ok):
    def go():
        sortie = [run("fsck.vfat", "-a", "-w", part)[1][-300:]]
        with monte(part, "rw") as d:
            if not d:
                return "\n".join(sortie + ["Partition EFI toujours illisible : " + CMD])
            src, dst = os.path.join(d, "EFI/Microsoft/Boot/bootmgfw.efi"), os.path.join(d, "EFI/Boot/bootx64.efi")
            if os.path.exists(src) and not os.path.exists(dst):
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy(src, dst)
                sortie.append("Chargeur de secours EFI/Boot/bootx64.efi recréé")
        if entree_ok is False:
            n = lire(f"/sys/class/block/{os.path.basename(part)}/partition")
            code, out = run("efibootmgr", "-c", "-d", disque, "-p", n or "1", "-L", "Windows Boot Manager",
                            "-l", r"\EFI\Microsoft\Boot\bootmgfw.efi")
            sortie.append("Entrée de démarrage recréée" if code == 0 else f"efibootmgr : {out[-200:]}")
        return "\n".join(sortie)
    return go


def check_disques():
    code, out = run("lsblk", "-J", "-b", "-o", "NAME,PATH,TYPE,SIZE,MODEL,TRAN,RM,FSTYPE,PARTTYPE")
    if code != 0:
        return [Result("Disques", INFO, f"lsblk indisponible : {out}")]
    disques = disques_internes(json.loads(out))
    if not disques:
        return [Result("Disque interne", BAD, "Aucun disque interne détecté : disque mort ou débranché, port/contrôleur "
                       "de la carte mère en panne, ou mode RAID/VMD Intel actif (vérifier que le BIOS voit le disque).")]
    res, esp_vue, windows_vu, bitlocker = [], False, False, False
    entree_ok = None
    if uefi():
        code, out = run("efibootmgr")
        entree_ok = ("Windows Boot Manager" in out) if code == 0 else None
    for d in disques:
        nom = f"Disque {d['path']} ({d.get('model') or '?'}, {int(d.get('size') or 0) // 10**9} Go)"
        code, out = run("smartctl", "-j", "-H", "-A", d["path"])
        try:
            res.append(Result(nom, *smart_verdict(json.loads(out))))
        except ValueError:
            res.append(Result(nom, INFO, f"SMART non vérifié ({out[:80]})"))
        for p in d.get("children", []):
            fs = p.get("fstype") or ""
            if (p.get("parttype") or "").lower() == ESP_TYPE:
                esp_vue = True
                etat, detail, reparable = esp_verdict(inspecter_esp(p["path"]), entree_ok)
                res.append(Result(f"Démarrage Windows ({p['path']})", etat, detail,
                                  reparer_esp(d["path"], p["path"], entree_ok) if reparable else None))
            elif fs == "BitLocker":
                bitlocker = True
            elif fs == "ntfs":
                with monte(p["path"]) as m:
                    if not m:
                        res.append(Result(f"Partition {p['path']}", BAD, "NTFS illisible",
                                          lambda dev=p["path"]: run("ntfsfix", "-d", dev)[1][-300:]))
                    elif os.path.exists(os.path.join(m, "Windows/System32/config/SYSTEM")):
                        windows_vu = True
                        sain = (os.path.exists(os.path.join(m, "Windows/System32/winload.efi"))
                                and os.path.getsize(os.path.join(m, "Windows/System32/config/SYSTEM")) > 0)
                        res.append(Result(f"Windows ({p['path']})", OK if sain else BAD,
                                          "Installation Windows trouvée et lisible. Les fichiers système eux-mêmes "
                                          f"se vérifient avec gibo-repair.cmd." if sain else
                                          f"Fichiers système essentiels manquants ou vides : {CMD}"))
    if bitlocker:
        res.append(Result("BitLocker", WARN, "Partition chiffrée BitLocker : illisible depuis Linux. Clé de récupération "
                          "sur aka.ms/myrecoverykey, puis " + CMD))
    elif not windows_vu:
        res.append(Result("Windows", BAD, "Aucune installation Windows trouvée sur les disques internes"))
    if not esp_vue:
        res.append(Result("Démarrage Windows", BAD, f"Aucune partition EFI (supprimée, ou disque en MBR) : {CMD}"))
    return res


def analyser(reparer, emettre, journal):
    """Lance tout ; emettre(Result) à chaque résultat ; journal(str) pour la progression."""
    etapes = [check_demarrage, check_secure_boot, check_carte, check_pile, check_erreurs_materielles,
              check_temperature, check_disques, check_ram]
    if not uefi():
        etapes.remove(check_secure_boot)
    repare = False
    for etape in etapes:
        journal(f"… {etape.__name__[6:].replace('_', ' ')}")
        try:
            r = etape()
        except Exception as e:  # une vérification qui plante ne doit pas arrêter les autres
            r = Result(etape.__name__, INFO, f"vérification impossible : {e}")
        for x in r if isinstance(r, list) else [r]:
            emettre(x)
            if reparer and x.reparer:
                journal(f"Réparation : {x.nom}")
                journal(x.reparer() or "fait")
                repare = True
    if repare:
        journal("Contrôle après réparation")
        for x in check_disques():
            if x.nom.startswith(("Démarrage", "Partition")):
                emettre(Result("Après réparation — " + x.nom, x.etat, x.detail))
    journal("Analyse terminée.")


def cloner(src, dst, journal, progres=lambda pct: None):
    """Copie un disque mourant sur un disque neuf avec ddrescue (saute les zones illisibles, y revient après)."""
    code, out = run("lsblk", "-J", "-b", "-o", "PATH,TYPE,SIZE,MOUNTPOINTS")
    if code != 0:
        return f"lsblk indisponible : {out}"
    err = verifier_clone(src, dst, json.loads(out))
    if not err and glob.glob(f"/sys/block/{os.path.basename(dst)}/*/holders/*"):
        err = "La destination est utilisée par le système (c'est sans doute la clé gibo)"
    if err:
        return "Clonage refusé : " + err
    if not shutil.which("ddrescue"):
        return "ddrescue est absent de ce Linux live (il est présent sur SystemRescue)."
    journal(f"Clonage {src} -> {dst} en cours. Cela peut durer des heures ; ne pas éteindre. "
            "En cas de coupure, relancer : la copie reprend où elle en était.")
    carte_clone = os.path.join(ICI, f"clone-{os.path.basename(src)}.map")
    p = subprocess.Popen(["ddrescue", "-f", "-r1", src, dst, carte_clone],
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    out = ""
    while True:
        bloc = os.read(p.stdout.fileno(), 4096)  # rend ce qui est disponible, sans attendre la fin
        if not bloc:
            break
        out = (out + bloc.decode(errors="replace"))[-4000:]
        pct = pourcentage(out)
        if pct is not None:
            progres(pct)
    code = p.wait()
    out = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", out)  # retire les codes de déplacement du curseur
    return out[-700:] + ("\nClonage terminé : monter le disque neuf à la place de l'ancien, puis relancer l'analyse."
                         if code == 0 else "\nClonage interrompu : relancer pour reprendre.")


def maj_bios(confirmer):
    """Mise à jour du firmware par fwupd (LVFS). confirmer(texte) -> bool."""
    manuel = (f"Télécharger le BIOS de « {carte()} » sur le site du fabricant et le flasher avec l'outil "
              "intégré au BIOS (EZ Flash, M-Flash, Q-Flash…), PC sur secteur.")
    if not shutil.which("fwupdmgr"):
        return "fwupd est absent de ce Linux live (il est présent sur l'ISO Ubuntu). " + manuel
    run("fwupdmgr", "refresh", "--force")
    code, out = run("fwupdmgr", "get-updates")
    if code != 0:
        return f"Aucune mise à jour proposée par le fabricant via LVFS.\n{out[-400:]}\n{manuel}"
    if not confirmer(out[-1500:] + "\n\nInstaller ? Le PC doit rester sur secteur : une coupure pendant "
                     "la mise à jour du BIOS peut rendre la carte mère inutilisable."):
        return "Mise à jour annulée."
    code, out = run("fwupdmgr", "update", "-y", "--no-reboot-check", timeout=3600)
    return out[-800:] + ("\nRedémarrer pour terminer la mise à jour." if code == 0 else "")


# ---------- Interfaces ----------

def ecrire_journal(ligne):
    try:  # garde une trace sur la clé pour pouvoir demander de l'aide
        with open(os.path.join(ICI, "gibo.log"), "a") as f:
            f.write(ligne + "\n")
    except OSError:
        pass


def texte(reparer):
    def emettre(r):
        ligne = f"[{r.etat:9}] {r.nom} : {r.detail}"
        print(ligne)
        ecrire_journal(ligne)
    analyser(reparer, emettre, lambda s: print("   " + s))


def fenetre(reparer):
    import queue
    import threading
    import tkinter as tk
    from tkinter import messagebox, simpledialog, ttk

    root = tk.Tk()
    root.title("Gibo-boot — diagnostic et réparation")
    root.geometry("1000x640")
    q = queue.Queue()
    barre = ttk.Frame(root, padding=6)
    barre.pack(fill="x")
    auto = tk.BooleanVar(value=reparer)
    arbre = ttk.Treeview(root, columns=("etat", "detail"), height=14)
    arbre.heading("#0", text="Vérification")
    arbre.heading("etat", text="État")
    arbre.heading("detail", text="Détail")
    arbre.column("#0", width=260, stretch=False)
    arbre.column("etat", width=90, stretch=False)
    for etat, couleur in ((OK, "#1a7f37"), (WARN, "#9a6700"), (BAD, "#cf222e"), (INFO, "#444444")):
        arbre.tag_configure(etat, foreground=couleur)
    arbre.pack(fill="both", expand=True, padx=6)
    jauge = ttk.Progressbar(root, maximum=100)
    jauge.pack(fill="x", padx=6, pady=(6, 0))
    etiquette = ttk.Label(root, text="")
    etiquette.pack(anchor="w", padx=6)
    zone = tk.Text(root, height=12, wrap="word")
    zone.pack(fill="both", expand=True, padx=6, pady=6)

    def dire(s):
        zone.insert("end", s + "\n")
        zone.see("end")
        ecrire_journal(s)

    arbre.bind("<<TreeviewSelect>>", lambda e: [dire(f"{arbre.item(i, 'text')} : {arbre.item(i, 'values')[1]}")
                                                for i in arbre.selection()])

    def pompe():
        while not q.empty():
            x = q.get()
            if isinstance(x, Result):
                arbre.insert("", "end", text=x.nom, values=(x.etat, x.detail), tags=(x.etat,))
                ecrire_journal(f"[{x.etat}] {x.nom} : {x.detail}")
            elif x is None:
                bouton.config(state="normal")
            elif isinstance(x, float):
                jauge["value"] = x
                etiquette.config(text=f"Clonage : {x:.1f} %")
            else:
                dire(x)
        root.after(200, pompe)

    def lancer():
        bouton.config(state="disabled")
        arbre.delete(*arbre.get_children())
        reparer_auto = auto.get()  # tkinter ne se lit que depuis le fil principal

        def travail():
            try:
                analyser(reparer_auto, q.put, q.put)
            finally:
                q.put(None)
        threading.Thread(target=travail, daemon=True).start()

    def erreur():
        trouve = chercher_erreur(saisie.get())
        for cause, action in trouve:
            dire(f"► {cause}\n   {action}")
        if not trouve:
            dire("Erreur inconnue de gibo : lancer l'analyse, et noter le message exact pour compléter la liste.")

    def bios():
        if messagebox.askyesno("BIOS", "Redémarrer maintenant dans les réglages du BIOS ?"):
            dire(run("systemctl", "reboot", "--firmware-setup")[1] or "Redémarrage…")

    def clone():
        src = simpledialog.askstring("Cloner un disque", "Disque malade à copier (source), ex. /dev/sda :")
        dst = src and simpledialog.askstring("Cloner un disque", "Disque neuf (destination), ex. /dev/sdb :")
        if dst and messagebox.askyesno("Cloner un disque", f"TOUT le contenu de {dst} sera effacé et remplacé "
                                       f"par la copie de {src}. Continuer ?", icon="warning"):
            threading.Thread(target=lambda: q.put(cloner(src.strip(), dst.strip(), q.put, q.put)), daemon=True).start()

    bouton = ttk.Button(barre, text="Analyser", command=lancer)
    bouton.pack(side="left")
    ttk.Checkbutton(barre, text="Réparer automatiquement", variable=auto).pack(side="left", padx=8)
    ttk.Button(barre, text="Mettre à jour le BIOS", command=lambda: dire(
        maj_bios(lambda t: messagebox.askyesno("Mise à jour du BIOS", t)))).pack(side="left")
    ttk.Button(barre, text="Ouvrir le BIOS", command=bios).pack(side="left", padx=8)
    ttk.Button(barre, text="Cloner un disque", command=clone).pack(side="left")
    ttk.Button(barre, text="Expliquer", command=erreur).pack(side="right")
    saisie = ttk.Entry(barre, width=26)
    saisie.pack(side="right", padx=4)
    ttk.Label(barre, text="Erreur :").pack(side="right")
    saisie.bind("<Return>", lambda e: erreur())
    pompe()
    root.mainloop()


def main(argv):
    if "--liste-erreurs" in argv:
        for motif, cause, action in ERREURS:
            print(f"- {cause}\n    {action}")
        return 0
    if "--erreur" in argv:
        trouve = chercher_erreur(" ".join(argv[argv.index("--erreur") + 1:]))
        for cause, action in trouve:
            print(f"► {cause}\n   {action}")
        return 0 if trouve else 1
    if os.geteuid() != 0:
        print("À lancer en root :  sudo python3 gibo.py")
        return 1
    if "--cloner" in argv:
        src, dst = argv[argv.index("--cloner") + 1:][:2]
        if input(f"TOUT le contenu de {dst} sera effacé. Retaper {dst} pour confirmer : ").strip() == dst:
            print(cloner(src, dst, print, lambda pct: print(f"\r  {pct:5.1f} %", end="", flush=True)))
        return 0
    reparer = "--sans-reparer" not in argv
    if "--texte" not in argv:
        try:
            fenetre(reparer)
            return 0
        except Exception as e:  # pas de tkinter ou pas d'écran graphique : on continue en texte
            print(f"Fenêtre indisponible ({e}) : mode texte.")
    texte(reparer)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
