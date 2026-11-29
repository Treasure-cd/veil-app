use anchor_lang::{
    prelude::*,
    solana_program::{
        instruction::Instruction, program_option::COption, program_pack::Pack, system_program,
    },
    AccountDeserialize, InstructionData, ToAccountMetas,
};
use anchor_spl::token::spl_token;
use litesvm::LiteSVM;
use solana_account::Account;
use solana_keypair::Keypair;
use solana_message::{Message, VersionedMessage};
use solana_signer::Signer;
use solana_transaction::versioned::VersionedTransaction;
use veil_escrow::{
    constants::{CONFIG_SEED, ESCROW_SEED, VAULT_SEED},
    state::{Escrow, EscrowState, Recipient},
};

const START_TS: i64 = 1_000_000;
const RELEASE_TS: i64 = START_TS + 100;
const DECIMALS: u8 = 6;

struct Env {
    svm: LiteSVM,
    admin: Keypair,
    depositor: Keypair,
    keeper: Keypair,
    recipient_one: Keypair,
    recipient_two: Keypair,
    mint: Pubkey,
    depositor_token: Pubkey,
    recipient_one_token: Pubkey,
    recipient_two_token: Pubkey,
}

fn program_data_address(program_id: &Pubkey) -> Pubkey {
    Pubkey::find_program_address(
        &[program_id.as_ref()],
        &anchor_lang::solana_program::bpf_loader_upgradeable::ID,
    )
    .0
}

fn send(
    svm: &mut LiteSVM,
    instructions: &[Instruction],
    payer: &Keypair,
    extra_signers: &[&Keypair],
) -> std::result::Result<(), String> {
    let blockhash = svm.latest_blockhash();
    let message = Message::new_with_blockhash(instructions, Some(&payer.pubkey()), &blockhash);
    let mut signers: Vec<&Keypair> = vec![payer];
    signers.extend_from_slice(extra_signers);
    let transaction =
        VersionedTransaction::try_new(VersionedMessage::Legacy(message), &signers).unwrap();
    svm.send_transaction(transaction)
        .map(|_| ())
        .map_err(|failure| format!("{:?}", failure.err))
}

fn set_mint(svm: &mut LiteSVM, mint: Pubkey, authority: Pubkey, supply: u64) {
    let state = spl_token::state::Mint {
        mint_authority: COption::Some(authority),
        supply,
        decimals: DECIMALS,
        is_initialized: true,
        freeze_authority: COption::None,
    };
    let mut data = vec![0u8; spl_token::state::Mint::LEN];
    spl_token::state::Mint::pack(state, &mut data).unwrap();
    let lamports = svm.minimum_balance_for_rent_exemption(data.len());
    svm.set_account(
        mint,
        Account {
            lamports,
            data,
            owner: spl_token::ID,
            executable: false,
            rent_epoch: 0,
        },
    )
    .unwrap();
}

fn set_token_account(svm: &mut LiteSVM, address: Pubkey, mint: Pubkey, owner: Pubkey, amount: u64) {
    let state = spl_token::state::Account {
        mint,
        owner,
        amount,
        delegate: COption::None,
        state: spl_token::state::AccountState::Initialized,
        is_native: COption::None,
        delegated_amount: 0,
        close_authority: COption::None,
    };
    let mut data = vec![0u8; spl_token::state::Account::LEN];
    spl_token::state::Account::pack(state, &mut data).unwrap();
    let lamports = svm.minimum_balance_for_rent_exemption(data.len());
    svm.set_account(
        address,
        Account {
            lamports,
            data,
            owner: spl_token::ID,
            executable: false,
            rent_epoch: 0,
        },
    )
    .unwrap();
}

fn token_balance(svm: &LiteSVM, address: &Pubkey) -> u64 {
    let account = svm.get_account(address).expect("token account");
    spl_token::state::Account::unpack(&account.data)
        .unwrap()
        .amount
}

fn read_escrow(svm: &LiteSVM, address: &Pubkey) -> Escrow {
    let account = svm.get_account(address).expect("escrow account");
    Escrow::try_deserialize(&mut account.data.as_slice()).unwrap()
}

fn config_pda(program_id: &Pubkey) -> Pubkey {
    Pubkey::find_program_address(&[CONFIG_SEED], program_id).0
}

