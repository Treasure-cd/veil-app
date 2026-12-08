use anchor_lang::prelude::*;
use anchor_spl::token::{self, Mint, Token, TokenAccount, Transfer};

use crate::{
    constants::{ESCROW_SEED, VAULT_SEED},
    error::ErrorCode,
    events::EscrowRefunded,
    state::{Escrow, EscrowState},
};

#[derive(Accounts)]
pub struct RefundEscrow<'info> {
    #[account(mut)]
    pub depositor: Signer<'info>,

    #[account(
        mut,
        seeds = [ESCROW_SEED, depositor.key().as_ref(), &escrow.escrow_id.to_le_bytes()],
        bump = escrow.bump,
        has_one = depositor,
    )]
    pub escrow: Account<'info, Escrow>,

    #[account(
        mut,
        seeds = [VAULT_SEED, escrow.key().as_ref()],
        bump = escrow.vault_bump,
        constraint = vault.mint == escrow.mint @ ErrorCode::VaultMismatch,
        constraint = vault.owner == escrow.key() @ ErrorCode::VaultMismatch,
    )]
    pub vault: Account<'info, TokenAccount>,

    #[account(
        mut,
        constraint = depositor_token_account.mint == escrow.mint @ ErrorCode::VaultMismatch,
        constraint = depositor_token_account.owner == depositor.key() @ ErrorCode::Unauthorized,
    )]
    pub depositor_token_account: Account<'info, TokenAccount>,

    #[account(constraint = mint.key() == escrow.mint @ ErrorCode::MintNotAllowed)]
    pub mint: Account<'info, Mint>,

    pub token_program: Program<'info, Token>,
}

pub fn handle_refund_escrow(ctx: Context<RefundEscrow>) -> Result<()> {
    let state = ctx.accounts.escrow.state;
    let now = Clock::get()?.unix_timestamp;
    let refundable_before_lock = state == EscrowState::Funded;
    let emergency_before_release =
        state == EscrowState::Locked && now < ctx.accounts.escrow.release_at;
    require!(
        refundable_before_lock || emergency_before_release,
        ErrorCode::RefundNotAllowed
    );
    require!(
        ctx.accounts.escrow.released_amount == 0,
        ErrorCode::FundsAlreadyReleased
    );

    // Return the whole vault balance. A stray transfer into the vault must not
    // be able to block the depositor's refund.
    let amount = ctx.accounts.vault.amount;
    require!(
        amount >= ctx.accounts.escrow.total_amount,
        ErrorCode::VaultMismatch
    );

    let signer_key = ctx.accounts.escrow.depositor;
    let escrow_id_bytes = ctx.accounts.escrow.escrow_id.to_le_bytes();
    let escrow_bump = ctx.accounts.escrow.bump;
    let signer_seeds: &[&[u8]] = &[
        ESCROW_SEED,
        signer_key.as_ref(),
        &escrow_id_bytes,
        &[escrow_bump],
    ];

    let transfer = Transfer {
        from: ctx.accounts.vault.to_account_info(),
        to: ctx.accounts.depositor_token_account.to_account_info(),
        authority: ctx.accounts.escrow.to_account_info(),
    };
    token::transfer(
        CpiContext::new_with_signer(ctx.accounts.token_program.key(), transfer, &[signer_seeds]),
        amount,
    )?;

    let escrow = &mut ctx.accounts.escrow;
    escrow.state = EscrowState::Refunded;
    escrow.refunded_at = now;

    emit!(EscrowRefunded {
        escrow: escrow.key(),
        depositor: escrow.depositor,
        amount,
    });
    Ok(())
}
