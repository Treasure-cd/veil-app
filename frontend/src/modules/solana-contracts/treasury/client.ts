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
  encodeBorshString,
  encodePubkeyVec,
  encodeU8,
  encodeU64LE,
  hashIdentifier,
} from '../codec'
import { CONTRACTS_CONFIG, type SolanaContractsConfig } from '../config'
import {
  createAssociatedTokenAccountIdempotentIx,
  deriveAssociatedTokenAddress,
} from '../checkout/client'

const TREASURY_SEED = new TextEncoder().encode('treasury')
const VAULT_SEED = new TextEncoder().encode('vault')
const PROPOSAL_SEED = new TextEncoder().encode('proposal')

export const NATIVE_SOL_PROPOSAL_MINT = SystemProgram.programId

export interface OnChainTreasury {
  address: PublicKey
  vaultAddress: PublicKey
  treasuryIdHex: string
  creator: PublicKey
  label: string
  admins: PublicKey[]
  threshold: number
  proposalCount: bigint
  bump: number
  vaultBump: number
}

export type ProposalKind = 'withdrawal' | 'refund'

export interface OnChainWithdrawalProposal {
  address: PublicKey
  treasury: PublicKey
  proposalId: bigint
  kind: ProposalKind
  referenceIdHex: string
  proposer: PublicKey
  destination: PublicKey
  mint: PublicKey
  amount: bigint
  memo: string
  approvals: PublicKey[]
  executed: boolean
  cancelled: boolean
  createdAt: number
  executedAt: number
  bump: number
}

export async function deriveTreasuryPda(
  identifier: string,
  programId: PublicKey,
): Promise<{ treasuryPda: PublicKey; vaultPda: PublicKey; treasuryIdBytes: Uint8Array }> {
  const treasuryIdBytes = await hashIdentifier(identifier)
  const [treasuryPda] = await PublicKey.findProgramAddress(
    [TREASURY_SEED, treasuryIdBytes],
    programId,
  )
  const [vaultPda] = await PublicKey.findProgramAddress(
    [VAULT_SEED, treasuryPda.toBytes()],
    programId,
  )
  return { treasuryPda, vaultPda, treasuryIdBytes }
}

export async function deriveVaultPda(
  treasuryPda: PublicKey,
  programId: PublicKey,
): Promise<PublicKey> {
  const [vaultPda] = await PublicKey.findProgramAddress(
    [VAULT_SEED, treasuryPda.toBytes()],
    programId,
  )
  return vaultPda
}

export async function deriveProposalPda(
  treasuryPda: PublicKey,
  proposalId: bigint,
  programId: PublicKey,
): Promise<PublicKey> {
  const [proposalPda] = await PublicKey.findProgramAddress(
    [PROPOSAL_SEED, treasuryPda.toBytes(), encodeU64LE(proposalId)],
    programId,
  )
  return proposalPda
}

function requireTreasuryProgramId(config: SolanaContractsConfig): PublicKey {
  if (!config.treasuryProgramId) {
    throw new Error('On-chain treasury program is not configured.')
  }
  return config.treasuryProgramId
}

export async function buildCreateTreasuryInstruction(params: {
  identifier: string
  label: string
  creator: PublicKey
  admins: PublicKey[]
  threshold: number
  config?: SolanaContractsConfig
}): Promise<{
  instruction: TransactionInstruction
  treasuryPda: PublicKey
  vaultPda: PublicKey
}> {
  const programId = requireTreasuryProgramId(params.config ?? CONTRACTS_CONFIG)
  const { treasuryPda, vaultPda, treasuryIdBytes } = await deriveTreasuryPda(
    params.identifier,
    programId,
  )
  const disc = await anchorInstructionDiscriminator('create_treasury')
  const data = concatBytes(
    disc,
    treasuryIdBytes,
    encodeBorshString(params.label.trim()),
    encodePubkeyVec(params.admins),
    encodeU8(params.threshold),
  )

  return {
    treasuryPda,
    vaultPda,
    instruction: new TransactionInstruction({
      programId,
      keys: [
        { pubkey: params.creator, isSigner: true, isWritable: true },
        { pubkey: treasuryPda, isSigner: false, isWritable: true },
        { pubkey: vaultPda, isSigner: false, isWritable: false },
        { pubkey: SystemProgram.programId, isSigner: false, isWritable: false },
      ],
      data,
    }),
  }
}

