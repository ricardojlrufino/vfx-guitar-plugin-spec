# Versioning

The specification is **alpha**: anything may change.

| What | Number | Changes when |
|---|---|---|
| Specification | `spec` in a target profile (0.2) | a chapter changes what an implementation must do |
| Source interface | `VFX_API` | the descriptor or the calls change incompatibly |
| Container | version in its header (5) | the header changes meaning; a longer header alone does not |
| Record format | `abi`, per target | the target changes what its firmware loads |
| Effect file, effect list | `version` | an existing field changes meaning |
| Manifest | `manifest` (2) | an existing field changes meaning |
| Protocol | in the information reply (1) | a command or payload changes incompatibly |

Readers ignore unknown JSON fields. Binary formats refuse unknown versions.
