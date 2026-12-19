import {
  type Connection,
  PublicKey,
  SystemProgram,
  TransactionInstruction,
} from '@solana/web3.js'
import { ADMIN_TREASURY_PROGRAM_ID } from './config'

const textEncoder = new TextEncoder()
const textDecoder = new TextDecoder()

const TREASURY_SEED = textEncoder.encode('treasury')
const VAULT_SEED = textEncoder.encode('vault')
const PROPOSAL_SEED = textEncoder.encode('proposal')

export const NATIVE_SOL_MINT_KEY = SystemProgram.programId

export type MultisigProposalKind = 'withdrawal' | 'refund'

export interface MultisigTreasury {
  address: PublicKey
  vaultAddress: PublicKey
  label: string
  admins: PublicKey[]
  threshold: number
  proposalCount: bigint
}

export interface MultisigProposal {
  address: PublicKey
  treasury: PublicKey
  proposalId: bigint
  kind: MultisigProposalKind
  referenceIdHex: string
  proposer: PublicKey
  destination: PublicKey
  mint: PublicKey
  amount: bigint
  memo: string
  approvals: PublicKey[]
  executed: boolean
  cancelled: boolean
}

async function sha256(input: string | Uint8Array): Promise<Uint8Array> {
  const raw = typeof input === 'string' ? textEncoder.encode(input) : input
  const copy = new Uint8Array(raw.byteLength)
  copy.set(raw)
  return new Uint8Array(await globalThis.crypto.subtle.digest('SHA-256', copy))
}

async function ixDisc(name: string): Promise<Uint8Array> {
  return (await sha256(`global:${name}`)).slice(0, 8)
}

async function acctDisc(name: string): Promise<Uint8Array> {
  return (await sha256(`account:${name}`)).slice(0, 8)
}

function concat(...parts: Uint8Array[]): Uint8Array {
  const out = new Uint8Array(parts.reduce((s, p) => s + p.length, 0))
  let offset = 0
  for (const p of parts) {
    out.set(p, offset)
    offset += p.length
  }
  return out
}

function u32le(n: number): Uint8Array {
  const b = new Uint8Array(4)
  new DataView(b.buffer).setUint32(0, n, true)
  return b
}

function u64le(n: bigint): Uint8Array {
  const b = new Uint8Array(8)
  new DataView(b.buffer).setBigUint64(0, n, true)
  return b
}

function encodeString(s: string): Uint8Array {
  const utf8 = textEncoder.encode(s)
  return concat(u32le(utf8.length), utf8)
}

function bytesEqual(a: Uint8Array, b: Uint8Array): boolean {
  return a.length === b.length && a.every((v, i) => v === b[i])
}

function toHex(bytes: Uint8Array): string {
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('')
}

class Reader {
  private readonly view: DataView
  private offset = 0
  private readonly bytes: Uint8Array

  constructor(bytes: Uint8Array) {
    this.bytes = bytes
    this.view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength)
  }

  bytesN(n: number): Uint8Array {
    const out = this.bytes.slice(this.offset, this.offset + n)
    this.offset += n
    return out
  }
  u8(): number {
    const v = this.view.getUint8(this.offset)
    this.offset += 1
    return v
  }
  bool(): boolean {
    return this.u8() === 1
  }
  u32(): number {
    const v = this.view.getUint32(this.offset, true)
    this.offset += 4
    return v
  }
  u64(): bigint {
    const v = this.view.getBigUint64(this.offset, true)
    this.offset += 8
    return v
  }
  i64(): bigint {
    const v = this.view.getBigInt64(this.offset, true)
    this.offset += 8
    return v
  }
  pubkey(): PublicKey {
    return new PublicKey(this.bytesN(32))
  }
  string(): string {
    return textDecoder.decode(this.bytesN(this.u32()))
  }
  pubkeyVec(): PublicKey[] {
    const len = this.u32()
    return Array.from({ length: len }, () => this.pubkey())
  }
}

function requireProgramId(programId: PublicKey | null = ADMIN_TREASURY_PROGRAM_ID): PublicKey {
  if (!programId) throw new Error('Admin on-chain multisig program is not configured.')
  return programId
}

export async function deriveAdminTreasuryPdas(
  identifier: string,
  programId: PublicKey = requireProgramId(),
): Promise<{ treasuryPda: PublicKey; vaultPda: PublicKey }> {
  const idBytes = await sha256(identifier.trim())
  const [treasuryPda] = await PublicKey.findProgramAddress([TREASURY_SEED, idBytes], programId)
  const [vaultPda] = await PublicKey.findProgramAddress([VAULT_SEED, treasuryPda.toBytes()], programId)
  return { treasuryPda, vaultPda }
}

export async function deriveAdminProposalPda(
  treasuryPda: PublicKey,
  proposalId: bigint,
  programId: PublicKey = requireProgramId(),
): Promise<PublicKey> {
  const [pda] = await PublicKey.findProgramAddress(
    [PROPOSAL_SEED, treasuryPda.toBytes(), u64le(proposalId)],
    programId,
  )
  return pda
}

export async function fetchAdminTreasury(
  connection: Connection,
  identifier: string,
): Promise<MultisigTreasury | null> {
  const programId = requireProgramId()
  const { treasuryPda, vaultPda } = await deriveAdminTreasuryPdas(identifier, programId)
  const info = await connection.getAccountInfo(treasuryPda, 'confirmed')
  if (!info || !info.owner.equals(programId)) return null

  const r = new Reader(new Uint8Array(info.data))
  if (!bytesEqual(r.bytesN(8), await acctDisc('Treasury'))) return null
  r.bytesN(32) // treasury_id
  r.pubkey() // creator
  const label = r.string()
  const admins = r.pubkeyVec()
  const threshold = r.u8()
  const proposalCount = r.u64()
  return { address: treasuryPda, vaultAddress: vaultPda, label, admins, threshold, proposalCount }
}

