# Security and privacy

Run the application for one user on a trusted device. The Python standard library server listens only on IPv4 loopback. Serve the printed URL and avoid exposing it via a proxy, tunnel or port forward. The server validates Host and Origin and requires a custom header on writes. Its local API is accessible to processes under the device's local security boundary. Keep backups private and store JSON on a local filesystem.

Bookmark HTML is parsed as data. The UI inserts text as text, loads assets from the same origin, disables DNS prefetch, and uses HTTP(S) links with no referrer when explicitly opened. The app records no request logs. Browser history, backups and explicitly opened sites fall under the device and browser's own retention policies.

Report issues privately to the project owner with a synthetic fixture, expected behavior and observed behavior. Leave personal bookmark libraries and credentials out of reports.
