# Changelog

## 1.0 (2026-12-11)

First public release of the OKAE reference architecture: an AI tutor that runs with no internet on one Raspberry Pi 5, answers from a library held on the device with the book and page shown, labels every answer, and answers a child in crisis first with a fixed, caring reply. Two editions: C1 (Pi 5, 8 GB, `granite4.2:3b`) and C2 (Pi 5, 16 GB, `gemma4:e4b-it-q4_K_M`), both with the open library. Edition C1 is published as an encrypted, ready-to-flash card image (release `v1.0-c1`): the card makes its own keys, Wi-Fi name and passwords at first start, shows a red starter-key banner and keeps the console locked until the school sets its own passphrase and writes down the recovery key. Documents: Whitepaper, Technical Specification, Executive Brief (English and Spanish), Privacy and Data Posture, Setup Guide, Starter Guide and a three-minute film. C2 installs from the code with `OKAE_EDITION=C2` on a 16 GB Pi 5; it has no card image.
