# Licences of what runs on the box (checked 2026-12-07)

| Part | Licence | Maker | State |
|---|---|---|---|
| OKAE code | Apache 2.0 | this project | ok |
| Granite 4.2 3B (tutor model of C1) | Apache 2.0 (licence file shipped with the model, read 2026-12-11) | IBM | ok |
| Granite 3.3 2B (quick answers on C2) | Apache 2.0 | IBM | ok |
| Gemma 4 (Edition C2) | Apache 2.0 | Google | ok |
| Speech to text (faster-whisper, Whisper weights) | MIT | SYSTRAN code, OpenAI weights | ok |
| Search model, new libraries (Granite Embedding 30M English) | Apache 2.0 | IBM | ok |
| Search model, libraries built before 2026-12-07 (`bge-small-en-v1.5`) | MIT | BAAI | kept so nothing is re-ingested |
| Read-aloud add-on (`piper-tts`, optional) | **GPL 3.0 or later** | OHF-Voice | skip with `OKAE_TTS=0` |
| Piper voices | per voice | various | not yet checked |
| PDF text (`pdftotext`) and ZIM reader (`libzim`, ingest only) | **GPL** | Poppler, openZIM | separate program and build-time tool |
| Vector database (chromadb) | Apache 2.0 (not re-checked) | Chroma | to confirm |

The AGPL PDF reader was removed on 2026-12-07. Do not describe the whole box as permissively licensed:
it includes GPL tools above, and every dependency has not been scanned (`scripts/make_sbom.py`).

Curriculum: restricted national-curriculum texts are not included in this repository or in the open card image. A deployer obtains its own licences for any curriculum it loads ([`LICENSES_CONTENT.md`](../LICENSES_CONTENT.md)).
