use anchor_lang::prelude::*;

use crate::{
    constants::ESCROW_SEED,
    error::ErrorCode,
    events::EscrowCancelled,
    state::{Escrow, EscrowState},
};

#[derive(Accounts)]
pub struct CancelEscrow<'info> {
    pub depositor: Signer<'info>,

    #[account(
        mut,
        seeds = [ESCROW_SEED, depositor.key().as_ref(), &escrow.escrow_id.to_le_bytes()],
        bump = escrow.bump,
        has_one = depositor,
    )]
    pub escrow: Account<'info, Escrow>,
}

pub fn handle_cancel_escrow(ctx: Context<CancelEscrow>) -> Result<()> {
    require!(
        ctx.accounts.escrow.state == EscrowState::Initialized,
        ErrorCode::InvalidState
    );

    let escrow = &mut ctx.accounts.escrow;
    escrow.state = EscrowState::Cancelled;
    escrow.cancelled_at = Clock::get()?.unix_timestamp;

    emit!(EscrowCancelled {
        escrow: escrow.key(),
        depositor: escrow.depositor,
    });
    Ok(())
}
