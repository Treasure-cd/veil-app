#![allow(unexpected_cfgs)]

use anchor_lang::prelude::*;
use anchor_lang::system_program::{self, Transfer as SystemTransfer};
use anchor_spl::token_interface::{
    self, Mint, TokenAccount, TokenInterface, TransferChecked,
};

declare_id!("8smeFisqNYAbb28CKCHvxpv8HxEo1nGTSioMcK6P78GQ");

pub const RECEIPT_SEED: &[u8] = b"receipt";

#[program]
pub mod veil_checkout {
    use super::*;

    /// Atomically settles a Veil payment intent in native SOL, optionally splits a
    /// platform fee, and writes a unique PaymentReceipt PDA to prevent double-payment.
    pub fn pay_intent_sol(
        ctx: Context<PayIntentSol>,
        intent_id: [u8; 32],
        amount: u64,
        fee_amount: u64,
    ) -> Result<()> {
        require!(amount > 0, CheckoutError::InvalidAmount);
        require!(
            ctx.accounts.payer.key() != ctx.accounts.recipient.key(),
            CheckoutError::SelfPaymentNotAllowed
        );
        amount
            .checked_add(fee_amount)
            .ok_or(CheckoutError::AmountOverflow)?;

        if fee_amount > 0 {
            require!(
                ctx.accounts.fee_recipient.key() != ctx.accounts.payer.key(),
                CheckoutError::InvalidFeeRecipient
            );
        }

        let clock = Clock::get()?;
        let receipt = &mut ctx.accounts.receipt;
        receipt.intent_id = intent_id;
        receipt.payer = ctx.accounts.payer.key();
        receipt.recipient = ctx.accounts.recipient.key();
        receipt.mint = System::id();
        receipt.amount = amount;
        receipt.fee_recipient = if fee_amount > 0 {
            ctx.accounts.fee_recipient.key()
        } else {
            Pubkey::default()
        };
        receipt.fee_amount = fee_amount;
        receipt.paid_at = clock.unix_timestamp;
        receipt.bump = ctx.bumps.receipt;

        let transfer_ctx = CpiContext::new(
            System::id(),
            SystemTransfer {
                from: ctx.accounts.payer.to_account_info(),
                to: ctx.accounts.recipient.to_account_info(),
            },
        );
        system_program::transfer(transfer_ctx, amount)?;

        if fee_amount > 0 {
            let fee_ctx = CpiContext::new(
                System::id(),
                SystemTransfer {
                    from: ctx.accounts.payer.to_account_info(),
                    to: ctx.accounts.fee_recipient.to_account_info(),
                },
            );
            system_program::transfer(fee_ctx, fee_amount)?;
        }

        emit!(PaymentSettled {
            intent_id,
            receipt: receipt.key(),
            payer: receipt.payer,
            recipient: receipt.recipient,
            mint: receipt.mint,
            amount,
            fee_recipient: receipt.fee_recipient,
            fee_amount,
            paid_at: receipt.paid_at,
        });

        Ok(())
    }

    /// Atomically settles a Veil payment intent in any SPL or Token-2022 mint (e.g., USDC/USDT),
    /// optionally splits a platform fee, and writes a unique PaymentReceipt PDA.
    pub fn pay_intent_spl(
        ctx: Context<PayIntentSpl>,
        intent_id: [u8; 32],
        amount: u64,
        fee_amount: u64,
    ) -> Result<()> {
        require!(amount > 0, CheckoutError::InvalidAmount);
        require!(
            ctx.accounts.payer_token_account.key() != ctx.accounts.recipient_token_account.key(),
            CheckoutError::SelfPaymentNotAllowed
        );
        amount
            .checked_add(fee_amount)
            .ok_or(CheckoutError::AmountOverflow)?;

        if fee_amount > 0 {
            require!(
                ctx.accounts.fee_token_account.key() != ctx.accounts.payer_token_account.key(),
                CheckoutError::InvalidFeeRecipient
            );
        }

        let clock = Clock::get()?;
        let receipt = &mut ctx.accounts.receipt;
        receipt.intent_id = intent_id;
        receipt.payer = ctx.accounts.payer.key();
        receipt.recipient = ctx.accounts.recipient.key();
        receipt.mint = ctx.accounts.mint.key();
        receipt.amount = amount;
        receipt.fee_recipient = if fee_amount > 0 {
            ctx.accounts.fee_token_account.owner
        } else {
            Pubkey::default()
        };
        receipt.fee_amount = fee_amount;
        receipt.paid_at = clock.unix_timestamp;
        receipt.bump = ctx.bumps.receipt;

        let token_program_id = ctx.accounts.token_program.key();
        let decimals = ctx.accounts.mint.decimals;

        let transfer_ctx = CpiContext::new(
            token_program_id,
            TransferChecked {
                from: ctx.accounts.payer_token_account.to_account_info(),
                mint: ctx.accounts.mint.to_account_info(),
                to: ctx.accounts.recipient_token_account.to_account_info(),
                authority: ctx.accounts.payer.to_account_info(),
            },
        );
        token_interface::transfer_checked(transfer_ctx, amount, decimals)?;

        if fee_amount > 0 {
            let fee_ctx = CpiContext::new(
                token_program_id,
                TransferChecked {
                    from: ctx.accounts.payer_token_account.to_account_info(),
                    mint: ctx.accounts.mint.to_account_info(),
                    to: ctx.accounts.fee_token_account.to_account_info(),
                    authority: ctx.accounts.payer.to_account_info(),
                },
            );
            token_interface::transfer_checked(fee_ctx, fee_amount, decimals)?;
        }

        emit!(PaymentSettled {
            intent_id,
            receipt: receipt.key(),
            payer: receipt.payer,
            recipient: receipt.recipient,
            mint: receipt.mint,
            amount,
            fee_recipient: receipt.fee_recipient,
            fee_amount,
            paid_at: receipt.paid_at,
        });

        Ok(())
    }
}

