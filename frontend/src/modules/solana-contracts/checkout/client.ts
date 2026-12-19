import {
  type Connection,
  PublicKey,
  SystemProgram,
  TransactionInstruction,
} from '@solana/web3.js'
import {
  anchorAccountDiscriminator,
  anchorInstructionDiscriminator,
  BorshReader,
  bytesEqual,
  bytesToHex,
  concatBytes,
  encodeU64LE,
  hashIdentifier,
} from '../codec'
import { CONTRACTS_CONFIG, type SolanaContractsConfig } from '../config'

const RECEIPT_SEED = new TextEncoder().encode('receipt')
const ASSOCIATED_TOKEN_PROGRAM_ID = new PublicKey('ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL')

export interface OnChainPaymentReceipt {
  address: PublicKey
  intentIdHex: string
  payer: PublicKey
  recipient: PublicKey
  mint: PublicKey
  amount: bigint
  feeRecipient: PublicKey
  feeAmount: bigint
  paidAt: number
  bump: number
}

export function computeFeeAmount(amount: bigint, feeBps: number): bigint {
  if (feeBps <= 0 || amount <= 0n) return 0n
  return (amount * BigInt(feeBps)) / 10_000n
}

export async function derivePaymentReceiptPda(
  intentId: string,
  programId: PublicKey,
): Promise<{ pda: PublicKey; bump: number; intentIdBytes: Uint8Array }> {
  const intentIdBytes = await hashIdentifier(intentId)
  const [pda, bump] = await PublicKey.findProgramAddress([RECEIPT_SEED, intentIdBytes], programId)
  return { pda, bump, intentIdBytes }
}

export async function deriveAssociatedTokenAddress(
  owner: PublicKey,
  mint: PublicKey,
  tokenProgramId: PublicKey,
): Promise<PublicKey> {
  const [address] = await PublicKey.findProgramAddress(
    [owner.toBytes(), tokenProgramId.toBytes(), mint.toBytes()],
    ASSOCIATED_TOKEN_PROGRAM_ID,
  )
  return address
}

export function createAssociatedTokenAccountIdempotentIx(
  payer: PublicKey,
  owner: PublicKey,
  mint: PublicKey,
  associatedTokenAccount: PublicKey,
  tokenProgramId: PublicKey,
): TransactionInstruction {
  return new TransactionInstruction({
    programId: ASSOCIATED_TOKEN_PROGRAM_ID,
    keys: [
      { pubkey: payer, isSigner: true, isWritable: true },
      { pubkey: associatedTokenAccount, isSigner: false, isWritable: true },
      { pubkey: owner, isSigner: false, isWritable: false },
      { pubkey: mint, isSigner: false, isWritable: false },
      { pubkey: SystemProgram.programId, isSigner: false, isWritable: false },
      { pubkey: tokenProgramId, isSigner: false, isWritable: false },
    ],
    data: new Uint8Array([1]),
  })
}

export interface BuildCheckoutSolParams {
  intentId: string
  payer: PublicKey
  recipient: PublicKey
  amount: bigint
  config?: SolanaContractsConfig
}

export async function buildCheckoutSolInstruction({
  intentId,
  payer,
  recipient,
  amount,
  config = CONTRACTS_CONFIG,
}: BuildCheckoutSolParams): Promise<{
  instruction: TransactionInstruction
  receiptPda: PublicKey
  feeAmount: bigint
}> {
  if (!config.checkoutProgramId) {
    throw new Error('On-chain checkout program is not configured.')
  }

  const feeAmount = config.feeWallet ? computeFeeAmount(amount, config.feeBps) : 0n
  const feeRecipient = feeAmount > 0n && config.feeWallet ? config.feeWallet : recipient
  const { pda: receiptPda, intentIdBytes } = await derivePaymentReceiptPda(
    intentId,
    config.checkoutProgramId,
  )

  const discriminator = await anchorInstructionDiscriminator('pay_intent_sol')
  const data = concatBytes(
    discriminator,
    intentIdBytes,
    encodeU64LE(amount),
    encodeU64LE(feeAmount),
  )

  const instruction = new TransactionInstruction({
    programId: config.checkoutProgramId,
    keys: [
      { pubkey: payer, isSigner: true, isWritable: true },
      { pubkey: recipient, isSigner: false, isWritable: true },
      { pubkey: feeRecipient, isSigner: false, isWritable: true },
      { pubkey: receiptPda, isSigner: false, isWritable: true },
      { pubkey: SystemProgram.programId, isSigner: false, isWritable: false },
    ],
    data,
  })

  return { instruction, receiptPda, feeAmount }
}

