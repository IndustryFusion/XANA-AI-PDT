Issue: #105

# Proposal

## Why

The alert detail takes every `http(s)` IRI that is no XML Schema, RDF, RDF Schema or SHACL term for an attribute of the alert's resource and offers *Go to the attribute in the data explorer*. Validation texts also quote NGSI-LD core IRIs such as `https://uri.etsi.org/ngsi-ld/ListProperty` or `ngsi-ld:hasValue`, which are attribute types and members, not attributes, so the offer leads nowhere.

## What Changes

- The NGSI-LD core vocabulary (`https://uri.etsi.org/ngsi-ld/`) joins the vocabularies whose terms are never taken for attributes: such an IRI offers only copying.
- The attributes NGSI-LD's core defines for an entity (`location`, `observationSpace`, `operationSpace`) stay attributes and keep leading to the attribute.

## Capabilities

### Modified Capabilities
- `operator-ui/alerts`: the *IRIs in the alert detail* requirement lists the NGSI-LD core vocabulary.

## Out of Scope

- Other vocabularies a package may use; the alert detail recognises the attribute by its IRI only.

## Impact

`architecture.md`: none of its sections is affected. Code: `frontend/src/features/alerts/AlertText.jsx`.
