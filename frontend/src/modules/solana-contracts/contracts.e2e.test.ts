import { describe, expect, it } from 'vitest'
import {
  Connection,
  Keypair,
  PublicKey,
  TransactionMessage,
  VersionedTransaction,
  type TransactionInstruction,
} from '@solana/web3.js'
import {
  NATIVE_SOL_PROPOSAL_MINT,
  buildApproveWithdrawalInstruction,
  buildCancelWithdrawalInstruction,
  buildCheckoutSolInstruction,
  buildCreateTreasuryInstruction,
  buildDepositSolInstruction,
  buildExecuteSolWithdrawalInstruction,
  buildProposeRefundInstruction,
  buildProposeWithdrawalInstruction,
  fetchOnChainPaymentReceipt,
  fetchProposalsForTreasury,
  fetchTreasuryByIdentifier,
  type SolanaContractsConfig,
} from './index'

const E2E_RPC_URL = process.env.SOLANA_E2E_RPC_URL
const CHECKOUT_PROGRAM_ID = new PublicKey('8smeFisqNYAbb28CKCHvxpv8HxEo1nGTSioMcK6P78GQ')
const TREASURY_PROGRAM_ID = new PublicKey('5wDjby7EyZEeRrEPa8NcNyCiqBuKUcWagAwdvGhNk9j7')

async function sendAndConfirm(
  connection: Connection,
  payer: Keypair,
  instructions: TransactionInstruction[],
  extraSigners: Keypair[] = [],
): Promise<string> {
  const blockhash = await connection.getLatestBlockhash('confirmed')
  const message = new TransactionMessage({
    payerKey: payer.publicKey,
    recentBlockhash: blockhash.blockhash,
    instructions,
  }).compileToV0Message()
  const tx = new VersionedTransaction(message)
  await tx.sign([payer, ...extraSigners])
  const sig = await connection.sendRawTransaction(tx.serialize(), { skipPreflight: false })
  const conf = await connection.confirmTransaction({ signature: sig, ...blockhash }, 'confirmed')
  if (conf.value.err) {
    throw new Error(`Transaction failed: ${JSON.stringify(conf.value.err)}`)
  }
  return sig
}

async function airdropAndConfirm(connection: Connection, pubkey: PublicKey, lamports: number) {
  const sig = await connection.requestAirdrop(pubkey, lamports)
  const blockhash = await connection.getLatestBlockhash('confirmed')
  await connection.confirmTransaction({ signature: sig, ...blockhash }, 'confirmed')
}

