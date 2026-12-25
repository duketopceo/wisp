# Third-party notices

Wisp is AGPL-3.0-only (see LICENSE; releases up to v0.9.0 were MIT). Parts of the cursor buddy and the
HeyClicky-derived behavior follow the projects below. Each license is
reproduced verbatim.

## Clacky 0.2.0

Cursor buddy geometry, spring and timing constants follow
`clacky/shell/ui/overlay.py` in Clacky 0.2.0 (Raynan Wuyep). Reimplemented
in QML and JavaScript; no source is copied.

```
MIT License

Copyright (c) 2026 Raynan Wuyep

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

---

This project incorporates concepts from MIT-licensed projects:
  - farzaa/clicky (https://github.com/farzaa/clicky)
  - Bitshank-2338/clicky-windows (https://github.com/Bitshank-2338/clicky-windows)
Their respective copyright and permission notices are retained where their
code is reused.
```

## clicky-windows (bitshank)

Included in Clacky 0.2.0 as `clacky/shell/LICENSE.bitshank`.
Copyright holder: Shashank Singh.

```
MIT License

Copyright (c) 2026 Shashank Singh

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## farzaa/clicky

Upstream of the Clicky behavior that Clacky and clicky-windows build on.
https://github.com/farzaa/clicky (LICENSE on the main branch).

```
MIT License

Copyright (c) 2026 Farza

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## DeskDive

The changed-region and caret check in `wisp/settle.py` and the
three-ineffective-actions rule in `wisp/actloop/progress.py` are adapted to
Python from `src/frame.rs` and `src/control/gate.rs` of DeskDive
(https://github.com/lymvista/DeskDive, commit 6a9a532), which is offered
under MIT or Apache-2.0. Wisp uses it under the MIT License.

```
MIT License

Copyright (c) 2026 DeskDive contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## ori and OpenCode (downloaded, not bundled)

`wispd install --agents` and the onboarding agents step download these two
programs from their own release pages and run them as separate processes.
Wisp does not include, modify or redistribute them; each keeps its own
license, shipped with the download.

- ori, Apache-2.0, `OpenRouterLabs/ori-releases` on GitHub.
- OpenCode, MIT, `anomalyco/opencode` on GitHub.

## launch-ui (website homepage)

The wisp.observer homepage (`site-app/`) adapts section layouts (navbar, hero,
items, FAQ, call to action, footer), the button, badge, section, item and glow
primitives, the `cn` helper and the theme structure from launch-ui
(https://github.com/launch-ui/launch-ui, fork `duketopceo/launch-ui`). Colours,
type, copy and branding are Wisp's; React renders the page at build time only.
The license is reproduced verbatim, again in
`site-app/licenses/LAUNCH-UI-LICENSE.md`, and in the published `/credits.txt`.

```
MIT License

Copyright (c) 2024 Mikolaj Dobrucki

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
```

The homepage also renders Lucide icons (ISC, https://lucide.dev) to inline SVG
at build time and self-hosts the Outfit typeface (SIL OFL 1.1,
`site-app/licenses/OFL-Outfit.txt`).

## ThreeUI Community (website light and homepage hero)

The homepage hero background (`site-app/src/client/hero.ts`) is ThreeUI
Community's Ribbon Field background (`src/shaders/ribbon-field/`, fork
`duketopceo/threeui`): its shader structure and render loop, recoloured to the
Wisp pop colour and unwrapped from React into one mount function.

The guiding-light preview at `site-3d/light/` uses the `energy-orb` look
from ThreeUI Community (https://github.com/MengTo/threeui) as a design
reference (shader rewritten; the light's shader is original code), and adapts
the `lumen-cta` ghost-button style. No ThreeUI Pro or remote catalog media is
used. The license is reproduced
verbatim, and again in `site-3d/vendor/THREEUI-LICENSE.txt`,
`site-app/licenses/THREEUI-LICENSE.txt` and the published `/credits.txt`.

```
MIT License

Copyright (c) 2026 Meng To

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

Its Newsreader typeface (SIL OFL 1.1, `site-3d/vendor/OFL-Newsreader.txt`) is
self-hosted.

## OpenRouter Python SDK and its dependencies

The OpenRouter provider uses `openrouter` 1.3.310 (OpenRouter, official SDK),
installed at `wispd install` time into `~/.local/share/wisp/venv` from
`requirements/openrouter.lock`, which pins every version with sha256 hashes.
None of this code is copied into Wisp. Each package ships its own license
file, which stays with the installed package.

| Package | Version | License |
|---|---|---|
| openrouter | 1.3.310 | Apache-2.0 |
| httpx | 0.29.0 | BSD-3-Clause |
| httpcore | 1.0.9 | BSD-3-Clause |
| h11 | 0.16.0 | MIT |
| anyio | 4.16.0 | MIT |
| idna | 3.22 | BSD-3-Clause |
| certifi | 2026.11.20 | MPL-2.0 |
| jsonpath-python | 1.1.6 | MIT |
| pydantic | 2.14.4 | MIT |
| pydantic-core | 2.50.5 | MIT |
| annotated-types | 0.8.0 | MIT |
| typing-extensions | 4.16.0 | PSF-2.0 |
| typing-inspection | 0.4.5 | MIT |
