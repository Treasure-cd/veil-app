import { describe, expect, it } from 'vitest'
import { Keypair, PublicKey, SystemProgram } from '@solana/web3.js'
import {
  CONTRACTS_CONFIG,
  NATIVE_SOL_PROPOSAL_MINT,
  buildApproveWithdrawalInstruction,
  buildCancelWithdrawalInstruction,
  buildCheckoutSolInstruction,
  buildCreateTreasuryInstruction,
  buildDepositSolInstruction,
  buildExecuteSolWithdrawalInstruction,
  buildProposeRefundInstruction,
  buildProposeWithdrawalInstruction,
  computeFeeAmount,
  decodePaymentReceipt,
  decodeTreasuryAccount,
  decodeWithdrawalProposalAccount,
  derivePaymentReceiptPda,
  deriveProposalPda,
  deriveTreasuryPda,
  isOnChainCheckoutEnabled,
  isOnChainTreasuryEnabled,
  readContractsConfig,
} from './index'
import {
  anchorAccountDiscriminator,
  concatBytes,
  encodeBorshString,
  encodePubkeyVec,
  encodeU8,
  encodeU64LE,
  hashIdentifier,
} from './codec'

const CHECKOUT_ID = new PublicKey('8smeFisqNYAbb28CKCHvxpv8HxEo1nGTSioMcK6P78GQ')
const TREASURY_ID = new PublicKey('5wDjby7EyZEeRrEPa8NcNyCiqBuKUcWagAwdvGhNk9j7')

describe('solana-contracts feature flags & unpluggability', () => {
  it('defaults to disabled when env vars are unset', () => {
    const config = readContractsConfig({})
    expect(isOnChainCheckoutEnabled(config)).toBe(false)
    expect(isOnChainTreasuryEnabled(config)).toBe(false)
    expect(config.feeWallet).toBeNull()
    expect(config.feeBps).toBe(0)
  })

  it('enables checkout and treasury independently', () => {
    const checkoutOnly = readContractsConfig({
      VITE_VEIL_CHECKOUT_PROGRAM_ID: CHECKOUT_ID.toBase58(),
    })
    expect(isOnChainCheckoutEnabled(checkoutOnly)).toBe(true)
    expect(isOnChainTreasuryEnabled(checkoutOnly)).toBe(false)

    const treasuryOnly = readContractsConfig({
      VITE_VEIL_TREASURY_PROGRAM_ID: TREASURY_ID.toBase58(),
    })
    expect(isOnChainCheckoutEnabled(treasuryOnly)).toBe(false)
    expect(isOnChainTreasuryEnabled(treasuryOnly)).toBe(true)
  })

  it('ignores invalid public keys and out-of-range fee bps safely', async () => {
    const bad = readContractsConfig({
      VITE_VEIL_CHECKOUT_PROGRAM_ID: 'not-a-pubkey',
      VITE_VEIL_TREASURY_PROGRAM_ID: '',
      VITE_VEIL_FEE_WALLET: (await Keypair.generate()).publicKey.toBase58(),
      VITE_VEIL_FEE_BPS: '99999',
    })
    expect(isOnChainCheckoutEnabled(bad)).toBe(false)
    expect(isOnChainTreasuryEnabled(bad)).toBe(false)
    expect(bad.feeBps).toBe(0)
  })

  it('computes basis-point fees accurately', () => {
    expect(computeFeeAmount(1_000_000n, 100)).toBe(10_000n)
    expect(computeFeeAmount(1_000_000n, 0)).toBe(0n)
    expect(computeFeeAmount(0n, 100)).toBe(0n)
  })
})

