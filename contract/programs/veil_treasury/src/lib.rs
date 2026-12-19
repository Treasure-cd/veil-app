#![allow(unexpected_cfgs)]

use anchor_lang::prelude::*;
use anchor_lang::system_program::{self, Transfer as SystemTransfer};
use anchor_spl::token_interface::{
    self, Mint, TokenAccount, TokenInterface, TransferChecked,
};

declare_id!("5wDjby7EyZEeRrEPa8NcNyCiqBuKUcWagAwdvGhNk9j7");

pub const TREASURY_SEED: &[u8] = b"treasury";
pub const VAULT_SEED: &[u8] = b"vault";
pub const PROPOSAL_SEED: &[u8] = b"proposal";
pub const MAX_ADMINS: usize = 10;
pub const MAX_LABEL_LEN: usize = 48;
pub const MAX_MEMO_LEN: usize = 96;

#[program]
pub mod veil_treasury {
    use super::*;

    /// Creates a new M-of-N multi-admin departmental treasury with an associated vault PDA.
    pub fn create_treasury(
        ctx: Context<CreateTreasury>,
        treasury_id: [u8; 32],
        label: String,
        admins: Vec<Pubkey>,
        threshold: u8,
    ) -> Result<()> {
        require!(
            !label.trim().is_empty() && label.len() <= MAX_LABEL_LEN,
            TreasuryError::InvalidLabel
        );
        require!(
            !admins.is_empty() && admins.len() <= MAX_ADMINS,
            TreasuryError::InvalidAdmins
        );
        require!(
            threshold >= 1 && (threshold as usize) <= admins.len(),
            TreasuryError::InvalidThreshold
        );

        for (i, admin) in admins.iter().enumerate() {
            require!(*admin != Pubkey::default(), TreasuryError::InvalidAdmins);
            for other in &admins[(i + 1)..] {
                require!(admin != other, TreasuryError::DuplicateAdmin);
            }
        }

        let treasury = &mut ctx.accounts.treasury;
        treasury.treasury_id = treasury_id;
        treasury.creator = ctx.accounts.creator.key();
        treasury.label = label.clone();
        treasury.admins = admins.clone();
        treasury.threshold = threshold;
        treasury.proposal_count = 0;
        treasury.bump = ctx.bumps.treasury;
        treasury.vault_bump = ctx.bumps.vault;

        emit!(TreasuryCreated {
            treasury: treasury.key(),
            vault: ctx.accounts.vault.key(),
            treasury_id,
            creator: treasury.creator,
            label,
            admin_count: admins.len() as u8,
            threshold,
        });

        Ok(())
    }

    /// Deposits native SOL directly into the treasury's vault PDA.
    pub fn deposit_sol(ctx: Context<DepositSol>, amount: u64) -> Result<()> {
        require!(amount > 0, TreasuryError::InvalidAmount);

        let transfer_ctx = CpiContext::new(
            System::id(),
            SystemTransfer {
                from: ctx.accounts.depositor.to_account_info(),
                to: ctx.accounts.vault.to_account_info(),
            },
        );
        system_program::transfer(transfer_ctx, amount)?;

        emit!(TreasuryDeposited {
            treasury: ctx.accounts.treasury.key(),
            depositor: ctx.accounts.depositor.key(),
            mint: System::id(),
            amount,
        });

        Ok(())
    }

    /// Deposits SPL or Token-2022 tokens into a vault-owned token account.
    pub fn deposit_spl(ctx: Context<DepositSpl>, amount: u64) -> Result<()> {
        require!(amount > 0, TreasuryError::InvalidAmount);

        let transfer_ctx = CpiContext::new(
            ctx.accounts.token_program.key(),
            TransferChecked {
                from: ctx.accounts.depositor_token_account.to_account_info(),
                mint: ctx.accounts.mint.to_account_info(),
                to: ctx.accounts.vault_token_account.to_account_info(),
                authority: ctx.accounts.depositor.to_account_info(),
            },
        );
        token_interface::transfer_checked(transfer_ctx, amount, ctx.accounts.mint.decimals)?;

        emit!(TreasuryDeposited {
            treasury: ctx.accounts.treasury.key(),
            depositor: ctx.accounts.depositor.key(),
            mint: ctx.accounts.mint.key(),
            amount,
        });

        Ok(())
    }

