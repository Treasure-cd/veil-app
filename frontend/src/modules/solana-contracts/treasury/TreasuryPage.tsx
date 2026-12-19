import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { useConnection, useWallet } from '@solana/wallet-adapter-react'
import { useWalletModal } from '@solana/wallet-adapter-react-ui'
import {
  PublicKey,
  TransactionMessage,
  VersionedTransaction,
  type TransactionInstruction,
} from '@solana/web3.js'
import {
  ArrowSquareOut,
  CheckCircle,
  Copy,
  Plus,
  ShieldCheck,
  Vault,
  Wallet,
  XCircle,
} from '@phosphor-icons/react'
import { Button } from '../../../components/ui/Button'
import {
  IS_DEVNET,
  NETWORK_LABEL,
  NETWORK,
  USDC_MINT,
  solanaExplorerTxUrl,
} from '../../../lib/network'
import { listSites, type SiteSummary } from '../../../services/sites'
import { CONTRACTS_CONFIG, isOnChainTreasuryEnabled } from '../config'
import { TestnetBanner } from '../TestnetBanner'
import { deriveAssociatedTokenAddress } from '../checkout/client'
import {
  NATIVE_SOL_PROPOSAL_MINT,
  buildApproveWithdrawalInstruction,
  buildCancelWithdrawalInstruction,
  buildCreateTreasuryInstruction,
  buildDepositSolInstruction,
  buildDepositSplInstructions,
  buildExecuteSolWithdrawalInstruction,
  buildExecuteSplWithdrawalInstructions,
  buildProposeRefundInstruction,
  buildProposeWithdrawalInstruction,
  fetchProposalsForTreasury,
  fetchTreasuryByIdentifier,
  type OnChainTreasury,
  type OnChainWithdrawalProposal,
  type ProposalKind,
} from './client'
import {
  getMyPrivyExecWallet,
  provisionPrivyExecWallet,
  signAndSendWithPrivyExecWallet,
  usePrivyMultisigStatus,
  type PrivyExecWalletInfo,
} from './privyExecClient'

const TOKEN_PROGRAM_ID = new PublicKey('TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA')
const TOKEN_2022_PROGRAM_ID = new PublicKey('TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb')
const USDC_DECIMALS = 6

function explorerAccountUrl(address: string): string {
  const cluster = IS_DEVNET ? '?cluster=devnet' : ''
  return `https://explorer.solana.com/address/${encodeURIComponent(address)}${cluster}`
}

function shortKey(key: PublicKey | string): string {
  const str = typeof key === 'string' ? key : key.toBase58()
  return `${str.slice(0, 6)}…${str.slice(-6)}`
}

function parseDecimalToAtomic(raw: string, decimals: number): bigint {
  const cleaned = raw.trim()
  if (!/^\d+(\.\d+)?$/.test(cleaned)) {
    throw new Error('Enter a valid positive amount.')
  }
  const [whole, frac = ''] = cleaned.split('.')
  if (frac.length > decimals) {
    throw new Error(`Amount supports at most ${decimals} decimal places.`)
  }
  const padded = frac.padEnd(decimals, '0')
  const atomic = BigInt(`${whole}${padded}`)
  if (atomic <= 0n) {
    throw new Error('Amount must be greater than zero.')
  }
  return atomic
}

function formatAtomic(amount: bigint, decimals: number): string {
  const scale = 10n ** BigInt(decimals)
  const whole = amount / scale
  const frac = (amount % scale).toString().padStart(decimals, '0').replace(/0+$/, '')
  return frac ? `${whole}.${frac}` : whole.toString()
}

