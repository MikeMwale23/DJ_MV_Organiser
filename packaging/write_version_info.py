"""Write packaging/version_info.txt so Windows shows the version in the file's Properties."""
import os
import re

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
text = open(os.path.join(ROOT, "djmv", "__init__.py"), encoding="utf-8").read()
version = re.search(r'__version__\s*=\s*"([^"]+)"', text).group(1)
nums = [int(x) for x in re.findall(r"\d+", version)[:4]] + [0, 0, 0, 0]
t = tuple(nums[:4])
info = f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={t}, prodvers={t}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('040904B0', [
      StringStruct('CompanyName', 'DJ MV Organiser'),
      StringStruct('FileDescription', 'DJ MV Organiser'),
      StringStruct('FileVersion', '{version}'),
      StringStruct('InternalName', 'DJ MV Organiser'),
      StringStruct('OriginalFilename', 'DJ MV Organiser.exe'),
      StringStruct('ProductName', 'DJ MV Organiser'),
      StringStruct('ProductVersion', '{version}')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""
with open(os.path.join(ROOT, "packaging", "version_info.txt"), "w", encoding="utf-8") as f:
    f.write(info)
print(version)
