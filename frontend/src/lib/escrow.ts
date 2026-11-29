import {
  Connection,
  PublicKey,
  SystemProgram,
  TransactionInstruction,
  TransactionMessage,
  VersionedTransaction,
} from '@solana/web3.js'
import type { WalletContextState } from '@solana/wallet-adapter-react'
import { ESCROW_PROGRAM_ID, SOLANA_RPC_URL } from './network'

const TOKEN_PROGRAM_ID = new PublicKey('TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA')
const ASSOCIATED_TOKEN_PROGRAM_ID = new PublicKey('ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL')

const IX = {
  initializeEscrow: 'f3a04d990b5c30d1',
  fundEscrow: '9b12da8db6d545c9',
  lockEscrow: '371005500d66ce68',
  releaseEscrow: '92fd81e91491b5ce',
  cancelEscrow: '9ccb36b326482115',
  refundEscrow: '6bba59631ac217cc',
} as const

export const ESCROW_MAX_RECIPIENTS = 16
export const ESCROW_MAX_BATCH = 4

export interface EscrowChainRecipient {
  walletAddress: string
  amountAtomic: string
}

export interface EscrowChainAgreement {
  escrowId: string
  depositor: string
  mint: string
  escrowAddress: string
  vaultAddress: string
  agreementHash: string
  releaseAt: string
  totalAmountAtomic: string
  recipients: EscrowChainRecipient[]
}

export interface EscrowActionParams {
  wallet: WalletContextState
  agreement: EscrowChainAgreement
  onStatus?: (message: string) => void
}

export function isEscrowConfigured(): boolean {
  return Boolean(ESCROW_PROGRAM_ID)
}

function programId(): PublicKey {
  if (!ESCROW_PROGRAM_ID) {
    throw new Error('Escrow is not configured for this deployment.')
  }
  try {
    return new PublicKey(ESCROW_PROGRAM_ID)
  } catch {
    throw new Error('VITE_ESCROW_PROGRAM_ID is not a valid Solana address.')
  }
}

function hexToBytes(hex: string): Uint8Array {
  if (hex.length % 2 !== 0) throw new Error('Invalid hex string')
  const bytes = new Uint8Array(hex.length / 2)
  for (let index = 0; index < bytes.length; index += 1) {
    bytes[index] = parseInt(hex.slice(index * 2, index * 2 + 2), 16)
  }
  return bytes
}

function concatBytes(...parts: Uint8Array[]): Uint8Array {
  const size = parts.reduce((total, part) => total + part.length, 0)
  const output = new Uint8Array(size)
  let offset = 0
  for (const part of parts) {
    output.set(part, offset)
    offset += part.length
  }
  return output
}

function u32(value: number): Uint8Array {
  const bytes = new Uint8Array(4)
  bytes[0] = value & 0xff
  bytes[1] = (value >>> 8) & 0xff
  bytes[2] = (value >>> 16) & 0xff
  bytes[3] = (value >>> 24) & 0xff
  return bytes
}

function u64(value: bigint): Uint8Array {
  if (value < 0n || value > 0xffffffffffffffffn) throw new Error('Value does not fit in u64.')
  const bytes = new Uint8Array(8)
  let remaining = value
  for (let index = 0; index < 8; index += 1) {
    bytes[index] = Number(remaining & 0xffn)
    remaining >>= 8n
  }
  return bytes
}

function i64(value: bigint): Uint8Array {
  const bytes = new Uint8Array(8)
  let remaining = value < 0n ? value + (1n << 64n) : value
  for (let index = 0; index < 8; index += 1) {
    bytes[index] = Number(remaining & 0xffn)
    remaining >>= 8n
  }
  return bytes
}

function encodeRecipients(recipients: EscrowChainRecipient[]): Uint8Array {
  const parts: Uint8Array[] = [u32(recipients.length)]
  for (const recipient of recipients) {
    parts.push(new PublicKey(recipient.walletAddress).toBytes())
    parts.push(u64(BigInt(recipient.amountAtomic)))
  }
  return concatBytes(...parts)
}

function instructionData(name: keyof typeof IX, ...args: Uint8Array[]): Uint8Array {
  return concatBytes(hexToBytes(IX[name]), ...args)
}

async function configAddress(): Promise<PublicKey> {
  const [address] = await PublicKey.findProgramAddress(
    [new TextEncoder().encode('config')],
    programId(),
  )
  return address
}

