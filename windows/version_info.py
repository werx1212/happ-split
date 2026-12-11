"""Ресурс версии для .exe (PyInstaller --version-file): издатель, название, версия.

Файл без этих сведений антивирусы считают подозрительнее. Запуск: python version_info.py 1.6.1 Full > ver.txt
"""
import re
import sys


def render(ver, variant):
    m = re.match(r"(\d+)\.(\d+)\.(\d+)", ver)
    nums = tuple(int(x) for x in m.groups()) + (0,) if m else (0, 0, 0, 0)
    name = f"HappSplit-{variant}"
    fields = {
        "CompanyName": "werx1212",
        "FileDescription": "Happ Split — split tunneling for the Happ VPN client",
        "FileVersion": ver,
        "InternalName": name,
        "LegalCopyright": "GPL-3.0, werx1212",
        "OriginalFilename": name + ".exe",
        "ProductName": "Happ Split",
        "ProductVersion": ver,
    }
    strings = ",\n".join(f"          StringStruct({k!r}, {v!r})" for k, v in fields.items())
    return f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={nums}, prodvers={nums}, mask=0x3f, flags=0x0, OS=0x40004,
                    fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([
      StringTable('040904B0', [
{strings}
      ])
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""


if __name__ == "__main__":
    sys.stdout.write(render(sys.argv[1], sys.argv[2]))
