use anchor_lang::prelude::*;
use anchor_spl::token::{self, Mint, Token, TokenAccount, Transfer};

use crate::{
    constants::{ESCROW_SEED, MAX_RELEASE_BATCH, VAULT_SEED},
    error::ErrorCode,
    events::{EscrowReleased, RecipientReleased},
    state::{Escrow, EscrowState, Recipient},
};

#[derive(Accounts)]
pub struct ReleaseEscrow<'info> {
    /// Anyone may submit a release after `release_at`; funds can only go to the
    /// recipient wallets committed when the escrow was initialized.
    pub caller: Signer<'info>,

    #[account(
        mut,
        seeds = [ESCROW_SEED, escrow.depositor.as_ref(), &escrow.escrow_id.to_le_bytes()],
        bump = escrow.bump,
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

    #[account(constraint = mint.key() == escrow.mint @ ErrorCode::MintNotAllowed)]
    pub mint: Account<'info, Mint>,

    pub token_program: Program<'info, Token>,
}

pub fn handle_release_escrow<'info>(
    ctx: Context<'info, ReleaseEscrow<'info>>,
    indexes: Vec<u8>,
) -> Result<()> {
    require!(
        ctx.accounts.escrow.state == EscrowState::Locked,
        ErrorCode::InvalidState
    );
    require!(
        !indexes.is_empty() && indexes.len() <= MAX_RELEASE_BATCH,
        ErrorCode::InvalidBatch
    );
    require!(
        ctx.remaining_accounts.len() == indexes.len(),
        ErrorCode::InvalidBatch
    );
    require!(
        Clock::get()?.unix_timestamp >= ctx.accounts.escrow.release_at,
        ErrorCode::NotReleasableYet
    );
    require!(
        ctx.accounts.escrow.released_amount < ctx.accounts.escrow.total_amount,
        ErrorCode::AlreadyFullyReleased
    );

    let recipient_count = usize::from(ctx.accounts.escrow.recipient_count);
    let mut batch_bitmap: u64 = 0;
    let mut plan: Vec<(usize, Recipient)> = Vec::with_capacity(indexes.len());
    let mut batch_total: u64 = 0;

    for (slot, raw_index) in indexes.iter().enumerate() {
        let index = usize::from(*raw_index);
        require!(index < recipient_count, ErrorCode::InvalidRecipientIndex);
        require!(
            !ctx.accounts.escrow.is_released(index),
            ErrorCode::AlreadyReleased
        );
        require!(
            batch_bitmap & (1u64 << index) == 0,
            ErrorCode::AlreadyReleased
        );
        batch_bitmap |= 1u64 << index;

        let recipient = ctx.accounts.escrow.recipients[index];
        let destination = Account::<TokenAccount>::try_from(&ctx.remaining_accounts[slot])?;
        require_keys_eq!(
            destination.mint,
            ctx.accounts.escrow.mint,
            ErrorCode::InvalidDestination
        );
        require_keys_eq!(
            destination.owner,
            recipient.wallet,
            ErrorCode::InvalidDestination
        );

        batch_total = batch_total
            .checked_add(recipient.amount)
            .ok_or(ErrorCode::ArithmeticOverflow)?;
        plan.push((index, recipient));
    }

    let signer_key = ctx.accounts.escrow.depositor;
    let escrow_id_bytes = ctx.accounts.escrow.escrow_id.to_le_bytes();
    let escrow_bump = ctx.accounts.escrow.bump;
    let signer_seeds: &[&[u8]] = &[
        ESCROW_SEED,
        signer_key.as_ref(),
        &escrow_id_bytes,
        &[escrow_bump],
    ];

    for (slot, (_, recipient)) in plan.iter().enumerate() {
        let transfer = Transfer {
            from: ctx.accounts.vault.to_account_info(),
            to: ctx.remaining_accounts[slot].clone(),
            authority: ctx.accounts.escrow.to_account_info(),
        };
        token::transfer(
            CpiContext::new_with_signer(
                ctx.accounts.token_program.key(),
                transfer,
                &[signer_seeds],
            ),
            recipient.amount,
        )?;

        emit!(RecipientReleased {
            escrow: ctx.accounts.escrow.key(),
            index: indexes[slot],
            recipient: recipient.wallet,
            amount: recipient.amount,
        });
    }

    let escrow = &mut ctx.accounts.escrow;
    escrow.released_bitmap |= batch_bitmap;
    escrow.released_amount = escrow
        .released_amount
        .checked_add(batch_total)
        .ok_or(ErrorCode::ArithmeticOverflow)?;
    require!(
        escrow.released_amount <= escrow.total_amount,
        ErrorCode::AmountMismatch
    );

    if escrow.is_fully_released() {
        escrow.state = EscrowState::Released;
        escrow.released_at = Clock::get()?.unix_timestamp;
        emit!(EscrowReleased {
            escrow: escrow.key(),
            total_amount: escrow.total_amount,
        });
    }
    Ok(())
}