export async function fetchAdminProposals(
  connection: Connection,
  treasury: MultisigTreasury,
): Promise<MultisigProposal[]> {
  const programId = requireProgramId()
  const total = Number(treasury.proposalCount)
  if (total === 0) return []
  const pdas = await Promise.all(
    Array.from({ length: total }, (_, i) => deriveAdminProposalPda(treasury.address, BigInt(i), programId)),
  )
  const infos = await connection.getMultipleAccountsInfo(pdas, 'confirmed')
  const expected = await acctDisc('WithdrawalProposal')
  const rows: MultisigProposal[] = []
  for (let i = 0; i < infos.length; i += 1) {
    const info = infos[i]
    if (!info || !info.owner.equals(programId)) continue
    const r = new Reader(new Uint8Array(info.data))
    if (!bytesEqual(r.bytesN(8), expected)) continue
    const treasuryKey = r.pubkey()
    const proposalId = r.u64()
    const kind: MultisigProposalKind = r.u8() === 1 ? 'refund' : 'withdrawal'
    const referenceIdHex = toHex(r.bytesN(32))
    const proposer = r.pubkey()
    const destination = r.pubkey()
    const mint = r.pubkey()
    const amount = r.u64()
    const memo = r.string()
    const approvals = r.pubkeyVec()
    const executed = r.bool()
    const cancelled = r.bool()
    r.i64()
    r.i64()
    rows.push({
      address: pdas[i],
      treasury: treasuryKey,
      proposalId,
      kind,
      referenceIdHex,
      proposer,
      destination,
      mint,
      amount,
      memo,
      approvals,
      executed,
      cancelled,
    })
  }
  return rows.reverse()
}

export async function buildAdminProposeInstruction(params: {
  kind: MultisigProposalKind
  proposer: PublicKey
  treasuryPda: PublicKey
  nextProposalId: bigint
  destination: PublicKey
  amountLamports: bigint
  referenceId?: string
  memo: string
}): Promise<TransactionInstruction> {
  const programId = requireProgramId()
  const proposalPda = await deriveAdminProposalPda(params.treasuryPda, params.nextProposalId, programId)
  const data =
    params.kind === 'refund'
      ? concat(
          await ixDisc('propose_refund'),
          params.destination.toBytes(),
          NATIVE_SOL_MINT_KEY.toBytes(),
          u64le(params.amountLamports),
          await sha256((params.referenceId ?? '').trim()),
          encodeString(params.memo.trim()),
        )
      : concat(
          await ixDisc('propose_withdrawal'),
          params.destination.toBytes(),
          NATIVE_SOL_MINT_KEY.toBytes(),
          u64le(params.amountLamports),
          encodeString(params.memo.trim()),
        )

  return new TransactionInstruction({
    programId,
    keys: [
      { pubkey: params.proposer, isSigner: true, isWritable: true },
      { pubkey: params.treasuryPda, isSigner: false, isWritable: true },
      { pubkey: proposalPda, isSigner: false, isWritable: true },
      { pubkey: SystemProgram.programId, isSigner: false, isWritable: false },
    ],
    data,
  })
}

export async function buildAdminApproveInstruction(params: {
  admin: PublicKey
  treasuryPda: PublicKey
  proposalPda: PublicKey
}): Promise<TransactionInstruction> {
  const programId = requireProgramId()
  return new TransactionInstruction({
    programId,
    keys: [
      { pubkey: params.admin, isSigner: true, isWritable: false },
      { pubkey: params.treasuryPda, isSigner: false, isWritable: false },
      { pubkey: params.proposalPda, isSigner: false, isWritable: true },
    ],
    data: await ixDisc('approve_withdrawal'),
  })
}

export async function buildAdminExecuteSolInstruction(params: {
  executor: PublicKey
  treasuryPda: PublicKey
  vaultPda: PublicKey
  proposalPda: PublicKey
  destination: PublicKey
}): Promise<TransactionInstruction> {
  const programId = requireProgramId()
  return new TransactionInstruction({
    programId,
    keys: [
      { pubkey: params.executor, isSigner: true, isWritable: false },
      { pubkey: params.treasuryPda, isSigner: false, isWritable: false },
      { pubkey: params.vaultPda, isSigner: false, isWritable: true },
      { pubkey: params.proposalPda, isSigner: false, isWritable: true },
      { pubkey: params.destination, isSigner: false, isWritable: true },
      { pubkey: SystemProgram.programId, isSigner: false, isWritable: false },
    ],
    data: await ixDisc('execute_sol_withdrawal'),
  })
}

export async function buildAdminCancelInstruction(params: {
  admin: PublicKey
  treasuryPda: PublicKey
  proposalPda: PublicKey
}): Promise<TransactionInstruction> {
  const programId = requireProgramId()
  return new TransactionInstruction({
    programId,
    keys: [
      { pubkey: params.admin, isSigner: true, isWritable: false },
      { pubkey: params.treasuryPda, isSigner: false, isWritable: false },
      { pubkey: params.proposalPda, isSigner: false, isWritable: true },
    ],
    data: await ixDisc('cancel_withdrawal'),
  })
}
