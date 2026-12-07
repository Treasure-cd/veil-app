use anchor_lang::prelude::*;

use crate::constants::{MAX_ALLOWED_MINTS, MAX_RECIPIENTS};

/// Program-wide configuration. The first initialization must be signed by the
/// program's upgrade authority so nobody can front-run the allowlist.
#[account]
#[derive(InitSpace)]
pub struct Config {
    pub admin: Pubkey,
    pub allowed_mints: [Pubkey; MAX_ALLOWED_MINTS],
    pub allowed_mint_count: u8,
    pub paused: bool,
    pub bump: u8,
}

#[derive(
    AnchorSerialize, AnchorDeserialize, Clone, Copy, Default, InitSpace, PartialEq, Eq, Debug,
)]
pub struct Recipient {
    pub wallet: Pubkey,
    pub amount: u64,
}

#[derive(AnchorSerialize, AnchorDeserialize, Clone, Copy, InitSpace, PartialEq, Eq, Debug)]
pub enum EscrowState {
    Initialized,
    Funded,
    Locked,
    Released,
    Cancelled,
    Refunded,
}

impl Default for EscrowState {
    fn default() -> Self {
        Self::Initialized
    }
}

/// One PDA per agreement. Seeds: `["escrow", depositor, escrow_id_le_bytes]`.
#[account]
#[derive(InitSpace)]
pub struct Escrow {
    pub version: u8,
    pub depositor: Pubkey,
    pub mint: Pubkey,
    pub escrow_id: u64,
    pub total_amount: u64,
    pub released_amount: u64,
    pub recipient_count: u8,
    pub recipients: [Recipient; MAX_RECIPIENTS],
    /// Bit `i` is set when recipient `i` has been paid.
    pub released_bitmap: u64,
    pub release_at: i64,
    pub created_at: i64,
    pub funded_at: i64,
    pub locked_at: i64,
    pub released_at: i64,
    pub cancelled_at: i64,
    pub refunded_at: i64,
    pub state: EscrowState,
    /// Commitment to the off-chain agreement metadata (title, participants, etc).
    pub agreement_hash: [u8; 32],
    pub bump: u8,
    pub vault_bump: u8,
}

impl Escrow {
    pub fn is_fully_released(&self) -> bool {
        self.released_amount == self.total_amount
    }

    pub fn is_released(&self, index: usize) -> bool {
        self.released_bitmap & (1u64 << index) != 0
    }
}
