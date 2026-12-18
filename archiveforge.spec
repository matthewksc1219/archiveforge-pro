# PyInstaller 打包設定：pyinstaller archiveforge.spec
import sys
block_cipher = None
a = Analysis(['archiveforge.py'], pathex=[], binaries=[],
             datas=[('assets/icon.svg', 'assets')],
             hiddenimports=['py7zr', 'pyzipper', 'zstandard', 'brotli', 'lz4.frame'],
             hookspath=[], runtime_hooks=[], excludes=[], cipher=block_cipher)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)
exe = EXE(pyz, a.scripts, a.binaries, a.zipfiles, a.datas, [], name='ArchiveForgePro',
          debug=False, strip=False, upx=False, console=False)
if sys.platform == 'darwin':
    app = BUNDLE(exe, name='ArchiveForgePro.app', icon=None, bundle_identifier='pro.archiveforge.app')
