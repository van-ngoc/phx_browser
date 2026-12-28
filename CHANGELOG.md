# Changelog

## 1.0.0 — 2026-12-26
- Architecture zéro-GC complète autour de `BrowserUI` (`ui_chrome.phx`), `dom_html.phx`, `history_store.phx`, `toast.phx` et `main.phx`.
- Intégration des pages système locales (`phx://home`, `history`, `bookmarks`, `downloads`, `privacy`, `cookies`, `permissions`, `certificates`, `network`, `storage`, `cache`, `themes`, `settings`).
- Suite de tests unitaires consolidée dans `test_suite.phx`.
- Scripts de compilation, installation et distribution (`build.sh`, `package.sh`, `verify_release.sh`, `release.sh`, `Makefile`).
