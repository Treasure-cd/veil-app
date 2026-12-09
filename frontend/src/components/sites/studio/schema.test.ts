import { describe, expect, it } from 'vitest'
import {
  applyPaletteToPageData,
  BRAND_PALETTES,
  createSection,
  resolveFontStacks,
  safeAssetUrl,
  starterSiteData,
} from './schema'

describe('safeAssetUrl', () => {
  it('accepts https URLs and safe root-relative brand asset paths', () => {
    expect(safeAssetUrl('/brands/uniuyo-csc-crest.svg')).toBe('/brands/uniuyo-csc-crest.svg')
    expect(safeAssetUrl('https://res.cloudinary.com/demo/image/upload/crest.png')).toBe(
      'https://res.cloudinary.com/demo/image/upload/crest.png',
    )
  })

  it('rejects javascript, data, protocol-relative, and path traversal URLs', () => {
    expect(safeAssetUrl('javascript:alert(1)')).toBeNull()
    expect(safeAssetUrl('data:image/svg+xml,<svg/>')).toBeNull()
    expect(safeAssetUrl('//evil.example/logo.png')).toBeNull()
    expect(safeAssetUrl('/brands/../secret.svg')).toBeNull()
  })
})

describe('applyPaletteToPageData and createSection', () => {
  it('harmonizes root tokens and section colors when switching brand palettes', () => {
    const emerald = BRAND_PALETTES.find((p) => p.id === 'uniuyo-emerald')!
    const obsidian = BRAND_PALETTES.find((p) => p.id === 'obsidian-amber')!
    const base = {
      ...starterSiteData,
      content: [
        createSection('Hero', starterSiteData.root.props),
        createSection('StatsStrip', starterSiteData.root.props),
        createSection('ContactBanner', starterSiteData.root.props),
      ],
    }

    const themedEmerald = applyPaletteToPageData(base, emerald)
    expect(themedEmerald.root.props.primaryColor).toBe('#0B4F32')
    expect(themedEmerald.root.props.accentColor).toBe('#D4A017')
    expect(themedEmerald.content[0].props.backgroundColor).toBe('#0B4F32')
    expect(themedEmerald.content[2].props.backgroundColor).toBe('#07291A')

    const themedObsidian = applyPaletteToPageData(themedEmerald, obsidian)
    expect(themedObsidian.root.props.primaryColor).toBe('#111111')
    expect(themedObsidian.content[0].props.backgroundColor).toBe('#111111')
    expect(themedObsidian.content[0].props.accentColor).toBe('#D97706')
  })

  it('resolves distinct display and body font stacks for editorial and geometric pairings', () => {
    const editorial = resolveFontStacks('editorial')
    const geometric = resolveFontStacks('geometric')
    expect(editorial.headingFont).toContain('Instrument Serif')
    expect(geometric.headingFont).toContain('Space Grotesk')
  })
})
