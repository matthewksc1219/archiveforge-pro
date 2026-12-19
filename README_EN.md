# ArchiveForge Pro by LightSalt v1.2.0
Chinese name: 壓縮鍛造坊 (ArchiveForge Pro by LightSalt).
Professional archive tool (WinZip/7-Zip class). Design patterns inspired by 7-Zip, PeaZip, Bandizip, NanaZip and Keka; all code, branding, icons and copy are original.
- Normal mode: big buttons, 3 steps, purpose presets (Share ZIP / Smallest 7z / Fast backup / Encrypted 7z AES-256 + filename encryption / Email auto-split / Smart extract).
- Advanced mode: one-click toggle, all professional settings, batch queue, profiles, CLI preview, benchmark, duplicate report, parity recovery, checksum.
- Create: ZIP (Store/Deflate/BZIP2/LZMA + AES), 7z (LZMA/LZMA2/BZip2/Deflate/Zstd/Brotli + AES-256 header encryption; PPMd creation requires external 7-Zip — the built-in engine proved unstable and is disabled, extracting existing PPMd archives still works), TAR(.GZ/.BZ2/.XZ/.ZST), single-file GZ/BZ2/XZ/LZMA/ZST/BR/LZ4.
- Extract: all of the above plus ZIP containers (JAR/APK/EPUB/DOCX/...). RAR/ISO/CAB/WIM/DMG need external 7z/bsdtar/unrar. Creating RAR is proprietary and explicitly unsupported.
- Smart extract: single root folder kept as-is (no extra layer, auto "(2)" on clash), loose files grouped into a same-name folder, single file placed directly; preview destination and warnings before extracting.
- Safety: Zip-Slip / absolute-path / link-escape protection, decompression-bomb limits, passwords never stored or logged; dangerous/double-extension (e.g. report.pdf.exe) and bidi-spoof names flagged in the list (never auto-run); garbled filenames (cp437 misreading Big5/GB18030) get repair-candidate previews, never auto-renamed.
Run: `pip install -r requirements.txt && python archiveforge.py` (GUI) or with subcommands compress/extract/inspect/list/test/convert/split/join/checksum.

- v1.2.0: high-contrast mode (Ctrl+H), F1 shortcut help, duplicate report (report only, CLI `dupes --summary`). Platform: GitHub repository/Releases only (no Cloudflare).

## License

MIT License — open source, free for anyone to use. See [LICENSE](LICENSE).
