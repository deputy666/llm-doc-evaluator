# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller 打包配置 —— 大模型生成文档评估系统（桌面版）。

打包命令：
    python -m PyInstaller build.spec --noconfirm

产物：
    dist/文档评估系统.exe   —— 单文件可执行程序，双击即可运行
"""

from PyInstaller.utils.hooks import collect_data_files

block_cipher = None

# 需要一并打入的静态资源：网页模板、CSS、JavaScript
datas = [
    ("templates", "templates"),
    ("static", "static"),
]

# pypdf / python-docx 可能需要的数据文件（若无需则为空，不影响运行）
datas += collect_data_files("pypdf", includes=["*.txt", "*.cmap", "*.json"])
datas += collect_data_files("docx", includes=["*.xml", "*.rels"])

hiddenimports = [
    "flask",
    "jinja2",
    "werkzeug",
    "docx",
    "pypdf",
    "core",
    "core.models",
    "core.document_parser",
    "core.analyzer",
    "core.evaluator",
    "core.report",
]

a = Analysis(
    ["launcher.py"],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["matplotlib", "numpy", "pandas", "tkinter"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="文档评估系统",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,          # 保留控制台窗口，便于查看运行状态与错误
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
