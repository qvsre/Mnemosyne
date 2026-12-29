# Privacy

The notebook has no account, advertising, analytics or telemetry. Core notebook operations run locally. The optional assistant connects to `127.0.0.1:11434` only after the user confirms the question and source-note selection; the separately installed service receives those excerpts and is outside Mnemosyne's control. The application does not download a model. The PDF importer launches a local parser in a network-separated sandbox when supported.

Encrypted vaults protect their snapshot at rest but not filenames, sizes, timestamps, the advisory lock file, process memory, swap, crash dumps, malicious software or explicit plaintext exports. Plaintext vaults and ordinary exports are not encrypted. Optional memory ranking stores access counts, times and importance inside the vault; users can turn recording off and clear signals. Deleting content is not secure erasure and does not remove copies from backups. See [the threat model](threat-model.md).
