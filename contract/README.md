# Archived contracts

This directory contains retired contract code only. The escrow contract is
permanently deprecated because it was testnet/devnet-only.

Do not add `contract/veil_escrow` back to the Cargo or Anchor workspace, build
it, configure its program ID, or restore application/API clients. The crate
contains an intentional compile-time guard. Any future custody contract must
be a new design with a new security review.
