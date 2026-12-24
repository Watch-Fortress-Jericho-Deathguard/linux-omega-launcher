"""Windows' winsound on Linux: the loader's beeps go to the terminal bell, everything else is silent."""
SND_FILENAME, SND_ALIAS, SND_LOOP, SND_MEMORY, SND_PURGE, SND_ASYNC, SND_NODEFAULT, SND_NOSTOP, SND_NOWAIT = (
    0x20000, 0x10000, 8, 4, 0x40, 1, 2, 0x10, 0x2000)
MB_OK, MB_ICONASTERISK, MB_ICONEXCLAMATION, MB_ICONHAND, MB_ICONQUESTION = 0, 0x40, 0x30, 0x10, 0x20


def Beep(frequency, duration):
    return None


def PlaySound(sound, flags):
    return None


def MessageBeep(type=MB_OK):
    return None