fn escrow_pda(program_id: &Pubkey, depositor: &Pubkey, escrow_id: u64) -> Pubkey {
    Pubkey::find_program_address(
        &[ESCROW_SEED, depositor.as_ref(), &escrow_id.to_le_bytes()],
        program_id,
    )
    .0
}

fn vault_pda(program_id: &Pubkey, escrow: &Pubkey) -> Pubkey {
    Pubkey::find_program_address(&[VAULT_SEED, escrow.as_ref()], program_id).0
}

fn airdrop(svm: &mut LiteSVM, key: &Keypair) {
    svm.airdrop(&key.pubkey(), 10_000_000_000).unwrap();
}

fn setup() -> Env {
    let program_id = veil_escrow::id();
    let mut svm = LiteSVM::new();
    let bytes = include_bytes!(concat!(
        env!("CARGO_TARGET_TMPDIR"),
        "/../deploy/veil_escrow.so"
    ));
    svm.add_program(program_id, bytes).unwrap();

    let admin = Keypair::new();
    let depositor = Keypair::new();
    let keeper = Keypair::new();
    let recipient_one = Keypair::new();
    let recipient_two = Keypair::new();
    for key in [&admin, &depositor, &keeper, &recipient_one, &recipient_two] {
        airdrop(&mut svm, key);
    }

    let mut clock = svm.get_sysvar::<anchor_lang::solana_program::clock::Clock>();
    clock.unix_timestamp = START_TS;
    svm.set_sysvar(&clock);

    // Test deployments have no upgrade authority. Give the program data account
    // the admin we want so initialize_config exercises the real guard.
    let program_data = program_data_address(&program_id);
    let mut program_data_account = svm.get_account(&program_data).unwrap();
    program_data_account.data[12] = 1;
    program_data_account.data[13..45].copy_from_slice(admin.pubkey().as_ref());
    svm.set_account(program_data, program_data_account).unwrap();

    let mint = Pubkey::new_unique();
    set_mint(&mut svm, mint, admin.pubkey(), 10_000_000_000);

    let depositor_token = Pubkey::new_unique();
    let recipient_one_token = Pubkey::new_unique();
    let recipient_two_token = Pubkey::new_unique();

    let initialize_config = Instruction::new_with_bytes(
        program_id,
        &veil_escrow::instruction::InitializeConfig {
            allowed_mints: vec![mint],
        }
        .data(),
        veil_escrow::accounts::InitializeConfig {
            admin: admin.pubkey(),
            config: config_pda(&program_id),
            program_data,
            program: program_id,
            system_program: system_program::ID,
        }
        .to_account_metas(None),
    );
    send(&mut svm, &[initialize_config], &admin, &[]).unwrap();

    set_token_account(&mut svm, depositor_token, mint, depositor.pubkey(), 10_000);
    set_token_account(
        &mut svm,
        recipient_one_token,
        mint,
        recipient_one.pubkey(),
        0,
    );
    set_token_account(
        &mut svm,
        recipient_two_token,
        mint,
        recipient_two.pubkey(),
        0,
    );

    Env {
        svm,
        admin,
        depositor,
        keeper,
        recipient_one,
        recipient_two,
        mint,
        depositor_token,
        recipient_one_token,
        recipient_two_token,
    }
}

fn initialize_escrow(
    env: &mut Env,
    escrow_id: u64,
    recipients: Vec<Recipient>,
    total: u64,
    release_at: i64,
) -> std::result::Result<Pubkey, String> {
    let program_id = veil_escrow::id();
    let escrow = escrow_pda(&program_id, &env.depositor.pubkey(), escrow_id);
    let vault = vault_pda(&program_id, &escrow);
    let instruction = Instruction::new_with_bytes(
        program_id,
        &veil_escrow::instruction::InitializeEscrow {
            escrow_id,
            total_amount: total,
            release_at,
            agreement_hash: [7u8; 32],
            recipients,
        }
        .data(),
        veil_escrow::accounts::InitializeEscrow {
            depositor: env.depositor.pubkey(),
            config: config_pda(&program_id),
            escrow,
            mint: env.mint,
            vault,
            token_program: spl_token::ID,
            system_program: system_program::ID,
        }
        .to_account_metas(None),
    );
    send(&mut env.svm, &[instruction], &env.depositor, &[]).map(|_| escrow)
}

