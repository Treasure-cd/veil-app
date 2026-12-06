import { describe, expect, it } from 'vitest'
import { slugifySiteName } from './siteSlug'

describe('slugifySiteName', () => {
  it('creates a lowercase, URL-safe slug', () => {
    expect(slugifySiteName('My Business 2026')).toBe('my-business-2026')
  })

  it('normalizes accented names and removes punctuation', () => {
    expect(slugifySiteName('Café & Co.')).toBe('cafe-co')
  })

  it('returns an empty slug for names without ASCII letters or numbers', () => {
    expect(slugifySiteName('🌿')).toBe('')
  })

  it('limits slugs to 48 characters without leaving a trailing hyphen', () => {
    expect(slugifySiteName(`${'a'.repeat(47)} remaining`)).toBe('a'.repeat(47))
  })
})
