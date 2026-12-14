import { Link } from 'react-router-dom'
import { Alert, Badge, FormField, Spinner } from '@/components/ui'
import {
  CATEGORY_LABELS,
  CONDITION_LABELS,
  STATUS_LABELS,
  STATUS_TONES,
  type Listing,
} from '@/types/marketplace'

const SELECT_CLASS =
  'h-11 w-full rounded border border-line bg-surface px-3 text-sm text-ink transition-colors focus:border-brand focus:outline-none'

export function SelectField<T extends string>({
  label,
  value,
  options,
  onChange,
  emptyLabel,
  required,
}: {
  label: string
  value: T | ''
  options: Array<{ value: T; label: string }>
  onChange: (value: T | '') => void
  emptyLabel?: string
  required?: boolean
}) {
  return (
    <FormField label={label} required={required}>
      {(control) => (
        <select
          {...control}
          value={value}
          onChange={(e) => onChange(e.target.value as T | '')}
          className={SELECT_CLASS}
        >
          {emptyLabel ? <option value="">{emptyLabel}</option> : null}
          {options.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>
      )}
    </FormField>
  )
}

export function ListingBadges({
  listing,
}: {
  listing: Pick<Listing, 'status' | 'category' | 'condition'>
}) {
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <Badge tone={STATUS_TONES[listing.status]}>{STATUS_LABELS[listing.status]}</Badge>
      <Badge tone="brand" dot={false}>{CATEGORY_LABELS[listing.category]}</Badge>
      <Badge tone="neutral" dot={false}>{CONDITION_LABELS[listing.condition]}</Badge>
    </div>
  )
}

export function ListingFallback({
  loading,
  error,
  maxWidth = 'max-w-3xl',
}: {
  loading: boolean
  error: string
  maxWidth?: string
}) {
  if (loading) {
    return (
      <div className="flex justify-center py-12">
        <Spinner size="lg" label="Loading listing" />
      </div>
    )
  }
  return (
    <div className={`mx-auto ${maxWidth} space-y-4`}>
      <Alert tone="danger">{error || 'Listing not found.'}</Alert>
      <Link to="/marketplace" className="text-sm font-medium text-brand hover:underline">
        ← Back to Marketplace
      </Link>
    </div>
  )
}