async function escrowAddress(depositor: PublicKey, escrowId: bigint): Promise<PublicKey> {
  const [address] = await PublicKey.findProgramAddress(
    [new TextEncoder().encode('escrow'), depositor.toBytes(), u64(escrowId)],
    programId(),
  )
  return address
}

async function vaultAddress(escrow: PublicKey): Promise<PublicKey> {
  const [address] = await PublicKey.findProgramAddress(
    [new TextEncoder().encode('vault'), escrow.toBytes()],
    programId(),
  )
  return address
}

async function associatedTokenAddress(owner: PublicKey, mint: PublicKey): Promise<PublicKey> {
  const [address] = await PublicKey.findProgramAddress(
    [owner.toBytes(), TOKEN_PROGRAM_ID.toBytes(), mint.toBytes()],
    ASSOCIATED_TOKEN_PROGRAM_ID,
  )
  return address
}

async function createAtaInstruction(
  payer: PublicKey,
  owner: PublicKey,
  mint: PublicKey,
): Promise<TransactionInstruction> {
  const address = await associatedTokenAddress(owner, mint)
  return new TransactionInstruction({
    programId: ASSOCIATED_TOKEN_PROGRAM_ID,
    keys: [
      { pubkey: payer, isSigner: true, isWritable: true },
      { pubkey: address, isSigner: false, isWritable: true },
      { pubkey: owner, isSigner: false, isWritable: false },
      { pubkey: mint, isSigner: false, isWritable: false },
      { pubkey: SystemProgram.programId, isSigner: false, isWritable: false },
      { pubkey: TOKEN_PROGRAM_ID, isSigner: false, isWritable: false },
    ],
    data: new Uint8Array([1]),
  })
}

async function ensureAta(
  connection: Connection,
  payer: PublicKey,
  owner: PublicKey,
  mint: PublicKey,
): Promise<{ address: PublicKey; instruction: TransactionInstruction | null }> {
  const address = await associatedTokenAddress(owner, mint)
  const existing = await connection.getAccountInfo(address, 'confirmed')
  return {
    address,
    instruction: existing ? null : await createAtaInstruction(payer, owner, mint),
  }
}

async function sendInstructions(
  wallet: WalletContextState,
  instructions: TransactionInstruction[],
): Promise<string> {
  if (!wallet.publicKey) throw new Error('Connect a wallet first.')
  if (instructions.length === 0) throw new Error('No transaction instructions to send.')

  const connection = new Connection(SOLANA_RPC_URL, 'confirmed')
  const { blockhash, lastValidBlockHeight } = await connection.getLatestBlockhash('confirmed')
  const message = new TransactionMessage({
    payerKey: wallet.publicKey,
    recentBlockhash: blockhash,
    instructions,
  }).compileToV0Message()
  const transaction = new VersionedTransaction(message)
  const signature = await wallet.sendTransaction(transaction, connection)
  await connection.confirmTransaction(
    { signature, blockhash, lastValidBlockHeight },
    'confirmed',
  )
  return String(signature)
}

function assertDepositor(wallet: WalletContextState, agreement: EscrowChainAgreement) {
  if (!wallet.publicKey) throw new Error('Connect the depositor wallet first.')
  if (wallet.publicKey.toBase58() !== agreement.depositor) {
    throw new Error('Connect the wallet that created this escrow.')
  }
}

function releaseAtSeconds(agreement: EscrowChainAgreement): bigint {
  const millis = Date.parse(agreement.releaseAt)
  if (!Number.isFinite(millis)) throw new Error('Escrow release time is invalid.')
  return BigInt(Math.floor(millis / 1000))
}

function commitmentBytes(agreement: EscrowChainAgreement): Uint8Array {
  const bytes = hexToBytes(agreement.agreementHash)
  if (bytes.length !== 32) throw new Error('Escrow agreement hash must be 32 bytes.')
  return bytes
}

function totalFromRecipients(agreement: EscrowChainAgreement): bigint {
  return agreement.recipients.reduce(
    (total, recipient) => total + BigInt(recipient.amountAtomic),
    0n,
  )
}

