export function Mark({ size = 39 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 44 44" aria-hidden="true">
      <path fill="#0F766E" d="M5 14Q5 3 16 3H29Q41 3 41 15V27Q41 38 29 38H17L6 43V32Q5 30 5 26Z" />
      <path
        d="M12 15.5 23 10l11 5.5V27l-11 5.5L12 27ZM12 15.5 23 21l11-5.5M23 21v11M17.5 13l11 5.2v4.5"
        fill="none"
        stroke="white"
        strokeWidth="2.1"
        strokeLinejoin="round"
        strokeLinecap="round"
      />
    </svg>
  )
}
export default function Brand() {
  return (
    <div className="flex items-center gap-2 font-bold tracking-tight text-[22px]">
      <Mark />
      <span>
        Rescue<span className="text-teal">Desk</span>
      </span>
    </div>
  )
}