    /// Creates a withdrawal proposal and automatically counts the proposer's approval.
    /// Pass `System::id()` (Pubkey::default()) as `mint` for native SOL withdrawals.
    pub fn propose_withdrawal(
        ctx: Context<ProposeWithdrawal>,
        destination: Pubkey,
        mint: Pubkey,
        amount: u64,
        memo: String,
    ) -> Result<()> {
        require!(
            ctx.accounts.treasury.is_admin(&ctx.accounts.proposer.key()),
            TreasuryError::UnauthorizedAdmin
        );
        require!(amount > 0, TreasuryError::InvalidAmount);
        require!(
            destination != Pubkey::default(),
            TreasuryError::InvalidDestination
        );
        require!(memo.len() <= MAX_MEMO_LEN, TreasuryError::MemoTooLong);

        let treasury = &mut ctx.accounts.treasury;
        let proposal_id = treasury.proposal_count;
        treasury.proposal_count = proposal_id
            .checked_add(1)
            .ok_or(TreasuryError::ProposalCounterOverflow)?;

        let clock = Clock::get()?;
        let proposal = &mut ctx.accounts.proposal;
        proposal.treasury = treasury.key();
        proposal.proposal_id = proposal_id;
        proposal.kind = ProposalKind::Withdrawal;
        proposal.reference_id = [0u8; 32];
        proposal.proposer = ctx.accounts.proposer.key();
        proposal.destination = destination;
        proposal.mint = mint;
        proposal.amount = amount;
        proposal.memo = memo.clone();
        proposal.approvals = vec![ctx.accounts.proposer.key()];
        proposal.executed = false;
        proposal.cancelled = false;
        proposal.created_at = clock.unix_timestamp;
        proposal.executed_at = 0;
        proposal.bump = ctx.bumps.proposal;

        emit!(ProposalCreated {
            treasury: treasury.key(),
            proposal: proposal.key(),
            proposal_id,
            kind: proposal.kind as u8,
            reference_id: proposal.reference_id,
            proposer: proposal.proposer,
            destination,
            mint,
            amount,
            memo,
        });

        Ok(())
    }

    /// Creates a refund proposal tied to a specific payment reference (e.g. sha256(intent_id))
    /// and automatically counts the proposer's approval under the M-of-N admin multisig.
    pub fn propose_refund(
        ctx: Context<ProposeWithdrawal>,
        destination: Pubkey,
        mint: Pubkey,
        amount: u64,
        reference_id: [u8; 32],
        memo: String,
    ) -> Result<()> {
        require!(
            ctx.accounts.treasury.is_admin(&ctx.accounts.proposer.key()),
            TreasuryError::UnauthorizedAdmin
        );
        require!(amount > 0, TreasuryError::InvalidAmount);
        require!(
            destination != Pubkey::default(),
            TreasuryError::InvalidDestination
        );
        require!(reference_id != [0u8; 32], TreasuryError::InvalidReferenceId);
        require!(memo.len() <= MAX_MEMO_LEN, TreasuryError::MemoTooLong);

        let treasury = &mut ctx.accounts.treasury;
        let proposal_id = treasury.proposal_count;
        treasury.proposal_count = proposal_id
            .checked_add(1)
            .ok_or(TreasuryError::ProposalCounterOverflow)?;

        let clock = Clock::get()?;
        let proposal = &mut ctx.accounts.proposal;
        proposal.treasury = treasury.key();
        proposal.proposal_id = proposal_id;
        proposal.kind = ProposalKind::Refund;
        proposal.reference_id = reference_id;
        proposal.proposer = ctx.accounts.proposer.key();
        proposal.destination = destination;
        proposal.mint = mint;
        proposal.amount = amount;
        proposal.memo = memo.clone();
        proposal.approvals = vec![ctx.accounts.proposer.key()];
        proposal.executed = false;
        proposal.cancelled = false;
        proposal.created_at = clock.unix_timestamp;
        proposal.executed_at = 0;
        proposal.bump = ctx.bumps.proposal;

        emit!(ProposalCreated {
            treasury: treasury.key(),
            proposal: proposal.key(),
            proposal_id,
            kind: proposal.kind as u8,
            reference_id,
            proposer: proposal.proposer,
            destination,
            mint,
            amount,
            memo,
        });

        Ok(())
    }