#[derive(Accounts)]
#[instruction(intent_id: [u8; 32])]
pub struct PayIntentSol<'info> {
    #[account(mut)]
    pub payer: Signer<'info>,

    /// CHECK: Recipient can be any user wallet or a treasury vault PDA.
    #[account(mut, dup)]
    pub recipient: UncheckedAccount<'info>,

    /// CHECK: Optional fee recipient; may match recipient when fee_amount == 0.
    #[account(mut, dup)]
    pub fee_recipient: UncheckedAccount<'info>,

    #[account(
        init,
        payer = payer,
        space = 8 + PaymentReceipt::INIT_SPACE,
        seeds = [RECEIPT_SEED, intent_id.as_ref()],
        bump
    )]
    pub receipt: Account<'info, PaymentReceipt>,

    pub system_program: Program<'info, System>,
}

#[derive(Accounts)]
#[instruction(intent_id: [u8; 32])]
pub struct PayIntentSpl<'info> {
    #[account(mut)]
    pub payer: Signer<'info>,

    /// CHECK: Recipient owner pubkey validated against recipient_token_account.owner.
    pub recipient: UncheckedAccount<'info>,

    pub mint: InterfaceAccount<'info, Mint>,

    #[account(
        mut,
        token::mint = mint,
        token::authority = payer,
        token::token_program = token_program
    )]
    pub payer_token_account: InterfaceAccount<'info, TokenAccount>,

    #[account(
        mut,
        dup,
        token::mint = mint,
        token::authority = recipient,
        token::token_program = token_program
    )]
    pub recipient_token_account: InterfaceAccount<'info, TokenAccount>,

    #[account(
        mut,
        dup,
        token::mint = mint,
        token::token_program = token_program
    )]
    pub fee_token_account: InterfaceAccount<'info, TokenAccount>,

    #[account(
        init,
        payer = payer,
        space = 8 + PaymentReceipt::INIT_SPACE,
        seeds = [RECEIPT_SEED, intent_id.as_ref()],
        bump
    )]
    pub receipt: Account<'info, PaymentReceipt>,

    pub token_program: Interface<'info, TokenInterface>,
    pub system_program: Program<'info, System>,
}

#[account]
#[derive(InitSpace)]
pub struct PaymentReceipt {
    pub intent_id: [u8; 32],
    pub payer: Pubkey,
    pub recipient: Pubkey,
    pub mint: Pubkey,
    pub amount: u64,
    pub fee_recipient: Pubkey,
    pub fee_amount: u64,
    pub paid_at: i64,
    pub bump: u8,
}

#[event]
pub struct PaymentSettled {
    pub intent_id: [u8; 32],
    pub receipt: Pubkey,
    pub payer: Pubkey,
    pub recipient: Pubkey,
    pub mint: Pubkey,
    pub amount: u64,
    pub fee_recipient: Pubkey,
    pub fee_amount: u64,
    pub paid_at: i64,
}

#[error_code]
pub enum CheckoutError {
    #[msg("Payment amount must be greater than zero.")]
    InvalidAmount,
    #[msg("Payer and recipient cannot be the same account.")]
    SelfPaymentNotAllowed,
    #[msg("Fee recipient cannot be the payer.")]
    InvalidFeeRecipient,
    #[msg("Total payment amount overflowed.")]
    AmountOverflow,
}
