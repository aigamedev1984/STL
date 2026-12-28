# Preview identity generation

The local preview identity build creates one persistent gameplay identity for each building and road feature. The canonical identity source is the Overture feature ID, namespaced by entity type and dataset. Unique upstream source record aliases are retained to survive an Overture feature ID change when an unambiguous upstream identity is available. OSM version suffixes are removed from record IDs because the primitive ID, not its edit version, identifies the OSM object.

Ambiguous upstream aliases—such as one OSM road way represented by several Overture road segments—are deliberately omitted from all affected features. The Overture feature ID remains canonical. If a later source refresh makes an alias ambiguous or maps it to multiple prior identities, the identity builder fails closed; it does not guess.

Run during map refresh:

    python scripts/world/build_preview_identity_registry.py --build-dir artifacts/map-build --previous public/data/world-identities.json --output artifacts/map-build/world-identities.json --release-id 2026-12-16.0

The generated registry is then gzip-compressed deterministically, packaged as a content-addressed local asset, and checksum-validated alongside the building, road, and terrain assets. On subsequent refreshes, the previous registry is read from the identity asset named by the currently committed map manifest; no duplicate uncompressed registry copy is kept. Registry schema 1.1.0 retains license metadata on every source alias.