fn fund_escrow(env: &mut Env, escrow: &Pubkey) -> std::result::Result<(), String> {
    let program_id = veil_escrow::id();
    let instruction = Instruction::new_with_bytes(
        program_id,
        &veil_escrow::instruction::FundEscrow {}.data(),
        veil_escrow::accounts::FundEscrow {
            depositor: env.depositor.pubkey(),
            escrow: *escrow,
            vault: vault_pda(&program_id, escrow),
            depositor_token_account: env.depositor_token,
            mint: env.mint,
            token_program: spl_token::ID,
        }
        .to_account_metas(None),
    );
    send(&mut env.svm, &[instruction], &env.depositor, &[])
}

fn lock_escrow(env: &mut Env, escrow: &Pubkey) -> std::result::Result<(), String> {
    let program_id = veil_escrow::id();
    let instruction = Instruction::new_with_bytes(
        program_id,
        &veil_escrow::instruction::LockEscrow {}.data(),
        veil_escrow::accounts::LockEscrow {
            depositor: env.depositor.pubkey(),
            escrow: *escrow,
            vault: vault_pda(&program_id, escrow),
        }
        .to_account_metas(None),
    );
    send(&mut env.svm, &[instruction], &env.depositor, &[])
}

fn release_escrow(
    env: &mut Env,
    escrow: &Pubkey,
    indexes: Vec<u8>,
    destinations: &[Pubkey],
) -> std::result::Result<(), String> {
    let program_id = veil_escrow::id();
    let mut metas = veil_escrow::accounts::ReleaseEscrow {
        caller: env.keeper.pubkey(),
        escrow: *escrow,
        vault: vault_pda(&program_id, escrow),
        mint: env.mint,
        token_program: spl_token::ID,
    }
    .to_account_metas(None);
    for destination in destinations {
        metas.push(AccountMeta::new(*destination, false));
    }
    let instruction = Instruction::new_with_bytes(
        program_id,
        &veil_escrow::instruction::ReleaseEscrow { indexes }.data(),
        metas,
    );
    send(&mut env.svm, &[instruction], &env.keeper, &[])
}

fn refund_escrow(env: &mut Env, escrow: &Pubkey) -> std::result::Result<(), String> {
    let program_id = veil_escrow::id();
    let instruction = Instruction::new_with_bytes(
        program_id,
        &veil_escrow::instruction::RefundEscrow {}.data(),
        veil_escrow::accounts::RefundEscrow {
            depositor: env.depositor.pubkey(),
            escrow: *escrow,
            vault: vault_pda(&program_id, escrow),
            depositor_token_account: env.depositor_token,
            mint: env.mint,
            token_program: spl_token::ID,
        }
        .to_account_metas(None),
    );
    send(&mut env.svm, &[instruction], &env.depositor, &[])
}

fn set_time(env: &mut Env, timestamp: i64) {
    let mut clock = env
        .svm
        .get_sysvar::<anchor_lang::solana_program::clock::Clock>();
    clock.unix_timestamp = timestamp;
    env.svm.set_sysvar(&clock);
}

fn two_recipients(env: &Env) -> Vec<Recipient> {
    vec![
        Recipient {
            wallet: env.recipient_one.pubkey(),
            amount: 600,
        },
        Recipient {
            wallet: env.recipient_two.pubkey(),
            amount: 400,
        },
    ]
}

