One entry in the Traycer artifact `<artifacts_root>/contract-registry`. Append to the Index table and to the Entries section; the next free `C-NNN`. Entries are append-only: a changed shape is a new entry naming the one it supersedes. Status ladder: proposed → recorded → built → superseded / withdrawn. Only the foreman moves an entry past `proposed`.

---

### C-NNN · <surface, one line>

| Field | Value |
|---|---|
| Provider | M<N> · <issue that builds it> |
| Consumers | M<N> (<issues>), … |
| Shape | <columns with types and nullability, RPC signature, or interface; what NULL or "no row" means> |
| Status | proposed / recorded / built / superseded by C-NNN / withdrawn |
| Dates | proposed <date> · recorded <date> · built <date> |
| Tracker relation | <consumer> ← <provider> (verified <date>) |
| Evidence | <what the project's evidence_rules accept, e.g. migration version / PR + merge commit / deploy ref> or "none yet" |
| Source | <where the agreement was made: tracker comment, memory observation, artifact, owner chat> |
| Change rule | <who must be told before the provider changes it, and how> |
