# Publication security review

Actual Git index blobs were exported using git show :path and scanned with detect-secrets 1.5.0 plus structured manual-style checks. Exact matching against original private API key/token/password/base URL values returned zero matches; values were never emitted. Hidden tracked files were included. Checks covered personal emails, user paths, private IPs, credential patterns and phone-like strings. Public reference URLs, example provider URLs and localhost test URLs were reviewed.

Initial scan: 79 text files. No private configuration matches or email/user-path/private-IP findings. 102 entropy candidates: 20 core hash manifest entries and 82 corpus reference identifiers. All 83 corpus refs were verified as 24-character hexadecimal IDs; one did not trigger the entropy threshold. Phone-like matches in the corpus occur outside source text in IDs; demo numeric results and IDs are synthetic/measurement data, not contact information. Screenshot visually inspected.

Original .env, original .git/history, SQLite stores, full traces, API HTTP captures, raw environment metadata and unreviewed experiments are excluded. Model alias withheld because public status was uncertain. Templates contain empty keys and public endpoints. See EXCLUSIONS.md and LICENSE_REVIEW.md.

Scanning cannot establish legal ownership or prove absence of every possible secret. Uncertain artifacts were excluded. Public visibility requires the owner's later decision. CLI authentication is currently missing; no remote repository has been created by preparation.

Final scan: 83 staged files including one inspected PNG; 102 classified hash candidates, zero unexpected candidate files. File manifest and this audit note are included in the final commit. Runtime bytes were also checked against staged blobs after disabling line-ending conversion.
