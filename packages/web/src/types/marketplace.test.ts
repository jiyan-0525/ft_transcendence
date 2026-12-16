import { describe, expect, it } from 'vitest'
import { formatListingPrice, parsePriceToCents } from './marketplace'

describe('formatListingPrice', () => {
  it('formats zero cents as Free regardless of currency', () => {
    expect(formatListingPrice(0, 'EUR')).toBe('Free')
    expect(formatListingPrice(0, 'USD')).toBe('Free')
    expect(formatListingPrice(0, 'GBP')).toBe('Free')
  })

  it('formats positive cents with the right currency symbol and two decimals', () => {
    expect(formatListingPrice(6500, 'EUR')).toBe('€65.00')
    expect(formatListingPrice(105, 'USD')).toBe('$1.05')
    expect(formatListingPrice(9999, 'GBP')).toBe('£99.99')
    expect(formatListingPrice(1, 'EUR')).toBe('€0.01')
  })
})

describe('parsePriceToCents', () => {
  it('parses integer, decimal, comma-decimal, and zero inputs', () => {
    expect(parsePriceToCents('0')).toBe(0)
    expect(parsePriceToCents('0.00')).toBe(0)
    expect(parsePriceToCents('15')).toBe(1500)
    expect(parsePriceToCents('24.5')).toBe(2450)
    expect(parsePriceToCents('24.50')).toBe(2450)
    expect(parsePriceToCents('  19,99  ')).toBe(1999)
    expect(parsePriceToCents('1000000')).toBe(100_000_000)
  })

  it('rejects empty, negative, malformed, over-precision, or over-limit inputs', () => {
    expect(parsePriceToCents('')).toBeNull()
    expect(parsePriceToCents('   ')).toBeNull()
    expect(parsePriceToCents('-5')).toBeNull()
    expect(parsePriceToCents('12.345')).toBeNull()
    expect(parsePriceToCents('abc')).toBeNull()
    expect(parsePriceToCents('12..34')).toBeNull()
    expect(parsePriceToCents('1000000.01')).toBeNull()
  })
})
