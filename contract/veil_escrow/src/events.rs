use anchor_lang::prelude::*;

#[event]
pub struct ConfigInitialized {
    pub admin: Pubkey,
    pub allowed_mint_count: u8,
}

#[event]
pub struct ConfigUpdated {
    pub admin: Pubkey,
    pub allowed_mint_count: u8,
    pub paused: bool,
}

#[event]
pub struct EscrowInitialized {
    pub escrow: Pubkey,
    pub depositor: Pubkey,
    pub mint: Pubkey,
    pub escrow_id: u64,
    pub total_amount: u64,
    pub recipient_count: u8,
    pub release_at: i64,
    pub agreement_hash: [u8; 32],
}

#[event]
pub struct EscrowFunded {
    pub escrow: Pubkey,
    pub funder: Pubkey,
    pub amount: u64,
}

#[event]
pub struct EscrowLocked {
    pub escrow: Pubkey,
    pub depositor: Pubkey,
    pub total_amount: u64,
}

#[event]
pub struct RecipientReleased {
    pub escrow: Pubkey,
    pub index: u8,
    pub recipient: Pubkey,
    pub amount: u64,
}

#[event]
pub struct EscrowReleased {
    pub escrow: Pubkey,
    pub total_amount: u64,
}

#[event]
pub struct EscrowCancelled {
    pub escrow: Pubkey,
    pub depositor: Pubkey,
}

#[event]
pub struct EscrowRefunded {
    pub escrow: Pubkey,
    pub depositor: Pubkey,
    pub amount: u64,
}
