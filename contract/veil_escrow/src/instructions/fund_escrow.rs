use anchor_lang::prelude::*;
use anchor_spl::token::{self, Mint, Token, TokenAccount, Transfer};

use crate::{
    constants::{ESCROW_SEED, VAULT_SEED},
    error::ErrorCode,
    events::EscrowFunded,
    state::{Escrow, EscrowState},
};

#[derive(Accounts)]
pub struct FundEscrow<'info> {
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

pub fn handle_fund_escrow(ctx: Context<FundEscrow>) -> Result<()> {
    require!(
        ctx.accounts.escrow.state == EscrowState::Initialized,
        ErrorCode::InvalidState
    );

    let amount = ctx.accounts.escrow.total_amount;
    let transfer = Transfer {
        from: ctx.accounts.depositor_token_account.to_account_info(),
        to: ctx.accounts.vault.to_account_info(),
        authority: ctx.accounts.depositor.to_account_info(),
    };
    token::transfer(
        CpiContext::new(ctx.accounts.token_program.key(), transfer),
        amount,
    )?;

    ctx.accounts.vault.reload()?;
    require!(
        ctx.accounts.vault.amount == amount,
        ErrorCode::VaultMismatch
    );

    let escrow = &mut ctx.accounts.escrow;
    escrow.state = EscrowState::Funded;
    escrow.funded_at = Clock::get()?.unix_timestamp;

    emit!(EscrowFunded {
        escrow: escrow.key(),
        funder: ctx.accounts.depositor.key(),
        amount,
    });
    Ok(())
}
