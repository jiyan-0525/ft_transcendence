export default function UnreadBadge({ count, testId }: { count: number; testId?: string }) {
  if (count <= 0) return null
  return <span aria-hidden="true" data-testid={testId}
    className="absolute -right-0.5 -top-0.5 grid h-5 min-w-5 place-items-center rounded-full bg-danger px-1 text-[11px] font-bold leading-none text-white ring-2 ring-surface">
    {count > 99 ? '99+' : count}
  </span>
}
