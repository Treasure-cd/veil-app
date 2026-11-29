use anchor_lang::prelude::*;
use anchor_spl::token::{Mint, Token, TokenAccount};

use crate::{
    constants::{CONFIG_SEED, ESCROW_SEED, ESCROW_VERSION, MAX_RECIPIENTS, VAULT_SEED},
    error::ErrorCode,
    events::EscrowInitialized,
    state::{Config, Escrow, EscrowState, Recipient},
    utils::mint_is_allowed,
};

#[derive(Accounts)]
#[instruction(escrow_id: u64, total_amount: u64, release_at: i64, agreement_hash: [u8; 32], recipients: Vec<Recipient>)]
pub struct InitializeEscrow<'info> {
    #[account(mut)]
    pub depositor: Signer<'info>,

    #[account(seeds = [CONFIG_SEED], bump = config.bump)]
    pub config: Account<'info, Config>,

    #[account(
        init,
        payer = depositor,
        space = 8 + Escrow::INIT_SPACE,
        seeds = [ESCROW_SEED, depositor.key().as_ref(), &escrow_id.to_le_bytes()],
        bump
    )]
    pub escrow: Account<'info, Escrow>,

    pub mint: Account<'info, Mint>,

    #[account(
        init,
        payer = depositor,
        seeds = [VAULT_SEED, escrow.key().as_ref()],
        bump,
        token::mint = mint,
        token::authority = escrow,
    )]
    pub vault: Account<'info, TokenAccount>,

    pub token_program: Program<'info, Token>,
    pub system_program: Program<'info, System>,
}

pub fn handle_initialize_escrow(
    ctx: Context<InitializeEscrow>,
    escrow_id: u64,
    total_amount: u64,
    release_at: i64,
    agreement_hash: [u8; 32],
    recipients: Vec<Recipient>,
) -> Result<()> {
    require!(!ctx.accounts.config.paused, ErrorCode::ConfigPaused);
    require!(
        mint_is_allowed(&ctx.accounts.config, &ctx.accounts.mint.key()),
        ErrorCode::MintNotAllowed
    );
    require!(
        !recipients.is_empty() && recipients.len() <= MAX_RECIPIENTS,
        ErrorCode::InvalidRecipientCount
    );
    require!(total_amount > 0, ErrorCode::InvalidAmount);

    let now = Clock::get()?.unix_timestamp;
    require!(release_at > now, ErrorCode::InvalidReleaseAt);

    let mut stored = [Recipient::default(); MAX_RECIPIENTS];
    let mut sum: u64 = 0;
    for (index, recipient) in recipients.iter().enumerate() {
        require!(recipient.amount > 0, ErrorCode::InvalidAmount);
        require!(
            !recipients[..index]
                .iter()
                .any(|earlier| earlier.wallet == recipient.wallet),
            ErrorCode::DuplicateRecipient
        );
        sum = sum
            .checked_add(recipient.amount)
            .ok_or(ErrorCode::ArithmeticOverflow)?;
        stored[index] = *recipient;
    }
    require!(sum == total_amount, ErrorCode::AmountMismatch);

    let vault = &ctx.accounts.vault;
    require_keys_eq!(
        vault.mint,
        ctx.accounts.mint.key(),
        ErrorCode::VaultMismatch
    );
    require_keys_eq!(
        vault.owner,
        ctx.accounts.escrow.key(),
        ErrorCode::VaultMismatch
    );

    let escrow = &mut ctx.accounts.escrow;
    escrow.version = ESCROW_VERSION;
    escrow.depositor = ctx.accounts.depositor.key();
    escrow.mint = ctx.accounts.mint.key();
    escrow.escrow_id = escrow_id;
    escrow.total_amount = total_amount;
    escrow.released_amount = 0;
    escrow.recipient_count =
        u8::try_from(recipients.len()).map_err(|_| ErrorCode::InvalidRecipientCount)?;
    escrow.recipients = stored;
    escrow.released_bitmap = 0;
    escrow.release_at = release_at;
    escrow.created_at = now;
    escrow.funded_at = 0;
    escrow.locked_at = 0;
    escrow.released_at = 0;
    escrow.cancelled_at = 0;
    escrow.refunded_at = 0;
    escrow.state = EscrowState::Initialized;
    escrow.agreement_hash = agreement_hash;
    escrow.bump = ctx.bumps.escrow;
    escrow.vault_bump = ctx.bumps.vault;

    emit!(EscrowInitialized {
        escrow: escrow.key(),
        depositor: escrow.depositor,
        mint: escrow.mint,
        escrow_id,
        total_amount,
        recipient_count: escrow.recipient_count,
        release_at,
        agreement_hash,
    });
    Ok(())
}