export interface BuildCheckoutSplParams {
  intentId: string
  payer: PublicKey
  recipient: PublicKey
  mint: PublicKey
  payerTokenAccount: PublicKey
  recipientTokenAccount: PublicKey
  tokenProgramId: PublicKey
  amount: bigint
  connection: Connection
  config?: SolanaContractsConfig
}

export async function buildCheckoutSplInstructions({
  intentId,
  payer,
  recipient,
  mint,
  payerTokenAccount,
  recipientTokenAccount,
  tokenProgramId,
  amount,
  connection,
  config = CONTRACTS_CONFIG,
}: BuildCheckoutSplParams): Promise<{
  instructions: TransactionInstruction[]
  receiptPda: PublicKey
  feeAmount: bigint
  createdFeeAta: boolean
}> {
  if (!config.checkoutProgramId) {
    throw new Error('On-chain checkout program is not configured.')
  }

  const instructions: TransactionInstruction[] = []
  const feeAmount = config.feeWallet ? computeFeeAmount(amount, config.feeBps) : 0n
  let feeTokenAccount = recipientTokenAccount
  let createdFeeAta = false

  if (feeAmount > 0n && config.feeWallet) {
    feeTokenAccount = await deriveAssociatedTokenAddress(config.feeWallet, mint, tokenProgramId)
    const feeAtaInfo = await connection.getAccountInfo(feeTokenAccount, 'confirmed')
    if (!feeAtaInfo) {
      createdFeeAta = true
      instructions.push(
        createAssociatedTokenAccountIdempotentIx(
          payer,
          config.feeWallet,
          mint,
          feeTokenAccount,
          tokenProgramId,
        ),
      )
    }
  }

  const { pda: receiptPda, intentIdBytes } = await derivePaymentReceiptPda(
    intentId,
    config.checkoutProgramId,
  )

  const discriminator = await anchorInstructionDiscriminator('pay_intent_spl')
  const data = concatBytes(
    discriminator,
    intentIdBytes,
    encodeU64LE(amount),
    encodeU64LE(feeAmount),
  )

  instructions.push(
    new TransactionInstruction({
      programId: config.checkoutProgramId,
      keys: [
        { pubkey: payer, isSigner: true, isWritable: true },
        { pubkey: recipient, isSigner: false, isWritable: false },
        { pubkey: mint, isSigner: false, isWritable: false },
        { pubkey: payerTokenAccount, isSigner: false, isWritable: true },
        { pubkey: recipientTokenAccount, isSigner: false, isWritable: true },
        { pubkey: feeTokenAccount, isSigner: false, isWritable: true },
        { pubkey: receiptPda, isSigner: false, isWritable: true },
        { pubkey: tokenProgramId, isSigner: false, isWritable: false },
        { pubkey: SystemProgram.programId, isSigner: false, isWritable: false },
      ],
      data,
    }),
  )

  return { instructions, receiptPda, feeAmount, createdFeeAta }
}

export async function decodePaymentReceipt(
  address: PublicKey,
  rawData: Uint8Array,
): Promise<OnChainPaymentReceipt> {
  const expectedDisc = await anchorAccountDiscriminator('PaymentReceipt')
  if (rawData.length < 193) {
    throw new Error(`Invalid PaymentReceipt account length: ${rawData.length}`)
  }
  const reader = new BorshReader(rawData)
  const disc = reader.readBytes(8)
  if (!bytesEqual(disc, expectedDisc)) {
    throw new Error('Account discriminator does not match PaymentReceipt.')
  }

  const intentIdBytes = reader.readBytes(32)
  const payer = reader.readPubkey()
  const recipient = reader.readPubkey()
  const mint = reader.readPubkey()
  const amount = reader.readU64()
  const feeRecipient = reader.readPubkey()
  const feeAmount = reader.readU64()
  const paidAt = Number(reader.readI64())
  const bump = reader.readU8()

  return {
    address,
    intentIdHex: bytesToHex(intentIdBytes),
    payer,
    recipient,
    mint,
    amount,
    feeRecipient,
    feeAmount,
    paidAt,
    bump,
  }
}

export async function fetchOnChainPaymentReceipt(
  connection: Connection,
  intentId: string,
  config: SolanaContractsConfig = CONTRACTS_CONFIG,
): Promise<OnChainPaymentReceipt | null> {
  if (!config.checkoutProgramId) return null
  const { pda } = await derivePaymentReceiptPda(intentId, config.checkoutProgramId)
  const account = await connection.getAccountInfo(pda, 'confirmed')
  if (!account) return null
  if (!account.owner.equals(config.checkoutProgramId)) {
    throw new Error('Receipt PDA is not owned by the configured Veil Checkout program.')
  }
  return decodePaymentReceipt(pda, new Uint8Array(account.data))
}
