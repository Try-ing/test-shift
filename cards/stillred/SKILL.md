# stillred | The same test identity and failure category appear twice.

Keep this comparison in review. Do not describe the candidate as green. Compare failure messages and environment locally before deciding whether the underlying defect is the same. Identical identity and category do not establish identical root cause.

If a new passing test was added, report it separately. It cannot clear an existing failure. For example, 117 passes and three failures becoming 120 passes and three failures can contain anywhere from zero to three new breaks when every old identity remains. Pairing the identities resolves that uncertainty.

Ask the owner of the baseline failure to confirm its disposition. Never send raw assertion text, system properties or stack traces as a retrieval query.
