#![allow(clippy::ptr_arg)] // Anchor instruction args and constraints use Vec by design.

pub mod constants;
pub mod error;
pub mod events;
pub mod instructions;
pub mod state;
pub mod utils;

//! DEPRECATED / DO NOT RE-ENABLE.
//!
//! This is the historical devnet-only escrow program. It is intentionally
//! excluded from the Cargo and Anchor workspaces. Do not add it back to a
//! workspace, configure its program ID, or expose client/API entry points.
//! Any future custody product requires a new, separately reviewed design.

compile_error!("veil_escrow is permanently deprecated; do not build or re-enable it");

use anchor_lang::prelude::*;

pub use constants::*;
pub use instructions::*;
pub use state::*;

declare_id!("8FD1Wg64zrjWZ75bRU1SMotq3jms1BJU1wtNpLacGfnn");

#[program]
pub mod veil_escrow {
    use super::*;

    /// One-time program configuration. Must be signed by the upgrade authority.
    pub fn initialize_config(
        ctx: Context<InitializeConfig>,
        allowed_mints: Vec<Pubkey>,
    ) -> Result<()> {
        crate::instructions::initialize_config::handle_initialize_config(ctx, allowed_mints)
    }

    /// Admin-only maintenance of the mint allowlist and pause flag.
    pub fn update_config(
        ctx: Context<UpdateConfig>,
        allowed_mints: Option<Vec<Pubkey>>,
        paused: Option<bool>,
    ) -> Result<()> {
        crate::instructions::update_config::handle_update_config(ctx, allowed_mints, paused)
    }

    /// Records an agreement and creates an empty vault PDA owned by the escrow.
    pub fn initialize_escrow(
        ctx: Context<InitializeEscrow>,
        escrow_id: u64,
        total_amount: u64,
        release_at: i64,
        agreement_hash: [u8; 32],
        recipients: Vec<Recipient>,
    ) -> Result<()> {
        crate::instructions::initialize_escrow::handle_initialize_escrow(
            ctx,
            escrow_id,
            total_amount,
            release_at,
            agreement_hash,
            recipients,
        )
    }

    /// Moves the exact committed amount from the depositor into the vault.
    pub fn fund_escrow(ctx: Context<FundEscrow>) -> Result<()> {
        crate::instructions::fund_escrow::handle_fund_escrow(ctx)
    }

    /// Makes the recipient commitments immutable and starts the release clock.
    pub fn lock_escrow(ctx: Context<LockEscrow>) -> Result<()> {
        crate::instructions::lock_escrow::handle_lock_escrow(ctx)
    }

    /// Pays a bounded batch of committed recipients. Callable by anyone after
    /// `release_at`; the program enforces destinations and amounts.
    pub fn release_escrow<'info>(
        ctx: Context<'info, ReleaseEscrow<'info>>,
        indexes: Vec<u8>,
    ) -> Result<()> {
        crate::instructions::release_escrow::handle_release_escrow(ctx, indexes)
    }

    /// Cancels an unfunded escrow.
    pub fn cancel_escrow(ctx: Context<CancelEscrow>) -> Result<()> {
        crate::instructions::cancel_escrow::handle_cancel_escrow(ctx)
    }

    /// Returns funds to the depositor before the release window opens.
    pub fn refund_escrow(ctx: Context<RefundEscrow>) -> Result<()> {
        crate::instructions::refund_escrow::handle_refund_escrow(ctx)
    }
}
