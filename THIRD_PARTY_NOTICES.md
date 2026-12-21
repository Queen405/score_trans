# Third-Party Notices

Score Trans original work is licensed under **AGPL-3.0-or-later**. See
[NOTICE](NOTICE) and the [section 7 attribution terms](ADDITIONAL_TERMS.md).
Third-party components retain their own licenses. This list covers the
desktop distribution and dependencies required at runtime.

The short version:

| Component | License | Where |
| --- | --- | --- |
| Score Trans desktop app (`desktop/`) | AGPL-3.0-or-later | [`desktop/LICENSE`](desktop/LICENSE) |
| Score Trans website (`website/`) | AGPL-3.0-or-later | [`website/LICENSE`](https://github.com/Queen405/score-trans-website/blob/main/LICENSE) |
| Score Trans backend (`backend/`) | AGPL-3.0-or-later | [`backend/LICENSE`](backend/LICENSE), [`backend/NOTICE`](backend/NOTICE) |
| Modified Audiveris (`third_party/audiveris/`) | AGPL-3.0-or-later | [`third_party/audiveris/LICENSE`](third_party/audiveris/LICENSE) |
| PyMuPDF (`pymupdf`) | AGPL-3.0 or Artifex commercial | <https://github.com/pymupdf/PyMuPDF> |
| Bravura music font | SIL Open Font License 1.1 | <https://github.com/steinbergmedia/bravura> |
| Finale Jazz / Finale Jazz Text fonts | MakeMusic EULA (see below) | <https://www.makemusic.com/> |
| Java runtime built from Eclipse Temurin JDK 25 | GPL-2.0-with-Classpath-exception | <https://adoptium.net/> |

## Piano recordings

The desktop app includes 30 Salamander Grand Piano V3 samples by Alexander
Holm under [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/).
The audio streams are unchanged. See the [sample notice](desktop/src/renderer/public/audio/piano/NOTICE.txt)
for the source and filename changes.

## GNU Affero General Public License components

The following components are licensed under **AGPL-3.0-or-later** and are
distributed inside the installer:

1. **Score Trans desktop app** — original Electron and Vue code in `desktop/`.
2. **Modified Audiveris 5.10.2** — the OMR engine. The complete corresponding
   source, including every modification, is in `third_party/audiveris/` in this
   repository and in every release tag. See
   [`third_party/audiveris/MODIFICATIONS.md`](third_party/audiveris/MODIFICATIONS.md).
3. **Score Trans backend** — because it imports PyMuPDF in-process, the
   distributed backend is treated as an AGPL-3.0-or-later combined work. Its source
   is in `backend/` in this repository. See [`backend/NOTICE`](backend/NOTICE).

Corresponding source for a released installer:

- Repository: <https://github.com/Queen405/score_trans>
- The release tag matching the installer version (for example `v1.1.1`):
  <https://github.com/Queen405/score_trans/tags>
- The source archive for the matching tag.

When distributing a covered modified version, preserve notices, identify
changes and dates, and provide corresponding source as required by §§4–6.
For modified programs supporting remote network interaction, §13 requires
a prominent offer of corresponding source at no charge to remote users.

## PyMuPDF

The backend uses **PyMuPDF** (`pymupdf`) for PDF rendering and page extraction.
PyMuPDF is dual-licensed:

- **GNU Affero General Public License v3.0**, or
- a **commercial license** from Artifex Software.

Score Trans uses the AGPL option.
The full PyMuPDF license text is shipped next to the backend as `PyMuPDF-COPYING`
and is available at <https://github.com/pymupdf/PyMuPDF/blob/master/COPYING>.

## Fonts

- **Bravura** — Copyright © 2021 Steinberg Media Technologies GmbH, with Reserved
  Font Name "Bravura". Licensed under the **SIL Open Font License, Version 1.1**.
  Score Trans ships a copy in `backend/score_trans/assets/fonts/` with the license
  text in `OFL-Bravura.txt`; the same font is also embedded in Audiveris.
- **Leland** — Copyright © 2021 MuseScore BVBA, with Reserved Font Name
  "Leland". Licensed under the **SIL Open Font License, Version 1.1**.
  Score Trans engraves arpeggios and trill tails with two static glyph outlines
  extracted from the copy of Leland bundled in Audiveris, U+EAA9 and U+EAAD.
  The extracted outlines and `OFL-Leland.txt` are in
  `backend/score_trans/assets/fonts/`.
- **Noto Serif SC / Noto Serif CJK** — Copyright © Google. Licensed under the
  **SIL Open Font License, Version 1.1**. License text:
  `backend/score_trans/assets/fonts/OFL-NotoSerifCJK.txt`.
- **Finale Jazz** and **Finale Jazz Text** — Copyright © MakeMusic, Inc. These
  fonts are shipped inside the Audiveris JAR as part of upstream Audiveris. Their
  embedding metadata carries the MakeMusic EULA: the fonts may be used as permitted
  by the EULA of the product in which they are included, embedded in content as
  permitted by the font's embedding restrictions, and temporarily downloaded to a
  printer. Score Trans does not sell, sublicense, or separately distribute these
  fonts; they remain part of the bundled Audiveris distribution. If you plan to
  redistribute the fonts outside Audiveris, review the MakeMusic EULA first.

## Java runtime

The Windows and macOS installers include a Java runtime built with `jlink` from
**Eclipse Temurin JDK 25** for Audiveris. Temurin is distributed under the **GPL v2 with the Classpath
Exception**. Source and license details: <https://adoptium.net/>.

## Audiveris' Java libraries

The Audiveris distribution in `third_party/audiveris/lib/` contains the upstream
Java dependencies (for example Apache Commons, args4j, EventBus,
commonmark, BSAF, JFreeChart, JNA, and proxymusic). Each JAR retains its own
license metadata. The dependency list is declared in
`third_party/audiveris/app/build.gradle`; upstream license information is at
<https://github.com/Audiveris/audiveris>.

## Python and JavaScript dependencies

- Backend Python dependencies are declared in `pyproject.toml` and pinned in
  `uv.lock`. They are permissively licensed (MIT / BSD / Apache-2.0), with the
  exception of PyMuPDF described above.
- Desktop and website JavaScript dependencies are declared in
  `desktop/package.json` and `website/package.json` and pinned in the
  corresponding lockfiles. The desktop bundles include dependency notices in
  `out/main/NOTICES.txt`, `out/preload/NOTICES.txt` and `out/renderer/NOTICES.txt`
  inside `app.asar`. They are permissively licensed (MIT / ISC /
  Apache-2.0 / BSD).

The desktop build includes local notices for packages distributed without a
license file. The three css-render packages use the
[css-render MIT license](https://github.com/07akioni/css-render/blob/master/LICENSE).
For [vdirs](https://github.com/07akioni/vdirs) and the Vue components from
[xicons](https://github.com/07akioni/xicons), the MIT text is accompanied by
the author listed in the npm package metadata. The Ionicons artwork includes
the [Ionic license](https://github.com/ionic-team/ionicons/blob/v5.5.4/LICENSE).

## Reporting a licensing problem

If you believe a component is missing a notice or is used in a way that does not
match its license, please open an issue at
<https://github.com/Queen405/score_trans/issues>.