describe('veil_checkout client & codec', () => {
  it('builds pay_intent_sol instruction with deterministic PDA and fee split', async () => {
    const payer = (await Keypair.generate()).publicKey
    const recipient = (await Keypair.generate()).publicKey
    const feeWallet = (await Keypair.generate()).publicKey
    const config = {
      ...CONTRACTS_CONFIG,
      checkoutProgramId: CHECKOUT_ID,
      feeWallet,
      feeBps: 150,
    }

    const { instruction, receiptPda, feeAmount } = await buildCheckoutSolInstruction({
      intentId: 'intent-abc-123',
      payer,
      recipient,
      amount: 1_000_000_000n,
      config,
    })

    const derived = await derivePaymentReceiptPda('intent-abc-123', CHECKOUT_ID)
    expect(receiptPda.equals(derived.pda)).toBe(true)
    expect(feeAmount).toBe(15_000_000n)
    expect(instruction.programId.equals(CHECKOUT_ID)).toBe(true)
    expect(instruction.keys).toHaveLength(5)
    expect(instruction.keys[0].pubkey.equals(payer)).toBe(true)
    expect(instruction.keys[1].pubkey.equals(recipient)).toBe(true)
    expect(instruction.keys[2].pubkey.equals(feeWallet)).toBe(true)
    expect(instruction.keys[3].pubkey.equals(receiptPda)).toBe(true)
    expect(instruction.data.length).toBe(8 + 32 + 8 + 8)
  })

  it('decodes a PaymentReceipt account buffer accurately', async () => {
    const receiptAddr = (await Keypair.generate()).publicKey
    const payer = (await Keypair.generate()).publicKey
    const recipient = (await Keypair.generate()).publicKey
    const feeRecipient = (await Keypair.generate()).publicKey
    const intentHash = await hashIdentifier('intent-xyz')
    const disc = await anchorAccountDiscriminator('PaymentReceipt')

    const paidAt = 1_760_000_000n
    const raw = concatBytes(
      disc,
      intentHash,
      payer.toBytes(),
      recipient.toBytes(),
      SystemProgram.programId.toBytes(),
      encodeU64LE(500_000_000n),
      feeRecipient.toBytes(),
      encodeU64LE(5_000_000n),
      encodeU64LE(paidAt),
      encodeU8(254),
    )

    const decoded = await decodePaymentReceipt(receiptAddr, raw)
    expect(decoded.payer.equals(payer)).toBe(true)
    expect(decoded.recipient.equals(recipient)).toBe(true)
    expect(decoded.amount).toBe(500_000_000n)
    expect(decoded.feeAmount).toBe(5_000_000n)
    expect(decoded.paidAt).toBe(Number(paidAt))
    expect(decoded.bump).toBe(254)
  })
})

