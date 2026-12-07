use anchor_lang::prelude::*;
use anchor_spl::token::TokenAccount;

use crate::{
    constants::{ESCROW_SEED, VAULT_SEED},
    error::ErrorCode,
    events::EscrowLocked,
    state::{Escrow, EscrowState},
};

#[derive(Accounts)]
pub struct LockEscrow<'info> {
    pub depositor: Signer<'info>,

    #[account(
        mut,
        seeds = [ESCROW_SEED, depositor.key().as_ref(), &escrow.escrow_id.to_le_bytes()],
        bump = escrow.bump,
        has_one = depositor,
    )]
    pub escrow: Account<'info, Escrow>,

    #[account(
        seeds = [VAULT_SEED, escrow.key().as_ref()],
        bump = escrow.vault_bump,
        constraint = vault.mint == escrow.mint @ ErrorCode::VaultMismatch,
        constraint = vault.owner == escrow.key() @ ErrorCode::VaultMismatch,
    )]
    pub vault: Account<'info, TokenAccount>,
}

pub fn handle_lock_escrow(ctx: Context<LockEscrow>) -> Result<()> {
    require!(
        ctx.accounts.escrow.state == EscrowState::Funded,
        ErrorCode::InvalidState
    );
    require!(
        ctx.accounts.vault.amount == ctx.accounts.escrow.total_amount,
        ErrorCode::VaultMismatch
    );

    let escrow = &mut ctx.accounts.escrow;
    escrow.state = EscrowState::Locked;
    escrow.locked_at = Clock::get()?.unix_timestamp;

    emit!(EscrowLocked {
        escrow: escrow.key(),
        depositor: escrow.depositor,
        total_amount: escrow.total_amount,
    });
    Ok(())
}
