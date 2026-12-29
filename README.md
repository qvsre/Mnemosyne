# Mnemosyne

An offline-first desktop notebook for collecting ideas and exploring the connections between them.

![Mnemosyne showing a notebook with sample notes](assets/screenshot.png)

> **Early prototype.** Mnemosyne is usable for experimentation, but it is incomplete and has not received an independent security review. Keep separate backups and do not use it as the only copy of important or sensitive information.

## Features

- Write Markdown notes with folders, tags, attachments, autosave and revision history.
- Search locally with full-text search or an optional, bounded statistical concept search.
- Explore wiki links, related notes, backlinks, a graph and source-linked context.
- Review note revisions and relationship decisions on a timeline.
- Back up and restore vaults, including an experimental encrypted option.
- Import text-based PDFs in a restricted Linux sandbox when the required tools are installed.
- Optionally ask a locally installed Ollama model about selected note excerpts, after confirmation.

Core notebook features work offline. Concept search uses a small corpus-specific statistical index, not a pretrained embedding model; related-note scores and possible differences are suggestions, not established facts.

## Getting started

You need Python 3 with Tk and SQLite FTS5. Clone this repository and run:

```sh
python3 app.py
```

Choose a plaintext or encrypted vault when prompted. Encrypted vaults and backups require system libsodium; working encrypted vaults also require POSIX file locking. A lost password cannot be recovered.

The application has been exercised on Linux. Windows and macOS have not been verified, and there is no platform installer. See the [user guide](docs/user-guide.md) for usage and optional PDF and assistant requirements.

## Privacy and security

Encrypted vaults are experimental, store decrypted data in process memory and have a 48 MB snapshot limit. They have not been independently audited. Plaintext vaults and ordinary exports are unencrypted. Deletion does not guarantee secure erasure. Read the [threat model](docs/threat-model.md) and [privacy notes](docs/privacy.md) before use.

## Development

```sh
python3 -m unittest discover -s tests -v
python3 scripts/build.py mnemosyne.pyz
python3 mnemosyne.pyz --version
```

Desktop tests require a display and `MNEMOSYNE_GUI_TEST=1`. The application archive requires Python, Tk and SQLite; it is not a standalone installer.

## License

MIT. See [LICENSE](LICENSE). Mnemosyne is by Dolores. Optional system dependencies and models have their own licenses; see [third-party notices](THIRD_PARTY_NOTICES.md).
