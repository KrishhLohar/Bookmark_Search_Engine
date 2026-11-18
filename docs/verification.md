# Verification record

Review build 0.1.0. Local environment was Apple M2, macOS 26.5.1 arm64, CPython 3.12.13, Node.js 25.1.0 and Chrome 157.0.8103.79.

| Check | Review status | Evidence |
|---|---|---|
| T3-01 through T3-05 | Passed locally | Focused Python tests and traceability CSV |
| Python integration and system | Passed locally | 12 tests total including invalid input, concurrency, pagination, persistence and rollback |
| Chromium UI | Passed locally | Import from the file picker, partial and rejected imports, AND/OR, match detail, folder navigation, rebuild, restart and Unicode |
| Accessibility | Passed automated check locally | axe reported zero violations in desktop results and narrow mobile layout. Reflow checked at 390 and 320 px. |
| Privacy | Passed local checks | Browser request watch observed zero non-local requests while importing, searching and rebuilding. Plain text rendering, local binding, restricted request headers and private file permissions checked. |
| Browser dependency audit | Passed locally | npm audit reported zero known vulnerabilities in four audited packages at the time of the run. |
| GitHub CI and tagged release | Pending | Pinned workflow prepared and awaiting publication after review. |
| Owner acceptance | Pending | Review using the running sample and the README walkthrough. |

Source and dependency review covered the HTML parsing boundary, URL restrictions, text rendering, cross-origin requests, directory and file permissions, atomic writes, response caching, and exclusive write ownership. Test-only dependencies are locked by integrity hash. Browser tools were installed from the public npm registry. They are used only by maintainers and CI, with no accounts or credentials required. Playwright Core 1.65.1 is Apache-2.0, while axe-core 4.14.1 and its Playwright adapter 4.14.0 are MPL-2.0. The review build's Python line coverage was measured with coverage.py 7.10.7 (Apache-2.0). The runtime has zero third-party dependencies. The GitHub workflow pins checkout, setup-python and setup-node to tag-verified full commit SHAs with read-only contents permission.

## Benchmark

`python3.12 -m benchmarks.search` uses 20,000 synthetic records with a fixed seed. Both methods have pretokenized search data, return identical document IDs and term frequencies, and use the same ranking implementation. Preparation and repeated queries are timed separately. Each result is a median of seven runs with 12 lookups per run. The raw JSON Lines record contains the measured values.

| Query | Mode | Matches | Index (ms) | Scan (ms) |
|---|---|---:|---:|---:|
| rare topic17 | OR | 218 | 0.146 | 3.704 |
| rare reference | AND | 184 | 0.343 | 5.518 |
| reference collection | OR | 20,000 | 12.231 | 12.167 |
| rare unknown | AND | 0 | 0.003 | 3.616 |

Index preparation measured 111.275 ms and scan preparation 80.889 ms. The index avoided scanning most records in sparse queries. In the dense query, both methods scored and ranked every bookmark. The timings cover search computation on one machine, excluding browser rendering and file I/O.