    /// Records an admin's approval on a pending withdrawal proposal.
    pub fn approve_withdrawal(ctx: Context<ApproveWithdrawal>) -> Result<()> {
        let admin_key = ctx.accounts.admin.key();
        require!(
            ctx.accounts.treasury.is_admin(&admin_key),
            TreasuryError::UnauthorizedAdmin
        );

        let proposal = &mut ctx.accounts.proposal;
        require!(!proposal.executed, TreasuryError::ProposalAlreadyExecuted);
        require!(!proposal.cancelled, TreasuryError::ProposalCancelled);
        require!(
            !proposal.approvals.contains(&admin_key),
            TreasuryError::AlreadyApproved
        );
        require!(
            proposal.approvals.len() < MAX_ADMINS,
            TreasuryError::InvalidAdmins
        );

        proposal.approvals.push(admin_key);

        emit!(ProposalApproved {
            treasury: ctx.accounts.treasury.key(),
            proposal: proposal.key(),
            proposal_id: proposal.proposal_id,
            admin: admin_key,
            approval_count: proposal.approvals.len() as u8,
            threshold: ctx.accounts.treasury.threshold,
        });

        Ok(())
    }

    /// Executes an approved native SOL withdrawal from the vault PDA.
    pub fn execute_sol_withdrawal(ctx: Context<ExecuteSolWithdrawal>) -> Result<()> {
        let executor_key = ctx.accounts.executor.key();
        let treasury = &ctx.accounts.treasury;
        require!(
            treasury.is_admin(&executor_key),
            TreasuryError::UnauthorizedAdmin
        );

        let proposal = &mut ctx.accounts.proposal;
        require!(!proposal.executed, TreasuryError::ProposalAlreadyExecuted);
        require!(!proposal.cancelled, TreasuryError::ProposalCancelled);
        require!(
            proposal.approvals.len() >= treasury.threshold as usize,
            TreasuryError::ThresholdNotMet
        );
        require!(
            proposal.mint == System::id(),
            TreasuryError::InvalidMintForInstruction
        );
        require!(
            ctx.accounts.destination.key() == proposal.destination,
            TreasuryError::DestinationMismatch
        );
        require!(
            ctx.accounts.vault.lamports() >= proposal.amount,
            TreasuryError::InsufficientVaultBalance
        );

        // Checks-effects-interactions: mark executed before CPI.
        let now = Clock::get()?.unix_timestamp;
        proposal.executed = true;
        proposal.executed_at = now;

        let treasury_key = treasury.key();
        let signer_seeds: &[&[&[u8]]] = &[&[
            VAULT_SEED,
            treasury_key.as_ref(),
            &[treasury.vault_bump],
        ]];

        let transfer_ctx = CpiContext::new_with_signer(
            System::id(),
            SystemTransfer {
                from: ctx.accounts.vault.to_account_info(),
                to: ctx.accounts.destination.to_account_info(),
            },
            signer_seeds,
        );
        system_program::transfer(transfer_ctx, proposal.amount)?;

        emit!(ProposalExecuted {
            treasury: treasury_key,
            proposal: proposal.key(),
            proposal_id: proposal.proposal_id,
            kind: proposal.kind as u8,
            reference_id: proposal.reference_id,
            executor: executor_key,
            destination: proposal.destination,
            mint: proposal.mint,
            amount: proposal.amount,
            executed_at: now,
        });

        Ok(())
    }

