# ArchiveForge Pro by LightSalt v1.0.1
Chinese name: 壓縮鍛造坊 (ArchiveForge Pro by LightSalt).
Professional archive tool (WinZip/7-Zip class). Design patterns inspired by 7-Zip, PeaZip, Bandizip, NanaZip and Keka; all code, branding, icons and copy are original.
- Normal mode: big buttons, 3 steps, purpose presets (Share ZIP / Smallest 7z / Fast backup / Encrypted 7z AES-256 + filename encryption / Email auto-split / Smart extract).
- Advanced mode: one-click toggle, all professional settings, batch queue, profiles, CLI preview, benchmark, duplicate report, parity recovery, checksum.
- Create: ZIP (Store/Deflate/BZIP2/LZMA + AES), 7z (LZMA/LZMA2/BZip2/Deflate/Zstd/Brotli + AES-256 header encryption; PPMd creation requires external 7-Zip — the built-in engine proved unstable and is disabled, extracting existing PPMd archives still works), TAR(.GZ/.BZ2/.XZ/.ZST), single-file GZ/BZ2/XZ/LZMA/ZST/BR/LZ4.
- Extract: all of the above plus ZIP containers (JAR/APK/EPUB/DOCX/...). RAR/ISO/CAB/WIM/DMG need external 7z/bsdtar/unrar. Creating RAR is proprietary and explicitly unsupported.
- Safety: Zip-Slip / absolute-path / link-escape protection, decompression-bomb limits, passwords never stored or logged.
Run: `pip install -r requirements.txt && python archiveforge.py` (GUI) or with subcommands compress/extract/list/test/convert/split/join/checksum.