function assertCommitment(agreement: EscrowChainAgreement) {
  if (!agreement.recipients.length || agreement.recipients.length > ESCROW_MAX_RECIPIENTS) {
    throw new Error(`Escrow supports 1 to ${ESCROW_MAX_RECIPIENTS} recipients.`)
  }
  if (totalFromRecipients(agreement) !== BigInt(agreement.totalAmountAtomic)) {
    throw new Error('Recipient amounts do not equal the committed escrow total.')
  }
}

const TOKEN_PROGRAM_META = { pubkey: TOKEN_PROGRAM_ID, isSigner: false, isWritable: false }

export async function initializeEscrow({
  wallet,
  agreement,
  onStatus,
}: EscrowActionParams): Promise<string> {
  assertDepositor(wallet, agreement)
  assertCommitment(agreement)
  const depositor = wallet.publicKey!
  const escrowId = BigInt(agreement.escrowId)
  const escrow = await escrowAddress(depositor, escrowId)
  if (escrow.toBase58() !== agreement.escrowAddress) {
    throw new Error('Escrow address does not match the agreement.')
  }

  onStatus?.('Submitting escrow initialization...')
  const data = instructionData(
    'initializeEscrow',
    u64(escrowId),
    u64(BigInt(agreement.totalAmountAtomic)),
    i64(releaseAtSeconds(agreement)),
    commitmentBytes(agreement),
    encodeRecipients(agreement.recipients),
  )
  const instruction = new TransactionInstruction({
    programId: programId(),
    keys: [
      { pubkey: depositor, isSigner: true, isWritable: true },
      { pubkey: await configAddress(), isSigner: false, isWritable: false },
      { pubkey: escrow, isSigner: false, isWritable: true },
      { pubkey: new PublicKey(agreement.mint), isSigner: false, isWritable: false },
      { pubkey: await vaultAddress(escrow), isSigner: false, isWritable: true },
      TOKEN_PROGRAM_META,
      { pubkey: SystemProgram.programId, isSigner: false, isWritable: false },
    ],
    data,
  })

  return sendInstructions(wallet, [instruction])
}

export async function fundEscrow({
  wallet,
  agreement,
  onStatus,
}: EscrowActionParams): Promise<string> {
  assertDepositor(wallet, agreement)
  const depositor = wallet.publicKey!
  const mint = new PublicKey(agreement.mint)
  const escrow = new PublicKey(agreement.escrowAddress)
  const connection = new Connection(SOLANA_RPC_URL, 'confirmed')

  onStatus?.('Preparing your USDC token account...')
  const source = await ensureAta(connection, depositor, depositor, mint)
  const instructions: TransactionInstruction[] = []
  if (source.instruction) instructions.push(source.instruction)

  instructions.push(
    new TransactionInstruction({
      programId: programId(),
      keys: [
        { pubkey: depositor, isSigner: true, isWritable: true },
        { pubkey: escrow, isSigner: false, isWritable: true },
        { pubkey: new PublicKey(agreement.vaultAddress), isSigner: false, isWritable: true },
        { pubkey: source.address, isSigner: false, isWritable: true },
        { pubkey: mint, isSigner: false, isWritable: false },
        TOKEN_PROGRAM_META,
      ],
      data: instructionData('fundEscrow'),
    }),
  )

  onStatus?.('Funding the escrow vault...')
  return sendInstructions(wallet, instructions)
}

export async function lockEscrow({
  wallet,
  agreement,
  onStatus,
}: EscrowActionParams): Promise<string> {
  assertDepositor(wallet, agreement)
  const depositor = wallet.publicKey!
  const escrow = new PublicKey(agreement.escrowAddress)
  onStatus?.('Locking the recipient commitments...')
  return sendInstructions(wallet, [
    new TransactionInstruction({
      programId: programId(),
      keys: [
        { pubkey: depositor, isSigner: true, isWritable: false },
        { pubkey: escrow, isSigner: false, isWritable: true },
        { pubkey: new PublicKey(agreement.vaultAddress), isSigner: false, isWritable: false },
      ],
      data: instructionData('lockEscrow'),
    }),
  ])
}

