# Escrow is permanently deprecated

Escrow was the only testnet/devnet-only part of Veil. It is no longer an
application feature and must not be re-enabled.

The following are intentionally absent from the active product:

- API routes, backend models, and chain-reader code
- frontend routes, navigation, transaction clients, and configuration
- Anchor/Cargo workspace registration and program IDs

`contract/veil_escrow` and the escrow documentation remain only as historical
audit artifacts. The archived program contains a compile-time failure on
purpose. Do not remove that guard or restore any of the deleted surfaces. A
future custody product must be designed and reviewed as a new feature.
