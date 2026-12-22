# ADR-004: Accept Flat `cigar` Table vs Spec Normalized Model

**Date:** 2026-12-22
**Status:** Accepted
**Deciders:** Eric Stephens

## Context

The spec (Appendix A) defines a fully normalized catalog model:
- Company → Brand → Line → Blend → BlendComponent (wrapper/binder/filler) → Leaf
- Size → Product (Blend + Size + vitola_name)

The current implementation has a flat `cigar` table with columns:
- name, brand_id, factory_id, vitola_id
- wrapper, binder_origin, filler_origin, strength, msrp, description

This diverges from the spec's normalized model.

## Decision

Accept the flat `cigar` table as the MVP catalog model. Defer full normalization to a future migration (post-MVP).

## Rationale

1. **MVP Scope**: The spec itself notes "Where normalization stops" — packaging, box counts, EAV tables are out of scope. The flat table captures the essential searchable attributes for MVP.

2. **Import Simplicity**: CSV import (US-CAT-001) works directly against a flat table. Normalized import would require multi-table staging and complex matching logic.

3. **Search Performance**: Flat table avoids joins for the common "search cigars" query pattern. Trigram indexes on `cigar.name` + `brand.name` satisfy FR-C3.

4. **Migration Cost**: Normalizing now would require:
   - Data migration from flat to normalized
   - Updated import logic
   - Updated API schemas and UI
   - Risk of data loss

5. **Future Migration Path**: The flat table can be migrated to the normalized model later:
   - Brand/Factory/Vitola already exist as separate tables
   - Line/Blend/BlendComponent/Leaf/Product/Size can be added
   - `cigar` becomes a view or is deprecated

## Consequences

- **Positive**: Faster MVP delivery; simpler import; adequate for search/filter
- **Negative**: Duplicate blend data across sizes; no blend-level queries (e.g., "all sizes of this blend"); reformulation tracking limited
- **Mitigation**: Document in spec; plan normalized migration for v1.1

## Follow-up

- Create migration plan for normalized model before CSV import ships
- Add `blend_id` to `cigar` as transitional step
- Update import logic to populate normalized tables