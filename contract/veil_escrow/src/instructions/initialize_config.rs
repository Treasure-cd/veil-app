use anchor_lang::prelude::*;

use crate::{
    constants::{CONFIG_SEED, MAX_ALLOWED_MINTS},
    error::ErrorCode,
    events::ConfigInitialized,
    state::Config,
    utils::normalize_mints,
};

#[derive(Accounts)]
pub struct InitializeConfig<'info> {
    #[account(mut)]
    pub admin: Signer<'info>,

    #[account(
        init,
        payer = admin,
        space = 8 + Config::INIT_SPACE,
        seeds = [CONFIG_SEED],
        bump,
        constraint = program.programdata_address()? == Some(program_data.key()) @ ErrorCode::InvalidProgramData,
    )]
    pub config: Account<'info, Config>,

    #[account(constraint = program_data.upgrade_authority_address == Some(admin.key()) @ ErrorCode::Unauthorized)]
    pub program_data: Account<'info, ProgramData>,

    pub program: Program<'info, crate::program::VeilEscrow>,
    pub system_program: Program<'info, System>,
}

pub fn handle_initialize_config(ctx: Context<InitializeConfig>, mints: Vec<Pubkey>) -> Result<()> {
    let normalized = normalize_mints(&mints)?;
    let config = &mut ctx.accounts.config;
    config.admin = ctx.accounts.admin.key();
    config.allowed_mints = normalized;
    config.allowed_mint_count = u8::try_from(mints.len()).unwrap_or(MAX_ALLOWED_MINTS as u8);
    config.paused = false;
    config.bump = ctx.bumps.config;

    emit!(ConfigInitialized {
        admin: config.admin,
        allowed_mint_count: config.allowed_mint_count,
    });
    Ok(())
}
