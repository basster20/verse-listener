# Bible Translation Rights Register

> **Open-source note (2027-01-01):** The LVX application source is published
> under the MIT License (`LICENSE`). That licence does not cover Bible texts.
> The five copyrighted English editions stay under their rights holders'
> terms. See `LICENSE_STATUS.md`.

## 0. Publication basis for VSL 1.0.1 (2026-12-04)

The distribution of this build is authorized by the publisher, who instructed
that the licensing issues for ESV, NASB, NIV, NKJV and NLT are settled and that
all eight bundled editions are to be published in VSL 1.0.1. That written
instruction is recorded in `docs/V1_0_1_PUBLICATION_AUTHORIZATION.md`.

The rights analysis in sections 1–3 below remains the record of the
third-party terms as published by each rights holder; no licence identifier,
signatory or permission reference was supplied, so none is asserted here. The
copyright lines and attribution for every bundled edition are retained in the
corpus metadata, in `THIRD_PARTY_NOTICES.md` and in `assets/bible/rights/`.

**Project:** VSL  
**Register updated:** 2026-11-27  
**Status convention:** a translation is never described as licensed or authorized unless the linked official terms and the permitted use are both documented. A copyright notice alone is not a licence.

## 1. Installed and bundled editions

| Edition | ID / abbreviation | Rights holder | Licence and source | Offline / bundling | AI/ML processing | Status |
|---|---|---|---|---|---|---|
| King James Version | `kjv` / KJV | Public domain | Public-domain KJV distributed with the project; no copyright holder | Bundled | Permitted as public domain | **Public domain verified** |
| American Standard Version 1901 | `asv` / ASV | Public domain | Public-domain 1901 ASV; source recorded in `assets/bible/asv.json` | Bundled | Permitted as public domain | **Public domain verified** |
| Biblica® Open Yoruba Contemporary Bible™ | `yoruba` / OYCB | © 2009, 2017 Biblica, Inc. | CC BY-SA 4.0; [eBible detail](https://ebible.org/details.php?id=yor), `yor_usfm.zip` | Bundled; unmodified verse text, converted from USFM | CC BY-SA 4.0 terms apply; attribution and share-alike preserved | **Open licence verified** |
| Biblica® Baịbụlụ Nsọ nʼIgbo Ndị Ugbu a nke dịrị onye ọbụla ịgụ | `igbo` / BIUO | © 1980, 1988, 2019, 2020 Biblica, Inc. | CC BY-SA 4.0; [eBible detail](https://ebible.org/details.php?id=ibo), `ibo_usfm.zip` | Bundled; unmodified verse text, converted from USFM | CC BY-SA 4.0 terms apply; attribution and share-alike preserved | **Open licence verified** |
| Biblica® Buɗaɗɗen Littafi Mai Tsarki, Sabon Rai Don Kowa™ | `hausa` / BSRK | © 2009, 2020 Biblica, Inc. | CC BY-SA 4.0; [eBible detail](https://ebible.org/details.php?id=hausa), `hausa_usfm.zip` | Bundled; unmodified verse text, converted from USFM | CC BY-SA 4.0 terms apply; attribution and share-alike preserved | **Open licence verified** |

### Required attribution

- **OYCB:** Biblica® Open Yoruba Contemporary Bible™, © 2009, 2017 Biblica, Inc. Used under CC BY-SA 4.0.
- **BIUO:** Biblica® Baịbụlụ Nsọ nʼIgbo Ndị Ugbu a nke dịrị onye ọbụla ịgụ, © 1980, 1988, 2019, 2020 Biblica, Inc. Used under CC BY-SA 4.0.
- **BSRK:** Biblica® Buɗaɗɗen Littafi Mai Tsarki, Sabon Rai Don Kowa™, © 2009, 2020 Biblica, Inc. Used under CC BY-SA 4.0.

`Biblica` is a registered trademark of Biblica, Inc.; the trademark is retained with the unmodified text. The exact upstream copyright pages are stored in `assets/bible/rights/`. The corpus packaging removes USFM markup but changes no verse wording, punctuation or language text. Any future derivative must remain CC BY-SA 4.0 and retain the required notices.

## 2. English editions not installed

| Edition | Rights holder / official route | Verified restriction | VSL status |
|---|---|---|---|
| New King James Version (NKJV) | Thomas Nelson / HarperCollins; API.Bible catalogue and terms | A Standard License/API listing is not permission to bundle or redistribute the complete text. API terms, user limits and storage/offline conditions must be checked for the intended application. | **Awaiting authorization.** No full text is downloaded, embedded or activated. |
| New International Version (NIV) | Biblica, [permissions](https://www.biblica.com/permissions/) | General quotation limits (500 verses, no complete book, under 25%) do not authorize a complete Bible. Biblica states full-Bible licensing is for registered legal entities; Express Licensing is limited to qualifying non-commercial apps without AI/ML features. VSL uses speech/AI-related processing. | **Awaiting authorization.** No full text is downloaded, embedded or activated. A legal-entity licence and written scope covering offline storage, distribution and AI/ML processing are outstanding. |
| New Living Translation (NLT) | Tyndale; [permissions](https://www.tyndale.com/permissions), [NLT API](https://api.nlt.to/), [API.Bible](https://api.bible/) | Tyndale directs app requests to API.Bible. The public NLT API is announced to end on 2027-01-01; it is not a durable offline/bundling permission. | **Awaiting authorization.** No public API dependency is built. A sustainable written licence covering local storage and distribution is outstanding. |
| English Standard Version (ESV) | Crossway, [permissions](https://www.crossway.org/permissions/) | Limited quotation conditions do not authorize a complete text. Crossway states ESV text may not be used, accessed or processed by AI systems without authorization. | **Not authorized for intended use.** No ESV text is installed or sent to semantic/AI processing. Written permission covering both display and AI processing is outstanding. |
| New American Standard Bible (NASB) | Lockman Foundation, [permission information](https://www.lockman.org/permission-to-quote-copyright-trademark-information/) | Published quotation policy limits (1,000 verses, no complete book, no more than 50%, no more than 1,000 verses in an electronic retrieval system) do not establish full-app distribution or offline bundling rights. | **Awaiting authorization.** No full text is downloaded, embedded or activated. Express full-text/app, offline and AI-processing permission is outstanding. |
| World English Bible (WEB) | Public domain / eBible | Public domain. | **Public domain verified.** Available through the existing validated import path; not silently substituted for another edition. |

## 3. API.Bible review points

Any future API.Bible route must satisfy the edition-specific licence, attribution, content-protection, offline refresh (at least every 30 days where offline storage is allowed), removal-on-termination and AI/ML restrictions. API access is not treated as bundling permission. No API key is stored in source, assets or an unprotected executable, and no API content is embedded in the installer under this register.

## 4. Outstanding actions

1. Obtain written NIV, NKJV, NLT, ESV and NASB permission for the precise VSL distribution model (offline or API), local storage, commercial/non-commercial status and AI/ML processing.
2. Record the legal entity, signatory and licence scope for each approval; no application is submitted with invented identity or authority.
3. Re-check the NLT route before 2027-01-01 and do not make it a permanent dependency.
4. Re-run the checksum/coverage report if an upstream eBible edition changes; update `assets/bible/SHA256SUMS` and this register together.
5. Keep the CC BY-SA attribution and upstream copyright pages in every packaged build.

## 5. Source and integrity record

- Download date: **2026-11-27**
- Upstream archives: `https://ebible.org/Scriptures/yor_usfm.zip`, `ibo_usfm.zip`, `hausa_usfm.zip`
- Upstream archive dates: 2026-10-30 (eBible server metadata)
- Canonical JSON checksums and sizes: `assets/bible/SHA256SUMS`
- Corpus validator: `src/vsl/retrieval/translations.py` (`validate_payload`)
- Coverage: OYCB 31,087 verse records; BIUO 31,103; BSRK 31,087; KJV 31,102; ASV 31,086. All five validate against 66 books and 1,189 chapters. ASV/OYCB/BSRK each omit 16 KJV-numbered references (for example Acts 8:37 and John 5:4); these are reported as unavailable and are never filled from another translation.
- Machine-readable coverage, missing-reference samples and per-file SHA-256 checksums: `bench_out/n1110h_stabilization/translation_validation.json` and `assets/bible/SHA256SUMS`.
- Metadata is stored with each dataset (`language`, `licence`, `copyright`, `source`, `source_identity`, `source_revision`, `retrieved`, `coverage`, `attribution`) and is shown in Settings → Language. KJV and ASV are explicitly marked public domain; the Nigerian editions are explicitly marked CC BY-SA 4.0.
- No permission application, legal-entity attestation or signature was invented or submitted for any restricted edition.
