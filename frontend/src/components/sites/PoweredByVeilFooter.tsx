import { ArrowLeft, ArrowUpRight } from '@phosphor-icons/react'
import { Link } from 'react-router'

interface PoweredByVeilFooterProps {
  backToSiteSlug?: string
  backToSiteName?: string
  interactivePreview?: boolean
  surfaceBg?: string
}

export function PoweredByVeilFooter({
  backToSiteSlug,
  backToSiteName,
  interactivePreview = false,
  surfaceBg,
}: PoweredByVeilFooterProps) {
  return (
    <footer
      aria-label="Veil attribution"
      className="mt-auto border-t border-black/10 px-4 py-5 text-center"
      style={{ backgroundColor: surfaceBg || '#ffffff' }}
    >
      <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-center gap-x-4 gap-y-2 text-xs text-neutral-500">
        {backToSiteSlug && !interactivePreview && (
          <>
            <Link
              to={`/${backToSiteSlug}`}
              className="inline-flex items-center gap-1 font-medium text-neutral-700 transition-colors hover:text-neutral-950 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-neutral-900"
            >
              <ArrowLeft size={13} aria-hidden="true" />
              Back to {backToSiteName || 'organization page'}
            </Link>
            <span aria-hidden="true" className="text-neutral-300">·</span>
          </>
        )}

        {!interactivePreview && (
          <>
            <Link
              to="/my-collections"
              className="font-medium text-neutral-600 transition-colors hover:text-neutral-950 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-neutral-900"
            >
              Track payments &amp; receipts
            </Link>
            <span aria-hidden="true" className="text-neutral-300">·</span>
          </>
        )}

        <a
          href="https://yourveil.xyz"
          target="_blank"
          rel="noopener noreferrer"
          onClick={interactivePreview ? (e) => e.preventDefault() : undefined}
          className="inline-flex items-center gap-1.5 rounded-full border border-black/10 bg-white/90 px-3 py-1 text-[11px] font-medium text-neutral-600 shadow-2xs transition-colors hover:border-black/25 hover:text-neutral-950 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-neutral-900"
        >
          <img
            src="/favicon.svg"
            alt=""
            aria-hidden="true"
            className="size-3.5 rounded-xs object-contain"
          />
          <span>Powered by <strong className="font-semibold text-neutral-900">Veil</strong></span>
          <ArrowUpRight size={11} aria-hidden="true" className="opacity-60" />
        </a>
      </div>
    </footer>
  )
}
