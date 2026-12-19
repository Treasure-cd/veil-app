import { PublicKey } from '@solana/web3.js'

const textEncoder = new TextEncoder()
const textDecoder = new TextDecoder()

export async function sha256Bytes(input: string | Uint8Array): Promise<Uint8Array> {
  const bytes = typeof input === 'string' ? textEncoder.encode(input) : input
  const copy = new Uint8Array(bytes.byteLength)
  copy.set(bytes)
  const digest = await globalThis.crypto.subtle.digest('SHA-256', copy)
  return new Uint8Array(digest)
}

export async function anchorInstructionDiscriminator(name: string): Promise<Uint8Array> {
  const hash = await sha256Bytes(`global:${name}`)
  return hash.slice(0, 8)
}

export async function anchorAccountDiscriminator(accountName: string): Promise<Uint8Array> {
  const hash = await sha256Bytes(`account:${accountName}`)
  return hash.slice(0, 8)
}

export async function hashIdentifier(raw: string): Promise<Uint8Array> {
  return sha256Bytes(raw.trim())
}

export function encodeU8(value: number): Uint8Array {
  if (!Number.isInteger(value) || value < 0 || value > 255) {
    throw new RangeError(`u8 out of range: ${value}`)
  }
  return new Uint8Array([value])
}

export function encodeU32LE(value: number): Uint8Array {
  if (!Number.isInteger(value) || value < 0 || value > 0xffff_ffff) {
    throw new RangeError(`u32 out of range: ${value}`)
  }
  const buf = new Uint8Array(4)
  new DataView(buf.buffer).setUint32(0, value, true)
  return buf
}

export function encodeU64LE(value: bigint): Uint8Array {
  if (value < 0n || value > 0xffff_ffff_ffff_ffffn) {
    throw new RangeError(`u64 out of range: ${value}`)
  }
  const buf = new Uint8Array(8)
  new DataView(buf.buffer).setBigUint64(0, value, true)
  return buf
}

export function encodeBorshString(value: string): Uint8Array {
  const utf8 = textEncoder.encode(value)
  return concatBytes(encodeU32LE(utf8.length), utf8)
}

export function encodePubkeyVec(keys: PublicKey[]): Uint8Array {
  const parts: Uint8Array[] = [encodeU32LE(keys.length)]
  for (const key of keys) {
    parts.push(key.toBytes())
  }
  return concatBytes(...parts)
}

export function concatBytes(...chunks: Uint8Array[]): Uint8Array {
  const total = chunks.reduce((sum, chunk) => sum + chunk.length, 0)
  const out = new Uint8Array(total)
  let offset = 0
  for (const chunk of chunks) {
    out.set(chunk, offset)
    offset += chunk.length
  }
  return out
}

export function bytesEqual(a: Uint8Array, b: Uint8Array): boolean {
  if (a.length !== b.length) return false
  for (let i = 0; i < a.length; i += 1) {
    if (a[i] !== b[i]) return false
  }
  return true
}

export class BorshReader {
  private readonly bytes: Uint8Array
  private readonly view: DataView
  private offset = 0

  constructor(data: Uint8Array) {
    this.bytes = data
    this.view = new DataView(data.buffer, data.byteOffset, data.byteLength)
  }

  get remaining(): number {
    return this.bytes.length - this.offset
  }

  readBytes(length: number): Uint8Array {
    if (this.offset + length > this.bytes.length) {
      throw new RangeError(`Unexpected EOF reading ${length} bytes at offset ${this.offset}`)
    }
    const slice = this.bytes.slice(this.offset, this.offset + length)
    this.offset += length
    return slice
  }

  readU8(): number {
    if (this.offset + 1 > this.bytes.length) {
      throw new RangeError(`Unexpected EOF reading u8 at offset ${this.offset}`)
    }
    const value = this.view.getUint8(this.offset)
    this.offset += 1
    return value
  }

  readBool(): boolean {
    const value = this.readU8()
    if (value !== 0 && value !== 1) {
      throw new Error(`Invalid boolean byte: ${value}`)
    }
    return value === 1
  }

  readU32(): number {
    if (this.offset + 4 > this.bytes.length) {
      throw new RangeError(`Unexpected EOF reading u32 at offset ${this.offset}`)
    }
    const value = this.view.getUint32(this.offset, true)
    this.offset += 4
    return value
  }

  readU64(): bigint {
    if (this.offset + 8 > this.bytes.length) {
      throw new RangeError(`Unexpected EOF reading u64 at offset ${this.offset}`)
    }
    const value = this.view.getBigUint64(this.offset, true)
    this.offset += 8
    return value
  }

  readI64(): bigint {
    if (this.offset + 8 > this.bytes.length) {
      throw new RangeError(`Unexpected EOF reading i64 at offset ${this.offset}`)
    }
    const value = this.view.getBigInt64(this.offset, true)
    this.offset += 8
    return value
  }

  readPubkey(): PublicKey {
    return new PublicKey(this.readBytes(32))
  }

  readString(): string {
    const length = this.readU32()
    return textDecoder.decode(this.readBytes(length))
  }

  readPubkeyVec(): PublicKey[] {
    const count = this.readU32()
    const keys: PublicKey[] = []
    for (let i = 0; i < count; i += 1) {
      keys.push(this.readPubkey())
    }
    return keys
  }
}

export function bytesToHex(bytes: Uint8Array): string {
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('')
}