#[test]
fn full_lifecycle_releases_exact_committed_amounts() {
    let mut env = setup();
    let recipients = two_recipients(&env);
    let escrow = initialize_escrow(&mut env, 7, recipients, 1_000, RELEASE_TS).unwrap();

    let state = read_escrow(&env.svm, &escrow);
    assert_eq!(state.state, EscrowState::Initialized);
    assert_eq!(state.total_amount, 1_000);
    assert_eq!(state.recipient_count, 2);
    assert_eq!(state.recipients[0].amount, 600);
    assert_eq!(state.recipients[1].amount, 400);

    fund_escrow(&mut env, &escrow).unwrap();
    assert_eq!(token_balance(&env.svm, &env.depositor_token), 9_000);
    assert_eq!(read_escrow(&env.svm, &escrow).state, EscrowState::Funded);

    // Funding twice is rejected; the vault already holds the exact amount.
    assert!(fund_escrow(&mut env, &escrow).is_err());

    lock_escrow(&mut env, &escrow).unwrap();
    assert_eq!(read_escrow(&env.svm, &escrow).state, EscrowState::Locked);

    // Keeper cannot release before release_at.
    let recipient_one_token = env.recipient_one_token;
    let before = release_escrow(&mut env, &escrow, vec![0], &[recipient_one_token]);
    assert!(before.is_err());
    assert_eq!(read_escrow(&env.svm, &escrow).released_amount, 0);

    set_time(&mut env, RELEASE_TS);
    let recipient_two_token = env.recipient_two_token;
    release_escrow(
        &mut env,
        &escrow,
        vec![0, 1],
        &[recipient_one_token, recipient_two_token],
    )
    .unwrap();

    assert_eq!(token_balance(&env.svm, &env.recipient_one_token), 600);
    assert_eq!(token_balance(&env.svm, &env.recipient_two_token), 400);
    assert_eq!(
        token_balance(&env.svm, &vault_pda(&veil_escrow::id(), &escrow)),
        0
    );
    let state = read_escrow(&env.svm, &escrow);
    assert_eq!(state.state, EscrowState::Released);
    assert_eq!(state.released_amount, 1_000);
    assert_eq!(state.released_bitmap, 0b11);

    // Replay protection: the same recipients cannot be paid again.
    let destination = env.recipient_one_token;
    assert!(release_escrow(&mut env, &escrow, vec![0], &[destination]).is_err());
}

#[test]
fn partial_release_batches_are_replay_safe() {
    let mut env = setup();
    let recipients: Vec<Recipient> = (0..5)
        .map(|_index| Recipient {
            wallet: Pubkey::new_unique(),
            amount: 100,
        })
        .collect();
    let mut destinations = Vec::new();
    for recipient in &recipients {
        let address = Pubkey::new_unique();
        set_token_account(&mut env.svm, address, env.mint, recipient.wallet, 0);
        destinations.push(address);
    }

    let escrow = initialize_escrow(&mut env, 8, recipients, 500, RELEASE_TS).unwrap();
    fund_escrow(&mut env, &escrow).unwrap();
    lock_escrow(&mut env, &escrow).unwrap();
    set_time(&mut env, RELEASE_TS);

    release_escrow(&mut env, &escrow, vec![0, 1, 2, 3], &destinations[..4]).unwrap();
    let state = read_escrow(&env.svm, &escrow);
    assert_eq!(state.state, EscrowState::Locked);
    assert_eq!(state.released_amount, 400);

    // A batch larger than the program limit is rejected.
    let mut oversized = vec![4u8];
    oversized.extend(0..4);
    assert!(release_escrow(&mut env, &escrow, oversized, &destinations).is_err());

    release_escrow(&mut env, &escrow, vec![4], &destinations[4..]).unwrap();
    let state = read_escrow(&env.svm, &escrow);
    assert_eq!(state.state, EscrowState::Released);
    assert_eq!(state.released_amount, 500);
}

#[test]
fn refunds_are_limited_to_the_pre_release_window() {
    let mut env = setup();
    let recipients = two_recipients(&env);
    let escrow = initialize_escrow(&mut env, 9, recipients, 1_000, RELEASE_TS).unwrap();
    fund_escrow(&mut env, &escrow).unwrap();
    lock_escrow(&mut env, &escrow).unwrap();

    refund_escrow(&mut env, &escrow).unwrap();
    assert_eq!(read_escrow(&env.svm, &escrow).state, EscrowState::Refunded);
    assert_eq!(token_balance(&env.svm, &env.depositor_token), 10_000);
    assert_eq!(
        token_balance(&env.svm, &vault_pda(&veil_escrow::id(), &escrow)),
        0
    );

    // After the release window opens, depositor refund is no longer allowed.
    let recipients = two_recipients(&env);
    let second = initialize_escrow(&mut env, 10, recipients, 1_000, RELEASE_TS).unwrap();
    fund_escrow(&mut env, &second).unwrap();
    lock_escrow(&mut env, &second).unwrap();

    // A refunded escrow can never be released.
    set_time(&mut env, RELEASE_TS);
    let destination = env.recipient_one_token;
    assert!(release_escrow(&mut env, &escrow, vec![0], &[destination]).is_err());

    set_time(&mut env, RELEASE_TS + 1);
    assert!(refund_escrow(&mut env, &second).is_err());
}

