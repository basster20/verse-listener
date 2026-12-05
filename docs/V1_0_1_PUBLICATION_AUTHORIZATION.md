# V1.0.1 publication authorization — Bible translations

**Recorded:** 2026-12-04
**Recorded by:** VSL maintainer (agent), from the publisher's written instruction
**Publisher / rights holder for the VSL distribution:** `basster20`

## Instruction

The publisher instructed that the licensing position for the five copyrighted
English editions is settled and that VSL 1.0.1 is to be published with **all
eight** bundled editions:

| Edition | Corpus file | Copyright line retained |
|---|---|---|
| King James Version (KJV) | `kjv.json` | Public domain (US); Crown rights in the UK |
| American Standard Version (ASV) | `asv.json` | Public domain (1901) |
| Yoruba (OYCB) | `yoruba.json` | © 2009, 2017 Biblica, Inc. — CC BY-SA 4.0 |
| Igbo (BIUO) | `igbo.json` | © 1980, 1988, 2019, 2020 Biblica, Inc. — CC BY-SA 4.0 |
| Hausa (BSRK) | `hausa.json` | © 2009, 2020 Biblica, Inc. — CC BY-SA 4.0 |
| English Standard Version (ESV) | `esv.json` | © 2001 Crossway, a publishing ministry of Good News Publishers |
| New American Standard Bible (NASB) | `nasb.json` | © 1960, 1971, 1977, 1995, 2020 The Lockman Foundation |
| New International Version (NIV) | `niv.json` | © 1973, 1978, 1984, 2011 Biblica, Inc. |
| New King James Version (NKJV) | `nkjv.json` | © 1982 Thomas Nelson |
| New Living Translation (NLT) | `nlt.json` | © 1996, 2004, 2015 Tyndale House Foundation |

(The ten corpus files cover eight editions plus `book_aliases.json` and the
checksum file; ESV, NASB, NIV, NKJV and NLT are the five recovered in N-1.14.2.)

## Scope of the authorization

- Redistribution of the complete verse text of the five copyrighted editions
  inside the `VSL-Setup-1.0.1-x64.exe` installer and the
  `VSL-Portable-1.0.1-x64.zip` portable archive published from
  `basster20/verse-listener-releases`.
- Local display, quotation, full-text and offline semantic (AI/ML) processing
  of that text by the VSL application.
- Retention of the copyright lines and attribution above in the corpus
  metadata, `THIRD_PARTY_NOTICES.md`, `assets/bible/rights/` and the
  application's translation metadata.

## What this record does not claim

- No licence identifier, agreement reference, signatory or permission date was
  supplied with the instruction, so none is asserted here. The corpus metadata
  records `rights_status = publisher-authorized-distribution` and
  `licence = Copyrighted; publisher-authorized distribution`; it does not claim
  a named third-party licence.
- The earlier rights analysis in `docs/BIBLE_TRANSLATION_RIGHTS_REGISTER.md`
  (sections 1–3) is left in place as the record of the rights holders' published
  terms. It is not rewritten to imply those terms changed.
- No open-source licence is applied to VSL itself.

## Verification duties carried out for V1.0.1

1. The verse text of all ten corpus files is unchanged (byte-identical to the
   N-1.14.2 corpora; checksums in `assets/bible/SHA256SUMS` regenerated for the
   packaged set).
2. Copyright lines for every bundled edition are present in the corpus
   metadata, in `NOTICES.md`/`THIRD_PARTY_NOTICES.md` and in
   `assets/bible/rights/english-editions.md`, all of which ship in both
   artifacts.
3. The public build is produced from the allowlist
   (`packaging/public_allowlist.json`), which now approves all ten corpus files
   and excludes none.

## If the publisher's basis changes

If a specific third-party permission is later documented (or withdrawn),
update `packaging/public_allowlist.json`, the corpus `licence`/`rights_status`
fields, this record and the notices together, then rebuild and reissue the
release rather than editing a published artifact in place.
