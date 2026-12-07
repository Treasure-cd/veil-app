export default function Logo({ className = '' }: { className?: string }) {
  return (
    <>
      <img
        src="/veil-logo.png"
        alt="VEIL."
        draggable={false}
        className={`h-5 w-auto select-none dark:hidden ${className}`}
      />
      <img
        src="/veil-logo-white.png"
        alt="VEIL."
        draggable={false}
        className={`hidden h-5 w-auto select-none dark:block ${className}`}
      />
    </>
  )
}