#[test]
fn unfunded_escrow_can_be_cancelled_but_not_refunded() {
    let mut env = setup();
    let recipients = two_recipients(&env);
    let escrow = initialize_escrow(&mut env, 11, recipients, 1_000, RELEASE_TS).unwrap();

    assert!(refund_escrow(&mut env, &escrow).is_err());

    let program_id = veil_escrow::id();
    let cancel = Instruction::new_with_bytes(
        program_id,
        &veil_escrow::instruction::CancelEscrow {}.data(),
        veil_escrow::accounts::CancelEscrow {
            depositor: env.depositor.pubkey(),
            escrow,
        }
        .to_account_metas(None),
    );
    send(&mut env.svm, &[cancel], &env.depositor, &[]).unwrap();
    assert_eq!(read_escrow(&env.svm, &escrow).state, EscrowState::Cancelled);
    assert!(fund_escrow(&mut env, &escrow).is_err());
}

#[test]
fn initialization_rejects_bad_terms() {
    let mut env = setup();

    let wrong_total = vec![Recipient {
        wallet: env.recipient_one.pubkey(),
        amount: 600,
    }];
    assert!(initialize_escrow(&mut env, 12, wrong_total, 1_000, RELEASE_TS).is_err());

    let zero_amount = vec![Recipient {
        wallet: env.recipient_one.pubkey(),
        amount: 0,
    }];
    assert!(initialize_escrow(&mut env, 13, zero_amount, 0, RELEASE_TS).is_err());

    let duplicate = vec![
        Recipient {
            wallet: env.recipient_one.pubkey(),
            amount: 500,
        },
        Recipient {
            wallet: env.recipient_one.pubkey(),
            amount: 500,
        },
    ];
    assert!(initialize_escrow(&mut env, 14, duplicate, 1_000, RELEASE_TS).is_err());

    // Release time must be in the future.
    let recipients = two_recipients(&env);
    assert!(initialize_escrow(&mut env, 15, recipients, 1_000, START_TS).is_err());

    // The mint allowlist is enforced.
    let unlisted_mint = Pubkey::new_unique();
    set_mint(&mut env.svm, unlisted_mint, env.admin.pubkey(), 1_000_000);
    let program_id = veil_escrow::id();
    let escrow = escrow_pda(&program_id, &env.depositor.pubkey(), 16);
    let instruction = Instruction::new_with_bytes(
        program_id,
        &veil_escrow::instruction::InitializeEscrow {
            escrow_id: 16,
            total_amount: 1_000,
            release_at: RELEASE_TS,
            agreement_hash: [0u8; 32],
            recipients: two_recipients(&env),
        }
        .data(),
        veil_escrow::accounts::InitializeEscrow {
            depositor: env.depositor.pubkey(),
            config: config_pda(&program_id),
            escrow,
            mint: unlisted_mint,
            vault: vault_pda(&program_id, &escrow),
            token_program: spl_token::ID,
            system_program: system_program::ID,
        }
        .to_account_metas(None),
    );
    assert!(send(&mut env.svm, &[instruction], &env.depositor, &[]).is_err());
}

#[test]
fn release_rejects_destinations_that_do_not_belong_to_the_recipient() {
    let mut env = setup();
    let recipients = two_recipients(&env);
    let escrow = initialize_escrow(&mut env, 17, recipients, 1_000, RELEASE_TS).unwrap();
    fund_escrow(&mut env, &escrow).unwrap();
    lock_escrow(&mut env, &escrow).unwrap();
    set_time(&mut env, RELEASE_TS);

    // Handing recipient one a token account owned by recipient two must fail.
    let destination = env.recipient_two_token;
    assert!(release_escrow(&mut env, &escrow, vec![0], &[destination]).is_err());
    let state = read_escrow(&env.svm, &escrow);
    assert_eq!(state.state, EscrowState::Locked);
    assert_eq!(state.released_amount, 0);

    // Wrong mint is also rejected.
    let wrong_mint_account = Pubkey::new_unique();
    set_token_account(
        &mut env.svm,
        wrong_mint_account,
        Pubkey::new_unique(),
        env.recipient_one.pubkey(),
        0,
    );
    assert!(release_escrow(&mut env, &escrow, vec![0], &[wrong_mint_account]).is_err());
}