    /// Executes an approved SPL or Token-2022 withdrawal from the vault-owned token account.
    pub fn execute_spl_withdrawal(ctx: Context<ExecuteSplWithdrawal>) -> Result<()> {
        let executor_key = ctx.accounts.executor.key();
        let treasury = &ctx.accounts.treasury;
        require!(
            treasury.is_admin(&executor_key),
            TreasuryError::UnauthorizedAdmin
        );

        let proposal = &mut ctx.accounts.proposal;
        require!(!proposal.executed, TreasuryError::ProposalAlreadyExecuted);
        require!(!proposal.cancelled, TreasuryError::ProposalCancelled);
        require!(
            proposal.approvals.len() >= treasury.threshold as usize,
            TreasuryError::ThresholdNotMet
        );
        require!(
            proposal.mint != System::id() && ctx.accounts.mint.key() == proposal.mint,
            TreasuryError::InvalidMintForInstruction
        );
        require!(
            ctx.accounts.destination_token_account.owner == proposal.destination,
            TreasuryError::DestinationMismatch
        );
        require!(
            ctx.accounts.vault_token_account.amount >= proposal.amount,
            TreasuryError::InsufficientVaultBalance
        );

        let now = Clock::get()?.unix_timestamp;
        proposal.executed = true;
        proposal.executed_at = now;

        let treasury_key = treasury.key();
        let signer_seeds: &[&[&[u8]]] = &[&[
            VAULT_SEED,
            treasury_key.as_ref(),
            &[treasury.vault_bump],
        ]];

        let transfer_ctx = CpiContext::new_with_signer(
            ctx.accounts.token_program.key(),
            TransferChecked {
                from: ctx.accounts.vault_token_account.to_account_info(),
                mint: ctx.accounts.mint.to_account_info(),
                to: ctx.accounts.destination_token_account.to_account_info(),
                authority: ctx.accounts.vault.to_account_info(),
            },
            signer_seeds,
        );
        token_interface::transfer_checked(
            transfer_ctx,
            proposal.amount,
            ctx.accounts.mint.decimals,
        )?;

        emit!(ProposalExecuted {
            treasury: treasury_key,
            proposal: proposal.key(),
            proposal_id: proposal.proposal_id,
            kind: proposal.kind as u8,
            reference_id: proposal.reference_id,
            executor: executor_key,
            destination: proposal.destination,
            mint: proposal.mint,
            amount: proposal.amount,
            executed_at: now,
        });

        Ok(())
    }

    /// Cancels a pending withdrawal proposal so it can no longer be approved or executed.
    pub fn cancel_withdrawal(ctx: Context<CancelWithdrawal>) -> Result<()> {
        let admin_key = ctx.accounts.admin.key();
        require!(
            ctx.accounts.treasury.is_admin(&admin_key),
            TreasuryError::UnauthorizedAdmin
        );

        let proposal = &mut ctx.accounts.proposal;
        require!(!proposal.executed, TreasuryError::ProposalAlreadyExecuted);
        require!(!proposal.cancelled, TreasuryError::ProposalCancelled);

        proposal.cancelled = true;

        emit!(ProposalCancelled {
            treasury: ctx.accounts.treasury.key(),
            proposal: proposal.key(),
            proposal_id: proposal.proposal_id,
            cancelled_by: admin_key,
        });

        Ok(())
    }
}

#[derive(Accounts)]
#[instruction(treasury_id: [u8; 32])]
pub struct CreateTreasury<'info> {
    #[account(mut)]
    pub creator: Signer<'info>,

    #[account(
        init,
        payer = creator,
        space = 8 + Treasury::INIT_SPACE,
        seeds = [TREASURY_SEED, treasury_id.as_ref()],
        bump
    )]
    pub treasury: Account<'info, Treasury>,

    #[account(
        seeds = [VAULT_SEED, treasury.key().as_ref()],
        bump
    )]
    pub vault: SystemAccount<'info>,

    pub system_program: Program<'info, System>,
}

#[derive(Accounts)]
pub struct DepositSol<'info> {
    #[account(mut)]
    pub depositor: Signer<'info>,

    #[account(
        seeds = [TREASURY_SEED, treasury.treasury_id.as_ref()],
        bump = treasury.bump
    )]
    pub treasury: Account<'info, Treasury>,

    #[account(
        mut,
        seeds = [VAULT_SEED, treasury.key().as_ref()],
        bump = treasury.vault_bump
    )]
    pub vault: SystemAccount<'info>,

    pub system_program: Program<'info, System>,
}

#[derive(Accounts)]
pub struct DepositSpl<'info> {
    #[account(mut)]
    pub depositor: Signer<'info>,

    #[account(
        seeds = [TREASURY_SEED, treasury.treasury_id.as_ref()],
        bump = treasury.bump
    )]
    pub treasury: Account<'info, Treasury>,

    #[account(
        seeds = [VAULT_SEED, treasury.key().as_ref()],
        bump = treasury.vault_bump
    )]
    pub vault: SystemAccount<'info>,

    pub mint: InterfaceAccount<'info, Mint>,

    #[account(
        mut,
        token::mint = mint,
        token::authority = depositor,
        token::token_program = token_program
    )]
    pub depositor_token_account: InterfaceAccount<'info, TokenAccount>,

    #[account(
        mut,
        token::mint = mint,
        token::authority = vault,
        token::token_program = token_program
    )]
    pub vault_token_account: InterfaceAccount<'info, TokenAccount>,

    pub token_program: Interface<'info, TokenInterface>,
}

