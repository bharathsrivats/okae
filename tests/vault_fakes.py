"""A model of cryptsetup and the mount commands, so the vault flows run in a unit test with no root and no devices.

The model keeps the key slots in memory. It reads each key from the pipe the runner passes, exactly as the real
command would, so a test fails if a flow ever tries to put a key anywhere else."""
from __future__ import annotations

import json
import os

from okae_vault.commands import Result


class FakeSystem:
    LUKS_MAGIC = b"LUKS\xba\xbe"

    def __init__(self, tmp_path):
        self.tmp = tmp_path
        self.slots: dict[int, bytes] = {}
        self.uuid = "11111111-2222-3333-4444-555555555555"
        self.formatted = False
        self.open_name = None
        self.mounts: dict[str, str] = {}
        self.sticks: dict[str, dict[str, bytes]] = {}      # device -> {filename: bytes}
        self.stick_labels: dict[str, str] = {}
        self.argv_log: list[list[str]] = []
        self.fail_next: dict[str, int] = {}                # command name -> returncode, one shot
        self._stick_mounted: dict[str, str] = {}           # mountpoint -> device

    # ---- what survives a power cut (the header and the sticks), for the power-cut tests ----
    PERSISTENT = ("slots", "uuid", "formatted", "sticks", "stick_labels")

    def snapshot(self) -> dict:
        return {k: getattr(self, k) for k in self.PERSISTENT}

    def reboot_into(self, snap: dict) -> None:
        for k, v in snap.items():
            setattr(self, k, v)
        self.open_name, self.mounts, self._stick_mounted = None, {}, {}

    # ---- the executor handed to Runner(exec_fn=...) ----
    def __call__(self, argv, pass_fds) -> Result:
        self.argv_log.append(list(argv))
        name = argv[0]
        for key in (name, f"{name}:{argv[1] if len(argv) > 1 else ''}"):
            if key in self.fail_next:
                return Result(self.fail_next.pop(key), "", "forced failure")
        h = getattr(self, "_" + name.replace(".", "_"), None)
        if h is None:
            return Result(0)
        return h(argv, pass_fds)

    @staticmethod
    def _key(argv, flag="--key-file"):
        path = argv[argv.index(flag) + 1]
        assert path.startswith("/dev/fd/"), "a key must come through a pipe, got " + path
        fd = int(path.rsplit("/", 1)[1])
        return os.read(fd, 4096)

    def _fallocate(self, argv, pf):
        open(argv[-1], "wb").close()
        return Result(0)

    def _cryptsetup(self, argv, pf):
        sub = argv[1]
        if sub == "luksFormat":
            key = self._key(argv)
            self.slots = {int(argv[argv.index("--key-slot") + 1]): key}
            self.formatted = True
            if "--uuid" in argv:
                self.uuid = argv[argv.index("--uuid") + 1]
            with open(argv[-1], "r+b") as fh:          # the real command writes the LUKS2 header magic at offset 0
                fh.write(self.LUKS_MAGIC + b"\0" * 64)
            return Result(0)
        if sub == "luksAddKey":
            auth = self._key(argv)
            slot = int(argv[argv.index("--key-slot") + 1])
            new_path = argv[-1]
            assert new_path.startswith("/dev/fd/")
            new = os.read(int(new_path.rsplit("/", 1)[1]), 4096)
            if auth not in self.slots.values():
                return Result(2, "", "no key available")
            if slot in self.slots:
                return Result(1, "", "slot in use")
            self.slots[slot] = new
            return Result(0)
        if sub == "luksKillSlot":
            auth = self._key(argv)
            slot = int(argv[-1])
            if auth not in self.slots.values():
                return Result(2, "", "no key available")
            if slot not in self.slots:
                return Result(1, "", "no such slot")
            if len(self.slots) == 1:
                return Result(1, "", "refusing to remove the last slot")
            del self.slots[slot]
            return Result(0)
        if sub == "open":
            key = self._key(argv)
            if "--key-slot" in argv:
                s = int(argv[argv.index("--key-slot") + 1])
                ok = self.slots.get(s) == key
            else:
                ok = key in self.slots.values()
            if not ok:
                return Result(2, "", "No key available with this passphrase.")
            if "--test-passphrase" not in argv:
                self.open_name = argv[-1]
            return Result(0)
        if sub == "close":
            if self.open_name != argv[2]:
                return Result(4, "", "Device is not active.")     # what the real cryptsetup does
            self.open_name = None
            return Result(0)
        if sub == "status":
            return Result(0 if self.open_name == argv[2] else 4)
        if sub == "luksDump":
            return Result(0, json.dumps({"keyslots": {str(i): {} for i in self.slots}}))
        if sub == "luksUUID":
            if not self.formatted:
                return Result(1, "", "Device is not a valid LUKS device.")
            return Result(0, self.uuid + "\n")
        if sub == "luksErase":
            self.slots = {}
            return Result(0)
        return Result(0)

    def _mkfs_ext4(self, argv, pf):
        return Result(0)

    def _lsblk(self, argv, pf):
        devs = [{"path": d, "label": self.stick_labels.get(d), "fstype": "vfat", "type": "part"} for d in self.sticks]
        return Result(0, json.dumps({"blockdevices": devs}))

    def _fatlabel(self, argv, pf):
        self.stick_labels[argv[1]] = argv[2]
        return Result(0)

    def _mount(self, argv, pf):
        if "--bind" in argv:
            self.mounts[argv[-1]] = argv[-2]
            return Result(0)
        dev, mp = argv[-2], argv[-1]
        if dev in self.sticks:
            for fn, data in self.sticks[dev].items():
                with open(os.path.join(mp, fn), "wb") as fh:
                    fh.write(data)
            self._stick_mounted[mp] = dev
        else:
            self.mounts[mp] = dev
        return Result(0)

    def _umount(self, argv, pf):
        mp = argv[-1]
        if mp in self._stick_mounted:
            dev = self._stick_mounted.pop(mp)
            self.sticks[dev] = {fn: open(os.path.join(mp, fn), "rb").read() for fn in os.listdir(mp)}
            for fn in os.listdir(mp):
                os.unlink(os.path.join(mp, fn))
            return Result(0)
        self.mounts.pop(mp, None)
        return Result(0)
