# V3 security notes

The current V3 source tree was scanned on 2026-12-02 with `detect-secrets 1.5.0` and verification disabled so no candidate value was sent to an external verifier. The scan covered 130 Git-tracked or new files and reported five potential matches: two example database URLs, two test account passwords, and a high-entropy sequence inside the historical `get-pip.py` bootstrap artifact. These are scanner findings, not proof that every secret is absent. No candidate value is reproduced here.

The inherited V2 Git history contains credentials in an older Compose file. Preserving history means those commits remain reachable in V3. The owners of the affected database, provider API and signing credentials should rotate them in their respective services, then keep the new values only in ignored environment files or a secret manager. This project did not alter V2 history or rotate any external account.

The new assistant accepts authenticated requests and stores user-scoped filters for 30 days. It does not store the user's prompt transcript or CV body in conversation state. Provider hosts are fixed in code; a prompt cannot turn a search into an arbitrary network request. The optional Ollama role extractor does not receive CV text and cannot set hard filters. Job descriptions remain data rather than model or tool instructions. Before production deployment, add a full dependency and history scan, database least-privilege review, external provider terms review, and privacy retention testing.

To repeat the current-tree scan locally, install `detect-secrets>=1.5,<2`, scan Git-tracked files plus new files, and review findings without printing their values. A scan of Git history is a separate operation and requires handling any discovered values as sensitive.