#[derive(Accounts)]
pub struct ProposeWithdrawal<'info> {
    #[account(mut)]
    pub proposer: Signer<'info>,

    #[account(
        mut,
        seeds = [TREASURY_SEED, treasury.treasury_id.as_ref()],
        bump = treasury.bump
    )]
    pub treasury: Account<'info, Treasury>,

    #[account(
        init,
        payer = proposer,
        space = 8 + WithdrawalProposal::INIT_SPACE,
        seeds = [
            PROPOSAL_SEED,
            treasury.key().as_ref(),
            &treasury.proposal_count.to_le_bytes()
        ],
        bump
    )]
    pub proposal: Account<'info, WithdrawalProposal>,

    pub system_program: Program<'info, System>,
}

#[derive(Accounts)]
pub struct ApproveWithdrawal<'info> {
    pub admin: Signer<'info>,

    #[account(
        seeds = [TREASURY_SEED, treasury.treasury_id.as_ref()],
        bump = treasury.bump
    )]
    pub treasury: Account<'info, Treasury>,

    #[account(
        mut,
        has_one = treasury,
        seeds = [
            PROPOSAL_SEED,
            treasury.key().as_ref(),
            &proposal.proposal_id.to_le_bytes()
        ],
        bump = proposal.bump
    )]
    pub proposal: Account<'info, WithdrawalProposal>,
}

#[derive(Accounts)]
pub struct ExecuteSolWithdrawal<'info> {
    pub executor: Signer<'info>,

    #[account(
        seeds = [TREASURY_SEED, treasury.treasury_id.as_ref()],
        bump = treasury.bump
    )]
    pub treasury: Account<'info, Treasury>,

    #[account(
        mut,
        seeds = [VAULT_SEED, treasury.key().as_ref()],
        bump = treasury.vault_bump
    )]
    pub vault: SystemAccount<'info>,

    #[account(
        mut,
        has_one = treasury,
        seeds = [
            PROPOSAL_SEED,
            treasury.key().as_ref(),
            &proposal.proposal_id.to_le_bytes()
        ],
        bump = proposal.bump
    )]
    pub proposal: Account<'info, WithdrawalProposal>,

    /// CHECK: Verified against proposal.destination inside the handler.
    #[account(mut)]
    pub destination: UncheckedAccount<'info>,

    pub system_program: Program<'info, System>,
}

#[derive(Accounts)]
pub struct ExecuteSplWithdrawal<'info> {
    pub executor: Signer<'info>,

    #[account(
        seeds = [TREASURY_SEED, treasury.treasury_id.as_ref()],
        bump = treasury.bump
    )]
    pub treasury: Account<'info, Treasury>,

    #[account(
        seeds = [VAULT_SEED, treasury.key().as_ref()],
        bump = treasury.vault_bump
    )]
    pub vault: SystemAccount<'info>,

    #[account(
        mut,
        has_one = treasury,
        seeds = [
            PROPOSAL_SEED,
            treasury.key().as_ref(),
            &proposal.proposal_id.to_le_bytes()
        ],
        bump = proposal.bump
    )]
    pub proposal: Account<'info, WithdrawalProposal>,

    pub mint: InterfaceAccount<'info, Mint>,

    #[account(
        mut,
        token::mint = mint,
        token::authority = vault,
        token::token_program = token_program
    )]
    pub vault_token_account: InterfaceAccount<'info, TokenAccount>,

    #[account(
        mut,
        token::mint = mint,
        token::token_program = token_program
    )]
    pub destination_token_account: InterfaceAccount<'info, TokenAccount>,

    pub token_program: Interface<'info, TokenInterface>,
}

#[derive(Accounts)]
pub struct CancelWithdrawal<'info> {
    pub admin: Signer<'info>,

    #[account(
        seeds = [TREASURY_SEED, treasury.treasury_id.as_ref()],
        bump = treasury.bump
    )]
    pub treasury: Account<'info, Treasury>,

    #[account(
        mut,
        has_one = treasury,
        seeds = [
            PROPOSAL_SEED,
            treasury.key().as_ref(),
            &proposal.proposal_id.to_le_bytes()
        ],
        bump = proposal.bump
    )]
    pub proposal: Account<'info, WithdrawalProposal>,
}

#[account]
#[derive(InitSpace)]
pub struct Treasury {
    pub treasury_id: [u8; 32],
    pub creator: Pubkey,
    #[max_len(48)]
    pub label: String,
    #[max_len(10)]
    pub admins: Vec<Pubkey>,
    pub threshold: u8,
    pub proposal_count: u64,
    pub bump: u8,
    pub vault_bump: u8,
}

