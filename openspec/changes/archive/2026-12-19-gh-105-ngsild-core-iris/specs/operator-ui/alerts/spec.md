## MODIFIED Requirements

### Requirement: IRIs in the alert detail
The alert detail SHALL show the resource as its full IRI with the entity's context menu, and give each IRI in the alert's event, text, value, attributes and history a context menu, opened by a right click or by Shift+F10 or the Menu key. An IRI that names an attribute of the alert's resource, or a sub-attribute after `==>`, SHALL lead to that attribute in the Data explorer. An entity IRI SHALL offer the entity's items, and every IRI SHALL be copyable.

#### Scenario: Go to an attribute
- **WHEN** the operator opens the context menu of an attribute IRI in the alert detail and chooses to go to the attribute
- **THEN** the Data explorer opens the alert's resource with that attribute's line in view and marked

#### Scenario: Go to a sub-attribute
- **WHEN** the alert text names an attribute with a dataset index, then `==>` and a second IRI, and the operator goes to the second IRI
- **THEN** the Data explorer opens the resource with the attribute's sub-attributes expanded and the sub-attribute's line marked

#### Scenario: Entity IRI
- **WHEN** the operator focuses an entity IRI in the alert text and presses Shift+F10
- **THEN** the menu offers going to the entity in the Data explorer, starting a new incident, showing its active incidents and its incident history, and copying the IRI

#### Scenario: Vocabulary term
- **WHEN** the alert text quotes a term of the XML Schema, RDF, RDF Schema, SHACL or NGSI-LD core vocabularies, such as a datatype or an attribute type like `https://uri.etsi.org/ngsi-ld/ListProperty`
- **THEN** it is not taken for an attribute, and its menu only offers copying the IRI

#### Scenario: An attribute NGSI-LD's core defines
- **WHEN** the alert text names `https://uri.etsi.org/ngsi-ld/location`, `observationSpace` or `operationSpace` of the resource
- **THEN** it is taken for the attribute it is, and leads to it in the Data explorer

#### Scenario: Text reads the same
- **WHEN** an alert's text holds IRIs
- **THEN** the detail shows the alert's text character for character, with only the IRIs marked as having a menu
