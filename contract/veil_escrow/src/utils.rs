use anchor_lang::prelude::*;

use crate::{constants::MAX_ALLOWED_MINTS, error::ErrorCode, state::Config};

pub fn normalize_mints(mints: &[Pubkey]) -> Result<[Pubkey; MAX_ALLOWED_MINTS]> {
    require!(
        !mints.is_empty() && mints.len() <= MAX_ALLOWED_MINTS,
        ErrorCode::InvalidMintList
    );

    let mut normalized = [Pubkey::default(); MAX_ALLOWED_MINTS];
    for (index, mint) in mints.iter().enumerate() {
        require!(*mint != Pubkey::default(), ErrorCode::MintNotAllowed);
        require!(
            !normalized[..index].contains(mint),
            ErrorCode::DuplicateMint
        );
        normalized[index] = *mint;
    }
    Ok(normalized)
}

pub fn mint_is_allowed(config: &Config, mint: &Pubkey) -> bool {
    let count = usize::from(config.allowed_mint_count).min(MAX_ALLOWED_MINTS);
    config.allowed_mints[..count].contains(mint)
}
