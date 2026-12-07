use anchor_lang::prelude::*;

#[constant]
pub const CONFIG_SEED: &[u8] = b"config";

#[constant]
pub const ESCROW_SEED: &[u8] = b"escrow";

#[constant]
pub const VAULT_SEED: &[u8] = b"vault";

/// The v1 escrow is deliberately bounded so every recipient commitment fits
/// in one account and the recipient list never needs a Merkle proof.
pub const MAX_RECIPIENTS: usize = 16;

/// A release transaction is bounded by Solana's 1232-byte transaction limit.
/// The caller releases recipients in batches and the program tracks progress.
pub const MAX_RELEASE_BATCH: usize = 4;

pub const MAX_ALLOWED_MINTS: usize = 4;

pub const ESCROW_VERSION: u8 = 1;