export async function buildDepositSolInstruction(params: {
  depositor: PublicKey
  treasuryPda: PublicKey
  amountLamports: bigint
  config?: SolanaContractsConfig
}): Promise<TransactionInstruction> {
  const programId = requireTreasuryProgramId(params.config ?? CONTRACTS_CONFIG)
  const vaultPda = await deriveVaultPda(params.treasuryPda, programId)
  const disc = await anchorInstructionDiscriminator('deposit_sol')
  const data = concatBytes(disc, encodeU64LE(params.amountLamports))

  return new TransactionInstruction({
    programId,
    keys: [
      { pubkey: params.depositor, isSigner: true, isWritable: true },
      { pubkey: params.treasuryPda, isSigner: false, isWritable: false },
      { pubkey: vaultPda, isSigner: false, isWritable: true },
      { pubkey: SystemProgram.programId, isSigner: false, isWritable: false },
    ],
    data,
  })
}

export async function buildDepositSplInstructions(params: {
  depositor: PublicKey
  treasuryPda: PublicKey
  mint: PublicKey
  depositorTokenAccount: PublicKey
  tokenProgramId: PublicKey
  amount: bigint
  connection: Connection
  config?: SolanaContractsConfig
}): Promise<{ instructions: TransactionInstruction[]; vaultTokenAccount: PublicKey }> {
  const programId = requireTreasuryProgramId(params.config ?? CONTRACTS_CONFIG)
  const vaultPda = await deriveVaultPda(params.treasuryPda, programId)
  const vaultTokenAccount = await deriveAssociatedTokenAddress(
    vaultPda,
    params.mint,
    params.tokenProgramId,
  )
  const instructions: TransactionInstruction[] = []

  const vaultAtaInfo = await params.connection.getAccountInfo(vaultTokenAccount, 'confirmed')
  if (!vaultAtaInfo) {
    instructions.push(
      createAssociatedTokenAccountIdempotentIx(
        params.depositor,
        vaultPda,
        params.mint,
        vaultTokenAccount,
        params.tokenProgramId,
      ),
    )
  }

  const disc = await anchorInstructionDiscriminator('deposit_spl')
  const data = concatBytes(disc, encodeU64LE(params.amount))
  instructions.push(
    new TransactionInstruction({
      programId,
      keys: [
        { pubkey: params.depositor, isSigner: true, isWritable: true },
        { pubkey: params.treasuryPda, isSigner: false, isWritable: false },
        { pubkey: vaultPda, isSigner: false, isWritable: false },
        { pubkey: params.mint, isSigner: false, isWritable: false },
        { pubkey: params.depositorTokenAccount, isSigner: false, isWritable: true },
        { pubkey: vaultTokenAccount, isSigner: false, isWritable: true },
        { pubkey: params.tokenProgramId, isSigner: false, isWritable: false },
      ],
      data,
    }),
  )

  return { instructions, vaultTokenAccount }
}

export async function buildProposeWithdrawalInstruction(params: {
  proposer: PublicKey
  treasuryPda: PublicKey
  nextProposalId: bigint
  destination: PublicKey
  mint: PublicKey
  amount: bigint
  memo: string
  config?: SolanaContractsConfig
}): Promise<{ instruction: TransactionInstruction; proposalPda: PublicKey }> {
  const programId = requireTreasuryProgramId(params.config ?? CONTRACTS_CONFIG)
  const proposalPda = await deriveProposalPda(params.treasuryPda, params.nextProposalId, programId)
  const disc = await anchorInstructionDiscriminator('propose_withdrawal')
  const data = concatBytes(
    disc,
    params.destination.toBytes(),
    params.mint.toBytes(),
    encodeU64LE(params.amount),
    encodeBorshString(params.memo.trim()),
  )

  return {
    proposalPda,
    instruction: new TransactionInstruction({
      programId,
      keys: [
        { pubkey: params.proposer, isSigner: true, isWritable: true },
        { pubkey: params.treasuryPda, isSigner: false, isWritable: true },
        { pubkey: proposalPda, isSigner: false, isWritable: true },
        { pubkey: SystemProgram.programId, isSigner: false, isWritable: false },
      ],
      data,
    }),
  }
}

export async function buildProposeRefundInstruction(params: {
  proposer: PublicKey
  treasuryPda: PublicKey
  nextProposalId: bigint
  destination: PublicKey
  mint: PublicKey
  amount: bigint
  referenceId: string
  memo: string
  config?: SolanaContractsConfig
}): Promise<{ instruction: TransactionInstruction; proposalPda: PublicKey; referenceIdBytes: Uint8Array }> {
  const programId = requireTreasuryProgramId(params.config ?? CONTRACTS_CONFIG)
  if (!params.referenceId.trim()) {
    throw new Error('Refund proposal requires a payment intent or receipt reference.')
  }
  const referenceIdBytes = await hashIdentifier(params.referenceId)
  const proposalPda = await deriveProposalPda(params.treasuryPda, params.nextProposalId, programId)
  const disc = await anchorInstructionDiscriminator('propose_refund')
  const data = concatBytes(
    disc,
    params.destination.toBytes(),
    params.mint.toBytes(),
    encodeU64LE(params.amount),
    referenceIdBytes,
    encodeBorshString(params.memo.trim()),
  )

  return {
    proposalPda,
    referenceIdBytes,
    instruction: new TransactionInstruction({
      programId,
      keys: [
        { pubkey: params.proposer, isSigner: true, isWritable: true },
        { pubkey: params.treasuryPda, isSigner: false, isWritable: true },
        { pubkey: proposalPda, isSigner: false, isWritable: true },
        { pubkey: SystemProgram.programId, isSigner: false, isWritable: false },
      ],
      data,
    }),
  }
}

