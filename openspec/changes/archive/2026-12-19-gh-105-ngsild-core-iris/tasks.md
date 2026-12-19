## 1. Alert detail

- [x] 1.1 Add the NGSI-LD core namespace to the vocabularies of `AlertText.jsx`, with `location`, `observationSpace` and `operationSpace` as attributes all the same. Verified by unit tests in `tests/alerts/alerts.test.jsx`: core terms (`ListProperty`, `hasValue`, `Relationship`) are no attributes and their menu only offers copying (scenario "Vocabulary term"; fail on main), and `location` is an attribute (scenario "An attribute NGSI-LD's core defines").
