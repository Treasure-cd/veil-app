use anchor_lang::prelude::*;

#[error_code]
pub enum ErrorCode {
    #[msg("Only the program admin can update escrow configuration")]
    Unauthorized,
    #[msg("Escrow initialization is paused")]
    ConfigPaused,
    #[msg("This token mint is not allowed for escrow")]
    MintNotAllowed,
    #[msg("Configuration must allow between 1 and 4 token mints")]
    InvalidMintList,
    #[msg("Duplicate token mint in configuration")]
    DuplicateMint,
    #[msg("An escrow must have between 1 and 16 recipients")]
    InvalidRecipientCount,
    #[msg("Recipient wallets must be unique")]
    DuplicateRecipient,
    #[msg("Recipient amounts and the escrow total must be positive")]
    InvalidAmount,
    #[msg("Escrow total does not equal the sum of recipient amounts")]
    AmountMismatch,
    #[msg("Release time must be in the future")]
    InvalidReleaseAt,
    #[msg("This action is not valid for the escrow's current state")]
    InvalidState,
    #[msg("The escrow vault does not hold the exact committed amount")]
    VaultMismatch,
    #[msg("Release time has not been reached")]
    NotReleasableYet,
    #[msg("This recipient has already been released")]
    AlreadyReleased,
    #[msg("Recipient index is outside the committed recipient list")]
    InvalidRecipientIndex,
    #[msg("Destination token account does not belong to the committed recipient")]
    InvalidDestination,
    #[msg("Release batch must contain between 1 and 4 recipients")]
    InvalidBatch,
    #[msg("The escrow has already been fully released")]
    AlreadyFullyReleased,
    #[msg("Arithmetic overflow")]
    ArithmeticOverflow,
    #[msg("A refund is not allowed in the escrow's current state")]
    RefundNotAllowed,
    #[msg("Withdrawals are not allowed after a partial release")]
    FundsAlreadyReleased,
    #[msg("The escrow account does not match the expected program authority")]
    InvalidProgramData,
}