export async function buildApproveWithdrawalInstruction(params: {
  admin: PublicKey
  treasuryPda: PublicKey
  proposalPda: PublicKey
  config?: SolanaContractsConfig
}): Promise<TransactionInstruction> {
  const programId = requireTreasuryProgramId(params.config ?? CONTRACTS_CONFIG)
  const disc = await anchorInstructionDiscriminator('approve_withdrawal')

  return new TransactionInstruction({
    programId,
    keys: [
      { pubkey: params.admin, isSigner: true, isWritable: false },
      { pubkey: params.treasuryPda, isSigner: false, isWritable: false },
      { pubkey: params.proposalPda, isSigner: false, isWritable: true },
    ],
    data: disc,
  })
}

export async function buildExecuteSolWithdrawalInstruction(params: {
  executor: PublicKey
  treasuryPda: PublicKey
  proposalPda: PublicKey
  destination: PublicKey
  config?: SolanaContractsConfig
}): Promise<TransactionInstruction> {
  const programId = requireTreasuryProgramId(params.config ?? CONTRACTS_CONFIG)
  const vaultPda = await deriveVaultPda(params.treasuryPda, programId)
  const disc = await anchorInstructionDiscriminator('execute_sol_withdrawal')

  return new TransactionInstruction({
    programId,
    keys: [
      { pubkey: params.executor, isSigner: true, isWritable: false },
      { pubkey: params.treasuryPda, isSigner: false, isWritable: false },
      { pubkey: vaultPda, isSigner: false, isWritable: true },
      { pubkey: params.proposalPda, isSigner: false, isWritable: true },
      { pubkey: params.destination, isSigner: false, isWritable: true },
      { pubkey: SystemProgram.programId, isSigner: false, isWritable: false },
    ],
    data: disc,
  })
}

export async function buildExecuteSplWithdrawalInstructions(params: {
  executor: PublicKey
  treasuryPda: PublicKey
  proposalPda: PublicKey
  destination: PublicKey
  mint: PublicKey
  tokenProgramId: PublicKey
  connection: Connection
  config?: SolanaContractsConfig
}): Promise<TransactionInstruction[]> {
  const programId = requireTreasuryProgramId(params.config ?? CONTRACTS_CONFIG)
  const vaultPda = await deriveVaultPda(params.treasuryPda, programId)
  const vaultTokenAccount = await deriveAssociatedTokenAddress(
    vaultPda,
    params.mint,
    params.tokenProgramId,
  )
  const destinationTokenAccount = await deriveAssociatedTokenAddress(
    params.destination,
    params.mint,
    params.tokenProgramId,
  )

  const instructions: TransactionInstruction[] = []
  const destInfo = await params.connection.getAccountInfo(destinationTokenAccount, 'confirmed')
  if (!destInfo) {
    instructions.push(
      createAssociatedTokenAccountIdempotentIx(
        params.executor,
        params.destination,
        params.mint,
        destinationTokenAccount,
        params.tokenProgramId,
      ),
    )
  }

  const disc = await anchorInstructionDiscriminator('execute_spl_withdrawal')
  instructions.push(
    new TransactionInstruction({
      programId,
      keys: [
        { pubkey: params.executor, isSigner: true, isWritable: false },
        { pubkey: params.treasuryPda, isSigner: false, isWritable: false },
        { pubkey: vaultPda, isSigner: false, isWritable: false },
        { pubkey: params.proposalPda, isSigner: false, isWritable: true },
        { pubkey: params.mint, isSigner: false, isWritable: false },
        { pubkey: vaultTokenAccount, isSigner: false, isWritable: true },
        { pubkey: destinationTokenAccount, isSigner: false, isWritable: true },
        { pubkey: params.tokenProgramId, isSigner: false, isWritable: false },
      ],
      data: disc,
    }),
  )

  return instructions
}

export async function buildCancelWithdrawalInstruction(params: {
  admin: PublicKey
  treasuryPda: PublicKey
  proposalPda: PublicKey
  config?: SolanaContractsConfig
}): Promise<TransactionInstruction> {
  const programId = requireTreasuryProgramId(params.config ?? CONTRACTS_CONFIG)
  const disc = await anchorInstructionDiscriminator('cancel_withdrawal')

  return new TransactionInstruction({
    programId,
    keys: [
      { pubkey: params.admin, isSigner: true, isWritable: false },
      { pubkey: params.treasuryPda, isSigner: false, isWritable: false },
      { pubkey: params.proposalPda, isSigner: false, isWritable: true },
    ],
    data: disc,
  })
}

