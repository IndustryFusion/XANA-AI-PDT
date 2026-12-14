## Decisions

1. **The whole NGSI-LD core namespace is a vocabulary.** Its terms in validation texts are attribute types (`Property`, `ListProperty`, `Relationship`), members (`hasValue`, `hasObject`) and system attributes. *Alternative:* list single terms. Rejected: the list would lag behind the core context.
2. **Except the core attributes of an entity.** `location`, `observationSpace` and `operationSpace` are attributes an entity has, and an alert about them should still lead to them. *Alternative:* no exception. Rejected: a count or datatype alert on `location` would lose its way to the attribute.

No conflict with `architecture.md` or other specs.