export async function releaseEscrow({
  wallet,
  agreement,
  indexes,
  onStatus,
}: EscrowActionParams & { indexes: number[] }): Promise<string> {
  if (!wallet.publicKey) throw new Error('Connect a wallet to submit the release.')
  if (indexes.length < 1 || indexes.length > ESCROW_MAX_BATCH) {
    throw new Error(`Release between 1 and ${ESCROW_MAX_BATCH} recipients at a time.`)
  }
  const connection = new Connection(SOLANA_RPC_URL, 'confirmed')
  const mint = new PublicKey(agreement.mint)
  const escrow = new PublicKey(agreement.escrowAddress)
  const caller = wallet.publicKey

  const createInstructions: TransactionInstruction[] = []
  const destinations: PublicKey[] = []
  for (const index of indexes) {
    const recipient = agreement.recipients[index]
    if (!recipient) throw new Error(`Recipient ${index} is not part of this escrow.`)
    const owner = new PublicKey(recipient.walletAddress)
    const ata = await ensureAta(connection, caller, owner, mint)
    if (ata.instruction) createInstructions.push(ata.instruction)
    destinations.push(ata.address)
  }

  // Creating destination token accounts alongside four release transfers can
  // exceed Solana's transaction size limit. Create them first when needed.
  if (createInstructions.length > 0) {
    onStatus?.('Creating recipient token accounts...')
    await sendInstructions(wallet, createInstructions)
  }

  const releaseInstruction = new TransactionInstruction({
      programId: programId(),
      keys: [
        { pubkey: caller, isSigner: true, isWritable: false },
        { pubkey: escrow, isSigner: false, isWritable: true },
        { pubkey: new PublicKey(agreement.vaultAddress), isSigner: false, isWritable: true },
        { pubkey: mint, isSigner: false, isWritable: false },
        TOKEN_PROGRAM_META,
        ...destinations.map((destination) => ({
          pubkey: destination,
          isSigner: false,
          isWritable: true,
        })),
      ],
      data: instructionData(
        'releaseEscrow',
        u32(indexes.length),
        Uint8Array.from(indexes),
      ),
    })

  onStatus?.(`Releasing recipient${indexes.length === 1 ? '' : 's'} ${indexes.join(', ')}...`)
  return sendInstructions(wallet, [releaseInstruction])
}

export async function refundEscrow({
  wallet,
  agreement,
  onStatus,
}: EscrowActionParams): Promise<string> {
  assertDepositor(wallet, agreement)
  const depositor = wallet.publicKey!
  const mint = new PublicKey(agreement.mint)
  const escrow = new PublicKey(agreement.escrowAddress)
  const connection = new Connection(SOLANA_RPC_URL, 'confirmed')

  onStatus?.('Preparing your token account for the refund...')
  const destination = await ensureAta(connection, depositor, depositor, mint)
  const instructions: TransactionInstruction[] = []
  if (destination.instruction) instructions.push(destination.instruction)

  instructions.push(
    new TransactionInstruction({
      programId: programId(),
      keys: [
        { pubkey: depositor, isSigner: true, isWritable: true },
        { pubkey: escrow, isSigner: false, isWritable: true },
        { pubkey: new PublicKey(agreement.vaultAddress), isSigner: false, isWritable: true },
        { pubkey: destination.address, isSigner: false, isWritable: true },
        { pubkey: mint, isSigner: false, isWritable: false },
        TOKEN_PROGRAM_META,
      ],
      data: instructionData('refundEscrow'),
    }),
  )

  onStatus?.('Returning the escrow balance to your wallet...')
  return sendInstructions(wallet, instructions)
}

export async function cancelEscrow({
  wallet,
  agreement,
  onStatus,
}: EscrowActionParams): Promise<string> {
  assertDepositor(wallet, agreement)
  const depositor = wallet.publicKey!
  onStatus?.('Cancelling the escrow...')
  return sendInstructions(wallet, [
    new TransactionInstruction({
      programId: programId(),
      keys: [
        { pubkey: depositor, isSigner: true, isWritable: false },
        { pubkey: new PublicKey(agreement.escrowAddress), isSigner: false, isWritable: true },
      ],
      data: instructionData('cancelEscrow'),
    }),
  ])
}

export function nextReleaseBatch(bitmap: bigint, recipientCount: number, size = ESCROW_MAX_BATCH): number[] {
  const indexes: number[] = []
  for (let index = 0; index < recipientCount && indexes.length < size; index += 1) {
    if ((bitmap & (1n << BigInt(index))) === 0n) indexes.push(index)
  }
  return indexes
}

export function isRecipientReleased(bitmap: bigint, index: number): boolean {
  return (bitmap & (1n << BigInt(index))) !== 0n
}