export async function decodeTreasuryAccount(
  address: PublicKey,
  rawData: Uint8Array,
  programId: PublicKey,
): Promise<OnChainTreasury> {
  const expectedDisc = await anchorAccountDiscriminator('Treasury')
  const reader = new BorshReader(rawData)
  const disc = reader.readBytes(8)
  if (!bytesEqual(disc, expectedDisc)) {
    throw new Error('Account discriminator does not match Treasury.')
  }

  const treasuryIdBytes = reader.readBytes(32)
  const creator = reader.readPubkey()
  const label = reader.readString()
  const admins = reader.readPubkeyVec()
  const threshold = reader.readU8()
  const proposalCount = reader.readU64()
  const bump = reader.readU8()
  const vaultBump = reader.readU8()

  return {
    address,
    vaultAddress: await deriveVaultPda(address, programId),
    treasuryIdHex: bytesToHex(treasuryIdBytes),
    creator,
    label,
    admins,
    threshold,
    proposalCount,
    bump,
    vaultBump,
  }
}

export async function decodeWithdrawalProposalAccount(
  address: PublicKey,
  rawData: Uint8Array,
): Promise<OnChainWithdrawalProposal> {
  const expectedDisc = await anchorAccountDiscriminator('WithdrawalProposal')
  const reader = new BorshReader(rawData)
  const disc = reader.readBytes(8)
  if (!bytesEqual(disc, expectedDisc)) {
    throw new Error('Account discriminator does not match WithdrawalProposal.')
  }

  const treasury = reader.readPubkey()
  const proposalId = reader.readU64()
  const kindByte = reader.readU8()
  const kind: ProposalKind = kindByte === 1 ? 'refund' : 'withdrawal'
  const referenceIdBytes = reader.readBytes(32)
  const proposer = reader.readPubkey()
  const destination = reader.readPubkey()
  const mint = reader.readPubkey()
  const amount = reader.readU64()
  const memo = reader.readString()
  const approvals = reader.readPubkeyVec()
  const executed = reader.readBool()
  const cancelled = reader.readBool()
  const createdAt = Number(reader.readI64())
  const executedAt = Number(reader.readI64())
  const bump = reader.readU8()

  return {
    address,
    treasury,
    proposalId,
    kind,
    referenceIdHex: bytesToHex(referenceIdBytes),
    proposer,
    destination,
    mint,
    amount,
    memo,
    approvals,
    executed,
    cancelled,
    createdAt,
    executedAt,
    bump,
  }
}

export async function fetchTreasuryByIdentifier(
  connection: Connection,
  identifier: string,
  config: SolanaContractsConfig = CONTRACTS_CONFIG,
): Promise<OnChainTreasury | null> {
  const programId = config.treasuryProgramId
  if (!programId) return null
  const { treasuryPda } = await deriveTreasuryPda(identifier, programId)
  return fetchTreasuryByAddress(connection, treasuryPda, config)
}

export async function fetchTreasuryByAddress(
  connection: Connection,
  treasuryPda: PublicKey,
  config: SolanaContractsConfig = CONTRACTS_CONFIG,
): Promise<OnChainTreasury | null> {
  const programId = config.treasuryProgramId
  if (!programId) return null
  const info = await connection.getAccountInfo(treasuryPda, 'confirmed')
  if (!info) return null
  if (!info.owner.equals(programId)) {
    throw new Error('Treasury account is not owned by the configured Veil Treasury program.')
  }
  return decodeTreasuryAccount(treasuryPda, new Uint8Array(info.data), programId)
}

export async function fetchProposalsForTreasury(
  connection: Connection,
  treasury: OnChainTreasury,
  config: SolanaContractsConfig = CONTRACTS_CONFIG,
): Promise<OnChainWithdrawalProposal[]> {
  const programId = config.treasuryProgramId
  if (!programId || treasury.proposalCount === 0n) return []

  const total = Number(treasury.proposalCount)
  const pdas: PublicKey[] = []
  for (let i = 0; i < total; i += 1) {
    pdas.push(await deriveProposalPda(treasury.address, BigInt(i), programId))
  }

  const infos = await connection.getMultipleAccountsInfo(pdas, 'confirmed')
  const proposals: OnChainWithdrawalProposal[] = []
  for (let i = 0; i < infos.length; i += 1) {
    const info = infos[i]
    if (!info || !info.owner.equals(programId)) continue
    proposals.push(await decodeWithdrawalProposalAccount(pdas[i], new Uint8Array(info.data)))
  }
  return proposals.reverse()
}