impl Treasury {
    pub fn is_admin(&self, key: &Pubkey) -> bool {
        self.admins.iter().any(|admin| admin == key)
    }
}

#[derive(AnchorSerialize, AnchorDeserialize, Clone, Copy, PartialEq, Eq, InitSpace)]
#[repr(u8)]
pub enum ProposalKind {
    Withdrawal,
    Refund,
}

#[account]
#[derive(InitSpace)]
pub struct WithdrawalProposal {
    pub treasury: Pubkey,
    pub proposal_id: u64,
    pub kind: ProposalKind,
    pub reference_id: [u8; 32],
    pub proposer: Pubkey,
    pub destination: Pubkey,
    pub mint: Pubkey,
    pub amount: u64,
    #[max_len(96)]
    pub memo: String,
    #[max_len(10)]
    pub approvals: Vec<Pubkey>,
    pub executed: bool,
    pub cancelled: bool,
    pub created_at: i64,
    pub executed_at: i64,
    pub bump: u8,
}

#[event]
pub struct TreasuryCreated {
    pub treasury: Pubkey,
    pub vault: Pubkey,
    pub treasury_id: [u8; 32],
    pub creator: Pubkey,
    pub label: String,
    pub admin_count: u8,
    pub threshold: u8,
}

#[event]
pub struct TreasuryDeposited {
    pub treasury: Pubkey,
    pub depositor: Pubkey,
    pub mint: Pubkey,
    pub amount: u64,
}

#[event]
pub struct ProposalCreated {
    pub treasury: Pubkey,
    pub proposal: Pubkey,
    pub proposal_id: u64,
    pub kind: u8,
    pub reference_id: [u8; 32],
    pub proposer: Pubkey,
    pub destination: Pubkey,
    pub mint: Pubkey,
    pub amount: u64,
    pub memo: String,
}

#[event]
pub struct ProposalApproved {
    pub treasury: Pubkey,
    pub proposal: Pubkey,
    pub proposal_id: u64,
    pub admin: Pubkey,
    pub approval_count: u8,
    pub threshold: u8,
}

#[event]
pub struct ProposalExecuted {
    pub treasury: Pubkey,
    pub proposal: Pubkey,
    pub proposal_id: u64,
    pub kind: u8,
    pub reference_id: [u8; 32],
    pub executor: Pubkey,
    pub destination: Pubkey,
    pub mint: Pubkey,
    pub amount: u64,
    pub executed_at: i64,
}

#[event]
pub struct ProposalCancelled {
    pub treasury: Pubkey,
    pub proposal: Pubkey,
    pub proposal_id: u64,
    pub cancelled_by: Pubkey,
}

#[error_code]
pub enum TreasuryError {
    #[msg("Treasury label must be 1 to 48 bytes.")]
    InvalidLabel,
    #[msg("Treasury requires 1 to 10 valid admin public keys.")]
    InvalidAdmins,
    #[msg("Duplicate admin public keys are not allowed.")]
    DuplicateAdmin,
    #[msg("Approval threshold must be between 1 and the number of admins.")]
    InvalidThreshold,
    #[msg("Amount must be greater than zero.")]
    InvalidAmount,
    #[msg("Signer is not an authorized treasury admin.")]
    UnauthorizedAdmin,
    #[msg("Destination address is invalid.")]
    InvalidDestination,
    #[msg("Proposal memo exceeds 96 bytes.")]
    MemoTooLong,
    #[msg("Proposal counter overflowed.")]
    ProposalCounterOverflow,
    #[msg("Proposal has already been executed.")]
    ProposalAlreadyExecuted,
    #[msg("Proposal has been cancelled.")]
    ProposalCancelled,
    #[msg("Admin has already approved this proposal.")]
    AlreadyApproved,
    #[msg("Withdrawal approval threshold has not been met yet.")]
    ThresholdNotMet,
    #[msg("Mint does not match the proposal's asset type.")]
    InvalidMintForInstruction,
    #[msg("Destination account does not match the proposal.")]
    DestinationMismatch,
    #[msg("Vault does not hold enough balance for this withdrawal.")]
    InsufficientVaultBalance,
    #[msg("Refund proposal requires a non-zero payment reference hash.")]
    InvalidReferenceId,
}
