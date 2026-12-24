"""A small stand-in for Windows' winreg on Linux, so the loader's modules import.

Only Steam's own key answers, with the Linux Steam folder, which is all the loader asks the registry for. Everything else is
"not found", which the loader already handles (it falls back as it does on a PC without that key).
"""
HKEY_CLASSES_ROOT, HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE, HKEY_USERS = 0x80000000, 0x80000001, 0x80000002, 0x80000003
KEY_READ, KEY_WRITE, KEY_ALL_ACCESS, KEY_WOW64_64KEY, KEY_WOW64_32KEY = 0x20019, 0x20006, 0xF003F, 0x100, 0x200
REG_SZ, REG_EXPAND_SZ, REG_BINARY, REG_DWORD, REG_MULTI_SZ, REG_QWORD = 1, 2, 3, 4, 7, 11

_STEAM_KEYS = {r"software\valve\steam", r"software\wow6432node\valve\steam"}
steam_path = None        # set by omega_linux.patches


class _Key:
    def __init__(self, path):
        self.path = path

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def Close(self):
        pass


def OpenKey(key, sub_key, reserved=0, access=KEY_READ):
    if str(sub_key).lower().strip("\\") in _STEAM_KEYS and steam_path:
        return _Key(sub_key)
    raise FileNotFoundError(2, "The system cannot find the file specified", sub_key)


OpenKeyEx = OpenKey


def QueryValueEx(key, name):
    if isinstance(key, _Key) and str(name).lower() in ("steampath", "installpath") and steam_path:
        return str(steam_path), REG_SZ
    raise FileNotFoundError(2, "The system cannot find the file specified", name)


def CreateKey(key, sub_key):
    return _Key(sub_key)


CreateKeyEx = CreateKey


def SetValueEx(key, name, reserved, kind, value):
    return None


def CloseKey(key):
    return None


def EnumKey(key, index):
    raise OSError(259, "No more data is available")


EnumValue = EnumKey