describe('veil_treasury client & codec', () => {
  const config = {
    checkoutProgramId: CHECKOUT_ID,
    treasuryProgramId: TREASURY_ID,
    feeWallet: null,
    feeBps: 0,
  }

  it('derives deterministic Treasury, Vault, and Proposal PDAs and builds instructions', async () => {
    const admin1 = (await Keypair.generate()).publicKey
    const admin2 = (await Keypair.generate()).publicKey
    const dest = (await Keypair.generate()).publicKey

    const { instruction: createIx, treasuryPda, vaultPda } =
      await buildCreateTreasuryInstruction({
        identifier: 'uniuyo-csc',
        label: 'UNIUYO CSC Treasury',
        creator: admin1,
        admins: [admin1, admin2],
        threshold: 2,
        config,
      })

    const derived = await deriveTreasuryPda('uniuyo-csc', TREASURY_ID)
    expect(treasuryPda.equals(derived.treasuryPda)).toBe(true)
    expect(vaultPda.equals(derived.vaultPda)).toBe(true)
    expect(createIx.keys).toHaveLength(4)

    const depositIx = await buildDepositSolInstruction({
      depositor: admin1,
      treasuryPda,
      amountLamports: 250_000_000n,
      config,
    })
    expect(depositIx.keys[2].pubkey.equals(vaultPda)).toBe(true)

    const { instruction: proposeIx, proposalPda } = await buildProposeWithdrawalInstruction({
      proposer: admin1,
      treasuryPda,
      nextProposalId: 0n,
      destination: dest,
      mint: NATIVE_SOL_PROPOSAL_MINT,
      amount: 100_000_000n,
      memo: 'Lab equipment',
      config,
    })
    expect(proposalPda.equals(await deriveProposalPda(treasuryPda, 0n, TREASURY_ID))).toBe(true)
    expect(proposeIx.keys[2].pubkey.equals(proposalPda)).toBe(true)

    const approveIx = await buildApproveWithdrawalInstruction({
      admin: admin2,
      treasuryPda,
      proposalPda,
      config,
    })
    expect(approveIx.data.length).toBe(8)

    const execIx = await buildExecuteSolWithdrawalInstruction({
      executor: admin2,
      treasuryPda,
      proposalPda,
      destination: dest,
      config,
    })
    expect(execIx.keys[4].pubkey.equals(dest)).toBe(true)

    const cancelIx = await buildCancelWithdrawalInstruction({
      admin: admin1,
      treasuryPda,
      proposalPda,
      config,
    })
    expect(cancelIx.data.length).toBe(8)

    const { instruction: refundIx, referenceIdBytes } = await buildProposeRefundInstruction({
      proposer: admin1,
      treasuryPda,
      nextProposalId: 1n,
      destination: dest,
      mint: NATIVE_SOL_PROPOSAL_MINT,
      amount: 50_000_000n,
      referenceId: 'intent-refund-001',
      memo: 'Duplicate dues payment',
      config,
    })
    expect(referenceIdBytes.length).toBe(32)
    expect(refundIx.keys).toHaveLength(4)
  })

  it('decodes Treasury and WithdrawalProposal accounts accurately', async () => {
    const admin1 = (await Keypair.generate()).publicKey
    const admin2 = (await Keypair.generate()).publicKey
    const dest = (await Keypair.generate()).publicKey
    const { treasuryPda, vaultPda, treasuryIdBytes } = await deriveTreasuryPda(
      'uniuyo-csc',
      TREASURY_ID,
    )

    const treasuryDisc = await anchorAccountDiscriminator('Treasury')
    const treasuryRaw = concatBytes(
      treasuryDisc,
      treasuryIdBytes,
      admin1.toBytes(),
      encodeBorshString('UNIUYO CSC Treasury'),
      encodePubkeyVec([admin1, admin2]),
      encodeU8(2),
      encodeU64LE(3n),
      encodeU8(255),
      encodeU8(253),
    )

    const treasury = await decodeTreasuryAccount(treasuryPda, treasuryRaw, TREASURY_ID)
    expect(treasury.label).toBe('UNIUYO CSC Treasury')
    expect(treasury.admins).toHaveLength(2)
    expect(treasury.threshold).toBe(2)
    expect(treasury.proposalCount).toBe(3n)
    expect(treasury.vaultAddress.equals(vaultPda)).toBe(true)

    const proposalPda = await deriveProposalPda(treasuryPda, 0n, TREASURY_ID)
    const proposalDisc = await anchorAccountDiscriminator('WithdrawalProposal')
    const refHash = await hashIdentifier('intent-refund-001')
    const proposalRaw = concatBytes(
      proposalDisc,
      treasuryPda.toBytes(),
      encodeU64LE(0n),
      encodeU8(1), // ProposalKind::Refund
      refHash,
      admin1.toBytes(),
      dest.toBytes(),
      NATIVE_SOL_PROPOSAL_MINT.toBytes(),
      encodeU64LE(100_000_000n),
      encodeBorshString('Orientation handbook refund'),
      encodePubkeyVec([admin1, admin2]),
      encodeU8(0),
      encodeU8(0),
      encodeU64LE(1_760_000_000n),
      encodeU64LE(0n),
      encodeU8(252),
    )

    const proposal = await decodeWithdrawalProposalAccount(proposalPda, proposalRaw)
    expect(proposal.kind).toBe('refund')
    expect(proposal.referenceIdHex.length).toBe(64)
    expect(proposal.memo).toBe('Orientation handbook refund')
    expect(proposal.approvals).toHaveLength(2)
    expect(proposal.executed).toBe(false)
    expect(proposal.cancelled).toBe(false)
  })
})
