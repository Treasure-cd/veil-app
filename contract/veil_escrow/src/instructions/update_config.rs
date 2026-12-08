use anchor_lang::prelude::*;

use crate::{
    constants::CONFIG_SEED, error::ErrorCode, events::ConfigUpdated, state::Config,
    utils::normalize_mints,
};

#[derive(Accounts)]
pub struct UpdateConfig<'info> {
    pub admin: Signer<'info>,

    #[account(
        mut,
        seeds = [CONFIG_SEED],
        bump = config.bump,
        has_one = admin,
    )]
    pub config: Account<'info, Config>,
}

pub fn handle_update_config(
    ctx: Context<UpdateConfig>,
    mints: Option<Vec<Pubkey>>,
    paused: Option<bool>,
) -> Result<()> {
    let config = &mut ctx.accounts.config;
    if let Some(mints) = mints {
        let normalized = normalize_mints(&mints)?;
        config.allowed_mints = normalized;
        config.allowed_mint_count = u8::try_from(mints.len()).unwrap_or(config.allowed_mint_count);
    }
    if let Some(paused) = paused {
        config.paused = paused;
    }
    require!(config.allowed_mint_count > 0, ErrorCode::InvalidMintList);

    emit!(ConfigUpdated {
        admin: config.admin,
        allowed_mint_count: config.allowed_mint_count,
        paused: config.paused,
    });
    Ok(())
}