describe.skipIf(!E2E_RPC_URL)('End-to-end Solana BPF verification (veil_checkout + veil_treasury)', () => {
  it('runs full treasury lifecycle + checkout-into-treasury-vault + security guards', async () => {
    const connection = new Connection(E2E_RPC_URL!, 'confirmed')

    const admin1 = await Keypair.generate()
    const admin2 = await Keypair.generate()
    const outsider = await Keypair.generate()
    const payer = await Keypair.generate()
    const feeWallet = await Keypair.generate()
    const vendorDest = await Keypair.generate()

    await Promise.all([
      airdropAndConfirm(connection, admin1.publicKey, 5_000_000_000),
      airdropAndConfirm(connection, admin2.publicKey, 2_000_000_000),
      airdropAndConfirm(connection, outsider.publicKey, 2_000_000_000),
      airdropAndConfirm(connection, payer.publicKey, 5_000_000_000),
    ])

    const config: SolanaContractsConfig = {
      checkoutProgramId: CHECKOUT_PROGRAM_ID,
      treasuryProgramId: TREASURY_PROGRAM_ID,
      feeWallet: feeWallet.publicKey,
      feeBps: 200, // 2%
    }

    // 1. Create 2-of-2 Departmental Treasury
    const slug = `uniuyo-csc-${Date.now()}`
    const created = await buildCreateTreasuryInstruction({
      identifier: slug,
      label: 'UNIUYO CSC Treasury',
      creator: admin1.publicKey,
      admins: [admin1.publicKey, admin2.publicKey],
      threshold: 2,
      config,
    })
    await sendAndConfirm(connection, admin1, [created.instruction])

    const treasury = await fetchTreasuryByIdentifier(connection, slug, config)
    expect(treasury).not.toBeNull()
    expect(treasury!.label).toBe('UNIUYO CSC Treasury')
    expect(treasury!.threshold).toBe(2)
    expect(treasury!.vaultAddress.equals(created.vaultPda)).toBe(true)

    // 2. Pay a Veil Checkout intent directly into the Treasury Vault PDA (composing Option 1 + Option 3!)
    const intentId = `intent-${Date.now()}`
    const paymentAmount = 1_000_000_000n // 1 SOL
    const checkout = await buildCheckoutSolInstruction({
      intentId,
      payer: payer.publicKey,
      recipient: treasury!.vaultAddress,
      amount: paymentAmount,
      config,
    })
    expect(checkout.feeAmount).toBe(20_000_000n) // 0.02 SOL (2%)
    await sendAndConfirm(connection, payer, [checkout.instruction])

    // Verify vault received exact 1 SOL and feeWallet received 0.02 SOL
    expect(BigInt(await connection.getBalance(treasury!.vaultAddress, 'confirmed'))).toBe(
      paymentAmount,
    )
    expect(BigInt(await connection.getBalance(feeWallet.publicKey, 'confirmed'))).toBe(20_000_000n)

    // Verify on-chain PaymentReceipt PDA decodes accurately
    const receipt = await fetchOnChainPaymentReceipt(connection, intentId, config)
    expect(receipt).not.toBeNull()
    expect(receipt!.amount).toBe(paymentAmount)
    expect(receipt!.feeAmount).toBe(20_000_000n)
    expect(receipt!.recipient.equals(treasury!.vaultAddress)).toBe(true)

    // 3. Security guard: Double-paying the same intent_id MUST fail on-chain
    await expect(sendAndConfirm(connection, payer, [checkout.instruction])).rejects.toThrow()

    // 4. Direct SOL deposit into treasury vault
    const depositIx = await buildDepositSolInstruction({
      depositor: admin1.publicKey,
      treasuryPda: treasury!.address,
      amountLamports: 500_000_000n,
      config,
    })
    await sendAndConfirm(connection, admin1, [depositIx])
    expect(BigInt(await connection.getBalance(treasury!.vaultAddress, 'confirmed'))).toBe(
      1_500_000_000n,
    )

    // 5. Security guard: Non-admin CANNOT propose a withdrawal
    const rogueProposal = await buildProposeWithdrawalInstruction({
      proposer: outsider.publicKey,
      treasuryPda: treasury!.address,
      nextProposalId: 0n,
      destination: outsider.publicKey,
      mint: NATIVE_SOL_PROPOSAL_MINT,
      amount: 100_000_000n,
      memo: 'Rogue drain',
      config,
    })
    await expect(sendAndConfirm(connection, outsider, [rogueProposal.instruction])).rejects.toThrow()

    // 6. Admin 1 proposes a 0.5 SOL withdrawal (counts as 1/2 approvals)
    const proposal0 = await buildProposeWithdrawalInstruction({
      proposer: admin1.publicKey,
      treasuryPda: treasury!.address,
      nextProposalId: 0n,
      destination: vendorDest.publicKey,
      mint: NATIVE_SOL_PROPOSAL_MINT,
      amount: 500_000_000n,
      memo: 'Semester lab projector',
      config,
    })
    await sendAndConfirm(connection, admin1, [proposal0.instruction])

    // 7. Security guard: Executing with only 1/2 approvals MUST fail
    const execIx = await buildExecuteSolWithdrawalInstruction({
      executor: admin1.publicKey,
      treasuryPda: treasury!.address,
      proposalPda: proposal0.proposalPda,
      destination: vendorDest.publicKey,
      config,
    })
    await expect(sendAndConfirm(connection, admin1, [execIx])).rejects.toThrow()

    // 8. Admin 2 approves (now 2/2) and executes!
    const approveIx = await buildApproveWithdrawalInstruction({
      admin: admin2.publicKey,
      treasuryPda: treasury!.address,
      proposalPda: proposal0.proposalPda,
      config,
    })
    await sendAndConfirm(connection, admin2, [approveIx])

    const execByAdmin2 = await buildExecuteSolWithdrawalInstruction({
      executor: admin2.publicKey,
      treasuryPda: treasury!.address,
      proposalPda: proposal0.proposalPda,
      destination: vendorDest.publicKey,
      config,
    })
    await sendAndConfirm(connection, admin2, [execByAdmin2])

    expect(BigInt(await connection.getBalance(vendorDest.publicKey, 'confirmed'))).toBe(
      500_000_000n,
    )
    expect(BigInt(await connection.getBalance(treasury!.vaultAddress, 'confirmed'))).toBe(
      1_000_000_000n,
    )

    // 9. Security guard: Re-executing an executed proposal MUST fail
    await expect(sendAndConfirm(connection, admin2, [execByAdmin2])).rejects.toThrow()

    // 10. Multisig Refund flow: Admin 1 proposes refund tied to `intentId`, Admin 2 co-signs & executes back to payer
    const payerBeforeRefund = BigInt(await connection.getBalance(payer.publicKey, 'confirmed'))
    const refundProposal = await buildProposeRefundInstruction({
      proposer: admin1.publicKey,
      treasuryPda: treasury!.address,
      nextProposalId: 1n,
      destination: payer.publicKey,
      mint: NATIVE_SOL_PROPOSAL_MINT,
      amount: 250_000_000n,
      referenceId: intentId,
      memo: 'Partial dues refund',
      config,
    })
    await sendAndConfirm(connection, admin1, [refundProposal.instruction])

    // Must fail before second admin co-signs
    const execRefundBeforeApprove = await buildExecuteSolWithdrawalInstruction({
      executor: admin1.publicKey,
      treasuryPda: treasury!.address,
      proposalPda: refundProposal.proposalPda,
      destination: payer.publicKey,
      config,
    })
    await expect(sendAndConfirm(connection, admin1, [execRefundBeforeApprove])).rejects.toThrow()

    // Admin 2 approves and executes refund
    await sendAndConfirm(connection, admin2, [
      await buildApproveWithdrawalInstruction({
        admin: admin2.publicKey,
        treasuryPda: treasury!.address,
        proposalPda: refundProposal.proposalPda,
        config,
      }),
    ])
    await sendAndConfirm(connection, admin2, [
      await buildExecuteSolWithdrawalInstruction({
        executor: admin2.publicKey,
        treasuryPda: treasury!.address,
        proposalPda: refundProposal.proposalPda,
        destination: payer.publicKey,
        config,
      }),
    ])
    expect(BigInt(await connection.getBalance(payer.publicKey, 'confirmed'))).toBe(
      payerBeforeRefund + 250_000_000n,
    )

    // 11. Cancel flow: create proposal #2 and cancel it so it cannot be executed
    const proposal2 = await buildProposeWithdrawalInstruction({
      proposer: admin1.publicKey,
      treasuryPda: treasury!.address,
      nextProposalId: 2n,
      destination: vendorDest.publicKey,
      mint: NATIVE_SOL_PROPOSAL_MINT,
      amount: 100_000_000n,
      memo: 'Cancelled draft',
      config,
    })
    await sendAndConfirm(connection, admin1, [proposal2.instruction])
    const cancelIx = await buildCancelWithdrawalInstruction({
      admin: admin2.publicKey,
      treasuryPda: treasury!.address,
      proposalPda: proposal2.proposalPda,
      config,
    })
    await sendAndConfirm(connection, admin2, [cancelIx])

    const updatedTreasury = await fetchTreasuryByIdentifier(connection, slug, config)
    const proposals = await fetchProposalsForTreasury(connection, updatedTreasury!, config)
    expect(proposals).toHaveLength(3)
    expect(proposals[0].cancelled).toBe(true)
    expect(proposals[1].kind).toBe('refund')
    expect(proposals[1].executed).toBe(true)
    expect(proposals[2].kind).toBe('withdrawal')
    expect(proposals[2].executed).toBe(true)
  }, 60_000)
})
