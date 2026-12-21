import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "gibo"))
import gibo
from gibo import BAD, INFO, OK, WARN

ESP_OK = {"montage": True, "fsck": False, "loader": True, "bcd": True, "fallback": True}


class TestGibo(unittest.TestCase):
    def test_efi_flag(self):
        self.assertIs(gibo.efi_flag(b"\x06\x00\x00\x00\x01"), True)
        self.assertIs(gibo.efi_flag(b"\x06\x00\x00\x00\x00"), False)
        self.assertIsNone(gibo.efi_flag(None))
        self.assertIsNone(gibo.efi_flag(b"\x06"))

    def test_secure_boot(self):
        self.assertEqual(gibo.secure_boot_verdict(True, False)[0], OK)
        self.assertEqual(gibo.secure_boot_verdict(False, False)[0], WARN)
        self.assertEqual(gibo.secure_boot_verdict(False, True)[0], BAD)  # clés effacées
        self.assertEqual(gibo.secure_boot_verdict(None, None)[0], INFO)

    def test_smart(self):
        self.assertEqual(gibo.smart_verdict({"smart_status": {"passed": True}})[0], OK)
        self.assertEqual(gibo.smart_verdict({"smart_status": {"passed": False}})[0], BAD)
        realloc = {"smart_status": {"passed": True}, "ata_smart_attributes": {"table": [
            {"id": 5, "name": "Reallocated_Sector_Ct", "raw": {"value": 12}}]}}
        self.assertEqual(gibo.smart_verdict(realloc)[0], WARN)
        nvme = {"smart_status": {"passed": True},
                "nvme_smart_health_information_log": {"critical_warning": 4}}
        self.assertEqual(gibo.smart_verdict(nvme)[0], BAD)
        self.assertEqual(gibo.smart_verdict({})[0], INFO)

    def test_disques_internes_ignore_la_cle(self):
        lsblk = {"blockdevices": [
            {"path": "/dev/sda", "type": "disk", "tran": "usb", "rm": True},
            {"path": "/dev/sdb", "type": "disk", "tran": "sata", "rm": "1"},
            {"path": "/dev/loop0", "type": "loop", "tran": None, "rm": False},
            {"path": "/dev/zram0", "type": "disk", "tran": None, "rm": False},
            {"path": "/dev/nvme0n1", "type": "disk", "tran": "nvme", "rm": False}]}
        self.assertEqual([d["path"] for d in gibo.disques_internes(lsblk)], ["/dev/nvme0n1"])

    def test_clone(self):
        lsblk = {"blockdevices": [
            {"path": "/dev/sda", "type": "disk", "size": 500},
            {"path": "/dev/sdb", "type": "disk", "size": 1000},
            {"path": "/dev/sdc", "type": "disk", "size": 1000,
             "children": [{"path": "/dev/sdc1", "mountpoints": ["/mnt/cle"]}]}]}
        self.assertIsNone(gibo.verifier_clone("/dev/sda", "/dev/sdb", lsblk))
        self.assertIn("plus petit", gibo.verifier_clone("/dev/sdb", "/dev/sda", lsblk))
        self.assertIn("identiques", gibo.verifier_clone("/dev/sda", "/dev/sda", lsblk))
        self.assertIn("utilisation", gibo.verifier_clone("/dev/sda", "/dev/sdc", lsblk))  # la clé montée
        self.assertIn("inconnu", gibo.verifier_clone("/dev/sda", "/dev/sdz", lsblk))

    def test_pourcentage(self):
        self.assertEqual(gibo.pourcentage("pct rescued:    3.10%, x\x1b[A pct rescued:   45.21%, read errors: 0"), 45.21)
        self.assertIsNone(gibo.pourcentage("GNU ddrescue 1.27"))

    def test_esp(self):
        self.assertEqual(gibo.esp_verdict(ESP_OK, True)[::2], (OK, False))
        self.assertEqual(gibo.esp_verdict(ESP_OK, None)[0], OK)  # démarré en Legacy : entrée non vérifiable
        self.assertEqual(gibo.esp_verdict(ESP_OK, False)[::2], (WARN, True))
        self.assertEqual(gibo.esp_verdict({**ESP_OK, "fallback": False}, True)[::2], (WARN, True))
        # BCD manquant : seul bcdboot (côté Windows) sait le reconstruire
        self.assertEqual(gibo.esp_verdict({**ESP_OK, "bcd": False}, True)[::2], (BAD, False))
        self.assertEqual(gibo.esp_verdict({**ESP_OK, "montage": False}, True)[::2], (BAD, True))

    def test_erreurs(self):
        for msg in ("0xc000000e", "Error code: 0xc0000225", "INACCESSIBLE_BOOT_DEVICE", "BOOTMGR is missing",
                    "No bootable device", "CRITICAL_PROCESS_DIED", "UNMOUNTABLE_BOOT_VOLUME", "0xc00000e9",
                    "WHEA_UNCORRECTABLE_ERROR", "Enter the BitLocker recovery key", "Secure Boot Violation",
                    "CMOS checksum error", "0xc0000017"):
            self.assertTrue(gibo.chercher_erreur(msg), msg)
        self.assertEqual(gibo.chercher_erreur("bonjour"), [])


if __name__ == "__main__":
    unittest.main()