export default function TreasuryPage() {
  const { connection } = useConnection()
  const { publicKey, sendTransaction } = useWallet()
  const { setVisible: setWalletModalVisible } = useWalletModal()

  const enabled = isOnChainTreasuryEnabled()
  const [sites, setSites] = useState<SiteSummary[]>([])
  const [identifier, setIdentifier] = useState('campus-treasury-demo')
  const [treasury, setTreasury] = useState<OnChainTreasury | null>(null)
  const [proposals, setProposals] = useState<OnChainWithdrawalProposal[]>([])
  const [vaultSolLamports, setVaultSolLamports] = useState<bigint>(0n)
  const [vaultUsdcAtomic, setVaultUsdcAtomic] = useState<bigint>(0n)

  const [label, setLabel] = useState('')
  const [adminsInput, setAdminsInput] = useState('')
  const [threshold, setThreshold] = useState(2)

  const [depositAsset, setDepositAsset] = useState<'SOL' | 'USDC'>('SOL')
  const [depositAmount, setDepositAmount] = useState('0.05')

  const [proposalKind, setProposalKind] = useState<ProposalKind>('withdrawal')
  const [proposalAsset, setProposalAsset] = useState<'SOL' | 'USDC'>('SOL')
  const [proposalDestination, setProposalDestination] = useState('')
  const [proposalAmount, setProposalAmount] = useState('0.01')
  const [proposalReferenceId, setProposalReferenceId] = useState('')
  const [proposalMemo, setProposalMemo] = useState('')

  const [loading, setLoading] = useState(false)
  const [busyAction, setBusyAction] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<{ text: string; signature?: string } | null>(null)
  const [copiedVault, setCopiedVault] = useState(false)

  // Optional Privy embedded wallet for non-wallet Site Execs
  const { loaded: privyStatusLoaded, enabled: privyEnabled } = usePrivyMultisigStatus()
  const [privyWallet, setPrivyWallet] = useState<PrivyExecWalletInfo | null>(null)
  const [privyProvisioning, setPrivyProvisioning] = useState(false)
  const [signerMode, setSignerMode] = useState<'browser' | 'privy'>('browser')
  const [copiedPrivyAddr, setCopiedPrivyAddr] = useState(false)

  const privyPublicKey = useMemo(
    () => (privyEnabled && privyWallet ? new PublicKey(privyWallet.address) : null),
    [privyEnabled, privyWallet],
  )
  const usingPrivySigner = Boolean(
    privyEnabled && privyPublicKey && (signerMode === 'privy' || !publicKey),
  )
  const activeSignerKey = usingPrivySigner ? privyPublicKey : publicKey
  const walletRequiredGate = privyStatusLoaded && !privyEnabled && !publicKey

  useEffect(() => {
    if (!privyEnabled) {
      setPrivyWallet(null)
      setSignerMode('browser')
      return
    }
    let active = true
    void getMyPrivyExecWallet()
      .then((existing) => {
        if (!active) return
        if (existing) {
          setPrivyWallet(existing)
          if (!publicKey) setSignerMode('privy')
        }
      })
      .catch(() => undefined)
    return () => {
      active = false
    }
  }, [privyEnabled, publicKey])

  useEffect(() => {
    void listSites()
      .then((rows) => {
        setSites(rows)
        if (rows.length > 0) {
          setIdentifier((current) =>
            current === 'campus-treasury-demo' ? rows[0].slug : current,
          )
          setLabel((current) => current || `${rows[0].name} Treasury`)
        }
      })
      .catch(() => undefined)
  }, [])

  useEffect(() => {
    if (activeSignerKey && !adminsInput.trim()) {
      setAdminsInput(activeSignerKey.toBase58())
      setThreshold(1)
    }
  }, [activeSignerKey, adminsInput])

  const loadTreasury = useCallback(
    async (slugToLoad: string) => {
      if (!enabled || !slugToLoad.trim()) return
      setLoading(true)
      setError(null)
      try {
        const found = await fetchTreasuryByIdentifier(connection, slugToLoad)
        setTreasury(found)
        if (!found) {
          setProposals([])
          setVaultSolLamports(0n)
          setVaultUsdcAtomic(0n)
          return
        }
        const [lamports, fetchedProposals] = await Promise.all([
          connection.getBalance(found.vaultAddress, 'confirmed'),
          fetchProposalsForTreasury(connection, found),
        ])
        setVaultSolLamports(BigInt(lamports))
        setProposals(fetchedProposals)

        try {
          const usdcMint = new PublicKey(USDC_MINT)
          const usdcAccounts = await connection.getParsedTokenAccountsByOwner(
            found.vaultAddress,
            { mint: usdcMint },
            'confirmed',
          )
          const totalUsdc = usdcAccounts.value.reduce(
            (sum, item) => sum + BigInt(item.account.data.parsed.info.tokenAmount.amount as string),
            0n,
          )
          setVaultUsdcAtomic(totalUsdc)
        } catch {
          setVaultUsdcAtomic(0n)
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Failed to load on-chain treasury.')
      } finally {
        setLoading(false)
      }
    },
    [connection, enabled],
  )

  useEffect(() => {
    void loadTreasury(identifier)
  }, [identifier, loadTreasury])

  const isConnectedAdmin = useMemo(() => {
    if (!activeSignerKey || !treasury) return false
    return treasury.admins.some((admin) => admin.equals(activeSignerKey))
  }, [activeSignerKey, treasury])

  async function handleProvisionPrivyWallet() {
    setPrivyProvisioning(true)
    setError(null)
    setNotice(null)
    try {
      const wallet = await provisionPrivyExecWallet()
      setPrivyWallet(wallet)
      setSignerMode('privy')
      setNotice({
        text: `Privy embedded exec wallet ready (${shortKey(wallet.address)}). Add this address as a treasury admin to co-sign without a browser wallet.`,
      })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not activate Privy embedded wallet.')
    } finally {
      setPrivyProvisioning(false)
    }
  }

  async function submitInstructions(
    actionLabel: string,
    instructions: TransactionInstruction[],
  ): Promise<string> {
    if (!activeSignerKey) {
      throw new Error(
        privyEnabled
          ? 'Connect a Solana wallet or activate your Privy embedded exec wallet first.'
          : 'Connect a Solana wallet first.',
      )
    }
    setBusyAction(actionLabel)
    setError(null)
    setNotice(null)
    try {
      const blockhash = await connection.getLatestBlockhash('confirmed')
      const message = new TransactionMessage({
        payerKey: activeSignerKey,
        recentBlockhash: blockhash.blockhash,
        instructions,
      }).compileToV0Message()
      const tx = new VersionedTransaction(message)

      const sim = await connection.simulateTransaction(tx, { commitment: 'confirmed' })
      if (sim.value.err) {
        const logs = sim.value.logs?.slice(-8).join('\n')
        throw new Error(
          `Simulation failed: ${JSON.stringify(sim.value.err)}${logs ? `\n${logs}` : ''}`,
        )
      }

      let signature: string
      if (usingPrivySigner) {
        const res = await signAndSendWithPrivyExecWallet(tx)
        signature = res.signature
      } else {
        signature = await sendTransaction(tx, connection)
      }
      const confirmation = await connection.confirmTransaction(
        { signature, ...blockhash },
        'confirmed',
      )
      if (confirmation.value.err) {
        throw new Error('Transaction failed on-chain.')
      }
      return signature
    } finally {
      setBusyAction(null)
    }
  }

  async function resolveTokenProgramId(mint: PublicKey): Promise<PublicKey> {
    const info = await connection.getAccountInfo(mint, 'confirmed')
    if (!info) throw new Error(`Mint ${mint.toBase58()} was not found on ${NETWORK_LABEL[NETWORK]}.`)
    if (info.owner.equals(TOKEN_2022_PROGRAM_ID)) return TOKEN_2022_PROGRAM_ID
    if (info.owner.equals(TOKEN_PROGRAM_ID)) return TOKEN_PROGRAM_ID
    throw new Error('Unsupported token program for mint.')
  }

  async function handleCreateTreasury(event: FormEvent) {
    event.preventDefault()
    if (!activeSignerKey) {
      setError(
        privyEnabled
          ? 'Connect a Solana wallet or activate your Privy embedded exec wallet first.'
          : 'Connect a Solana wallet first.',
      )
      return
    }
    try {
      const lines = adminsInput
        .split(/[\n,]+/)
        .map((line) => line.trim())
        .filter(Boolean)
      const admins = Array.from(new Set(lines)).map((addr) => new PublicKey(addr))
      if (admins.length === 0 || admins.length > 10) {
        throw new Error('Provide between 1 and 10 unique admin wallet addresses.')
      }
      if (threshold < 1 || threshold > admins.length) {
        throw new Error(`Approval threshold must be between 1 and ${admins.length}.`)
      }
      const { instruction } = await buildCreateTreasuryInstruction({
        identifier,
        label: label.trim() || identifier,
        creator: activeSignerKey,
        admins,
        threshold,
      })
      const sig = await submitInstructions('Creating treasury…', [instruction])
      setNotice({ text: 'Multi-admin treasury created on Solana.', signature: sig })
      await loadTreasury(identifier)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not create treasury.')
    }
  }

  async function handleDeposit(event: FormEvent) {
    event.preventDefault()
    if (!activeSignerKey || !treasury) return
    try {
      let instructions: TransactionInstruction[]
      if (depositAsset === 'SOL') {
        const lamports = parseDecimalToAtomic(depositAmount, 9)
        const ix = await buildDepositSolInstruction({
          depositor: activeSignerKey,
          treasuryPda: treasury.address,
          amountLamports: lamports,
        })
        instructions = [ix]
      } else {
        const mint = new PublicKey(USDC_MINT)
        const tokenProgramId = await resolveTokenProgramId(mint)
        const amount = parseDecimalToAtomic(depositAmount, USDC_DECIMALS)
        const depositorAta = await deriveAssociatedTokenAddress(activeSignerKey, mint, tokenProgramId)
        const built = await buildDepositSplInstructions({
          depositor: activeSignerKey,
          treasuryPda: treasury.address,
          mint,
          depositorTokenAccount: depositorAta,
          tokenProgramId,
          amount,
          connection,
        })
        instructions = built.instructions
      }
      const sig = await submitInstructions('Depositing funds…', instructions)
      setNotice({ text: `Deposited ${depositAmount} ${depositAsset} into treasury vault.`, signature: sig })
      await loadTreasury(identifier)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Deposit failed.')
    }
  }

  async function handlePropose(event: FormEvent) {
    event.preventDefault()
    if (!activeSignerKey || !treasury) return
    try {
      const destination = new PublicKey(proposalDestination.trim())
      const mint =
        proposalAsset === 'SOL' ? NATIVE_SOL_PROPOSAL_MINT : new PublicKey(USDC_MINT)
      const decimals = proposalAsset === 'SOL' ? 9 : USDC_DECIMALS
      const amount = parseDecimalToAtomic(proposalAmount, decimals)
      const { instruction } =
        proposalKind === 'refund'
          ? await buildProposeRefundInstruction({
              proposer: activeSignerKey,
              treasuryPda: treasury.address,
              nextProposalId: treasury.proposalCount,
              destination,
              mint,
              amount,
              referenceId: proposalReferenceId.trim(),
              memo: proposalMemo.trim() || 'Multisig refund disbursement',
            })
          : await buildProposeWithdrawalInstruction({
              proposer: activeSignerKey,
              treasuryPda: treasury.address,
              nextProposalId: treasury.proposalCount,
              destination,
              mint,
              amount,
              memo: proposalMemo.trim() || 'Treasury withdrawal',
            })
      const sig = await submitInstructions(
        proposalKind === 'refund' ? 'Submitting refund proposal…' : 'Submitting withdrawal proposal…',
        [instruction],
      )
      setNotice({
        text: `${proposalKind === 'refund' ? 'Refund' : 'Withdrawal'} proposal created (your approval is counted).`,
        signature: sig,
      })
      setProposalMemo('')
      setProposalReferenceId('')
      await loadTreasury(identifier)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not create withdrawal proposal.')
    }
  }

  async function handleApprove(proposal: OnChainWithdrawalProposal) {
    if (!activeSignerKey || !treasury) return
    try {
      const ix = await buildApproveWithdrawalInstruction({
        admin: activeSignerKey,
        treasuryPda: treasury.address,
        proposalPda: proposal.address,
      })
      const sig = await submitInstructions('Recording approval…', [ix])
      setNotice({ text: `Approved proposal #${proposal.proposalId.toString()}.`, signature: sig })
      await loadTreasury(identifier)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Approval failed.')
    }
  }

  async function handleExecute(proposal: OnChainWithdrawalProposal) {
    if (!activeSignerKey || !treasury) return
    try {
      let instructions: TransactionInstruction[]
      if (proposal.mint.equals(NATIVE_SOL_PROPOSAL_MINT)) {
        instructions = [
          await buildExecuteSolWithdrawalInstruction({
            executor: activeSignerKey,
            treasuryPda: treasury.address,
            proposalPda: proposal.address,
            destination: proposal.destination,
          }),
        ]
      } else {
        const tokenProgramId = await resolveTokenProgramId(proposal.mint)
        instructions = await buildExecuteSplWithdrawalInstructions({
          executor: activeSignerKey,
          treasuryPda: treasury.address,
          proposalPda: proposal.address,
          destination: proposal.destination,
          mint: proposal.mint,
          tokenProgramId,
          connection,
        })
      }
      const sig = await submitInstructions('Executing disbursement…', instructions)
      setNotice({ text: `Executed proposal #${proposal.proposalId.toString()}.`, signature: sig })
      await loadTreasury(identifier)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Execution failed.')
    }
  }

  async function handleCancel(proposal: OnChainWithdrawalProposal) {
    if (!activeSignerKey || !treasury) return
    try {
      const ix = await buildCancelWithdrawalInstruction({
        admin: activeSignerKey,
        treasuryPda: treasury.address,
        proposalPda: proposal.address,
      })
      const sig = await submitInstructions('Cancelling proposal…', [ix])
      setNotice({ text: `Cancelled proposal #${proposal.proposalId.toString()}.`, signature: sig })
      await loadTreasury(identifier)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Cancellation failed.')
    }
  }

  if (!enabled) {
    return (
      <div className="rounded-panel border border-primary/10 bg-surface p-8 text-center">
        <p className="text-sm text-foreground/70">
          The on-chain Treasury module is currently unplugged. Set{' '}
          <code className="font-mono">VITE_VEIL_TREASURY_PROGRAM_ID</code> to enable it.
        </p>
      </div>
    )
  }

  return (
    <div className="space-y-8">
      <TestnetBanner
        surface="Departmental Treasury & Admin Multisig (Refunds & Withdrawals)"
        programId={CONTRACTS_CONFIG.treasuryProgramId?.toBase58()}
      />

      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="inline-flex items-center gap-2 rounded-pill bg-primary/10 px-3 py-1 text-xs font-semibold text-primary">
            <Vault size={14} weight="fill" />
            Solana Program Module · {NETWORK_LABEL[NETWORK]}
          </div>
          <h1 className="mt-2 text-3xl font-semibold tracking-tight text-primary">
            Departmental Treasury &amp; Multisig
          </h1>
          <p className="mt-1.5 max-w-2xl text-sm leading-relaxed text-foreground/65">
            Hold campus dues or team funds in a program-owned Solana vault PDA where both
            withdrawals and payer refunds require M-of-N admin multisig approvals on-chain.
          </p>
        </div>
        {CONTRACTS_CONFIG.treasuryProgramId && (
          <a
            href={explorerAccountUrl(CONTRACTS_CONFIG.treasuryProgramId.toBase58())}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1.5 rounded-card border border-primary/15 bg-surface px-3 py-2 text-xs font-medium text-foreground/80 hover:border-primary/35"
          >
            Program {shortKey(CONTRACTS_CONFIG.treasuryProgramId)}
            <ArrowSquareOut size={14} />
          </a>
        )}
      </header>

      {error && (
        <div
          role="alert"
          className="rounded-card border border-red-500/30 bg-red-500/5 px-4 py-3 text-sm text-red-700 whitespace-pre-wrap dark:text-red-300"
        >
          {error}
        </div>
      )}

      {notice && (
        <div
          role="status"
          className="flex flex-wrap items-center justify-between gap-3 rounded-card border border-emerald-500/30 bg-emerald-500/5 px-4 py-3 text-sm text-emerald-800 dark:text-emerald-200"
        >
          <span>{notice.text}</span>
          {notice.signature && (
            <a
              href={solanaExplorerTxUrl(notice.signature)}
              target="_blank"
              rel="noreferrer"
              className="inline-flex items-center gap-1 font-semibold underline underline-offset-2"
            >
              View on Explorer
              <ArrowSquareOut size={14} />
            </a>
          )}
        </div>
      )}

      {privyEnabled && (
        <section
          data-testid="privy-exec-signer-card"
          className="flex flex-wrap items-center justify-between gap-4 rounded-panel border border-primary/15 bg-surface px-5 py-4"
        >
          <div className="space-y-1">
            <p className="text-xs font-semibold uppercase tracking-wide text-primary">
              Privy Embedded Exec Wallet (No Browser Wallet Required)
            </p>
            {privyWallet ? (
              <p className="font-mono text-xs text-foreground/80">
                {privyWallet.address}
                {usingPrivySigner && (
                  <span className="ml-2 rounded-pill bg-emerald-500/15 px-2 py-0.5 font-sans text-[10px] font-semibold text-emerald-700 dark:text-emerald-300">
                    Active Signer
                  </span>
                )}
              </p>
            ) : (
              <p className="text-xs text-foreground/65">
                Site execs without Phantom/Solflare can activate a Privy-managed Solana wallet to
                propose and co-sign withdrawals or refunds with one click.
              </p>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {!privyWallet ? (
              <Button
                type="button"
                variant="secondary"
                disabled={privyProvisioning}
                onClick={() => void handleProvisionPrivyWallet()}
              >
                {privyProvisioning ? 'Activating…' : 'Activate Privy Exec Wallet'}
              </Button>
            ) : (
              <>
                <Button
                  type="button"
                  variant="secondary"
                  onClick={() => {
                    void navigator.clipboard.writeText(privyWallet.address)
                    setCopiedPrivyAddr(true)
                    setTimeout(() => setCopiedPrivyAddr(false), 1800)
                  }}
                >
                  <Copy size={14} />
                  {copiedPrivyAddr ? 'Copied' : 'Copy Address'}
                </Button>
                {publicKey && (
                  <Button
                    type="button"
                    variant="secondary"
                    onClick={() =>
                      setSignerMode((mode) => (mode === 'privy' ? 'browser' : 'privy'))
                    }
                  >
                    {usingPrivySigner ? 'Switch to Browser Wallet' : 'Use Privy Signer'}
                  </Button>
                )}
              </>
            )}
          </div>
        </section>
      )}

      {walletRequiredGate ? (
        <section
          data-testid="treasury-wallet-required"
          className="flex flex-col items-center justify-center gap-4 rounded-panel border border-primary/15 bg-surface px-6 py-12 text-center"
        >
          <span className="grid size-12 place-items-center rounded-full bg-primary/10 text-primary">
            <Wallet size={24} weight="duotone" />
          </span>
          <div className="max-w-md space-y-1.5">
            <h2 className="text-lg font-semibold text-foreground">
              Solana Wallet Required
            </h2>
            <p className="text-sm text-foreground/65">
              Connect a Solana wallet (Phantom, Solflare, or Backpack) to create a departmental
              treasury, deposit funds, or co-sign multisig withdrawals and refunds.
            </p>
          </div>
          <Button
            type="button"
            leftIcon={<Wallet size={16} weight="bold" />}
            onClick={() => setWalletModalVisible(true)}
          >
            Connect Solana Wallet
          </Button>
        </section>
      ) : (
        <>
          <section className="rounded-panel border border-primary/10 bg-surface p-5 sm:p-6">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="min-w-[240px] flex-1">
            <label
              htmlFor="treasury-identifier"
              className="block text-xs font-semibold uppercase tracking-wide text-foreground/60"
            >
              Site Slug or Treasury Identifier
            </label>
            <input
              id="treasury-identifier"
              value={identifier}
              onChange={(e) => setIdentifier(e.target.value)}
              placeholder="e.g. uniuyo-csc"
              className="mt-1.5 w-full rounded-card border border-primary/15 bg-background px-3.5 py-2 text-sm text-foreground focus:border-primary focus:outline-none"
            />
          </div>
          <Button
            type="button"
            variant="secondary"
            disabled={loading}
            onClick={() => void loadTreasury(identifier)}
          >
            {loading ? 'Loading…' : 'Load Treasury'}
          </Button>
        </div>

        {sites.length > 0 && (
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <span className="text-xs text-foreground/55">Your Veil Sites:</span>
            {sites.map((site) => (
              <button
                key={site.id}
                type="button"
                onClick={() => {
                  setIdentifier(site.slug)
                  setLabel(`${site.name} Treasury`)
                }}
                className={`rounded-pill border px-3 py-1 text-xs font-medium transition-colors ${
                  identifier === site.slug
                    ? 'border-primary bg-primary/10 text-primary'
                    : 'border-primary/15 text-foreground/70 hover:border-primary/35'
                }`}
              >
                {site.name} ({site.slug})
              </button>
            ))}
          </div>
        )}
      </section>

      {!treasury ? (
        <section className="rounded-panel border border-primary/10 bg-surface p-6">
          <div className="mb-5 flex items-center gap-3">
            <span className="grid size-10 place-items-center rounded-card bg-primary/10 text-primary">
              <Plus size={20} weight="bold" />
            </span>
            <div>
              <h2 className="text-lg font-semibold text-foreground">
                Initialize On-Chain Treasury for “{identifier || '…'}”
              </h2>
              <p className="text-xs text-foreground/60">
                No treasury PDA exists for this identifier yet. Define the executive signers and
                approval threshold below.
              </p>
            </div>
          </div>

          <form onSubmit={(e) => void handleCreateTreasury(e)} className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label className="block text-xs font-semibold text-foreground/70">
                  Treasury Name
                </label>
                <input
                  required
                  maxLength={48}
                  value={label}
                  onChange={(e) => setLabel(e.target.value)}
                  placeholder="UNIUYO CSC Executive Treasury"
                  className="mt-1.5 w-full rounded-card border border-primary/15 bg-background px-3.5 py-2 text-sm"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-foreground/70">
                  Required Approvals (M of N)
                </label>
                <input
                  type="number"
                  min={1}
                  max={10}
                  required
                  value={threshold}
                  onChange={(e) => setThreshold(Number(e.target.value))}
                  className="mt-1.5 w-full rounded-card border border-primary/15 bg-background px-3.5 py-2 text-sm"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-semibold text-foreground/70">
                Executive Admin Wallets (one Solana address per line, max 10)
              </label>
              <textarea
                rows={4}
                required
                value={adminsInput}
                onChange={(e) => setAdminsInput(e.target.value)}
                placeholder="Paste 1 to 10 Solana public keys..."
                className="mt-1.5 w-full rounded-card border border-primary/15 bg-background p-3 font-mono text-xs"
              />
            </div>

            <Button type="submit" disabled={!activeSignerKey || busyAction !== null}>
              {busyAction ?? 'Create Multi-Admin Treasury'}
            </Button>
          </form>
        </section>
      ) : (
        <>
          <section className="grid gap-4 lg:grid-cols-3">
            <div className="rounded-panel border border-primary/10 bg-surface p-5 lg:col-span-2">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h2 className="text-xl font-semibold text-foreground">{treasury.label}</h2>
                  <p className="mt-1 text-xs text-foreground/60">
                    Policy: <strong>{treasury.threshold}</strong> of{' '}
                    <strong>{treasury.admins.length}</strong> executive approvals required
                  </p>
                </div>
                <a
                  href={explorerAccountUrl(treasury.vaultAddress.toBase58())}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 text-xs font-semibold text-primary underline underline-offset-2"
                >
                  Inspect Vault PDA
                  <ArrowSquareOut size={14} />
                </a>
              </div>

              <div className="mt-4 rounded-card border border-primary/10 bg-background p-3.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <p className="text-[11px] font-semibold uppercase tracking-wide text-foreground/55">
                      Receiving Vault Address (works with Veil Checkout)
                    </p>
                    <p className="mt-0.5 break-all font-mono text-xs text-foreground">
                      {treasury.vaultAddress.toBase58()}
                    </p>
                  </div>
                  <Button
                    type="button"
                    variant="secondary"
                    onClick={() => {
                      void navigator.clipboard.writeText(treasury.vaultAddress.toBase58())
                      setCopiedVault(true)
                      setTimeout(() => setCopiedVault(false), 1800)
                    }}
                  >
                    <Copy size={14} />
                    {copiedVault ? 'Copied' : 'Copy Vault'}
                  </Button>
                </div>
              </div>

              <div className="mt-4">
                <p className="text-xs font-semibold text-foreground/65">Authorized Signers</p>
                <div className="mt-2 flex flex-wrap gap-2">
                  {treasury.admins.map((admin) => {
                    const isMe = activeSignerKey?.equals(admin)
                    return (
                      <span
                        key={admin.toBase58()}
                        className={`inline-flex items-center gap-1.5 rounded-pill border px-2.5 py-1 font-mono text-xs ${
                          isMe
                            ? 'border-emerald-500/35 bg-emerald-500/10 text-emerald-800 dark:text-emerald-200'
                            : 'border-primary/15 bg-background text-foreground/75'
                        }`}
                      >
                        <ShieldCheck size={13} weight="fill" />
                        {shortKey(admin)}
                        {isMe && ' (You)'}
                      </span>
                    )
                  })}
                </div>
              </div>
            </div>

            <div className="rounded-panel border border-primary/10 bg-surface p-5">
              <p className="text-xs font-semibold uppercase tracking-wide text-foreground/55">
                Vault Balances
              </p>
              <div className="mt-3 space-y-2">
                <div className="flex items-baseline justify-between">
                  <span className="text-sm text-foreground/70">SOL</span>
                  <span className="font-mono text-xl font-semibold text-primary">
                    {formatAtomic(vaultSolLamports, 9)}
                  </span>
                </div>
                <div className="flex items-baseline justify-between">
                  <span className="text-sm text-foreground/70">USDC</span>
                  <span className="font-mono text-xl font-semibold text-foreground">
                    {formatAtomic(vaultUsdcAtomic, USDC_DECIMALS)}
                  </span>
                </div>
              </div>

              <form onSubmit={(e) => void handleDeposit(e)} className="mt-5 space-y-3 border-t border-primary/10 pt-4">
                <p className="text-xs font-semibold text-foreground/70">Quick Deposit</p>
                <div className="flex gap-2">
                  <select
                    value={depositAsset}
                    onChange={(e) => setDepositAsset(e.target.value as 'SOL' | 'USDC')}
                    className="rounded-card border border-primary/15 bg-background px-2.5 py-2 text-xs font-semibold"
                  >
                    <option value="SOL">SOL</option>
                    <option value="USDC">USDC</option>
                  </select>
                  <input
                    value={depositAmount}
                    onChange={(e) => setDepositAmount(e.target.value)}
                    placeholder="0.05"
                    className="w-full rounded-card border border-primary/15 bg-background px-3 py-2 text-sm"
                  />
                </div>
                <Button
                  type="submit"
                  className="w-full"
                  disabled={!activeSignerKey || busyAction !== null}
                >
                  {busyAction === 'Depositing funds…' ? busyAction : `Deposit ${depositAsset}`}
                </Button>
              </form>
            </div>
          </section>

          {isConnectedAdmin && (
            <section className="rounded-panel border border-primary/10 bg-surface p-6">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <h3 className="text-base font-semibold text-foreground">
                    Propose Multisig Withdrawal or Refund
                  </h3>
                  <p className="mt-1 text-xs text-foreground/60">
                    Submitting a proposal counts as your approval (1/{treasury.threshold}). Once{' '}
                    {treasury.threshold} admin{treasury.threshold > 1 ? 's' : ''} approve, any
                    admin can execute the on-chain payout directly from the vault PDA.
                  </p>
                </div>
                <div className="inline-flex rounded-card border border-primary/15 bg-background p-1">
                  <button
                    type="button"
                    data-testid="proposal-kind-withdrawal"
                    onClick={() => setProposalKind('withdrawal')}
                    className={`rounded-tiny px-3 py-1.5 text-xs font-semibold transition-colors ${
                      proposalKind === 'withdrawal'
                        ? 'bg-primary text-white'
                        : 'text-foreground/70 hover:text-foreground'
                    }`}
                  >
                    Withdrawal
                  </button>
                  <button
                    type="button"
                    data-testid="proposal-kind-refund"
                    onClick={() => setProposalKind('refund')}
                    className={`rounded-tiny px-3 py-1.5 text-xs font-semibold transition-colors ${
                      proposalKind === 'refund'
                        ? 'bg-amber-600 text-white'
                        : 'text-foreground/70 hover:text-foreground'
                    }`}
                  >
                    Refund
                  </button>
                </div>
              </div>

              <form onSubmit={(e) => void handlePropose(e)} className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <input
                  required
                  value={proposalDestination}
                  onChange={(e) => setProposalDestination(e.target.value)}
                  placeholder={
                    proposalKind === 'refund'
                      ? 'Payer refund wallet address'
                      : 'Destination wallet address'
                  }
                  className="rounded-card border border-primary/15 bg-background px-3 py-2 font-mono text-xs sm:col-span-2"
                />
                <div className="flex gap-2">
                  <select
                    value={proposalAsset}
                    onChange={(e) => setProposalAsset(e.target.value as 'SOL' | 'USDC')}
                    className="rounded-card border border-primary/15 bg-background px-2.5 py-2 text-xs font-semibold"
                  >
                    <option value="SOL">SOL</option>
                    <option value="USDC">USDC</option>
                  </select>
                  <input
                    required
                    value={proposalAmount}
                    onChange={(e) => setProposalAmount(e.target.value)}
                    placeholder="Amount"
                    className="w-full rounded-card border border-primary/15 bg-background px-3 py-2 text-sm"
                  />
                </div>
                <input
                  maxLength={96}
                  value={proposalMemo}
                  onChange={(e) => setProposalMemo(e.target.value)}
                  placeholder={
                    proposalKind === 'refund'
                      ? 'Refund reason (e.g. Duplicate dues payment)'
                      : 'Memo (e.g. Lab supplies)'
                  }
                  className="rounded-card border border-primary/15 bg-background px-3 py-2 text-sm"
                />
                {proposalKind === 'refund' && (
                  <input
                    required
                    value={proposalReferenceId}
                    onChange={(e) => setProposalReferenceId(e.target.value)}
                    placeholder="Payment Intent ID or Receipt Reference (hashed on-chain)"
                    className="rounded-card border border-amber-500/35 bg-amber-500/5 px-3 py-2 font-mono text-xs sm:col-span-2 lg:col-span-4"
                  />
                )}
                <div className="sm:col-span-2 lg:col-span-4">
                  <Button type="submit" disabled={busyAction !== null}>
                    {busyAction?.startsWith('Submitting')
                      ? busyAction
                      : proposalKind === 'refund'
                        ? 'Create Refund Proposal'
                        : 'Create Withdrawal Proposal'}
                  </Button>
                </div>
              </form>
            </section>
          )}

          <section className="rounded-panel border border-primary/10 bg-surface p-6">
            <h3 className="text-base font-semibold text-foreground">
              Multisig Proposals — Withdrawals &amp; Refunds ({proposals.length})
            </h3>

            {proposals.length === 0 ? (
              <p className="mt-3 text-sm text-foreground/60">
                No disbursement proposals yet.
              </p>
            ) : (
              <div className="mt-4 space-y-3">
                {proposals.map((proposal) => {
                  const isSol = proposal.mint.equals(NATIVE_SOL_PROPOSAL_MINT)
                  const decimals = isSol ? 9 : USDC_DECIMALS
                  const symbol = isSol ? 'SOL' : 'USDC'
                  const hasApproved =
                    activeSignerKey !== null &&
                    proposal.approvals.some((signer) => signer.equals(activeSignerKey))
                  const thresholdMet = proposal.approvals.length >= treasury.threshold
                  const pending = !proposal.executed && !proposal.cancelled

                  return (
                    <div
                      key={proposal.address.toBase58()}
                      className="flex flex-wrap items-center justify-between gap-4 rounded-card border border-primary/10 bg-background p-4"
                    >
                      <div className="space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono text-xs font-semibold text-foreground/60">
                            #{proposal.proposalId.toString()}
                          </span>
                          <span
                            className={`rounded-pill px-2 py-0.5 text-[11px] font-bold uppercase tracking-wide ${
                              proposal.kind === 'refund'
                                ? 'bg-amber-500/15 text-amber-800 dark:text-amber-300'
                                : 'bg-primary/10 text-primary'
                            }`}
                          >
                            {proposal.kind === 'refund' ? 'Refund' : 'Withdrawal'}
                          </span>
                          <span className="text-sm font-semibold text-foreground">
                            {formatAtomic(proposal.amount, decimals)} {symbol}
                          </span>
                          <span className="text-xs text-foreground/60">
                            → {shortKey(proposal.destination)}
                          </span>
                          {proposal.executed ? (
                            <span className="inline-flex items-center gap-1 rounded-pill bg-emerald-500/10 px-2 py-0.5 text-xs font-semibold text-emerald-700 dark:text-emerald-300">
                              <CheckCircle size={12} weight="fill" />
                              Executed
                            </span>
                          ) : proposal.cancelled ? (
                            <span className="inline-flex items-center gap-1 rounded-pill bg-red-500/10 px-2 py-0.5 text-xs font-semibold text-red-700 dark:text-red-300">
                              <XCircle size={12} weight="fill" />
                              Cancelled
                            </span>
                          ) : (
                            <span className="rounded-pill bg-primary/10 px-2 py-0.5 text-xs font-semibold text-primary">
                              {proposal.approvals.length}/{treasury.threshold} approvals
                            </span>
                          )}
                        </div>
                        <p className="text-xs text-foreground/65">{proposal.memo}</p>
                        {proposal.kind === 'refund' && (
                          <p className="font-mono text-[11px] text-amber-800/85 dark:text-amber-300/80">
                            Ref hash: {proposal.referenceIdHex.slice(0, 16)}…
                          </p>
                        )}
                      </div>

                      {pending && isConnectedAdmin && (
                        <div className="flex flex-wrap items-center gap-2">
                          {!hasApproved && (
                            <Button
                              type="button"
                              variant="secondary"
                              disabled={busyAction !== null}
                              onClick={() => void handleApprove(proposal)}
                            >
                              Approve
                            </Button>
                          )}
                          {thresholdMet && (
                            <Button
                              type="button"
                              disabled={busyAction !== null}
                              onClick={() => void handleExecute(proposal)}
                            >
                              Execute Payout
                            </Button>
                          )}
                          <Button
                            type="button"
                            variant="secondary"
                            disabled={busyAction !== null}
                            onClick={() => void handleCancel(proposal)}
                          >
                            Cancel
                          </Button>
                        </div>
                      )}
                    </div>
                  )
                })}
              </div>
            )}
          </section>
        </>
      )}
        </>
      )}
    </div>
  )
}
