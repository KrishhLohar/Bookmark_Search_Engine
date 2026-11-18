# Bookmark Search Engine

Find browser bookmarks by searching their titles, URLs and folder paths. The app runs on your device and builds an inverted index from a Netscape HTML export. Search with AND or OR, review why a result matched, or browse a folder directly.

![Local browser view with fictional sample bookmarks](docs/demo.png)

## Quick start

The review build was verified on macOS with CPython 3.12 and Chromium. Git is needed to clone the repository. The application itself uses the Python standard library, HTML, CSS and JavaScript. There is no package-install or build step. Linux CI is configured for the publication stage. Windows is outside the current implementation because storage locking uses POSIX `flock`.

From the checkout directory, run:

```sh
python3.12 -m bookmarks --sample
```

Open the printed address, normally `http://127.0.0.1:8763/`. Press Ctrl+C in the terminal to stop. For an empty library, omit `--sample` and use a fresh data path. Use `--port 8764` if the default port is occupied, or `--port 0` to let the OS choose one. `--data PATH` sets the JSON path. The defaults are port 8763 and `data/bookmarks.json`. See all options with `python3.12 -m bookmarks --help`.

## Walkthrough

1. Use **Load sample** in an empty library. Alternatively, use **Download sample** and import the downloaded HTML through **Import bookmarks**. The sample adds 12 fictional bookmarks. Loading it again reports 12 duplicates.
2. Search `design`. Four results appear. **Design Systems Field Guide** scores 3 because “design” occurs once each in its title, URL and folder. Three results score 2 and appear in their original import order.
3. Search `design missing` with AND. No results appear. Select OR and search again to see four. Search `CAFÉ` to find **Café Culture & the City**.
4. Clear the search and select **Reading / Research** to browse two bookmarks in that exact folder.
5. Import an ordinary HTML document to see an error. The 12 bookmarks remain. Import a valid export to continue.
6. Use **Rebuild index**. Stop and restart with the same data path and without `--sample`. The library and ranking persist.

## Import and maintenance

Export bookmarks to HTML using your browser's bookmark manager. Import merges distinct exact URLs and keeps the first stored title and folder for duplicates. Unsupported or malformed entries are skipped and counted. If the entire file is invalid, the library is preserved. The app accepts UTF-8 Netscape HTML up to 8 MiB. A library is limited to 20,000 bookmarks or 24 MiB of serialized JSON, and folder depth to 32. It supports HTTP and HTTPS links without embedded credentials.

Stop the app before making a backup or restoring. Copy the JSON file to a private location. Restore a backup at the configured path or run with `--data path/to/restored.json` after copying it. If JSON is invalid, startup reports the error and preserves the file. To reset, stop the server and move the JSON to a backup location or choose a fresh `--data` path. The index is built from validated JSON on startup. If the port or data file is in use, stop its app instance or choose a separate port or library. The terminal prints startup errors. Import and rebuild reports appear in the app.

## Local HTTP interface

All routes are on the printed loopback origin. Write requests require `X-Bookmark-Client: local`. Send raw bookmark HTML as the body of `POST /api/import`. Both this route and `POST /api/sample` return integer counts `added`, `duplicates` and `skipped`. `POST /api/rebuild` returns `count`. Sample and rebuild take an empty body.

- `GET /api/library` returns `count`, `terms` and `folders` containing folder `id`, `path` and `count`.
- `GET /api/search?q=design&mode=and&page=1` returns `results`, `total`, `page`, `pages` and `terms`. Each result has `title`, `url`, `folder`, `score` and a term-to-count `matches` object. Omit `q` to browse. The optional `folder` value is an ID from the library route. Pages contain up to 24 results. The default mode is AND. A supplied query needs at least one letter or number and has a 256-character limit.
- Errors return a JSON `error` message. Codes include 400 invalid data, 403 request rejected, 404 unknown route, 413 oversized input and 500 local write/read failure.

## Verification and performance

From the checkout directory:

```sh
python3.12 -m unittest discover -s tests -v
python3.12 -m benchmarks.search
```

Browser checks use Node.js 22.12+ and a test-only Chromium installation:

```sh
npm ci --prefix tests/browser --ignore-scripts
tests/browser/node_modules/.bin/playwright-core install chromium
npm --prefix tests/browser test
```

Set `BOOKMARK_PYTHON` to use a different Python 3.12 binary, or `BOOKMARK_CHROME` to point at an installed Chrome executable. On Linux CI the browser installer uses `--with-deps`. See [verification](docs/verification.md), [traceability](docs/requirements_traceability.csv), [architecture](docs/architecture.md) and [measured benchmark data](docs/benchmark.jsonl).

## Privacy, limitations and release

Search uses exact, casefolded tokens, with no stemming, synonyms, diacritic folding or remote indexing. Within a folder, only its own bookmarks are shown. Imports do not fetch pages or external assets. Clicking a bookmark opens the link in a separate tab. Libraries are local plaintext files. See [security](SECURITY.md).

Run from a checkout for local distribution. The release, visibility and project license are pending owner approval. For maintenance and patches, follow the [contribution notes](CONTRIBUTING.md) and retest on supported runtimes before publishing. A possible future extension is phrase matching.

The synthetic fixture was created for this project using reserved `.example` domains. Runtime APIs are provided by [CPython](https://docs.python.org/3.12/). The test-only browser harness uses [Playwright](https://github.com/microsoft/playwright) (Apache-2.0) and [axe-core](https://github.com/dequelabs/axe-core-npm) (MPL-2.0). Development tools and their dependencies are listed in [verification](docs/verification.md).
